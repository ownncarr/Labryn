"""The planner was built, tested, and unreachable from the path being judged.

`planner.plan` does what the loop's own comment asks for: state the approach
before compute is spent, give the loop a spine so step 9 still serves the
original question, and put hypotheses on the record at step -1 -- which
`AgentLoop.__init__` calls "the strongest form of pre-registration available".

ONLY `app/api` EVER PASSED ONE. `scripts/blade/run_task.py:46` -- the entry
point every benchmark in this effort was measured through -- constructs

    AgentLoop(project, max_steps=MAX_STEPS, save_pipeline=False,
              dataset_path=...)

with no `plan`. So `self.plan` was None for every one of those runs,
`_mark_plan_step` returned on its first line, and nothing was pre-registered.
The engine was not broken; it was not connected to the path it was being judged
on.

Every test calls the code. None reads source text except where it asserts WHERE
a call sits, which invoking a method cannot establish.
"""
import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.run_state import RunState


@pytest.fixture
def loop():
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = "plan-test"
    lp.plan = None
    lp.plan_steps = []
    lp.registered = {}
    return lp


class _Step:
    def __init__(self, action, purpose="", detail=""):
        self.action, self.purpose, self.detail = action, purpose, detail


class _Plan:
    def __init__(self, steps=(), hypotheses=()):
        self.steps = list(steps)
        self.hypotheses = list(hypotheses)
        self.objective = "o"
        self.approach = "a"


# ---------------------------------------------------------------------------
# A plan arrives when nobody brought one
# ---------------------------------------------------------------------------
def test_planning_an_objective_returns_a_runnable_plan(loop):
    built = loop._plan_for("Which variables are associated with churn?")
    assert built is not None, "the loop could not plan at all"
    assert getattr(built, "steps", None), "a plan with no steps is not a spine"


def test_every_planned_action_is_one_the_loop_can_execute(loop):
    """A plan naming a capability that does not exist is a step silently marked
    skipped -- `train_model` was plannable, was not a loop tool, and three
    hand-written models were reported as cross-validated modelling."""
    from app.engines.agent_loop import ACTION_SCHEMA
    from app.engines.planner import PLANNABLE

    runnable = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    assert set(PLANNABLE) <= runnable, sorted(set(PLANNABLE) - runnable)

    built = loop._plan_for("Which variables are associated with churn?")
    for step in built.steps:
        assert step.action in runnable, step.action


def test_adopting_a_plan_fills_the_spine(loop):
    loop._adopt_plan(_Plan(steps=[_Step("profile_dataset", "look"),
                                  _Step("rank_signals", "order")]))
    assert [s["action"] for s in loop.plan_steps] == ["profile_dataset", "rank_signals"]
    assert all(s["executed_at_step"] is None for s in loop.plan_steps)


def test_a_planned_hypothesis_is_registered_before_step_zero(loop):
    """THE PRE-REGISTRATION, and the reason the step index is -1: it was on the
    record before the loop ran a single tool. Stated afterwards it is a story,
    and only the harness can tell them apart."""
    loop._adopt_plan(_Plan(
        steps=[_Step("test_hypothesis")],
        hypotheses=[{"claim": "tickets predict churn", "falsifier": "p >= 0.05"}]))
    entries = list(loop.registered.values())
    assert entries, "a plan's hypotheses reached nothing"
    assert entries[0]["registered_at_step"] == -1
    assert entries[0]["source"] == "plan"
    assert entries[0]["hypothesis"] == "tickets predict churn"


def test_marking_a_step_is_dead_without_a_plan(loop):
    """THE PREMISE, pinned. `_mark_plan_step` returns on its first line when
    `self.plan is None`, which is what made every benchmark run planless
    without anything reporting it."""
    loop._adopt_plan(None)
    assert loop.plan is None
    loop._mark_plan_step("profile_dataset", 0)
    assert loop.plan_steps == []


def test_marking_a_step_records_it_once_there_is_a_plan(loop):
    loop._adopt_plan(_Plan(steps=[_Step("profile_dataset")]))
    loop._mark_plan_step("profile_dataset", 3)
    assert loop.plan_steps[0]["executed_at_step"] == 3


# ---------------------------------------------------------------------------
# What it must not do
# ---------------------------------------------------------------------------
def test_a_caller_that_already_planned_is_left_alone():
    """The API builds a plan and hands it over; re-planning would discard the
    one the user may have already seen and corrected."""
    import inspect

    src = inspect.getsource(AgentLoop.run)
    head = src.split("self._record_workspace_state")[0]
    assert "if self.plan is None:" in head, (
        "the auto-plan must be conditional; planning unconditionally throws "
        "away a plan the caller supplied")
    assert "_adopt_plan" in head


def test_the_plan_is_built_before_any_step_runs():
    """A spine adopted mid-run is not a pre-registration -- the hypotheses have
    to be on the record before the first tool call, not after it."""
    import inspect

    src = inspect.getsource(AgentLoop.run)
    # The CALLS, not any mention: both names appear in the comment that explains
    # why the adoption is here, which a naive index comparison reads as code.
    assert src.index("self._adopt_plan(") < src.index("self._mark_plan_step("), (
        "the plan is adopted after steps have already been marked against it")


def test_a_planner_failure_never_stops_the_run(loop, monkeypatch):
    """A plan is a proposal. Losing it costs the run its spine, not its life."""
    import app.engines.planner as planner_module

    def boom(*a, **k):
        raise RuntimeError("planner exploded")

    monkeypatch.setattr(planner_module, "plan", boom)
    assert loop._plan_for("anything") is None


def test_the_adoption_has_one_implementation():
    """Two ways in -- the constructor and `run` -- and one loop that installs a
    plan. A second copy drifts the moment either half learns a new field."""
    import inspect

    init = inspect.getsource(AgentLoop.__init__)
    assert "_adopt_plan" in init, "the constructor grew its own copy back"
    # Keyed on the CODE that writes the registration, not on a word that also
    # appears in the comment explaining why the field exists.
    assert 'self.registered[f"plan-h' not in init, (
        "the pre-registration loop is inlined in __init__ again, beside the "
        "copy in _adopt_plan")
