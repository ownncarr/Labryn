import pandas as pd

from app.engines import profile_stream
from app.engines.data_engine import DataEngine, _profile_cached
from app.engines.dataset_synthesis_engine import DatasetSynthesisEngine
from app.engines.investigation import InvestigationEngine
from app.engines.table_io import declared_roles, read_csv, separator


def test_semicolon_table_has_the_same_schema_in_whole_and_streaming_paths(tmp_path, monkeypatch):
    source = tmp_path / "observations.csv"
    source.write_text(
        'sample;label;measurement\n1;"red, dry";2.5\n2;"white, sweet";3.5\n',
        encoding="utf-8",
    )
    assert separator(source) == ";"
    assert read_csv(source).columns.tolist() == ["sample", "label", "measurement"]

    _profile_cached.cache_clear()
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1 << 40)
    whole = DataEngine.profile_file(source)
    _profile_cached.cache_clear()
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1)
    streamed = DataEngine.profile_file(source)

    assert whole.rowCount == streamed.rowCount == 2
    assert whole.columnCount == streamed.columnCount == 3
    assert [column.name for column in whole.columns] == [column.name for column in streamed.columns]
    assert next(column for column in streamed.columns if column.name == "measurement").mean == 3.0
    assert InvestigationEngine._load_sample(source).columns.tolist() == [
        "sample", "label", "measurement"
    ]
    assert DatasetSynthesisEngine._load(source).columns.tolist() == [
        "sample", "label", "measurement"
    ]


def test_comma_table_and_tsv_keep_their_native_delimiters(tmp_path):
    comma = tmp_path / "comma.csv"
    tab = tmp_path / "tab.tsv"
    pd.DataFrame({"a": [1], "b": [2]}).to_csv(comma, index=False)
    pd.DataFrame({"a": [1], "b": [2]}).to_csv(tab, index=False, sep="\t")
    assert separator(comma) == ","
    assert separator(tab) == "\t"
    assert read_csv(comma).columns.tolist() == read_csv(tab).columns.tolist() == ["a", "b"]


def test_headerless_mixed_measurements_keep_the_first_observation(tmp_path, monkeypatch):
    source = tmp_path / "measurements.data"
    source.write_text(
        "1001,A,1.1,2.2,3.3,4.4,5.5,6.6\n"
        "1002,B,1.2,2.3,3.4,4.5,5.6,6.7\n"
        "1003,A,1.3,2.4,3.5,4.6,5.7,6.8\n",
        encoding="utf-8",
    )
    assert read_csv(source).columns.tolist() == [f"column_{index}" for index in range(1, 9)]
    assert read_csv(source).iloc[0, 0] == 1001

    _profile_cached.cache_clear()
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1 << 40)
    whole = DataEngine.profile_file(source)
    _profile_cached.cache_clear()
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1)
    streamed = DataEngine.profile_file(source)
    assert whole.rowCount == streamed.rowCount == 3
    assert [column.name for column in whole.columns] == [
        column.name for column in streamed.columns
    ]


def test_named_mixed_columns_are_not_replaced(tmp_path):
    source = tmp_path / "named.csv"
    source.write_text(
        "sample,class,first,second,third,fourth,fifth,sixth\n"
        "1001,A,1.1,2.2,3.3,4.4,5.5,6.6\n"
        "1002,B,1.2,2.3,3.4,4.5,5.6,6.7\n",
        encoding="utf-8",
    )
    assert read_csv(source).columns.tolist()[0:2] == ["sample", "class"]


def test_sidecar_roles_bind_headerless_data_without_guessing(tmp_path):
    source = tmp_path / "samples.data"
    source.write_text(
        "91001,A,1.1,2.2,3.3,4.4,5.5,6.6\n"
        "73008,B,1.2,2.3,3.4,4.5,5.6,6.7\n"
        "82029,A,1.3,2.4,3.5,4.6,5.7,6.8\n",
        encoding="utf-8",
    )
    sidecar = source.with_suffix(".names")
    sidecar.write_text(
        "Number of attributes: 8\n1) ID number\n2) Class (A/B)\n"
        "- predicting field 2, class\n3-8) measurements\n",
        encoding="utf-8",
    )
    profile = DataEngine.profile_file(source)
    assert profile.targetCandidate == "column_2"
    assert profile.targetCandidateRule == "sidecar_declaration"
    assert profile.declaredExcludedColumns == ["column_1"]
    assert profile.declaredSchemaSource == str(sidecar)

    sidecar.write_text("Number of attributes: 9\n1) ID number\n2) Class\n- predicting field 2\n")
    mismatched = DataEngine.profile_file(source)
    assert mismatched.targetCandidate is None
    assert mismatched.declaredExcludedColumns == []


def test_sidecar_cannot_override_named_columns(tmp_path):
    source = tmp_path / "records.csv"
    source.write_text("id,outcome,value\n1,A,2\n2,B,3\n", encoding="utf-8")
    source.with_suffix(".names").write_text(
        "Number of attributes: 3\n1) ID number\n2) Class\n- predicting field 2\n"
    )
    assert declared_roles(source, ["id", "outcome", "value"]) == {}
