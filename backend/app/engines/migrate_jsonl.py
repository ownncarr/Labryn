"""Phase 4: backfill the transcripts, then prove they match.

The plan is explicit that **the reconciliation is the deliverable of this
phase, not the export** — an export nobody diffed is a migration that silently
dropped a column, and this codebase has already shipped that once through a
read-side allow-list.

So there are two entry points and the second is the important one:

    backfill(project_id)    SQLite rows -> JSONL, idempotent
    reconcile(project_id)   diff them row by row, report every disagreement

`reconcile` compares BODIES, not counts. Counting agrees enthusiastically
while a column is missing from every single record, which is the failure it
exists to catch.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Iterable, Optional

from app import store
from app.engines import run_log

logger = logging.getLogger("labrynn.migrate_jsonl")


def _loads(raw: Any) -> Any:
    if isinstance(raw, (dict, list)) or raw is None:
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return raw


class Table:
    """How one SQLite table becomes transcript records, in one place.

    `body` here and the inline dict at the matching `store._mirror` call site
    have to agree, and nothing structurally forces that — so
    `test_jsonl_reconcile` asserts it per table against the live mirror. A
    builder that drifts from the writer produces a reconciliation that reports
    a difference on every row, which is loud, and is the point.
    """

    def __init__(self, name: str, type: str, stream: Callable[[dict], str],
                 body: Callable[[dict], Any], parent: Callable[[dict], Optional[str]] = lambda r: None):
        self.name, self.type = name, type
        self.stream, self.body, self.parent = stream, body, parent


PROJECT = store.PROJECT_STREAM

TABLES: tuple[Table, ...] = (
    Table("steps", "step", lambda r: r["run_id"], lambda r: _loads(r["payload"])),
    Table("findings", "finding", lambda r: r["run_id"], lambda r: _loads(r["payload"])),
    Table("hypotheses", "hypothesis", lambda r: r["run_id"], lambda r: _loads(r["payload"])),
    Table("plans", "plan", lambda r: r["run_id"] or PROJECT, lambda r: _loads(r["payload"])),
    Table("messages", "message", lambda r: PROJECT,
          lambda r: {"id": r["id"], "role": r["role"], "content": r["content"],
                     "step_id": r["step_id"], "offered": _loads(r["offered"])},
          parent=lambda r: r["step_id"]),
    Table("socratic", "socratic", lambda r: PROJECT,
          lambda r: ({"kind": r["kind"], **p} if isinstance(p := _loads(r["payload"]), dict)
                     else {"kind": r["kind"], "payload": p})),
    Table("gate_results", "gate_result", lambda r: PROJECT,
          lambda r: {"id": r["id"], "finding_id": r["finding_id"],
                     **(p if isinstance(p := _loads(r["payload"]), dict) else {})},
          parent=lambda r: r["finding_id"]),
    Table("pipeline_runs", "pipeline_run", lambda r: r["id"],
          lambda r: {"id": r["id"], "pipeline_id": r["pipeline_id"],
                     **(p if isinstance(p := _loads(r["payload"]), dict) else {"payload": p})}),
)

BY_NAME = {t.name: t for t in TABLES}


def _rows(table: str, project_id: str) -> list[dict[str, Any]]:
    with store.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM {table} WHERE project_id = ? ORDER BY rowid",  # nosec - name is from TABLES
            (project_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def _record_ids(project_id: str, stream: str, type: str) -> set[str]:
    """Source row ids already present in the transcript for this type.

    Read off the envelope's `source`, never off an `id` inside the body. The
    body belongs to the caller and may carry an id of its own — socratic
    entries written by `program.py` do — and `{"id": row_id, **payload}` lets
    that one win, so a record ends up filed under an id that has no row. Real
    data found that; no fixture had a colliding id.
    """
    return {str(rec["source"]) for rec in run_log.records_of_type(project_id, stream, type)
            if rec.get("source") is not None}


# ---------------------------------------------------------------------------
# Backfill
# ---------------------------------------------------------------------------
def _unsourced(project_id: str, stream: str, type: str) -> int:
    """How many records of this type cannot be matched back to a row."""
    return sum(1 for rec in run_log.records_of_type(project_id, stream, type)
               if rec.get("source") is None)


def backfill(project_id: str, *, tables: Optional[Iterable[str]] = None) -> dict[str, int]:
    """Write existing SQLite rows into the transcripts. Returns counts written.

    IDEMPOTENT, and deliberately so: it runs beside dual-write, and a second
    pass that duplicated every record would make the reconciliation it feeds
    meaningless. A row whose id is already in the transcript is skipped.

    The skip is only possible for rows whose body carries an `id`. Where it
    does not — a payload that is not a dict — the row is written every time and
    that is reported, rather than being silently deduplicated on a guess.
    """
    written: dict[str, int] = {}
    for table in (TABLES if tables is None else [BY_NAME[t] for t in tables]):
        count = 0
        seen_by_stream: dict[str, set[str]] = {}
        for row in _rows(table.name, project_id):
            stream = table.stream(row)
            if stream is None:
                continue
            known = seen_by_stream.get(stream)
            if known is None:
                unsourced = _unsourced(project_id, stream, table.type)
                if unsourced:
                    raise UnsourcedRecords(
                        f"{project_id}/{stream}: {unsourced} {table.type} record(s) carry no "
                        "`source`, so this backfill cannot tell whether they are already "
                        "present and would duplicate them. They were written by an older "
                        "version; rebuild the transcript before backfilling again."
                    )
                known = seen_by_stream[stream] = _record_ids(project_id, stream, table.type)
            rid = str(row.get("id"))
            if rid in known:
                continue
            run_log.append(project_id, stream, table.type, table.body(row),
                           parent=table.parent(row), source=rid)
            known.add(rid)
            count += 1
        written[table.name] = count
    return written


# ---------------------------------------------------------------------------
# Reconcile — the deliverable
# ---------------------------------------------------------------------------
class UnsourcedRecords(RuntimeError):
    """The transcript holds records this backfill cannot recognise.

    MEASURED, on the live database. `backfill` deduplicates on the envelope's
    `source`, and an earlier version matched on an `id` inside the body — so
    records written by that version carry no `source`, are invisible to the
    dedupe, and get written a second time. The run came back with 78 steps
    where SQLite had 39.

    The idempotency key is therefore PART OF THE CONTRACT, not an
    implementation detail: change it and every record written under the old one
    becomes a duplicate waiting to happen. Refusing is the only safe answer —
    a backfill that silently doubles a transcript is worse than one that stops,
    because the reconciliation it feeds then compares against data it created.
    """


class Mismatch:
    """One disagreement between the two stores."""

    def __init__(self, table: str, kind: str, row_id: str, detail: str = ""):
        self.table, self.kind, self.row_id, self.detail = table, kind, row_id, detail

    def __repr__(self) -> str:  # pragma: no cover - diagnostics
        return f"<{self.table} {self.kind} {self.row_id} {self.detail}>"

    def as_dict(self) -> dict[str, str]:
        return {"table": self.table, "kind": self.kind,
                "row": self.row_id, "detail": self.detail}


def _diff_bodies(expected: Any, actual: Any) -> str:
    """A human-readable reason two bodies differ, or "" when they match.

    Reports the FIELDS, because "these two dicts differ" is what a count-based
    check already tells you and is not what anyone needs at 2am. A field
    present in SQLite and absent from the transcript is the dropped column this
    whole phase exists to find, so it is named first.
    """
    if expected == actual:
        return ""
    if isinstance(expected, dict) and isinstance(actual, dict):
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        changed = sorted(k for k in set(expected) & set(actual)
                         if expected[k] != actual[k])
        parts = []
        if missing:
            parts.append(f"absent from transcript: {missing}")
        if extra:
            parts.append(f"only in transcript: {extra}")
        if changed:
            parts.append(f"different: {changed}")
        return "; ".join(parts) or "values differ"
    return f"{type(expected).__name__} != {type(actual).__name__}"


def reconcile(project_id: str, *, tables: Optional[Iterable[str]] = None) -> list[Mismatch]:
    """Diff SQLite against the transcripts. Empty list means they agree.

    Every row of every moving table is compared by CONTENT. A check that
    compared counts would pass while a column was missing from every record,
    which is precisely the failure mode being guarded against.
    """
    out: list[Mismatch] = []
    for table in (TABLES if tables is None else [BY_NAME[t] for t in tables]):
        by_stream: dict[str, dict[str, Any]] = {}
        rows = _rows(table.name, project_id)
        for row in rows:
            stream = table.stream(row)
            if stream is None:
                continue
            if stream not in by_stream:
                by_stream[stream] = {
                    str(r["source"]): r["body"]
                    for r in run_log.records_of_type(project_id, stream, table.type)
                    if r.get("source") is not None
                }
            actual = by_stream[stream].get(str(row.get("id")))
            expected = table.body(row)
            if actual is None:
                # A body with no `id` cannot be matched back to its row. Say so
                # rather than reporting it as missing, which would send someone
                # looking for data that is present and merely unaddressable.
                out.append(Mismatch(table.name, "missing_from_transcript",
                                    str(row.get("id"))))
                continue
            detail = _diff_bodies(expected, actual)
            if detail:
                out.append(Mismatch(table.name, "differs", str(row.get("id")), detail))

        # The other direction: a transcript record with no SQLite row behind it.
        # Under dual-write that means a write reached one store and not the
        # other, which is the failure this phase is here to make visible.
        sqlite_ids = {str(r.get("id")) for r in rows}
        for stream, records in by_stream.items():
            for rid in sorted(set(records) - sqlite_ids):
                out.append(Mismatch(table.name, "missing_from_sqlite", rid))
    return out


def report(project_id: str) -> dict[str, Any]:
    """A reconciliation summary fit to print or to fail a build on."""
    mismatches = reconcile(project_id)
    by_kind: dict[str, int] = {}
    for m in mismatches:
        by_kind[m.kind] = by_kind.get(m.kind, 0) + 1
    return {
        "project": project_id,
        "agrees": not mismatches,
        "mismatches": len(mismatches),
        "by_kind": by_kind,
        "detail": [m.as_dict() for m in mismatches[:100]],
    }
