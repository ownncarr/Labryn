"""The answer's room comes from the registry, not a flat constant.

MEASURED, alpha task 01A on the clean sweep:

    Agent loop halted: response truncated at the output token limit;
    result would be incomplete: response contained no parseable JSON

An ordinary action is ~450 output tokens, so 8,192 is enormous for one. A
FINISH turn is different: it carries the entire report in its `answer` field,
and reasoning tokens are spent from the same budget before a single character
of the answer is written. On the one turn that matters most, 8,192 is tight.

THE SAME DEFECT AS THE WINDOW, in the other direction. `detect_window` ignored
the capability registry and returned 32,000 on every provider; this ignored it
and sent 8,192 to a model that allows 65,536. A registry nothing reads is a
registry that is wrong for free.
"""
import pytest

from app.engines.llm_factory import MAX_OUTPUT_TOKENS, _output_cap


def test_a_known_model_gets_the_room_it_actually_allows():
    assert _output_cap("google", "gemini-3.6-flash") == 65536
    assert _output_cap("anthropic", "claude-opus-5") == 64000
    assert _output_cap("openai", "gpt-4o") == 16384


def test_an_unknown_model_falls_back_rather_than_guessing():
    """Asking for more than a provider allows is a 400 on every call, so the
    unknown case takes the conservative number."""
    assert _output_cap("google", "some-model-nobody-has-heard-of") == MAX_OUTPUT_TOKENS
    assert _output_cap("none", "") == MAX_OUTPUT_TOKENS


def test_the_cap_never_goes_below_the_floor():
    """A registry row with a smaller number must not shrink the answer below
    what an ordinary finish turn needs."""
    assert _output_cap("openai", "gpt-4o") >= MAX_OUTPUT_TOKENS


def test_the_cap_is_read_from_the_registry_not_typed_beside_it():
    """NON-VACUITY: change the registry and the cap must follow, or this is
    two numbers that will disagree."""
    from app.engines.llm import capabilities as caps

    row = caps._REGISTRY[("google", "gemini-3.6-flash")]
    before = _output_cap("google", "gemini-3.6-flash")
    row["max_output_tokens"] = 12345
    try:
        assert _output_cap("google", "gemini-3.6-flash") == 12345
    finally:
        row["max_output_tokens"] = 65536
    assert _output_cap("google", "gemini-3.6-flash") == before


def test_every_provider_branch_uses_the_helper():
    """A branch that kept the flat constant would truncate on that provider
    only — the quietest possible version of this bug."""
    import inspect

    from app.engines import llm_factory
    from tests.conftest import code_text

    src = code_text(inspect.getsource(llm_factory.get_llm))
    assert "MAX_OUTPUT_TOKENS" not in src, (
        "a provider branch still sends the flat constant instead of _output_cap"
    )
    assert src.count("_output_cap(") >= 3, "not every provider branch was updated"
