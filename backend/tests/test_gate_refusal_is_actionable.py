"""A gate refusal must be a one-word edit, not a rewrite.

MEASURED, alpha task 05A. A 6,500-character surveillance report was filed as
UNCERTIFIED — the whole run reported to the user as FAILED — on the strength of
one claim out of 176:

    153 grounded · 22 unverifiable · 1 ungrounded
    blocking: the word "affected"

Every figure in it was right. It named the worst regions with
population-standardised rates and carried a small-sample caveat. It died because
the model used one causal verb, and the refusal named the WORD without its
LOCATION — so in its own long answer the model had to guess which use of a
common word was meant. It guessed wrong three times and the run ended.

The span was on the claim the whole time.
"""
import pytest

from app.engines.agent_loop import AgentLoop

ANSWER = (
    "Rates rose in R00 this week. "
    "Analysis shows the age structure affected hospitalisation rates across regions. "
    "Reporting lag varied from 0 to 2 weeks."
)


def _claim(text: str, answer: str = ANSWER):
    start = answer.index(text)
    return type("C", (), {"text": text, "span": (start, start + len(text))})()


# ----------------------------------------------------------------------
def test_the_offending_words_are_marked_in_their_own_sentence():
    quoted = AgentLoop._quote_span(ANSWER, _claim("affected"))
    assert ">>>affected<<<" in quoted
    # In its sentence, so the model can see WHICH use is meant.
    assert "age structure" in quoted
    # And not the whole answer.
    assert "Rates rose in R00" not in quoted


def test_the_quote_stops_at_sentence_bounds():
    quoted = AgentLoop._quote_span(ANSWER, _claim("affected"))
    assert "Reporting lag" not in quoted, "the quote ran past its own sentence"


def test_a_long_answer_is_not_quoted_whole():
    long_answer = ("Filler sentence. " * 400) + "The programme caused the rise."
    quoted = AgentLoop._quote_span(long_answer, _claim("caused", long_answer))
    assert ">>>caused<<<" in quoted
    assert len(quoted) < 400, "a refusal that quotes the whole answer is no better than none"


@pytest.mark.parametrize("claim", [
    type("C", (), {"text": "x", "span": None})(),
    type("C", (), {"text": "x", "span": (999, 1200)})(),   # out of range
    type("C", (), {"text": "x", "span": (5, 3)})(),        # inverted
    type("C", (), {"text": "x"})(),                        # no span at all
])
def test_a_claim_with_no_usable_span_degrades_to_the_text(claim):
    """Never raise inside a refusal: the refusal is the model's only route back
    from a blocked finish, and an exception there loses the run outright."""
    assert AgentLoop._quote_span(ANSWER, claim) == "'x'"


def test_an_empty_answer_degrades_to_the_text():
    assert AgentLoop._quote_span("", _claim("affected")) == "'affected'"


# ----------------------------------------------------------------------
def test_the_refusal_carries_the_location_and_the_way_out():
    loop = AgentLoop("proj-refusal")
    verdict = type("V", (), {
        "claim": _claim("affected"),
        "verdict": type("E", (), {"value": "ungrounded"})(),
        "reason": "causal language is not supported by correlational evidence",
    })()
    text = loop._gate_refusal([verdict], ANSWER)

    assert ">>>affected<<<" in text, "the refusal does not say WHERE"
    assert "causal language" in text
    # All three ways out stay available -- one of them always is.
    assert "MEASURE it" in text and "DELETE the claim" in text and "SAY SO" in text
    assert "Revisions left" in text


def test_the_refusal_still_works_with_no_answer_text():
    """`_gate_refusal` is called from one place that has the answer, but a
    default that raises would be a landmine for the next caller."""
    loop = AgentLoop("proj-refusal")
    verdict = type("V", (), {
        "claim": _claim("affected"),
        "verdict": type("E", (), {"value": "ungrounded"})(),
        "reason": "causal language",
    })()
    assert "affected" in loop._gate_refusal([verdict])


def test_the_guard_is_not_vacuous():
    """NON-VACUITY. If `_quote_span` returned the bare text always, every
    degradation test above would pass against a refusal that says nothing new."""
    assert AgentLoop._quote_span(ANSWER, _claim("affected")) != "'affected'"
