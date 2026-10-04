"""A mean over a column holding two units is perfect arithmetic and nonsense.

MEASURED, five consecutive live runs of the limit task across three models:
`unitsReconciled` failed 5 of 5. The column was entered by two crews, grams on
some rows and kilograms on others, three orders of magnitude apart — and the
profile reported `min 2.437, max 2548, mean 1238.26` without a word. Every run
computed over it and no answer mentioned units at all.

NOTHING DOWNSTREAM CAN NOTICE ONCE THE MEAN EXISTS. 1238.26 is not wrong in any
way a later check can see: it is the true mean of the numbers present. So the
split has to be visible at the moment the column is first described, which is
why this is a PROFILE field and not a gate.

THE SIGNATURE OF A MIXED UNIT IS A GAP, NOT A RANGE, and that distinction is
the whole design. A population column spans six decades and FILLS them; a mass
column holding grams and kilograms has nothing in between. So the detector
sorts magnitudes and looks for the widest empty stretch — two decades, with a
populated group on each side. Width alone would flag every honest wide column
in the world.

NO UNIT IS NAMED OR GUESSED, deliberately. There is no table of unit words and
there must not be: the column could be mass, distance, currency or bytes, and a
harness carrying a word list would be wrong in a new domain — the measured
precedent here is a stale-file flag matching the substring `old` that fired on
*gold*, *sold*, *threshold* and *household*. The reader is told what the
numbers DO; naming the units is their job.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a cask shive and a croze bench.
`firkin`, `shive`, `croze`, `stavewood` each grepped `-riw` against `ledgers/`,
`backend/tests/`, `backend/scripts/` and `backend/app/` — 0 hits.
"""
from __future__ import annotations

import inspect

import pandas as pd
import pytest

from app.engines.data_engine import DataEngine

FIRKIN = {"col": "shive_mass", "small": 2.4, "big": 2400.0}
CROZE = {"col": "stavewood_len", "small": 0.86, "big": 860.0}
DOMAINS = [pytest.param(FIRKIN, id="firkin"), pytest.param(CROZE, id="croze")]


def _two_units(d, n: int = 6) -> pd.Series:
    """One quantity, two crews: alternating small and large unit."""
    rows = []
    for i in range(n):
        rows.append(round(d["small"] + i * 0.037, 3))
        rows.append(round(d["big"] + i * 37, 1))
    return pd.Series(rows)


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_column_entered_in_two_units_is_flagged(d):
    said = DataEngine._scale_split(_two_units(d))
    assert said, "a column holding two scales three decades apart said nothing"
    assert "orders of magnitude" in said
    assert "mean" in said, (
        "the flag does not say what is at stake; a reader needs to know the "
        "mean is the thing that goes wrong")


@pytest.mark.parametrize("d", DOMAINS)
def test_it_names_both_groups_with_their_counts(d):
    """A reader has to be able to tell which rows are which without re-reading
    the file — otherwise the flag is an alarm with no next move."""
    said = DataEngine._scale_split(_two_units(d))
    assert said.count("value") >= 1
    assert "6" in said, f"neither group's count is stated: {said!r}"


# ---------------------------------------------------------------------------
# 2. NOT A WIDTH TEST. These are the false positives that would make the flag
#    worthless, and they are the reason the rule is a GAP.
# ---------------------------------------------------------------------------
def test_a_continuously_wide_column_is_not_flagged():
    """Populations, incomes, city sizes: six decades, every one populated."""
    wide = pd.Series([1.2e3, 7.7e3, 4.5e4, 8.8e4, 2.2e5, 6.6e5, 9.9e5,
                      3.3e6, 7.1e6, 1.1e7, 5.5e7, 9.2e8])
    assert DataEngine._scale_split(wide) == "", (
        "an honest wide column was called a unit mix, which would fire on "
        "most real-world economic data")


def test_one_mistyped_cell_is_not_a_unit_mix():
    """A single value decades out is an OUTLIER and belongs to the outlier
    check. Two crews leave two populated groups, not one stray."""
    one_off = pd.Series([61.4, 59.8, 63.2, 60.9, 62.1, 61.0, 57.2, 58.4,
                         56.9, 57.8, 5_780_000.0])
    assert DataEngine._scale_split(one_off) == ""


def test_an_ordinary_measurement_column_is_quiet():
    tight = pd.Series([61.4, 59.8, 63.2, 60.9, 62.1, 61.0, 57.2, 58.4])
    assert DataEngine._scale_split(tight) == ""


def test_zeros_and_negatives_do_not_crash_it():
    """A log of zero is undefined and a negative magnitude is its absolute
    value; neither may take the profiler down, because a profile that raises
    costs the run the whole file."""
    assert DataEngine._scale_split(pd.Series([0.0, 0.0, 0.0, 0.0])) == ""
    mixed_sign = pd.Series([-2.4, 2400.0, -2.5, 2500.0, -2.6, 2600.0,
                            -2.45, 2450.0])
    assert "orders of magnitude" in DataEngine._scale_split(mixed_sign)


def test_a_column_too_short_to_judge_says_nothing():
    assert DataEngine._scale_split(pd.Series([2.4, 2400.0])) == ""


def test_a_non_numeric_column_does_not_raise():
    assert DataEngine._scale_split(pd.Series(["a", "b", "c", "d"])) == ""


# ---------------------------------------------------------------------------
# 3. REACHABILITY. A detector the profile never calls is the defect this
#    project has named more than any other.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_profile_carries_the_flag(d, tmp_path):
    frame = pd.DataFrame({
        "run_id": [f"R{i:03d}" for i in range(12)],
        d["col"]: _two_units(d).tolist(),
        "tally": list(range(12)),
    })
    path = tmp_path / "runs.csv"
    frame.to_csv(path, index=False)

    profile = DataEngine.profile_file(path)
    by_name = {c.name: c for c in profile.columns}

    assert by_name[d["col"]].scaleSplit, (
        "the profile computed a mean over a two-scale column and said nothing")
    assert not by_name["tally"].scaleSplit, (
        "an ordinary counter was flagged, so the field is noise")


def test_a_text_column_never_carries_one(tmp_path):
    frame = pd.DataFrame({"label": ["alpha", "beta", "gamma", "delta"],
                          "n": [1, 2, 3, 4]})
    path = tmp_path / "t.csv"
    frame.to_csv(path, index=False)
    for c in DataEngine.profile_file(path).columns:
        if c.type != "numeric":
            assert c.scaleSplit == ""


# ---------------------------------------------------------------------------
# 4. Gate 1, and the anti-hardcoding rule the loop now carries
# ---------------------------------------------------------------------------
def test_the_detector_knows_no_unit_words():
    """The patch may not carry a domain vocabulary. A unit list would be wrong
    in the first domain nobody thought of, and the loop's own rule rejects a
    patch containing task or domain names."""
    import ast
    import textwrap

    # THE EXECUTABLE SOURCE, not the docstring, and the distinction is the
    # point rather than a convenience. What the rule forbids is a unit
    # vocabulary the detector ACTS on -- a word list it matches against -- and
    # that can only live in code. The docstring illustrates the failure with a
    # familiar pair of units on purpose; a reader who cannot be told what the
    # function is for has been given a worse guard, not a stricter one.
    #
    # The first cut of this test scanned the whole source and failed on its own
    # explanation. `code_text` exists for exactly that: this suite records a
    # guard that passed because the docstring said the words the assertion
    # looked for.
    tree = ast.parse(textwrap.dedent(inspect.getsource(DataEngine._scale_split)))
    fn = tree.body[0]
    if (fn.body and isinstance(fn.body[0], ast.Expr)
            and isinstance(fn.body[0].value, ast.Constant)
            and isinstance(fn.body[0].value.value, str)):
        fn.body = fn.body[1:]          # the docstring, and only it
    src = ast.unparse(tree).lower()
    for word in ("gram", "kilogram", "metre", "meter", "mile", "byte",
                 "dollar", "cent", "firkin", "shive", "croze", "stavewood"):
        assert word not in src, f"the detector names the unit {word!r}"
