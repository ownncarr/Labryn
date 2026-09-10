"""The API surface must actually carry the new subsystems' signals.

These tests do not re-test the engines (they have their own suites). They prove
the wiring is REACHED: that run_graph_execution streams the new state keys, that
gate verdicts land in SQLite, and that the endpoint serves them back — all with
no LLM configured, which is the shipping configuration today.
"""
import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import workflows
from app.api.router import api_router


@pytest.fixture()
def db(temp_workspace, monkeypatch):
    """Isolated SQLite file. init_db() memoises per process, so reset the flag."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return temp_workspace


@pytest.fixture()
def client(db):
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


class _StubGraph:
    """Stands in for orchestrator.app: replays fixed node outputs.

    Using a stub here is deliberate — the point is that run_graph_execution
    forwards whatever the graph emits, not what this particular graph computes.
    """

    def __init__(self, chunks):
        self._chunks = chunks

    def stream(self, state, config=None):
        return iter(self._chunks)


def _drain(queue: asyncio.Queue) -> list[dict]:
    out = []
    while not queue.empty():
        out.append(json.loads(queue.get_nowait()))
    return out


async def _run(monkeypatch, project_id, chunks, run_id="run-wiring"):
    monkeypatch.setattr(
        workflows, "orchestrator", type("O", (), {"app": _StubGraph(chunks)})()
    )
    state = {"project_id": project_id, "run_id": run_id, "objective": "o", "steps": []}
    workflows.active_workflows[project_id] = dict(state)
    queue: asyncio.Queue = asyncio.Queue()
    workflows.active_event_queues[project_id] = [queue]
    store.upsert_project(project_id, objective="o")
    store.create_run(run_id, project_id, "o")
    await workflows.run_graph_execution(project_id, state)
    return _drain(queue)


# ---------------------------------------------------------------------------
# 1. SSE emits the new state keys
# ---------------------------------------------------------------------------
async def test_error_budget_and_context_reach_the_stream(db, monkeypatch, no_llm):
    budget = {"n_tests": 3, "alpha": 0.05, "n_bh_significant": 1}
    context = {"sections": ["dataset_profile"], "tokens_used": 812}

    events = await _run(
        monkeypatch,
        "proj-sse",
        [{"observe_evaluate": {"error_budget": budget, "context_package": context}}],
    )
    by_type = {e["event"]: e["data"] for e in events}

    assert by_type["error_budget_updated"]["errorBudget"] == budget
    assert by_type["context_updated"]["contextPackage"] == context
    assert "workflow_completed" in by_type


async def test_absent_keys_emit_nothing(db, monkeypatch, no_llm):
    """The orchestrator does not have to produce these. Absence is not an error."""
    events = await _run(monkeypatch, "proj-quiet", [{"hypothesize": {"hypotheses": []}}])
    kinds = {e["event"] for e in events}

    assert kinds & {"error_budget_updated", "context_updated", "gate_results_updated"} == set()
    assert "workflow_completed" in kinds
    assert "error" not in kinds


async def test_falsy_context_package_is_not_emitted(db, monkeypatch, no_llm):
    """Initial state carries context_package={} — an empty package is not news."""
    events = await _run(monkeypatch, "proj-empty", [{"init_research": {"context_package": {}}}])

    assert "context_updated" not in {e["event"] for e in events}


async def test_non_serialisable_signal_does_not_kill_the_run(db, monkeypatch, no_llm):
    """A subsystem parking an object in state must not fail the whole workflow."""

    class Opaque:
        def __str__(self):
            return "opaque-budget"

    # is_complete=True is what a real graph's terminal node sets; the run status
    # is read from it now, so a stub that never sets it is an incomplete run.
    events = await _run(
        monkeypatch, "proj-opaque",
        [{"observe_evaluate": {"error_budget": Opaque(), "is_complete": True}}],
    )
    by_type = {e["event"]: e["data"] for e in events}

    assert by_type["error_budget_updated"]["errorBudget"] == "opaque-budget"
    assert "error" not in by_type
    assert store.latest_run("proj-opaque")["status"] == "complete"


# ---------------------------------------------------------------------------
# 2 + 3. Gate verdicts are persisted by the run and served by the endpoint
# ---------------------------------------------------------------------------
GATE = {
    "safe": False,
    "summary": "1 unsupported claim(s)",
    "claims_checked": 2,
    "blocking_count": 1,
    "verdicts": [{"kind": "causal", "verdict": "UNGROUNDED", "blocks": True}],
}


async def test_run_persists_gate_results_from_run_level_key(db, monkeypatch, no_llm):
    await _run(
        monkeypatch,
        "proj-gate",
        [{"observe_evaluate": {"gate_results": [{**GATE, "finding_id": "find-1"}]}}],
    )
    rows = store.project_gate_results("proj-gate")

    assert len(rows) == 1
    assert rows[0]["findingId"] == "find-1"
    assert rows[0]["gate"]["blocking_count"] == 1


async def test_run_persists_gate_attached_to_a_finding_without_duplicating(
    db, monkeypatch, no_llm
):
    """findings is cumulative across chunks, so the same gate arrives repeatedly."""
    finding = {"id": "find-9", "title": "x", "gate": GATE}
    await _run(
        monkeypatch,
        "proj-gate2",
        [
            {"observe_evaluate": {"findings": [finding]}},
            {"next_actions": {"findings": [finding]}},
        ],
    )
    rows = store.project_gate_results("proj-gate2")

    assert len(rows) == 1, "re-emitted verdict must overwrite, not pile up"
    assert rows[0]["findingId"] == "find-9"


async def test_gate_results_endpoint_serves_what_the_run_persisted(
    client, monkeypatch, no_llm
):
    await _run(
        monkeypatch,
        "proj-api",
        [{"observe_evaluate": {"gate_results": [{**GATE, "finding_id": "find-1"}]}}],
    )

    res = client.get("/api/projects/proj-api/gate-results")
    assert res.status_code == 200
    body = res.json()
    assert body[0]["findingId"] == "find-1"
    assert body[0]["gate"]["safe"] is False
    assert body[0]["createdAt"]


def test_gate_results_endpoint_is_empty_not_404_for_a_clean_project(client):
    store.upsert_project("proj-clean", objective="o")

    res = client.get("/api/projects/proj-clean/gate-results")
    assert res.status_code == 200
    assert res.json() == []


def test_gate_rows_die_with_their_project(db):
    store.upsert_project("proj-cascade", objective="o")
    store.save_gate_result("proj-cascade", "find-1", GATE)
    assert store.stats()["gate_results"] == 1

    store.delete_project("proj-cascade")
    assert store.project_gate_results("proj-cascade") == []
    assert store.stats()["gate_results"] == 0


# ---------------------------------------------------------------------------
# No-LLM path
# ---------------------------------------------------------------------------
def test_no_llm_end_to_end_through_the_real_graph(client, no_llm, temp_workspace):
    """With no API key configured, start -> graph -> persisted run still completes.

    This runs the real orchestrator, not a stub: the guarantee under test is that
    nothing in the API path requires a model to finish a run.
    """
    import csv
    import random

    csv_path = temp_workspace / "tiny.csv"
    random.seed(0)
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["feature_a", "feature_b", "target"])
        for i in range(40):
            writer.writerow([i, round(random.random(), 4), i % 2])

    res = client.post(
        "/api/workflows/start",
        json={
            "objective": "Which feature relates to target?",
            "projectId": "proj-nollm",
            "dataset": {
                "fileName": "tiny.csv",
                "fileSize": csv_path.stat().st_size,
                "rowCount": 40,
                "columnCount": 3,
                "filePath": str(csv_path),
            },
        },
    )
    assert res.status_code == 200, res.text
    # TestClient runs background tasks before returning, so the run is finished.
    run = store.latest_run("proj-nollm")
    assert run is not None
    assert run["status"] == "complete", run.get("error")

    # And the new endpoint is reachable for that project regardless of gate output.
    assert client.get("/api/projects/proj-nollm/gate-results").status_code == 200
