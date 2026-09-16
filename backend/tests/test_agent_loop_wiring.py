"""The subsystems that implement Labrynn's honesty claim must be REACHED.

Each of these covers a path that existed but nothing called, so the behaviour it
implements was dark on the live product:

  * the agent loop had no route at all;
  * the anti-hallucination gate ran only inside that unreachable loop;
  * the planner's plan was shown to the user and then thrown away;
  * pre-registration could be granted retroactively by the model;
  * tests run outside `test_hypothesis` never entered the FDR denominator;
  * deleting a project left its workspace on disk.

They run with no LLM configured, which is the shipping configuration today.
"""
import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import workflows
from app.api.router import api_router
from app.config import settings
from app.engines.agent_loop import (
    MAX_GATE_REFUSALS,
    MAX_GROUND_REFUSALS,
    AgentLoop,
    Step,
)
from app.engines.planner import Plan, PlanStep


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


def _project(client, objective="What is associated with churn?"):
    row = client.post("/api/projects", json={"name": "p", "objective": objective})
    assert row.status_code == 200, row.text
    return row.json()["id"]


# ---------------------------------------------------------------------------
# 1. The agent loop has a route, and it refuses honestly with no model
# ---------------------------------------------------------------------------
def test_agent_route_exists_and_streams_through_the_shared_sse_machinery(client, no_llm):
    """The loop must publish to `active_event_queues`, not a second mechanism."""
    pid = _project(client)
    started = client.post(f"/api/workflows/{pid}/agent", json={"maxSteps": 3})
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["engine"] == "agent_loop"
    assert body["streamUrl"] == f"/api/workflows/{pid}/stream"
    # BackgroundTasks run on the TestClient response, so the run is already over.
    assert pid in workflows.active_workflows
    assert pid in workflows.active_event_queues


def test_agent_run_with_no_model_reports_it_and_never_fabricates_a_run(client, no_llm):
    """`no_model` must surface as an error event, not an empty successful run."""
    pid = _project(client)
    client.post(f"/api/workflows/{pid}/agent", json={"maxSteps": 3})

    terminal = workflows.active_workflows[pid].get("terminal_event")
    assert terminal and terminal["event"] == "error"
    assert terminal["data"]["stoppedReason"] == "no_model"
    # No steps and no findings were invented to look busy.
    assert store.project_steps(pid) == []
    assert store.project_findings(pid) == []


class _ScriptedLLM:
    """Replays fixed actions in place of a provider.

    The point is that the ROUTE drives the loop, persists its steps and gates
    its answer — not that any particular model chooses well.
    """

    def __init__(self, actions):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, *a, **k):
        from app.engines.llm import CompletionResult

        if not self._actions:
            return CompletionResult(
                ok=False, source="unavailable", reason="scripted actions exhausted"
            )
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


def test_agent_run_persists_steps_and_gates_its_answer(client, db, no_llm, monkeypatch):
    """The whole live path: route -> loop -> SSE -> steps -> finding -> gate row."""
    pid = _project(client)
    _csv(pid)

    # A blocked answer no longer lets the run END. The model is told exactly
    # what is unsupported and asked again; this one insists every time, so the
    # run exhausts the bound and stops UNCERTIFIED — carrying both the answer
    # and its verdicts out, and never reported as complete.
    scripted = _ScriptedLLM(
        [{"thought": "look at the file first", "tool": "list_files", "pattern": "*.csv"}]
        # A causal claim with an invented figure. Correlational evidence can
        # never ground it, so the gate must block and mark it.
        + [{"thought": "answer", "tool": "finish",
            "answer": "Support tickets cause churn, raising it by 91%."}]
        # + MAX_GROUND_REFUSALS: this run grounds nothing (`list_files` does
        # not), so the grounding gate spends the first finishes refusing to let
        # it quit empty-handed before the ANSWER gate — the subject of this test
        # — ever sees one. Both gates refuse the same action for different
        # reasons, and the script has to feed both.
        * (MAX_GATE_REFUSALS + MAX_GROUND_REFUSALS + 1)
    )
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", scripted)

    # Each refused finish consumes a step, so the budget has to cover them.
    started = client.post(f"/api/workflows/{pid}/agent", json={"maxSteps": 8, "plan": False})
    assert started.status_code == 200, started.text

    steps = store.project_steps(pid)
    assert [s["title"] for s in steps] == ["list_files"]
    assert steps[0]["id"].startswith(started.json()["runId"])

    findings = store.project_findings(pid)
    assert len(findings) == 1
    gate = findings[0]["gate"]
    assert gate["safe"] is False and gate["blocking_count"] > 0
    assert findings[0]["confidence"] == 0.0, "an ungated answer is never confident"

    # Same persistence path the graph uses, so the existing route serves it.
    rows = client.get(f"/api/projects/{pid}/gate-results").json()
    assert [r["findingId"] for r in rows] == [findings[0]["id"]]

    terminal = workflows.active_workflows[pid]["terminal_event"]
    assert terminal["event"] == "workflow_completed"
    assert terminal["data"]["engine"] == "agent_loop"
    # The point of the finish gate: an answer the harness cannot certify ends
    # the run as UNCERTIFIED and FAILED, never as complete.
    assert terminal["data"]["stoppedReason"] == "uncertified"
    assert terminal["data"]["runStatus"] == "failed"


def test_agent_run_files_its_plan_before_executing_it(client, db, no_llm, monkeypatch):
    """The plan must be on the record BEFORE the loop runs, with divergence after."""
    pid = _project(client)
    _csv(pid)
    monkeypatch.setattr(
        "app.engines.agent_loop.LabrynnLLM",
        # Repeated for the grounding gate, which will not let a run that has
        # observed nothing quit before `_GROUND_BY`. The plan divergence this
        # test is about is read off the finish that eventually lands.
        _ScriptedLLM([{"thought": "done", "tool": "finish",
                       "answer": "I could not determine this."}]
                     * (MAX_GROUND_REFUSALS + 2)),
    )

    client.post(f"/api/workflows/{pid}/agent", json={"maxSteps": 4, "plan": True})

    plans = client.get(f"/api/projects/{pid}/plans").json()
    assert len(plans) == 1
    # The deterministic plan proposes profile/screen/rank/test/summarise; the
    # scripted loop went straight to finish, so four steps were abandoned.
    abandoned = [d["action"] for d in plans[0]["divergence"] if d["kind"] == "abandoned"]
    assert "profile_dataset" in abandoned and "test_hypothesis" in abandoned
    assert "summarise" not in abandoned, "finish() satisfies the summarise step"
    assert plans[0]["plan"]["method"] == "deterministic"


def test_agent_run_executes_the_plan_the_user_was_shown(client, db, no_llm, monkeypatch):
    """A filed planId must be EXECUTED, not replaced by a fresh plan of its own."""
    pid = _project(client)
    _csv(pid)
    plan_id = store.save_plan(pid, {
        "objective": "does tickets predict churn",
        "approach": "test it",
        "steps": [{"action": "test_hypothesis", "purpose": "test tickets", "detail": ""}],
        "hypotheses": [{"claim": "tickets is associated with churn", "falsifier": "r near 0"}],
        "method": "model",
    })
    monkeypatch.setattr(
        "app.engines.agent_loop.LabrynnLLM",
        _ScriptedLLM([
            {"thought": "test the pre-registered claim", "tool": "test_hypothesis",
             "path": "d.csv", "feature": "tickets", "target": "churn"},
            {"thought": "report", "tool": "finish", "answer": "No conclusion is drawn."},
        ]),
    )

    client.post(f"/api/workflows/{pid}/agent", json={"maxSteps": 4, "planId": plan_id})

    filed = store.get_plan(plan_id)
    assert filed["plan"]["method"] == "model", "the filed plan must be the one executed"
    assert [d for d in filed["divergence"] if d["kind"] == "abandoned"] == []

    finding = store.project_findings(pid)[0]
    pre = finding["preRegistration"]
    assert len(pre) == 1 and pre[0]["source"] == "plan"
    assert pre[0]["preRegistered"] is True, "a plan hypothesis precedes every step"
    # The verdict must report the indices it was actually decided against. A
    # plan hypothesis names no feature, so looking the index up again by feature
    # returned None and the report showed a verdict resting on nothing.
    assert pre[0]["registeredAtStep"] == -1
    assert pre[0]["firstTestedAtStep"] == 0


def test_agent_run_refuses_an_unknown_plan_id(client, db, no_llm):
    """Silently planning something else under the requested id would void it."""
    pid = _project(client)
    client.post(f"/api/workflows/{pid}/agent", json={"planId": "plan-nope"})
    terminal = workflows.active_workflows[pid]["terminal_event"]
    assert terminal["event"] == "error" and "plan-nope" in terminal["data"]["message"]
    assert store.project_steps(pid) == []


def test_deterministic_graph_still_runs_with_no_model_configured(client, no_llm):
    """The agent loop sits ALONGSIDE the graph; it must not have replaced it."""
    started = client.post("/api/workflows/start", json={"objective": "why do users churn"})
    assert started.status_code == 200, started.text
    pid = started.json()["projectId"]
    state = client.get(f"/api/workflows/{pid}/state")
    assert state.status_code == 200
    assert store.latest_run(pid) is not None


def _understanding(monkeypatch, kind, *, restatement="", user_goal="", **fields):
    """Patch `understand` to return a REAL Understanding with one intent.

    Hand-written duck-typed stubs broke on every field the chat route learned to
    read (`durable_facts`, `protected_attribute_use`, `prose_intents`, ...) —
    each time as an AttributeError inside the route, which reads like a product
    bug and is not one. Constructing the real dataclass means a new field with a
    default costs these tests nothing.
    """
    from app.engines.understanding import Intent, Understanding

    u = Understanding(
        restatement=restatement or "",
        user_goal=user_goal or "",
        reasoning="test stub",
        intents=[Intent(kind=kind, ask=restatement or "")],
        **fields,
    )
    monkeypatch.setattr("app.engines.understanding.understand", lambda *a, **k: u)
    return u


# ---------------------------------------------------------------------------
# 2. The gate runs on answers that reach the user
# ---------------------------------------------------------------------------
def test_chat_reply_is_gated_and_the_verdict_is_persisted(client, db, no_llm, monkeypatch):
    """An agent reply making an unsupported causal claim must be marked, stored."""
    pid = _project(client)
    store.upsert_project(pid, dataset_profile={
        "fileName": "churn.csv", "rowCount": 500, "columnCount": 2,
        "columns": [{"name": "tickets", "type": "int"}, {"name": "churn", "type": "int"}],
        "targetCandidate": "churn",
    })

    # The REAL Understanding, not a duck-typed stand-in: the chat route reads a
    # growing set of fields off it, and a hand-rolled stub goes stale silently
    # every time one is added. Prose no longer comes from understanding at all,
    # so the sentence under test is injected where it is now written.
    _understanding(monkeypatch, "inspect", restatement="why do users churn?")
    monkeypatch.setattr(
        "app.engines.converse.reply",
        lambda *a, **k: "Support tickets cause churn, lifting it by 91%.",
    )

    res = client.post(f"/api/projects/{pid}/chat", json={"message": "why do users churn?"})
    assert res.status_code == 200, res.text
    payload = res.json()

    gate = payload["gate"]
    assert gate is not None, "a reply asserting something about the data must be gated"
    assert gate["safe"] is False and gate["blocking_count"] > 0
    # The verdicts travel BESIDE the reply, never spliced into it. Marking spans
    # by character offset landed mid-word in ordinary chat
    # ("it'[UNSUPPORTED: s ]`churn_q2.csv`") and defaced correct answers; the
    # frontend renders the `gate` object instead.
    assert "[UNSUPPORTED:" not in payload["reply"]
    assert payload["reply"] == "Support tickets cause churn, lifting it by 91%."
    assert [v for v in gate["verdicts"] if v["blocks"]], "the verdict must still be carried"

    rows = client.get(f"/api/projects/{pid}/gate-results").json()
    assert len(rows) == 1 and rows[0]["gate"]["blocking_count"] == gate["blocking_count"]

    # It must still be attached after a reload, or the UI can only show defaced
    # prose with no way to say why it was marked.
    reloaded = client.get(f"/api/projects/{pid}/messages").json()
    agent_msg = [m for m in reloaded if m["role"] == "agent"][0]
    assert agent_msg["gate"]["blocking_count"] == gate["blocking_count"]
    assert [m for m in reloaded if m["role"] == "user"][0]["gate"] is None


def test_gate_verdict_distinguishes_vacuous_from_certified(client, db, no_llm, monkeypatch):
    """A greeting has nothing checkable in it: safe, but NOT certifiable."""
    pid = _project(client)
    # The gate now runs where there is evidence to check AGAINST, not on a
    # hand-picked turn label — so the project needs a profile for a verdict to
    # exist at all.
    store.upsert_project(pid, dataset_profile={
        "fileName": "churn.csv", "rowCount": 500, "columnCount": 2,
        "columns": [{"name": "tickets", "type": "int"}, {"name": "churn", "type": "int"}],
        "targetCandidate": "churn",
    })
    _understanding(monkeypatch, "inspect", restatement="hi")
    monkeypatch.setattr(
        "app.engines.converse.reply",
        lambda *a, **k: "Hi — what would you like to look at?",
    )
    gate = client.post(f"/api/projects/{pid}/chat", json={"message": "hi"}).json()["gate"]
    assert gate["safe"] is True
    assert gate["vacuous"] is True
    assert gate["certifiable"] is False, "safe alone must never certify"


# ---------------------------------------------------------------------------
# 3. Plans are persisted as pre-registrations, and divergence is recorded
# ---------------------------------------------------------------------------
def test_chat_persists_the_plan_it_shows(client, no_llm, monkeypatch):
    pid = _project(client)
    store.upsert_project(pid, dataset_profile={
        "fileName": "churn.csv", "rowCount": 500, "columnCount": 2,
        "columns": [{"name": "tickets", "type": "int"}, {"name": "churn", "type": "int"}],
        "targetCandidate": "churn",
    })

    _understanding(
        monkeypatch, "analyse", restatement="What is associated with churn?",
        user_goal="reduce churn",
    )
    body = client.post(f"/api/projects/{pid}/chat", json={"message": "what drives churn"}).json()

    assert body["planId"], "a plan shown to the user must be on the record"
    stored = store.get_plan(body["planId"])
    assert stored["plan"]["steps"] == body["plan"]["steps"]
    assert store.latest_plan(pid)["id"] == body["planId"]


def test_loop_records_divergence_when_a_planned_step_is_abandoned():
    """A plan the run did not follow must SAY so, not be quietly rewritten."""
    plan = Plan(
        objective="o", approach="a",
        steps=[
            PlanStep("profile_dataset", "look first"),
            PlanStep("screen_leakage", "quarantine proxies"),
            PlanStep("summarise", "report"),
        ],
    )
    loop = AgentLoop("proj-x", plan=plan)
    loop._mark_plan_step("profile_dataset", 0)
    loop._mark_plan_step("summarise", 1)

    div = loop.divergence_report([Step(0, "t", "profile_dataset", {}, "", True, 0.0)])
    abandoned = [d for d in div if d["kind"] == "abandoned"]
    assert [d["action"] for d in abandoned] == ["screen_leakage"]


def test_plan_hypotheses_are_pre_registered_before_step_zero():
    plan = Plan(
        objective="o", approach="a", steps=[PlanStep("test_hypothesis", "test")],
        hypotheses=[{"claim": "tickets is associated with churn", "falsifier": "r near 0"}],
    )
    loop = AgentLoop("proj-x", plan=plan)
    entry = loop.registered["plan-h1"]
    assert entry["registered_at_step"] == -1 and entry["source"] == "plan"
    # Findable from a test that names the feature, even though the plan did not.
    assert loop._lookup_registration("tickets") is entry


def test_project_delete_cascades_to_plans(client, db, no_llm):
    pid = _project(client)
    store.save_plan(pid, {"objective": "o", "steps": []})
    assert store.stats()["plans"] == 1
    client.delete(f"/api/projects/{pid}")
    assert store.stats()["plans"] == 0


# ---------------------------------------------------------------------------
# 5. Pre-registration is unfakeable
# ---------------------------------------------------------------------------
def _csv(project_id: str) -> str:
    """Write a dataset INSIDE the project workspace; paths outside it are refused."""
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(3)
    n = 200
    tickets = rng.poisson(3, n)
    df = pd.DataFrame({"tickets": tickets, "churn": 0.3 * tickets + rng.normal(0, 1, n)})
    df.to_csv(wt.project_root(project_id) / "d.csv", index=False)
    return "d.csv"


def test_registering_after_the_first_test_is_not_pre_registration(temp_workspace):
    """Test -> see p -> record_hypothesis -> re-test must NOT report 'yes'."""
    loop = AgentLoop("projx")
    path = _csv("projx")
    args = {"path": path, "feature": "tickets", "target": "churn"}

    first, ok, _ = loop._execute("test_hypothesis", args, step_index=0)
    assert ok and "PRE-REGISTERED: NO" in first

    loop._execute("record_hypothesis", {
        "hypothesis": "tickets predicts churn", "falsifier": "r near 0", "feature": "tickets",
    }, step_index=1)

    again, ok, _ = loop._execute("test_hypothesis", args, step_index=2)
    assert ok
    assert "PRE-REGISTERED: NO" in again, "a post-hoc claim must never be certified as a prediction"
    assert "AFTER" in again

    report = loop.pre_registration_report()
    assert report[0]["preRegistered"] is False
    assert report[0]["registeredAtStep"] == 1 and report[0]["firstTestedAtStep"] == 0


def test_registering_before_the_first_test_is_pre_registration(temp_workspace):
    loop = AgentLoop("projx")
    path = _csv("projx")
    loop._execute("record_hypothesis", {
        "hypothesis": "tickets predicts churn", "falsifier": "r near 0", "feature": "tickets",
    }, step_index=0)
    out, ok, _ = loop._execute(
        "test_hypothesis", {"path": path, "feature": "tickets", "target": "churn"}, step_index=1
    )
    # "PRE-REGISTERED: yes" is gone on purpose: it compared two step indices
    # and announced a scientific result. The ordering is still reported, as a
    # subordinate fact under an actual verdict.
    assert ok and "PRE-REGISTERED: yes" not in out
    assert "in advance of the first test of 'tickets' at step 1" in out
    assert "VERDICT:" in out
    assert loop.pre_registration_report()[0]["preRegistered"] is True


# ---------------------------------------------------------------------------
# 6. Tests that escape the denominator are counted or reported
# ---------------------------------------------------------------------------
def test_run_python_statistical_calls_are_reported_as_uncounted(temp_workspace, monkeypatch):
    loop = AgentLoop("projx")
    monkeypatch.setattr(
        loop.registry, "invoke",
        lambda cap, **kw: {"success": True, "stdout": "r=0.4", "stderr": "",
                           "duration_sec": 0.1, "peak_ram_mb": 10},
    )
    obs, ok, _ = loop._execute("run_python", {
        "code": "from scipy import stats\nprint(stats.pearsonr(a,b))\nprint(df.corr())",
    }, step_index=0)
    assert ok
    assert "NOT in the multiple-comparisons denominator" in obs
    assert loop.uncounted_tests[0]["detected_call_sites"] == 2
    assert loop.uncounted_tests[0]["counted_in_denominator"] is False


def test_rank_signals_associations_enter_the_denominator(temp_workspace):
    """rank_signals measures k associations in one call; k must be corrected for."""
    loop = AgentLoop("projx")
    signals = [
        {"feature": "a", "kind": "numeric", "effect_size": 0.30, "n": 200},
        {"feature": "b", "kind": "numeric", "effect_size": 0.05, "n": 200},
        {"feature": "c", "kind": "categorical", "effect_size": 1.2, "n": 200},
    ]
    note = loop._count_ranked_associations(signals, "churn", 0)

    assert len(loop.tests_run) == 2, "both numeric associations must be in the denominator"
    assert all(t["source"] == "rank_signals" for t in loop.tests_run)
    # p derived from r and n, not invented: r=0.30 at n=200 is highly significant.
    assert loop.tests_run[0]["p_value"] < 1e-4
    assert 0.4 < loop.tests_run[1]["p_value"] < 0.6
    # The categorical one has no null distribution, so it is reported, not scored.
    assert loop.uncounted_tests[0]["detected_call_sites"] == 1
    assert "no p-value exists" in note


# ---------------------------------------------------------------------------
# 7. Deleting a project deletes its workspace
# ---------------------------------------------------------------------------
def test_delete_project_removes_the_workspace_directory(client, db, no_llm):
    pid = _project(client)
    proj_dir = settings.WORKSPACE_ROOT / pid
    (proj_dir / "data").mkdir(parents=True, exist_ok=True)
    (proj_dir / "data" / "x.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    assert proj_dir.exists()

    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert not proj_dir.exists(), "the UI promises everything is permanently removed"
    # The database file lives beside the project dirs and must survive.
    assert store.db_path().exists()


def test_delete_project_never_walks_out_of_the_workspace_root(db):
    """A traversal id must delete rows without aiming rmtree at the root."""
    victim = settings.WORKSPACE_ROOT / "keepme"
    victim.mkdir(parents=True, exist_ok=True)
    store.upsert_project("../..")
    assert store.delete_project("../..") is True
    assert victim.exists() and settings.WORKSPACE_ROOT.exists()


# ===========================================================================
# Stop reasons must name the actual cause, and a dead run must not be filed
# as a success.
# ===========================================================================
# `stopped_reason="no_model"` conflated four facts needing four different user
# actions: no provider (set a key), budget exhausted (start a new run), circuit
# breaker open (wait), schema failure (change model). The true reason WAS
# computed into `result.usage` and then unconditionally overwritten by the token
# totals one line later, so the API surfaced `detail: null`.
import pytest as _pytest

from app.engines.agent_loop import LoopResult, classify_stop


@_pytest.mark.parametrize("reason,expected", [
    ("budget refused: 10 calls already made in scope 'x' (max_calls=10)", "budget_exhausted"),
    ("no LLM provider configured (mock path); caller must use its deterministic path", "no_model"),
    ("circuit breaker open for google/gemini after repeated transport failures",
     "provider_unreachable"),
    ("structured output failed on every available strategy (json_mode): bad json",
     "schema_failure"),
    ("response truncated at the output token limit; result would be incomplete", "schema_failure"),
    # A rejected key is not a missing key and not a bad model. OpenAI returns
    # `invalid_request_error` for a 401 AND for an unsupported parameter, so
    # this used to classify as `schema_failure` — "try a different model", which
    # no other model can fix — and the capability cache was poisoned on the way.
    ("authentication failed: openai rejected the API key. Set a valid key for this provider "
     "in backend/.env and restart.", "auth_failed"),
])
def test_each_refusal_gets_its_own_stop_reason(reason, expected):
    assert classify_stop(reason, first_step=True) == expected


def test_a_rejected_key_is_distinguishable_from_a_missing_one():
    """Two different user actions: buy a key, versus replace the one you have."""
    rejected = classify_stop("authentication failed: openai rejected the API key")
    missing = classify_stop("no LLM provider configured (mock path)")
    assert rejected != missing
    assert LoopResult(stopped_reason=rejected).stopped_explanation != \
        LoopResult(stopped_reason=missing).stopped_explanation
    assert "rejected" in LoopResult(stopped_reason=rejected).stopped_explanation
    assert LoopResult(stopped_reason=rejected).run_status == "failed"


def test_budget_exhaustion_is_not_reported_as_a_missing_model():
    """The exact bug: run 2 was refused by the budget and blamed on the provider."""
    budget = classify_stop("budget refused: 10 calls already made", first_step=True)
    assert budget != "no_model"
    assert LoopResult(stopped_reason=budget).stopped_explanation != \
        LoopResult(stopped_reason="no_model").stopped_explanation


def test_the_diagnostic_note_survives_to_the_api_shape():
    result = LoopResult(stopped_reason="budget_exhausted")
    result.stopped_detail = "budget refused: 10 calls already made in scope 'p/r'"
    result.usage = {"calls": 10, "total_tokens": 5500}  # the line that used to destroy it
    payload = result.to_dict()
    assert payload["stoppedDetail"] == result.stopped_detail
    assert "budget refused" in payload["stoppedExplanation"]
    assert payload["usage"]["calls"] == 10, "usage must still carry the real accounting"


@_pytest.mark.parametrize("reason,status", [
    ("finished", "complete"),
    ("max_steps", "failed"),
    ("model_unavailable", "failed"),
    ("budget_exhausted", "failed"),
    ("no_model", "failed"),
])
def test_only_a_finished_run_is_complete(reason, status):
    """A run that died was persisted as 'complete'. A failed run recorded as a
    success is worse than a crash: nobody goes looking for it."""
    assert LoopResult(stopped_reason=reason).run_status == status


def test_the_api_error_frame_gets_a_real_detail(temp_workspace, no_llm):
    """workflows.py emits `detail: result.usage.get("note")`. It was always null
    because line 419 overwrote the note with the token totals."""
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop("projnote", max_steps=2)
    result = loop.run("anything", None)
    assert result.stopped_reason == "no_model"
    assert result.usage.get("note"), "the API's `detail` field would be null again"
    assert result.stopped_detail == result.usage["note"]
    # The accounting survives alongside it.
    assert "calls" in result.usage


# ---------------------------------------------------------------------------
# The write-time half of the export boundary, in the spelling that beat it
# ---------------------------------------------------------------------------
@_pytest.mark.parametrize("path,refused", [
    ("data/repro.py", True),
    ("Data/repro.py", True),          # the bypass: allowed here, then resolved to data/
    ("DATA/repro.py", True),
    ("./Data/repro.PY", True),
    ("reports/pipeline.ipynb", True),
    ("scripts/analysis.py", False),   # scripts/ is not downloadable
    ("data/clean.csv", False),        # data leaves freely
    ("repro.py", False),              # a bare name is in no folder
])
def test_a_script_cannot_be_written_into_an_exportable_folder_in_any_case(path, refused):
    """The guard ran its own case-SENSITIVE comparison.

    `Data/repro.py` was "not in an exportable folder" at write time,
    `Path.resolve()` normalised it back to `data/`, and the download endpoint
    served the pipeline. It now asks `boundaries`, where the comparison is made
    once and the way the filesystem makes it.
    """
    from app.engines.agent_loop import _export_lane_refusal

    assert bool(_export_lane_refusal(path)) is refused
