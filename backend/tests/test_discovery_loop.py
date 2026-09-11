"""The loop can grow its own queue, measure what it grows, and report its stop.

`_next_actions_node` was the LAST NODE BEFORE END: it derived data-driven next
directions from the findings, rendered them for a human, and dropped them. The
one engine that could close the loop was wired as the thing that ended it.

Closing that edge was not enough on its own. The first version put questions on
the queue that `create_sandbox_code_for_hypothesis` was hard-coded to refuse, so
the loop closed onto a wall: one wasted iteration and one 0.0-confidence row in
the findings panel per question, and zero new measurements. These tests exercise
the whole edge — proposal, measurement, and the two stops — without running the
sandbox subprocess.
"""
import pytest

from app.engines import discover
from app.engines.investigation import InvestigationEngine
from app.engines.orchestrator import MAX_LOOP_ITERATIONS, LabrynnOrchestrator


TARGET = "churn"


@pytest.fixture()
def dataset(tmp_path):
    rows = ["date,region,tenure,tickets,churn"]
    for i in range(200):
        tickets = i % 10
        tenure = (i % 10) * 0.4 + (i % 3)
        churn = tickets * 0.9 + (i % 3) * 0.05
        rows.append(
            f"2024-01-{(i % 28) + 1:02d},{'ABC'[i % 3]},{tenure:.3f},{tickets},{churn:.3f}"
        )
    path = tmp_path / "churn.csv"
    path.write_text("\n".join(rows), encoding="utf-8")
    return str(path)


@pytest.fixture()
def profile(dataset):
    return {
        "fileName": "churn.csv",
        "rowCount": 200,
        "columnCount": 5,
        "filePath": dataset,
        "targetCandidate": TARGET,
        "columns": [
            {"name": "date", "type": "datetime", "nullCount": 0},
            {"name": "region", "type": "categorical", "nullCount": 0},
            {"name": "tenure", "type": "numeric", "nullCount": 0},
            {"name": "tickets", "type": "numeric", "nullCount": 0},
            {"name": TARGET, "type": "numeric", "nullCount": 0},
        ],
    }


@pytest.fixture()
def orch(temp_workspace):
    """A real orchestrator; only the node functions are called, never the graph."""
    return LabrynnOrchestrator()


@pytest.fixture()
def quiet_retriever(monkeypatch):
    """No SQLite. These tests exercise node logic, not the retrieval index."""
    from app.engines.orchestrator import retriever

    monkeypatch.setattr(retriever, "index_finding", lambda *a, **k: None)
    monkeypatch.setattr(retriever, "index_hypothesis", lambda *a, **k: None)
    monkeypatch.setattr(
        retriever, "search",
        lambda *a, **k: {"results": [], "status": "empty", "ladderName": "none"},
    )


def _finding(feature):
    return {
        "id": f"find-{feature}",
        "title": f"Supported: '{feature}' vs '{TARGET}'",
        "description": "Test: pearson. r = 0.910, p = 1.000e-09, n = 200.",
        "metricImpact": "positive correlation, r = 0.910",
        "confidence": 0.99,
        "columnRef": feature,
    }


def _state(profile, dataset, **over):
    base = {
        "project_id": "proj-disc",
        "run_id": "run-disc",
        "objective": "Explain churn",
        "constraints": {},
        "dataset_profile": profile,
        "dataset_file_path": dataset,
        "hypotheses": [],
        "findings": [],
        "steps": [{"id": "step-000"}],
        "iteration_count": 0,
        "error_budget": {},
        "last_observation": "",
    }
    base.update(over)
    return base


TESTED = {
    "id": "hypo-tickets",
    "statement": "'tickets' is associated with 'churn'.",
    "status": "supported",
    "target_feature": "tickets",
    "evidence": {"test": "pearson", "p_value": 1e-9},
}


# ----------------------------------------------------------------------
# THE EDGE THAT CLOSES THE LOOP
# ----------------------------------------------------------------------
def test_next_actions_puts_its_proposals_back_on_the_queue(orch, profile, dataset):
    """The output of discovery has to land where the loop actually looks.

    `_should_continue_loop` reads untested hypotheses. A proposal rendered for
    a human and nowhere else is exactly the old defect wearing a new name.
    """
    state = _state(profile, dataset, hypotheses=[dict(TESTED)],
                   findings=[_finding("tickets")])

    out = orch._next_actions_node(state)

    added = [h for h in out["hypotheses"] if h.get("origin") == "discovered"]
    assert added, "discovery produced nothing, or nothing reached the queue"
    assert all(h["status"] == "untested" for h in added)
    assert orch._should_continue_loop({**state, **out}) == "continue"


def test_the_loop_stops_when_the_queue_is_drained_and_nothing_new_is_found(
    orch, profile, dataset
):
    """No target -> nothing rankable -> no proposals -> one honest stop."""
    blind = dict(profile)
    blind["targetCandidate"] = None
    done = {
        "id": "hypo-x",
        "statement": "'tickets' is associated with something.",
        "status": "refuted",
        "target_feature": "tickets",
        "evidence": {"test": "pearson", "p_value": 0.8},
    }
    state = _state(blind, dataset, hypotheses=[done], findings=[])

    out = orch._next_actions_node(state)
    assert out["is_complete"] is True
    assert "exhausted" in out["status_message"].lower()
    assert orch._should_continue_loop({**state, **out}) == "end"


def test_a_proposal_keeps_the_loop_alive_past_a_drained_queue(orch, profile, dataset):
    """Before this module the same state ended the run: the queue was empty.

    The difference between the two runs below is a measurement — nothing else.
    """
    state = _state(profile, dataset, hypotheses=[dict(TESTED)],
                   findings=[_finding("tickets")])
    with_evidence = orch._next_actions_node(state)
    assert with_evidence["is_complete"] is False
    assert "left to ask" in with_evidence["status_message"]
    # The questions have to be ON the queue the router reads, not just counted.
    assert orch._should_continue_loop({**state, **with_evidence}) == "continue"


def test_the_router_ends_only_when_the_merged_queue_is_drained(orch):
    """`_should_continue_loop`'s own decision, with no is_complete to short-circuit it.

    NAMED FOR WHAT IT GUARDS. An earlier version of this test was called
    "asks exhausted and not the counter", which it cannot show: proposals are
    merged into `hypotheses` upstream, so the router calls
    `exhausted(hypotheses, [])`, which reduces to "is anything untested" — the
    same boolean the pre-change router returned. What is worth guarding is the
    router's actual contract, including that the cap still cuts a live queue
    off, which is what a runaway guard is for.

    The graph re-enters from START on every `/workflows/{id}/action`, carrying a
    state whose `is_complete` may be False, so this branch decides real runs.
    """
    tested = {"id": "h1", "status": "supported", "target_feature": "tickets"}
    untested = {"id": "h2", "status": "untested", "target_feature": "tenure"}
    assert orch._should_continue_loop({"hypotheses": [tested], "iteration_count": 1}) == "end"
    assert orch._should_continue_loop(
        {"hypotheses": [tested, untested], "iteration_count": 1}
    ) == "continue"
    assert orch._should_continue_loop(
        {"hypotheses": [tested, untested], "iteration_count": MAX_LOOP_ITERATIONS}
    ) == "end"


# ----------------------------------------------------------------------
# THE QUESTIONS ARE MEASURED, NOT REFUSED
# ----------------------------------------------------------------------
def test_a_discovered_control_question_is_measured_by_its_engine(
    orch, profile, dataset, quiet_retriever
):
    """The wall, at the node that used to hit it.

    Before this, `_sandbox_execute_node` ran a generated script that answered
    every control question with `status: needs_engine`, and
    `_observe_evaluate_node` turned that into Finding(confidence=0.0,
    metricImpact="no measurable effect reported") — a row in the user's
    findings panel for a test nobody ran. The estimator existed the whole time.
    """
    proposal = discover.Proposal(
        id="hypo-c", kind=discover.KIND_CONTROL,
        question="Does 'tickets' still relate to 'churn' once 'tenure' is held fixed?",
        feature="tickets", target=TARGET, because="b", controls=("tenure",),
    ).to_hypothesis()

    state = _state(profile, dataset, active_hypothesis=proposal,
                   hypotheses=[dict(TESTED), proposal], findings=[_finding("tickets")])

    observed = orch._sandbox_execute_node(state)
    block = InvestigationEngine.parse_result_block(observed["last_observation"])
    assert block["status"] == "ok", block
    assert block["engine"] == discover.SUGGESTED_TOOL[discover.KIND_CONTROL]
    assert isinstance(block["p_value"], float) and block["n"] > 0

    finding = orch._observe_evaluate_node({**state, **observed})["findings"][-1]
    assert finding["confidence"] > 0.0
    assert finding["metricImpact"] != "no measurable effect reported"
    # The reader is told which channel produced the figures.
    assert discover.SUGGESTED_TOOL[discover.KIND_CONTROL] in finding["description"]


def test_an_engine_that_cannot_estimate_reports_the_absence_with_its_reason(
    orch, profile, dataset, quiet_retriever
):
    """No estimate is a real value, and it must carry the engine's own sentence.

    'churn' cannot be held fixed against itself, and a control that IS the
    target is refused by `adjusted_association` — the point is that the refusal
    text reaching the user is the engine's, not a substituted number.
    """
    proposal = discover.Proposal(
        id="hypo-bad", kind=discover.KIND_CONTROL, question="q?",
        feature="nonexistent_column", target=TARGET, because="b",
        controls=("tenure",),
    ).to_hypothesis()
    state = _state(profile, dataset, active_hypothesis=proposal,
                   hypotheses=[proposal], findings=[])

    observed = orch._sandbox_execute_node(state)
    block = InvestigationEngine.parse_result_block(observed["last_observation"])
    assert block["status"] != "ok"
    assert block["detail"], "an absence with no reason is the failure this guards"

    out = orch._observe_evaluate_node({**state, **observed})
    row = next(h for h in out["hypotheses"] if h["id"] == "hypo-bad")
    assert row["evidence"] is None
    assert row["no_evidence_reason"] == block["detail"]


def test_an_unmeasured_hypothesis_keeps_its_reason_and_is_reported_as_open(
    orch, profile, dataset, quiet_retriever
):
    """`no_evidence_reason` was write-only, and the merge stripped it next pass.

    Two halves, both required: the merge in `_hypothesize_node` has to carry the
    field, and something has to READ it. `generate_unresolved_questions` is that
    reader, and its output is rendered in the synthesis.

    A PRE-REGISTERED row, deliberately. A discovered row is appended to the
    queue whole and keeps every key it had, so it cannot show the defect: the
    pre-registration is REGENERATED from `generate_initial_hypotheses` each
    iteration and only the whitelisted keys are copied back onto it, which is
    where the reason was being dropped.
    """
    reason = "the sandbox returned no result block"
    pre = InvestigationEngine.generate_initial_hypotheses(
        "Explain churn", profile, dataset_path=dataset
    )
    unmeasured = {
        **pre[0],
        "status": "inconclusive",
        "evidence": None,
        "no_evidence_reason": reason,
    }
    state = _state(profile, dataset, hypotheses=[unmeasured])

    merged = orch._hypothesize_node(state)
    carried = next(h for h in merged["hypotheses"] if h["id"] == unmeasured["id"])
    assert carried["evidence"] is None
    assert carried["no_evidence_reason"] == reason

    reported = orch._next_actions_node({**state, **merged})
    opened = [
        q for q in reported["unresolved_questions"] if reason in q["why_uncertain"]
    ]
    assert opened, "an absence was recorded with its reason and shown to nobody"
    assert "neither supported nor refuted" in opened[0]["why_uncertain"]


# ----------------------------------------------------------------------
# THE TWO STOPS
# ----------------------------------------------------------------------
def test_the_cap_stop_reaches_the_step_stream_as_a_cap(orch, profile, dataset):
    """A run cut off with questions open is NOT a finished investigation.

    `is_complete` is True for both stops, `store.finish_run` files both as
    "complete", and `workflow_completed.runStatus` says "complete" for both, so
    the boolean cannot carry this. `status_message` cannot either: it is not in
    `NEW_STATE_EVENTS` and nothing in the frontend reads it. A STEP is read —
    persisted by `store.append_step`, streamed as `step_created` — so the
    distinction is asserted there, at the level a human sees it.

    Same node and same evidence as the exhausted case below; only
    `iteration_count` differs.
    """
    capped = orch._next_actions_node(_state(
        profile, dataset,
        hypotheses=[dict(TESTED)],
        findings=[_finding("tickets")],
        iteration_count=MAX_LOOP_ITERATIONS - 1,
    ))
    assert capped["is_complete"] is True

    step = capped["steps"][-1]
    assert "CUT OFF" in step["title"]
    assert "RUNAWAY CAP" in step["description"]
    assert "not an exhausted investigation" in step["description"]

    blind = dict(profile)
    blind["targetCandidate"] = None
    done = orch._next_actions_node(_state(
        blind, dataset,
        hypotheses=[{**TESTED, "status": "refuted"}],
        findings=[],
        iteration_count=MAX_LOOP_ITERATIONS - 1,
    ))
    done_step = done["steps"][-1]
    assert "exhausted" in done_step["title"].lower()
    # The two stops do not read the same at the level a reader meets them.
    assert done_step["title"] != step["title"]
    assert done_step["description"] != step["description"]


def test_a_running_iteration_adds_no_stop_step(orch, profile, dataset):
    """No stop, no announcement. An iteration that continues says nothing."""
    running = orch._next_actions_node(_state(
        profile, dataset, hypotheses=[dict(TESTED)], findings=[_finding("tickets")],
    ))
    assert running["is_complete"] is False
    assert running["steps"] == [{"id": "step-000"}]


# ----------------------------------------------------------------------
# THE PRE-REGISTRATION SURVIVES
# ----------------------------------------------------------------------
def test_hypothesize_merges_proposals_without_deleting_the_pre_registration(
    orch, profile, dataset, monkeypatch
):
    """Deleting the initial list would destroy what pre-registration means.

    `generate_initial_hypotheses` is deterministic in (objective, profile), so
    a merge that simply rebuilt from it would silently drop every discovered
    question — and a merge that took state alone would drop the questions asked
    before any data was seen. Both halves have to survive, and the
    pre-registered ones keep the front of the queue.
    """
    pre = InvestigationEngine.generate_initial_hypotheses(
        "Explain churn", profile, dataset_path=dataset
    )
    assert pre and pre[0]["status"] != "not_formed"

    proposal = discover.Proposal(
        id="hypo-discovered-1",
        kind=discover.KIND_CONTROL,
        question="Does 'tickets' still relate to 'churn' once 'tenure' is held fixed?",
        feature="tickets",
        target=TARGET,
        because="derived from finding find-tickets",
        controls=("tenure",),
    ).to_hypothesis()

    # Everything pre-registered has already been answered; only the discovered
    # question is open. A merge that replaced rather than merged would lose it.
    carried = [{**h, "status": "refuted"} for h in pre] + [proposal]

    from app.engines.orchestrator import retriever

    monkeypatch.setattr(retriever, "index_hypothesis", lambda *a, **k: None)
    monkeypatch.setattr(
        retriever, "search", lambda *a, **k: {"results": [], "status": "empty",
                                              "ladderName": "none"}
    )
    out = orch._hypothesize_node(_state(profile, dataset, hypotheses=carried))

    ids = [h["id"] for h in out["hypotheses"]]
    assert ids[: len(pre)] == [h["id"] for h in pre], "pre-registration lost or reordered"
    assert "hypo-discovered-1" in ids, "discovered question dropped on merge"
    assert out["active_hypothesis"]["id"] == "hypo-discovered-1"
    # The pre-registered verdicts are carried, not reset to untested.
    assert all(h["status"] == "refuted" for h in out["hypotheses"][: len(pre)])


def test_the_sandbox_still_refuses_a_question_it_cannot_answer(profile, dataset):
    """Rule: a refusal must say what to do. This is the BACKSTOP, not the route.

    `_sandbox_execute_node` routes every kind in `ENGINE_FOR_KIND` to its
    engine, so this branch should never fire on the graph path. It stays for
    any other caller: the generated script only runs marginal association
    tests, and letting it print an UNADJUSTED r as the answer to an adjusted
    question is the TEST_MISMATCH `adjudicate` exists to catch, dressed as a
    result.
    """
    proposal = discover.Proposal(
        id="hypo-c", kind=discover.KIND_CONTROL, question="q?", feature="tickets",
        target=TARGET, because="b", controls=("tenure",),
    ).to_hypothesis()

    code = InvestigationEngine.create_sandbox_code_for_hypothesis(
        proposal, dataset, target_col=TARGET
    )
    assert "needs_engine" in code
    assert proposal["suggested_tool"] in code
    assert "pearsonr" not in code and "f_oneway" not in code

    plain = InvestigationEngine.create_sandbox_code_for_hypothesis(
        {"target_feature": "tickets"}, dataset, target_col=TARGET
    )
    assert "pearsonr" in plain and "needs_engine" not in plain
