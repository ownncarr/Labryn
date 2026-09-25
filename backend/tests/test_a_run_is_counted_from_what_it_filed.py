"""`runs.state` has two writers with two meanings, and four readers believed one.

MEASURED over 291 live runs by BUILD_PERSIST2 §8.3. `run_graph.record_result`
saves `result.state` — the per-run COUNTERS (`gate_refusals`, `rate_clashes`,
`unwalked_paths`) — while `api/workflows` saves `{**result.to_dict(), …}`. Two
writers, one column, two meanings, and **137 of 143 rows hold the counter
form.** Nothing was LOST, because the graph carries the result; but every
reader that lifted a key out of `run["state"]` without the second carrier read
a fact about the WRITER as a fact about the run:

    stepCount        0 for 285 of 291 runs, 280 of which HAVE steps
    pipelineId       present on 4 of 291
    preRegistration  present on 4 of 291
    bindings.cites   present on ZERO -- the key has never been written there

The first is the largest single wrong number that audit found: the run list
told the user that almost every run this product had ever done produced
nothing.

THE INVARIANT, and it names no domain, no benchmark and no column:

    A FACT THE RUN FILED IS READ FROM WHERE IT WAS FILED. The tables are the
    truth for counts; the output node is the truth for what the run recorded
    about its result; the state blob is the FALLBACK -- not the other way
    round, and not merged. Two carriers of one fact must have a stated
    precedence or they become two facts.

NOTHING HERE IS COMPUTED. Every assertion is that an already-filed fact reaches
a reader. A test that re-derived one would be checking arithmetic, and the
defect was never arithmetic.

The runs below are built with the COUNTER form of `state` on purpose: that is
what 137 of 143 live rows hold, so a fixture that wrote the result form would
have been testing the six.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines import run_graph
from app.engines.graph import Graph, Node

PID = "proj-counted"

#: What `record_result` actually saves: counters, not a result.
COUNTERS = {"gate_refusals": 0, "rate_clashes": 0, "unwalked_paths": []}


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="counted")
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _run(run_id: str, *, steps: int = 0, findings: int = 0, state=COUNTERS):
    store.create_run(run_id, PID, "an objective")
    for i in range(steps):
        store.append_step(run_id, PID, i, {
            "id": f"{run_id}-s{i}", "type": "EXECUTION", "title": "t",
            "description": "d",
        })
    for i in range(findings):
        store.save_finding(run_id, PID, {
            "id": f"{run_id}-f{i}", "statement": "s", "confidence": 0.5,
        })
    store.save_run_state(run_id, dict(state))
    store.finish_run(run_id, "complete")
    return run_id


def _output_node(run_id: str, attrs: dict):
    """What `record_result` writes on every path, without running a whole loop."""
    g = Graph("run", PID)
    g.add_node(Node(id=f"output:{run_id}", kind=run_graph.OUTPUT,
                    label="an answer", attrs=attrs))
    store.save_run_graph(PID, run_id, g)


def _listed(client, run_id: str) -> dict:
    rows = client.get(f"/api/projects/{PID}/runs").json()
    return next(r for r in rows if r["id"] == run_id)


# ---------------------------------------------------------------------------
# 1. The count comes from the table
# ---------------------------------------------------------------------------
def test_a_run_that_filed_steps_is_not_reported_as_having_none(client):
    _run("run-with-steps", steps=3, findings=2)
    row = _listed(client, "run-with-steps")
    assert row["stepCount"] == 3, (
        f"the run filed 3 steps and the list says {row['stepCount']} — this is "
        "the product telling the user the run produced nothing"
    )
    assert row["findingCount"] == 2


def test_a_run_that_filed_nothing_still_reports_zero(client):
    """The control. Over-reporting would be a different wrong number."""
    _run("run-empty")
    row = _listed(client, "run-empty")
    assert row["stepCount"] == 0 and row["findingCount"] == 0


def test_the_table_wins_over_a_blob_that_disagrees(client):
    """Stated precedence, exercised where the two carriers CONFLICT — which is
    the only place a precedence is observable at all."""
    _run("run-disagree", steps=2,
         state={**COUNTERS, "steps": [{"id": "a"}] * 9, "findings": [{"id": "b"}] * 9})
    row = _listed(client, "run-disagree")
    assert row["stepCount"] == 2, "the blob overrode the table it disagrees with"


def test_the_blob_is_still_the_fallback(client):
    """A run with no rows and a result-shaped blob keeps today's answer. The
    fix is a fallback ORDER, not a deletion of the old carrier."""
    _run("run-blob-only", state={**COUNTERS, "steps": [{"id": "a"}, {"id": "b"}]})
    assert _listed(client, "run-blob-only")["stepCount"] == 2


# ---------------------------------------------------------------------------
# 2. The output node is the second carrier, and it is preferred
# ---------------------------------------------------------------------------
def test_output_attrs_reads_what_the_run_recorded(client):
    _run("run-node")
    _output_node("run-node", {"pipelineId": "pipe-7", "preRegistration": [{"h": "x"}]})
    got = run_graph.output_attrs(PID, "run-node")
    assert got.get("pipelineId") == "pipe-7"


def test_output_attrs_on_a_run_with_no_graph_is_empty_not_an_error(client):
    _run("run-nograph")
    assert run_graph.output_attrs(PID, "run-nograph") == {}
    assert run_graph.output_attrs("no-such-project", "no-such-run") == {}


def test_the_replay_button_is_offered_when_the_node_earned_it(client):
    """`pipelineId` was present in the blob on 4 of 291 runs, so the one honest
    "re-run this" button a finished run can offer was missing from the rest."""
    _run("run-replay", steps=1)
    _output_node("run-replay", {"pipelineId": "pipe-9", "pipelineNote": "note"})
    body = client.get(
        "/api/runs/inspect", params={"projectId": PID, "runId": "run-replay"}
    ).json()["replay"]
    assert body["pipelineId"] == "pipe-9"
    assert body["pipelineRunUrl"] == "/api/pipelines/pipe-9/run"
    assert body["pipelineNote"] == "note"


def test_no_pipeline_anywhere_offers_no_button(client):
    _run("run-noreplay", steps=1)
    body = client.get(
        "/api/runs/inspect", params={"projectId": PID, "runId": "run-noreplay"}
    ).json()["replay"]
    assert body["pipelineId"] == "" and body["pipelineRunUrl"] == ""


def test_a_handoff_carries_forward_what_the_node_recorded(client, temp_workspace):
    """`state["bindings"]` has been written ZERO times, so this loop has always
    had nothing to iterate and a handoff has never carried a citation."""
    from app.engines import handoff

    _run("run-cites")
    store.append_step("run-cites", PID, 0, {
        "id": "run-cites-s0", "type": "EXECUTION", "title": "t", "description": "d",
        "agentAction": {"index": 0, "tool": "inspect_rows", "observation": "41.2"},
    })
    _output_node("run-cites", {
        "bindings": {"cites": [
            {"ref": "step-0:inspect_rows", "value": "41.2", "grounded": True},
            {"ref": "step-0:inspect_rows", "value": "9.9", "grounded": False},
        ]},
    })
    # Called by name: the assertion is about the READ, not about whatever else
    # a full handoff assembles. `run_ids` scopes it, as the product does.
    got = handoff._cited(PID, {"run-cites"})
    assert any(r.get("ref") == "step-0:inspect_rows" for r in got), (
        "a grounded citation the run recorded did not reach the handoff"
    )
    assert all(r.get("value") != "9.9" for r in got), "an ungrounded row was carried"


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1. The precedence is about carriers, not about content."""
    import inspect

    from app.api import projects

    src = inspect.getsource(store.run_output_counts) + inspect.getsource(
        run_graph.output_attrs)
    for word in ("blade", "kiln", "churn", "titanic", "blade_cm"):
        assert word not in src.lower()
