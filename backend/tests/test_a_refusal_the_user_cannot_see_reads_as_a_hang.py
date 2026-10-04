"""The harness refused, filed the row, and told the screen nothing.

STRUCTURAL, AND THE SCAN IS THE MEASUREMENT: exactly two places in
`agent_loop` construct a `Step` -- `run`, inside the executing branch, and
`_refused_turn`. Only the first could emit one. `on_step` was inline in the
executing branch, so a turn the harness refused BEFORE running anything
persisted its row (`e09795e` landed that) and streamed NO event at all.

WHAT THAT COSTS A READER, which is why it is not a cosmetic gap: the refusal
door is where the harness does its most defensible work -- it declines to run
something it cannot stand behind -- and the screen simply stops. A working
harness and a hung one look identical, and refusing without sounding broken is
not satisfied by silence.

IT IS THE SAME SHAPE AS THE ROW IT SITS NEXT TO. One fact (a step happened),
two doors, one of which acts on it. That class has been named eight times in
this project and the fix is the same each time: lift the action to a method
both doors call, rather than remembering to call it twice.

EMISSION IS DELIBERATELY NOT COUPLED TO PERSISTENCE. `_persist_step` returns
early when the loop has no run id; `_emit_step` does not care, because being
unable to file a row and being unable to tell the reader are different
failures, and making one imply the other is this project's dominant defect
again.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a brine pan and a shearhulk.
`brine_pan`, `wiper_shift`, `gantline`, `topmast_no`, `shearhulk` each grepped
`-riw` against `ledgers/`, `backend/tests/` and `backend/scripts/` -- 0 hits.
"""
from __future__ import annotations

import ast
import inspect
import logging

import pytest

from app.engines import agent_loop as _al
from app.engines.agent_loop import AgentLoop, LoopResult, RunState

BRINE = {"tool": "read_file", "subject": "brine_pan", "crew": "wiper_shift"}
HULK = {"tool": "run_python", "subject": "topmast_no", "crew": "gantline"}
DOMAINS = [pytest.param(BRINE, id="brine_pan"), pytest.param(HULK, id="shearhulk")]


def _bare(project_id="proj-emit", run_id="loop-emit-0001"):
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = project_id
    if run_id:
        lp.run_id = run_id
        lp.scope = f"{project_id}/{run_id}"
    lp.dataset_path = ""
    lp.on_step = None
    lp._steps_so_far = []
    return lp


@pytest.fixture
def loop():
    return _bare()


def _refuse(loop, d, *, i=3):
    result = LoopResult(steps=[])
    loop._refused_turn(
        result, [], i, d["tool"],
        thought=f"count {d['subject']} by {d['crew']}",
        action={"tool": d["tool"], "path": f"{d['subject']}.csv"},
        observation="FINISH REFUSED by the evidence gate",
        options=("read_file",),
    )
    return result


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_refusal_before_execution_reaches_the_screen(d, loop, monkeypatch):
    monkeypatch.setattr(AgentLoop, "_persist_step", lambda self, step: None)
    seen: list = []
    loop.on_step = seen.append

    _refuse(loop, d)

    assert len(seen) == 1, (
        "the harness refused, filed a row, and streamed nothing -- the screen "
        "cannot tell a refusing harness from a hung one")
    assert seen[0].error_class == "RefusedBeforeExecution"
    assert seen[0].ok is False
    assert seen[0].index == 3


@pytest.mark.parametrize("d", DOMAINS)
def test_the_streamed_step_is_the_step_that_was_filed(d, loop, monkeypatch):
    """ONE OBJECT, not a second copy composed for the UI -- the whole reason
    the row and the event sit on the same beat."""
    filed: list = []
    monkeypatch.setattr(AgentLoop, "_persist_step",
                        lambda self, step: filed.append(step))
    streamed: list = []
    loop.on_step = streamed.append

    result = _refuse(loop, d)

    assert streamed[0] is filed[0] is result.steps[0]


# ---------------------------------------------------------------------------
# 2. The two doors, pinned at the source -- the property is about WHICH code
#    paths can emit, and no single input can show that.
# ---------------------------------------------------------------------------
def test_every_door_that_builds_a_step_can_emit_one():
    """THE SCAN THAT FOUND THIS. If a third door is ever added, it fails here
    rather than going quiet in production."""
    src = inspect.getsource(_al)
    tree = ast.parse(src)
    doors = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Step"
                   for n in ast.walk(fn)):
            continue
        doors[fn.name] = "_emit_step" in (ast.get_source_segment(src, fn) or "")

    assert doors, "the scan found no door that builds a step, so it proves nothing"
    mute = sorted(name for name, emits in doors.items() if not emits)
    assert not mute, (
        f"these build a step and cannot tell the reader about it: {mute}")


def test_the_emit_is_not_gated_on_the_row_being_filed():
    """The coupling that must not be introduced. A loop with no run id files
    no row -- it must still stream."""
    lp = _bare(run_id="")
    seen: list = []
    lp.on_step = seen.append

    _refuse(lp, HULK)

    assert len(seen) == 1, (
        "a step that could not be persisted was also not reported, so one "
        "failure now hides behind the other")


# ---------------------------------------------------------------------------
# 3. MUTATION-TESTED: the guard that keeps a UI callback from killing a run.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_callback_that_throws_does_not_kill_the_run(d, loop, monkeypatch,
                                                      caplog):
    monkeypatch.setattr(AgentLoop, "_persist_step", lambda self, step: None)

    def _boom(step):
        raise RuntimeError("the client went away")

    loop.on_step = _boom
    with caplog.at_level(logging.ERROR):
        result = _refuse(loop, d, i=5)

    assert "on_step callback failed for step 5" in caplog.text, (
        "the failure was swallowed without naming the step it lost")
    assert len(result.steps) == 1, "the refusal itself was lost to a UI error"


def test_no_callback_is_not_a_failure():
    """Every benchmark script and direct caller passes none; that is the
    common case and must not raise."""
    _refuse(_bare(run_id=""), BRINE)


def test_a_loop_with_no_such_attribute_at_all_is_not_a_failure():
    """THE VACUITY IN THE TEST ABOVE, and it cost four green tests to find.

    Setting `on_step = None` proves only that a FALSY callback is skipped. A
    loop built any way but `__init__` has no such attribute, and `if not
    self.on_step` raised `AttributeError` out of the one method whose whole
    job is to stop a callback from killing a run -- the same shape, in the
    same file, as the `run_id` read in `_persist_step`'s own handler.
    """
    lp = _bare(run_id="")
    del lp.on_step
    assert not hasattr(lp, "on_step"), "the fixture no longer builds the case"

    _refuse(lp, HULK)


# ---------------------------------------------------------------------------
# 4. NON-VACUITY: the executing branch still emits, and still after grounding.
# ---------------------------------------------------------------------------
def test_the_executing_branch_still_emits_after_the_grounding_verdict():
    src = inspect.getsource(_al.AgentLoop.run)
    emit = src.index("self._emit_step(step)")
    assert "step.grounding_kind" in src[:emit], (
        "the emit moved above the grounding verdict, so the streamed copy no "
        "longer carries the `groundingKind` the in-run ledger acted on")


def test_nothing_here_knows_a_word_in_advance():
    src = inspect.getsource(AgentLoop._emit_step).lower()
    for word in ("brine", "wiper", "gantline", "topmast", "shearhulk"):
        assert word not in src, f"the emitter names {word!r}"
