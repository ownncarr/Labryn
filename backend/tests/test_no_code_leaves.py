"""Generated source never leaves this router, on any path, at any depth.

`GET /api/projects/{id}/runs` returned 39,828 characters of generated Python
from a real saved project: it serves the persisted run `state` verbatim, and
`state` had never been through the step redactor. `redact_step` stripped exactly
one field (`codeSnippet`) on exactly one of the paths that serve steps, so
`agentAction.args.code` went out on every path including that one. And
`GET /api/projects` was safe only by accident — its Pydantic response_model
happens not to declare `agentAction`, so one added field would have leaked too.

The product rule is "code is never shown". A rule enforced by remembering to
call a helper is a rule that gets forgotten on the fourth serialiser, so it is
enforced here by shape: every JSON body this router returns is walked.
"""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.projects import scrub
from app.api.router import api_router

PIPELINE = (
    "import pandas as pd\n"
    "import numpy as np\n"
    "from scipy import stats\n"
    "df = pd.read_csv(DATASET_PATH)\n"
    "corr, pval = stats.pointbiserialr(df['churn'], df['tenure_months'])\n"
)


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-leak", name="leak")
    store.create_run("run-leak", "proj-leak", "find the churn driver")
    step = {
        "id": "run-leak-agent-1",
        "type": "run_python",
        "title": "Test the association",
        "stdout": "pearson r = -0.2376",
        "groundingKind": "sandbox_stdout",
        "codeSnippet": PIPELINE,
        "agentAction": {"tool": "run_python", "args": {"code": PIPELINE}},
    }
    store.append_step("run-leak", "proj-leak", 1, step)
    store.save_run_state("run-leak", {
        "steps": [step],
        "findings": [{"id": "f1", "title": "tenure is associated with churn"}],
        "active_code_snippet": PIPELINE,
    })
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _assert_no_source(body: str, where: str):
    for marker in ("import pandas", "pd.read_csv", "pointbiserialr", "from scipy"):
        assert marker not in body, f"{where} leaked generated source ({marker})"


@pytest.mark.parametrize("path", [
    "/api/projects",
    "/api/projects/proj-leak",
    "/api/projects/proj-leak/runs",
    "/api/projects/proj-leak/tasks",
    "/api/projects/proj-leak/research-state",
    "/api/projects/proj-leak/gate-results",
    "/api/projects/proj-leak/plans",
])
def test_no_response_from_this_router_contains_generated_source(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    _assert_no_source(r.text, path)


def test_the_runs_endpoint_no_longer_ships_the_run_state_at_all(client):
    body = client.get("/api/projects/proj-leak/runs").json()
    assert body and "state" not in body[0], (
        "the state blob is the engine's working memory; this endpoint answers "
        "'which run produced which result'"
    )
    assert body[0]["stepCount"] == 1


def test_nested_agent_action_code_is_stripped_too(client):
    """The field `redact_step` never covered, on the path it was called from."""
    steps = client.get("/api/projects/proj-leak").json()["steps"]
    if steps:  # the response_model may drop agentAction; the scrub must not rely on it
        assert "code" not in json.dumps(steps[0].get("agentAction") or {})


def test_the_scrub_reaches_any_depth():
    nested = {"a": [{"b": {"c": {"codeSnippet": PIPELINE, "keep": 1}}}]}
    cleaned = scrub(nested)
    assert "import pandas" not in json.dumps(cleaned)
    assert cleaned["a"][0]["b"]["c"]["keep"] == 1


def test_the_guard_is_the_route_class_not_a_convention():
    """Every endpoint here inherits it; a new one cannot forget to call a helper."""
    from app.api.projects import NoSourceRoute, router

    assert router.route_class is NoSourceRoute
    assert all(isinstance(r, NoSourceRoute) for r in router.routes)
