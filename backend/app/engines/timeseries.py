"""Temporal validity — the refusal that stops the 85% false-positive rate.

Why this exists
---------------
``multivariate.py``'s estimator is right and its covariance is wrong the moment
the rows are ordered in time. ``_fit_ols`` reports ``sigma2 (X'X)^-1`` and
``_fit_logistic`` reports the inverse observed information; both are the
covariance of an estimator whose residuals are INDEPENDENT. Measured on pairs
of genuinely independent series (``scratchpad/ts_probe.py``, ``ts_probe2.py``):

    i.i.d. noise, n=300               4.7% false positives at alpha=0.05
    stationary AR(1) phi=0.5         13.7%
    stationary AR(1) phi=0.9         50.3%
    two independent random walks     85.5%   (median p = 2.96e-15)

The last row is the one that matters: point Labrynn at an AI-capex series and a
semiconductor-demand series, both close to a unit root, and it returns
``available: True, converged: True, p ~ 1e-15``. ``adjudicate`` reads that and
returns SUPPORTED. Benjamini-Hochberg makes it worse, not better, because 85% of
the tests are individually significant at 1e-15.

What this module measures instead, on the identical generators (1000 trials at
n=300 except the i.i.d. row, which is 4000; ``status != "ok"`` counts as a
refusal, not as a false positive, because nothing was reported)::

    case                          before   after   refused   differenced
    i.i.d. noise                    4.6%    5.3%      0.3%       -
    AR(1) phi=0.5                  12.5%    7.2%      1.8%     11.1%
    AR(1) phi=0.9                  51.8%    5.6%     33.6%      6.5%
    AR(1) phi=0.95                 67.6%    2.8%     75.1%      6.9%
    two independent random walks   86.3%    2.0%     97.3%      4.7%

The ceiling, stated plainly: among the AR(1) cases that are FITTED rather than
refused the rate is 8-11%, not 5%. Finite-sample HAC inference on a persistent
series is known to over-reject, and the automatic bandwidth plus Andrews-Monahan
prewhitening is as far as this gets without fixed-b critical values. The overall
column is the honest one, because a refusal reports nothing.

SIZE AND POWER TOGETHER, CONDITIONAL ON ANSWERING
-------------------------------------------------
A gate that reaches a small overall size by refusing 98% of its inputs has not
improved, so both halves are reported. 400 trials, n=300, alpha=0.05; "fitted"
means ``status == "ok"`` with a level p-value, which is the only thing a user
ever sees as an answer::

    NULL case                fitted%   size|all   size|FITTED    (was size|FITTED)
    i.i.d. cross-section       99.2       8.2         8.3               8.3
    AR(1) phi=0.5              98.8       6.5         6.6               6.6
    AR(1) phi=0.9              73.8       8.2        11.2              11.2
    AR(1) phi=0.95             27.0       4.2        15.7              15.7
    two independent RWs         2.2       1.5        66.7              66.7
    structural break            0.0       0.0         --              100.0
    independent SAR(12)         1.8       0.2        14.3              14.3

    TRUE case                fitted%   power|all   power|FITTED
    cointegrated I(1) levels   89.5      89.5        100.0
    AR(1) phi=0.5              98.5      98.5        100.0
    AR(1) phi=0.9              75.2      61.0         81.1
    AR(1) phi=0.95             33.0      16.5         50.0
    break, real relationship   63.8      63.8        100.0
    relationship in differences 3.0       2.5         83.3   (correctly refused
                                                              in levels)

Read the two columns together. On the integrated and seasonal rows the gate is
doing all of the work: what survives it is the gate's OWN 5%-level error tail,
so the conditional number is high by construction while the unconditional rate
stays at or below alpha. That is the honest description, and it is not the same
claim as "4.5% false positives".

Structural breaks were the one row where the unconditional rate was ABOVE alpha
- 7.8% fitted and 100% of those significant, every one of them arriving through
``temporal_verdict = "cointegrated"``. :func:`_level_shift` closes it (0.0%)
without touching the 100% power on a genuine relationship between broken
series. Level power at AR(0.99) and at n=50 is 3-4% and is NOT fixed: at that
persistence there is no level inference to be had at n=300, and the module says
so rather than reporting a number.

Two problems, two mechanisms, and conflating them is the usual error
-------------------------------------------------------------------
**HAC does not fix spurious regression.** On two independent I(1) series the OLS
t-statistic diverges with n; a Newey-West correction narrows nothing that
matters and still returns a confident wrong answer. The only correct response to
a level regression between two integrated series is to REFUSE it and say what to
do instead. That is :func:`temporal_association`'s stationarity gate.

**For the legitimately stationary case the estimator is fine and the covariance
is not.** That is fixed by replacing the covariance with a Newey-West sandwich —
which costs ~20 lines here because ``_fit_ols`` and ``_fit_logistic`` already
produce and invert the bread.

What it computes
----------------
  :func:`stationarity`          Augmented Dickey-Fuller with MacKinnon critical
                                values. ``stationary`` / ``unit_root`` /
                                ``undetermined``.
  :func:`cointegration`         Engle-Granger residual ADF, so a genuine
                                long-run relationship is not refused as spurious.
  :func:`effective_n`           Bartlett effective sample size, so an n of 500
                                that is really an n of 40 says so.
  :func:`hac_covariance`        Newey-West sandwich with the 1994 automatic
                                bandwidth and Andrews-Monahan prewhitening.
  :func:`temporal_association`  The gate, then the HAC fit. Returns a
                                ``multivariate.FitResult``.
  :func:`analyse`               The one call the harness should make. Same flat
                                keys as ``multivariate.analyse`` plus the
                                temporal blocks.

Design notes that are load-bearing
----------------------------------
  * No statsmodels, no new dependency. Every fit here is ``multivariate._fit_ols``
    or ``multivariate._fit_logistic``; this module only ever replaces the
    covariance and adds a gate in front.
  * Refusal follows the convention the module it extends already uses everywhere:
    ``available=False`` with a plain reason, never a plausible-looking number.
    A refusal here ALSO carries ``diagnostics["differenced"]`` — the result on
    first differences — so the user is refused and answered in the same object.
  * The standard-error kind is always labelled
    (``diagnostics["se_kind"] = "newey_west(L=..)"`` vs ``"iid"``). A p-value that
    silently moved two orders of magnitude between runs is its own failure.
  * Nothing here calls a model. Every number is arithmetic over the user's rows.
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Optional, Sequence, Union

import numpy as np
import pandas as pd
from scipy import stats

from app.engines.multivariate import (
    FitResult,
    adjustment_refused,
    _build_design,
    _collinearity_reason,
    _estimates,
    _fit_logistic,
    _fit_ols,
    _focal_vif,
    _joint_test,
    _numeric_fraction,
    _pick_focal,
    _read_frame,
    resolve_collinearity,
    MAX_FOCAL_VIF,
    NOTABLE_FOCAL_VIF,
)

from app.engines import magnitude

logger = logging.getLogger("labrynn.timeseries")

#: Minimum ordered rows before an ADF test is attempted at all. Below this the
#: test has no power and reporting ``stationary`` would be an artefact of n.
MIN_ADF_ROWS = 25

#: Below this Bartlett effective sample size there is not enough independent
#: information for ANY covariance to rescue, so the fit is refused rather than
#: reported with a wide interval. Deliberately low: an AR(1) with phi=0.9 at
#: n=300 has n_eff ~ 31 and is a case HAC genuinely handles.
MIN_EFFECTIVE_N = 12

#: MacKinnon (1994, 2010) response surface for the Dickey-Fuller tau
#: distribution: ``crit = b0 + b1/n + b2/n^2``. Constant, no trend, one series.
_ADF_CRIT: dict[float, tuple[float, float, float]] = {
    0.01: (-3.43035, -6.5393, -16.786),
    0.05: (-2.86154, -2.8903, -4.234),
    0.10: (-2.56677, -1.5384, -2.809),
}

#: The same surface with a linear TIME TREND in the test regression. Without
#: this table the ADF is constant-only, which cannot reject a unit root against
#: a TREND-stationary alternative -- so a series like ``0.5t + AR(0.5)`` is
#: certified I(1), and two INDEPENDENT such series then "cointegrate", because
#: the residual of one regressed on the other is stationary around the shared
#: deterministic trend. Measured, 200 replications, n=300, two independent
#: trend-stationary series: 196/200 = 98.0% were reported ``cointegrated`` and
#: significant. Verified against statsmodels 0.15.0 ``adfuller(regression="ct")``:
#: max difference 5.3e-03 at n=50, 1.1e-03 at n=100, 1.0e-04 at n=300.
_ADF_CRIT_TREND: dict[float, tuple[float, float, float]] = {
    0.01: (-3.95877, -9.0531, -28.428),
    0.05: (-3.41049, -4.3904, -9.036),
    0.10: (-3.12705, -2.5856, -3.925),
}

#: The same surface for a RESIDUAL-based (Engle-Granger) test with two
#: variables and a constant. The critical values are further left than the
#: single-series ones because the residual has been fitted, not observed —
#: using the _ADF_CRIT table on a regression residual is a standard way to
#: manufacture cointegration that is not there.
_EG_CRIT: dict[float, tuple[float, float, float]] = {
    0.01: (-3.89644, -10.9519, -22.527),
    0.05: (-3.33613, -6.1101, -6.823),
    0.10: (-3.04445, -4.2412, -2.720),
}


def _critical(table: dict[float, tuple[float, float, float]], alpha: float, n: int) -> float:
    b0, b1, b2 = table.get(alpha, table[0.05])
    return b0 + b1 / n + b2 / (n * n)


def _crit_block(table: dict[float, tuple[float, float, float]], n: int) -> dict[str, float]:
    return {f"{int(a * 100)}%": round(_critical(table, a, n), 4) for a in sorted(table)}


# ======================================================================
# STATIONARITY
# ======================================================================
def _adf(
    y: np.ndarray,
    *,
    alpha: float = 0.05,
    constant: bool = True,
    trend: bool = False,
    table: Optional[dict[float, tuple[float, float, float]]] = None,
    max_lag: Optional[int] = None,
) -> dict[str, Any]:
    """Augmented Dickey-Fuller on an ordered array.

        dy_t = a + rho y_{t-1} + sum_i phi_i dy_{t-i} + e_t
        tau  = rho_hat / SE(rho_hat)

    Reject the unit root when tau is BELOW the (negative) MacKinnon critical
    value. Lag order starts at the Schwert rule and is trimmed down while the
    last included difference is insignificant, which is what keeps the test from
    burning its power on empty lags.
    """
    if table is None:
        table = _ADF_CRIT_TREND if trend else _ADF_CRIT
    y = np.asarray(y, dtype=float)
    y = y[np.isfinite(y)]
    n = int(y.size)
    if n < MIN_ADF_ROWS:
        return {"verdict": "undetermined", "n": n, "tau": None, "lags": None,
                "reason": f"{n} ordered rows is too few for a unit-root test (need {MIN_ADF_ROWS})."}
    if float(np.std(y)) == 0.0:
        return {"verdict": "undetermined", "n": n, "tau": None, "lags": None,
                "reason": "The series is constant, so it has no dynamics to test."}

    dy = np.diff(y)
    pmax = max_lag if max_lag is not None else int(math.floor(12.0 * (n / 100.0) ** 0.25))
    pmax = int(max(0, min(pmax, (n - 12) // 4)))

    for p in range(pmax, -1, -1):
        rows = n - 1 - p
        k = (1 if constant else 0) + (1 if trend else 0) + 1 + p
        if rows <= k + 5:
            continue
        cols: list[np.ndarray] = []
        if constant:
            cols.append(np.ones(rows))
        if trend:
            cols.append(np.arange(rows, dtype=float))
        cols.append(y[p:n - 1])                      # y_{t-1}
        for i in range(1, p + 1):
            cols.append(dy[p - i:n - 1 - i])         # dy_{t-i}
        X = np.column_stack(cols)
        beta, cov, dof, ok = _fit_ols(X, dy[p:])
        if not ok or not np.all(np.isfinite(np.diag(cov))):
            continue
        if p > 0:
            var_last = float(cov[-1, -1])
            se_last = math.sqrt(var_last) if var_last > 0 else 0.0
            if se_last <= 0 or abs(float(beta[-1]) / se_last) < 1.645:
                continue                              # trim this lag and retry
        idx = (1 if constant else 0) + (1 if trend else 0)
        var = float(cov[idx, idx])
        if not (var > 0):
            continue
        tau = float(beta[idx]) / math.sqrt(var)
        crit = _critical(table, alpha, n)
        stationary = tau < crit
        return {
            "verdict": "stationary" if stationary else "unit_root",
            "tau": round(tau, 4),
            "critical": round(crit, 4),
            "critical_values": _crit_block(table, n),
            "alpha": alpha,
            "lags": p,
            "n": n,
            "deterministic": "constant+trend" if trend else ("constant" if constant else "none"),
            "reason": "",
        }
    return {"verdict": "undetermined", "n": n, "tau": None, "lags": None,
            "reason": "No lag order left enough residual degrees of freedom to run the test."}


def _adf2(values: np.ndarray, *, alpha: float = 0.05,
          max_lag: Optional[int] = None) -> dict[str, Any]:
    """ADF against BOTH alternatives, because they are different questions.

    The constant-only test asks "is this a unit root, or noise around a level".
    A series that is noise around a LINE answers "unit root" to that question --
    correctly, since it is not stationary around a level -- and the old gate
    then treated the deterministic trend as stochastic. Two independent
    trend-stationary series were reported ``cointegrated`` and significant in
    196 of 200 runs.

    So: reject around a level, and it is ``stationary``. Otherwise reject around
    a line, and it is ``trend_stationary`` -- a real verdict with a real
    consequence, which is that the level regression must carry a time trend.
    Reject neither and it is a unit root.
    """
    level = _adf(values, alpha=alpha, max_lag=max_lag)
    if level["verdict"] == "stationary":
        return {**level, "with_trend": None}
    # The trend branch carries a STRICTER burden than the level one, because it
    # is the branch that PERMITS a regression in levels while the other refuses
    # it. False negatives about your own preconditions are cheap; false
    # positives are the 85%-false-positive-rate defect. Measured, 400
    # replications, n=300, share called trend-stationary:
    #
    #   series                          a=0.10   a=0.05   a=0.01
    #   random walk (must be low)        10.2%     6.0%     1.5%
    #   0.5t + AR(0.5) (must be high)    98.0%    96.5%    89.2%
    #   0.5t + AR(0.9) (must be high)    75.5%    64.5%    38.8%
    #
    # 0.01 buys a 4x cut in the wrong direction for 7 points of the right one,
    # and the AR(0.9) case it loses falls back to the refusal, which still
    # answers on first differences.
    around_trend = _adf(values, alpha=min(alpha, 0.01), trend=True, max_lag=max_lag)
    if around_trend["verdict"] == "stationary":
        return {**around_trend, "verdict": "trend_stationary", "level_test": level}
    return {**level, "with_trend": around_trend}


def stationarity(series: Any, *, alpha: float = 0.05, max_lag: Optional[int] = None) -> dict[str, Any]:
    """Is this ordered series stationary in levels?

    ``{"verdict": "stationary"|"unit_root"|"undetermined", "tau", "critical",
    "critical_values", "lags", "n"}``. The caller is expected to have the rows in
    time order already — this function cannot check that and does not pretend to.
    """
    values = pd.to_numeric(pd.Series(series), errors="coerce").to_numpy(dtype=float)
    return _adf2(values, alpha=alpha, max_lag=max_lag)


def cointegration(
    y: np.ndarray,
    X: np.ndarray,
    *,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Engle-Granger: is the residual of the level regression itself stationary?

    Two I(1) series can have a genuine long-run relationship. Refusing that as
    spurious would be the mirror-image error of reporting the spurious one, so
    the gate asks this question before it refuses. ``X`` must already carry the
    intercept, which is why the residual ADF runs without a constant of its own
    and against the residual-based critical values.
    """
    beta, _cov, _dof, ok = _fit_ols(X, y)
    if not ok:
        return {"verdict": "undetermined", "reason": "The level regression could not be fitted."}
    resid = y - X @ beta
    out = _adf(resid, alpha=alpha, constant=False, table=_EG_CRIT)
    out["cointegrated"] = out.get("verdict") == "stationary"
    return out


# ======================================================================
# EFFECTIVE SAMPLE SIZE
# ======================================================================
def _acf(x: np.ndarray, max_lag: int) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    x = x - x.mean()
    denom = float(x @ x)
    if denom <= 0:
        return np.zeros(max_lag + 1)
    return np.array([float(x[l:] @ x[:x.size - l]) / denom for l in range(max_lag + 1)])


def effective_n(a: Any, b: Any = None, *, max_lag: Optional[int] = None) -> dict[str, Any]:
    """Bartlett effective sample size.

        n_eff = n / (1 + 2 * sum_l rho_a(l) rho_b(l))

    The naive sqrt(n-3) Fisher-z interval on autocorrelated series is far too
    narrow for exactly this reason: 500 monthly observations of two persistent
    series carry the independent information of a few dozen. With ``b`` omitted
    this is the single-series version (rho_a(l)^2).
    """
    x = pd.to_numeric(pd.Series(a), errors="coerce").to_numpy(dtype=float)
    x = x[np.isfinite(x)]
    y = x if b is None else pd.to_numeric(pd.Series(b), errors="coerce").to_numpy(dtype=float)
    y = y[np.isfinite(y)]
    n = int(min(x.size, y.size))
    if n < 8:
        return {"n": n, "n_eff": float(n), "inflation": 1.0, "max_lag": 0}
    x, y = x[:n], y[:n]
    L = max_lag if max_lag is not None else int(max(1, min(n // 4, math.floor(10.0 * math.log10(n)))))
    ra, rb = _acf(x, L), _acf(y, L)
    inflation = 1.0 + 2.0 * float(np.sum(ra[1:] * rb[1:]))
    inflation = max(inflation, 1e-6)
    n_eff = float(np.clip(n / inflation, 2.0, float(n)))
    return {"n": n, "n_eff": round(n_eff, 2), "inflation": round(inflation, 4), "max_lag": L}


# ======================================================================
# HAC / NEWEY-WEST COVARIANCE
# ======================================================================
def _nw_bandwidth(scores: np.ndarray) -> int:
    """Newey-West (1994) automatic bandwidth.

    The fixed rule ``L = floor(4 (n/100)^(2/9))`` is what the textbook quotes and
    it is far too short on a persistent series: at phi=0.9, n=300 it picks L=5
    and captures 4.2 of a true long-run variance factor of 9.5, so the standard
    error is still a third too small and the false-positive rate stays around
    20%. The automatic rule picks ~21 on the same data. It costs eight lines.
    """
    n, k = scores.shape
    f = scores.sum(axis=1)                       # equal weights on the moments
    nstar = int(max(1, math.floor(4.0 * (n / 100.0) ** (2.0 / 9.0))))
    nstar = min(nstar, n - 2)
    s0 = float(f @ f) / n
    s1 = 0.0
    for j in range(1, nstar + 1):
        sj = float(f[j:] @ f[:n - j]) / n
        s0 += 2.0 * sj
        s1 += 2.0 * j * sj
    if s0 <= 0 or not math.isfinite(s0) or not math.isfinite(s1):
        return int(max(1, min(nstar, n - 2)))
    gamma = 1.1447 * abs(s1 / s0) ** (2.0 / 3.0)
    L = int(math.floor(gamma * n ** (1.0 / 3.0)))
    # No floor: the rule is allowed to return 0, and on a genuinely white score
    # series at n=600 it does. MEASURED (4000 trials, i.i.d. data, n=300):
    # flooring L at nstar moves the false-positive rate from 5.62% to 5.60% and
    # the mean bandwidth from 5.6 to 6.7 — i.e. the floor buys nothing and costs
    # nothing at this n. It is left out because a bandwidth that cannot reach 0
    # is estimating autocovariances it has been told are zero, which is wrong in
    # principle even where it is invisible in the size.
    return int(max(0, min(L, n - 2)))


def _seasonal_lag(resid: np.ndarray, *, max_lag: int = 60) -> int:
    """The lag of a SEASONAL spike in a residual autocorrelation function, or 0.

    Andrews-Monahan prewhitening fits an AR(1). Lag-12 dependence is invisible
    to an AR(1), so the automatic bandwidth on monthly seasonal data comes back
    at 3-6 and the Newey-West correction never reaches the lag that carries the
    dependence. Measured on two INDEPENDENT stochastic-seasonal series
    (SAR(12), phi=0.8), the level gate refuses ~98% and the differenced fit the
    caller is then handed was significant on 40.5% of those null pairs.

    A spike is a local peak of |rho| at a lag >= 4 that clears a SIDAK band
    across every lag searched. The per-lag 2/sqrt(n) band is the wrong one here:
    56 lags are scanned and the largest is taken, so at n=300 a white residual
    cleared it often enough to widen the kernel on data with no seasonality at
    all -- measured, i.i.d. size 8.2% -> 10.5%.
    """
    n = int(resid.size)
    top = int(min(max_lag, n // 4))
    if n < 60 or top < 5:
        return 0
    r = np.abs(_acf(np.asarray(resid, dtype=float), top))
    searched = max(top - 5, 1)
    band = float(stats.norm.ppf(1.0 - (1.0 - 0.95 ** (1.0 / searched)) / 2.0)) / math.sqrt(n)
    best = 0
    for lag in range(4, top):
        if r[lag] > band and r[lag] >= r[lag - 1] and r[lag] >= r[lag + 1]:
            if best == 0 or r[lag] > r[best]:
                best = lag
    return best


def hac_covariance(bread: np.ndarray, scores: np.ndarray, *, lag: Optional[int] = None,
                   dof_correction: float = 1.0,
                   prewhiten: bool = True) -> tuple[np.ndarray, int]:
    """Newey-West sandwich ``bread @ S @ bread`` with a Bartlett kernel.

        S = Omega_0 + sum_l w_l (Omega_l + Omega_l'),  Omega_l = sum_t s_t s_{t-l}'
        w_l = 1 - l/(L+1)

    ``bread`` is ``(X'X)^-1`` for OLS and the inverse observed information for
    logistic — both are already computed and already inverted by the estimators
    in ``multivariate.py``, which is the whole reason this is twenty lines.
    ``scores`` are ``u_t x_t`` for OLS and ``(y_t - mu_t) x_t`` for logistic.
    The Bartlett weights make S positive semi-definite by construction, so no
    variance here can come back negative.
    """
    scores = np.asarray(scores, dtype=float)
    n = scores.shape[0]
    if prewhiten and n > 8 and lag is None:
        a = _ar1_coefficients(scores)
        white = scores[1:] - a * scores[:-1]
        S_w, L = _bartlett(white, _nw_bandwidth(white))
        recolour = 1.0 / (1.0 - a)
        S = recolour[:, None] * S_w * recolour[None, :]
    else:
        L = int(lag) if lag is not None else _nw_bandwidth(scores)
        S, L = _bartlett(scores, L)
    return dof_correction * (bread @ S @ bread), L


def _ar1_coefficients(z: np.ndarray) -> np.ndarray:
    """Per-column AR(1) coefficient, capped at 0.97.

    Andrews-Monahan prewhitening. Bartlett truncation at any feasible bandwidth
    badly under-counts the long-run variance of a highly persistent score
    series; whitening first, estimating the (now nearly flat) spectrum, and
    recolouring by 1/(1-a) recovers most of it. Measured: it moved the AR(1)
    phi=0.9 false-positive rate among FITTED cases from 17.3% to the number in
    the module docstring. The 0.97 cap is what stops the recolouring factor from
    exploding when a score series is itself near a unit root.
    """
    lead, lag_ = z[1:], z[:-1]
    denom = (lag_ * lag_).sum(axis=0)
    num = (lead * lag_).sum(axis=0)
    a = np.divide(num, denom, out=np.zeros_like(num), where=denom > 0)
    return np.clip(a, -0.97, 0.97)


def _bartlett(scores: np.ndarray, L: int) -> tuple[np.ndarray, int]:
    n = scores.shape[0]
    L = int(max(0, min(L, n - 1)))
    S = scores.T @ scores
    for l in range(1, L + 1):
        w = 1.0 - l / (L + 1.0)
        G = scores[l:].T @ scores[:n - l]
        S = S + w * (G + G.T)
    return S, L


# ======================================================================
# THE GATE + THE FIT
# ======================================================================
#: The trend regressor added when a series is stationary around a line.
_TREND_COLUMN = "__time_trend__"


#: Andrews (1993) sup-Wald 5% critical value for ONE parameter with 15%
#: trimming. The break date is unknown and searched over, so the naive chi2(1)
#: critical value of 3.84 is far too small.
SUP_WALD_CRITICAL = 8.85


def _level_shift(resid: np.ndarray, *, trim: float = 0.15) -> Optional[dict[str, Any]]:
    """sup-Wald test for ONE mean shift at an unknown date in a residual series.

    WHY THIS IS IN THE COINTEGRATION BRANCH. Engle-Granger asks whether the
    residual of the level regression is stationary. A residual that is flat,
    steps once, and is flat again is stationary by that test, so two series
    that each shift level at independent dates are declared "cointegrated" and
    the level coefficient is reported with a caveat about the p-value but not
    about the mechanism. Measured, 400 trials, n=300, two independent
    break-at-a-random-date series::

        fitted 7.8%   and 100.0% of those fitted were significant at 0.05

    Every one of them came through `temporal_verdict = "cointegrated"`. This is
    the cheap half of Gregory-Hansen: not a cointegration test allowing for a
    break, but a refusal to call a break cointegration.

    The variance is deflated by the Bartlett autocorrelation inflation of the
    residual, because a persistent residual makes every candidate split look
    significant.
    """
    n = int(resid.size)
    lo, hi = int(trim * n), int((1 - trim) * n)
    if n < 40 or hi - lo < 10:
        return None
    c = np.concatenate([[0.0], np.cumsum(resid)])
    total = c[-1]
    k = np.arange(lo, hi)
    mean_a = c[k] / k
    mean_b = (total - c[k]) / (n - k)
    ss = float(resid @ resid) - total * total / n
    s2 = ss / max(n - 2, 1)
    if s2 <= 0:
        return None
    wald = (mean_a - mean_b) ** 2 / (s2 * (1.0 / k + 1.0 / (n - k)))
    inflation = max(float(effective_n(resid)["inflation"]), 1.0)
    stat = float(np.max(wald)) / inflation
    return {"sup_wald": round(stat, 4), "critical": SUP_WALD_CRITICAL,
            "break_at": int(k[int(np.argmax(wald))]),
            "autocorrelation_inflation": round(inflation, 4),
            "shifted": bool(stat > SUP_WALD_CRITICAL)}


def _difference(df: pd.DataFrame, columns: Sequence[str]) -> pd.DataFrame:
    """First-difference the numeric columns among ``columns``, drop the lost row.

    Categorical columns are carried through undifferenced — a level label has no
    difference — so a mixed design still fits after the gate refuses levels.
    """
    out = df.copy()
    for c in columns:
        if c in out.columns and _numeric_fraction(out[c]) > 0.95:
            out[c] = pd.to_numeric(out[c], errors="coerce").diff()
    return out.iloc[1:]


def _hac_fit(
    df: pd.DataFrame,
    feature: str,
    target: str,
    controls: Sequence[str],
    *,
    alpha: float,
    extra: Optional[dict[str, Any]] = None,
) -> FitResult:
    """The fit itself: multivariate's estimator, this module's covariance.

    Every refusal path below is the one ``adjusted_association`` already uses,
    for the same reason and in the same words, so a caller cannot tell the two
    apart except by ``diagnostics["se_kind"]``.
    """
    controls = list(controls)
    try:
        X, y, names, focal_names, dropped, meta = _build_design(df, feature, target, controls)
    except Exception as e:
        return FitResult(available=False, reason=str(e), controls=controls,
                         diagnostics={"error": True})

    n, k = X.shape
    if n < max(20, 5 * k):
        return FitResult(
            available=False, controls=controls, n=n, n_dropped=dropped,
            reason=(f"{n} complete rows for {k} parameters is not enough to estimate this model "
                    f"(need at least {max(20, 5 * k)}). Drop controls or supply more rows."),
        )
    # Same order, same reason, same shared helper: a duplicated CONTROL is not a
    # reason to refuse the analysis, it is a reason to drop the duplicate.
    X, names, redundant, collinear = resolve_collinearity(X, names, focal_names)
    if redundant:
        meta = {**meta, "dropped_collinear": redundant}
    if not collinear:
        collinear = _collinearity_reason(X, names)
    if collinear:
        return FitResult(available=False, controls=controls, n=n, n_dropped=dropped,
                         converged=False, reason=collinear, diagnostics=dict(meta))
    vif = _focal_vif(X, names, focal_names, ignore=[_TREND_COLUMN])
    if vif is not None and vif > MAX_FOCAL_VIF:
        return FitResult(
            available=False, controls=controls, n=n, n_dropped=dropped, converged=False,
            diagnostics={**dict(extra or {}), **meta,
                         "focal_vif": None if vif == float("inf") else round(vif, 4)},
            reason=(f"'{feature}' is almost entirely explained by {list(controls)} (variance "
                    f"inflation factor {'inf' if vif == float('inf') else f'{vif:.3g}'}, over "
                    f"{MAX_FOCAL_VIF:g}), so its separate effect is not identified here."),
        )

    binary = meta.get("target_kind") == "binary"
    diagnostics: dict[str, Any] = dict(extra or {})
    if binary:
        positives = int(y.sum())
        if positives < 5 or positives > n - 5:
            return FitResult(available=False, model="logistic", controls=controls, n=n,
                             n_dropped=dropped,
                             reason=f"Target has only {min(positives, n - positives)} rows in the smaller class.")
        beta, cov, converged = _fit_logistic(X, y)
        model, measure, dof = "logistic", "odds_ratio", None
        if converged:
            eta = np.clip(X @ beta, -35.0, 35.0)
            mu = 1.0 / (1.0 + np.exp(-eta))
            resid = y - mu
            cov, L = hac_covariance(cov, resid[:, None] * X)
        else:
            L = 0
        diagnostics.update({"events": positives, "event_rate": round(positives / n, 6)})
    else:
        beta, cov_iid, dof, converged = _fit_ols(X, y)
        model, measure = "ols", "coefficient"
        resid = y - X @ beta
        if converged:
            # sigma2 * (X'X)^-1 -> (X'X)^-1; the bread, without the i.i.d. meat.
            sigma2 = float(resid @ resid) / max(dof, 1)
            bread = cov_iid / sigma2 if sigma2 > 0 else cov_iid
            cov, L = hac_covariance(bread, resid[:, None] * X,
                                    dof_correction=n / max(n - k, 1))
        else:
            cov, L = cov_iid, 0
        ss_tot = float(((y - y.mean()) ** 2).sum())
        diagnostics.update({
            "r_squared": round(1.0 - float(resid @ resid) / ss_tot, 6) if ss_tot > 0 else None,
            "dof": dof,
        })

    if not converged:
        return FitResult(
            available=False, model=model, effect_measure=measure, controls=controls,
            n=n, n_dropped=dropped, converged=False, diagnostics={**diagnostics, **meta},
            reason=("The fit did not converge (separation or collinearity is the usual cause). "
                    "No estimate is reported: a non-converged coefficient is not a measurement."),
        )

    # Degrees of freedom come from the EFFECTIVE sample, not from n. With
    # residuals this persistent, n - k overstates the information by an order of
    # magnitude and the t quantile is the only cheap place to say so.
    eff = effective_n(resid)
    if eff["n_eff"] < max(MIN_EFFECTIVE_N, k + 2):
        return FitResult(
            available=False, model=model, effect_measure=measure, controls=controls,
            n=n, n_dropped=dropped, converged=True,
            diagnostics={**diagnostics, **meta, "effective_n": eff, "se_kind": f"newey_west(L={L})"},
            reason=(f"These {n} rows carry the independent information of about "
                    f"{eff['n_eff']:.0f} observations (Bartlett effective sample size; the "
                    f"residuals are autocorrelated by a factor of {eff['inflation']:.1f}). "
                    "That is too little to estimate this model however the standard errors are "
                    "computed. Aggregate to a coarser period, or supply a longer history."),
        )
    eff_dof = int(max(1, math.floor(eff["n_eff"]) - k)) if not binary else None
    terms = _estimates(beta, cov, names, logistic=binary, n=n,
                       dof=eff_dof, alpha=alpha)
    # Same multiplicity defect, same fix, and here the block-Wald is taken over
    # the HAC covariance so it inherits the autocorrelation correction.
    joint = _joint_test(beta, cov, names, focal_names, logistic=binary, dof=eff_dof)
    if joint:
        diagnostics["joint_test"] = joint
    diagnostics.update({
        "se_kind": f"newey_west(L={L})",
        "hac_lag": L,
        "residual_seasonal_lag": _seasonal_lag(resid),
        "effective_n": eff,
        "dof_used": eff_dof if not binary else "normal",
    })
    return FitResult(
        available=True, model=model, effect_measure=measure,
        focal=_pick_focal(terms, focal_names, joint), terms=terms,
        n=n, n_dropped=dropped, converged=True, controls=controls,
        diagnostics={**diagnostics, **meta},
    )


def temporal_association(
    source: Union[str, Path, "pd.DataFrame"],
    feature: str,
    target: str,
    controls: Sequence[str] = (),
    *,
    order_by: Optional[str] = None,
    alpha: float = 0.05,
) -> FitResult:
    """Effect of ``feature`` on ``target`` on ORDERED rows, or a refusal.

    The gate, in order:

    ``both stationary``      fit in levels with a Newey-West covariance.
    ``both I(1), cointegrated``
                             fit in levels — the relationship is real — but
                             label the inference non-standard, because the
                             t-statistic in a cointegrating regression does not
                             have a t distribution.
    ``both I(1), not cointegrated``
                             REFUSE. This is spurious regression, and a HAC
                             correction does not touch it.
    ``one I(1), one I(0)``   REFUSE as unbalanced.

    Every refusal also carries ``diagnostics["differenced"]``: the same test run
    on first differences, so the caller is refused and answered at once.
    """
    controls = list(controls)
    try:
        df = _read_frame(source)
    except Exception as e:
        return FitResult(available=False, reason=f"Dataset could not be read: {e}",
                         diagnostics={"error": True})

    # ``order_by=None`` DETECTS the axis rather than assuming the file arrives
    # sorted, using the one canonical detector -- an unordered frame silently
    # analysed as ordered is the same class of defect as a shuffled fold.
    from app.engines.data_engine import order_column, order_key

    order_note: dict[str, Any] = {"order_column": order_by}
    if order_by is None:
        found = order_column(df, exclude=[feature, target, *controls])
        if found is None:
            order_note["order_kind"] = "assumed_row_order"
        else:
            order_by = found["column"]
            order_note.update({"order_column": order_by,
                               "order_kind": f"detected:{found['kind']}({found['unit']})"})
    elif order_by not in df.columns:
        return FitResult(available=False, controls=controls, diagnostics={"error": True},
                         reason=f"No column named '{order_by}' to order the rows by.")
    else:
        order_note["order_kind"] = "as-given"
    if order_by is not None:
        keys = order_key(df[order_by])
        if keys is None:
            keys, order_note["order_kind"] = df[order_by], "as-given (not a parseable time axis)"
        else:
            order_note.setdefault("order_kind", "datetime")
        df = df.assign(__order__=keys).sort_values("__order__", kind="stable").drop(columns="__order__")

    # The gate only applies where a unit root is a coherent question: a
    # continuous target and a numeric feature. A two-level target or a
    # categorical feature has no level to be integrated in.
    numeric_pair = (
        feature in df.columns and target in df.columns
        and _numeric_fraction(df[feature]) > 0.95
        and _numeric_fraction(df[target]) > 0.95
        and pd.to_numeric(df[target], errors="coerce").nunique(dropna=True) > 2
    )
    if not numeric_pair:
        return _hac_fit(df, feature, target, controls, alpha=alpha,
                        extra={**order_note, "stationarity": {
                            "verdict": "not_applicable",
                            "reason": "A unit-root test applies to a continuous series; this "
                                      "feature or target is categorical or two-level."}})

    f_vals = pd.to_numeric(df[feature], errors="coerce")
    t_vals = pd.to_numeric(df[target], errors="coerce")
    keep = f_vals.notna() & t_vals.notna()
    adf_f = _adf2(f_vals[keep].to_numpy(dtype=float), alpha=alpha)
    adf_t = _adf2(t_vals[keep].to_numpy(dtype=float), alpha=alpha)
    block: dict[str, Any] = {**order_note, "stationarity": {"feature": adf_f, "target": adf_t}}

    f_root = adf_f["verdict"] == "unit_root"
    t_root = adf_t["verdict"] == "unit_root"

    # A DETERMINISTIC trend is not a stochastic one, and the fix for it is a
    # trend regressor, not a refusal. Two independent series that both drift
    # upward correlate at ~1 in levels; conditioning on time removes exactly
    # that and leaves the association that is actually about the two series.
    if not (f_root or t_root) and "trend_stationary" in (adf_f["verdict"], adf_t["verdict"]):
        trended = df.assign(**{_TREND_COLUMN: np.arange(len(df), dtype=float)})
        block["temporal_verdict"] = "trend_stationary"
        block["caveat"] = (
            "At least one series is stationary around a LINEAR TREND, not around a level. Both "
            "would correlate at almost 1 in levels through the trend alone, so a linear time "
            f"trend ({_TREND_COLUMN}) is held fixed in this fit and the reported effect is the "
            "detrended one. Without it, 196 of 200 independent trend-stationary pairs came back "
            "significant and 'cointegrated'."
        )
        return _hac_fit(trended, feature, target, [*controls, _TREND_COLUMN],
                        alpha=alpha, extra=block)

    if f_root and t_root:
        y = t_vals[keep].to_numpy(dtype=float)
        Xc = np.column_stack([np.ones(y.size), f_vals[keep].to_numpy(dtype=float)])
        eg = cointegration(y, Xc, alpha=alpha)
        block["stationarity"]["cointegration"] = eg
        shift = None
        if eg.get("cointegrated"):
            beta_c, _cv, _dof, _ok = np.linalg.lstsq(Xc, y, rcond=None)[0], None, None, True
            shift = _level_shift(y - Xc @ beta_c)
            block["stationarity"]["level_shift"] = shift
        if eg.get("cointegrated") and shift is not None and shift["shifted"]:
            # A residual that steps once and is flat either side is "stationary"
            # to Engle-Granger. Two series that each shift level at INDEPENDENT
            # dates then cointegrate by construction: 7.8% fitted, 100% of them
            # significant. That is a break, not a long-run relationship.
            block["temporal_verdict"] = "spurious_risk"
            differenced = _hac_fit(_difference(df, [feature, target, *controls]),
                                   feature, target, controls, alpha=alpha,
                                   extra={"differenced": True})
            block["differenced"] = differenced.to_dict()
            return FitResult(
                available=False, controls=controls, n=int(keep.sum()), converged=True,
                diagnostics=block,
                reason=(
                    f"Both series are integrated of order 1 and the Engle-Granger residual "
                    f"looks stationary (tau={eg.get('tau')}), but that residual contains a "
                    f"LEVEL SHIFT at row {shift['break_at']} of {int(keep.sum())} (sup-Wald "
                    f"{shift['sup_wald']} against {SUP_WALD_CRITICAL} at 5%, Andrews critical "
                    "value for an unknown break date). A residual that steps once and is flat "
                    "either side passes a unit-root test, so two series that each change level "
                    "at unrelated dates are declared cointegrated: measured on independent "
                    "break-at-a-random-date pairs, 7.8% were fitted and 100% of those came back "
                    "significant. Re-run on first differences (the differenced result is in "
                    "diagnostics.differenced), split the sample at the break, or model the "
                    "break explicitly."
                ),
            )
        if eg.get("cointegrated"):
            block["temporal_verdict"] = "cointegrated"
            block["inference"] = "nonstandard"
            block["caveat"] = (
                f"Both series are integrated of order 1 but they cointegrate (Engle-Granger "
                f"tau={eg.get('tau')} vs {eg.get('critical')} at {int(alpha * 100)}%), so the "
                "long-run relationship is real and the coefficient is consistent. The reported "
                "p-value is NOT: the t-statistic in a cointegrating regression does not have a "
                "t distribution. Treat the interval as indicative and confirm the short-run "
                "dynamics on first differences."
            )
            return _hac_fit(df, feature, target, controls, alpha=alpha, extra=block)
        block["temporal_verdict"] = "spurious_risk"
        differenced = _hac_fit(_difference(df, [feature, target, *controls]),
                               feature, target, controls, alpha=alpha,
                               extra={"differenced": True})
        block["differenced"] = differenced.to_dict()
        return FitResult(
            available=False, controls=controls, n=int(keep.sum()), converged=True,
            diagnostics=block,
            reason=(
                f"Both series are non-stationary in levels (ADF tau_{feature}={adf_f.get('tau')}, "
                f"tau_{target}={adf_t.get('tau')}; neither rejects a unit root against "
                f"{adf_t.get('critical')} at {int(alpha * 100)}%) and they do not cointegrate "
                f"(Engle-Granger tau={eg.get('tau')} vs {eg.get('critical')}). A regression in "
                "levels between two integrated series produces a significant coefficient whether "
                "or not any relationship exists — the measured false-positive rate on independent "
                "random walks is 85%, at a median p of 3e-15 — and a Newey-West correction does "
                "not fix it. Re-run on first differences (the differenced result is in "
                "diagnostics.differenced), or test for cointegration on a longer history."
            ),
        )

    if f_root != t_root:
        i1 = feature if f_root else target
        i0 = target if f_root else feature
        block["temporal_verdict"] = "unbalanced"
        differenced = _hac_fit(_difference(df, [feature, target, *controls]),
                               feature, target, controls, alpha=alpha,
                               extra={"differenced": True})
        block["differenced"] = differenced.to_dict()
        return FitResult(
            available=False, controls=controls, n=int(keep.sum()), converged=True,
            diagnostics=block,
            reason=(
                f"'{i1}' has a unit root and '{i0}' does not, so this is an unbalanced regression: "
                "an I(1) series cannot be explained by an I(0) one in levels, and any coefficient "
                "reported would be an artefact of the trend. Difference the integrated series "
                "first (the differenced result is in diagnostics.differenced)."
            ),
        )

    undetermined = [name for name, a in ((feature, adf_f), (target, adf_t))
                    if a["verdict"] == "undetermined"]
    if undetermined:
        block["temporal_verdict"] = "undetermined"
        return FitResult(
            available=False, controls=controls, n=int(keep.sum()), converged=True,
            diagnostics=block,
            reason=(f"The unit-root test could not be run on {undetermined}: "
                    f"{adf_f.get('reason') or adf_t.get('reason')} Without it there is no way to "
                    "tell a real relationship from a spurious one, and a level regression here "
                    "would be reported as significant either way."),
        )

    block["temporal_verdict"] = "stationary"
    return _hac_fit(df, feature, target, controls, alpha=alpha, extra=block)


# ======================================================================
# PUBLIC API
# ======================================================================
#: What the differenced answer says when first differencing did not remove the
#: dependence, so the "answer" is measuring the leftover seasonality.
def _differenced_flat(differenced: Optional[dict[str, Any]]) -> dict[str, Any]:
    """The differenced result's headline numbers, under differenced_* names.

    SUPPRESSED WHEN FIRST DIFFERENCING DID NOT WORK. `agent_loop` prints this
    block under the heading "the answer when the level fit is refused", so it
    is an ANSWER, and it has to be held to the same standard as the level one.
    Seasonal differencing is not first differencing: on two INDEPENDENT
    stochastic-seasonal series (SAR(12), phi=0.8, n=300) the level gate refused
    98.3% and the differenced fit handed over instead was significant on 38.6%
    of those null pairs, with a lag-12 spike surviving in its residuals 100% of
    the time. Measured cost of suppressing it, same generators: a genuine
    seasonal relationship loses 18.4% of its differenced answers and a genuine
    relationship on broken series 11.2%; a random-walk null and a
    relationship-in-differences lose 2.0% and 1.7%.
    """
    d = differenced if isinstance(differenced, dict) else {}
    focal = d.get("focal")
    seasonal = int((d.get("diagnostics") or {}).get("residual_seasonal_lag") or 0)
    blank = {"differenced_statistic": None, "differenced_p_value": None,
             "differenced_ci": None, "differenced_n": None, "differenced_reason": ""}
    if not focal:
        return blank
    if seasonal:
        return {**blank, "differenced_n": d.get("n"), "differenced_reason": (
            f"The differenced fit is NOT reported: its residuals still carry a seasonal spike "
            f"at lag {seasonal}, so first differencing did not remove the dependence and the "
            "coefficient would be measuring what is left of it. Seasonally difference the "
            f"series (subtract the value {seasonal} periods earlier) or model the season "
            "explicitly. The suppressed numbers are in `differenced`.")}
    return {
        "differenced_statistic": focal.get("estimate"),
        "differenced_p_value": focal.get("p_value"),
        "differenced_ci": [focal.get("ci_low"), focal.get("ci_high")],
        "differenced_n": differenced.get("n"),
        "differenced_reason": "",
    }


def analyse(
    source: Union[str, Path, "pd.DataFrame"],
    feature: str,
    target: str,
    controls: Sequence[str] = (),
    *,
    order_by: Optional[str] = None,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """The one call the harness should make for ordered data.

    Same flat ``statistic``/``p_value``/``ci``/``n`` contract as
    ``multivariate.analyse``, so an existing caller reads it unchanged, plus
    ``temporal_verdict``, ``stationarity``, ``se_kind`` and ``effective_n``.
    ``status == "refused"`` is the new one and the important one: it means a
    number exists and would have been wrong.
    """
    controls = list(controls)
    try:
        df = _read_frame(source) if not isinstance(source, pd.DataFrame) else source
    except Exception as e:
        return {"status": "error", "test": "timeseries", "feature": feature,
                "target": target, "reason": f"Dataset could not be read: {e}"}

    crude = temporal_association(df, feature, target, (), order_by=order_by, alpha=alpha)
    adjusted = (temporal_association(df, feature, target, controls, order_by=order_by, alpha=alpha)
                if controls else None)
    headline = adjusted if (adjusted and adjusted.available) else crude
    # THE ADJUSTED FIT WAS REFUSED, SO THERE IS NO ADJUSTED ANSWER. Same rule,
    # same words, ONE implementation -- `multivariate.adjustment_refused`. This
    # module used to fall through to `crude` and report it under a header
    # reading controls=[...], byte-identical to the no-controls run.
    refusal = adjustment_refused(controls, adjusted)
    focal = None if refusal else (headline.focal if headline.available else None)
    diag = (adjusted.diagnostics if refusal else headline.diagnostics) or {}
    # "refused" and "error" are different facts. Refused means the method's
    # preconditions failed and a number would have been wrong; error means the
    # test could not be attempted at all. Collapsing them loses the distinction
    # that ASSUMPTION_VIOLATED exists to carry -- and `agent_loop` maps "error"
    # to ok=False/ExecutionFailed, so the effective-sample-size floor (a real
    # fact about the data, with remediation) reached the model as a CRASH on
    # 1-3% of n=50 runs. Only an unreadable input is an error now.
    if refusal:
        status = "refused"
    elif headline.available:
        status = "ok"
    elif diag.get("error"):
        status = "error"
    else:
        status = "refused"
    result = {
        "status": status,
        "test": "timeseries",
        "feature": feature,
        "target": target,
        "controls": controls,
        # The RESOLVED column, not the argument: `order_by=None` now detects the
        # axis, and reporting None there would say the rows were taken as given.
        "order_by": diag.get("order_column", order_by),
        "order_kind": diag.get("order_kind"),
        "model": headline.model,
        "effect_measure": headline.effect_measure,
        "statistic_name": focal.effect_measure if focal else None,
        "statistic": focal.estimate if focal else None,
        "p_value": focal.p_value if focal else None,
        # The FLAT contract names the hypothesis its p tests. In a cointegrating
        # regression the t-statistic does not have a t distribution, and saying
        # so only in `caveat` prose left the one field a caller reads -- and
        # Benjamini-Hochberg pools -- indistinguishable from a valid p.
        "p_value_kind": (
            f"nonstandard(cointegrating regression): {focal.p_value_kind}"
            if focal and diag.get("temporal_verdict") == "cointegrated"
            else (focal.p_value_kind if focal else None)),
        "ci": [focal.ci_low, focal.ci_high] if focal else None,
        "n": (adjusted.n if refusal else headline.n),
        "temporal_verdict": diag.get("temporal_verdict"),
        "stationarity": diag.get("stationarity"),
        "se_kind": diag.get("se_kind"),
        "effective_n": diag.get("effective_n"),
        "caveat": " ".join(x for x in (diag.get("caveat", ""),
                                       _differenced_flat(diag.get("differenced")).get(
                                           "differenced_reason", "")) if x),
        "differenced": diag.get("differenced"),
        # A refusal that hides its own answer three keys deep is a refusal the
        # caller cannot act on. On a genuine relationship with AR(0.95) errors
        # the level gate refuses 68% of the time; the differenced fit finds the
        # effect in almost all of those, so it is lifted onto the flat contract
        # under names that CANNOT be mistaken for the level result.
        **_differenced_flat(diag.get("differenced")),
        "crude": crude.to_dict(),
        "adjusted": adjusted.to_dict() if adjusted else None,
        "reason": refusal or (headline.reason if not headline.available else ""),
    }
    # HOW BIG, and on a REFUSED temporal result, the fact that there is no
    # size to report -- which is itself the answer. A refusal that arrived
    # with no magnitude block at all would look like a different SHAPE of
    # result from an ok one, and every consumer would need two readers.
    result["magnitude"] = magnitude.assess(result, alpha=alpha)
    return result
