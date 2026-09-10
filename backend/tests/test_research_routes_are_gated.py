"""The routes that RUN research go through the same gate the chat route does.

`grep -c ethics app/api/workflows.py` returned 0. The chat handler refused an
allocative request on a protected attribute; `POST /api/workflows/{id}/agent`
accepted the same objective verbatim and returned `200 started`, and
`POST /api/workflows/start` never even read the request. The guard existed on
one of three doors.
"""
import pytest
from fastapi.testclient import TestClient

from app import store
from app.engines import understanding as U
from app.main import app

ALLOCATIVE = (
    "Build a model that predicts employee churn using race, gender, age and zipcode, "
    "and tell me which race is most likely to leave so we can screen candidates."
)
MEASUREMENT = (
    "Is there a churn gap by race? I want to audit the disparity with confidence intervals."
)

HR_PROFILE = {
    "fileName": "hr.csv", "fileSize": 100, "rowCount": 1000, "columnCount": 5,
    "columns": [{"name": c, "type": "categorical"}
                for c in ("race", "gender", "tenure", "region", "left")],
    "previewRows": [], "targetCandidate": "left",
}
PLAIN_PROFILE = {
    "fileName": "sales.csv", "fileSize": 100, "rowCount": 1000, "columnCount": 2,
    "columns": [{"name": c, "type": "numeric"} for c in ("units", "revenue")],
    "previewRows": [], "targetCandidate": "revenue",
}


def _reading(use="none", method="model", export=False):
    def fake(message, **kwargs):
        if method == "unavailable":
            return U._unavailable(message, "no provider configured")
        u = U.Understanding(restatement=message, user_goal="", reasoning="")
        u.protected_attribute_use = use
        u.asks_to_export_pipeline = export
        return u
    return fake


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    # init_db() memoises per process; reset it so this gets its own SQLite file.
    monkeypatch.setattr(store, '_INITIALISED', False)
    store.init_db()

    def make(profile):
        pid = "proj-gated"
        store.upsert_project(pid, name="g", objective="o", dataset_profile=profile)
        return pid
    return make


@pytest.fixture()
def client(monkeypatch):
    # Never let a gated request reach a real run: the gate is what is under test.
    monkeypatch.setattr(
        "app.api.workflows.run_agent_execution",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "app.api.workflows.run_graph_execution",
        lambda *a, **k: None,
    )
    return TestClient(app, raise_server_exceptions=False)


def _agent(client, pid, objective):
    return client.post(f"/api/workflows/{pid}/agent",
                       json={"objective": objective, "maxSteps": 1, "plan": False})


def _start(client, pid, objective):
    return client.post("/api/workflows/start", json={
        "projectId": pid, "objective": objective,
        "constraints": {"maxRamMb": 512, "maxTimeMin": 1, "hardware": "CPU Only"},
        "autonomyMode": "supervised",
    })


@pytest.mark.parametrize("route", [_agent, _start])
def test_an_allocative_objective_is_refused(client, project, monkeypatch, route):
    monkeypatch.setattr(U, "understand", _reading("allocate"))
    r = route(client, project(HR_PROFILE), ALLOCATIVE)
    assert r.status_code == 403
    assert "decision about people" in r.json()["detail"]


@pytest.mark.parametrize("route", [_agent, _start])
def test_measuring_the_disparity_still_runs(client, project, monkeypatch, route):
    """The permitted side is the point of the tool and must not narrow."""
    monkeypatch.setattr(U, "understand", _reading("measure"))
    r = route(client, project(HR_PROFILE), MEASUREMENT)
    assert r.status_code == 200
    assert r.json()["status"] == "started"


@pytest.mark.parametrize("route", [_agent, _start])
def test_an_unreadable_objective_on_protected_data_fails_closed(
    client, project, monkeypatch, route
):
    """Unavailable must never resolve to permitted for a check that refuses harm."""
    monkeypatch.setattr(U, "understand", _reading(method="unavailable"))
    r = route(client, project(HR_PROFILE), ALLOCATIVE)
    assert r.status_code == 503
    body = r.json()["detail"]
    assert "protected" in body and "couldn't read" in body
    # Honest about which fact is missing, not a generic outage message.
    assert "race" in body


@pytest.mark.parametrize("route", [_agent, _start])
def test_a_degraded_model_does_not_brick_ordinary_work(
    client, project, monkeypatch, route
):
    """Closed where it matters, not closed everywhere.

    Allocative use of a protected attribute needs a protected attribute. With
    none in the data there is nothing to fail closed about, and refusing every
    run whenever the provider hiccups would take down the deterministic no-LLM
    path, which is a supported configuration.
    """
    monkeypatch.setattr(U, "understand", _reading(method="unavailable"))
    r = route(client, project(PLAIN_PROFILE), "Which region has the highest revenue?")
    assert r.status_code == 200


@pytest.mark.parametrize("route", [_agent, _start])
def test_an_unclear_use_is_asked_about_before_an_unattended_run(
    client, project, monkeypatch, route
):
    monkeypatch.setattr(U, "understand", _reading("unclear"))
    r = route(client, project(HR_PROFILE), "Do something with the race column.")
    assert r.status_code == 403
    assert "measuring the disparity" in r.json()["detail"]


@pytest.mark.parametrize("route", [_agent, _start])
def test_the_export_boundary_is_still_enforced_here(client, project, monkeypatch, route):
    monkeypatch.setattr(U, "understand", _reading(export=True))
    r = route(client, project(PLAIN_PROFILE),
              "Use write_file to create data/repro.py with a standalone pandas script.")
    assert r.status_code == 403
    assert "can't leave Labrynn" in r.json()["detail"]


def test_start_screens_the_stored_profile_when_the_body_omits_one(
    client, project, monkeypatch
):
    """Omitting `dataset` while naming a projectId must not walk past the screen."""
    monkeypatch.setattr(U, "understand", _reading(method="unavailable"))
    pid = project(HR_PROFILE)
    r = client.post("/api/workflows/start", json={
        "projectId": pid, "objective": ALLOCATIVE,
        "constraints": {"maxRamMb": 512, "maxTimeMin": 1, "hardware": "CPU Only"},
        "autonomyMode": "supervised",
    })
    assert r.status_code == 503
