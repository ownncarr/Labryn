"""Two regressions the `parsed` gate shipped with, both measured on real files.

1. DIAGNOSTIC FLOOD. `_earned_clock` sits below every cache in the codebase, so
   its refusal printed once per column PER CALLER: `_infer_column_type`,
   `screen_leakage`, `order_column` and `context_engine.order_columns` all ask
   the same question of the same column, and only `dataset_nature` memoises the
   answer. A BLADE `reading` run printed the `page_id` refusal dozens of times.

2. AN UNNAMED REFUSAL. `context_engine._order_coverage` built its series out of
   a bare list of sampled values, so the refusal on that path read "order:
   column refused as a time axis" -- `reading`'s `img_width` sample of '1135'
   printed exactly that, attributable to nothing.

3. THE GATE OVER-FIRED. Refusing every parse whose century the text does not
   spell out took BLADE `fertility`'s three genuine MM/DD/YY date columns off
   the datetime type entirely, because a survey does not arrive in date order.
"""
import logging

import pandas as pd
import pytest

from app.engines.context_engine import _order_coverage
from app.engines.data_engine import _refused, order_column, order_kind

PAGE_IDS = ["1-1", "1-2", "2-1", "2-2", "3-1", "3-2"] * 40

# The real MM/DD/YY values from blade_bench/datasets/fertility/data.csv.
FERTILITY_DATES = [
    "03/12/12", "03/13/12", "03/14/12", "04/02/12", "03/15/12", "04/03/12",
    "03/16/12", "04/04/12", "03/19/12", "04/09/12", "03/20/12", "04/10/12",
]


def test_the_same_refusal_is_logged_once_however_many_times_it_is_asked(caplog):
    """THE FLOOD, reproduced: the identical question, asked by many callers."""
    with caplog.at_level(logging.WARNING, logger="labrynn.data_engine"):
        for _ in range(20):
            assert order_kind(pd.Series(PAGE_IDS, name="page_id")) is None
    lines = [r for r in caplog.records if "page_id" in r.getMessage()]
    assert len(lines) == 1, [r.getMessage() for r in lines]
    assert "'1-1'" in lines[0].getMessage()   # names the disqualifying value


def test_dedupe_does_not_hide_a_different_column(caplog):
    """NON-VACUITY. One line per verdict, not one line per process."""
    with caplog.at_level(logging.WARNING, logger="labrynn.data_engine"):
        order_column(pd.DataFrame({"page_id": PAGE_IDS, "sect_id": PAGE_IDS}))
    named = {c for c in ("page_id", "sect_id")
             if any(c in r.getMessage() for r in caplog.records)}
    assert named == {"page_id", "sect_id"}


def test_the_sampled_value_path_names_its_column_too(caplog):
    """`context_engine` asks about SAMPLED values; the refusal must attribute."""
    _refused.cache_clear()
    with caplog.at_level(logging.WARNING, logger="labrynn.data_engine"):
        assert _order_coverage(["1135", "1280", "1024", "1366", "1440"],
                               "img_width") == 0.0
    assert any("img_width" in r.getMessage() for r in caplog.records)
    assert not any("axis -- '1135'" in r.getMessage()
                   and " column " in r.getMessage() for r in caplog.records)


# --------------------------------------------------------------------------
# THE OVER-FIRE. A two-digit year is a year; only its century was supplied.
# --------------------------------------------------------------------------

def test_a_shuffled_two_digit_year_date_column_is_still_a_clock():
    found = order_kind(pd.Series(FERTILITY_DATES * 5, name="DateTesting"))
    assert found is not None
    assert found["monotone_frac"] < 0.95  # the row order did NOT corroborate it


def test_the_relaxation_does_not_reach_a_two_field_label():
    """'99-01' -> 1999-01-01: pandas supplied the DAY, not just the century."""
    assert order_kind(pd.Series(["99-01", "99-02", "98-03"] * 20)) is None


def test_the_relaxation_does_not_reach_a_future_century_guess():
    """'68-02' -> 2068 fails the future-year check the guess actually needs."""
    assert order_kind(pd.Series(["68-02", "68-03", "69-01", "70-02"] * 20)) is None


@pytest.mark.parametrize("values", [
    ["1:30", "2:45", "3:15", "12:26"],   # durations: no year in the text
    ["1-1", "2-1", "3-2"],               # page labels: year 1
])
def test_the_relaxation_does_not_reach_a_defaulted_date(values):
    assert order_kind(pd.Series(values * 20)) is None


def test_the_ethics_screen_path_names_its_column_too(caplog):
    """`ethics.screen_columns` asks `context_engine.time_coverage` about EVERY
    column of EVERY profile, and that path built its series from a bare list --
    so it produced most of the unattributable "order: column refused" lines."""
    from app.engines.context_engine import time_coverage

    _refused.cache_clear()
    with caplog.at_level(logging.WARNING, logger="labrynn.data_engine"):
        assert time_coverage(["1-1", "1-2", "2-1", "2-2", "3-1"], "page_id") == 0.0
    assert any("page_id" in r.getMessage() for r in caplog.records)
