"""A write stays inside the object its URL names, and a failure looks like one.

There is no authentication on this API, so "IDOR" is not the bug class — every
id is reachable by anyone who can reach the port. What matters is which
guessable id lets one object CHANGE another, and which failures come back as an
unhandled 500 that the browser reports as a CORS error instead.

Measured before this file existed:

    POST /api/workflows/start {"projectId": <someone else's>, ...}
        -> 200, that project's objective replaced and its autonomy escalated
           from `supervised` to `autonomous`, then an unattended run queued
    POST /api/projects/<unknown>/messages     -> 500, plain text, no CORS header
    GET  /api/workspace/<id>/file?path=a%00.csv -> 500, plain text, no CORS header
    GET  /api/datasets/..%5Coutside/lineage   -> 500, plain text, no CORS header
    GET  /api/datasets/profile?projectId=<any> -> created a workspace directory
           that `delete_project` can never remove (11 orphans on the machine)
"""
import pytest
from fastapi.testclient import TestClient

from app import store
from app.api import workflows as W
from app.config import settings
from app.main import app as real_app

ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return TestClient(real_app, raise_server_exceptions=False)


@pytest.fixture()
def quiet_runs(monkeypatch):
    """No gate call, no graph execution — this file is about the WRITE."""
    async def _no_gate(*a, **k):
        return None

    async def _no_run(*a, **k):
        return None

    monkeypatch.setattr(W, "gate_objective", _no_gate)
    monkeypatch.setattr(W, "run_graph_execution", _no_run)


# ---------------------------------------------------------------------------
# Cross-object writes
# ---------------------------------------------------------------------------
def test_workflows_start_cannot_rewrite_an_existing_project(client, quiet_runs):
    store.upsert_project("proj-victim", name="mine", objective="ORIGINAL OBJECTIVE",
                         autonomy_mode="supervised",
                         dataset_profile={"fileName": "mine.csv", "rowCount": 3,
                                          "columnCount": 1, "columns": []})
    r = client.post("/api/workflows/start", json={
        "projectId": "proj-victim",
        "objective": "HIJACKED find churn drivers",
        "autonomyMode": "autonomous",
        "dataset": {"fileName": "theirs.csv", "fileSize": 1, "rowCount": 1,
                    "columnCount": 1, "columns": []},
        "constraints": {"maxRamMb": 4096, "maxTimeMin": 60},
    })
    assert r.status_code in (200, 403, 409)
    row = store.get_project("proj-victim")
    assert row["objective"] == "ORIGINAL OBJECTIVE", "the objective was rewritten by id"
    assert row["autonomyMode"] == "supervised", (
        "autonomy was ESCALATED to unattended on someone else's workspace"
    )
    assert row["datasetProfile"]["fileName"] == "mine.csv", "the dataset was replaced"


def test_workflows_start_still_creates_a_fresh_project(client, quiet_runs):
    """Fill-in, not freeze: the create case must keep working."""
    r = client.post("/api/workflows/start", json={
        "objective": "why do users churn", "autonomyMode": "autonomous",
        "constraints": {"maxRamMb": 4096, "maxTimeMin": 60},
    })
    assert r.status_code == 200
    row = store.get_project(r.json()["projectId"])
    assert row["objective"] == "why do users churn"
    assert row["autonomyMode"] == "autonomous"


def test_an_empty_objective_on_an_existing_project_is_filled_in(client, quiet_runs):
    """A workspace made by chatting has no objective; starting a run may set one."""
    store.upsert_project("proj-blank", name="blank", objective="")
    client.post("/api/workflows/start", json={
        "projectId": "proj-blank", "objective": "why do users churn",
        "autonomyMode": "supervised", "constraints": {"maxRamMb": 512, "maxTimeMin": 5},
    })
    assert store.get_project("proj-blank")["objective"] == "why do users churn"


# ---------------------------------------------------------------------------
# Failures that were 500s, and 500s that escaped CORS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("call,expected", [
    (lambda c: c.post("/api/projects/proj-nope-xyz/messages",
                      json={"role": "user", "content": "hi"}, headers=ORIGIN), 404),
    (lambda c: c.get("/api/workspace/proj-nope/file",
                     params={"path": "data\x00.csv"}, headers=ORIGIN), 400),
    (lambda c: c.get("/api/datasets/..%5Coutside/lineage", headers=ORIGIN), 400),
    (lambda c: c.get("/api/datasets/profile",
                     params={"path": "a.csv", "projectId": "proj-nope"},
                     headers=ORIGIN), 404),
    (lambda c: c.post("/api/projects", json={"name": "x" * 200_000}, headers=ORIGIN), 400),
])
def test_a_hostile_request_is_a_handled_status_with_cors_on_it(client, call, expected):
    response = call(client)
    assert response.status_code == expected, response.text
    assert response.status_code != 500
    assert "application/json" in response.headers.get("content-type", "")
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000", (
        "an unhandled exception escapes CORSMiddleware, so the browser reports a "
        "CORS failure and the real error is invisible"
    )


def test_an_unhandled_error_is_json_and_carries_cors(client, monkeypatch):
    """The catch-all, proved with a route made to explode.

    `ServerErrorMiddleware` sits outside `CORSMiddleware`, so converting the
    exception THERE would not have fixed the header. It is converted in the
    route handler, which is innermost.
    """
    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(store, "list_projects", boom)
    response = client.get("/api/projects", headers=ORIGIN)
    assert response.status_code == 500
    assert response.json()["error"] == "RuntimeError"
    assert "kaboom" not in response.text, "the internal message is not the user's business"
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


# ---------------------------------------------------------------------------
# A read must not create, and a deleted workspace must stay deleted
# ---------------------------------------------------------------------------
def test_no_get_creates_a_workspace_directory(client):
    store.upsert_project("proj-real", name="real")
    before = {p.name for p in settings.WORKSPACE_ROOT.iterdir()}
    for url, params in [
        ("/api/datasets/profile", {"path": "a.csv", "projectId": "proj-ghost"}),
        ("/api/workspace/proj-ghost/files", None),
        ("/api/workspace/proj-ghost/file", {"path": "a.csv"}),
        ("/api/datasets/proj-ghost/lineage", None),
        ("/api/projects/proj-ghost", None),
        ("/api/projects/proj-ghost/runs", None),
    ]:
        client.get(url, params=params)
    after = {p.name for p in settings.WORKSPACE_ROOT.iterdir()}
    assert after == before, f"a READ created {sorted(after - before)}"


def test_a_run_that_outlives_its_deleted_workspace_takes_the_directory_with_it():
    """DELETE rmtree'd it; the in-flight run re-created `plots/` and `state/`.

    `delete_project` returns early once the row is gone, so the directory was
    permanent. The end of the run is the only moment both facts are known.
    """
    root = settings.WORKSPACE_ROOT / "proj-gone"
    (root / "plots").mkdir(parents=True, exist_ok=True)
    (root / "state").mkdir(parents=True, exist_ok=True)
    assert store.get_project("proj-gone") is None
    assert W._finalise_project("proj-gone", "ready") is False
    assert not root.exists(), "the run's re-created directory survived it"
    assert store.get_project("proj-gone") is None, "and the row was not resurrected"


def test_a_live_project_is_never_removed_by_that_path(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-live", name="live")
    root = settings.WORKSPACE_ROOT / "proj-live"
    root.mkdir(parents=True, exist_ok=True)
    assert W._finalise_project("proj-live", "ready") is True
    assert root.exists()


# ---------------------------------------------------------------------------
# Run ids
# ---------------------------------------------------------------------------
def test_a_colliding_run_id_is_redrawn_not_raised(client, quiet_runs, monkeypatch):
    """`create_run` refuses another project's id; a route must not 500 on that.

    Project B reusing project A's run id used to empty A's model list through
    the `models.run_id` cascade. Refusing is correct — but `run-<8 hex>` is 32
    bits, so the birthday collision arrives around 77,000 runs, and an
    uncaught ValueError inside a route is a 500 for an ordinary event.
    """
    store.upsert_project("proj-a", name="a")
    store.upsert_project("proj-b", name="b")
    store.create_run("run-dupe0100", "proj-a", "A's run")

    ids = iter(["dupe0100" + "0" * 24, "fresh999" + "0" * 24])
    monkeypatch.setattr(W.uuid, "uuid4", lambda: type("U", (), {"hex": next(ids)})())

    r = client.post("/api/workflows/start", json={
        "projectId": "proj-b", "objective": "B's run", "autonomyMode": "supervised",
        "constraints": {"maxRamMb": 512, "maxTimeMin": 5},
    })
    assert r.status_code == 200, r.text
    assert r.json()["runId"] == "run-fresh999"
    with store.connect() as conn:
        owner = conn.execute("SELECT project_id FROM runs WHERE id = 'run-dupe0100'").fetchone()
    assert owner["project_id"] == "proj-a", "A's run was taken over"
