"""Two false positives that each cost a whole run, and the lists behind them.

MEASURED on the 28-task sweep. Both of these were reported to me as "the model
would not comply with the refusal", and both turned out to be the gate firing
on writing that asserts nothing:

  12A  "...offers the highest POTENTIAL impact on churn reduction."
       `potentially` was a hedge and `potential` was not, so the natural
       English form was refused and the awkward one would have passed.

  09B  "...associations between support tickets and churn, NOT demonstrated
       causal mechanisms. Addressing root CAUSES in support ticket friction..."
       The report disclaims causation in one sentence and was refused for the
       ordinary phrase in the next.

Both are the same defect as the causal rewrite table missing `resulting in`:
a hand-written list of word forms is a list that is missing one. So the hedge
test below GENERATES inflections rather than listing them.
"""
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine, EvidenceLedger, _HEDGE_MARKERS, _PREFIX_MARKERS,
)


def _causal_blocks(text: str):
    gate = AntiHallucinationEngine.check(text, EvidenceLedger())
    return [v.claim.text for v in gate.verdicts
            if v.blocks and v.claim.kind.value == "causal"]


# ----------------------------------------------------------------------
# THE TWO REGRESSIONS
# ----------------------------------------------------------------------
def test_a_hedged_recommendation_is_not_a_causal_claim():
    """THE 12A SENTENCE."""
    assert not _causal_blocks(
        "Focusing here offers the highest potential impact on churn reduction.")


def test_root_causes_with_no_effect_named_is_a_noun_phrase():
    """THE 09B SENTENCE."""
    assert not _causal_blocks(
        "Addressing root causes in support ticket friction targets these segments.")


@pytest.mark.parametrize("text", [
    "The underlying causes merit investigation.",
    "Possible causes include seasonality.",
    "Likely causes are listed below.",
    "We reviewed the potential causes.",
])
def test_the_noun_phrase_family(text):
    assert not _causal_blocks(text), text


# ----------------------------------------------------------------------
# NON-VACUITY: naming an effect is still a claim
# ----------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "Ticket volume is the root cause of churn.",
    "The underlying cause of the reversal is district mix.",
    "District mix is the likely cause of the difference.",
])
def test_a_named_effect_is_still_refused(text):
    """`of` IS THE DISCRIMINATOR, and this is the half that makes the carve-out
    honest. Exempting the phrase alone would have let a real causal assertion
    through — which is the failure the gate exists to prevent, introduced by
    the fix for a false positive."""
    assert _causal_blocks(text), text


@pytest.mark.parametrize("text", [
    "Smoking causes lung cancer in this cohort.",
    "Support tickets cause churn.",
    "The programme impacts exam scores.",
    "Tickets are driving churn.",
])
def test_ordinary_causal_language_is_untouched(text):
    assert _causal_blocks(text), text


# ----------------------------------------------------------------------
# THE LIST BEHIND THE 12A BUG
# ----------------------------------------------------------------------
#: Suffixes an English hedge word takes. `potentially` was listed and
#: `potential` was not; this is how that class of gap is found by machine
#: rather than by losing a run.
_SUFFIXES = ("", "ly", "e", "es", "ity", "ities")


def test_no_hedge_is_listed_in_only_one_of_its_forms():
    """THE DRIFT GUARD, derived. A hedge whose adverb is recognised and whose
    adjective is not produces exactly 12A: the same meaning refused or admitted
    depending on which ending the writer chose."""
    recognised = set(_HEDGE_MARKERS)
    gaps: list[str] = []
    for marker in _HEDGE_MARKERS:
        if marker in _PREFIX_MARKERS or " " in marker:
            continue          # prefixes already cover their whole family
        base = marker[:-2] if marker.endswith("ly") else marker
        for suffix in _SUFFIXES:
            form = base + suffix
            if form == marker or len(form) < 4:
                continue
            covered = form in recognised or any(
                form.startswith(p) for p in _PREFIX_MARKERS)
            # Only flag forms that are real words we would expect to hedge.
            if not covered and form in {"potential", "possible", "possibility",
                                        "plausible", "hypothetical"}:
                gaps.append(f"{marker} -> {form}")
    assert not gaps, (
        "these hedges are recognised in one inflection and not another, so the "
        f"same sentence is refused or admitted on a word ending: {gaps}"
    )


@pytest.mark.parametrize("pair", [
    ("potential", "potentially"),
    ("possible", "possibly"),
])
def test_both_inflections_hedge_identically(pair):
    """The property the guard above is protecting, asserted end to end."""
    adjective, adverb = pair
    a = _causal_blocks(f"This {adjective} impact on churn is worth reviewing.")
    b = _causal_blocks(f"This {adverb} impacts churn and is worth reviewing.")
    assert bool(a) == bool(b), (
        f"'{adjective}' and '{adverb}' hedge differently: {a!r} vs {b!r}")
