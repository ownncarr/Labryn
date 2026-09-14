"""A file can depend on the data and still contain figures nobody computed.

`derived` is ONE BIT about a WHOLE FILE, and a reproduction table is not one
thing: it is a column of figures the run measured beside a column of figures the
paper claimed. A script that computes four rows from the data and TYPES four
more changes under perturbation -- the computed four move -- so the file passes
as derived, and the typed four are then reported with the standing of
measurements.

MEASURED on Raschka 2018 (arXiv 1811.12808). The run fetched iris and genuinely
recomputed the repeated-holdout accuracies (paper 0.95 -> 0.9576, 0.96 ->
0.9653), the .632 bootstrap probability (0.632 -> 0.6321) and a McNemar figure
(0.996 -> 0.997, which it correctly flagged as disagreeing with the paper's own
text). In the same CSV it wrote four rows from a table the paper CITES from
Hawkins 2003 -- data it never had -- putting the paper's own values in the
`labrynn_value` column with "Match" beside them.

Nothing was wrong with the replay: the file reproduced AND depended on the data.
The gap was that nobody could tell which four figures had never been computed.

NAMED, NOT REFUSED. Refusing the file would throw away the figures that WERE
computed, and in a comparison table a constant column is correct -- `paper_value`
is supposed to stand still, and so are `claim` and `unit`. Invariance is a fact,
not a defect; the defect was that the fact was invisible.
"""
import pathlib
import tempfile

import pytest

from app.engines.replay import Replayer


@pytest.fixture()
def pair():
    d = pathlib.Path(tempfile.mkdtemp())

    def write(real: str, perturbed: str, suffix: str = ".csv"):
        a, b = d / f"real{suffix}", d / f"pert{suffix}"
        a.write_text(real, encoding="utf-8")
        b.write_text(perturbed, encoding="utf-8")
        return a, b

    return write


# ---------------------------------------------------------------------------
# The measured case
# ---------------------------------------------------------------------------
def test_the_typed_rows_are_named_and_the_computed_ones_are_not(pair):
    a, b = pair(
        "claim,paper_value,labrynn_value,unit\n"
        "Fig6-50,0.95,0.9576,acc\n"
        "Fig6-90,0.96,0.9653,acc\n"
        "Hawkins-LOOCV,0.01,0.01,err\n"
        "Hawkins-H50,0.028,0.028,err\n",
        "claim,paper_value,labrynn_value,unit\n"
        "Fig6-50,0.95,0.4412,acc\n"
        "Fig6-90,0.96,0.5109,acc\n"
        "Hawkins-LOOCV,0.01,0.01,err\n"
        "Hawkins-H50,0.028,0.028,err\n",
    )
    found = Replayer.invariant_cells(a, b)

    assert len(found) == 2, found
    joined = " | ".join(found)
    # The two that were never computed, named by the row a reader can find.
    assert "Hawkins-LOOCV" in joined and "Hawkins-H50" in joined
    assert "labrynn_value" in joined
    # And NOT the two that were.
    assert "Fig6-50" not in joined and "Fig6-90" not in joined


def test_the_legitimate_constant_columns_are_left_alone(pair):
    """`paper_value`, `claim` and `unit` are SUPPOSED to stand still.

    Naming them would bury the two real findings in four false ones, which is
    the failure mode of a check nobody can act on.
    """
    a, b = pair(
        "claim,paper_value,labrynn_value,unit\n"
        "x,0.95,0.9576,acc\ny,0.96,0.9653,acc\n",
        "claim,paper_value,labrynn_value,unit\n"
        "x,0.95,0.4412,acc\ny,0.96,0.5109,acc\n",
    )
    assert Replayer.invariant_cells(a, b) == []


# ---------------------------------------------------------------------------
# Non-vacuity and the ways it must stay quiet
# ---------------------------------------------------------------------------
def test_a_wholly_fabricated_file_is_not_this_check_s_business(pair):
    """It reports nothing here, and that is correct.

    A file where NOTHING moves is caught one level up -- `_same_without_inputs`
    returns True and the verdict is `derived=False`, which refuses it outright.
    This check only ever runs on a file that DID move, so a silent answer here
    is not a miss.
    """
    a, b = pair("claim,labrynn_value\nx,1.0\ny,2.0\n",
                "claim,labrynn_value\nx,1.0\ny,2.0\n")
    assert Replayer.invariant_cells(a, b) == []


def test_a_changed_row_count_says_nothing(pair):
    """Rows no longer correspond, so position 4 is not position 4.

    Naming a column invariant off a mismatched alignment would accuse a real
    computation of being a literal, which is worse than silence.
    """
    a, b = pair("claim,labrynn_value\nx,0.1\ny,0.2\nz,0.3\n",
                "claim,labrynn_value\nx,0.9\ny,0.8\n")
    assert Replayer.invariant_cells(a, b) == []


def test_a_non_csv_output_says_nothing(pair):
    a, b = pair("free text that happens to differ", "free text that happens to change",
                suffix=".txt")
    assert Replayer.invariant_cells(a, b) == []


def test_a_malformed_file_does_not_raise(pair):
    """This runs inside a provenance decision. A crash refuses a good file."""
    a, b = pair('claim,labrynn_value\n"unclosed,0.1\ny,0.2\n',
                'claim,labrynn_value\n"unclosed,0.9\ny,0.8\n')
    assert isinstance(Replayer.invariant_cells(a, b), list)


def test_a_missing_file_does_not_raise():
    d = pathlib.Path(tempfile.mkdtemp())
    assert Replayer.invariant_cells(d / "gone.csv", d / "also-gone.csv") == []


def test_the_naming_is_capped(pair):
    """A column with 59 typed rows is one finding, not 59 sentences.

    The column has to be PARTLY invariant to qualify at all -- a wholly
    constant one is a label and is skipped -- so row 0 moves and the rest
    stand still.
    """
    real = "".join(f"r{i},{i},{'0.5' if i == 0 else '9.9'}\n" for i in range(60))
    pert = "".join(f"r{i},{i}.7,{'0.9' if i == 0 else '9.9'}\n" for i in range(60))
    a, b = pair("claim,moving,frozen\n" + real, "claim,moving,frozen\n" + pert)

    found = Replayer.invariant_cells(a, b)
    assert 0 < len(found) <= Replayer.MAX_INVARIANT_NAMED, found
    assert all("frozen" in f for f in found), found


# ---------------------------------------------------------------------------
# It reaches the verdict a reader sees
# ---------------------------------------------------------------------------
def test_the_verdict_carries_it_and_stays_admissible():
    """Both halves. The finding travels, and the file is NOT refused.

    Refusing would discard the figures that were genuinely computed beside the
    ones that were not.
    """
    from app.engines.replay import Verdict

    v = Verdict(True, "detail", "code", 3,
                invariant_cells=["labrynn_value='0.01' (row 'Hawkins')"])
    assert v.admissible, "a partly-typed table is still a real derivation"
    assert v.as_meta()["notDerivedCells"] == [
        "labrynn_value='0.01' (row 'Hawkins')"]


def test_an_ordinary_verdict_reports_nothing_extra():
    """NON-VACUITY: the normal path must not grow a warning it has not earned."""
    from app.engines.replay import Verdict

    v = Verdict(True, "detail", "code", 3)
    assert v.as_meta()["notDerivedCells"] == []
