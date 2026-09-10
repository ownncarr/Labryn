"""Conversation must not be generated from a form, and must not repeat itself.

Replies used to be a string field inside the understanding engine's JSON schema
at temperature 0.2. A schema field at classification temperature is a formula
generator: "Yo what up" and "Good morning" both returned "Hey! Ready when you
are. What are you working on today?", because the field does not care what was
said.

The first fix banned six English sentences in the prompt. That is the same bug
one level up: a banned list can only forbid the phrasings someone thought of,
and it says nothing about the sameness it exists to prevent. Sameness is
measurable — a repeat is a span this conversation has already seen — so it is
now measured.

These tests assert on how the call is made, never on model output: asserting on
the text would be testing the model, not the harness.
"""
import inspect

from app.engines import converse
from app.engines.understanding import PROSE_KINDS, UNDERSTANDING_SCHEMA


def test_conversation_is_not_generated_from_a_schema():
    """No schema is passed: a form field is what produced the stock phrasing."""
    src = inspect.getsource(converse.reply)
    assert "schema=" not in src, (
        "a structured field makes the reply a form to fill in, which is the bug"
    )


def test_the_classifier_no_longer_writes_prose_at_all():
    """`advise` and `inspect` used to come out of this field, cold and unstyled."""
    assert "reply" not in UNDERSTANDING_SCHEMA["properties"], (
        "a prose field in the classification schema is how the essay-vs-fragment "
        "split came back: the style measurement never reaches a schema field"
    )


def test_every_prose_kind_goes_through_the_warm_call():
    """One composer for all of them, or the tone splits by branch again."""
    assert {"converse", "advise", "inspect", "clarify"} <= PROSE_KINDS


def test_temperature_is_warm_enough_to_vary():
    assert converse.TEMPERATURE >= 0.7, (
        "classification temperature produces the same sentence every time"
    )


def test_sameness_is_measured_not_enumerated():
    """No list of forbidden English anywhere in the prompt."""
    prompt = " ".join(converse.SYSTEM).lower()
    for phrase in (
        "ready when you are",
        "what are you working on today",
        "how can i help you today",
        "feel free to",
        "let me know if",
    ):
        assert phrase not in prompt, (
            f"{phrase!r} is enumerated in the prompt; a banned list has to be "
            "extended by hand forever and misses every phrasing not on it"
        )


def test_a_repeated_span_is_detected_against_this_conversation():
    """The structural replacement for the banned list, on its own terms."""
    prior = ["sure — do you want me to pull the tenure column out first?"]
    repeat = converse.repeated_span(
        "yeah. do you want me to pull the tenure column out first, or later?", prior
    )
    assert repeat and "do you want me to pull" in repeat


def test_a_novel_reply_is_not_flagged():
    prior = ["sure — do you want me to pull the tenure column out first?"]
    assert converse.repeated_span("no, start with the billing rows", prior) is None


def test_novelty_needs_no_vocabulary():
    """It knows nothing about English — only what this conversation contains."""
    assert converse.repeated_span("un deux trois quatre cinq six sept", []) is None
    assert converse.repeated_span(
        "un deux trois quatre cinq six sept", ["un deux trois quatre cinq six"]
    ) is not None


def test_the_prompt_supplies_no_example_reply_to_copy():
    """An illustration IS a template. The last canned line got there that way."""
    prompt = " ".join(converse.SYSTEM).lower()
    assert "for example, reply" not in prompt
    assert "'yo what up'" not in prompt


def test_no_model_means_no_reply_not_a_canned_one():
    """A hand-written greeting in Python would reintroduce the sameness."""
    src = inspect.getsource(converse.reply)
    assert "return None" in src


def test_the_token_budget_is_derived_from_the_model_not_picked():
    src = inspect.getsource(converse._budget)
    assert "ContextBudget" in src, "8,000 is wrong for every model whose window is not 8,000"


def test_the_two_engines_that_share_a_window_derive_the_same_ceiling():
    """One window, one derivation. Two formulas over it is the D1 bug.

    `context.build` spent `(window - reserve) * utilization` on the transcript
    while `understand()` capped the whole call at `window * utilization` and
    then carried 1,952 tokens of system prompt and JSON schema that neither
    number knew about. Headroom was 1,700, so a full transcript refused the
    understanding call arithmetically, on every turn, for the life of the
    workspace — and every gate reading it defaulted open.
    """
    from app.engines import context, understanding
    from app.engines.context_engine import ContextBudget

    ceiling = ContextBudget.detect().input_ceiling
    assert "input_ceiling" in inspect.getsource(converse._budget)
    assert "input_ceiling" in inspect.getsource(understanding.understand)

    # The assembled context plus the biggest fixed prompt that must carry it
    # has to fit the ceiling both engines enforce, with room to spare for the
    # blocks a caller appends afterwards (style, screening, the user's turn).
    assembled = context.default_budget_tokens()
    overhead = max(understanding.prompt_overhead_tokens(), converse.prompt_overhead_tokens())
    assert overhead > 0
    assert assembled + overhead <= ceiling, "the two budgets can still collide"
    assert ceiling - (assembled + overhead) > overhead, "no room for what callers append"
