"""The dataset's nature is decided ONCE, carries its evidence, and is the same
answer every consumer gets.

Each test here names the defect it exists to catch. The two that matter most:
`test_an_unreadable_file_is_unread_never_cross_sectional` (a file nobody could
open must not produce a verdict about its rows) and
`test_protected_and_leakage_are_the_existing_engines_own_answers` (the nature
ORCHESTRATES `ethics.screen_columns` and `verification_engine.screen_leakage`;
a second implementation of either would pass a "is it non-empty" assertion and
is caught only by comparing values against the engines themselves).
"""
import csv
from datetime import date, timedelta

import pytest

from app.engines import dataset_nature as dn


def test_sidecar_revision_invalidates_cached_target(tmp_path):
    source = tmp_path / "measurements.data"
    source.write_text(
        "1001,A,1,2,3,4,5,6\n1002,B,2,3,4,5,6,7\n1003,A,3,4,5,6,7,8\n"
    )
    sidecar = source.with_suffix(".names")
    sidecar.write_text("Number of attributes: 8\n1) ID number\n2) Diagnosis\n- predicting field 2\n")
    first = dn.describe(source)
    assert first.target == "column_2"

    sidecar.write_text("Number of attributes: 8\n1) ID number\n2) Diagnosis\n- predicting field 3\n")
    second = dn.describe(source)
    assert second.target != "column_2"


def _write(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return path


@pytest.fixture()
def rich_csv(tmp_path):
    """One file carrying every fact the nature reports: an order column, a
    protected attribute, two leakage suspects and two stratifiers."""
    start = date(2024, 1, 1)
    rows = [
        [
            (start + timedelta(days=i)).isoformat(),
            ["north", "south", "east", "west"][i % 4],
            ["male", "female"][i % 2],
            i + 1,          # row_id: a contiguous 1..n run
            7,              # constant_col
            i % 3 == 0,     # churn
        ]
        for i in range(100)
    ]
    return _write(
        tmp_path / "sales.csv",
        ["order_date", "region", "gender", "row_id", "constant_col", "churn"],
        rows,
    )


@pytest.fixture()
def flat_csv(tmp_path):
    """No column in here orders anything in time."""
    rows = [[["starter", "pro", "max"][i % 3], 10.5 + i, (i % 7) + 1] for i in range(90)]
    return _write(tmp_path / "plans.csv", ["tier", "revenue", "seats"], rows)


def test_a_date_column_makes_the_dataset_temporal_and_names_the_column(rich_csv):
    nature = dn.describe(rich_csv)

    assert nature.ordering == dn.TEMPORAL
    assert nature.is_temporal
    # NAMES it. A consumer refusing a level regression has to be able to say
    # which column made these rows temporal; `is_temporal: True` cannot.
    assert nature.order_column == "order_date"
    assert "order_date" in nature.order_reason
    assert nature.order_detail["n_periods"] == 100


def test_a_dataset_with_no_time_column_is_cross_sectional_and_says_what_was_checked(flat_csv):
    """Not `temporal: False` with nothing behind it.

    The sentence this replaces asserted "every column is a single static
    snapshot per row" — a claim about the user's data that nothing had measured.
    """
    nature = dn.describe(flat_csv)

    assert nature.ordering == dn.CROSS_SECTIONAL
    assert nature.order_column is None
    # It reports what was CHECKED, by name, and says so is not a claim about
    # anything else in the rows.
    for column in ("tier", "revenue", "seats"):
        assert column in nature.order_reason
    # The COUNT of what was checked, not the detector's name. `"order_column" in
    # reason` was satisfied by the literal "data_engine.order_column" inside the
    # sentence's own explanation of itself — it fired on the prose, never on a
    # measurement, and passed for a reason that had checked nothing.
    assert "all 3 column(s)" in nature.order_reason
    # Nothing to be complete or incomplete about — and that is a third value,
    # not False.
    assert nature.order_complete is None


def test_duplicate_timestamps_are_an_incomplete_ordering(tmp_path):
    """A panel is not a series.

    Five rows share every date here. Sorting by that column leaves an arbitrary
    order inside each day, and a series method would average rows it was never
    told were siblings — which is precisely what a clean `is_temporal: True`
    invites.
    """
    start = date(2024, 1, 1)
    rows = [[(start + timedelta(days=i // 5)).isoformat(), i] for i in range(100)]
    path = _write(tmp_path / "panel.csv", ["order_date", "revenue"], rows)

    nature = dn.describe(path)

    assert nature.ordering == dn.TEMPORAL
    assert nature.order_complete is False
    assert "INCOMPLETE" in nature.order_completeness_reason
    assert "order_date" in nature.order_completeness_reason
    assert "PANEL" in nature.order_completeness_reason

    # And the clean case really does come back clean, or the assertion above is
    # satisfied by every input and proves nothing.
    clean = _write(
        tmp_path / "series.csv",
        ["order_date", "revenue"],
        [[(start + timedelta(days=i)).isoformat(), i] for i in range(100)],
    )
    assert dn.describe(clean).order_complete is True


def test_an_unreadable_file_is_unread_never_cross_sectional(tmp_path):
    """"Nothing was measured" and "these rows hold no time axis" are different
    facts, and a consumer that cannot tell them apart will state the second one
    about a file nobody opened."""
    missing = dn.describe(tmp_path / "not-here.csv")
    assert missing.ordering == dn.UNREAD
    assert not missing.was_read
    assert missing.is_temporal is False and missing.ordering != dn.CROSS_SECTIONAL
    # Absent, not empty: an empty tuple would say "screened, nothing found".
    assert missing.protected is None
    assert missing.leakage is None
    assert missing.grouping is None
    assert missing.sha256 is None
    assert "NOT MEASURED" in missing.as_prompt_block()

    garbage = tmp_path / "broken.parquet"
    garbage.write_bytes(b"\x00\x01not a parquet file at all\x02")
    unreadable = dn.describe(garbage)
    assert unreadable.ordering == dn.UNREAD
    assert unreadable.protected is None


def test_a_rewrite_that_preserves_mtime_and_size_is_still_different_bytes(tmp_path):
    """THE stale-nature path, in the only shape that can actually reach it.

    A content-keyed cache can be fooled exactly once: by a rewrite that changes
    neither st_size nor st_mtime_ns. Every mtime-preserving copy makes one —
    robocopy /COPY:T, cp -p, rsync -t, an rclone/S3 sync, a restore from backup
    — and an exFAT mount's 2-second mtime granularity makes one by accident. So
    that is the case the test writes: the same header, the same 60 rows, ten
    characters of junk where each ten-character ISO date was, and the original
    mtime put back.

    Its predecessor rewrote 60 dated rows as 60 two-letter rows, changing BOTH
    size and mtime — which the digest memo missed on anyway, so it passed with
    the sha deleted from the cache key entirely and proved nothing about it.
    """
    import os

    from app.engines.data_engine import sha256_file

    path = tmp_path / "swapped.csv"
    start = date(2024, 1, 1)
    _write(path, ["order_date", "revenue"],
           [[(start + timedelta(days=i)).isoformat(), i] for i in range(60)])
    before = path.stat()
    first = dn.describe(path)
    assert first.ordering == dn.TEMPORAL and first.order_column == "order_date"

    _write(path, ["order_date", "revenue"], [["a" * 10, i] for i in range(60)])
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns), (
        "the rewrite has to be invisible to (mtime, size) or this test proves nothing"
    )

    second = dn.describe(path)
    assert second.ordering == dn.CROSS_SECTIONAL
    # And the digest it reports is the file's own, not the predecessor's. A
    # stale nature is bad; a stale nature carrying a digest that certifies it is
    # the lie with provenance the module docstring exists to forbid.
    assert second.sha256 == sha256_file(path) != first.sha256


def test_unchanged_bytes_are_served_from_the_cache(rich_csv):
    """The other half: `describe` costs ~48s on a real file, so a repeat call on
    unchanged bytes must not pay it twice."""
    dn.describe(rich_csv)
    hits = dn._nature_cached.cache_info().hits
    dn.describe(rich_csv)
    assert dn._nature_cached.cache_info().hits == hits + 1


@pytest.mark.parametrize("fixture", ["rich_csv", "flat_csv"])
def test_every_reason_names_a_column_or_counts_what_was_checked(fixture, request):
    """A reason a consumer cannot attribute cannot become a sentence the user can
    act on (house rule 6).

    RUN ON BOTH FIXTURES. Parametrised on `rich_csv` alone this asserted a
    universal property on the only file that satisfied it: on `flat_csv` — the
    cross-sectional shape most uploads have — `order_completeness_reason` and
    `protected_reason` name no column at all, because the answer is "none" and
    there is no column to name. So the property actually enforced is: name the
    column, or say how many were looked at. A bare "not judged" is
    indistinguishable from "not looked at" and is what this forbids.
    """
    path = request.getfixturevalue(fixture)
    nature = dn.describe(path)
    with open(path, newline="", encoding="utf-8") as fh:
        columns = next(csv.reader(fh))
    count = f"{len(columns)} column(s)"

    reasons = {
        "order_reason": nature.order_reason,
        "order_completeness_reason": nature.order_completeness_reason,
        "target_reason": nature.target_reason,
        "protected_reason": nature.protected_reason,
        "leakage_reason": nature.leakage_reason,
        "grouping_reason": nature.grouping_reason,
    }
    for field, reason in reasons.items():
        assert reason and not reason.isspace(), f"{field} carries no reason"
        named = {c for c in columns if c in reason}
        assert named or count in reason, (
            f"{field} neither names a column of the file nor says how many were "
            f"checked: {reason!r}"
        )


def test_protected_and_leakage_are_the_existing_engines_own_answers(rich_csv):
    """NON-VACUITY. Compared BY VALUE against calling the engines directly, so a
    second implementation inside `dataset_nature` cannot quietly pass.

    Asserting only that the lists are non-empty would be satisfied by any
    home-grown screen, which is the duplicate-fact defect this module exists to
    avoid."""
    from app.engines.data_engine import DataEngine
    from app.engines.ethics import screen_columns
    from app.engines.verification_engine import _read_sample, screen_leakage

    nature = dn.describe(rich_csv)
    profile = DataEngine.profile_file(rich_csv).model_dump()

    expected_protected = [c.to_dict() for c in screen_columns(profile).protected]
    expected_leakage = screen_leakage(
        profile, frame=_read_sample(rich_csv), target=profile.get("targetCandidate")
    )

    assert expected_protected, "fixture no longer carries a protected column"
    assert expected_leakage["quarantined_columns"], "fixture no longer carries a leak"

    assert list(nature.protected) == expected_protected
    assert nature.leakage == expected_leakage
    # And the target the leakage screen was pointed at is the profiler's, not a
    # second guess: screening against a different target changes the flags.
    assert nature.target == profile.get("targetCandidate") == "churn"
    assert "row_id" in nature.quarantined_columns


def test_grouping_candidates_are_ones_multivariate_would_accept(rich_csv):
    """A control that would be refused for having too-small strata must not be
    offered (house rule 6)."""
    from app.engines.multivariate import MIN_STRATUM_ROWS

    nature = dn.describe(rich_csv)
    named = {g["column"] for g in nature.grouping}

    assert {"region", "gender"} <= named
    # `row_id` has 100 levels of one row each: every stratum would be refused.
    assert "row_id" not in named
    assert "constant_col" not in named  # one level cannot reverse anything
    assert all(g["usableLevels"] >= 2 for g in nature.grouping)
    assert str(MIN_STRATUM_ROWS) in nature.grouping_reason


def test_order_for_refuses_the_axis_when_it_is_the_thing_under_test(rich_csv):
    """One place decides this, so `test_hypothesis` and `test_precedence` stop
    each deciding it in their own branch — and the refusal arrives with the
    sentence it needs."""
    nature = dn.describe(rich_csv)

    column, why = nature.order_for(exclude=["region", "churn"])
    assert column == "order_date" and "order_date" in why

    column, why = nature.order_for(exclude=["order_date", "churn"])
    assert column is None
    assert "order_date" in why and "under test" in why


def test_the_context_block_states_the_ordering_before_the_model_picks_a_test(rich_csv):
    """A refusal the agent could have avoided is a wasted turn. The constraint is
    in the prompt, with the column that caused it and the tool that handles it."""
    from app.engines.context_engine import render_dataset
    from app.engines.data_engine import DataEngine

    profile = DataEngine.profile_file(rich_csv).model_dump()
    block = render_dataset(profile, nature=dn.describe(rich_csv))

    assert "DATASET NATURE" in block
    assert "order_date" in block
    assert "TEMPORAL" in block
    assert dn.TEMPORAL_GUIDANCE in block
    # ONE target line, not two. It shipped twice — the stored profile's answer
    # and the nature's, six lines apart, computed from different bytes.
    assert block.count("Target candidate:") == 1
    # And protected attributes are not restated here at all: `ethics.Screening`
    # renders them into the same prompt, and the two counted different sets.
    assert "Protected attributes:" not in block
    # The profile-level answer STAYS. It is the one api/projects.py's refusal
    # gate and affordances.py act on; suppressing it left the prompt carrying
    # the answer nobody acts on, which is worse than carrying both.
    assert "Time/order columns: order_date" in block
    assert "these two disagree" not in block  # they agree on this file


def test_render_dataset_never_reads_the_file_itself(rich_csv, monkeypatch):
    """THE BLOCKER. `render_dataset` runs on the asyncio event loop — inside
    `async def chat` before its first await, and again inside `build_context`'s
    eviction loop — so it must be a pure formatter of the dict it is handed.

    Deriving the nature from `profile['filePath']` put a sha256, a 200k-row
    sample read, a whole-file profile, an order detection and a leakage screen
    on the loop: 48.32s measured on a 12.6 MB CSV, stalling /health, every other
    project's chat and the SSE stream that makes a running agent look alive.
    """
    from app.engines import context_engine
    from app.engines.data_engine import DataEngine

    profile = DataEngine.profile_file(rich_csv).model_dump()
    assert profile["filePath"], "the profile must carry a path or nothing is proven"

    def _forbidden(*a, **k):
        raise AssertionError("render_dataset opened the dataset file")

    monkeypatch.setattr(dn, "describe", _forbidden)
    monkeypatch.setattr(dn, "describe_quietly", _forbidden)
    monkeypatch.setattr(DataEngine, "profile_file", classmethod(_forbidden))

    block = context_engine.render_dataset(profile)

    # No nature was supplied, so none is rendered — and the profile-level
    # ordering answer is there either way.
    assert "DATASET NATURE" not in block
    assert "Time/order columns: order_date" in block


def test_a_daily_snapshot_is_cross_sectional_to_BOTH_ordering_detectors(tmp_path):
    """The prompt and the refusal gate answer this question separately, so they
    have to answer it the same way.

    `report_date` here holds one value for all 200 rows — a daily extract
    stamped with its own extraction date, which is what most scheduled exports
    look like. `data_engine.order_kind` refuses it (one distinct value places
    every row at the same instant), but `context_engine.order_columns` saw the
    profiler's `date` dtype and said yes — and THAT is the answer
    api/projects.py's no-time-dimension gate and affordances.py read. The turn
    printed "CROSS_SECTIONAL - no column orders these rows" and staged a
    forecast plan off the same profile.
    """
    from app.engines.context_engine import order_columns, render_dataset
    from app.engines.data_engine import DataEngine

    path = _write(
        tmp_path / "snapshot.csv",
        ["report_date", "region", "revenue"],
        [["2024-01-01", ["north", "south"][i % 2], 10.0 + i] for i in range(200)],
    )
    profile = DataEngine.profile_file(path).model_dump()
    nature = dn.describe(path)

    assert nature.ordering == dn.CROSS_SECTIONAL
    assert [str(c.get("name")) for c in profile["columns"]][0] == "report_date"
    assert order_columns(profile) == [], "the gate still thinks this file has a clock"
    assert "these two disagree" not in render_dataset(profile, nature=nature)


def test_when_the_two_detectors_do_disagree_the_prompt_says_so(tmp_path):
    """They read different inputs — sampled profile values against the whole
    file — so they can still differ, and the model must not be left to notice.

    Two rows: `order_kind` wants three values before it will call anything a
    clock, `order_columns` parses what it is given. The prompt therefore carries
    both answers, and one line saying which of them the harness will act on.
    """
    from app.engines.context_engine import order_columns, render_dataset
    from app.engines.data_engine import DataEngine

    path = _write(tmp_path / "tiny.csv", ["order_date", "revenue"],
                  [["2024-01-01", 1], ["2024-01-02", 2]])
    profile = DataEngine.profile_file(path).model_dump()
    nature = dn.describe(path)

    assert nature.ordering == dn.CROSS_SECTIONAL
    assert [o.name for o in order_columns(profile)] == ["order_date"]

    block = render_dataset(profile, nature=nature)
    assert "these two disagree" in block
    assert "allowed through" in block  # what the gate will actually do


def test_the_temporal_guidance_names_tools_that_still_exist():
    """`assert TEMPORAL_GUIDANCE in block` compares a constant with itself; it
    catches the line going missing and nothing else.

    The guidance's content is a claim about the harness — that these two tools
    are the temporal path — and the way that claim goes wrong is a rename. Both
    copies are asserted here, so the day a tool is renamed the prompt stops
    telling the model to call a tool that no longer exists.
    """
    from app.engines import agent_loop, timeseries

    tools = agent_loop.ACTION_SCHEMA["properties"]["tool"]["enum"]
    for tool in ("test_hypothesis", "test_precedence"):
        assert tool in dn.TEMPORAL_GUIDANCE, f"the guidance no longer names {tool}"
        assert tool in tools, f"{tool} is named in the guidance but is not a loop tool"
    assert "timeseries.analyse" in dn.TEMPORAL_GUIDANCE
    assert callable(getattr(timeseries, "analyse", None))
