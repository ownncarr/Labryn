"""Asking the user with options, instead of guessing or inventing.

This replaces the Socratic framing modal, which fired on every run and — when
generation failed — fabricated four questions with invented thresholds
(">15% divergence (p < 0.001)", "ROC-AUC > 0.85") rendered identically to real
ones. So the tests here are mostly about what the mechanism REFUSES.

AND ABOUT WHAT IT NOW REPAIRS, which is the larger half. Every rule here was
once a `raise`, and the one caller has one handler that discarded the whole
question -- so a style objection to one field cost the question, its header,
its blocker and all of its other options. Measured in the live store: 0
clickable questions ever recorded against 20 agent replies ending on a
question mark. The rules are unchanged; what changed is that a repairable one
costs the FIELD. The two that still refuse are the two where no question
survives -- nothing asked, or fewer than two usable options -- and they are
tested here as refusals, deliberately, because a validator just widened has
its refusal case untested by construction.
"""

import pytest

from app.engines.clarify import (
    MAX_OPTIONS,
    ClarifyError,
    Option,
    Question,
    build,
    describe,
    format_answer,
)


def _q(**kw) -> dict:
    base = {
        "question": "Which column is the outcome you want explained?",
        "header": "Target",
        "because": "the profile found two plausible target columns and no run has picked one",
        "options": [
            {"label": "churned", "description": "binary, 18% positive"},
            {"label": "revenue", "description": "continuous, skewed"},
        ],
    }
    base.update(kw)
    return base


# ---------------------------------------------------------------------------
# The happy path
# ---------------------------------------------------------------------------
def test_a_well_formed_single_choice_question_is_accepted():
    questions = build([_q()])
    assert len(questions) == 1
    q = questions[0]
    assert q.multi_select is False
    assert q.id.startswith("q-")
    assert len(q.options) == 2


def test_a_multi_select_question_is_accepted():
    """The founder asked for both: single choice OR multi-option checkbox."""
    questions = build([_q(multiSelect=True, question="Which of these should be controlled for?",
                          header="Controls")])
    assert questions[0].multi_select is True


def test_the_payload_carries_what_a_ui_needs_to_render_it():
    payload = build([_q(multiSelect=True)])[0].as_dict()
    assert set(payload) >= {"id", "question", "header", "because", "multiSelect", "options"}
    assert payload["options"][0]["label"] == "churned"
    assert payload["options"][0]["description"] == "binary, 18% positive"


def test_it_round_trips():
    original = build([_q(multiSelect=True)])[0]
    back = Question.from_dict(original.as_dict())
    assert back.id == original.id
    assert back.multi_select is True
    assert [o.label for o in back.options] == [o.label for o in original.options]


# ---------------------------------------------------------------------------
# What it repairs, and what it still refuses — the reason this exists
# ---------------------------------------------------------------------------
def test_a_question_with_no_stated_blocker_is_asked_and_the_omission_recorded():
    """The guard against asking as a conversational tic, re-aimed.

    It used to discard the question. The options are the DIRECT test of
    "would answering change anything" -- two to four, distinct, column-checked
    -- and `because` is a proxy for it, so the proxy failing now costs the
    proxy. The omission is still recorded.
    """
    q = build([_q(because="")])[0]
    assert q.because == ""
    assert [o.label for o in q.options] == ["churned", "revenue"]
    assert any("could not be determined" in r for r in q.repairs)


def test_one_option_is_not_a_question():
    with pytest.raises(ClarifyError) as e:
        build([_q(options=[{"label": "churned"}])])
    assert "One option is a statement" in str(e.value)


def test_five_options_keep_four_rather_than_none():
    opts = [{"label": f"col_{i}"} for i in range(MAX_OPTIONS + 1)]
    q = build([_q(options=opts)])[0]
    assert len(q.options) == MAX_OPTIONS
    assert any("form" in r for r in q.repairs)


def test_two_identical_labels_are_not_a_choice():
    """Deduped -- and here that leaves one option, so it is STILL refused.

    Both halves in one test on purpose: the dedupe happens, and the refusal
    that follows names it, so the reason is not a bare "2-4 options" on a
    question that offered two.
    """
    with pytest.raises(ClarifyError) as e:
        build([_q(options=[{"label": "churned"}, {"label": "Churned"}])])
    assert "same label" in str(e.value)
    assert "One option is a statement" in str(e.value)


def test_a_duplicate_beside_two_real_choices_costs_only_the_duplicate():
    q = build([_q(options=[{"label": "churned"}, {"label": "Churned"},
                           {"label": "revenue"}])])[0]
    assert [o.label for o in q.options] == ["churned", "revenue"]
    assert any("same label" in r for r in q.repairs)


def test_more_than_one_question_per_turn_is_refused():
    """Asking is cheap for the agent and expensive for the user."""
    with pytest.raises(ClarifyError) as e:
        build([_q(), _q(header="Second")])
    assert "one question per turn" in str(e.value)
    assert "answered BY it" in str(e.value), "say why the rest can wait"


def test_a_statement_dressed_as_a_question_is_punctuated_not_discarded():
    q = build([_q(question="Tell me the target column")])[0]
    assert q.question == "Tell me the target column?"
    assert any("phrased" in r for r in q.repairs)


def test_a_header_too_long_for_a_chip_is_clipped_not_discarded():
    q = build([_q(header="Which target column should we use")])[0]
    assert len(q.header) <= 16
    assert q.header.startswith("Which target")
    assert any("clipped" in r for r in q.repairs)


def test_an_empty_option_label_is_refused():
    with pytest.raises(ClarifyError) as e:
        build([_q(options=[{"label": "churned"}, {"label": "   "}])])
    assert "what the user clicks" in str(e.value)


@pytest.mark.parametrize("bad", [None, [], "questions", {}, [42]])
def test_a_malformed_payload_is_refused(bad):
    with pytest.raises(ClarifyError):
        build(bad)


# ---------------------------------------------------------------------------
# The fabrication guard
# ---------------------------------------------------------------------------
def test_an_option_naming_a_column_that_does_not_exist_is_refused():
    """The defect the old modal shipped, in its new home.

    Offering "split by 'region'" for a dataset with no region column is exactly
    the plausible-sounding invention that made the framing modal untrustworthy.
    """
    with pytest.raises(ClarifyError) as e:
        build(
            [_q(options=[{"label": "split by 'region'"}, {"label": "split by 'plan_tier'"}])],
            known_columns=["churned", "plan_tier", "tenure_months"],
        )
    msg = str(e.value)
    assert "region" in msg
    assert "plan_tier" in msg, "list what IS available so the agent can correct itself"


def test_real_columns_pass_the_guard():
    questions = build(
        [_q(options=[{"label": "split by 'plan_tier'"}, {"label": "split by 'tenure_months'"}])],
        known_columns=["churned", "plan_tier", "tenure_months"],
    )
    assert len(questions[0].options) == 2


def test_the_guard_does_not_fire_on_ordinary_prose():
    """A false positive here would refuse an honest question."""
    build(
        [_q(options=[{"label": "An explanation I can defend"},
                     {"label": "A number I can act on"}])],
        known_columns=["churned"],
    )


def test_no_column_list_means_no_column_guard():
    """Before a profile exists there is nothing to check against."""
    build([_q(options=[{"label": "split by 'region'"}, {"label": "overall"}])])


# ---------------------------------------------------------------------------
# The record and the answer
# ---------------------------------------------------------------------------
def test_the_transcript_records_the_question_and_that_nothing_was_assumed():
    text = describe(build([_q()]))
    assert "waiting for an answer, nothing was assumed" in text
    assert "churned" in text and "revenue" in text
    assert "could not determine" in text
    assert "pick one" in text


def test_a_multi_select_says_so_in_the_record():
    assert "pick any that apply" in describe(build([_q(multiSelect=True)]))


def test_a_single_answer_becomes_a_plain_sentence():
    q = build([_q()])[0]
    assert format_answer(q, ["churned"]) == (
        "Which column is the outcome you want explained? The user chose: churned."
    )


def test_a_multi_answer_lists_every_choice():
    q = build([_q(multiSelect=True)])[0]
    out = format_answer(q, ["churned", "revenue"])
    assert "churned, revenue" in out


def test_an_answer_is_matched_case_insensitively_to_its_option():
    q = build([_q()])[0]
    assert "churned" in format_answer(q, ["CHURNED"])


def test_skipping_is_recorded_as_skipping_not_as_a_choice():
    q = build([_q()])[0]
    assert "skipped" in format_answer(q, [])
    assert "skipped" in format_answer(q, ["  "])


def test_an_answer_outside_the_options_is_kept_verbatim():
    """The user may type their own; it must not be silently dropped."""
    q = build([_q()])[0]
    assert "something else entirely" in format_answer(q, ["something else entirely"])


# ---------------------------------------------------------------------------
# The free-text escape hatch, always offered
# ---------------------------------------------------------------------------
def test_every_question_tells_the_client_to_offer_free_text():
    """Sent explicitly, not left as a convention a client could not know."""
    assert build([_q()])[0].as_dict()["allowsOther"] is True
    assert build([_q(multiSelect=True)])[0].as_dict()["allowsOther"] is True


@pytest.mark.parametrize("label", [
    "Other", "other", "Something else", "None of these", "Custom", "Other…",
    "not listed", "Write my own",
])
def test_an_agent_authored_other_option_is_dropped(label):
    """It would spend one of 2-4 slots restating what the UI already provides.

    With two real options beside it the question survives; with one it does
    not, and `test_an_authored_other_beside_one_choice_is_still_refused`
    pins that direction.
    """
    q = build([_q(options=[{"label": "churned"}, {"label": "revenue"},
                           {"label": label}])])[0]
    assert [o.label for o in q.options] == ["churned", "revenue"]
    assert any("always offered" in r for r in q.repairs)
    assert q.as_dict()["allowsOther"] is True, "the rule's own fact is still true"


def test_an_authored_other_beside_one_choice_is_still_refused():
    with pytest.raises(ClarifyError) as e:
        build([_q(options=[{"label": "churned"}, {"label": "Other"}])])
    assert "always offered" in str(e.value)
    assert "One option is a statement" in str(e.value)


def test_the_prompt_tells_the_user_they_can_type_their_own():
    assert "type your own" in describe(build([_q()]))
    assert "type your own" in describe(build([_q(multiSelect=True)]))


def test_a_typed_answer_is_never_coerced_to_the_nearest_option():
    """The point of offering free text is that the enumeration was incomplete."""
    q = build([_q()])[0]
    out = format_answer(q, ["neither — use monthly_spend instead"])
    assert "monthly_spend" in out
    assert "churned" not in out.replace(q.question, "")
