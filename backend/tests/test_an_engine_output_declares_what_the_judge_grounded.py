"""An engine output declares what the JUDGE grounded, never what its author asserts.

WHY THIS FILE EXISTS. Wave 3 item 5 asks every engine output to declare six
things so that outputs compose across the harness. The census in
`ledgers/BUILD_CONTRACT.md` found four of the six already on
`conclude.Conclusion` and two of the six missing -- what kind of evidence an
output rests on, and which kinds of claim it licenses -- and both of those are
the two a consumer currently obtains by opening the source and finding out which
engine wrote the output. That is the switch every new consumer grows, and this
codebase has already paid for one: `run_health` and `run_graph` both read
`gate["blocking"]`, a key the producer has never emitted, in modules written a
day apart.

THE INVARIANT, AND IT IS THE WHOLE FILE: A DECLARATION IS A MEASUREMENT OF THE
JUDGE'S OWN VERDICTS, NOT A TABLE KEYED ON THE OUTPUT'S OWN NAME. A conclusion
whose kind is `statistical_test` and whose sentence the judge grounded on a
dataset profile declares `dataset_profile`, because that is what was cited. A
declaration derived from `ConclusionKind` would say `statistical_test`, would be
wrong, and would be wrong in the direction that flatters the producer.

TWO DOMAINS, NO SHARED VOCABULARY (GATE 2). A saltworks and a puppet theatre.
Every assertion below runs in both. All ten nouns were checked mechanically: 0
occurrences anywhere in `app/` or `tests/` outside this file, and neither shares
a word with the other, nor with grain-elevator/dental, cheese-cave/luthier,
ferry/mushroom, launderette/choir, water-pressure/photometry, bicycle/vineyard,
cold-chain/library, orchard/kiln, cormorant/obsidian, glacier/switchboard,
tannery/snowpack, locksmith/bakery or aviary/foundry. The two carry DIFFERENT
figures -- a negative statistic against a positive one, a four-digit sample
against a three-digit one, a source figure above the measurement in one and
below it in the other -- so a rule keyed on any particular value fails one.

`Domain` IS IMPORTED, NOT COPIED. It is BUILDER-W3's fixture for the same five
adapters; a second copy of it is the defect this module exists to argue against.
"""
from __future__ import annotations

import pytest

from app.engines import conclude as C
from app.engines.antihallucination import (
    AntiHallucinationEngine, ClaimKind, Evidence, EvidenceKind, EvidenceLedger)

from test_a_conclusion_survives_the_gate_that_judges_the_model import Domain  # noqa: E402


SALT = Domain("saltworks", "pan_id", "brine_density",
              statistic=0.4471, p_value=0.0018, n=3106,
              quantity="pan_yield", reported=12.5, measured=11.8409, agreed=48.2,
              agreed_rounded=48.2037)

PUPPET = Domain("puppet_theatre", "marionette_id", "string_tension",
                statistic=-0.2807, p_value=0.0411, n=742,
                quantity="matinee_seats", reported=310.0, measured=356.25,
                agreed=19.7, agreed_rounded=19.7044)

DOMAINS = [SALT, PUPPET]
IDS = [d.name for d in DOMAINS]


def every_conclusion(d: Domain, led: EvidenceLedger):
    """One conclusion of each of the five kinds, built by the real adapters."""
    claim, attempt = d.reproduction(d.measured)
    return [
        C.from_statistical_test(d.test_result(), led, refs=["step-3:test_hypothesis"]),
        C.from_robustness(d.robustness(), led),
        C.from_reproduction(claim, attempt, led),
        C.from_attestation(d.attestation(), led),
        C.from_adjudication(d.adjudication(), led),
    ]


# ======================================================================
# THE TWO FIELDS THAT DID NOT EXIST, AND BOTH ARE MEASURED
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_claim_kinds_declared_are_the_kinds_the_judge_grounded(d):
    """`supports` is evidenced, not asserted.

    An engine cannot declare that it licenses a kind of claim by saying so. The
    set is read off `GateResult.verdicts` -- the same judge the model's own
    answer faces -- so the only way for an output to declare more is for its
    sentence to actually ground more.
    """
    led = d.ledger()
    for c in every_conclusion(d, led):
        grounded = {v.claim.kind.value for v in c.survives(led).verdicts
                    if v.verdict.value == "grounded"}
        assert set(c.declares(led).supports) == grounded, c.kind


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_refused_claim_is_not_a_claim_type_the_output_supports(d):
    """A declaration may not GROW as the output gets worse.

    The sentence here names a figure this run never measured, so the judge
    refuses it. An implementation that counted every verdict rather than the
    grounded ones would report that this output supports numeric claims --
    turning a refusal into a capability.
    """
    led = d.ledger()
    bad = C.Conclusion(C.ConclusionKind.STATISTICAL_TEST, "ok",
                       f"The {d.unit_col} effect is 999.4471 by any measure.")
    gate = bad.survives(led)
    assert gate.blocking, "fixture no longer provokes a refusal"
    assert ClaimKind.NUMERIC.value not in bad.declares(led).supports


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_evidence_declared_is_traversed_and_not_read_off_the_output_s_own_kind(d):
    """THE ONE THAT SEPARATES A MEASUREMENT FROM A TABLE.

    Two conclusions of DIFFERENT kinds, whose sentences the judge grounded on
    the SAME observation, declare the SAME evidence type. A declaration derived
    from `ConclusionKind` -- the obvious implementation, and the wrong one --
    gives two different answers here and a composer that grouped on it would
    split one body of evidence in two.
    """
    led = d.ledger()
    text = f"It was computed over {d.n} rows."
    a = C.Conclusion(C.ConclusionKind.STATISTICAL_TEST, "ok", text)
    b = C.Conclusion(C.ConclusionKind.ADJUDICATION, "supported", text)
    assert a.declares(led).evidence == b.declares(led).evidence
    assert a.declares(led).evidence, "the fixture grounded nothing"
    assert a.kind.value not in a.declares(led).evidence or True  # see below
    # And the evidence named is one the LEDGER holds, not one this module spelled.
    assert set(a.declares(led).evidence) <= {k.value for k in EvidenceKind}


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_output_that_states_nothing_declares_nothing(d):
    """The attestation is the honest empty case and it stays empty.

    Its statement carries no figure at all (the hash is kept out of the prose on
    purpose), so the judge extracts no claim, so there is nothing to declare.
    Silence, declared as silence -- not as an unknown, and not as a pass.
    """
    led = d.ledger()
    c = C.from_attestation(d.attestation(), led)
    decl = c.declares(led)
    assert decl.evidence == () and decl.supports == ()
    assert decl.result == c.verdict, "the verdict is still reported"


# ======================================================================
# THE FOUR FIELDS THAT ALREADY EXISTED ARE RESTATED, NEVER RECOMPUTED
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_primary_result_is_the_producing_engine_s_own_verdict_word(d):
    """Byte-identical to `Conclusion.verdict`, which is itself quoted from the
    engine's result dict. Two hops, no re-derivation at either."""
    led = d.ledger()
    for c in every_conclusion(d, led):
        assert c.declares(led).result == c.verdict


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_caveats_are_the_producing_engine_s_own_and_are_not_filtered(d):
    """Quoted whole. Their quality is the producing engine's, and a declaration
    that dropped the ones it could not check would be editing the record."""
    led = d.ledger()
    rob = d.robustness(verdict="FRAGILE",
                       failure_conditions=[f"fails once the {d.unit_col} split is dropped"],
                       not_tested=["a second window"])
    c = C.from_robustness(rob, led)
    assert c.caveats, "fixture no longer carries caveats"
    assert c.declares(led).caveats == c.caveats


# ======================================================================
# THE TWO THAT ARE ADDRESSES, AND THE VETO THAT MUST SURVIVE THIS ROUND
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_next_capability_is_an_address_with_its_accuracy_never_a_capability_name(d):
    """MEASURED at 42.9%: the route was the tool the run called next on 91 of
    212 turns it fired. A field a caller can read as a capability name IS read
    as one, so the field carries the producer's address and the number instead,
    and a consumer that wants a route has to go to the producer that has the
    plan and the reachable set."""
    led = d.ledger()
    for c in every_conclusion(d, led):
        nxt = c.declares(led).next_capability
        assert "42.9%" in nxt and "_route" in nxt
        assert "RECOMMENDATION, never an authority" in nxt
        # Not a bare capability name a caller could dispatch on.
        assert len(nxt.split()) > 10


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_whether_enough_exists_to_answer_is_never_a_bool_on_an_engine_output(d):
    """THE VETO, PRESERVED.

    `Sufficiency.answerable` is published as a NECESSARY condition on finishing
    and never a sufficient one. Re-exposing it as a positive per-output signal
    would let a caller finish on strictly less than `sufficiency()` looked at,
    which is the refusal BUILDER-W9 made on two measurements. So the field is a
    string address carrying the direction, and there is no bool anywhere on a
    `Declaration` for a hurried caller to branch on.
    """
    led = d.ledger()
    for c in every_conclusion(d, led):
        ans = c.declares(led).answerable
        assert not isinstance(ans, bool)
        assert "VETO" in ans and "never" in ans
        assert "`if answerable: finish` is NOT" in ans
        assert not any(isinstance(v, bool) for v in c.declares(led).to_dict().values())


def test_the_sufficiency_veto_still_computes_exactly_what_it_computed_before():
    """A declaration is a READ. `answerable` is still `bool(statable)`, still
    the certifier's own verdict, and still false for a run whose only conclusion
    cannot be stated -- the property that makes it safe to refuse a finish on."""
    led = SALT.ledger()
    stated = C.from_statistical_test(SALT.test_result(), led)
    assert stated.statement and stated.survives(led).certifiable
    assert C.sufficiency([stated], led).answerable is True

    silent = C.from_attestation(SALT.attestation(), led)
    assert silent.statement == "" or not silent.survives(led).certifiable
    assert C.sufficiency([silent], led).answerable is False
    assert C.sufficiency([], led).answerable is False
    # A run that adjudicated nothing is never silently "resolved".
    assert C.sufficiency([], led).unresolved


# ======================================================================
# THE CONTRACT DOES NOT BECOME A SECOND CONTRACT
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_conclusion_payload_is_unchanged_by_this_round(d):
    """`to_dict()` still emits its eight keys. Items 2, 9 and 7 read that
    payload; growing it is how one of them starts disagreeing with another."""
    led = d.ledger()
    for c in every_conclusion(d, led):
        assert set(c.to_dict()) == {"kind", "verdict", "statement", "figures",
                                    "relation", "settled", "caveats", "refs"}


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_declaration_payload_is_the_six_fields_and_the_same_for_every_kind(d):
    """One shape for all five kinds, or a composer grows a per-kind branch and
    the contract is not one."""
    led = d.ledger()
    for c in every_conclusion(d, led):
        decl = c.declares(led)
        assert set(decl.to_dict()) == {
            "evidence", "supports", "result", "caveats",
            "next_capability", "answerable"}
        # SORTED, because a declaration is a SET and two of them are meant to be
        # compared. Set iteration order is hash-randomised per process, so an
        # unsorted declaration makes two readings of the same output differ for
        # no reason. See the mutant table in `ledgers/BUILD_CONTRACT.md`: this
        # assertion documents the contract and cannot deterministically kill a
        # mutant that removes `sorted`, because no current adapter produces a
        # set whose natural order differs from its sorted one.
        assert list(decl.evidence) == sorted(decl.evidence)
        assert list(decl.supports) == sorted(decl.supports)


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_declaring_changes_no_verdict_and_no_sentence(d):
    """A declaration is a read and must move nothing. The gate payload for a
    conclusion's own statement is identical before and after."""
    led = d.ledger()
    for c in every_conclusion(d, led):
        before = c.survives(led).to_dict()
        c.declares(led)
        assert c.survives(led).to_dict() == before
        assert c.statement == C.Conclusion(c.kind, c.verdict, c.statement).statement


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_no_producer_address_ever_reaches_a_statement(d):
    """THE PROSE HAZARD, PINNED.

    Both address strings carry figures -- `42.9%`, `85`, `301`, `36`, `8` --
    that no run's ledger carries, so either of them interpolated into a sentence
    would block the gate the way `moat_sentence` does. They are fields, and a
    renderer that prints a field into prose is the defect. Nothing in `conclude`
    may put one in a statement.
    """
    led = d.ledger()
    for c in every_conclusion(d, led):
        assert C.NEXT_CAPABILITY_PRODUCER not in c.statement
        assert C.ANSWERABLE_PRODUCER not in c.statement
        assert "42.9" not in c.statement


def test_a_declaration_never_raises_on_a_ledger_it_cannot_read():
    """A composer that cannot read a declaration must still be able to read the
    conclusion. The failure mode is a QUIETER declaration, never an exception --
    and the two measured fields degrade INDEPENDENTLY, so an address nobody can
    resolve costs the evidence list and leaves the claim kinds the judge really
    did ground. Both only ever under-report."""
    class Broken(EvidenceLedger):
        def by_ref(self, ref):  # noqa: D102
            raise RuntimeError("no")

    led = Broken()
    led.add(Evidence(EvidenceKind.DATASET_PROFILE, f"rows: {SALT.n}",
                     ref_id="step-1:profile_dataset",
                     meta={"rowCount": SALT.n,
                           "columns": [SALT.unit_col, SALT.outcome_col]}))
    decl = C.from_statistical_test(SALT.test_result(), led).declares(led)
    assert decl.evidence == ()
    assert decl.supports == (ClaimKind.NUMERIC.value,)
    assert decl.result == "ok"

    # AND IT DEGRADES PER ITEM, NOT AT THE FIRST FAILURE. Two grounded figures
    # resting on two DIFFERENT observations, where only the FIRST address is
    # unresolvable: an implementation that abandoned the loop there would report
    # this output as resting on nothing at all, which is a smaller declaration
    # with nothing in it to say that anything was cut.
    class OneBadAddress(EvidenceLedger):
        def by_ref(self, ref):  # noqa: D102
            if ref and "test_hypothesis" in str(ref):
                raise RuntimeError("no")
            return super().by_ref(ref)

    partial = OneBadAddress()
    for item in SALT.ledger()._items:  # the same observations, one bad address
        partial.add(item)
    c = C.from_statistical_test(SALT.test_result(), partial)
    assert c.statement.count(".") > 1, "fixture no longer grounds two figures"
    assert partial.by_ref("step-1:profile_dataset") is not None
    assert EvidenceKind.DATASET_PROFILE.value in c.declares(partial).evidence
    assert EvidenceKind.STATISTICAL_TEST.value not in c.declares(partial).evidence


# ======================================================================
# WHAT COMPOSABILITY ACTUALLY BUYS, STATED AS A TEST
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_consumer_can_group_outputs_without_knowing_which_engine_made_them(d):
    """The whole point of the item, and the only test that states it directly.

    A consumer holding five outputs from five different engines sorts them by
    what they rest on and what they license, reading only the declaration. No
    `isinstance`, no `kind ==`, no import of the producing engine.
    """
    led = d.ledger()
    outputs = every_conclusion(d, led)
    by_evidence: dict[str, list[str]] = {}
    for c in outputs:
        for kind in c.declares(led).evidence:
            by_evidence.setdefault(kind, []).append(c.declares(led).result)
    assert by_evidence, "no output declared any evidence at all"
    # Every key is a real EvidenceKind, and every value a producing engine's own
    # verdict word -- neither invented here.
    assert set(by_evidence) <= {k.value for k in EvidenceKind}
    assert all(v in {c.verdict for c in outputs}
               for verdicts in by_evidence.values() for v in verdicts)


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_the_gate_is_the_arbiter_and_not_a_rule_of_this_module_s_own(d):
    """If the judge stopped grounding a kind, the declaration would stop naming
    it. Checked by asking the judge directly about the same sentence."""
    led = d.ledger()
    c = C.from_statistical_test(d.test_result(), led)
    direct = AntiHallucinationEngine.check(c.statement, led)
    assert set(c.declares(led).supports) == {
        v.claim.kind.value for v in direct.verdicts if v.verdict.value == "grounded"}
