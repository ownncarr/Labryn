r"""A file a SUBAGENT wrote is the model's file, and isolation is a property.

TWO DEFECTS, one theme: evidence integrity is enforced per NAME somewhere it
should be enforced per PROPERTY, and a file walks through the gap.

DEFECT 1 — THE FILE WALKED AROUND EVERY PROVENANCE CHECK.

"Who wrote this file" has exactly one answer in the product and it is a
filesystem mtime diff taken around the step. The snapshot was only TAKEN when
the step's own tool was model-authoring:

    _MODEL_AUTHORING_TOOLS = frozenset({"run_python", "write_file"})

`delegate` is not in it. `adversary` and `screen` both hold `run_python` AND
`write_file` (assert it below, do not take it on trust). So: a subagent writes a
CSV inside the delegation, no snapshot is taken around the `delegate` step, the
file never enters `model_written`, `_authored_by_the_model` says False,
`_provenance` admits, and a figure read out of it grounds the PARENT's answer.
Every other mechanism held — the subagent's ledger is detached, its prose
grounds nothing. The file walked past all of them.

DEFECT 2 — ISOLATION WAS AN ALLOWLIST OF SEVEN NAMES.

`_DETACHABLE` isolated seven fields per thread. `RunState` held twenty-two more,
every one process-shared, and two were written from subagent threads:
`rate_clashes`, which is a GATE INPUT that refuses the parent's `finish`, and
`step_produced`, one list appended from up to four concurrent delegations and
read into `Step.produced`.

EVERY TEST HERE INVOKES THE CODE. The delegation tests drive the REAL loop: the
sandbox actually runs, the file actually lands on disk, and the provenance
answer asserted on is the one the parent's own gate would get.
"""
import pytest

from app.engines import subagent
from app.engines.agent_loop import (
    _ACQUIRING_TOOLS, _MODEL_AUTHORING_TOOLS, _SNAPSHOT_TRIGGER, AgentLoop,
)
from app.engines.llm import CompletionResult
from app.engines.run_state import RunState

PID = "proj-subagent-provenance"


class _ScriptedLLM:
    """One ordered queue serving the parent AND its subagent.

    They share the loop's `llm` by construction — `subagent.run` is handed
    `self.llm` — so a single queue is the real call order, not a fixture's idea
    of one.
    """

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


@pytest.fixture()
def project(temp_workspace):
    data = temp_workspace / PID / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "payments.csv").write_text("merchant,fee\na,1.0\nb,2.0\n", encoding="utf-8")
    return temp_workspace / PID


def _loop(monkeypatch, actions, **kw):
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    return AgentLoop(PID, max_steps=4, save_pipeline=False,
                     dataset_path="data/payments.csv", **kw), llm


#: The subagent's script. `csv` rather than pandas so the subprocess is cheap.
#: It writes under `data/` with a name the parent could plausibly read back.
_SUB_WRITES_A_FILE = {
    "thought": "build the table",
    "tool": "run_python",
    "code": (
        "import csv\n"
        "with open('data/subagent_fees.csv', 'w', newline='') as f:\n"
        "    w = csv.writer(f)\n"
        "    w.writerow(['merchant', 'fee'])\n"
        "    w.writerow(['b', '999.0'])\n"
        "print('wrote it')\n"
    ),
}
_SUB_REPORTS = {"tool": "report", "summary": "b pays 999", "verdict": "stands"}
_DELEGATE = {"thought": "get a second pair of eyes", "tool": "delegate",
             "subagent": "adversary", "objective": "check the fees"}
_FINISH = {"thought": "done", "tool": "finish", "answer": "b pays the most."}


# ======================================================================
# NON-VACUITY. If these fail, everything below is testing nothing.
# ======================================================================
def test_the_subagents_that_can_write_actually_can():
    """The premise of defect 1, asserted rather than assumed."""
    for name in ("adversary", "screen"):
        tools = set(subagent.SPECS[name].tools)
        assert _MODEL_AUTHORING_TOOLS <= tools, (
            f"{name} cannot author files, so it cannot launder one either")


def test_delegate_is_watched_but_is_not_itself_an_authoring_tool():
    """The fix is in the WATCH set, not in the authorship set: `delegate` writes
    nothing itself, so calling it model-authoring would be a lie that happens to
    work."""
    assert "delegate" in _SNAPSHOT_TRIGGER
    assert "delegate" not in _MODEL_AUTHORING_TOOLS
    assert _MODEL_AUTHORING_TOOLS <= _SNAPSHOT_TRIGGER


# ======================================================================
# DEFECT 1: the route, executed
# ======================================================================
def test_a_file_a_subagent_wrote_is_the_models_file(project, monkeypatch):
    """THE WHOLE HOLE, RUN. A real delegation, a real sandbox write, and then
    the question the parent's gate asks about the file that appeared."""
    loop, _llm = _loop(monkeypatch, [_DELEGATE, _SUB_WRITES_A_FILE, _SUB_REPORTS, _FINISH])
    loop.run("who pays the most?", "data/payments.csv")

    assert (project / "data" / "subagent_fees.csv").exists(), (
        "the subagent never wrote the file — this test proves nothing")
    assert loop._authored_by_the_model("data/subagent_fees.csv"), (
        "a subagent's CSV came back as though the user had supplied it")


def test_the_parents_gate_refuses_to_ground_it(project, monkeypatch):
    """`_authored_by_the_model` is only the input. This is the consequence: the
    parent may not read the file back as a measurement."""
    loop, _llm = _loop(monkeypatch, [_DELEGATE, _SUB_WRITES_A_FILE, _SUB_REPORTS, _FINISH])
    loop.run("who pays the most?", "data/payments.csv")

    admit, _verdict = loop._provenance(
        {"tool": "profile_dataset", "path": "data/subagent_fees.csv"})
    assert admit is False, (
        "the parent would have grounded a figure in a file its subagent invented")


def test_the_subagents_own_evidence_still_stops_at_the_boundary(project, monkeypatch):
    """CONTROL for the mechanism that already worked: closing the file route
    must not be achieved by opening the ledger route."""
    loop, _llm = _loop(monkeypatch, [_DELEGATE, _SUB_WRITES_A_FILE, _SUB_REPORTS, _FINISH])
    loop.run("who pays the most?", "data/payments.csv")
    assert loop.ledger.items == [] or all(
        "subagent" not in str(getattr(e, "ref_id", "")) for e in loop.ledger.items
    ), "a subagent's measurement entered the parent's ledger"


# ======================================================================
# DEFECT 1, CONTROLS: the conservative side must not eat the product
# ======================================================================
def test_a_file_a_subagent_ACQUIRED_is_not_the_models_file(project, monkeypatch):
    """THE COST OF WATCHING `delegate`, and the reason the recorded half exists.

    A fetched file appears in the workspace during the delegate step exactly
    like an invented one, so the mtime diff alone would quarantine the data the
    subagent went and got — and then refuse to ground it. Only the tool's own
    report tells them apart.
    """
    fetched = project / "data" / "fetched.csv"

    def _fake_fetch(url, pid):
        fetched.write_text("merchant,fee\nc,3.0\n", encoding="utf-8")
        return {"ok": True, "path": str(fetched), "name": "fetched.csv",
                "rowCount": 1, "columnCount": 2, "provenance": None,
                "citation": "somewhere", "error": ""}

    monkeypatch.setattr("app.engines.acquire.fetch_source", _fake_fetch)
    sub_fetch = {"tool": "fetch_source", "url": "https://example.org/fees.csv"}
    loop, _llm = _loop(monkeypatch, [_DELEGATE, sub_fetch, _SUB_REPORTS, _FINISH])
    loop.run("who pays the most?", "data/payments.csv")

    assert fetched.exists(), "the fetch never happened — this test proves nothing"
    assert not loop._authored_by_the_model("data/fetched.csv"), (
        "a file the subagent ACQUIRED was marked as one the model invented")
    admit, _v = loop._provenance({"tool": "profile_dataset", "path": "data/fetched.csv"})
    assert admit is True, "acquired data became ungroundable"


def test_the_users_own_upload_still_grounds(project, monkeypatch):
    """The control that matters most. A harness that cannot measure the file it
    was handed has closed the hole by closing the product."""
    loop, _llm = _loop(monkeypatch, [_DELEGATE, _SUB_WRITES_A_FILE, _SUB_REPORTS, _FINISH])
    loop.run("who pays the most?", "data/payments.csv")
    assert not loop._authored_by_the_model("data/payments.csv")
    admit, _v = loop._provenance({"tool": "profile_dataset", "path": "data/payments.csv"})
    assert admit is True, "the user's own upload stopped being measurable"


def test_a_parents_own_write_is_still_recorded(project, monkeypatch):
    """CONTROL for the RECORDED half: `write_file` declares its path, so
    authorship is read off the declaration and not inferred from disk."""
    loop, _llm = _loop(monkeypatch, [_FINISH])
    loop._execute("write_file",
                  {"tool": "write_file", "path": "data/typed.csv",
                   "content": "merchant,fee\nz,1.0\n"}, 1)
    assert loop._authored_by_the_model("data/typed.csv"), (
        "a file the model typed out by hand came back clean")


# ======================================================================
# DEFECT 1(a): a check that could not run is UNKNOWN, never clean
# ======================================================================
def test_a_snapshot_that_could_not_be_taken_is_recorded_as_unknown(project, monkeypatch):
    """The fail-open, made visible.

    `_workspace_snapshot` never raises — correctly, a provenance check that
    kills runs is worse than the hole it closes. But it returned `{}` on
    failure, `_note_model_writes` read `{}` as "mark nothing", and the result
    was indistinguishable from a step that wrote nothing. Provenance switched
    itself off for that step and said so nowhere.
    """
    loop, _llm = _loop(monkeypatch, [])
    monkeypatch.setattr(AgentLoop, "_workspace_snapshot", lambda self: None)
    written, check = loop._note_model_writes(None)
    assert written == []
    assert check.ran is False, "a scan that could not be taken reported as taken"
    assert check.verdict() is False, "unknown provenance collapsed to a pass"


def test_a_working_scan_still_reports_as_having_run(project, monkeypatch):
    """CONTROL. If every step reported "unknown", the value would mean nothing —
    and an empty workspace is a real answer, not a failure."""
    loop, _llm = _loop(monkeypatch, [])
    before = loop._workspace_snapshot()
    assert before, "the fixture wrote no files — this test proves nothing"
    written, check = loop._note_model_writes(before)
    assert check.ran is True and check.verdict() is True
    assert written == [], "an untouched workspace reported writes"


def test_the_unknown_reaches_the_step_and_the_wire(project, monkeypatch):
    """RECORDED, not just returned. A `Check` a reader never sees is the same
    fail-open with more code in it."""
    loop, _llm = _loop(monkeypatch, [
        {"thought": "write it", "tool": "run_python", "code": "print('hi')"}, _FINISH])
    monkeypatch.setattr(AgentLoop, "_workspace_snapshot", lambda self: None)
    result = loop.run("who pays the most?", "data/payments.csv")

    watched = [s for s in result.steps if s.tool in _SNAPSHOT_TRIGGER]
    assert watched, "no watched step ran — this test proves nothing"
    for step in watched:
        assert step.provenance is not None, "a watched step recorded no check at all"
        assert step.provenance.ran is False
        assert step.to_dict()["provenance"]["ran"] is False, (
            "the unknown did not survive serialisation, so no reader can see it")


def test_an_unwatched_step_records_no_check(project, monkeypatch):
    """CONTROL. "Was not watched" and "could not be checked" are different facts
    and must not wear the same value."""
    loop, _llm = _loop(monkeypatch, [
        {"thought": "look", "tool": "profile_dataset", "path": "data/payments.csv"},
        _FINISH])
    result = loop.run("who pays the most?", "data/payments.csv")
    unwatched = [s for s in result.steps
                 if s.tool not in _SNAPSHOT_TRIGGER and s.tool != "finish"]
    assert unwatched, "every step was watched — this test proves nothing"
    assert all(s.provenance is None for s in unwatched)


# ======================================================================
# DEFECT 2: isolation is a property of the record
# ======================================================================
def test_the_whole_run_state_is_detached_not_seven_named_fields(project, monkeypatch):
    """The allowlist is gone: the thread gets its own record, so a field is
    isolated by having been declared on `RunState`."""
    loop, _llm = _loop(monkeypatch, [])
    assert not hasattr(AgentLoop, "_DETACHABLE"), (
        "the allowlist came back; a field added beside it is shared again")
    real = loop.state
    with loop._detached_evidence() as detached:
        assert loop.state is detached and detached is not real
        for name in RunState.field_names():
            x, y = getattr(detached, name), getattr(real, name)
            if isinstance(x, (list, dict, set)) or hasattr(x, "items"):
                assert x is not y, f"{name} is still the parent's object"
    assert loop.state is real, "the overlay outlived the detachment"


def test_a_subagents_rate_clash_cannot_bounce_the_parents_finish(project, monkeypatch):
    """`rate_clashes` is a GATE INPUT — `_unresolved_rate_choice` refuses the
    parent's `finish` on it and appends a note to the final answer. Shared, a
    subagent's aggregation could bounce the parent over figures that appear in
    no step of this run."""
    loop, _llm = _loop(monkeypatch, [])
    with loop._detached_evidence():
        loop._rate_clashes.append({"topByTotal": "NL", "note": "measured by the subagent"})
        assert loop._rate_clashes, "the write did not land anywhere at all"
    assert loop._rate_clashes == [], (
        "a subagent's rate clash can still gate the parent's finish")


def test_a_subagents_reported_output_is_not_the_parents_step_produced(project, monkeypatch):
    """`step_produced` is reset once per PARENT step and read into
    `Step.produced`, which feeds pipeline promotion — while up to four
    delegations append to it at once."""
    loop, _llm = _loop(monkeypatch, [])
    with loop._detached_evidence():
        loop._step_produced.append("data/subagent_only.csv")
    assert loop._step_produced == [], (
        "a subagent's output would be promoted as the parent step's own")


def test_the_delegate_step_produces_nothing_of_the_subagents(project, monkeypatch):
    """The same fact, through the real loop rather than the context manager.

    `fetch_source` rather than `run_python` on purpose: it is a tool that
    actually REPORTS an output into `step_produced`, so there is something for
    the boundary to stop. A script reports nothing, and a test built on one
    would pass against a detachment that did nothing at all.
    """
    fetched = project / "data" / "fetched.csv"

    def _fake_fetch(url, pid):
        fetched.write_text("merchant,fee\nc,3.0\n", encoding="utf-8")
        return {"ok": True, "path": str(fetched), "name": "fetched.csv",
                "rowCount": 1, "columnCount": 2, "provenance": None,
                "citation": "somewhere", "error": ""}

    monkeypatch.setattr("app.engines.acquire.fetch_source", _fake_fetch)
    sub_fetch = {"tool": "fetch_source", "url": "https://example.org/fees.csv"}
    loop, _llm = _loop(monkeypatch, [_DELEGATE, sub_fetch, _SUB_REPORTS, _FINISH])
    result = loop.run("who pays the most?", "data/payments.csv")

    assert fetched.exists(), "the fetch never happened — this test proves nothing"
    delegate_steps = [s for s in result.steps if s.tool == "delegate"]
    assert delegate_steps, "no delegation ran — this test proves nothing"
    assert delegate_steps[0].produced == [], (
        "a subagent's output would be promoted as the parent step's own")


def test_nesting_restores_the_outer_detachment_not_the_parent(project, monkeypatch):
    """A delegation inside a delegation on one thread must come back to the
    OUTER detachment. Clearing instead of restoring would hand the inner
    subagent's siblings the parent's real state."""
    loop, _llm = _loop(monkeypatch, [])
    real = loop.state
    with loop._detached_evidence() as outer:
        with loop._detached_evidence() as inner:
            assert loop.state is inner
        assert loop.state is outer, "the inner detachment restored the parent"
        assert loop.state is not real
    assert loop.state is real


def test_authorship_is_the_one_thing_that_crosses_back(project, monkeypatch):
    """The explicit, named copy-back. Detaching everything would have thrown the
    authorship record away with the evidence, which re-opens defect 1 through
    the other door."""
    loop, _llm = _loop(monkeypatch, [])
    with loop._detached_evidence() as detached:
        detached.model_written.add("/tmp/sub_invented.csv")
        detached.acquired.add("/tmp/sub_fetched.csv")
        detached.ledger.add_profile  # the ledger exists and is the subagent's
    assert "/tmp/sub_invented.csv" not in loop.state.model_written
    loop._adopt_provenance(detached)
    assert "/tmp/sub_invented.csv" in loop.state.model_written
    assert "/tmp/sub_fetched.csv" in loop.state.acquired


def test_the_parent_already_knows_who_wrote_what_inside_a_detachment(project, monkeypatch):
    """Copied IN as well as back. Blanking `model_written` for the detached
    thread makes the taint invisible to the code that runs under it — measured
    while building this: a provenance-REFUSED profile then wrote the fabricated
    file's columns into the persistent dependency graph."""
    loop, _llm = _loop(monkeypatch, [])
    loop._model_written.add("/tmp/parent_invented.csv")
    with loop._detached_evidence() as detached:
        assert "/tmp/parent_invented.csv" in detached.model_written
    assert _ACQUIRING_TOOLS, "the acquisition list is empty; the exemption is dead"
