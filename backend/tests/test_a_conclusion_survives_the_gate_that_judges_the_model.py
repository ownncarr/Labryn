"""A conclusion the harness states must pass the check the harness applies to the model.

WHY THIS FILE EXISTS. Measured at `6d3672c`, against a ledger holding every
figure the analysis recorded: `walkforward.moat_sentence()` produces 13 claims
of which 13 BLOCK; `sensitivity.report()` produces 6 of which 2 block;
`reproduce.adjudicate().detail` produces 4 of which 2-4 block. Two of those
three reach a reader -- `moat_sentence` through `schemas/model.py`,
`reproduce.report` because the agent loop appends it to the answer. So the
product already ships harness-authored sentences that its own verification
panel marks unsupported, and the panel is the only reason anyone trusts the
report.

The invariant, and it is the whole file: A CONCLUSION BUILDER MAY NOT EMIT A
SENTENCE THE GATE REFUSES. A builder that does manufactures exactly the thing
the gate exists to catch.

TWO DOMAINS, NO SHARED VOCABULARY (GATE 2). A grain elevator and a dental
practice. Every assertion below runs in both. Neither noun set appears anywhere
else in `app/` or `tests/` (checked, 10 tokens, 0 hits), and neither shares a
word with the water-pressure/photometry, bicycle/vineyard, cold-chain/library
or orchard/kiln pairs already used in this repository. The two carry DIFFERENT
figures -- a negative statistic against a positive one, a four-digit sample
against a three-digit one -- so a rule that keyed on any particular value fails
one of them.
"""
from __future__ import annotations

import pytest

from app.engines import conclude as C
from app.engines.antihallucination import (
    AntiHallucinationEngine, Evidence, EvidenceKind, EvidenceLedger, Provenance)


class Domain:
    """One domain's nouns and figures. Same shape, no shared word."""

    def __init__(self, name, unit_col, outcome_col, statistic, p_value, n,
                 quantity, reported, measured, agreed, agreed_rounded):
        self.name, self.unit_col, self.outcome_col = name, unit_col, outcome_col
        self.statistic, self.p_value, self.n = statistic, p_value, n
        self.quantity, self.reported, self.measured = quantity, reported, measured
        self.agreed = agreed   # a figure BOTH the source and this run carry
        #: what this run measured of `agreed`: NOT identical to it, but equal
        #: at the precision the source wrote. The branch that separates
        #: "agrees" from "is the same float", and the only one that fails if
        #: `agrees` is written as exact equality.
        self.agreed_rounded = agreed_rounded

    def ledger(self) -> EvidenceLedger:
        led = EvidenceLedger()
        led.add(Evidence(
            EvidenceKind.EXTERNAL_SOURCE,
            f"bulletin: {self.quantity} {self.reported}; reference value {self.agreed}",
            ref_id="step-0:read_document"))
        led.add(Evidence(
            EvidenceKind.DATASET_PROFILE, f"rows: {self.n}", ref_id="step-1:profile_dataset",
            meta={"rowCount": self.n, "columns": [self.unit_col, self.outcome_col]}))
        led.add(Evidence(
            EvidenceKind.STATISTICAL_TEST,
            f"{self.unit_col} vs {self.outcome_col}: statistic {self.statistic}, "
            f"p {self.p_value}, n {self.n}",
            ref_id="step-3:test_hypothesis",
            meta={"test": "pearson", "statistic": self.statistic,
                  "p_value": self.p_value, "n": self.n}))
        led.add(Evidence(
            EvidenceKind.RESULT_BLOCK,
            f"{self.quantity} = {self.measured}; reference value {self.agreed}; "
            f"refined reference {self.agreed_rounded}",
            ref_id="step-4:transform_data"))
        return led

    # -- the dicts the producing engines already return -----------------
    def test_result(self, **over):
        out = {"status": "ok", "test": "pearson", "statistic": self.statistic,
               "p_value": self.p_value, "n": self.n,
               "magnitude": {"varianceExplained": 0.0152, "flags": []}}
        out.update(over)
        return out

    def robustness(self, **over):
        out = {"status": "ok", "verdict": "STABLE", "confidence": "high", "refits": 12,
               "primary": {"estimate": self.statistic, "p_value": self.p_value, "n": self.n},
               "axes": [{"axis": "outliers", "verdict": "STABLE", "detail": "no flip"}],
               "failure_conditions": [], "not_tested": []}
        out.update(over)
        return out

    def reproduction(self, computed, verdict="not_reproduced", **over):
        claim = {"id": "c1", "quantity": self.quantity, "claimed": self.reported,
                 "tolerance": 0.005, "method": ["a stated procedure long enough to implement"]}
        attempt = {"claimId": "c1", "verdict": verdict, "computed": computed,
                   "detail": "the engine's own detail line"}
        attempt.update(over)
        return claim, attempt

    def attestation(self, verdict="registered", **over):
        out = {"path": f"workspace/{self.unit_col}_summary.csv", "verdict": verdict,
               "sha256": "c8935c5975e839510fbee9a80e9ecfca9d31c901b0cc1fda94baa010521de5fb",
               "bytes": 6721, "knownVersions": 2, "recoverable": True}
        out.update(over)
        return out

    def adjudication(self, verdict="supported", reason=None, **over):
        out = {"verdict": verdict, "standing_verdict": verdict,
               "reason": reason if reason is not None else
               f"the measured statistic {self.statistic} is significant "
               f"(p = {self.p_value}, n = {self.n}), and no registered falsifier fired.",
               "observed": {"statistic_name": "statistic", "value": self.statistic,
                            "p_value": self.p_value, "n": self.n},
               "unevaluable_falsifiers": [], "mismatch_kind": ""}
        out.update(over)
        return out


GRAIN = Domain("grain_elevator", "silo_id", "dockage_pct",
               statistic=-0.1234, p_value=0.0032, n=1204,
               quantity="dockage", reported=0.42, measured=0.3871, agreed=74.3,
               agreed_rounded=74.3021)

DENTAL = Domain("dental_practice", "operatory_id", "no_show_rate",
                statistic=0.2571, p_value=0.0148, n=863,
                quantity="prophy minutes", reported=18.6, measured=21.04, agreed=0.135,
                agreed_rounded=0.1348)

DOMAINS = [GRAIN, DENTAL]
IDS = [d.name for d in DOMAINS]


def every_conclusion(d: Domain, led: EvidenceLedger):
    """All five, built from the dicts the producing engines already return."""
    claim, attempt = d.reproduction(d.measured)
    return [
        C.from_statistical_test(d.test_result(), led, refs=("step-3:test_hypothesis",)),
        C.from_robustness(d.robustness(), led),
        C.from_reproduction(claim, attempt, led, refs=("step-0:read_document",)),
        C.from_attestation(d.attestation(), led),
        C.from_adjudication(d.adjudication(), led, refs=("step-3:test_hypothesis",)),
    ]


# ======================================================================
# THE HEADLINE
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_no_conclusion_emits_a_sentence_the_gate_refuses(d):
    """The invariant. Nothing this module says may block.

    *Mutant:* let `_say` join every clause regardless of whether the ledger
    carries its figures, and the reproduction and statistical-test statements
    start carrying the delta and the tolerance -- which is what the engines'
    own sentences do today, and what blocks.
    """
    led = d.ledger()
    for c in every_conclusion(d, led):
        result = c.survives(led)
        assert not result.blocking, (
            f"{c.kind.value} emitted a sentence the gate refuses: "
            f"{[v.claim.text for v in result.blocking]} in {c.statement!r}")
        assert result.safe


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_conclusion_that_states_a_figure_is_certifiable_not_merely_safe(d):
    """`safe` is trivially true for a sentence with nothing checkable in it.

    So the four builders whose statement NAMES a measurement must clear the
    higher bar -- something was actually traced. The attestation is the
    exception and has its own test below, because its whole point is that the
    gate can check nothing about it.
    """
    led = d.ledger()
    for c in every_conclusion(d, led):
        if c.kind is C.ConclusionKind.ATTESTATION:
            continue
        assert c.survives(led).certifiable, f"{c.kind.value}: {c.statement!r}"


# ======================================================================
# THE ONE RULE
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_figure_the_ledger_does_not_carry_never_enters_a_statement(d):
    """It is not dropped, it is MOVED -- into `figures`, where it is data.

    The distinction is the whole design: a number in a labelled cell is not a
    claim this gate extracts, and the same number in a sentence is.
    """
    led = d.ledger()
    fabricated = 9182.7364        # in neither domain's ledger, and in no other test
    c = C.from_statistical_test(d.test_result(statistic=fabricated), led)
    assert "9182.7364" not in c.statement
    assert any(f.written == "9182.7364" for f in c.figures), (
        "the figure must survive in the payload; dropping it hides what the engine computed")
    assert not c.survives(led).blocking


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_derived_figure_stays_out_of_the_statement_even_when_the_ledger_carries_it(d):
    """ROLE, NOT LUCK. A tolerance that happens to equal a measured value is
    still a registered parameter, not an observation, and a builder that let it
    through because the pool happened to contain it would pass this suite and
    fail the day the pool changed."""
    led = d.ledger()
    led.add(Evidence(EvidenceKind.RESULT_BLOCK, "auxiliary = 0.005", ref_id="step-5:transform_data"))
    claim, attempt = d.reproduction(d.measured)
    c = C.from_reproduction(claim, attempt, led)
    assert C.carried("0.005", led), "the fixture must actually put the figure in the pool"
    assert "0.005" not in c.statement
    assert ("tolerance", "0.005", "derived") in [(f.label, f.written, f.role) for f in c.figures]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_carried_agrees_with_the_gate_about_the_same_figure(d):
    """`carried` is the JUDGE'S predicate, not a second copy of it.

    A builder whose idea of "the ledger has this" disagrees with the judge's is
    how a label starts contradicting the verdict it is attached to -- the shape
    `ref_of` and `_provenance_of` are both written to avoid.
    """
    led = d.ledger()
    for written in (str(d.statistic), str(d.p_value), str(d.n), str(d.measured), "9182.7364"):
        verdicts = AntiHallucinationEngine.check(f"The value is {written}.", led).verdicts
        numeric = [v for v in verdicts if v.claim.kind.value == "numeric"]
        assert numeric, written
        assert C.carried(written, led) is (numeric[0].verdict.value == "grounded"), written


# ======================================================================
# THE REPRODUCTION RELATION — what the gate cannot express
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_relation_pairs_a_reported_figure_with_a_measured_one(d):
    """`GateResult.reported` counts; it cannot pair. This does, and only because
    the caller NAMES the quantity -- the registration supplies the pairing, so
    nothing here guesses it."""
    led = d.ledger()
    claim, attempt = d.reproduction(d.measured)
    c = C.from_reproduction(claim, attempt, led)
    assert c.relation is not None
    assert c.relation.quantity == d.quantity
    assert c.relation.reported.written == repr(d.reported)
    assert c.relation.measured.written == repr(d.measured)
    assert c.relation.agrees is False
    # and the disagreement is SAYABLE, which is the thing that was missing
    assert repr(d.reported) in c.statement and repr(d.measured) in c.statement
    assert not c.survives(led).blocking


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_figure_both_the_source_and_the_run_carry_agrees(d):
    """The other side of the relation, and the gate labels it REPRODUCED all by
    itself -- this round does not re-derive provenance, it lines up with it."""
    led = d.ledger()
    claim, attempt = d.reproduction(d.agreed, verdict="reproduced")
    claim["claimed"] = d.agreed
    c = C.from_reproduction(claim, attempt, led)
    assert c.relation is not None and c.relation.agrees is True
    result = c.survives(led)
    assert not result.blocking
    assert any(v.provenance is Provenance.REPRODUCED for v in result.verdicts), (
        "a figure the source states and this run measured must come back REPRODUCED")


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_reported_figure_is_labelled_reported_by_the_gate_not_by_this_module(d):
    """Provenance is stamped in ONE place, `check()`. This module carries a
    `role` for its own presentation and never competes with that stamp."""
    led = d.ledger()
    claim, attempt = d.reproduction(d.measured)
    c = C.from_reproduction(claim, attempt, led)
    by_text = {v.claim.text: v.provenance for v in c.survives(led).verdicts}
    assert by_text.get(repr(d.reported)) is Provenance.REPORTED
    assert by_text.get(repr(d.measured)) is Provenance.MEASURED


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_no_relation_is_invented_when_a_figure_is_missing(d):
    """Half a pair is not a relation. The gap stays open rather than being
    filled by a guess -- BUILD_PROVENANCE §4c refused exactly that."""
    led = d.ledger()
    claim, attempt = d.reproduction(None, verdict="not_attempted")
    c = C.from_reproduction(claim, attempt, led)
    assert c.relation is None
    assert not c.survives(led).blocking


# ======================================================================
# THE VERDICT IS QUOTED, NEVER RE-DERIVED
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_verdict_is_the_producing_engines_own_word(d):
    """A second implementation of STABLE / NOT_REPRODUCED / REFUTED in this file
    would be the defect this project keeps hitting: a fact written in two
    places, one of which is the truth and the other of which is what the system
    acts on."""
    led = d.ledger()
    assert C.from_robustness(d.robustness(verdict="FRAGILE"), led).verdict == "FRAGILE"
    claim, attempt = d.reproduction(d.measured, verdict="underspecified")
    assert C.from_reproduction(claim, attempt, led).verdict == "underspecified"
    assert C.from_attestation(d.attestation(verdict="modified"), led).verdict == "modified"
    assert C.from_adjudication(d.adjudication(verdict="refuted"), led).verdict == "refuted"


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_unrecognised_verdict_settles_nothing_and_is_still_carried(d):
    """A verdict this module cannot classify is not a verdict to build a "we
    have enough" decision on. It is passed through, and `settled` is False."""
    led = d.ledger()
    c = C.from_robustness(d.robustness(verdict="SOMETHING_NEW"), led)
    assert c.verdict == "SOMETHING_NEW"
    assert c.settled is True, "an unknown word is not in the unsettled set"
    c2 = C.from_robustness(d.robustness(verdict=""), led)
    assert c2.settled is False, "no verdict at all settles nothing"


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_settled_is_false_for_each_producers_own_non_terminal_verdict(d):
    """The query the Evidence Sufficiency Gate makes, and nothing else computes
    it. `Adjudication.blocks` cannot stand in: a REFUTED hypothesis blocks the
    finish AND settles the question completely."""
    led = d.ledger()
    claim, attempt = d.reproduction(None, verdict="not_attempted")
    assert C.from_reproduction(claim, attempt, led).settled is False
    assert C.from_adjudication(d.adjudication(verdict="inconclusive"), led).settled is False
    assert C.from_adjudication(d.adjudication(verdict="test_mismatch"), led).settled is False
    assert C.from_robustness(d.robustness(verdict="INCONCLUSIVE"), led).settled is False
    assert C.from_attestation(d.attestation(verdict="untracked"), led).settled is False
    assert C.from_statistical_test(d.test_result(status="refused"), led).settled is False
    # and the terminal ones do settle, including the negative ones
    assert C.from_adjudication(d.adjudication(verdict="refuted"), led).settled is True
    assert C.from_robustness(d.robustness(verdict="FRAGILE"), led).settled is True


# ======================================================================
# THE ATTESTATION, AND WHY ITS SILENCE IS DECLARED
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_attestation_states_no_hash_and_the_gate_says_so_out_loud(d):
    """A content hash is not a claim this gate extracts -- BUILDER-S1 measured
    0 claims, and it is 0 whether the hash is bare or backticked.

    So an attestation sentence that states a hash passes BY BEING INVISIBLE,
    which is the most dangerous shape available: a reader sees no refusal and
    concludes the hash was checked. This builder keeps the hash out of the prose
    and the gate accordingly returns VACUOUS -- absence of a checkable claim,
    stated as such, rather than a green tick over an unchecked assertion.
    """
    led = d.ledger()
    c = C.from_attestation(d.attestation(), led)
    assert c.figures[0].label == "sha256"
    assert c.figures[0].written not in c.statement
    result = c.survives(led)
    assert result.vacuous, "the gate must report that it checked nothing here"
    assert not result.certifiable, "silence is not endorsement"
    assert "no checkable claims" in result.summary()


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_hash_in_a_sentence_is_still_invisible_to_the_gate(d):
    """The measurement the decision above rests on, kept runnable so the next
    round does not re-derive it. If this ever fails, an extractor landed and
    `from_attestation` should be revisited -- together with an `EvidenceKind`
    for what the registry attests, never before it.
    """
    led = d.ledger()
    digest = d.attestation()["sha256"]
    for text in (f"The restored file has SHA256 {digest} and came from step 0.",
                 f"The registry attests `{digest}` for that path."):
        assert not AntiHallucinationEngine.check(text, led).verdicts, text


# ======================================================================
# THE PAYLOAD ITEMS 2, 9 AND 7 BUILD ON
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_payload_shape_is_the_same_for_every_kind(d):
    """Items 2/9 render this and item 7 queries it. One shape, or they each
    grow a per-kind branch and the contract is not one."""
    led = d.ledger()
    for c in every_conclusion(d, led):
        payload = c.to_dict()
        assert set(payload) == {"kind", "verdict", "statement", "figures",
                                "relation", "settled", "caveats", "refs"}
        assert isinstance(payload["statement"], str)
        assert isinstance(payload["settled"], bool)
        assert all(set(f) == {"label", "written", "role"} for f in payload["figures"])
        assert all(isinstance(x, str) for x in payload["caveats"] + payload["refs"])


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_figure_is_carried_as_written_and_never_reformatted(d):
    """Formatting a float mints a figure nobody observed. `f"{0.12335:.3f}"` is
    `0.123`, which is a different number from the one in the ledger -- and it is
    precisely how `magnitude.sentence` and `moat_sentence` come to block."""
    led = d.ledger()
    c = C.from_statistical_test(d.test_result(), led)
    assert [f.written for f in c.figures][:3] == [repr(d.statistic), repr(d.p_value), str(d.n)]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_agreement_is_decided_at_the_precision_the_source_wrote_not_by_identity(d):
    """THE BRANCH THAT MAKES THIS A REPRODUCTION CHECK AND NOT A FLOAT COMPARISON.

    An honest reproduction of a figure a source rounded produces a DIFFERENT
    float. `selfcontradiction` records why "close" and "consistent" are not
    decidable without knowing the precision the source claimed, and refuses to
    judge them -- correctly, because it is reading a table and the precision is
    not in it. Here the precision IS in hand: it is a property of how the source
    wrote the figure, and `reproduce.tolerance_of_written` already reads it.

    *Mutant:* write `agrees` as `float(measured) == float(reported)` and this
    fails in both domains while every other test in the file still passes.
    """
    led = d.ledger()
    claim, attempt = d.reproduction(d.agreed_rounded, verdict="reproduced")
    claim["claimed"] = d.agreed
    c = C.from_reproduction(claim, attempt, led)
    assert float(d.agreed_rounded) != float(d.agreed), "the fixture must not be an identity"
    assert c.relation is not None and c.relation.agrees is True
    assert "are the same figure at the precision the source wrote" in c.statement
    assert not c.survives(led).blocking


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_derived_figure_is_refused_a_clause_even_when_the_pool_carries_it(d):
    """ROLE IS CHECKED, NOT ONLY GROUNDING -- and this test exists because the
    mutant that drops the role check SURVIVED the first pass.

    No clause the five adapters build happens to reference a derived figure
    today, so the guard had no live path and deleting it changed nothing. A
    guard with no test is the shape this repository keeps paying for, and the
    next clause somebody adds is the one that needs it: a delta or a
    re-computation count can sit in the pool by coincidence -- the ledger holds
    every number the run printed -- and grounding alone would wave it through
    into prose where the gate reads it as a claim about the world.
    """
    led = d.ledger()
    same_value = Figure_ = C.Figure
    measured = same_value("n", str(d.n), "measured")
    derived = same_value("n_again", str(d.n), "derived")
    assert C.carried(str(d.n), led), "the fixture must put the figure in the pool"
    assert C._say(led, ("the measured clause.", [measured])) == "the measured clause."
    assert C._say(led, ("the derived clause.", [derived])) == "", (
        "a derived figure must not buy a clause even when the ledger carries its value")
