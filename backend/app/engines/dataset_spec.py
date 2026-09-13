"""Acting on the specification instead of filing it.

MEASURED. Asked to "explain revenue per region over time", the builder derived
a specification and then used it as decoration in the lineage:

    required_features    4 asked for, 0 produced, reported as success
    derived_metrics      3 asked for, 0 computed
    validation_criteria  3 stated,    0 checked

`required_features` now reports its own coverage. This module closes the other
two — it computes the metrics it can and checks the criteria it can, and says
plainly which ones it could not.

HOW THIS AVOIDS BEING A PHRASE DICTIONARY
-----------------------------------------
A derived metric arrives as English: "total_revenue_per_region",
"average order value by customer". Matching whole phrases would be a lookup
table that works on one project's wording and nothing else.

What is matched instead is STRUCTURE, and the load-bearing half of it comes
from the data:

    the COLUMNS       taken from the frame in hand. `revenue` and `region` are
                      recognised because they are columns, not because anyone
                      listed them. A metric naming something that is not a
                      column is reported as uncomputable, which is the truth.
    the AGGREGATION   a small closed vocabulary — the English words for the
                      operations pandas has. This is a fact about the language,
                      like the hedge and causal vocabularies in
                      `antihallucination`: there is no registry of ways to say
                      "average" to derive it from.

So a metric is computed when the data can answer it, and skipped with a reason
when it cannot. Nothing is invented and nothing is guessed.

AND WHY A CRITERION IS NEVER "VERIFIED"
---------------------------------------
"Revenue values must be non-negative numeric entries" is checkable. "Timestamps
must be chronologically ordered with no duplicate region-period records" is
three claims in a sentence, and a checker that pattern-matched its way to
"passed" would be asserting something nobody measured — in a lineage report,
which exists to be trusted.

So the outcome is three-valued: HOLDS, VIOLATED, or NOT CHECKED with the reason.
A criterion nobody could check reads as unchecked, never as satisfied.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Optional, Sequence

import pandas as pd

logger = logging.getLogger(__name__)

#: English for the aggregations pandas performs. A language fact, not a product
#: list: there is no registry of ways to say "average" to read this off.
#: Ordered longest-first where prefixes collide, so "median" is not read as "me".
AGGREGATIONS: dict[str, str] = {
    "total": "sum", "sum": "sum", "sum of": "sum", "combined": "sum",
    "average": "mean", "avg": "mean", "mean": "mean",
    "median": "median",
    "count": "count", "number": "count", "number of": "count", "how many": "count",
    "distinct": "nunique", "unique": "nunique",
    "max": "max", "maximum": "max", "highest": "max", "peak": "max",
    "min": "min", "minimum": "min", "lowest": "min",
    "std": "std", "stdev": "std", "deviation": "std", "spread": "std",
}

#: A metric that named a grouping but no operation. Both a total and a mean are
#: produced for it — see `compute_metrics`.
_UNSTATED = "unstated"

#: Words that mean "grouped by" in a metric's name.
_PER = re.compile(r"\b(?:per|by|for\s+each|across|grouped\s+by)\b")


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", str(text).lower()) if t]


def _match_column(tokens: Sequence[str], columns: Sequence[str]) -> Optional[str]:
    """The column these tokens name, if any.

    Longest match wins, so `order_value` is preferred over `order` when both
    are columns. Compared on letters only, because a spec writes
    `revenue_amount` and a file writes `Revenue Amount`.
    """
    joined = "".join(tokens)
    best, best_len = None, 0
    for column in columns:
        key = "".join(_tokens(column))
        if not key:
            continue
        if (key in joined or joined in key) and len(key) > best_len:
            best, best_len = column, len(key)
    return best


@dataclass
class Metric:
    """One derived metric, computed or explained."""

    asked: str
    computed: bool
    column: str = ""          # the name it was written out as
    aggregation: str = ""
    measure: str = ""
    group: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "asked": self.asked, "computed": self.computed, "column": self.column,
            "aggregation": self.aggregation, "measure": self.measure,
            "group": self.group, "reason": self.reason,
        }


def parse_metric(asked: str, columns: Sequence[str]) -> Metric:
    """Read a metric's English into `(aggregation, measure, group)`.

    Uncomputable is a normal answer and carries its reason — a metric naming
    something that is not a column cannot be computed from this data, and
    saying so is more useful than a guess at what was meant.
    """
    text = str(asked or "").strip()
    if not text:
        return Metric(asked=asked, computed=False, reason="the metric has no name")

    lowered = " ".join(_tokens(text))
    aggregation = ""
    for word in sorted(AGGREGATIONS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            aggregation = AGGREGATIONS[word]
            break
    parts = _PER.split(" ".join(_tokens(text)), maxsplit=1)
    measure = _match_column(_tokens(parts[0]), columns)
    group = _match_column(_tokens(parts[1]), columns) if len(parts) > 1 else None

    if measure is None:
        return Metric(asked=asked, computed=False, aggregation=aggregation,
                      reason="names no column in this dataset to measure")

    if not aggregation:
        if not group:
            # Neither an operation nor a grouping: there is no computation
            # described here. "revenue_growth_rate" names a real column and
            # asks for something this cannot derive from it, and answering
            # with a mean under that name would be worse than answering not
            # at all.
            return Metric(
                asked=asked, computed=False, measure=measure,
                reason="names neither an aggregation nor a grouping, so what to "
                       "compute is unstated")
        # "revenue per region" — the grouping is explicit and the operation is
        # not. BOTH are produced rather than one guessed, which is the same
        # decision `dataset_combine.aggregate_to_key` already makes for the
        # same reason: which of a total and a mean matters is the caller's
        # question, not this function's, and each is named for what made it.
        return Metric(asked=asked, computed=True, aggregation=_UNSTATED,
                      measure=measure, group=group)

    return Metric(asked=asked, computed=True, aggregation=aggregation,
                  measure=measure, group=group or "")


def compute_metrics(
    df: pd.DataFrame, asked: Sequence[str]
) -> tuple[pd.DataFrame, list[Metric]]:
    """Compute what the spec asked for, and say what could not be computed.

    A GROUPED metric becomes a column on the frame, broadcast back to the rows
    of its group — the dataset stays one table, which is what every downstream
    tool expects. An UNGROUPED one is a single number and is reported rather
    than written, because a constant column carries no information and
    `_clean_and_validate` would drop it as zero-variance in the next breath.
    """
    out = df.copy()
    results: list[Metric] = []
    columns = [str(c) for c in df.columns]

    for item in asked or []:
        metric = parse_metric(str(item), columns)
        if not metric.computed:
            results.append(metric)
            continue
        try:
            if metric.group:
                grouped = out.groupby(metric.group, dropna=False, observed=True)
                # `_UNSTATED` means the metric named a grouping but no
                # operation. Both are produced, each labelled for what made it,
                # so nothing here is a guess at which was meant.
                wanted = (("sum", "mean") if metric.aggregation == _UNSTATED
                          else (metric.aggregation,))
                made = []
                for how in wanted:
                    name = f"{metric.measure}_{how}_per_{metric.group}"
                    out[name] = grouped[metric.measure].transform(how)
                    made.append(name)
                metric.column = ", ".join(made)
                if metric.aggregation == _UNSTATED:
                    metric.reason = (
                        "no operation was named, so both a total and a mean were "
                        "produced — which one answers the question is yours to say")
            else:
                value = getattr(out[metric.measure], metric.aggregation)()
                metric.column = ""
                metric.reason = (
                    f"one number over the whole dataset: "
                    f"{metric.aggregation}({metric.measure}) = {value:.6g}. Not written "
                    "as a column — the same value on every row carries no information."
                )
        except Exception as e:
            metric.computed = False
            metric.reason = f"could not be computed: {type(e).__name__}: {e}"
        results.append(metric)
    return out, results


# ======================================================================
# VALIDATION CRITERIA
# ======================================================================
def _columns_named(text: str, columns: Sequence[str]) -> list[str]:
    """Every column this sentence names, not merely the best match.

    `_match_column` answers "which column is this about" and is right for a
    metric, which has one measure. A criterion can be about several, and the
    difference decides whether it is checkable at all.
    """
    tokens = _tokens(text)
    joined = "".join(tokens)
    found = []
    for column in columns:
        key = "".join(_tokens(column))
        if key and (key in joined or key in tokens):
            found.append(str(column))
    return found


@dataclass
class Check:
    """One criterion, and what was actually measured about it."""

    criterion: str
    outcome: str              # "holds" | "violated" | "not_checked"
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"criterion": self.criterion, "outcome": self.outcome,
                "detail": self.detail}


#: The properties a sentence can assert that this module can actually measure.
#: Each is a claim about a COLUMN, and the column is found in the data — so the
#: pattern carries no column names of its own.
_PROPERTIES: list[tuple[str, str]] = [
    (r"non[- ]?negative|not\s+negative|>=\s*0|at\s+least\s+0", "non_negative"),
    (r"positive|>\s*0", "positive"),
    (r"not\s+(?:be\s+)?null|no\s+nulls?|not\s+missing|non[- ]?null|never\s+empty",
     "not_null"),
    (r"uniqu(?:e|eness)|no\s+duplicates?|distinct", "unique"),
    (r"numeric|a\s+number", "numeric"),
]


def check_criteria(df: pd.DataFrame, criteria: Sequence[str]) -> list[Check]:
    """Measure the criteria that can be measured; say so about the rest.

    THREE-VALUED ON PURPOSE. A criterion this module cannot parse comes back
    `not_checked` with the reason, never `holds`. The lineage report exists to
    be trusted, and "we could not check this" and "this is fine" are opposite
    statements to a reader deciding whether to use the data.
    """
    out: list[Check] = []
    columns = [str(c) for c in df.columns]
    for raw in criteria or []:
        text = str(raw or "").strip()
        if not text:
            continue
        named = _columns_named(text, columns)
        if not named:
            out.append(Check(text, "not_checked",
                             "names no column in this dataset"))
            continue
        if len(named) > 1:
            # A CRITERION ABOUT SEVERAL COLUMNS IS ABOUT THEIR COMBINATION.
            #
            # MEASURED: "no duplicate region-period records" named `region` and
            # `month`, and a single-column check reported `region` VIOLATED for
            # having repeats — which it must, since a region appears in every
            # period. The criterion was about the PAIR, and the answer was
            # confidently wrong in a lineage report.
            #
            # Checking a composite properly means knowing which columns form
            # the key and in what sense, which this cannot read out of a
            # sentence. Unchecked is the honest answer.
            out.append(Check(
                text, "not_checked",
                f"names several columns ({', '.join(sorted(named))}), so it is a claim "
                "about their combination rather than about any one of them"))
            continue
        column = named[0]
        wanted = [name for pattern, name in _PROPERTIES
                  if re.search(pattern, text, re.I)]
        if not wanted:
            out.append(Check(
                text, "not_checked",
                f"mentions {column!r}, but states no property this can measure "
                "(non-negative, positive, not-null, unique, numeric)"))
            continue
        for name in wanted:
            out.append(_measure(df, column, name, text))
    return out


def _could_be_a_key(series: "pd.Series", rows: int) -> bool:
    """Is this column the sort of thing a uniqueness claim could be about?

    Read off `multivariate.is_identifier_like`, which already owns this
    judgement — two copies of a cardinality threshold is how one of them
    drifts. Falls back to "nearly one distinct value per row" if that module
    cannot be imported, which is the same idea at a coarser grain.
    """
    try:
        from app.engines.multivariate import is_identifier_like

        return bool(is_identifier_like(series, rows))
    except Exception:  # pragma: no cover
        logger.debug("identifier heuristic unavailable", exc_info=True)
        return int(series.nunique(dropna=True)) >= max(2, int(0.9 * rows))


def _measure(df: pd.DataFrame, column: str, prop: str, text: str) -> Check:
    """One property of one column, measured."""
    series = df[column]
    try:
        if prop == "not_null":
            missing = int(series.isna().sum())
            return Check(text, "holds" if missing == 0 else "violated",
                         f"{column!r} has {missing} null value(s)")
        if prop == "unique":
            dupes = int(series.duplicated().sum())
            if dupes and not _could_be_a_key(series, len(df)):
                # A COLUMN THAT REPEATS BY DESIGN WAS NEVER MEANT TO BE UNIQUE.
                #
                # MEASURED: "no duplicate region-period records" matched
                # `region` — 3 distinct values over 5 rows — and a uniqueness
                # check called it VIOLATED. Of course it repeats; a region
                # appears in every period. The claim was about the COMBINATION
                # of region and period, and a single-column answer to it is
                # confidently wrong in a report meant to be trusted.
                #
                # The discriminator is in the DATA, not the sentence: a column
                # with few distinct values relative to its rows is a category,
                # and `multivariate.is_identifier_like` already owns that
                # judgement for the rest of the codebase.
                return Check(
                    text, "not_checked",
                    f"{column!r} holds {int(series.nunique(dropna=True))} distinct "
                    f"value(s) over {len(df)} rows, so it is a category rather than an "
                    "identifier — a uniqueness claim mentioning it is about a "
                    "combination of columns, which this cannot read out of a sentence")
            return Check(text, "holds" if dupes == 0 else "violated",
                         f"{column!r} has {dupes} duplicate value(s)")
        numeric = pd.to_numeric(series, errors="coerce")
        readable = int(numeric.notna().sum())
        if prop == "numeric":
            unreadable = int(series.notna().sum()) - readable
            return Check(text, "holds" if unreadable == 0 else "violated",
                         f"{column!r} has {unreadable} value(s) that are not numeric")
        if readable == 0:
            return Check(text, "not_checked",
                         f"{column!r} holds no numeric values to compare")
        if prop == "non_negative":
            bad = int((numeric < 0).sum())
            return Check(text, "holds" if bad == 0 else "violated",
                         f"{column!r} has {bad} value(s) below zero"
                         + (f" (minimum {numeric.min():.6g})" if bad else ""))
        if prop == "positive":
            bad = int((numeric <= 0).sum())
            return Check(text, "holds" if bad == 0 else "violated",
                         f"{column!r} has {bad} value(s) at or below zero")
    except Exception as e:  # pragma: no cover - a check must not end a build
        return Check(text, "not_checked", f"could not be measured: {e}")
    return Check(text, "not_checked", "no measurable property matched")
