"""General action repairs that make the harness less brittle.

These are not benchmark spellings. They are ordinary ways a model or caller can
express the same intent through a neighbouring schema: query vs regex, path vs
code, value vs claimed, and multiple claims about the same feature.
"""

from app import store
from app.engines import agent_loop as al
from app.engines import workspace_tools as wt
from app.engines.llm.schema import validate


def test_near_miss_action_arguments_are_normalised(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-action-repair"
    wt.project_root(pid)

    script = wt.resolve_in_project(pid, "analysis/run.py")
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("print('first')\n", encoding="utf-8")

    assert al._normalise_action_args(
        {"tool": "search_files", "query": "APR"}
    )["regex"] == "APR"

    repaired = al._normalise_action_args(
        {"tool": "run_python", "path": "analysis/run.py"},
        project_id=pid,
    )
    assert repaired["code"] == "print('first')\n"

    script.write_text("print('second')\n", encoding="utf-8")
    repaired_again = al._normalise_action_args(
        {"tool": "run_python", "path": "analysis/run.py"},
        project_id=pid,
    )
    assert repaired_again["code"] == "print('second')\n"

    claim = al._normalise_action_args({
        "tool": "reproduce",
        "claims": [{"id": "c1", "quantity": "effect", "value": 1.25}],
    })["claims"][0]
    assert claim["claimed"] == 1.25


def test_two_hypotheses_can_share_a_feature_when_targets_differ(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-hypothesis-targets"
    wt.project_root(pid)
    loop = al.AgentLoop(pid, save_pipeline=False)

    one, ok, err = loop._execute("record_hypothesis", {
        "hypothesis": "retrofit increases efficiency",
        "falsifier": "coefficient <= 0",
        "feature": "retrofit",
        "target": "efficiency_gain",
        "direction": "positive",
        "effect_measure": "coefficient",
    }, 0)
    assert ok, (err, one)

    two, ok, err = loop._execute("record_hypothesis", {
        "hypothesis": "retrofit lowers failures",
        "falsifier": "coefficient >= 0",
        "feature": "retrofit",
        "target": "failure_rate",
        "direction": "negative",
        "effect_measure": "coefficient",
    }, 1)
    assert ok, (err, two)

    assert "retrofit" in loop.registered
    assert "retrofit->failure_rate" in loop.registered
    assert loop._lookup_registration("retrofit", target="efficiency_gain")["target"] == "efficiency_gain"
    assert loop._lookup_registration("retrofit", target="failure_rate")["target"] == "failure_rate"


def test_a_predictive_metric_is_a_recoverable_tool_error_not_a_schema_stop(temp_workspace):
    action = {
        "thought": "register the claim",
        "tool": "record_hypothesis",
        "hypothesis": "a model beats its baseline",
        "falsifier": "accuracy <= baseline",
        "feature": "predictor",
        "target": "outcome",
        "effect_measure": "accuracy",
    }
    schema = al._as_union(al.ACTION_SCHEMA, {"record_hypothesis"})
    assert validate(action, schema) == []
    loop = al.AgentLoop("proj-metric-not-effect", save_pipeline=False)
    observation, ok, error_class = loop._execute("record_hypothesis", action, 0)
    assert not ok and error_class == "InvalidArguments"
    assert "model evaluation" in observation
    assert not loop.registered


def test_dynamic_file_reading_python_is_not_served_from_repeat_cache():
    loop = al.AgentLoop("proj-dynamic-cache", save_pipeline=False)
    action = {"tool": "run_python", "code": "exec(open('analysis/run.py').read())"}
    assert al._run_python_reads_files_dynamically(action)
    assert loop._already_answered("run_python", action) is None
