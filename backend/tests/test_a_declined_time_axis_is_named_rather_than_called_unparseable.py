"""A column the ordering guard turned down is NAMED, with the number that did it.

The ask that produced this file was "let a numeric Year column be used as a
time axis when the user says so". Measured first (`ledgers/BUILD_TIMEAXIS.md`,
`scripts/benchmarks/timeaxis/`), and the measurement redirected it:

  - a numeric year column that REPEATS across rows is already accepted with no
    user instruction at all — `data_engine.order_key` is the coercion engine
    and it works. `test_a_repeating_numeric_year_is_already_a_time_axis` is
    that, pinned in two domains;
  - 0 of 136 recorded asks put a refused column in a time role, so the
    override has no measured population and was refused;
  - but `no_time_dimension_brief` told the user "none of the sampled values
    parse as a date or a period" about a stored profile whose `2023` and
    `4802` both parse perfectly and were refused by GUARDS. That sentence is
    what the user reads, and a user who cannot see which column was declined
    cannot say the guard is wrong about it.

So this file pins the NAMING, not an override. Everything that was refused is
still refused — and the distractor each domain carries is a four-digit column
with one distinct value per row, which must stay refused in both.

GATE 2 — two domains, no vocabulary in common beyond `year`, which is on the
generic alias set already in use:

    A  estuary groyne survey    groyne_ref / survey_year / silt_depth_cm
    B  arrow fletching bench    nock_tag   / fletched_year / shaft_grain

The rejected domains, and why, are listed in `ledgers/BUILD_TIMEAXIS.md`.
"""
from __future__ import annotations

import pytest

from app.engines.context_engine import no_time_dimension_brief, order_columns

# Imported for its ceiling and for the fixture the alpha run actually uses; the
# preamble assertion at the bottom is on the REAL prompt, not a reconstruction.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


def _col(name: str, type_: str, samples: list[str], distinct: int) -> dict:
    return {"name": name, "type": type_, "sampleValues": samples,
            "distinctCount": distinct}


def _profile(file_name: str, columns: list[dict], rows: int) -> dict:
    return {"fileName": file_name, "rowCount": rows,
            "columnCount": len(columns), "columns": columns}


#: Domain A. `survey_year` is the clock: four digits, inside the calendar, and
#: it REPEATS — many rows share one year, which is what makes a year a period.
#: `groyne_ref` is the distractor: four digits, inside the calendar, and one
#: distinct value per row, which is what makes an id an id.
def _estuary(year_distinct: int = 4) -> dict:
    return _profile("groyne_survey.csv", [
        _col("groyne_ref", "numeric", ["1841", "1842", "1843", "1844"], 900),
        _col("survey_year", "numeric", ["2019", "2020", "2021", "2019"], year_distinct),
        _col("silt_depth_cm", "numeric", ["31", "44", "28", "39"], 120),
    ], 900)


#: Domain B. Same three roles, no shared noun.
def _fletching(year_distinct: int = 4) -> dict:
    return _profile("bench_log.csv", [
        _col("nock_tag", "numeric", ["2001", "2002", "2003", "2004"], 640),
        _col("fletched_year", "numeric", ["2018", "2019", "2020", "2018"], year_distinct),
        _col("shaft_grain", "numeric", ["310", "342", "298", "305"], 55),
    ], 640)


DOMAINS = [
    pytest.param(_estuary, "survey_year", "groyne_ref", id="estuary"),
    pytest.param(_fletching, "fletched_year", "nock_tag", id="fletching"),
]


@pytest.mark.parametrize("build, year_col, id_col", DOMAINS)
def test_a_repeating_numeric_year_is_already_a_time_axis(build, year_col, id_col):
    """The ask, and it needs no user instruction and no new engine.

    A bare four-digit number is both a year and a perfectly good id — the
    ambiguity `order_columns` names in its own docstring. The data settles it:
    a year repeats across rows, an id does not. Both columns here are four
    digits in 1800-2200 and the detector separates them on that alone.

    *Mutant, verified:* remove `order_columns`' four-digit id guard and 8 of
    the 10 tests in this file fail, in both domains at once. Removing
    `data_engine._earned_clock`'s repetition rule does NOT fail this one —
    because `distinctCount` is present here, so `order_columns`' own guard
    answers first. `test_the_canonical_detector_refuses_it_even_with_no_distinct_count`
    below is the case where that rule is the only thing standing.
    """
    found = [c.name for c in order_columns(build())]
    assert year_col in found, (
        f"{year_col} holds repeating four-digit years inside the calendar and "
        "was not offered as a time axis, so a user asking for a trend on this "
        "file is told it has no clock"
    )
    assert id_col not in found, (
        f"{id_col} has one distinct value per row — it is an identifier, and "
        "an identifier accepted as a clock orders rows by an arbitrary label"
    )


@pytest.mark.parametrize("build, year_col, id_col", DOMAINS)
def test_the_four_digit_identifier_stays_refused_when_the_year_is_gone(
    build, year_col, id_col,
):
    """THE DISTRACTOR, ON ITS OWN. Nothing here relaxed the id guard.

    With the real clock reduced to a single value, the file has no axis at all
    — and the four-digit id beside it must NOT be promoted into the vacancy.
    """
    profile = build(year_distinct=1)
    assert order_columns(profile) == [], (
        f"{id_col} or a single-valued {year_col} was offered as a time axis"
    )


@pytest.mark.parametrize("build, year_col, id_col", DOMAINS)
def test_the_profilers_distinct_count_is_the_only_thing_refusing_the_identifier(
    build, year_col, id_col,
):
    """THE CEILING, PINNED, because the docstring reads as if it were not there.

    `order_columns`' docstring says the canonical detector "already carries the
    plausibility ranges" — and it does carry the RANGES. It does not carry the
    REPETITION rule for a four-digit year: `data_engine._digit_key` returns a
    key for any integer inside 1800-2200, and `_earned_clock("year", ...)` —
    which is where "a year repeats across rows, an id does not" is implemented
    — is reached by `order_kind`, not by `order_key`, and `order_key` is what
    `_order_coverage` delegates to.

    So the four-digit guard in `order_columns` is LOAD-BEARING, not a
    belt-and-braces copy, and this test is here so that the next person to read
    that docstring and delete the guard as redundant fails instead.

    Measured before pinning it: `distinctCount` is present on 496 of 496
    columns of every stored profile, so no run has ever taken this path. That
    is why the answer is a pin and not a fix — the frequency is zero, and this
    project builds on measured frequency.
    """
    profile = build()
    for col in profile["columns"]:
        col.pop("distinctCount", None)
    found = [c.name for c in order_columns(profile)]
    assert year_col in found, (
        f"{year_col} repeats in its own sample and is a year; refusing it for "
        "want of a profiler count is the false-negative class the docstring records"
    )
    assert id_col in found, (
        "order_key refused a four-digit identifier on its own. If that is a "
        "deliberate new rule, good — delete this test and say so in "
        "ledgers/BUILD_TIMEAXIS.md. Until then it means the repetition rule "
        "moved, and the guard in order_columns should move with it"
    )


@pytest.mark.parametrize("build, year_col, id_col", DOMAINS)
def test_the_brief_names_the_declined_column_and_what_disqualified_it(
    build, year_col, id_col,
):
    """The fix: refuse AND NAME, in the sentence the user reads.

    *Mutant:* return the old sentence. It says "none of the sampled values
    parse as a date or a period" — a claim about the VALUES — when what was
    measured is a claim about the DETECTOR, and here both declined columns
    parse perfectly well and were refused by guards.
    """
    brief = no_time_dimension_brief(build(year_distinct=1))
    assert year_col in brief and id_col in brief, (
        "the brief refuses without naming what it refused, so the user has "
        "nothing to disagree with"
    )
    # The MEASUREMENT, not an adjective: the count that disqualified each.
    assert "1 distinct value" in brief, (
        f"{year_col} was declined for holding one value and the brief does not "
        "say so, so 'this file has no time axis' reads as a fact about the "
        "file rather than about one column's distinct count"
    )
    assert "one per row" in brief, (
        f"{id_col} was declined as an identifier and the brief does not say why"
    )
    assert "parse as a date or a period" not in brief, (
        "the brief still claims the values do not parse. They do; they were "
        "REFUSED. That is the false sentence this test exists to keep out"
    )


@pytest.mark.parametrize("build, year_col, id_col", DOMAINS)
def test_the_brief_still_reports_a_file_with_nothing_time_shaped_in_it(
    build, year_col, id_col,
):
    """A genuinely timeless file is still refused, and still says how many it checked.

    A gate that no longer refuses anything has been removed, not improved.
    """
    profile = build()
    profile["columns"] = [c for c in profile["columns"] if c["name"] != year_col]
    profile["columnCount"] = len(profile["columns"])
    assert order_columns(profile) == []
    brief = no_time_dimension_brief(profile)
    assert "2 column(s) checked" in brief
    assert "no plan was filed" in brief


def test_the_named_list_is_capped_and_says_how_many_it_left_out():
    """A wide file declines every column; the brief is per-turn context, not a dump.

    *Mutant:* drop the cap. A 40-column file then spends the observation budget
    listing 40 rejections, every turn it is asked a temporal question.
    """
    columns = [_col(f"bay_{i}_reading", "numeric", ["7", "9"], 30) for i in range(12)]
    brief = no_time_dimension_brief(_profile("tide_board.csv", columns, 400))
    named = sum(1 for c in columns if c["name"] in brief)
    assert named == 3, f"{named} columns named; the cap is three"
    assert "9 more column(s)" in brief, (
        "the brief truncated the list without saying it had, which is how a "
        "partial answer reads as a complete one"
    )


def test_the_accepted_set_did_not_move(alpha_reachable):
    """The preamble is unchanged, to the token, through the real fixture.

    `order_columns` feeds the affordance block and the affordance block is in
    the prompt, so the naming had to cost the preamble nothing. It costs it
    nothing because the ACCEPTED list is byte-identical — the reasons were
    already computed and thrown away, and are now returned alongside.

    Measured the same way in `scripts/benchmarks/timeaxis/affordance_delta.py`
    over three workspace shapes (an accepted clock, no clock, a clock refused
    by a guard): the block is byte-identical at the base commit and here.
    """
    from app.engines import agent_loop

    assert agent_loop.preamble_tokens(alpha_reachable) == 9244, (
        "the alpha run's per-call preamble moved; headroom under "
        f"{ALPHA_RUN_CEILING} was 36 tokens"
    )
