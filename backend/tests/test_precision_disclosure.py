"""A figure may not be less precise than the evidence WITHOUT SAYING SO.

MEASURED, DABstep 1871. `inspect_rows` on the derived file returned
``-0.94810300000017`` and the read-back path preserved every digit; the answer
the run filed was ``-0.94810300000000``. The run computed the right number,
rounded it, and padded zeros back on, so the answer asserted fourteen decimals
while only seven were ever measured. The gate refused it -- correctly, the digits
part company at the thirteenth decimal -- but with the reason

    "appears in no recorded observation for this run, and is not a difference,
     ratio or percentage of two of them"

which is FALSE (the run measured it) and UNACTIONABLE (the edit is to write the
digits the ledger holds, not to go and measure again). The harness holds both
sides of that comparison and said nothing about it.

The tests below pin the three things that follow from holding both sides:

  * a figure that diverges from its record gets told WHICH record and by how
    much, not that nothing measured it;
  * a figure that merely ROUNDS stays GROUNDED -- "about 23%" is fine writing --
    and carries the fuller value beside it, on the wire, for a reader;
  * neither of those may take a verdict away from a correctly DERIVED figure.

Each is paired with the case that must still work, because every one of these is
a carve-out and a carve-out with no non-vacuity test is a guess.

TWO TESTS IN HERE ARE RED, and they are red because the product is still wrong;
see their docstrings. They are written the way they would be written if it were
right.
"""
import re

import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    _fuller_record,
)

#: What the ledger held on DABstep 1871, to the last digit the read-back
#: preserved.
RECORD = -0.94810300000017

#: What the run filed: the same measurement, rounded to seven decimals and then
#: padded out to fourteen so the loss could not be seen.
PADDED = "-0.94810300000000"


def _ledger(observed, measured=None):
    """A run that observed `observed` and, optionally, MEASURED `measured`.

    The two pools are different and the difference is the point: `numbers()` is
    every figure in the grounding text (a profile's raw sample values included),
    `measured_numbers()` is only what a recorded test reported, and only the
    second may be an operand of a derivation. See `measured_numbers`.
    """
    ledger = EvidenceLedger()
    ledger.add(Evidence(
        EvidenceKind.DATASET_PROFILE,
        " ".join(f"col{i} {v!r}" for i, v in enumerate(observed)),
    ))
    if measured:
        ledger.add_test(dict(measured), verified_keys=list(measured))
    return ledger


def _numeric(text, ledger):
    res = Gate.check(text, ledger)
    verdicts = [v for v in res.verdicts if v.claim.kind is ClaimKind.NUMERIC]
    assert verdicts, f"no numeric claim extracted from {text!r}"
    return res, verdicts[0]


#: The value a reason NAMES as the recorded one, or None. Both phrasings are
#: read from the product's own strings rather than duplicated as constants: a
#: test that hard-codes the sentence passes when the sentence is reworded and
#: the fact is dropped.
def _named_record(reason):
    m = re.search(r"(?:recorded as|value recorded is)\s+(-?[\d.]+(?:e[-+]?\d+)?)",
                  reason or "")
    return float(m.group(1)) if m else None


# ======================================================================
# 1 -- A FIGURE THAT DIVERGES IS TOLD WHICH RECORD IT DIVERGED FROM
# ======================================================================
def test_a_padded_figure_is_refused_with_the_value_it_dropped():
    """Mutation kill: drop `_fuller_record` from `_judge_numeric`'s UNGROUNDED
    branch and the run is told its own measurement was never measured."""
    res, v = _numeric(f"The answer is {PADDED}.", _ledger([RECORD]))
    assert not res.safe
    assert v.verdict is Verdict.UNGROUNDED
    assert _named_record(v.reason) == RECORD, (
        "the refusal must name the record the figure diverged from: " + v.reason
    )
    assert "appears in no recorded observation" not in v.reason, (
        "the run DID measure this; saying otherwise sends it to measure again"
    )


def test_an_honest_rounding_of_the_same_record_still_certifies():
    """NON-VACUITY for 1. Ten decimals of a fourteen-decimal record is correct
    writing, not a dropped digit, and must not be refused -- otherwise the rule
    above is "carry fifteen digits or be blocked"."""
    res, v = _numeric("The answer is -0.9481030000.", _ledger([RECORD]))
    assert res.safe, res.summary()
    assert v.verdict is Verdict.GROUNDED


# ======================================================================
# 2 -- ROUNDING STAYS ALLOWED, AND CARRIES THE FULLER VALUE
# ======================================================================
def test_a_rounded_figure_certifies_and_discloses_what_it_dropped():
    """The general defect, stated without the benchmark: the answer is less
    precise than the measurement it rests on, and a reader holding only the
    answer cannot get the precision back. It rides in the verdict, which
    `to_dict` puts on the wire -- not spliced into the prose, which this module
    already decided never to do to a correct answer (see `annotated`)."""
    res, v = _numeric("Churn is 23.4% of customers.", _ledger([23.4137]))
    assert res.safe and v.verdict is Verdict.GROUNDED, res.summary()
    assert not v.blocks, "rounding is correct writing and must not block"
    assert _named_record(v.reason) == 23.4137
    wire = [d["reason"] for d in res.to_dict()["verdicts"] if d["kind"] == "numeric"]
    assert _named_record(wire[0]) == 23.4137, "a reader gets it only if it ships"


def test_a_figure_that_dropped_nothing_gets_no_disclosure():
    """NON-VACUITY for 2. The note is a MEASURED difference, not decoration. A
    figure carrying every digit the record distinguishes has nothing disclosed,
    or the disclosure means nothing when it appears."""
    res, v = _numeric("Churn is 23.4137% of customers.", _ledger([23.4137]))
    assert res.safe and v.verdict is Verdict.GROUNDED
    assert _named_record(v.reason) is None, v.reason


# ======================================================================
# 3 -- NEITHER MAY TAKE A VERDICT AWAY FROM A DERIVATION
# ======================================================================
def test_a_derived_figure_is_grounded_even_beside_a_near_recorded_value():
    """Mutation kill: judge precision BEFORE `_is_derived_number` and this goes
    red. The near-miss window is relative, so for any integer above ~5e5 -- ids,
    row counts, money in minor units, epoch ms -- it is wider than the half unit
    the integer itself carries, and an unrelated id one away from a correct
    subtraction would refuse the correct answer."""
    ledger = _ledger([1234567], measured={"gross": 2000000, "cost": 765432})
    res, v = _numeric("Net revenue is 1234568.", ledger)
    assert v.verdict is Verdict.GROUNDED, v.reason
    assert "derived from recorded observations" in v.reason
    assert res.safe


def test_a_fabricated_figure_is_still_refused():
    """NON-VACUITY for 3. The derivation branch is not a way through the gate:
    a figure that is neither observed nor derivable still blocks."""
    ledger = _ledger([0.2957697], measured={"r": 0.2957697, "n": 500})
    res, v = _numeric("The correlation is 0.428.", ledger)
    assert not res.safe
    assert v.verdict is Verdict.UNGROUNDED


# ======================================================================
# 4 -- "THE" OBSERVATION HAS TO DENOTE
# ======================================================================
def test_no_record_is_named_when_several_could_be_the_one():
    """Grounding may ask "is ANY observation close enough" -- it only needs one
    to exist. Naming one has to ask "is exactly ONE", because "about 23%" sits
    within the half unit its own precision buys of BOTH a recorded 22.9 and a
    measured 23.4137, and naming the nearer would publish a measurement the run
    never made."""
    assert _fuller_record("23", [22.9, 23.4137]) is None


def test_the_uniqueness_guard_does_not_swallow_the_real_case():
    """NON-VACUITY for 4. `return None` unconditionally would pass the test
    above; this is what stops it."""
    assert _fuller_record(PADDED, [RECORD]) == RECORD


# ======================================================================
# 5 -- RED. A COINCIDENCE IS NOT A MEASUREMENT
# ======================================================================
def test_six_digits_of_agreement_between_unrelated_integers_names_nothing():
    """RED, and left red: the product is wrong here. Reproduced against the real
    engine. `_SAME_MEASUREMENT_REL` is 1e-6, so two 7-digit integers agreeing to
    six significant digits are called the same measurement. Answer "Total revenue
    is 7700000." over measured 4500000 + 3200000, beside an unrelated recorded
    7700003, is refused with "the value recorded is 7700003.0 ... Cite it as
    recorded" -- and `_gate_refusal` prints that to the model with turns left, so
    the instruction steers a correct total toward filing an order id. Sums,
    products, means and counts are not derivable (`_is_derived_number` knows four
    ops), so every one of them lands in this branch.

    The window has to be tight enough that agreement is EVIDENCE: the measured
    DABstep case agrees to 13 significant digits (relative gap 1.8e-13), this one
    to 6 (3.9e-7), and the test below fixes the other end of that interval.
    """
    assert _fuller_record("7700000", [7700003.0]) is None


def test_thirteen_digits_of_agreement_is_still_the_same_measurement():
    """NON-VACUITY for 5. Whatever tightening closes the case above must leave
    the measured one open, or the disclosure stops existing."""
    assert _fuller_record(PADDED, [RECORD]) == RECORD


# ======================================================================
# 6 -- RED. THE RECORD IS NAMED IN THE OTHER UNIT
# ======================================================================
@pytest.mark.parametrize("answer, observed", [
    ("The share is 29.57697000000%.", 0.295769700001),   # UNGROUNDED half
    ("The share is 29.6%.", 0.29576970000017),           # GROUNDED half
])
def test_the_named_record_is_in_the_units_the_figure_was_written_in(answer, observed):
    """RED, and left red: the product is wrong here. Reproduced against the real
    engine. `_number_candidates` returns the value AS RECORDED so the
    percent/proportion swap's own arithmetic is never quoted -- but the figure
    being judged is then in the OTHER unit, and the reason quotes the proportion
    while instructing "Cite it as recorded". A run that complies files a value
    100x wrong; the GROUNDED half is false as written rather than merely
    confusing, since 29.6% does not state 0.2957697 to fewer digits, it is a
    different unit. Either quote it in the figure's units or name the unit.
    """
    _, v = _numeric(answer, _ledger([observed]))
    named = _named_record(v.reason)
    assert named is not None, v.reason
    claimed = float(v.claim.text.rstrip("%"))
    assert abs(named - claimed) <= 0.01 * abs(claimed), (
        f"reason names {named} for a figure of {claimed}: " + v.reason
    )


def test_the_unit_check_holds_where_no_swap_was_applied():
    """NON-VACUITY for 6. The assertion above is not unsatisfiable: on a figure
    written in the same unit as its record, the named value already agrees."""
    _, v = _numeric(f"The answer is {PADDED}.", _ledger([RECORD]))
    named = _named_record(v.reason)
    claimed = float(v.claim.text)
    assert abs(named - claimed) <= 0.01 * abs(claimed)
