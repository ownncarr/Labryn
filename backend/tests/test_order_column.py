"""The canonical order-column detector.

`model_engine._detect_time_column` used to accept a column only if it was
datetime dtype OR its NAME contained date/time/ts/timestamp/period. Measured on
400 rows of the SAME daily values under ten different names:

    date (str)   -> TimeSeriesSplit      as_of (str, same bytes)  -> KFold
    timestamp    -> TimeSeriesSplit      epoch (int, same bytes)  -> KFold
    month/week/quarter -> KFold, and each entered the model as one-hot FEATURES

with zero leakage findings and zero temporal advisories in every one of those
nine cases. These tests hold the replacement to the property that matters: the
answer is a function of the VALUES, so two spellings of the same data cannot
disagree.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.data_engine import DataEngine, order_column, order_key, order_kind

N = 400
DAYS = pd.date_range("2022-01-01", periods=N, freq="D")


def _variants() -> dict[str, object]:
    return {
        "date": DAYS.astype(str),
        "as_of": DAYS.astype(str),
        "month": DAYS.to_period("M").astype(str),
        "week": [f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}" for d in DAYS],
        "quarter": DAYS.to_period("Q").astype(str),
        "fiscal_period": DAYS.to_period("M").astype(str),
        "yyyymm": [int(d.strftime("%Y%m")) for d in DAYS],
        "yyyymmdd": [int(d.strftime("%Y%m%d")) for d in DAYS],
        "epoch": np.array([int(d.timestamp()) for d in DAYS]),
        "timestamp": np.array([int(d.timestamp()) for d in DAYS]),
        "order_ts": DAYS,
    }


@pytest.mark.parametrize("name", sorted(_variants()))
def test_every_spelling_of_a_time_axis_is_detected(name):
    info = order_kind(pd.Series(_variants()[name]))
    assert info is not None, f"{name!r} carries a time axis and was not detected"
    assert info["kind"] in ("datetime", "period")
    assert info["monotone_frac"] == pytest.approx(1.0)


def test_byte_identical_columns_cannot_get_different_answers():
    """`date` vs `as_of` and `epoch` vs `timestamp` are the same values twice."""
    v = _variants()
    assert order_kind(pd.Series(v["date"])) == order_kind(pd.Series(v["as_of"]))
    assert order_kind(pd.Series(v["epoch"])) == order_kind(pd.Series(v["timestamp"]))


@pytest.mark.parametrize("values", [
    pytest.param(np.arange(1, N + 1), id="row_id_1_to_n"),
    pytest.param(np.arange(500_000, 500_000 + N), id="six_digit_id"),
    pytest.param(np.random.default_rng(0).normal(100, 10, N), id="price"),
    pytest.param(np.random.default_rng(1).choice(["a", "b", "c"], N), id="category"),
    pytest.param([f"{v:.2f}" for v in np.random.default_rng(2).normal(100, 10, N)], id="money_text"),
    pytest.param(np.arange(N) % 2 == 0, id="boolean"),
])
def test_a_measurement_or_an_identifier_is_not_a_clock(values):
    """`pd.to_datetime` reads a 1..n row id as nanoseconds since 1970 and would
    call every id column a time axis. The plausibility ranges are what stop it."""
    assert order_kind(pd.Series(values)) is None


def test_a_shuffled_time_column_is_detected_and_says_it_is_shuffled():
    shuffled = pd.Series(DAYS.astype(str)).sample(frac=1, random_state=0).to_numpy()
    info = order_kind(pd.Series(shuffled))
    assert info is not None, "detection must not depend on the file arriving sorted"
    assert info["monotone_frac"] < 0.95, "and it must report that it did not"


def test_order_key_sorts_periods_correctly():
    scrambled = pd.Series(["2024-11", "2024-02", "2023-12", "2024-01"])
    key = order_key(scrambled)
    assert list(scrambled[key.argsort(kind="mergesort")]) == [
        "2023-12", "2024-01", "2024-02", "2024-11"]


def test_order_column_picks_the_axis_and_ignores_the_identifier():
    df = pd.DataFrame({"row_id": np.arange(N), "price": np.arange(N) * 1.5,
                       "as_of": DAYS.astype(str)})
    best = order_column(df)
    assert best is not None and best["column"] == "as_of"
    assert order_column(df, exclude=["as_of"]) is None
    assert order_column(pd.DataFrame({"row_id": np.arange(N)})) is None


def test_the_profiler_types_a_string_date_column_as_datetime():
    """Both leakage screens key on this field. A CSV time column is a STRING, so
    typing it by dtype alone meant a file ordered by `month` produced zero
    temporal advisories."""
    assert DataEngine._infer_column_type(pd.Series(DAYS.astype(str))) == "datetime"
    assert DataEngine._infer_column_type(pd.Series(DAYS.to_period("M").astype(str))) == "datetime"
    assert DataEngine._infer_column_type(pd.Series(["a", "b", "c"] * 50)) == "categorical"


def test_the_three_ordered_modules_detect_their_own_axis():
    """`order_by=None` / `order_col=None` used to mean "assume the rows arrive
    in time order" -- a promise about the file that nothing checked. All three
    now call the ONE canonical detector, so a shuffled monthly file is sorted
    rather than analysed as given."""
    from app.engines import leadlag as _ll
    from app.engines import timeseries as _ts
    from app.engines import walkforward as _wf

    rng = np.random.default_rng(90210)
    n = 300
    x = rng.normal(size=n)
    frame = pd.DataFrame({
        "month": pd.period_range("2000-01", periods=n, freq="M").astype(str),
        "x": x,
        "y": 0.8 * x + rng.normal(size=n),
    }).sample(frac=1, random_state=1).reset_index(drop=True)

    res = _ts.analyse(frame, "x", "y")
    assert res["order_by"] == "month"
    assert res["order_kind"] == "detected:period(month)"

    res = _ll.analyse(frame, "x", "y")
    assert (res["precedence"]["diagnostics"]["order_kind"]) == "detected:period(month)"

    res = _wf.walk_forward(frame, target="y", features=["x"])
    assert res["assumptions"]["order_column"] == "month"
    assert res["assumptions"]["order_kind"] == "detected:period(month)"

    # A frame with no axis still says so rather than inventing one.
    bare = _wf.walk_forward(frame.drop(columns=["month"]), target="y", features=["x"])
    assert bare["assumptions"]["order_kind"] == "assumed_row_order"


# ---------------------------------------------------------------------------
# INCIDENTAL INTEGER COLUMNS. Two independent reviewers found live cases where
# an ordinary measurement became "the time axis": `order_id 1801..2200` -> a
# monotone `period/year`, so TimeSeriesSplit was keyed on an invoice number,
# and ANY sorted integer in [3e8, 4e9] -> `epoch_seconds`, so revenue in cents,
# byte counts, a population or `user_id 1_500_000_000` became the clock and the
# real numeric feature was dropped as "the time axis". A file exported sorted by
# its primary key is the ORDINARY case.
#
# Measured through `test_hypothesis` before the rule, on pure cross-sections
# with no time dimension at all (200 trials each, n=300):
#
#   column           -> timeseries   false time_points   power (true beta=0.3)
#   order_id 1801..     100.0%           100.0%              100.0%
#   year_built          100.0%           100.0%               98.0%
#   user_id             100.0%           100.0%              100.0%
#   revenue_cents       100.0%           100.0%              100.0%
#   population          100.0%           100.0%              100.0%
#   sqft (corr. w/ x)   100.0%           100.0%                7.0%   <- 93% refused
#
# After: 0.0% on every row, and size/power byte-identical to the same frame with
# the column removed. ONE test per spelling is how this class survived, so this
# parametrises over the whole family.
_N = 400
_RNG = np.random.default_rng(7)


def _incidental() -> dict[str, object]:
    return {
        "order_id_1801_2200": np.arange(1801, 1801 + _N),
        "zcode_monotone_1800": np.arange(1800, 1800 + _N),
        "sqft_in_year_window": _RNG.integers(1800, 2201, _N),
        "sqft_sorted": np.sort(_RNG.integers(1800, 2201, _N)),
        "engine_cc": _RNG.integers(1800, 2201, _N),
        "year_built_shuffled": _RNG.integers(1900, 2021, _N),
        "year_in_the_future": np.repeat(np.arange(2100, 2120), 20),
        "user_id_1_5e9": np.arange(1_500_000_000, 1_500_000_000 + _N),
        "revenue_cents_sorted": np.sort(_RNG.integers(int(3e8), int(4e9), _N)),
        "revenue_cents_shuffled": _RNG.integers(int(3e8), int(4e9), _N),
        "bytes_transferred": np.sort(_RNG.integers(int(4e8), int(5e8), _N)),
        "population": np.sort(_RNG.integers(320_000_000, 330_000_000, _N)),
        "amount_in_millis": np.sort(_RNG.integers(int(3e11), int(4e11), _N)),
        "primary_key_with_gaps": np.sort(
            _RNG.choice(np.arange(int(3e8), int(3e8) + 50_000), _N, replace=False)),
    }


@pytest.mark.parametrize("name", sorted(_incidental()))
def test_an_incidental_integer_column_is_not_a_clock(name):
    assert order_kind(pd.Series(_incidental()[name], name=name)) is None, (
        f"{name!r} is an ordinary measurement or identifier and was read as a time axis")


@pytest.mark.parametrize("name", sorted(_incidental()))
def test_an_incidental_integer_column_does_not_win_the_frame(name):
    """Through `order_column`, which is what every consumer actually calls."""
    df = pd.DataFrame({"x": np.arange(_N) * 1.0, name: _incidental()[name],
                       "y": np.arange(_N) * 2.0})
    assert order_column(df, exclude=["x", "y"]) is None


def test_a_year_must_repeat_and_an_id_does_not():
    """THE rule, stated: a year is a PERIOD that many rows share."""
    panel = pd.Series(np.repeat(np.arange(2000, 2020), 20), name="year")
    ids = pd.Series(np.arange(2000, 2000 + 20), name="year")   # same window, one per row
    assert order_kind(panel) is not None
    assert order_kind(ids) is None


def test_an_epoch_column_must_tick_in_calendar_units():
    """Daily/hourly epochs step by a multiple of a minute even with gaps; a
    sorted id steps by one and a sorted money column by nothing in particular."""
    days = pd.date_range("2022-01-01", periods=_N, freq="D")
    business = pd.date_range("2022-01-03", periods=_N, freq="B")
    assert order_kind(pd.Series([int(d.timestamp()) for d in days])) is not None
    assert order_kind(pd.Series([int(d.timestamp()) for d in business])) is not None
    assert order_kind(pd.Series([int(d.timestamp()) * 1000 for d in days])) is not None
    assert order_kind(pd.Series(np.arange(1_500_000_000, 1_500_000_000 + _N))) is None


def test_a_cross_section_with_a_fake_clock_takes_the_cross_sectional_route():
    """The consequence, measured where it lands: `timeseries.analyse` on a pure
    cross-section used to detect an axis, sort by it and stamp `order_by`."""
    from app.engines import timeseries as _ts

    rng = np.random.default_rng(4)
    n = 300
    x = rng.normal(size=n)
    df = pd.DataFrame({"bedrooms": rng.integers(1, 6, n),
                       "sqft": (2000 + 30 * x).round().astype(int),
                       "user_id": np.arange(1_500_000_000, 1_500_000_000 + n),
                       "x": x, "price": 3 * x + rng.normal(size=n)})
    res = _ts.analyse(df, "x", "price")
    assert res["order_by"] is None
    assert res["order_kind"] == "assumed_row_order"


# ---------------------------------------------------------------------------
# PERIOD NOTATION. Every pattern in `_order_patterns` was year-first, so
# `2020 Q1` and `2020-Q1` parsed and `Q1 2020` -- the ordinary written form --
# returned None. A downstream wrapper was blamed for a value the canonical
# detector never produced. The sub-period sits on either side of the year, so
# both orders are tested, not one spelling of one of them.
_PERIOD_FORMS = {
    "Q1 2020": [f"Q{q} {y}" for y in range(2015, 2025) for q in (1, 2, 3, 4)],
    "2020 Q1": [f"{y} Q{q}" for y in range(2015, 2025) for q in (1, 2, 3, 4)],
    "2020Q1": [f"{y}Q{q}" for y in range(2015, 2025) for q in (1, 2, 3, 4)],
    "Q1-2020": [f"Q{q}-{y}" for y in range(2015, 2025) for q in (1, 2, 3, 4)],
    "2020-Q1": [f"{y}-Q{q}" for y in range(2015, 2025) for q in (1, 2, 3, 4)],
    "FY2020Q1": [f"FY{y}Q{q}" for y in range(2015, 2025) for q in (1, 2, 3, 4)],
    "2020-03": [f"{y}-{m:02d}" for y in range(2018, 2024) for m in range(1, 13)],
    "03-2020": [f"{m:02d}-{y}" for y in range(2018, 2024) for m in range(1, 13)],
    "H1 2020": [f"H{h} {y}" for y in range(2000, 2024) for h in (1, 2)],
    "2020 H1": [f"{y} H{h}" for y in range(2000, 2024) for h in (1, 2)],
    "W01 2020": [f"W{w:02d} {y}" for y in range(2018, 2024) for w in range(1, 53)],
    "2020-W01": [f"{y}-W{w:02d}" for y in range(2018, 2024) for w in range(1, 53)],
    "FY2020": [f"FY{y}" for y in range(1990, 2021)],
}


@pytest.mark.parametrize("form", sorted(_PERIOD_FORMS))
def test_every_spelling_of_a_period_label_parses(form):
    info = order_kind(pd.Series(_PERIOD_FORMS[form]))
    assert info is not None, f"{form!r} is a period label and was not detected"
    assert info["kind"] == "period"
    assert info["monotone_frac"] == pytest.approx(1.0)


def test_a_quarter_first_label_sorts_by_time_not_by_text():
    scrambled = pd.Series(["Q4 2020", "Q1 2020", "Q1 2019", "Q3 2019"])
    key = order_key(scrambled)
    assert list(scrambled[key.argsort(kind="mergesort")]) == [
        "Q1 2019", "Q3 2019", "Q1 2020", "Q4 2020"]

