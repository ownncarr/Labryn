"""The signal API over HTTP, against the REAL app.

Mounted from `app.main.app` rather than a hand-built FastAPI, because the two
things most likely to go wrong here are wiring, not logic: a router that was
never included, and a `response_model` that silently drops a field it did not
declare (which is exactly how `Finding.gate` was computed on every finding and
never once served).
"""
import pytest
from fastapi.testclient import TestClient

from app import store
from app.engines import signals as sig
from app.engines.pipeline_engine import PipelineEngine
from app.main import app as real_app

pytestmark = pytest.mark.slow

PID = "proj-sigapi"

#: Every field the vision calls mandatory on every read.
MANDATORY = (
    "slug", "name", "value", "version", "state", "usable", "computedAt", "ageSec",
    "staleAfterSec", "confidence", "confidenceBasis", "confidenceMeaning",
    "evidenceCount", "producedByRun", "retraction", "refresh", "inputs",
)


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="sigapi")
    (temp_workspace / PID / "data").mkdir(parents=True, exist_ok=True)
    return TestClient(real_app, raise_server_exceptions=False)


def _pipeline(name="p", value="0.78"):
    dataset = store.settings.WORKSPACE_ROOT / PID / "data" / f"{name}.csv"
    dataset.write_text("a\n1\n", encoding="utf-8")
    code = (
        "import json, pandas as pd\n"
        f"df = pd.read_csv(r'{dataset}')\n"
        f"print('<<<LABRYNN_RESULT>>>' + json.dumps({{'r': {value}}}) + '<<<END>>>')\n"
    )
    pid = PipelineEngine.from_agent_steps(
        PID, name, [{"tool": "run_python", "ok": True, "thought": "t", "args": {"code": code}}],
        dataset_path=str(dataset),
    )
    return pid, f"data/{name}.csv"


def _declare(client, slug, *, inputs=(), interval=None, stale_after=86400):
    pipeline_id, rel = _pipeline(name=slug)
    body = {
        "slug": slug, "pipelineId": pipeline_id, "name": slug.replace("-", " ").title(),
        "outputSpec": {"step": 0, "key": "r", "kind": "number"},
        "datasetPath": rel, "inputs": list(inputs), "staleAfterSec": stale_after,
    }
    if interval:
        body["intervalSec"] = interval
    response = client.post(f"/api/projects/{PID}/signals", json=body)
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
def test_the_envelope_carries_every_mandatory_field(client):
    _declare(client, "demand")
    body = client.get("/v1/signals/demand").json()
    missing = [f for f in MANDATORY if f not in body]
    assert not missing, (
        f"the response_model dropped {missing}. FastAPI strips undeclared attributes — "
        "that is how a computed gate verdict came to be silently discarded."
    )
    assert set(body["refresh"]) >= {"lastAttemptAt", "lastOutcome", "consecutiveFailures",
                                    "failingSince", "lastError", "nextDueAt"}


def test_there_is_no_read_that_returns_a_value_without_its_state(client):
    _declare(client, "supply")
    client.post("/api/signals/supply/refresh")
    for url in ("/v1/signals/supply", f"/api/projects/{PID}/signals"):
        payload = client.get(url).json()
        for item in (payload if isinstance(payload, list) else [payload]):
            assert "value" in item and item["state"] in sig.STATES
            assert isinstance(item["usable"], bool)


def test_the_full_loop_declare_refresh_read(client):
    _declare(client, "ai-infrastructure-demand")
    before = client.get("/v1/signals/ai-infrastructure-demand").json()
    assert before["state"] == "never_computed" and before["value"] is None

    refreshed = client.post("/api/signals/ai-infrastructure-demand/refresh")
    assert refreshed.status_code == 200, refreshed.text
    after = client.get("/v1/signals/ai-infrastructure-demand").json()
    assert after["value"] == 0.78
    assert after["state"] == "current" and after["usable"] is True
    assert after["version"] == 1
    assert after["producedByRun"], "a value must name the run that computed it"
    assert after["confidence"] is None and after["confidenceBasis"] == "not_computed", (
        "a single reading with no interval has NO basis, and null is the honest answer"
    )
    history = client.get("/v1/signals/ai-infrastructure-demand/history").json()
    assert [h["version"] for h in history] == [1]


def test_the_retraction_demo(client):
    """Retract the upstream, hit the downstream's URL, get usable:false + a name."""
    _declare(client, "ai-capex-announcements")
    _declare(client, "component-cost-outlook", inputs=["ai-capex-announcements"])
    client.post("/api/signals/ai-capex-announcements/refresh")
    client.post("/api/signals/component-cost-outlook/refresh")
    assert client.get("/v1/signals/component-cost-outlook").json()["usable"] is True

    retracted = client.post("/api/signals/ai-capex-announcements/retract",
                            json={"reason": "the publisher withdrew the underlying release"})
    assert retracted.status_code == 200, retracted.text

    down = client.get("/v1/signals/component-cost-outlook").json()
    assert down["usable"] is False
    assert down["state"] == "input_retracted"
    assert "ai-capex-announcements" in down["staleReason"]
    assert down["confidence"] is None

    strict = client.get("/v1/signals/component-cost-outlook", params={"require": "current"})
    assert strict.status_code == 409, "an integrator can choose to fail loudly"
    assert strict.json()["detail"]["state"] == "input_retracted"

    problems = client.get("/v1/signals", params={"problems": 1}).json()
    assert "component-cost-outlook" in [s["slug"] for s in problems]
    assert "ai-capex-announcements" in [s["slug"] for s in problems]

    lineage = client.get("/api/signals/component-cost-outlook/lineage").json()
    assert lineage["inputs"][0]["slug"] == "ai-capex-announcements"
    assert lineage["inputs"][0]["state"] == "retracted"


def test_a_retraction_needs_a_reason(client):
    _declare(client, "unexplained")
    client.post("/api/signals/unexplained/refresh")
    assert client.post("/api/signals/unexplained/retract", json={"reason": ""}).status_code == 422
    assert client.post("/api/signals/unexplained/retract", json={"reason": "   "}).status_code == 409


def test_the_delete_dialog_can_name_the_collateral(client, temp_workspace):
    """Deleting a workspace is absolute; doing it silently is not acceptable."""
    quiet = client.get(f"/api/projects/{PID}/signals/dependents").json()
    assert quiet["dependents"] == [] and quiet["warning"] == ""

    store.upsert_project("proj-downstream", name="downstream")
    (temp_workspace / "proj-downstream" / "data").mkdir(parents=True, exist_ok=True)
    far_dataset = temp_workspace / "proj-downstream" / "data" / "far.csv"
    far_dataset.write_text("a\n1\n", encoding="utf-8")
    far_pipeline = PipelineEngine.from_agent_steps(
        "proj-downstream", "far",
        [{"tool": "run_python", "ok": True, "thought": "t",
          "args": {"code": f"import pandas as pd\nprint(len(pd.read_csv(r'{far_dataset}')))\n"}}],
        dataset_path=str(far_dataset),
    )
    _declare(client, "upstream-thing")
    sig.create_signal("proj-downstream", slug="far-downstream", pipeline_id=far_pipeline,
                      output_spec={"step": 0, "key": "r"}, inputs=["upstream-thing"])

    warned = client.get(f"/api/projects/{PID}/signals/dependents").json()
    assert [d["slug"] for d in warned["dependents"]] == ["far-downstream"]
    assert "stop being usable" in warned["warning"]


def test_a_duplicate_slug_is_refused(client):
    _declare(client, "taken")
    pipeline_id, rel = _pipeline(name="second")
    again = client.post(f"/api/projects/{PID}/signals", json={
        "slug": "taken", "pipelineId": pipeline_id,
        "outputSpec": {"step": 0, "key": "r"}, "datasetPath": rel,
    })
    assert again.status_code == 409, "the slug is the permanent external name"


def test_a_signal_over_a_pipeline_in_another_workspace_is_refused(client):
    store.upsert_project("proj-elsewhere", name="elsewhere")
    pipeline_id, rel = _pipeline(name="mine")
    response = client.post("/api/projects/proj-elsewhere/signals", json={
        "slug": "borrowed", "pipelineId": pipeline_id, "outputSpec": {"step": 0, "key": "r"},
    })
    assert response.status_code == 409


def test_patch_changes_the_cadence_and_enforces_the_floor(client):
    _declare(client, "cadence-change", interval=600)
    ok = client.patch("/api/signals/cadence-change", json={"intervalSec": 1800})
    assert ok.status_code == 200 and ok.json()["refresh"]["intervalSec"] == 1800
    assert client.patch("/api/signals/cadence-change", json={"intervalSec": 5}).status_code == 409
    off = client.patch("/api/signals/cadence-change", json={"enabled": False})
    assert off.json()["refresh"]["enabled"] is False


def test_the_tick_endpoint_runs_one_pass(client):
    _declare(client, "ticked", interval=600)
    response = client.post("/v1/internal/tick")
    assert response.status_code == 200, response.text
    assert response.json()["refreshed"] == 1
    assert client.get("/v1/signals/ticked").json()["state"] == "current"


def test_unknown_signals_are_404_not_an_empty_envelope(client):
    assert client.get("/v1/signals/no-such-thing").status_code == 404
    assert client.get("/v1/signals/no-such-thing/history").status_code == 404
    assert client.post("/api/signals/no-such-thing/refresh").status_code == 404
    assert client.patch("/api/signals/no-such-thing", json={"enabled": True}).status_code == 404


def test_the_signal_routes_are_behind_the_same_redaction_as_everything_else(client):
    """A new router included after `harden` runs is served with no redaction."""
    from app.api import projects as P
    from fastapi.routing import APIRoute

    found = []

    def walk(routes):
        for route in routes:
            if isinstance(route, APIRoute):
                if route.path.startswith(("/v1/signals", "/api/signals", "/api/projects/{project_id}/signals")):
                    found.append((route.path, isinstance(route, P.NoSourceRoute)))
            elif hasattr(route, "original_router"):
                walk(route.original_router.routes)
            elif hasattr(route, "routes"):
                walk(route.routes)

    walk(real_app.routes)
    assert found, "the signal routers are not mounted on the app at all"
    unguarded = [p for p, guarded in found if not guarded]
    assert not unguarded, f"{unguarded} bypass NoSourceRoute"


# ---------------------------------------------------------------------------
# The defects that were only visible over HTTP
# ---------------------------------------------------------------------------
def _nan_pipeline(name):
    dataset = store.settings.WORKSPACE_ROOT / PID / "data" / (name + ".csv")
    dataset.write_text("a\n1\n", encoding="utf-8")
    code = ("import json\n"
            "print('<<<LABRYNN_RESULT>>>' + json.dumps({'r': float('nan')}) + '<<<END>>>')\n")
    pid = PipelineEngine.from_agent_steps(
        PID, name, [{"tool": "run_python", "ok": True, "thought": "t", "args": {"code": code}}],
        dataset_path=str(dataset),
    )
    return pid


def test_a_non_finite_answer_is_not_served_as_current(client):
    """`state: current, usable: true, value: null`, 200 to `?require=current`,
    and absent from `?problems=1`. The product's own worst case, over HTTP."""
    pipeline_id = _nan_pipeline("nanp")
    created = client.post("/api/projects/" + PID + "/signals", json={
        "slug": "nan-over-http", "pipelineId": pipeline_id,
        "outputSpec": {"step": 0, "key": "r", "kind": "number"},
    })
    assert created.status_code == 201, created.text

    refreshed = client.post("/api/signals/nan-over-http/refresh")
    assert refreshed.status_code == 200, refreshed.text
    body = refreshed.json()
    assert body["state"] == "not_a_number" and body["usable"] is False and body["value"] is None

    assert client.get("/v1/signals/nan-over-http",
                      params={"require": "current"}).status_code == 409
    problems = [s["slug"] for s in client.get("/v1/signals", params={"problems": 1}).json()]
    assert "nan-over-http" in problems, "?problems=1 is the whole surfacing mechanism"


def test_an_unauthenticated_refresh_cannot_undo_a_retraction(client):
    """The demo money shot used to expire five minutes after it was shown."""
    _declare(client, "withdrawn-http", interval=300)
    client.post("/api/signals/withdrawn-http/refresh")
    retracted = client.post("/api/signals/withdrawn-http/retract",
                            json={"reason": "the publisher withdrew the underlying release"})
    assert retracted.status_code == 200, retracted.text
    assert retracted.json()["refresh"]["enabled"] is False
    assert retracted.json()["refresh"]["nextDueAt"] is None

    again = client.post("/api/signals/withdrawn-http/refresh")
    assert again.status_code == 409, "anyone passing could republish a withdrawn value"
    assert "retracted" in again.json()["detail"]
    assert client.get("/v1/signals/withdrawn-http").json()["state"] == "retracted"

    # The tick endpoint is the other trigger, and it must not republish either.
    assert client.post("/v1/internal/tick").json()["refreshed"] == 0

    client.patch("/api/signals/withdrawn-http", json={"enabled": True})
    resumed = client.post("/api/signals/withdrawn-http/refresh")
    assert resumed.status_code == 200
    body = resumed.json()
    assert body["state"] == "current" and body["version"] == 2
    assert body["retraction"]["version"] == 1, (
        "a republished signal must still carry the record of the withdrawal"
    )
    assert "publisher withdrew" in body["retraction"]["reason"]


def test_a_lost_input_can_be_dropped_over_http(client, temp_workspace):
    """The repair route: without it a cross-workspace downstream is bricked."""
    store.upsert_project("proj-gone", name="gone")
    (temp_workspace / "proj-gone" / "data").mkdir(parents=True, exist_ok=True)
    dataset = temp_workspace / "proj-gone" / "data" / "u.csv"
    dataset.write_text("a\n1\n", encoding="utf-8")
    code = ("import json\n"
            "print('<<<LABRYNN_RESULT>>>' + json.dumps({'r': 0.5}) + '<<<END>>>')\n")
    far = PipelineEngine.from_agent_steps(
        "proj-gone", "far", [{"tool": "run_python", "ok": True, "thought": "t",
                              "args": {"code": code}}], dataset_path=str(dataset))
    sig.create_signal("proj-gone", slug="gone-up", pipeline_id=far,
                      output_spec={"step": 0, "key": "r"}, dataset_path=str(dataset))
    _declare(client, "gone-down", inputs=["gone-up"])
    client.post("/api/signals/gone-up/refresh")
    client.post("/api/signals/gone-down/refresh")

    live = client.delete("/api/signals/gone-down/inputs/gone-up")
    assert live.status_code == 409, "a live edge is a definition, not damage"

    assert client.delete("/api/projects/proj-gone").status_code == 200
    lost = client.get("/v1/signals/gone-down").json()
    assert lost["state"] == "input_lost" and lost["usable"] is False
    assert lost["inputs"][0]["exists"] is False

    dropped = client.delete("/api/signals/gone-down/inputs/gone-up")
    assert dropped.status_code == 200, dropped.text
    assert dropped.json()["state"] == "input_stale", "dropping the edge launders nothing"
    assert client.post("/api/signals/gone-down/refresh").json()["state"] == "current"
    assert client.delete("/api/signals/gone-down/inputs/gone-up").status_code == 409


def test_the_read_surface_never_quotes_an_internal_id(client):
    """`freshness-demo` served "PipelineError: No pipeline 'pl-deleted-by-someone'"."""
    _declare(client, "leaky-http")
    with store.connect() as conn:
        conn.execute("UPDATE signals SET pipeline_id = 'pl-deleted-by-someone'"
                     " WHERE slug = 'leaky-http'")
    client.post("/api/signals/leaky-http/refresh")
    body = client.get("/v1/signals/leaky-http").text
    assert "pl-deleted-by-someone" not in body
