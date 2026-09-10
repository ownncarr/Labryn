"""Lead-lag and precedence: "does it predict, or merely reflect?"

Known-answer cases throughout. The one that matters for the product is
:func:`test_guard_reflection_is_a_clean_answer_not_a_failure` — an engine that
can only report discoveries is a correlation printer with better manners.
"""
import numpy as np
import pandas as pd

from app.engines.leadlag import (
    BIDIRECTIONAL,
    NO_PRECEDENCE,
    PREDICTS,
    REFLECTS,
    analyse,
    cross_correlation,
    precedence,
)


def ar1(rng, n, phi):
    e = rng.standard_normal(n)
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return x


def lagged(rng, n=500, lag=3, beta=0.8, noise=0.3):
    """b_t = beta * a_{t-lag} + noise. Truth: a leads b by `lag`, positively."""
    a = rng.standard_normal(n)
    b = np.concatenate([rng.standard_normal(lag) * noise, beta * a[:-lag]])
    b = b + rng.standard_normal(n) * noise
    return pd.DataFrame({"a": a, "b": b})


# ======================================================================
# CROSS-CORRELATION — the profile and the bands
# ======================================================================
def test_known_answer_the_peak_lands_on_the_true_lag_with_the_true_sign():
    out = cross_correlation(lagged(np.random.default_rng(1), lag=3, beta=0.8), "a", "b", max_lag=8)
    assert out["available"] is True
    assert out["peak_lag"] == 3
    assert out["peak_rho"] > 0.7
    assert out["verdict"] == "A_LEADS_B"


def test_known_answer_a_negative_relationship_keeps_its_sign():
    out = cross_correlation(lagged(np.random.default_rng(2), lag=2, beta=-0.8), "a", "b", max_lag=8)
    assert out["peak_lag"] == 2
    assert out["peak_rho"] < -0.7


def test_the_sign_convention_is_stated_in_the_result():
    """A lead-lag result whose sign convention lives only in a docstring is one
    refactor away from being read backwards."""
    out = cross_correlation(lagged(np.random.default_rng(3)), "a", "b", max_lag=6)
    assert out["convention"] == "rho_k = corr(a_t, b_{t+k}); positive k means a leads b"


def test_guard_the_band_uses_the_effective_sample_not_n():
    """On persistent series the naive z/sqrt(n) band is far too narrow and every
    lag looks significant. Removing the Bartlett correction collapses the band
    onto the naive one."""
    rng = np.random.default_rng(4)
    n = 400
    df = pd.DataFrame({"a": ar1(rng, n, 0.9), "b": ar1(rng, n, 0.9)})
    out = cross_correlation(df, "a", "b", max_lag=10)
    if out["available"]:
        assert out["band"] > out["naive_band"] * 2
        assert out["effective_n"]["n_eff"] < n / 3


def test_independent_persistent_series_are_not_called_a_lead():
    """The size check for the profile: two independent AR(1)s must not produce
    a directional verdict."""
    hits = 0
    for s in range(30):
        rng = np.random.default_rng(500 + s)
        df = pd.DataFrame({"a": ar1(rng, 400, 0.6), "b": ar1(rng, 400, 0.6)})
        out = cross_correlation(df, "a", "b", max_lag=8)
        if out.get("available") and out["verdict"] in ("A_LEADS_B", "B_LEADS_A"):
            hits += 1
    assert hits <= 4, f"{hits}/30 independent pairs reported a lead"


# ======================================================================
# THE STATIONARITY GATE — shared with timeseries.py
# ======================================================================
def test_guard_integrated_series_are_refused_not_silently_differenced():
    """Differencing behind the user's back changes the question without saying
    so. Refuse, explain, and attach the differenced answer."""
    rng = np.random.default_rng(5)
    df = pd.DataFrame({"a": np.cumsum(rng.standard_normal(400)),
                       "b": np.cumsum(rng.standard_normal(400))})
    out = cross_correlation(df, "a", "b", max_lag=8)
    assert out["available"] is False
    assert out["verdict"] == "ASSUMPTION_VIOLATED"
    assert "not stationary in levels" in out["reason"]
    assert out["diagnostics"]["differenced"]["available"] is True

    pr = precedence(df, "b", "a", lags=3)
    assert pr["available"] is False
    assert pr["verdict"] == "ASSUMPTION_VIOLATED"
    assert pr["diagnostics"]["differenced"]["available"] is True


def test_guard_a_pure_trend_pair_never_reaches_a_directional_verdict():
    """Two random walks have a large, smooth cross-correlation at every lag and
    a peak wherever the trends happen to line up. That must not be reportable."""
    for s in range(12):
        rng = np.random.default_rng(900 + s)
        df = pd.DataFrame({"a": np.cumsum(rng.standard_normal(300)),
                           "b": np.cumsum(rng.standard_normal(300))})
        res = analyse(df, "a", "b")
        assert res["direction"] == "ASSUMPTION_VIOLATED", res["direction"]


# ======================================================================
# PRECEDENCE — both directions, always
# ======================================================================
def test_guard_both_directions_are_always_computed_and_returned():
    """Running only the forward direction is how a reflection gets reported as
    a prediction."""
    out = precedence(lagged(np.random.default_rng(6), lag=2), "b", "a", lags=4)
    assert out["available"] is True
    assert out["forward"]["available"] and out["reverse"]["available"]
    assert "p_value" in out["forward"] and "p_value" in out["reverse"]


def test_known_answer_one_way_lead_is_X_PRECEDES_Y():
    out = precedence(lagged(np.random.default_rng(7), lag=3), "b", "a", lags=5)
    assert out["verdict"] == PREDICTS
    assert out["forward"]["p_value"] < 1e-6
    assert out["reverse"]["p_value"] > 0.05


def test_guard_reflection_is_a_clean_answer_not_a_failure():
    """b drives itself; a is b delayed by one period, so a carries no information
    about b's future while b clearly precedes a. The engine must SAY that."""
    rng = np.random.default_rng(8)
    n = 600
    b = ar1(rng, n, 0.5)
    a = np.concatenate([[0.0], b[:-1]]) + rng.standard_normal(n) * 0.05
    out = precedence(pd.DataFrame({"a": a, "b": b}), "b", "a", lags=4)
    assert out["verdict"] == REFLECTS
    assert "REFLECTS" in out["note"]
    assert "not a failure to find one" in out["note"]

    res = analyse(pd.DataFrame({"a": a, "b": b}), "a", "b")
    assert res["direction"] == "REFLECTS"
    assert res["summary"]


def test_known_answer_feedback_is_reported_as_bidirectional():
    """Each series drives the other. No directional claim is licensed, and the
    engine must not pick the more interesting half."""
    rng = np.random.default_rng(9)
    n = 800
    a = np.zeros(n)
    b = np.zeros(n)
    ea, eb = rng.standard_normal(n), rng.standard_normal(n)
    for t in range(1, n):
        a[t] = 0.3 * a[t - 1] + 0.5 * b[t - 1] + ea[t]
        b[t] = 0.3 * b[t - 1] + 0.5 * a[t - 1] + eb[t]
    out = precedence(pd.DataFrame({"a": a, "b": b}), "b", "a", lags=2)
    assert out["verdict"] == BIDIRECTIONAL
    assert "No directional claim is licensed" in out["note"]


def test_known_answer_independent_series_give_NO_PRECEDENCE():
    rng = np.random.default_rng(10)
    out = precedence(pd.DataFrame({"a": ar1(rng, 500, 0.4), "b": ar1(rng, 500, 0.4)}),
                     "b", "a", lags=3)
    assert out["verdict"] == NO_PRECEDENCE


def test_guard_precedence_is_never_reported_as_causation():
    out = precedence(lagged(np.random.default_rng(11), lag=2), "b", "a", lags=4)
    assert "not causation" in out["caveat"]
    assert "unmeasured common driver" in out["caveat"]
    assert "cause" not in out["note"].lower()


def test_guard_autocorrelated_residuals_refuse_rather_than_report_the_F():
    """With too few lags the nested F measures the misspecification, not the
    effect. Removing the check turns a lag-order mistake into a finding."""
    rng = np.random.default_rng(12)
    n = 600
    # Seasonal dynamics: y_t = 0.9 y_{t-6} + e. Stationary, so the unit-root
    # gate correctly lets it through, and one own lag comes nowhere near
    # whitening it.
    e = rng.standard_normal(n)
    y = np.zeros(n)
    for i in range(6, n):
        y[i] = 0.9 * y[i - 6] + e[i]
    x = rng.standard_normal(n)
    out = precedence(pd.DataFrame({"x": x, "y": y}), "y", "x", lags=1)
    assert out["available"] is False
    assert out["verdict"] == "ASSUMPTION_VIOLATED"
    assert "still autocorrelated" in out["reason"]
    assert "more lags" in out["reason"]


# ======================================================================
# THE COMBINED CALL
# ======================================================================
def test_analyse_answers_the_visions_question_in_one_word():
    res = analyse(lagged(np.random.default_rng(13), lag=3), "a", "b")
    assert res["direction"] == "PREDICTS"
    assert res["cross_correlation"]["peak_lag"] == 3
    assert res["precedence"]["verdict"] == PREDICTS
    assert res["caveat"]


def test_contemporaneous_comovement_is_named_as_reflection():
    """a and b move together with no timing information at all."""
    rng = np.random.default_rng(2000)
    n = 600
    b = rng.standard_normal(n)
    a = b + rng.standard_normal(n) * 0.2
    res = analyse(pd.DataFrame({"a": a, "b": b}), "a", "b")
    assert res["direction"] in ("CONTEMPORANEOUS", "NO_RELATIONSHIP")
    if res["direction"] == "CONTEMPORANEOUS":
        assert "reflects" in res["summary"]


def test_missing_columns_refuse_rather_than_raise():
    df = lagged(np.random.default_rng(15))
    assert cross_correlation(df, "a", "nope")["available"] is False
    assert precedence(df, "b", "nope")["available"] is False
    assert analyse(df, "a", "nope")["direction"] == "ASSUMPTION_VIOLATED"


def test_too_few_rows_refuse_rather_than_report_a_lag_profile():
    df = lagged(np.random.default_rng(16), n=20)
    assert cross_correlation(df, "a", "b")["available"] is False
    assert precedence(df, "b", "a")["available"] is False


def test_a_refused_level_test_still_surfaces_the_differenced_direction():
    """On real trending data the level test refuses almost every time, so the
    differenced verdict is the answer in the common case. Burying it three keys
    deep is how a refusal that helps becomes a refusal that annoys."""
    rng = np.random.default_rng(17)
    n = 400
    a = np.cumsum(rng.standard_normal(n))
    # b follows a's INCREMENTS with a two-period delay: differenced, a leads b.
    da = np.diff(a, prepend=a[0])
    db = np.concatenate([rng.standard_normal(2) * 0.1, 0.9 * da[:-2]])
    b = np.cumsum(db + rng.standard_normal(n) * 0.1)
    res = analyse(pd.DataFrame({"a": a, "b": b}), "a", "b")
    assert res["direction"] == "ASSUMPTION_VIOLATED"
    # The PUBLIC vocabulary, not `leadlag`'s internal constant: the seven
    # translated sentences downstream are keyed on PREDICTS/REFLECTS.
    assert res["differenced_direction"] == "PREDICTS"
    assert "On first differences the direction is" in res["summary"]


# ===========================================================================
# ONE SIGNIFICANT F IS NOT A DIRECTION, AND ONE LAG IS NOT A FAMILY
# ===========================================================================
def _ar1(rng, n, phi, sd=1.0):
    e = rng.normal(scale=sd, size=n)
    out = np.empty(n)
    out[0] = e[0]
    for t in range(1, n):
        out[t] = phi * out[t - 1] + e[t]
    return out


def test_a_contemporaneous_pair_is_not_reported_as_a_prediction():
    """`analyse` took `precedence`'s verdict whenever exactly one of its two
    nested F tests fired -- which is what a SYMMETRIC truth produces most of the
    time, because the two tests are noisy. Measured on x = u + e1, y = u + e2
    with u an AR(0.6), 200 replications: PREDICTS 52, REFLECTS 47,
    BIDIRECTIONAL 9, CONTEMPORANEOUS only 89. Half of all runs claimed a
    direction that is not in the data, and which one was a coin flip."""
    rng = np.random.default_rng(6160)
    counts = {}
    for _ in range(40):
        n = 300
        u = _ar1(rng, n, 0.6)
        frame = pd.DataFrame({"x": u + rng.normal(scale=0.3, size=n),
                              "y": u + rng.normal(scale=0.3, size=n)})
        d = analyse(frame, "x", "y")["direction"]
        counts[d] = counts.get(d, 0) + 1
    assert counts.get("PREDICTS", 0) + counts.get("REFLECTS", 0) == 0, counts
    assert counts.get("CONTEMPORANEOUS", 0) >= 30, counts


def test_a_real_lead_is_still_reported_as_a_prediction():
    """The other half of the trade, measured at 183/200 on a 2-period lead."""
    rng = np.random.default_rng(6161)
    hits = 0
    for _ in range(30):
        n = 300
        x = _ar1(rng, n, 0.6)
        y = np.roll(x, 2) * 0.9 + rng.normal(scale=0.4, size=n)
        y[:2] = rng.normal(scale=0.4, size=2)
        hits += analyse(pd.DataFrame({"x": x, "y": y}), "x", "y")["direction"] == "PREDICTS"
    assert hits >= 24, f"only {hits}/30 real leads were detected"


def test_the_lag_band_is_corrected_for_the_lags_it_scans():
    """A per-lag 5% band read as a family decision over 2K+1 = 25 lags: measured
    on white noise, 24.0% returned A_LEADS_B or B_LEADS_A and 74.5% made some
    non-null claim, against a nominal 5%."""
    rng = np.random.default_rng(6162)
    claims = 0
    first = None
    for _ in range(40):
        n = 300
        res = cross_correlation(pd.DataFrame({"x": rng.normal(size=n), "y": rng.normal(size=n)}),
                                "x", "y", max_lag=12)
        if first is None and res.get("available"):
            first = res
        claims += bool(res.get("available") and res["verdict"] in ("A_LEADS_B", "B_LEADS_A"))
    assert first["lags_tested"] == 25
    assert first["band"] > first["per_lag_band"] >= first["naive_band"]
    # On white noise n_eff == n, so the per-lag and naive bands coincide and
    # the family correction is the ONLY thing separating this from the old rule.
    assert "Sidak" in first["band_note"]
    assert claims <= 3, f"{claims}/40 directional claims on white noise"


def test_a_shared_linear_trend_is_removed_rather_than_differenced():
    """Differencing a trend-stationary series over-differences it: it puts a
    unit root in the moving-average part, loses a row, and attenuates the very
    association being measured. The two non-stationarities are different
    problems with different remedies, and this test fails if the remedy is
    swapped."""
    rng = np.random.default_rng(6163)
    n, t = 300, np.arange(300)
    x = 0.5 * t + _ar1(rng, n, 0.4, 3.0)
    y = 0.3 * t + _ar1(rng, n, 0.4, 3.0)
    res = cross_correlation(pd.DataFrame({"x": x, "y": y}), "x", "y", max_lag=8)
    assert res["available"] is True
    assert res["diagnostics"]["detrended"] is True
    assert "LINEAR TREND" in res["caveat"]
    assert abs(res["peak_rho"]) < 0.5, "the trend was the correlation"

    # Same series with a real common factor: detrending keeps every row and the
    # association intact; differencing loses a row and attenuates it (measured
    # 0.9612 over 300 rows vs 0.9284 over 299).
    rng = np.random.default_rng(6163)
    u = _ar1(rng, n, 0.4, 2.0)
    linked = pd.DataFrame({
        "x": 0.5 * t + u + rng.normal(scale=0.4, size=n),
        "y": 0.3 * t + 0.9 * u + rng.normal(scale=0.4, size=n)})
    res = cross_correlation(linked, "x", "y", max_lag=8)
    assert res["n"] == n, "detrending must not drop the first row"
    assert res["peak_rho"] > 0.95, res["peak_rho"]


# ===========================================================================
# CYCLE 5 -- the DIFFERENCED direction was the one branch `direction_confirmed`
# never guarded, and it is the branch that fires most often on real data.
# ===========================================================================
def test_the_differenced_direction_is_held_to_the_same_asymmetry_check():
    """`analyse` lifted `diagnostics.differenced.verdict` straight out: a raw
    single-F verdict, and a raw internal token with no translated meaning
    attached, under the framing "so this is usually the answer".

    Measured on a random-walk common factor with NO lead at all, 200 trials,
    n=300 (the level test refuses ~94% of them)::

        before   X_PRECEDES_Y 28, Y_PRECEDES_X 17  ->  22.5% one-way directions
        after    0.0%, and the same 93.5% on a genuine differenced lead

    i.e. exactly the coin flip `direction_confirmed` was written to stop, which
    it already prevented (0/200) on the level path.
    """
    rng = np.random.default_rng(19)
    one_way = 0
    for _ in range(60):
        u = np.cumsum(rng.normal(size=300))
        x = u + rng.normal(size=300) * 0.5
        y = u + rng.normal(size=300) * 0.5
        res = analyse(pd.DataFrame({"x": x, "y": y}), "x", "y")
        one_way += res.get("differenced_direction") in ("PREDICTS", "REFLECTS",
                                                        "X_PRECEDES_Y", "Y_PRECEDES_X")
    assert one_way == 0, f"{one_way} of 60 symmetric pairs claimed a one-way direction"


def test_a_genuine_differenced_lead_still_gets_its_direction():
    """The guard is affordable: measured 93.5% before and 93.5% after."""
    rng = np.random.default_rng(19)
    hits = 0
    for _ in range(40):
        dx = rng.normal(size=300)
        x = np.cumsum(dx)
        dy = np.concatenate([rng.normal(size=2) * 0.1, 0.9 * dx[:-2]])
        y = np.cumsum(dy + rng.normal(size=300) * 0.1)
        res = analyse(pd.DataFrame({"x": x, "y": y}), "x", "y")
        hits += res.get("differenced_direction") == "PREDICTS"
    assert hits >= 32, f"only {hits}/40 genuine differenced leads survived the check"


def test_the_differenced_direction_never_leaks_an_internal_token():
    """`_PRECEDENCE_MEANING` in `agent_loop` is keyed on the PUBLIC vocabulary.
    A raw X_PRECEDES_Y reached the model with no sentence attached."""
    rng = np.random.default_rng(5)
    allowed = {None, "PREDICTS", "REFLECTS", "BIDIRECTIONAL", "CONTEMPORANEOUS",
               "DIRECTION_UNRESOLVED", "NO_RELATIONSHIP", "ASSUMPTION_VIOLATED"}
    seen = set()
    for _ in range(20):
        u = np.cumsum(rng.normal(size=300))
        res = analyse(pd.DataFrame({"x": u + rng.normal(size=300) * 0.5,
                                    "y": u + rng.normal(size=300) * 0.5}), "x", "y")
        seen.add(res.get("differenced_direction"))
    assert seen <= allowed, f"internal tokens surfaced: {seen - allowed}"
