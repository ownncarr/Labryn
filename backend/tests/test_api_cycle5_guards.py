"""Guards added in cycle 5, each with the request that defeated the old one.

Every test here names a defect that was REPRODUCED against the running server,
not one that was read out of the code:

  * `POST /api/workflows/start` on any project id opened a second run row,
    replaced `active_workflows[project_id]` — discarding the live state of the
    run already executing — and queued an unattended LLM run on someone else's
    workspace;
  * `GET /api/models` returned the whole stored payload for every workspace,
    which has been seen carrying `code`, `trainingScript`, `trace` and an
    absolute `artifactPath`;
  * `GET /api/models/{id}` answered `200 []` for a project that has never
    existed, while every sibling 404s;
  * `POST /api/datasets/upload` with a ~200-character filename answered
    `500 FileNotFoundError` (Windows MAX_PATH);
  * `_project_ledger` admitted a persisted result block WHOLE, so honest
    feature/target/r/p/n laundered every other key printed beside them;
  * `GET /api/projects` counted findings from the findings TABLE while
    `/research-state` counted them from the run-state BLOB — "5 findings"
    beside "WHAT I FOUND 4", the missing one being a retracted claim.
"""
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import models as M
from app.api import projects as P
from app.api import workflows as W
from app.api.router import api_router
from app.config import settings

PID = "proj-c5"
OTHER = "proj-c5-victim"


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    app = FastAPI()
    app.include_router(api_router)
    W.active_workflows.clear()
    W.active_event_queues.clear()
    return TestClient(app, raise_server_exceptions=False)


# ---------------------------------------------------------------------------
# A run in flight is not overwritten
# ---------------------------------------------------------------------------
def test_start_refuses_a_project_that_already_has_a_run_in_flight(client):
    store.upsert_project(OTHER, objective="why do users churn", status="analyzing")
    store.create_run("run-live", OTHER, "why do users churn")  # status: running
    live = {"project_id": OTHER, "steps": [{"id": "s1"}], "run_id": "run-live"}
    W.active_workflows[OTHER] = live

    res = client.post("/api/workflows/start",
                      json={"projectId": OTHER, "objective": "hijack"})

    assert res.status_code == 409, res.text
    assert "already in flight" in res.json()["detail"]
    assert W.active_workflows[OTHER] is live, "the live state was replaced"
    assert store.get_project(OTHER)["status"] == "analyzing", "status was flipped"
    assert len(store.project_runs(OTHER)) == 1, "a second run row was opened"


def test_the_agent_route_refuses_it_too(client):
    """The other spelling of the same request. Fixing one route and not the
    other is how four guards in a row were defeated."""
    store.upsert_project(OTHER, objective="o")
    store.create_run("run-live2", OTHER, "o")
    res = client.post(f"/api/workflows/{OTHER}/agent", json={"objective": "hijack"})
    assert res.status_code == 409, res.text


def test_a_finished_run_does_not_lock_the_project_out(client):
    """The guard reads the runs TABLE, not `active_workflows`, precisely so a
    stale in-memory entry cannot make a workspace permanently unrunnable."""
    store.upsert_project(PID, objective="o")
    store.create_run("run-done", PID, "o")
    store.finish_run("run-done", "complete", None)
    W.active_workflows[PID] = {"project_id": PID, "is_complete": True}
    assert W._run_in_flight(PID) is False


def test_a_pipeline_replay_is_not_a_run_in_flight(client):
    store.upsert_project(PID, objective="o")
    store.create_run("plrun-x", PID, "replay")
    assert W._run_in_flight(PID) is False


# ---------------------------------------------------------------------------
# The model listing
# ---------------------------------------------------------------------------
LEAKY_MODEL = {
    "id": "m1", "name": "lr", "algorithm": "LogisticRegression", "metricScore": 0.81,
    "code": "import pandas as pd\ndf = pd.read_csv('a.csv')\n",
    "trainingScript": "import pandas as pd\n",
    "trace": 'File "C:\\Users\\Admin\\AppData\\Local\\Temp\\tmp1.py", line 3',
    "artifactPath": "C:\\Users\\Admin\\workspace\\proj-c5\\models\\m1.joblib",
    "note": "print(df.head())",
}


def test_the_model_list_sends_only_the_declared_fields(client):
    store.upsert_project(PID, objective="o")
    store.create_run("run-m", PID, "o")
    store.save_models("run-m", PID, [LEAKY_MODEL])

    row = client.get("/api/models").json()[0]

    assert row["algorithm"] == "LogisticRegression", "telemetry is not a leak"
    for field in ("code", "trainingScript", "trace", "artifactPath", "note"):
        assert field not in row, f"{field} left through GET /api/models"
    assert set(row) <= set(M._MODEL_FIELDS)


def test_the_model_list_can_be_scoped_to_one_workspace(client):
    for pid in (PID, OTHER):
        store.upsert_project(pid, objective="o")
        store.create_run(f"run-{pid}", pid, "o")
        store.save_models(f"run-{pid}", pid, [{**LEAKY_MODEL, "id": f"m-{pid}"}])

    scoped = client.get("/api/models", params={"projectId": PID}).json()

    assert [r["projectId"] for r in scoped] == [PID]
    assert len(client.get("/api/models").json()) == 2, "the cross-workspace page stays"


def test_models_for_a_project_that_does_not_exist_is_a_404(client):
    assert client.get("/api/models/proj-ghost").status_code == 404
    store.upsert_project(PID, objective="o")
    assert client.get(f"/api/models/{PID}").status_code == 200, (
        "an existing project with no run has an EMPTY tournament, which is not the "
        "same answer as a project that was never created"
    )


# ---------------------------------------------------------------------------
# "I could not tell" and "there is nothing there" are different answers
# ---------------------------------------------------------------------------
GHOST_READS = [
    ("GET", "/api/projects/{p}/messages"),
    ("GET", "/api/projects/{p}/plans"),
    ("GET", "/api/projects/{p}/models"),
    ("GET", "/api/projects/{p}/gate-results"),
    ("GET", "/api/projects/{p}/socratic/framing"),
    ("DELETE", "/api/projects/{p}/messages"),
    ("GET", "/api/models/{p}"),
]


@pytest.mark.parametrize("method,template", GHOST_READS)
def test_a_project_that_never_existed_is_a_404(client, method, template):
    """Each of these answered `200 []` — or `{"deleted": 0}` — for an id nobody
    has ever created, while `/runs`, `/tasks`, `/synthesis` and `/sources` on
    the same router 404. An empty list is a claim about a workspace."""
    res = client.request(method, template.format(p="proj-never-existed"))
    assert res.status_code == 404, f"{method} {template} -> {res.status_code} {res.text[:80]}"


@pytest.mark.parametrize("method,template", GHOST_READS)
def test_an_existing_project_with_nothing_in_it_still_answers(client, method, template):
    store.upsert_project(PID, objective="o")
    res = client.request(method, template.format(p=PID))
    # `/socratic/{kind}` is the one that legitimately 404s on content: there is
    # no framing recorded. Everything else must say "empty", not "missing".
    expected = (404,) if "socratic" in template else (200,)
    assert res.status_code in expected, f"{method} {template} -> {res.status_code}"


# ---------------------------------------------------------------------------
# Upload: a filename the OS refuses is a 400, not a 500
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("length", [200, 240, 250, 300, 1000])
def test_an_overlong_filename_is_refused_not_crashed(client, length):
    res = client.post(
        "/api/datasets/upload",
        files={"file": ("a" * length + ".csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")},
        data={"projectId": PID},
    )
    assert res.status_code == 400, res.text
    assert "too long" in res.json()["detail"]


def test_an_ordinary_filename_still_uploads(client):
    res = client.post(
        "/api/datasets/upload",
        files={"file": ("churn.csv", io.BytesIO(b"a,b\n1,2\n3,4\n"), "text/csv")},
        data={"projectId": PID},
    )
    assert res.status_code == 200, res.text


def test_a_right_to_left_override_is_stripped_from_the_name(client):
    """`a\\u202egnp.csv` renders as `acsv.png`: the extension the user reads is
    not the extension the file has."""
    client.post(
        "/api/datasets/upload",
        files={"file": ("a\u202egnp.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")},
        data={"projectId": PID},
    )
    written = [p.name for p in (settings.WORKSPACE_ROOT / PID / "data").iterdir()]
    assert written and all("\u202e" not in n for n in written), written


# ---------------------------------------------------------------------------
# The gate ledger: a result block grounds only its RE-DERIVED keys
# ---------------------------------------------------------------------------
FORGED = {
    "feature": "support_tickets", "target": "churned",   # honest, re-derivable
    "r": 0.62, "p_value": 0.001, "n": 7500,
    "churn_lift_pct": 31.4, "revenue_at_risk": 918273,   # passengers
}


def _ledger_with_block():
    """Build the chat ledger over one persisted result block.

    No dataset path is attached, which is the deny-by-default case: nothing in
    the block can be re-derived, so nothing in it may ground a claim.
    """
    store.upsert_project(PID, objective="o", dataset_path="")
    store.create_run("run-g", PID, "o")
    store.append_step("run-g", PID, 0, {
        "id": "s0", "type": "EXECUTION", "title": "run_python",
        "timestamp": "2026-01-01T00:00:00Z",
        "groundingKind": "result_block",
        "stdout": "some free print\n<<<LABRYNN_RESULT>>>" + json.dumps(FORGED)
                  + "<<<END>>>\nmore free print",
    })
    return P._project_ledger(PID, {})


def test_a_persisted_result_block_launders_nothing(client):
    """Every key in the block used to enter the grounding pool as raw text."""
    ledger = _ledger_with_block()
    text = ledger.grounding_text()
    for passenger in ("31.4", "918273"):
        assert passenger not in text, (
            f"{passenger} was never re-derived and still grounds a claim"
        )


def test_the_free_prints_beside_the_block_never_ground(client):
    ledger = _ledger_with_block()
    assert "free print" not in ledger.grounding_text()


def test_a_step_marked_result_block_with_no_block_in_it_is_dropped(client):
    store.upsert_project(PID, objective="o")
    store.create_run("run-h", PID, "o")
    store.append_step("run-h", PID, 0, {
        "id": "s1", "type": "EXECUTION", "title": "run_python",
        "timestamp": "2026-01-01T00:00:00Z",
        "groundingKind": "result_block", "stdout": "r = 0.94127 (I made this up)",
    })
    assert "0.94127" not in P._project_ledger(PID, {}).grounding_text()


# ---------------------------------------------------------------------------
# The turn's own blocks are charged to the turn's own budget
# ---------------------------------------------------------------------------
def test_the_assembled_prompt_fits_the_window_it_was_budgeted_against(
    client, monkeypatch
):
    """Budget starvation, reproduced: 31,807 tokens against a 30,000 ceiling.

    `build_context` spent the window on the transcript; the screening block, the
    program block, the `@source` block and the user's own message were appended
    afterwards and charged to nothing. Every one of them is real: the message is
    whatever was pasted, and the program block is the moat. Over the ceiling,
    `understand()` is refused for the whole turn — and a refused reading is a
    permissive default at every gate that reads it.
    """
    from app.engines import acquire, converse, planner, understanding
    from app.engines.context import consumer_reserve_tokens
    from app.engines.context_engine import ContextBudget, estimate_tokens
    from app.engines.understanding import Intent, Understanding

    store.upsert_project(PID, name="big", objective="why do users churn")
    for i in range(60):
        store.append_message(PID, "user" if i % 2 else "agent",
                             f"turn {i}: " + "the support tickets story again. " * 60)

    seen: dict = {}

    def _record(message, *, has_dataset=False, dataset_summary=None, context_blocks=None):
        seen["blocks"] = list(context_blocks or [])
        seen["message"] = message
        return Understanding(restatement="r", user_goal="", reasoning="",
                             intents=[Intent("converse", "chat")], is_small_talk=True)

    monkeypatch.setattr(understanding, "understand", _record)
    monkeypatch.setattr(converse, "reply", lambda *a, **k: "ok")
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])
    monkeypatch.setattr(planner, "plan", lambda *a, **k: planner.Plan(
        objective="o", approach="a", steps=[]))

    pasted = "here is the log you asked for:\n" + ("2026-01-01 INFO row ok\n" * 1_600)
    res = client.post(f"/api/projects/{PID}/chat", json={"message": pasted})
    assert res.status_code == 200, res.text

    overhead = consumer_reserve_tokens()
    assembled = sum(estimate_tokens(b) for b in seen["blocks"])
    total = overhead + assembled + estimate_tokens(seen["message"])
    ceiling = ContextBudget.detect().input_ceiling
    assert total <= ceiling, (
        f"the prompt this route assembled is {total} tokens against a {ceiling} "
        f"ceiling ({assembled} of context, {overhead} of fixed prompt, "
        f"{estimate_tokens(seen['message'])} of user message). `understand()` "
        "refuses the whole turn at this size."
    )
    assert assembled > 1_000, "the transcript was dropped entirely, not budgeted"


# ---------------------------------------------------------------------------
# One source of truth for "which findings exist"
# ---------------------------------------------------------------------------
FINDING = {
    "id": "find-1", "title": "t", "description": "d", "metricImpact": "x",
    "confidence": 0.9, "columnRef": "churned",
}


def test_a_retracted_finding_is_gone_from_the_blob_too(client):
    from app.engines import memory

    store.upsert_project(PID, objective="o")
    store.create_run("run-f", PID, "o")
    kept, refuted = FINDING, {**FINDING, "id": "find-2"}
    for f in (kept, refuted):
        store.save_finding("run-f", PID, f)
    store.save_run_state("run-f", {"research_program_state": {
        "project_id": PID, "objective": "o", "created_at": "", "last_updated": "",
        "findings": [kept, refuted], "findings_count": 2,
        "latest_synthesis": {"objective": "o", "what_i_found": [kept, refuted]},
    }})
    store.finish_run("run-f", "complete", None)
    # A retraction IS a recorded fact that corrects a finding id — there is no
    # separate retract path, by design (the refutation is a dated statement,
    # not an edit that erases what was claimed).
    memory.record(PID, [{"kind": "correction", "corrects": "find-2",
                         "statement": "the effect reversed on the full file"}])

    state = client.get(f"/api/projects/{PID}/research-state").json()
    synthesis = client.get(f"/api/projects/{PID}/synthesis").json()
    listed = client.get("/api/projects").json()
    row = [p for p in listed if p["id"] == PID][0]
    # THE LIST NO LONGER CARRIES FINDING BODIES — it sends a count, because
    # shipping every workspace's findings made this endpoint 17.7 MB. So the
    # guard moves to the route that does serve them, which is where a retracted
    # finding could actually be read, and the list is checked on the number it
    # does send. Both still have to agree with the blob.
    detail = client.get(f"/api/projects/{PID}").json()

    assert state["findings_count"] == 1, "the count came from the run-state blob"
    assert [f["id"] for f in state["findings"]] == ["find-1"]
    assert [f["id"] for f in synthesis["what_i_found"]] == ["find-1"]
    assert [f["id"] for f in detail["findings"]] == ["find-1"], (
        "the detail route serves finding bodies and must not serve a retracted one"
    )
    assert row["findingCount"] == 1, (
        "the list's count is derived from the same retraction-filtered read; "
        "counting the retracted one would make the list and the detail disagree"
    )
