"""How big, and would we have seen it — the two questions nothing answered.

Before `magnitude.py` every statistical engine here answered "is it there?" and
stopped. Two consequences, both live and both measured against this suite:

  * `r = 0.04` over 3,600 rows is significant at p < 0.05 and accounts for
    0.16% of the outcome. The harness reported that as SUPPORTED — correctly,
    and uselessly. Nothing computed the size, and the only thing asking for one
    was a sentence in the system prompt telling the model to judge effects
    "practically, not just statistically". A prompt is not a measurement.
  * A null arrived with no statement of what WAS detectable, so "no association"
    and "this sample could not have found one" rendered identically.

The tests below are mostly about the second half of each pair: not that the
number is right, but that the WRONG reading is now impossible to make silently.
"""

import math

import numpy as np
import pandas as pd
import pytest

from app.engines import magnitude as MAG
from app.engines import multivariate as M

ALPHA = 0.05


def _frame(n, beta, seed=7):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    y = beta * x + rng.normal(size=n)
    return pd.DataFrame({"x": x, "y": y})


@pytest.fixture(scope="module")
def negligible():
    """n = 4000, true beta 0.04. Real, significant, and worth nothing."""
    return M.analyse(_frame(4000, 0.04), "x", "y")


@pytest.fixture(scope="module")
def underpowered():
    """n = 30, no association at all."""
    return M.analyse(_frame(30, 0.0), "x", "y")


@pytest.fixture(scope="module")
def strong():
    """n = 300, true beta 0.9. The control case."""
    return M.analyse(_frame(300, 0.9), "x", "y")


# ---------------------------------------------------------------------------
# It is attached at the source, so nobody has to remember it
# ---------------------------------------------------------------------------
def test_every_multivariate_result_carries_a_magnitude(negligible):
    """Attached at `analyse`'s return, not at the caller.

    There are four callers of `analyse` and a fifth is one feature away. A
    magnitude that depends on being remembered is one that will be missing from
    exactly the report that needed it — which is how this codebase came to have
    a redactor applied on one of several serialisation paths.
    """
    assert "magnitude" in negligible


def test_the_temporal_path_carries_one_too():
    """A refused temporal result must have the same SHAPE as an ok one.

    `timeseries.analyse` refuses a level regression between two integrated
    series — correctly. If that refusal came back with no `magnitude` key while
    every other result had one, every consumer would need two readers, and the
    one nobody wrote is the one that crashes on the refusal.
    """
    from app.engines import timeseries as T

    rng = np.random.default_rng(3)
    n = 200
    d = pd.DataFrame({
        "t": pd.date_range("2024-01-01", periods=n),
        "x": rng.normal(size=n).cumsum(),
        "y": rng.normal(size=n).cumsum(),
    })
    r = T.analyse(d, "x", "y", order_by="t")
    assert "magnitude" in r
    # And it says it could not size it, rather than reporting zero.
    assert r["magnitude"]["computable"] is False
    assert r["magnitude"]["notes"], "a refusal with no reason is one nobody can act on"


# ---------------------------------------------------------------------------
# Failure one: real and worthless
# ---------------------------------------------------------------------------
def test_a_significant_but_negligible_effect_is_flagged(negligible):
    """The whole reason this module exists.

    p < 0.05 and the effect accounts for a fraction of a percent. Both halves
    have to be true for the flag: a tiny effect that is NOT significant is an
    unjudged effect, not this failure, and conflating them would put the
    loudest warning in the report on the flimsiest evidence.
    """
    m = negligible["magnitude"]
    assert negligible["p_value"] < ALPHA
    assert m["cohenBand"] == "negligible"
    assert "significant_but_negligible" in m["flags"]
    assert m["varianceExplained"] < 0.01, m["varianceExplained"]


def test_a_strong_effect_is_not_flagged(strong):
    """NON-VACUITY. Without this, a module that flagged everything would pass
    every other test in this file."""
    m = strong["magnitude"]
    assert strong["p_value"] < ALPHA
    assert m["cohenBand"] in ("moderate", "large")
    assert m["flags"] == [], m["flags"]


def test_the_sentence_states_the_share_of_variance(negligible):
    """A band alone ("negligible") is a word the reader can argue with. "0.15%
    of the variation" is not."""
    s = negligible["magnitude"]["sentence"]
    assert "%" in s and "variation" in s, s


# ---------------------------------------------------------------------------
# Failure two: an absence that reads like a finding
# ---------------------------------------------------------------------------
def test_an_underpowered_null_says_what_was_detectable(underpowered):
    """"No association" and "no association this size could have been found"
    are different claims, and only the second is one a reader can act on."""
    m = underpowered["magnitude"]
    assert underpowered["p_value"] >= ALPHA
    assert "null_but_underpowered" in m["flags"]
    assert m["mde"]["value"] is not None
    assert "not evidence of no effect" in m["sentence"], m["sentence"]


def test_a_well_powered_null_is_not_called_underpowered():
    """The other half of the same guard. A large sample that finds nothing HAS
    found something — that there is no effect of any consequential size — and
    saying it was underpowered would throw that away."""
    r = M.analyse(_frame(5000, 0.0, seed=11), "x", "y")
    assert r["p_value"] >= ALPHA
    assert "null_but_underpowered" not in r["magnitude"]["flags"]


def test_the_minimum_detectable_effect_shrinks_as_n_grows():
    """The property, not a hardcoded pair of numbers. A table of expected MDEs
    would pass just as well against a function that returned them from a dict."""
    values = [MAG.minimum_detectable(n)["value"] for n in (20, 100, 1000, 10000)]
    assert all(v is not None for v in values)
    # STRICTLY decreasing. `sorted(values, reverse=True)` was the first version
    # and a constant list satisfies it — so an MDE that ignored n entirely
    # passed this test. That is the vacuous-by-construction shape, caught by
    # the mutation sweep rather than by reading it.
    assert all(a > b for a, b in zip(values, values[1:])), values


def test_a_sample_too_small_for_any_effect_says_so_rather_than_zero():
    """ABSENCE IS A VALUE. An MDE of `None` with a reason and an MDE of 0.0 are
    opposite claims — 0.0 would mean every effect was detectable."""
    got = MAG.minimum_detectable(3)
    assert got["value"] is None
    assert "too small" in got["reason"]


# ---------------------------------------------------------------------------
# What it refuses to do
# ---------------------------------------------------------------------------
def test_it_never_decides_whether_the_effect_matters(strong):
    """No `is_important`, no domain threshold, and the sentence says outright
    that the judgement needs a domain this harness does not have.

    A harness that answered "is r = 0.31 big enough to matter for churn?" would
    have fabricated the single most consequential number in the report.
    """
    m = strong["magnitude"]
    for banned in ("is_important", "matters", "actionable", "threshold"):
        assert banned not in m, f"{banned} is a domain judgement this module must not make"
    assert "depends on the domain" in m["sentence"]


def test_the_conventional_band_is_named_as_a_convention():
    """`cohenBand`, not `size` or `importance`. Cohen published those cutoffs
    and spent years warning against exactly this use; the field name carries
    the attribution so the warning travels with the number."""
    m = M.analyse(_frame(300, 0.9), "x", "y")["magnitude"]
    assert "cohenBand" in m
    assert m["cohenBand"] in MAG.BANDS


def test_a_malformed_analysis_never_raises():
    """This runs on the reporting path of every hypothesis test. A magnitude
    engine that can crash a measured result is strictly worse than one that
    says it could not compute: the finding is real either way and must survive.
    """
    for bad in (None, {}, {"n": "many"}, {"statistic": "lots", "n": 10},
                {"ci": "wide", "n": 10, "p_value": 0.5}):
        got = MAG.assess(bad)
        assert got["computable"] in (True, False)
        assert isinstance(got["sentence"], str)


def test_an_unreadable_effect_is_unread_and_not_zero():
    """`computable: false` with a reason, never `standardised: 0.0`. Zero is a
    magnitude; "I could not tell" is not, and the two must never render alike.
    """
    got = MAG.assess({"n": 100, "p_value": 0.2, "effect_measure": "", "statistic": None})
    assert got["computable"] is False
    assert got["standardised"]["value"] is None
    assert got["varianceExplained"] is None
    assert got["standardised"]["reason"]


# ---------------------------------------------------------------------------
# The derivations themselves
# ---------------------------------------------------------------------------
def test_a_partial_r_is_derived_from_the_terms_own_t(negligible):
    """Not from a second fit. The focal term ships `estimate` and `std_error`,
    and `r = t / sqrt(t^2 + df)` is the exact identity for an OLS coefficient —
    so the size and the p-value beside it describe the same estimate.

    Asserted by recomputing from the SAME dict rather than against a constant:
    a hardcoded 0.039 would pass against a function that ignored its input.
    """
    focal = negligible["crude"]["focal"]
    t = focal["estimate"] / focal["std_error"]
    df = negligible["n"] - len(negligible["controls"] or []) - 2
    expected = t / math.sqrt(t * t + df)
    assert negligible["magnitude"]["standardised"]["value"] == pytest.approx(expected)
    assert negligible["magnitude"]["standardised"]["from"] == "t_statistic"


def test_with_controls_the_size_describes_the_adjusted_term():
    """The half the first version of this file missed.

    Every fixture above is control-free, so `_focal`'s adjusted branch never
    ran and a mutation that always read the CRUDE term passed the suite. That
    matters more than an off-by-a-little number: it would put a crude effect
    size next to an adjusted p-value, describing two different estimates in one
    sentence, which is exactly the confusion controls exist to remove.
    """
    rng = np.random.default_rng(19)
    n = 1200
    z = rng.normal(size=n)
    x = 0.8 * z + rng.normal(size=n)          # confounded with the control
    y = 0.9 * z + 0.05 * x + rng.normal(size=n)
    r = M.analyse(pd.DataFrame({"x": x, "y": y, "z": z}), "x", "y", controls=["z"])

    focal = r["adjusted"]["focal"]
    t = focal["estimate"] / focal["std_error"]
    df = r["n"] - len(r["controls"]) - 2
    expected = t / math.sqrt(t * t + df)
    assert r["magnitude"]["standardised"]["value"] == pytest.approx(expected)

    # And it is NOT the crude term, which is the thing the mutation swapped in.
    crude = r["crude"]["focal"]
    tc = crude["estimate"] / crude["std_error"]
    crude_r = tc / math.sqrt(tc * tc + (r["n"] - 2))
    assert r["magnitude"]["standardised"]["value"] != pytest.approx(crude_r, rel=1e-3), (
        "the magnitude describes the crude term while the p-value beside it is adjusted"
    )


def test_an_odds_ratio_is_labelled_as_an_approximation():
    """The conversion out of an odds ratio goes through Chinn's formula and is
    an approximation. An r measured directly and an r converted are not equally
    trustworthy, and a reader comparing two findings has to be able to tell."""
    got = MAG.standardised({"effect_measure": "odds_ratio", "statistic": 2.5,
                            "statistic_name": "odds_ratio", "n": 400})
    assert got["value"] is not None
    assert got["approximate"] is True
    assert "approximation" in got["reason"]


def test_an_odds_ratio_of_one_is_no_effect():
    """The anchor the conversion must not get wrong: OR = 1 is no association,
    and it has to come out at r = 0 rather than at log(1)/1.81 of something."""
    got = MAG.standardised({"effect_measure": "odds_ratio", "statistic": 1.0,
                            "statistic_name": "odds_ratio", "n": 400})
    assert got["value"] == pytest.approx(0.0)


def test_an_interval_spanning_no_effect_is_flagged_on_the_right_scale():
    """No-effect is 0 on a coefficient scale and 1 on a ratio scale. Reading the
    wrong one off is how an odds ratio whose interval was [0.7, 1.4] came to be
    reported as a positive effect."""
    ratio = MAG.assess({"effect_measure": "odds_ratio", "statistic": 1.1,
                        "statistic_name": "odds_ratio", "n": 400,
                        "p_value": 0.4, "ci": [0.7, 1.4]})
    assert "interval_spans_no_effect" in ratio["flags"]

    # The same numbers on a COEFFICIENT scale do not span zero, so the flag
    # must not fire — which is what proves the scale is actually being read.
    coef = MAG.assess({"effect_measure": "coefficient", "statistic": 1.1,
                       "statistic_name": "coefficient", "n": 400,
                       "p_value": 0.4, "ci": [0.7, 1.4]})
    assert "interval_spans_no_effect" not in coef["flags"]


def test_every_flag_says_what_to_do_about_it():
    """House rule: a refusal must say what to do. A flag the reader cannot act
    on is a flag they learn to skip."""
    for name, text in MAG.FLAGS.items():
        assert len(text) > 60, f"{name} has no remediation"
        assert any(w in text for w in ("Report", "report", "say", "collect", "Quote", "quote")), (
            f"{name} states a problem and no action"
        )


def test_the_flag_vocabulary_and_the_sentences_cannot_drift():
    """Every flag `assess` can emit has an entry in FLAGS, and every FLAGS entry
    is reachable. Two enumerations of one list is this codebase's most expensive
    recurring defect."""
    import inspect
    import re

    from tests.conftest import code_text

    src = code_text(inspect.getsource(MAG.assess))
    # The NAME appended, not the dict key it is appended to. Splitting on the
    # quote character collected `flags` from `out["flags"].append("...")` every
    # time and compared it against the real vocabulary — a guard that failed
    # for a reason unrelated to the property it was written for.
    emitted = set(re.findall(r'\["flags"\]\.append\("([a-z_]+)"\)', src))
    assert emitted == set(MAG.FLAGS), (
        f"assess emits {sorted(emitted)} and FLAGS documents {sorted(MAG.FLAGS)}"
    )
