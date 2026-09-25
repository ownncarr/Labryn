"""The pending question is DURABLE, and the replay proves the whole round trip.

`FIELD_04` claim 3's root cause is a persistence hole, not a reasoning one: the
structured question left the process in the HTTP response body and the client
held it in React state. Measured against the live store before this existed --
444 messages across 110 projects, 112 agent replies with a next turn, and zero
rows anywhere recording that a question had been asked.

So the regression that matters is not "does `resume` return a string" -- the
sibling module pins that with no I/O at all. It is: **write the record the way
the route will write it, read it back through a real store on a later turn, and
rejoin the answer.** That is what this file does, against `store.save_socratic`
/ `store.latest_socratic` on a temp workspace.

No schema change was needed. `socratic` is already a per-project append-only
JSON journal keyed by `kind`, and its own schema comment blesses a ledger that
is not socratic living in it (`engines/memory`). Two kinds must never collide,
which is the last test here.

Two domains sharing no vocabulary, same as the sibling module: a cave survey and
a saddler's bench.
"""
from __future__ import annotations

import pytest

from app import store
from app.engines import clarify


def _survey_question() -> clarify.Question:
    return clarify.Question(
        question="Which measurement should the dolines be compared on?",
        header="Target",
        because="The ask names no measurement, and the survey holds several.",
        options=[
            clarify.Option("Conduit length by doline"),
            clarify.Option("Drip rate by chamber"),
        ],
    )


def _bench_question() -> clarify.Question:
    return clarify.Question(
        question="Which pair should the significance test run on?",
        header="Pair",
        because="Two numeric columns were named and three exist.",
        options=[
            clarify.Option("Girth width against stirrup weight"),
            clarify.Option("Girth width against stitch count"),
        ],
    )


CASES = [
    pytest.param("proj-karst", _survey_question, "compare the two of them", id="karst"),
    pytest.param("proj-saddlery", _bench_question, "is that difference real?",
                 id="saddlery"),
]


def _turn(project_id: str, question, task: str):
    """What the route does on the turn that ASKS: reply, then journal."""
    agent = store.append_message(project_id, "agent", "…" + question.question)
    store.save_socratic(
        project_id, clarify.STORE_KIND,
        clarify.pending(question, task=task, asked_in_message=agent["id"]),
    )
    return agent


@pytest.mark.parametrize("pid,make_q,task", CASES)
def test_the_question_is_rejoined_to_its_answer_a_turn_later(
    temp_workspace, pid, make_q, task
):
    """The full round trip through a real store, in the route's own order.

    *Mutant:* the record is kept in module state instead of the journal. It
    survives this test and dies on the first restart -- which is exactly the
    hole being closed, and a memory-only fix would pass a test that did not
    read it back.
    """
    store.upsert_project(pid, name=pid)
    q = make_q()
    store.append_message(pid, "user", task)
    agent = _turn(pid, q, task)

    # --- a later turn, with nothing carried over in memory -----------------
    transcript = store.project_messages(pid)
    assert transcript[-1]["id"] == agent["id"]

    out = clarify.resume(
        store.latest_socratic(pid, clarify.STORE_KIND),
        q.options[0].label,
        last_message_id=transcript[-1]["id"],
    )
    assert out is not None
    assert task in out, "the resumed turn carries the task the question blocked"
    assert q.options[0].label in out


@pytest.mark.parametrize("pid,make_q,task", CASES)
def test_consuming_the_record_keeps_the_journal(temp_workspace, pid, make_q, task):
    """`{}` closes the record. What was asked, and when, is still on disk.

    *Mutant:* consumption DELETEs the row. A run whose log no longer contains
    the question it stopped on is a run nobody can reconstruct -- `describe()`'s
    own words, and the reason the journal is append-only.
    """
    store.upsert_project(pid, name=pid)
    q = make_q()
    agent = _turn(pid, q, task)

    store.save_socratic(pid, clarify.STORE_KIND, {})

    assert clarify.resume(
        store.latest_socratic(pid, clarify.STORE_KIND),
        q.options[0].label, last_message_id=agent["id"],
    ) is None, "an answered question is not answered twice"

    journal = store.socratic_journal(pid, clarify.STORE_KIND)
    assert len(journal) == 2
    assert journal[0]["question"]["question"] == q.question
    assert journal[-1] == {}


def test_the_pending_record_does_not_collide_with_the_other_journals(temp_workspace):
    """`socratic` holds three kinds already. A fourth must not disturb them.

    *Mutant:* `STORE_KIND` is set to "framing" or "memory". `latest_socratic`
    filters by kind, so the collision is silent until a durable fact ledger
    comes back as a clarify question.
    """
    pid = "proj-mixed"
    store.upsert_project(pid, name=pid)
    q = _survey_question()

    store.save_socratic(pid, "framing", {"questions": ["what is the objective?"]})
    store.save_socratic(pid, "memory", {"facts": [{"text": "the survey is metric"}]})
    _turn(pid, q, "compare the two of them")

    assert store.latest_socratic(pid, "framing") == {
        "questions": ["what is the objective?"]
    }
    assert store.latest_socratic(pid, "memory") == {
        "facts": [{"text": "the survey is metric"}]
    }
    assert clarify.STORE_KIND not in ("framing", "challenge", "memory", "program")
    pending = store.latest_socratic(pid, clarify.STORE_KIND)
    assert pending["question"]["question"] == q.question


def test_a_turn_with_no_pending_record_is_byte_identical_to_today(temp_workspace):
    """Nothing blocks. A project that was never asked anything resumes nothing.

    *Mutant:* `resume` returns the bare text instead of None when there is no
    record. Every turn in the product is then silently a 'resumption' of
    itself, and the route's `_resumed or message` branch stops being dead.
    """
    pid = "proj-quiet"
    store.upsert_project(pid, name=pid)
    agent = store.append_message(pid, "agent", "here is what the file holds.")

    assert store.latest_socratic(pid, clarify.STORE_KIND) is None
    assert clarify.resume(
        store.latest_socratic(pid, clarify.STORE_KIND),
        "Conduit length by doline",
        last_message_id=agent["id"],
    ) is None
