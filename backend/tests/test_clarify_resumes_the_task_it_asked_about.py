"""A question the harness asked, and the answer rejoined to it.

`FIELD_04` claim 3: Labrynn offers four buttons, the user clicks one, and the
work the buttons were blocking never resumes. Measured 6 of 6 blocked turns.
The task is RESTATED correctly on all six, so the model is not what is missing.
What is missing, measured against the live store before this was written: 444
messages across 110 projects, 112 agent replies with a next turn, and ZERO rows
anywhere recording that a question was ever asked. The answer arrived as bare
text with nothing to rejoin it to.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2). A cave survey and a saddler's
bench. Same operation, no word in common, and neither appears in any ledger.
Passing one and failing the other would mean the code learned a domain.

THE DISTRACTOR IS THE POINT. An answer to a question that was never asked must
resume nothing -- resuming the wrong task is worse than resuming none. Every
refusal below is a separate case because each is a different way to be wrong:
no question outstanding, a stale one, one already consumed, a label borrowed
from a different question, and free text that only looks like a choice.
"""
from __future__ import annotations

import pytest

from app.engines.clarify import STORE_KIND, Option, Question, pending, resume

# The fixture that measures the REAL preamble, imported rather than re-derived.
from tests.test_prompt_compression import ALPHA_RUN_CEILING, alpha_reachable  # noqa: F401


# --- domain one: a cave survey ---------------------------------------------
KARST_TASK = "compare the two of them"
KARST_MSG = "msg-karst-0001"


def _karst() -> Question:
    q = Question(
        question="Which measurement should the dolines be compared on?",
        header="Target",
        because="The ask names no measurement, and the survey holds several.",
        options=[
            Option("Conduit length by doline", "mean conduit_m grouped by doline_id"),
            Option("Drip rate by chamber", "mean drip_ml_h grouped by chamber"),
            Option("Depth by doline", "mean depth_m grouped by doline_id"),
        ],
    )
    q.id = "q-karst01"
    return q


# --- domain two: a saddler's bench -----------------------------------------
SADDLERY_TASK = "is that difference real?"
SADDLERY_MSG = "msg-saddle-0001"


def _saddlery() -> Question:
    q = Question(
        question="Which pair should the significance test run on?",
        header="Pair",
        because="Two numeric columns were named and three exist.",
        options=[
            Option("Girth width against stirrup weight", "correlate girth_mm, stirrup_g"),
            Option("Girth width against stitch count", "correlate girth_mm, stitches"),
        ],
    )
    q.id = "q-saddle1"
    return q


DOMAINS = [
    pytest.param(_karst, KARST_TASK, KARST_MSG, id="karst"),
    pytest.param(_saddlery, SADDLERY_TASK, SADDLERY_MSG, id="saddlery"),
]


@pytest.mark.parametrize("make_q,task,msg_id", DOMAINS)
def test_an_answer_resumes_the_task_the_question_blocked(make_q, task, msg_id):
    """The original ask comes back, carrying the choice that unblocked it.

    *Mutant:* `resume` returns only `format_answer(...)`. The turn then reads as
    a bare choice with no task attached -- which is what the product does today,
    and the reason four of six replies claimed to have no data.
    """
    q = make_q()
    record = pending(q, task=task, asked_in_message=msg_id)
    chosen = q.options[0].label

    out = resume(record, chosen, last_message_id=msg_id)

    assert out is not None, "the user answered the question the harness just asked"
    assert task in out, (
        "the resumed turn must carry the ORIGINAL ask. The task is the thing the "
        "transport never sent, and without it the next turn is still a bare label."
    )
    assert chosen in out
    assert q.question in out, (
        "the question belongs in the resumed text too: the answer is only "
        "meaningful beside what was asked"
    )


@pytest.mark.parametrize("make_q,task,msg_id", DOMAINS)
def test_an_answer_to_a_question_that_was_never_asked_resumes_nothing(
    make_q, task, msg_id
):
    """THE DISTRACTOR. No outstanding question means no resumption, ever.

    A user can type the exact words of an option that was never offered to
    them -- the same sentence, on a project where the harness asked nothing.
    There is no record, so there is nothing to rejoin to, and the turn must
    behave exactly as it does today.

    *Mutant:* `resume` falls back to matching the text against any question it
    can find. It then resumes a task the user never asked to resume.
    """
    q = make_q()
    label = q.options[0].label

    assert resume(None, label, last_message_id=msg_id) is None
    assert resume({}, label, last_message_id=msg_id) is None
    assert resume({"question": None, "task": task, "askedInMessage": msg_id},
                  label, last_message_id=msg_id) is None


@pytest.mark.parametrize("make_q,task,msg_id", DOMAINS)
def test_a_question_the_user_scrolled_past_cannot_capture_a_later_turn(
    make_q, task, msg_id
):
    """Staleness. The question must still be the last thing said.

    The user ignored the buttons, asked three other things, and eventually
    typed a sentence that happens to read like one of the options. That is a
    new turn.

    *Mutant:* the `askedInMessage` check is dropped. A record then lives
    forever and hijacks the first turn that ever matches it.
    """
    q = make_q()
    record = pending(q, task=task, asked_in_message=msg_id)
    assert resume(record, q.options[0].label, last_message_id="msg-something-else") is None
    assert resume(record, q.options[0].label, last_message_id=None) is None


@pytest.mark.parametrize("make_q,task,msg_id", DOMAINS)
def test_an_answered_question_is_not_answered_twice(make_q, task, msg_id):
    """Consuming the record is writing `{}` -- the journal keeps what was asked.

    *Mutant:* consumption is a no-op. The same answer resumes the same task on
    every later turn that repeats it.
    """
    q = make_q()
    assert resume({}, q.options[0].label, last_message_id=msg_id) is None


def test_a_label_borrowed_from_a_different_question_resumes_nothing():
    """Cross-domain distractor: the right shape, the wrong question.

    The outstanding question is the cave survey's. The text is a real option
    label -- from the saddler's question, which this project never saw.

    *Mutant:* the label check compares against a global set of every label ever
    offered instead of THIS question's options.
    """
    record = pending(_karst(), task=KARST_TASK, asked_in_message=KARST_MSG)
    borrowed = _saddlery().options[0].label
    assert resume(record, borrowed, last_message_id=KARST_MSG) is None


@pytest.mark.parametrize("make_q,task,msg_id", DOMAINS)
def test_free_text_resumes_only_when_the_client_names_the_question(
    make_q, task, msg_id
):
    """The stated refusal, and the transport change that lifts it.

    Every question carries `allowsOther`, so an answer may be a sentence the
    harness never offered. Such a sentence is indistinguishable from a brand
    new ask by any honest server-side rule, so it does NOT resume -- until the
    client says which question it is answering, which it already knows.

    *Mutant:* free text resumes on the strength of the pending record alone.
    A user who abandons the question and types a fresh ask has the old task
    silently stapled to it.
    """
    q = make_q()
    record = pending(q, task=task, asked_in_message=msg_id)
    typed = "neither of those -- use the survey notes instead"

    assert resume(record, typed, last_message_id=msg_id) is None

    named = resume(record, typed, last_message_id=msg_id, answers_question_id=q.id)
    assert named is not None
    assert typed in named, "an Other answer is kept verbatim, never coerced to an option"
    assert task in named

    # And an id that is not this question's is still a refusal.
    assert resume(record, typed, last_message_id=msg_id,
                  answers_question_id="q-not-this") is None


def test_a_multi_select_answer_arrives_as_the_client_sends_it():
    """`chosen.join(', ')` is the live transport, and it must bind.

    *Mutant:* the comma split is dropped and the whole string is compared to a
    single label. Every multi-select answer then fails to bind and nothing
    resumes -- a silent regression that looks exactly like today's behaviour.
    """
    q = _karst()
    q.multi_select = True
    record = pending(q, task=KARST_TASK, asked_in_message=KARST_MSG)
    sent = ", ".join(o.label for o in q.options[:2])

    out = resume(record, sent, last_message_id=KARST_MSG)
    assert out is not None
    for o in q.options[:2]:
        assert o.label in out
    assert q.options[2].label not in out


def test_a_comma_inside_the_answer_is_not_a_separator():
    """Two ways a comma split alone gets the answer wrong, both silent.

    Nothing forbids a comma in an option label, and a free-text answer is a
    sentence.

    *Mutant:* the text is always split on commas. A label containing one then
    matches nothing and the click is refused; and a single-select "Other"
    sentence is delivered to the next turn truncated at its first comma,
    because `format_answer` takes `picked[0]`.
    """
    q = _karst()
    q.options[2] = Option("Depth, measured at the lip", "mean depth_m")
    record = pending(q, task=KARST_TASK, asked_in_message=KARST_MSG)

    out = resume(record, "Depth, measured at the lip", last_message_id=KARST_MSG)
    assert out is not None and "Depth, measured at the lip" in out

    typed = "neither, use the survey notes from last season"
    whole = resume(record, typed, last_message_id=KARST_MSG, answers_question_id=q.id)
    assert whole is not None
    assert typed in whole, "a free-text answer arrives whole or not at all"


def test_nothing_here_knows_a_word_in_advance():
    """No lexicon of answer shapes. Two lexicons were deleted in this repo.

    The only thing that binds an answer is the options THIS question generated
    at runtime, so a question about anything at all binds its own answers.

    *Mutant:* a phrase list -- "yes", "the first one", "option a" -- is added to
    catch answers that do not match a label. It would fire on a new turn that
    happens to start with "yes".
    """
    import re
    from pathlib import Path

    src = Path("app/engines/clarify.py").read_text(encoding="utf-8")
    body = src.split("def resume(", 1)[1]
    # Comments and the docstring explain the rule and legitimately quote the
    # words it refuses, so the assertion reads the CODE, not the prose that
    # describes it. See `check needles match prose`.
    chunks = body.split('"""')
    code = chunks[0] + "".join(chunks[2:])
    code = "\n".join(re.sub(r"#.*$", "", line) for line in code.splitlines())
    for banned in ("yes", "first one", "option a", "sure", "ok"):
        assert banned not in code.lower(), (
            f"{banned!r} is a guess at what an answer looks like; the options "
            "are the only vocabulary that binds"
        )


def test_the_store_kind_is_one_constant():
    """A string key written twice drifts. Both call sites import this one.

    *Mutant:* the route inlines "clarify_pending". The read side then looks
    under a key nothing writes and every resumption silently stops.
    """
    from pathlib import Path

    src = Path("app/engines/clarify.py").read_text(encoding="utf-8")
    assert src.count('"clarify_pending"') == 1
    assert STORE_KIND == "clarify_pending"


def test_the_preamble_is_untouched(alpha_reachable):
    """The preamble is untouched, asserted through the real fixture.

    Nothing in this build reaches the stable preamble -- the pending record is
    journalled, not prompted, and the resumed text is volatile turn content.
    Equality, not an upper bound: a ceiling that is never met is a ceiling
    nobody is defending.
    """
    from app.engines import agent_loop

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9254, f"the alpha preamble moved to {measured}"
    # The ceiling is IMPORTED, never typed. `test_the_preamble_ceiling_has_one_
    # definition` greps this directory for the literal and fails on a copy --
    # it caught this file doing exactly that before the line below replaced it.
    assert ALPHA_RUN_CEILING - measured == 26, "the headroom moved"


@pytest.mark.parametrize("make_q,task,msg_id", DOMAINS)
def test_what_a_resumed_turn_costs_is_bounded_by_what_was_already_said(
    make_q, task, msg_id
):
    """The added tokens are the task and the question -- both already in the
    transcript the model is handed anyway, so this is a re-statement and not
    new context. Pinned so a later edit cannot quietly make the resumed turn
    a paragraph.

    *Mutant:* `resume` starts appending every option's description, or the
    whole profile. The turn grows without bound and the budget notices late.
    """
    from app.engines.context_usage import estimate_tokens

    q = make_q()
    record = pending(q, task=task, asked_in_message=msg_id)
    label = q.options[0].label
    out = resume(record, label, last_message_id=msg_id)

    added = estimate_tokens(out) - estimate_tokens(label)
    assert 0 < added <= 60, f"resumed turn added {added} tokens over the bare answer"
