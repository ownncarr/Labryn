"""Phase 3: dual-write, SQLite authoritative.

Every write to a table on the MOVE list also appends to the JSONL transcript.
Reads do not move — this phase exists so the encoding problems (datetimes,
NULL vs absent, the JSON columns already stored as text) surface while nothing
depends on the answer, which is what makes it the phase where breakage is free.

The property that matters more than any other is tested first: **a mirror
failure costs the mirror and nothing else.** A dual-write that can take down
the authoritative write is strictly worse than not dual-writing — it adds a new
way to lose data to a migration whose entire purpose is not losing data.
"""
import uuid

import pytest

from app import store
from app.engines import run_log as rl


class Workspace:
    """A project, its runs, and nothing shared with any other test."""

    def __init__(self, pid: str, run: str, prun: str):
        self.pid, self.run, self.prun = pid, run, prun


@pytest.fixture()
def ws(tmp_path, monkeypatch) -> Workspace:
    """Mirror ON, workspace isolated, project AND run ids unique.

    Two isolation rules, both learned the hard way:

    `connect()` resolves `db_path()` at call time, so patching a module
    attribute isolates no database — rows accumulate in the shared store, and a
    test that passes alone fails in the suite.

    And `create_run` refuses a run id already owned by another project, which
    is a correct guard ("reusing it would destroy that project's models") — so
    fixed run ids under unique project ids collide on the second test.
    """
    from app.config import settings
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    # `init_db()` creates the schema ONCE PER PROCESS, so a later test with a
    # fresh tmp_path finds no `.labrynn` directory and cannot open a database.
    monkeypatch.setattr(store, "_INITIALISED", False)
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", True)
    tag = uuid.uuid4().hex[:8]
    pid = f"proj-mirror-{tag}"
    store.upsert_project(pid, name="mirror")
    # `steps.run_id` is a real foreign key to `runs`, so the run must exist
    # first — which is exactly the referential integrity the plan flags as
    # disappearing under JSONL, met head-on rather than fixtured around.
    run, prun = f"run-{tag}", f"prun-{tag}"
    for r in (run, prun):
        store.create_run(r, pid, "why did churn rise?")
    return Workspace(pid, run, prun)


# ----------------------------------------------------------------------
# THE PROPERTY THAT MATTERS
# ----------------------------------------------------------------------
def test_a_broken_mirror_does_not_break_the_write(ws, monkeypatch):
    """SQLite is authoritative for the whole of this phase. If the transcript
    cannot be written — full disk, locked file, a bug in `run_log` — the step
    must still be saved."""
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(rl, "append", boom)

    store.append_step(ws.run, ws.pid, 0, {"id": "s0", "title": "profile_dataset"})

    got = store.run_steps(ws.run) if hasattr(store, "run_steps") else None
    assert got is None or len(got) == 1
    # The authoritative read path is what proves it landed.
    with store.connect() as conn:
        n = conn.execute("SELECT COUNT(*) c FROM steps WHERE run_id = ?",
                         (ws.run,)).fetchone()["c"]
    assert n == 1, "a mirror failure took down the authoritative write"


def test_the_mirror_is_off_by_default():
    """Dual-write is a PHASE, not a feature. Leaving it on by accident is how a
    half-migrated workspace ends up on a user's disk."""
    assert store.MIRROR_TO_JSONL is False


def test_nothing_is_written_when_it_is_off(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    # `init_db()` creates the schema ONCE PER PROCESS, so a later test with a
    # fresh tmp_path finds no `.labrynn` directory and cannot open a database.
    monkeypatch.setattr(store, "_INITIALISED", False)
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", False)
    pid = f"proj-off-{uuid.uuid4().hex[:8]}"
    store.upsert_project(pid, name="off")
    store.create_run("run-off", pid, "o")
    store.append_step("run-off", pid, 0, {"id": "s0"})
    assert rl.read_run(pid, "run-off") == []


# ----------------------------------------------------------------------
# EVERY MOVING TABLE REACHES THE TRANSCRIPT
# ----------------------------------------------------------------------
def test_a_step_is_mirrored(ws):
    store.append_step(ws.run, ws.pid, 0, {"id": "s0", "title": "profile_dataset"})
    recs = rl.records_of_type(ws.pid, ws.run, "step")
    assert len(recs) == 1 and recs[0]["body"]["title"] == "profile_dataset"


def test_a_finding_is_mirrored(ws):
    store.save_finding(ws.run, ws.pid, {"id": "f0", "title": "churn rises with tickets"})
    assert rl.records_of_type(ws.pid, ws.run, "finding")[0]["body"]["id"] == "f0"


def test_each_hypothesis_gets_its_own_record(ws):
    """One record each, not one for the batch. The transcript records what
    happened, and "five hypotheses were saved" is not a record of five
    hypotheses."""
    store.save_hypotheses(ws.run, ws.pid, [
        {"id": "h1", "claim": "a"}, {"id": "h2", "claim": "b"}, {"id": "h3", "claim": "c"},
    ])
    assert len(rl.records_of_type(ws.pid, ws.run, "hypothesis")) == 3


def test_a_message_goes_to_the_project_stream(ws):
    """`messages` belongs to a PROJECT, not a run. Filing it under an invented
    run id would make the transcript lie about what produced it."""
    store.append_message(ws.pid, "user", "why did churn rise?")
    recs = rl.records_of_type(ws.pid, store.PROJECT_STREAM, "message")
    assert len(recs) == 1 and recs[0]["body"]["role"] == "user"


def test_a_socratic_entry_goes_to_the_project_stream(ws):
    store.save_socratic(ws.pid, "framing", {"a": 1})
    recs = rl.records_of_type(ws.pid, store.PROJECT_STREAM, "socratic")
    assert recs and recs[0]["body"]["kind"] == "framing"


def test_a_gate_result_is_chained_to_its_finding(ws):
    """A verdict read without the claim it was rendered on is not evidence of
    anything, which is what `parent` is for."""
    store.save_finding(ws.run, ws.pid, {"id": "f0", "title": "t"})
    store.save_gate_result(ws.pid, "f0", {"safe": False, "blocking_count": 2})
    rec = rl.records_of_type(ws.pid, store.PROJECT_STREAM, "gate_result")[0]
    assert rec["parent"] == "f0"


def test_a_plan_is_mirrored(ws):
    store.save_plan(ws.pid, {"steps": [{"action": "profile_dataset"}]}, run_id=ws.run)
    assert rl.records_of_type(ws.pid, ws.run, "plan")


def test_a_pipeline_run_is_mirrored(ws):
    store.save_pipeline_run(ws.prun, "pipe-1", ws.pid, {"status": "ok"})
    rec = rl.records_of_type(ws.pid, ws.prun, "pipeline_run")[0]
    assert rec["body"]["pipeline_id"] == "pipe-1"


# ----------------------------------------------------------------------
# WHAT PHASE 4 WILL RECONCILE
# ----------------------------------------------------------------------
def test_the_transcript_preserves_order(ws):
    for i in range(5):
        store.append_step(ws.run, ws.pid, i, {"id": f"s{i}", "n": i})
    recs = rl.records_of_type(ws.pid, ws.run, "step")
    assert [r["body"]["n"] for r in recs] == [0, 1, 2, 3, 4]
    assert [r["seq"] for r in recs] == [0, 1, 2, 3, 4]


def test_the_index_counts_what_was_mirrored(ws):
    """The listing path reads this and never opens a transcript."""
    store.append_step(ws.run, ws.pid, 0, {"id": "s0"})
    store.append_step(ws.run, ws.pid, 1, {"id": "s1"})
    store.save_finding(ws.run, ws.pid, {"id": "f0"})
    assert rl.read_index(ws.pid)[ws.run]["types"] == {"step": 2, "finding": 1}


def test_a_payload_that_json_cannot_hold_still_reaches_sqlite(ws):
    """The encoding problems this phase exists to surface. `default=str` makes
    the mirror total, but if it ever does not, the authoritative write is what
    must survive."""
    import datetime
    store.append_step(ws.run, ws.pid, 0,
                      {"id": "s0", "when": datetime.datetime.now()})
    with store.connect() as conn:
        n = conn.execute("SELECT COUNT(*) c FROM steps WHERE run_id = ?",
                         (ws.run,)).fetchone()["c"]
    assert n == 1
