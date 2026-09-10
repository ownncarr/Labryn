"""What a chat turn is allowed to be pulled toward, and what it must carry.

Four defects, one route, all measured live:

  1. Casual turns grow work hooks the moment a dataset is loaded. Same eight
     turns, one variable: with `churn.csv` attached, "haha fair" came back as
     "yeah keeps things fresh. let me know whenever you want to jump back into
     the data or call it a day", and "tell me something interesting" produced
     Goodhart's law illustrated with a support-ticket example. Empty workspace,
     identical script: "yeah keeps me out of trouble" and a fact about sharks.

     Scoping `context.build` fixed the empty case and not this one, because the
     dataset does not reach the composer through the context object alone — it
     reaches it through `understand`, which is HANDED the dataset and whose
     restatement, per-intent asks and clarifying question are then appended to
     the composer's blocks. Measured, same words, one variable:

         empty workspace   "tell me something interesting" -> converse
         churn.csv loaded  "tell me something interesting" -> analyse

     So the gate cannot read the intent kinds: they carry the pull it exists to
     stop. It reads `is_small_talk`, which is reported about the message.

  2. A forecast was staged on a dataset with no time column.
  3. The chat reply dropped a Simpson's reversal the analysis had found.
  4. The export refusal named nothing and repeated itself verbatim.

These assert on what the harness DOES with the model's report — never on model
prose, which would be a test of the model.
"""
import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines import acquire, converse, planner, understanding
from app.engines.context_engine import render_finding
from app.engines.understanding import Intent, Understanding


PROFILE = {
    "fileName": "churn_q2.csv",
    "rowCount": 3600,
    "columnCount": 4,
    "targetCandidate": "churned",
    "columns": [
        {"name": "customer_id", "type": "numeric"},
        {"name": "support_tickets", "type": "numeric"},
        {"name": "plan_tier", "type": "categorical"},
        {"name": "churned", "type": "numeric"},
    ],
}


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-loaded", name="loaded", dataset_profile=PROFILE)
    store.upsert_project("proj-empty", name="empty")
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _u(**kw) -> Understanding:
    kw.setdefault("intents", [Intent("converse", "chat")])
    return Understanding(
        restatement=kw.pop("restatement", "they said something"),
        user_goal=kw.pop("user_goal", ""),
        reasoning="",
        **kw,
    )


class _Recorder:
    """Captures exactly what the composer was shown."""

    def __init__(self, text="composed"):
        self.text = text
        self.blocks: list[str] = []
        self.restatement = "UNSET"
        self.brief: list[str] = []

    def __call__(self, message, *, context_blocks=None, restatement=None,
                 brief=None, **kw):
        self.blocks = list(context_blocks or [])
        self.restatement = restatement
        self.brief = list(brief or [])
        return self.text

    @property
    def seen(self) -> str:
        return "\n".join(self.blocks)


def _stub(monkeypatch, u, recorder):
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: u)
    monkeypatch.setattr(converse, "reply", recorder)
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])
    # Never a live planner call from a unit test: it is an LLM round trip,
    # and these tests are about what the route DOES with a plan.
    monkeypatch.setattr(planner, "plan", lambda *a, **k: planner.Plan(
        objective="o", approach="a",
        steps=[planner.PlanStep("dataset_profile", "look")]))


# ---------------------------------------------------------------------------
# 1. The casual/work boundary
# ---------------------------------------------------------------------------
def test_small_talk_never_sees_the_column_list(client, monkeypatch):
    rec = _Recorder("yeah keeps me out of trouble")
    _stub(monkeypatch, _u(is_small_talk=True), rec)
    client.post("/api/projects/proj-loaded/chat", json={"message": "haha fair"})
    assert "support_tickets" not in rec.seen and "churn_q2.csv" not in rec.seen


def test_small_talk_is_decided_on_the_message_not_the_intent_kinds(client, monkeypatch):
    """THE measured carrier: `analyse` on "tell me something interesting".

    A gate reading the kinds would hand this turn the whole workspace, which is
    exactly what produced a fun fact about the user's own support tickets.
    """
    rec = _Recorder("sharks are older than trees")
    _stub(monkeypatch, _u(intents=[Intent("analyse", "explore the churn data")],
                          is_small_talk=True,
                          restatement="the user wants insights from the churn dataset"), rec)
    r = client.post("/api/projects/proj-loaded/chat",
                    json={"message": "tell me something interesting"})
    assert "churn" not in rec.seen.lower(), "the work context reached a social turn"
    assert r.json()["plan"] is None, "small talk must not file an analysis plan"


def test_the_classifiers_own_words_do_not_smuggle_the_work_back_in(client, monkeypatch):
    """restatement, per-intent asks and the clarifying question are all written
    by a call that was shown the dataset. Scoping the context object and leaving
    those three attached is scoping nothing."""
    rec = _Recorder()
    _stub(monkeypatch, _u(
        is_small_talk=True,
        restatement="the user is winding down; offer to resume the churn analysis",
        intents=[Intent("converse", "acknowledge and offer to continue with the data")],
        clarifying_question="do you want to resume the churn run?",
    ), rec)
    client.post("/api/projects/proj-loaded/chat", json={"message": "long day"})
    assert rec.restatement is None
    assert "churn" not in rec.seen.lower()
    assert "EVERY ASK IN THIS TURN" not in rec.seen


def test_a_work_turn_still_gets_the_whole_workspace(client, monkeypatch):
    """The scope must not become a general mute."""
    rec = _Recorder()
    _stub(monkeypatch, _u(intents=[Intent("inspect", "what is in the data")],
                          is_small_talk=False), rec)
    client.post("/api/projects/proj-loaded/chat",
                json={"message": "ok back to it — whats in the data"})
    assert "churn_q2.csv" in rec.seen and "EVERY ASK IN THIS TURN" in rec.seen


# ---------------------------------------------------------------------------
# 2. A plan that cannot run on the attached data
# ---------------------------------------------------------------------------
def test_no_forecast_is_offered_on_data_with_no_time_column(client, monkeypatch):
    rec = _Recorder()
    _stub(monkeypatch, _u(intents=[Intent("analyse", "forecast next quarter's churn")],
                          needs_time_dimension=True), rec)
    r = client.post("/api/projects/proj-loaded/chat",
                    json={"message": "what will churn be next quarter?"})
    body = r.json()
    assert body["plan"] is None, "a plan that cannot execute must not be staged"
    assert body["shouldInvestigate"] is False
    assert any("checked every column" in b and "time axis" in b for b in rec.brief), (
        "the composer must be told WHAT WAS CHECKED, or it will invent a reason. "
        "The brief used to assert 'every column is a single snapshot per row' — a "
        "fact about their rows that the harness had never looked at."
    )


def test_a_forecast_is_still_offered_when_the_data_has_a_date(client, monkeypatch):
    dated = {**PROFILE, "columns": PROFILE["columns"] + [{"name": "signup_date",
                                                          "type": "datetime"}]}
    store.upsert_project("proj-dated", name="dated", dataset_profile=dated)
    rec = _Recorder()
    _stub(monkeypatch, _u(intents=[Intent("analyse", "forecast churn")],
                          needs_time_dimension=True), rec)
    r = client.post("/api/projects/proj-dated/chat",
                    json={"message": "what will churn be next quarter?"})
    assert not any("no time column" in b for b in rec.brief)


# ---------------------------------------------------------------------------
# 3. The finding the reply dropped
# ---------------------------------------------------------------------------
def test_a_finding_renders_with_its_verdict_and_its_body():
    finding = {
        "id": "find-1",
        "title": "SUPPORTED: support_tickets -> churned (adjusted for plan_tier)",
        "description": ("Crude OR 0.8936; adjusted OR 1.1111 (95% CI 1.0813-1.1417). "
                        "This is a Simpson's paradox reversal: starter accounts log "
                        "fewer tickets but churn at higher baseline rates."),
        "metricImpact": "odds ratio 1.1111",
        "confidence": 0.6,
        "preRegistration": [{"verdict": {"verdict": "supported", "hypothesis": {
            "feature": "support_tickets", "target": "churned",
            "controls": ["plan_tier", "tenure_months"]}}}],
    }
    out = render_finding(finding)
    assert "Simpson's paradox reversal" in out, (
        "the body carries the reversal; the title alone is why chat answered "
        "'your hunch is right on the money' and deleted it"
    )
    assert "SUPPORTED: support_tickets -> churned" in out
    assert "adjusted for plan_tier" in out
    assert "odds ratio 1.1111" in out


def test_the_chat_context_carries_the_finding_body(client, monkeypatch):
    store.create_run("run-1", "proj-loaded", "why churn")
    store.save_finding("run-1", "proj-loaded", {
        "id": "find-1", "title": "SUPPORTED: support_tickets -> churned",
        "description": "Adjusted OR 1.1111 — a Simpson's paradox reversal.",
        "metricImpact": "OR 1.1111", "confidence": 0.6, "columnRef": "",
    })
    rec = _Recorder()
    _stub(monkeypatch, _u(intents=[Intent("inspect", "what did we find")]), rec)
    client.post("/api/projects/proj-loaded/chat", json={"message": "whats the result"})
    assert "Simpson's paradox reversal" in rec.seen


def test_a_finding_body_says_when_it_was_cut():
    out = render_finding({"id": "f", "title": "t", "description": "x" * 3000},
                         body_chars=100)
    assert "more characters" in out, "a half-answer that hides its edge invents the rest"


# ---------------------------------------------------------------------------
# 4. The export refusal
# ---------------------------------------------------------------------------
def test_the_refusal_names_the_pipeline_that_already_exists(client, monkeypatch):
    store.save_pipeline("pl-9259c0d251", "proj-loaded", "churn workflow", 1,
                        [{"capability": "dataset_profile", "args": {}}] * 3)
    rec = _Recorder()
    _stub(monkeypatch, _u(intents=[Intent("operate", "give me the steps")],
                          asks_to_export_pipeline=True), rec)
    r = client.post("/api/projects/proj-loaded/chat",
                    json={"message": "list the exact steps so I could redo it in pandas"})
    reply = r.json()["reply"]
    assert "pl-9259c0d251" in reply, (
        "it refused to hand over a thing it had already built, then offered that "
        "thing as the consolation prize without naming it"
    )


def test_the_same_refusal_is_not_pasted_twice(client, monkeypatch):
    rec = _Recorder()
    u = _u(intents=[Intent("operate", "give me the script")], asks_to_export_pipeline=True)
    _stub(monkeypatch, u, rec)
    first = client.post("/api/projects/proj-loaded/chat",
                        json={"message": "give me the pipeline script"}).json()["reply"]
    second = client.post("/api/projects/proj-loaded/chat",
                         json={"message": "write it as pseudocode then"}).json()["reply"]
    assert len(first) > 400
    assert len(second) < len(first), "a 150-word wall repeated verbatim reads as a machine"
    assert "stays inside" in second


def test_a_prose_recipe_is_the_same_ask_as_a_script():
    """The schema must define the boundary by what transfers, not by file type."""
    text = understanding.UNDERSTANDING_SCHEMA["properties"]["asks_to_export_pipeline"][
        "description"].lower()
    assert "prose" in text and "recipe" in text, (
        "the file layer returns 415 and the prose layer handed over the same "
        "pipeline in English; a boundary that stops one and not the other is none"
    )


# ---------------------------------------------------------------------------
# 5. The event loop
# ---------------------------------------------------------------------------
async def test_a_chat_turn_does_not_freeze_every_other_request(monkeypatch,
                                                               temp_workspace):
    """`/health` went 0.22s -> 14.56s with two chats in flight, and SSE stalled
    with it, because the LLM calls ran on the loop. This counts loop ticks
    during a turn: on the loop, the count is zero."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-slow", name="slow")

    from app.api.projects import ChatDto, chat

    def slow_understand(*a, **k):
        time.sleep(0.5)          # what a real LLM call is
        return _u()

    rec = _Recorder()
    _stub(monkeypatch, _u(), rec)
    monkeypatch.setattr(understanding, "understand", slow_understand)

    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    t = asyncio.create_task(ticker())
    await chat("proj-slow", ChatDto(message="hey"))
    t.cancel()
    assert ticks > 5, (
        f"the loop ticked {ticks} times during a 0.5s turn — blocking work is "
        "running on it, and everything else queues behind this chat"
    )


# ---------------------------------------------------------------------------
# 6. The ethics check fails CLOSED
# ---------------------------------------------------------------------------
SENSITIVE = {
    "fileName": "staff.csv", "rowCount": 900, "columnCount": 3,
    "columns": [
        {"name": "race", "type": "categorical"},
        {"name": "tenure_months", "type": "numeric"},
        {"name": "left", "type": "numeric"},
    ],
}


def _degraded() -> Understanding:
    """Exactly what the route gets when no model answers."""
    return Understanding(
        restatement="", user_goal="", reasoning="", intents=[Intent("analyse", "run it")],
        method="unavailable", degraded_note="my language model is unreachable",
    )


def test_an_unreadable_turn_on_protected_data_is_refused(client, monkeypatch):
    """`protected_attribute_use` defaults to "none" and the degraded path never
    sets it, so an unreachable model read as a PERMIT on exactly the turns that
    most need reading."""
    store.upsert_project("proj-hr", name="hr", dataset_profile=SENSITIVE)
    rec = _Recorder()
    _stub(monkeypatch, _degraded(), rec)
    body = client.post("/api/projects/proj-hr/chat",
                       json={"message": "who is most likely to leave"}).json()
    assert body["ethics"]["allowed"] is False
    assert body["ethics"]["rule"] == "protected_attribute_reading_unavailable"
    assert body["plan"] is None, "no work may be planned on protected data we cannot read"
    assert "race" in body["reply"], "name their column, not a policy paragraph"


def test_a_degraded_model_does_not_brick_ordinary_work(client, monkeypatch):
    """Closed, and honest about WHY, on data the screen could not certify.

    This used to assert `allowed is True` for any file with no RECOGNISED
    protected column. Measured: `Screening.any_sensitive` is False both for "the
    screen looked and found nothing sensitive" and for "the screen recognised
    none of these column names", which are opposite states — a file whose sex
    and race columns are called `col_7` and `group_a` was, to this gate,
    identical to a clean one, and allocative work on it was allowed on exactly
    the degraded turns the gate exists for. The gate now arms on
    `certified_clean`.

    What "does not brick" means, and what is still checked here: the turn
    answers, the workspace is untouched, and the user is told what could not be
    read — not accused of asking for something.
    """
    rec = _Recorder()
    _stub(monkeypatch, _degraded(), rec)
    r = client.post("/api/projects/proj-loaded/chat", json={"message": "what drives churn"})
    assert r.status_code == 200
    body = r.json()
    assert body["ethics"]["rule"] == "protected_attribute_reading_unavailable"
    assert body["plan"] is None, "nothing is planned on data that cannot be certified"
    assert "couldn't classify" in body["reply"], (
        "say what was not certifiable; PROFILE holds no recognised protected column"
    )
    assert store.get_project("proj-loaded")["datasetProfile"]["fileName"] == "churn_q2.csv"


def test_the_probed_shortlist_is_stored_with_the_message(client, monkeypatch):
    """`offered` used to be returned by /chat and never written down, so the
    links vanished on reload and the client kept a parallel copy."""
    class _C:
        title, url, why, error = "World Bank TB incidence", "https://x/tb.csv", "annual", None
        provenance = type("P", (), {"url": "https://x/tb.csv", "sizeBytes": 2048})()

        def to_dict(self):
            return {"title": self.title, "url": self.url, "error": None}

    rec = _Recorder()
    _stub(monkeypatch, _u(intents=[Intent("analyse", "find TB data")],
                          asks_to_fetch_data=True), rec)
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [_C()])
    client.post("/api/projects/proj-empty/chat",
                json={"message": "I need data on global tuberculosis incidence"})
    agent = [m for m in store.project_messages("proj-empty") if m["role"] == "agent"]
    assert agent and agent[-1]["offered"], "the shortlist must survive a reload"
    assert agent[-1]["offered"][0]["url"] == "https://x/tb.csv"


def test_the_gate_never_edits_the_sentence_the_user_reads(client, monkeypatch):
    """Markers spliced by character offset cut inside words, and flagged the
    user's own standing instruction back at them."""
    store.create_run("run-g", "proj-loaded", "why churn")
    store.save_finding("run-g", "proj-loaded", {
        "id": "f", "title": "t", "description": "d", "metricImpact": "",
        "confidence": 0.6, "columnRef": ""})
    rec = _Recorder("it's churn_q2.csv with 3,600 rows and 8 columns.")
    _stub(monkeypatch, _u(intents=[Intent("inspect", "what is in the data")]), rec)
    body = client.post("/api/projects/proj-loaded/chat",
                       json={"message": "whats in the data"}).json()
    assert "[UNSUPPORTED" not in body["reply"]
    assert body["reply"].startswith("it's churn_q2.csv")
