"""A SPLIT chart earns provenance by naming the column it split on.

THE GAP THIS CLOSES. `cross_check_grouped_aggregate` re-derives a single-series
chart from the source file and refuses anything carrying a `series` or a
`within`, because those were CAPTIONS THE SCRIPT WROTE: nothing said which
column produced the split or which rows the subset covered, so the harness
could not reproduce it. That refusal was right and it stands. But the canonical
block in `agent_loop.SYSTEM_RULES` and in `artifacts._grouped_bar_chart` IS a
split chart, so the one shape the model was instructed to print was the one
shape that could never be certified -- and after the provenance gate closed,
never drawn.

The fix is not a looser check. It is the block carrying what verification
needs: `series_by` names the column whose levels the series are, `within_by`
the column a whole-figure filter was taken on -- the same (column, level) shape
`by`/`group` already has. And because telling a model to add a field moves less
than doing the work in the harness, the channel INFERS the splitting column
from the labels wherever the file makes it unambiguous. An inferred column can
only weaken the check: a chart that does not reproduce under one is reported
UNVERIFIABLE, never false, so an old persisted block cannot start failing
loudly.

Every test here INVOKES the code. None of them read its source.

The dataset is hand-computable on purpose. Expected values are written out as
literals rather than recomputed with pandas, so a test cannot agree with the
implementation by making the same mistake it does.

    region  year  revenue  churned  country  serial  flat
    A       2024   10       1        X        1       7
    A       2024   20       0        X        2       7
    A       2025   30       0        X        3       7
    A       2025   50       0        X        4       7
    B       2024    5       1        Y        5       7
    B       2024   15       1        Y        6       7
    B       2025  100       0        Y        7       7
    B       2025  200       0        Y        8       7

    mean revenue by (region, year):  A/2024 15, A/2025 40, B/2024 10, B/2025 150
    churn rate  by (region, year):   A/2024 50%, A/2025 0%, B/2024 100%, B/2025 0%
    rows        per (region, year):  2 everywhere
    mean revenue by region alone:    A 27.5, B 80
    mean revenue by region, 2024:    A 15, B 10   (two rows each)

    `country` is a function of `region`; `serial` is unique per row; `flat` is
    constant.
"""

import json

import pandas as pd
import pytest

from app import store
from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import VERIFIED_KEYS_FIELD
from app.engines.artifacts import from_steps
from app.engines.verification_engine import cross_check_grouped_aggregate


@pytest.fixture()
def csv(tmp_path):
    path = tmp_path / "orders.csv"
    pd.DataFrame({
        "region": ["A", "A", "A", "A", "B", "B", "B", "B"],
        "year": [2024, 2024, 2025, 2025, 2024, 2024, 2025, 2025],
        "revenue": [10, 20, 30, 50, 5, 15, 100, 200],
        "churned": [1, 0, 0, 0, 1, 1, 0, 0],
        "country": ["X", "X", "X", "X", "Y", "Y", "Y", "Y"],
        "serial": [1, 2, 3, 4, 5, 6, 7, 8],
        "flat": [7] * 8,
    }).to_csv(path, index=False)
    return str(path)


def _bar(group, series, value, **over):
    bar = {"measure": "mean", "of": "revenue", "by": "region",
           "series_by": "year", "series": series, "group": group, "value": value}
    bar.update(over)
    return bar


#: The split chart as the file actually supports it.
NAMED = [_bar("A", "2024", 15.0), _bar("A", "2025", 40.0),
         _bar("B", "2024", 10.0), _bar("B", "2025", 150.0)]

#: The same chart as a script wrote it before the contract carried the column.
UNNAMED = [{k: v for k, v in b.items() if k != "series_by"} for b in NAMED]


def _observation(bars):
    return "\n".join(
        "<<<LABRYNN_RESULT>>>" + json.dumps(b) + "<<<END>>>" for b in bars
    )


# ===========================================================================
# A named split is re-derived, bar of every series
# ===========================================================================
def test_a_split_chart_that_names_its_column_re_derives(csv):
    out = cross_check_grouped_aggregate(NAMED, csv)
    assert out["available"] is True
    assert out["agrees"] is True, out["reason"]
    assert out["groups_checked"] == 4
    assert out["n_used"] == 8
    assert "year" in out["reason"]


def test_every_bar_of_every_series_is_checked_not_just_the_first(csv):
    """The second series must not ride in on the first one's agreement."""
    bars = [dict(b) for b in NAMED]
    bars[3]["value"] = 999.0            # B/2025, re-derives as 150
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is False, out["reason"]
    assert [m["group"] for m in out["misses"]] == ["B / 2025"]
    assert out["misses"][0]["re_derived"] == pytest.approx(150.0)
    assert "B / 2025" in out["reason"]


def test_a_bar_in_the_wrong_series_is_caught(csv):
    """A/2024 charted with A/2025's value: right numbers, wrong split. A
    single-key regrouping over `region` would have seen neither."""
    bars = [dict(b) for b in NAMED]
    bars[0]["value"] = 40.0
    bars[1]["value"] = 15.0
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is False, out["reason"]
    assert {m["group"] for m in out["misses"]} == {"A / 2024", "A / 2025"}


def test_it_reads_the_file_and_not_the_block(csv, tmp_path):
    other = tmp_path / "other.csv"
    pd.DataFrame({
        "region": ["A", "A", "A", "A", "B", "B", "B", "B"],
        "year": [2024, 2024, 2025, 2025, 2024, 2024, 2025, 2025],
        "revenue": [1, 3, 2, 8, 3, 9, 4, 6],
    }).to_csv(other, index=False)
    out = cross_check_grouped_aggregate(NAMED, str(other))
    assert out["agrees"] is False, out["reason"]


def test_a_rate_split_by_a_column_re_derives_as_a_percentage(csv):
    bars = [{"measure": "rate", "of": "churned", "by": "region", "unit": "%",
             "series_by": "year", "series": s, "group": g, "value": v}
            for g, s, v in (("A", "2024", 50.0), ("A", "2025", 0.0),
                            ("B", "2024", 100.0), ("B", "2025", 0.0))]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is True, out["reason"]
    assert out["scale"] == 100.0


def test_a_row_count_per_bar_is_checked_against_the_pair_not_the_group(csv):
    """Each (region, year) cell holds 2 rows; each region holds 4. A bar
    claiming 4 must not be certified by the x group's own size."""
    honest = [dict(b, n=2) for b in NAMED]
    assert cross_check_grouped_aggregate(honest, csv)["agrees"] is True
    assert "n" in honest[0][VERIFIED_KEYS_FIELD]

    forged = [dict(b, n=4) for b in NAMED]
    assert cross_check_grouped_aggregate(forged, csv)["agrees"] is True
    assert "n" not in forged[0][VERIFIED_KEYS_FIELD], "an unchecked count was admitted"


def test_a_single_series_chart_still_re_derives(csv):
    """The channel's existing shape keeps working through the two-key path."""
    bars = [{"measure": "mean", "of": "revenue", "by": "region",
             "group": g, "value": v} for g, v in (("A", 27.5), ("B", 80.0))]
    assert cross_check_grouped_aggregate(bars, csv)["agrees"] is True


# ===========================================================================
# INFERENCE — the harness finds the column rather than asking for it
# ===========================================================================
def test_the_split_column_is_inferred_when_the_block_does_not_name_it(csv):
    """"2024" is a VALUE, and exactly one column of this file holds it."""
    out = cross_check_grouped_aggregate(UNNAMED, csv)
    assert out["agrees"] is True, out["reason"]
    assert out["inferred_series_by"] == "year"


def test_an_inferred_split_that_disagrees_is_unverifiable_not_a_lie(csv):
    """`agrees=False` accuses. It is not spent on a grouping nobody stated:
    the mismatch may be the inference rather than the chart."""
    bars = [dict(b) for b in UNNAMED]
    bars[3]["value"] = 999.0
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is None, out["reason"]
    assert "series_by" in out["reason"]
    assert out["misses"], "the bars that did not reproduce are still reported"


def test_the_same_disagreement_is_blocking_once_the_column_is_named(csv):
    bars = [dict(b) for b in NAMED]
    bars[3]["value"] = 999.0
    assert cross_check_grouped_aggregate(bars, csv)["agrees"] is False


def test_two_columns_that_both_fit_are_refused_rather_than_guessed(tmp_path):
    """Trying each until one agrees would be fitting the check to the claim."""
    path = tmp_path / "twin.csv"
    pd.DataFrame({
        "region": ["A", "A", "B", "B"],
        "year": [2024, 2025, 2024, 2025],
        "fiscal_year": [2024, 2025, 2024, 2025],
        "revenue": [10, 30, 5, 100],
    }).to_csv(path, index=False)
    bars = [{"measure": "mean", "of": "revenue", "by": "region",
             "series": s, "group": g, "value": v}
            for g, s, v in (("A", "2024", 10.0), ("A", "2025", 30.0),
                            ("B", "2024", 5.0), ("B", "2025", 100.0))]
    out = cross_check_grouped_aggregate(bars, str(path))
    assert out["agrees"] is None
    assert "'year'" in out["reason"] and "'fiscal_year'" in out["reason"]
    assert "series_by" in out["reason"]


def test_an_old_caption_split_is_still_unverifiable_and_says_which_key(csv):
    """Backward compatibility: a persisted block naming no column must not
    start failing loudly, and must not render."""
    bars = [_bar("A", "under 12 months", 15.0), _bar("B", "under 12 months", 10.0)]
    for b in bars:
        b.pop("series_by")
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is None, out["reason"]
    assert "under 12 months" in out["reason"]
    assert "series_by" in out["reason"]


# ===========================================================================
# THE NEW DEGENERATE CASES — a second key that is not a second grouping
# ===========================================================================
def test_a_split_column_constant_in_the_file_selected_nothing(csv):
    """`flat` is 7 everywhere: every series covers every row, so the bars are
    the ungrouped bars wearing a series label."""
    bars = [_bar("A", "7", 27.5, series_by="flat"),
            _bar("B", "7", 80.0, series_by="flat")]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "single value in the whole file" in out["reason"], out["reason"]


def test_a_split_that_is_a_function_of_the_x_axis_compared_nothing(csv):
    """`country` is determined by `region`: every group holds one series, so no
    series ever stands beside another. The numbers are real and the SPLIT is
    not one."""
    bars = [_bar("A", "X", 27.5, series_by="country"),
            _bar("B", "Y", 80.0, series_by="country")]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "determined by" in out["reason"], out["reason"]


def test_a_group_series_pair_unique_per_row_is_the_identity(csv):
    """`region` repeats and `serial` repeats within it, but the PAIR is one
    row -- the single-key guard would have let this through."""
    bars = [_bar("A" if i <= 4 else "B", str(i), float(v), series_by="serial")
            for i, v in zip(range(1, 9), [10, 20, 30, 50, 5, 15, 100, 200])]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "identity" in out["reason"], out["reason"]


def test_taking_the_mean_of_the_column_the_chart_split_on(csv):
    """The `feature == target` of this channel, on the SECOND key: the mean of
    `year` within levels of (region, year) is the year, by construction."""
    bars = [_bar("A", "2024", 2024.0, of="year"), _bar("A", "2025", 2025.0, of="year"),
            _bar("B", "2024", 2024.0, of="year"), _bar("B", "2025", 2025.0, of="year")]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "by construction" in out["reason"], out["reason"]


def test_splitting_on_the_x_axis_itself_is_decoration(csv):
    bars = [_bar("A", "A", 27.5, series_by="region"), _bar("B", "B", 80.0, series_by="region")]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "same column as the x axis" in out["reason"], out["reason"]


def test_a_bar_with_no_series_in_a_split_chart_names_no_subset(csv):
    bars = [dict(NAMED[0]), dict(NAMED[1]), dict(NAMED[2], series="")]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is None
    assert "some do not" in out["reason"], out["reason"]


# ===========================================================================
# `within` — one filter for the whole figure, named the same way
# ===========================================================================
def test_a_within_filter_that_names_its_column_re_derives(csv):
    bars = [{"measure": "mean", "of": "revenue", "by": "region",
             "within_by": "year", "within": "2024", "group": g, "value": v, "n": 2}
            for g, v in (("A", 15.0), ("B", 10.0))]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is True, out["reason"]
    assert out["n_used"] == 4, "only the filtered rows were aggregated"
    assert "n" in bars[0][VERIFIED_KEYS_FIELD]


def test_a_within_filter_is_actually_applied(csv):
    """The unfiltered means are 27.5 and 80. A filter the channel ignored would
    certify those instead."""
    bars = [{"measure": "mean", "of": "revenue", "by": "region",
             "within_by": "year", "within": "2024", "group": g, "value": v}
            for g, v in (("A", 27.5), ("B", 80.0))]
    assert cross_check_grouped_aggregate(bars, csv)["agrees"] is False


def test_a_within_column_is_inferred_too(csv):
    bars = [{"measure": "mean", "of": "revenue", "by": "region",
             "within": "2024", "group": g, "value": v}
            for g, v in (("A", 15.0), ("B", 10.0))]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is True, out["reason"]
    assert out["inferred_within_by"] == "year"


def test_bars_sitting_in_different_within_values_are_not_one_figure(csv):
    """The renderer puts `within` in the TITLE, so certifying this would put a
    chart on screen with half its bars drawn over the other half."""
    bars = [{"measure": "mean", "of": "revenue", "by": "region",
             "within_by": "year", "within": w, "group": g, "value": v}
            for g, w, v in (("A", "2024", 15.0), ("A", "2025", 40.0),
                            ("B", "2024", 10.0), ("B", "2025", 150.0))]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is None
    assert "more than one `within`" in out["reason"], out["reason"]
    assert "series_by" in out["reason"]


# ===========================================================================
# THE WIRING — the shape the model is told to print now renders
# ===========================================================================
def test_a_named_split_chart_earns_provenance_and_renders(csv):
    loop = AgentLoop("proj-split", dataset_path=csv)
    kind, note = loop._ground_sandbox_result(_observation(NAMED), 0)
    assert kind == "result_block", note

    step = {"id": "s1", "tool": "run_python", "type": "EXECUTION",
            "stdout": _observation(NAMED), "groundingKind": kind}
    assert store.is_admissible_step(step) is True
    artefacts = [a for a in from_steps([step]) if a["kind"] == "chart"]
    assert len(artefacts) == 1, artefacts
    chart = artefacts[0]
    assert [s["label"] for s in chart["series"]] == ["2024", "2025"]
    assert [g["label"] for g in chart["groups"]] == ["A", "B"]
    assert [g["values"] for g in chart["groups"]] == [[15.0, 40.0], [10.0, 150.0]]


def test_a_caption_split_earns_nothing_and_renders_nothing(csv):
    bars = [_bar("A", "under 12 months", 15.0), _bar("B", "under 12 months", 10.0)]
    for b in bars:
        b.pop("series_by")
    loop = AgentLoop("proj-split", dataset_path=csv)
    kind, note = loop._ground_sandbox_result(_observation(bars), 0)
    assert kind is None
    assert "REFUSED" in note and "series_by" in note, note
    assert loop.ledger.numbers() == []

    step = {"id": "s1", "tool": "run_python", "type": "EXECUTION",
            "stdout": _observation(bars), "groundingKind": kind}
    assert from_steps([step]) == []


def test_a_fabricated_series_earns_nothing_through_the_live_path(csv):
    bars = [dict(b) for b in NAMED]
    bars[3]["value"] = 999.0
    loop = AgentLoop("proj-split", dataset_path=csv)
    kind, note = loop._ground_sandbox_result(_observation(bars), 0)
    assert kind is None
    assert "B / 2025" in note, note
    step = {"id": "s1", "tool": "run_python", "type": "EXECUTION",
            "stdout": _observation(bars), "groundingKind": kind}
    assert from_steps([step]) == []
