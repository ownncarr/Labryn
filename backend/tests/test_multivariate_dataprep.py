"""The data-prep layer around the IRLS fit.

The estimator itself is right — it matches statsmodels to 1.3e-08 across seven
designs and the closed-form 2x2 exactly. Every defect locked out here sat in how
data REACHED it, and every one returned `available=True, converged=True,
status=ok` while being wrong:

  * a NaN in a dummied covariate was coded as the REFERENCE level, moving an
    odds ratio 2.72 -> 0.92 while `n_dropped` reported 0;
  * 5.1% missingness instead of 4.9% turned a numeric predictor into dummies,
    moving the headline statistic from 1.29 to 6.09 under the same label;
  * `_fit_ols` never refused collinearity and reported coef 0.30 against a true
    1.51 with p = 1.0;
  * quasi-complete separation was reported as `converged=True` with a CI
    spanning 280 orders of magnitude (mutation testing proved that guard had no
    test at all: flipping `converged=False` to `True` survived the suite).
"""
import numpy as np
import pandas as pd
import pytest

from app.engines import multivariate as mv


@pytest.fixture()
def rng():
    return np.random.default_rng(20260909)


# ======================================================================
# MISSINGNESS IS EXPLICIT AND REPORTED
# ======================================================================
def test_a_nan_in_a_dummied_covariate_is_dropped_not_folded_into_the_reference(rng):
    n = 3000
    g = rng.choice(list("abc"), n, p=[0.4, 0.3, 0.3])
    lin = np.where(g == "a", -0.6, np.where(g == "b", 0.6, -0.4))
    y = rng.binomial(1, 1.0 / (1.0 + np.exp(-lin)))
    frame = pd.DataFrame({"g": g, "y": y})
    holed = frame.copy()
    holed.loc[rng.random(n) < 0.25, "g"] = np.nan

    got = mv.adjusted_association(holed, "g", "y")
    reference = mv.adjusted_association(holed.dropna(subset=["g"]), "g", "y")

    assert got.available
    # The estimate must be the complete-case one, not the one that read every
    # missing row as level "a".
    for a, b in zip(got.terms, reference.terms):
        assert a.term == b.term
        assert a.estimate == pytest.approx(b.estimate, rel=1e-9)
    # And the record must SAY rows were dropped rather than asserting n=3000.
    assert got.n == reference.n < n
    assert got.n_dropped == n - got.n > 0
    assert got.diagnostics["missing_by_column"]["g"] == got.n_dropped


@pytest.mark.parametrize("missing_fraction", [0.0, 0.049, 0.051, 0.20])
def test_missingness_does_not_change_what_the_statistic_MEANS(rng, missing_fraction):
    """The 5% boundary used to be a cliff between two different statistics.

    `_is_numeric_column` divided the coercible count by the ROW count, so a
    clean numeric column with 5.1% NaN scored 0.949 and was re-read as a
    categorical: a per-unit odds ratio silently became a level contrast, still
    labelled `odds_ratio`.
    """
    n = 3000
    v = rng.normal(50.0, 10.0, n)
    y = rng.binomial(1, 1.0 / (1.0 + np.exp(-(0.25 * (v - 50.0)))))
    frame = pd.DataFrame({"v": v, "y": y})
    frame.loc[frame.index[: int(round(missing_fraction * n))], "v"] = np.nan

    result = mv.analyse(frame, "v", "y")
    assert result["status"] == "ok"
    assert result["statistic_name"] == "odds_ratio"
    # A per-unit OR near exp(0.25); a level contrast lands nowhere near it.
    assert result["statistic"] == pytest.approx(np.exp(0.25), rel=0.15)
    assert (result["adjusted"] or result["crude"])["focal"]["term"] == "v"


def test_a_continuous_target_with_missing_values_still_fits(rng):
    """10% NaN in a clean numeric target was refused as 'neither continuous nor two-level'."""
    n = 1500
    x = rng.normal(0.0, 1.0, n)
    frame = pd.DataFrame({"x": x, "y": 2.0 * x + rng.normal(0.0, 1.0, n)})
    frame.loc[frame.index[:150], "y"] = np.nan

    got = mv.adjusted_association(frame, "x", "y")
    assert got.available, got.reason
    assert got.model == "ols"
    assert got.focal.estimate == pytest.approx(2.0, abs=0.15)
    assert got.n_dropped == 150
    assert got.diagnostics["missing_by_column"]["y"] == 150


# ======================================================================
# COLLINEARITY IS REFUSED, NOT ANSWERED
# ======================================================================
@pytest.mark.parametrize("build", [
    pytest.param(lambda x: 2.0 * x, id="exact_multiple"),
    pytest.param(lambda x: x, id="duplicate"),
])
def test_ols_refuses_a_collinear_design(rng, build):
    n = 800
    x1 = rng.normal(0.0, 1.0, n)
    frame = pd.DataFrame({
        "x1": x1, "x2": build(x1), "y": 1.5 * x1 + rng.normal(0.0, 1.0, n),
    })
    got = mv.adjusted_association(frame, "x1", "y", ["x2"])
    assert got.available is False
    assert got.focal is None
    assert "collinear" in got.reason.lower()

    # The identical design without the derived control fits fine, so the
    # refusal is about identifiability and not about the data being hard.
    clean = mv.adjusted_association(frame, "x1", "y")
    assert clean.available and clean.focal.estimate == pytest.approx(1.5, abs=0.15)


def test_an_ordinary_design_is_not_falsely_called_collinear(rng):
    """The guard must not fire on correlated-but-identified predictors."""
    n = 1200
    a = rng.normal(0.0, 1.0, n)
    b = 0.9 * a + rng.normal(0.0, 0.44, n)            # r ~ 0.9
    tier = rng.choice(["starter", "pro", "enterprise"], n)
    spend = rng.normal(5000.0, 900.0, n)              # a wildly different scale
    frame = pd.DataFrame({"a": a, "b": b, "tier": tier, "spend": spend,
                          "y": 1.2 * a + rng.normal(0.0, 1.0, n)})
    got = mv.adjusted_association(frame, "a", "y", ["b", "tier", "spend"])
    assert got.available, got.reason
    assert got.focal.estimate == pytest.approx(1.2, abs=0.3)


# ======================================================================
# QUASI-SEPARATION IS REFUSED  (mutant E2: converged=False -> True survived)
# ======================================================================
def test_quasi_complete_separation_is_not_reported_as_converged():
    """statsmodels flags this exact fit as non-converged; so must we.

    The eta clip at +/-35 and the w floor collapse the gradient, the Newton step
    falls under `tol`, and the loop declared victory: OR 6.3e+113 with a CI from
    1.2e-27 to 3.3e+254, `available=True`, no diagnostic.
    """
    x = np.arange(200) / 200.0
    y = (x > 0.5).astype(float)
    y[100], y[99] = 0.0, 1.0                          # one adjacent inversion
    got = mv.adjusted_association(pd.DataFrame({"x": x, "y": y}), "x", "y")
    assert got.converged is False
    assert got.available is False
    assert got.focal is None
    assert "converge" in got.reason.lower()


def test_perfect_separation_is_still_refused():
    x = np.arange(200) / 200.0
    got = mv.adjusted_association(
        pd.DataFrame({"x": x, "y": (x > 0.5).astype(float)}), "x", "y"
    )
    assert got.available is False


def test_an_identified_fit_on_a_tiny_scale_predictor_still_converges(rng):
    """The separation test is on the LINEAR PREDICTOR, not on |beta|.

    A predictor with sd 1e-5 has a legitimately enormous coefficient; a cap on
    |beta| would refuse it. Only a saturated eta means separation.
    """
    n = 4000
    x = rng.normal(0.0, 1e-5, n)
    y = rng.binomial(1, 1.0 / (1.0 + np.exp(-(1e5 * x))))
    got = mv.adjusted_association(pd.DataFrame({"x": x, "y": y}), "x", "y")
    assert got.available is True and got.converged is True
    assert got.focal.log_estimate == pytest.approx(1e5, rel=0.35)


def test_the_ridge_does_not_bend_the_standard_error_at_small_scales(rng):
    """The absolute 1e-8 ridge biased SE downward by 9% at sd(x)=1e-5.

    Same data at two scales: the z statistic is scale-invariant for logistic
    regression, so the two fits must agree.
    """
    n = 3000
    base = rng.normal(0.0, 1.0, n)
    y = rng.binomial(1, 1.0 / (1.0 + np.exp(-(0.05 * base))))
    big = mv.adjusted_association(pd.DataFrame({"x": base, "y": y}), "x", "y")
    small = mv.adjusted_association(pd.DataFrame({"x": base * 1e-5, "y": y}), "x", "y")
    assert big.available and small.available
    z_big = big.focal.log_estimate / big.focal.std_error
    z_small = small.focal.log_estimate / small.focal.std_error
    assert z_small == pytest.approx(z_big, rel=1e-4)
