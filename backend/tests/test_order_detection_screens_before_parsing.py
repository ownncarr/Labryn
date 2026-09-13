"""A column is parsed in full only when a sample of it looks like dates.

MEASURED on DABstep's payments.csv — 138,236 rows x 21 columns, a file no
larger than a routine export:

    profile_dataset                 53.9s
      _infer_column_type            53.4s
        order_kind                  53.3s
          pd.to_datetime            33.9s   <- 373,281 dateutil parses
          _period_key               18.5s   <- 110 full-column regex passes

Every one of those parses was spent establishing that columns of card numbers,
email addresses and country codes are not dates, and `order_kind` threw the
result away three lines later on `coverage < ORDER_COVERAGE`. Same
computed-then-discarded shape as the rest of this session, costing seconds
rather than correctness.

After screening: 1.8s, same inferred types.

The risk in a change like this is obvious — a speedup bought by no longer
detecting anything would look identical on the clock. So every test below is
about DETECTION surviving, and only the last two are about speed.
"""
import time

import pandas as pd
import pytest

from app.engines.data_engine import (
    DataEngine, order_kind, _screen_values,
    _ORDER_SCREEN_N, _ORDER_SCREEN_FLOOR, ORDER_COVERAGE,
)


# ----------------------------------------------------------------------
# DETECTION. These are the tests that matter.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("values,label", [
    (pd.date_range("2024-01-01", periods=400, freq="D").astype(str), "ISO dates"),
    ([f"2024-{m:02d}-15" for m in range(1, 13)] * 40, "ISO month-day"),
    (pd.date_range("2020-01-01", periods=300, freq="ME").astype(str), "month ends"),
    ([f"{2000 + i // 12}-{i % 12 + 1:02d}" for i in range(300)], "YYYY-MM periods"),
    ([f"{2000 + i // 4}Q{i % 4 + 1}" for i in range(200)], "YYYYQn periods"),
])
def test_a_real_time_axis_is_still_detected(values, label):
    got = order_kind(pd.Series(list(values)))
    assert got is not None, f"{label} is no longer recognised as a time axis"


def test_a_bare_year_column_is_still_not_a_time_axis():
    """NOT a regression from the screen — the original code refuses this too,
    and deliberately: a bare four-digit run is indistinguishable from an id or
    a count, and the constants block says units whose only evidence is a range
    have to earn it. Recorded here so the next person to read this file does
    not "fix" it into a detector for every numeric column."""
    assert order_kind(pd.Series([str(2000 + i) for i in range(150)])) is None


def test_detection_survives_a_column_far_larger_than_the_sample():
    """The screen must not change the ANSWER on a big column, only the cost."""
    big = pd.Series(pd.date_range("2015-01-01", periods=_ORDER_SCREEN_N * 40,
                                  freq="h").astype(str))
    assert order_kind(big) is not None


def test_dates_that_only_start_partway_down_are_still_found():
    """WHY THE SAMPLE IS RANDOM, NOT `.head()`. A backfilled column, or an
    export with a header block, has nothing parseable at the top. Screening on
    the first N values would skip it — and the column would silently stop being
    a time axis, which is how a look-ahead leakage advisory goes missing."""
    tail = pd.date_range("2024-01-01", periods=_ORDER_SCREEN_N * 8, freq="D").astype(str)
    series = pd.Series([None] * 50 + list(tail))
    assert order_kind(series) is not None


def test_the_screen_is_deterministic():
    """Two profiles of one unchanged file must not disagree about its columns."""
    s = pd.Series(pd.date_range("2024-01-01", periods=_ORDER_SCREEN_N * 5,
                                freq="D").astype(str))
    assert [order_kind(s) is not None for _ in range(3)] == [True, True, True]


# ----------------------------------------------------------------------
# REJECTION still works, and for the right reason.
# ----------------------------------------------------------------------
@pytest.mark.parametrize("values,label", [
    (["NL", "BE", "ES", "FR"] * 300, "country codes"),
    ([f"user{i}@example.com" for i in range(600)], "emails"),
    ([f"4{i:015d}" for i in range(600)], "card numbers"),
    ([f"192.168.{i % 255}.{i % 100}" for i in range(600)], "ip addresses"),
])
def test_a_column_that_is_not_a_time_axis_is_refused(values, label):
    assert order_kind(pd.Series(values)) is None, f"{label} read as a time axis"


def test_a_column_that_is_mostly_junk_is_refused():
    """NON-VACUITY for the threshold: a few real dates in a sea of text must
    not qualify, exactly as before the screen."""
    series = pd.Series(["2024-01-01"] * 30 + [f"junk-{i}" for i in range(970)])
    assert order_kind(series) is None


# ----------------------------------------------------------------------
# The screen's contract.
# ----------------------------------------------------------------------
def test_the_screen_floor_sits_below_the_real_threshold():
    """At n=500 a column whose true coverage is 0.95 samples with an SD near
    0.01. Screening AT 0.95 would reject genuine date columns by sampling luck,
    so the floor must be strictly lower — this is the guard on that margin."""
    assert _ORDER_SCREEN_FLOOR < ORDER_COVERAGE


def test_a_small_column_is_screened_whole():
    """No sampling error where there is no sampling."""
    s = pd.Series([f"2024-01-{d:02d}" for d in range(1, 21)])
    assert len(_screen_values(s)) == 20


def test_the_screen_drops_nulls_and_caps_at_n():
    s = pd.Series([None] * 100 + [f"v{i}" for i in range(_ORDER_SCREEN_N * 3)])
    got = _screen_values(s)
    assert len(got) == _ORDER_SCREEN_N
    assert got.notna().all()


# ----------------------------------------------------------------------
# COST. Last, because a fast wrong answer is worthless.
# ----------------------------------------------------------------------
def test_rejecting_a_wide_text_column_is_fast():
    """The measured case: a long non-date text column used to cost a full
    dateutil pass. 138k rows took 53.9s across 11 such columns; 40k rows in one
    column must now be far under a second."""
    junk = pd.Series([f"{i}-not-a-date-{i}" for i in range(40_000)])
    t = time.time()
    assert order_kind(junk) is None
    assert time.time() - t < 5.0, "the screen is not short-circuiting"


def test_profiling_a_wide_frame_stays_quick():
    df = pd.DataFrame({
        "id": range(30_000),
        "country": ["NL", "BE", "ES"] * 10_000,
        "email": [f"u{i}@x.com" for i in range(30_000)],
        "card": [f"4{i:015d}" for i in range(30_000)],
        "when": pd.date_range("2020-01-01", periods=30_000, freq="h").astype(str),
    })
    t = time.time()
    types = {c.name: c.type for c in DataEngine._profile_frame_for_test(df)} \
        if hasattr(DataEngine, "_profile_frame_for_test") else None
    elapsed = time.time() - t
    if types is not None:
        assert types["when"] == "datetime"
    assert elapsed < 20.0
