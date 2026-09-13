"""A single computed number, grounded — the route that did not exist.

MEASURED, DABstep dev split. `inspect_rows` in a run's tool list predicted a real
answer six times out of six, and its absence predicted silence four times out of
four. Under that split is a class boundary: every LIST answer grounded
naturally, and every COMPUTED SCALAR failed (1273, 1871, 2697) except 1305 —
which succeeded only by a trick.

1305's own trace holds the refusal that forced the trick:

    InvalidArguments: 'aggregate' requires 'by' (grouping column(s))

and its next step reads "Derive a constant grouping column and aggregate
`fee_10eur` using transform_data so the result is grounded". It invented a fake
group so that a whole-frame mean would look like a group-by.

A harness whose only aggregation is grouped cannot answer "what is the average",
which is most of what anyone asks of data. So the workaround became the
behaviour.
"""
import pandas as pd
import pytest

from app.engines.data_engine import (
    DataTransformer, OP_SIGNATURES, _WHOLE_FRAME_KEY,
)


@pytest.fixture
def frame():
    return pd.DataFrame({
        "fee": [10.0, 20.0, 30.0, 40.0],
        "region": list("aabb"),
        "weight": [1, 1, 2, 2],
    })


# ----------------------------------------------------------------------
# THE FIGURE ITSELF
# ----------------------------------------------------------------------
def test_a_whole_frame_mean_needs_no_grouping_column(frame):
    out, _ = DataTransformer.aggregate(frame, {"op": "aggregate", "agg": {"fee": "mean"}})
    assert len(out) == 1
    assert out.iloc[0]["fee"] == 25.0


def test_grouping_still_works(frame):
    """NON-VACUITY. The grouped path is the common case and must be untouched."""
    out, _ = DataTransformer.aggregate(
        frame, {"op": "aggregate", "by": ["region"], "agg": {"fee": "mean"}})
    assert dict(zip(out["region"], out["fee"])) == {"a": 15.0, "b": 35.0}


def test_an_empty_by_list_means_the_whole_frame_too(frame):
    """`by: []` is what a model emits when it means "no grouping" and the schema
    still shows the key. Refusing it would recreate the original refusal."""
    out, detail = DataTransformer.aggregate(
        frame, {"op": "aggregate", "by": [], "agg": {"fee": "mean"}})
    assert len(out) == 1
    assert detail["scope"] == "whole frame"


def test_the_weighted_mean_survives_the_whole_frame_path(frame):
    """The weighted path carries null-weight handling and Kish's effective_n,
    both subtle and both already right. This reuses it rather than writing a
    second aggregation route, because a parallel implementation is where those
    would drift apart."""
    out, detail = DataTransformer.aggregate(
        frame, {"op": "aggregate", "agg": {"fee": "mean"}, "weights": "weight"})
    # (10*1 + 20*1 + 30*2 + 40*2) / 6 = 28.33...
    assert out.iloc[0]["fee"] == pytest.approx(170 / 6)
    assert out.iloc[0]["effective_n"] == pytest.approx(3.6)
    assert detail["scope"] == "whole frame"


# ----------------------------------------------------------------------
# WHAT THE READER IS TOLD
# ----------------------------------------------------------------------
def test_the_scope_of_the_figure_is_stated(frame):
    """A scalar with no stated scope is the number most easily misread. "Over 4
    rows" is the first question anyone checking one asks."""
    _out, detail = DataTransformer.aggregate(
        frame, {"op": "aggregate", "agg": {"fee": "sum"}})
    assert detail["over_rows"] == 4
    assert detail["by"] == []
    assert "not a per-group result" in detail["note"]


def test_the_internal_column_never_reaches_the_output(frame):
    """It exists only to make "no grouping" a group of one. Leaking it would put
    `__labrynn_all_rows` in front of a user."""
    out, detail = DataTransformer.aggregate(
        frame, {"op": "aggregate", "agg": {"fee": "mean"}})
    assert _WHOLE_FRAME_KEY not in out.columns
    assert _WHOLE_FRAME_KEY not in str(detail)


def test_the_callers_frame_is_not_mutated(frame):
    """Adding the column in place would leave it in whatever the caller does
    next — including the file it writes."""
    before = list(frame.columns)
    DataTransformer.aggregate(frame, {"op": "aggregate", "agg": {"fee": "mean"}})
    assert list(frame.columns) == before


def test_no_rate_disagreement_is_reported_for_one_group(frame):
    """`rate_disagreements` compares rankings between groups. With one group
    there is no ranking, and running it would compare a list against itself."""
    _out, detail = DataTransformer.aggregate(
        frame, {"op": "aggregate", "agg": {"fee": "sum"}})
    assert "rate_disagreements" not in detail


# ----------------------------------------------------------------------
# THE SCHEMA FOLLOWS THE CODE
# ----------------------------------------------------------------------
def test_the_schema_stops_demanding_a_grouping_column():
    """`_op_signatures` reads requiredness off the `_need` calls in the source,
    so the tool schema tracks the implementation without anyone editing a
    schema. If this fails, the model is still being told `by` is mandatory and
    the refusal that started all of this is back."""
    sig = OP_SIGNATURES["aggregate"]
    assert "by" not in sig["required"]
    assert "by" in sig["optional"]
    assert "agg" in sig["required"], "agg is still genuinely required"
