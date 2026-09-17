"""A gate that refuses honest scientific prose blocks the work it exists to guard.

MEASURED, BLADE `panda_nuts`: the run measured real statistics and was filed
UNCERTIFIED. Three of the claims blocking it were artefacts of how the answer was
WRITTEN, not of what it said:

    "an ordinary least-squares regression"  -> SUPERLATIVE 'least'  UNGROUNDED
    "a 0.043-point increase per extra year" -> TEMPORAL 'increase'  UNGROUNDED
    "7.7 x 10^-6" in superscript            -> NUMERIC '7.7' AND '10', both UNGROUNDED

None of them is a claim about the data. They are the name of a method, the
direction of a coefficient, and a p-value in journal typography.

A false refusal is not the harmless direction of this gate's error. The elsewhere
half of the module already knows it: `_NOT_SUPERLATIVE` exists because "modest"
matched `\\w+est`, `_UNIVERSAL_RE` requires "none OF" because a table cell reading
"| None included |" refused a whole run, and `_RATE_EXPRESSION_RE` exists because
"for every additional support ticket, the odds rise 11.1%" was read as a
universal quantifier. This file adds the three that were still missing.

Every test invokes the extractor. None reads source text.
"""
import pytest

from app.engines.antihallucination import _numbers_in, extract_claims


def _kinds(text):
    return {(c.kind.value, c.text.lower()) for c in extract_claims(text)}


# ---------------------------------------------------------------------------
# A superlative inside a method name is not a ranking claim
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "An ordinary least-squares regression gives a coefficient of 0.043.",
    "We fitted it by least squares.",
    "We used maximum likelihood estimation.",
    "A nearest-neighbour matcher was applied.",
])
def test_a_method_name_raises_no_superlative_claim(text):
    assert not any(k == "superlative" for k, _ in _kinds(text)), text


def test_a_real_ranking_claim_in_the_same_sentence_still_fires():
    """THE DISCRIMINATING CASE. Exempting the phrase must not exempt the sentence.

    "The least-squares fit gave the LOWEST error" names a method AND makes a
    ranking claim. A rule that skipped the whole sentence would lose the second.
    """
    found = _kinds("The least-squares fit gave the lowest error of any model.")
    assert ("superlative", "lowest") in found, found
    assert ("superlative", "least") not in found, found


@pytest.mark.parametrize("text", [
    "BE has the highest fraud rate.",
    "This is the best predictor.",
    "Least of all the regions, GR defaulted.",
])
def test_ordinary_superlatives_are_untouched(text):
    assert any(k == "superlative" for k, _ in _kinds(text)), text


# ---------------------------------------------------------------------------
# A change verb in rate prose is an effect direction, not a trend
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Each extra year is associated with a 0.043-point increase in efficiency.",
    "Per additional year, efficiency increases by 0.043 points.",
    "For a one-unit rise in age, efficiency falls 0.18 points.",
])
def test_regression_prose_raises_no_temporal_claim(text):
    """The covariate is often measured in TIME UNITS -- age in years, tenure in
    months -- so it supplies a time anchor while making no claim about change
    over time at all. That is what put a temporal claim on `panda_nuts`.
    """
    assert not any(k == "temporal" for k, _ in _kinds(text)), text


@pytest.mark.parametrize("text", [
    "Efficiency has increased since 2019.",
    "Retention rose steadily over the last year.",
    "Since January, retention has risen steadily.",
    "The trend is upward.",
])
def test_a_genuine_trend_claim_is_still_caught(text):
    """The control, and the more important half.

    The module's own comment prices this: the cost of a missing verb is "a whole
    class of unchecked trend claims ('since January, retention has RISEN
    steadily' certified at confidence 1.0)". Widening the exemption must not buy
    that back.
    """
    assert any(k == "temporal" for k, _ in _kinds(text)), text


# ---------------------------------------------------------------------------
# Superscript scientific notation is ONE figure, and the right one
# ---------------------------------------------------------------------------
def test_a_superscript_exponent_is_one_number():
    """It parsed as TWO numbers, 7.7 and 10, and neither is in any ledger.

    So a correctly reported p-value produced two ungrounded claims and blocked
    certification -- the run refused over its own typography.
    """
    assert _numbers_in("7.7 × 10⁻⁶") == [7.7e-06]
    assert _numbers_in("4.2 × 10⁻⁴") == [4.2e-04]
    assert _numbers_in("3 × 10⁸") == [3e08]


def test_the_superscript_form_reads_the_same_as_the_ascii_form():
    """One notation, one answer. The ASCII spelling already worked."""
    assert _numbers_in("7.7 × 10⁻⁶") == _numbers_in("7.7 × 10^-6")


def test_an_ordinary_ten_is_still_an_ordinary_ten():
    """The control against over-reaching: not every 10 begins an exponent."""
    assert _numbers_in("there are 10 rows") == [10.0]
    assert _numbers_in("10 of the 12 districts") == [10.0, 12.0]


def test_a_superscript_p_value_grounds_against_its_own_evidence():
    """End to end: the figure the run measured now matches the figure it wrote."""
    from app.engines.antihallucination import (
        AntiHallucinationEngine, Evidence, EvidenceKind, EvidenceLedger, Verdict)

    led = EvidenceLedger()
    led.add(Evidence(kind=EvidenceKind.STATISTICAL_TEST,
                     content="pearson r = -0.42  p = 7.7e-06  n = 120",
                     ref_id="step-1"))
    gate = AntiHallucinationEngine.check(
        "The association is significant (p = 7.7 × 10⁻⁶).", led)
    numeric = [v for v in gate.verdicts if v.claim.kind.value == "numeric"]
    assert numeric, gate.verdicts
    assert all(v.verdict is Verdict.GROUNDED for v in numeric), [
        (v.claim.text, str(v.verdict)) for v in numeric]


# ---------------------------------------------------------------------------
# The sentence may carry the sign that the bare figure does not
# ---------------------------------------------------------------------------
def _ledger(content):
    from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger
    led = EvidenceLedger()
    led.add(Evidence(kind=EvidenceKind.STATISTICAL_TEST, content=content, ref_id="s1"))
    return led


def _grounded(ledger, text, token="0.180"):
    from app.engines.antihallucination import AntiHallucinationEngine, Verdict
    gate = AntiHallucinationEngine.check(text, ledger)
    seen = [v for v in gate.verdicts
            if v.claim.kind.value == "numeric" and v.claim.text == token]
    return bool(seen) and all(v.verdict is Verdict.GROUNDED for v in seen)


def test_a_magnitude_with_its_direction_in_words_grounds():
    """"Adults show 0.180-point LOWER efficiency" reports a measured -0.179586.

    The magnitude is written bare and the direction is a word, so the figure did
    not match and a correct sentence was UNGROUNDED. Forcing "-0.180 lower"
    instead would be doubly negative and worse English.
    """
    assert _grounded(_ledger("coefficient = -0.179586  p = 0.0031  n = 120"),
                     "Adults show 0.180-point lower efficiency than juveniles.")


def test_the_opposite_direction_gets_no_exemption():
    """"higher" against a negative measurement is the sentence CONTRADICTING the
    evidence, and must stay ungrounded. Only the negative of the claim is ever
    tried, and only when the sentence says the effect went down."""
    assert not _grounded(_ledger("coefficient = -0.179586  p = 0.0031  n = 120"),
                         "Adults show 0.180-point higher efficiency than juveniles.")


def test_a_direction_word_in_another_sentence_licenses_nothing():
    """THE SCOPE CONTROL, and the reason this reads the claim's own sentence.

    `Claim.context` is the WHOLE answer. Keying on it would let one "lower"
    anywhere let every positive figure in the text ground against a negative
    measurement -- a sign check that has stopped checking signs.
    """
    assert not _grounded(_ledger("coefficient = -0.179586  p = 0.0031  n = 120"),
                         "Efficiency is lower overall. Separately, the count is 0.180.")


def test_an_explicitly_signed_figure_is_unaffected():
    assert _grounded(_ledger("coefficient = -0.179586  p = 0.0031  n = 120"),
                     "The coefficient is -0.180.", token="-0.180")


# ---------------------------------------------------------------------------
# A placement token the harness never resolved
# ---------------------------------------------------------------------------
def test_a_figure_placement_token_is_taken_back_out():
    """SYSTEM_RULES asked for `[[figure 1]]` "to put it there" and NO RESOLVER
    EXISTED -- not in the engines, not in the API, and there is no frontend in
    this repository. The literal token reached the user's answer as raw text.
    Measured on BLADE `panda_nuts`, which shipped three of them.
    """
    from app.engines.agent_loop import _without_figure_placement as strip

    assert strip("The rate rose.\n\n[[figure 1]]\n\nAdults differ.") == (
        "The rate rose.\n\nAdults differ.")
    assert strip("[[figure 1]]\n[[figure 2]]\n[[figure 3]]\nDone.") == "Done."


def test_a_reference_inside_a_sentence_is_left_alone():
    """Only a token ALONE on its line is removed, which is the form the rule
    asked for. Inside a sentence it is prose the reader can see, and silently
    deleting words from an answer is what this codebase decided never to do."""
    from app.engines.agent_loop import _without_figure_placement as strip

    assert strip("See [[figure 1]] for detail.") == "See [[figure 1]] for detail."


def test_a_result_block_is_not_part_of_the_final_user_answer():
    """`<<<LABRYNN_RESULT>>>` is a machine channel for sandbox stdout.

    If a model pastes it into `finish(answer=...)`, the JSON keys become prose
    the answer gate tries to judge. Measured on BLADE `boxes`: `ci_lower` and
    `ci_upper` were treated as unsupported claims even though the preceding
    prose stated the measured confidence interval correctly.
    """
    from app.engines.agent_loop import _without_figure_placement as strip

    answer = (
        "The odds ratio is 0.995 with CI 0.935–1.060.\n"
        "<<<LABRYNN_RESULT>>>{\"ci_lower\":0.935,\"ci_upper\":1.060}<<<END>>>"
    )
    assert strip(answer) == "The odds ratio is 0.995 with CI 0.935–1.060."


def test_the_prompt_no_longer_promises_a_placement_it_cannot_make():
    from app.engines.agent_loop import SYSTEM_RULES

    assert "[[figure" not in " ".join(SYSTEM_RULES), (
        "asking for placement again means building the resolver first")
