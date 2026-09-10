"""Walk-forward: the folds, the four baselines, and the null result.

Every ``test_guard_*`` here is written so that removing the guard it names makes
it fail. The one that matters most is
:func:`test_guard_persistence_is_offered_and_it_wins_on_a_random_walk` — that is
the whole gap: against the training mean any model that learns the level looks
excellent, and against persistence almost none of them do.
"""
import numpy as np
import pandas as pd

from app.engines.walkforward import (
    BASELINES,
    MIN_FOLDS,
    _folds,
    horizon_profile,
    moat_sentence,
    walk_forward,
)


def rw_frame(n=400, seed=0, noise_feature=True):
    rng = np.random.default_rng(seed)
    y = np.cumsum(rng.standard_normal(n))
    x = rng.standard_normal(n) if noise_feature else y + rng.standard_normal(n) * 0.01
    return pd.DataFrame({"d": pd.date_range("2015-01-01", periods=n, freq="D"), "x": x, "y": y})


# ======================================================================
# FOLDS AND THE EMBARGO
# ======================================================================
def test_folds_are_expanding_origin_and_never_overlap_their_test_window():
    folds = _folds(n=100, min_train=40, step=10, embargo=2)
    assert folds[0][0] == 40
    for train_end, start, end in folds:
        assert start >= train_end + 2       # embargo respected
        assert end > start
    assert [f[0] for f in folds] == sorted(f[0] for f in folds)   # expanding


def test_guard_the_embargo_is_at_least_the_forecast_horizon():
    """Without it a target built over a forward window overlaps the training
    rows and the 'out-of-sample' score is contaminated. TimeSeriesSplit does not
    do this and cannot be configured to."""
    rep = walk_forward(rw_frame(), target="y", order_col="d", horizon=5, embargo=0)
    assert rep["assumptions"]["embargo"] >= 5
    assert rep["assumptions"]["embargo_covers_horizon"] is True


def test_guard_no_out_of_sample_window_is_a_refusal_not_a_score():
    rep = walk_forward(rw_frame(n=60), target="y", order_col="d", min_train=59, horizon=1)
    assert rep["verdict"] == "ASSUMPTION_VIOLATED"
    assert "out-of-sample" in rep["reason"]


# ======================================================================
# THE FOUR BASELINES — GAP 3 itself
# ======================================================================
def test_guard_all_four_baselines_are_reported_on_the_identical_folds():
    rep = walk_forward(rw_frame(), target="y", order_col="d")
    for name in BASELINES:
        assert name in rep["out_of_sample"], f"{name} baseline missing"
    for fold in rep["folds"]:
        for name in ("model", "constant", "persistence", "momentum"):
            assert fold[name] is not None
            assert fold["n"] > 0


def test_guard_persistence_is_offered_and_it_wins_on_a_random_walk():
    """THE gap. Against `constant` the model looks fine; against `persistence`
    it is an order of magnitude worse, and that is the honest answer."""
    rep = walk_forward(rw_frame(), target="y", order_col="d")
    oos = rep["out_of_sample"]
    assert oos["persistence"] < oos["constant"] / 10
    assert rep["best_baseline"] == "persistence"
    assert rep["verdict"] == "NOT_ROBUST"


def test_guard_the_best_baseline_is_the_hardest_one_not_the_flattering_one():
    rep = walk_forward(rw_frame(), target="y", order_col="d")
    best = rep["best_baseline"]
    usable = [b for b in BASELINES if rep["out_of_sample"].get(b) is not None]
    assert rep["out_of_sample"][best] == min(rep["out_of_sample"][b] for b in usable)


def test_guard_horizon_zero_persistence_uses_the_last_value_actually_known():
    """Off by one here hands persistence the answer itself (MSE 0) and makes
    every model look useless. At h=0 the last known value is y[t-1], not y[t]."""
    rep = walk_forward(rw_frame(), target="y", order_col="d", horizon=0)
    assert rep["out_of_sample"]["persistence"] > 0.2


def test_a_previous_champion_is_scored_on_the_same_folds_when_supplied():
    from sklearn.dummy import DummyRegressor

    df = rw_frame()
    champ = DummyRegressor(strategy="constant", constant=0.0).fit(df[["x"]], df["y"])
    rep = walk_forward(df, target="y", order_col="d", champion=champ)
    assert rep["out_of_sample"]["previous_champion"] is not None
    assert all(f["previous_champion"] is not None for f in rep["folds"])


def test_a_missing_previous_champion_does_not_take_the_other_baselines_down():
    rep = walk_forward(rw_frame(), target="y", order_col="d", champion="nowhere/at/all.joblib")
    assert rep["out_of_sample"]["previous_champion"] is None
    assert rep["out_of_sample"]["persistence"] is not None
    assert "no previous champion" in rep["assumptions"]["champion"]


# ======================================================================
# THE COMPARISON STATISTIC
# ======================================================================
def test_guard_the_differential_carries_its_own_uncertainty():
    """Reporting mean(d) with no interval is how a gap smaller than its own
    noise gets called an improvement."""
    rep = walk_forward(rw_frame(), target="y", order_col="d")
    diff = rep["differential"]
    assert diff["baseline"] == rep["best_baseline"]
    assert len(diff["per_fold"]) == len(rep["folds"])
    assert diff["dm"]["p_value"] is not None or diff["sign_test"]["p_value"] is not None
    assert diff["sign_test"]["folds"] == len(rep["folds"])


def test_guard_an_improvement_smaller_than_its_uncertainty_is_not_called_robust():
    """Pure noise in, no claim out. E4: false negatives about your own model are
    cheap, false positives are the entire product."""
    rng = np.random.default_rng(11)
    n = 400
    df = pd.DataFrame({"d": pd.date_range("2015-01-01", periods=n, freq="D"),
                       "x": rng.standard_normal(n), "y": rng.standard_normal(n)})
    rep = walk_forward(df, target="y", order_col="d")
    assert rep["verdict"] in ("NOT_ROBUST", "UNDERPOWERED")


def test_guard_too_few_windows_is_underpowered_not_not_robust():
    """'Not robust' is itself a finding and has to be earned like any other."""
    rng = np.random.default_rng(13)
    n = 600
    x = rng.standard_normal(n)
    # A genuinely predictive feature, deliberately evaluated over too few
    # windows. Two folds that both win is not a robustness result; without the
    # MIN_FOLDS branch this same data returns ROBUST.
    y = np.concatenate([[0.0], 2.0 * x[:-1]]) + rng.standard_normal(n) * 0.2
    df = pd.DataFrame({"d": pd.date_range("2015-01-01", periods=n, freq="D"), "x": x, "y": y})
    rep = walk_forward(df, target="y", order_col="d", horizon=1, min_train=450, step=80)
    assert len(rep["folds"]) < MIN_FOLDS
    assert rep["differential"]["mean"] > 0          # it does win
    assert rep["verdict"] == "UNDERPOWERED"         # and that is still not enough


def test_a_genuinely_predictive_feature_is_called_robust():
    """Power. A verdict machine that only ever says NOT_ROBUST is not a
    measurement either."""
    rng = np.random.default_rng(13)
    n = 600
    x = rng.standard_normal(n)
    # y_{t+1} = 2 x_t: the feature at t genuinely predicts one step ahead.
    y = np.concatenate([[0.0], 2.0 * x[:-1]]) + rng.standard_normal(n) * 0.2
    df = pd.DataFrame({"d": pd.date_range("2015-01-01", periods=n, freq="D"), "x": x, "y": y})
    rep = walk_forward(df, target="y", order_col="d", horizon=1)
    assert rep["verdict"] == "ROBUST"
    assert rep["differential"]["mean"] > 0


# ======================================================================
# LAST WINDOW — the moat sentence's substrate
# ======================================================================
def test_guard_last_window_is_reported_separately_from_the_pooled_result():
    """The vision's sentence is specifically about the most recent window. An
    aggregate hides exactly the pattern it is about."""
    rep = walk_forward(rw_frame(), target="y", order_col="d")
    last = rep["last_window"]
    assert last["test_end"] == rep["folds"][-1]["test_end"]
    assert "differential" in last
    assert last["differential"] == rep["differential"]["per_fold"][-1]
    assert last["window"][0] < last["window"][1]


def test_guard_a_pooled_win_with_a_losing_last_window_is_not_robust():
    """The moat case, constructed: a relationship that works and then stops."""
    rng = np.random.default_rng(14)
    n, break_at = 600, 480
    x = rng.standard_normal(n)
    y = np.where(np.arange(n) < break_at, 2.0 * x, 0.0) + rng.standard_normal(n) * 0.3
    df = pd.DataFrame({"d": pd.date_range("2015-01-01", periods=n, freq="D"), "x": x, "y": y})
    rep = walk_forward(df, target="y", order_col="d", horizon=0, min_train=300, step=60)
    assert rep["differential"]["mean"] > 0            # pooled: the model wins
    assert rep["last_window"]["differential"] <= 0    # most recent window: gone
    assert rep["verdict"] == "NOT_ROBUST"
    assert "most recent out-of-sample window" in rep["sentence"]


def test_guard_the_moat_sentence_is_computed_from_the_report_not_written():
    """If the sentence can be generated it can be generated when untrue."""
    rep = walk_forward(rw_frame(), target="y", order_col="d")
    sentence = moat_sentence(rep)
    assert sentence == rep["sentence"]
    assert str(rep["last_window"]["model"]) in sentence
    assert rep["best_baseline"] in sentence
    assert "I do not consider this signal robust." in sentence


def test_the_sentence_refuses_to_claim_anything_when_assumptions_failed():
    text = moat_sentence({"verdict": "ASSUMPTION_VIOLATED", "reason": "no folds"})
    assert "No robustness claim of any sign" in text


# ======================================================================
# HORIZON PROFILE
# ======================================================================
def test_guard_horizon_profile_separates_reflection_from_prediction():
    """A feature that is a noisy copy of the CONTEMPORANEOUS target has skill at
    h=0 and none beyond it. Calling that a weak predictor would be wrong rather
    than cautious."""
    rng = np.random.default_rng(15)
    n = 600
    y = rng.standard_normal(n)                       # no own dynamics to exploit
    x = y + rng.standard_normal(n) * 0.2             # mirrors y, tells you nothing about y_{t+1}
    df = pd.DataFrame({"d": pd.date_range("2015-01-01", periods=n, freq="D"), "x": x, "y": y})
    prof = horizon_profile(df, target="y", horizons=(0, 1, 2), order_col="d",
                           features=["x"], min_train=300, step=60)
    assert prof["profile"][0]["verdict"] == "ROBUST"
    assert prof["profile"][1]["verdict"] != "ROBUST"
    assert prof["shape"] == "REFLECTS"
    assert "reflection, not prediction" in prof["note"]


# ======================================================================
# REFUSALS
# ======================================================================
def test_a_classification_target_is_refused_rather_than_mis_baselined():
    """Persistence and momentum are not defined for a class label, and quietly
    reusing the mean baseline is the defect this module exists to fix."""
    rng = np.random.default_rng(16)
    n = 300
    df = pd.DataFrame({"d": pd.date_range("2015-01-01", periods=n, freq="D"),
                       "x": rng.standard_normal(n),
                       "y": rng.integers(0, 2, n)})
    rep = walk_forward(df, target="y", order_col="d")
    assert rep["verdict"] == "ASSUMPTION_VIOLATED"
    assert "not a continuous series" in rep["reason"]


def test_missing_columns_refuse_rather_than_raise():
    assert walk_forward(rw_frame(), target="nope")["verdict"] == "ASSUMPTION_VIOLATED"
    assert walk_forward(rw_frame(), target="y", order_col="nope")["verdict"] == "ASSUMPTION_VIOLATED"


def test_guard_point_in_time_status_is_stated_not_assumed():
    """GAP 9: a revised figure treated as always-known is the most credible-
    sounding wrong result the system can emit. The label alone is most of the
    value, and it must not silently default to 'fine'."""
    rep = walk_forward(rw_frame(), target="y", order_col="d")
    assert rep["assumptions"]["point_in_time"] == "UNKNOWN"
    assert "NOT certified point-in-time" in rep["assumptions"]["point_in_time_note"]
