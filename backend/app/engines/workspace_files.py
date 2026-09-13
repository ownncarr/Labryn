"""The `.labrynn` file: a workspace you can read.

A workspace used to be a label on a row and eight empty folders. Everything the
run actually knew — what the user asked for, what the data turned out to be,
which direction the investigation took, what the pipeline became — lived in
SQLite and in memory, and the user saw a chat transcript.

That is the wrong shape for a product whose whole claim is that its conclusions
can be checked. A reader who cannot see the state cannot audit it, and "trust
me, it was recorded" is the sentence this system exists to replace. So the
state is written down, in files, next to the data it describes.

THE FORMAT is JSON under a versioned envelope, and deliberately not a new
syntax. A custom extension does not need a custom parser: the envelope is what
makes it a `.labrynn` file, and `json.loads` is what makes it readable by
anything. Inventing a grammar here would buy nothing and cost a parser, a
serialiser and every bug in both.

    {
      "labrynn": 1,            <- format version, so old files stay readable
      "kind": "user_intent",   <- what this file IS; the filename follows from it
      "project": "proj-1a2b",
      "run": "run-9f8e",       <- which run wrote it, or null
      "written": "2026-09-12T18:04:11+00:00",
      "body": { ... }          <- the content, shaped by `kind`
    }

WHY THEY SIT AT THE PROJECT ROOT and not in a folder: `ArtifactEngine.EXPORTABLE`
lists the six folders whose contents may be downloaded, and the root is not one
of them. So these files are visible in the workspace, readable in the UI, and
refused by `/download` without a single new rule — the user sees the whole of
their research state and still cannot carry the pipeline out. That is the
product constraint holding by construction rather than by a check someone has
to remember to write.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger("labrynn.workspace_files")

SUFFIX = ".labrynn"

#: Format version. Bumped only when an OLD file would be read wrongly by new
#: code — a new optional field in `body` is not a version change.
FORMAT_VERSION = 1

#: kind -> filename. One place, because the UI, the writers and any future
#: reader must agree about what a workspace contains; a filename typed at a
#: call site is how `dataset_profile.labrynn` and `datasetprofile.labrynn` come
#: to both exist and neither be found.
KINDS: dict[str, str] = {
    "user_intent": "userintent",
    "dataset_profile": "dataset_profile",
    "research_direction": "research_direction",
    "pipeline": "pipeline",
    "findings": "findings",
    "evidence": "evidence",
    # The two graphs. Files, not a view, for the same reason everything else
    # here is a file: a reader who cannot see the state has to take it on
    # trust, and a graph is the one shape in which "why does it say that?"
    # has an answer you can follow rather than read.
    "knowledge_graph": "knowledge_graph",
    "dependency_graph": "dependency_graph",
}

#: The order a reader should see them in: what was asked, what the data is,
#: what we decided to do, what we found, what it rests on, what now runs.
#: Alphabetical would put `dataset_profile` before `userintent` and tell the
#: story backwards.
READING_ORDER: tuple[str, ...] = (
    "user_intent",
    "dataset_profile",
    # The graphs sit either side of the findings they explain: the dependency
    # graph is what the DATA turned out to be, read before the direction that
    # was chosen from it; the knowledge graph is how the investigation got from
    # the question to the answer, read after the answer it justifies.
    "dependency_graph",
    "research_direction",
    "findings",
    "knowledge_graph",
    "evidence",
    "pipeline",
)


class WorkspaceFileError(ValueError):
    """A `.labrynn` file could not be written or read."""


def filename_for(kind: str) -> str:
    try:
        return KINDS[kind] + SUFFIX
    except KeyError:
        raise WorkspaceFileError(
            f"unknown kind {kind!r}; known kinds are {sorted(KINDS)}"
        ) from None


def project_dir(project_id: str) -> Path:
    return settings.WORKSPACE_ROOT / project_id


def path_for(project_id: str, kind: str) -> Path:
    return project_dir(project_id) / filename_for(kind)


def write(
    project_id: str,
    kind: str,
    body: Any,
    *,
    run_id: Optional[str] = None,
) -> Path:
    """Write one `.labrynn` file. Returns the path.

    Atomic: a temp file in the same directory then `os.replace`, which is
    atomic on POSIX and Windows both. A plain write leaves a half-file behind
    if the process dies mid-write, and the corpse is what every later read
    then has to cope with — the same lesson `llm.capabilities` records about
    its observed-capability cache.
    """
    envelope = {
        "labrynn": FORMAT_VERSION,
        "kind": kind,
        "project": project_id,
        "run": run_id,
        "written": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "body": body,
    }
    target = path_for(project_id, kind)          # validates `kind` first
    target.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp = tempfile.mkstemp(
        dir=str(target.parent), prefix=target.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(envelope, fh, indent=2, default=str, ensure_ascii=False)
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def write_quietly(project_id: str, kind: str, body: Any, **kw) -> Optional[Path]:
    """`write`, but a failure is logged and swallowed.

    These files are a RECORD of the run, not a step in it. A full disk or a
    locked file must not take down an investigation that is otherwise working
    — the user would lose the analysis to protect the note about the analysis.
    """
    try:
        return write(project_id, kind, body, **kw)
    except Exception as e:  # pragma: no cover - defensive
        logger.warning("could not write %s for %s: %s", kind, project_id, e)
        return None


def read(project_id: str, kind: str) -> Optional[dict[str, Any]]:
    """Read one `.labrynn` file, or None if it is absent or unreadable.

    Never raises on content: this is called to RENDER a workspace, and a
    corrupted file should show as a missing one rather than blanking the
    screen. A file whose envelope is the wrong shape is treated as absent for
    the same reason.
    """
    path = path_for(project_id, kind)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except Exception as e:
        logger.warning("unreadable %s: %s", path.name, e)
        return None
    if not isinstance(raw, dict) or "body" not in raw:
        logger.warning("%s is not a %s envelope", path.name, SUFFIX)
        return None
    return raw


def listing(project_id: str) -> list[dict[str, Any]]:
    """Every `.labrynn` file present, in READING_ORDER.

    Only files that EXIST are listed. A workspace early in its life genuinely
    has a user intent and no findings, and showing a greyed-out row per KIND
    would dress an honest absence up as a loading state. (Counted from
    `READING_ORDER` rather than stated here — this sentence said "six" and
    there are now eight.)
    """
    root = project_dir(project_id)
    out: list[dict[str, Any]] = []
    for kind in READING_ORDER:
        name = filename_for(kind)
        path = root / name
        if not path.is_file():
            continue
        stat = path.stat()
        envelope = read(project_id, kind) or {}
        out.append({
            "name": name,
            "path": name,                    # project-relative; these are at root
            "kind": kind,
            "size": stat.st_size,
            "written": envelope.get("written"),
            "run": envelope.get("run"),
            # Stated explicitly rather than inferred by the client from the
            # suffix: the reason these cannot be downloaded is a product
            # decision, and the UI has to be able to SAY it rather than
            # present a button that 403s.
            "exportable": False,
        })
    return out
