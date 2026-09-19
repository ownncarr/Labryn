"""Adjudication — the verdict that makes pre-registration mean something.

Why this exists
---------------
Before this module, a Labrynn hypothesis was pre-registered with a falsifier in
free text and NOTHING EVER JUDGED IT. On the audited run the agent registered
"support_tickets POSITIVELY associated with churn, controlling for
tenure_months and plan_tier; falsified if the adjusted OR <= 1.0 or p >= 0.05",
the harness ran a bivariate Pearson, measured r = -0.238 — opposite sign, and a
statistic that cannot express an odds ratio at all — and printed
"PRE-REGISTERED: yes". Pre-registration was a timestamp comparison
(`registered_at_step < first_tested_at_step`) wearing the clothes of a method.

What this adds
--------------
A hypothesis becomes a STRUCTURED OBJECT (``Hypothesis``) with a machine-
checkable ``Falsifier``, and a result becomes a normalised ``ObservedEffect``.
``adjudicate`` compares them and returns one of seven verdicts:

  SUPPORTED      the declared direction held and the falsifier did not fire
  REFUTED        the falsifier fired — including a sign opposite the claim
  INCONCLUSIVE   the right test ran but cannot decide (underpowered, CI spans
                 the threshold, no interval at all, the test did not complete)
  NULL_ESTABLISHED
                 the claimed effect is not there and the test was precise
                 enough to say so. Evidence OF absence, which INCONCLUSIVE
                 (absence OF evidence) cannot express — and the two are
                 opposite instructions: abandon the claim, or go get more data
  TEST_MISMATCH  **first class**: the test that ran cannot answer the
                 hypothesis that was registered — wrong effect measure, no
                 adjustment where the claim was about an adjusted effect, or
                 the declared statistic simply absent from the output
  ASSUMPTION_VIOLATED
                 the right test, run on data that breaks its preconditions —
                 two unit-root series, a design collinear in the feature. The
                 engine refused; reporting that as INCONCLUSIVE would tell the
                 user to collect more data, which cannot help
  SUPPORTED_IN_SAMPLE_ONLY
                 it held where it was fitted and lost to a naive baseline out
                 of sample. Not SUPPORTED, and not REFUTED either — the
                 in-sample effect was real. Pass `robustness=` a walk-forward
                 report and a SUPPORTED verdict downgrades to this

TEST_MISMATCH is the verdict the audited run needed and could not express. It
is not a soft INCONCLUSIVE: inconclusive means "we measured the right thing and
it did not decide", mismatch means "we measured the wrong thing", and only the
second one tells the loop to re-run with a different tool.

Nothing here calls a model. Every verdict is a comparison between two dicts.
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional, Sequence


logger = logging.getLogger(__name__)


# ======================================================================
# SCHEMA
# ======================================================================
class Direction(str, Enum):
    """The direction the hypothesis claims, on the effect measure's own scale."""

    POSITIVE = "positive"      # OR > 1, coefficient > 0, r > 0
    NEGATIVE = "negative"
    NONZERO = "nonzero"        # "there is an association", sign unspecified
    NULL = "null"              # "there is no association" — a real claim


class EffectMeasure(str, Enum):
    """What kind of number the hypothesis is about. The load-bearing field:
    a falsifier phrased in odds ratios cannot be evaluated by a correlation."""

    ODDS_RATIO = "odds_ratio"
    COEFFICIENT = "coefficient"
    CORRELATION = "correlation"
    MEAN_DIFFERENCE = "mean_difference"
    GROUP_DIFFERENCE = "group_difference"   # ANOVA / Welch F
    AUC = "auc"
    UNSPECIFIED = "unspecified"             # any effect measure will do


#: Effect measures that are interchangeable for adjudication purposes: they
#: answer the same question on the same scale, so a hypothesis phrased in one
#: may be judged by the other. A correlation and an odds ratio are NOT here —
#: that substitution is exactly the failure this module exists to name.
_INTERCHANGEABLE: dict[EffectMeasure, frozenset[EffectMeasure]] = {
    EffectMeasure.COEFFICIENT: frozenset({EffectMeasure.COEFFICIENT, EffectMeasure.CORRELATION}),
    EffectMeasure.CORRELATION: frozenset({EffectMeasure.CORRELATION, EffectMeasure.COEFFICIENT}),
    EffectMeasure.MEAN_DIFFERENCE: frozenset({EffectMeasure.MEAN_DIFFERENCE, EffectMeasure.GROUP_DIFFERENCE}),
    EffectMeasure.GROUP_DIFFERENCE: frozenset({EffectMeasure.GROUP_DIFFERENCE, EffectMeasure.MEAN_DIFFERENCE}),
}

#: How the harness names each measure in a result block.
_MEASURE_BY_STATISTIC = {
    "odds_ratio": EffectMeasure.ODDS_RATIO,
    "or": EffectMeasure.ODDS_RATIO,
    "adjusted_odds_ratio": EffectMeasure.ODDS_RATIO,
    "coefficient": EffectMeasure.COEFFICIENT,
    "beta": EffectMeasure.COEFFICIENT,
    "slope": EffectMeasure.COEFFICIENT,
    "pearson_r": EffectMeasure.CORRELATION,
    "r": EffectMeasure.CORRELATION,
    "spearman_rho": EffectMeasure.CORRELATION,
    "correlation": EffectMeasure.CORRELATION,
    "mean_difference": EffectMeasure.MEAN_DIFFERENCE,
    "welch_f": EffectMeasure.GROUP_DIFFERENCE,
    "f_stat": EffectMeasure.GROUP_DIFFERENCE,
    "auc": EffectMeasure.AUC,
    "roc_auc": EffectMeasure.AUC,
}

#: Null value on the measure's own scale — what "no effect" reads as.
_NULL_VALUE = {
    EffectMeasure.ODDS_RATIO: 1.0,
    EffectMeasure.COEFFICIENT: 0.0,
    EffectMeasure.CORRELATION: 0.0,
    EffectMeasure.MEAN_DIFFERENCE: 0.0,
    EffectMeasure.GROUP_DIFFERENCE: 0.0,
    EffectMeasure.AUC: 0.5,
    EffectMeasure.UNSPECIFIED: 0.0,
}


class AdjudicationVerdict(str, Enum):
    SUPPORTED = "supported"
    REFUTED = "refuted"
    INCONCLUSIVE = "inconclusive"
    TEST_MISMATCH = "test_mismatch"
    #: The right test for the claim, run on data that does not satisfy its
    #: preconditions — a level regression between two series with unit roots, a
    #: design collinear in the feature itself. Distinct from TEST_MISMATCH (the
    #: wrong instrument) and emphatically not INCONCLUSIVE, which means "the
    #: right thing was measured and could not decide". Reporting a refusal as
    #: underpowered invites the user to collect more data, which will not help.
    ASSUMPTION_VIOLATED = "assumption_violated"
    #: It held where it was fitted and did not survive out of sample. The
    #: vision's own sentence — "the advantage disappears in the most recent
    #: out-of-sample window" — had no verdict to land on, so a model with no
    #: forecast skill was adjudicated the same as one nobody had tested.
    SUPPORTED_IN_SAMPLE_ONLY = "supported_in_sample_only"
    #: The claimed effect is not there, and the test was precise enough to say
    #: so — a confidence interval tight around the null on enough rows to mean
    #: it. Evidence OF ABSENCE, which INCONCLUSIVE (absence of evidence) cannot
    #: express: `program.BREAKING` vs `program.WEAKENING` turns the two into
    #: opposite instructions, "abandon the claim" against "collect more data".
    #:
    #: MEASURED, alpha 10B: n = 1180, p = 0.603, omega-squared negative,
    #: reported as INCONCLUSIVE — so a precisely established null was filed as
    #: a test that could not decide, and the user was pointed at more data for
    #: an effect that is not there.
    #:
    #: A hypothesis that CLAIMED no association does not land here: finding
    #: precisely what it claimed is SUPPORTED, and this verdict is for the
    #: claim of an effect that the data positively disconfirms.
    NULL_ESTABLISHED = "null_established"


_COMPARATORS = {
    "<=": lambda a, b: a <= b,
    ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b,
    ">": lambda a, b: a > b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}


@dataclass(frozen=True)
class Falsifier:
    """One machine-checkable condition that, if TRUE, refutes the hypothesis.

    ``statistic`` is the effect measure or "p_value". The audited run's prose
    falsifier "the adjusted odds ratio <= 1.0 or the p-value >= 0.05" is
    exactly two of these.
    """

    statistic: str
    comparator: str
    threshold: float

    def evaluate(self, values: dict[str, Optional[float]]) -> Optional[bool]:
        """True = fired (hypothesis refuted). None = the statistic was not produced."""
        value = values.get(self.statistic)
        if value is None or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            return None
        op = _COMPARATORS.get(self.comparator)
        if op is None:
            return None
        return bool(op(float(value), float(self.threshold)))

    def describe(self) -> str:
        return f"{self.statistic} {self.comparator} {self.threshold:g}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Hypothesis:
    """A pre-registered claim as a structure, not prose.

    ``controls`` is not decoration: a claim about an ADJUSTED effect that is
    answered by an unadjusted test is a TEST_MISMATCH, and that field is the
    only thing that makes the mismatch detectable.
    """

    claim: str
    feature: str
    target: str
    direction: Direction = Direction.NONZERO
    effect_measure: EffectMeasure = EffectMeasure.UNSPECIFIED
    controls: list[str] = field(default_factory=list)
    stratify_by: Optional[str] = None
    falsifiers: list[Falsifier] = field(default_factory=list)
    alpha: float = 0.05
    id: str = ""
    registered_at_step: Optional[int] = None
    #: Every verdict this hypothesis has already received, oldest first. A
    #: pre-registered claim that was REFUTED does not become un-refuted because
    #: a second test was run on a subset that suited it better; the run has to
    #: carry the history, not the last word.
    #:
    #: Entries are `Adjudication`s while the object is alive and compact
    #: `record()` dicts once it has been through persistence — `adjudicate`
    #: reads both. It used NOT to be serialised, so durability was a property of
    #: one Python object: a `to_dict`/`from_dict` round-trip, a re-worded claim,
    #: or a changed effect measure each produced a fresh object with an empty
    #: history, and a REFUTED verdict became SUPPORTED with no residue anywhere.
    #: The records are flat and non-recursive, and a hypothesis is re-tested a
    #: handful of times, so carrying them costs a few hundred bytes.
    history: list[Any] = field(
        default_factory=list, repr=False, compare=False,
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "claim": self.claim,
            "feature": self.feature,
            "target": self.target,
            "direction": self.direction.value,
            "effect_measure": self.effect_measure.value,
            "controls": list(self.controls),
            "stratify_by": self.stratify_by,
            "falsifiers": [f.to_dict() for f in self.falsifiers],
            "alpha": self.alpha,
            "registered_at_step": self.registered_at_step,
            "history": _prior_records(self.history),
        }

    @property
    def standing_verdict(self) -> Optional[str]:
        """The durable verdict this hypothesis already carries, if any.

        The earliest BLOCKING verdict in its history — what a re-test supersedes
        rather than replaces, and what a reader must still be shown.
        """
        for record in _prior_records(self.history):
            if record.get("blocks"):
                return str(record.get("verdict"))
        return None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Hypothesis":
        """Build from the JSON an agent tool call carries. Tolerant of missing
        fields and of a free-text falsifier, which is parsed into structure."""
        falsifiers: list[Falsifier] = []
        raw = data.get("falsifiers") or data.get("falsifier") or []
        if isinstance(raw, str):
            falsifiers = parse_falsifier(raw, alpha=float(data.get("alpha", 0.05) or 0.05))
        else:
            items = [raw] if isinstance(raw, dict) else raw
            for item in items:
                if isinstance(item, Falsifier):
                    falsifiers.append(item)
                elif isinstance(item, str):
                    falsifiers.extend(parse_falsifier(item, alpha=float(data.get("alpha", 0.05) or 0.05)))
                elif isinstance(item, dict) and item.get("statistic"):
                    falsifiers.append(Falsifier(
                        statistic=str(item["statistic"]),
                        comparator=str(item.get("comparator", "<=")),
                        threshold=float(item.get("threshold", 0.0)),
                    ))
        return cls(
            claim=str(data.get("claim") or data.get("statement") or ""),
            feature=str(data.get("feature") or ""),
            target=str(data.get("target") or ""),
            direction=_coerce(Direction, data.get("direction"), Direction.NONZERO),
            effect_measure=_coerce(EffectMeasure, data.get("effect_measure") or data.get("statistic"),
                                   EffectMeasure.UNSPECIFIED),
            controls=[str(c) for c in (data.get("controls") or [])],
            stratify_by=(str(data["stratify_by"]) if data.get("stratify_by") else None),
            falsifiers=falsifiers,
            alpha=float(data.get("alpha", 0.05) or 0.05),
            id=str(data.get("id") or ""),
            registered_at_step=data.get("registered_at_step"),
            # Verdicts already recorded against this claim. Restored as records
            # rather than dropped: durability that only exists while one Python
            # object is alive is not durability.
            history=[dict(h) for h in (data.get("history") or []) if isinstance(h, dict)],
        )


def _prior_records(history: Sequence[Any]) -> list[dict[str, Any]]:
    """Earlier verdicts as compact records, from live objects or from
    persistence. One reader for both, so a round-trip cannot quietly halve the
    history the run is standing on."""
    out: list[dict[str, Any]] = []
    for item in history or []:
        if isinstance(item, dict):
            out.append(dict(item))
        elif hasattr(item, "record"):
            out.append(item.record())
    return out


def _coerce(enum_cls, value: Any, default):
    if isinstance(value, enum_cls):
        return value
    key = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    for member in enum_cls:
        if member.value == key:
            return member
    if enum_cls is EffectMeasure and key in _MEASURE_BY_STATISTIC:
        return _MEASURE_BY_STATISTIC[key]
    return default


# ----------------------------------------------------------------------
# FREE-TEXT FALSIFIER -> STRUCTURE
# ----------------------------------------------------------------------
#: Surface forms a model writes for each statistic. This is a VOCABULARY (what
#: a word denotes), not a decision rule: nothing here decides a verdict, it only
#: maps "adjusted OR" onto the key the result block uses. New surface forms cost
#: one entry; a wrong one produces a TEST_MISMATCH, never a false SUPPORTED.
_STAT_WORDS = [
    (r"p[-\s]?value|\bp\b", "p_value"),
    (r"odds\s*ratio|\bORs?\b|\baOR\b", "odds_ratio"),
    (r"coefficient|\bbeta\b|slope", "coefficient"),
    (r"correlation|pearson|\brho\b|\br\b", "correlation"),
    (r"mean\s+difference", "mean_difference"),
    (r"\bAUC\b|roc", "auc"),
    (r"\bF\b|welch", "group_difference"),
]

_CONDITION_RE = re.compile(
    r"(?P<lhs>[A-Za-z][A-Za-z\s_\-]{0,40}?)\s*"
    r"(?P<cmp><=|>=|!=|==|<|>|is\s+at\s+most|is\s+at\s+least|"
    r"no\s+greater\s+than|no\s+less\s+than|exceeds|falls\s+below)\s*"
    r"(?P<rhs>[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)",
)

_CMP_WORDS = {
    "is at most": "<=", "no greater than": "<=", "falls below": "<",
    "is at least": ">=", "no less than": ">=", "exceeds": ">",
}


#: Significance named as a WORD rather than as a number: "the effect is not
#: statistically significant", "p fails to reach significance". A model writes
#: this at least as often as it writes a threshold, and `_CONDITION_RE` requires
#: a numeric right-hand side, so every one of them parsed to nothing — and a
#: hypothesis whose only falsifier parsed to nothing cannot be adjudicated at
#: all. The threshold such a phrase means is the caller's `alpha`; there is no
#: other number it could mean.
_NOT_SIGNIFICANT_RE = re.compile(
    r"\b(?:not|fails?\s+to\s+(?:reach|attain)|does\s+not\s+reach|no)\b[^.;]{0,40}?"
    r"\bsignifican",
    re.I,
)


def parse_falsifier(text: str, alpha: float = 0.05) -> list[Falsifier]:
    """Turn a prose falsifier into structure. Returns [] when nothing parses —
    which is itself informative: an unparseable falsifier cannot adjudicate, and
    ``adjudicate`` reports that instead of guessing.

    ``alpha`` is the significance level the CALLER registered, and it is used
    only where the prose names significance without naming a number. It never
    overrides a threshold the text states: "the p-value >= 0.05" parses to 0.05
    even when the hypothesis was registered at 0.01, because rewriting a
    pre-registered falsifier to a level its author did not write is the one
    thing a parser of pre-registrations must not do. Both callers already
    computed and passed this and the body read it nowhere, so a run registered
    at alpha = 0.01 adjudicated its worded falsifiers at nothing at all.
    """
    out: list[Falsifier] = []
    if not text:
        return out
    for m in _CONDITION_RE.finditer(text):
        lhs = m.group("lhs").strip().lower()
        comparator = _CMP_WORDS.get(" ".join(m.group("cmp").lower().split()), m.group("cmp"))
        if comparator not in _COMPARATORS:
            continue
        statistic = next(
            (name for pattern, name in _STAT_WORDS if re.search(pattern, lhs, re.I)),
            None,
        )
        if statistic is None:
            continue
        try:
            threshold = float(m.group("rhs"))
        except ValueError:
            continue
        out.append(Falsifier(statistic=statistic, comparator=comparator, threshold=threshold))
    # Only when the text stated no p-value condition of its own: a worded
    # phrase beside an explicit threshold is the same condition said twice,
    # and adding a second one at a different level would let a hypothesis be
    # refuted by its own restatement.
    if not any(f.statistic == "p_value" for f in out) and _NOT_SIGNIFICANT_RE.search(text):
        out.append(Falsifier(statistic="p_value", comparator=">=", threshold=float(alpha)))
    # Deduplicate while preserving order.
    seen: set[tuple[str, str, float]] = set()
    unique: list[Falsifier] = []
    for f in out:
        key = (f.statistic, f.comparator, f.threshold)
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


# ======================================================================
# OBSERVED EFFECT
# ======================================================================
@dataclass
class ObservedEffect:
    """A result normalised to the fields adjudication needs, from either the
    legacy bivariate result block or ``multivariate.analyse``."""

    available: bool
    effect_measure: EffectMeasure = EffectMeasure.UNSPECIFIED
    statistic_name: str = ""
    value: Optional[float] = None
    p_value: Optional[float] = None
    ci: Optional[tuple[float, float]] = None
    n: int = 0
    controls: list[str] = field(default_factory=list)
    test: str = ""
    reason: str = ""
    #: Why it is unavailable, when it is. "refused" means the engine declined
    #: because the DATA does not satisfy the test's preconditions — a unit root,
    #: a collinear design. That is a different fact from "no result was
    #: produced", and it earns a different verdict: telling a user their
    #: spurious regression was "inconclusive" invites them to collect more data,
    #: which cannot help.
    unavailable_kind: str = ""
    #: The reversal check's IDENTIFICATION verdict, when the result carried one.
    #: `"not_identified"` means the feature and the variables held with it carry
    #: nearly the same information in these rows, so the adjusted estimate is a
    #: wide interval around zero rather than a measurement of zero. The numbers
    #: above are REAL and are kept — what is unavailable is the attribution, and
    #: `adjudicate` refuses to read a non-significant estimate as evidence of
    #: absence when this is set. Before this field the whole `reversal` block was
    #: a BRANCH SELECTOR (`"reversal" in result`) that nothing ever opened.
    identification: str = ""
    identification_detail: str = ""

    @property
    def null_value(self) -> float:
        return _NULL_VALUE.get(self.effect_measure, 0.0)

    @property
    def direction(self) -> Direction:
        if self.value is None or not math.isfinite(self.value):
            return Direction.NULL
        if self.value > self.null_value:
            return Direction.POSITIVE
        if self.value < self.null_value:
            return Direction.NEGATIVE
        return Direction.NULL

    def values_for_falsifier(self) -> dict[str, Optional[float]]:
        return {
            self.effect_measure.value: self.value,
            "p_value": self.p_value,
            "n": float(self.n),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "effect_measure": self.effect_measure.value,
            "statistic_name": self.statistic_name,
            "value": self.value,
            "p_value": self.p_value,
            "ci": list(self.ci) if self.ci else None,
            "n": self.n,
            "controls": list(self.controls),
            "test": self.test,
            "reason": self.reason,
            "identification": self.identification,
        }


def observed_from_result(result: dict[str, Any]) -> ObservedEffect:
    """Normalise any Labrynn result dict into an ``ObservedEffect``.

    Understands ``multivariate.analyse`` output and the legacy
    ``<<<LABRYNN_RESULT>>>`` pearson/anova block. Anything it cannot read comes
    back ``available=False`` with a reason — never with a substituted number.
    """
    if not isinstance(result, dict) or not result:
        return ObservedEffect(available=False, reason="No result was supplied.")

    status = str(result.get("status", "ok"))
    if status not in ("ok", ""):
        return ObservedEffect(
            available=False, test=str(result.get("test", "")),
            reason=str(result.get("reason") or f"The test did not complete (status: {status})."),
            unavailable_kind=status,
        )

    # -- multivariate.analyse -----------------------------------------
    # The branch is selected by the SHAPE of the result (a `reversal` key and an
    # adjusted/crude focal estimate), and `agent_loop` injects `reversal` into
    # every timeseries result to reach it. So the branch is right and the LABEL
    # was not: a temporal fit was recorded as `test: "multivariate"`, and that
    # label travels into the program ledger, where it becomes part of a
    # six-month trajectory describing a test that never ran. Take the name from
    # the result when it gives one.
    if result.get("test") == "multivariate" or "reversal" in result:
        named = str(result.get("test") or "multivariate")
        # THE VERDICT INSIDE THE BRANCH SELECTOR, opened at last. `reversal` has
        # decided this branch since the module was written and its CONTENTS were
        # never read here -- which is how a `not_identified` verdict (the design
        # cannot separate the feature from the controls) reached adjudication
        # indistinguishable from a clean null and came back NULL_ESTABLISHED,
        # "evidence OF absence". Those are opposite instructions to a reader.
        _rev = result.get("reversal")
        _rev = _rev if isinstance(_rev, dict) else {}
        _ident = str(_rev.get("verdict") or "") if _rev.get("verdict") == "not_identified" else ""
        headline = result.get("adjusted") or result.get("crude") or {}
        focal = (headline or {}).get("focal") or {}
        if not focal:
            return ObservedEffect(
                available=False, test=named, controls=list(result.get("controls") or []),
                reason=str(result.get("reason") or (headline or {}).get("reason")
                           or "No focal estimate was produced."),
            )
        measure = _coerce(EffectMeasure, focal.get("effect_measure"), EffectMeasure.UNSPECIFIED)
        ci = None
        if focal.get("ci_low") is not None and focal.get("ci_high") is not None:
            ci = (float(focal["ci_low"]), float(focal["ci_high"]))
        return ObservedEffect(
            available=True, effect_measure=measure,
            statistic_name=str(focal.get("effect_measure") or ""),
            value=_num(focal.get("estimate")), p_value=_num(focal.get("p_value")),
            ci=ci, n=int(focal.get("n") or headline.get("n") or 0),
            controls=[str(c) for c in (headline.get("controls") or [])],
            test=named,
            identification=_ident,
            identification_detail=str(_rev.get("detail") or "") if _ident else "",
        )

    # -- legacy bivariate result block --------------------------------
    test = str(result.get("test") or "")
    for key in ("odds_ratio", "r", "pearson_r", "spearman_rho", "welch_f", "f_stat",
                "auc", "roc_auc", "coefficient", "mean_difference"):
        if result.get(key) is not None:
            return ObservedEffect(
                available=True,
                effect_measure=_MEASURE_BY_STATISTIC.get(key, EffectMeasure.UNSPECIFIED),
                statistic_name=key, value=_num(result.get(key)),
                p_value=_num(result.get("p_value") or result.get("recommended_p")),
                n=int(result.get("n") or 0), controls=[], test=test,
            )
    return ObservedEffect(
        available=False, test=test,
        reason="The result carries no recognised effect statistic.",
    )


def _num(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


# ======================================================================
# THE VERDICT
# ======================================================================
@dataclass
class Adjudication:
    verdict: AdjudicationVerdict
    reason: str
    hypothesis: dict[str, Any]
    observed: dict[str, Any]
    fired: list[str] = field(default_factory=list)      # falsifiers that fired
    unevaluable: list[str] = field(default_factory=list)  # falsifiers with no statistic
    mismatch_kind: str = ""     # "effect_measure" | "adjustment" | "no_statistic" | ""
    #: Which attempt at this hypothesis produced this verdict (1 = the first).
    attempt: int = 1
    #: Compact records of every EARLIER verdict on the same hypothesis, oldest
    #: first. Non-empty means this verdict SUPERSEDES rather than replaces.
    supersedes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def prior_blocking(self) -> list[dict[str, Any]]:
        """Earlier verdicts on this hypothesis that blocked."""
        return [p for p in self.supersedes if p.get("blocks")]

    @property
    def blocks(self) -> bool:
        """A run whose hypothesis was refuted or answered by the wrong test must
        not be reported as a confirmation.

        A blocking verdict is DURABLE. Re-running the same hypothesis on a
        filtered subset until it comes back INCONCLUSIVE used to overwrite the
        refutation with no residue anywhere — p-hacking with extra steps, in the
        one product whose pitch is that it does not do that. The later verdict
        is still reported as what the later test found; it just cannot un-refute
        what the earlier one already found.
        """
        own = self.verdict in (
            AdjudicationVerdict.REFUTED,
            AdjudicationVerdict.TEST_MISMATCH,
            AdjudicationVerdict.ASSUMPTION_VIOLATED,
            AdjudicationVerdict.SUPPORTED_IN_SAMPLE_ONLY,
        )
        return own or bool(self.prior_blocking)

    def record(self) -> dict[str, Any]:
        """A compact, non-recursive summary — how this verdict is remembered by
        the ones that supersede it."""
        obs = self.observed or {}
        return {
            "attempt": self.attempt,
            "verdict": self.verdict.value,
            "blocks": self.verdict in (
                AdjudicationVerdict.REFUTED, AdjudicationVerdict.TEST_MISMATCH,
                AdjudicationVerdict.ASSUMPTION_VIOLATED,
                AdjudicationVerdict.SUPPORTED_IN_SAMPLE_ONLY,
            ),
            "reason": self.reason,
            "statistic": obs.get("statistic_name"),
            "value": obs.get("value"),
            "p_value": obs.get("p_value"),
            "n": obs.get("n"),
            "controls": list(obs.get("controls") or []),
        }

    def to_dict(self) -> dict[str, Any]:
        # The hypothesis as it stands AFTER this verdict. `self.hypothesis` was
        # snapshotted before the verdict existed, so a `Hypothesis` rebuilt from
        # a persisted payload came back with this refutation missing — the
        # verdict was durable everywhere except in the artefact that carries it.
        hypothesis = {**self.hypothesis,
                      "history": list(self.supersedes) + [self.record()]}
        return {
            "verdict": self.verdict.value,
            "reason": self.reason,
            "mismatch_kind": self.mismatch_kind,
            "fired_falsifiers": list(self.fired),
            "unevaluable_falsifiers": list(self.unevaluable),
            "hypothesis": hypothesis,
            "observed": self.observed,
            "attempt": self.attempt,
            "supersedes": list(self.supersedes),
            "blocks": self.blocks,
            # The verdict that survives everything this hypothesis has been
            # through — what a reader must be shown, and what the run carries.
            "standing_verdict": self.standing_verdict,
        }

    @property
    def standing_verdict(self) -> str:
        """The durable verdict: the earliest blocking one if there is any."""
        for prior in self.supersedes:
            if prior.get("blocks"):
                return str(prior.get("verdict"))
        return self.verdict.value

    def headline(self) -> str:
        """One sentence fit to be a finding title and a memory key — which is
        the sentence cross-run memory actually wants, instead of the first line
        of markdown."""
        h = self.hypothesis
        return (
            f"{self.standing_verdict.replace('_', ' ').upper()}: "
            f"{h.get('feature') or 'feature'} -> {h.get('target') or 'target'}"
            + (f" (adjusted for {', '.join(h.get('controls') or [])})" if h.get("controls") else "")
        )


def adjudicate(
    hypothesis: Hypothesis | dict[str, Any],
    result: dict[str, Any] | ObservedEffect,
    *,
    min_n: int = 30,
    robustness: Optional[dict[str, Any]] = None,
) -> Adjudication:
    """Judge a pre-registered hypothesis against what actually ran.

    The order of checks is the point. Mismatch is tested FIRST, because a
    direction or threshold comparison against the wrong statistic produces a
    confident answer to a question nobody asked — which is precisely what the
    audited run did when it compared a claimed odds ratio to a measured Pearson r.

    Verdicts are DURABLE. Re-adjudicating the same ``Hypothesis`` OBJECT records
    the new verdict as a superseding attempt: it says what the new test found,
    it carries every earlier verdict with it, and it cannot clear a refutation
    an earlier test already produced. (Passing a fresh dict each time gets the
    old memoryless behaviour, because there is then no hypothesis to remember
    against — the loop holds one object per registered hypothesis, which is
    where the history accrues.)
    """
    hyp = hypothesis if isinstance(hypothesis, Hypothesis) else Hypothesis.from_dict(hypothesis)
    obs = result if isinstance(result, ObservedEffect) else observed_from_result(result)
    h_dict, o_dict = hyp.to_dict(), obs.to_dict()
    prior = _prior_records(hyp.history)
    attempt = len(prior) + 1

    def out(verdict, reason, *, fired=(), unevaluable=(), mismatch=""):
        adj = Adjudication(verdict, reason + _supersession_note(prior, obs), h_dict, o_dict,
                           list(fired), list(unevaluable), mismatch,
                           attempt=attempt, supersedes=list(prior))
        hyp.history.append(adj)
        return adj

    def out_robust(verdict, reason, **kw):
        """`out`, with the out-of-sample record allowed to downgrade a pass.

        A claim that held where it was fitted and lost to a naive baseline out
        of sample is not SUPPORTED, and calling it that is how a random-walk
        target got a champion persisted at CV R2 0.9953. It is also not
        REFUTED — the in-sample effect was real. It is its own answer, and the
        vision names it: "the advantage disappears in the most recent
        out-of-sample window."
        """
        wf = robustness or {}
        if verdict is AdjudicationVerdict.SUPPORTED and str(wf.get("verdict")) == "NOT_ROBUST":
            sentence = str(wf.get("sentence") or "").strip()
            return out(
                AdjudicationVerdict.SUPPORTED_IN_SAMPLE_ONLY,
                reason.rstrip(". ") + ". Out of sample it did not hold: "
                + (sentence or "a naive baseline matched or beat it."),
                **kw,
            )
        return out(verdict, reason, **kw)

    # ---- 1. Did a usable test even run? -----------------------------
    if not obs.available:
        if obs.unavailable_kind == "refused":
            return out(AdjudicationVerdict.ASSUMPTION_VIOLATED,
                       obs.reason or "The data does not satisfy this test's preconditions.")
        return out(AdjudicationVerdict.INCONCLUSIVE,
                   obs.reason or "No usable result was produced, so nothing can be judged.")

    # ---- 1b. IS THE DESIGN IDENTIFIED? ------------------------------
    #
    # Before the falsifier, before the mismatch check, because every verdict
    # below reads the estimate as a measurement of this feature's effect and
    # here it is not one. When the feature and the controls carry nearly the
    # same information in these rows, the adjusted estimate is a wide interval
    # around zero; a falsifier reading "OR <= 1.0" then FIRES, a direction test
    # reads NULL, and a precise-enough null reads NULL_ESTABLISHED -- "evidence
    # OF absence". All three are the claim the identification check exists to
    # refuse, and it refuses them by name.
    #
    # ASSUMPTION_VIOLATED, not INCONCLUSIVE, and the docstring of that verdict
    # already named this case ("a design collinear in the feature"): telling a
    # user their collinear comparison was inconclusive sends them to collect
    # more rows of the same data, which cannot separate two variables that move
    # together. The remedy is rows in which they do not.
    #
    # IT BLOCKS, which is the delivery. A blocking adjudication is appended to
    # `result.answer` by the harness at the finish seam and is durable across
    # re-runs -- so this verdict reaches the reader without the model electing
    # to repeat it, which is the thing measured at 0-for-6.
    if obs.identification == "not_identified":
        return out(
            AdjudicationVerdict.ASSUMPTION_VIOLATED,
            "THE DESIGN IS NOT IDENTIFIED, so this test cannot decide the claim either "
            "way. " + (obs.identification_detail or (
                "The feature and the variables held with it carry nearly the same "
                "information in these rows."))
            + " This is NOT a null result: \"the data cannot tell these apart\" and \"the "
            "feature has no effect\" are opposite claims, and only the first was measured. "
            "Report it as not identified (or report the unadjusted estimate AS unadjusted); "
            "more rows of the same data cannot separate two variables that move together.",
        )

    # ---- 2. TEST-MISMATCH: can this test answer this hypothesis? -----
    wanted = hyp.effect_measure
    if wanted is not EffectMeasure.UNSPECIFIED:
        allowed = _INTERCHANGEABLE.get(wanted, frozenset({wanted}))
        if obs.effect_measure not in allowed:
            return out(
                AdjudicationVerdict.TEST_MISMATCH,
                f"The hypothesis is stated in terms of {wanted.value.replace('_', ' ')}, but the "
                f"test that ran produced {obs.statistic_name or obs.effect_measure.value} "
                f"({obs.test or 'unknown test'}), which cannot express it. "
                "Re-run with a test whose effect measure matches the registered claim.",
                mismatch="effect_measure",
            )

    missing_controls = [c for c in hyp.controls if c not in obs.controls]
    if missing_controls:
        return out(
            AdjudicationVerdict.TEST_MISMATCH,
            f"The hypothesis claims an effect adjusted for {', '.join(hyp.controls)}, but the "
            f"test that ran adjusted for {', '.join(obs.controls) or 'nothing'}. An unadjusted "
            f"estimate cannot confirm or refute an adjusted claim ({', '.join(missing_controls)} "
            "not held fixed).",
            mismatch="adjustment",
        )

    # ---- 3. Falsifiers, evaluated against the statistics produced ----
    values = obs.values_for_falsifier()
    fired: list[str] = []
    unevaluable: list[str] = []
    for f in hyp.falsifiers:
        verdict = f.evaluate(values)
        if verdict is None:
            unevaluable.append(f.describe())
        elif verdict:
            fired.append(f.describe())

    if hyp.falsifiers and not fired and len(unevaluable) == len(hyp.falsifiers):
        return out(
            AdjudicationVerdict.TEST_MISMATCH,
            "None of the registered falsifiers could be evaluated: the statistics they name "
            f"({'; '.join(unevaluable)}) were not produced by the test that ran.",
            unevaluable=unevaluable, mismatch="no_statistic",
        )

    if fired:
        return out(
            AdjudicationVerdict.REFUTED,
            "REFUTED by the pre-registered falsifier(s): " + "; ".join(fired)
            + f". Measured {obs.statistic_name or obs.effect_measure.value} = "
            + (f"{obs.value:.4g}" if obs.value is not None else "n/a")
            + (f", p = {obs.p_value:.4g}" if obs.p_value is not None else "")
            + f", n = {obs.n}.",
            fired=fired, unevaluable=unevaluable,
        )

    # ---- 4. Direction: a sign opposite the claim refutes it ----------
    significant = obs.p_value is not None and obs.p_value < hyp.alpha
    if hyp.direction in (Direction.POSITIVE, Direction.NEGATIVE) and obs.direction != hyp.direction:
        if significant:
            return out(
                AdjudicationVerdict.REFUTED,
                f"The claim states a {hyp.direction.value} association; the measured "
                f"{obs.statistic_name or obs.effect_measure.value} = "
                + (f"{obs.value:.4g}" if obs.value is not None else "n/a")
                + f" is {obs.direction.value} relative to the null "
                f"({obs.null_value:g}) and significant at alpha = {hyp.alpha:g}.",
                unevaluable=unevaluable,
            )
        return out(
            AdjudicationVerdict.INCONCLUSIVE,
            f"The measured effect points {obs.direction.value} against a claimed "
            f"{hyp.direction.value} association, but it is not significant "
            + (f"(p = {obs.p_value:.4g})" if obs.p_value is not None else "(no p-value)")
            + ". The claim is not confirmed and not refuted.",
            unevaluable=unevaluable,
        )

    # ---- 5. A null: underpowered, unmeasured, or established ---------
    #
    # THREE outcomes, not two. "We found nothing" and "there is nothing" are
    # different findings and the user acts on them in opposite directions, so
    # they get different verdicts rather than different sentences under one.
    # A third case sits between them and used to be read as the good one: a
    # test that produced NO interval at all, where precision is simply unknown.
    if not significant:
        detail = f"p = {obs.p_value:.4g}" if obs.p_value is not None else "no p-value was produced"

        if obs.n < min_n:
            return out(
                AdjudicationVerdict.INCONCLUSIVE,
                f"No significant effect ({detail}), but on {obs.n} rows — fewer than the "
                f"{min_n} this judgement needs. Too little data to tell a real absence from "
                "a null nobody had the power to reject."
                + _what_was_detectable(obs.n, hyp.alpha),
                unevaluable=unevaluable,
            )

        if obs.ci is None:
            # The branch that used to claim "the interval is tight" with no
            # interval. An unmeasured precision is unknown, not good.
            return out(
                AdjudicationVerdict.INCONCLUSIVE,
                f"No significant effect ({detail}, n = {obs.n}). The test produced no "
                "confidence interval, so how precisely the null was measured is unknown; "
                "absence of an interval is not evidence of a tight one, and this cannot be "
                "read as evidence of absence.",
                unevaluable=unevaluable,
            )

        if _ci_admits_a_real_effect(obs.ci, obs.null_value):
            return out(
                AdjudicationVerdict.INCONCLUSIVE,
                f"No significant effect ({detail}, n = {obs.n}). The confidence interval "
                f"[{min(obs.ci):.4g}, {max(obs.ci):.4g}] still admits effects large enough "
                "to matter, so this is an underpowered null, not evidence of absence. "
                "More data can settle it."
                + _what_was_detectable(obs.n, hyp.alpha),
                unevaluable=unevaluable,
            )

        # Precise, and around the null. What that MEANS depends on what was
        # claimed — which is the whole reason Direction.NULL is a real claim in
        # this module and not a missing value.
        interval = f"[{min(obs.ci):.4g}, {max(obs.ci):.4g}]"
        if hyp.direction is Direction.NULL:
            # Deliberately not `out_robust`: the out-of-sample downgrade exists
            # for an effect that was fitted and did not travel. An established
            # absence has no fitted effect to lose.
            return out(
                AdjudicationVerdict.SUPPORTED,
                f"The claim is that there is NO association, and that is what the data "
                f"shows precisely: {detail}, n = {obs.n}, and the confidence interval "
                f"{interval} is tight around the null ({obs.null_value:g}), excluding any "
                "effect large enough to matter.",
                unevaluable=unevaluable,
            )
        return out(
            AdjudicationVerdict.NULL_ESTABLISHED,
            f"The claimed effect is NOT THERE, and the test was precise enough to say so: "
            f"{detail}, n = {obs.n}, and the confidence interval {interval} is tight around "
            f"the null ({obs.null_value:g}), excluding any effect large enough to matter. "
            "This is evidence of absence, not an underpowered null — more data will not "
            "change it.",
            unevaluable=unevaluable,
        )

    if hyp.direction is Direction.NULL:
        return out(
            AdjudicationVerdict.REFUTED,
            "The claim states there is NO association, but a significant effect was measured "
            f"({obs.statistic_name} = " + (f"{obs.value:.4g}" if obs.value is not None else "n/a")
            + f", p = {obs.p_value:.4g}).",
            unevaluable=unevaluable,
        )

    return out_robust(
        AdjudicationVerdict.SUPPORTED,
        f"The measured {obs.statistic_name or obs.effect_measure.value} = "
        + (f"{obs.value:.4g}" if obs.value is not None else "n/a")
        + f" is {obs.direction.value} as claimed, significant at alpha = {hyp.alpha:g} "
        f"(p = {obs.p_value:.4g}, n = {obs.n}), and no registered falsifier fired."
        + (f" NOTE: {len(unevaluable)} falsifier(s) could not be evaluated: "
           f"{'; '.join(unevaluable)}." if unevaluable else ""),
        unevaluable=unevaluable,
    )


def _supersession_note(prior: list[dict[str, Any]], obs: ObservedEffect) -> str:
    """The sentence a re-test has to say about itself.

    A superseding test must DECLARE that it is one, and name what changed
    between the two runs. Without this, "I filtered to the accounts where it
    worked" and "I found a better specification" are indistinguishable in the
    record — and the first one is the failure mode this whole module exists to
    make impossible.
    """
    if not prior:
        return ""
    blocking = [p for p in prior if p.get("blocks")]
    parts = [
        f"\n\nSUPERSEDING TEST (attempt {len(prior) + 1}). This hypothesis has already been "
        f"adjudicated {len(prior)} time(s):"
    ]
    for p in prior:
        parts.append(
            f"\n  - attempt {p['attempt']}: {str(p['verdict']).replace('_', ' ').upper()} "
            f"({p.get('statistic') or 'statistic'} = {p.get('value')}, p = {p.get('p_value')}, "
            f"n = {p.get('n')}"
            + (f", adjusted for {', '.join(p['controls'])}" if p.get("controls") else "")
            + ")"
        )
    parts.append(
        f"\n  - attempt {len(prior) + 1} (this one): "
        f"{obs.statistic_name or obs.effect_measure.value} = {obs.value}, "
        f"p = {obs.p_value}, n = {obs.n}"
        + (f", adjusted for {', '.join(obs.controls)}" if obs.controls else "")
    )
    if blocking:
        parts.append(
            "\nThe earlier " + ", ".join(
                str(p["verdict"]).replace("_", " ").upper() for p in blocking
            )
            + " verdict STANDS. A pre-registered claim that failed on one sample is not "
            "cleared by re-testing it on another; re-running until the answer changes is the "
            "thing pre-registration exists to prevent. If this attempt used a different "
            "sample, filter or specification, that is a NEW question and needs its own "
            "pre-registration."
        )
    return "".join(parts)


def _what_was_detectable(n: int, alpha: float) -> str:
    """The clause an underpowered null owes the reader, or "" if none can be had.

    `magnitude.FLAGS["null_but_underpowered"]` has always ended with "say what
    WAS detectable"; this is the sentence that finally says it. MEASURED, alpha
    06B, which asks for exactly this and got only the first half.

    Phrased as a property of the DESIGN — n and alpha — because
    `minimum_detectable` answers on the CORRELATION scale and the observed
    effect is frequently an odds ratio. Attaching a correlation to an odds
    ratio is the units error `_INTERCHANGEABLE` exists to prevent, so the
    clause stands on its own and is never glued to the measured statistic.

    Never raises: this runs inside the verdict path, and a failure to compute a
    courtesy sentence must not cost the caller its adjudication.
    """
    try:
        from app.engines import magnitude

        mde = magnitude.minimum_detectable(int(n), alpha=float(alpha))
        value = mde.get("value")
        if value is None:
            return ""
        return (
            f" At n = {n} and alpha = {alpha:g}, this design could have detected a "
            f"correlation of about {abs(float(value)):.2f} or larger with "
            f"{magnitude.DEFAULT_POWER:.0%} power; anything smaller than that it could "
            "not have seen, which is why this is a limit of the sample and not a "
            "finding about the world."
        )
    except Exception:  # pragma: no cover - a verdict must never fail to return
        logger.warning("minimum detectable effect unavailable", exc_info=True)
        return ""


def _ci_admits_a_real_effect(ci: Sequence[float], null_value: float, factor: float = 1.25) -> bool:
    """Is the interval wide enough that a materially large effect is still inside it?

    ``factor`` is on the ratio scale for an odds ratio (a 25% change in odds) and
    on the absolute scale otherwise. This is a bluntness threshold, not a power
    calculation: it exists so a null on 40 rows is not reported with the same
    confidence as a null on 40,000.
    """
    lo, hi = sorted(float(x) for x in ci)
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return True
    if null_value == 1.0:  # ratio scale
        return hi >= factor or lo <= 1.0 / factor
    return max(abs(hi - null_value), abs(lo - null_value)) >= (factor - 1.0)

