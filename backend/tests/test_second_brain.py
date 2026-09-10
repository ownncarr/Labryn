"""What the user thinks is kept, and a correction actually revises something.

Before this, the `messages` table was the entire memory schema. A standing
preference lived in the transcript and nowhere else, so it expired with the
token budget; and a finding the user had explicitly refuted kept being injected
into every subsequent prompt under the header "ESTABLISHED FINDINGS (measured;
you may cite these)", because `save_finding` is write-only and there is no
update or retract path anywhere in the API.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines import converse, memory, understanding
from app.engines.understanding import Intent, Understanding


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-mem", name="memory")
    return "proj-mem"


@pytest.fixture()
def client(project):
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


# --- the ledger itself -----------------------------------------------------
def test_a_stated_preference_is_kept(project):
    memory.record(project, [
        {"kind": "preference", "statement": "always give effect sizes, never just p values"},
    ], source_message_id="msg-1")
    mem = memory.load(project)
    assert [f.statement for f in mem.live] == [
        "always give effect sizes, never just p values"
    ]
    assert "effect sizes" in memory.render_block(mem)


def test_restating_the_same_preference_does_not_duplicate_it(project):
    for _ in range(3):
        memory.record(project, [{"kind": "preference", "statement": "Keep it short."}])
        memory.record(project, [{"kind": "preference", "statement": "keep it short"}])
    assert len(memory.load(project).live) == 1


def test_a_kind_nobody_anticipated_is_kept_not_dropped(project):
    """The kinds are suggestions in a schema, not a closed enum enforced here."""
    memory.record(project, [{"kind": "deadline", "statement": "board meeting on friday"}])
    assert "board meeting on friday" in memory.render_block(memory.load(project))


def test_a_correction_supersedes_the_fact_it_names(project):
    memory.record(project, [{"kind": "hunch", "statement": "the march spike is seasonal"}])
    old = memory.load(project).live[0]
    memory.record(project, [
        {"kind": "correction", "statement": "the march spike was a billing bug",
         "corrects": old.id},
    ])
    mem = memory.load(project)
    live = [f.statement for f in mem.live]
    assert "the march spike was a billing bug" in live
    assert "the march spike is seasonal" not in live
    assert "seasonal" not in memory.render_block(mem).split("earlier statement")[0]


def test_a_superseded_fact_is_kept_not_deleted(project):
    """'I used to think X' is worth knowing; a memory that rewrites itself
    cannot be audited."""
    memory.record(project, [{"kind": "hunch", "statement": "seasonality"}])
    memory.record(project, [{"kind": "correction", "statement": "billing bug",
                             "corrects": memory.load(project).live[0].id}])
    mem = memory.load(project)
    assert len(mem.facts) == 2 and len(mem.live) == 1


def test_the_empty_block_states_its_own_scope(project):
    """It must not offer to remember something it structurally cannot."""
    block = memory.render_block(memory.load(project))
    assert "THIS workspace only" in block
    assert "nothing recorded here yet" in block


def test_memory_survives_a_restart(project, monkeypatch):
    memory.record(project, [{"kind": "constraint", "statement": "exclude pre-2019 rows"}])
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    assert "exclude pre-2019 rows" in memory.render_block(memory.load(project))


def test_memory_does_not_leak_between_workspaces(project):
    """Project-scoped by design: there is no user in the schema to key it to,
    and promising cross-workspace recall we cannot deliver is the worse bug."""
    store.upsert_project("proj-other", name="other")
    memory.record(project, [{"kind": "preference", "statement": "effect sizes always"}])
    assert memory.load("proj-other").live == []


# --- the whole turn --------------------------------------------------------
def _u(**kw) -> Understanding:
    kw.setdefault("intents", [Intent("converse", "chat")])
    return Understanding(restatement="", user_goal="", reasoning="", **kw)


def test_a_turn_that_asserts_something_writes_it_down(client, monkeypatch):
    monkeypatch.setattr(converse, "reply", lambda *a, **k: "noted")
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u(
        durable_facts=[{"kind": "preference",
                        "statement": "always give effect sizes, never just p values"}],
    ))
    body = client.post("/api/projects/proj-mem/chat",
                       json={"message": "standing rule: always give effect sizes"}).json()
    assert body["memory"]["live"] == 1
    assert body["memory"]["facts"][0]["sourceMessageId"] == body["messages"][0]["id"]


def test_the_preference_reaches_the_next_turn_after_the_transcript_evicts_it(
    client, monkeypatch
):
    """The headline second-brain property, end to end.

    State a preference, bury it under forty exchanges, and check that what
    reaches the model still contains it. Before this the transcript was the only
    memory and it was gone.
    """
    memory.record("proj-mem", [
        {"kind": "preference", "statement": "always give effect sizes, never just p values"},
    ])
    for i in range(40):
        store.append_message("proj-mem", "user", f"question {i} " + "padding " * 40)
        store.append_message("proj-mem", "agent", f"answer {i} " + "padding " * 40)

    seen = {}

    def _capture(message, **kw):
        seen.update(kw)
        return "ok"

    monkeypatch.setattr(converse, "reply", _capture)
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u())
    body = client.post("/api/projects/proj-mem/chat",
                       json={"message": "what's my standing preference?"}).json()

    blocks = "\n".join(seen["context_blocks"])
    assert "always give effect sizes" in blocks, (
        "the preference was evicted with the transcript"
    )
    assert body["context"]["hasMemory"] is True


def test_a_refuted_finding_stops_being_offered_as_measured(client, monkeypatch):
    """`save_finding` has no retract path; the refusal has to work anyway."""
    store.create_run("run-mem", "proj-mem", "objective")
    store.save_finding("run-mem", "proj-mem", {
        "id": "find-1", "title": "The March churn spike is seasonal",
        "description": "", "confidence": 0.8,
    })
    seen = {}

    def _capture(message, **kw):
        seen.update(kw)
        return "ok"

    monkeypatch.setattr(converse, "reply", _capture)
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u(
        intents=[Intent("advise", "correct the finding")],
        durable_facts=[{"kind": "correction", "corrects": "find-1",
                        "statement": "the march spike was a billing bug, not seasonality"}],
    ))
    client.post("/api/projects/proj-mem/chat",
                json={"message": "no, that's wrong — it was a billing bug"})

    # Next turn: the finding must no longer be presented as citable.
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u(
        intents=[Intent("advise", "what do we know")],
    ))
    client.post("/api/projects/proj-mem/chat", json={"message": "so what do we know?"})

    blocks = seen["context_blocks"]
    established = [b for b in blocks if b.startswith("ESTABLISHED FINDINGS")]
    refuted = [b for b in blocks if b.startswith("FINDINGS THE USER HAS REFUTED")]
    assert not established or "find-1" not in established[0], (
        "a finding the user refuted was still labelled 'measured; you may cite these'"
    )
    assert refuted and "find-1" in refuted[0]
    assert "billing bug" in "\n".join(blocks)


def test_ruled_out_hypotheses_reach_the_conversation(client, monkeypatch):
    """`render_ruled_out` existed, was purpose-built, and had no chat caller."""
    store.create_run("run-h", "proj-mem", "objective")
    store.save_hypotheses("run-h", "proj-mem", [
        {"id": "h1", "statement": "Seasonality explains the March spike",
         "status": "refuted", "rationale": ""},
    ])
    seen = {}
    monkeypatch.setattr(converse, "reply",
                        lambda message, **kw: seen.update(kw) or "ok")
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: _u(
        intents=[Intent("advise", "what next")]))
    client.post("/api/projects/proj-mem/chat", json={"message": "what should we try next"})
    assert "ALREADY TESTED" in "\n".join(seen["context_blocks"])
