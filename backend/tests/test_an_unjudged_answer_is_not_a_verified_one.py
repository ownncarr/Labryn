"""A gate that judged NOTHING must not be written down as verified.

WHY. `safe` and `certifiable` are different predicates and one call site had
the weaker one. `safe` means no verdict BLOCKS -- and a text that produced no
verdicts at all satisfies that trivially. `certifiable` additionally requires
that at least one claim REACHED recorded evidence, which its own docstring
introduces with "safe and not vacuous was not enough".

Measured over the recorded corpus: 50 of 50 zero-claim gates record
`safe=True certifiable=False vacuous=True`. And zero-claim answers are not a
curiosity -- a bare categorical answer ("D", "E", a payment scheme's name)
produces no claim of any kind, and that is 9% of recorded answers. So the
evidence chain was stamping `is_verified=True` on exactly the answers the gate
had never looked at.

Two places already state the rule and the call site read neither.
`GateResult`'s own docstring opens with "Branch on `certifiable`, not `safe`:
`safe` only says nothing blocked, which is trivially true when nothing was
checkable" -- and `run_health.py` says CERTIFIED HAS ONE DEFINITION,
`gate["certifiable"]`. This test pins the second spelling out of existence.
"""
from __future__ import annotations

import pytest

from app.engines.antihallucination import AntiHallucinationEngine, EvidenceLedger


def _gate_over(text: str):
    """A gate built the way the engine builds one, with no evidence at all."""
    return AntiHallucinationEngine.check(text, EvidenceLedger())


# Two domains sharing no vocabulary. The point of the pair is that the defect
# is about the SHAPE of the answer, not its subject: a bare label carries no
# claim whichever trade it comes from.
DOMAINS = [
    pytest.param("marquetry", "Which veneer bundle warped least?", "C",
                 id="marquetry"),
    pytest.param("saltmarsh", "Which grazing block held the most sward?", "B",
                 id="saltmarsh"),
]


@pytest.mark.parametrize("_trade,_question,label", DOMAINS)
def test_a_bare_label_produces_no_claim_and_is_not_verified(_trade, _question,
                                                            label):
    """The whole defect in three assertions. The gate is SAFE, it is VACUOUS,
    and it must not be CERTIFIABLE -- because it judged nothing."""
    gate = _gate_over(label)
    assert gate.verdicts == [], (
        "if a bare label starts producing claims this test is measuring "
        "something else and must be rewritten, not deleted")
    assert gate.safe is True, "no verdict blocks, because there are no verdicts"
    assert gate.vacuous is True
    assert gate.certifiable is False, (
        "an answer the gate never looked at cannot be certified")


@pytest.mark.parametrize("_trade,_question,label", DOMAINS)
def test_the_evidence_chain_records_certifiable_not_safe(_trade, _question,
                                                         label):
    """The call site itself, by source. `is_verified=gate.safe` would stamp the
    zero-claim gate above as verified; the two predicates only differ on
    exactly these answers, so reading the weaker one is invisible until it is
    wrong."""
    import inspect

    from app.engines import fact_checker_engine

    src = inspect.getsource(fact_checker_engine)
    assert "is_verified=gate.certifiable" in src
    assert "is_verified=gate.safe" not in src, (
        "the evidence chain is back on the weaker predicate; a gate that "
        "judged nothing would be written down as verified")


def test_the_two_predicates_really_do_differ_on_this_shape():
    """NON-VACUITY. If `safe` and `certifiable` agreed everywhere, the fix
    above would be cosmetic and this suite would prove nothing."""
    empty = _gate_over("C")
    assert (empty.safe, empty.certifiable) == (True, False), (
        "the predicates agree here, so the call site could not have been "
        "wrong -- re-derive the 50-of-50 measurement before trusting this")
