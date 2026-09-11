"""How big is it, and would we have seen it if it were there?

Every statistical engine in this harness answers ONE question: is the effect
there? `multivariate` returns a p-value, `timeseries` refuses a level
regression, `verification_engine` debits an error budget, `adjudicate` checks
the falsifier fired. Nothing answers the two questions a researcher asks next,
and they are the two that decide whether a finding is worth anything.

**How big is it?** The raw estimate is already computed — a coefficient, an
odds ratio, an r. What is missing is a form you can compare across tests and a
statement of how much of the outcome it actually accounts for. Over 3,600 rows,
`r = 0.04` is significant at p < 0.05 and explains 0.16% of the variance. The
harness reported that as SUPPORTED, because it is: the association is real and
it is worthless. The system prompt asks the model to judge effects
"practically, not just statistically" (`agent_loop.py`) — and that is a
sentence hoping, not a measurement. This is the measurement.

**Would we have seen it?** A null result with no power statement is not a
finding, it is an absence of one, and the two get read identically. "No
association between tenure and churn" and "no association larger than d = 0.62
would have been detectable at n = 41" are completely different sentences, and
only the second tells the reader whether to believe it or collect more data.
Nothing in this codebase computed a minimum detectable effect before now
(`grep -ril "power\\|mde\\|minimum detectable" app/engines/` found zero files).

WHAT THIS MODULE REFUSES TO DO
------------------------------
**It never invents a domain threshold.** "Is r = 0.31 big enough to matter for
churn?" is a question about the business, not about the data, and a harness
that answers it has fabricated the most consequential number in the report. So
there is no `is_important` field and no configurable cutoff masquerading as
one. What IS computed is the part that needs no domain knowledge: the
standardised size, the share of variance it accounts for, and the conventional
band it falls in — labelled `cohen_band` precisely so that nobody reads a
convention as a judgement. Cohen published those cutoffs and then spent years
warning people not to use them this way; the name carries the attribution so
the warning travels with it.

**It never recomputes the fit.** Everything here is derived from the analysis
dict `multivariate.analyse` / `timeseries.analyse` already returned. A second
estimator producing a slightly different number from the same data is this
codebase's most expensive recurring defect, and a magnitude engine that
re-fitted would be the worst possible place for it: the two numbers would
disagree about the same effect in the same paragraph.

**It never guesses at a missing input.** An analysis without an `n`, or without
a usable effect measure, produces `computable: false` with the reason. It does
not produce zero. Zero is a magnitude; "I could not tell" is not, and the two
must never render alike.
"""
from __future__ import annotations

import logging
import math
from typing import Any, Optional

logger = logging.getLogger("labrynn.magnitude")

#: Conventional bands, Cohen (1988), for a correlation-scale effect.
#:
#: These are CONVENTIONS and the field name that carries them says so. They are
#: here because "r = 0.04" means nothing to most readers and "negligible by the
#: conventional band" means something — but the band is never the verdict on
#: whether a finding matters, because that verdict needs the domain and this
#: module does not have it.
_R_BANDS = ((0.10, "negligible"), (0.30, "small"), (0.50, "moderate"))
BANDS = ("negligible", "small", "moderate", "large")

#: Power used for the minimum-detectable-effect calculation. 0.80 is the
#: conventional default and is stated in the output rather than assumed,
#: because an MDE is meaningless without the power it was computed at.
DEFAULT_POWER = 0.80

#: z for a two-sided alpha and for power. Two values, no scipy dependency in
#: the hot path: alpha 0.05 and power 0.80 cover every call this harness makes
#: today, and anything else falls back to the exact computation below.
_Z = {0.80: 0.8416212335729143, 0.90: 1.2815515655446004, 0.95: 1.6448536269514722,
      0.975: 1.959963984540054, 0.99: 2.3263478740408408, 0.995: 2.5758293035489004}


def _z(p: float) -> float:
    """Inverse normal CDF. Exact via scipy when present, table otherwise.

    The table is not an approximation of the values it holds — they ARE the
    values — it just cannot answer for a p it does not hold. Falling back to
    scipy rather than to an interpolation matters: an interpolated z produces a
    minimum detectable effect that is subtly wrong in the direction nobody
    checks.
    """
    key = round(p, 4)
    for k, v in _Z.items():
        if abs(k - key) < 1e-9:
            return v
    try:
        from scipy import stats

        return float(stats.norm.ppf(p))
    except Exception:  # pragma: no cover - scipy is a hard dependency here
        logger.warning("no scipy and p=%s not tabulated; MDE withheld", p)
        return float("nan")


def _band(r: float) -> str:
    """Which conventional band a correlation-scale magnitude falls in."""
    a = abs(r)
    for edge, name in _R_BANDS:
        if a < edge:
            return name
    return "large"


# ---------------------------------------------------------------------------
# Turning what was measured into a comparable size
# ---------------------------------------------------------------------------
def _from_odds_ratio(or_: float) -> Optional[float]:
    """An odds ratio on the correlation scale, via Chinn's d = ln(OR)/1.81.

    Approximate and labelled as such by the `from` field on the way out. The
    alternative was to leave logistic results with no comparable size at all,
    which would mean every binary-outcome finding — the most common kind this
    harness produces — had no magnitude statement.
    """
    if or_ is None or or_ <= 0:
        return None
    d = math.log(or_) / 1.81
    return d / math.sqrt(d * d + 4.0)


def _from_d(d: float) -> float:
    """Cohen's d on the correlation scale."""
    return d / math.sqrt(d * d + 4.0)


def _focal(analysis: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The term the headline figure is about.

    The adjusted fit when controls were supplied AND it was available, the
    crude one otherwise — the same rule `analyse` uses to choose the flat
    `statistic` it returns. Read rather than re-decided, so the magnitude can
    never describe a different term from the p-value beside it.
    """
    controls = analysis.get("controls") or []
    adjusted = analysis.get("adjusted") or {}
    if controls and adjusted.get("available") and adjusted.get("focal"):
        return adjusted["focal"]
    crude = analysis.get("crude") or {}
    return crude.get("focal") or None


def _partial_r(analysis: dict[str, Any]) -> Optional[tuple[float, int]]:
    """Partial correlation from the focal term's own t, with its df.

    `r = t / sqrt(t^2 + df)` is the exact identity for an OLS coefficient, so
    this is not an approximation the way the odds-ratio conversion is.

    The df is `n - predictors - 1`, and predictors is counted as the feature
    plus the controls. A categorical feature entered as several dummies has
    MORE predictors than that, so this over-counts df, which makes the returned
    r slightly SMALLER. That is the safe direction to be wrong in: it can only
    understate an effect, never inflate one, and an understated effect is a
    finding reported more cautiously rather than a finding invented.
    """
    focal = _focal(analysis)
    if not focal:
        return None
    est, se = focal.get("estimate"), focal.get("std_error")
    try:
        est, se = float(est), float(se)
    except (TypeError, ValueError):
        return None
    if not se or not math.isfinite(se) or not math.isfinite(est):
        return None
    try:
        n = int(analysis.get("n") or focal.get("n") or 0)
    except (TypeError, ValueError):
        return None
    df = n - len(analysis.get("controls") or []) - 2
    if df < 1:
        return None
    tstat = est / se
    return tstat / math.sqrt(tstat * tstat + df), df


def standardised(analysis: dict[str, Any]) -> dict[str, Any]:
    """One comparable number for the effect, with where it came from.

    `from` is not decoration: an r measured directly and an r converted out of
    an odds ratio through Chinn's approximation are not equally trustworthy,
    and a reader comparing two findings needs to know which they are looking
    at. A single bare number would have hidden that.
    """
    measure = str(analysis.get("effect_measure") or "")
    stat = analysis.get("statistic")
    name = str(analysis.get("statistic_name") or "").lower()

    if stat is None:
        return {
            "value": None, "kind": None, "from": None, "approximate": False,
            "reason": (
                "the analysis carries no statistic — an adjusted fit that was "
                "refused has no estimate, and the crude one answers a different "
                "question"
            ),
        }

    try:
        stat = float(stat)
    except (TypeError, ValueError):
        return {"value": None, "kind": None, "from": measure, "approximate": False,
                "reason": f"the statistic {stat!r} is not a number"}

    if measure == "odds_ratio":
        r = _from_odds_ratio(stat)
        if r is None:
            return {"value": None, "kind": None, "from": "odds_ratio",
                    "approximate": True,
                    "reason": f"an odds ratio of {stat} cannot be put on a correlation scale"}
        return {"value": r, "kind": "r_equivalent", "from": "odds_ratio",
                "approximate": True,
                "reason": "converted from an odds ratio (Chinn), so it is an approximation"}

    if "cohen" in name or name == "d":
        return {"value": _from_d(stat), "kind": "r_equivalent", "from": "cohens_d",
                "approximate": False, "reason": ""}

    if name in ("r", "pearson_r", "spearman_r", "point_biserial_r") or measure == "r":
        return {"value": stat, "kind": "r", "from": name or "r",
                "approximate": False, "reason": ""}

    # A raw regression coefficient is in the units of the outcome — a slope of
    # 0.4 means nothing without knowing whether the outcome is dollars or
    # log-dollars. But it does not have to be reported raw: the focal term
    # carries its own standard error, and `r = t / sqrt(t^2 + df)` is the exact
    # partial correlation for an OLS fit.
    #
    # This matters more than it looks. Withholding here (the first version did)
    # meant every linear result arrived with no magnitude, and a linear result
    # on a large sample is precisely the case `significant_but_negligible`
    # exists to catch — so the module would have been silent exactly where it
    # was needed.
    partial = _partial_r(analysis)
    if partial is not None:
        r, df = partial
        return {
            "value": r, "kind": "partial_r", "from": "t_statistic",
            "approximate": False, "df": df,
            "reason": "",
        }

    # Nothing left to derive it from. Withheld with the reason rather than
    # invented: a coefficient presented as if it were a correlation is a wrong
    # number in the most persuasive possible place.
    return {
        "value": None, "kind": None, "from": measure or name or "unknown",
        "approximate": False,
        "reason": (
            f"a raw {measure or 'coefficient'} is in the outcome's own units, and "
            "the focal term carries no standard error to derive a partial "
            "correlation from"
        ),
    }


# ---------------------------------------------------------------------------
# What this test could have seen
# ---------------------------------------------------------------------------
def minimum_detectable(n: int, *, alpha: float = 0.05,
                       power: float = DEFAULT_POWER) -> dict[str, Any]:
    """The smallest correlation this n could have detected, at this power.

    The point of this number is what it does to a NULL. "No association" is not
    a finding; "no association as large as r = 0.31 would have been detected
    here" is, and it is the difference between a reader concluding there is
    nothing and a reader concluding the study was too small to say.

    Uses the Fisher-z approximation, which is the standard one for a
    correlation and is accurate well below the sample sizes this harness sees.
    Below n = 4 the transform has no denominator and the honest answer is that
    nothing was detectable.
    """
    if not n or n < 4:
        return {
            "value": None, "n": n, "alpha": alpha, "power": power,
            "reason": (
                f"n = {n} is too small for any effect to be detectable; the "
                "Fisher transform needs at least 4 observations"
            ),
        }
    za = _z(1.0 - alpha / 2.0)
    zb = _z(power)
    if math.isnan(za) or math.isnan(zb):
        return {"value": None, "n": n, "alpha": alpha, "power": power,
                "reason": "the normal quantiles for this alpha/power could not be computed"}
    z = (za + zb) / math.sqrt(n - 3)
    return {
        "value": float(math.tanh(z)), "n": n, "alpha": alpha, "power": power,
        "reason": "",
    }


# ---------------------------------------------------------------------------
# The two failures this module exists to catch
# ---------------------------------------------------------------------------
#: A flag names a specific way a result misleads, and every one of them says
#: what to do about it. A flag the reader cannot act on is a flag they learn to
#: skip (house rule: a refusal must say what to do).
FLAGS = {
    "significant_but_negligible": (
        "statistically significant and too small to act on: the association is "
        "real and accounts for almost none of the outcome. Report the size "
        "beside the p-value, or the reader will act on the p-value alone"
    ),
    "null_but_underpowered": (
        "no association was found, and this sample could not have found a "
        "moderate one either. This is not evidence of no effect — say what WAS "
        "detectable, or collect more rows before concluding"
    ),
    "interval_spans_no_effect": (
        "the confidence interval includes no-effect, so the direction is not "
        "established even where the point estimate has one. Quote the interval, "
        "never the point estimate alone"
    ),
}


def assess(analysis: dict[str, Any], *, alpha: float = 0.05,
           power: float = DEFAULT_POWER) -> dict[str, Any]:
    """Everything this module can say about one analysis.

    Never raises on a malformed analysis. This runs on the reporting path of
    every hypothesis test, and a magnitude engine that can crash a measured
    result is strictly worse than one that says it could not compute: the
    finding is real either way and must survive.
    """
    out: dict[str, Any] = {
        "computable": False,
        "standardised": None,
        "varianceExplained": None,
        "cohenBand": None,
        "mde": None,
        "flags": [],
        "notes": [],
        "sentence": "",
    }
    if not isinstance(analysis, dict):
        out["notes"].append("no analysis was supplied")
        return out

    try:
        n = int(analysis.get("n") or 0)
    except (TypeError, ValueError):
        n = 0

    std = standardised(analysis)
    out["standardised"] = std
    mde = minimum_detectable(n, alpha=alpha, power=power)
    out["mde"] = mde

    p = analysis.get("p_value")
    try:
        p = float(p) if p is not None else None
    except (TypeError, ValueError):
        p = None

    r = std.get("value")
    if r is not None:
        out["computable"] = True
        out["varianceExplained"] = float(r * r)
        out["cohenBand"] = _band(r)
    else:
        out["notes"].append(std.get("reason") or "the effect size is not computable")

    # --- flag one: real and worthless -------------------------------------
    # The single most common way a large dataset misleads. It needs BOTH halves
    # to be known: a negligible band with no p-value is not this flag, it is an
    # unjudged effect, and conflating them would put the loudest warning in the
    # report on the flimsiest evidence.
    if r is not None and p is not None and p < alpha and out["cohenBand"] == "negligible":
        out["flags"].append("significant_but_negligible")

    # --- flag two: an absence nobody could tell from a null ----------------
    # Keyed on the MDE rather than on n, because "is this sample big enough" has
    # no answer in the abstract and a precise one given the effect that would
    # have had to exist. The threshold is the conventional small/moderate edge
    # and is named as a convention wherever it is reported.
    if p is not None and p >= alpha:
        detectable = mde.get("value")
        if detectable is None or detectable >= _R_BANDS[1][0]:
            out["flags"].append("null_but_underpowered")

    # --- flag three: a direction that is not established -------------------
    ci = analysis.get("ci")
    if isinstance(ci, (list, tuple)) and len(ci) == 2 and all(c is not None for c in ci):
        try:
            lo, hi = float(ci[0]), float(ci[1])
            # No-effect is 0 on a coefficient/correlation scale and 1 on a
            # ratio scale. Reading the wrong one off is how an odds ratio whose
            # interval was [0.7, 1.4] came to be reported as a positive effect.
            null_value = 1.0 if analysis.get("effect_measure") == "odds_ratio" else 0.0
            if min(lo, hi) <= null_value <= max(lo, hi):
                out["flags"].append("interval_spans_no_effect")
        except (TypeError, ValueError):
            out["notes"].append(f"the confidence interval {ci!r} could not be read")

    out["sentence"] = sentence(out, analysis)
    return out


def sentence(assessment: dict[str, Any], analysis: dict[str, Any]) -> str:
    """One line a person can read, or a statement that there is not one.

    Written here rather than in the prompt so that it cannot drift from the
    numbers above it. A model asked to narrate `varianceExplained: 0.0016` will
    sometimes write "a modest but meaningful relationship", and the whole point
    of this module is that it does not get to.
    """
    parts: list[str] = []
    std = assessment.get("standardised") or {}
    r = std.get("value")
    if r is None:
        parts.append(
            "The size of this effect could not be put on a comparable scale: "
            + (std.get("reason") or "the analysis did not carry a usable estimate")
            + "."
        )
    else:
        share = (assessment.get("varianceExplained") or 0.0) * 100.0
        approx = " (approximated from an odds ratio)" if std.get("approximate") else ""
        parts.append(
            f"Effect size r = {r:.3f}{approx} — {assessment.get('cohenBand')} by the "
            f"conventional band, accounting for {share:.2f}% of the variation in "
            f"the outcome. Whether that is large enough to act on depends on the "
            f"domain, which this harness does not know."
        )

    mde = assessment.get("mde") or {}
    if mde.get("value") is not None and "null_but_underpowered" in assessment.get("flags", []):
        parts.append(
            f"At n = {mde['n']}, the smallest association detectable with "
            f"{int(mde['power'] * 100)}% power was r = {mde['value']:.3f}; anything "
            f"weaker than that would have been missed. This is not evidence of no "
            f"effect."
        )

    for flag in assessment.get("flags", []):
        if flag != "null_but_underpowered":
            parts.append(FLAGS[flag].capitalize() + ".")
    return " ".join(parts)
