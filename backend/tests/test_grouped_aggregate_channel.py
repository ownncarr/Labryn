"""A chart must earn its provenance the same way a statistic does.

THE GAP THIS CLOSES. `artifacts.from_steps` now renders only from steps
carrying a `groundingKind`, because a REFUSED measurement was reaching the
user's chat reply stamped `"measured": true`. That gate is right and stays. But
`cross_check_measurement` re-derives a statistic over a PAIR of columns and
returns early without `feature` and `target` -- and a chart block carries
`measure`/`by`/`group` and neither of those. So a chart could never be
cross-checked, could never earn a grounding kind, and after the gate closed it
could never be DRAWN, however real its numbers.

The fix is not a looser gate. It is the second derivation channel these blocks
never had: read the source file, perform the same group-by and the same
aggregate, compare bar by bar.

Every test here INVOKES the code. None of them read its source: a test that
greps for a guard passes on a guard that is written and never called.

The dataset below is hand-computable on purpose. Expected values are written
out as literals rather than recomputed with pandas, so a test cannot agree with
the implementation by making the same mistake it does.

    region  revenue  churned  flat  customer_id
    A       10        1        7    1
    A       20        0        7    2
    A       30        0        7    3
    B        5        1        7    4
    B        5        1        7    5
    B       20        0        7    6
    C      100        0        7    7
    C      200        0        7    8
    D      300        0        7    9   <- D holds one row

    mean revenue:  A 20, B 10, C 150, D 300
    churn rate:    A 1/3, B 2/3, C 0, D 0
    rows:          A 3, B 3, C 2, D 1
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
    path = tmp_path / "sales.csv"
    pd.DataFrame({
        "region": ["A", "A", "A", "B", "B", "B", "C", "C", "D"],
        "revenue": [10, 20, 30, 5, 5, 20, 100, 200, 300],
        "churned": [1, 0, 0, 1, 1, 0, 0, 0, 0],
        "flat": [7] * 9,
        "customer_id": [1, 2, 3, 4, 5, 6, 7, 8, 9],
    }).to_csv(path, index=False)
    return str(path)


def _bar(group, value, **over):
    bar = {"measure": "mean", "of": "revenue", "by": "region",
           "group": group, "value": value}
    bar.update(over)
    return bar


#: The chart as the file actually supports it.
HONEST = [_bar("A", 20.0), _bar("B", 10.0), _bar("C", 150.0), _bar("D", 300.0)]


def _observation(bars):
    return "\n".join(
        "<<<LABRYNN_RESULT>>>" + json.dumps(b) + "<<<END>>>" for b in bars
    )


# ===========================================================================
# It re-derives, and it re-derives from the FILE
# ===========================================================================
def test_an_honest_chart_is_re_derived_and_agrees(csv):
    out = cross_check_grouped_aggregate(HONEST, csv)
    assert out["available"] is True
    assert out["agrees"] is True, out["reason"]
    assert out["channel"] == "independent_regroup"
    assert out["groups_checked"] == 4
    assert out["rows_read"] == 9


def test_it_reads_the_source_file_and_not_the_block(csv, tmp_path):
    """Provenance matching is the failure mode, not the goal.

    Same blocks, a DIFFERENT file: if the channel were checking the block
    against itself it would agree either way.
    """
    other = tmp_path / "other.csv"
    pd.DataFrame({"region": ["A"] * 3 + ["B"] * 3 + ["C"] * 2 + ["D"],
                  "revenue": [1, 1, 1, 2, 2, 2, 3, 3, 4]}).to_csv(other, index=False)
    out = cross_check_grouped_aggregate(HONEST, str(other))
    assert out["agrees"] is False, out["reason"]


def test_a_rate_charted_as_a_percentage_re_derives(csv):
    """`unit: "%"` on a rate of a 0/1 column: 1/3 re-derives as 0.3333."""
    bars = [
        {"measure": "rate", "of": "churned", "by": "region", "unit": "%",
         "group": g, "value": v}
        for g, v in (("A", 33.3), ("B", 66.7), ("C", 0.0), ("D", 0.0))
    ]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is True, out["reason"]
    assert out["scale"] == 100.0


def test_a_count_chart_re_derives(csv):
    bars = [{"measure": "count", "by": "region", "group": g, "value": v}
            for g, v in (("A", 3), ("B", 3), ("C", 2), ("D", 1))]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is True, out["reason"]


def test_display_rounding_is_not_a_disagreement(csv):
    """17.2 for a re-derived 17.23891 is one number written shorter."""
    bars = [{"measure": "rate", "of": "churned", "by": "region", "unit": "%",
             "group": g, "value": v}
            for g, v in (("A", 33.3), ("B", 66.7), ("C", 0.0), ("D", 0.0))]
    assert cross_check_grouped_aggregate(bars, csv)["agrees"] is True
    # ...but the slack is half a unit in the last place PRINTED, not a licence.
    bars[0]["value"] = 45.0
    assert cross_check_grouped_aggregate(bars, csv)["agrees"] is False


# ===========================================================================
# NEGATIVE — a bar the file does not produce is blocking
# ===========================================================================
def test_a_fabricated_bar_disagrees_and_is_named(csv):
    bars = [_bar("A", 20.0), _bar("B", 10.0), _bar("C", 999.0), _bar("D", 300.0)]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is False
    assert "'C'" in out["reason"], out["reason"]
    assert "999" in out["reason"] and "150" in out["reason"], out["reason"]
    assert [m["group"] for m in out["misses"]] == ["C"]
    assert out["misses"][0]["gap"] == pytest.approx(849.0)


def test_every_wrong_bar_is_counted_not_just_the_first(csv):
    bars = [_bar("A", 20.0), _bar("B", 11.0), _bar("C", 999.0), _bar("D", 300.0)]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is False
    assert {m["group"] for m in out["misses"]} == {"B", "C"}
    assert "2 of 4 bars" in out["reason"], out["reason"]


def test_a_group_the_column_does_not_hold_is_not_called_a_lie(csv):
    """Buckets and filtered subsets are honest; this channel just cannot rebuild
    them. `agrees=False` is BLOCKING, so it must not be spent on them."""
    bars = [_bar("A", 20.0), _bar("4 or more", 12.0)]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is None
    assert "4 or more" in out["reason"]


# ===========================================================================
# THE DEGENERATE CASES — agreement by construction is worse than no check
# ===========================================================================
def test_a_column_grouped_by_itself_grounds_nothing(csv):
    """The `feature == target` of this channel. Within one level of a column
    every row holds that level, so each bar IS its own group key."""
    bars = [{"measure": "mean", "of": "revenue", "by": "revenue",
             "group": str(v), "value": float(v)}
            for v in (10, 20, 30, 5, 100, 200, 300)]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "by construction" in out["reason"], out["reason"]


def test_counting_rows_per_level_of_a_column_is_still_a_real_reading(csv):
    """Do not over-refuse: a histogram groups a column by itself and is a fact
    about the file, because the COUNT is not the group key."""
    bars = [{"measure": "count", "of": "region", "by": "region",
             "group": g, "value": v}
            for g, v in (("A", 3), ("B", 3), ("C", 2), ("D", 1))]
    assert cross_check_grouped_aggregate(bars, csv)["agrees"] is True


def test_a_single_group_is_the_whole_dataset_under_another_name(csv):
    out = cross_check_grouped_aggregate([_bar("A", 20.0)], csv)
    assert out["agrees"] is not True
    assert "single group" in out["reason"], out["reason"]


def test_a_key_unique_per_row_makes_every_aggregate_the_identity(csv):
    """Nine groups of one row: the "mean" of each is that row's own value, so
    the re-derivation agrees whatever the data says."""
    bars = [{"measure": "mean", "of": "revenue", "by": "customer_id",
             "group": str(i), "value": float(v)}
            for i, v in zip(range(1, 10), [10, 20, 30, 5, 5, 20, 100, 200, 300])]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "identity" in out["reason"], out["reason"]


def test_a_constant_column_reproduces_under_any_grouping(csv):
    """Every group's mean of `flat` is 7 whatever it was grouped by, so
    agreement says nothing about the grouping that was claimed."""
    bars = [{"measure": "mean", "of": "flat", "by": "region",
             "group": g, "value": 7.0} for g in "ABCD"]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "single value" in out["reason"], out["reason"]


def test_a_series_label_cannot_be_reproduced_so_it_is_not_certified(csv):
    """`series` names a subset, not a column. Nothing says which rows it held."""
    bars = [_bar(g, v, series="under 12 months") for g, v in (("A", 20.0), ("B", 10.0))]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "under 12 months" in out["reason"]


def test_a_projected_bar_is_not_a_reading_of_the_file(csv):
    bars = [_bar("A", 20.0), _bar("B", 10.0, projected=True)]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "projected" in out["reason"]


def test_two_x_axes_in_one_step_are_not_one_chart(csv):
    bars = [_bar("A", 20.0), _bar("B", 10.0),
            {"measure": "mean", "of": "revenue", "by": "churned",
             "group": "0", "value": 111.66666666666667}]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "more than one x axis" in out["reason"]


def test_a_measure_this_channel_cannot_recompute_says_so(csv):
    bars = [_bar("A", 20.0, measure="p95"), _bar("B", 10.0, measure="p95")]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is None
    assert "p95" in out["reason"]
    assert "IF YOU COMPUTED IT" in out["reason"], "the route out must be named"


def test_a_missing_column_names_the_derived_route(csv):
    bars = [_bar("A", 20.0, by="segment"), _bar("B", 10.0, by="segment")]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is not True
    assert "'segment'" in out["reason"]
    assert "IF YOU COMPUTED IT" in out["reason"]


def test_an_unreadable_file_is_unavailable_not_disagreement(csv):
    out = cross_check_grouped_aggregate(HONEST, "data/relative.csv")
    assert out["available"] is False
    assert out["agrees"] is None
    assert "relative" in out["reason"]


# ===========================================================================
# THE WIRING — a grounded chart renders again, a refused one still does not
# ===========================================================================
def test_an_honest_chart_now_earns_provenance_and_renders(csv):
    loop = AgentLoop("proj-chart", dataset_path=csv)
    kind, note = loop._ground_sandbox_result(_observation(HONEST), 0)
    assert kind == "result_block", note
    assert "admitted" in note

    step = {"id": "s1", "tool": "run_python", "type": "EXECUTION",
            "stdout": _observation(HONEST), "groundingKind": kind}
    assert store.is_admissible_step(step) is True
    artefacts = from_steps([step])
    assert len(artefacts) == 1, artefacts
    chart = artefacts[0]
    assert chart["kind"] == "chart"
    assert [g["label"] for g in chart["groups"]] == ["A", "B", "C", "D"]
    assert [g["values"][0] for g in chart["groups"]] == [20.0, 10.0, 150.0, 300.0]


def test_a_fabricated_chart_earns_nothing_and_renders_nothing(csv):
    bars = [_bar("A", 20.0), _bar("B", 10.0), _bar("C", 999.0), _bar("D", 300.0)]
    loop = AgentLoop("proj-chart", dataset_path=csv)
    kind, note = loop._ground_sandbox_result(_observation(bars), 0)
    assert kind is None
    assert "REFUSED" in note and "'C'" in note, note
    assert loop.ledger.numbers() == [], "nothing from a refused step may be cited"

    step = {"id": "s1", "tool": "run_python", "type": "EXECUTION",
            "stdout": _observation(bars), "groundingKind": kind}
    assert from_steps([step]) == []


def test_a_degenerate_chart_earns_nothing_through_the_live_path(csv):
    """The whole point of the guards: the cheapest chart to fabricate must not
    be the one that grounds."""
    bars = [{"measure": "mean", "of": "revenue", "by": "customer_id",
             "group": str(i), "value": float(v)}
            for i, v in zip(range(1, 10), [10, 20, 30, 5, 5, 20, 100, 200, 300])]
    loop = AgentLoop("proj-chart", dataset_path=csv)
    kind, note = loop._ground_sandbox_result(_observation(bars), 0)
    assert kind is None
    assert "identity" in note, note


def test_the_refusal_a_chart_gets_is_about_the_chart(csv):
    """Not "the block does not name the feature and target it measured" -- that
    would send the model to fix a block it never wrote."""
    bars = [_bar("A", 20.0), _bar("B", 999.0)]
    loop = AgentLoop("proj-chart", dataset_path=csv)
    _, note = loop._ground_sandbox_result(_observation(bars), 0)
    assert "feature and target" not in note, note


def test_only_the_bars_are_admitted_not_whatever_was_printed_beside_them(csv):
    """The passenger-key control, on this channel too."""
    bars = [dict(b, revenue_at_risk=4_100_000) for b in HONEST]
    out = cross_check_grouped_aggregate(bars, csv)
    assert out["agrees"] is True
    assert "revenue_at_risk" not in bars[0][VERIFIED_KEYS_FIELD]
    assert "value" in bars[0][VERIFIED_KEYS_FIELD]


def test_a_row_count_beside_an_honest_bar_is_checked_on_its_own(csv):
    """`n = 99999` beside a real bar used to ride in on it in the other channel."""
    honest = [dict(b, n=n) for b, n in zip(HONEST, (3, 3, 2, 1))]
    assert cross_check_grouped_aggregate(honest, csv)["agrees"] is True
    assert "n" in honest[0][VERIFIED_KEYS_FIELD]

    forged = [dict(b, n=99999) for b in HONEST]
    assert cross_check_grouped_aggregate(forged, csv)["agrees"] is True
    assert "n" not in forged[0][VERIFIED_KEYS_FIELD], "an unchecked count was admitted"
