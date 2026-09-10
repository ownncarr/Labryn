"""Profile statistics must describe the WHOLE file.

`DataEngine.profile_file` read `nrows=5000` and then counted the file's real
rows separately, so `rowCount` was true while `mean`, `min`, `max`, `nullCount`
and `distinctCount` were first-5,000-row statistics printed beside it with
nothing to say they were. The correct row count is what made it lethal: nothing
in the record signalled that the rest of it described a prefix.

Measured on a sorted 9,000-row file — the ordinary shape of a time series, a log
or an export:

    rowCount   9,000    ->  9,000     (correct)
    mean      14,498.5  ->  8,498.5   (-41%)
    max       27,997    -> 15,997     (-43%)
    distinct       1    ->      0     (the value only appears after row 5,000)

Those figures also enter the evidence ledger the anti-hallucination gate grounds
claims against, so a prefix statistic became a certified one.
"""
import pandas as pd
import pytest

from app.engines.data_engine import DataEngine

#: Comfortably past any prefix ceiling a future edit might reintroduce.
ROWS = 9000
SAMPLE_CEILING = 5000


@pytest.fixture()
def sorted_file(tmp_path):
    """Sorted ascending, with a column whose only value appears near the end."""
    path = tmp_path / "sorted.csv"
    pd.DataFrame({
        "revenue": [1 + 3 * i for i in range(ROWS)],
        "note": [None] * (ROWS - 500) + ["late"] * 500,
        "region": ["north"] * (ROWS - 500) + ["south"] * 500,
    }).to_csv(path, index=False)
    return path


def test_numeric_statistics_describe_the_whole_file(sorted_file):
    truth = pd.read_csv(sorted_file)
    columns = {c.name: c for c in DataEngine.profile_file(sorted_file).columns}
    revenue = columns["revenue"]

    assert revenue.mean == pytest.approx(round(float(truth.revenue.mean()), 2))
    assert revenue.max == pytest.approx(float(truth.revenue.max()))
    assert revenue.min == pytest.approx(float(truth.revenue.min()))
    # The prefix answers: mean 7,499.5 and max 14,998.
    assert revenue.max > SAMPLE_CEILING * 3


def test_a_value_that_first_appears_after_the_old_ceiling_is_counted(sorted_file):
    truth = pd.read_csv(sorted_file)
    columns = {c.name: c for c in DataEngine.profile_file(sorted_file).columns}

    assert columns["note"].distinctCount == int(truth.note.nunique(dropna=True)) == 1
    assert columns["note"].nullCount == int(truth.note.isna().sum())
    assert columns["region"].distinctCount == 2, "a level past row 5,000 went unseen"


def test_the_row_count_and_the_statistics_agree_about_the_same_rows(sorted_file):
    """The two halves of the record must never describe different row sets."""
    profile = DataEngine.profile_file(sorted_file)
    truth = pd.read_csv(sorted_file)
    revenue = {c.name: c for c in profile.columns}["revenue"]

    assert profile.rowCount == len(truth) == ROWS
    # Mean of an arithmetic sequence pins the count exactly: a prefix of n rows
    # would put the mean at (first + last_of_prefix)/2 instead.
    assert revenue.mean == pytest.approx((revenue.min + revenue.max) / 2, rel=1e-9)


def test_the_profile_is_recomputed_when_the_file_changes(tmp_path):
    """Profiling is memoised on (path, mtime, size); a changed file must re-read."""
    path = tmp_path / "grow.csv"
    pd.DataFrame({"v": list(range(10))}).to_csv(path, index=False)
    first = DataEngine.profile_file(path)
    assert first.rowCount == 10

    pd.DataFrame({"v": list(range(10)) + [999, 1000]}).to_csv(path, index=False)
    second = DataEngine.profile_file(path)
    assert second.rowCount == 12
    assert {c.name: c for c in second.columns}["v"].max == 1000.0
