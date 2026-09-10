"""Multivariate engine tests.

The load-bearing property: an association that exists only because of a third
variable must NOT be reported as an association. Every test is written so it
fails if the guard it names is removed, not merely if the code crashes.
"""
import math

import numpy as np
import pandas as pd
import pytest

from app.engines.multivariate import (
    adjusted_association,
    analyse,
    association_strength,
    check_sign_reversal,
    confounder_candidates,
    stratified_association,
)


@pytest.fixture(scope="module")
def simpson() -> pd.DataFrame:
    """The audit's file: plan_tier drives BOTH tickets (up) and churn (down),
    so tickets look strongly PROTECTIVE in aggregate and do nothing within tier.
    """
    rng = np.random.default_rng(7)
    rows = []
    for tier, (mu, base) in {"free": (2.0, 0.55), "pro": (6.0, 0.28),
                             "enterprise": (12.0, 0.10)}.items():
        n = 400
        tickets = rng.poisson(mu, n)
        tenure = rng.integers(1, 60, n)
        churn = rng.binomial(1, base, n)
        rows += list(zip([tier] * n, tickets, tenure, churn))
    df = pd.DataFrame(rows, columns=["plan_tier", "support_tickets",
                                     "tenure_months", "churn"])
    df.insert(0, "customer_id", range(len(df)))
    return df


@pytest.fixture(scope="module")
def reversing() -> pd.DataFrame:
    """A genuine sign reversal: tickets RAISE churn inside every tier."""
    rng = np.random.default_rng(1)
    rows = []
    for tier, (mu, base) in {"free": (2, 0.6), "pro": (6, 0.3), "ent": (12, 0.08)}.items():
        n = 500
        tickets = rng.poisson(mu, n)
        lp = np.log(base / (1 - base)) + 0.35 * (tickets - mu)
        churn = rng.binomial(1, 1 / (1 + np.exp(-lp)))
        rows += list(zip([tier] * n, tickets, churn))
    return pd.DataFrame(rows, columns=["tier", "tickets", "churn"])


# ----------------------------------------------------------------------
# THE PARADOX THE OLD PATH SWALLOWED
# ----------------------------------------------------------------------
def test_the_crude_effect_is_strong_and_the_adjusted_one_is_not(simpson):
    """Bivariate Pearson called this p = 1e-34. Adjustment must not."""
    crude = adjusted_association(simpson, "support_tickets", "churn")
    adjusted = adjusted_association(simpson, "support_tickets", "churn",
                                    ["plan_tier", "tenure_months"])
    assert crude.available and adjusted.available
    assert crude.focal.significant, "the crude association really is there"
    assert crude.focal.estimate < 0.9, "and it really does look protective"
    assert not adjusted.focal.significant, "it must vanish once tier is held fixed"
    assert adjusted.focal.ci_covers_null, adjusted.focal.to_dict()


def test_a_binary_target_yields_a_real_odds_ratio_with_an_interval(simpson):
    """A hypothesis pre-registered in odds ratios must be answerable."""
    fit = adjusted_association(simpson, "support_tickets", "churn", ["plan_tier"])
    assert fit.model == "logistic"
    assert fit.focal.effect_measure == "odds_ratio"
    assert fit.focal.null_value == 1.0
    assert fit.focal.ci_low < fit.focal.estimate < fit.focal.ci_high
    assert 0.0 <= fit.focal.p_value <= 1.0


def test_every_stratum_is_estimated_separately(simpson):
    out = stratified_association(simpson, "support_tickets", "churn", "plan_tier")
    assert out["available"]
    assert {s["level"] for s in out["strata"]} == {"free", "pro", "enterprise"}
    assert all(s["focal"]["ci_covers_null"] for s in out["strata"]), \
        "within tier there is nothing to find, and the engine must say so"


def test_stratifying_by_a_control_drops_it_instead_of_refusing(simpson):
    """'adjust for tier AND stratify by tier' has one coherent reading."""
    out = stratified_association(simpson, "support_tickets", "churn", "plan_tier",
                                 controls=["plan_tier", "tenure_months"])
    assert out["available"]
    assert all("plan_tier" not in s["controls"] for s in out["strata"])


def test_confounding_is_named_not_just_measured(simpson):
    res = analyse(simpson, "support_tickets", "churn",
                  controls=["plan_tier", "tenure_months"], stratify_by="plan_tier")
    assert res["reversal"]["verdict"] == "confounded", res["reversal"]
    assert "plan_tier" in res["reversal"]["explains"]


def test_a_true_sign_reversal_is_reported_as_a_reversal(reversing):
    res = analyse(reversing, "tickets", "churn", controls=["tier"], stratify_by="tier")
    assert res["crude"]["focal"]["direction"] == "negative"
    assert res["adjusted"]["focal"]["direction"] == "positive"
    assert res["reversal"]["verdict"] == "reversal", res["reversal"]


def test_a_sign_flip_among_null_estimates_is_not_called_a_reversal(simpson):
    """Guard: without the ci_covers_null filter, noise reads as Simpson's paradox."""
    res = analyse(simpson, "support_tickets", "churn",
                  controls=["plan_tier"], stratify_by="plan_tier")
    assert res["reversal"]["sign_flips"], "the signs DO flip here"
    assert res["reversal"]["verdict"] != "reversal", \
        "but every flipped estimate covers the null, so it is confounding, not reversal"


def test_a_stable_effect_is_not_reported_as_confounded(reversing):
    """Precision guard: the reversal check must not cry wolf on a real effect."""
    res = analyse(reversing, "tickets", "churn", controls=[], stratify_by=None)
    assert res["reversal"]["verdict"] == "inconclusive", "nothing was conditioned on"


# ----------------------------------------------------------------------
# CONTINUOUS TARGETS
# ----------------------------------------------------------------------
def test_a_continuous_target_uses_ols_and_reports_a_coefficient(reversing):
    df = reversing.copy()
    rng = np.random.default_rng(3)
    df["spend"] = df["tickets"] * 2.0 + rng.normal(0, 5, len(df))
    fit = adjusted_association(df, "tickets", "spend", ["tier"])
    assert fit.model == "ols"
    assert fit.focal.effect_measure == "coefficient"
    assert fit.focal.null_value == 0.0
    assert 1.5 < fit.focal.estimate < 2.5, fit.focal.to_dict()


# ----------------------------------------------------------------------
# REFUSALS — the engine must never substitute a plausible number
# ----------------------------------------------------------------------
def test_too_few_rows_refuses_rather_than_estimating(simpson):
    twelve = pd.concat([g.head(4) for _, g in simpson.groupby("plan_tier")])
    fit = adjusted_association(twelve, "support_tickets", "churn", ["plan_tier"])
    assert not fit.available
    assert fit.focal is None
    assert "enough" in fit.reason or "class" in fit.reason


def test_separation_is_refused_not_reported(simpson):
    """A perfectly predictive feature drives the coefficient to infinity. An
    infinite odds ratio dressed as a finding is the worst possible output."""
    df = simpson.copy()
    df["leak"] = df["churn"] * 10.0
    fit = adjusted_association(df, "leak", "churn")
    assert not fit.available, fit.to_dict()
    assert not fit.converged
    assert "converge" in fit.reason


def test_a_missing_column_is_named_not_swallowed(simpson):
    fit = adjusted_association(simpson, "no_such_column", "churn")
    assert not fit.available
    assert "no_such_column" in fit.reason


def test_a_high_cardinality_categorical_is_refused(simpson):
    """One dummy per row is memorisation, not a model."""
    df = simpson.copy()
    df["email"] = [f"user{i}@example.com" for i in range(len(df))]
    fit = adjusted_association(df, "support_tickets", "churn", ["email"])
    assert not fit.available
    assert "levels" in fit.reason


# ----------------------------------------------------------------------
# CONFOUNDER SEARCH
# ----------------------------------------------------------------------
def test_confounder_search_finds_the_real_one_and_only_it(simpson):
    found = confounder_candidates(simpson, "support_tickets", "churn")
    assert [c["column"] for c in found] == ["plan_tier"], found
    assert found[0]["with_feature"] > 0.5 and found[0]["with_target"] > 0.3


def test_an_identifier_is_never_a_confounder_candidate(simpson):
    """customer_id correlates with everything by construction and explains nothing."""
    assert "customer_id" not in {c["column"] for c in
                                 confounder_candidates(simpson, "support_tickets", "churn")}


def test_association_strength_spans_mixed_column_types(simpson):
    numeric = association_strength(simpson, "support_tickets", "tenure_months")
    mixed = association_strength(simpson, "plan_tier", "support_tickets")
    categorical = association_strength(simpson, "plan_tier", "plan_tier")
    assert categorical == 1.0, "a column is perfectly associated with itself"
    for value in (numeric, mixed, categorical):
        assert value is not None and 0.0 <= value <= 1.0
    assert mixed > 0.5, "tier really does determine ticket volume here"


def test_reversal_check_reports_inconclusive_without_a_crude_estimate():
    out = check_sign_reversal(adjusted_association(pd.DataFrame({"a": [1]}), "a", "a"))
    assert out["verdict"] == "inconclusive"


# ----------------------------------------------------------------------
# CSV PATH — the harness passes a path, not a frame
# ----------------------------------------------------------------------
def test_a_csv_path_gives_the_same_answer_as_the_frame(tmp_path, simpson):
    path = tmp_path / "churn.csv"
    simpson.to_csv(path, index=False)
    from_path = analyse(str(path), "support_tickets", "churn", controls=["plan_tier"])
    from_frame = analyse(simpson, "support_tickets", "churn", controls=["plan_tier"])
    assert from_path["statistic"] == pytest.approx(from_frame["statistic"])
    assert from_path["statistic_name"] == "odds_ratio"


def test_an_unreadable_path_is_an_error_not_an_estimate(tmp_path):
    res = analyse(str(tmp_path / "nope.csv"), "a", "b")
    assert res["status"] == "error"
    assert res.get("statistic") is None


# ===========================================================================
# THE MULTIPLICITY, REFUSAL AND IDENTIFIABILITY GUARDS
# ===========================================================================
def _levelled(rng, n=600, levels=10, effect=0.0):
    code = rng.integers(0, levels, size=n)
    lp = effect * (code == 0) - effect * (code == levels - 1) + 0.4 * rng.normal(size=n)
    return pd.DataFrame({
        "f": [f"L{v}" for v in code],
        "c": rng.normal(size=n),
        "y": (rng.random(n) < 1 / (1 + np.exp(-lp))).astype(int),
    })


def test_a_multi_level_feature_reports_a_JOINT_p_not_the_max_over_dummies():
    """`_pick_focal` reports the dummy furthest from the null, and its p-value
    was reported as the FEATURE'S p-value. Under a true null, 300 replications,
    n=600, one numeric control:

        levels    reported "significant"    joint block-Wald
             2                     4.3 %               4.3 %
             5                    17.0 %               5.3 %
            10                    24.3 %               3.3 %
            20                    33.3 %               3.0 %

    That reported column is the flat `p_value` agent_loop hands to
    Benjamini-Hochberg, so the multiplicity correction is applied to a number
    that has already spent its alpha."""
    import numpy as _np
    from scipy import stats as _stats

    from app.engines.multivariate import _build_design, _fit_logistic

    frame = _levelled(np.random.default_rng(4242), levels=10)
    fit = adjusted_association(frame, "f", "y", ["c"])
    assert fit.available
    assert fit.focal.p_value_kind.startswith("joint_wald"), fit.focal.to_dict()
    assert fit.focal.term_p_value is not None, "the term's own p must survive"
    assert fit.diagnostics["joint_test"]["df"] == 9

    # The joint p, recomputed by hand from the same fit.
    X, y, names, focal, _dropped, _meta = _build_design(frame, "f", "y", ["c"])
    beta, cov, ok = _fit_logistic(X, y)
    assert ok
    idx = [names.index(t) for t in focal]
    stat = float(beta[idx] @ _np.linalg.solve(cov[_np.ix_(idx, idx)], beta[idx]))
    assert fit.focal.p_value == pytest.approx(float(_stats.chi2.sf(stat, len(idx))), rel=1e-9)
    # And it is NOT the max-over-dummies number that used to be reported.
    worst = max((t for t in fit.terms if t.term in focal),
                key=lambda t: abs(t.log_estimate))
    assert fit.focal.term_p_value == pytest.approx(worst.p_value)


def test_a_single_term_feature_still_reports_its_own_wald_p():
    """The joint test must not touch the one-term case, which is most of them."""
    rng = np.random.default_rng(4243)
    n = 600
    x = rng.normal(size=n)
    frame = pd.DataFrame({"x": x, "c": rng.normal(size=n),
                          "y": (0.8 * x + rng.normal(size=n) > 0).astype(int)})
    fit = adjusted_association(frame, "x", "y", ["c"])
    assert fit.focal.p_value_kind == "wald"
    assert fit.focal.term_p_value is None
    assert "joint_test" not in fit.diagnostics


def test_a_refused_adjustment_is_never_served_as_an_adjusted_answer():
    """analyse() fell through to `crude` when the adjusted fit was refused:
    status "ok", reason "", controls ['c'], statistic 1.4823 -- the UNADJUSTED
    coefficient -- with `adjusted.available` False three keys down. agent_loop
    printed a header reading controls=['c'] and recorded that p in the ledger."""
    rng = np.random.default_rng(4244)
    n = 1200
    x = rng.normal(size=n)
    frame = pd.DataFrame({"x": x, "c": 2 * x, "y": 1.5 * x + rng.normal(size=n)})

    res = analyse(frame, "x", "y", controls=["c"])
    assert res["status"] == "refused"
    assert res["statistic"] is None and res["p_value"] is None and res["ci"] is None
    assert res["reason"], "a refusal must say why"
    assert res["adjusted"]["available"] is False
    # Nothing is lost: the crude estimate is still there, under its own name.
    assert res["crude"]["available"] is True
    assert res["crude"]["focal"]["estimate"] == pytest.approx(1.4, abs=0.3)
    # And the ordinary path is untouched.
    ok = analyse(frame, "x", "y", controls=[])
    assert ok["status"] == "ok" and ok["statistic"] is not None


def test_a_non_numeric_token_is_missing_data_not_a_level():
    """The 4.9%/5.1% cliff was fixed for NaN and survived verbatim for a token:
    the same ten-value column reported a per-unit odds ratio of 1.2933 at 4.9%
    "N/A" and a LEVEL CONTRAST of 9.3158 at 5.1% -- 7.2x, from 0.2 percentage
    points of data, under the same label and with no caveat."""
    rng = np.random.default_rng(4245)
    n = 4000
    base = rng.integers(0, 10, size=n).astype(float)
    y = (rng.random(n) < 1 / (1 + np.exp(-(0.25 * base - 1.2)))).astype(int)

    seen = {}
    for share in (0.0, 0.049, 0.051, 0.20):
        column = base.astype(object).copy()
        k = int(round(share * n))
        if k:
            column[rng.choice(n, k, replace=False)] = "N/A"
        res = analyse(pd.DataFrame({"x": column, "y": y}), "x", "y")
        assert res["crude"]["diagnostics"]["feature_kind"] == "numeric", share
        assert res["crude"]["focal"]["term"] == "x"
        seen[share] = res["statistic"]
    assert max(seen.values()) - min(seen.values()) < 0.05, seen
    assert all(abs(v - np.exp(0.25)) < 0.05 for v in seen.values()), seen

    # The tokens are itemised rather than silently dropped.
    column = base.astype(object).copy()
    column[rng.choice(n, 200, replace=False)] = "N/A"
    diag = adjusted_association(pd.DataFrame({"x": column, "y": y}), "x", "y").diagnostics
    assert diag["non_numeric_by_column"]["x"]["tokens"] == ["N/A"]
    assert diag["non_numeric_by_column"]["x"]["rows"] == 200

    # A column that is mostly TEXT is still read as levels, and says so.
    words = np.array([f"tok{i % 20}" for i in range(n)], dtype=object)
    words[: n // 4] = base[: n // 4]
    res = analyse(pd.DataFrame({"x": words, "y": y}), "x", "y")
    assert res["crude"]["diagnostics"]["feature_kind"] == "categorical"
    assert res["crude"]["diagnostics"]["measure_switch"]["column"] == "x"


def test_two_distinct_numbers_get_a_slope_like_three_do():
    """`nunique > 2` was the same silent switch: a dose of 0/100 was dummied
    while 0/50/100 got a slope, from the same variable."""
    rng = np.random.default_rng(4246)
    n = 800
    for values in ([0.0, 100.0], [0.0, 50.0, 100.0]):
        dose = rng.choice(values, size=n)
        y = (0.02 * dose - 1.0 + rng.normal(size=n) > 0).astype(int)
        fit = adjusted_association(pd.DataFrame({"dose": dose, "y": y}), "dose", "y")
        assert fit.diagnostics["feature_kind"] == "numeric", values
        assert fit.focal.term == "dose"


def test_a_control_that_is_a_near_copy_of_the_feature_is_refused():
    """MAX_CONDITION_NUMBER = 1e8 is "numerically exact only". At cond 4.0e7 the
    fit returned available=True in 200/200 runs against a true +1.51 effect,
    sign-flipped in 107 of them, and check_sign_reversal asserted "confounded --
    the association is attributable to c, not to the feature" in all 200."""
    from app.engines.multivariate import MAX_FOCAL_VIF

    rng = np.random.default_rng(4247)
    n = 800
    x = rng.normal(size=n)
    y = 1.51 * x + rng.normal(size=n)

    near = adjusted_association(
        pd.DataFrame({"x": x, "c": 2 * x + 1e-7 * rng.normal(size=n), "y": y}), "x", "y", ["c"])
    assert near.available is False
    assert "variance inflation" in near.reason
    assert near.diagnostics["focal_vif"] is None or near.diagnostics["focal_vif"] > MAX_FOCAL_VIF

    # POWER: a legitimately correlated control must still be usable. A confounder
    # search picks these all the time.
    for rho in (0.7, 0.9, 0.95):
        c = rho * x + math.sqrt(1 - rho * rho) * rng.normal(size=n)
        fit = adjusted_association(pd.DataFrame({"x": x, "c": c, "y": y}), "x", "y", ["c"])
        assert fit.available, (rho, fit.reason)
        assert fit.focal.ci_low <= 1.51 <= fit.focal.ci_high, rho
        assert fit.diagnostics["focal_vif"] < MAX_FOCAL_VIF


def test_an_unidentified_comparison_is_not_reported_as_confounding():
    """A conditioned estimate whose standard error exploded is not evidence that
    the control explains the association."""
    rng = np.random.default_rng(4248)
    n = 400
    x = rng.normal(size=n)
    # rho = 0.975 puts the variance inflation factor at about 20: inside the
    # refusal limit of 50, so the fit is produced, but far enough above
    # NOTABLE_FOCAL_VIF that the comparison cannot separate x from c.
    c = 0.975 * x + math.sqrt(1 - 0.975 ** 2) * rng.normal(size=n)
    frame = pd.DataFrame({"x": x, "c": c, "y": 0.15 * x + rng.normal(size=n)})
    crude = adjusted_association(frame, "x", "y")
    adjusted = adjusted_association(frame, "x", "y", ["c"])
    assert crude.focal.significant and adjusted.available
    assert adjusted.focal.ci_covers_null, "the old code called exactly this 'confounded'"
    assert 10 < adjusted.diagnostics["focal_vif"] <= 50
    verdict = check_sign_reversal(crude, adjusted)
    assert verdict["verdict"] == "not_identified", verdict
    assert "cannot say which of them" in verdict["detail"]


# ===========================================================================
# CYCLE 5
# ===========================================================================
def test_the_feature_decides_its_own_identifiability_not_the_condition_number():
    """`_collinearity_reason` (condition number, limit 1e8) ran BEFORE
    `_focal_vif` and returned first, so the feature's own VIF was never
    computed. Two duplicate CONTROLS around an ORTHOGONAL feature were refused
    with "condition number 8.55e+15" and `focal_vif: None`, where statsmodels
    recovers the coefficient exactly. `socratic_engine` selecting controls by
    association strength is precisely the process that produces that input.

    A duplicated control is not a reason to refuse an analysis; it is a reason
    to drop the duplicate."""
    rng = np.random.default_rng(11)
    n = 800
    x = rng.normal(size=n)
    c1 = rng.normal(size=n)
    y = 1.51 * x + 0.7 * c1 + rng.normal(size=n)
    df = pd.DataFrame({"x": x, "c1": c1, "c2": c1, "y": y})
    fit = adjusted_association(df, "x", "y", ["c1", "c2"])
    assert fit.available is True
    assert fit.focal.estimate == pytest.approx(1.5881, abs=1e-3)   # statsmodels: 1.5881
    assert fit.diagnostics["dropped_collinear"] == ["c2"]
    assert fit.diagnostics["focal_vif"] == pytest.approx(1.0, abs=0.05)


def test_a_control_collinear_with_the_FEATURE_is_still_refused():
    """Dropping the duplicate is right when the duplication is among the
    CONTROLS. When the control duplicates the feature there is no adjusted
    question left to answer, and that must refuse, not quietly report the crude
    number under a header reading controls=[...]."""
    rng = np.random.default_rng(12)
    n = 800
    x = rng.normal(size=n)
    df = pd.DataFrame({"x": x, "z": 2 * x, "y": 1.51 * x + rng.normal(size=n)})
    fit = adjusted_association(df, "x", "y", ["z"])
    assert fit.available is False
    out = analyse(df, "x", "y", ["z"])
    assert out["status"] == "refused"
    assert out["statistic"] is None and out["p_value"] is None


@pytest.mark.parametrize("tokens", [8, 9, 12, 20])
def test_the_non_numeric_cliff_is_closed_at_every_token_count(tokens):
    """The 4.9/5.1% cliff was closed for <= 8 distinct sentinel tokens and
    reopened verbatim at NINE -- and `N/A, na, NA, -, --, ?, null, missing,
    unknown` is nine. Measured before, n=4000, a 3-level dose column::

        9 tokens, 4.9% codes -> odds_ratio  1.0087
        9 tokens, 5.1% codes -> odds_ratio  0.4893     <- same label, same status

    Counting the codes was the wrong measurement: a missing-value code is RARE,
    a level of a three-level variable covers about a third of the rows."""
    codes = ["N/A", "na", "NA", "-", "--", "?", "null", "missing", "unknown",
             "n.a.", "NIL", "void", "unk", "none", "x", "TBD", "err", "#N/A",
             "(blank)", "0000"][:tokens]
    n = 4000

    def fit(share):
        rng = np.random.default_rng(3)
        f = rng.choice([0.0, 50.0, 100.0], n)
        p = 1.0 / (1.0 + np.exp(-(-1.0 + 0.009 * f)))
        y = (rng.random(n) < p).astype(int)
        col = pd.Series(f).astype(object)
        k = int(round(share * n))
        col.iloc[rng.choice(n, k, replace=False)] = [codes[i % tokens] for i in range(k)]
        return analyse(pd.DataFrame({"f": col, "y": y}), "f", "y")

    low, high = fit(0.049), fit(0.051)
    assert low["statistic_name"] == high["statistic_name"] == "odds_ratio"
    assert high["statistic"] == pytest.approx(low["statistic"], rel=0.02), (
        "a 0.2-percentage-point change in the share of missing codes changed the "
        f"reported number from {low['statistic']} to {high['statistic']}")


def test_a_column_that_switched_to_levels_says_so_in_the_flat_statistic_name():
    """A threshold has to sit somewhere, so the remaining line is made LOUD:
    the two incompatible quantities can no longer be compared under one label.
    `diagnostics.measure_switch` said it three keys down, where nothing reads
    it -- `agent_loop` hands `statistic` / `statistic_name` to Benjamini-Hochberg."""
    rng = np.random.default_rng(3)
    n = 4000
    f = rng.choice([0.0, 50.0, 100.0], n)
    y = (rng.random(n) < 1.0 / (1.0 + np.exp(-(-1.0 + 0.009 * f)))).astype(int)
    col = pd.Series(f).astype(object)
    codes = ["N/A", "na", "NA", "-", "--", "?", "null", "missing", "unknown"]
    k = int(0.35 * n)
    col.iloc[rng.choice(n, k, replace=False)] = [codes[i % 9] for i in range(k)]
    out = analyse(pd.DataFrame({"f": col, "y": y}), "f", "y")
    assert out["statistic_name"] == "odds_ratio(level contrast)"

