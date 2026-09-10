"""Profiling a file larger than memory, with statistics that stay exact.

Two paths now profile a CSV — the whole-file read and the streaming pass — and
the property that matters is that they AGREE. Two implementations of "what is
in this file" disagreeing is the defect shape this codebase keeps paying for,
so the first test here is equivalence and the rest are the guarantees the
streaming path claims.

Fixtures are deliberately TINY and the size threshold is lowered instead: the
machine this was written on had 666 MB free, and a test suite that writes
half-gigabyte fixtures to prove it can read half-gigabyte files is a test suite
that fills your disk.
"""

import os

import pandas as pd
import pytest

from app.engines import profile_stream
from app.engines.data_engine import DataEngine


@pytest.fixture()
def force_streaming(monkeypatch):
    """Route even a small file through the streaming path."""
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1)
    monkeypatch.setattr(profile_stream, "CHUNK_ROWS", 40)
    # profile_file memoises on (path, mtime, size); clear it between cases.
    from app.engines import data_engine

    data_engine._profile_cached.cache_clear()
    return True


def _write(tmp_path, name, frame):
    path = tmp_path / name
    frame.to_csv(path, index=False)
    return path


@pytest.fixture()
def frame():
    """Shaped like the real file that prompted this: nulls, non-numeric
    'latitude' strings, non-ASCII, low- and high-cardinality columns."""
    n = 300
    return pd.DataFrame({
        "dt": pd.date_range("1900-01-01", periods=n, freq="MS").astype(str),
        "temp": [None if i % 7 == 0 else round(-40 + i * 0.25, 3) for i in range(n)],
        "city": [["Århus", "Tokyo", "Lagos"][i % 3] for i in range(n)],
        "country": ["Denmark" if i % 3 == 0 else "Other" for i in range(n)],
        "latitude": [f"{57 + i % 5}.05N" for i in range(n)],
        "uid": [f"id-{i}" for i in range(n)],
    })


# ---------------------------------------------------------------------------
# The property that matters: the two paths agree
# ---------------------------------------------------------------------------
def test_the_streaming_profile_matches_the_whole_file_profile(tmp_path, frame, monkeypatch):
    """Anything else and the same file has two different truths."""
    from app.engines import data_engine

    path = _write(tmp_path, "same.csv", frame)

    data_engine._profile_cached.cache_clear()
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1 << 40)  # in-memory
    whole = DataEngine.profile_file(path)

    data_engine._profile_cached.cache_clear()
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1)  # streaming
    monkeypatch.setattr(profile_stream, "CHUNK_ROWS", 40)
    streamed = DataEngine.profile_file(path)

    assert streamed.rowCount == whole.rowCount
    assert streamed.columnCount == whole.columnCount
    assert streamed.targetCandidate == whole.targetCandidate
    by_name = {c.name: c for c in whole.columns}
    for col in streamed.columns:
        ref = by_name[col.name]
        assert col.nullCount == ref.nullCount, f"{col.name} null count disagrees"
        assert col.distinctCount == ref.distinctCount, f"{col.name} distinct disagrees"
        for field in ("min", "max"):
            a, b = getattr(col, field), getattr(ref, field)
            if a is None or b is None:
                assert a == b, f"{col.name}.{field}: {a!r} vs {b!r}"
            else:
                assert abs(a - b) < 1e-9, f"{col.name}.{field}: {a} vs {b}"
        if col.mean is not None and ref.mean is not None:
            assert abs(col.mean - ref.mean) < 1e-6, f"{col.name} mean disagrees"


# ---------------------------------------------------------------------------
# Exactness — the reason sampling was rejected
# ---------------------------------------------------------------------------
def test_aggregates_describe_the_whole_file_not_the_first_chunk(
    tmp_path, force_streaming
):
    """The defect the whole-file read existed to prevent, in the new path.

    `nullCount` and `distinctCount` default to 0 with nowhere to say "not
    measured", so a first-chunk figure reported as the file's says "no nulls"
    when it means "did not count".
    """
    n = 500  # 12+ chunks at CHUNK_ROWS=40
    # Every null and every extreme lives in the LAST chunk, so a
    # first-chunk-only profile reports zero nulls and the wrong range.
    values = [float(i) for i in range(n - 20)] + [None] * 10 + [9999.0] * 10
    path = _write(tmp_path, "tail.csv", pd.DataFrame({"v": values}))

    profile = DataEngine.profile_file(path)
    col = profile.columns[0]

    assert profile.rowCount == n
    assert col.nullCount == 10, "nulls in a late chunk were not counted"
    assert col.max == 9999.0, "the maximum was in the last chunk"
    assert col.min == 0.0


def test_the_row_count_is_the_files_row_count(tmp_path, force_streaming, frame):
    path = _write(tmp_path, "rows.csv", frame)
    assert DataEngine.profile_file(path).rowCount == len(frame)


def test_a_column_numeric_until_the_last_chunk_is_not_numeric(tmp_path, force_streaming):
    """A per-chunk verdict would have called this numeric.

    Type inference has to be decided over every chunk: a column that holds
    "N/A" in row 499 is not a numeric column, and calling it one is how a
    string becomes a null nobody counted.
    """
    # NOT "N/A": pandas treats that as a null sentinel, so the column really
    # would be numeric-with-one-null and both paths would rightly say so.
    values = [str(i) for i in range(400)] + ["REDACTED"]
    path = _write(tmp_path, "mixed.csv", pd.DataFrame({"v": values}))
    col = DataEngine.profile_file(path).columns[0]
    assert col.type != "numeric", f"inferred {col.type!r} from the first chunk"


# ---------------------------------------------------------------------------
# Bounded memory — the point of the exercise
# ---------------------------------------------------------------------------
def test_peak_memory_does_not_grow_with_the_file(tmp_path):
    """Measured, because "streaming" is a claim about memory.

    Two files, one four times the other, profiled with the same chunk size.
    The peak must not scale with the file; if it does, something is holding
    every chunk and the whole exercise is decoration.
    """
    psutil = pytest.importorskip("psutil")
    from app.engines import data_engine

    proc = psutil.Process(os.getpid())

    def peak_for(rows: int, name: str) -> float:
        frame = pd.DataFrame({
            "a": range(rows),
            "b": [f"text-{i % 97}" for i in range(rows)],
            "c": [None if i % 11 == 0 else i * 0.5 for i in range(rows)],
        })
        path = _write(tmp_path, name, frame)
        data_engine._profile_cached.cache_clear()
        before = proc.memory_info().rss
        profile_stream.stream_profile(path)
        return (proc.memory_info().rss - before) / (1 << 20)

    small = peak_for(20_000, "small.csv")
    large = peak_for(80_000, "large.csv")
    # 4x the rows must not cost 4x the memory. Generous bound: this is
    # measuring an absence of accumulation, not a precise figure, and RSS is
    # noisy because the allocator does not return pages promptly.
    assert large < small + 40, (
        f"peak grew from {small:.1f} MB to {large:.1f} MB for 4x the rows — "
        f"something is accumulating"
    )


# ---------------------------------------------------------------------------
# Honesty at the ceiling
# ---------------------------------------------------------------------------
def test_a_distinct_count_past_the_ceiling_is_not_reported_as_the_ceiling(
    tmp_path, monkeypatch
):
    """A capped count shown as the real one is the defect one layer down."""
    monkeypatch.setattr(profile_stream, "STREAM_ABOVE_BYTES", 1)
    monkeypatch.setattr(profile_stream, "CHUNK_ROWS", 50)
    monkeypatch.setattr(profile_stream, "DISTINCT_CEILING", 10)
    path = _write(tmp_path, "wide.csv", pd.DataFrame({"uid": [f"u{i}" for i in range(200)]}))

    raw = profile_stream.stream_profile(path)
    assert raw["columns"][0]["distinctCount"] is None, (
        "past the ceiling the count must be UNKNOWN, not the ceiling value"
    )


def test_an_empty_file_is_refused_rather_than_profiled_as_empty(tmp_path, force_streaming):
    path = tmp_path / "nothing.csv"
    path.write_text("", encoding="utf-8")
    with pytest.raises(Exception):
        DataEngine.profile_file(path)


def test_non_ascii_values_survive(tmp_path, force_streaming, frame):
    path = _write(tmp_path, "unicode.csv", frame)
    city = next(c for c in DataEngine.profile_file(path).columns if c.name == "city")
    assert any("Århus" in str(v) for v in city.sampleValues)


def test_preview_rows_are_returned_for_the_model_to_read(tmp_path, force_streaming, frame):
    """The model sees the profile and a few rows — never the file."""
    profile = DataEngine.profile_file(_write(tmp_path, "prev.csv", frame))
    assert 0 < len(profile.previewRows) <= profile_stream.PREVIEW_ROWS
    assert set(profile.previewRows[0]) == set(frame.columns)


def test_the_threshold_decides_which_path_runs(tmp_path, frame):
    path = _write(tmp_path, "threshold.csv", frame)
    assert profile_stream.should_stream(path) is False, "a small file goes in memory"
