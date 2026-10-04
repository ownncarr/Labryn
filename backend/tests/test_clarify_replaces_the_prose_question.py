"""The clarify path: a question the user answers by CHOOSING.

What this replaced. `understanding` had a single free-text
`clarifying_question`, `api/projects.py` injected it into the composer prompt as
"THE THING YOU ARE MISSING", and the frontend declared `clarifyingQuestion` and
NEVER RENDERED IT. So the whole mechanism was a prompt hint that produced a
prose question in the chat — no options, no buttons, nothing to click. The
richer `engines/clarify` module existed and nothing imported it.

The rules the question must satisfy live in `clarify` and are tested there.
What is tested HERE is the wiring: that a model-proposed choice is validated
against those rules AND against the real column names, that a refusal degrades
to the prose question rather than losing it, and that the prose form is derived
from the structured one so the two cannot disagree.

AND THE DEGRADATION IS NOW TESTED AGAINST THE FIELD THAT IS ACTUALLY EMPTY.
`test_a_refusal_keeps_the_prose_question` passed for a year while the behaviour
it names was false in production: it supplied `clarifying_question`, and a
model that filled the structured `clarify` has no reason to fill the prose one
too. On the audited live turn it did not, so the question reached nobody. The
replacement below supplies an EMPTY prose field, which is the live shape.
"""

import pytest

from app.engines.understanding import (
    _columns_from,
    _prose_form,
    _structured_clarification,
)

GOOD = {
    "question": "Which column is the outcome you want explained?",
    "header": "Target",
    "because": "the profile found two plausible target columns and no run has picked one",
    "options": [
        {"label": "churned", "description": "binary, 18% positive"},
        {"label": "revenue", "description": "continuous, skewed"},
    ],
}


# ---------------------------------------------------------------------------
# The upgrade
# ---------------------------------------------------------------------------
def test_a_well_formed_choice_is_accepted_and_carries_what_a_ui_needs():
    payload, refusal = _structured_clarification(GOOD)
    assert refusal is None
    assert payload["header"] == "Target"
    assert [o["label"] for o in payload["options"]] == ["churned", "revenue"]
    assert payload["multiSelect"] is False
    assert payload["allowsOther"] is True, (
        "a fixed option list is a claim the options are exhaustive; it never is"
    )
    assert payload["because"]


def test_a_multi_select_choice_survives_the_wiring():
    payload, _ = _structured_clarification(dict(GOOD, multiSelect=True))
    assert payload["multiSelect"] is True


def test_nothing_offered_is_not_a_refusal():
    """Most turns are not blocked, and that must not read as a failure."""
    for empty in (None, {}, "", []):
        payload, refusal = _structured_clarification(empty)
        assert payload is None and refusal is None


# ---------------------------------------------------------------------------
# The prose form is DERIVED, so the two cannot disagree
# ---------------------------------------------------------------------------
def test_the_prose_question_is_derived_from_the_structured_one():
    """Buttons saying one thing while the sentence says another is the
    two-enumerations defect in its most user-visible form."""
    payload, _ = _structured_clarification(GOOD)
    prose = _prose_form({"clarifying_question": "something else entirely"}, payload)
    assert prose.startswith(GOOD["question"])
    assert "churned" in prose and "revenue" in prose
    assert "something else entirely" not in prose, (
        "the model's own prose overrode the derived form, so the chat text and "
        "the buttons can now disagree"
    )


def test_the_prose_question_survives_when_no_choice_was_offered():
    assert _prose_form({"clarifying_question": "Which target?"}, None) == "Which target?"
    assert _prose_form({}, None) is None


# ---------------------------------------------------------------------------
# Refusals degrade rather than losing the turn's question
# ---------------------------------------------------------------------------
def test_an_option_naming_a_missing_column_is_refused_with_the_real_columns():
    payload, refusal = _structured_clarification(
        dict(GOOD, options=[{"label": "split by 'region'"},
                            {"label": "split by 'plan_tier'"}]),
        known_columns=["churned", "plan_tier", "tenure_months"],
    )
    assert payload is None
    assert "region" in refusal
    assert "plan_tier" in refusal, "list what IS there so the model can correct itself"


def test_a_refusal_keeps_the_prose_question_with_the_prose_field_empty():
    """The live shape, and the one the old version of this test did not use.

    A refusal must leave a question the user can read even when
    `clarifying_question` is empty -- which is the case on every turn where the
    model filled the structure instead.
    """
    raw = dict(GOOD, options=[{"label": "churned"}, {"label": "Other"}])
    payload, refusal = _structured_clarification(raw)
    assert payload is None and refusal
    prose = _prose_form({"clarify": raw, "clarifying_question": ""}, payload)
    assert prose and prose.startswith(GOOD["question"])
    assert "churned" in prose


def test_a_question_with_no_stated_blocker_is_asked_with_the_omission_recorded():
    payload, refusal = _structured_clarification(dict(GOOD, because=""))
    assert refusal is None
    assert payload["because"] == ""
    assert [o["label"] for o in payload["options"]] == ["churned", "revenue"]


def test_an_agent_written_other_is_dropped_and_the_question_survives():
    payload, refusal = _structured_clarification(
        dict(GOOD, options=GOOD["options"] + [{"label": "Other"}])
    )
    assert refusal is None
    assert [o["label"] for o in payload["options"]] == ["churned", "revenue"]
    assert payload["allowsOther"] is True


def test_one_option_is_refused():
    _, refusal = _structured_clarification(dict(GOOD, options=[{"label": "churned"}]))
    assert refusal


# ---------------------------------------------------------------------------
# The column list the guard runs against
# ---------------------------------------------------------------------------
def test_columns_are_read_out_of_the_profile_summary():
    summary = "Columns:\n  - churned: binary\n  - plan_tier: text\n  * tenure_months (numeric)\n"
    assert _columns_from(summary) == ["churned", "plan_tier", "tenure_months"]


def test_an_unparseable_summary_yields_None_not_an_empty_list():
    """None means "nothing to check against"; [] means "this data has no
    columns" and would refuse every option that names anything."""
    assert _columns_from("a paragraph with no column list") is None
    assert _columns_from(None) is None
    assert _columns_from("") is None


# ---------------------------------------------------------------------------
# The contract with the rest of the system
# ---------------------------------------------------------------------------
def test_understanding_serialises_the_choice_for_a_client():
    from app.engines.understanding import Understanding

    payload, _ = _structured_clarification(GOOD)
    u = Understanding(
        restatement="r", user_goal="g", reasoning="why",
        clarify_question=payload, clarifying_question=_prose_form({}, payload),
    )
    wire = u.to_dict()
    assert wire["clarifyQuestion"]["header"] == "Target"
    assert wire["clarifyingQuestion"].startswith(GOOD["question"])
    assert "clarifyRefused" in wire


def test_the_chat_route_returns_the_choice():
    """Otherwise the buttons have nothing to render from."""
    import inspect

    from app.api import projects

    src = inspect.getsource(projects.chat)
    assert '"clarify": u.clarify_question' in src
    assert '"clarifyRefused": u.clarify_refused' in src


def test_the_schema_asks_the_model_for_options_and_forbids_an_other():
    from app.engines.understanding import UNDERSTANDING_SCHEMA as SCHEMA

    spec = SCHEMA["properties"]["clarify"]
    assert set(spec["properties"]) == {
        "question", "header", "because", "multiSelect", "options",
    }
    described = spec["description"]
    assert "2-4" in described
    assert "'Other'" in described and "always offered" in described
    assert "could not determine" in described


def test_the_prose_field_still_exists_so_no_turn_loses_its_question():
    from app.engines.understanding import UNDERSTANDING_SCHEMA as SCHEMA

    assert "clarifying_question" in SCHEMA["properties"]


# ---------------------------------------------------------------------------
# Not offered is not refused
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("blank", [
    {"question": "", "header": "", "because": "", "options": []},
    {"question": "   ", "options": [{"label": ""}, {"label": "  "}]},
    {"header": "Target"},
    {"options": [{}]},
    {"multiSelect": False},
])
def test_an_object_the_model_filled_with_blanks_is_not_a_refusal(blank):
    """A model given an object in its schema fills the object.

    Measured on the first live turn: `clarify` arrived with an empty question
    and no options, and was reported as REFUSED — which would have put a
    refusal notice on almost every turn and made the field noise. "Not
    offered" and "offered and rejected" are different facts and the first is
    the common one.
    """
    payload, refusal = _structured_clarification(blank)
    assert payload is None
    assert refusal is None, f"a blank object was reported as refused: {refusal}"


def test_a_genuine_attempt_THAT_CANNOT_BE_REPAIRED_is_a_refusal():
    """The distinction has to cut both ways or it is just suppression.

    The case moved: a missing blocker is now repaired, so the thing that must
    still refuse is a question with no usable choice left in it. If this ever
    starts passing, the widening has gone one rule too far.
    """
    _, refusal = _structured_clarification(
        {"question": "Which target?", "header": "Target", "because": "it is unclear",
         "options": [{"label": "churned"}, {"label": "None of the above"}]}
    )
    assert refusal, "a question with one usable option must be refused"


def test_an_attempt_is_a_question_OR_a_labelled_option():
    """Either alone counts: a model that gives options and forgets the question
    is trying, and should be told what it got wrong."""
    _, refusal_q = _structured_clarification({"question": "Which target?"})
    assert refusal_q
    _, refusal_o = _structured_clarification({"options": [{"label": "churned"}]})
    assert refusal_o
