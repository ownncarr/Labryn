"""Phase 5: the reads come from the transcripts, and must not change.

Writes still go to BOTH stores, which is what makes this the last reversible
point — if a read path is wrong, clear the flag and nothing has been lost.

The only question worth asking in this phase is PARITY: does a reader return
the identical value from either store? So the tests are all the same shape —
populate once, read twice, compare. A reader that is merely "close" is a reader
that will surface as a UI rendering something subtly different after a flag
flip, with no error anywhere to point at it.

The harness below is meant to be extended: every reader that flips gets one
`assert_parity` line, and the day one of them disagrees the diff names it.
"""
import uuid

import pytest

from app import store


class Workspace:
    def __init__(self, pid, run):
        self.pid, self.run = pid, run


@pytest.fixture()
def ws(tmp_path, monkeypatch) -> Workspace:
    """Both stores written, reads defaulting to SQLite."""
    from app.config import settings
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    # `init_db()` creates the schema ONCE PER PROCESS, so a later test with a
    # fresh tmp_path finds no `.labrynn` directory and cannot open a database.
    monkeypatch.setattr(store, "_INITIALISED", False)
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", True)
    monkeypatch.setattr(store, "READ_FROM_JSONL", False)
    tag = uuid.uuid4().hex[:8]
    pid = f"proj-parity-{tag}"
    store.upsert_project(pid, name="parity")
    run = f"run-{tag}"
    store.create_run(run, pid, "why did churn rise?")
    return Workspace(pid, run)


def assert_parity(monkeypatch, read, *, label: str):
    """Read with SQLite, read with JSONL, require the same answer."""
    monkeypatch.setattr(store, "READ_FROM_JSONL", False)
    from_sqlite = read()
    monkeypatch.setattr(store, "READ_FROM_JSONL", True)
    from_jsonl = read()
    assert from_jsonl == from_sqlite, (
        f"{label}: the two stores disagree.\n"
        f"  sqlite: {from_sqlite!r}\n"
        f"  jsonl : {from_jsonl!r}"
    )
    return from_sqlite


# ----------------------------------------------------------------------
# THE FLAGS
# ----------------------------------------------------------------------
def test_reads_default_to_sqlite():
    assert store.READ_FROM_JSONL is False
    assert store.read_jsonl() is False


def test_reading_jsonl_requires_having_written_it(monkeypatch):
    """A process reading transcripts it never wrote would report every
    workspace as empty — indistinguishable, to a user, from lost work."""
    monkeypatch.setattr(store, "READ_FROM_JSONL", True)
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", False)
    assert store.read_jsonl() is False
    monkeypatch.setattr(store, "MIRROR_TO_JSONL", True)
    assert store.read_jsonl() is True


# ----------------------------------------------------------------------
# PARITY, one reader per test
# ----------------------------------------------------------------------
def test_run_steps_parity(ws, monkeypatch):
    for i in range(4):
        store.append_step(ws.run, ws.pid, i, {"id": f"s{i}", "title": f"t{i}", "ok": True})
    got = assert_parity(monkeypatch, lambda: store.run_steps(ws.run), label="run_steps")
    assert [s["id"] for s in got] == ["s0", "s1", "s2", "s3"], "execution order lost"


def test_run_steps_parity_when_empty(ws, monkeypatch):
    """An empty run and an unreadable one must not look alike in either store."""
    assert_parity(monkeypatch, lambda: store.run_steps(ws.run), label="run_steps (empty)")


def test_socratic_journal_parity(ws, monkeypatch):
    for i in range(5):
        store.save_socratic(ws.pid, "framing", {"i": i, "note": f"n{i}"})
    got = assert_parity(monkeypatch,
                        lambda: store.socratic_journal(ws.pid, "framing"),
                        label="socratic_journal")
    assert [e["i"] for e in got] == [0, 1, 2, 3, 4], "journal order lost"


def test_socratic_journal_is_scoped_by_kind(ws, monkeypatch):
    """Two kinds share one stream in JSONL and one table in SQLite. A reader
    that forgot to filter would return the other kind's entries — and would
    still 'agree' with a SQLite reader that made the same mistake, so the
    content is asserted too."""
    store.save_socratic(ws.pid, "framing", {"which": "framing"})
    store.save_socratic(ws.pid, "other", {"which": "other"})
    got = assert_parity(monkeypatch,
                        lambda: store.socratic_journal(ws.pid, "framing"),
                        label="socratic_journal (kind-scoped)")
    assert [e["which"] for e in got] == ["framing"]


def test_socratic_payload_with_its_own_id_survives(ws, monkeypatch):
    """The shape that broke Phase 4. `program.py` writes entries whose payload
    carries an `id` of its own, and it must come back untouched."""
    store.save_socratic(ws.pid, "program", {"id": "pe-abc123", "key": "h1"})
    got = assert_parity(monkeypatch,
                        lambda: store.socratic_journal(ws.pid, "program"),
                        label="socratic_journal (payload id)")
    assert got == [{"id": "pe-abc123", "key": "h1"}]


def test_latest_socratic_parity(ws, monkeypatch):
    for i in range(4):
        store.save_socratic(ws.pid, "framing", {"i": i})
    got = assert_parity(monkeypatch,
                        lambda: store.latest_socratic(ws.pid, "framing"),
                        label="latest_socratic")
    assert got["i"] == 3, "the latest entry is not the last one written"


def test_latest_socratic_parity_when_absent(ws, monkeypatch):
    got = assert_parity(monkeypatch,
                        lambda: store.latest_socratic(ws.pid, "nothing-here"),
                        label="latest_socratic (absent)")
    assert got is None


def test_latest_and_journal_agree_about_order(ws, monkeypatch):
    """Two implementations of "which came last" is how they come to disagree,
    which is why `latest_socratic` is derived from the journal under JSONL
    rather than querying separately."""
    monkeypatch.setattr(store, "READ_FROM_JSONL", True)
    for i in range(6):
        store.save_socratic(ws.pid, "framing", {"i": i})
    assert store.latest_socratic(ws.pid, "framing") == \
        store.socratic_journal(ws.pid, "framing")[-1]


# ----------------------------------------------------------------------
# THE HARNESS ITSELF
# ----------------------------------------------------------------------
def test_the_parity_check_can_fail(ws, monkeypatch):
    """NON-VACUITY. A harness that always passes would greenlight every
    remaining reader in this phase without reading one of them."""
    store.append_step(ws.run, ws.pid, 0, {"id": "s0"})

    calls = {"n": 0}

    def divergent():
        calls["n"] += 1
        return ["sqlite"] if calls["n"] == 1 else ["jsonl"]

    with pytest.raises(AssertionError, match="disagree"):
        assert_parity(monkeypatch, divergent, label="deliberately broken")


def test_project_steps_parity(ws, monkeypatch):
    """Spans every run in the project, so this is a gather across transcripts
    rather than one file."""
    for i in range(3):
        store.append_step(ws.run, ws.pid, i, {"id": f"s{i}", "seq": i})
    got = assert_parity(monkeypatch, lambda: store.project_steps(ws.pid),
                        label="project_steps")
    assert [s["id"] for s in got] == ["s0", "s1", "s2"]


def test_project_steps_parity_across_two_runs(ws, monkeypatch):
    """`seq` restarts at 0 per run, so a two-run project interleaves. That is
    pre-existing SQLite behaviour and parity means reproducing it, not quietly
    improving it — a reader that 'fixed' the order would disagree with the
    store it is replacing."""
    second = ws.run + "-b"
    store.create_run(second, ws.pid, "second")
    store.append_step(ws.run, ws.pid, 0, {"id": "a0", "seq": 0})
    store.append_step(second, ws.pid, 0, {"id": "b0", "seq": 0})
    store.append_step(ws.run, ws.pid, 1, {"id": "a1", "seq": 1})
    assert_parity(monkeypatch, lambda: store.project_steps(ws.pid),
                  label="project_steps (two runs)")


def test_project_hypotheses_parity(ws, monkeypatch):
    store.save_hypotheses(ws.run, ws.pid, [
        {"id": "h1", "claim": "a"}, {"id": "h2", "claim": "b"}])
    got = assert_parity(monkeypatch, lambda: store.project_hypotheses(ws.pid),
                        label="project_hypotheses")
    assert sorted(h["id"] for h in got) == ["h1", "h2"]
