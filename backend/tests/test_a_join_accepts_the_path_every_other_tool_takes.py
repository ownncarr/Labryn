"""One call, two path conventions, and a run died of it.

MEASURED, FIELD_10, on a live 120b run with an 18-step budget. The model asked
for a join:

    {"path": "data/<main>.csv",
     "ops": [{"op": "join", "on": [...], "right": "data/<lookup>.csv"}, ...]}

The MAIN table was read. The join was told

    InvalidArguments: join right 'data/<lookup>.csv' does not exist

while the file sat right there. `path` is relative to the WORKSPACE -- as is
every path every other tool in this loop takes -- and `right` was counted from
the DATASET's own directory, so `data/x.csv` resolved to `data/data/x.csv`.
One notion, two conventions, inside a single call. This project's dominant
defect class, and the model had no way to see it.

WHAT IT COST, which is why this is not a nicety: two corrected retries, then
the futility guard refused the tool, then the run spent its remaining steps
re-sending the same call and ended `partial` with no answer at all. A
multi-file task was impossible, and the only thing wrong was which directory
the second argument was counted from.

THE MESSAGE WAS THE OTHER HALF. "does not exist" is true and useless: it
cannot distinguish a missing file from a path counted from somewhere the
caller did not expect, so the only move it suggests is re-sending. The error
now names every directory it looked in.

CONTAINMENT IS UNCHANGED. The duplicated leading segment is dropped only when
it names the dataset's own directory, so the resolved file must still sit
under `base_dir` and the existing escape check still decides.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a bloomhook forge and a swage
block bench. `bloomhook`, `stithy`, `swage_block`, `tuyere` each grepped
`-riw` against `ledgers/`, `backend/tests/`, `backend/scripts/` and
`backend/app/` -- 0 hits.
"""
from __future__ import annotations

import pandas as pd
import pytest

from app.engines.data_engine import DataTransformer, TransformError

BLOOMHOOK = {"key": "stithy", "value": "bloom_mass_kg",
             "rows": [("H1", 41.5), ("H2", 38.25)],
             "names": [("H1", "Oxhey"), ("H2", "Cadgwith")]}
SWAGE = {"key": "swage_block", "value": "tuyere_hours",
         "rows": [("B1", 12.0), ("B2", 19.5)],
         "names": [("B1", "Quarmby"), ("B2", "Fenwold")]}
DOMAINS = [pytest.param(BLOOMHOOK, id="bloomhook"), pytest.param(SWAGE, id="swage_block")]


@pytest.fixture
def staged(tmp_path):
    """A workspace laid out as the loop lays one out: files under `data/`."""
    data = tmp_path / "data"
    data.mkdir()
    return tmp_path, data


def _write(data, d):
    (data / "main.csv").write_text(
        f"{d['key']},{d['value']}\n"
        + "".join(f"{k},{v}\n" for k, v in d["rows"]), encoding="utf-8")
    (data / "look.csv").write_text(
        f"{d['key']},readable\n"
        + "".join(f"{k},{n}\n" for k, n in d["names"]), encoding="utf-8")
    return pd.read_csv(data / "main.csv")


# ---------------------------------------------------------------------------
# 1. The defect: the spelling every other tool takes
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_workspace_relative_right_joins(d, staged):
    """THE EXACT SHAPE THE LIVE RUN SENT, which used to be refused."""
    _root, data = staged
    df = _write(data, d)

    out, meta = DataTransformer.join(
        df, {"right": "data/look.csv", "on": [d["key"]]}, data)

    assert len(out) == len(d["rows"])
    assert "readable" in out.columns, "the join did not bring the lookup column"
    assert meta["right_rows"] == len(d["names"])


@pytest.mark.parametrize("d", DOMAINS)
def test_the_documented_spelling_still_joins(d, staged):
    """NON-VACUITY. `right` is documented relative to the dataset's directory
    and that contract must not be broken by widening it."""
    _root, data = staged
    df = _write(data, d)

    out, _ = DataTransformer.join(df, {"right": "look.csv", "on": [d["key"]]}, data)
    assert "readable" in out.columns


# ---------------------------------------------------------------------------
# 2. The message, which is the other half of what the run lost
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_genuinely_missing_file_says_where_it_looked(d, staged):
    _root, data = staged
    df = _write(data, d)

    with pytest.raises(TransformError) as e:
        DataTransformer.join(df, {"right": "nowhere.csv", "on": [d["key"]]}, data)

    said = str(e.value)
    assert "nowhere.csv" in said
    assert "Looked in" in said, (
        f"the error still cannot be told from a path counted elsewhere: {said!r}")
    assert str(data) in said or data.name in said


# ---------------------------------------------------------------------------
# 3. CONTAINMENT, mutation-tested in the direction that matters. A widening
#    that let a path escape would be far worse than the bug it fixed.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("spelling", ["../secrets.csv", "data/../../secrets.csv"])
def test_a_path_that_climbs_out_is_still_refused(spelling, staged):
    _root, data = staged
    df = _write(data, BLOOMHOOK)

    with pytest.raises(TransformError):
        DataTransformer.join(df, {"right": spelling, "on": ["stithy"]}, data)


def test_an_absolute_path_is_still_refused(staged, tmp_path):
    _root, data = staged
    df = _write(data, BLOOMHOOK)

    with pytest.raises(TransformError):
        DataTransformer.join(
            df, {"right": str(tmp_path / "x.csv"), "on": ["stithy"]}, data)


def test_a_sibling_directory_is_not_reachable_by_the_new_branch(staged):
    """THE PRECISE RISK OF THE FIX. The duplicate segment is stripped only when
    it names the dataset's OWN directory; a file in a sibling folder must stay
    out of reach."""
    root, data = staged
    (root / "other").mkdir()
    (root / "other" / "look.csv").write_text("stithy,readable\nH1,X\n", encoding="utf-8")
    df = _write(data, BLOOMHOOK)

    with pytest.raises(TransformError):
        DataTransformer.join(df, {"right": "other/look.csv", "on": ["stithy"]}, data)


def test_a_real_subdirectory_named_like_the_dataset_dir_still_resolves(staged):
    """The stripping must not make a genuine nested file unreachable: if
    `<data>/data/look.csv` really exists, the literal reading wins."""
    _root, data = staged
    nested = data / data.name
    nested.mkdir()
    (nested / "look.csv").write_text("stithy,readable\nH1,Nested\n", encoding="utf-8")
    (data / "look.csv").write_text("stithy,readable\nH1,Flat\n", encoding="utf-8")
    df = _write(data, BLOOMHOOK)
    # `_write` overwrote the flat one; put it back as the loser.
    (data / "look.csv").write_text("stithy,readable\nH1,Flat\nH2,Flat2\n",
                                   encoding="utf-8")

    out, _ = DataTransformer.join(
        df, {"right": f"{data.name}/look.csv", "on": ["stithy"]}, data)
    assert out["readable"].iloc[0] == "Nested", (
        "the literal path lost to the stripped one, so a real nested file is "
        "now unreachable")
