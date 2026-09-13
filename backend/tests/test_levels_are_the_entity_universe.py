"""A categorical LEVEL that exists in the data may be named.

MEASURED, alpha 13B. The dataset's `app_channel` column holds exactly three
levels — branch, broker, web — and its first five rows are

    ['web', 'broker', 'web', 'web', 'web']

A correct answer about branch applications was refused with "no column named
'branch' exists in the attached dataset", and the run was filed UNCERTIFIED on
that single verdict. The profiler had computed `distinctCount = 3` and carried
five arbitrary samples instead of the three values.

This is the SECOND HALF of a bug whose first half was already fixed. The
comment in `add_profile` records that fix — "`enterprise` is not a hallucinated
column, it is a VALUE of plan_tier" — and it used `sampleValues`, which works
when the level happens to appear in the first five rows and fails when it does
not. Same shape as `inspect_rows` and the derived columns: one half closed, the
other left open until it cost a run.
"""
import pandas as pd
import pytest

from app.engines.data_engine import DataEngine, MAX_LEVELS
from app.engines.antihallucination import AntiHallucinationEngine, EvidenceLedger


def _profile(tmp_path, frame: pd.DataFrame):
    p = tmp_path / "d.csv"
    frame.to_csv(p, index=False)
    return DataEngine._profile_uncached(p)


def _ledger(profile):
    led = EvidenceLedger()
    led.add_profile(profile.model_dump())
    return led


def _entity_blocks(text, led):
    gate = AntiHallucinationEngine.check(text, led)
    return [v for v in gate.verdicts if v.blocks and v.claim.kind.value == "entity"]


# ----------------------------------------------------------------------
# THE REGRESSION
# ----------------------------------------------------------------------
def test_a_level_absent_from_the_first_five_rows_can_be_named(tmp_path):
    """THE 13B CASE, reproduced exactly: the level exists, and does not appear
    in the sample."""
    frame = pd.DataFrame({
        "app_channel": ["web", "broker", "web", "web", "web"] * 20 + ["branch"] * 10,
        "defaulted": [0, 1] * 55,
    })
    profile = _profile(tmp_path, frame)
    col = next(c for c in profile.columns if c.name == "app_channel")
    assert "branch" not in col.sampleValues, "the fixture no longer reproduces the bug"
    assert "branch" in col.levels

    assert not _entity_blocks(
        "Applications through `branch` default less often than `broker`.",
        _ledger(profile))


def test_an_invented_level_is_still_refused(tmp_path):
    """NON-VACUITY. If every backticked token were admitted, the gate would
    stop doing the job it exists for."""
    frame = pd.DataFrame({"app_channel": ["web", "broker", "branch"] * 10,
                          "defaulted": [0, 1, 0] * 10})
    assert _entity_blocks("The `kiosk` channel is worst.", _ledger(_profile(tmp_path, frame)))


# ----------------------------------------------------------------------
# THE PROFILE
# ----------------------------------------------------------------------
def test_levels_are_complete_not_sampled(tmp_path):
    frame = pd.DataFrame({"region": [f"R{i % 12}" for i in range(400)]})
    col = next(c for c in _profile(tmp_path, frame).columns if c.name == "region")
    assert sorted(col.levels) == sorted({f"R{i}" for i in range(12)})
    assert col.distinctCount == 12


def test_a_high_cardinality_column_carries_no_levels(tmp_path):
    """The cap is the point. An id column's levels are not a vocabulary, they
    are the dataset — and this profile is sent to the model."""
    frame = pd.DataFrame({"account_id": [f"A{i}" for i in range(MAX_LEVELS * 4)]})
    col = next(c for c in _profile(tmp_path, frame).columns if c.name == "account_id")
    assert col.levels == []


def test_the_cap_is_inclusive(tmp_path):
    frame = pd.DataFrame({"k": [f"v{i % MAX_LEVELS}" for i in range(MAX_LEVELS * 3)]})
    col = next(c for c in _profile(tmp_path, frame).columns if c.name == "k")
    assert len(col.levels) == MAX_LEVELS, "a column exactly at the cap lost its levels"


def test_numeric_columns_get_no_levels(tmp_path):
    """A numeric column's values are measurements, not a vocabulary."""
    frame = pd.DataFrame({"utilisation": [i / 100 for i in range(30)]})
    col = next(c for c in _profile(tmp_path, frame).columns if c.name == "utilisation")
    assert col.levels == []


# ----------------------------------------------------------------------
# THE LEDGER
# ----------------------------------------------------------------------
def test_samples_are_still_merged_for_a_wide_column(tmp_path):
    """A column too wide for `levels` must not LOSE the values it showed —
    that would be a regression on the behaviour this replaces."""
    frame = pd.DataFrame({"account_id": [f"A{i}" for i in range(MAX_LEVELS * 4)]})
    profile = _profile(tmp_path, frame)
    known = _ledger(profile).known_values()
    assert "a0" in known.get("account_id", set())


def test_levels_and_samples_are_both_in_the_universe(tmp_path):
    frame = pd.DataFrame({"app_channel": ["web", "broker", "web", "web", "web"] * 20
                                          + ["branch"] * 10})
    known = _ledger(_profile(tmp_path, frame)).known_values()
    assert {"web", "broker", "branch"} <= known["app_channel"]
