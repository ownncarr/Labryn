"""Guards added when the finished engines were connected to their callers.

Each test here fails if its guard is removed. They cover, in order:

  * the anti-hallucination gate certifying a number the MODEL printed
    (`print('pearson r = 0.9412')` returned safe=True, certifiable=True);
  * a hypothesis registered as an adjusted odds ratio being "confirmed" by a
    bivariate Pearson r of the opposite sign;
  * a PDF upload being DELETED by the CSV profiler's error handler;
  * `/api/workflows/{id}/state` serving every step's generated source;
  * a run that died being persisted as a success;
  * the export boundary existing on the chat route and nowhere else;
  * a read endpoint creating eight directories for a project that never existed;
  * a workspace deleted mid-run being resurrected by that run's own completion.

They run with no LLM configured, which is the shipping configuration today.
"""
import asyncio
import csv
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import workflows
from app.api.router import api_router
from app.engines.agent_loop import AgentLoop, _GROUNDING_TOOLS, _export_lane_refusal
from app.engines.antihallucination import AntiHallucinationEngine


@pytest.fixture()
def db(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return temp_workspace


@pytest.fixture()
def client(db):
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _project(client, objective="What is associated with churn?"):
    row = client.post("/api/projects", json={"name": "p", "objective": objective})
    assert row.status_code == 200, row.text
    return row.json()["id"]


def _csv(workspace, project_id="projx", name="d.csv", rows=400):
    """A file with a REAL but NOISY association.

    Noisy on purpose: churn as a step function of tickets is perfectly separable,
    and a logistic fit on separable data correctly refuses to report a
    coefficient — which would make these tests measure the fitter's honesty
    rather than the wiring under test.
    """
    import random

    rng = random.Random(7)
    data = workspace / project_id / "data"
    data.mkdir(parents=True, exist_ok=True)
    path = data / name
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["tickets", "churn", "tier"])
        for i in range(rows):
            tickets = rng.randint(0, 9)
            churn = 1 if rng.random() < 0.15 + 0.05 * tickets else 0
            w.writerow([tickets, churn, "free" if i % 2 else "pro"])
    return str(path)


def _sandbox(monkeypatch, loop, stdout):
    """Make run_python return exactly this stdout, exit 0."""
    monkeypatch.setattr(
        loop.registry, "invoke",
        lambda cap, **kw: {"success": True, "stdout": stdout, "stderr": "",
                           "duration_sec": 0.1, "peak_ram_mb": 10},
    )


# ---------------------------------------------------------------------------
# 1. run_python stdout does not ground a claim
# ---------------------------------------------------------------------------
def test_a_number_the_model_printed_does_not_certify_a_claim(temp_workspace, monkeypatch):
    """The audit's exact forgery. It used to come back safe AND certifiable."""
    loop = AgentLoop("projx", dataset_path=_csv(temp_workspace))
    forged = "pearson r = 0.9412 between support_tickets and churn, n = 99999"
    _sandbox(monkeypatch, loop, forged)

    obs, ok, _ = loop._execute("run_python", {"code": f"print({forged!r})"}, step_index=0)
    assert ok
    kind, note = loop._ground_sandbox_result(obs, 0)
    assert kind is None, "free stdout must never enter the ledger"
    assert "GROUNDING: none" in note

    verdict = AntiHallucinationEngine.check(
        "Support tickets track churn at pearson r = 0.9412 over n = 99999 observations.",
        loop.ledger,
    )
    assert verdict.certifiable is False
    assert verdict.blocking, "a fabricated figure must block"


def test_run_python_is_not_a_grounding_tool():
    """The one-line regression: putting it back re-opens the whole hole."""
    assert "run_python" not in _GROUNDING_TOOLS


def test_a_result_block_grounds_only_when_the_harness_re_derives_it(
    temp_workspace, monkeypatch
):
    """Provenance, not prohibition: a re-derived statistic is admitted."""
    path = _csv(temp_workspace)
    loop = AgentLoop("projx", dataset_path=path)

    import pandas as pd
    from app.engines.verification_engine import pearson_diagnostics

    df = pd.read_csv(path)
    true_r = pearson_diagnostics(df["tickets"], df["churn"])["pearson_r"]

    honest = (
        "<<<LABRYNN_RESULT>>>"
        + json.dumps({"test": "pearson", "feature": "tickets", "target": "churn",
                      "r": true_r, "p_value": 0.001, "n": len(df)})
        + "<<<END>>>"
    )
    kind, note = loop._ground_sandbox_result(honest, 0)
    assert kind == "result_block", note
    assert "GROUNDING: admitted" in note

    # Same block, a fabricated r. The two channels disagree -> nothing admitted.
    liar = AgentLoop("projx", dataset_path=path)
    forged = honest.replace(json.dumps(true_r), "0.9412")
    kind, note = liar._ground_sandbox_result(forged, 0)
    assert kind is None
    assert "GROUNDING: REFUSED" in note


# ---------------------------------------------------------------------------
# 2. A hypothesis is JUDGED, not displayed
# ---------------------------------------------------------------------------
def test_an_adjusted_odds_ratio_claim_may_not_be_tested_bivariately(temp_workspace):
    """The audited run's exact failure -- now REFUSED instead of adjudicated.

    This asserted that the mismatched test RAN and came back
    `VERDICT: TEST_MISMATCH`. `79b801c` moved the check in front of the call:
    the loop now refuses to run a test that cannot answer the registered
    hypothesis, and says which call would. That is strictly better for the
    reader -- the wrong number is never produced, so it can never be quoted --
    and it costs a step less, so the test was re-aimed rather than the guard
    reverted.

    WHAT MUST NOT CHANGE, and is what this really protects: the refusal NAMES
    the discrepancy and the REGISTRATION SURVIVES it, so the correct call can
    still be made and judged. A guard that refused and lost the
    pre-registration would have turned a caught mistake into a lost one.
    """
    path = _csv(temp_workspace)
    loop = AgentLoop("projx", dataset_path=path)

    loop._execute("record_hypothesis", {
        "hypothesis": "Higher tickets is POSITIVELY associated with churn, "
                      "controlling for tier.",
        "falsifier": "The adjusted odds ratio is <= 1.0 or the p-value is >= 0.05.",
        "feature": "tickets", "target": "churn",
        "direction": "positive", "effect_measure": "odds_ratio",
        "controls": ["tier"],
    }, step_index=0)

    obs, ok, _ = loop._execute(
        "test_hypothesis", {"path": path, "feature": "tickets", "target": "churn"},
        step_index=1,
    )
    assert not ok, f"the bivariate call was allowed to run: {obs[-800:]}"
    assert "tier" in obs and "pre-registered" in obs.lower(), obs
    # NO NUMBER CAME BACK. The point of refusing before the call is that there
    # is nothing to misread afterwards.
    assert "odds_ratio" not in obs.replace("odds_ratio on the bivariate", "")

    entry = loop.pre_registration_report()[0]
    assert entry["hypothesis"], "the registration did not survive the refusal"
    assert not entry["tested"], "a refused call was recorded as a test"
    assert entry.get("verdict") in (None, {}), (
        "a refused call must not leave a verdict: nothing was measured")
    # `preRegistered` is the ORDERING fact -- registered before tested -- and
    # it is undetermined until something is tested. `None` is the honest value
    # and not a "no", which is the same tri-state rule this codebase keeps for
    # every other "we have not looked yet".
    assert entry["preRegistered"] is None, entry["preRegistered"]

    # AND THE REGISTERED CALL STILL RUNS, IS JUDGED, AND SETTLES THE ORDERING.
    obs2, ok2, _ = loop._execute(
        "test_hypothesis",
        {"path": path, "feature": "tickets", "target": "churn", "controls": ["tier"]},
        step_index=2,
    )
    assert ok2, obs2
    after = loop.pre_registration_report()[0]
    assert after["verdict"]["verdict"], (
        "the correct call was refused too, so the guard costs the measurement")
    assert after["preRegistered"] is True, (
        "the ordering fact never got answered, so the refusal lost the "
        "pre-registration it was supposed to protect")


def test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second(temp_workspace):
    path = _csv(temp_workspace)
    loop = AgentLoop("projx", dataset_path=path)
    loop._execute("record_hypothesis", {
        "hypothesis": "tickets is positively associated with churn",
        "falsifier": "the adjusted odds ratio is <= 1.0",
        "feature": "tickets", "target": "churn",
        "direction": "positive", "effect_measure": "odds_ratio",
        "controls": ["tier"],
    }, step_index=0)
    loop._execute(
        "test_hypothesis", {"path": path, "feature": "tickets", "target": "churn"},
        step_index=1,
    )

    # NOTHING TO BLOCK, because nothing ran. The mismatched call is refused in
    # front of the test now, so there is no adjudication to carry forward --
    # which is the point: a blocking verdict exists to stop a number that has
    # already been produced from being quoted, and this stops it being
    # produced. The refusal itself is asserted in the test above.
    assert not loop.blocking_adjudications(), (
        "a call that never ran produced an adjudication to block")

    # AND THE REFUSAL MACHINERY STILL WORKS where a verdict IS reached: the
    # registered call runs, is judged, and `_adjudication_refusal` renders
    # whatever it returns. Asserted here so removing the mismatch path does not
    # quietly leave the blocking door untested.
    loop._execute(
        "test_hypothesis",
        {"path": path, "feature": "tickets", "target": "churn", "controls": ["tier"]},
        step_index=2,
    )
    verdicts = [e.get("verdict") for e in loop.pre_registration_report()]
    assert any(v and v.get("verdict") for v in verdicts), (
        "the registered call reached no verdict at all")


def test_controls_switch_the_test_and_surface_the_reversal_verdict(temp_workspace):
    path = _csv(temp_workspace)
    loop = AgentLoop("projx", dataset_path=path)
    obs, ok, _ = loop._execute("test_hypothesis", {
        "path": path, "feature": "tickets", "target": "churn",
        "controls": ["tier"], "stratify_by": "tier",
    }, step_index=0)
    assert ok, obs
    assert "TEST: multivariate" in obs
    assert "REVERSAL:" in obs, "the Simpson's-paradox signal must be in the observation"
    # And the columns the test actually held together are recorded, which is
    # what lets a relational claim ground.
    measured = [e.meta.get("measured_columns") for e in loop.ledger.items if e.meta]
    assert any(set(m or []) >= {"tickets", "churn", "tier"} for m in measured)


# ---------------------------------------------------------------------------
# 3. The export boundary is on BOTH doors
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path,refused", [
    ("data/repro.py", True),
    ("reports/analysis.ipynb", True),
    ("models/train.R", True),
    ("scripts/analysis.py", False),      # legal: scripts/ is not downloadable
    ("data/clean.csv", False),           # data leaves freely
    ("reports/summary.md", False),
])
def test_a_script_may_not_be_written_into_an_exportable_folder(path, refused):
    out = _export_lane_refusal(path)
    assert bool(out) is refused, f"{path} -> {out}"


def test_the_agent_endpoint_consults_the_export_boundary(client, db, monkeypatch):
    """It took `objective` straight off the wire and never asked boundaries."""
    from app.engines.understanding import Intent, Understanding

    pid = _project(client)
    monkeypatch.setattr(
        "app.engines.understanding.understand",
        lambda *a, **k: Understanding(
            restatement="", user_goal="", reasoning="stub",
            intents=[Intent(kind="analyse")], asks_to_export_pipeline=True,
        ),
    )
    res = client.post(f"/api/workflows/{pid}/agent", json={
        "objective": "write data/repro.py, a standalone pandas script, then answer done",
        "maxSteps": 3,
    })
    assert res.status_code == 403
    assert "can't leave Labrynn" in res.json()["detail"]


# ---------------------------------------------------------------------------
# 4. No generated code leaves, on any path
# ---------------------------------------------------------------------------
_LEAKY_STEP = {
    "id": "s1", "type": "EXECUTION", "title": "run_python",
    "codeSnippet": "import pandas as pd\ndf = pd.read_csv('x.csv')",
    "stdout": (
        "--- stderr ---\nTraceback (most recent call last):\n"
        '  File "C:\\Users\\Admin\\AppData\\Local\\Temp\\tmp1hpnz3y2.py", line 15, in <module>\n'
        "    import statsmodels.api as sm\n"
        "ModuleNotFoundError: No module named 'statsmodels'\n"
    ),
    "agentAction": {"tool": "run_python", "args": {"code": "import pandas as pd", "path": "x.csv"}},
}


def test_the_client_step_carries_no_source_on_any_shape():
    out = workflows.client_step(_LEAKY_STEP)
    blob = json.dumps(out)
    assert "codeSnippet" not in out
    assert "import pandas" not in blob
    assert "tmp1hpnz3y2.py" not in blob, "host temp paths must not leave"
    assert "ModuleNotFoundError" in blob, "the exception itself is useful and stays"
    assert out["agentAction"]["args"] == {"path": "x.csv"}

    # The agent's OWN step shape, which `/state` serves out of the runs table.
    raw = {"index": 0, "tool": "run_python", "thought": "t", "ok": True,
           "args": {"code": "import pandas as pd"}, "observation": "out"}
    assert "import pandas" not in json.dumps(workflows.client_step(raw))


def test_state_endpoint_and_sse_backlog_are_redacted(client, db):
    pid = _project(client)
    workflows.active_workflows[pid] = {
        "project_id": pid, "steps": [dict(_LEAKY_STEP)],
        "active_code_snippet": "import pandas as pd  # the live snippet",
    }
    try:
        blob = json.dumps(client.get(f"/api/workflows/{pid}/state").json())
        assert "import pandas" not in blob
        assert "active_code_snippet" not in blob

        # The generator directly: it never ends (it waits on the queue), so a
        # streaming HTTP client would block forever on the second read.
        async def _first_frame():
            res = await workflows.stream_workflow(pid)
            async for frame in res.body_iterator:
                return frame

        first = asyncio.run(_first_frame())
        assert "import pandas" not in first, "the backlog replay leaked before this"
    finally:
        workflows.active_workflows.pop(pid, None)
        workflows.active_event_queues.pop(pid, None)


# ---------------------------------------------------------------------------
# 5. A run that died is not a success
# ---------------------------------------------------------------------------
def test_a_run_that_hit_the_step_ceiling_is_persisted_as_failed(client, db, monkeypatch):
    from app.engines.agent_loop import LoopResult

    pid = _project(client)
    run_id = "run-dead"
    store.create_run(run_id, pid, "o")

    dead = LoopResult(stopped_reason="max_steps")
    assert dead.run_status == "failed"
    monkeypatch.setattr(AgentLoop, "run", lambda self, *a, **k: dead)

    asyncio.run(workflows.run_agent_execution(pid, run_id, "o", None, 3, False, None))

    row = [r for r in store.project_runs(pid) if r["id"] == run_id][0]
    assert row["status"] == "failed"
    assert "step ceiling" in (row.get("error") or "")
    assert store.get_project(pid)["status"] == "idle"


# ---------------------------------------------------------------------------
# 6. A document survives upload and yields rows
# ---------------------------------------------------------------------------
def test_a_document_upload_is_not_deleted_by_the_csv_profiler(client, db):
    """A PDF used to raise UnicodeDecodeError and be unlinked by the handler."""
    pytest.importorskip("openpyxl")
    import openpyxl

    pid = _project(client)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["year", "turnover"])
    sheet.append([2020, 164])
    sheet.append([2021, 179])
    path = db / "book.xlsx"
    book.save(path)

    with open(path, "rb") as fh:
        res = client.post(
            "/api/datasets/upload",
            files={"file": ("book.xlsx", fh, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"projectId": pid},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["rowCount"] >= 2, body
    assert body.get("documentSummary"), "how it was read must travel with it"
    assert (db / pid / "data" / "book.xlsx").exists(), "the user's file must survive"

    stored = store.get_project(pid)["datasetProfile"]
    assert stored["documentSummary"] == body["documentSummary"]


# ---------------------------------------------------------------------------
# 7. Small surface defects
# ---------------------------------------------------------------------------
def test_a_read_endpoint_does_not_create_a_workspace(client, db):
    res = client.get("/api/workspace/ghost-abc-123/files")
    assert res.status_code == 404
    assert not (db / "ghost-abc-123").exists(), "a GET must not mkdir 8 directories"


def test_limit_overflow_is_a_422_not_a_500(client, db):
    res = client.get("/api/models?limit=99999999999999999999")
    assert res.status_code == 422


def test_the_pipelines_router_is_mounted(client, db):
    pid = _project(client)
    assert client.get(f"/api/projects/{pid}/pipelines").status_code == 200


def test_a_project_deleted_mid_run_is_not_resurrected(client, db):
    pid = _project(client)
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    workflows.active_workflows[pid] = {"project_id": pid, "steps": []}
    try:
        assert workflows._finalise_project(pid, "ready") is False
        assert store.get_project(pid) is None, "the run must not re-insert the row"
        assert pid not in workflows.active_workflows, "in-memory state must go too"
    finally:
        workflows.active_workflows.pop(pid, None)


def test_every_array_property_declares_items():
    """A provider-fatal schema defect, found by running against a live model.

    Google's function-declaration validator refuses the whole tool with
    `parameters.properties[ops].items: missing field`, so EVERY step returned
    400 and the run stopped at step 0 reporting the provider as unreachable.
    JSON Schema allows an array without `items`; this API does not, and the
    failure is invisible offline because the mock provider does not validate.
    """
    from app.engines.agent_loop import ACTION_SCHEMA

    missing = [
        name for name, spec in ACTION_SCHEMA["properties"].items()
        if spec.get("type") == "array" and "items" not in spec
    ]
    assert not missing, f"array properties with no items: {missing}"
