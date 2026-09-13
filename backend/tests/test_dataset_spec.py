"""The specification is acted on, or its failure is named.

MEASURED. Asked to "explain revenue per region over time", the builder derived
a specification and filed it as decoration:

    required_features    4 asked for, 0 produced, reported as success
    derived_metrics      3 asked for, 0 computed
    validation_criteria  3 stated,    0 checked

The half of this file that matters most is the second: a metric this cannot
compute, and a criterion this cannot check, must say so. A lineage report that
quietly reports `holds` for something nobody measured is worse than one that
reports nothing, because a reader uses it to decide whether to trust the data.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.dataset_spec import check_criteria, compute_metrics, parse_metric


@pytest.fixture
def frame():
    rng = np.random.default_rng(0)
    n = 200
    return pd.DataFrame({
        "region": rng.choice(list("NSEW"), n),
        "order_id": range(n),
        "revenue": rng.normal(100, 20, n).round(2),
    })


def _made(frame, asked):
    out, results = compute_metrics(frame, asked)
    return out, {m.asked: m for m in results}


# ----------------------------------------------------------------------
# METRICS
# ----------------------------------------------------------------------
def test_a_named_aggregation_is_computed(frame):
    out, made = _made(frame, ["total_revenue_per_region"])
    metric = made["total_revenue_per_region"]
    assert metric.computed and metric.column == "revenue_sum_per_region"
    assert "revenue_sum_per_region" in out.columns


def test_an_unstated_operation_produces_both_rather_than_a_guess(frame):
    """"revenue per region" states the grouping and not the operation. Which of
    a total and a mean was wanted is the caller's question — the same decision
    `dataset_combine.aggregate_to_key` already makes, for the same reason."""
    out, made = _made(frame, ["revenue_per_region"])
    metric = made["revenue_per_region"]
    assert metric.computed
    assert "revenue_sum_per_region" in out.columns
    assert "revenue_mean_per_region" in out.columns
    assert "yours to say" in metric.reason


def test_a_metric_naming_no_column_is_refused(frame):
    _out, made = _made(frame, ["average_order_value"])
    metric = made["average_order_value"]
    assert not metric.computed
    assert "names no column" in metric.reason


def test_a_metric_with_neither_operation_nor_grouping_is_refused(frame):
    """"revenue_growth_rate" names a real column and asks for something this
    cannot derive. Answering with a mean under that name would be worse than
    not answering."""
    _out, made = _made(frame, ["revenue_growth_rate"])
    metric = made["revenue_growth_rate"]
    assert not metric.computed
    assert "neither an aggregation nor a grouping" in metric.reason


def test_an_ungrouped_aggregation_is_reported_not_written(frame):
    """One number over the whole frame is the same value on every row, which
    carries no information and `_clean_and_validate` would drop next."""
    out, made = _made(frame, ["average revenue"])
    metric = made["average revenue"]
    assert metric.computed and metric.column == ""
    assert "one number over the whole dataset" in metric.reason
    assert len(out.columns) == len(frame.columns)


@pytest.mark.parametrize("measure,group", [
    ("defects", "warehouse"), ("conversions", "cohort"), ("v", "k"),
])
def test_it_reads_structure_not_a_phrase_book(measure, group):
    """The columns come from the DATA. A metric recognised because someone
    listed "revenue" would work on one project and nothing else."""
    df = pd.DataFrame({group: list("abab") * 25, measure: range(100)})
    _out, made = _made(df, [f"total_{measure}_per_{group}"])
    metric = made[f"total_{measure}_per_{group}"]
    assert metric.computed, metric.reason
    assert metric.measure == measure and metric.group == group


def test_an_unknown_aggregation_word_does_not_invent_one():
    df = pd.DataFrame({"k": list("ab") * 5, "v": range(10)})
    metric = parse_metric("frobnicated v per k", list(df.columns))
    # No operation named — so both, rather than a guess at "frobnicate".
    assert metric.aggregation != "frobnicated"


# ----------------------------------------------------------------------
# CRITERIA — three-valued, and the third value is the point
# ----------------------------------------------------------------------
def test_a_violated_criterion_is_reported_with_its_evidence():
    df = pd.DataFrame({"revenue": [10.0, -5.0, 3.0]})
    checks = check_criteria(df, ["Revenue values must be non-negative"])
    assert [c.outcome for c in checks] == ["violated"]
    assert "below zero" in checks[0].detail


def test_a_holding_criterion_says_what_it_measured():
    df = pd.DataFrame({"revenue": [10.0, 5.0]})
    checks = check_criteria(df, ["Revenue values must be non-negative"])
    assert checks[0].outcome == "holds"
    assert "0 value(s) below zero" in checks[0].detail


def test_a_criterion_naming_no_column_is_not_checked():
    df = pd.DataFrame({"revenue": [1.0]})
    checks = check_criteria(df, ["The moon must be full"])
    assert checks[0].outcome == "not_checked"


def test_a_criterion_with_no_measurable_property_is_not_checked():
    df = pd.DataFrame({"revenue": [1.0, 2.0]})
    checks = check_criteria(df, ["Revenue should look sensible"])
    assert checks[0].outcome == "not_checked"
    assert "states no property" in checks[0].detail


def test_a_uniqueness_claim_about_a_category_is_not_checked(frame):
    """MEASURED: "no duplicate region-period records" matched `region` — 4
    distinct values over 200 rows — and a single-column check called it
    VIOLATED. Of course a region repeats; it appears in every period. The claim
    was about the COMBINATION, and the answer was confidently wrong."""
    checks = check_criteria(frame, ["there must be no duplicate region records"])
    assert [c.outcome for c in checks] == ["not_checked"]
    assert "category rather than an identifier" in checks[0].detail


def test_a_uniqueness_claim_about_a_real_key_is_still_checked(frame):
    """NON-VACUITY. Dodging every uniqueness claim would make the guard useless."""
    assert check_criteria(frame, ["order_id must be unique"])[0].outcome == "holds"
    broken = frame.copy()
    broken.loc[199, "order_id"] = 0
    checks = check_criteria(broken, ["order_id must be unique"])
    assert checks[0].outcome == "violated"
    assert "1 duplicate" in checks[0].detail


def test_several_columns_named_is_a_claim_about_their_combination():
    df = pd.DataFrame({"region": list("ab") * 50, "period": list("xy") * 50,
                       "v": range(100)})
    checks = check_criteria(df, ["region and period together must be unique"])
    assert checks[0].outcome == "not_checked"
    assert "combination" in checks[0].detail


def test_nothing_is_ever_reported_as_holding_without_a_measurement():
    """The property the whole module turns on. Every `holds` carries the count
    that justifies it; anything unmeasured reads `not_checked`."""
    df = pd.DataFrame({"revenue": [1.0, 2.0], "note": ["a", "b"]})
    for check in check_criteria(df, [
        "Revenue must be non-negative",
        "Revenue must not be null",
        "Notes must be witty",
        "Something about nothing",
    ]):
        if check.outcome == "holds":
            assert any(ch.isdigit() for ch in check.detail), check


def test_a_check_never_ends_the_build():
    """A guard that can kill the thing it guards is worse than the risk."""
    df = pd.DataFrame({"revenue": [None, None]})
    checks = check_criteria(df, ["Revenue must be non-negative"])
    assert checks and checks[0].outcome in {"holds", "violated", "not_checked"}
