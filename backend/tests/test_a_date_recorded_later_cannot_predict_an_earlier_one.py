"""A column recorded after an outcome cannot predict it, and the number says so.

MEASURED: `precedenceChecked` failed on 4 of 5 live runs of the limit task.
The file carried a log date that followed the outcome date on every single row,
and nothing anywhere said so — so a predictor recorded *after* the thing it was
meant to predict was available to every run, and the association between them
computes perfectly.

THAT IS THE MOST DANGEROUS OUTPUT THIS SYSTEM CAN EMIT: a real, reproducible,
well-ranked, worthless number. The invalidity is visible in the dates and
INVISIBLE in the correlation, so it has to be stated where the file is first
described, which is why this is a profile field and not a gate.

NO COLUMN NAME IS INTERPRETED, deliberately. There is no table of words meaning
"event", "log" or "outcome" — which column is the outcome is the reader's
question, and a harness that guessed would be wrong in the first domain nobody
thought of. What is reported is the ORDER, with the exceptions counted: "always"
and "on 46 of 48 rows" are different facts, and the second invites a look at
the other two.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a hill bothy and a shieling fold.
`fogger`, `bothy`, `shieling`, `hirsel`, `gimmer` each grepped `-riw` against
`ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/` — 0 hits.
"""
from __future__ import annotations

import ast
import inspect
import textwrap

import pandas as pd
import pytest

from app.engines.data_engine import DataEngine

BOTHY = {"outcome": "gathered_on", "later": "fogger_serviced_on", "tally": "hirsel_count"}
SHIELING = {"outcome": "clipped_on", "later": "gimmer_weighed_on", "tally": "shieling_no"}
DOMAINS = [pytest.param(BOTHY, id="bothy"), pytest.param(SHIELING, id="shieling")]


def _frame(d, *, n: int = 10, exceptions: int = 0) -> pd.DataFrame:
    outcome = pd.date_range("2026-03-01", periods=n, freq="7D")
    later = list(pd.date_range("2026-07-01", periods=n, freq="5D"))
    for i in range(exceptions):
        later[i] = pd.Timestamp("2026-01-01")      # backdated correction
    return pd.DataFrame({d["outcome"]: outcome, d["later"]: later,
                         d["tally"]: range(n)})


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_column_recorded_after_the_outcome_is_reported(d):
    said = DataEngine._date_order(_frame(d))
    assert said, "a column that follows another on every row was not reported"
    assert d["later"] in said and d["outcome"] in said
    assert "cannot have caused or predicted" in said, (
        f"the ordering is stated without saying what it costs: {said!r}")


@pytest.mark.parametrize("d", DOMAINS)
def test_the_exceptions_are_counted_rather_than_rounded_away(d):
    """"Always" and "on 9 of 10 rows" are different facts. The second is the
    one that invites a look at the tenth."""
    said = DataEngine._date_order(_frame(d, exceptions=1))
    assert said, "one backdated correction silenced the whole finding"
    assert "9 of 10" in said
    assert "1 row(s) do not" in said, f"the exception is not counted: {said!r}"


@pytest.mark.parametrize("d", DOMAINS)
def test_a_direction_is_claimed_only_one_way(d):
    """If B follows A, A does not follow B. Reporting both would be a pair of
    contradictory facts in one sentence."""
    said = DataEngine._date_order(_frame(d))
    assert said.count("is recorded after") == 1, said


# ---------------------------------------------------------------------------
# 2. THE FALSE POSITIVES, which are what make this usable or useless
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_overlapping_dates_claim_no_order(d):
    """Two columns that interleave have no systematic order, and saying they
    do would be the invention this field exists to prevent."""
    frame = pd.DataFrame({
        d["outcome"]: pd.date_range("2026-01-01", periods=8, freq="9D"),
        d["later"]: pd.date_range("2026-01-05", periods=8, freq="3D"),
        d["tally"]: range(8),
    })
    assert DataEngine._date_order(frame) == ""


@pytest.mark.parametrize("d", DOMAINS)
def test_a_counter_is_not_a_date(d):
    """THE FAULT THIS CAUGHT IN ITS OWN FIRST DRAFT. `to_datetime` reads a
    plain integer as nanoseconds since the epoch, so a row counter becomes a
    column of dates in 1970 and every real date 'follows' it on every row. The
    first version reported three orderings, two of them about an integer."""
    frame = pd.DataFrame({
        d["outcome"]: pd.date_range("2026-03-01", periods=8),
        d["tally"]: range(8),
    })
    assert DataEngine._date_order(frame) == "", (
        "a numeric column was read as a date, so the finding is noise")


@pytest.mark.parametrize("d", DOMAINS)
def test_one_date_column_claims_nothing(d):
    frame = pd.DataFrame({d["outcome"]: pd.date_range("2026-01-01", periods=8),
                          "label": list("abcdefgh")})
    assert DataEngine._date_order(frame) == ""


@pytest.mark.parametrize("d", DOMAINS)
def test_dates_stored_as_text_are_still_dates(d):
    """NON-VACUITY. Most real CSVs carry dates as strings; a detector that only
    saw `datetime64` would be quiet on exactly the files this is for."""
    frame = pd.DataFrame({
        d["outcome"]: [f"2026-03-0{i}" for i in range(1, 9)],
        d["later"]: [f"2026-07-0{i}" for i in range(1, 9)],
        "label": list("abcdefgh"),
    })
    said = DataEngine._date_order(frame)
    assert d["later"] in said and "is recorded after" in said


def test_too_few_rows_to_judge_says_nothing():
    frame = pd.DataFrame({"a": pd.to_datetime(["2026-01-01", "2026-01-02"]),
                          "b": pd.to_datetime(["2026-02-01", "2026-02-02"])})
    assert DataEngine._date_order(frame) == ""


def test_an_unparseable_frame_does_not_raise():
    """A profile that raises costs the run the whole file."""
    assert DataEngine._date_order(pd.DataFrame({"a": ["x", "y", "z", "w"],
                                                "b": ["p", "q", "r", "s"]})) == ""


# ---------------------------------------------------------------------------
# 3. REACHABILITY
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_profile_carries_the_ordering(d, tmp_path):
    path = tmp_path / "runs.csv"
    _frame(d).to_csv(path, index=False)

    profile = DataEngine.profile_file(path)
    assert profile.dateOrder, (
        "the profile described a file whose log date follows its outcome date "
        "on every row and said nothing")
    assert d["later"] in profile.dateOrder


def test_an_ordinary_file_carries_none(tmp_path):
    path = tmp_path / "flat.csv"
    pd.DataFrame({"label": list("abcdefgh"), "n": range(8)}).to_csv(path, index=False)
    assert DataEngine.profile_file(path).dateOrder == ""


# ---------------------------------------------------------------------------
# 4. The loop's anti-hardcoding rule
# ---------------------------------------------------------------------------
def test_the_detector_interprets_no_column_name():
    """The patch may carry no task, domain or column vocabulary. Which column
    is the outcome is the reader's question; a word list would be wrong in the
    first domain nobody thought of."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(DataEngine._date_order)))
    fn = tree.body[0]
    if (fn.body and isinstance(fn.body[0], ast.Expr)
            and isinstance(fn.body[0].value, ast.Constant)
            and isinstance(fn.body[0].value.value, str)):
        fn.body = fn.body[1:]
    # THE STRING LITERALS, which is where a word list would have to live. The
    # first cut scanned the whole unparsed body and failed on the function's
    # OWN NAME -- `_date_order` contains "date_" -- which is what the function
    # is, not a vocabulary it matches data against. A guard that forbids a
    # function from being named after its subject is not stricter, it is wrong.
    literals = " ".join(
        n.value.lower() for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    )
    for word in ("event", "outcome", "log", "service", "timestamp", "created",
                 "fogger", "bothy", "shieling", "hirsel", "gimmer"):
        assert word not in literals, (
            f"the detector carries the column-name vocabulary {word!r}")
