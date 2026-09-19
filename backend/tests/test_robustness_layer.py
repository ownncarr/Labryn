"""THE ROBUSTNESS LAYER — synthetic, two domains, no benchmark fixture.

GATE 2, THE SECOND-DOMAIN TEST, is the point of this file. Every behaviour is
asserted twice on structurally identical data wearing different nouns:

    CLINIC   dose_mg      -> recovery_days   holding age_years, weight_kg
    FREIGHT  axle_load    -> transit_hours   holding depot_size, driver_tenure

The two share no vocabulary. Passing one and failing the other would mean the
suite learned a domain rather than an operation, which is the only structural
proof of generality available here.

THE VERDICT VOCABULARY IS ASSERTED, NOT DESCRIBED. `stable`, `fragile` and
`inconclusive` each have a case below that REACHES them, in both domains. A
robustness engine that can only say "stable" is decoration, and the way you
find out is to demand the other two.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.engines import multivariate, sensitivity, verification_engine


# ======================================================================
# THE TWO DOMAINS — one generator, two vocabularies
# ======================================================================
def _frame(names, n=500, effect=-0.9, seed=0, confounder=0.0, leverage=0,
           missing=0, controls=2, steep_tail=0.0):
    """Structurally identical data under whichever nouns `names` supplies.

    ``steep_tail`` gives the top decile of the driver its own, steeper slope.
    That is an ordinary heterogeneous effect, not a planted artefact: the
    linear summary then genuinely depends on whether the tail is kept, which
    is the situation the outlier axis exists to report.
    """
    x_name, y_name, c1, c2 = names
    rng = np.random.default_rng(seed)
    z = rng.normal(0, 1, n)
    x = z * confounder + rng.normal(0, 1, n) + 10
    other = rng.normal(5, 2, n)
    tail = steep_tail * np.clip(x - np.quantile(x, 0.90), 0, None)
    y = (30 + effect * x - tail + 3.0 * confounder * z + 0.3 * other
         + rng.normal(0, 2, n))
    df = pd.DataFrame({x_name: x, y_name: y, c1: z, c2: other})
    if leverage:
        df.loc[: leverage - 1, x_name] = df[x_name].max() * 3
        df.loc[: leverage - 1, y_name] = df[y_name].max() * 4
    if missing:
        df.loc[rng.choice(n, missing, replace=False), c2] = np.nan
    return df, x_name, y_name, ([c1, c2][:controls])


CLINIC = ("dose_mg", "recovery_days", "age_years", "weight_kg")
FREIGHT = ("axle_load", "transit_hours", "depot_size", "driver_tenure")
DOMAINS = pytest.mark.parametrize("names", [CLINIC, FREIGHT],
                                  ids=["clinic", "freight"])


def _axis(rob, name):
    return next(a for a in rob["axes"] if a["axis"] == name)


# ======================================================================
# THE THREE WORDS MUST ALL BE REACHABLE
# ======================================================================
@DOMAINS
def test_a_clean_effect_is_stable(names):
    df, x, y, ctl = _frame(names, n=600, seed=1)
    rob = sensitivity.robustness(df, x, y, ctl)
    assert rob["verdict"] == sensitivity.STABLE
    assert rob["confidence"] == "high"
    assert rob["failure_conditions"] == []
    for axis in ("controls", "outliers", "test", "split"):
        assert _axis(rob, axis)["verdict"] == sensitivity.STABLE, axis


@DOMAINS
def test_leverage_points_make_it_fragile_and_name_the_variant(names):
    """A handful of extreme rows carry the whole effect. That is a failure
    condition, and the report must say WHICH re-computation broke it."""
    df, x, y, ctl = _frame(names, n=400, effect=-0.2, seed=2, leverage=8)
    rob = sensitivity.robustness(df, x, y, ctl)
    assert rob["verdict"] == sensitivity.FRAGILE
    assert rob["confidence"] == "low"
    assert _axis(rob, "outliers")["verdict"] == sensitivity.FRAGILE
    named = " ".join(rob["failure_conditions"])
    assert "outliers:" in named and "drop_top_" in named


@DOMAINS
def test_a_confounded_sign_is_fragile_on_the_controls_axis(names):
    """The effect reverses when the covariate carrying it is dropped."""
    df, x, y, ctl = _frame(names, n=500, effect=-1.2, seed=3, confounder=1.0)
    rob = sensitivity.robustness(df, x, y, ctl, axes=("controls",))
    assert rob["verdict"] == sensitivity.FRAGILE
    flips = " ".join(_axis(rob, "controls")["flipped"])
    assert "no_controls" in flips and "sign" in flips


@DOMAINS
def test_one_alternative_cannot_earn_stable(names):
    """INCONCLUSIVE, route 1: the axis was not really probed.

    With a single covariate, leave-one-out and drop-all are the same fit, so
    the axis offers exactly one alternative. One agreeing re-computation is
    not evidence of agreement, and calling that `stable` is the decoration
    this vocabulary exists to prevent.
    """
    df, x, y, ctl = _frame(names, n=400, seed=4, controls=1)
    rob = sensitivity.robustness(df, x, y, ctl, axes=("controls",))
    assert rob["verdict"] == sensitivity.INCONCLUSIVE
    assert "not enough to call it stable" in _axis(rob, "controls")["detail"]


@DOMAINS
@pytest.mark.parametrize("seed", [5, 17, 31, 44])
def test_movement_larger_than_the_interval_is_inconclusive(names, seed):
    """INCONCLUSIVE, route 2: nothing flipped, but the choice moved the number
    further than resampling the rows would have.

    FOUR SEEDS, DELIBERATELY. A verdict that lands on one draw and not the
    next is a knife-edge, and a knife-edge asserted once is a test of the
    draw rather than of the rule. The first construction tried here -- mild
    curvature at n=4,000 -- sat exactly on the boundary and flipped between
    seeds; it was discarded rather than pinned to the seed that passed.
    """
    df, x, y, ctl = _frame(names, n=1500, effect=-0.9, seed=seed, steep_tail=8.0)
    rob = sensitivity.robustness(df, x, y, ctl, axes=("outliers",))
    axis = _axis(rob, "outliers")
    assert axis["verdict"] == sensitivity.INCONCLUSIVE
    assert axis["flipped"] == []                       # no decision boundary crossed
    assert axis["spread"] > axis["yardstick"]          # and that is WHY
    assert "understates" in axis["detail"]


@DOMAINS
def test_an_axis_with_nothing_to_vary_is_named_not_asserted_stable(names):
    """`not_applicable` exists so that "we did not test this" and "this held"
    never print the same way."""
    df, x, y, ctl = _frame(names, n=500, seed=6)
    rob = sensitivity.robustness(df, x, y, ctl)
    assert _axis(rob, "cleaning")["verdict"] == sensitivity.NOT_APPLICABLE
    assert _axis(rob, "seed")["verdict"] == sensitivity.NOT_APPLICABLE
    named = {e["axis"] for e in rob["not_tested"]}
    assert {"cleaning", "seed", "spec"} <= named
    assert "not tested" in sensitivity.report(rob)


# ======================================================================
# THE AXES THEMSELVES
# ======================================================================
@DOMAINS
def test_missing_data_wakes_the_cleaning_axis(names):
    df, x, y, ctl = _frame(names, n=500, seed=7, missing=120)
    rob = sensitivity.robustness(df, x, y, ctl, axes=("cleaning",))
    axis = _axis(rob, "cleaning")
    assert axis["verdict"] != sensitivity.NOT_APPLICABLE
    assert {v["label"] for v in axis["variants"]} >= {
        "impute_median_or_mode", "drop_controls_with_missing", "missing_indicator"}


@DOMAINS
def test_every_axis_is_deterministic(names):
    """THE RULE THAT DEFINES THE MODULE. Run twice, get the same verdicts and
    the same numbers -- otherwise the suite would need its own robustness pass.
    """
    df, x, y, ctl = _frame(names, n=500, seed=8)
    a = sensitivity.robustness(df, x, y, ctl, axes=sensitivity.ALL_AXES)
    b = sensitivity.robustness(df, x, y, ctl, axes=sensitivity.ALL_AXES)
    assert a == b


@DOMAINS
def test_the_split_axis_uses_no_random_draw(names):
    """A random split would need a seed, and then the seed axis would have to
    test the split axis. The folds are positional, so a re-seeded numpy cannot
    move them."""
    df, x, y, ctl = _frame(names, n=600, seed=9)
    np.random.seed(1234)
    a = sensitivity.robustness(df, x, y, ctl, axes=("split",))
    np.random.seed(999)
    b = sensitivity.robustness(df, x, y, ctl, axes=("split",))
    assert a == b
    assert {v["label"] for v in _axis(a, "split")["variants"]} == {
        "without_block_1", "without_block_2", "without_block_3", "without_block_4",
        "even_rows", "odd_rows"}


@DOMAINS
def test_a_single_decisive_counter_example_is_fragile_not_inconclusive(names):
    """Flips are judged BEFORE the two-variant floor. One re-computation that
    reverses the sign settles the axis; demanding a second would file the
    counter-example as "we could not tell"."""
    df, x, y, ctl = _frame(names, n=500, effect=-1.2, seed=10, confounder=1.0,
                           controls=1)
    rob = sensitivity.robustness(df, x, y, ctl, axes=("controls",))
    axis = _axis(rob, "controls")
    assert len(axis["variants"]) == 1
    assert axis["verdict"] == sensitivity.FRAGILE


# ======================================================================
# THE TRAP, ASSERTED
# ======================================================================
def test_no_axis_can_be_told_an_answer():
    """A robustness pass that asks a model "does this still hold?" manufactures
    agreement. The structural guarantee is that no entry point accepts a
    verdict, a model, a client or a prompt."""
    import inspect

    for fn in (sensitivity.robustness, sensitivity.judge):
        params = set(inspect.signature(fn).parameters)
        assert not (params & {"model", "llm", "client", "prompt", "verdict",
                              "explanation", "adapter"}), fn.__name__
    src = inspect.getsource(sensitivity)
    for banned in ("llm_factory", "import openai", "converse", "complete("):
        assert banned not in src, banned


# ======================================================================
# PROMOTION — it runs on the path that already runs
# ======================================================================
@DOMAINS
def test_analyse_carries_a_robustness_block_unasked(names):
    """`multivariate.analyse` is what `test_hypothesis` calls. The suite must
    arrive without anyone requesting it, or it is another unreachable engine.
    """
    df, x, y, ctl = _frame(names, n=400, seed=11)
    res = multivariate.analyse(df, x, y, ctl)
    rob = res["robustness"]
    assert rob["status"] == "ok"
    assert rob["verdict"] in (sensitivity.STABLE, sensitivity.FRAGILE,
                              sensitivity.INCONCLUSIVE)
    assert rob["refits"] > 1


@DOMAINS
def test_the_controls_axis_cannot_contradict_the_existing_reversal_check(names):
    """The conditioning axis has run unasked since before this module existed.
    `no_controls` IS the crude fit, so the two readings of one comparison
    cannot drift apart."""
    df, x, y, ctl = _frame(names, n=500, effect=-1.2, seed=12, confounder=1.0)
    res = multivariate.analyse(df, x, y, ctl)
    crude = res["crude"]["focal"]["log_estimate"]
    variants = {v["label"]: v["estimate"]
                for v in _axis(res["robustness"], "controls")["variants"]}
    assert variants["no_controls"] == pytest.approx(crude)


@DOMAINS
def test_a_frame_over_the_row_cap_says_it_was_skipped(names):
    """An axis that did not run and an axis that found nothing must never
    print the same way."""
    df, x, y, ctl = _frame(names, n=300, seed=13)
    big = pd.concat([df] * 2, ignore_index=True)
    original = multivariate.ROBUSTNESS_ROW_CAP
    multivariate.ROBUSTNESS_ROW_CAP = 400
    try:
        res = multivariate.analyse(big, x, y, ctl)
    finally:
        multivariate.ROBUSTNESS_ROW_CAP = original
    assert res["robustness"]["status"] == "skipped"
    assert "row cap" in res["robustness"]["reason"]


@DOMAINS
def test_turning_the_suite_off_is_explicit_not_silent(names):
    df, x, y, ctl = _frame(names, n=300, seed=14)
    res = multivariate.analyse(df, x, y, ctl, robustness_axes=())
    assert res["robustness"]["status"] == "skipped"
    assert res["robustness"]["verdict"] == sensitivity.INCONCLUSIVE


# ======================================================================
# ONE VOCABULARY, TWO PATHS
# ======================================================================
@DOMAINS
def test_the_bivariate_path_speaks_the_same_four_words(names):
    """`pearson_diagnostics` computed outlier and estimator sensitivity in a
    private vocabulary for as long as it has existed. Both paths now judge
    through `sensitivity.judge`."""
    df, x, y, _ = _frame(names, n=400, seed=15)
    diag = verification_engine.pearson_diagnostics(df[x], df[y])
    rob = diag["robustness"]
    assert rob["verdict"] in (sensitivity.STABLE, sensitivity.FRAGILE,
                              sensitivity.INCONCLUSIVE)
    assert {a["axis"] for a in rob["axes"]} == {"outliers", "test"}
    # and it says which axes a two-column correlation cannot reach
    assert {e["axis"] for e in rob["not_tested"]} == {
        "controls", "cleaning", "split", "seed", "spec"}
    assert diag["violations"] is not None          # the old contract survives


@DOMAINS
def test_the_bivariate_path_reaches_fragile_too(names):
    df, x, y, _ = _frame(names, n=300, effect=-0.05, seed=16, leverage=6)
    diag = verification_engine.pearson_diagnostics(df[x], df[y])
    assert diag["robustness"]["verdict"] == sensitivity.FRAGILE
    assert diag["robustness"]["failure_conditions"]
