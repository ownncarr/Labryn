"""Composable data verbs, and the two profile numbers that were wrong.

There were NO data-manipulation tools: no join, pivot, resample, dedupe, impute,
encode, scale or outlier handling. Everything routed through raw `run_python`,
so every transformation lived in generated source — unreplayable, unauditable,
and impossible to re-point at next month's file.

`profile_file` also reported 3 rows for a 2-row CSV (it counted physical lines,
so a quoted field containing a newline inflated the count) and could not read
`.jsonl` at all, while the sibling loader in the same repo got it right.
"""
import json

import pandas as pd
import pytest

from app.engines.data_engine import (
    DataEngine,
    TransformError,
    sha256_file,
    transform_dataset,
)


@pytest.fixture()
def messy(tmp_path):
    path = tmp_path / "messy.csv"
    pd.DataFrame({
        "id": [1, 2, 3, 4, 4],
        "grp": ["a", "b", "a", "b", "b"],
        "amount": [1.0, 2.0, None, 400.0, 400.0],
        "when": ["2024-01-01", "2024-01-02", "2024-02-01", "2024-02-02", "2024-02-02"],
    }).to_csv(path, index=False)
    return path


@pytest.fixture()
def lookup(tmp_path):
    path = tmp_path / "lookup.csv"
    pd.DataFrame({"id": [1, 2, 3, 4], "name": list("wxyz")}).to_csv(path, index=False)
    return path


# ---------------------------------------------------------------------------
# The record is the point: a transformation that cannot say what it did is a
# script with extra steps.
# ---------------------------------------------------------------------------
def test_every_operation_records_what_it_did(messy):
    out = transform_dataset(str(messy), [
        {"op": "dedupe"},
        {"op": "impute", "columns": ["amount"], "strategy": "median"},
    ], "clean.csv")

    assert out["rowsIn"] == 5 and out["rowsOut"] == 4
    ops = out["operations"]
    assert [o["op"] for o in ops] == ["dedupe", "impute"]
    assert ops[0]["rowsBefore"] == 5 and ops[0]["rowsAfter"] == 4
    # The fitted constant is recorded, not just the fact that something happened.
    assert ops[1]["detail"]["filled"]["amount"]["filled"] == 1
    assert out["outputSha256"]
    assert pd.read_csv(out["outputPath"])["amount"].isna().sum() == 0


def test_a_join_on_a_non_unique_key_is_refused(messy, lookup, tmp_path):
    """A left join on a non-unique key multiplies rows, invisibly."""
    dupes = tmp_path / "dupes.csv"
    pd.DataFrame({"id": [1, 1], "name": ["w", "w2"]}).to_csv(dupes, index=False)

    with pytest.raises(TransformError) as exc:
        transform_dataset(str(messy), [{"op": "join", "right": "dupes.csv", "on": "id"}])
    assert "not unique" in str(exc.value)
    assert "multiplies rows" in str(exc.value)


def test_a_valid_join_keeps_the_row_count(messy, lookup):
    out = transform_dataset(str(messy), [
        {"op": "join", "right": "lookup.csv", "on": ["id"], "how": "left"},
    ], "joined.csv")
    assert out["rowsIn"] == out["rowsOut"] == 5
    assert "name" in out["columns"]


def test_a_join_cannot_reach_outside_the_dataset_directory(messy):
    with pytest.raises(TransformError) as exc:
        transform_dataset(str(messy), [
            {"op": "join", "right": "../../../etc/passwd", "on": "id"},
        ])
    assert "relative" in str(exc.value) or "escapes" in str(exc.value)


def test_a_column_that_is_not_there_fails_loudly(messy):
    """A silently dropped typo is the same bug class as a typo'd target."""
    with pytest.raises(TransformError) as exc:
        transform_dataset(str(messy), [{"op": "select", "columns": ["id", "amont"]}])
    assert "amont" in str(exc.value)


def test_onehot_refuses_to_explode_a_high_cardinality_column(tmp_path):
    path = tmp_path / "wide.csv"
    pd.DataFrame({"k": [f"v{i}" for i in range(200)], "y": range(200)}).to_csv(path, index=False)
    with pytest.raises(TransformError) as exc:
        transform_dataset(str(path), [{"op": "encode", "columns": ["k"], "method": "onehot"}])
    assert "ordinal" in str(exc.value)


def test_scale_records_the_constants_it_fitted(messy):
    out = transform_dataset(str(messy), [
        {"op": "impute", "columns": ["amount"], "strategy": "median"},
        {"op": "scale", "columns": ["amount"], "method": "standard"},
    ], "scaled.csv")
    params = out["operations"][1]["detail"]["params"]["amount"]
    assert {"mean", "sd"} <= set(params), "a scaler with no recorded constants cannot be reapplied"


def test_outliers_can_flag_remove_or_clip(tmp_path):
    path = tmp_path / "spiky.csv"
    pd.DataFrame({"amount": [10, 11, 12, 13, 11, 12, 10, 9, 5000]}).to_csv(path, index=False)

    flagged = transform_dataset(
        str(path), [{"op": "outliers", "columns": ["amount"], "action": "flag"}], "flag.csv")
    assert "is_outlier" in flagged["columns"]
    assert flagged["operations"][0]["detail"]["rows_affected"] == 1

    removed = transform_dataset(
        str(path), [{"op": "outliers", "columns": ["amount"], "action": "remove"}], "rm.csv")
    assert removed["rowsOut"] == 8

    clipped = transform_dataset(
        str(path), [{"op": "outliers", "columns": ["amount"], "action": "clip"}], "cl.csv")
    assert clipped["rowsOut"] == 9
    assert pd.read_csv(clipped["outputPath"])["amount"].max() < 5000


def test_resample_and_pivot_and_aggregate_produce_real_frames(messy):
    resampled = transform_dataset(str(messy), [
        {"op": "astype", "map": {"when": "datetime"}},
        {"op": "resample", "on": "when", "freq": "ME", "agg": "count"},
    ], "rs.csv")
    assert resampled["rowsOut"] == 2  # January and February

    pivoted = transform_dataset(str(messy), [
        {"op": "pivot", "index": ["id"], "columns": "grp", "values": "amount"},
    ], "pv.csv")
    assert set(pivoted["columns"]) == {"id", "amount_a", "amount_b"}

    aggregated = transform_dataset(str(messy), [
        {"op": "aggregate", "by": ["grp"], "agg": {"amount": "sum"}},
    ], "ag.csv")
    assert aggregated["rowsOut"] == 2


def test_astype_says_when_coercion_created_nulls(tmp_path):
    """A column of "1,234" quietly becoming a column of nulls is the risk."""
    path = tmp_path / "mixed.csv"
    pd.DataFrame({"v": ["1", "2", "not a number"]}).to_csv(path, index=False)
    out = transform_dataset(str(path), [{"op": "astype", "map": {"v": "numeric"}}], "t.csv")
    assert "became null" in out["operations"][0]["detail"]


def test_an_operation_that_empties_the_frame_stops_the_chain(messy):
    with pytest.raises(TransformError) as exc:
        transform_dataset(str(messy), [{"op": "filter", "query": "amount > 100000"}])
    assert "zero rows" in str(exc.value)


def test_output_path_cannot_escape_the_dataset_directory(messy):
    with pytest.raises(TransformError):
        transform_dataset(str(messy), [{"op": "dedupe"}], "../escaped.csv")


def test_an_unknown_op_names_the_ones_that_exist(messy):
    with pytest.raises(TransformError) as exc:
        transform_dataset(str(messy), [{"op": "teleport"}])
    assert "join" in str(exc.value) and "resample" in str(exc.value)


def test_the_same_input_gives_the_same_output_hash(messy):
    a = transform_dataset(str(messy), [{"op": "dedupe"}], "a.csv")
    b = transform_dataset(str(messy), [{"op": "dedupe"}], "b.csv")
    assert a["outputSha256"] == b["outputSha256"], "a transformation must repeat"


# ---------------------------------------------------------------------------
# profile_file
# ---------------------------------------------------------------------------
def test_a_quoted_newline_does_not_inflate_the_row_count(tmp_path):
    path = tmp_path / "quoted.csv"
    path.write_text('a,b\n1,"line one\nline two"\n2,ok\n', encoding="utf-8")
    assert DataEngine.profile_file(path).rowCount == 2, "physical lines counted as records"


def test_jsonl_is_readable(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_text('{"a": 1}\n{"a": 2}\n{"a": 3}\n', encoding="utf-8")
    profile = DataEngine.profile_file(path)
    assert profile.rowCount == 3
    assert [c.name for c in profile.columns] == ["a"]


def test_a_plain_json_array_still_works(tmp_path):
    path = tmp_path / "rows.json"
    path.write_text(json.dumps([{"a": 1}, {"a": 2}]), encoding="utf-8")
    assert DataEngine.profile_file(path).rowCount == 2


def test_sha256_distinguishes_two_files(tmp_path):
    one = tmp_path / "one.csv"
    two = tmp_path / "two.csv"
    one.write_text("a\n1\n", encoding="utf-8")
    two.write_text("a\n2\n", encoding="utf-8")
    assert sha256_file(one) != sha256_file(two)
