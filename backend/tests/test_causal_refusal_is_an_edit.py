"""A causal refusal must name the EDIT, not the principle.

MEASURED. Causal wording is the single largest blocking verdict in this suite —
9 of 21 blocks across one sweep — and it kills whole runs. Task 11B produced a
sound report (Simpson's paradox named, crude −5.804, adjusted +4.728) and was
filed UNCERTIFIED over the word "driving", three revisions in a row.

The refusal said "state the association instead", which names the goal. The
model then had to rewrite a long answer to avoid an abstraction, which is a
different and much harder task than replacing one word — and every rewrite is a
fresh chance to reach for another causal verb.
"""
import re

import pytest

from app.engines.antihallucination import (
    _CAUSAL_RE,
    _CAUSAL_REWRITES,
    _causal_rewrite,
)

#: Every construction the DETECTOR can match, spelled the way a model writes it.
DETECTED = [
    "causes", "caused", "causing", "drivers of", "drives", "driven", "driving",
    "leads to", "leading to", "results in", "resulted in", "because", "due to",
    "responsible for", "the reason for", "explains", "explaining", "impacts",
    "impacted", "effect of", "triggers", "produces", "influences", "influencing",
    "affects", "affected", "attributable to", "stems from", "arises from",
    "determines", "accounts for", "accounted for", "contributes to",
    "underlies", "underlying",
]


def test_the_probe_list_is_actually_detected():
    """NON-VACUITY, and it comes first: if these were not causal to begin with,
    every assertion below would be about nothing."""
    undetected = [w for w in DETECTED if not _CAUSAL_RE.search(w)]
    assert not undetected, f"not matched by the detector at all: {undetected}"


def test_every_detected_construction_gets_a_concrete_edit():
    """THE DRIFT GUARD. A word the detector blocks but the rewriter has no entry
    for falls back to the general principle — which is the state this replaced."""
    generic = [w for w in DETECTED
               if _causal_rewrite(w).startswith("State the association")]
    assert not generic, f"blocked with no concrete substitution offered: {generic}"


#: Inflections the detector's own pattern admits. `result(?:s|ed|ing)?\s+in`
#: matches four forms; a hand-written probe list is free to remember two.
_INFLECTIONS = ("", "s", "es", "ed", "d", "ing")


def _derived_probes() -> list[str]:
    """Probe strings generated from the REWRITE STEMS, inflected every way the
    detector accepts.

    MEASURED, alpha 04B: `resulting in` blocked a finished run with only the
    generic refusal, and SIX more constructions had the same gap — `lead to`,
    `contributed to`, `contributing to`, `arise from`, `arising from`,
    `stemming from`. The hand-written `DETECTED` list above missed all seven,
    so the guard that exists to catch exactly this drift was itself the thing
    that had drifted.

    Deriving them means a stem added to the table is probed the day it is
    added, in every form the detector will match, without anyone remembering
    this file exists.
    """
    out: set[str] = set()
    for stem, _replacement in _CAUSAL_REWRITES:
        head, _, tail = stem.partition(" ")
        for suffix in _INFLECTIONS:
            candidate = f"{head}{suffix} {tail}".strip() if tail else f"{head}{suffix}"
            if _CAUSAL_RE.search(candidate):
                out.add(candidate)
    return sorted(out)


def test_every_inflection_the_detector_accepts_gets_a_concrete_edit():
    """The generated version of the guard above. This is the one that would
    have caught 04B before it cost a run."""
    probes = _derived_probes()
    assert len(probes) > len(DETECTED), (
        "the generator produced fewer probes than the hand-written list, so it "
        "is not exercising the inflections it exists to cover"
    )
    generic = [w for w in probes
               if _causal_rewrite(w).startswith("State the association")]
    assert not generic, (
        f"{len(generic)} construction(s) the detector BLOCKS have no concrete "
        f"edit, so the refusal names the goal and leaves the model to invent "
        f"the substitution: {generic}"
    )


@pytest.mark.parametrize("word,expected", [
    ("driving", "is associated with"),
    ("caused", "is associated with"),
    ("impacts", "association with"),
    ("because", "which coincides with"),
    ("leads to", "precedes / is associated with"),
])
def test_the_substitution_is_quoted_so_it_can_be_applied(word, expected):
    out = _causal_rewrite(word)
    assert f"Replace {word!r}" in out
    assert expected in out
    assert "keep the statistic beside it" in out


def test_the_longest_match_wins():
    """'drivers of' must not be answered by the rule for 'drive'."""
    assert "is associated with" in _causal_rewrite("drivers of")
    assert _causal_rewrite("drivers of").startswith("Replace 'drivers of'")


def test_an_unknown_phrase_falls_back_to_the_principle():
    """Honest: a made-up substitution would be worse than the general rule."""
    out = _causal_rewrite("hornswoggles")
    assert out == "State the association and give the statistic instead."


def test_the_refusal_carries_the_edit_and_the_alternative():
    from app.engines.antihallucination import AntiHallucinationEngine, EvidenceLedger

    gate = AntiHallucinationEngine.check(
        "Support tickets are driving churn across every segment.", EvidenceLedger())
    causal = [v for v in gate.verdicts if v.claim.kind.value == "causal"]
    assert causal, "the sentence under test is not being read as causal"
    text = causal[0].reason
    assert "Replace" in text and "is associated with" in text
    # The other way out stays available — an interventional design earns it.
    assert "interventional" in text


def test_no_rewrite_smuggles_causal_language_back_in():
    """A substitution that is itself causal would refuse its own suggestion."""
    for _stem, replacement in _CAUSAL_REWRITES:
        hit = _CAUSAL_RE.search(replacement)
        assert hit is None, f"{replacement!r} is itself causal ({hit.group(0)!r})"


# ----------------------------------------------------------------------
# UNIVERSAL QUANTIFIERS — the second-largest blocking verdict, 7 of 21.
# ----------------------------------------------------------------------
from app.engines.antihallucination import (  # noqa: E402
    _UNIVERSAL_RE, _UNIVERSAL_REWRITES, _universal_rewrite,
)

#: Exactly the constructions `_UNIVERSAL_RE` matches. "everywhere", "everyone"
#: and "consistently" are NOT among them -- they were in the first draft of
#: this list and of the rewrite table, and a rewrite for a word the detector
#: never flags is dead text that reads as a contract.
QUANTIFIED = ["all", "every", "each and every", "none of", "no customers",
              "no records", "always", "never", "without exception", "universally"]


def test_the_quantifier_probes_are_actually_detected():
    """NON-VACUITY first, same as the causal block."""
    undetected = [w for w in QUANTIFIED if not _UNIVERSAL_RE.search(w)]
    assert not undetected, f"not matched by the detector: {undetected}"


def test_every_quantifier_gets_a_concrete_edit():
    generic = [w for w in QUANTIFIED
               if _universal_rewrite(w).startswith("Scope the claim")]
    assert not generic, f"blocked with no concrete substitution: {generic}"


def test_the_edit_scopes_to_what_was_measured():
    out = _universal_rewrite("always")
    assert "in every period measured" in out
    assert "how many groups" in out, "a scoped claim needs its n stated"


def test_an_unknown_quantifier_falls_back_to_the_principle():
    assert _universal_rewrite("thricely") == (
        "Scope the claim to the sample measured, and say how large it was.")


def test_no_rewrite_is_itself_an_unscoped_universal():
    """A substitution that trips the same detector would refuse its own advice.

    'every ... measured here' still contains 'every' — that is deliberate and
    correct, because the SCOPING phrase is what makes it admissible. What must
    not happen is a replacement with no scope at all.
    """
    for _stem, replacement in _UNIVERSAL_REWRITES:
        assert any(w in replacement for w in
                   ("measured", "sample", "exception in this")), replacement


def test_no_rewrite_entry_is_dead():
    """THE OTHER DIRECTION. An entry for a word the detector never flags can
    never fire, and reads as coverage the refusal does not have."""
    dead = [stem for stem, _r in _UNIVERSAL_REWRITES if not _UNIVERSAL_RE.search(stem)]
    assert not dead, f"rewrites for constructions the detector never blocks: {dead}"


def test_the_refusal_carries_the_edit():
    from app.engines.antihallucination import AntiHallucinationEngine, EvidenceLedger

    gate = AntiHallucinationEngine.check(
        "All accounts in the portfolio defaulted at the same rate.", EvidenceLedger())
    universal = [v for v in gate.verdicts if v.claim.kind.value == "universal"]
    assert universal, "the sentence under test is not being read as universal"
    assert "Scope it to what was measured" in universal[0].reason


# ----------------------------------------------------------------------
# DETECTOR PRECISION. A quantifier that fires on the system's own tabular
# output kills correct runs.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "| **Model 1: Unadjusted** | None included | -5.804 | 4,807 |",
    "controls: None",
    "targetCandidate: None",
    "stratify_by=None",
])
def test_a_bare_none_is_a_value_not_a_claim(text):
    """MEASURED: task 01B produced a correct side-by-side specification table
    and was filed UNCERTIFIED because one cell read "None included" — meaning
    no controls were included. `None` is everywhere in this system's own JSON
    and tables."""
    assert not _UNIVERSAL_RE.search(text), (
        f"{text!r} is a value, and blocking it refuses a run over its own output"
    )


@pytest.mark.parametrize("text", [
    "None of the accounts defaulted in the period.",
    "none of the districts showed a reversal",
])
def test_none_of_is_still_a_universal_claim(text):
    """NON-VACUITY for the fix above: narrowing `none` to `none of` must not
    switch the rule off."""
    assert _UNIVERSAL_RE.search(text)


def test_the_real_quantifiers_still_fire():
    for text in ("All 18 regions were measured", "every segment improved",
                 "the effect always holds", "without exception"):
        assert _UNIVERSAL_RE.search(text), text


# ----------------------------------------------------------------------
# SENSE, not vocabulary. "accounts for" is three different verbs.
# ----------------------------------------------------------------------
from app.engines.antihallucination import (  # noqa: E402
    _CAUSAL_RE as _CRE, _is_causal_assertion,
)


def _causal_claims(text):
    from app.engines.antihallucination import AntiHallucinationEngine, EvidenceLedger
    gate = AntiHallucinationEngine.check(text, EvidenceLedger())
    return [v for v in gate.verdicts if v.claim.kind.value == "causal"]


@pytest.mark.parametrize("text", [
    # MEASURED, alpha 07A: the single blocking verdict on a sound report.
    "Extending the programme is conditionally recommended, provided the "
    "committee accounts for clear selection dynamics.",
    "The results hold once we account for baseline attainment.",
    "This is defensible only if the analysis accounts for unobserved confounding.",
    # The statistical sense: this is what R-squared MEANS.
    "Programme participation accounts for 23% of the variance in exam score.",
    "Prior attainment accounts for most of the variation between districts.",
])
def test_the_non_causal_senses_do_not_block(text):
    assert not _causal_claims(text), (
        f"{text!r} asserts no causation, and one blocking verdict files the "
        "whole run uncertified"
    )


@pytest.mark.parametrize("text", [
    "Programme participation accounts for the improvement in exam scores.",
    "Smoking accounts for 30% of the excess deaths in this cohort.",
    "The fee change accounted for the drop in renewals.",
])
def test_the_causal_sense_is_still_blocked(text):
    """NON-VACUITY. The carve-outs separate senses; they must not switch the
    phrase off. The share carve-out is restricted to variance words precisely
    so the deaths sentence survives it."""
    assert _causal_claims(text), f"{text!r} is a causal claim and must be refused"


def test_the_carve_out_applies_to_this_phrase_only():
    """A general escape hatch would let any causal verb through on context.
    Every other construction asserts causation in every reading."""
    for probe in ("causes", "driving", "leads to", "because", "responsible for"):
        m = _CRE.search(probe)
        assert m and _is_causal_assertion(probe, m), probe


def test_the_detector_still_matches_the_phrase_at_all():
    """If the regex stopped matching 'accounts for', the tests above would pass
    for the wrong reason and the causal sense would be unguarded."""
    assert _CRE.search("participation accounts for the improvement")
