"""Ranking groups by a total, when the groups are different sizes.

MEASURED, DABstep dev task 49 — "What is the top country (ip_country) for
fraud? A. NL, B. BE, C. ES, D. FR". The run computed both halves of the answer:

    NL  2,955 fraud / 29,760 transactions =  9.93%
    BE  2,493 fraud / 22,976 transactions = 10.85%

and answered NL, because NL has the most fraud. The expected answer is BE,
which has the most fraud PER TRANSACTION. Three re-runs gave NL every time, so
this is what the harness reliably did — it had the numerator and the
denominator for every group and threw the ratio away.

WHAT IS AND IS NOT BEING FIXED. The harness does not decide that the rate was
wanted: "which region has the most fraud" is a real question with a count
answer, and silently switching to rates would be wrong exactly as often. It
refuses to let the choice be made SILENTLY.

The trigger is the disagreement itself, so there is no threshold to tune.
Equal-sized groups rank identically by total and by rate, which is why the
second half of this file — the cases where it must stay quiet — is as long as
the first.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.data_engine import rate_disagreements, transform_dataset


def _agg(path, column="value", how="sum", by="group"):
    return transform_dataset(
        str(path),
        [{"op": "aggregate", "by": [by], "agg": [{"column": column, "value": how}]}],
        output_path="agg.csv",
    )["operations"][0]["detail"]


@pytest.fixture
def task49(tmp_path):
    """The exact shape of DABstep task 49."""
    rows = []
    for country, txns, fraud in [("NL", 29760, 2955), ("BE", 22976, 2493),
                                 ("FR", 14209, 843), ("ES", 7107, 407)]:
        rows += [{"group": country, "value": i < fraud} for i in range(txns)]
    p = tmp_path / "payments.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    return p


# ----------------------------------------------------------------------
# THE MEASURED CASE
# ----------------------------------------------------------------------
def test_the_task_49_disagreement_is_reported(task49):
    found = _agg(task49).get("rate_disagreements", [])
    assert len(found) == 1, found
    clash = found[0]
    assert clash["topByTotal"] == "NL"
    assert clash["topByRate"] == "BE"


def test_the_note_names_both_answers_and_both_denominators(task49):
    """A warning that does not carry the numbers is one the reader has to go
    and re-derive, which is how it gets skipped."""
    note = _agg(task49)["rate_disagreements"][0]["note"]
    assert "'NL'" in note and "'BE'" in note
    assert "29760" in note and "22976" in note
    assert "Say which one you are reporting" in note


def test_it_does_not_decide_which_is_wanted(task49):
    """NON-VACUITY on the design: the aggregate's OUTPUT is untouched. Silently
    reordering to rates would be wrong as often as ranking by total."""
    out = pd.read_csv(
        transform_dataset(
            str(task49),
            [{"op": "aggregate", "by": ["group"],
              "agg": [{"column": "value", "value": "sum"}]}],
            output_path="agg.csv")["outputPath"])
    assert out.loc[out["value"].idxmax(), "group"] == "NL"


# ----------------------------------------------------------------------
# WHEN IT MUST STAY QUIET. Half the file, on purpose: a guard that fires on
# every aggregation is one nobody reads.
# ----------------------------------------------------------------------
def test_equal_sized_groups_are_silent(tmp_path):
    """A denominator that is the same everywhere cannot reorder anything. This
    is why there is no threshold to tune — it self-silences."""
    rows = [{"group": g, "value": v}
            for g, v in [("a", 1)] * 50 + [("b", 9)] * 50]
    p = tmp_path / "equal.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    assert "rate_disagreements" not in _agg(p)


def test_agreeing_rankings_are_silent(tmp_path):
    """Different sizes, but the same group wins either way — nothing to say."""
    rows = ([{"group": "big", "value": 1}] * 100 +
            [{"group": "small", "value": 0}] * 10)
    p = tmp_path / "agree.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    assert "rate_disagreements" not in _agg(p)


def test_a_mean_is_already_a_rate(task49):
    """`mean` has a denominator built in. Dividing it by the group size again
    would be arithmetic on a quantity nobody asked about."""
    assert "rate_disagreements" not in _agg(task49, how="mean")


def test_a_max_is_not_a_quantity_a_group_size_divides(task49):
    assert "rate_disagreements" not in _agg(task49, how="max")


def test_a_single_group_is_silent(tmp_path):
    p = tmp_path / "one.csv"
    pd.DataFrame({"group": ["a"] * 20, "value": range(20)}).to_csv(p, index=False)
    assert "rate_disagreements" not in _agg(p)


# ----------------------------------------------------------------------
# NOTHING IN IT KNOWS WHAT THE DATA IS ABOUT
# ----------------------------------------------------------------------
@pytest.mark.parametrize("group_col,value_col", [
    ("warehouse", "defects"), ("cohort", "conversions"), ("k", "v"),
])
def test_it_is_decided_by_shape_not_by_column_names(tmp_path, group_col, value_col):
    """The same arithmetic on any columns. A rule keyed to words like
    'fraud' or 'country' would work on one benchmark and nothing else."""
    rows = ([{group_col: "big", value_col: 1}] * 30 + [{group_col: "big", value_col: 0}] * 70 +
            [{group_col: "small", value_col: 1}] * 8 + [{group_col: "small", value_col: 0}] * 2)
    p = tmp_path / "generic.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    found = _agg(p, column=value_col, by=group_col).get("rate_disagreements", [])
    assert len(found) == 1
    assert found[0]["topByTotal"] == "big"      # 30 vs 8
    assert found[0]["topByRate"] == "small"     # 80% vs 30%


def test_each_totalled_column_is_judged_on_its_own(tmp_path):
    """Two totals over the same groups, one of which disagrees and one of which
    does not. Reporting both, or neither, would make the flag uninformative."""
    rows = ([{"g": "big", "agrees": 1, "disagrees": 1}] * 20 +
            [{"g": "big", "agrees": 0, "disagrees": 0}] * 80 +
            [{"g": "small", "agrees": 0, "disagrees": 1}] * 8 +
            [{"g": "small", "agrees": 0, "disagrees": 0}] * 2)
    p = tmp_path / "two.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    detail = transform_dataset(
        str(p),
        [{"op": "aggregate", "by": ["g"],
          "agg": [{"column": "agrees", "value": "sum"},
                  {"column": "disagrees", "value": "sum"}]}],
        output_path="agg.csv")["operations"][0]["detail"]
    found = detail.get("rate_disagreements", [])
    # `agrees`:    big 20/100 = 20%, small 0/10 = 0%   -> big wins both ways
    # `disagrees`: big 20/100 = 20%, small 8/10 = 80%  -> big by total, small by rate
    assert [c["column"] for c in found] == ["disagrees"], found
    assert found[0]["topByTotal"] == "big" and found[0]["topByRate"] == "small"


def test_it_never_raises_on_an_awkward_frame(tmp_path):
    """A guard that can end a transformation is worse than the thing it guards
    against."""
    p = tmp_path / "odd.csv"
    pd.DataFrame({"group": ["a", "b"], "value": [np.nan, np.nan]}).to_csv(p, index=False)
    detail = _agg(p)
    assert isinstance(detail, dict)


def test_a_column_that_is_the_row_count_is_not_compared_to_itself(tmp_path):
    """MEASURED on the task-49 run: the check fired on a column whose per-group
    total IS the group's row count, so every rate was 1.0 and the ranking came
    out of floating-point noise. Reporting that beside a real disagreement
    teaches a reader to skip both.

    Detected by the VALUES — a column that happens to equal the row count —
    never by its name.
    """
    rows = ([{"group": "big", "value": 1, "one": 1}] * 100 +
            [{"group": "big", "value": 0, "one": 1}] * 0 +
            [{"group": "small", "value": 1, "one": 1}] * 8 +
            [{"group": "small", "value": 0, "one": 1}] * 2)
    p = tmp_path / "rowcount.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    detail = transform_dataset(
        str(p),
        [{"op": "aggregate", "by": ["group"],
          "agg": [{"column": "one", "value": "sum"}, {"column": "value", "value": "sum"}]}],
        output_path="agg.csv")["operations"][0]["detail"]
    reported = [c["column"] for c in detail.get("rate_disagreements", [])]
    # `one` sums to exactly the group size -> rate is 1.0 everywhere -> silent.
    assert "one" not in reported, reported
    # `value`: big 100/100 = 100%, small 8/10 = 80% -> big wins both ways.
    assert reported == [], reported
