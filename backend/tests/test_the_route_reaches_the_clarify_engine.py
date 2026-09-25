"""The engine was right and the route never called it.

`test_clarify_resumes_the_task_it_asked_about` proves `clarify.resume` and
`clarify.pending` behave. It proves nothing about whether a real turn reaches
them, and for one round it did not: the engine shipped complete and inert, and
the product behaved exactly as it had before — a user clicked a button and the
blocked work stayed blocked. That is this codebase's dominant defect class, the
one the ledgers name over and over: **a fact is written in two places; one is
the truth, the other is what the system acts on.**

So these run the ACTUAL route. `chat()` is called, and the assertions are on
what `understand()` was handed and what the store holds afterwards — the two
observable ends of the wiring. A source-level assertion would pass on a call
that is dead behind an early return.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a bell foundry and a kelp farm.
Same operation, no word in common. Passing one and failing the other would mean
the route learned a domain rather than an invariant.

THE DEFAULT PATH IS A CASE. A client that never sends `answersClarify` must put
the same bytes on the wire and take the same path it took before the field
existed, which is why the last test asserts absence rather than behaviour.
"""
from __future__ import annotations

import pytest

from app import store
from app.api.projects import ChatDto, chat
from app.engines import acquire, converse, planner, understanding
from app.engines.clarify import STORE_KIND
from app.engines.understanding import Intent, Understanding


# --- domain one: a bell foundry --------------------------------------------
FOUNDRY_ASK = "compare the two of them"
FOUNDRY_Q = {
    "id": "q-foundry01",
    "question": "Which reading should the bells be compared on?",
    "header": "Reading",
    "because": "The ask names no reading, and the pour log holds several.",
    "options": [
        {"label": "Strike tone by mould", "description": "mean strike_hz by mould_id"},
        {"label": "Wall thickness by mould", "description": "mean wall_mm by mould_id"},
    ],
    "allowsOther": True,
}

# --- domain two: a kelp farm ------------------------------------------------
KELP_ASK = "is that gap real?"
KELP_Q = {
    "id": "q-kelp01",
    "question": "Which pair should the test run on?",
    "header": "Pair",
    "because": "Two measured columns were named and four exist.",
    "options": [
        {"label": "Blade length by raft", "description": "mean blade_cm by raft_id"},
        {"label": "Holdfast mass by raft", "description": "mean holdfast_g by raft_id"},
    ],
    "allowsOther": True,
}

DOMAINS = pytest.mark.parametrize(
    "ask,question",
    [(FOUNDRY_ASK, FOUNDRY_Q), (KELP_ASK, KELP_Q)],
    ids=["foundry", "kelp"],
)


def _u(**kw) -> Understanding:
    kw.setdefault("intents", [Intent("converse", "chat")])
    return Understanding(
        restatement=kw.pop("restatement", "they said something"),
        user_goal=kw.pop("user_goal", ""),
        reasoning="",
        **kw,
    )


class _Seen:
    """What `understand()` was handed, which is the only thing the resumption
    is allowed to change. The user's own words stay in the transcript."""

    def __init__(self, u: Understanding):
        self.u = u
        self.messages: list[str] = []

    def __call__(self, message, *a, **k):
        self.messages.append(message)
        return self.u

    @property
    def last(self) -> str:
        return self.messages[-1]


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-clarify", name="clarify")
    monkeypatch.setattr(converse, "reply", lambda *a, **k: "here is a question")
    monkeypatch.setattr(acquire, "discover", lambda *a, **k: [])
    monkeypatch.setattr(planner, "plan", lambda *a, **k: planner.Plan(
        objective="o", approach="a",
        steps=[planner.PlanStep("dataset_profile", "look")]))
    return "proj-clarify"


async def _ask(project, monkeypatch, question, ask):
    """Turn one: the harness asks. Returns the recorder."""
    seen = _Seen(_u(clarify_question=question))
    monkeypatch.setattr(understanding, "understand", seen)
    await chat(project, ChatDto(message=ask))
    return seen


# ---------------------------------------------------------------------------
# 1. The question is recorded by the route, not just by the engine
# ---------------------------------------------------------------------------
@DOMAINS
async def test_a_question_the_route_asked_is_journalled(project, monkeypatch,
                                                        ask, question):
    await _ask(project, monkeypatch, question, ask)
    record = store.latest_socratic(project, STORE_KIND)
    assert record, (
        "the turn asked a clarify question and nothing in the store records "
        "that it was ever asked — an answer will have nothing to rejoin to"
    )
    assert record.get("task") == ask, (
        f"journalled task {record.get('task')!r}, but the question blocked "
        f"{ask!r} — the answer would resume the wrong work"
    )


# ---------------------------------------------------------------------------
# 2. The answer reaches understanding as the TASK, not as a bare label
# ---------------------------------------------------------------------------
@DOMAINS
async def test_an_answer_resumes_the_blocked_task_through_the_route(
    project, monkeypatch, ask, question
):
    await _ask(project, monkeypatch, question, ask)

    label = question["options"][0]["label"]
    seen = _Seen(_u())
    monkeypatch.setattr(understanding, "understand", seen)
    await chat(project, ChatDto(message=label))

    assert ask in seen.last and label in seen.last, (
        f"understand() was handed {seen.last!r} — a clicked label with the "
        "task it unblocked stripped off is indistinguishable from a new ask"
    )


# ---------------------------------------------------------------------------
# 3. Consumed once. Answering twice is one resumption.
# ---------------------------------------------------------------------------
@DOMAINS
async def test_the_record_is_consumed_by_the_turn_that_answers_it(
    project, monkeypatch, ask, question
):
    await _ask(project, monkeypatch, question, ask)
    label = question["options"][0]["label"]

    seen = _Seen(_u())
    monkeypatch.setattr(understanding, "understand", seen)
    await chat(project, ChatDto(message=label))
    await chat(project, ChatDto(message=label))

    assert ask not in seen.messages[-1], (
        "the same answer resumed the same task twice — the record was never "
        "closed, so every later turn that happens to match a label is captured"
    )


# ---------------------------------------------------------------------------
# 4. FREE TEXT. This is the whole reason the id is on the wire.
# ---------------------------------------------------------------------------
@DOMAINS
async def test_free_text_resumes_only_when_the_client_names_the_question(
    project, monkeypatch, ask, question
):
    other = "neither, use the one from last season"

    await _ask(project, monkeypatch, question, ask)
    blind = _Seen(_u())
    monkeypatch.setattr(understanding, "understand", blind)
    await chat(project, ChatDto(message=other))
    assert ask not in blind.last, (
        "free text that matches no offered label resumed anyway — the server "
        "cannot tell it from a new ask, and guessing resumes the wrong work"
    )

    await _ask(project, monkeypatch, question, ask)
    named = _Seen(_u())
    monkeypatch.setattr(understanding, "understand", named)
    await chat(project, ChatDto(message=other, answersClarify=question["id"]))
    assert ask in named.last and other in named.last, (
        f"understand() was handed {named.last!r} — the client named the "
        "question this answers and the route still dropped the task"
    )


# ---------------------------------------------------------------------------
# 5. THE DEFAULT PATH. A field nobody sends changes nothing.
# ---------------------------------------------------------------------------
async def test_a_turn_with_no_pending_question_is_untouched(project, monkeypatch):
    seen = _Seen(_u())
    monkeypatch.setattr(understanding, "understand", seen)
    await chat(project, ChatDto(message=FOUNDRY_ASK))
    assert seen.last == FOUNDRY_ASK
    assert not store.latest_socratic(project, STORE_KIND)


def test_the_field_is_absent_unless_the_client_sends_it():
    assert ChatDto(message="hi").answersClarify is None
    assert "answersClarify" not in ChatDto(message="hi").model_dump(exclude_unset=True)


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1, applied to the route: no domain vocabulary in the wiring."""
    import inspect
    import re

    # Whole words. A substring scan fails on `d-raft-ing` and would have been
    # read as the route naming a kelp raft, which is the needle lying about
    # what it measures rather than the code being wrong.
    src = inspect.getsource(chat).lower()
    for word in ("bell", "foundry", "kelp", "raft", "mould", "strike_hz"):
        assert not re.search(rf"\b{word}\b", src), f"the route names {word!r}"
