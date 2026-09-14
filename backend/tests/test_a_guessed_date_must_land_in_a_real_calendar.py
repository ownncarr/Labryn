"""A string pandas COULD read as a date is not thereby a clock.

MEASURED, BLADE `reading` on gpt-oss-20b. The column `page_id` holds six page
labels -- '1-1','1-2','2-1','2-2','3-1','3-2'. Every earlier reader in
`order_kind` declined it, so it reached the last resort,
`pd.to_datetime(..., format="mixed")`, which parsed all six: the 1st and 2nd of
January, February and March, in the YEAR 1.

Coverage 1.00 and six distinct values cleared every gate, and `_earned_clock` --
the function whose whole job is to ask an ambiguous column for positive evidence
-- returned True without looking, because its `_AMBIGUOUS_UNITS` tuple listed
three integer units and not `parsed`.

A randomised cross-sectional reading experiment was then routed to
`timeseries.analyse`: Newey-West standard errors, an autocorrelation inflation
of 1.1842, and an effective n of 222.93 from 264 rows -- on a time axis that
does not exist.

`_YEAR_LO`/`_YEAR_HI` were declared twenty lines above and were already the test
for a plausible calendar year. Nothing new is asked here; the existing rule is
applied to the branch that never had it.
"""
import pandas as pd
import pytest

from app.engines.data_engine import _YEAR_HI, _YEAR_LO, order_column, order_kind


def test_the_measured_column_is_not_a_clock():
    """The failure, pinned to its own values."""
    page_id = pd.Series(["1-1", "1-2", "2-1", "2-2", "3-1", "3-2"] * 44)
    assert order_kind(page_id) is None


def test_the_measured_frame_is_cross_sectional():
    """End to end: it is the FRAME's verdict that routed the test."""
    frame = pd.DataFrame({
        "page_id": ["1-1", "1-2", "2-1", "2-2", "3-1", "3-2"] * 10,
        "reader_view": [0, 1] * 30,
        "speed": range(60),
    })
    assert order_column(frame) is None


@pytest.mark.parametrize("values", [
    ["1-1", "2-1", "3-2"],                      # page labels
    ["3-2", "1-0", "2-2", "4-1"],               # score lines
    ["1-1", "1-2", "1-3", "2-1"],               # section numbering
])
def test_short_hyphenated_labels_are_not_dates(values):
    """The whole class, not the one file. Each parses to year 1."""
    assert order_kind(pd.Series(values * 20)) is None


# --------------------------------------------------------------------------
# NON-VACUITY. A gate that also refuses real clocks is a worse bug than the one
# it fixes: it would take every genuinely temporal dataset off the temporal
# path silently.
# --------------------------------------------------------------------------

def test_a_real_date_column_is_still_a_clock():
    dates = pd.date_range("2023-01-01", periods=40, freq="D").astype(str)
    found = order_kind(pd.Series(dates))
    assert found is not None
    assert found["n_periods"] == 40


def test_a_real_date_column_with_repeats_is_still_a_clock():
    """A PANEL has a genuine clock -- many rows share each date. Refusing it
    would be the regression this gate must not cause."""
    dates = list(pd.date_range("2020-03-01", periods=30, freq="D").astype(str)) * 8
    assert order_kind(pd.Series(dates)) is not None


def test_a_future_dated_column_is_still_a_clock():
    """Contract ends, maturities and scheduled deliveries are ordinary data.

    This is why the window is `_YEAR_HI` and not "this year" -- the integer
    branch may demand the stricter test because a bare integer has nothing but
    its range, but a parsed date does not have to.
    """
    future = pd.date_range("2031-01-01", periods=20, freq="MS").astype(str)
    assert order_kind(pd.Series(future)) is not None


def test_the_window_edges_hold():
    for year, admitted in ((_YEAR_LO, True), (_YEAR_HI, True),
                           (_YEAR_LO - 1, False), (_YEAR_HI + 1, False)):
        stamps = pd.Series(
            pd.date_range(f"{year}-01-01", periods=20, freq="D").astype(str))
        assert (order_kind(stamps) is not None) is admitted, year


def test_one_absurd_year_disqualifies_the_column():
    """FAILS CLOSED on a mixed column, deliberately.

    A column that is mostly dates and partly something else cannot be sorted
    into a series -- the stray values land centuries away and reorder the rows
    around them. Accepting it because most values are fine is how the leak the
    detector exists to stop gets back in.
    """
    mixed = list(pd.date_range("2023-01-01", periods=39, freq="D").astype(str))
    mixed.append("1-1")
    assert order_kind(pd.Series(mixed)) is None
