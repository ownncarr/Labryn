"""THE ROBUSTNESS LAYER — seven axes, every one a deterministic re-computation.

WHAT THIS IS FOR
----------------
A conclusion is the number a model reports plus the analyst choices that
produced it: which rows were dropped, which covariates were held, which half of
the data was looked at, which functional form was assumed. This module
re-computes the SAME estimate under alternatives to each of those choices and
compares the numbers itself.

THE ONE RULE THAT DEFINES THIS MODULE
-------------------------------------
**No axis asks a model whether a finding holds.** Every verdict below is a
comparison between numbers this harness re-computed. A robustness pass that
consults an LLM manufactures agreement -- it is strictly worse than no pass at
all, because it carries the authority of a check while being a second opinion
written by the same writer. Nothing here takes a string from a model, and
``robustness()`` has no parameter a model could use to supply one.

THE VOCABULARY, AND WHY IT HAS FOUR WORDS AND NOT THREE
-------------------------------------------------------
The user asked for ``stable / fragile / inconclusive``. Those three are what
the REPORT says. Internally an axis can also be ``not_applicable``, and
collapsing that into ``inconclusive`` would be a lie in the other direction: a
deterministic least-squares fit has no seed, and calling its seed sensitivity
"inconclusive" every single time turns the word into wallpaper. An axis with
nothing to probe says so and is NAMED under "not tested", which is the section
a reader needs most and the one a decorative robustness layer never prints.

    stable          >= 2 usable re-computations, no flip, and the movement is
                    inside the sampling interval the primary already declares.
    fragile         some re-computation flips the SIGN of the estimate or flips
                    it across the significance threshold. The variant is named.
    inconclusive    fewer than two usable re-computations (we could not probe
                    it), OR no flip but the estimate moved further than the
                    primary interval is wide (the choice matters more than the
                    noise; we just cannot say which side it lands on).
    not_applicable  there is nothing on this axis to vary. Named, never counted
                    as agreement.

WHY "MOVED MORE THAN THE INTERVAL IS WIDE" IS INCONCLUSIVE AND NOT STABLE
-------------------------------------------------------------------------
A confidence interval is a statement about how much the estimate would move if
the ROWS were resampled. If swapping one arbitrary analyst choice moves it
further than that, the choice is a larger source of variation than the data,
and the interval printed beside the headline understates the uncertainty. No
line has been crossed yet, so "fragile" would overstate it. "Stable" would
mean the opposite of what was measured.

SCALE
-----
Sign and spread are judged on the LINEAR scale (``Estimate.log_estimate``:
log-odds for a logistic fit, the slope itself for least squares), because that
is the scale on which the null is zero and the interval is symmetric. Comparing
odds-ratio spreads to odds-ratio interval widths is not wrong so much as
meaningless -- the scale is multiplicative.

Variants that change the UNITS of the estimate (a rank transform, a different
functional form) are marked ``comparable=False``: they are judged on sign and
significance flips only, because a spread between two different scales is not
a distance.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Iterable, Optional, Sequence

import numpy as np
import pandas as pd

STABLE = "stable"
FRAGILE = "fragile"
INCONCLUSIVE = "inconclusive"
NOT_APPLICABLE = "not_applicable"

#: The axes run unless a caller names a subset. ``spec`` is deliberately out,
#: and NOT for cost -- it was measured at 3 refits and 0.23 s against `split`'s
#: 6 and 0.39 s, so the cost argument for excluding it is simply false and the
#: comment that claimed it has been deleted.
#:
#: The real reason is that a spec flip is not the same EVENT as the other six.
#: Adding a quadratic term changes what the linear coefficient MEANS -- it
#: becomes the slope at zero rather than the average slope -- so a sign or
#: significance change there is a redefinition, not a failure to survive. The
#: other six axes all re-estimate THE SAME quantity on different rows or by a
#: different estimator, and only for those is "the conclusion did not survive"
#: the correct reading of a flip. A caller who wants a specification curve asks
#: for one and reads it as a curve.
DEFAULT_AXES = ("controls", "outliers", "cleaning", "test", "split", "seed")
ALL_AXES = DEFAULT_AXES + ("spec",)

#: A refit on fewer rows than this is not an alternative analysis, it is a
#: different and much weaker study. Below it the variant is recorded UNUSABLE
#: with the reason, which is how an axis earns `inconclusive` instead of
#: quietly dropping the evidence that would have contradicted it.
MIN_VARIANT_ROWS = 20


# ======================================================================
# THE TYPES
# ======================================================================
@dataclass(frozen=True)
class Variant:
    """One re-computation. ``estimate`` is on the LINEAR scale."""

    label: str
    estimate: Optional[float] = None
    p_value: Optional[float] = None
    n: int = 0
    comparable: bool = True
    reason: str = ""          # why it is unusable, when it is
    #: This variant's OWN confidence interval width, on the linear scale. Kept
    #: because the yardstick is the widest interval in play and not the
    #: primary's -- see `judge`.
    interval_width: Optional[float] = None

    @property
    def usable(self) -> bool:
        return self.estimate is not None and math.isfinite(self.estimate)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["usable"] = self.usable
        return d


@dataclass(frozen=True)
class AxisVerdict:
    axis: str
    verdict: str
    detail: str
    variants: list[Variant] = field(default_factory=list)
    flipped: list[str] = field(default_factory=list)
    spread: Optional[float] = None
    yardstick: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "axis": self.axis, "verdict": self.verdict, "detail": self.detail,
            "variants": [v.to_dict() for v in self.variants],
            "flipped": list(self.flipped),
            "spread": self.spread, "yardstick": self.yardstick,
        }


# ======================================================================
# THE JUDGE — one function, shared by every axis and by verification_engine
# ======================================================================
def judge(
    axis: str,
    *,
    estimate: Optional[float],
    p_value: Optional[float],
    interval_width: Optional[float],
    variants: Sequence[Variant],
    alpha: float = 0.05,
    applicable: bool = True,
    not_applicable_reason: str = "",
) -> AxisVerdict:
    """Turn one axis's re-computations into a verdict. No model, no heuristic.

    Kept as ONE function for every axis and every caller, because the defect
    this project keeps producing is two tables about one fact. A second copy of
    this rule living in the bivariate path would eventually call the same
    numbers something else.
    """
    if not applicable:
        return AxisVerdict(axis, NOT_APPLICABLE,
                           not_applicable_reason or "nothing on this axis varies",
                           list(variants))

    if estimate is None or not math.isfinite(estimate):
        return AxisVerdict(axis, INCONCLUSIVE,
                           "the primary estimate is not a finite number, "
                           "so nothing can be compared against it", list(variants))

    usable = [v for v in variants if v.usable]
    sig0 = p_value is not None and math.isfinite(p_value) and p_value < alpha
    flipped: list[str] = []
    for v in usable:
        if _sign(v.estimate) != _sign(estimate) and _sign(v.estimate) * _sign(estimate) != 0:
            flipped.append(f"{v.label} (sign: {estimate:.4g} -> {v.estimate:.4g})")
            continue
        sig = v.p_value is not None and math.isfinite(v.p_value) and v.p_value < alpha
        if sig != sig0:
            flipped.append(
                f"{v.label} (significance at alpha={alpha:g}: "
                f"p {_p(p_value)} -> {_p(v.p_value)})")
    # FLIPS ARE JUDGED BEFORE THE COUNT GATE, and the order is the whole point.
    #
    # One re-computation that reverses the sign SETTLES the axis -- the
    # conclusion demonstrably does not survive that choice, and no number of
    # additional agreeing variants would unsettle it. Asking for two first
    # would have filed the single decisive counter-example as "we could not
    # tell", which is the failure this vocabulary exists to prevent. Two are
    # required only to earn STABLE, where agreement is the claim and one
    # agreement is not evidence of it.
    if flipped:
        return AxisVerdict(
            axis, FRAGILE,
            "the conclusion does not survive this choice: " + "; ".join(flipped),
            list(variants), flipped)

    if len(usable) < 2:
        failed = "; ".join(f"{v.label}: {v.reason or 'no estimate'}"
                           for v in variants if not v.usable)
        why = (f"only {len(variants)} alternative(s) exist on this axis"
               if not failed else f"the rest did not produce an estimate ({failed})")
        return AxisVerdict(
            axis, INCONCLUSIVE,
            f"{len(usable)} of {len(variants)} re-computation(s) were usable and none "
            f"contradicted the result, which is not enough to call it stable: {why}",
            list(variants))

    # THE YARDSTICK IS THE WIDEST SAMPLING INTERVAL IN PLAY, not the primary's.
    #
    # The reason is structural rather than tuned. A fold that holds out a
    # quarter of the rows is fit on 75% of them, so its own interval is ~15%
    # wider, and the scatter ACROSS folds is the scatter of that wider
    # estimator. Judging it against the narrower full-sample interval measures
    # a quantity with a ruler that is too short by construction. Taking the
    # widest interval in play asks the question the rule means to ask -- "did
    # the estimate move further than sampling alone would have moved it?" --
    # and introduces no constant to fit.
    #
    # HOW MUCH IT ACTUALLY CHANGES: 1 verdict in 144. Measured, working tree,
    # three axes x four sample sizes (300 -> 50,000) x twelve draws, counting
    # the cases whose spread exceeds the primary's width but not the widest.
    # That band is the entire effect of this choice, and on clean data almost
    # nothing lands in it.
    #
    # It is kept because it is free -- the widths are already computed -- and
    # because the narrower ruler is simply the wrong one. It is NOT kept on the
    # strength of a story about rescuing large-n runs: the first version of
    # this comment claimed exactly that, having reasoned it rather than run it,
    # and the measurement above is what the claim was worth. The large-n
    # `inconclusive` that prompted the investigation has a different cause
    # entirely (tail-trimming attenuates a real slope) and this does not fix
    # it; see `ledgers/BUILD_ROBUST.md` Part 6.
    comparable = [v for v in usable if v.comparable]
    spread = yardstick = None
    widths = [w for w in [interval_width] + [v.interval_width for v in comparable]
              if w is not None and math.isfinite(w) and w > 0]
    if comparable and widths:
        values = [estimate] + [v.estimate for v in comparable]
        spread = float(max(values) - min(values))
        yardstick = float(max(widths))
        if spread > yardstick:
            return AxisVerdict(
                axis, INCONCLUSIVE,
                f"no re-computation crossed a decision boundary, but the estimate moved "
                f"{spread:.4g} across this axis while its confidence interval is only "
                f"{yardstick:.4g} wide -- the analyst choice moves the number more than "
                f"resampling the rows would, so the reported interval understates it",
                list(variants), spread=spread, yardstick=yardstick)

    return AxisVerdict(
        axis, STABLE,
        f"{len(usable)} re-computation(s), no sign or significance flip"
        + (f"; the estimate moved {spread:.4g} inside an interval {yardstick:.4g} wide"
           if spread is not None else "; movement not comparable on this axis, "
                                      "sign and significance only"),
        list(variants), spread=spread, yardstick=yardstick)


def _sign(x: Optional[float]) -> int:
    if x is None or not math.isfinite(x) or x == 0.0:
        return 0
    return 1 if x > 0 else -1


def _p(x: Optional[float]) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{x:.4g}"


# ======================================================================
# THE REFIT — one estimator, called once per variant
# ======================================================================
def _refit(df: "pd.DataFrame", feature: str, target: str,
           controls: Sequence[str], alpha: float) -> tuple[Optional[dict[str, Any]], str]:
    """The primary estimator, re-run on a perturbed frame. Deterministic."""
    from app.engines import multivariate

    if len(df) < MIN_VARIANT_ROWS:
        return None, f"{len(df)} rows is below the {MIN_VARIANT_ROWS}-row floor"
    try:
        fit = multivariate.adjusted_association(df, feature, target, controls, alpha=alpha)
    except Exception as e:  # pragma: no cover - an estimator that raises is a failed variant
        return None, f"the refit raised {type(e).__name__}: {e}"
    if not fit.available or fit.focal is None:
        return None, (fit.reason or "the refit produced no estimate")
    f = fit.focal
    lo, hi = sorted((f.ci_low, f.ci_high))
    if f.null_value == 1.0:            # odds ratio -> onto the linear scale
        width = (math.log(hi) - math.log(lo)) if lo > 0 and hi > 0 else None
    else:
        width = hi - lo
    return {"estimate": float(f.log_estimate), "p_value": float(f.p_value),
            "n": int(f.n), "interval_width": width}, ""


def _variant(label: str, df, feature, target, controls, alpha,
             comparable: bool = True) -> Variant:
    got, why = _refit(df, feature, target, controls, alpha)
    if got is None:
        return Variant(label, comparable=comparable, reason=why)
    return Variant(label, got["estimate"], got["p_value"], got["n"], comparable,
                   interval_width=got["interval_width"])


# ======================================================================
# THE AXES — each one returns an AxisVerdict and nothing else
# ======================================================================
def _numeric(df: "pd.DataFrame", col: str) -> bool:
    return (col in df.columns and pd.api.types.is_numeric_dtype(df[col])
            and df[col].nunique(dropna=True) > 2)


def _binaryish(df: "pd.DataFrame", col: str) -> bool:
    return col in df.columns and df[col].nunique(dropna=True) <= 2


def _z(series: "pd.Series") -> "np.ndarray":
    v = pd.to_numeric(series, errors="coerce").to_numpy(float)
    sd = np.nanstd(v)
    return np.abs((v - np.nanmean(v)) / (sd if sd else 1.0))


def _axis_outliers(df, feature, target, controls, alpha, judge_kw) -> AxisVerdict:
    """Drop / winsorise the extreme tail of the columns the effect is about.

    Deterministic: the quantile cut is a function of the data, not of a draw.
    """
    cols = [c for c in (feature, target) if _numeric(df, c)]
    if not cols:
        return judge("outliers", variants=[], applicable=False,
                     not_applicable_reason="neither the feature nor the target is a "
                                           "continuous numeric column, so there is no "
                                           "tail to trim", **judge_kw)
    stacked = np.vstack([_z(df[c]) for c in cols])
    # A row with no measurable value on either column has no distance from the
    # centre, so it is not a tail row. `nanmax` over an all-NaN row warns and
    # returns NaN, and a NaN would then fall on the wrong side of every
    # comparison below; listwise deletion in the refit removes these rows
    # anyway, so scoring them zero changes nothing except the warning.
    joint = np.where(np.isnan(stacked).all(axis=0), 0.0,
                     np.nanmax(np.where(np.isnan(stacked), -np.inf, stacked), axis=0))
    variants: list[Variant] = []
    for pct in (0.01, 0.05):
        cut = np.nanquantile(joint, 1.0 - pct)
        keep = df.loc[joint <= cut]
        variants.append(_variant(f"drop_top_{pct:.0%}", keep, feature, target, controls, alpha))
    w = df.copy()
    for c in cols:
        lo, hi = w[c].quantile(0.05), w[c].quantile(0.95)
        w[c] = w[c].clip(lo, hi)
    variants.append(_variant("winsorise_5pct", w, feature, target, controls, alpha))
    return judge("outliers", variants=variants, **judge_kw)


def _axis_cleaning(df, feature, target, controls, alpha, judge_kw) -> AxisVerdict:
    """Alternate missing-data strategies. The primary is listwise deletion."""
    used = [c for c in [feature, target, *controls] if c in df.columns]
    missing = {c: int(df[c].isna().sum()) for c in used}
    if not any(missing.values()):
        return judge("cleaning", variants=[], applicable=False,
                     not_applicable_reason="no missing values in the columns this "
                                           "estimate uses, so every cleaning strategy "
                                           "gives the same rows", **judge_kw)
    variants: list[Variant] = []

    imputed = df.copy()
    for c in used:
        if not imputed[c].isna().any():
            continue
        if pd.api.types.is_numeric_dtype(imputed[c]):
            imputed[c] = imputed[c].fillna(imputed[c].median())
        else:
            mode = imputed[c].mode(dropna=True)
            if len(mode):
                imputed[c] = imputed[c].fillna(mode.iloc[0])
    variants.append(_variant("impute_median_or_mode", imputed, feature, target, controls, alpha))

    # Drop the CONTROLS that carry the missingness instead of the rows that
    # carry it -- the other end of the same trade, and the one an analyst
    # actually reaches for when a covariate is half empty.
    keep_controls = [c for c in controls if not missing.get(c)]
    if list(keep_controls) != list(controls):
        variants.append(_variant("drop_controls_with_missing", df, feature, target,
                                 keep_controls, alpha))

    # Missingness as information: an indicator column per incomplete control.
    flagged = df.copy()
    added: list[str] = []
    for c in controls:
        if missing.get(c):
            name = f"__missing_{c}"
            flagged[name] = flagged[c].isna().astype(int)
            if pd.api.types.is_numeric_dtype(flagged[c]):
                flagged[c] = flagged[c].fillna(flagged[c].median())
            added.append(name)
    if added:
        variants.append(_variant("missing_indicator", flagged, feature, target,
                                 [*controls, *added], alpha))
    return judge("cleaning", variants=variants, **judge_kw)


def _axis_controls(df, feature, target, controls, alpha, judge_kw) -> AxisVerdict:
    """Drop the controls one at a time, and all at once.

    THE CRUDE FIT IS ONE OF THE VARIANTS, deliberately. `multivariate`'s
    existing reversal check already compares crude against adjusted; making it
    literally the ``no_controls`` variant here means the two cannot disagree.
    Leave-one-out is the part that is new, and it is what tells a reader WHICH
    covariate the conclusion is resting on.
    """
    controls = list(controls)
    if not controls:
        return judge("controls", variants=[], applicable=False,
                     not_applicable_reason="the estimate holds nothing fixed, so there "
                                           "is no control set to perturb", **judge_kw)
    variants = [_variant("no_controls", df, feature, target, (), alpha)]
    if len(controls) > 1:
        for c in controls:
            rest = [x for x in controls if x != c]
            variants.append(_variant(f"without_{c}", df, feature, target, rest, alpha))
    return judge("controls", variants=variants, **judge_kw)


def _axis_test(df, feature, target, controls, alpha, judge_kw) -> AxisVerdict:
    """Rank-based re-estimation: the same claim, a different estimator.

    A rank transform is the deterministic, distribution-free counterpart of the
    parametric fit. It changes the UNITS, so these variants are judged on sign
    and significance only.
    """
    variants: list[Variant] = []
    if _numeric(df, feature):
        r = df.copy()
        r[feature] = r[feature].rank()
        variants.append(_variant("rank_feature", r, feature, target, controls, alpha,
                                 comparable=False))
    if _numeric(df, target):
        r = df.copy()
        r[target] = r[target].rank()
        variants.append(_variant("rank_target", r, feature, target, controls, alpha,
                                 comparable=False))
    numeric_all = [c for c in [feature, target, *controls] if _numeric(df, c)]
    if len(numeric_all) > 1:
        r = df.copy()
        for c in numeric_all:
            r[c] = r[c].rank()
        variants.append(_variant("rank_all_numeric", r, feature, target, controls, alpha,
                                 comparable=False))
    if not variants:
        return judge("test", variants=[], applicable=False,
                     not_applicable_reason="no continuous column to rank-transform, so "
                                           "the rank-based estimator is the same test",
                     **judge_kw)
    return judge("test", variants=variants, **judge_kw)


def _axis_split(df, feature, target, controls, alpha, judge_kw) -> AxisVerdict:
    """Deterministic subsamples. NO RANDOM SPLIT, on purpose.

    A random train/test split would make this axis depend on a draw, and then
    the axis would need its own seed sensitivity -- robustness about robustness.
    Four contiguous quarters held out in turn, plus the two strided halves,
    answer the same question ("would a different slice of these rows have said
    something else?") and give the same answer twice in a row.
    """
    n = len(df)
    if n < 4 * MIN_VARIANT_ROWS:
        return judge("split", variants=[], applicable=False,
                     not_applicable_reason=f"{n} rows cannot be split into folds that "
                                           f"each clear the {MIN_VARIANT_ROWS}-row floor",
                     **judge_kw)
    idx = np.arange(n)
    bounds = np.linspace(0, n, 5).astype(int)
    variants = [
        _variant(f"without_block_{k + 1}",
                 df.iloc[np.r_[idx[:bounds[k]], idx[bounds[k + 1]:]]],
                 feature, target, controls, alpha)
        for k in range(4)
    ]
    variants += [
        _variant("even_rows", df.iloc[idx[0::2]], feature, target, controls, alpha),
        _variant("odd_rows", df.iloc[idx[1::2]], feature, target, controls, alpha),
    ]
    return judge("split", variants=variants, **judge_kw)


def _axis_seed(df, feature, target, controls, alpha, judge_kw,
               stochastic: bool = False) -> AxisVerdict:
    """Does the answer depend on a random draw?

    For a deterministic estimator the honest answer is "there is no seed", and
    this says so having CHECKED: the fit is repeated under a different global
    RNG state and the two estimates are compared. That is two refits, and it is
    the difference between a claim and a measurement.
    """
    state = np.random.get_state()
    try:
        np.random.seed(20260919)
        a = _variant("reseeded_a", df, feature, target, controls, alpha)
        np.random.seed(1)
        b = _variant("reseeded_b", df, feature, target, controls, alpha)
    finally:
        np.random.set_state(state)
    if not stochastic and a.usable and b.usable and a.estimate == b.estimate:
        return judge("seed", variants=[a, b], applicable=False,
                     not_applicable_reason="the estimator is deterministic -- two fits "
                                           "under different global RNG states returned "
                                           "bit-identical estimates, so no seed exists "
                                           "for this result to depend on", **judge_kw)
    return judge("seed", variants=[a, b], **judge_kw)


def _axis_spec(df, feature, target, controls, alpha, judge_kw) -> AxisVerdict:
    """Alternate functional forms. Off by default; see DEFAULT_AXES."""
    variants: list[Variant] = []
    if _numeric(df, feature):
        q = df.copy()
        q["__sq"] = pd.to_numeric(q[feature], errors="coerce") ** 2
        variants.append(_variant("plus_quadratic_feature", q, feature, target,
                                 [*controls, "__sq"], alpha, comparable=False))
    if _numeric(df, target) and pd.to_numeric(df[target], errors="coerce").min() > -1:
        lg = df.copy()
        lg[target] = np.log1p(pd.to_numeric(lg[target], errors="coerce"))
        variants.append(_variant("log1p_target", lg, feature, target, controls, alpha,
                                 comparable=False))
    first = next((c for c in controls if _numeric(df, c) or _binaryish(df, c)), None)
    if first is not None and _numeric(df, feature):
        x = df.copy()
        x["__inter"] = (pd.to_numeric(x[feature], errors="coerce")
                        * pd.to_numeric(x[first], errors="coerce"))
        if x["__inter"].notna().any():
            variants.append(_variant(f"plus_interaction_{first}", x, feature, target,
                                     [*controls, "__inter"], alpha, comparable=False))
    if not variants:
        return judge("spec", variants=[], applicable=False,
                     not_applicable_reason="no alternative functional form is defined "
                                           "for these column types", **judge_kw)
    return judge("spec", variants=variants, **judge_kw)


_AXES: dict[str, Callable[..., AxisVerdict]] = {
    "controls": _axis_controls,
    "outliers": _axis_outliers,
    "cleaning": _axis_cleaning,
    "test": _axis_test,
    "split": _axis_split,
    "seed": _axis_seed,
    "spec": _axis_spec,
}


# ======================================================================
# THE ENTRY POINT
# ======================================================================
def robustness(
    source: Any,
    feature: str,
    target: str,
    controls: Sequence[str] = (),
    *,
    alpha: float = 0.05,
    axes: Optional[Iterable[str]] = None,
    stochastic: bool = False,
) -> dict[str, Any]:
    """Re-compute one estimate across every requested axis. JSON-serialisable.

    Returns ``{status, verdict, confidence, primary, axes, failure_conditions,
    not_tested, refits}``. ``status`` is ``"error"`` only when the PRIMARY fit
    could not be produced -- an axis that fails is a verdict, not an error.
    """
    from app.engines import multivariate

    names = [a for a in (axes if axes is not None else DEFAULT_AXES) if a in _AXES]
    controls = list(controls)
    try:
        df = source if isinstance(source, pd.DataFrame) else multivariate._read_frame(source)
    except Exception as e:
        return {"status": "error", "reason": f"Dataset could not be read: {e}",
                "verdict": INCONCLUSIVE, "axes": [], "refits": 0,
                "failure_conditions": [], "not_tested": []}

    primary, why = _refit(df, feature, target, controls, alpha)
    if primary is None:
        return {"status": "error", "reason": why, "verdict": INCONCLUSIVE,
                "axes": [], "refits": 1, "failure_conditions": [],
                "not_tested": [
                    {"axis": a, "reason": "the primary estimate does not exist, so there "
                                          "is nothing to perturb"} for a in names]}

    judge_kw = {"estimate": primary["estimate"], "p_value": primary["p_value"],
                "interval_width": primary["interval_width"], "alpha": alpha}

    results: list[AxisVerdict] = []
    for name in names:
        fn = _AXES[name]
        kw = {"stochastic": stochastic} if name == "seed" else {}
        try:
            results.append(fn(df, feature, target, controls, alpha, judge_kw, **kw))
        except Exception as e:  # pragma: no cover - an axis that raises is inconclusive
            results.append(AxisVerdict(name, INCONCLUSIVE,
                                       f"the axis could not be evaluated: "
                                       f"{type(e).__name__}: {e}"))

    tested = [r for r in results if r.verdict != NOT_APPLICABLE]
    if any(r.verdict == FRAGILE for r in tested):
        overall = FRAGILE
    elif not tested or any(r.verdict == INCONCLUSIVE for r in tested):
        overall = INCONCLUSIVE
    else:
        overall = STABLE
    confidence = ("high" if overall == STABLE and len(tested) >= 4
                  else "moderate" if overall == STABLE else "low")

    refits = 1 + sum(len(r.variants) for r in results)
    return {
        "status": "ok",
        "verdict": overall,
        "confidence": confidence,
        "primary": {**primary, "feature": feature, "target": target,
                    "controls": controls, "alpha": alpha},
        "axes": [r.to_dict() for r in results],
        "failure_conditions": [f"{r.axis}: {f}" for r in results for f in r.flipped],
        "not_tested": [{"axis": r.axis, "reason": r.detail}
                       for r in results if r.verdict == NOT_APPLICABLE]
        + [{"axis": a, "reason": "not in the requested axis set"}
           for a in ALL_AXES if a not in names],
        "refits": refits,
    }


def report(rob: Optional[dict[str, Any]]) -> str:
    """The block a harness appends to an answer. Written for a reader, not a model."""
    if not rob or rob.get("status") != "ok":
        return ""
    p = rob.get("primary") or {}
    lines = [
        f"ROBUSTNESS (the harness, not you): {str(rob['verdict']).upper()}   "
        f"confidence: {rob.get('confidence')}",
        f"  PRIMARY   {p.get('feature')} -> {p.get('target')}  "
        f"estimate = {p.get('estimate'):.6g}  p = {_p(p.get('p_value'))}  n = {p.get('n')}  "
        f"controls = {p.get('controls') or 'none'}",
    ]
    for a in rob.get("axes", []):
        word = "not tested" if a["verdict"] == NOT_APPLICABLE else a["verdict"].upper()
        lines.append(f"  {a['axis']:<9s} {word:<13s} {a['detail']}")
    fails = rob.get("failure_conditions") or []
    lines.append("  FAILURE CONDITIONS: " + ("; ".join(fails) if fails else
                 "none found on the axes that were tested"))
    lines.append(f"  {rob.get('refits')} re-computations, every one deterministic; "
                 f"no model was asked whether the finding holds.")
    return "\n".join(lines)
