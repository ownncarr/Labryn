"""The JSONL record contract.

Phase 2 of the SQLite->JSONL plan: the layout and the record, before anything
depends on them. These tests pin the properties the later phases assume, which
is the whole reason to write this phase separately — Phase 3 dual-writes
against this contract, and a contract discovered to be wrong at that point is
discovered while two storage layers disagree.

The risks the plan priced, and where each is tested here:

  interleaved partial lines   -> test_concurrent_appends_do_not_tear
  a listing that scans files  -> test_a_listing_never_opens_a_transcript
  the index drifting          -> test_the_index_is_reconstructible
  a torn last line on crash   -> test_a_half_written_last_line_costs_one_record
"""
import json
import threading

import pytest

from app.engines import run_log as rl


@pytest.fixture()
def pid(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    return "proj-runlog"


# ----------------------------------------------------------------------
# THE RECORD
# ----------------------------------------------------------------------
def test_a_record_is_self_describing(pid):
    """A line pulled out by grep, a crash dump or a log shipper still says what
    it is and what it belongs to. That is what the repeated fields buy."""
    rec = rl.append(pid, "run-1", "step", {"tool": "profile_dataset"})
    for field in ("labrynn", "seq", "id", "type", "project", "run", "parent", "at", "body"):
        assert field in rec, field
    assert rec["project"] == pid and rec["run"] == "run-1"


def test_it_is_one_json_object_per_line(pid):
    for i in range(3):
        rl.append(pid, "run-1", "step", {"i": i})
    text = rl.run_path(pid, "run-1").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    assert len(lines) == 3
    assert [json.loads(ln)["body"]["i"] for ln in lines] == [0, 1, 2]


def test_seq_is_monotonic(pid):
    seqs = [rl.append(pid, "run-1", "step", {}) ["seq"] for _ in range(5)]
    assert seqs == [0, 1, 2, 3, 4]


def test_seq_continues_after_a_restart(pid, monkeypatch):
    """Derived from the file, not from memory. A process that restarts
    mid-investigation must not write a second record 0 — two records with the
    same seq is a transcript that cannot be ordered."""
    rl.append(pid, "run-1", "step", {})
    rl.append(pid, "run-1", "step", {})
    # Simulate a fresh process: nothing cached, the file is all there is.
    monkeypatch.setattr(rl, "_LOCKS", {})
    assert rl.append(pid, "run-1", "step", {})["seq"] == 2


def test_parent_chains_records(pid):
    """A transcript reconstructs a tree, not a flat list."""
    root = rl.append(pid, "run-1", "step", {"n": "root"})
    child = rl.append(pid, "run-1", "gate_result", {"n": "child"}, parent=root["id"])
    assert child["parent"] == root["id"]


def test_an_unknown_type_is_refused(pid):
    """Closed on purpose: an unknown type is a typo or a table nobody decided
    to move, and both should fail here rather than land in a transcript."""
    with pytest.raises(rl.RunLogError, match="unknown record type"):
        rl.append(pid, "run-1", "sptes", {})


@pytest.mark.parametrize("bad", ["", "../escape", "a/b", "a\\b", ".", ".."])
def test_a_run_id_cannot_escape_the_project(pid, bad):
    """These become filenames. Joining an unchecked one writes wherever the
    caller likes — the same class the dataset uploader was hardened against."""
    with pytest.raises(rl.RunLogError):
        rl.append(pid, bad, "step", {})


def test_every_moving_table_has_a_type():
    """The type set and the migration's MOVE list must agree; a table that
    moves with nowhere to land is found here, not in Phase 3."""
    from tests.test_storage_seam import MOVING
    singular = {"steps": "step", "messages": "message", "socratic": "socratic",
                "gate_results": "gate_result", "pipeline_runs": "pipeline_run",
                "plans": "plan", "findings": "finding", "hypotheses": "hypothesis"}
    assert {singular[t] for t in MOVING} == set(rl.TYPES)


# ----------------------------------------------------------------------
# READING, INCLUDING BADLY
# ----------------------------------------------------------------------
def test_round_trip(pid):
    rl.append(pid, "run-1", "message", {"role": "user", "content": "hi"})
    got = rl.read_run(pid, "run-1")
    assert len(got) == 1 and got[0]["body"]["content"] == "hi"


def test_a_missing_run_reads_as_empty_not_an_error(pid):
    assert rl.read_run(pid, "never-existed") == []


def test_a_half_written_last_line_costs_one_record(pid):
    """THE CRASH CASE. A transcript is appended to by a live process, so the
    line that is half there is exactly the last one. Refusing to read the other
    200 because of it makes a power cut catastrophic instead of untidy."""
    for i in range(4):
        rl.append(pid, "run-1", "step", {"i": i})
    path = rl.run_path(pid, "run-1")
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"labrynn": 1, "seq": 4, "type": "ste')
    got = rl.read_run(pid, "run-1")
    assert [r["body"]["i"] for r in got] == [0, 1, 2, 3]


def test_a_line_that_is_not_a_record_is_skipped(pid):
    rl.append(pid, "run-1", "step", {"i": 0})
    with rl.run_path(pid, "run-1").open("a", encoding="utf-8") as fh:
        fh.write('["not", "a", "record"]\n')
    assert len(rl.read_run(pid, "run-1")) == 1


def test_records_of_type_filters(pid):
    rl.append(pid, "run-1", "step", {})
    rl.append(pid, "run-1", "finding", {})
    rl.append(pid, "run-1", "step", {})
    assert len(rl.records_of_type(pid, "run-1", "step")) == 2


# ----------------------------------------------------------------------
# CONCURRENCY — the risk the plan called out as unrecoverable
# ----------------------------------------------------------------------
def test_concurrent_appends_do_not_tear(pid):
    """SQLite serialises writers; a file does not. FastAPI runs sync work in a
    thread pool, so two requests can append to one run in the same moment, and
    a torn line has no transaction to roll back and no way to tell which half
    belonged to which record."""
    errors: list[Exception] = []

    def writer(n: int):
        try:
            for i in range(20):
                rl.append(pid, "run-hot", "step", {"w": n, "i": i})
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, errors
    lines = [ln for ln in rl.run_path(pid, "run-hot").read_text(
        encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 120
    for ln in lines:
        json.loads(ln)                      # every line parses: nothing tore
    seqs = sorted(json.loads(ln)["seq"] for ln in lines)
    assert seqs == list(range(120)), "seq collided under concurrent append"


# ----------------------------------------------------------------------
# THE INDEX — the reason the listing path does not regress
# ----------------------------------------------------------------------
def test_a_listing_never_opens_a_transcript(pid, monkeypatch):
    """`GET /api/projects` once reached 1.5 MB and 7.7 s and starved the
    welcome page. Directory-scanning transcripts to render a row is that
    failure with a new cause, so a listing must read only the index."""
    for r in range(3):
        for i in range(5):
            rl.append(pid, f"run-{r}", "step", {"i": i})

    def forbidden(*a, **k):  # pragma: no cover - the assertion is that it is unused
        raise AssertionError("a listing opened a transcript")

    monkeypatch.setattr(rl, "read_run", forbidden)
    rows = rl.runs(pid)
    assert len(rows) == 3
    assert all(row["records"] == 5 for row in rows)


def test_the_index_counts_by_type(pid):
    rl.append(pid, "run-1", "step", {})
    rl.append(pid, "run-1", "step", {})
    rl.append(pid, "run-1", "finding", {})
    assert rl.read_index(pid)["run-1"]["types"] == {"step": 2, "finding": 1}


def test_the_index_is_reconstructible(pid):
    """The index is a CACHE and the transcripts are the truth. If it cannot be
    rebuilt, a corrupt index is lost data rather than a slow morning — and this
    is also what Phase 4's reconciliation runs."""
    for i in range(4):
        rl.append(pid, "run-1", "step", {"i": i})
    before = rl.read_index(pid)
    rl.index_path(pid).unlink()
    assert rl.read_index(pid) == {}
    assert rl.rebuild_index(pid)["run-1"]["records"] == before["run-1"]["records"]


def test_a_corrupt_index_reads_as_empty_rather_than_raising(pid):
    rl.append(pid, "run-1", "step", {})
    rl.index_path(pid).write_text("{ truncated", encoding="utf-8")
    assert rl.read_index(pid) == {}
    # And is recoverable without touching the transcripts.
    assert rl.rebuild_index(pid)["run-1"]["records"] == 1


def test_no_temp_files_survive_an_index_write(pid):
    rl.append(pid, "run-1", "step", {})
    assert not list(rl.runs_dir(pid).glob("*.tmp"))


# ----------------------------------------------------------------------
# DELETION — the one thing the migration makes genuinely easier
# ----------------------------------------------------------------------
def test_a_project_deletes_by_removing_its_directory(pid):
    """'If a workspace is deleted, all the generated pipeline and model should
    be deleted too' is currently enforced by code that remembers to cascade.
    Under per-project files it is enforced by removing a directory."""
    import shutil
    rl.append(pid, "run-1", "step", {})
    shutil.rmtree(rl.runs_dir(pid).parent)
    assert rl.read_run(pid, "run-1") == []
    assert rl.runs(pid) == []
