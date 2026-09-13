"""The JSONL record contract: one directory per project, one file per run.

Phase 2 of the SQLite->JSONL plan. This module defines the layout and the
record, and writes nothing into the product yet — Phase 3 dual-writes against
it while SQLite stays authoritative, which is the phase where breakage is free.

    workspace/<project_id>/runs/<run_id>.jsonl     the transcript
    workspace/<project_id>/runs/index.json         what a listing needs

THE LINE FORMAT is the `.labrynn` envelope, deliberately. That format already
exists in this codebase for the research-state files, and a second envelope
would be a second thing to version, migrate and get wrong:

    {"labrynn":1,"seq":0,"type":"step","project":"proj-1a2b","run":"run-9f8e",
     "parent":null,"at":"2026-09-12T18:04:11+00:00","body":{...}}

Every line is SELF-DESCRIBING. `project` and `run` repeat on each one, which
costs bytes and buys the property that matters in a transcript: a line pulled
out of context by grep, a crash dump or a log shipper still says what it is and
what it belongs to. Claude Code repeats the same fields for the same reason.

`seq` is monotonic per run and assigned here, not by the caller. `parent` is
the id of the record this one answers, which is how a transcript reconstructs a
tree rather than a flat list — Claude Code chains on `parentUuid` for exactly
this.

WHY AN INDEX FILE. The listing path in this product already has a measured
incident: `GET /api/projects` once reached 1.5 MB and 7.7 s on 1,523 rows and
starved the welcome page past its client timeout. Directory-scanning every
project to render a row is that same failure with a new cause, so a listing
reads `index.json` and never opens a transcript.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from app.config import settings

logger = logging.getLogger("labrynn.run_log")

FORMAT_VERSION = 1
SUFFIX = ".jsonl"
INDEX_NAME = "index.json"

#: Record types, one per table on the plan's MOVE list. Closed on purpose: an
#: unknown type is a typo or a table nobody decided to move, and both should
#: fail at the call site rather than land in a transcript that a later reader
#: has to guess about.
TYPES: frozenset[str] = frozenset({
    "step", "message", "socratic", "gate_result",
    "pipeline_run", "plan", "finding", "hypothesis",
})


class RunLogError(ValueError):
    """A record could not be written or read."""


#: One lock per file. FastAPI runs sync work in a thread pool, so two requests
#: can append to one run at the same moment, and an interleaved partial line is
#: unrecoverable — there is no transaction to roll back and no way to tell which
#: half of a torn line belonged to which record.
#
# ponytail: per-process locks. Two Labrynn processes on one workspace would
# still interleave; the fix then is an OS file lock (msvcrt/fcntl), not a
# bigger dict. Single-process is the deployment today and the in-process
# signals clock already assumes it.
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    key = str(path)
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = _LOCKS[key] = threading.Lock()
        return lock


def runs_dir(project_id: str) -> Path:
    return settings.WORKSPACE_ROOT / project_id / "runs"


def run_path(project_id: str, run_id: str) -> Path:
    if not run_id or "/" in run_id or "\\" in run_id or run_id in (".", ".."):
        raise RunLogError(f"unusable run id {run_id!r}")
    return runs_dir(project_id) / f"{run_id}{SUFFIX}"


def index_path(project_id: str) -> Path:
    return runs_dir(project_id) / INDEX_NAME


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def append(
    project_id: str,
    run_id: str,
    type: str,
    body: Any,
    *,
    parent: Optional[str] = None,
    record_id: Optional[str] = None,
    source: Optional[str] = None,
) -> dict[str, Any]:
    """Append one record. Returns it, including the `seq` and `id` assigned.

    `seq` is derived by counting what is already on disk rather than kept in
    memory, so a restarted process continues the sequence instead of writing a
    second record 0. Counting is O(lines) and these files are small; if that
    ever stops being true the index is where a cached count belongs.
    """
    if type not in TYPES:
        raise RunLogError(f"unknown record type {type!r}; known types are {sorted(TYPES)}")

    path = run_path(project_id, run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "labrynn": FORMAT_VERSION,
        "seq": 0,
        "id": record_id or f"rec-{uuid.uuid4().hex[:12]}",
        "type": type,
        "project": project_id,
        "run": run_id,
        "parent": parent,
        # The id of the row this record was made FROM, when there is one.
        #
        # It lives in the envelope rather than the body because it is
        # PROVENANCE, not content — and because putting it in the body does not
        # work: `{"id": row_id, **payload}` is overwritten by a payload that
        # carries its own `id`, which socratic entries written by `program.py`
        # do. Real data found that; no fixture had a colliding id.
        "source": source,
        "at": _now(),
        "body": body,
    }

    with _lock_for(path):
        record["seq"] = _count_lines(path)
        line = json.dumps(record, default=str, ensure_ascii=False)
        if "\n" in line:  # pragma: no cover - json.dumps escapes these
            raise RunLogError("a record may not contain a newline")
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
            # A transcript that survives a crash is the entire reason this is a
            # file. Buffered in the OS is not the same as written.
            fh.flush()
            os.fsync(fh.fileno())
        _touch_index(project_id, run_id, record)
    return record


def _count_lines(path: Path) -> int:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return sum(1 for _ in fh)
    except FileNotFoundError:
        return 0


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def read_run(project_id: str, run_id: str) -> list[dict[str, Any]]:
    """Every record of one run, in file order.

    A line that will not parse costs ONE record and is logged. A transcript is
    appended to by a live process, and the last line of a file being written
    when the machine lost power is exactly the line that will be half there —
    refusing to read the other 200 because of it would make a crash
    catastrophic instead of untidy.
    """
    out: list[dict[str, Any]] = []
    for n, raw in enumerate(_lines(run_path(project_id, run_id))):
        try:
            record = json.loads(raw)
        except ValueError:
            logger.warning("unparseable line %d in %s/%s; skipped", n, project_id, run_id)
            continue
        if isinstance(record, dict) and "body" in record:
            out.append(record)
        else:
            logger.warning("line %d in %s/%s is not a record; skipped", n, project_id, run_id)
    return out


def _lines(path: Path) -> Iterator[str]:
    try:
        with path.open("r", encoding="utf-8") as fh:
            for raw in fh:
                raw = raw.strip()
                if raw:
                    yield raw
    except FileNotFoundError:
        return


def records_of_type(project_id: str, run_id: str, type: str) -> list[dict[str, Any]]:
    return [r for r in read_run(project_id, run_id) if r.get("type") == type]


# ---------------------------------------------------------------------------
# The index
# ---------------------------------------------------------------------------
def _touch_index(project_id: str, run_id: str, record: dict[str, Any]) -> None:
    """Keep `index.json` current. Called under the run's lock.

    Holds only what a LISTING needs. The moment it holds anything a reader
    would rather get from the transcript, it becomes a second copy of the
    truth and starts disagreeing with the first.
    """
    idx = read_index(project_id)
    entry = idx.get(run_id) or {"run": run_id, "first_at": record["at"], "records": 0,
                                "types": {}}
    entry["last_at"] = record["at"]
    entry["records"] = int(entry.get("records", 0)) + 1
    types = entry.setdefault("types", {})
    types[record["type"]] = int(types.get(record["type"], 0)) + 1
    idx[run_id] = entry
    _write_index(project_id, idx)


def read_index(project_id: str) -> dict[str, dict[str, Any]]:
    try:
        raw = json.loads(index_path(project_id).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning("unreadable run index for %s: %s", project_id, e)
        return {}
    return raw if isinstance(raw, dict) else {}


def _write_index(project_id: str, idx: dict[str, Any]) -> None:
    path = index_path(project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=INDEX_NAME + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(idx, fh, indent=2, sort_keys=True, default=str)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def rebuild_index(project_id: str) -> dict[str, dict[str, Any]]:
    """Re-derive the index from the transcripts.

    The index is a CACHE and the transcripts are the truth, so it must be
    reconstructible — otherwise a corrupted index is lost data rather than a
    slow morning. This is also what Phase 4's reconciliation runs.
    """
    idx: dict[str, dict[str, Any]] = {}
    for path in sorted(runs_dir(project_id).glob(f"*{SUFFIX}")) if runs_dir(project_id).is_dir() else []:
        run_id = path.stem
        records = read_run(project_id, run_id)
        if not records:
            continue
        types: dict[str, int] = {}
        for r in records:
            types[r.get("type", "?")] = types.get(r.get("type", "?"), 0) + 1
        idx[run_id] = {
            "run": run_id,
            "first_at": records[0].get("at"),
            "last_at": records[-1].get("at"),
            "records": len(records),
            "types": types,
        }
    _write_index(project_id, idx)
    return idx


def runs(project_id: str) -> list[dict[str, Any]]:
    """Listing rows, newest last. Reads the index, never a transcript."""
    return sorted(read_index(project_id).values(),
                  key=lambda e: (e.get("first_at") or "", e.get("run") or ""))
