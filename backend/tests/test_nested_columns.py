"""A column whose cells hold lists.

MEASURED, DABstep tasks 1273 and 1305 — "what would the average fee be for a
10 EUR credit transaction". Both failed at the 25-step cap with no answer, and
the cause was ours, not the model's:

    _infer_column_type  -> series.nunique()      -> TypeError: unhashable type: 'list'
    _profile_uncached   -> series.nunique()      -> same
    _profile_uncached   -> pd.isna(a list)       -> ValueError: truth value ambiguous
    screen_leakage      -> series.nunique()      -> same
    screen_leakage      -> frame.duplicated()    -> same

`fees.json` holds lists in three columns, so `profile_dataset` RAISED and the
whole file was unprofileable. The run was never told the cells were lists, wrote
five scripts that treated them as scalars, and died on that same error until
its budget ran out.

Nothing here is about fees or about a benchmark. Lists in cells are ordinary in
JSON and impossible in a CSV, which is why five separate scalar assumptions had
accumulated in the profile path — Labrynn could not read any nested JSON, which
is most real JSON.
"""
import pandas as pd
import pytest

from app.engines.data_engine import DataEngine, _holds_collections, _is_missing


@pytest.fixture
def nested_file(tmp_path):
    """A frame of the shape JSON produces and CSV cannot."""
    p = tmp_path / "nested.json"
    pd.DataFrame({
        "id": [1, 2, 3],
        "codes": [[8000, 8011], [], [7011, 7032, 7512]],
        "tags": [["a", "b"], ["b"], []],
        "rate": [19.0, 12.5, 8.0],
        "label": ["x", "y", "z"],
    }).to_json(p, orient="records")
    return p


# ----------------------------------------------------------------------
# THE FILE CAN BE PROFILED AT ALL
# ----------------------------------------------------------------------
def test_a_file_with_list_valued_columns_profiles(nested_file):
    """This raised, so nothing downstream of it ever ran."""
    profile = DataEngine.profile_file(nested_file)
    assert profile.rowCount == 3
    assert profile.columnCount == 5


def test_the_nested_columns_are_named_as_nested(nested_file):
    types = {c.name: c.type for c in DataEngine.profile_file(nested_file).columns}
    assert types["codes"] == "nested"
    assert types["tags"] == "nested"


def test_the_ordinary_columns_are_unaffected(nested_file):
    """NON-VACUITY. A file is not nested because one column is."""
    types = {c.name: c.type for c in DataEngine.profile_file(nested_file).columns}
    assert types["rate"] == "numeric"
    assert types["id"] == "numeric"
    assert types["label"] in {"categorical", "text"}


def test_a_nested_column_reports_its_distinct_count_as_unknown(nested_file):
    """Counting distinct values hashes them. `-1` says "not countable"; zero
    would read as an empty column and every cardinality check downstream would
    believe it."""
    counts = {c.name: c.distinctCount for c in DataEngine.profile_file(nested_file).columns}
    assert counts["codes"] == -1
    assert counts["rate"] > 0


def test_a_nested_column_still_shows_its_shape(nested_file):
    """The sample values are what tell a reader it is a list of codes rather
    than a list of names — which is the thing the type alone cannot say."""
    samples = {c.name: c.sampleValues for c in DataEngine.profile_file(nested_file).columns}
    assert samples["codes"]
    assert "8000" in samples["codes"][0]


def test_no_levels_are_offered_for_a_nested_column(nested_file):
    """`unique()` hashes too, and a column of lists has no vocabulary anyway."""
    levels = {c.name: c.levels for c in DataEngine.profile_file(nested_file).columns}
    assert levels["codes"] == []


# ----------------------------------------------------------------------
# THE SCALAR ASSUMPTIONS, ONE AT A TIME
# ----------------------------------------------------------------------
@pytest.mark.parametrize("value", [[], [1, 2], {"a": 1}, ("x",), {1, 2}])
def test_a_collection_is_a_present_value_not_a_missing_one(value):
    """`pd.isna` is element-wise: handed a list it returns an ARRAY, and using
    that in a boolean context raises. An empty list is not a null."""
    assert _is_missing(value) is False


@pytest.mark.parametrize("value", [None, float("nan")])
def test_a_real_missing_value_is_still_missing(value):
    assert _is_missing(value) is True


def test_collections_are_detected_by_value_not_by_dtype():
    """pandas types a column of lists as `object`, exactly as it types a column
    of strings. The dtype cannot tell them apart."""
    assert _holds_collections(pd.Series([[1], [2]]))
    assert not _holds_collections(pd.Series(["a", "b"]))
    assert not _holds_collections(pd.Series([1, 2]))


def test_a_column_that_is_mostly_scalars_but_holds_one_list_counts():
    """One list in the column is enough to break every hashing operation on it,
    so one list is enough to call it nested."""
    assert _holds_collections(pd.Series(["a", "b", ["c"]]))


def test_the_detector_never_raises_on_an_awkward_column():
    assert _holds_collections(pd.Series([], dtype=object)) is False


# ----------------------------------------------------------------------
# THE LEAKAGE SCREEN SURVIVES TOO
# ----------------------------------------------------------------------
def test_the_leak_screen_reads_a_nested_frame(nested_file):
    """`screen_leakage` raised on both `nunique` and `duplicated`, and it is
    called by `dataset_nature.describe`, which `profile_dataset` calls — so one
    unhashable column took the whole tool down."""
    from app.engines.verification_engine import screen_leakage

    frame = pd.read_json(nested_file)
    profile = DataEngine.profile_file(nested_file)
    out = screen_leakage(profile.model_dump(), frame=frame, target="rate")
    assert isinstance(out, dict)
    assert "flags" in out


def test_a_duplicate_check_says_which_columns_it_could_not_compare(tmp_path):
    """Comparing only the hashable columns keeps the check working, but two
    rows counted as duplicates there may differ in the columns left out — so
    the count is reported with that caveat rather than as a plain fact."""
    from app.engines.verification_engine import screen_leakage

    p = tmp_path / "dupes.json"
    pd.DataFrame({
        "a": [1, 1, 2], "codes": [[1], [2], [3]], "rate": [5.0, 5.0, 7.0],
    }).to_json(p, orient="records")
    frame = pd.read_json(p)
    out = screen_leakage(DataEngine.profile_file(p).model_dump(),
                         frame=frame, target="rate")
    dupes = [f for f in out["flags"] if f.get("check") == "duplicate_rows"]
    if dupes:
        assert "codes" in dupes[0]["detail"]


# ----------------------------------------------------------------------
# AND THE RUN IS TOLD WHAT TO DO ABOUT IT
# ----------------------------------------------------------------------
def test_the_run_is_told_how_to_work_with_a_collection_column(tmp_path, monkeypatch):
    """Knowing a cell holds a list and knowing that `==` will not match inside
    it are different things, and only the second stops the five failed scripts."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-nested"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"id": [1, 2], "codes": [[1, 2], [3]], "rate": [1.0, 2.0]}).to_json(
        data / "n.json", orient="records")

    loop = AgentLoop(pid, dataset_path="data/n.json")
    obs, ok, _err = loop._execute(
        "profile_dataset", {"tool": "profile_dataset", "path": "data/n.json"}, 1)
    assert ok
    assert "COLLECTION COLUMNS" in obs
    assert "'codes'" in obs
    assert "explode" in obs


def test_an_ordinary_file_is_told_nothing_extra(tmp_path, monkeypatch):
    """NON-VACUITY. A note on every profile is a note nobody reads, and the
    preamble is a per-call cost."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-plain"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": [1, 2], "b": ["x", "y"]}).to_csv(data / "p.csv", index=False)

    loop = AgentLoop(pid, dataset_path="data/p.csv")
    obs, ok, _err = loop._execute(
        "profile_dataset", {"tool": "profile_dataset", "path": "data/p.csv"}, 1)
    assert ok
    assert "COLLECTION COLUMNS" not in obs


def test_the_note_is_reserved_for_not_appended_and_hoped_for(tmp_path, monkeypatch):
    """MEASURED: the profile JSON was clipped to the whole budget and the notes
    added after it, so a wide file consumed everything and the note was cut —
    exactly the file that needs it."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-wide"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    wide = {f"col_{i}": list(range(40)) for i in range(30)}
    wide["codes"] = [[i, i + 1] for i in range(40)]
    pd.DataFrame(wide).to_json(data / "w.json", orient="records")

    loop = AgentLoop(pid, dataset_path="data/w.json")
    obs, ok, _err = loop._execute(
        "profile_dataset", {"tool": "profile_dataset", "path": "data/w.json"}, 1)
    assert ok
    assert "COLLECTION COLUMNS" in obs, "the note was truncated away again"
