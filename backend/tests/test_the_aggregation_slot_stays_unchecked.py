"""Why `aggregation` is still UNCHECKED, pinned so it is not re-derived.

THE ROUTE THAT WAS TRIED. Three ledgers in a row named the same root cause: the
contract records which operation the answer must be, the run performed some
other one, and no check anywhere fires on that. The answer text cannot settle
it -- a bare figure never says whether it is a minimum or a total -- so the
candidate was the RUN'S OPERATIONS, which the harness records in full.

It was built as a probe and measured over 93 real (contract, run) pairs. It
found no true disagreement and would have reported ten CORRECT runs as
violations. This suite holds the two shapes that produced those false
violations, because they are structural rather than a property of that corpus,
and a builder who reaches for the same rule again should fail here rather than
re-measure it:

  1. **Selection is not a named operation.** A question asking which unit scores
     highest on an average contracts to `max`. The run computes the average --
     the operation is right there in the arguments -- and then reads the top row
     of a sorted table. Nothing names a maximum. The operation bag says one
     thing and the contract says another, and both are right.
  2. **Aggregations compose.** A count of matching records is computed as the
     sum of a boolean column. The bag says `sum`, the contract says `count`, and
     the run is correct. The contract names the aggregation of the ANSWER; the
     run records the aggregations of its STEPS.

WHAT THIS SUITE STILL PINS, NOW THAT THE SLOT IS SOMETIMES CHECKED. A later
round added arithmetic over the CITED OBSERVATION -- `check(..., cited=[...])`
-- which is a different comparison and does not touch the route this file
refutes. Every test here calls `check` with NO cited observation, so the
invariant it holds is the exact one it always held and the one the loop falls
back to: **with no observation to do arithmetic over, `aggregation` is
UNCHECKED, always, and never reaches `violations()`.** The operation bag is
still not a route, for the two structural reasons above.

GATE 2 -- THE SECOND-DOMAIN TEST. Every behaviour is asserted twice over two
domains sharing no vocabulary: a **lighthouse watch roster** (lamps, keepers,
beam rotations) and a **taxidermy studio ledger** (mounts, preparators, bench
days). Neither domain's nouns appear in `app/engines/objective.py`.

*Mutant this suite kills:* any rule that turns "the run's operations name a
different aggregation" into a `SATISFIED` or a `VIOLATED`. Both confound runs
below would take one, and both are correct answers.
"""
from __future__ import annotations

import itertools

import pytest

from app.engines.objective import (
    AGGREGATIONS, CATEGORY, NUMBER, SATISFIED, UNCHECKED, VALUE_ONLY, VIOLATED,
    Constraint, ObjectiveContract, check, violations,
)

# ======================================================================
# THE TWO DOMAINS. Same two confounds, no shared word.
# ======================================================================
#: Domain 1 -- a lighthouse watch roster.
LAMP = dict(
    contract_max=ObjectiveContract(
        question="which lamp has the longest average watch?",
        answer_type=CATEGORY, subjects=("lamp_id",), aggregation="max",
        output_format=VALUE_ONLY, parsed=True,
    ),
    contract_count=ObjectiveContract(
        question="how many watches were logged in fog?",
        answer_type=NUMBER, subjects=("watch",), aggregation="count",
        constraints=(Constraint(field="visibility", op="eq", value="fog"),),
        output_format=VALUE_ONLY, parsed=True,
    ),
    # The run BEHIND contract_max: it averages, writes the result, then reads
    # the sorted table back. `mean` is in the arguments; no maximum is.
    terms_mean_then_select=(
        "transform_data", "data/watches.csv", '{"agg": {"watch_hours": "mean"}}',
        "lamp_id", "inspect_rows", "derived/mean_watch_by_lamp.csv",
    ),
    answer_max="lamp_id 4",
    # The run BEHIND contract_count: it counts by summing a boolean.
    terms_count_by_sum=(
        "transform_data", "data/watches.csv", "visibility",
        '{"op": "derive", "name": "is_fog", "expression": "visibility == \'fog\'"}',
        '{"op": "aggregate", "agg": {"is_fog": "sum"}}',
    ),
    answer_count="61",
)

#: Domain 2 -- a taxidermy studio ledger.
MOUNT = dict(
    contract_max=ObjectiveContract(
        question="which preparator has the longest average bench time?",
        answer_type=CATEGORY, subjects=("preparator",), aggregation="max",
        output_format=VALUE_ONLY, parsed=True,
    ),
    contract_count=ObjectiveContract(
        question="how many mounts used borax?",
        answer_type=NUMBER, subjects=("mount",), aggregation="count",
        constraints=(Constraint(field="preservative", op="eq", value="borax"),),
        output_format=VALUE_ONLY, parsed=True,
    ),
    terms_mean_then_select=(
        "transform_data", "data/mounts.csv", '{"agg": {"bench_days": "mean"}}',
        "preparator", "inspect_rows", "derived/mean_bench_by_preparator.csv",
    ),
    answer_max="preparator Halvorsen",
    terms_count_by_sum=(
        "transform_data", "data/mounts.csv", "preservative",
        '{"op": "derive", "name": "is_borax", "expression": "preservative == \'borax\'"}',
        '{"op": "aggregate", "agg": {"is_borax": "sum"}}',
    ),
    answer_count="38",
)

DOMAINS = pytest.mark.parametrize("d", [LAMP, MOUNT], ids=["lighthouse", "taxidermy"])


def _slot(checks, name):
    found = [c for c in checks if c.slot == name]
    assert len(found) == 1, f"expected exactly one {name!r} check, got {found}"
    return found[0]


# ======================================================================
# THE TWO CONFOUNDS, WHICH ARE WHY THERE IS NO CHECK
# ======================================================================
@DOMAINS
def test_a_run_that_averages_then_selects_is_not_a_violation(d):
    """Confound 1: the contract says `max`, the run's operations say `mean`.

    Both are right. The average is computed by a tool that names it; the
    maximum is taken by reading the top row, which names nothing. An operation
    check would report this correct run as wrong, and it is the shape that
    produced every one of the ten false violations in the measurement.
    """
    checks = check(d["contract_max"], d["answer_max"],
                   run_terms=d["terms_mean_then_select"])
    assert _slot(checks, "aggregation").status == UNCHECKED
    assert "aggregation" not in {v.slot for v in violations(checks)}


@DOMAINS
def test_a_count_computed_as_a_sum_is_not_a_violation(d):
    """Confound 2: the contract says `count`, the run's operations say `sum`.

    Summing a boolean IS counting. Every aggregation in the enum is reachable
    from another, so the presence of one in the run's arguments is not evidence
    about the one the ANSWER is.
    """
    checks = check(d["contract_count"], d["answer_count"],
                   run_terms=d["terms_count_by_sum"])
    assert _slot(checks, "aggregation").status == UNCHECKED
    assert "aggregation" not in {v.slot for v in violations(checks)}


# ======================================================================
# THE INVARIANT, EXHAUSTIVELY -- NOT A SAMPLE
# ======================================================================
@DOMAINS
def test_the_aggregation_slot_is_unchecked_for_every_member_of_the_enum(d):
    """Every aggregation x every answer x both run shapes. No exceptions.

    A sample would let a future branch fire on one member and pass this suite.
    The enum is eleven long and the matrix is cheap, so it is exhaustive.
    """
    base = d["contract_max"]
    answers = ("", d["answer_max"], d["answer_count"], "no applicable value")
    termsets = ((), d["terms_mean_then_select"], d["terms_count_by_sum"])
    for agg, answer, terms in itertools.product(AGGREGATIONS, answers, termsets):
        contract = ObjectiveContract(
            question=base.question, answer_type=base.answer_type,
            subjects=base.subjects, aggregation=agg,
            output_format=base.output_format, parsed=True,
        )
        checks = check(contract, answer, run_terms=terms)
        slot = _slot(checks, "aggregation")
        assert slot.status == UNCHECKED, (agg, answer, slot)
        assert slot.status not in (SATISFIED, VIOLATED)
        assert "aggregation" not in {v.slot for v in violations(checks)}


@DOMAINS
def test_unchecked_says_WHICH_kind_of_unchecked_it_is(d):
    """A rate needs a denominator, so the two must be distinguishable.

    "the question fixed no aggregation" and "one was fixed and nothing here can
    verify it" are the same status and not the same fact. Measured over 95 real
    questions they are roughly half the traffic each, so folding them together
    halves every rate computed off this slot.
    """
    base = d["contract_max"]
    none_contract = ObjectiveContract(
        question=base.question, answer_type=base.answer_type,
        subjects=base.subjects, aggregation="none",
        output_format=base.output_format, parsed=True,
    )
    silent = _slot(check(none_contract, d["answer_max"]), "aggregation").detail
    spoken = _slot(check(base, d["answer_max"]), "aggregation").detail
    assert "nothing to check" in silent
    assert "not checked" in spoken.lower()
    assert silent != spoken
    # and the one that WAS fixed names it, so a reader can see which
    assert "max" in spoken


# ======================================================================
# NOTHING VETOES
# ======================================================================
@DOMAINS
def test_the_aggregation_slot_never_reaches_violations(d):
    """`violations()` is what a consumer acts on. This slot is never in it.

    Asserted over the same exhaustive matrix, because "it reports, it does not
    block" is a claim about every input and not about the two in the examples.
    """
    base = d["contract_count"]
    for agg in AGGREGATIONS:
        contract = ObjectiveContract(
            question=base.question, answer_type=base.answer_type,
            subjects=base.subjects, aggregation=agg,
            constraints=base.constraints, output_format=base.output_format,
            parsed=True,
        )
        for terms in ((), d["terms_count_by_sum"], d["terms_mean_then_select"]):
            found = {v.slot for v in violations(check(contract, "41", run_terms=terms))}
            assert "aggregation" not in found


@DOMAINS
def test_changing_only_the_aggregation_changes_only_the_aggregation_row(d):
    """The slot is inert: no other check can be steered by it.

    A rule that read the contract's aggregation while deciding a shape or a
    coverage verdict would be an aggregation check wearing another slot's name,
    and this is the assertion that catches it.
    """
    base = d["contract_count"]
    rows = {}
    for agg in AGGREGATIONS:
        contract = ObjectiveContract(
            question=base.question, answer_type=base.answer_type,
            subjects=base.subjects, aggregation=agg,
            constraints=base.constraints, output_format=base.output_format,
            parsed=True,
        )
        checks = check(contract, d["answer_count"], run_terms=d["terms_count_by_sum"])
        rows[agg] = tuple((c.slot, c.status) for c in checks if c.slot != "aggregation")
    assert len(set(rows.values())) == 1, rows


# ======================================================================
# THE FLOOR THAT WAS NOT LOWERED
# ======================================================================
@DOMAINS
def test_an_abbreviation_is_not_a_short_word_and_no_floor_reaches_it(d):
    """Why `_DISTINCTIVE_CHARS` was measured and left at 4.

    The case two ledgers blamed on the floor is a SYNONYM: the question spells
    a name out and the data abbreviates it. Every word of the spelled-out
    phrase is longer than any floor, so lowering the floor cannot reach it --
    which is the whole argument, made without naming either artifact.
    """
    from app.engines import objective as O

    spelled = "keeper attendance register" if d is LAMP else "preparator bench allocation"
    abbreviated = "kar" if d is LAMP else "pba"
    terms = (abbreviated, "read_file", f"data/{abbreviated}.csv")

    original = O._DISTINCTIVE_CHARS
    try:
        for floor in (2, 3, 4):
            O._DISTINCTIVE_CHARS = floor
            assert O._covered(abbreviated, terms), "the data does hold it"
            assert not O._phrase_covered(spelled, terms), (
                f"floor {floor} should not reach an abbreviation")
    finally:
        O._DISTINCTIVE_CHARS = original
