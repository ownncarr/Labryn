"""Phase 4: the backfill, and the diff that is the actual deliverable.

"An export nobody diffed is a migration that silently dropped a column, which
this codebase has already shipped once through a read-side allow-list."

So the tests that matter here are the ones that prove `reconcile` FAILS when it
should. A reconciliation that always returns "they agree" is worse than none:
it is a migration with a rubber stamp on it.
"""
import uuid

import pytest

from app import store
from app.engines import migrate_jsonl as mig, run_log as rl


class Workspace:
    def __init__(self, pid, run, prun):
        self.pid, self.run, self.prun = pid, run, prun


@pytest.fixture()
def ws(tmp_path, monkeypatch) -> Workspace:
    from app.config import settings
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    # `init_db()` creates the schema ONCE PER PROCESS, so a later test with a
    # fresh tmp_path finds no `.labrynn` directory and cannot open a database.
    monkeypatch.setattr(store, "_INITIALISED", False)
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", False)   # backfill, not dual-write
    tag = uuid.uuid4().hex[:8]
    pid = f"proj-mig-{tag}"
    store.upsert_project(pid, name="mig")
    run, prun = f"run-{tag}", f"prun-{tag}"
    for r in (run, prun):
        store.create_run(r, pid, "why did churn rise?")
    return Workspace(pid, run, prun)


def _populate(ws: Workspace) -> None:
    store.append_step(ws.run, ws.pid, 0, {"id": "s0", "title": "profile_dataset"})
    store.append_step(ws.run, ws.pid, 1, {"id": "s1", "title": "test_hypothesis"})
    store.save_finding(ws.run, ws.pid, {"id": "f0", "title": "tickets track churn"})
    store.save_hypotheses(ws.run, ws.pid, [{"id": "h1", "claim": "a"}])
    store.append_message(ws.pid, "user", "why did churn rise?")
    store.save_socratic(ws.pid, "framing", {"a": 1})
    store.save_gate_result(ws.pid, "f0", {"safe": False, "blocking_count": 2})
    store.save_pipeline_run(ws.prun, "pipe-1", ws.pid, {"status": "ok"})


# ----------------------------------------------------------------------
# THE DIFF MUST FAIL WHEN IT SHOULD. These come first.
# ----------------------------------------------------------------------
def test_a_dropped_field_is_caught(ws):
    """THE FAILURE THIS PHASE EXISTS FOR. A count-based check agrees
    enthusiastically while a column is missing from every record."""
    _populate(ws)
    mig.backfill(ws.pid)
    assert mig.reconcile(ws.pid) == []

    # Rewrite one transcript record without a field the row has.
    path = rl.run_path(ws.pid, ws.run)
    lines = path.read_text(encoding="utf-8").splitlines()
    import json
    out = []
    for ln in lines:
        rec = json.loads(ln)
        if rec["type"] == "step" and rec["body"].get("id") == "s0":
            rec["body"].pop("title")
        out.append(json.dumps(rec))
    path.write_text("\n".join(out) + "\n", encoding="utf-8")

    bad = mig.reconcile(ws.pid)
    assert len(bad) == 1
    assert bad[0].kind == "differs"
    assert "absent from transcript" in bad[0].detail
    assert "title" in bad[0].detail


def test_a_changed_value_is_caught(ws):
    _populate(ws)
    mig.backfill(ws.pid)
    import json
    path = rl.run_path(ws.pid, ws.run)
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(ln)
        if rec["type"] == "finding":
            rec["body"]["title"] = "something else entirely"
        out.append(json.dumps(rec))
    path.write_text("\n".join(out) + "\n", encoding="utf-8")

    bad = mig.reconcile(ws.pid)
    assert [m.kind for m in bad] == ["differs"]
    assert "different" in bad[0].detail


def test_a_row_missing_from_the_transcript_is_caught(ws):
    """Backfill a subset, then reconcile everything."""
    _populate(ws)
    mig.backfill(ws.pid, tables=["steps"])
    bad = mig.reconcile(ws.pid)
    kinds = {m.kind for m in bad}
    assert kinds == {"missing_from_transcript"}
    assert {m.table for m in bad} >= {"findings", "messages", "socratic"}


def test_a_record_with_no_sqlite_row_is_caught(ws):
    """The other direction. Under dual-write this means a write reached one
    store and not the other."""
    _populate(ws)
    mig.backfill(ws.pid)
    # `source` is what reconcile matches on, so a stray record must carry one
    # to be reported as orphaned rather than ignored as unaddressable.
    rl.append(ws.pid, ws.run, "step", {"id": "ghost", "title": "never happened"},
              source="ghost")
    bad = mig.reconcile(ws.pid)
    assert [(m.kind, m.row_id) for m in bad] == [("missing_from_sqlite", "ghost")]


def test_reconcile_is_not_vacuous_on_an_empty_project(ws):
    """An empty project agreeing proves nothing, so this pins that a POPULATED
    one is actually being compared rather than skipped."""
    assert mig.reconcile(ws.pid) == []
    _populate(ws)
    assert mig.reconcile(ws.pid), "a populated project with no transcript must disagree"


# ----------------------------------------------------------------------
# THE BACKFILL
# ----------------------------------------------------------------------
def test_backfill_then_reconcile_agrees(ws):
    _populate(ws)
    written = mig.backfill(ws.pid)
    assert written["steps"] == 2 and written["findings"] == 1
    assert mig.reconcile(ws.pid) == [], mig.report(ws.pid)


def test_backfill_is_idempotent(ws):
    """It runs beside dual-write. A second pass that duplicated every record
    would make the reconciliation it feeds meaningless."""
    _populate(ws)
    first = mig.backfill(ws.pid)
    second = mig.backfill(ws.pid)
    assert sum(second.values()) == 0, f"second pass rewrote rows: {second}"
    assert sum(first.values()) > 0
    assert mig.reconcile(ws.pid) == []


def test_backfill_after_dual_write_does_not_duplicate(ws, monkeypatch):
    """The realistic order: the mirror has been on for some rows, and backfill
    then fills in the history behind them."""
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", True)
    store.append_step(ws.run, ws.pid, 0, {"id": "live", "title": "mirrored"})
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", False)
    store.append_step(ws.run, ws.pid, 1, {"id": "old", "title": "not mirrored"})

    mig.backfill(ws.pid, tables=["steps"])
    steps = rl.records_of_type(ws.pid, ws.run, "step")
    assert sorted(r["body"]["id"] for r in steps) == ["live", "old"]


def test_every_moving_table_has_an_adapter():
    """A table on the MOVE list with no adapter is a table the backfill
    silently ignores — data that never arrives, reported as success."""
    from tests.test_storage_seam import MOVING
    assert {t.name for t in mig.TABLES} == set(MOVING)


# ----------------------------------------------------------------------
# THE DRIFT GUARD between the writer and the backfill
# ----------------------------------------------------------------------
@pytest.mark.parametrize("table", [t.name for t in mig.TABLES])
def test_the_backfill_shape_matches_what_the_mirror_writes(ws, monkeypatch, table):
    """Two places build a record body: the inline dict at each `store._mirror`
    call site, and `Table.body` here. Nothing structurally forces them to
    agree, so this asserts it per table against the LIVE mirror — because a
    builder that drifts reports a difference on every row, and someone will
    conclude the reconciler is broken rather than the writer.
    """
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", True)
    _populate(ws)                      # written by the mirror
    mismatches = [m for m in mig.reconcile(ws.pid, tables=[table])]
    assert mismatches == [], (
        f"`{table}`: the mirror and the backfill disagree about the record "
        f"body — {[m.as_dict() for m in mismatches]}"
    )


def test_the_report_is_fit_to_fail_a_build_on(ws):
    _populate(ws)
    assert mig.report(ws.pid)["agrees"] is False
    mig.backfill(ws.pid)
    r = mig.report(ws.pid)
    assert r["agrees"] is True and r["mismatches"] == 0


# ----------------------------------------------------------------------
# THE IDEMPOTENCY KEY IS PART OF THE CONTRACT
# ----------------------------------------------------------------------
def test_backfill_refuses_a_transcript_it_cannot_recognise(ws):
    """MEASURED on the live database. `backfill` dedupes on the envelope's
    `source`; an earlier version matched on an `id` inside the body. Records
    written by that version carry no `source`, are invisible to the dedupe, and
    were written a second time — the run came back with 78 steps where SQLite
    had 39.

    Refusing is the only safe answer. A backfill that silently doubles a
    transcript is worse than one that stops, because the reconciliation it
    feeds then compares against data it created itself.
    """
    _populate(ws)
    # A record in the old shape: no `source`.
    rl.append(ws.pid, ws.run, "step", {"id": "s0", "title": "profile_dataset"})

    with pytest.raises(mig.UnsourcedRecords, match="carry no"):
        mig.backfill(ws.pid, tables=["steps"])


def test_the_refusal_says_how_to_recover(ws):
    """A refusal nobody can act on is a dead end — the same rule the gate's
    own refusals follow.

    Populated first: the guard is checked only where backfill would actually
    write, so with no rows there is nothing to duplicate and nothing to refuse.
    """
    _populate(ws)
    rl.append(ws.pid, ws.run, "step", {"id": "x"})
    try:
        mig.backfill(ws.pid, tables=["steps"])
    except mig.UnsourcedRecords as e:
        assert "rebuild the transcript" in str(e)
    else:
        pytest.fail("expected a refusal")


def test_a_sourced_transcript_is_not_refused(ws):
    """NON-VACUITY: the guard must not block the normal path."""
    _populate(ws)
    mig.backfill(ws.pid)
    assert mig.backfill(ws.pid) is not None
