"""A malformed clarification loses the FIELD that was malformed, not the turn.

THE DEFECT THESE PIN. `clarify.Question.validate` raised on nine separate
style and safety rules, and its one caller
(`understanding._structured_clarification`) has one handler for `ClarifyError`
that drops the question, its header, its blocker and every one of its other
options. A validator that refuses a badly formed question and a caller that
discards it compose into SILENCE -- and silence is indistinguishable, from the
user's side, from "nothing needed clarifying".

It was found twice at two different lines, which is what makes it one defect
rather than two: once on an authored "Other" option label, and once on a blank
`because` on the acceptance request the milestone stops on. In the live store,
over 275 projects and 278 agent replies, the `clarify_pending` journal holds
ZERO rows while 20 replies end on a question mark.

BOTH DIRECTIONS ARE PINNED HERE, deliberately. A validator just widened to
stop discarding questions has had its "refuse a genuinely malformed question"
case untested by construction, and the fabrication guard is the one rule whose
weakening would actually cost something -- so the tests that matter most below
are the ones asserting a refusal still happens, and that a DROPPED fabricated
option does not reach the payload.

Domain: NITREBED and FELLMONGER, fresh (gate 2 in ledgers/BUILD_DISCOVER.md).
"""
from __future__ import annotations

import pytest

from app.engines import clarify
from app.engines import understanding


def _opt(label: str, description: str = "") -> clarify.Option:
    return clarify.Option(label=label, description=description)


# ---------------------------------------------------------------------------
# REPAIRED, NOT DISCARDED
# ---------------------------------------------------------------------------
def test_a_blank_blocker_costs_the_blocker_and_not_the_question():
    """FIELD_09's instance, on the milestone's own ask.

    The whole question, its header and both of its options used to go in the
    bin because one optional field was empty.
    """
    q = clarify.Question(
        question="Which crust bed should the mean nitrate_pct be taken over?",
        header="Crust bed",
        options=[_opt("Quarmby", "the four oldest beds"),
                 _opt("Durnholt", "the three richest")],
        because="",
    )
    q.validate()

    assert q.question.endswith("?")
    assert [o.label for o in q.options] == ["Quarmby", "Durnholt"]
    assert q.because == ""
    assert q.repairs, "the omission must still be recorded"
    assert any("could not be determined" in r for r in q.repairs)
    # And it is a payload a client can render and a user can click.
    assert q.as_dict()["options"] == [
        {"label": "Quarmby", "description": "the four oldest beds"},
        {"label": "Durnholt", "description": "the three richest"},
    ]


def test_an_authored_other_costs_that_option_and_not_the_question():
    """FIELD_08's instance. The rule is right; its blast radius was not."""
    q = clarify.Question(
        question="Which scud shed is the comparison about?",
        header="Scud shed",
        options=[_opt("Brackmoor"), _opt("Cadgwith"), _opt("Other")],
        because="the turn names no shed and three are present",
    )
    q.validate()

    assert [o.label for o in q.options] == ["Brackmoor", "Cadgwith"]
    assert any("Other" in r for r in q.repairs)
    # The rule's own fact is still true and still carried.
    assert q.as_dict()["allowsOther"] is True


def test_a_fabricated_option_is_dropped_and_the_honest_ones_survive():
    """The safety rule, and the one place widening could have cost something.

    Three real choices and one naming a column that does not exist used to be
    treated exactly like four invented ones.
    """
    q = clarify.Question(
        question="What should the beds be ranked by?",
        header="Rank by",
        options=[_opt("mean `nitrate_pct`"), _opt("total `lixiviate_mass_kg`"),
                 _opt("median `pelt_mass_kg`")],
        because="the turn says 'better' and three columns could mean it",
    )
    q.validate(known_columns=["nitrebed_id", "crust_bed", "nitrate_pct",
                              "lixiviate_mass_kg", "leach_hours", "raked_on"])

    labels = [o.label for o in q.options]
    assert labels == ["mean `nitrate_pct`", "total `lixiviate_mass_kg`"]
    # MUTATION, the direction that matters: the invented column must not be
    # reachable from the payload a user is shown.
    assert "pelt_mass_kg" not in str(q.as_dict())
    assert any("pelt_mass_kg" in r for r in q.repairs)


def test_the_cosmetic_rules_clip_and_punctuate():
    q = clarify.Question(
        question="Which leach_hours window counts as a full cure",
        header="which leaching window are we talking about",
        options=[_opt("under 36 h"), _opt("36 h or more"), _opt(""),
                 _opt("36 H OR MORE")],
        because="two definitions are in use in the note",
    )
    q.validate()

    assert q.question.endswith("?")
    assert len(q.header) <= clarify.MAX_HEADER_CHARS
    assert [o.label for o in q.options] == ["under 36 h", "36 h or more"]
    assert len(q.repairs) == 4, q.repairs


def test_no_header_gets_the_fallback_chip_rather_than_losing_the_question():
    q = clarify.Question(
        question="Which pelt_mass_kg basis do you want?",
        header="",
        options=[_opt("per pelt"), _opt("per shed")],
        because="the note gives both",
    )
    q.validate()
    assert q.header == clarify.FALLBACK_HEADER
    assert q.as_dict()["header"] == clarify.FALLBACK_HEADER


def test_five_options_keep_four_rather_than_none():
    q = clarify.Question(
        question="Which bed?",
        header="Bed",
        options=[_opt("Quarmby"), _opt("Fenwold"), _opt("Durnholt"),
                 _opt("all three"), _opt("the two richest")],
        because="the ask names none",
    )
    q.validate()
    assert len(q.options) == clarify.MAX_OPTIONS
    assert [o.label for o in q.options][0] == "Quarmby"


# ---------------------------------------------------------------------------
# STILL REFUSED. The other direction, which widening leaves untested by
# construction unless it is written down.
# ---------------------------------------------------------------------------
def test_nothing_asked_is_still_refused():
    q = clarify.Question(question="   ", header="Bed",
                         options=[_opt("Quarmby"), _opt("Fenwold")],
                         because="the ask names none")
    with pytest.raises(clarify.ClarifyError):
        q.validate()


def test_one_surviving_option_is_still_refused():
    """One option is a statement. Repair cannot invent a second choice."""
    q = clarify.Question(question="Which bed?", header="Bed",
                         options=[_opt("Quarmby"), _opt("Other")],
                         because="the ask names none")
    with pytest.raises(clarify.ClarifyError) as excinfo:
        q.validate()
    # The refusal says what it repaired before giving up, so the reason is not
    # "2-4 options" on a question that offered three.
    assert "Other" in str(excinfo.value)


def test_a_question_whose_every_option_is_fabricated_is_still_refused():
    """The fabrication door stays shut. Dropping is not permitting."""
    q = clarify.Question(
        question="What should this be split by?",
        header="Split by",
        options=[_opt("by `region`"), _opt("by `segment`")],
        because="the ask says 'by group' and does not say which",
    )
    with pytest.raises(clarify.ClarifyError) as excinfo:
        q.validate(known_columns=["nitrebed_id", "crust_bed", "nitrate_pct"])
    assert "region" in str(excinfo.value) or "segment" in str(excinfo.value)


def test_more_than_one_question_per_turn_is_still_refused():
    with pytest.raises(clarify.ClarifyError):
        clarify.build([
            {"question": "Which bed?", "header": "Bed", "because": "x",
             "options": [{"label": "Quarmby"}, {"label": "Fenwold"}]},
            {"question": "Which window?", "header": "Window", "because": "y",
             "options": [{"label": "36 h"}, {"label": "48 h"}]},
        ])


# ---------------------------------------------------------------------------
# THE TWO MILESTONE ITEMS, END TO END THROUGH THE CALLER
# ---------------------------------------------------------------------------
def test_the_caller_now_gets_a_clickable_question_where_it_got_nothing():
    """Item 1. The payload `api/projects.py` journals, from the audited shape."""
    raw = {
        "question": "Which crust bed should the comparison be over?",
        "header": "Crust bed",
        "options": [{"label": "Quarmby"}, {"label": "Durnholt"},
                    {"label": "Other"}],
        # `because` absent exactly as the audited live turn had it
    }
    structured, refusal = understanding._structured_clarification(
        raw, known_columns=["nitrebed_id", "crust_bed", "nitrate_pct"])
    assert refusal is None
    assert structured is not None
    assert [o["label"] for o in structured["options"]] == ["Quarmby", "Durnholt"]


def test_a_repaired_question_still_resumes_the_task_it_asked_about():
    """Item 11, which is what a CLICKABLE question buys over a prose one."""
    raw = {
        "question": "Which crust bed should the comparison be over?",
        "header": "Crust bed",
        "options": [{"label": "Quarmby"}, {"label": "Durnholt"},
                    {"label": "Other"}],
    }
    structured, _ = understanding._structured_clarification(raw)
    question = clarify.Question.from_dict(structured)
    record = clarify.pending(question, task="compare the beds and say which is richest",
                             asked_in_message="msg-1")
    resumed = clarify.resume(record, "Durnholt", last_message_id="msg-1")
    assert resumed is not None
    assert "compare the beds" in resumed
    assert "Durnholt" in resumed


def test_a_question_repair_refuses_still_reaches_the_user_as_prose():
    """The floor. `clarifying_question` is a DIFFERENT model field and empty here.

    `understanding.py`'s own docstring promised this degradation and it was
    measured false: the prose field was never populated on a turn that filled
    the structure, so a refused question reached nobody.
    """
    payload = {
        "clarify": {
            "question": "Which crust bed should the comparison be over",
            "options": [{"label": "Quarmby"}, {"label": "Other"}],
        },
        # the prose field the old fallback read, as the live turn had it
        "clarifying_question": "",
    }
    structured, refusal = understanding._structured_clarification(payload["clarify"])
    assert structured is None and refusal
    prose = understanding._prose_form(payload, structured)
    assert prose and "crust bed" in prose
    assert "Quarmby" in prose


def test_a_turn_that_offered_no_question_still_reports_nothing():
    """The common case must stay silent. A model fills every object it is given."""
    payload = {"clarify": {"question": "", "options": []}, "clarifying_question": ""}
    structured, refusal = understanding._structured_clarification(payload["clarify"])
    assert structured is None and refusal is None
    assert understanding._prose_form(payload, structured) is None
