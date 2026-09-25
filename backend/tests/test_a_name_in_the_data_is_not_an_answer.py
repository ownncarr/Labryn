"""Certification may not be bought with a noun lifted from the question.

MEASURED, BUILDER-W6's live sweep, `meta-llama/llama-3.1-8b-instruct`. The
whole answer a run filed was

    "We need to summarise the results to find the number of cycles that ran the
     'delicates' program."

which is the objective restated and contains no answer at all. The gate
returned `certifiable: true, vacuous: false, claims_checked: 1,
blocking_count: 0` on the single word `delicates`, grounded as an observed
value of a column, and `run_health.assess` therefore reported
`answer_certified: True`.

**Every question contains a noun from its own data**, so before this fix any
run that narrated its objective certified, and across three models `certified`
came out INVERTED against correctness -- 12% for the model that was 4% correct
and 0% for the model that was 29% correct.

The fix is not a phrase list. "Not Applicable" certified until `ABSTENTIONS`
was added; narration certified straight past it; a third list would be beaten
by the fourth phrasing. What is buyable is the CLAIM KIND: a grounded ENTITY
says a name is real and says nothing about the sentence around it.

TWO DOMAINS SHARING NO VOCABULARY -- a cheese cave and a violin luthier's
bench. Every assertion below runs in both. Checked mechanically rather than
asserted: all twelve nouns have ZERO occurrences anywhere in `app/` or `tests/`
outside this file, and neither shares a word with the other, nor with
launderette/choir, orchard/kiln, grain-elevator/dental, apiary/transit,
bakery/seismic or any other pair already on the board.
"""
import pandas as pd
import pytest

from app.engines.antihallucination import (
    AntiHallucinationEngine as Gate,
    ClaimKind,
    EvidenceLedger,
    Verdict,
)
from app.engines.conclude import (
    Conclusion,
    ConclusionKind,
    Figure,
    Note,
    sufficiency,
)
from app.engines.data_engine import DataEngine


# ----------------------------------------------------------------------
# TWO WORLDS. No noun, column, level or unit is shared between them.
# ----------------------------------------------------------------------
CAVE = pd.DataFrame({
    "wheel_id": ["W1", "W1", "W2", "W2", "W3", "W3"],
    "rind_wash": ["tomme", "morbier", "morbier", "raclette", "tomme", "morbier"],
    "affinage_shelf": [7, 9, 4, 6, 11, 8],
    "brine_hours": [12, 31, 5, 18, 44, 22],
})

BENCH = pd.DataFrame({
    "instrument_id": ["V1", "V1", "V2", "V2", "V3", "V3"],
    "varnish_batch": ["copal", "garnet", "garnet", "ochre", "copal", "garnet"],
    "rib_thickness": [1.1, 1.3, 0.9, 1.4, 1.2, 1.0],
    "bow_hours": [40, 65, 18, 52, 77, 33],
})

#: (frame, a LEVEL that really is in the data, its column, a name that is NOT)
WORLDS = [
    pytest.param(CAVE, "morbier", "rind_wash", "curd_ph", id="cave"),
    pytest.param(BENCH, "garnet", "varnish_batch", "scroll_pattern", id="bench"),
]


@pytest.fixture
def world(tmp_path):
    def build(frame, name="d"):
        path = tmp_path / (name + ".csv")
        frame.to_csv(path, index=False)
        led = EvidenceLedger()
        led.add_profile(DataEngine._profile_uncached(path).model_dump())
        return led
    return build


# ======================================================================
# THE DEFECT
# ======================================================================
@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_the_question_restated_does_not_certify(world, frame, level, column, absent):
    """The measured shape, in a domain the sweep never saw."""
    led = world(frame)
    echo = ("We need to summarise the results to find the number of rows that "
            "recorded the '" + level + "' " + column + ".")
    res = Gate.check(echo, led)

    grounded = [v for v in res.verdicts if v.verdict is Verdict.GROUNDED]
    assert grounded, "the fixture must reproduce the defect: the noun IS in the data"
    assert all(v.claim.kind is ClaimKind.ENTITY for v in grounded)

    # NOTHING ABOUT REFUSAL MOVES. This is the invariant the whole change rests
    # on: an answer loses no grounded claim and gains no blocked one.
    assert res.safe is True
    assert res.blocking == []
    assert res.to_dict()["blocking_count"] == 0
    assert res.vacuous is False

    assert res.certifiable is False
    assert res.mentions_only is True


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_the_summary_says_why_it_did_not_certify(world, frame, level, column, absent):
    """A refusal reason that never leaves the process is this file's own
    standing defect -- `unresolved` and `provenance` were both invisible on
    serialisation. A reader must not see "All 1 checkable claim(s) traced to
    recorded evidence" beside `certifiable: false` with nothing joining them.
    """
    led = world(frame)
    res = Gate.check("The '" + level + "' rows are what matters here.", led)
    assert res.mentions_only is True
    assert "NAME that exists in the data" in res.to_dict()["summary"]


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_a_statement_about_the_data_still_certifies(world, frame, level, column, absent):
    """THE CONTROL, and without it this file would only prove the gate got
    stricter. A figure the run recorded is a claim ABOUT the data, so it
    certifies exactly as it did before."""
    led = world(frame)
    res = Gate.check("The recorded profile of this file covers %d rows." % len(frame), led)
    assert [v for v in res.verdicts if v.verdict is Verdict.GROUNDED]
    assert res.mentions_only is False
    assert res.certifiable is True


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_an_honest_refusal_is_not_refused_and_does_not_certify(world, frame, level, column, absent):
    """THE MEASUREMENT THIS TEST WAS WRITTEN FROM, AND THE ONE THAT OVERRULED IT.

    Written when six of the eleven certifications in W6's run graph were this
    shape -- "the file has no X, SO Y cannot be determined" -- every one a
    correct abstention by the strongest model in the sweep, and silencing them
    would have destroyed the one thing `certified` got right.

    F2 (`5197455`) then took the badge away from this sentence ON PURPOSE and
    left this test RED: the certification was never bought by the refusal, it
    was bought by the negated `determined`, a claim the writer had withdrawn,
    and `certifiable`'s own docstring calls that the fourth costume of one
    defect. BUILD_GATE3 keeps that call and closes the door it left ajar --
    `_NON_CERTIFYING_KINDS` -- so the absence cannot buy the badge back by
    being grounded either. The two measurements disagree about what the badge
    IS: W6 read it as "this answer is right", and this file's rule is "a
    finding was traced". `stopped_reason` is the field that says a refusal is
    legitimate, and the answer is not marked wrong: nothing blocks.

    Asserted here so the disagreement is recorded rather than left as a red.
    """
    led = world(frame)
    res = Gate.check("The data does not contain a " + absent
                     + " column, so it cannot be determined.", led)
    assert res.safe is True
    assert not res.blocking
    assert res.certifiable is False
    # ...and the reader is TOLD why, which is the half a red test cannot assert.
    assert "nothing here to certify" in res.summary() or (
        "WITHDRAWS" in res.summary()), res.summary()


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_a_named_entity_beside_a_real_claim_is_untouched(world, frame, level, column, absent):
    """The ordinary answer: a name AND something said about it. The entity is
    still grounded, still cited, and the text still certifies -- the conjunct
    asks for ONE answering claim, never for the absence of mentions."""
    led = world(frame)
    res = Gate.check("The '" + level + "' " + column
                     + " appears in a file whose profile covers %d rows." % len(frame), led)
    kinds = {v.claim.kind for v in res.verdicts if v.verdict is Verdict.GROUNDED}
    assert ClaimKind.ENTITY in kinds and kinds != {ClaimKind.ENTITY}
    assert res.certifiable is True


# ======================================================================
# THE SUFFICIENCY GATE -- Wave 3 item 7
# ======================================================================
def _conclusion(statement, *, verdict="supported", settled=True, caveats=(), refs=()):
    return Conclusion(ConclusionKind.ADJUDICATION, verdict, statement,
                      (Figure("n", "6"),), None, settled, tuple(caveats), tuple(refs))


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_a_claim_is_statable_only_if_the_gate_certifies_it(world, frame, level, column, absent):
    """The sufficiency gate uses the judge the ANSWER will face, not a looser
    test of its own. So the echo that no longer certifies is also not statable
    -- item 7 inherits the fix instead of layering on top of it."""
    led = world(frame)
    echo = _conclusion("We need the '" + level + "' rows to answer this.")
    real = _conclusion("The recorded profile of this file covers %d rows." % len(frame))

    assert sufficiency([echo], led).answerable is False
    assert sufficiency([real], led).answerable is True
    assert sufficiency([real], led).statable[0].text == real.statement


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_answerable_is_not_the_absence_of_unresolved(world, frame, level, column, absent):
    """BOTH TRUE AT ONCE is the ordinary case, not a contradiction. Computing
    "enough to answer" as "nothing is open" is the mistake BUILD_CONCLUDE 8.4
    and BUILD_HANDOFF 4 both record from the other side."""
    led = world(frame)
    c = _conclusion("The recorded profile of this file covers %d rows." % len(frame),
                    caveats=("the sample covers one season only",))
    suf = sufficiency([c], led)
    assert suf.answerable is True
    assert [n.text for n in suf.unresolved] == ["the sample covers one season only"]
    assert "caveats" in suf.unresolved[0].source


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_an_unsettled_verdict_is_reported_as_a_word_and_reported_last(
        world, frame, level, column, absent):
    """`settled` is a property of the verdict word, never of evidence strength,
    so it is the weakest source here and says so in its own `source`."""
    led = world(frame)
    c = _conclusion("The recorded profile of this file covers %d rows." % len(frame),
                    verdict="inconclusive", settled=False)
    suf = sufficiency([c], led)
    assert suf.answerable is True, "an unsettled question can still have a statable claim"
    assert "verdict WORD" in suf.unresolved[-1].source


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_nothing_adjudicated_is_not_nothing_open(world, frame, level, column, absent):
    """An empty `unresolved` on a run that concluded nothing would read as
    "everything is resolved", which is the opposite of the truth."""
    suf = sufficiency([], world(frame))
    assert suf.answerable is False
    assert len(suf.unresolved) == 1
    assert "adjudicated" in suf.unresolved[0].text


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_open_items_are_quoted_and_keep_their_producer(world, frame, level, column, absent):
    """Item 7 does not re-derive "what is open". `partial_report` already reads
    it from five records of things that HAPPENED, and a second implementation
    walking fewer steps is this codebase's standing bug class."""
    from app.engines.partial_report import Item

    given = Item("Planned step 3 was never executed.", "agent_loop._abandonment_reason",
                 ("step:r:3",))
    suf = sufficiency([], world(frame), open_items=[given])
    assert suf.unresolved[0] == Note(given.text, given.source, given.refs)


@pytest.mark.parametrize("frame,level,column,absent", WORLDS)
def test_a_conclusion_with_no_sayable_sentence_is_open_not_silent(
        world, frame, level, column, absent):
    """An empty statement is an OUTCOME (BUILD_CONCLUDE 8.5), and the
    sufficiency gate must report it rather than skip it."""
    suf = sufficiency([_conclusion("")], world(frame))
    assert suf.answerable is False
    assert any("nothing about it can be put in prose" in n.text for n in suf.unresolved)
