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

from app.engines import workspace_tools as wt
from app.engines.agent_loop import AgentLoop, Step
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


def test_a_local_protocol_is_read_before_generic_analysis(temp_workspace):
    """A protocol already in the workspace is task contract, not optional
    context. The planner may not let a run profile/rank first and only discover
    the rules after the answer is already shaped."""
    project = "plan-local-protocol"
    root = wt.project_root(project)
    (root / "protocol.md").write_text(
        "Use the lookup table before ranking anything.\n", encoding="utf-8"
    )
    loop = AgentLoop.__new__(AgentLoop)
    loop.state = RunState()
    loop.project_id = project
    plan = loop._plan_with_local_instruction_documents(
        _Plan(steps=[_Step("profile_dataset", "look first")]),
        "Use the local protocol and answer the question.",
    )
    assert [s.action for s in plan.steps[:2]] == ["read_document", "profile_dataset"]
    assert plan.steps[0].detail == "path=protocol.md"


def test_an_ordinary_data_note_is_not_promoted_without_a_user_hint(temp_workspace):
    """The rule is about instruction-shaped documents, not every nearby text
    file. A random lab note beside the data should not become a forced first
    step unless the user asks for notes/instructions."""
    project = "plan-ordinary-note"
    root = wt.project_root(project)
    (root / "observations.txt").write_text("free-form lab notes\n", encoding="utf-8")
    loop = AgentLoop.__new__(AgentLoop)
    loop.state = RunState()
    loop.project_id = project
    base = _Plan(steps=[_Step("profile_dataset", "look first")])
    plan = loop._plan_with_local_instruction_documents(base, "Which features matter?")
    assert [s.action for s in plan.steps] == ["profile_dataset"]


def test_analysis_is_refused_until_the_local_protocol_is_read(loop):
    loop._adopt_plan(_Plan(steps=[
        _Step("read_document", "read the rules", "path=protocol.md"),
        _Step("profile_dataset", "look"),
    ]))
    note = loop._local_instruction_refusal("profile_dataset", {"path": "data.csv"})
    assert "NOT RUN" in note
    assert "protocol.md" in note
    assert "read_document" in note


def test_the_required_protocol_read_is_allowed(loop):
    loop._adopt_plan(_Plan(steps=[
        _Step("read_document", "read the rules", "path=protocol.md"),
        _Step("profile_dataset", "look"),
    ]))
    assert loop._local_instruction_refusal(
        "read_document", {"path": "protocol.md"}
    ) == ""


def test_temporal_log_caveat_names_the_triggering_file_and_column(temp_workspace):
    project = "plan-temporal-log"
    root = wt.project_root(project)
    (root / "maintenance_log.csv").write_text(
        "unit_id,service_date,downtime\nA,2024-01-03,2\n", encoding="utf-8"
    )
    loop = AgentLoop.__new__(AgentLoop)
    loop.state = RunState()
    loop.project_id = project
    context = loop._workspace_temporal_log_context()
    assert context
    assert "maintenance_log.csv" in context[0]
    assert "service_date" in context[0]
    assert "downtime" not in context[0]


def test_temporal_log_adds_a_precedence_plan_step(temp_workspace):
    project = "plan-temporal-obligation"
    root = wt.project_root(project)
    (root / "service_log.csv").write_text(
        "asset,service_date,repair_flag\nA,2024-01-03,1\n", encoding="utf-8"
    )
    loop = AgentLoop.__new__(AgentLoop)
    loop.state = RunState()
    loop.project_id = project
    base = _Plan(steps=[
        _Step("read_document", "read rules", "path=brief.md"),
        _Step("profile_dataset", "look"),
        _Step("screen_leakage", "check proxies"),
        _Step("rank_signals", "rank"),
    ])
    plan = loop._plan_with_temporal_precedence(base, "Find predictors.")
    actions = [s.action for s in plan.steps]
    assert actions == [
        "read_document", "profile_dataset", "screen_leakage",
        "test_precedence", "rank_signals",
    ]
    assert "service_log.csv" in plan.steps[3].detail
    assert "service_date" in plan.steps[3].detail
    assert "repair_flag" not in plan.steps[3].detail


def test_temporal_precedence_is_not_added_twice(temp_workspace):
    project = "plan-temporal-once"
    root = wt.project_root(project)
    (root / "event_history.csv").write_text(
        "id,logged_at,value\nA,2024-01-03,2\n", encoding="utf-8"
    )
    loop = AgentLoop.__new__(AgentLoop)
    loop.state = RunState()
    loop.project_id = project
    base = _Plan(steps=[
        _Step("profile_dataset", "look"),
        _Step("test_precedence", "already there", "trigger=event_history.csv"),
    ])
    plan = loop._plan_with_temporal_precedence(base, "Find predictors.")
    assert [s.action for s in plan.steps].count("test_precedence") == 1


def test_unfinished_live_plan_obligations_reach_the_finish_gate(loop):
    loop._adopt_plan(_Plan(steps=[
        _Step("profile_dataset", "look"),
        _Step("test_precedence", "check order", "trigger=service_log.csv columns service_date"),
    ]))
    loop._mark_plan_step("profile_dataset", 0)
    loop._ever_reachable = {"profile_dataset", "test_precedence", "finish"}
    note = loop._unmet_obligations([
        Step(0, "", "profile_dataset", {"path": "data.csv"}, "ok", True, 0.0)
    ])
    assert "test_precedence" in note
    assert "PLAN STEPS" in note


def test_pending_temporal_plan_step_becomes_reachable(temp_workspace):
    project = "plan-temporal-reachable"
    root = wt.project_root(project)
    (root / "service_log.csv").write_text(
        "asset,service_date,repair_flag\nA,2024-01-03,1\n", encoding="utf-8"
    )
    loop = AgentLoop.__new__(AgentLoop)
    loop.state = RunState()
    loop.project_id = project
    loop.dataset_path = "data.csv"
    loop._adopt_plan(_Plan(steps=[
        _Step("test_precedence", "check order", "trigger=service_log.csv columns service_date"),
    ]))
    assert "test_precedence" in loop._reachable_pending_plan_tools("data.csv")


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
