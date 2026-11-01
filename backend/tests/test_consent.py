"""Labrynn must not leave things behind that nobody asked for.

Measured on the live store while this was written: 30 of 31 saved pipelines
were auto-promoted from finished runs and exactly ONE was designed by a user.
They were named after run objectives -- 'profile a large csv', the same
logistic-regression objective five times over -- so the shelf that was supposed
to prove "design once, run repeatedly" was a pile of near-duplicates.

The sharpest test in this file is :func:`test_thinking_is_never_gated`. A gate
that creeps outward from persistence into reasoning turns Labrynn into a
product that asks permission to form a hypothesis, and that is a worse failure
than the one being fixed.
"""

import ast
import inspect
import re
from pathlib import Path

import pytest

from app.engines import capabilities, consent, resources, understanding
from app.engines.understanding import Intent, Understanding


def turn(*intents: tuple[str, str], **kw) -> Understanding:
    """A read turn carrying the given (intent kind, ask) pairs."""
    return Understanding(
        restatement=kw.pop("restatement", "a turn"),
        user_goal="",
        reasoning="",
        intents=[Intent(kind, ask) for kind, ask in intents],
        **kw,
    )


def unread_turn() -> Understanding:
    """What a turn looks like when no model could read it.

    Built through the module's own degraded path rather than by hand, so this
    stays the real production shape if that path ever changes.
    """
    return understanding._unavailable("train me a model", reason="no provider")


# ----------------------------------------------------------------------
# The answers
# ----------------------------------------------------------------------
def test_asking_to_save_a_pipeline_is_granted():
    """A turn that asks outright for a pipeline gets one.

    The signal changed and the property did not. This used to key on an intent
    of kind `operate`, which the prompt defines as TWO things -- "run or save a
    repeatable pipeline, MANAGE THE WORKSPACE" -- so "delete project X" granted
    a pipeline save (see the refusal test below, which is the same case from
    the other side). `asks_to_create` is the model's answer to the one question
    this gate asks.
    """
    d = consent.gate(consent.KIND_PIPELINE, turn(
        ("operate", "save these steps so they can be re-run each month"),
        asks_to_create="pipeline",
        restatement="save these steps so they can be re-run each month",
    ))
    assert d.granted
    assert d.state is consent.Consent.GRANTED
    # It quotes what was asked rather than asserting that something was.
    assert "re-run each month" in d.ask


def test_one_turn_can_consent_to_both_a_model_and_a_pipeline():
    reading = turn(
        ("operate", "train a model and save the method as a pipeline"),
        asks_to_create="pipeline",
        asks_to_create_many=["model", "pipeline"],
    )
    assert consent.gate(consent.KIND_MODEL, reading).granted
    assert consent.gate(consent.KIND_PIPELINE, reading).granted
    assert not consent.gate(consent.KIND_DATASET, reading).granted


def test_a_model_ask_is_now_measured_and_granted():
    """This test used to assert the OPPOSITE, and the opposite was right then.

    Its premise was that NOTHING in `UNDERSTANDING_SCHEMA` reported whether a
    turn asked for a model, so answering WITHHELD would have been a guess
    wearing a measurement's clothes, and UNMEASURED was the honest state.

    That premise is gone: `asks_to_create` asks the model outright. Keeping the
    old assertion would now pin a gap that is closed -- and it mattered, because
    a gate that can never grant a model refuses every model the product can
    train. Measured before the field existed: "train me a default model on this
    data" returned granted=False.
    """
    d = consent.gate(consent.KIND_MODEL, turn(
        ("operate", "train a churn model on the uploaded csv"),
        asks_to_create="model",
    ))
    assert d.granted
    assert d.state is consent.Consent.GRANTED

    # And the other side: a turn that did not ask is WITHHELD, which is now a
    # real measurement rather than the absence of one.
    for kind_of_intent in ("analyse", "advise", "operate"):
        d = consent.gate(consent.KIND_MODEL,
                         turn((kind_of_intent, "what drives churn in this file?")))
        assert not d.granted, kind_of_intent
        assert d.state is consent.Consent.WITHHELD, kind_of_intent


def test_a_question_about_a_pipeline_does_not_permit_saving_one():
    """"Should I keep this as a pipeline?" is advice, not an instruction.

    This is the politest form of running ahead: the user muses about a pipeline
    and finds one sitting in their workspace. `advise` is a measured kind, so
    here the refusal IS a measurement and WITHHELD is the honest answer.
    """
    d = consent.gate(consent.KIND_PIPELINE,
                     turn(("advise", "whether these steps are worth keeping")))
    assert not d.granted
    assert d.state is consent.Consent.WITHHELD


def test_an_unreadable_turn_offers_rather_than_assuming():
    """Absence is a value. "I could not tell" is not "they did not ask"."""
    d = consent.gate(consent.KIND_PIPELINE, unread_turn())
    assert not d.granted
    # Specifically NOT withheld: the two must stay distinguishable, because a
    # caller that wants to report honestly can only do so if they differ.
    assert d.state is consent.Consent.UNREADABLE
    assert d.state is not consent.Consent.WITHHELD
    assert "couldn't read" in d.offer

    # No turn at all is the same fact, not permission.
    assert consent.gate(consent.KIND_MODEL, None).state is consent.Consent.UNREADABLE


def test_the_measured_bug_is_refused():
    """The 30 auto-promoted runs, gated as they should have been -- and WHY.

    The input shape matters. An earlier version fed the promoted PIPELINE NAMES
    ("profile a large csv") as `intent.ask`, which never occurs: `ask` is the
    summariser's paraphrase of the user's turn, and the promoted name is a run
    objective. It passed only because those strings lacked the literal word
    "pipeline" -- certifying an over-refusal as the fix.

    What actually distinguishes those 30 runs is that the turns behind them
    asked for ANALYSIS and for nothing to be kept, which is exactly what
    `asks_to_create` reports.
    """
    analysis_turns = (
        "profile the uploaded csv and tell me what is in it",
        "screen for leakage, then test discount_pct against revenue",
        "fit a logistic regression and report the coefficients",
        "train a churn predictor on the uploaded csv",
    )
    for ask in analysis_turns:
        d = consent.gate(consent.KIND_PIPELINE, turn(("analyse", ask)))
        assert not d.granted, ask
        assert d.state is consent.Consent.WITHHELD, ask
        # The refusal names the thing it is offering, so the user can say yes.
        assert "pipeline" in d.offer.lower(), ask


def test_the_gate_never_reads_the_ask_prose():
    """The defect this module was rewritten to remove, and it now also closes
    the negation hole that survived the rewrite.

    v1 required the kind's literal noun plus a making verb inside `intent.ask`.
    Measured against that module: the first five below were REFUSED and the
    sixth -- an explicit refusal -- was GRANTED, because "save" is a making verb
    and "pipeline" is the noun. The one turn that says no was the one turn that
    got a pipeline.

    `ask` is free prose the summariser writes, so the gate must answer the same
    for all six when the measured field is the same. And because that field is
    now the MODEL's answer for the whole turn rather than a word test, "do NOT
    save this as a pipeline" is refused on its own merits when the model reads
    it correctly -- the hole the word test could never close.
    """
    prose = (
        "save these steps so they can be re-run each month",
        "turn this run into something re-runnable",
        "keep this as a monthly job",
        "make this repeatable",
        "set this up to run again on next quarter's file",
        "do NOT save this as a pipeline",
    )
    granting = {
        p: consent.gate(consent.KIND_PIPELINE,
                        turn(("operate", p), asks_to_create="pipeline")).state
        for p in prose
    }
    assert len(set(granting.values())) == 1, (
        "the gate answered differently for turns whose only measured property is "
        f"identical, so it is reading the prose again: {granting}"
    )

    refusing = {
        p: consent.gate(consent.KIND_PIPELINE, turn(("operate", p))).state
        for p in prose
    }
    assert len(set(refusing.values())) == 1, refusing
    assert set(granting.values()) != set(refusing.values()), (
        "granted and refused turns came back the same; the gate decides nothing"
    )


def test_asking_to_fetch_data_is_a_dataset_ask():
    """Acquisition lands a file exactly as synthesis does.

    Read from `understanding`'s own field rather than from the ask text, because
    "go and find me the SEBI report" names no dataset.
    """
    fetch = turn(("analyse", "find the latest SEBI trading report"),
                 asks_to_fetch_data=True)
    assert consent.gate(consent.KIND_DATASET, fetch).granted
    # And the same turn asks for no model.
    assert not consent.gate(consent.KIND_MODEL, fetch).granted


def test_synthesis_and_acquisition_are_both_dataset_asks():
    """Two ways a dataset arrives, and the gate now reads both.

    This test used to assert UNMEASURED, and that was right then: the only
    signal was `asks_to_fetch_data`, whose own words are "GO AND GET data", so
    False ruled out ACQUISITION and said nothing about synthesis. Reporting
    WITHHELD would have claimed a measurement nobody took.

    `asks_to_create` covers synthesis directly, so the gap is closed and
    pinning it would now be pinning a bug.
    """
    synth = consent.gate(consent.KIND_DATASET,
                         turn(("analyse", "generate synthetic customer records"),
                              asks_to_create="dataset"))
    assert synth.granted and synth.state is consent.Consent.GRANTED

    fetch = consent.gate(consent.KIND_DATASET,
                         turn(("analyse", "go and find me CO2 emissions data"),
                              asks_to_fetch_data=True))
    assert fetch.granted, "acquisition still has its own dedicated field"

    neither = consent.gate(consent.KIND_DATASET,
                           turn(("analyse", "what is in the file I uploaded?")))
    assert not neither.granted and neither.state is consent.Consent.WITHHELD


def test_thinking_is_never_gated():
    """Hypotheses, tests and everything else the agent does to think.

    A regression here breaks the product outright: the agent would stop to ask
    before forming a hypothesis. None of these persists, so none of them is in
    `resources.KINDS`, so none of them can ever be gated -- and that is the
    point of deriving the gated set instead of typing one.
    """
    autonomous = (
        "hypothesis", "pre_registration", "test", "test_case", "testing",
        "leakage_screen", "profile", "adjudication", "retest", "finding",
        "verdict", "plan", "report",
    )
    for kind in autonomous:
        assert not consent.requires_consent(kind), kind
        d = consent.gate(kind, unread_turn())
        # Granted even on a turn nothing could read, because there is nothing
        # here to withhold -- the artefact never existed to be left behind.
        assert d.granted, kind
        assert d.state is consent.Consent.NOT_GATED
        assert d.offer == "", f"{kind} offered something; nothing was withheld"


# ----------------------------------------------------------------------
# House rule 6: a refusal must say what to do
# ----------------------------------------------------------------------
def test_every_refusal_names_the_thing_it_offers():
    """"I did not save this" is a dead end; the sentence has to be actionable."""
    refusals = []
    for kind in sorted(consent.GATED_KINDS):
        refusals.append(consent.gate(kind, turn(("inspect", "what does this column mean"))))
        refusals.append(consent.gate(kind, unread_turn()))
        refusals.append(consent.gate(kind, None))

    for d in refusals:
        assert not d.granted
        assert d.offer, f"{d.kind}/{d.state} refused with no offer"
        # Names the artefact...
        assert d.kind in d.offer, f"{d.state} offer does not name a {d.kind}: {d.offer}"
        # ...and tells them how to get it. Not a vocabulary check on the whole
        # sentence: the one clause that makes it actionable is the invitation.
        assert "Say the word" in d.offer, d.offer
        assert d.reason


def test_the_offer_names_what_is_actually_being_held():
    """`subject` is how the offer points at something real rather than a category."""
    held = "the 12 steps this run just executed"
    for kind in sorted(consent.GATED_KINDS):
        for u in (turn(("inspect", "what happened")), unread_turn(), None):
            assert held in consent.gate(kind, u, subject=held).offer


# ----------------------------------------------------------------------
# Derive, never duplicate
# ----------------------------------------------------------------------
def test_gated_kinds_are_resources_kinds():
    """One fact, one place. Fails mechanically the day the two disagree."""
    assert consent.GATED_KINDS == frozenset(resources.KINDS)


def test_no_artifact_kind_is_typed_as_a_literal_in_consent():
    """The names must ARRIVE from `resources`, not be retyped alongside it.

    Equality above would still pass if someone pasted the same three strings in
    -- until a fourth kind is added to one copy. So this reads consent.py's own
    syntax tree and asserts no string constant IS a kind name. AST rather than
    text, so it cannot fire on a comment or a docstring that merely discusses
    them, which is how guards in this repo have been vacuous before.
    """
    tree = ast.parse(Path(inspect.getfile(consent)).read_text(encoding="utf-8"))
    literals = {
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    typed = literals & set(resources.KINDS)
    assert not typed, f"consent.py retypes artifact kinds instead of importing them: {typed}"


def test_the_operate_kind_is_a_real_understanding_kind():
    """A filter keyed off a kind that no longer exists refuses every turn.

    It would do so in silence: nothing produces the missing kind, so every
    pipeline ask lands on WITHHELD and the product simply stops saving what
    people ask it to save.
    """
    assert consent.OPERATE in understanding.RESPONSE_KINDS
    # And it must not be every kind, or the filter grants everything.
    assert len(understanding.RESPONSE_KINDS) > 1


def test_creates_names_every_capability_that_persists():
    """Both directions. One of them is the defect that actually happened.

    The hand-written table named `model_train` and NOT `data_transform`, which
    writes `<source>__transformed.csv` and reports it as `outputPath` --
    `resources.py` indexes exactly that as a Labrynn-produced dataset and shows
    it on the user's resource list. The old guard checked only that the keys
    present named real capabilities, so it could fail on a typo and never on
    the omission that mattered.

    The forward direction is now structural (`creates()` reads
    `Capability.persists`), so what is left to guard is that the declarations
    agree with `resources.py`, which is the module that decides what a
    Labrynn-produced dataset IS.
    """
    from app.engines.pipeline_engine import _TOOL_TO_CAPABILITY

    table = consent.creates()
    assert table, "creates() came back empty; this test proved nothing"

    # ...names only real tools and real kinds.
    for tool, kind in table.items():
        assert tool in _TOOL_TO_CAPABILITY, tool
        assert capabilities.REGISTRY.get(_TOOL_TO_CAPABILITY[tool][0]) is not None, tool
        assert kind in resources.KINDS, kind

    # ...and omits nothing the resource index counts as a written dataset.
    checked = 0
    for tool in resources.WRITE_TOOLS:
        mapped = _TOOL_TO_CAPABILITY.get(tool)
        if mapped is None:
            # `write_file` is agent-native with no capability behind it, so
            # there is nothing to declare `persists` on. Recorded, not gated.
            continue
        checked += 1
        assert table.get(tool) == resources.KIND_DATASET, (
            f"{tool} writes a file `resources.py` lists as a produced dataset, but "
            f"consent's table says {table.get(tool)!r}. Declare `persists=` on "
            f"capability {mapped[0]!r}."
        )
    assert checked, (
        "no WRITE_TOOL mapped to a capability, so the omission half of this test "
        "checked nothing"
    )


def test_a_gated_capability_is_still_replayable_inside_a_pipeline():
    """The distinction the whole design rests on.

    A capability the agent may not reach for unasked is still fine inside a
    pipeline the user saved: that pipeline IS the consent, and refusing to
    replay it would refuse "design once, run repeatedly".

    HONEST LABEL: this assertion cannot fail today, because every id in the
    registry is currently in REPLAYABLE, so it is a drift tripwire for the next
    persisting capability rather than a guard over live behaviour. It is kept
    for that -- and the emptiness itself is asserted below, so the day that
    stops being true this test starts saying something.
    """
    from app.engines.pipeline_engine import REPLAYABLE, _TOOL_TO_CAPABILITY

    for tool in consent.creates():
        capability_id = _TOOL_TO_CAPABILITY[tool][0]
        assert capability_id in REPLAYABLE, f"{capability_id} is gated but cannot be replayed"

    registered = {cap.id for cap in capabilities.REGISTRY.list()}
    assert registered, "the registry came back empty; this test proved nothing"
    if registered - REPLAYABLE:
        pytest.fail(
            "A capability is no longer replayable, so the assertion above has "
            "teeth for the first time -- delete this branch and keep the loop: "
            f"{sorted(registered - REPLAYABLE)}"
        )


# ----------------------------------------------------------------------
# Who can land a dataset without passing the gate
# ----------------------------------------------------------------------
#: Reached by something outside the agent, which is where the consent comes
#: from. `engines/__init__.py` only re-exports the name.
#:
#: `api/datasets.py` is here on the strength of its CALLER, and the caller is
#: currently nobody: `frontend/lib/api.ts` exports `synthesizeDatasetAPI` and
#: `lib/store.tsx` wraps it as a context action no component renders. The route
#: is live and unreachable from the UI.
CONSENT_FROM_THE_CALLER = {
    Path("app/api/datasets.py"),
    Path("app/engines/__init__.py"),
}

#: NOT sanctioned -- recorded. `SynthesizeDataset` reaches the foundry directly
#: with no user turn anywhere behind it, and `config.ENABLE_GRPC_SERVER` is True
#: by default, so this is a live way to land a dataset in a workspace that
#: nobody asked for. It was previously listed alongside the endpoint as a
#: "consent comes from outside the agent" caller, which reads as a decision
#: someone made rather than a hole nobody closed.
UNGATED_SYNTHESIS_CALLERS = {
    Path("app/grpc_services/dataset_foundry_service.py"),
}

SYNTHESIS_CALLERS = CONSENT_FROM_THE_CALLER | UNGATED_SYNTHESIS_CALLERS

#: The foundry itself. Excluded from the scan because it DEFINES the name rather
#: than reaching for it, and listing it among the callers would read as a fourth
#: sanctioned entry point.
SYNTHESIS_ENGINE = Path("app/engines/dataset_synthesis_engine.py")


def test_nothing_else_can_reach_dataset_synthesis():
    from tests.conftest import code_text

    root = Path(capabilities.__file__).resolve().parents[2]
    found = set()
    for py in (root / "app").rglob("*.py"):
        if "grpc_gen" in py.parts:          # generated stubs, not callers
            continue
        rel = py.resolve().relative_to(root)
        if rel == SYNTHESIS_ENGINE:
            continue
        text = code_text(py.read_text(encoding="utf-8", errors="replace"))
        if re.search(r"\bDatasetSynthesisEngine\b|\bsynthesize_dataset\b", text):
            found.add(rel)

    assert found, "the scan matched nothing at all, so it proves nothing"
    assert found == SYNTHESIS_CALLERS, (
        "the set of modules that can build a dataset changed. A new caller must "
        f"carry its own consent: {found ^ SYNTHESIS_CALLERS}"
    )


# The guard that used to sit here asserted two SUBSTRINGS of
# `synthesize_dataset_endpoint.__doc__`. It survived deleting `consent.py`, it
# survived adding an agent-side caller, and the sentence it pinned was false
# ("the only way to arrive is a user pressing the button ... the synthesis
# form"; there is no synthesis form). A test that pins prose makes the prose
# load-bearing without making it true. The scan above is the real guard: it
# reads the source, and a new caller fails it.


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
