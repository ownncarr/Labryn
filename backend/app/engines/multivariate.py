"""Multivariate testing — the tools behind the confounding prose.

Why this exists
---------------
Until this module, Labrynn's whole measuring surface was bivariate:
``test_hypothesis(path, feature, target)`` has no covariate parameter anywhere
in the codebase, while ``SYSTEM_RULES`` spends 673 words instructing the model
about confounders, subgroups and Simpson's paradox. The model was asked to
reason about adjustment with no tool that could adjust anything, so an agent
that pre-registered "adjusted odds ratio > 1.0" was answered with a Pearson r —
a statistic that cannot express an odds ratio at all.

On the audit's Simpson's-paradox file (support_tickets vs churn, aggregate
r = -0.34 p = 1e-34, within every plan tier ~0) the old path reported
"tickets are protective, p = 1e-34". This module reports an adjusted odds
ratio of ~1.00 with a CI covering 1, three per-stratum estimates that all cover
1, and a ``confounded`` reversal verdict naming plan_tier.

What it computes
----------------
  ``adjusted_association``   effect of ``feature`` on ``target`` holding
                             ``controls`` fixed. Binary target -> logistic
                             regression fitted by IRLS, reported as an ODDS
                             RATIO with a Wald CI. Continuous target -> OLS,
                             reported as a coefficient with a t CI.
  ``stratified_association`` the same effect computed separately inside every
                             level of ``stratify_by``.
  ``check_sign_reversal``    compares the crude estimate against the adjusted
                             and per-stratum ones and returns an explicit
                             verdict: ``reversal`` / ``confounded`` /
                             ``attenuated`` / ``stable`` / ``inconclusive``.
  ``analyse``                the single call the harness should make. Runs all
                             three and returns one JSON-serialisable dict.

Design notes that are load-bearing
----------------------------------
  * No statsmodels. It is not installed and this needs no dependency: logistic
    regression by IRLS gives the observed information matrix for free, which is
    exactly where the standard errors come from. numpy + scipy only, both
    already required.
  * Separation and non-convergence are REPORTED, never silently smoothed. A
    per-column relative ridge (see :func:`_ridge`) keeps the Hessian invertible
    without touching a standard error at any scale; when the fit does not
    converge, ``converged`` is False and the caller is told the estimates are
    not usable rather than handed a plausible-looking number.
  * Missingness is EXPLICIT. A missing predictor drops its row and the drop is
    counted in ``n_dropped`` and itemised in ``diagnostics.missing_by_column``;
    it is never absorbed into a dummy's reference level, and it never decides
    whether a column is read as a number or as a set of levels.
  * Collinearity is REFUSED in both the logistic and the OLS path. A design that
    is not identified has no coefficient to report, and reporting one anyway is
    how "coef 0.30, p = 1.0" was returned for a true effect of 1.51.
  * The crude estimate is computed with the SAME estimator as the adjusted one
    (logistic on feature alone, not Pearson). Comparing a Pearson r against a
    logistic OR would make every comparison a units artefact rather than a
    confounding signal.
  * Nothing here calls a model. Every number is arithmetic over the user's rows.
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Optional, Sequence, Union

import numpy as np
import pandas as pd
from scipy import stats

from app.engines import magnitude

logger = logging.getLogger("labrynn.multivariate")

# Dense categorical x categorical association allocates one cell per distinct
# level pair. Real user files often contain IDs, emails, URLs or free text that
# are not obvious identifiers after filtering; a preflight cap keeps exploratory
# mapping from turning one bad pair into a multi-billion-cell table.
MAX_CATEGORICAL_ASSOCIATION_CELLS = 1_000_000

#: Maximum distinct levels a categorical predictor may have before it is
#: refused. 60 dummies on a 200-row file is not a model, it is memorisation.
MAX_LEVELS = 30

#: Minimum rows a stratum needs before an estimate is attempted in it.
MIN_STRATUM_ROWS = 20


# ======================================================================
# RESULT TYPES
# ======================================================================
@dataclass
class Estimate:
    """One coefficient, on the scale the effect measure names.

    ``estimate``/``ci_low``/``ci_high`` are odds ratios when
    ``effect_measure == "odds_ratio"`` and raw slopes when it is
    ``"coefficient"``. ``log_estimate`` always carries the value on the linear
    scale, which is the one that is symmetric and the one a sign test must use.
    """

    term: str
    effect_measure: str          # "odds_ratio" | "coefficient"
    estimate: float
    ci_low: float
    ci_high: float
    p_value: float
    std_error: float
    log_estimate: float          # log(OR) for logistic, == estimate for OLS
    n: int
    null_value: float            # 1.0 for an OR, 0.0 for a coefficient
    #: How ``p_value`` was computed. "wald" is this term against the null. For a
    #: feature with several dummies the focal p is the JOINT test over all of
    #: them, and this says so -- a caller that reports the number is entitled to
    #: know which hypothesis it tests.
    p_value_kind: str = "wald"
    #: This term's own Wald p, kept when ``p_value`` carries the joint one.
    term_p_value: Optional[float] = None

    @property
    def direction(self) -> str:
        """"positive" / "negative" / "null" on the linear scale."""
        if not math.isfinite(self.log_estimate) or self.log_estimate == 0.0:
            return "null"
        return "positive" if self.log_estimate > 0 else "negative"

    @property
    def significant(self) -> bool:
        return math.isfinite(self.p_value) and self.p_value < 0.05

    @property
    def ci_covers_null(self) -> bool:
        lo, hi = sorted((self.ci_low, self.ci_high))
        return lo <= self.null_value <= hi

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["direction"] = self.direction
        d["significant"] = self.significant
        d["ci_covers_null"] = self.ci_covers_null
        return d


@dataclass
class FitResult:
    """One model fit. ``available`` False means no estimate exists — read
    ``reason`` and stop; there is deliberately no fallback number."""

    available: bool
    model: str = ""                       # "logistic" | "ols"
    effect_measure: str = ""
    focal: Optional[Estimate] = None      # the effect of the feature
    terms: list[Estimate] = field(default_factory=list)
    n: int = 0
    n_dropped: int = 0
    converged: bool = True
    controls: list[str] = field(default_factory=list)
    reason: str = ""
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "model": self.model,
            "effect_measure": self.effect_measure,
            "focal": self.focal.to_dict() if self.focal else None,
            "terms": [t.to_dict() for t in self.terms],
            "n": self.n,
            "n_dropped": self.n_dropped,
            "converged": self.converged,
            "controls": list(self.controls),
            "reason": self.reason,
            "diagnostics": dict(self.diagnostics),
        }


# ======================================================================
# DATA PREPARATION
# ======================================================================
def _read_frame(source: Union[str, Path, "pd.DataFrame"], max_rows: int = 200_000) -> pd.DataFrame:
    """Accept a DataFrame or a path. Path reading is shared with the
    verification engine's independent channel so both see the same rows."""
    if isinstance(source, pd.DataFrame):
        return source
    from app.engines.verification_engine import _read_sample

    return _read_sample(Path(source), max_rows=max_rows)


def _binary_encode(series: pd.Series) -> tuple[Optional[pd.Series], Optional[str]]:
    """Map a two-level column to 0/1. Returns (encoded, positive_label)."""
    values = pd.Series(series).dropna()
    levels = list(pd.unique(values))
    if len(levels) != 2:
        return None, None
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.notna().all():
        lo, hi = sorted(float(v) for v in pd.unique(numeric))
        encoded = pd.to_numeric(series, errors="coerce").map({lo: 0.0, hi: 1.0})
        return encoded, str(hi)
    ordered = sorted(str(v) for v in levels)
    encoded = pd.Series(series).astype(str).map({ordered[0]: 0.0, ordered[1]: 1.0})
    encoded[pd.Series(series).isna()] = np.nan
    return encoded, ordered[1]


def _numeric_fraction(series: pd.Series) -> float:
    """Share of the PRESENT values that are numbers.

    Denominator is the non-null count, not the row count. Dividing by the row
    count conflated missingness with non-numeric-ness: a clean numeric column
    with 5.1% NaN scored 0.949 and was re-read as a categorical, which turned a
    per-unit odds ratio into a level contrast under the same label — measured at
    1.29 with 4.9% missing and 6.09 with 5.1%, from the same data.
    """
    present = int(series.notna().sum())
    if present == 0:
        return 0.0
    return float(int(pd.to_numeric(series, errors="coerce").notna().sum()) / present)


#: Below this share of numeric values a column is text that happens to contain
#: some numbers; above it, it is a number column that contains some sentinels.
MIN_NUMERIC_FRACTION = 0.5

#: How many DISTINCT non-numeric tokens an otherwise-numeric column may carry
#: before they stop looking like missing-value codes and start looking like
#: levels.
MAX_SENTINEL_TOKENS = 8

#: ...and the share of the present values ONE such token may cover. A count on
#: its own left the cliff intact one token further out: at NINE distinct codes
#: (`N/A, na, NA, -, --, ?, null, missing, unknown` is nine) the 0.95 cut bit
#: again, and the same data reported an odds ratio of 1.5673 at 4.9% codes and
#: 13.1338 at 5.1% -- an 8.4x change from a 0.2-percentage-point change, both
#: `status: ok`, both labelled `odds_ratio`. A missing-value code is RARE; a
#: level of a three-level variable covers about a third of the rows. Counting
#: was the wrong measurement.
MAX_SENTINEL_SHARE = 0.02


def _non_numeric_tokens(series: pd.Series) -> list[str]:
    """The distinct values that are present but do not parse as numbers."""
    s = pd.Series(series)
    stuck = s[s.notna() & pd.to_numeric(s, errors="coerce").isna()]
    return sorted({str(v) for v in pd.unique(stuck)})


def _is_numeric_column(series: pd.Series) -> bool:
    """Numeric enough to enter the design matrix as a slope rather than dummies.

    The threshold is on the *coercible* fraction of present values, not the
    dtype: a CSV column of integers read as object must still be a slope, and a
    column of mostly-text with a few stray numbers must not be.

    THE 0.95 HARD CUT WAS THE BUG, NOT ONLY THE DENOMINATOR. Fixing the
    denominator (:func:`_numeric_fraction`) closed the cliff for NaN and left it
    open, verbatim, for a non-numeric TOKEN: the same ten-value column with
    "N/A" sprinkled in reported a per-unit odds ratio of 1.2933 at 4.9% "N/A"
    and a LEVEL CONTRAST of 9.3158 at 5.1% -- a 7.2x change in the reported
    number from a 0.2-percentage-point change in the data, under the same label,
    with available=True, n=4000, n_dropped=0 and no caveat.

    "N/A" is missing data. It is not a level of a numeric variable, and no share
    of it should turn a slope into a contrast. So a column whose present values
    are mostly numbers, with a small CLOSED SET of non-numeric tokens, stays
    numeric at any share, and those tokens drop out through the same row filter
    every other missing value uses -- itemised in
    ``diagnostics.non_numeric_by_column``. The remaining line is at
    ``MIN_NUMERIC_FRACTION``, where the column stops being numbers-with-codes,
    and at ``MAX_SENTINEL_TOKENS``, where the tokens stop being codes at all.

    ``nunique > 2`` was a second silent switch of the same kind: a dose column of
    0/100 was dummied while 0/50/100 got a slope, from the same variable. Two
    distinct numbers carry a slope perfectly well (it is the level contrast
    divided by the gap), so the rule is ``>= 2``.
    """
    coerced = pd.to_numeric(series, errors="coerce")
    if int(coerced.nunique()) < 2:
        return False
    fraction = _numeric_fraction(series)
    if fraction > 0.95:
        return True
    if fraction < MIN_NUMERIC_FRACTION:
        return False
    tokens = _non_numeric_tokens(series)
    if len(tokens) <= MAX_SENTINEL_TOKENS:
        return True
    # Many distinct tokens, each of them rare: still missing-value codes.
    s = pd.Series(series)
    present = int(s.notna().sum())
    if present == 0:
        return False
    counts = s[s.notna() & pd.to_numeric(s, errors="coerce").isna()].astype(str).value_counts()
    return bool(len(counts) and float(counts.max()) / present <= MAX_SENTINEL_SHARE)


def _design_columns(df: pd.DataFrame, name: str) -> tuple[list[str], pd.DataFrame, str]:
    """Turn one column into design-matrix column(s).

    Returns (column names, frame, kind) where kind is "numeric" or
    "categorical". Categoricals become drop-first dummies so the intercept
    absorbs the reference level.
    """
    series = df[name]
    if _is_numeric_column(series):
        return [name], pd.to_numeric(series, errors="coerce").to_frame(name), "numeric"
    as_str = series.astype(str).where(series.notna(), other=np.nan)
    levels = sorted(str(v) for v in pd.unique(as_str.dropna()))
    if len(levels) > MAX_LEVELS:
        raise ValueError(
            f"'{name}' has {len(levels)} distinct levels; refusing to fit "
            f"{len(levels) - 1} dummies (limit {MAX_LEVELS}). Bucket it first."
        )
    if not levels:
        # An all-missing column is not a constant one, and pointing the reader at
        # the wrong fix is worse than saying nothing: `diagnostics` is empty on
        # this path, so the missingness itemisation never reached the one case
        # that is entirely about missingness.
        raise ValueError(
            f"'{name}' has no value in any row ({int(series.isna().sum())} of {len(series)} "
            "are missing), so it cannot enter the model.")
    if len(levels) < 2:
        raise ValueError(
            f"'{name}' takes one value ({levels[0]!r}) in all "
            f"{int(series.notna().sum())} rows that have one, so it cannot enter the model.")
    dummies = pd.get_dummies(as_str, prefix=name, prefix_sep="=", dtype=float)
    reference = f"{name}={levels[0]}"
    keep = [c for c in dummies.columns if c != reference]
    out = dummies[keep].copy()
    # `dummy_na=False` gives a missing value an all-zero dummy row, which is
    # EXACTLY the encoding of the reference level — so a NaN silently became
    # level `a`, survived the caller's dropna() (no column was NaN), and the
    # odds ratio moved 2.72 -> 0.92 while n and n_dropped asserted the data was
    # complete. Missingness must be visible to the row filter, not absorbed
    # into a level nobody chose.
    missing = as_str.isna().to_numpy()
    if missing.any() and keep:
        out.loc[missing, :] = np.nan
    return list(keep), out, "categorical"


def _build_design(
    df: pd.DataFrame,
    feature: str,
    target: str,
    controls: Sequence[str],
) -> tuple[np.ndarray, np.ndarray, list[str], list[str], int, dict[str, Any]]:
    """Assemble (X with intercept, y, term names, focal term names, n_dropped, meta)."""
    missing = [c for c in [feature, target, *controls] if c not in df.columns]
    if missing:
        raise ValueError(f"Columns not present in the file: {missing}")
    if feature in controls:
        raise ValueError(f"'{feature}' is both the feature and a control.")
    if target in controls or target == feature:
        raise ValueError("The target cannot also be the feature or a control.")

    meta: dict[str, Any] = {}
    # Missingness is REPORTED, never inferred from n. `n_dropped` alone cannot
    # say which column cost the rows, and a reader who sees `n_dropped=0` beside
    # a column that is a quarter empty has been told something false.
    meta["missing_by_column"] = {
        c: int(df[c].isna().sum())
        for c in [feature, target, *controls]
        if int(df[c].isna().sum()) > 0
    }
    # A non-numeric token in a numeric column is missing data, and a reader who
    # is told n_dropped=400 without being told the 400 rows all said "N/A" has
    # been told a number, not a fact.
    non_numeric: dict[str, dict[str, Any]] = {}
    for c in [feature, target, *controls]:
        if not _is_numeric_column(df[c]):
            continue
        tokens = _non_numeric_tokens(df[c])
        if tokens:
            stuck = df[c].notna() & pd.to_numeric(df[c], errors="coerce").isna()
            non_numeric[c] = {"rows": int(stuck.sum()), "tokens": tokens[:10]}
    if non_numeric:
        meta["non_numeric_by_column"] = non_numeric

    y_raw = pd.to_numeric(df[target], errors="coerce")
    distinct = set(pd.unique(y_raw.dropna()))
    # Fraction of PRESENT values that are numeric — see _numeric_fraction. On
    # the row count, a clean continuous target with 10% NaN was refused as
    # "neither continuous nor two-level" while 4% NaN fitted fine.
    if _numeric_fraction(df[target]) > 0.95 and len(distinct) > 2:
        y = y_raw
        meta["target_kind"] = "continuous"
    else:
        encoded, positive = _binary_encode(df[target])
        if encoded is None:
            raise ValueError(
                f"'{target}' is neither continuous nor two-level, so neither a "
                "logistic nor a linear model applies. Recode it first."
            )
        y = encoded
        meta["target_kind"] = "binary"
        meta["positive_label"] = positive

    pieces: list[pd.DataFrame] = []
    names: list[str] = []
    focal: list[str] = []
    for name in [feature, *controls]:
        cols, frame, kind = _design_columns(df, name)
        pieces.append(frame)
        names.extend(cols)
        if name == feature:
            focal = list(cols)
            meta["feature_kind"] = kind
            # The remaining measure switch, made LOUD. Above MIN_NUMERIC_FRACTION
            # a mostly-numeric column keeps its slope; below it the same variable
            # is reported as a level contrast, which is a different quantity
            # under the same label. That is a real ambiguity in the data, so the
            # switch stays -- but it says so.
            share = _numeric_fraction(df[name])
            if kind == "categorical" and share > 0.2:
                meta["measure_switch"] = {
                    "column": name,
                    "numeric_fraction": round(share, 6),
                    "note": (f"{share:.1%} of the present values in {name!r} are numbers, but "
                             f"{len(_non_numeric_tokens(df[name]))} distinct non-numeric tokens "
                             "put it below the line, so it enters as LEVELS. The reported effect "
                             "is a contrast between two levels, not a per-unit slope."),
                }

    design = pd.concat(pieces, axis=1)
    design.insert(0, "(intercept)", 1.0)
    full = pd.concat([design, y.rename("__y__")], axis=1)
    before = len(full)
    full = full.replace([np.inf, -np.inf], np.nan).dropna()
    n_dropped = before - len(full)

    X = full[["(intercept)", *names]].to_numpy(dtype=float)
    y_arr = full["__y__"].to_numpy(dtype=float)
    return X, y_arr, ["(intercept)", *names], focal, n_dropped, meta


#: Condition number of the column-scaled design above which the fit is refused.
#: Perfect collinearity gives infinity; a healthy design with dummies and mixed
#: scales sits well under 1e4. Set far above anything legitimate so the check
#: only ever fires on a design that genuinely cannot be identified.
MAX_CONDITION_NUMBER = 1e8


def _collinearity_reason(X: np.ndarray, names: Sequence[str]) -> Optional[str]:
    """Why this design cannot be identified, if it cannot.

    The logistic path already refused collinear designs, by failing to converge.
    ``_fit_ols`` did not: ``inv(X'X + 1e-10 I)`` always succeeds and ``converged``
    was hardcoded True, so a control that was 2x the feature returned coef 0.30
    against a truth of 1.51 with **p = 1.0** — an available, confident, wrong
    answer. Since `socratic_engine` picks controls automatically by association
    strength, a derived or duplicated column is exactly what it selects.

    Columns are scaled to unit norm first so the check measures collinearity and
    not the fact that one predictor is in dollars and another in years.
    """
    scale = np.linalg.norm(X, axis=0)
    scale[scale == 0] = 1.0
    try:
        singular = np.linalg.svd(X / scale, compute_uv=False)
    except np.linalg.LinAlgError:
        return "The design matrix could not be decomposed, so the fit is not identified."
    if singular.size == 0 or not np.isfinite(singular).all() or singular[0] <= 0:
        return "The design matrix is degenerate, so no coefficient is identified."
    smallest = float(singular[-1])
    condition = float(singular[0]) / smallest if smallest > 0 else float("inf")
    if condition <= MAX_CONDITION_NUMBER:
        return None
    terms = ", ".join(str(n) for n in names if n != "(intercept)")
    return (
        f"The predictors are collinear (condition number {condition:.3g}): at least one of "
        f"[{terms}] is a linear combination of the others, so their separate effects are not "
        "identified. Any coefficient reported here would be arbitrary — drop the duplicated "
        "or derived control and refit."
    )


#: Variance-inflation factor of the FEATURE's own term above which its effect
#: is refused as unidentified.
#:
#: ``MAX_CONDITION_NUMBER`` alone was "numerically exact only". Measured, 200
#: replications per design, n=800, a true effect of +1.51 and a control
#: ``c = 2x + eps*noise``::
#:
#:   eps      cond      VIF(x)   SE ratio   sign-flipped   |error| > 0.5
#:   1e-7     4.0e+07   4.1e+14   706845    107/200        200/200
#:   1e-3     4.0e+03   4.0e+06     2004    107/200        200/200
#:   1e-1     4.0e+01   4.0e+02       20      4/200         99/200
#:   3e-1     1.4e+01   4.6e+01        6.8    0/200           8/200
#:   corr .9  4.4e+00   5.3e+00        2.3    0/200           0/200
#:
#: Not one of the top three rows was refused, and every one of them returned
#: available=True with ``check_sign_reversal`` asserting "confounded -- the
#: association is attributable to c, not to the feature" in 200/200 runs
#: against a real +1.51 effect. 50 is the line between the last unusable row
#: and the first usable one, and it keeps the legitimate 0.9-correlated control
#: (VIF 5.3) that an automatic confounder search selects all the time. A
#: condition number cannot do this job: it is a property of the whole design,
#: and a design that is degenerate among its CONTROLS can still identify the
#: feature perfectly.
MAX_FOCAL_VIF = 50.0

#: Above this the estimate is usable but visibly inflated, so it is reported.
NOTABLE_FOCAL_VIF = 10.0


def resolve_collinearity(
    X: np.ndarray, names: Sequence[str], focal_names: Sequence[str]
) -> tuple[np.ndarray, list[str], list[str], Optional[str]]:
    """Drop CONTROL columns that duplicate the rest of the design, before judging it.

    THE ORDER WAS THE BUG. `_collinearity_reason` is a property of the WHOLE
    design and it ran first, so it returned before `_focal_vif` was ever called
    and the feature's own identifiability was never computed. Measured: `x`
    independent of `c1`, `c2 = c1` exactly, truth 1.51 --

        available = False
        reason    = "The predictors are collinear (condition number 4.43e+16) ..."
        focal_vif = None                      <- never computed
        statsmodels on y ~ x + c1: x = 1.5881

    The refusal was safe but the mechanism was wrong, and `socratic_engine`
    picking controls by association strength is exactly the process that
    produces two near-duplicate CONTROLS around an orthogonal feature. A
    duplicated control is not a reason to refuse an analysis; it is a reason to
    drop the duplicate. The feature's own VIF then decides, which is the
    quantity the VIF docstring says decides.

    Returns ``(X, names, dropped, reason)``. ``reason`` is non-None only when a
    FOCAL term is the redundant one -- the feature really is a linear
    combination of the controls, and nothing can identify it.
    """
    scale = np.linalg.norm(X, axis=0)
    scale[scale == 0] = 1.0
    A = X / scale
    protect = {"(intercept)", *focal_names}
    # The FOCAL columns are deliberately not in this basis. A control that is
    # redundant only once the feature is in the design is collinear WITH THE
    # FEATURE -- holding it fixed removes the variation the question is about --
    # and that must be refused by `_focal_vif`, not silently dropped.
    seed = A[:, list(names).index("(intercept)")] if "(intercept)" in list(names) else None
    basis: list[np.ndarray] = ([seed / float(np.linalg.norm(seed))]
                               if seed is not None and float(np.linalg.norm(seed)) > 0 else [])
    redundant: list[int] = []
    for i, name in enumerate(names):
        v = A[:, i].astype(float).copy()
        for q in basis:
            v -= float(q @ v) * q
        # Columns are unit-norm, so this residual is the share of the column the
        # rest of the design cannot already produce.
        if float(np.linalg.norm(v)) <= 1e-7 and name not in protect:
            redundant.append(i)
        elif name not in protect:
            basis.append(v / float(np.linalg.norm(v)))
    if not redundant:
        return X, list(names), [], None
    keep = [i for i in range(len(names)) if i not in redundant]
    return X[:, keep], [names[i] for i in keep], [names[i] for i in redundant], None


def _focal_vif(X: np.ndarray, names: Sequence[str], focal_names: Sequence[str],
               ignore: Sequence[str] = ()) -> Optional[float]:
    """Largest variance-inflation factor among the feature's own terms.

    ``VIF_j = 1 / (1 - R2_j)`` from regressing column j on every other column.
    It is exactly the factor by which collinearity multiplies that term's
    variance, which is the quantity that decides whether the number is worth
    reporting at all.
    """
    worst = None
    for term in focal_names:
        if term not in list(names):
            continue
        j = list(names).index(term)
        # A NUISANCE regressor is not a rival explanation. A deterministic time
        # trend absorbs almost all the variance of a trending feature by
        # construction (R2 ~ 0.99, VIF ~ 157), and refusing on that would refuse
        # every detrended fit -- measured: 0 of 200 trend-stationary pairs were
        # fitted, so the gate had 0% power as well as 0% size. The VIF asks
        # whether the DATA controls can be told apart from the feature.
        skip = {j} | {list(names).index(c) for c in ignore if c in list(names)}
        others = [i for i in range(X.shape[1]) if i not in skip]
        if not others:
            continue
        beta, _cov, _dof, ok = _fit_ols(X[:, others], X[:, j])
        if not ok:
            return float("inf")
        column = X[:, j]
        centred = column - column.mean()
        ss_tot = float(centred @ centred)
        if ss_tot <= 0:
            return float("inf")
        resid = column - X[:, others] @ beta
        r2 = 1.0 - float(resid @ resid) / ss_tot
        vif = float("inf") if r2 >= 1.0 else 1.0 / max(1.0 - r2, 1e-15)
        if worst is None or vif > worst:
            worst = vif
    return worst


def _joint_test(
    beta: np.ndarray,
    cov: np.ndarray,
    names: Sequence[str],
    focal_names: Sequence[str],
    *,
    logistic: bool,
    dof: Optional[int] = None,
) -> Optional[dict[str, Any]]:
    """Block-Wald over ALL of the feature's terms, or None when there is one.

    ``_pick_focal`` reports the dummy furthest from the null, and reporting THAT
    term's p-value as the feature's is a max statistic quoted at its nominal
    level. Measured under a true null, 300 replications, n=600, one numeric
    control::

        levels   reported "significant"   joint block-Wald
             2                    4.3 %              4.3 %
             5                   17.0 %              5.3 %
            10                   24.3 %              3.3 %
            20                   33.3 %              3.0 %

    That reported column is the flat ``p_value`` ``agent_loop`` hands to
    Benjamini-Hochberg and to adjudication, so the multiplicity correction the
    harness applies is applied to a number that has already spent its alpha.
    The joint test asks the question the feature actually poses -- does this
    variable matter at all -- and it is one quadratic form over a block of the
    covariance both estimators already compute.
    """
    listed = list(names)
    idx = [listed.index(t) for t in focal_names if t in listed]
    if len(idx) < 2:
        return None
    b = np.asarray(beta, dtype=float)[idx]
    V = np.asarray(cov, dtype=float)[np.ix_(idx, idx)]
    if not (np.all(np.isfinite(b)) and np.all(np.isfinite(V))):
        return None
    try:
        stat = float(b @ np.linalg.solve(V, b))
    except np.linalg.LinAlgError:
        return None
    if not math.isfinite(stat) or stat < 0:
        return None
    k = len(idx)
    if logistic or not dof:
        return {"statistic": round(stat, 6), "df": k,
                "p_value": float(stats.chi2.sf(stat, k)),
                "kind": f"joint_wald_chi2(df={k})"}
    return {"statistic": round(stat, 6), "df": k, "dof": int(dof),
            "p_value": float(stats.f.sf(stat / k, k, max(int(dof), 1))),
            "kind": f"joint_wald_F(df={k},{int(dof)})"}


def _ridge(information: np.ndarray, factor: float = 1e-10) -> np.ndarray:
    """A tiny ridge scaled PER COLUMN, so it is negligible at every scale.

    The old absolute `1e-8 I` was negligible beside a predictor measured in
    units of 1 and comparable to the whole information carried by one measured
    in units of 1e-5 — it biased that column's standard error down by 9%, enough
    to move a p-value across 0.05. A flat fraction of trace/k has the same
    defect whenever the design mixes scales, because the intercept dominates the
    trace. Scaling each diagonal to itself is the only version that is invisible
    to units.
    """
    diagonal = np.abs(np.diag(information))
    return np.diag(factor * np.maximum(diagonal, np.finfo(float).tiny))


# ======================================================================
# ESTIMATORS
# ======================================================================
def _fit_logistic(X: np.ndarray, y: np.ndarray, max_iter: int = 60, tol: float = 1e-9):
    """IRLS / Newton-Raphson. Returns (beta, covariance, converged).

    The Hessian at the optimum IS the observed information, so the covariance
    matrix — and therefore every standard error and CI — falls out of the same
    loop that fits the model. That is the whole reason this needs no statsmodels.
    """
    n, k = X.shape
    beta = np.zeros(k)
    converged = False
    cov = np.full((k, k), np.nan)
    for _ in range(max_iter):
        eta = np.clip(X @ beta, -35.0, 35.0)
        mu = 1.0 / (1.0 + np.exp(-eta))
        w = np.clip(mu * (1.0 - mu), 1e-10, None)
        # A RELATIVE ridge. The old absolute 1e-8 was large compared with the
        # information carried by a small-scale predictor, and it biased the
        # standard error downward by 9% at sd(x)=1e-5 — enough to move p across
        # 0.05. Scaling it to trace(H)/k makes the term negligible at every
        # scale. It is not a penalty on the likelihood and does not make a
        # separated fit converge; collinearity is refused outright upstream.
        information = X.T @ (X * w[:, None])
        hessian = information + _ridge(information)
        gradient = X.T @ (y - mu)
        try:
            step = np.linalg.solve(hessian, gradient)
        except np.linalg.LinAlgError:
            break
        beta = beta + step
        if not np.all(np.isfinite(beta)):
            break
        if float(np.max(np.abs(step))) < tol:
            converged = True
            try:
                cov = np.linalg.inv(hessian)
            except np.linalg.LinAlgError:
                converged = False
            break
    # QUASI-complete separation DOES need the extra check, and the claim that it
    # did not was wrong. On `x = arange(200)/200, y = x > 0.5` with one adjacent
    # inversion, the eta clip at +/-35 and the w floor at 1e-10 collapse the
    # gradient to ~2e-14, the Newton step drops under `tol`, and the loop
    # declares convergence on a coefficient that is really running to infinity:
    # OR 6.3e+113 with a CI spanning 280 orders of magnitude, reported
    # available=True. statsmodels flags the same fit as non-converged.
    #
    # The test is on the linear predictor, not on |beta|: a legitimate fit on a
    # predictor with sd 1e-5 has a huge beta and an ordinary eta, while a
    # separated fit saturates eta whatever the scale. |eta| > 30 means a fitted
    # probability below 1e-13, which no identified maximum likelihood estimate
    # needs.
    if converged and float(np.max(np.abs(X @ beta))) > 30.0:
        converged = False
    return beta, cov, converged


def _fit_ols(X: np.ndarray, y: np.ndarray):
    """Closed-form OLS. Returns (beta, covariance, dof, converged)."""
    n, k = X.shape
    if n <= k:
        return np.full(k, np.nan), np.full((k, k), np.nan), 0, False
    xtx = X.T @ X
    try:
        # Per-column relative, for the same reason as the logistic ridge above.
        xtx_inv = np.linalg.inv(xtx + _ridge(xtx, 1e-12))
    except np.linalg.LinAlgError:
        return np.full(k, np.nan), np.full((k, k), np.nan), 0, False
    beta = xtx_inv @ (X.T @ y)
    residual = y - X @ beta
    dof = n - k
    sigma2 = float(residual @ residual) / dof
    return beta, sigma2 * xtx_inv, dof, True


def _estimates(
    beta: np.ndarray,
    cov: np.ndarray,
    names: Sequence[str],
    *,
    logistic: bool,
    n: int,
    dof: Optional[int] = None,
    alpha: float = 0.05,
) -> list[Estimate]:
    out: list[Estimate] = []
    crit = (
        stats.norm.ppf(1.0 - alpha / 2.0)
        if logistic
        else stats.t.ppf(1.0 - alpha / 2.0, max(dof or 1, 1))
    )
    for i, name in enumerate(names):
        if name == "(intercept)":
            continue
        b = float(beta[i])
        var = float(cov[i, i]) if np.isfinite(cov[i, i]) else float("nan")
        se = math.sqrt(var) if np.isfinite(var) and var >= 0 else float("nan")
        if math.isfinite(se) and se > 0:
            z = b / se
            p = (
                float(2.0 * stats.norm.sf(abs(z)))
                if logistic
                else float(2.0 * stats.t.sf(abs(z), max(dof or 1, 1)))
            )
            lo, hi = b - crit * se, b + crit * se
        else:
            p, lo, hi = float("nan"), float("nan"), float("nan")
        if logistic:
            out.append(Estimate(
                term=name, effect_measure="odds_ratio",
                estimate=float(np.exp(b)) if abs(b) < 700 else float("inf"),
                ci_low=float(np.exp(lo)) if np.isfinite(lo) and abs(lo) < 700 else float("nan"),
                ci_high=float(np.exp(hi)) if np.isfinite(hi) and abs(hi) < 700 else float("nan"),
                p_value=p, std_error=se, log_estimate=b, n=n, null_value=1.0,
            ))
        else:
            out.append(Estimate(
                term=name, effect_measure="coefficient", estimate=b,
                ci_low=lo, ci_high=hi, p_value=p, std_error=se,
                log_estimate=b, n=n, null_value=0.0,
            ))
    return out


def _pick_focal(
    terms: Sequence[Estimate],
    focal_names: Sequence[str],
    joint: Optional[dict[str, Any]] = None,
) -> Optional[Estimate]:
    """The feature's own effect.

    A one-hot feature has several terms; the reported focal estimate is the one
    furthest from the null, and the rest stay in ``terms`` so nothing is hidden.
    Its ``p_value`` is the JOINT test over the whole block when there is one --
    see :func:`_joint_test` for the measured size of reporting the max instead.
    The term's own p survives as ``term_p_value``, and ``p_value_kind`` names
    which hypothesis the headline p tests.
    """
    candidates = [t for t in terms if t.term in focal_names]
    if not candidates:
        return None
    best = max(candidates, key=lambda t: abs(t.log_estimate) if math.isfinite(t.log_estimate) else -1)
    if joint is None or len(candidates) < 2:
        return best
    return replace(best, p_value=float(joint["p_value"]),
                   term_p_value=best.p_value, p_value_kind=str(joint["kind"]))


# ======================================================================
# PUBLIC API
# ======================================================================
def adjusted_association(
    source: Union[str, Path, "pd.DataFrame"],
    feature: str,
    target: str,
    controls: Sequence[str] = (),
    *,
    alpha: float = 0.05,
) -> FitResult:
    """Effect of ``feature`` on ``target`` holding ``controls`` fixed.

    Binary target -> logistic regression, reported as an odds ratio with a Wald
    CI. Continuous target -> OLS, reported as a coefficient with a t CI.
    ``controls=()`` gives the crude effect on the same scale, which is what the
    reversal check compares against.
    """
    controls = list(controls)
    try:
        df = _read_frame(source)
    except Exception as e:
        return FitResult(available=False, reason=f"Dataset could not be read: {e}")
    try:
        X, y, names, focal_names, dropped, meta = _build_design(df, feature, target, controls)
    except Exception as e:
        return FitResult(available=False, reason=str(e), controls=controls)

    n, k = X.shape
    if n < max(20, 5 * k):
        return FitResult(
            available=False, controls=controls, n=n, n_dropped=dropped,
            reason=(
                f"{n} complete rows for {k} parameters is not enough to estimate this "
                f"model (need at least {max(20, 5 * k)}). Drop controls or supply more rows."
            ),
        )

    # Drop duplicated CONTROLS first, then let the FEATURE's own VIF decide.
    X, names, redundant, collinear = resolve_collinearity(X, names, focal_names)
    if redundant:
        meta = {**meta, "dropped_collinear": redundant}
    if not collinear:
        collinear = _collinearity_reason(X, names)
    if collinear:
        return FitResult(
            available=False, controls=controls, n=n, n_dropped=dropped, converged=False,
            reason=collinear, diagnostics=dict(meta),
        )

    # The feature's OWN identifiability, which the condition number cannot see.
    vif = _focal_vif(X, names, focal_names)
    if vif is not None and vif > MAX_FOCAL_VIF:
        others = ", ".join(str(c) for c in controls) or "the other predictors"
        return FitResult(
            available=False, controls=controls, n=n, n_dropped=dropped, converged=False,
            diagnostics={**meta, "focal_vif": None if vif == float("inf") else round(vif, 4)},
            reason=(
                f"'{feature}' is {'perfectly' if vif == float('inf') else f'{1 - 1 / vif:.4%}'} "
                f"explained by [{others}] (variance inflation factor "
                f"{'inf' if vif == float('inf') else f'{vif:.3g}'}, over the limit of "
                f"{MAX_FOCAL_VIF:g}), so its separate effect is not identified in this design. "
                "Measured on a control that is 2x the feature plus 1e-7 noise, the estimate came "
                "back with the WRONG SIGN in 107 of 200 runs against a true effect of +1.51, and "
                "the reversal check asserted 'confounded' in 200 of 200. Drop the duplicated or "
                "derived control and refit."
            ),
        )

    binary = meta.get("target_kind") == "binary"
    if binary:
        positives = int(y.sum())
        if positives < 5 or positives > n - 5:
            return FitResult(
                available=False, model="logistic", controls=controls, n=n, n_dropped=dropped,
                reason=f"Target has only {min(positives, n - positives)} rows in the smaller class.",
            )
        beta, cov, converged = _fit_logistic(X, y)
        terms = _estimates(beta, cov, names, logistic=True, n=n, alpha=alpha)
        model, measure, dof = "logistic", "odds_ratio", None
        diagnostics = {"events": positives, "event_rate": round(positives / n, 6)}
    else:
        beta, cov, dof, converged = _fit_ols(X, y)
        terms = _estimates(beta, cov, names, logistic=False, n=n, dof=dof, alpha=alpha)
        model, measure = "ols", "coefficient"
        resid = y - X @ beta
        ss_tot = float(((y - y.mean()) ** 2).sum())
        diagnostics = {
            "r_squared": round(1.0 - float(resid @ resid) / ss_tot, 6) if ss_tot > 0 else None,
            "dof": dof,
        }
    if vif is not None:
        diagnostics["focal_vif"] = round(vif, 4)
        diagnostics["focal_identified"] = bool(vif <= NOTABLE_FOCAL_VIF)

    if not converged:
        return FitResult(
            available=False, model=model, effect_measure=measure, controls=controls,
            n=n, n_dropped=dropped, converged=False, diagnostics={**diagnostics, **meta},
            reason=(
                "The fit did not converge (separation or collinearity is the usual cause). "
                "No estimate is reported: a non-converged coefficient is not a measurement."
            ),
        )

    joint = _joint_test(beta, cov, names, focal_names, logistic=binary, dof=dof)
    if joint:
        diagnostics["joint_test"] = joint
    return FitResult(
        available=True, model=model, effect_measure=measure,
        focal=_pick_focal(terms, focal_names, joint), terms=terms,
        n=n, n_dropped=dropped, converged=True, controls=controls,
        diagnostics={**diagnostics, **meta},
    )


def stratified_association(
    source: Union[str, Path, "pd.DataFrame"],
    feature: str,
    target: str,
    by: str,
    controls: Sequence[str] = (),
    *,
    alpha: float = 0.05,
    min_rows: int = MIN_STRATUM_ROWS,
) -> dict[str, Any]:
    """The same effect estimated separately inside every level of ``by``."""
    try:
        df = _read_frame(source)
    except Exception as e:
        return {"available": False, "reason": f"Dataset could not be read: {e}", "by": by}
    if by not in df.columns:
        return {"available": False, "reason": f"No column named '{by}' in the file.", "by": by}
    if by in (feature, target):
        return {"available": False, "reason": f"'{by}' is the feature or the target; it cannot also stratify them.", "by": by}
    # A stratifier is constant inside its own stratum, so it cannot also be a
    # control there — dropping it is the only coherent reading of
    # "adjust for tier AND stratify by tier", not an error worth refusing over.
    controls = [c for c in controls if c != by]

    keys = pd.Series(df[by]).astype(str)
    strata: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for level, group in df.groupby(keys, sort=True):
        if len(group) < min_rows:
            skipped.append({"level": str(level), "rows": int(len(group)),
                            "reason": f"fewer than {min_rows} rows"})
            continue
        fit = adjusted_association(group, feature, target, controls, alpha=alpha)
        entry = {"level": str(level), "rows": int(len(group)), **fit.to_dict()}
        (strata if fit.available else skipped).append(entry)
    return {
        "available": bool(strata),
        "by": by,
        "strata": strata,
        "skipped": skipped,
        "reason": "" if strata else f"No level of '{by}' had enough usable rows to estimate an effect.",
    }


def check_sign_reversal(
    crude: FitResult,
    adjusted: Optional[FitResult] = None,
    stratified: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Does the crude association survive adjustment and stratification?

    This is the "deep hidden pattern" check. It reports a verdict, never a
    reconciled middle number:

      reversal      the sign flips once conditioned — Simpson's paradox
      confounded    the crude effect is significant and the conditioned one is
                    not (or every stratum covers the null): the association
                    lives in the third variable
      amplified     conditioning makes an absent crude effect appear
      attenuated    same sign, but the conditioned effect is materially smaller
      stable        conditioning changes little
      inconclusive  not enough usable estimates to compare
    """
    out: dict[str, Any] = {
        "verdict": "inconclusive",
        "crude": crude.focal.to_dict() if crude and crude.available and crude.focal else None,
        "adjusted": None,
        "strata": [],
        "explains": [],
        "detail": "",
    }
    if not (crude and crude.available and crude.focal):
        out["detail"] = "No crude estimate is available, so there is nothing to compare against."
        return out

    base = crude.focal
    conditioned: list[tuple[str, Estimate]] = []
    if adjusted is not None and adjusted.available and adjusted.focal:
        out["adjusted"] = adjusted.focal.to_dict()
        conditioned.append(("adjusted for " + ", ".join(adjusted.controls or ["nothing"]),
                            adjusted.focal))
    for stratum in (stratified or {}).get("strata", []):
        focal = stratum.get("focal")
        if not focal:
            continue
        est = Estimate(**{k: v for k, v in focal.items()
                          if k not in ("direction", "significant", "ci_covers_null")})
        out["strata"].append({"level": stratum.get("level"), **focal})
        conditioned.append((f"{stratified.get('by')}={stratum.get('level')}", est))

    if not conditioned:
        out["detail"] = "No adjusted or stratified estimate was produced, so no comparison is possible."
        return out

    flipped = [label for label, e in conditioned
               if e.direction != "null" and base.direction != "null" and e.direction != base.direction]
    # A sign flip among estimates that all cover the null is noise, not a
    # reversal. Only a flipped estimate that excludes the null is evidence the
    # relationship genuinely runs the other way inside the stratum.
    flipped_real = [label for label, e in conditioned
                    if label in flipped and not e.ci_covers_null]
    all_null = all(e.ci_covers_null for _, e in conditioned)
    any_significant = any(e.significant for _, e in conditioned)
    shrunk = [
        label for label, e in conditioned
        if math.isfinite(e.log_estimate) and math.isfinite(base.log_estimate)
        and abs(base.log_estimate) > 0
        and abs(e.log_estimate) < 0.5 * abs(base.log_estimate)
    ]

    sources = sorted({c for c in (adjusted.controls if adjusted else [])}
                     | ({stratified["by"]} if stratified and stratified.get("strata") else set()))
    out["explains"] = sources
    out["sign_flips"] = flipped
    named = ", ".join(sources) or "the conditioning variables"

    # An estimate whose standard error exploded once the control entered is not
    # evidence that the control explains the association -- it is evidence that
    # the two cannot be told apart in these rows. "The association is
    # attributable to c, not to the feature" fired 200/200 against a true +1.51
    # effect with a control that was 2x the feature. This branch replaces the
    # CONFOUNDED verdict only: a conditioned estimate that still excludes the
    # null is identified enough to be believed, whatever its variance inflation,
    # so a genuine reversal and a genuine surviving effect both take priority.
    inflated = [
        label for label, e in conditioned
        if math.isfinite(e.std_error) and math.isfinite(base.std_error)
        and base.std_error > 0 and e.std_error > 5.0 * base.std_error
    ]
    vif = ((adjusted.diagnostics if adjusted else {}) or {}).get("focal_vif")
    not_identified = bool(inflated) or (isinstance(vif, (int, float)) and vif > NOTABLE_FOCAL_VIF)

    if flipped_real:
        out["verdict"] = "reversal"
        out["detail"] = (
            f"The crude effect is {base.direction} ({base.effect_measure} "
            f"{base.estimate:.4g}) but flips sign once conditioned on {named}, and the "
            f"flipped estimate excludes the null in: {', '.join(flipped_real)}. This is "
            "Simpson's paradox: the aggregate sign is an artefact of the third variable."
        )
    elif base.significant and all_null and not_identified:
        out["verdict"] = "not_identified"
        out["detail"] = (
            f"Conditioning on {', '.join(sources) or 'these variables'} inflates the standard "
            "error of the feature's own effect by more than 5x"
            + (f" (variance inflation factor {vif:.3g})" if isinstance(vif, (int, float)) else "")
            + ". The feature and the conditioning variables carry nearly the same information in "
            "these rows, so this comparison cannot say which of them the association belongs to. "
            "That is a different answer from 'the control explains it'."
        )
    elif base.significant and all_null:
        out["verdict"] = "confounded"
        out["detail"] = (
            f"The crude effect is significant ({base.effect_measure} {base.estimate:.4g}, "
            f"p = {base.p_value:.3g}) and every conditioned estimate covers the null once "
            f"{named} is held fixed. The association is attributable to {named}, not to the feature."
            + (f" The sign also flips (not significantly) in: {', '.join(flipped)}." if flipped else "")
        )
    elif not base.significant and any_significant:
        out["verdict"] = "amplified"
        out["detail"] = (
            f"No crude association (p = {base.p_value:.3g}), but an effect appears once "
            f"{named} is held fixed — suppression rather than confounding."
        )
    elif shrunk:
        out["verdict"] = "attenuated"
        out["detail"] = (
            f"The effect keeps its sign but shrinks by more than half in "
            f"{len(shrunk)} of {len(conditioned)} conditioned estimate(s) on {named}; "
            "part of the crude association is carried by the conditioning variables."
        )
    else:
        out["verdict"] = "stable"
        out["detail"] = (
            f"The effect keeps its sign and magnitude after conditioning on {named}; "
            "no reversal or confounding is detectable from these variables."
        )
    return out


# ======================================================================
# DELIVERY — THE IDENTIFICATION VERDICT, IN THE WORDS THE READER GETS
# ======================================================================
#
# MEASURED, FIELD PART IV task 4: all four robustness tests returned
# `REVERSAL: not_identified` with the detail below, and the final answer's
# closing sentence was "once we control for city size and footfall ... the
# ad-spend effect disappears." Searching that answer: `not_identified` absent,
# `identif` absent, `collinear` absent, `standard error` absent, `inflat`
# absent. The harness computed the verdict and said nothing where the reader
# could see it, and the model wrote the one reading the verdict forbids.
#
# "NOT IDENTIFIED" AND "NO EFFECT" ARE OPPOSITE CLAIMS. The first says these
# rows cannot separate two causes; the second says one of them does nothing.
# Handing a reader the second over a computed first is the most consequential
# error this system can make, because it is stated confidently and looks
# rigorous.
#
# THE FIX IS NOT BETTER WORDING IN THE PROMPT. That shape is measured failing
# six times on this exact field (BUILD_ROBUST part 1: six verdicts in step
# observations, zero in answers). The harness writes the block; the model is
# not asked to remember anything.

#: What an answer says when it is reporting that an effect is ABSENT. NOT a
#: general claim detector -- `AntiHallucinationEngine` owns that, and a second
#: opinion about what a sentence claims is the defect pattern this codebase
#: keeps paying for. This is narrowly "did this answer just report a null",
#: which is the ONE reading a non-identified design forbids.
_ABSENCE_OF_EFFECT = re.compile(
    r"\b(?:"
    r"no\s+(?:\w+\s+){0,2}?(?:effect|association|relationship|impact|influence|link|correlation)"
    r"|(?:disappear|vanish|evaporat)\w*"
    r"|goes?\s+away|went\s+away"
    r"|(?:is|are|was|were)\s+(?:not|no\s+longer)\s+"
    r"(?:statistically\s+)?(?:significant|associated|related|predictive)"
    r"|explained\s+(?:away\s+)?by|accounted\s+for\s+by"
    r"|attributable\s+to"
    r"|(?:has|have|had)\s+no\s+(?:\w+\s+){0,2}?(?:effect|impact|association|bearing)"
    r"|(?:zero|null)\s+effect"
    r"|(?:does|do|did)\s+not\s+(?:drive|affect|influence|predict|explain|matter)"
    r")\b",
    re.IGNORECASE,
)

IDENTIFICATION_HEADER = (
    "IDENTIFICATION (the harness, not you): NOT IDENTIFIED — this comparison cannot "
    "attribute the association to the feature or to the variables held with it."
)

#: The two readings that do not follow, named. This is the conversion the
#: harness owes the reader: a verdict is a word, and the word has to be the
#: one that gets printed.
IDENTIFICATION_RULE = (
    "WHAT THIS DOES AND DOES NOT LICENCE. It licences: \"these rows cannot tell the two "
    "apart\" — not identified, confounded in the strict sense that the information "
    "overlaps. It does NOT licence: \"the feature has no effect\", \"the effect "
    "disappears once we control for them\", or \"the control explains it\". Those are "
    "all stronger than what was measured, and a wide interval around zero is not a "
    "measurement of zero. Collect data in which the two vary separately, or report the "
    "unadjusted estimate AS unadjusted; there is no third answer available from these rows."
)


def _mentions_any(sentence: str, names: Sequence[str]) -> bool:
    """Does this sentence name one of these columns? Matched on WORD PARTS of
    length 4+, because a reader writes `ad-spend` and `ad spend` for a column
    called `ad_spend_eur` and an exact-string test therefore never fires on
    the sentence that matters."""
    words = set(re.findall(r"[a-z0-9]+", sentence.lower()))
    for name in names:
        parts = [p for p in re.findall(r"[a-z0-9]+", str(name).lower()) if len(p) >= 4]
        if parts and any(p in words for p in parts):
            return True
    return False


def identification_note(results: Any, answer: str = "") -> str:
    """The `not_identified` verdict as a block for the end of an answer.

    `results` is any iterable of `analyse`-shaped dicts (anything carrying a
    `reversal`). `""` when none of them is `not_identified`, which is the
    common case and costs nothing.

    When `answer` is given, sentences in it that assert the effect is ABSENT
    **and name this pair** are quoted back and contradicted. The pair test is
    not decoration: the harness's own adjudication boilerplate contains the
    words "no effect", and a scan without it would quote the harness to
    itself.

    NOTHING HERE CALLS A MODEL and there is no parameter through which one
    could supply a verdict -- see `test_the_identification_note_cannot_be_told
    _an_answer`. The verdict is `check_sign_reversal`'s, which is a comparison
    between standard errors this module computed.
    """
    flagged: list[tuple[str, str, list[str], str]] = []
    for res in (results or ()):
        if not isinstance(res, dict):
            continue
        rev = res.get("reversal")
        if not isinstance(rev, dict) or rev.get("verdict") != "not_identified":
            continue
        crude = rev.get("crude") if isinstance(rev.get("crude"), dict) else {}
        feature = str(res.get("feature") or (crude or {}).get("term") or "the feature")
        target = str(res.get("target") or "the outcome")
        controls = [str(c) for c in (rev.get("explains") or res.get("controls") or [])]
        flagged.append((feature, target, controls, str(rev.get("detail") or "")))
    if not flagged:
        return ""

    lines = [IDENTIFICATION_HEADER]
    for feature, target, controls, detail in flagged:
        lines.append(
            f"  • {feature} -> {target}"
            + (f", holding {', '.join(controls)}" if controls else "")
            + (f": {detail}" if detail else "")
        )
    lines.append(IDENTIFICATION_RULE)

    names = [n for f, t, cs, _ in flagged for n in ([f, t] + cs)]
    quoted = [s for s in _sentences(answer) if _ABSENCE_OF_EFFECT.search(s)
              and _mentions_any(s, names)]
    if quoted:
        lines.append(
            "THE ANSWER ABOVE STATES THE READING THIS VERDICT REFUSES — "
            + "; ".join(f'"{s}"' for s in quoted[:3])
            + ". That sentence is not supported by the comparison it rests on. Where the "
            "two disagree, the arithmetic above is what was measured."
        )
    return "\n".join(lines)


def _sentences(text: str) -> list[str]:
    """Answer text, split coarsely. A sentence is the unit a claim is made in;
    matching over the whole answer would tie an absence phrase in one paragraph
    to a column named in another."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", str(text or "")) if s.strip()]


def adjustment_refused(controls: Sequence[str], adjusted: Optional["FitResult"]) -> Optional[str]:
    """THE rule: controls were supplied and the adjusted fit failed, so there is
    no adjusted answer and the crude one must not stand in for it.

    ONE definition, because the second copy is where it drifts. `timeseries`
    re-implemented this branch and left it out: measured on a temporal fit with
    `controls=['z']` where z = 2x, `analyse` returned status="ok",
    statistic=0.4541509807855543, p=7.87e-07 -- BYTE-IDENTICAL to the same call
    with no controls at all, under a header still reading `controls=['z']`, with
    the strings "UNADJUSTED", "crude" and "collinear" absent from the whole
    observation. Both callers now ask this function.
    """
    if not controls or adjusted is None or adjusted.available:
        return None
    return (
        f"The adjusted model could not be fitted, so no estimate holding {list(controls)} "
        f"fixed exists: {adjusted.reason} The crude (UNADJUSTED) estimate is in "
        "`crude`; it answers a different question and must not be reported as though "
        "the controls were applied."
    )


def analyse(
    source: Union[str, Path, "pd.DataFrame"],
    feature: str,
    target: str,
    controls: Sequence[str] = (),
    stratify_by: Optional[str] = None,
    *,
    alpha: float = 0.05,
    robustness_axes: Optional[Sequence[str]] = None,
) -> dict[str, Any]:
    """The one call the harness should make. JSON-serialisable throughout.

    Returns ``{status, test, feature, target, controls, stratify_by, crude,
    adjusted, stratified, reversal, robustness, statistic_name, statistic,
    p_value, p_value_kind, ci, n}``.

    ``robustness`` is the seven-axis deterministic sensitivity suite
    (`app.engines.sensitivity`), run unasked on every call under a measured row
    cap. ``robustness_axes=()`` turns it off; a sequence of axis names runs
    exactly those. It never raises and never changes the estimate.

    The flat ``statistic``/``p_value``/``ci`` fields carry the ADJUSTED estimate
    when controls were supplied and the crude one otherwise — so the figure a
    caller reports is always the figure the hypothesis asked about. When
    controls were supplied and the adjusted fit was REFUSED, ``status`` is
    ``"refused"`` and those fields are ``None``: there is no adjusted estimate,
    and the crude one answers a different question. (It used to fall through to
    the crude number with ``status: "ok"`` and ``reason: ""``, under a header
    that still read ``controls=[...]``.)

    ``p_value_kind`` names the hypothesis the headline p tests: ``"wald"`` for
    a single term, ``"joint_wald_chi2(df=k)"`` / ``"joint_wald_F(df=k,dof)"``
    for a feature with several dummies, where reporting the largest term's own
    p was "significant" in 33.3% of runs under a true null at 20 levels.

    THE POWER THAT COSTS, stated because the original claim understated it.
    300 replications, n=600, one numeric control, alpha 0.05, independently
    cross-checked against ``statsmodels.wald_test(use_f=True)`` to six
    significant figures::

        levels   size max-term -> joint      power max-term -> joint
          2          6.3%  ->  6.3%              100.0% -> 100.0%
          5         19.0%  ->  4.3%               94.7% ->  95.7%
         10         29.3%  ->  5.3%               72.7% ->  55.0%
         20         40.7%  ->  5.0%               58.0% ->  19.3%   (logistic 60.3 -> 15.3)

    The joint test is the right hypothesis and size is nominal at every level,
    but a real effect concentrated in ONE level of twenty is now missed three
    times out of four. `term_p_value` on each term survives and is where to
    look when the joint test is null.
    """
    controls = list(controls)
    df_or_path = source
    if not isinstance(source, pd.DataFrame):
        try:
            df_or_path = _read_frame(source)
        except Exception as e:
            return {"status": "error", "test": "multivariate", "feature": feature,
                    "target": target, "reason": f"Dataset could not be read: {e}"}

    crude = adjusted_association(df_or_path, feature, target, (), alpha=alpha)
    adjusted = (
        adjusted_association(df_or_path, feature, target, controls, alpha=alpha)
        if controls else None
    )
    stratified = (
        stratified_association(df_or_path, feature, target, stratify_by, controls, alpha=alpha)
        if stratify_by else None
    )
    reversal = check_sign_reversal(crude, adjusted, stratified)

    # THE ADJUSTED FIT WAS REFUSED, SO THERE IS NO ADJUSTED ANSWER.
    # This used to fall through to `crude`, so a call with controls=['c'] where
    # c = 2x came back status="ok", reason="", controls=['c'], statistic=1.4823
    # -- the UNADJUSTED coefficient -- while `adjusted.available` was False three
    # keys down. agent_loop printed a header reading controls=['c'] and recorded
    # that p in the ledger; only adjudicate looked deep enough to notice. The
    # module's own docstring promises the flat fields carry the adjusted
    # estimate when controls were supplied, and this is the line that keeps it.
    refusal = adjustment_refused(controls, adjusted)
    if refusal:
        return {
            "status": "refused",
            "test": "multivariate",
            "feature": feature,
            "target": target,
            "controls": controls,
            "stratify_by": stratify_by,
            "model": adjusted.model,
            "effect_measure": adjusted.effect_measure,
            "statistic_name": None,
            "statistic": None,
            "p_value": None,
            "ci": None,
            "n": adjusted.n,
            "crude": crude.to_dict(),
            "adjusted": adjusted.to_dict(),
            "stratified": stratified,
            "reversal": reversal,
            # No adjusted estimate exists, so there is nothing to perturb. Said
            # explicitly rather than omitted: a missing key and a clean pass
            # must not read the same to a caller.
            "robustness": {
                "status": "skipped", "verdict": "inconclusive",
                "reason": "the adjusted fit was refused, so there is no estimate "
                          "for the robustness suite to re-compute",
            },
            "reason": refusal,
        }

    headline = adjusted if (adjusted and adjusted.available) else crude
    focal = headline.focal if headline and headline.available else None
    result = {
        "status": "ok" if (crude.available or (adjusted and adjusted.available)) else "error",
        "test": "multivariate",
        "feature": feature,
        "target": target,
        "controls": controls,
        "stratify_by": stratify_by,
        "model": headline.model if headline else "",
        "effect_measure": headline.effect_measure if headline else "",
        # A column that is mostly numbers but entered as LEVELS reports a level
        # contrast, not a per-unit slope. Naming both `odds_ratio` is how an
        # 8.4x change in the reported number crossed a threshold unannounced;
        # `measure_switch` said so three keys down, where nothing reads it.
        "statistic_name": (
            f"{focal.effect_measure}(level contrast)"
            if focal and (headline.diagnostics or {}).get("measure_switch")
            else (focal.effect_measure if focal else None)),
        "statistic": focal.estimate if focal else None,
        "p_value": focal.p_value if focal else None,
        "p_value_kind": focal.p_value_kind if focal else None,
        "ci": [focal.ci_low, focal.ci_high] if focal else None,
        "n": headline.n if headline else 0,
        "crude": crude.to_dict(),
        "adjusted": adjusted.to_dict() if adjusted else None,
        "stratified": stratified,
        "reversal": reversal,
        "reason": (headline.reason if headline and not headline.available else ""),
    }
    # HOW BIG, and WOULD WE HAVE SEEN IT. Attached here rather than at the
    # caller because there are four callers and a fifth is one feature away:
    # a magnitude statement that depends on being remembered is one that will
    # be missing from exactly the report that needed it.
    #
    # `assess` never raises and never recomputes the fit -- it reads the dict
    # above. A result that cannot be sized comes back `computable: false` with
    # the reason, so the finding survives either way.
    result["magnitude"] = magnitude.assess(result, alpha=alpha)

    # THE ROBUSTNESS SUITE RUNS HERE, on the path that already runs.
    #
    # It is attached at the producer for the same reason `magnitude` is: there
    # are several callers and the next one is one feature away, and a check
    # that depends on being remembered is missing from exactly the report that
    # needed it. The conditioning axis this function has always run
    # (`check_sign_reversal`) is now one of seven, and `sensitivity` re-uses
    # the crude fit as its `no_controls` variant so the two cannot disagree.
    #
    # NOTHING HERE ASKS A MODEL ANYTHING. Every verdict is a comparison between
    # numbers `sensitivity` re-computed with this same estimator.
    #
    # THE ROW CAP IS MEASURED, not guessed. Working tree, four covariates:
    # n=20,000 -> 2.2 s for the full default suite; n=50,000 -> 2.8 s;
    # n=200,000 -> 14.3 s. The last is slower than a step should be for a check
    # nobody asked for, so above the cap the suite is SKIPPED AND SAID TO HAVE
    # BEEN SKIPPED, rather than silently thinned -- an axis that did not run
    # and an axis that found nothing must never print the same way.
    result["robustness"] = _robustness_for(
        df_or_path, feature, target, controls, alpha, axes=robustness_axes)
    return result


#: Above this many rows the default suite costs more wall time than a step
#: should spend unasked. MEASURED, working tree; the numbers are in the comment
#: at the call site and in `ledgers/BUILD_ROBUST.md`.
ROBUSTNESS_ROW_CAP = 50_000


def _robustness_for(source, feature, target, controls, alpha, axes) -> dict[str, Any]:
    """Run the robustness suite, or say in the result why it did not."""
    from app.engines import sensitivity

    if axes is not None and not list(axes):
        return {"status": "skipped", "verdict": sensitivity.INCONCLUSIVE,
                "reason": "the caller requested no robustness axes"}
    rows = len(source) if isinstance(source, pd.DataFrame) else None
    if rows is not None and rows > ROBUSTNESS_ROW_CAP:
        return {
            "status": "skipped", "verdict": sensitivity.INCONCLUSIVE,
            "reason": (
                f"{rows:,} rows is over the {ROBUSTNESS_ROW_CAP:,}-row cap for the "
                f"unasked robustness suite (measured at 14.3 s for 200,000 rows). "
                f"No axis was tested; call sensitivity.robustness() directly to run it."),
        }
    try:
        return sensitivity.robustness(source, feature, target, controls,
                                      alpha=alpha, axes=axes)
    except Exception as e:  # pragma: no cover - a failed suite must not fail the fit
        logger.warning("robustness suite failed for %s -> %s", feature, target, exc_info=True)
        return {"status": "error", "verdict": sensitivity.INCONCLUSIVE,
                "reason": f"the robustness suite raised {type(e).__name__}: {e}"}


# ======================================================================
# CONFOUNDER SEARCH
# ======================================================================
def association_strength(df: "pd.DataFrame", a: str, b: str) -> Optional[float]:
    """A single 0..1 strength for ANY pair of columns, whatever their types.

    numeric x numeric      |pearson r|
    numeric x categorical  eta  (sqrt of the between-group share of variance)
    categorical x categorical  Cramer's V

    All three are on the same 0..1 scale, which is what makes a confounder
    RANKING possible across mixed column types instead of only among numerics.
    Returns None when the pair carries no usable rows.
    """
    if a not in df.columns or b not in df.columns:
        return None
    if a == b:
        return 1.0
    pair = df[[a, b]].dropna()
    if len(pair) < 10:
        return None
    a_num, b_num = _is_numeric_column(pair[a]), _is_numeric_column(pair[b])
    try:
        if a_num and b_num:
            x = pd.to_numeric(pair[a], errors="coerce")
            y = pd.to_numeric(pair[b], errors="coerce")
            ok = x.notna() & y.notna()
            if int(ok.sum()) < 10 or x[ok].nunique() < 2 or y[ok].nunique() < 2:
                return None
            r = float(np.corrcoef(x[ok], y[ok])[0, 1])
            return abs(r) if math.isfinite(r) else None
        if a_num or b_num:
            num, cat = (a, b) if a_num else (b, a)
            values = pd.to_numeric(pair[num], errors="coerce")
            groups = pair[cat].astype(str)
            ok = values.notna()
            values, groups = values[ok], groups[ok]
            if len(values) < 10 or groups.nunique() < 2 or float(values.var()) <= 0:
                return None
            grand = float(values.mean())
            between = sum(
                len(g) * (float(g.mean()) - grand) ** 2
                for _, g in values.groupby(groups)
            )
            total = float(((values - grand) ** 2).sum())
            return math.sqrt(max(0.0, min(1.0, between / total))) if total > 0 else None
        a_levels = int(pair[a].nunique(dropna=True))
        b_levels = int(pair[b].nunique(dropna=True))
        if (
            a_levels < 2
            or b_levels < 2
            or a_levels * b_levels > MAX_CATEGORICAL_ASSOCIATION_CELLS
        ):
            return None
        table = pd.crosstab(pair[a].astype(str), pair[b].astype(str))
        if min(table.shape) < 2:
            return None
        observed = table.to_numpy(dtype=float)
        chi2 = float(stats.chi2_contingency(observed, correction=False)[0])
        n = observed.sum()
        v = math.sqrt((chi2 / n) / (min(table.shape) - 1)) if n > 0 else None
        return min(1.0, v) if v is not None and math.isfinite(v) else None
    except Exception as e:  # pragma: no cover - defensive
        logger.info("association_strength(%s, %s) failed: %s", a, b, e)
        return None


def is_identifier_like(series: "pd.Series", rows: int) -> bool:
    """A column that is (nearly) unique per row AND is not a measurement: it
    associates with everything and explains nothing.

    Extracted from :func:`confounder_candidates` so `relationships.py` screens
    columns by the SAME rule rather than carrying a second copy of the
    threshold. Two copies of a cut-off is how one of them drifts.

    UNIQUENESS ALONE WAS WRONG, and it was wrong where it hurt most. Every value
    of a CONTINUOUS column is distinct by construction, so the count-only rule
    classified `price`, `latency_ms` and every float measurement in the file as
    an identifier -- which meant `confounder_candidates` could never return a
    continuous confounder, the exact variable most likely to be driving both
    sides of a pair. Measured on c ~ N(0,1) with a = c + e and b = 2c + e:
    `confounder_candidates(df, 'a', 'b')` returned [] and the spurious pair went
    unchallenged. Non-integral values are the discriminator, because an
    identifier is a label (ints, hashes, codes) and a measurement is not.
    """
    if int(series.nunique(dropna=True)) < max(20, int(0.9 * rows)):
        return False
    values = pd.to_numeric(series, errors="coerce").dropna()
    return not (len(values) and bool(((values % 1) != 0).any()))


def confounder_candidates(
    source: Union[str, Path, "pd.DataFrame"],
    feature: str,
    target: str,
    *,
    limit: int = 5,
    min_strength: float = 0.1,
) -> list[dict[str, Any]]:
    """Columns MEASURED to associate with both the feature and the target.

    That is the operational definition of a confounder candidate, and it is
    computed from the user's rows — not drawn from a hardcoded list of
    "billing cycles, survivorship bias, seasonality" that knows nothing about
    the file. Ranked by the WEAKER of the two associations, because a variable
    that is strongly tied to only one of the pair cannot explain their link.
    """
    try:
        df = _read_frame(source)
    except Exception as e:
        logger.info("confounder_candidates could not read the data: %s", e)
        return []
    if feature not in df.columns or target not in df.columns:
        return []
    out: list[dict[str, Any]] = []
    for column in df.columns:
        if column in (feature, target):
            continue
        if is_identifier_like(df[column], len(df)):
            continue
        with_feature = association_strength(df, column, feature)
        with_target = association_strength(df, column, target)
        if with_feature is None or with_target is None:
            continue
        weaker = min(with_feature, with_target)
        if weaker < min_strength:
            continue
        out.append({
            "column": str(column),
            "with_feature": round(with_feature, 4),
            "with_target": round(with_target, 4),
            "strength": round(weaker, 4),
        })
    out.sort(key=lambda c: -c["strength"])
    return out[:limit]

