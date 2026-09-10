"""The run ledger reports the run; it never invents one.

These tests pin the three questions the ledger answers — what is to be run, what
has been run, what has been tested — and the two ways a task view of this kind
usually starts lying: calling a step "skipped" while the run is still going, and
disagreeing with the run's own record of what it abandoned.
"""
import pytest

from app import store
from app.engines.run_ledger import build_ledger, match_plan_steps

PLAN = {
    "objective": "What is associated with churn?",
    "approach": "Profile, screen, rank, test.",
    "steps": [
        {"action": "profile_dataset", "purpose": "Measure schema and nulls."},
        {"action": "rank_signals", "purpose": "Order features by association."},
        {"action": "test_hypothesis", "purpose": "Test the leaders."},
        {"action": "train_model", "purpose": "Cross-validated baseline."},
    ],
    "successCriteria": "Each candidate has an effect size and a corrected p.",
}


def _step(run_id, project_id, i, tool, ok=True):
    # Step ids are the PRIMARY KEY, so they must be run-scoped: two runs reusing
    # "s0" makes the second INSERT OR REPLACE silently move the first run's step
    # onto the second. Production ids already carry the run id for this reason.
    store.append_step(run_id, project_id, i, {
        "id": f"{run_id}-s{i}", "timestamp": f"00:00:0{i}",
        "type": "EXECUTION" if ok else "OBSERVATION",
        "title": tool if ok else f"{tool} (failed)",
        "description": f"ran {tool}",
        "stdout": "output",
        "groundingKind": "sandbox_stdout" if ok else None,
        "agentAction": {"tool": tool},
    })


@pytest.fixture()
def run(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid, rid = "proj-ledger", "run-ledger"
    store.upsert_project(pid, name="ledger")
    store.create_run(rid, pid, "What is associated with churn?")
    yield pid, rid
    store.delete_project(pid)


def test_match_is_first_pending_wins():
    """A plan listing a tool twice needs two executions to be satisfied."""
    steps = [{"index": i, "action": a, "executed_at_step": None}
             for i, a in enumerate(["run_python", "run_python", "summarise"])]
    marked = match_plan_steps(steps, ["run_python"])
    assert [s["executed_at_step"] for s in marked] == [0, None, None]
    marked = match_plan_steps(steps, ["run_python", "run_python"])
    assert [s["executed_at_step"] for s in marked] == [0, 1, None]


def test_a_live_run_calls_unexecuted_steps_pending_not_skipped(run):
    """The bug this guards: a step about to run must not display as skipped."""
    pid, rid = run
    store.save_plan(pid, PLAN, plan_id="plan-live", run_id=rid)
    _step(rid, pid, 0, "profile_dataset")

    led = build_ledger(pid)
    assert led["status"] == "running"
    assert led["provisional"] is True, "an in-flight run's statuses can still change"
    by_action = {t["action"]: t["status"] for t in led["planned"]}
    assert by_action["profile_dataset"] == "done"
    assert by_action["rank_signals"] == "pending"
    assert by_action["train_model"] == "pending"
    assert "skipped" not in by_action.values()


def test_a_finished_run_reports_unexecuted_steps_as_skipped(run):
    pid, rid = run
    store.save_plan(pid, PLAN, plan_id="plan-done", run_id=rid)
    _step(rid, pid, 0, "profile_dataset")
    _step(rid, pid, 1, "rank_signals")
    store.finish_run(rid, "complete")

    led = build_ledger(pid)
    assert led["provisional"] is False
    by_action = {t["action"]: t["status"] for t in led["planned"]}
    assert by_action["test_hypothesis"] == "skipped"
    assert by_action["train_model"] == "skipped"
    assert led["counts"]["skipped"] == 2


def test_the_runs_own_divergence_record_wins_over_name_matching(run):
    """The plan's divergence is authoritative; the view must not second-guess it.

    Here `train_model` DID run, but the run recorded it as abandoned. Two
    sources, one answer: the recorded one. A view that recomputed its own
    verdict would quietly disagree with the run it is describing.
    """
    pid, rid = run
    store.save_plan(pid, PLAN, plan_id="plan-div", run_id=rid)
    _step(rid, pid, 0, "profile_dataset")
    _step(rid, pid, 1, "train_model")
    store.record_plan_divergence("plan-div", [
        {"kind": "abandoned", "planStep": 4, "action": "train_model",
         "detail": "recorded as never executed"},
    ])
    store.finish_run(rid, "complete")

    planned = {t["action"]: t["status"] for t in build_ledger(pid)["planned"]}
    assert planned["train_model"] == "skipped"


def test_failed_steps_are_failed_not_done(run):
    pid, rid = run
    _step(rid, pid, 0, "run_python", ok=False)
    _step(rid, pid, 1, "run_python", ok=True)
    led = build_ledger(pid)
    assert [t["status"] for t in led["executed"]] == ["failed", "done"]
    assert led["counts"]["failed"] == 1


def test_unplanned_measuring_steps_are_flagged(run):
    """Running an analysis nobody planned is a real fact about the run."""
    pid, rid = run
    store.save_plan(pid, PLAN, plan_id="plan-unp", run_id=rid)
    _step(rid, pid, 0, "profile_dataset")
    _step(rid, pid, 1, "screen_leakage")   # measures, not in the plan
    _step(rid, pid, 2, "read_file")        # mechanics, not a departure
    store.finish_run(rid, "complete")

    led = build_ledger(pid)
    by_id = {t["stepId"]: t for t in led["executed"]}
    assert by_id["run-ledger-s1"]["planned"] is False, "an unplanned analysis must be visible"
    assert by_id["run-ledger-s2"]["planned"] is None, "reading a file is not a departure"
    assert led["counts"]["unplanned"] == 1


def test_untested_hypotheses_are_reported_not_hidden(run):
    """A question asked and never answered is the most useful row here."""
    pid, rid = run
    store.save_hypotheses(rid, pid, [
        {"id": "h1", "statement": "tickets ~ churn", "status": "supported",
         "target_feature": "tickets", "measured_effect": "|r| = 0.34"},
        {"id": "h2", "statement": "tenure ~ churn", "status": "untested",
         "target_feature": "tenure"},
    ])
    led = build_ledger(pid)
    assert {h["id"] for h in led["tested"]} == {"h1", "h2"}
    assert led["counts"]["tested"] == 1
    assert led["counts"]["untested"] == 1


def test_steps_are_scoped_to_one_workflow(run):
    """`seq` restarts per run, so an unscoped read interleaves two histories."""
    pid, rid = run
    _step(rid, pid, 0, "profile_dataset")
    other = "run-ledger-2"
    store.create_run(other, pid, "second run")
    _step(other, pid, 0, "rank_signals")

    first = build_ledger(pid, run_id=rid)
    assert [t["action"] for t in first["executed"]] == ["profile_dataset"]
    second = build_ledger(pid, run_id=other)
    assert [t["action"] for t in second["executed"]] == ["rank_signals"]


def test_a_project_with_no_run_reports_empty_not_invented(run):
    pid, _ = run
    store.upsert_project("proj-never-ran", name="never ran")
    try:
        led = build_ledger("proj-never-ran")
        assert led["workflowId"] is None
        assert led["status"] == "idle"
        assert led["planned"] == [] and led["executed"] == []
    finally:
        store.delete_project("proj-never-ran")


def test_a_run_from_another_project_is_refused(run):
    pid, rid = run
    store.upsert_project("proj-other", name="other")
    try:
        with pytest.raises(ValueError):
            build_ledger("proj-other", run_id=rid)
    finally:
        store.delete_project("proj-other")


def test_an_interrupted_run_does_not_present_guesses_as_settled(run):
    """`provisional = A or (B and A)` reduces to `A`: the second disjunct was
    dead, so only a live run was ever marked provisional. A run killed with the
    server has no record of which planned steps ran, and its name-matched
    guesses were being served as fact."""
    pid, rid = run
    store.save_plan(pid, PLAN, plan_id="plan-int", run_id=rid)
    _step(rid, pid, 0, "profile_dataset")
    store.finish_run(rid, "interrupted", "This run was interrupted before it finished.")

    led = build_ledger(pid)
    assert led["status"] == "interrupted"
    assert led["provisional"] is True
    assert "interrupted before it finished" in (led["error"] or "")


def test_a_plan_filed_from_chat_is_not_attributed_to_an_unrelated_run(run):
    """The fallback was `latest_plan(project_id)` — ANY plan in the workspace.
    An interrupted run with no planId picked up a plan filed from chat minutes
    later, which the user had never approved, and reported its steps as skipped
    BY THAT RUN."""
    pid, rid = run
    store.finish_run(rid, "interrupted", "stopped mid-flight")
    store.save_plan(pid, PLAN, plan_id="plan-chat", run_id=None)

    led = build_ledger(pid)
    assert led["planId"] is None
    assert led["planned"] == []
    assert led["counts"]["skipped"] == 0


def test_the_chat_context_can_be_told_what_the_run_actually_did(run):
    """The chat context carried the dataset, findings, ruled-out hypotheses, the
    memory ledger and a plan brief, and nothing about whether the run finished.
    Asked "did the last run finish properly", it answered "yeah, all 5 planned
    statistical tests finished cleanly" about an interrupted run."""
    from app.engines.run_ledger import render_run_status

    pid, rid = run
    store.save_plan(pid, PLAN, plan_id="plan-status", run_id=rid)
    _step(rid, pid, 0, "profile_dataset")
    store.finish_run(rid, "interrupted", "Nothing about its result was recorded.")

    block = render_run_status(pid)
    assert "status: interrupted" in block
    assert "Nothing about its result was recorded" in block
    assert "INFERRED" in block


def test_a_workspace_with_no_run_says_so_rather_than_nothing(temp_workspace, monkeypatch):
    from app.engines.run_ledger import render_run_status

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-norun", name="n", objective="o")
    assert "has not been one" in render_run_status("proj-norun")
