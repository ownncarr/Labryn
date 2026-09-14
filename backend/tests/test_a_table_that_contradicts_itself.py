"""A row that claims EXACTNESS and then shows two different numbers.

A reproduction's deliverable is a comparison table: what the paper claimed,
what Labrynn recomputed, and whether they agree. The third column is a claim
ABOUT THE FIRST TWO, written by the same script that wrote them, and nothing
checked it.

MEASURED on the Gorman et al. 2014 reproduction, in the file a user would read:

    paper_claim                   paper_value  recomputed_value  match
    Isotope complete sample size  330          324               EXACT MATCH

330 is right -- both isotopes are present for 330 of the 344 published rows.
Labrynn's 324 is wrong; its filter also dropped rows with no recorded sex. So
the figure was wrong AND wore a verdict saying the figures agreed exactly. The
other 22 rows of that table were correct, which is exactly what makes this the
dangerous shape: they lend their credibility to the one that is not.

WHY ONLY "EXACT". A comparison table legitimately says "Match" for 0.95 against
0.9576 -- the paper rounded and the recomputation did not, and they agree to the
precision the paper reported. The Raschka 2018 run did that eleven times,
correctly. Judging whether 0.95 and 0.9576 "agree" needs to know what precision
was claimed, which this cannot know. `EXACT` needs none of that: it is a claim
about equality, and equality is decidable.
"""
import pytest

from app.engines import selfcontradiction as sc


def _rows(*triples):
    return [{"claim": c, "paper_value": p, "recomputed_value": r, "match": m}
            for c, p, r, m in triples]


# ---------------------------------------------------------------------------
# The measured case
# ---------------------------------------------------------------------------
def test_the_measured_lie_is_caught_and_named():
    rows = _rows(
        ("Total sample size N=344", "344", "344", "EXACT MATCH"),
        ("Isotope complete sample size N=330", "330", "324", "EXACT MATCH"),
        ("Adelie total n=152", "152", "152", "EXACT MATCH"),
    )
    found = sc.contradictions(rows)

    assert len(found) == 1, found
    only = found[0]
    # The row, by the label a reader can find in the file.
    assert "Isotope complete sample size N=330" in only
    # And BOTH numbers, so the reader does not have to go and look.
    assert "330" in only and "324" in only


def test_the_true_rows_are_not_flagged():
    """NON-VACUITY at the row level: 344 == 344 really is an exact match."""
    assert sc.contradictions(
        _rows(("Total N", "344", "344", "EXACT MATCH"))) == []


# ---------------------------------------------------------------------------
# What it must never flag
# ---------------------------------------------------------------------------
def test_rounding_agreement_is_left_alone():
    """The Raschka case, eleven times over. "Match" is a judgement about
    tolerance and this check knows nothing about the precision claimed."""
    rows = _rows(
        ("Fig6 50/50 3-NN", "0.95", "0.9576", "Match"),
        ("Fig6 90/10 3-NN", "0.96", "0.9653", "Match"),
        ("632 bootstrap", "0.632", "0.6321", "Match"),
    )
    assert sc.contradictions(rows) == []


def test_a_declared_mismatch_is_not_a_contradiction():
    """A row saying so is the honest case, and the word "exact" appearing
    inside "EXACT MISMATCH" must not invert the finding."""
    rows = _rows(
        ("McNemar Fig20A", "0.996", "0.997", "Mismatch (text vs formula)"),
        ("Another", "1.0", "2.0", "EXACT MISMATCH"),
        ("Third", "1.0", "2.0", "differs"),
    )
    assert sc.contradictions(rows) == []


def test_a_label_containing_a_number_is_not_a_value():
    """The bug in the first cut of this check.

    "Isotope complete sample size N=330" is prose that happens to hold a
    figure. Counted as a value, the row looked like a comparison of THREE
    numbers and the check gave up on the one row it existed to catch.
    """
    rows = [{
        "paper_claim": "Isotope complete sample size N=330",
        "metric": "Isotope N",
        "paper_value": "330",
        "recomputed_value": "324",
        "match": "EXACT MATCH",
    }]
    assert len(sc.contradictions(rows)) == 1


def test_a_mean_with_a_standard_error_is_not_judged():
    """"-25.79 +/- 0.07" holds two numbers. Comparing the means and ignoring an
    SE that disagreed would be a worse answer than no answer."""
    rows = _rows(
        ("Adelie FEMALE d13C", "-25.79 +/- 0.07", "-25.79 +/- 0.09", "EXACT MATCH"))
    assert sc.contradictions(rows) == []


def test_equal_text_is_an_exact_match():
    """Not everything compared is a number, and a table comparing two equal
    strings is entitled to say they are equal."""
    rows = _rows(("Study name", "PAL0708", "PAL0708", "EXACT MATCH"))
    assert sc.contradictions(rows) == []


def test_float_noise_is_not_a_contradiction():
    """0.1 + 0.2 is 0.30000000000000004, and a table reporting that beside 0.3
    is not lying about anything."""
    rows = _rows(("Sum", "0.3", "0.30000000000000004", "EXACT MATCH"))
    assert sc.contradictions(rows) == []


def test_a_table_with_no_verdict_column_costs_nothing():
    rows = [{"species": "Adelie", "mean": "38.8", "n": "152"}]
    assert sc.contradictions(rows) == []


def test_three_value_columns_are_not_guessed_between():
    """With three numbers there is no way to know which pair the verdict is
    about, and guessing would accuse an honest table."""
    rows = [{"claim": "x", "a": "1", "b": "2", "c": "3", "match": "EXACT MATCH"}]
    assert sc.contradictions(rows) == []


# ---------------------------------------------------------------------------
# It cannot be the thing that breaks a run
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("rows", [
    [], None, "not rows", [None], [{"a": None}], [{"match": "EXACT", "v": None}],
])
def test_it_never_raises(rows):
    """This runs over a model-authored table on a path that is about to report
    a measurement. A crash here would refuse a step for the shape of its own
    output."""
    assert isinstance(sc.contradictions(rows), list)


def test_the_naming_is_capped():
    rows = _rows(*[(f"row {i}", "1", "2", "EXACT MATCH") for i in range(40)])
    assert len(sc.contradictions(rows)) <= sc.MAX_NAMED


def test_the_note_is_empty_when_the_table_agrees():
    """NON-VACUITY for the observation half: no finding, no paragraph."""
    assert sc.note(_rows(("Total N", "344", "344", "EXACT MATCH"))) == ""
    assert "CONTRADICTS ITSELF" in sc.note(
        _rows(("Isotope N", "330", "324", "EXACT MATCH")))


# ---------------------------------------------------------------------------
# A verdict that was never computed at all
# ---------------------------------------------------------------------------
"""The seven rows that were right by luck.

`contradictions` catches a verdict that is DEMONSTRABLY false -- 330 against
324 marked EXACT MATCH. It cannot catch a verdict that is never computed and
happens to be right, and on the Gorman 2014 reproduction that was seven of the
eight rows: `match` held the literal string "EXACT MATCH" every time, typed into
the script, and the figures happened to agree.

`Replayer.invariant_cells` skips a wholly-constant column, correctly: a
`paper_value` transcribed from the paper is SUPPOSED to stand still. A wholly
constant column of VERDICTS is not a label though -- it is a claim about every
row, made once -- and a verdict derived from two moving values cannot itself
stand still.
"""


def test_a_hardcoded_verdict_is_named():
    real = _rows(
        ("Total N", "344", "344", "EXACT MATCH"),
        ("Adelie N", "152", "152", "EXACT MATCH"),
        ("Isotope N", "330", "324", "EXACT MATCH"),
    )
    perturbed = _rows(
        ("Total N", "344", "201", "EXACT MATCH"),
        ("Adelie N", "152", "88", "EXACT MATCH"),
        ("Isotope N", "330", "77", "EXACT MATCH"),
    )
    found = sc.uncomputed_verdicts(real, perturbed)

    assert found == ["match='EXACT MATCH'"], found
    assert "never computed" in sc.verdict_note(found).lower()


def test_a_computed_verdict_moves_and_is_left_alone():
    """NON-VACUITY, and the whole basis of the check: a verdict calculated from
    two values FLIPS when they change. Silence here is what makes the finding
    above mean something."""
    real = _rows(("Total N", "344", "344", "Match"),
                 ("Adelie N", "152", "152", "Match"))
    perturbed = _rows(("Total N", "344", "201", "Mismatch"),
                      ("Adelie N", "152", "88", "Mismatch"))
    assert sc.uncomputed_verdicts(real, perturbed) == []


def test_a_hardcoded_soft_verdict_is_caught_too():
    """A typed "Match" is exactly as uncomputed as a typed "EXACT MATCH", and
    the single-table check cannot see it at all -- rounding makes it legitimate
    there."""
    real = _rows(("a", "0.95", "0.9576", "Match"), ("b", "0.96", "0.9653", "Match"))
    perturbed = _rows(("a", "0.95", "0.2011", "Match"), ("b", "0.96", "0.4400", "Match"))
    assert sc.uncomputed_verdicts(real, perturbed) == ["match='Match'"]


def test_a_file_that_did_not_move_at_all_says_nothing_here():
    """`derived=False` reports that far more plainly, and it refuses the file
    outright -- a note about one column would bury the real finding."""
    real = _rows(("a", "1", "1", "Match"))
    assert sc.uncomputed_verdicts(real, real) == []


def test_a_label_column_is_not_mistaken_for_a_verdict():
    """`paper_value` and `unit` stand still and are supposed to. Only a column
    whose every value READS as a verdict qualifies."""
    real = [{"metric": "Adelie N", "paper_value": "152", "recomputed": "152",
             "unit": "count"}]
    perturbed = [{"metric": "Adelie N", "paper_value": "152", "recomputed": "88",
                  "unit": "count"}]
    assert sc.uncomputed_verdicts(real, perturbed) == []


@pytest.mark.parametrize("a,b", [
    ([], []), (None, None), ([{"m": "Match"}], []), ([{"m": "Match"}], [{"x": "1"}]),
])
def test_the_verdict_check_never_raises(a, b):
    assert isinstance(sc.uncomputed_verdicts(a, b), list)
