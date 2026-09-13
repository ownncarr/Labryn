"""An aggregate's output answers to both names pandas would give it.

MEASURED, alpha 08B. The agent grouped expedite spend by supplier and then
sorted by `expedite_cost_usd_sum` in the same op list:

    InvalidArguments: column(s) ['expedite_cost_usd_sum'] are not in the frame;
    have ['supplier', 'expedite_cost_usd', 'lines_ordered']

Both spellings are pandas: `.agg({"amount": "sum"})` keeps the source name,
`.agg(amount_sum=("amount", "sum"))` suffixes it. Nothing in the schema says
which one `transform_data` uses, so the model guessed, and the whole op list
was rejected on the first bad op. 08B lost its grounded path for the rest of
the run — it recomputed the totals in `run_python`, whose stdout does not
ground, and finished `uncertified` at 14 steps having been `finished` at 9.
"""
import pandas as pd
import pytest

from app.engines.data_engine import TransformError, transform_dataset


@pytest.fixture
def spend(tmp_path):
    p = tmp_path / "spend.csv"
    pd.DataFrame({
        "supplier": ["SUP-007", "SUP-002", "SUP-007", "SUP-002"],
        "expedite_cost_usd": [60000.0, 30000.0, 35605.26, 58067.0],
        "lines_ordered": [10, 20, 30, 40],
    }).to_csv(p, index=False)
    return p


def _out(res) -> pd.DataFrame:
    return pd.read_csv(res["outputPath"])


# ----------------------------------------------------------------------
# THE 08B OP LIST
# ----------------------------------------------------------------------
def test_a_later_op_may_use_the_suffixed_name(spend):
    res = transform_dataset(str(spend), [
        {"op": "aggregate", "by": ["supplier"],
         "agg": [{"column": "expedite_cost_usd", "value": "sum"},
                 {"column": "lines_ordered", "value": "sum"}]},
        {"op": "sort", "by": ["expedite_cost_usd_sum"], "ascending": False},
    ], output_path="by_supplier.csv")

    df = _out(res)
    # The column keeps the name the aggregate actually produced...
    assert list(df.columns) == ["supplier", "expedite_cost_usd", "lines_ordered"]
    # ...and the sort ran on it.
    assert df["supplier"].tolist() == ["SUP-007", "SUP-002"]
    assert df["expedite_cost_usd"].tolist() == [95605.26, 88067.0]


def test_the_bare_name_still_works(spend):
    """NON-VACUITY. The alias must be an addition, not a replacement."""
    res = transform_dataset(str(spend), [
        {"op": "aggregate", "by": ["supplier"],
         "agg": [{"column": "expedite_cost_usd", "value": "sum"}]},
        {"op": "sort", "by": ["expedite_cost_usd"], "ascending": False},
    ], output_path="bare.csv")
    assert _out(res)["supplier"].tolist() == ["SUP-007", "SUP-002"]


@pytest.mark.parametrize("how,expected", [("sum", 95605.26), ("max", 60000.0)])
def test_the_alias_follows_the_aggregation_actually_asked_for(spend, how, expected):
    """`_sum` is not a magic suffix — it names the aggfunc. Asking for `max`
    and referring to `_sum` is a different column, and must not resolve."""
    ops = [{"op": "aggregate", "by": ["supplier"],
            "agg": [{"column": "expedite_cost_usd", "value": how}]},
           {"op": "select", "columns": ["supplier", f"expedite_cost_usd_{how}"]}]
    res = transform_dataset(str(spend), ops, output_path=f"{how}.csv")
    assert _out(res)["expedite_cost_usd"].max() == pytest.approx(expected)

    with pytest.raises(TransformError, match="not in the frame"):
        transform_dataset(str(spend), [
            ops[0],
            {"op": "select", "columns": ["supplier", "expedite_cost_usd_median"]},
        ], output_path="wrong.csv")


# ----------------------------------------------------------------------
# AND IT STILL REFUSES WHAT IT ALWAYS REFUSED
# ----------------------------------------------------------------------
def test_an_invented_column_is_still_rejected(spend):
    """NON-VACUITY. If the resolver swallowed unknown names the tool would
    silently compute over the wrong columns — the bug `_cols` exists to stop."""
    with pytest.raises(TransformError, match=r"\['nonsense'\]"):
        transform_dataset(str(spend), [
            {"op": "aggregate", "by": ["supplier"],
             "agg": [{"column": "expedite_cost_usd", "value": "sum"}]},
            {"op": "sort", "by": ["nonsense"]},
        ], output_path="bad.csv")


def test_a_suffixed_name_with_no_aggregate_behind_it_is_rejected(spend):
    """The alias comes from an aggregate that ran. Guessing the convention
    without one must not conjure a column."""
    with pytest.raises(TransformError, match="not in the frame"):
        transform_dataset(str(spend), [
            {"op": "sort", "by": ["expedite_cost_usd_sum"]},
        ], output_path="noagg.csv")


def test_a_real_column_of_that_name_wins(tmp_path):
    """A frame that genuinely holds `amount_sum` resolves to THAT column, not
    to the aggregate's output. The alias is a fallback, never an override."""
    p = tmp_path / "both.csv"
    pd.DataFrame({"g": ["a", "a", "b"],
                  "amount": [1.0, 2.0, 10.0],
                  "amount_sum": [100.0, 200.0, 300.0]}).to_csv(p, index=False)

    res = transform_dataset(str(p), [
        {"op": "aggregate", "by": ["g"],
         "agg": [{"column": "amount", "value": "sum"},
                 {"column": "amount_sum", "value": "max"}]},
        {"op": "sort", "by": ["amount_sum"], "ascending": False},
    ], output_path="both_out.csv")

    df = _out(res)
    # Sorted by the real `amount_sum` column (max: b=300, a=200), not by
    # `amount`'s total (a=3, b=10), which would have put b first either way —
    # so check the values, not just the order.
    assert df["amount_sum"].tolist() == [300.0, 200.0]
    assert df["g"].tolist() == ["b", "a"]
