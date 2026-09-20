"""`finish_with_claims`: what a DECLARED binding proves, and what it does not.

The failure this closes: a run answered with a figure that was real, measured
by that run, and traceable to the step that produced it -- and it was the wrong
QUANTITY. The gate certified it, because "this figure is grounded" and "this
figure answers the question" were one boolean.

So the three tiers are tested SEPARATELY, and the third is tested for being
absent. A test asserting `slotVerified is True` anywhere would be asserting
that this round built something it did not build.

TWO DOMAINS, SHARING NO VOCABULARY -- an oyster hatchery and a stained-glass
studio. Same operation, different nouns: pass on one and fail on the other
means the code learned a domain rather than an operation. Every behaviour below
is asserted in both.
"""
import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import (
    AntiHallucinationEngine, Evidence, EvidenceKind, EvidenceLedger, text_carries,
)
from app.engines.objective import ObjectiveContract

# ======================================================================
# THE TWO DOMAINS
# ======================================================================
HATCHERY = {
    "name": "hatchery",
    # The shape of the failure in this domain's words: tanks, a running cost
    # each, sorted descending, and a question that asked for the LOWEST -- so
    # the figure that answers it and the figure the run sorted on are both
    # real, and only one of them is the answer.
    "observation": (
        "sortedBy: running_cost\ndescending: true\ntotalRows: 3\n"
        "columns[2]: tank,running_cost\n"
        "rows[3]{tank,running_cost}:\n"
        "  spat_a,4120.5517\n  spat_b,981.4408\n  spat_c,318.0072\n"
    ),
    "ref": "step-4:inspect_rows",
    "slot": "running_cost",
    "value": "318.01",
    "absent": "12.44",
    "answer": "spat_c, at 318.01 per month.",
    "contract_subjects": ("tank", "running cost"),
    "other_field": "larval_density",
}
GLASS = {
    "name": "glass_studio",
    "observation": (
        "sortedBy: solder_metres\ndescending: true\ntotalRows: 3\n"
        "columns[2]: panel,solder_metres\n"
        "rows[3]{panel,solder_metres}:\n"
        "  rose_light,77.8100\n  lancet,19.6640\n  quatrefoil,6.2503\n"
    ),
    "ref": "step-4:inspect_rows",
    "slot": "solder_metres",
    "value": "6.25",
    "absent": "48.9",
    "answer": "The quatrefoil panel, at 6.25 metres of solder.",
    "contract_subjects": ("panel", "solder metres"),
    "other_field": "glazing_hours",
}
DOMAINS = [HATCHERY, GLASS]
IDS = [d["name"] for d in DOMAINS]


def _loop_with(domain, cites, *, unanswered=(), contract=None, extra=()):
    """A loop holding one recorded observation and one declaration.

    The ledger is built the way `_execute` builds it: `ref_id` is
    `step-{i}:{tool}`, the space `Evidence.ref_id` fills and `supporting_ref`
    points into.
    """
    loop = AgentLoop(project_id="proj-" + domain["name"])
    loop.ledger = EvidenceLedger([
        Evidence(kind=EvidenceKind.REPLAYED_DERIVATION,
                 content=domain["observation"], ref_id=domain["ref"]),
        *extra,
    ])
    loop._cites = list(cites)
    loop._unanswered_slots = list(unanswered)
    if contract is not None:
        loop._objective_contract = contract
    return loop


def _one(domain, **kw):
    return {"slot": domain["slot"], "ref": domain["ref"],
            "value": domain["value"], **kw}


# ======================================================================
# TIER 1 -- grounded: the harness re-read the cited observation
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_cite_to_the_observation_that_carries_the_figure_is_grounded(d):
    loop = _loop_with(d, [_one(d)])
    row = loop._declared_bindings(d["answer"])["cites"][0]
    assert row["refResolved"] is True
    assert row["grounded"] is True
    assert row["notes"] == []


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_figure_the_cited_observation_does_not_carry_is_not_grounded(d):
    """THE POINT OF CITING ONE OBSERVATION RATHER THAN THE LEDGER.

    The gate asks whether ANY grounding evidence carries the figure. A cite
    names ONE, so a figure measured somewhere else in the run does not make
    this binding true -- and a figure attached to the wrong measurement is the
    failure the whole feature exists to make visible.
    """
    loop = _loop_with(
        d, [_one(d, value=d["absent"])],
        extra=[Evidence(kind=EvidenceKind.REPLAYED_DERIVATION,
                        content="a different step measured " + d["absent"],
                        ref_id="step-9:transform_data")])
    row = loop._declared_bindings(d["answer"] + " " + d["absent"])["cites"][0]
    assert row["refResolved"] is True
    assert row["grounded"] is False, (
        "the figure is in the LEDGER but not in the observation the model cited")


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_ref_that_resolves_to_nothing_is_reported_and_does_not_block(d):
    loop = _loop_with(d, [_one(d, ref="step-77:inspect_rows")])
    row = loop._declared_bindings(d["answer"])["cites"][0]
    assert row["refResolved"] is False
    assert row["grounded"] is False
    assert any("resolves to no recorded observation" in n for n in row["notes"])


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_citing_an_observation_that_grounds_nothing_is_its_own_finding(d):
    """NOT the same finding as "your number is not in there", and the two are
    reported apart because they lead a reader to different fixes."""
    loop = _loop_with(
        d, [_one(d, ref="step-2:run_python")],
        extra=[Evidence(kind=EvidenceKind.SANDBOX_STDOUT,
                        content=d["observation"], ref_id="step-2:run_python")])
    row = loop._declared_bindings(d["answer"])["cites"][0]
    assert row["grounded"] is True, "the text really does carry the figure"
    assert any("grounds nothing" in n for n in row["notes"]), (
        "and the observation it came from cannot support a claim, which is a "
        "different fact and has to be said separately")


# ======================================================================
# TIER 2 vs TIER 3 -- declared is not verified, and is never rendered as it
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_slot_verified_is_never_true_because_nothing_can_verify_it(d):
    """The tier this round did NOT build, asserted absent.

    `objective.check` settled the discipline: an unexaminable slot is reported
    as unexamined, never as satisfied. Folding `slotDeclared` into `grounded`
    is the failure being closed; folding it into `slotVerified` would be the
    same failure with a better-sounding name.
    """
    contract = ObjectiveContract(question="q", subjects=d["contract_subjects"],
                                 parsed=True)
    loop = _loop_with(d, [_one(d)], contract=contract)
    row = loop._declared_bindings(d["answer"])["cites"][0]
    assert row["slotDeclared"] is True
    assert row["slotVerified"] is None
    assert row["slotInContract"] is True, (
        "the contract NAMES this field -- a diagnostic about the contract, and "
        "still not a verification that the figure answers it")


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_grounded_cite_to_a_slot_no_contract_names_is_still_grounded(d):
    """Grounded and answers-the-slot become TWO reads, and they disagree here.

    This is the shape of the failure that opened the wave: every word of the
    answer is supported by the run, and the quantity is not the one asked for.
    Before the declaration there was one boolean and it said `certified`.
    """
    contract = ObjectiveContract(question="q", subjects=(d["other_field"],),
                                 parsed=True)
    loop = _loop_with(d, [_one(d)], contract=contract)
    out = loop._declared_bindings(d["answer"])
    assert out["cites"][0]["grounded"] is True
    assert out["cites"][0]["slotInContract"] is False
    assert out["uncitedContractFields"] == [d["other_field"]]


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_with_no_contract_filed_the_slot_reads_are_none_and_not_false(d):
    """UNCHECKED is first-class here too. No contract is not a failed check."""
    loop = _loop_with(d, [_one(d)])
    out = loop._declared_bindings(d["answer"])
    assert out["cites"][0]["slotInContract"] is None
    assert out["uncitedContractFields"] is None


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_an_abbreviation_is_not_read_as_an_absence(d):
    """The measured trap, in both domains.

    A contract spells a field the way the QUESTION does and the data spells it
    the way the COLUMN does. `objective._phrase_covered` is the looser
    predicate for exactly that, and nothing here vetoes on the answer either
    way: a relevance gate wired to a veto would refuse a correct answer over a
    synonym.
    """
    contract = ObjectiveContract(question="q", subjects=d["contract_subjects"],
                                 parsed=True)
    short = d["slot"].split("_")[-1]
    loop = _loop_with(d, [_one(d, slot=short)], contract=contract)
    row = loop._declared_bindings(d["answer"])["cites"][0]
    assert row["slotInContract"] is True, (
        repr(short) + " is how the data spells what the contract calls "
        + repr(d["contract_subjects"][-1]))


# ======================================================================
# HONESTY -- the declaration checked against itself and against the prose
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_slot_both_cited_and_listed_unanswered_is_reported(d):
    loop = _loop_with(d, [_one(d)], unanswered=[d["slot"]])
    row = loop._declared_bindings(d["answer"])["cites"][0]
    assert any("cited AND listed unanswered" in n for n in row["notes"])


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_binding_to_a_figure_the_answer_never_states_is_reported(d):
    """A cite the prose does not carry is decoration: the reader sees one
    number and the record carries another."""
    loop = _loop_with(d, [_one(d)])
    out = loop._declared_bindings("The result is in the attached file.")
    assert any("does not appear in the answer" in n
               for n in out["cites"][0]["notes"])


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_nothing_declared_is_none_and_not_an_empty_declaration(d):
    loop = _loop_with(d, [])
    assert loop._declared_bindings(d["answer"]) is None


# ======================================================================
# THE HASH: the extractor cannot see it, so the declaration has to
# ======================================================================
@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_a_digest_is_invisible_to_the_gate_and_visible_to_a_declared_binding(d):
    """`_IDENT_RE` caps an identifier at 48 characters and a sha256 is 64.

    So an answer whose content is a digest returns `safe=True,
    claims_checked=0` -- worse than a refusal, because it looks like a pass. A
    declared `value` is never extracted from prose: it arrives as its own field
    and is checked at whatever length it is.
    """
    digest = "9f" + "3c7a1b" * 10 + "de"
    wrong = "0a" + "3c7a1b" * 10 + "de"
    assert len(digest) == 64 and len(wrong) == 64

    ledger = EvidenceLedger([Evidence(
        kind=EvidenceKind.REPLAYED_DERIVATION,
        content=d["observation"] + "\nchecksum: " + digest, ref_id=d["ref"])])

    gate = AntiHallucinationEngine.check("The attested digest is " + wrong + ".",
                                         ledger)
    judged = gate.to_dict()
    assert judged["claims_checked"] == 0 and judged["safe"], (
        "the gate is blind to a 64-character token -- the hole, asserted "
        "rather than assumed")

    loop = AgentLoop(project_id="proj-" + d["name"] + "-hash")
    loop.ledger = ledger
    loop._unanswered_slots = []
    loop._cites = [{"slot": "checksum", "ref": d["ref"], "value": wrong}]
    out = loop._declared_bindings("The attested digest is " + wrong + ".")
    assert out["cites"][0]["grounded"] is False
    loop._cites = [{"slot": "checksum", "ref": d["ref"], "value": digest}]
    out = loop._declared_bindings("The attested digest is " + digest + ".")
    assert out["cites"][0]["grounded"] is True


@pytest.mark.parametrize("d", DOMAINS, ids=IDS)
def test_text_carries_uses_the_judges_own_precision_rule(d):
    """Not a second, looser copy of "does the text say it"."""
    assert text_carries(d["observation"], d["value"]) is True
    assert text_carries(d["observation"], d["absent"]) is False


# ======================================================================
# `finish` IS UNCHANGED, and the declaration costs it nothing
# ======================================================================
def test_the_prose_finish_door_is_untouched():
    """`finish` keeps its contract, its arguments and its behaviour.

    The downgrade of a prose-only finish to uncertified is verdict-moving and
    is not this round. Nothing here blocks, nothing here refuses, and a run
    that declares nothing files `bindings: None` -- which is a different fact
    from an empty declaration.
    """
    from app.engines import agent_loop

    assert agent_loop.REQUIRED_ARGS["finish"] == ("answer",)
    assert "finish" in agent_loop._ALWAYS_REACHABLE
    assert "finish" in agent_loop.ACTION_SCHEMA["properties"]["tool"]["enum"]
    assert agent_loop.ACTION_SCHEMA["properties"]["answer"]["description"] == (
        "For 'finish': the answer, citing only figures present in observations.")


def test_the_withdrawn_tool_leaves_no_half_declaration():
    """OFF is OFF in every table at once, and the aliases follow the enum.

    The two halves are one fact: `_tool_catalogue` files a line whose head is
    not a known tool under the tool ABOVE it, so withdrawing the enum member
    alone would have handed this tool's headline to `summarise` and the prompt
    would advertise a door the schema refuses.
    """
    from app.engines import agent_loop

    declared = "finish_with_claims" in agent_loop.ACTION_SCHEMA[
        "properties"]["tool"]["enum"]
    assert declared is agent_loop.OFFER_FINISH_WITH_CLAIMS
    assert ("finish_with_claims" in agent_loop.REQUIRED_ARGS) is declared
    assert ("finish_with_claims" in agent_loop._FINISH_ALIASES) is declared
    assert any("finish_with_claims(" in line for line in agent_loop.SYSTEM_RULES) \
        is declared
    assert ("cites" in agent_loop.ACTION_SCHEMA["properties"]) is declared
    # `summarise` is an alias in BOTH states: withdrawing the strict door does
    # not withdraw the planner's name for the last step.
    assert "summarise" in agent_loop._FINISH_ALIASES
