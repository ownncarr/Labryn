"""The observation the answer rests on reaches the checker, or nothing does.

BUILD_CITED. `objective.check`'s arithmetic family (`aggregation`, `measure`)
reads `cited` -- the TEXT of the observations the answer points at -- and
`objective.py` reads nothing on purpose, so the CALLER has to select them.
Until this round no caller did: `_cited_observations` appeared only inside a
comment saying it did not exist, and every arithmetic slot in production read

    UNCHECKED -- no cited observation was supplied

forever. The engine was right and the fact died one layer before the checker.

WHAT IS PINNED HERE, in two domains sharing no vocabulary:

  1. a gate `supporting_ref` carries its observation across;
  2. **every** observation at that address does, not `by_ref`'s first -- one
     step files more than one and the useful one is behind the blurb;
  3. a declared binding carries one too;
  4. **no ref carries NOTHING, although the run recorded a perfectly good
     table.** That is the no-fallback rule and it is the point of the file: a
     table the answer never pointed at is how a check with no false positives
     acquires some.
"""
import pytest

from app.engines import agent_loop as al
from app.engines import objective as O
from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger


# ======================================================================
# TWO DOMAINS, NO SHARED VOCABULARY -- Gate 2
# ======================================================================
WORLDS = [
    {
        "id": "bellfoundry",
        "question": "Which alloy batch rang at the lowest strike tone?",
        "subject": "alloy batch",
        "group": "batch",
        "value": "strike_tone",
        "answer": "Tenor_Mix",
        "rows": [("Tenor_Mix", "412.5"), ("Bourdon_Mix", "466.1"),
                 ("Treble_Mix", "523.7")],
        "decoy": [("Quarter_Mix", "98.0"), ("Sanctus_Mix", "99.0")],
    },
    {
        "id": "hydroponics",
        "question": "Which nutrient trough held the lowest solute strength?",
        "subject": "nutrient trough",
        "group": "trough",
        "value": "solute_ppm",
        "answer": "Trough_Nine",
        "rows": [("Trough_Nine", "640.0"), ("Trough_Four", "812.0"),
                 ("Trough_Two", "905.0")],
        "decoy": [("Trough_Spare", "11.0"), ("Trough_Idle", "12.0")],
    },
]
IDS = [w["id"] for w in WORLDS]


def table(world, rows):
    """One observation, in the tool block shape `objective._tables` reads."""
    head = "rows[%d]{%s,%s}:" % (len(rows), world["group"], world["value"])
    return "\n".join([head] + ["  %s,%s" % (a, b) for a, b in rows])


class _Loop:
    """Only the two attributes `_cited_observations` reads, and real ones.

    `ledger` is a real `EvidenceLedger`, not a stub, because the whole finding
    in section 2 is about how the ledger resolves an address -- a stub would
    have resolved it the way the test author expected rather than the way the
    product does.
    """

    def __init__(self, items, cites=()):
        self.ledger = EvidenceLedger(items)
        self._cites = list(cites)


def gate(*refs):
    return {"verdicts": [{"supporting_ref": r} for r in refs]}


# ======================================================================
# 1. THE REF CARRIES THE OBSERVATION
# ======================================================================
@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_a_gate_ref_carries_the_observation_the_answer_rests_on(world):
    loop = _Loop([Evidence(kind=EvidenceKind.SANDBOX_STDOUT,
                           content=table(world, world["rows"]),
                           ref_id="step-3:inspect_rows")])
    got = al.AgentLoop._cited_observations(loop, gate("step-3:inspect_rows"))
    assert got == [table(world, world["rows"])]


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_the_arithmetic_slot_stops_reading_unchecked_once_it_is_carried(world):
    """The whole point, executed end to end rather than asserted in prose."""
    items = [Evidence(kind=EvidenceKind.SANDBOX_STDOUT,
                      content=table(world, world["rows"]),
                      ref_id="step-3:inspect_rows")]
    contract = O.ObjectiveContract.from_dict({
        "question": world["question"], "answerType": "category",
        "subjects": [world["subject"]], "select": "min", "measure": "sum",
        # Spelled, not derived: `_derive_aggregation` runs inside `parse`, and
        # `from_dict` rebuilds a stored contract verbatim. A test that relied
        # on the derivation would be testing the extractor, not the carrier.
        "aggregation": "min", "parsed": True,
    })

    before = {c.slot: c.status for c in O.check(contract, world["answer"])}
    assert before["aggregation"] == O.UNCHECKED, (
        "the un-wired caller is the state this round found; if this is no "
        "longer UNCHECKED the baseline moved and the rest proves nothing")

    carried = al.AgentLoop._cited_observations(_Loop(items),
                                              gate("step-3:inspect_rows"))
    after = {c.slot: c.status for c in O.check(contract, world["answer"],
                                               cited=carried)}
    assert after["aggregation"] != O.UNCHECKED, (
        "the observation reached the caller and not the checker")


# ======================================================================
# 2. EVERY OBSERVATION AT ONE ADDRESS -- the measured `by_ref` loss
# ======================================================================
@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_every_observation_at_one_address_is_carried_not_just_the_first(world):
    """One step files two observations and the useful one is second.

    A real run in the store records `inspect_rows` twice under one ref: a
    one-line "this file has columns x, y" note, and behind it the table the
    answer rests on. `EvidenceLedger.by_ref` returns the FIRST match, so a
    carrier built on it hands over the note, the arithmetic finds no column,
    and the slot reports UNCHECKED on the one run whose citation was perfect.
    """
    blurb = "%s_rollup.csv has columns: %s, %s" % (
        world["id"], world["group"], world["value"])
    items = [
        Evidence(kind=EvidenceKind.DATASET_PROFILE, content=blurb,
                 ref_id="step-8:inspect_rows"),
        Evidence(kind=EvidenceKind.REPLAYED_DERIVATION,
                 content=table(world, world["rows"]),
                 ref_id="step-8:inspect_rows"),
    ]
    assert EvidenceLedger(items).by_ref("step-8:inspect_rows").content == blurb, (
        "the premise moved: by_ref no longer returns the first match")

    got = al.AgentLoop._cited_observations(_Loop(items), gate("step-8:inspect_rows"))
    assert table(world, world["rows"]) in got, (
        "the table behind the blurb was dropped at the address it shares")
    assert blurb in got, "the other observation at that address was discarded"


# ======================================================================
# 3. A DECLARED BINDING IS A CARRIER TOO
# ======================================================================
@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_a_declared_binding_carries_one_with_no_gate_at_all(world):
    items = [Evidence(kind=EvidenceKind.SANDBOX_STDOUT,
                      content=table(world, world["rows"]),
                      ref_id="step-2:transform_data")]
    loop = _Loop(items, cites=[{"slot": world["subject"],
                                "ref": "step-2:transform_data",
                                "value": world["answer"]}])
    assert al.AgentLoop._cited_observations(loop, None) == [
        table(world, world["rows"])]


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_the_two_carriers_are_unioned_and_never_duplicated(world):
    """Priority decides ORDER in the list, never inclusion."""
    a = table(world, world["rows"])
    b = table(world, world["decoy"])
    items = [Evidence(kind=EvidenceKind.SANDBOX_STDOUT, content=a,
                      ref_id="step-2:transform_data"),
             Evidence(kind=EvidenceKind.SANDBOX_STDOUT, content=b,
                      ref_id="step-5:run_python")]
    loop = _Loop(items, cites=[{"ref": "step-5:run_python"}])
    got = al.AgentLoop._cited_observations(
        loop, gate("step-2:transform_data", "step-5:run_python"))
    assert got == [b, a], "the declared binding does not lead, or one was lost"
    assert len(got) == len(set(got)), "one observation was carried twice"


# ======================================================================
# 4. THE REFUSAL -- and it is the reason the file exists
# ======================================================================
@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_no_ref_carries_nothing_although_the_run_recorded_a_table(world):
    """NO "just use the last observation" FALLBACK.

    The run here recorded exactly the table an impatient carrier would reach
    for, and the answer points at nothing. Handing it over would let the
    arithmetic judge an answer against a table the answer never rested on,
    which is how a check measured at zero false positives acquires some.
    UNCHECKED is the honest status and it cannot cry wolf.
    """
    items = [Evidence(kind=EvidenceKind.SANDBOX_STDOUT,
                      content=table(world, world["decoy"]),
                      ref_id="step-9:run_python")]
    assert al.AgentLoop._cited_observations(_Loop(items), None) == []
    assert al.AgentLoop._cited_observations(_Loop(items), {"verdicts": []}) == []
    assert al.AgentLoop._cited_observations(
        _Loop(items), {"verdicts": [{"supporting_ref": ""}]}) == []


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_an_unresolvable_ref_is_dropped_and_the_resolvable_one_survives(world):
    items = [Evidence(kind=EvidenceKind.SANDBOX_STDOUT,
                      content=table(world, world["rows"]),
                      ref_id="step-3:inspect_rows")]
    got = al.AgentLoop._cited_observations(
        _Loop(items), gate("step-99:nothing_here", "step-3:inspect_rows"))
    assert got == [table(world, world["rows"])]


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_an_empty_observation_is_not_carried_as_empty_text(world):
    """`objective.check` filters blanks itself; carrying them is still noise."""
    items = [Evidence(kind=EvidenceKind.SANDBOX_STDOUT, content="",
                      ref_id="step-1:run_python")]
    assert al.AgentLoop._cited_observations(_Loop(items),
                                            gate("step-1:run_python")) == []
