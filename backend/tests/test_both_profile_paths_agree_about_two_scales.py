"""Above the streaming threshold, both detectors went silent and said nothing.

FOUND BY FIELD_13, auditing the two fixes that shipped hours earlier — and it
is a fault in those fixes, not in the profiler they were added to. `scaleSplit`
and `dateOrder` were wired into the in-memory path only. On a file large enough
to stream:

    dateOrder   ''
    scaleSplit  '' on every column

and on the same three columns, same bytes, in memory, both fire. **An empty
field is indistinguishable from one where the test ran and found nothing** —
three states collapsed into two, which is the defect this codebase keeps paying
for, this time introduced by the person who had been fixing it elsewhere all
day.

The silence fell exactly where the risk is highest: a column entered in two
units, or a log date that follows an outcome date, is MORE likely in a large
real export than in a small fixture.

TWO DIFFERENT ANSWERS, BOTH HONEST. The two-scale test needs only how many
values fall in each power-of-ten bucket, which a streaming pass keeps in
constant memory — so it now runs on both paths and the two must agree about a
file. The ordering test needs every pair of dates on every row, which one pass
does not hold; so it does not run there, and `dateOrder` SAYS SO rather than
being left empty.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a swaling burn and a denshire
paring. `lealand`, `swaling`, `denshire`, `beatburn` each grepped `-riw`
against `ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/` —
0 hits.
"""
from __future__ import annotations

import pandas as pd
import pytest

from app.engines import profile_stream
from app.engines.data_engine import DataEngine

SWALING = {"col": "beatburn_mass", "small": 2.4, "big": 2400.0}
DENSHIRE = {"col": "lealand_depth", "small": 0.86, "big": 860.0}
DOMAINS = [pytest.param(SWALING, id="swaling"), pytest.param(DENSHIRE, id="denshire")]


def _frame(d, n: int = 40) -> pd.DataFrame:
    rows = []
    for i in range(n):
        rows.append(round(d["small"] + i * 0.01, 3))
        rows.append(round(d["big"] + i * 10, 1))
    return pd.DataFrame({
        "run_id": [f"R{i:04d}" for i in range(len(rows))],
        d["col"]: rows,
        "tally": list(range(len(rows))),
    })


@pytest.fixture
def streamed(monkeypatch):
    """Force the streaming path without writing a 64 MB file."""
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1)


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_streaming_path_still_finds_two_scales(d, tmp_path, streamed):
    path = tmp_path / "big.csv"
    _frame(d).to_csv(path, index=False)

    profile = DataEngine.profile_file(path)
    by_name = {c.name: c for c in profile.columns}

    assert by_name[d["col"]].scaleSplit, (
        "a streamed profile described a two-unit column and said nothing, "
        "which is where a two-unit column is most likely to be")
    assert "orders of magnitude" in by_name[d["col"]].scaleSplit


@pytest.mark.parametrize("d", DOMAINS)
def test_both_paths_agree_about_the_same_file(d, tmp_path, monkeypatch):
    """THE PROPERTY THAT MATTERS. One file must not be two different facts
    depending on its size."""
    path = tmp_path / "same.csv"
    _frame(d).to_csv(path, index=False)

    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 10 ** 12)
    in_memory = {c.name: c.scaleSplit for c in DataEngine.profile_file(path).columns}
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1)
    streaming = {c.name: c.scaleSplit for c in DataEngine.profile_file(path).columns}

    assert set(in_memory) == set(streaming)
    for name in in_memory:
        assert bool(in_memory[name]) == bool(streaming[name]), (
            f"{name!r}: in-memory says {in_memory[name]!r}, streaming says "
            f"{streaming[name]!r} — the same file is two different facts")


@pytest.mark.parametrize("d", DOMAINS)
def test_an_ordinary_column_stays_quiet_on_both_paths(d, tmp_path, streamed):
    """NON-VACUITY, and the false positive that would make the field noise."""
    path = tmp_path / "flat.csv"
    _frame(d).to_csv(path, index=False)
    by_name = {c.name: c for c in DataEngine.profile_file(path).columns}
    assert by_name["tally"].scaleSplit == "", (
        "a plain counter was flagged on the streaming path")


# ---------------------------------------------------------------------------
# 2. The test that CANNOT run there says so, rather than reading as a pass
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_ordering_test_declares_that_it_did_not_run(d, tmp_path, streamed):
    frame = _frame(d, n=20)
    frame["opened_on"] = pd.date_range("2026-03-01", periods=len(frame), freq="D")
    frame["closed_on"] = pd.date_range("2026-09-01", periods=len(frame), freq="D")
    path = tmp_path / "dates.csv"
    frame.to_csv(path, index=False)

    said = DataEngine.profile_file(path).dateOrder
    assert said, (
        "two date columns went unexamined and the field was left empty, which "
        "reads exactly like 'examined, nothing found'")
    assert "not computed" in said
    assert "Nothing here says the dates are consistent" in said, (
        f"the disclosure does not say what it fails to establish: {said!r}")


def test_a_file_with_one_date_column_claims_nothing(tmp_path, streamed):
    """There is nothing to compare, so there is nothing to disclose either —
    a notice on every file would be noise and would train readers to skip it."""
    frame = pd.DataFrame({"a": pd.date_range("2026-01-01", periods=12),
                          "n": range(12)})
    path = tmp_path / "one.csv"
    frame.to_csv(path, index=False)
    assert DataEngine.profile_file(path).dateOrder == ""


# ---------------------------------------------------------------------------
# 3. The histogram itself
# ---------------------------------------------------------------------------
def test_the_histogram_is_bounded_not_a_copy_of_the_column():
    """A streaming profile that kept the values would not be streaming. The
    bucket count is bounded by the exponent range of a float, whatever the
    file's size."""
    small = DataEngine._scale_split_from_decades({0: 6, 3: 6})
    assert "orders of magnitude" in small

    many = {d: 1 for d in range(-30, 30)}
    assert DataEngine._scale_split_from_decades(many) == "", (
        "sixty populated decades with no gap were read as two scales")


def test_too_little_to_judge_says_nothing():
    assert DataEngine._scale_split_from_decades({}) == ""
    assert DataEngine._scale_split_from_decades({2: 3}) == ""
    assert DataEngine._scale_split_from_decades({0: 1, 5: 1}) == ""
