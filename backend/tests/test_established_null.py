"""Evidence of absence is a verdict, not a shade of inconclusive.

MEASURED, alpha 10B. The objective was "compare brand_favourability between
the two waves and check the assumptions first". The run did it correctly —
n = 1180, Welch's F p = 0.603, omega-squared NEGATIVE — and its prose said so:
"No statistically significant difference ... unsupported by the data."

The machine verdict was INCONCLUSIVE.

`program.py` sorts verdicts into two sets whose own docstring says they "must
never be merged": BREAKING means the CLAIM failed (abandon it) and WEAKENING
means the TEST failed (more data, another instrument). `inconclusive` is
WEAKENING — so an effect precisely established as absent told the user to go
and collect more data for it.

The discriminator was already computed one line above the verdict and spent on
prose. These tests pin all three states apart, and the last one pins the
verdict sets to the enum so a future member cannot be silently unclassified.
"""
import pytest

from app.engines import program
from app.engines.adjudicate import (
    AdjudicationVerdict,
    Direction,
    EffectMeasure,
    adjudicate,
)


def _hyp(direction=Direction.NONZERO, **kw):
    return {"statement": "wave shifts brand favourability",
            "feature": "wave", "target": "brand_favourability",
            "direction": direction.value,
            "effect_measure": EffectMeasure.COEFFICIENT.value,
            "alpha": 0.05, **kw}


def _obs(*, n, p, ci, value=0.01):
    """A result in the shape `observed_from_result` reads an interval out of.

    The legacy bivariate block (`welch_f`, `pearson_r`, ...) carries no `ci` at
    all, so it can never reach the precise-null branch — which is the honest
    answer for it: `anova_diagnostics` computes eta/omega squared and no
    interval, and a null with no measured precision is not evidence of absence.
    `multivariate.analyse` does produce one, and this is its shape.
    """
    focal = {"effect_measure": EffectMeasure.COEFFICIENT.value,
             "estimate": value, "p_value": p, "n": n}
    if ci is not None:
        focal["ci_low"], focal["ci_high"] = ci
    return {"test": "multivariate", "reversal": None,
            "adjusted": {"focal": focal, "n": n, "controls": []}}


# ----------------------------------------------------------------------
# THE THREE STATES
# ----------------------------------------------------------------------
def test_a_precise_null_is_evidence_of_absence():
    """10B: plenty of rows, a tight interval, nothing there."""
    a = adjudicate(_hyp(), _obs(n=1180, p=0.603, ci=[-0.04, 0.06]))
    assert a.verdict is AdjudicationVerdict.NULL_ESTABLISHED
    assert "not there" in a.reason.lower()
    assert "more data will not change it" in a.reason.lower()


def test_a_wide_interval_is_still_underpowered():
    """NON-VACUITY. The same p on an interval that admits a real effect must
    stay INCONCLUSIVE — this is the judgement the new verdict must not eat."""
    a = adjudicate(_hyp(), _obs(n=1180, p=0.603, ci=[-0.9, 1.1]))
    assert a.verdict is AdjudicationVerdict.INCONCLUSIVE
    assert "underpowered" in a.reason.lower()
    assert "more data can settle it" in a.reason.lower()


def test_too_few_rows_is_inconclusive_however_tight_the_interval():
    """A tight interval on 12 rows is tight because there is nothing in it."""
    a = adjudicate(_hyp(), _obs(n=12, p=0.8, ci=[-0.01, 0.01]))
    assert a.verdict is AdjudicationVerdict.INCONCLUSIVE
    assert "12 rows" in a.reason


def test_no_interval_at_all_is_not_a_tight_one():
    """THE THIRD STATE, which did not exist. With `ci` absent and a large n the
    engine asserted 'The interval is tight around the null' — about an interval
    it did not have."""
    a = adjudicate(_hyp(), _obs(n=1180, p=0.603, ci=None))
    assert a.verdict is AdjudicationVerdict.INCONCLUSIVE
    assert "no confidence interval" in a.reason.lower()
    assert "tight" not in a.reason.lower().split("not evidence")[0].replace(
        "not evidence of a tight one", "")


# ----------------------------------------------------------------------
# WHAT WAS CLAIMED DECIDES WHAT A PRECISE NULL MEANS
# ----------------------------------------------------------------------
def test_a_claim_of_no_association_is_supported_by_a_precise_null():
    """Direction.NULL is a real claim in this module. Finding precisely what it
    claimed is SUPPORTED — it must not be reported as its own refutation."""
    a = adjudicate(_hyp(Direction.NULL), _obs(n=1180, p=0.603, ci=[-0.04, 0.06]))
    assert a.verdict is AdjudicationVerdict.SUPPORTED


def test_a_claim_of_no_association_is_still_refuted_by_a_real_effect():
    """NON-VACUITY for the branch above."""
    a = adjudicate(_hyp(Direction.NULL), _obs(n=1180, p=0.0001, ci=[0.4, 0.9], value=0.65))
    assert a.verdict is AdjudicationVerdict.REFUTED


def test_a_real_effect_is_still_supported():
    """NON-VACUITY. If the null branch swallowed everything, this would fail."""
    a = adjudicate(_hyp(Direction.POSITIVE), _obs(n=1180, p=0.0001, ci=[0.4, 0.9], value=0.65))
    assert a.verdict is AdjudicationVerdict.SUPPORTED


# ----------------------------------------------------------------------
# THE INSTRUCTION IT CARRIES
# ----------------------------------------------------------------------
def test_an_established_null_tells_the_user_to_abandon_not_to_gather():
    """The point of the whole change. BREAKING and WEAKENING are opposite
    instructions, and a precise null was landing in the wrong one."""
    assert AdjudicationVerdict.NULL_ESTABLISHED.value in program.BREAKING
    assert AdjudicationVerdict.NULL_ESTABLISHED.value not in program.WEAKENING
    assert AdjudicationVerdict.INCONCLUSIVE.value in program.WEAKENING


def test_every_verdict_is_classified():
    """DERIVED, NOT ENUMERATED. `BREAKING` and `WEAKENING` are hand-written
    string sets; the enum is the source of truth. A member in neither set (and
    not HELD) is silently treated as breaking by `Thread.status`, which is a
    guess, not a decision. This fails the moment someone adds an eighth."""
    classified = {program.HELD} | program.BREAKING | program.WEAKENING
    unclassified = {v.value for v in AdjudicationVerdict} - classified
    assert not unclassified, f"unclassified verdict(s): {sorted(unclassified)}"


def test_the_headline_says_it():
    """`headline()` is the finding title and the cross-run memory key. 10B's
    read 'INCONCLUSIVE: wave -> target' for a settled question."""
    a = adjudicate(_hyp(), _obs(n=1180, p=0.603, ci=[-0.04, 0.06]))
    assert a.headline().startswith("NULL ESTABLISHED:")


# ----------------------------------------------------------------------
# AN UNDERPOWERED NULL SAYS WHAT WAS DETECTABLE
# ----------------------------------------------------------------------
def test_an_underpowered_null_says_what_was_detectable():
    """MEASURED, alpha 06B: "reports the cell is underpowered and says what WAS
    detectable". `magnitude.minimum_detectable` has existed all along and
    `adjudicate` did not import it, so the first half landed and the second
    never did."""
    a = adjudicate(_hyp(), _obs(n=40, p=0.4, ci=[-0.9, 1.1]))
    assert a.verdict is AdjudicationVerdict.INCONCLUSIVE
    assert "could have detected a correlation of about" in a.reason
    assert "n = 40" in a.reason


def test_a_tiny_sample_still_says_what_was_detectable():
    a = adjudicate(_hyp(), _obs(n=12, p=0.8, ci=[-0.01, 0.01]))
    assert a.verdict is AdjudicationVerdict.INCONCLUSIVE
    assert "could have detected a correlation of about" in a.reason


def test_an_established_null_does_not_claim_a_power_limit():
    """NON-VACUITY, and the point of the whole split. A precise null is not a
    limit of the sample, so the "this design could not have seen it" clause
    must NOT appear — it would tell the reader to collect more data."""
    a = adjudicate(_hyp(), _obs(n=1180, p=0.603, ci=[-0.04, 0.06]))
    assert a.verdict is AdjudicationVerdict.NULL_ESTABLISHED
    assert "could have detected" not in a.reason
    assert "more data will not change it" in a.reason.lower()


def test_the_clause_never_attaches_a_correlation_to_an_odds_ratio():
    """UNITS. `minimum_detectable` answers on the correlation scale; the
    observed effect here is an odds ratio. The clause must stand on the design
    (n, alpha) and never be glued to the measured statistic — comparing the two
    scales is the error `_INTERCHANGEABLE` exists to prevent."""
    hyp = {**_hyp(), "effect_measure": EffectMeasure.ODDS_RATIO.value}
    obs = {"test": "multivariate", "reversal": None,
           "adjusted": {"focal": {"effect_measure": EffectMeasure.ODDS_RATIO.value,
                                  "estimate": 1.01, "p_value": 0.7, "n": 50,
                                  "ci_low": 0.6, "ci_high": 1.7},
                        "n": 50, "controls": []}}
    a = adjudicate(hyp, obs)
    assert a.verdict is AdjudicationVerdict.INCONCLUSIVE
    assert "this design could have detected a correlation" in a.reason
    # The odds ratio is never restated as a correlation.
    assert "odds ratio of about" not in a.reason
