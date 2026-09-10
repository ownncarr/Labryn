"""Temporal validity: the gate, the HAC covariance, and the effective sample.

Every test here is a GUARD test — it is written so that removing the guard it
covers makes it fail. The mutation runs that prove that are recorded in the
final report; the short version is that each ``test_guard_*`` below was verified
to fail against a build with its guard disabled.

The measurement that motivates the whole file (200-1000 Monte Carlo trials,
n=300, alpha=0.05, truth: NO relationship):

    case                          before    after   refused
    i.i.d. noise                   4.6%     5.3%      0.3%
    AR(1) phi=0.5                 12.5%     7.2%      1.8%
    AR(1) phi=0.9                 51.8%     5.6%     33.6%
    AR(1) phi=0.95                67.6%     2.8%     75.1%
    two independent random walks  86.3%     2.0%     97.3%

``test_false_positive_rate_*`` below re-run shrunken versions of those so the
bar is enforced in CI rather than remembered from a report.
"""
import math

import numpy as np
import pytest
import pandas as pd

from app.engines import multivariate
from app.engines.timeseries import (
    MIN_EFFECTIVE_N,
    _level_shift,
    _seasonal_lag,
    _ADF_CRIT,
    _EG_CRIT,
    _critical,
    _nw_bandwidth,
    analyse,
    cointegration,
    effective_n,
    hac_covariance,
    stationarity,
    temporal_association,
)


# ----------------------------------------------------------------------
# generators
# ----------------------------------------------------------------------
def ar1(rng, n, phi, scale=1.0):
    e = rng.standard_normal(n) * scale
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return x


def rw(rng, n):
    return np.cumsum(rng.standard_normal(n))


# ======================================================================
# STATIONARITY — the ADF itself
# ======================================================================
def test_adf_calls_white_noise_stationary():
    rng = np.random.default_rng(1)
    out = stationarity(rng.standard_normal(400))
    assert out["verdict"] == "stationary"
    assert out["tau"] < out["critical"]


def test_adf_calls_a_random_walk_a_unit_root():
    rng = np.random.default_rng(2)
    out = stationarity(rw(rng, 400))
    assert out["verdict"] == "unit_root"
    assert out["tau"] > out["critical"]


def test_adf_refuses_rather_than_guesses_on_a_short_or_flat_series():
    assert stationarity(np.arange(10.0))["verdict"] == "undetermined"
    assert stationarity(np.ones(200))["verdict"] == "undetermined"
    assert "constant" in stationarity(np.ones(200))["reason"]


def test_guard_mackinnon_table_is_the_small_sample_surface_not_a_constant():
    """crit = b0 + b1/n + b2/n^2. Flattening it to b0 would be wrong at small n.

    Removing the response-surface terms moves the 5% critical value by ~0.03 at
    n=100, which is exactly the region where the near-unit-root cases sit.
    """
    assert _critical(_ADF_CRIT, 0.05, 100) < _ADF_CRIT[0.05][0]
    assert _critical(_ADF_CRIT, 0.05, 100) < _critical(_ADF_CRIT, 0.05, 10_000)
    assert abs(_critical(_ADF_CRIT, 0.05, 10_000) - _ADF_CRIT[0.05][0]) < 1e-3


def test_guard_engle_granger_uses_the_residual_table_not_the_adf_one():
    """A fitted residual is not an observed series.

    Testing a regression residual against the single-series Dickey-Fuller table
    is a standard way to manufacture cointegration that is not there. This guard
    fails the moment someone passes ``_ADF_CRIT`` to :func:`cointegration`.
    """
    for a in (0.01, 0.05, 0.10):
        assert _critical(_EG_CRIT, a, 300) < _critical(_ADF_CRIT, a, 300) - 0.3

    # ...and the behaviour that follows: independent random walks must not
    # cointegrate much above the nominal rate. Scored against _ADF_CRIT instead,
    # the measured spurious-cointegration rate is 20%.
    from app.engines.multivariate import _fit_ols

    hits = 0
    for s in range(60):
        rng = np.random.default_rng(3000 + s)
        x, y = rw(rng, 300), rw(rng, 300)
        X = np.column_stack([np.ones(300), x])
        hits += int(cointegration(y, X)["cointegrated"])
    assert hits / 60 <= 0.12, f"spurious cointegration rate {hits / 60:.1%}"


# ======================================================================
# THE GATE — the highest-consequence guard in the module
# ======================================================================
def test_guard_two_independent_random_walks_are_refused():
    rng = np.random.default_rng(3)
    out = analyse(pd.DataFrame({"capex": rw(rng, 300), "demand": rw(rng, 300)}), "capex", "demand")
    assert out["status"] == "refused"
    assert out["temporal_verdict"] == "spurious_risk"
    assert out["statistic"] is None and out["p_value"] is None
    # The refusal must SAY what to do instead, not just decline.
    assert "first differences" in out["reason"]
    assert "cointegration" in out["reason"]


def test_guard_a_refusal_still_answers_via_the_differenced_result():
    """Refused and answered in the same object. Refusing with nothing attached
    is how a correct guard gets removed by the next person who needs a number."""
    rng = np.random.default_rng(4)
    out = analyse(pd.DataFrame({"a": rw(rng, 300), "b": rw(rng, 300)}), "a", "b")
    assert out["differenced"] is not None
    assert out["differenced"]["available"] is True
    assert out["differenced"]["focal"]["p_value"] > 0.05


def test_guard_a_cointegrated_pair_is_not_refused_as_spurious():
    """Known answer: b = 2a + stationary noise, both I(1). Truth: real, slope 2."""
    rng = np.random.default_rng(5)
    trend = rw(rng, 400)
    df = pd.DataFrame({"a": trend + rng.standard_normal(400) * 0.5,
                       "b": 2.0 * trend + rng.standard_normal(400) * 0.5})
    out = analyse(df, "a", "b")
    assert out["status"] == "ok"
    assert out["temporal_verdict"] == "cointegrated"
    assert abs(out["statistic"] - 2.0) < 0.15
    # ...and it must say the p-value is not a normal p-value.
    assert "does not have a t distribution" in out["caveat"]


def test_guard_an_unbalanced_regression_is_refused():
    rng = np.random.default_rng(6)
    out = analyse(pd.DataFrame({"a": rw(rng, 300), "b": ar1(rng, 300, 0.3)}), "a", "b")
    assert out["status"] == "refused"
    assert out["temporal_verdict"] == "unbalanced"
    assert "unbalanced" in out["reason"]


def test_the_gate_does_not_fire_on_two_clean_stationary_series():
    rng = np.random.default_rng(7)
    out = analyse(pd.DataFrame({"a": ar1(rng, 400, 0.4), "b": ar1(rng, 400, 0.4)}), "a", "b")
    assert out["status"] == "ok"
    assert out["temporal_verdict"] == "stationary"


def test_gate_is_skipped_where_a_unit_root_is_not_a_coherent_question():
    """A two-level target has no level to be integrated in; the fit still runs."""
    rng = np.random.default_rng(8)
    x = ar1(rng, 400, 0.3)
    y = (x + rng.standard_normal(400) > 0).astype(int)
    out = analyse(pd.DataFrame({"x": x, "y": y}), "x", "y")
    assert out["status"] == "ok"
    assert out["stationarity"]["verdict"] == "not_applicable"
    assert out["model"] == "logistic"


# ======================================================================
# HAC COVARIANCE
# ======================================================================
def test_guard_hac_widens_standard_errors_on_autocorrelated_residuals():
    """The whole point. If the sandwich is removed the SE equals the i.i.d. one."""
    rng = np.random.default_rng(9)
    n = 400
    x = ar1(rng, n, 0.9)
    y = ar1(rng, n, 0.9)
    df = pd.DataFrame({"x": x, "y": y})
    hac = temporal_association(df, "x", "y")
    iid = multivariate.adjusted_association(df, "x", "y")
    if hac.available and iid.available:
        assert hac.focal.std_error > iid.focal.std_error * 1.5
        assert hac.diagnostics["se_kind"].startswith("newey_west")


def test_guard_the_standard_error_kind_is_always_labelled():
    rng = np.random.default_rng(10)
    out = analyse(pd.DataFrame({"a": ar1(rng, 300, 0.3), "b": ar1(rng, 300, 0.3)}), "a", "b")
    assert out["se_kind"].startswith("newey_west(L=")


def test_guard_bandwidth_is_not_floored_on_white_noise():
    """The bandwidth must track the persistence of the scores, and must be able
    to reach 0 on white noise rather than being floored at the Schwert rule."""
    rng = np.random.default_rng(11)
    white = [_nw_bandwidth(rng.standard_normal((600, 2))) for _ in range(21)]
    persistent = [_nw_bandwidth(np.column_stack([ar1(rng, 600, 0.9), ar1(rng, 600, 0.9)]))
                  for _ in range(9)]
    assert min(white) == 0, "the rule must be able to reach 0 on white noise"
    assert float(np.median(white)) <= 5
    assert min(persistent) > 8
    assert float(np.median(persistent)) > 3 * max(float(np.median(white)), 1.0)


def test_guard_prewhitening_recovers_the_long_run_variance_bartlett_truncates():
    """Andrews-Monahan prewhitening. Bartlett truncation at any feasible
    bandwidth badly under-counts the long-run variance of a persistent score
    series; removing the prewhitening step shrinks the variance by more than
    half and the false-positive rate at phi=0.9 roughly doubles."""
    rng = np.random.default_rng(20)
    scores = np.column_stack([ar1(rng, 400, 0.9), ar1(rng, 400, 0.9)])
    whitened, _ = hac_covariance(np.eye(2), scores, prewhiten=True)
    plain, _ = hac_covariance(np.eye(2), scores, prewhiten=False)
    assert max(np.diag(whitened) / np.diag(plain)) > 1.8
    # ...and it is the DEFAULT, not an option nobody passes.
    default, _ = hac_covariance(np.eye(2), scores)
    assert np.allclose(default, whitened)
    # ...and it must not inflate anything on white noise.
    white = rng.standard_normal((400, 2))
    w2, _ = hac_covariance(np.eye(2), white, prewhiten=True)
    p2, _ = hac_covariance(np.eye(2), white, prewhiten=False)
    assert max(np.diag(w2) / np.diag(p2)) < 1.5


def test_hac_covariance_is_positive_semi_definite():
    """Bartlett weights guarantee it. A variance that comes back negative is the
    signature of the kernel having been 'simplified' to a truncated one."""
    rng = np.random.default_rng(12)
    scores = np.column_stack([ar1(rng, 300, 0.95), ar1(rng, 300, 0.95)])
    cov, lag = hac_covariance(np.eye(2), scores)
    assert lag >= 0
    assert np.all(np.linalg.eigvalsh(cov) > -1e-9)
    assert np.all(np.diag(cov) > 0)


# ======================================================================
# EFFECTIVE SAMPLE SIZE
# ======================================================================
def test_guard_effective_n_reports_far_fewer_than_n_on_a_persistent_series():
    """An n of 500 that is really an n of 40 has to say so."""
    rng = np.random.default_rng(13)
    x = ar1(rng, 500, 0.95)
    out = effective_n(x)
    assert out["n"] == 500
    assert out["n_eff"] < 80
    assert out["inflation"] > 5


def test_guard_the_t_quantile_uses_the_effective_degrees_of_freedom():
    """n - k overstates the information by an order of magnitude on a persistent
    series, and the t quantile is the only cheap place to say so."""
    rng = np.random.default_rng(21)
    fit = temporal_association(pd.DataFrame({"a": ar1(rng, 400, 0.9),
                                             "b": ar1(rng, 400, 0.9)}), "a", "b")
    if fit.available:
        assert fit.diagnostics["dof_used"] < 0.5 * (fit.n - 2)


def test_effective_n_is_about_n_on_independent_rows():
    rng = np.random.default_rng(14)
    out = effective_n(rng.standard_normal(500))
    assert out["n_eff"] > 350


def test_guard_a_fit_with_too_little_independent_information_is_refused():
    """Below MIN_EFFECTIVE_N no covariance can rescue the estimate, so no
    estimate is offered. Removing the check returns a confident number backed by
    a handful of independent observations."""
    from app.engines.timeseries import _hac_fit

    rng = np.random.default_rng(2)
    # 40 rows of a phi=0.9 process: the independent information of about eleven
    # observations. Tested through _hac_fit so that the stationarity gate is not
    # the thing doing the refusing.
    df = pd.DataFrame({"a": ar1(rng, 40, 0.9), "b": ar1(rng, 40, 0.9)})
    fit = _hac_fit(df, "a", "b", (), alpha=0.05)
    assert fit.available is False
    assert fit.focal is None
    assert "independent information" in fit.reason
    assert fit.diagnostics["effective_n"]["n_eff"] < MIN_EFFECTIVE_N


# ======================================================================
# FALSE-POSITIVE RATE — the bar, enforced
# ======================================================================
def _fp_rate(kind, trials=120, n=300, seed=0):
    hits = refused = 0
    for s in range(trials):
        rng = np.random.default_rng(seed + s)
        if kind == "iid":
            a, b = rng.standard_normal(n), rng.standard_normal(n)
        elif kind == "rw":
            a, b = rw(rng, n), rw(rng, n)
        else:
            a, b = ar1(rng, n, kind), ar1(rng, n, kind)
        out = analyse(pd.DataFrame({"a": a, "b": b}), "a", "b")
        if out["status"] != "ok":
            refused += 1
        elif out["p_value"] is not None and out["p_value"] < 0.05:
            hits += 1
    return hits / trials, refused / trials


def test_false_positive_rate_independent_random_walks():
    """Was 86.3% at a median p of 3e-15. The bar is roughly nominal, or refuse."""
    fp, refused = _fp_rate("rw", seed=100)
    assert fp <= 0.10, f"random-walk false positives {fp:.1%}"
    assert refused > 0.80, f"only {refused:.1%} refused"


def test_false_positive_rate_ar1_strong():
    """Was 51.8%."""
    fp, _ = _fp_rate(0.9, seed=200)
    assert fp <= 0.13, f"AR(1) phi=0.9 false positives {fp:.1%}"


def test_false_positive_rate_ar1_moderate():
    """Was 12.5%."""
    fp, _ = _fp_rate(0.5, seed=300)
    assert fp <= 0.13, f"AR(1) phi=0.5 false positives {fp:.1%}"


def test_false_positive_rate_iid_is_not_over_corrected():
    """The regression guard: 4.6% before, and it must stay near 5%.

    A gate that refuses everything would pass every test above and be useless.
    """
    fp, refused = _fp_rate("iid", seed=400)
    assert fp <= 0.13, f"i.i.d. false positives {fp:.1%}"
    assert refused < 0.10, f"{refused:.1%} of clean i.i.d. pairs were refused"


def test_a_real_stationary_effect_is_still_found():
    """Power, not just size. A gate with no power is a gate that says nothing."""
    rng = np.random.default_rng(500)
    found = 0
    for s in range(40):
        r = np.random.default_rng(500 + s)
        x = ar1(r, 300, 0.5)
        y = 0.8 * x + ar1(r, 300, 0.5)
        out = analyse(pd.DataFrame({"x": x, "y": y}), "x", "y")
        if out["status"] == "ok" and out["p_value"] < 0.05:
            found += 1
    assert found >= 34, f"only {found}/40 real effects detected"


# ======================================================================
# DO-NOT-REGRESS: the cross-sectional path is untouched
# ======================================================================
def test_the_cross_sectional_path_is_not_touched_by_this_module():
    """``multivariate.analyse`` must return exactly what it returned before.

    C1's acceptance row: the seven statsmodels-verified designs agree to 1.3e-08
    and HAC must be opt-in on an ordered frame only. This module imports from
    multivariate and never writes to it.
    """
    rng = np.random.default_rng(600)
    n = 300
    x = rng.standard_normal(n)
    c = rng.standard_normal(n)
    y = 1.5 * x + 0.7 * c + rng.standard_normal(n)
    df = pd.DataFrame({"x": x, "c": c, "y": y})
    out = multivariate.analyse(df, "x", "y", ["c"])
    assert out["status"] == "ok"
    assert abs(out["statistic"] - 1.5) < 0.15
    assert out["adjusted"]["diagnostics"].get("se_kind") is None  # still i.i.d., unlabelled


def test_refusal_convention_matches_the_module_it_extends():
    """available=False plus a plain reason, never a fallback number."""
    rng = np.random.default_rng(700)
    fit = temporal_association(pd.DataFrame({"a": rw(rng, 300), "b": rw(rng, 300)}), "a", "b")
    assert fit.available is False
    assert fit.focal is None
    assert fit.terms == []
    assert len(fit.reason) > 80


def test_missing_columns_and_unreadable_sources_refuse_not_raise():
    out = analyse(pd.DataFrame({"a": [1.0] * 40}), "a", "nope")
    assert out["status"] != "ok"
    fit = temporal_association(pd.DataFrame({"a": [1.0] * 40}), "a", "b", order_by="missing")
    assert fit.available is False and "order the rows by" in fit.reason


# ===========================================================================
# THE TREND THE CONSTANT-ONLY ADF COULD NOT SEE
# ===========================================================================
def _ar(rng, n, phi, sd=1.0):
    e = rng.normal(scale=sd, size=n)
    out = np.empty(n)
    out[0] = e[0]
    for t in range(1, n):
        out[t] = phi * out[t - 1] + e[t]
    return out


def test_two_independent_trend_stationary_series_do_not_cointegrate():
    """A constant-only ADF cannot reject a unit root against a TREND-stationary
    alternative, so `0.5t + AR(0.5)` was certified I(1) -- and two INDEPENDENT
    such series then "cointegrated", because the residual of one on the other is
    stationary around the shared deterministic trend. Measured, 200
    replications, n=300: 196/200 = 98.0% came back `cointegrated` AND
    significant."""
    rng = np.random.default_rng(5150)
    verdicts, significant = {}, 0
    for _ in range(40):
        n, t = 300, np.arange(300)
        a = 0.5 * t + _ar(rng, n, 0.5, 3.0)
        b = 0.3 * t + _ar(rng, n, 0.5, 3.0)
        res = analyse(pd.DataFrame({"a": a, "b": b}), "a", "b")
        verdicts[res["temporal_verdict"]] = verdicts.get(res["temporal_verdict"], 0) + 1
        significant += bool(res["status"] == "ok" and res["p_value"] is not None
                            and res["p_value"] < 0.05)
    assert verdicts.get("cointegrated", 0) == 0, verdicts
    assert verdicts.get("trend_stationary", 0) >= 25, verdicts
    assert significant <= 4, f"{significant}/40 false positives on independent series"


def test_a_trend_stationary_pair_holds_the_trend_fixed_and_says_so():
    rng = np.random.default_rng(5151)
    n, t = 300, np.arange(300)
    a = 0.5 * t + _ar(rng, n, 0.5, 3.0)
    b = 0.3 * t + 0.8 * a + _ar(rng, n, 0.5, 3.0)
    res = analyse(pd.DataFrame({"a": a, "b": b}), "a", "b")
    assert res["temporal_verdict"] == "trend_stationary"
    assert res["status"] == "ok" and res["p_value"] < 0.05, res["reason"]
    assert "LINEAR TREND" in res["caveat"]
    assert any(term["term"] == "__time_trend__" for term in res["crude"]["terms"])


def test_a_random_walk_is_still_refused_and_the_stricter_trend_alpha_is_why():
    """The trend branch is the one that PERMITS a level fit, so it carries the
    stricter burden. Measured share of random walks called trend-stationary,
    400 replications: 10.2% at alpha 0.10, 6.0% at 0.05, 1.5% at 0.01."""
    rng = np.random.default_rng(5152)
    refused = 0
    for _ in range(40):
        res = analyse(pd.DataFrame({"x": np.cumsum(rng.normal(size=300)),
                                    "y": np.cumsum(rng.normal(size=300))}), "x", "y")
        refused += res["status"] == "refused"
    assert refused >= 36, f"only {refused}/40 random-walk pairs were refused"


def test_a_refusal_carries_its_own_differenced_answer_on_the_flat_contract():
    """At phi=0.95 the level gate refuses 67% of GENUINE relationships. The
    differenced fit finds almost all of those, and burying it three keys deep is
    a refusal the caller cannot act on: level power 29.0% alone, 96.5% with the
    differenced answer surfaced."""
    rng = np.random.default_rng(5153)
    answered = 0
    for _ in range(30):
        n = 300
        x = np.cumsum(rng.normal(size=n))
        y = 0.8 * x + np.cumsum(rng.normal(size=n))
        res = analyse(pd.DataFrame({"x": x, "y": y}), "x", "y")
        if res["status"] == "refused" and res["differenced_p_value"] is not None:
            answered += bool(res["differenced_p_value"] < 0.05)
            assert res["differenced_statistic"] is not None
            assert res["differenced_ci"] and res["differenced_n"]
    assert answered >= 20, f"only {answered}/30 refusals came with a usable answer"


def test_the_hac_path_reports_the_joint_p_for_a_multi_level_feature():
    rng = np.random.default_rng(5154)
    n = 400
    code = rng.integers(0, 6, size=n)
    y = _ar(rng, n, 0.5)
    fit = temporal_association(
        pd.DataFrame({"g": [f"L{v}" for v in code], "y": y}), "g", "y")
    assert fit.available, fit.reason
    assert fit.focal.p_value_kind.startswith("joint_wald")
    assert fit.diagnostics["joint_test"]["df"] == 5
    assert fit.diagnostics["se_kind"].startswith("newey_west")


# ===========================================================================
# CYCLE 5. Every number below was measured, and both sides of every gate are
# stated: a gate that reaches a small size by refusing everything has not
# improved.
# ===========================================================================
def _sar12(rng, n, phi=0.8, burn=240):
    """A stochastic SEASONAL series. `diff()` does not remove lag-12 dependence."""
    e = rng.normal(size=n + burn)
    z = np.zeros(n + burn)
    for i in range(12, n + burn):
        z[i] = phi * z[i - 12] + e[i]
    return z[burn:]


def _broken(rng, n):
    """Stationary around a level that shifts once, at a random date."""
    k = int(rng.integers(int(0.25 * n), int(0.75 * n)))
    return 3.0 * (np.arange(n) > k) + rng.normal(size=n)


def _frame(x, y):
    return pd.DataFrame({"date": pd.date_range("2000-01-01", periods=len(x), freq="D"),
                         "x": x, "y": y})


def test_a_break_is_not_cointegration():
    """Engle-Granger asks whether the residual is stationary. A residual that
    steps once and is flat either side IS stationary by that test, so two series
    that each change level at unrelated dates were declared cointegrated and the
    level coefficient reported.

    Measured, 400 trials, n=300, independent break dates::

        before   7.8% fitted, and 100.0% of those significant at 0.05
        after    0.0% fitted, 0.0% significant

    with the power on a genuine relationship between broken series unchanged at
    63.8% fitted / 100.0% of those significant.
    """
    rng = np.random.default_rng(4242)
    fitted = sig = 0
    for _ in range(60):
        res = analyse(_frame(_broken(rng, 300), _broken(rng, 300)), "x", "y")
        if res["status"] == "ok" and res["p_value"] is not None:
            fitted += 1
            sig += res["p_value"] < 0.05
    assert sig == 0, f"{sig} of 60 independent break pairs reported a significant level effect"

    rng = np.random.default_rng(99)
    hits = 0
    for _ in range(30):
        x = _broken(rng, 300)
        res = analyse(_frame(x, 0.5 * x + rng.normal(size=300)), "x", "y")
        hits += res["status"] == "ok" and res["p_value"] is not None and res["p_value"] < 0.05
    assert hits >= 18, f"power collapsed on genuinely related broken series: {hits}/30"


def test_the_level_shift_test_reports_the_break_it_found():
    rng = np.random.default_rng(1)
    resid = np.concatenate([rng.normal(size=150), 4.0 + rng.normal(size=150)])
    found = _level_shift(resid)
    assert found is not None and found["shifted"] is True
    assert 100 <= found["break_at"] <= 200
    assert _level_shift(rng.normal(size=300))["shifted"] is False


def test_a_differenced_answer_whose_residuals_are_still_seasonal_is_not_reported():
    """`agent_loop` prints the differenced block under the heading "the answer
    when the level fit is refused", so it is an ANSWER and is held to the level
    fit's standard. Seasonal differencing is not first differencing.

    Measured on two INDEPENDENT SAR(12) series, phi=0.8, n=300, 300 trials: the
    level gate refuses 98.3%, and the differenced fit handed over instead was
    significant on 38.6% of those null pairs -- with a lag-12 spike left in its
    residuals 100% of the time. After: 0.0%.

    The cost, same generators: a genuine seasonal relationship loses 18.4% of
    its differenced answers, a genuine relationship between broken series 11.2%,
    a random-walk null 2.0% and a relationship-in-differences 1.7%.
    """
    rng = np.random.default_rng(4242)
    hits = refused = 0
    for _ in range(40):
        res = analyse(_frame(_sar12(rng, 300), _sar12(rng, 300)), "x", "y")
        if res["status"] != "ok":
            refused += 1
            hits += (res["differenced_p_value"] is not None
                     and res["differenced_p_value"] < 0.05)
    assert refused > 30, "the seasonal null should mostly be refused in levels"
    assert hits == 0, f"{hits} seasonal null pairs were handed a significant differenced answer"


def test_the_suppressed_differenced_answer_says_why_and_keeps_the_numbers():
    rng = np.random.default_rng(4242)
    for _ in range(40):
        res = analyse(_frame(_sar12(rng, 300), _sar12(rng, 300)), "x", "y")
        diag = (res.get("differenced") or {}).get("diagnostics") or {}
        if res["status"] != "ok" and diag.get("residual_seasonal_lag"):
            assert res["differenced_p_value"] is None
            assert "seasonal spike" in res["caveat"]
            # "I could not tell" and "there is nothing there" are different
            # answers: the number is still in the nested block.
            assert (res["differenced"]["focal"] or {}).get("p_value") is not None
            return
    raise AssertionError("no seasonal differenced fit was produced to check")


def test_a_refusal_is_never_reported_as_an_error():
    """`agent_loop` maps `status == "error"` to ok=False / ExecutionFailed. The
    Bartlett effective-sample-size floor is a real fact about the data with a
    remediation attached, and it reached the model as a CRASH on 1-3% of n=50
    runs (measured: 3 of 300). Only an unreadable input is an error now."""
    rng = np.random.default_rng(2)
    statuses = set()
    for _ in range(120):
        n = 50
        statuses.add(analyse(_frame(ar1(rng, n, 0.9), ar1(rng, n, 0.9)), "x", "y")["status"])
    assert "error" not in statuses, f"a refusal came back as an error: {statuses}"

    assert analyse("no_such_file.csv", "x", "y")["status"] == "error"
    missing = analyse(_frame(rng.normal(size=60), rng.normal(size=60)), "x", "y",
                      order_by="nope")
    assert missing["status"] == "error"


def test_controls_that_cannot_be_fitted_refuse_instead_of_serving_the_crude_number():
    """`multivariate.analyse` refuses in exactly this situation on purpose.
    `timeseries.analyse` reported the crude estimate instead: measured with
    controls=['z'], z = 2x, it returned status="ok",
    statistic=0.4541509807855543, p=7.87e-07 -- BYTE-IDENTICAL to the same call
    with no controls at all, under a header still reading controls=['z'], with
    "UNADJUSTED", "crude" and "collinear" absent from the whole observation.
    Both callers now ask `multivariate.adjustment_refused`."""
    rng = np.random.default_rng(5)
    n = 300
    x = ar1(rng, n, 0.5)
    df = _frame(x, 0.4 * x + ar1(rng, n, 0.5)).assign(z=2 * x)
    bare = analyse(df, "x", "y")
    held = analyse(df, "x", "y", controls=["z"])
    assert bare["status"] == "ok" and bare["statistic"] is not None
    assert held["status"] == "refused"
    assert held["statistic"] is None and held["p_value"] is None and held["ci"] is None
    assert "UNADJUSTED" in held["reason"]
    assert held["crude"]["focal"]["estimate"] == pytest.approx(bare["statistic"])


def test_a_duplicated_control_drops_the_duplicate_rather_than_refusing_the_fit():
    """The condition number ran BEFORE the feature's own VIF and returned first,
    so `focal_vif` was never computed and a design with two identical CONTROLS
    around an ORTHOGONAL feature was refused with "condition number 8.55e+15".
    statsmodels recovers the feature perfectly on the same data."""
    rng = np.random.default_rng(11)
    n = 400
    x = ar1(rng, n, 0.3)
    c1 = ar1(rng, n, 0.3)
    df = _frame(x, 1.5 * x + 0.7 * c1 + rng.normal(size=n)).assign(c1=c1, c2=c1)
    res = analyse(df, "x", "y", controls=["c1", "c2"])
    assert res["status"] == "ok"
    assert res["statistic"] == pytest.approx(1.5, abs=0.3)
    assert (res["adjusted"]["diagnostics"] or {}).get("dropped_collinear") == ["c2"]


def test_the_newey_west_bandwidth_is_not_zero_on_a_persistent_series():
    """MUTANT M12b: forcing the Bartlett lag to 0 degrades Newey-West to White
    standard errors -- the module's entire purpose -- and 102 tests still
    passed. Nothing asserted a bandwidth, a HAC p-value, or that HAC inference
    differs from i.i.d. inference on a persistent series."""
    rng = np.random.default_rng(7)
    n = 400
    x = ar1(rng, n, 0.9)
    df = _frame(x, 0.15 * x + ar1(rng, n, 0.9))
    res = analyse(df, "x", "y")
    assert res["status"] == "ok"
    assert res["se_kind"].startswith("newey_west(L=")
    lag = int(res["se_kind"].split("L=")[1].rstrip(")"))
    assert lag > 0, "the HAC bandwidth collapsed to White standard errors"

    iid = multivariate.analyse(df.drop(columns=["date"]), "x", "y")
    assert res["p_value"] > 10 * iid["p_value"], (
        "the HAC p-value is indistinguishable from the i.i.d. one on AR(0.9) "
        f"data: hac={res['p_value']:.3g} iid={iid['p_value']:.3g}")


def test_a_cointegrating_p_value_says_on_the_flat_contract_that_it_is_nonstandard():
    """The caveat prose already said the t-statistic in a cointegrating
    regression has no t distribution. The one field a caller reads -- and that
    Benjamini-Hochberg pools -- did not."""
    rng = np.random.default_rng(3)
    n = 300
    x = np.cumsum(rng.normal(size=n))
    res = analyse(_frame(x, 0.5 * x + rng.normal(size=n)), "x", "y")
    assert res["temporal_verdict"] == "cointegrated"
    assert res["p_value_kind"].startswith("nonstandard(cointegrating regression)")
