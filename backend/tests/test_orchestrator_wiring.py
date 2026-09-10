"""Proof that the orchestrator loop actually REACHES the subsystems it owns.

Each subsystem is unit-tested elsewhere. What was never true is that the graph
CALLED any of them: ContextEngine was imported and never invoked, ErrorBudget
was not imported at all, and the retriever was written to every run but never
queried. These tests run the real LangGraph app (or a real node on real state)
and assert the call happened on the live path with no LLM configured -- which is
the only path that exists today.

The end-to-end graph run costs ~60s of sandbox subprocesses, so it runs ONCE per
module and every assertion about the live path reads that same run.
"""
import csv
import importlib
import json
import random
import uuid

import pytest

from app import store
from app.config import settings
from app.engines.context_engine import ContextEngine
from app.engines.investigation import RESULT_END, RESULT_START
from app.engines.orchestrator import LabrynnOrchestrator
from app.engines.retriever import retriever

# app.engines.__init__ rebinds the name `orchestrator` to the singleton instance,
# so the module itself has to be fetched by name to reach its module-level names.
orch_mod = importlib.import_module("app.engines.orchestrator")

PRIOR_FINDING = {
    "id": "find-prior",
    "title": "Tenure predicts churn",
    "description": "pearson_r = -0.61 between tenure_months and churn_flag",
    "metricImpact": "r=-0.61",
    "confidence": 0.99,
    "columnRef": "tenure_months",
}


def _dataset(path):
    """A file with one real signal and two weak/noise columns."""
    random.seed(11)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["tenure_months", "monthly_charges", "noise_a", "churn_flag"])
        for _ in range(200):
            tenure = random.randint(1, 60)
            churn = 1 if (tenure < 20 and random.random() < 0.9) else int(random.random() > 0.85)
            w.writerow([tenure, round(random.uniform(20, 120), 2), round(random.random(), 4), churn])
    return str(path)


def _blank_state(project_id, dataset_path, objective="Find what drives churn in tenure_months"):
    return {
        "project_id": project_id,
        "run_id": f"run-{uuid.uuid4().hex[:6]}",
        "objective": objective,
        "constraints": {"maxTimeMin": 1, "maxRamMb": 512},
        "autonomy_mode": "autonomous",
        "dataset_profile": None,
        "dataset_file_path": dataset_path,
        "active_hypothesis": None,
        "hypotheses": [],
        "findings": [],
        "steps": [],
        "next_actions": [],
        "models": [],
        "rejected_explanations": [],
        "unresolved_questions": [],
        "assumptions": [],
        "research_synthesis": None,
        "research_program_state": None,
        "context_package": {},
        "error_budget": {},
        "active_code_snippet": None,
        "last_observation": None,
        "iteration_count": 0,
        "is_complete": False,
        "status_message": "",
        "error": None,
    }


@pytest.fixture(scope="module")
def live_run(tmp_path_factory):
    """ONE real end-to-end graph run, with spies on the wiring under test.

    The spies wrap the real callables, so this measures reachability on the live
    path -- it does not stub the behaviour out.
    """
    mp = pytest.MonkeyPatch()
    root = tmp_path_factory.mktemp("wiring-ws")
    mp.setattr(settings, "WORKSPACE_ROOT", root)
    mp.setattr(settings, "OPENAI_API_KEY", "")
    mp.setattr(settings, "ANTHROPIC_API_KEY", "")
    mp.setattr(store, "_INITIALISED", False)

    ctx_calls: list[dict] = []
    searches: list[tuple] = []
    real_ctx = ContextEngine.assemble_prompt_context
    real_search = retriever.search

    def ctx_spy(**kwargs):
        ctx_calls.append(kwargs)
        return real_ctx(**kwargs)

    def search_spy(query, project_id, **kwargs):
        searches.append((query, project_id, kwargs))
        return real_search(query, project_id, **kwargs)

    mp.setattr(orch_mod.ContextEngine, "assemble_prompt_context", ctx_spy)
    mp.setattr(orch_mod.retriever, "search", search_spy)

    # Seed research memory so the recall path has something real to recall.
    retriever.index_finding(PRIOR_FINDING, "proj-wiring")

    graph = LabrynnOrchestrator()
    state = graph.app.invoke(
        _blank_state("proj-wiring", _dataset(root / "churn.csv")),
        {"configurable": {"thread_id": "t-wiring"}, "recursion_limit": 60},
    )
    mp.undo()
    return {"state": state, "ctx_calls": ctx_calls, "searches": searches}


@pytest.fixture()
def graph(temp_workspace, monkeypatch):
    """A fresh orchestrator on an isolated workspace, for single-node tests."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    return LabrynnOrchestrator()


# ---------------------------------------------------------------------------
# The baseline guarantee: the loop completes with no provider configured
# ---------------------------------------------------------------------------
def test_loop_completes_with_no_llm(live_run):
    state = live_run["state"]
    assert state["is_complete"] is True
    assert state["iteration_count"] >= 2, "the loop did not actually iterate"
    assert state["findings"], "the loop produced no findings"
    assert not [h for h in state["hypotheses"] if h["status"] == "untested"]
    assert state["research_synthesis"]


def test_llm_factory_is_not_imported_by_the_graph():
    """The deterministic loop must not reach for a model at all."""
    assert not hasattr(orch_mod, "get_llm")


# ---------------------------------------------------------------------------
# 1. ContextEngine -- was imported and never called
# ---------------------------------------------------------------------------
def test_context_engine_is_called_on_the_live_path(live_run):
    calls = live_run["ctx_calls"]
    assert calls, "ContextEngine is still never called by the graph"
    assert len(calls) == live_run["state"]["iteration_count"], "not called once per loop turn"
    # It was handed the real run state, not a placeholder.
    assert calls[0]["objective"].startswith("Find what drives churn")
    assert calls[-1]["dataset_profile"]["fileName"] == "churn.csv"
    assert calls[-1]["findings"], "later turns were assembled without the findings so far"


def test_context_package_is_written_to_state(live_run):
    pkg = live_run["state"]["context_package"]
    assert pkg, "context_package is still the empty dict it was initialised to"
    assert pkg["estimated_tokens"] > 0
    assert pkg["budget"]["available"] > 0
    assert [s["name"] for s in pkg["sections"]], "no context sections were assembled"
    # Real content from this run, not a template.
    assert "Find what drives churn" in pkg["text"]
    json.dumps(pkg)  # LangGraph checkpoints state as JSON


def test_token_budget_and_evictions_are_visible_in_the_step(live_run):
    execution_steps = [s for s in live_run["state"]["steps"] if s["type"] == "EXECUTION"]
    assert execution_steps
    note = execution_steps[0]["description"]
    assert "Context assembled:" in note and "tokens of" in note
    # Either a real eviction list or an explicit statement that nothing was cut.
    assert ("eviction(s):" in note) or ("nothing was evicted." in note)


# ---------------------------------------------------------------------------
# 2. ErrorBudget -- multiple-comparisons control across the whole run
# ---------------------------------------------------------------------------
def test_every_test_is_debited_against_one_run_budget(live_run):
    state = live_run["state"]
    budget = state["error_budget"]
    findings = [s for s in state["steps"] if s["type"] == "FINDING"]

    assert budget["run_id"], "no run-scoped budget was opened"
    assert len(budget["tests"]) == len(findings), "a test escaped the budget"
    assert budget["summary"]["n_tests"] == len(findings)
    assert budget["summary"]["n_bh_significant"] <= budget["summary"]["n_naive_significant"]
    assert "false discoveries" in budget["summary"]["note"]
    # Surfaced to the reader, not merely stored.
    assert "Error budget:" in state["status_message"]


def test_hypothesis_verdicts_carry_the_adjusted_p(live_run):
    tested = [h for h in live_run["state"]["hypotheses"] if h.get("evidence")]
    assert tested
    for h in tested:
        assert h["evidence"]["n_tests_in_run"] >= 1
        assert h["evidence"]["adjusted_verdict"]
        assert "BH-adjusted p=" in h["evidence"]["summary"]


def test_raw_significant_but_corrected_away_is_reported_not_supported(graph, temp_workspace, no_llm):
    """The point of the budget: p=0.04 as test #21 of a run is not a discovery."""
    raw_p = 0.04
    stdout = (
        "some real output\n"
        + RESULT_START
        + '{"status": "ok", "test": "pearson", "r": 0.16, "p_value": %s, "n": 200}' % raw_p
        + RESULT_END
    )
    active = {
        "id": "hyp-x",
        "statement": "'noise_a' is associated with 'churn_flag'.",
        "rationale": "ranked by measured association",
        "status": "untested",
        "target_feature": "noise_a",
    }
    state = _blank_state("proj-mc", str(temp_workspace / "churn.csv"))
    state.update(
        {
            "active_hypothesis": active,
            "hypotheses": [active],
            "last_observation": stdout,
            "steps": [{"id": "step-prev", "type": "OBSERVATION"}],
            # 20 earlier tests, none significant: BH now needs p <= 0.05/21.
            "error_budget": {
                "alpha": 0.05,
                "run_id": "run-mc",
                "tests": [{"label": f"hyp-{i}", "p_value": 0.6} for i in range(20)],
            },
        }
    )

    out = graph._observe_evaluate_node(state)

    assert out["error_budget"]["tests"][-1]["p_value"] == raw_p  # raw p preserved, not rewritten
    h = out["hypotheses"][0]
    assert h["status"] == "not_supported", "raw significance survived multiplicity correction"
    assert h["evidence"]["adjusted_p"] > 0.05
    assert h["evidence"]["adjusted_verdict"] == "not_significant_after_multiplicity_correction"
    # The user-facing finding text says so too.
    assert "NOT SUPPORTED after multiplicity correction" in out["findings"][-1]["description"]
    assert "not supported" in out["status_message"]


def test_a_lone_significant_test_is_still_supported(graph, temp_workspace, no_llm):
    """Correction must not turn into blanket pessimism: one test, BH == raw."""
    stdout = (
        RESULT_START
        + '{"status": "ok", "test": "pearson", "r": -0.61, "p_value": 1e-08, "n": 200}'
        + RESULT_END
    )
    active = {"id": "hyp-1", "statement": "s", "rationale": "r", "status": "untested",
              "target_feature": "tenure_months"}
    state = _blank_state("proj-one", str(temp_workspace / "churn.csv"))
    state.update({
        "active_hypothesis": active,
        "hypotheses": [active],
        "last_observation": stdout,
        "steps": [{"id": "step-prev", "type": "OBSERVATION"}],
        "error_budget": {"alpha": 0.05, "run_id": "run-one", "tests": []},
    })

    out = graph._observe_evaluate_node(state)

    assert out["hypotheses"][0]["status"] == "supported"
    assert out["hypotheses"][0]["evidence"]["adjusted_verdict"].startswith("significant")


def test_budget_survives_the_json_round_trip(temp_workspace):
    """State is checkpointed as JSON, so the budget must rebuild from state."""
    state = _blank_state("proj-rt", str(temp_workspace / "churn.csv"))
    state["error_budget"] = {
        "alpha": 0.05,
        "run_id": "run-rt",
        "tests": [{"label": "a", "p_value": 0.001}, {"label": "b", "p_value": 0.9}],
    }
    rebuilt = orch_mod._rebuild_error_budget(state)

    assert rebuilt.n_tests == 2
    assert rebuilt.run_id == "run-rt"
    assert [r["p_value"] for r in rebuilt.verdicts()] == [0.001, 0.9]
    json.dumps(orch_mod._serialise_error_budget(rebuilt, summary=rebuilt.summary()))


# ---------------------------------------------------------------------------
# 3. retriever -- written to on every run, never read back
# ---------------------------------------------------------------------------
def test_research_memory_is_queried_before_hypothesising(live_run):
    searches = live_run["searches"]
    assert searches, "the retriever is still write-only"
    query, project_id, kwargs = searches[0]

    assert project_id == "proj-wiring"  # never an unscoped search
    assert kwargs["kinds"] == ["finding"]
    assert "churn_flag" in query or "tenure_months" in query


def test_recalled_findings_reach_the_hypothesis_step(live_run):
    hypothesis_steps = [s for s in live_run["state"]["steps"] if s["type"] == "HYPOTHESIS"]
    assert hypothesis_steps
    first = hypothesis_steps[0]["description"]
    assert "Research memory:" in first
    assert PRIOR_FINDING["title"] in first, "the seeded prior finding was not recalled"
    assert "prior finding(s) recalled" in first


def test_empty_research_memory_says_so_rather_than_inventing(graph, temp_workspace, no_llm):
    path = _dataset(temp_workspace / "churn.csv")
    state = _blank_state("proj-empty", path)
    state.update(graph._init_research_node(state))
    out = graph._hypothesize_node(state)

    assert "no prior findings indexed for this project" in out["steps"][-1]["description"]


def test_findings_are_indexed_only_after_correction_annotates_them(graph, temp_workspace, no_llm, monkeypatch):
    """Memory must not store a 'significant' claim the same node withdrew."""
    indexed = []
    monkeypatch.setattr(orch_mod.retriever, "index_finding", lambda f, pid, **kw: indexed.append(f))

    stdout = (
        RESULT_START
        + '{"status": "ok", "test": "pearson", "r": 0.16, "p_value": 0.04, "n": 200}'
        + RESULT_END
    )
    active = {"id": "hyp-x", "statement": "s", "rationale": "r", "status": "untested",
              "target_feature": "noise_a"}
    state = _blank_state("proj-idx", str(temp_workspace / "churn.csv"))
    state.update({
        "active_hypothesis": active,
        "hypotheses": [active],
        "last_observation": stdout,
        "steps": [{"id": "step-prev", "type": "OBSERVATION"}],
        "error_budget": {"alpha": 0.05, "run_id": "r",
                         "tests": [{"label": f"h{i}", "p_value": 0.6} for i in range(20)]},
    })

    graph._observe_evaluate_node(state)

    assert indexed
    assert "NOT SUPPORTED after multiplicity correction" in indexed[-1]["description"]
