"""The flow record belongs to the RUN, and to nothing wider or narrower.

`FlowLedger` was built inside `transform_dataset` and `run_tournament`, so it
died the moment either returned: step 7 could not see what step 2 did to the
data. Making it span the run is the fix. Making it span MORE than the run is a
second bug wearing the fix's clothes, and this file is mostly about that half.

Four ways a run-scoped record goes wrong, each of them a test below:

  * IT SPANS TOO MUCH. A subagent's reshape landing in the parent's record is
    the same collapse as a subagent's `profile_dataset` landing in the parent's
    evidence ledger -- measured, +2 entries, `has_grounding` flipped True. Two
    concurrent runs, and a run that ended before the transform did, are the
    same failure with different names.

  * IT NEVER STARTS EMPTY. A ContextVar with no reset and a module global are
    indistinguishable to run 2.

  * IT LEAKS INTO THE STEP OBSERVATION. `data_engine` returns `flow.report()`
    into the step's observation and the loop FAILS THE STEP on a halting
    violation in it. Accumulate into that report and step 2's halt fails step
    7, forever, and the run is dead on a defect it already corrected.

  * IT GROWS WITHOUT BOUND. A run has no natural number of handoffs.

Nothing here reads source text. Every assertion is the result of calling the
engine, because a test that greps for a comment passes against a comment.
"""
import json
import threading

import pandas as pd
import pytest

from app.engines import flow_inspector as fi
from app.engines.agent_loop import AgentLoop
from app.engines.data_engine import transform_dataset
from app.engines.run_state import RunState

PID = "proj-flow-run"

#: `rate` = i/200 over 0..99, so it is bounded in [0, 0.495]. Summing it per
#: region gives 12.25 and 12.5 -- neither a rate nor a total of anything -- and
#: `_a_proportion_stays_a_proportion` halts on it. This is the file's supply of
#: a REAL halting violation produced by a REAL op, rather than a hand-built
#: Handoff, because the thing under test is what the loop does with the report.
HALTS = {"op": "aggregate", "by": ["region"], "agg": {"rate": "sum"}}
CLEAN = {"op": "aggregate", "by": ["region"], "agg": {"rate": "mean"}}


def _frame(n_cols=3, n_rows=100):
    cols = {
        "region": ["n", "s"] * (n_rows // 2),
        "rate": [i / (n_rows * 2) for i in range(n_rows)],
        "n": list(range(n_rows)),
    }
    for c in range(n_cols - 3):
        cols[f"c{c}"] = [float(i + c) for i in range(n_rows)]
    return pd.DataFrame(cols)


@pytest.fixture()
def dataset(tmp_path):
    path = tmp_path / "t.csv"
    _frame().to_csv(path, index=False)
    return str(path)


@pytest.fixture()
def loop(temp_workspace):
    """A loop already inside its run scope, which is what `run()` does.

    `run()` gives the run a fresh ledger and `_execute` scopes each tool call
    to it; a test that reaches past `_execute` has to stand in for that or it
    is measuring an unscoped call, not a run. `test_the_real_run_scopes_itself`
    below is the one that proves the loop does it for itself.
    """
    data = temp_workspace / PID / "data"
    data.mkdir(parents=True, exist_ok=True)
    _frame().to_csv(data / "t.csv", index=False)
    built = AgentLoop(PID, dataset_path="data/t.csv", save_pipeline=False)
    with fi.run_scope(built.state.flow):
        yield built


class _Finishes:
    """Answers every turn with `finish`, so `run()` costs one step."""

    def __init__(self, actions=()):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, **k):
        from app.engines.llm import CompletionResult

        if self._actions:
            return CompletionResult(ok=True, source="model",
                                    data=self._actions.pop(0))
        return CompletionResult(
            ok=True, source="model",
            data={"thought": "done", "tool": "finish", "answer": "0.5"})


def _script(monkeypatch, loop, actions=()):
    """Drive a real `run()` off fixed actions.

    `self.llm` is built in `__init__`, so patching the class after the loop
    exists changes nothing -- the loop reports `no_model` and never takes a
    step, which is a green test that ran no code at all.

    `store._INITIALISED` memoises on a module global derived from
    `settings.WORKSPACE_ROOT`, so a test that runs the loop otherwise leaves the
    flag True pointing at a temp directory pytest has deleted.
    """
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    loop.llm = _Finishes(actions)


def _transform(loop, ops, index=1):
    return loop._execute("transform_data",
                         {"tool": "transform_data", "path": "data/t.csv",
                          "ops": ops}, index)


def _run_flow(loop):
    """The run's accumulated record, read off the state it is declared on."""
    return loop.state.flow


def _dataset_in(loop):
    from app.engines import workspace_tools as wt

    return str(wt.resolve_in_project(loop.project_id, "data/t.csv"))


# ===========================================================================
# 1. THE PER-STEP OBSERVATION DOES NOT CHANGE
#
# The highest-cost failure in this change, because it is silent: every step's
# observation grows with run length, the preamble is already at 8635 tokens
# against an 8640 ceiling, and nothing raises.
# ===========================================================================
def test_a_transform_reports_only_its_own_handoffs(dataset):
    """Two calls in one process; the second report is the second call.

    `transform_dataset`'s return value is a STEP's observation. If accumulating
    across the run means accumulating into this, the observation is the whole
    run by step 7 and the token budget goes with it.
    """
    run = fi.FlowLedger()
    with fi.run_scope(run):
        transform_dataset(dataset, [{"op": "dedupe"}, {"op": "sort", "by": ["n"]}],
                          persist=False)
        second = transform_dataset(dataset, [CLEAN], persist=False)

    assert len(second["flow"]["handoffs"]) == 1, (
        "the second call's report must hold the second call's one op, not the "
        f"run's three: {[h['operation'] for h in second['flow']['handoffs']]}"
    )
    assert second["flow"]["handoffs"][0]["operation"] == "aggregate"


def test_the_seq_in_a_report_is_the_index_of_the_op_the_caller_sent(dataset):
    """`seq` is what the halt message shows the model as "op N".

    A run-global counter makes the message say "op 7" about the second entry of
    a two-op list. The model then corrects an op it never sent.
    """
    run = fi.FlowLedger()
    with fi.run_scope(run):
        transform_dataset(dataset, [{"op": "dedupe"}, {"op": "dedupe"},
                                    {"op": "dedupe"}], persist=False)
        second = transform_dataset(dataset, [{"op": "dedupe"}, HALTS],
                                   persist=False)

    assert [h["seq"] for h in second["flow"]["handoffs"]] == [0, 1]
    halting = [v for v in second["flow"]["violations"] if v["severity"] == "halt"]
    assert halting, "the rate-summed-as-a-total must still halt"
    assert all(v["seq"] == 1 for v in halting), (
        "the halt is on the caller's op 1; any other number names an op the "
        f"caller did not send: {halting}"
    )


def test_a_halt_in_one_step_does_not_fail_every_later_step(loop):
    """THE test in this file.

    `_dispatch` fails the step when `out['flow']['violations']` holds anything
    at halt severity. Accumulate into that list and the first bad aggregate
    poisons every transform for the rest of the run -- including the corrected
    one the halt message asked for. The run then cannot recover from a defect
    it has already fixed, and the observation blames an op that ran five steps
    ago.
    """
    bad, ok_bad, klass = _transform(loop, [HALTS], index=1)
    assert ok_bad is False and klass == "FlowInspection", (
        f"the fixture must actually halt, or the test below proves nothing: {bad}")

    good, ok_good, klass_good = _transform(loop, [CLEAN], index=2)
    assert ok_good is True, (
        "a clean transform after a halted one must succeed. It failing is the "
        f"run-scoped report leaking into the step's verdict:\n{good}")
    assert klass_good is None


def test_the_step_observation_does_not_grow_with_the_run(loop):
    """Step 8's observation must cost what step 1's did.

    Measured on the OBSERVATION, not on the handoff list, because the
    observation is the thing charged to the prompt.
    """
    first, ok, _ = _transform(loop, [CLEAN], index=1)
    assert ok, first
    for i in range(2, 9):
        last, ok, _ = _transform(loop, [CLEAN], index=i)
        assert ok, last

    assert len(last) <= len(first) * 1.3, (
        f"observation grew from {len(first)} to {len(last)} chars over eight "
        "identical transforms; at 25 steps this is the token budget")


# ===========================================================================
# 2. IT ACCUMULATES AT ALL
#
# The non-vacuity half. Without these the file above is satisfied by the
# original per-call ledger, which is the defect.
# ===========================================================================
def test_the_run_record_holds_what_earlier_steps_did(loop):
    """Step 3 can see what step 1 did to the data. That is the whole feature."""
    for i in range(1, 4):
        out, ok, _ = _transform(loop, [CLEAN], i)
        assert ok, out

    assert len(_run_flow(loop).handoffs) == 3, (
        "three transforms, three handoffs on the run's record: "
        f"{[h.operation for h in _run_flow(loop).handoffs]}")


def test_the_real_run_scopes_itself(loop, monkeypatch):
    """The wiring test: `run()` must establish the scope, not the caller.

    Every other test in this file stands in for that one line, so without this
    one they all pass against an engine nothing ever points at a run.
    """
    # TWO DIFFERENT CALLS, and they have to be different for this to test the
    # scope rather than the repeat guard. Both actions were byte-identical, and
    # an identical call over a file nothing touched is one transform asked for
    # twice -- `AgentLoop._already_answered` now serves the second from the
    # run's own record instead of executing it, so only one handoff is made and
    # rightly so. The subject here is that `run()` establishes the scope across
    # MORE THAN ONE step; two distinct outputs keep that and add nothing else.
    _script(monkeypatch, loop, [
        {"thought": "reshape", "tool": "transform_data", "path": "data/t.csv",
         "ops": [CLEAN], "output_path": "first.csv"},
        {"thought": "again", "tool": "transform_data", "path": "data/t.csv",
         "ops": [CLEAN], "output_path": "second.csv"},
    ])
    res = loop.run("what is the mean rate by region?")
    assert res.stopped_reason != "no_model", res.stopped_detail

    ops = [h.operation for h in loop.state.flow.handoffs]
    assert ops == ["aggregate", "aggregate"], (
        f"a real run's two transforms must be on its flow record: {ops}")


def test_the_run_record_is_reachable_from_the_state_it_is_declared_on(loop):
    """`RunState.flow` is the declared home, so that is where a reader looks.

    A second home -- a module global, a loose attribute on the loop -- is the
    drift `RunState` exists to close: a gate reading the declared field would
    get an empty ledger and report a run that reshaped nothing.
    """
    _transform(loop, [CLEAN], 1)
    assert "flow" in RunState.field_names()
    assert len(loop.state.flow.handoffs) == 1


def test_a_violation_is_recorded_once_on_the_run_record(loop):
    """One bad op is one halting violation, not two.

    A ledger that mirrors into another by REPLAYING the record call runs every
    check twice. Harmless for the verdict, not harmless for a reader counting
    how many times the run did something wrong.
    """
    _transform(loop, [HALTS], 1)
    halts = [v for v in _run_flow(loop).halting()
             if v.check == "_a_proportion_stays_a_proportion"]
    assert len(halts) == 1, f"one op, one halt: {halts}"


# ===========================================================================
# 3. IT DOES NOT SPAN MORE THAN THE RUN
# ===========================================================================
def test_a_detachment_on_this_thread_does_not_write_the_parents_record(loop):
    """`_detached_evidence` runs on the CALLER's thread for a refused step.

    The thread-overlay isolation is real for `self.state`, and an implementation
    that reaches the ledger through a ContextVar gets none of it for free: the
    var still points at the parent's record while the state does not. A
    provenance-refused `transform_data` would then mirror its reshape into the
    run whose evidence it was refused from.
    """
    _transform(loop, [CLEAN], 1)
    before = len(_run_flow(loop).handoffs)

    with loop._detached_evidence() as detached:
        _transform(loop, [CLEAN], 2)
        inner = len(detached.flow.handoffs)

    assert inner == 1, "the detached record must hold the detached work"
    assert len(loop.state.flow.handoffs) == before, (
        "a detached transform reached the parent's flow record: "
        f"{before} -> {len(loop.state.flow.handoffs)}")


def test_a_nested_detachment_returns_to_the_outer_one_not_to_the_parent(loop):
    """A delegation inside a delegation, on one thread.

    Restoring to the parent instead of to the outer detachment is the failure
    `_detached_evidence` already documents for `self.state`; the flow record
    has to restore the same way or the outer subagent's remaining work lands in
    the run it was detached from.
    """
    with loop._detached_evidence() as outer:
        with loop._detached_evidence() as inner:
            _transform(loop, [CLEAN], 1)
        _transform(loop, [CLEAN], 2)

        assert len(inner.flow.handoffs) == 1
        assert len(outer.flow.handoffs) == 1, (
            "after the inner detachment returned, the work belongs to the "
            f"OUTER record: {len(outer.flow.handoffs)}")
    assert loop.state.flow.handoffs == (), "nothing reached the parent"


def test_a_subagent_on_its_own_thread_does_not_write_the_parents_record(loop):
    """The measured bug, in threads.

    A real thread, not a nested call: each thread is where the isolation has to
    hold, and a nested call would pass against an implementation that keeps the
    ledger on `self`.
    """
    _transform(loop, [CLEAN], 1)
    before = len(_run_flow(loop).handoffs)
    seen = {}

    def worker():
        with loop._detached_evidence() as detached:
            _transform(loop, [CLEAN], 2)
            seen["inner"] = len(detached.flow.handoffs)

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=60)
    assert not t.is_alive(), "the subagent thread hung"

    assert seen.get("inner") == 1, (
        f"the subagent's own record must hold its work: {seen}")
    assert len(_run_flow(loop).handoffs) == before, (
        "a subagent's reshape entered the parent's flow record -- the same "
        "collapse as its profile entering the parent's evidence ledger: "
        f"{before} -> {len(_run_flow(loop).handoffs)}")


def test_two_runs_in_one_process_do_not_see_each_others_handoffs(temp_workspace):
    """Two loops, two threads, deliberately overlapped.

    A barrier rather than a sleep: serialised, this deadlocks into the timeout
    instead of quietly passing on an ordering that was never guaranteed.
    """
    counts = {}
    barrier = threading.Barrier(2, timeout=60)

    def drive(pid, n_transforms):
        data = temp_workspace / pid / "data"
        data.mkdir(parents=True, exist_ok=True)
        _frame().to_csv(data / "t.csv", index=False)
        own = AgentLoop(pid, dataset_path="data/t.csv", save_pipeline=False)

        def body():
            with fi.run_scope(own.state.flow):
                barrier.wait()
                for i in range(n_transforms):
                    own._execute("transform_data",
                                 {"tool": "transform_data", "path": "data/t.csv",
                                  "ops": [CLEAN]}, i + 1)
                counts[pid] = len(own.state.flow.handoffs)

        return threading.Thread(target=body)

    a = drive("proj-flow-a", 2)
    b = drive("proj-flow-b", 5)
    a.start()
    b.start()
    a.join(timeout=120)
    b.join(timeout=120)
    assert not a.is_alive() and not b.is_alive(), "a run thread hung"

    assert counts == {"proj-flow-a": 2, "proj-flow-b": 5}, (
        f"two concurrent runs shared a flow record: {counts}")


def test_a_second_run_starts_with_an_empty_flow_record(loop, monkeypatch):
    """Run 2 must not inherit run 1's handoffs.

    Driven through `run()` because that is where a run begins; a ContextVar
    that is set and never reset, and a module global, are the same object to
    the second run.
    """
    _script(monkeypatch, loop)

    loop.run("what is the mean rate?")
    with fi.run_scope(loop.state.flow):
        _transform(loop, [CLEAN], 1)
    assert len(loop.state.flow.handoffs) == 1

    loop.run("ask it again")
    assert loop.state.flow.handoffs == (), (
        "run 2 inherited run 1's handoffs: "
        f"{[h.operation for h in loop.state.flow.handoffs]}")


def test_work_after_a_run_ends_does_not_land_in_the_finished_run(loop, monkeypatch):
    """A run's record closes when the run does.

    A set-and-never-reset ContextVar still names a FINISHED run on this thread,
    so anything that transforms afterwards -- the gRPC `data_transform` capability, a second
    loop that has not started its own run, a benchmark script reusing the
    thread -- appends to a record that is already someone's answer.
    """
    _script(monkeypatch, loop)
    loop.run("what is the mean rate?")

    after = len(loop.state.flow.handoffs)
    transform_dataset(_dataset_in(loop), [CLEAN], persist=False)

    assert len(loop.state.flow.handoffs) == after, (
        "a transform performed AFTER the run ended was appended to that run's "
        f"flow record: {after} -> {len(loop.state.flow.handoffs)}")


# ===========================================================================
# 4. VIOLATIONS DO NOT RE-FIRE
# ===========================================================================
def test_record_returns_only_the_violations_of_the_handoff_it_recorded():
    """`record()`'s return value is what the caller acts on.

    Return the accumulated list instead and step 7's clean op reports step 2's
    halt -- the same poisoning as the report, one layer down, and this one
    reaches `model_engine` too.
    """
    led = fi.FlowLedger()
    before = fi.Shape("table", 100, ("a",), {"a": "float64"}, {"a": 0}, {}, None, False)
    retyped = fi.Shape("table", 100, ("a",), {"a": "object"}, {"a": 0}, {}, None, False)

    bad = led.record("data_engine", "model_engine", "select", before, retyped)
    assert any(v.severity == "halt" for v in bad), bad

    clean = led.record("data_engine", "model_engine", "select", before, before)
    assert clean == [], (
        f"a clean handoff must return nothing of its own: {clean}")
    assert len(led.halting()) == 1, "and the ledger must not have grown a halt"


def test_a_mirrored_ledger_keeps_its_own_numbering():
    """Two records of one handoff, each numbered in its own sequence.

    The per-call report's `seq` is the caller's op index; the run's is its own
    position in the run. Neither may renumber the other.
    """
    run = fi.FlowLedger()
    run.record("data_engine", "data_engine", "dedupe")
    run.record("data_engine", "data_engine", "dedupe")

    call = fi.FlowLedger(mirror=run)
    call.record("data_engine", "data_engine", "sort")

    assert call.handoffs[0].seq == 0, "the call numbers from its own start"
    assert run.handoffs[-1].seq == 2, "the run numbers from the run's start"
    assert run.handoffs[-1].operation == "sort"


# ===========================================================================
# 5. GROWTH
# ===========================================================================
def test_the_run_record_does_not_grow_past_what_a_reader_can_use(dataset_wide):
    """25 steps of 4 ops on a 40-column frame -- an ordinary long run.

    There is no natural bound on a per-run ledger, and `report()` writes every
    column name twice per handoff. This measures the real thing rather than
    asserting a design.
    """
    run = fi.FlowLedger()
    ops = [{"op": "dedupe"}, {"op": "sort", "by": ["n"]},
           {"op": "dedupe"}, {"op": "sort", "by": ["c0"]}]
    with fi.run_scope(run):
        for _ in range(25):
            transform_dataset(dataset_wide, ops, persist=False)

    report = run.report()
    size = len(json.dumps(report))
    print(f"\n  run flow record: {len(run.handoffs)} handoffs, "
          f"{len(report['handoffs'])} in the report, {size} chars of JSON")

    assert size < 250_000, (
        f"the run's flow report is {size} chars after 25 ordinary steps. "
        "Nothing caps it, and a 40-column frame is not a wide one")


@pytest.fixture()
def dataset_wide(tmp_path):
    path = tmp_path / "wide.csv"
    _frame(n_cols=40, n_rows=200).to_csv(path, index=False)
    return str(path)


# ===========================================================================
# 6. THE RECORD STILL SURVIVES THE PROCESS BOUNDARY IT HAS TO
# ===========================================================================
def test_the_snapshot_names_the_flow_record_rather_than_dropping_it():
    """`snapshot()` is the persisted run. A `FlowLedger` is not JSON.

    It must land in `notCarried`, which is the record's own contract for a
    value it cannot serialise -- silently omitting it reads as a run that
    reshaped nothing.
    """
    state = RunState()
    state.flow.record("data_engine", "data_engine", "dedupe")
    snap = state.snapshot()

    assert "flow" not in snap or isinstance(snap["flow"], (list, dict)), snap
    if "flow" not in snap:
        assert "flow" in snap.get("notCarried", []), (
            f"the flow record vanished from the snapshot unnamed: {snap}")
