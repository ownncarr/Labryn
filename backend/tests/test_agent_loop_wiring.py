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

import re

import pytest
from types import SimpleNamespace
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
    # AND THE REFUSALS ARE ON THE RECORD. This read `== ["list_files"]`, which
    # pinned the defect as if it were the contract: `_refused_turn` appended to
    # `result.steps` and `continue`d, and the loop's only row writer sat inside
    # the executed-tool branch. MEASURED on the live corpus at `5bbed31`: 0 of
    # 426 `steps` rows carried `RefusedBeforeExecution` while 27 runs held both
    # steps and a recorded finish-door refusal -- so 2 of the 17 checks the
    # finish door composes had an attributable firing anywhere, and nobody
    # could tell a rare check from a dead one.
    assert steps[0]["title"] == "list_files"
    assert steps[0]["id"].startswith(started.json()["runId"])
    refused = [s for s in steps
               if (s.get("agentAction") or {}).get("errorClass") == "RefusedBeforeExecution"]
    # DERIVED FROM THE TWO BOUNDS, not a count typed in beside them: this run
    # spends the ground gate's refusals and then the answer gate's, and a change
    # to either constant must move this number with it.
    assert len(refused) == MAX_GROUND_REFUSALS + MAX_GATE_REFUSALS
    assert len(steps) == 1 + len(refused), "no step row invented and none dropped"
    # THE TEXT, which is what makes a check attributable. The row carries the
    # refusal the door composed, so a reader can ask WHICH check fired rather
    # than only how many did -- the missing thing was never a counter.
    assert sum("FINISH REFUSED by the evidence gate" in (s.get("stdout") or "")
               for s in refused) == MAX_GATE_REFUSALS
    assert sum("This run has not observed anything yet" in (s.get("stdout") or "")
               for s in refused) == MAX_GROUND_REFUSALS
    # A refusal is not an observation: nothing it proposed may ground anything.
    assert not any(s.get("groundingKind") for s in refused)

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


def _binary_alias_csv(project_id: str) -> str:
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(9)
    n = 160
    tickets = rng.poisson(3, n)
    churn = (tickets + rng.normal(0, 2, n) > 3).astype(int)
    df = pd.DataFrame({
        "tickets": tickets,
        "age": rng.normal(40, 8, n),
        "churn_binary": churn,
        "churn_status": churn,
    })
    df.to_csv(wt.project_root(project_id) / "aliases.csv", index=False)
    return "aliases.csv"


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


def test_a_registered_target_mismatch_is_refused_before_testing(temp_workspace):
    loop = AgentLoop("projx")
    path = _csv("projx")
    loop._execute("record_hypothesis", {
        "hypothesis": "tickets predicts binary churn",
        "falsifier": {"statistic": "odds_ratio", "comparator": "<=", "threshold": 1},
        "feature": "tickets",
        "target": "churn_binary",
        "controls": ["tickets"],
        "effect_measure": "odds_ratio",
    }, step_index=0)

    out, ok, err = loop._execute(
        "test_hypothesis",
        {"path": path, "feature": "tickets", "target": "churn", "controls": ["tickets"]},
        step_index=1,
    )

    assert not ok and err == "InvalidArguments"
    assert "registered target 'churn_binary'" in out
    assert loop.tests_run == [], "the wrong test must not enter multiplicity"


def test_a_derived_binary_target_can_adjudicate_the_registered_target(temp_workspace):
    loop = AgentLoop("projx")
    path = _binary_alias_csv("projx")
    loop._steps_so_far = [
        SimpleNamespace(
            tool="transform_data",
            args={
                "ops": [
                    {
                        "op": "derive",
                        "name": "churn_status",
                        "expression": "churn_binary",
                    }
                ]
            },
        )
    ]
    loop._execute("record_hypothesis", {
        "hypothesis": "tickets changes the odds of churn",
        "falsifier": {"statistic": "odds_ratio", "comparator": "<=", "threshold": 1},
        "feature": "tickets",
        "target": "churn_status",
        "controls": ["age"],
        "effect_measure": "odds_ratio",
    }, step_index=0)

    out, ok, err = loop._execute(
        "test_hypothesis",
        {"path": path, "feature": "tickets", "target": "churn_binary", "controls": ["age"]},
        step_index=1,
    )

    assert ok, out
    assert err is None
    assert "registered target 'churn_status'" not in out
    assert loop.tests_run, "the derived equivalent target should be measured"


def test_a_registered_odds_ratio_requires_a_binary_target(temp_workspace):
    loop = AgentLoop("projx")
    path = _csv("projx")
    loop._execute("record_hypothesis", {
        "hypothesis": "tickets changes odds of churn",
        "falsifier": {"statistic": "odds_ratio", "comparator": "<=", "threshold": 1},
        "feature": "tickets",
        "target": "churn",
        "controls": ["tickets"],
        "effect_measure": "odds_ratio",
    }, step_index=0)

    out, ok, err = loop._execute(
        "test_hypothesis",
        {"path": path, "feature": "tickets", "target": "churn", "controls": ["tickets"]},
        step_index=1,
    )

    assert not ok and err == "InvalidArguments"
    assert "cannot produce the registered odds_ratio" in out
    assert loop.tests_run == []


def test_a_matching_reregistration_resets_test_recovery_history(temp_workspace):
    loop = AgentLoop("projx")
    steps = [
        SimpleNamespace(index=5, tool="test_hypothesis", ok=False,
                        args={"feature": "children", "target": "affairs"}),
        SimpleNamespace(index=7, tool="test_hypothesis", ok=False,
                        args={"feature": "children", "target": "affair_binary"}),
        SimpleNamespace(index=8, tool="record_hypothesis", ok=True,
                        args={"feature": "children", "target": "affair_binary",
                              "controls": ["age", "rating"]}),
    ]
    action = {
        "feature": "children", "target": "affair_binary",
        "controls": ["rating", "age"],
    }

    assert loop._last_matching_registration_step(steps, action) == 8


def test_a_nonmatching_reregistration_does_not_reset_test_recovery(temp_workspace):
    loop = AgentLoop("projx")
    steps = [
        SimpleNamespace(index=8, tool="record_hypothesis", ok=True,
                        args={"feature": "children", "target": "affairs",
                              "controls": ["age", "rating"]}),
    ]
    action = {
        "feature": "children", "target": "affair_binary",
        "controls": ["rating", "age"],
    }

    assert loop._last_matching_registration_step(steps, action) is None


def test_repeated_futile_refusals_stop_before_the_step_ceiling(temp_workspace, monkeypatch):
    path = _csv("projx")
    scripted = _ScriptedLLM([
        {"thought": "bad target", "tool": "test_hypothesis",
         "path": path, "feature": "tickets", "target": "missing_one"},
        {"thought": "bad feature", "tool": "test_hypothesis",
         "path": path, "feature": "missing_two", "target": "churn"},
        {"thought": "try another test", "tool": "test_hypothesis",
         "path": path, "feature": "tickets", "target": "churn"},
        {"thought": "try again", "tool": "test_hypothesis",
         "path": path, "feature": "tickets", "target": "churn"},
        {"thought": "would waste ceiling", "tool": "test_hypothesis",
         "path": path, "feature": "tickets", "target": "churn"},
    ])
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", scripted)
    loop = AgentLoop("projx", max_steps=10, save_pipeline=False)

    result = loop.run("Is tickets associated with churn?", path)

    assert result.stopped_reason == "futile_loop"
    assert len(result.steps) < 10
    assert sum(s.error_class == "RefusedAsFutile" for s in result.steps) == 2
    assert "same dead end" in result.stopped_detail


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


# ---------------------------------------------------------------------------
# 9. An unadjusted association is not offered alone when the file can adjust it
#
# MEASURED over four BLADE runs: `mortgage` sent ten controls and scored 11/12,
# `amtl` sent the three its QUESTION NAMED, and `soccer` and `fish` sent none —
# on a harness that showed `test_hypothesis`'s full specification, including two
# sentences about `controls`, on every one of those turns. The argument was
# offered and described; it was not taken. So the harness fits the adjusted
# model itself and reports both readings.
# ---------------------------------------------------------------------------
def _confounded(n=400, seed=7):
    """x and y share a cause `c` and are otherwise unrelated.

    The crude association is real and entirely spurious, which is the case an
    unadjusted answer gets WRONG rather than merely incomplete.
    """
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(seed)
    c = rng.normal(0, 1, n)
    return pd.DataFrame({
        "c": c,
        "x": c + rng.normal(0, 0.5, n),
        "y": 2 * c + rng.normal(0, 0.5, n),
    })


def _write(project_id, df, name="d.csv"):
    from app.engines import workspace_tools as wt

    root = wt.project_root(project_id)
    root.mkdir(parents=True, exist_ok=True)
    df.to_csv(root / name, index=False)
    return name


def test_the_harness_fits_the_adjusted_model_the_run_did_not_ask_for(temp_workspace):
    from app.engines.agent_loop import admissible_controls

    df = _confounded()
    offered, why = admissible_controls(df, "x", "y")
    assert offered == ["c"], why

    loop = AgentLoop("projadj")
    path = _write("projadj", df)
    action = {"path": path, "feature": "x", "target": "y"}
    out, ok, _ = loop._execute("test_hypothesis", action, step_index=1)

    assert ok
    # The model's own test is still the headline, with its diagnostics.
    assert "TEST: pearson" in out
    assert "ADJUSTED READING" in out
    # BOTH readings, neither chosen.
    assert "crude" in out and "adjusted" in out
    assert "mediator" in out and "collider" in out
    # AND THE RUN'S OWN ACTION IS NOT REWRITTEN. `analysis_spec` reads a run's
    # controls back from this key, so writing the harness's set here would make
    # the adjusted model the analysis THIS RUN CHOSE -- and it did not choose
    # it. Measured on `fish`: three of four tests would have been recorded as
    # adjusted for the target's own numerator, a mediator, which does not
    # remove bias but creates it. The reading is on screen and in the ledger;
    # the run adopts it by sending controls itself.
    assert "controls" not in action, (
        "the harness must not record its own guess as the run's analysis"
    )


def test_the_adjusted_estimate_is_the_one_the_crude_reading_got_wrong(temp_workspace):
    """Not just present — different, and different in the right direction."""
    from app.engines import multivariate as mv

    df = _confounded()
    fit = mv.analyse(df, "x", "y", controls=["c"])
    crude = (fit["crude"]["focal"] or {})["estimate"]
    adjusted = (fit["adjusted"]["focal"] or {})["estimate"]
    assert crude > 1.0, "the spurious association is large"
    assert abs(adjusted) < 0.3, "holding the shared cause fixed removes it"


def test_a_genuinely_bivariate_question_is_not_forced_through_an_adjusted_model(
        temp_workspace):
    """THE CONTROL CASE. Nothing in the file qualifies, so nothing is held fixed."""
    import numpy as np
    import pandas as pd
    from app.engines.agent_loop import admissible_controls

    rng = np.random.default_rng(11)
    n = 300
    x = rng.normal(0, 1, n)
    df = pd.DataFrame({
        "x": x,
        "y": 2 * x + rng.normal(0, 1, n),
        "noise": rng.normal(0, 1, n),
    })
    offered, why = admissible_controls(df, "x", "y")
    assert offered == []
    assert "noise" not in offered and "associated with 'y'" in why

    loop = AgentLoop("projbiv")
    path = _write("projbiv", df)
    action = {"path": path, "feature": "x", "target": "y"}
    out, ok, _ = loop._execute("test_hypothesis", action, step_index=1)
    assert ok and "TEST: pearson" in out
    assert "ADJUSTED READING: none" in out
    assert "controls" not in action, "nothing was held fixed, so nothing is recorded"


def test_a_restatement_of_the_feature_is_refused_as_a_control(temp_workspace):
    """MEASURED on BLADE `soccer`: the top-ranked candidates were the player's
    own identity columns, at association 1.0 with the skin-tone feature."""
    import numpy as np
    from app.engines.agent_loop import admissible_controls

    rng = np.random.default_rng(5)
    df = _confounded()
    df["x_copy"] = df["x"] + rng.normal(0, 1e-6, len(df))
    offered, _ = admissible_controls(df, "x", "y")
    assert "x_copy" not in offered
    assert offered == ["c"]


def test_a_column_the_target_was_derived_from_is_refused_as_a_control(temp_workspace):
    """A rate's own numerator is not a third variable. BLADE `amtl` derived
    `amtl_rate = num_amtl / sockets` and `num_amtl` then measured as its
    strongest predictor."""
    import numpy as np
    import pandas as pd
    from app.engines.agent_loop import admissible_controls, derived_inputs

    rng = np.random.default_rng(3)
    n = 300
    num = rng.poisson(5, n) + 1
    sockets = rng.integers(20, 40, n)
    df = pd.DataFrame({"num_amtl": num, "sockets": sockets,
                       "age": rng.normal(40, 10, n)})
    df["rate"] = df["num_amtl"] / df["sockets"]
    steps = [{"tool": "transform_data", "args": {"ops": [
        {"op": "derive", "name": "rate", "expression": "num_amtl / sockets"}]}}]

    inputs = derived_inputs(steps, "rate")
    assert inputs == {"num_amtl", "sockets"}
    # The other derivation route reaches the same set.
    assert derived_inputs(
        [{"tool": "run_python",
          "args": {"code": "df['rate'] = df['num_amtl'] / df['sockets']"}}],
        "rate") == inputs
    with_lineage, why = admissible_controls(df, "age", "rate", exclude=inputs)
    assert "num_amtl" not in with_lineage and "sockets" not in with_lineage
    # Without the lineage the same file offers exactly the columns the target
    # is made of — which is what makes reading it worth the code.
    blind, _ = admissible_controls(df, "age", "rate")
    assert set(blind) & {"num_amtl", "sockets"}, "the association screen cannot see this"


def test_a_column_tied_only_to_the_feature_is_never_offered(temp_workspace):
    """Conditioning on an instrument-shaped variable amplifies confounding."""
    import numpy as np
    import pandas as pd
    from app.engines.agent_loop import admissible_controls

    rng = np.random.default_rng(13)
    n = 500
    c = rng.normal(0, 1, n)
    w = rng.normal(0, 1, n)
    df = pd.DataFrame({
        "c": c, "w": w,
        "x": c + w + rng.normal(0, 0.3, n),
        "y": 2 * c + rng.normal(0, 0.5, n),
    })
    offered, _ = admissible_controls(df, "x", "y")
    assert "c" in offered
    assert "w" not in offered, "w moves x and not y; holding it fixed only hurts"


def test_a_control_the_model_cannot_hold_fixed_is_refused_not_fitted(temp_workspace):
    """The level cap is `multivariate`'s, asked rather than copied."""
    import numpy as np
    import pandas as pd
    from app.engines import multivariate as mv
    from app.engines.agent_loop import admissible_controls

    rng = np.random.default_rng(17)
    n = 600
    df = _confounded(n=n, seed=17)
    # A categorical that carries the shared cause but in far too many levels.
    df["c_bucket"] = pd.cut(df["c"], bins=mv.MAX_LEVELS + 20).astype(str)
    offered, _ = admissible_controls(df, "x", "y")
    assert "c_bucket" not in offered
    assert "c" in offered


def test_the_runs_own_controls_are_never_overridden(temp_workspace):
    """The other half of the control case: a run that DID choose gets its
    choice. The harness supplies a reading only where none was made."""
    df = _confounded()
    df["extra"] = df["y"] * 0.5 + df["c"]
    loop = AgentLoop("projown")
    path = _write("projown", df)
    action = {"path": path, "feature": "x", "target": "y", "controls": ["c"]}
    out, ok, _ = loop._execute("test_hypothesis", action, step_index=1)
    assert ok and "TEST: multivariate" in out
    assert action["controls"] == ["c"], "the model's own control set stands"
    assert "ADJUSTED READING" not in out, "it already adjusted; nothing to add"


def test_the_adjusted_estimate_is_citable_not_just_printed(temp_workspace):
    """A number the run may not cite is a number it cannot report. The gate
    reads the ledger, so the harness's own fit has to be in it."""
    loop = AgentLoop("projcite")
    path = _write("projcite", _confounded())
    out, ok, _ = loop._execute(
        "test_hypothesis", {"path": path, "feature": "x", "target": "y"}, step_index=1)
    assert ok and "ADJUSTED READING" in out
    adjusted = [e for e in loop.ledger.items
                if str(e.ref_id or "").endswith(":test_hypothesis:adjusted")]
    assert len(adjusted) == 1, "the adjusted fit must be admitted once"
    assert "c" in (adjusted[0].meta or {}).get("measured_columns", [])
    assert adjusted[0].can_ground


def test_on_ordered_rows_the_second_reading_is_fitted_on_the_same_axis(temp_workspace):
    """BLADE `soccer` took the temporal branch. An OLS adjusted estimate
    printed beside a temporal fit would be the confident wrong number that
    branch exists to refuse, so the second reading uses the same engine — and
    the clock itself is never one of the columns held fixed."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(4)
    n = 240
    c = rng.normal(size=n)
    df = pd.DataFrame({
        "date": pd.date_range("2015-01-01", periods=n, freq="D"),
        "c": c,
        "x": c + rng.normal(0, 0.5, size=n),
        "y": 2 * c + rng.normal(0, 0.5, size=n),
    })
    loop = AgentLoop("projts", save_pipeline=False)
    path = _write("projts", df)
    action = {"path": path, "feature": "x", "target": "y"}
    out, ok, _ = loop._execute("test_hypothesis", action, step_index=1)
    assert ok and "TEST: timeseries" in out
    assert "ADJUSTED READING" in out
    assert "controls" not in action, "the harness does not rewrite the run's action"
    # The clock is still never among the columns held fixed. Read off the LIST
    # the note names, not the whole block: `date` legitimately appears in a
    # timeseries reading as the axis it was fitted along, so searching the
    # block would assert the opposite of what it means.
    offered = re.search(r"associate with BOTH .*?: \[(.*?)\]", out)
    assert offered, out[:400]
    assert "date" not in offered.group(1), offered.group(1)


def test_a_temporal_test_the_run_already_adjusted_gets_no_second_reading(temp_workspace):
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(4)
    n = 240
    c = rng.normal(size=n)
    df = pd.DataFrame({
        "date": pd.date_range("2015-01-01", periods=n, freq="D"),
        "c": c,
        "x": c + rng.normal(0, 0.5, size=n),
        "y": 2 * c + rng.normal(0, 0.5, size=n),
    })
    loop = AgentLoop("projts2", save_pipeline=False)
    path = _write("projts2", df)
    action = {"path": path, "feature": "x", "target": "y", "controls": ["c"]}
    out, ok, _ = loop._execute("test_hypothesis", action, step_index=1)
    assert ok and "ADJUSTED READING" not in out
    assert action["controls"] == ["c"]


def test_a_temporal_refusal_is_not_answered_by_an_ordinary_regression(temp_workspace):
    """Three random walks. `timeseries` refuses a level fit between integrated
    series; an OLS on the same columns returns a confident coefficient
    (measured: -0.4317) for a relationship that does not exist. The second
    reading has to inherit the refusal, not route around it."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(0)
    n = 300
    df = pd.DataFrame({
        "date": pd.date_range("2015-01-01", periods=n, freq="D"),
        "c": np.cumsum(rng.normal(size=n)),
        "x": np.cumsum(rng.normal(size=n)),
        "y": np.cumsum(rng.normal(size=n)),
    })
    loop = AgentLoop("projwalk", save_pipeline=False)
    path = _write("projwalk", df)
    action = {"path": path, "feature": "x", "target": "y"}
    out, ok, _ = loop._execute("test_hypothesis", action, step_index=1)
    assert ok and "TEST: timeseries" in out
    assert "ADJUSTED READING: none" in out
    assert "non-stationary" in out
    assert "controls" not in action, "nothing was fitted, so nothing is claimed"


def test_the_clock_is_never_one_of_the_columns_held_fixed(temp_workspace):
    """A coarse clock — twenty quarters, twelve rows each — orders the rows AND
    passes every control rule. It is still the axis, and an axis cannot also be
    a covariate in a fit along it."""
    import numpy as np
    import pandas as pd
    from app.engines.agent_loop import admissible_controls

    rng = np.random.default_rng(6)
    periods, per = 20, 12
    n = periods * per
    quarter = np.repeat(pd.date_range("2015-01-01", periods=periods, freq="QS").values, per)
    trend = np.repeat((np.arange(periods) - periods / 2) / 8.0, per)
    df = pd.DataFrame({
        "quarter": quarter,
        "x": trend + rng.normal(0, 0.3, n),
        "y": 2 * trend + rng.normal(0, 0.3, n),
    })
    path = _write("projyear", df)
    reread = pd.read_csv(__import__("app.engines.workspace_tools", fromlist=["x"])
                         .project_root("projyear") / path)
    offered, why = admissible_controls(reread, "x", "y")
    assert offered == ["quarter"], why

    loop = AgentLoop("projyear", save_pipeline=False)
    action = {"path": path, "feature": "x", "target": "y"}
    out, ok, _ = loop._execute("test_hypothesis", action, step_index=1)
    assert ok and "TEST: timeseries" in out
    assert "quarter" not in (action.get("controls") or [])
    assert "ADJUSTED READING: none" in out and "clock ordering these rows" in out
