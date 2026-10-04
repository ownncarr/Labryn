"""A built dataset never silently multiplies its own rows.

MEASURED on the builder as it stood. Two files sharing a `region` column that
is not unique on the right:

    input  revenue total 300.0   (2 rows)
    output revenue total 700.0   (5 rows)

The lineage said "2 -> 5 rows" as though that were a fact about the data. Every
statistic computed on that dataset was wrong and nothing said so.

`data_engine.join` has refused exactly this since it was written — "a bigger,
wrong frame that every downstream statistic is computed over" — and the
dataset builder had its own merge that joined on `shared[0]`, whichever column
name the two files happened to have in common, checking nothing.

The refusals are the point of this file, and the non-vacuity half matters as
much: a builder that refused everything would pass the first three tests and be
useless.
"""
import pathlib

import pandas as pd
import pytest

from app.engines.dataset_combine import (
    MIN_KEY_OVERLAP,
    STACK_SCHEMA_OVERLAP,
    choose_key,
    combine,
)


def _f(name, df):
    return (pathlib.Path(name), df)


REVENUE = pd.DataFrame({"region": ["N", "S"], "revenue": [100.0, 200.0]})
REPS = pd.DataFrame({"region": ["N", "N", "N", "S", "S"],
                     "rep": list("vwxyz"), "quota": [1, 2, 3, 4, 5]})


# ----------------------------------------------------------------------
# THE MEASURED CASE
# ----------------------------------------------------------------------
def test_a_source_that_would_multiply_rows_is_rolled_up_and_used():
    """The totals stay intact AND the source is kept.

    Refusing protected the 300.0 and threw the reps file away. It really does
    say something about each region, and `data_engine.join`'s own remedy for a
    non-unique key is to aggregate the right side first — so that is what
    happens, rather than a dead end.
    """
    out = combine([_f("a_revenue.csv", REVENUE), _f("b_reps.csv", REPS)])
    assert len(out.frame) == 2, "the fan-out happened again"
    assert out.frame["revenue"].sum() == 300.0, "the totals were corrupted"
    assert out.refused == [], "a usable source was discarded"
    assert [d.action for d in out.decisions] == ["base", "aggregated"]


def test_the_rollup_carries_real_per_key_facts():
    out = combine([_f("a_revenue.csv", REVENUE), _f("b_reps.csv", REPS)])
    row = out.frame.set_index("region").loc["N"]
    assert row["b_reps_row_count"] == 3     # three reps in N
    assert row["quota_sum"] == 6            # 1 + 2 + 3
    assert row["quota_mean"] == 2.0
    assert row["rep_distinct"] == 3


def test_every_aggregate_is_named_for_what_made_it():
    """Nothing may be mistaken for a raw value. `quota_sum` is not `quota`."""
    out = combine([_f("a.csv", REVENUE), _f("b_reps.csv", REPS)])
    derived = [c for c in out.frame.columns if c not in REVENUE.columns]
    assert derived, "nothing was added"
    assert all(
        c.endswith(("_sum", "_mean", "_distinct", "_row_count")) for c in derived
    ), derived


def test_the_rollup_is_decided_from_dtypes_not_column_names():
    """Nothing here is specific to a domain: the same code has to work on
    whatever columns a user brings."""
    base = pd.DataFrame({"k": ["a", "b"], "v": [1, 2]})
    right = pd.DataFrame({"k": ["a", "a", "b"],
                          "some_number": [1.5, 2.5, 3.0],
                          "some_label": ["x", "y", "z"]})
    out = combine([_f("base.csv", base), _f("right.csv", right)])
    assert "some_number_sum" in out.frame.columns
    assert "some_number_mean" in out.frame.columns
    assert "some_label_distinct" in out.frame.columns


def test_unrelated_tables_are_not_stacked_into_a_half_null_frame():
    """MEASURED: the old code concatenated these into a union of columns that
    was 50% null — two unrelated tables in one frame, every row half missing."""
    out = combine([
        _f("a_p.csv", pd.DataFrame({"sku": ["a", "b"], "price": [1.0, 2.0]})),
        _f("b_e.csv", pd.DataFrame({"employee": ["x", "y"], "salary": [10, 20]})),
    ])
    assert list(out.frame.columns) == ["sku", "price"]
    assert out.frame.isna().sum().sum() == 0
    assert "share no column" in out.refused[0].reason


# ----------------------------------------------------------------------
# NON-VACUITY: it must still build things
# ----------------------------------------------------------------------
def test_a_key_that_identifies_rows_is_joined():
    out = combine([
        _f("a_rev.csv", REVENUE),
        _f("b_staff.csv", pd.DataFrame({"region": ["N", "S"], "headcount": [10, 12]})),
    ])
    assert out.refused == []
    assert len(out.frame) == 2
    assert "headcount" in out.frame.columns
    assert out.frame["revenue"].sum() == 300.0


def test_files_of_the_same_shape_are_periods_of_one_table():
    """jan.csv and feb.csv are more ROWS, not more columns — and joining them
    on a shared column would be nonsense even though one exists."""
    out = combine([
        _f("jan.csv", pd.DataFrame({"region": ["N", "S"], "revenue": [1.0, 2.0]})),
        _f("feb.csv", pd.DataFrame({"region": ["N", "S"], "revenue": [3.0, 4.0]})),
    ])
    assert len(out.frame) == 4
    assert out.frame["revenue"].sum() == 10.0
    assert [d.action for d in out.decisions] == ["base", "stack"]


def test_a_single_source_is_just_itself():
    out = combine([_f("only.csv", REVENUE)])
    assert out.frame.equals(REVENUE)
    assert out.refused == []


def test_no_sources_is_an_empty_frame_not_an_error():
    assert combine([]).frame.empty


# ----------------------------------------------------------------------
# KEY CHOICE IS BY EVIDENCE, NOT BY POSITION
# ----------------------------------------------------------------------
def test_the_key_is_chosen_for_identifying_rows_not_for_being_first():
    """`shared[0]` is whichever name the two files happened to share first. Here
    the first shared column is the WRONG one and the second is the key."""
    base = pd.DataFrame({"month": ["jan", "jan"], "sku": ["a", "b"], "units": [1, 2]})
    right = pd.DataFrame({"month": ["jan", "feb"], "sku": ["a", "b"], "price": [9.0, 8.0]})
    key, why = choose_key(base, right)
    assert key == ["sku"], f"chose {key!r} ({why})"


def test_a_key_that_matches_almost_nothing_is_refused():
    """A join matching 2% of rows adds a column that is 98% null and reads, to
    every downstream profile, as a column with almost no data."""
    base = pd.DataFrame({"id": list(range(100)), "v": range(100)})
    right = pd.DataFrame({"id": [1000, 1001], "extra": ["x", "y"]})
    key, why = choose_key(base, right)
    assert key is None
    assert "below the" in why and "almost entirely empty" in why


def test_a_shared_key_with_full_overlap_is_taken():
    base = pd.DataFrame({"id": [1, 2], "v": [1, 2]})
    right = pd.DataFrame({"id": [1, 2], "w": [3, 4]})
    assert choose_key(base, right)[0] == ["id"]


@pytest.mark.parametrize("overlap", [0.0, MIN_KEY_OVERLAP / 2])
def test_overlap_below_the_floor_never_joins(overlap):
    n = 100
    matched = int(n * overlap)
    base = pd.DataFrame({"id": list(range(n)), "v": range(n)})
    right = pd.DataFrame({"id": list(range(matched)) + [9000 + i for i in range(5)],
                          "w": range(matched + 5)})
    assert choose_key(base, right)[0] is None


# ----------------------------------------------------------------------
# THE RECORD
# ----------------------------------------------------------------------
def test_every_source_is_accounted_for():
    """A source silently dropped is worse than one refused: the lineage would
    show a dataset built from files that contributed nothing."""
    out = combine([_f("a.csv", REVENUE), _f("b.csv", REPS),
                   _f("c.csv", pd.DataFrame({"region": ["N", "S"], "cost": [1.0, 2.0]}))])
    assert {d.source for d in out.decisions} == {"a.csv", "b.csv", "c.csv"}
    assert [d.action for d in out.decisions] == ["base", "aggregated", "join"]


def test_a_decision_renders_as_a_readable_line():
    out = combine([_f("a_p.csv", pd.DataFrame({"sku": ["a"], "price": [1.0]})),
                   _f("b_e.csv", pd.DataFrame({"employee": ["x"], "salary": [1]}))])
    line = str(out.refused[0])
    assert line.startswith("REFUSED b_e.csv")
    assert "share no column" in line


def test_the_stack_threshold_is_not_reached_by_a_partial_match():
    """Two files sharing three of ten columns are related, not interchangeable.
    Stacking them is how the half-null frame gets built."""
    base = pd.DataFrame({f"c{i}": [1, 2] for i in range(10)})
    right = pd.DataFrame({f"c{i}": [1, 2] for i in range(3)})
    out = combine([_f("a.csv", base), _f("b.csv", right)])
    assert [d.action for d in out.decisions][1] != "stack"
    assert STACK_SCHEMA_OVERLAP > 0.5
