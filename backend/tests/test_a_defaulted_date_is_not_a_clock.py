"""What `pd.to_datetime` SUPPLIED is not evidence of what the column holds.

Three measured defects, all in the `parsed` branch of `_earned_clock` -- the
last-resort reader that runs after every stricter parser has declined the
column.

1. PLAUSIBLE-YEAR FALSE POSITIVE. The calendar window only refused implausible
   years, so a shelf-bin label whose first field is 32-99 parsed INSIDE it:
   '68-02' -> 2068-02-01, '12-34' -> 2034-12-01, '99-01' -> 1999-01-01. A
   shelf-bin column was accepted at monotone_frac 0.84 and the frame was routed
   to `timeseries.analyse`. The sibling `year` branch would have refused 0.84;
   the `parsed` branch asked nothing.

2. DEFAULTED-DATE FALSE POSITIVE. `pd.to_datetime('1:30', format="mixed")`
   returns TODAY at 01:30. A duration column was accepted, and because a sorted
   duration is perfectly monotone it OUTRANKED the real date column beside it.

3. ZERO-TOLERANCE FALSE NEGATIVE. `.all()` meant one '9999-12-31' end-of-time
   sentinel -- standard in ERP/SAP exports -- took a genuine 199-of-200-row date
   column off the temporal path, while five unparseable values were forgiven by
   ORDER_COVERAGE's 5% slack. Nothing said which value did it.

Every test below builds a real Series or DataFrame and calls the real detector.
None of them reads the source or asserts on a constant: a test of that shape is
what let the original gate ship 100% broken.
"""
import csv
import logging

import pandas as pd
import pytest

from app.engines import dataset_nature as dn
from app.engines.data_engine import order_column, order_kind

# --------------------------------------------------------------------------
# 1. A YEAR THE TEXT NEVER SPELLED OUT
# --------------------------------------------------------------------------

SHELF_BINS = ["68-02", "68-03", "69-01", "69-04", "70-02", "71-06"]


def test_the_measured_shelf_bin_column_is_not_a_clock():
    """The exact reproduction: every value parses, inside 1800-2200."""
    assert order_kind(pd.Series(SHELF_BINS * 20)) is None


def test_the_shelf_bin_column_is_refused_even_sorted():
    """Sorting removes the monotonicity ground; the invented century remains.

    Without this the fix would only hold for shuffled files, and a warehouse
    export sorted by bin -- the ordinary case -- would still be a fake clock.
    """
    assert order_kind(pd.Series(sorted(SHELF_BINS * 20))) is None


@pytest.mark.parametrize("values", [
    ["68-02", "69-01", "70-02"],   # bins, parse to 2068-2070
    ["12-34", "12-35", "12-36"],   # lot codes; '12-34' -> 2034-12-01
    ["99-01", "99-02", "98-03"],   # shuffled two-field labels -> 1998/1999
])
def test_the_whole_class_of_two_field_labels(values):
    assert order_kind(pd.Series(values * 20)) is None


def test_the_frame_stays_cross_sectional():
    """End to end: it is the FRAME's verdict that routes the analysis."""
    frame = pd.DataFrame({
        "bin_id": SHELF_BINS * 10,
        "shelf": [0, 1] * 30,
        "units": range(60),
    })
    assert order_column(frame) is None


def test_a_shelf_bin_csv_is_cross_sectional(tmp_path):
    """Through `dataset_nature.describe`, the verdict every consumer reads."""
    path = tmp_path / "bins.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["bin_id", "shelf", "units"])
        for i in range(120):
            w.writerow([SHELF_BINS[i % 6], i % 4, i * 3])
    nature = dn.describe(path)
    assert nature.ordering == dn.CROSS_SECTIONAL
    assert nature.order_column is None
    assert nature.order_for()[0] is None


# --------------------------------------------------------------------------
# 2. A DATE PANDAS SUPPLIED FROM ITS OWN DEFAULTS
# --------------------------------------------------------------------------

DURATIONS = ["1:30", "2:45", "3:15", "4:00", "5:20"]


def test_a_duration_column_is_not_a_clock():
    assert order_kind(pd.Series(DURATIONS * 20)) is None


def test_a_sorted_duration_column_is_not_a_clock():
    """monotone_frac 1.0 -- the property that made it win the ranking."""
    assert order_kind(pd.Series(sorted(DURATIONS * 20))) is None


def test_a_duration_no_longer_outranks_the_date_beside_it():
    """THE MEASURED CONSEQUENCE. The durations sort perfectly and the real
    dates arrive shuffled, so on monotone_frac alone the duration wins."""
    frame = pd.DataFrame({
        "dur": DURATIONS,
        "when": ["2023-03-01", "2023-01-01", "2023-05-01",
                 "2023-02-01", "2023-04-01"],
    })
    found = order_column(frame)
    assert found is not None
    assert found["column"] == "when"


def test_a_real_timestamp_column_survives_the_same_gate():
    """NON-VACUITY. The same strings with a date in front are a clock."""
    stamps = [f"2023-01-0{d} {t}" for d in range(1, 6) for t in DURATIONS]
    assert order_kind(pd.Series(stamps)) is not None


# --------------------------------------------------------------------------
# 3. ONE SENTINEL IS NOT A DISQUALIFICATION
# --------------------------------------------------------------------------

def _real_dates(n: int) -> list[str]:
    return list(pd.date_range("2023-01-01", periods=n, freq="D").astype(str))


def test_one_end_of_time_sentinel_keeps_a_real_date_column():
    """199 genuine dates and one '9999-12-31' -- the ERP "no end date" value."""
    found = order_kind(pd.Series(_real_dates(199) + ["9999-12-31"]))
    assert found is not None
    assert found["n_periods"] >= 199


def test_the_slack_is_the_same_slack_unparseable_values_already_get():
    """Tolerated up to `1 - ORDER_COVERAGE`, then refused -- measured by
    building both sides of the boundary, not by reading the constant."""
    assert order_kind(pd.Series(_real_dates(198) + ["9999-12-31"] * 2)) is not None
    assert order_kind(pd.Series(_real_dates(150) + ["9999-12-31"] * 50)) is None


def test_a_year_before_the_window_is_still_fatal_on_its_own():
    """The asymmetry, deliberate: a parse BELOW 1800 can only be a mis-parse
    ('1-1' -> year 1) and sorts its row centuries before the rest."""
    assert order_kind(pd.Series(_real_dates(39) + ["1-1"])) is None


def test_the_refusal_names_the_value_that_caused_it(caplog):
    with caplog.at_level(logging.WARNING, logger="labrynn.data_engine"):
        assert order_kind(pd.Series(_real_dates(39) + ["1-1"])) is None
    assert "1-1" in caplog.text


def test_the_refusal_names_the_column_and_the_reason(caplog):
    with caplog.at_level(logging.WARNING, logger="labrynn.data_engine"):
        order_column(pd.DataFrame({"duration_min": DURATIONS * 4}))
    assert "duration_min" in caplog.text


# --------------------------------------------------------------------------
# NON-VACUITY. A gate that also refuses real clocks is the worse bug.
# --------------------------------------------------------------------------

def test_a_sorted_date_column_is_still_a_clock():
    assert order_kind(pd.Series(_real_dates(40))) is not None


def test_a_SHUFFLED_date_column_is_still_a_clock():
    """The monotonicity condition must NOT reach a column that spells out its
    year. A transactions export in random order is the ordinary case, and
    refusing it would lose a working analysis to catch a bin label."""
    shuffled = pd.Series(_real_dates(40)).sample(frac=1, random_state=7)
    found = order_kind(shuffled)
    assert found is not None
    assert found["monotone_frac"] < 0.95


def test_a_future_dated_column_is_still_a_clock():
    """Contract ends and maturities: the text gave the century, so it stands."""
    assert order_kind(pd.Series(
        pd.date_range("2031-01-01", periods=20, freq="MS").astype(str))) is not None


def test_a_two_digit_year_date_column_is_still_a_clock():
    """FAIL OPEN. '12/31/99' has no four-digit year either, so it falls to the
    same corroboration -- and a sorted, past-dated file supplies it."""
    us = ([f"{m:02d}/{d:02d}/99" for m in range(1, 13) for d in (1, 15)]
          + [f"{m:02d}/{d:02d}/00" for m in range(1, 13) for d in (1, 15)])
    assert order_kind(pd.Series(us)) is not None


def test_a_month_name_column_is_still_a_clock():
    """'Feb 2020' defaults only the DAY. The year is in the text."""
    labels = [f"{m} {y}" for y in (2020, 2021)
              for m in ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
                        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")]
    assert order_kind(pd.Series(labels)) is not None


def test_a_panel_with_repeated_dates_is_still_a_clock():
    assert order_kind(pd.Series(_real_dates(30) * 8)) is not None


# --------------------------------------------------------------------------
# THE TEXT HAS TO LINE UP WITH THE PARSE. The gate compares each parsed year
# against the string it came from, so anything that shifts one against the
# other -- nulls, a duplicated index -- would silently read the wrong value.
# --------------------------------------------------------------------------

def test_nulls_do_not_shift_the_text_against_the_parse():
    """Nulls scattered through the bins: still refused, not accidentally
    compared against a neighbour's text."""
    values = []
    for i, b in enumerate(SHELF_BINS * 20):
        values.append(b)
        if i % 30 == 0:
            values.append(None)
    assert order_kind(pd.Series(values)) is None


def test_a_duplicated_index_does_not_break_the_detector():
    """A frame carrying duplicate index labels is ordinary after a concat."""
    dates = _real_dates(40)
    assert order_kind(pd.Series(dates, index=[0] * 40)) is not None
    assert order_kind(pd.Series(SHELF_BINS * 8, index=[0] * 48)) is None


# --------------------------------------------------------------------------
# ONE COLUMN, ONE ANSWER. `context_engine._order_coverage` asks `order_key`
# whether a column orders time and prints that in the chat prompt, while
# `dataset_nature` asks `order_kind`. If only one of them carries the gate the
# prompt names a time axis the refusal gate has already rejected.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("values, is_clock", [
    (SHELF_BINS * 20, False),
    (DURATIONS * 20, False),
    (["1-1", "1-2", "2-1", "2-2", "3-1", "3-2"] * 20, False),
    (_real_dates(40), True),
])
def test_order_key_and_order_kind_give_the_same_verdict(values, is_clock):
    series = pd.Series(values)
    from app.engines.data_engine import order_key

    assert (order_key(series) is not None) is is_clock
    assert (order_kind(series) is not None) is is_clock
