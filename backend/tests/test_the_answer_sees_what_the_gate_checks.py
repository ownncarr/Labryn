"""The gate judged the answer against facts the model was never shown.

`AntiHallucinationEngine.check` grounds every figure in a finished answer
against `self.ledger`. Until now `_next_action` consulted that ledger for
exactly one thing -- `has_grounding`, a boolean. The measurements themselves
reached the finish turn only as the agent's own prose in HISTORY, which drops
turns past `_HISTORY_KEEP`; the loop's own comment records the consequence, that
"by turn 12 '9,054 rows, target churned'" was gone.

So a run that measured a figure at step 2 and wrote its answer at step 14 was
refused for citing a number it could no longer see, and the refusal told it to
cite measured figures -- advice it had no way to act on.

THIS IS NOT THE SEVENTH "TELL THE MODEL TO BEHAVE DIFFERENTLY". Every one of
those supplied a strategy. This supplies DATA the model provably lacks: the
operands it is permitted to use, read off the same accessors the gate consults.

Every test calls the code. None reads source text except where it asserts that
one source is used, which invoking a method cannot establish.
"""
import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import (
    Evidence, EvidenceKind, EvidenceLedger)
from app.engines.run_state import RunState


@pytest.fixture
def loop():
    def _make(ledger=None):
        lp = AgentLoop.__new__(AgentLoop)
        lp.state = RunState()
        lp.ledger = ledger if ledger is not None else EvidenceLedger()
        return lp
    return _make


def _measured():
    """Built through `add_test`, not `Evidence(...)` directly.

    `measured_numbers` reads `meta`, not `content` -- deliberately: the pool it
    returns is "a scalar a recorded TEST reported or a count the profiler took",
    and parsing figures out of prose would put a profile's raw sample values
    back in. An Evidence with only `content` therefore measures nothing, which
    is correct and is what this fixture got wrong first.
    """
    led = EvidenceLedger()
    led.add_test({"test": "pearson", "r": -0.42, "p_value": 0.0031, "n": 120},
                 ref_id="step-1", columns=["beauty", "eval"])
    return led


# ---------------------------------------------------------------------------
# The block carries what the gate accepts
# ---------------------------------------------------------------------------
def test_a_measured_figure_reaches_the_prompt(loop):
    said = loop(_measured())._citable_facts()
    assert said, "the run measured something and the block was empty"
    assert "0.0031" in said or "-0.42" in said


def test_it_says_these_are_the_only_citable_figures(loop):
    said = loop(_measured())._citable_facts()
    assert "only figures" in said
    # ...and that deriving FROM them is allowed, or a run will refuse to do the
    # arithmetic the harness re-derives for it.
    assert "Arithmetic" in said and "re-derives" in said


def test_a_run_that_has_measured_nothing_says_nothing(loop):
    """An empty block on every early turn is pure cost, and 'you may cite
    nothing' is already what the grounding gate says, better."""
    assert loop()._citable_facts() == ""


def test_the_block_is_bounded(loop):
    """It rides on EVERY turn. A wide profile puts ~150 numbers in the ledger
    and restating all of them costs more than the observation they came from."""
    led = EvidenceLedger()
    led.add_test({f"stat{i}": float(i) + 0.5 for i in range(200)}, ref_id="step-1")
    said = loop(led)._citable_facts()
    figures = said.split("figures: ")[1].split("\n")[0] if "figures: " in said else ""
    assert figures.count(",") < AgentLoop._CITABLE_FIGURES + 2, figures
    assert "…" in said, "a truncated list must say it was truncated"


def test_a_broken_ledger_never_breaks_the_prompt(loop):
    class Hostile:
        has_grounding = True

        def measured_numbers(self):
            raise RuntimeError("boom")

        def known_columns(self):
            return set()

    assert loop(Hostile())._citable_facts() == ""


# ---------------------------------------------------------------------------
# One source, shared with the gate
# ---------------------------------------------------------------------------
def test_the_figures_come_from_the_ledgers_own_accessor():
    """A summary written beside the evidence would drift from the gate, and the
    model would be shown facts the gate then refused."""
    import inspect

    src = inspect.getsource(AgentLoop._citable_facts)
    assert "measured_numbers" in src
    assert "known_columns" in src
    # `numbers()` is every figure in the grounding text -- a profile's raw
    # sample values included -- which would read as a licence to cite any of
    # them. The ledger's own docstring makes that distinction.
    assert "led.numbers()" not in src


def test_every_figure_offered_is_one_the_gate_grounds():
    """END TO END, and the property that matters: what the block advertises as
    citable must actually survive `check`. If these two ever disagree the block
    is worse than nothing -- it would be inviting a refusal."""
    from app.engines.antihallucination import AntiHallucinationEngine, Verdict

    led = _measured()
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.ledger = led

    said = lp._citable_facts()
    offered = said.split("figures: ")[1].split("\n")[0].replace("…", "")
    figures = [f.strip() for f in offered.split(",") if f.strip()]
    assert figures, said

    gate = AntiHallucinationEngine.check(
        "The measured values are " + ", ".join(figures) + ".", led)
    numeric = [v for v in gate.verdicts if v.claim.kind.value == "numeric"]
    assert numeric, gate.verdicts
    ungrounded = [v.claim.text for v in numeric if v.verdict is not Verdict.GROUNDED]
    assert not ungrounded, (
        f"the block offered {ungrounded} as citable and the gate refuses them")


def test_the_block_is_rebuilt_on_every_turn():
    """Emitted as a volatile Section, so it cannot scroll out of the history
    window -- which is the entire failure it exists to fix.

    THE MECHANISM MOVED; THE INVARIANT DID NOT. This used to look for a
    `volatile.append` within 400 characters of `_citable_facts`. `_next_action`
    no longer appends Sections at all -- it hands typed state to
    `prompt_compiler.compile_prompt`, which owns the arrangement -- so that
    scan now fails on a prompt that is still correct. Retargeted rather than
    deleted: the two things that must hold are that the facts are computed on
    THIS turn and handed to the compiler, and that the block they become is
    VOLATILE. The second is the one that matters, and it is now asserted
    against the compiled block instead of inferred from a nearby line.
    """
    import inspect

    from app.engines import prompt_compiler as pc

    src = inspect.getsource(AgentLoop._next_action)
    assert "_citable_facts" in src
    assert "citable=citable" in src, (
        "the facts must be handed to the compiler on this turn, not cached")

    block = [b for b in pc.compile_prompt(pc.PromptState(
        objective="anything", citable="MEASURED SO FAR\n  mean depth 0.42",
        reachable=frozenset({"finish"}))).blocks if b.anchor == "measured-so-far"]
    assert block, "the citable facts did not reach the prompt at all"
    assert block[0].zone == "volatile", (
        "it must ride in the volatile sections, rebuilt each turn -- a stable "
        "block is paid once and cached, which is exactly the scrolling-out "
        "failure this exists to fix")


def test_columns_learned_without_grounding_are_not_advertised_as_citable(loop):
    """THE CASE THE `has_grounding` GUARD IS FOR, and the one an empty ledger
    cannot distinguish.

    `learn_columns` populates `known_columns` from a name the run has SEEN --
    a schema the model wrote, a column mentioned in a document -- without the
    harness having measured anything. A block that listed those under "the only
    figures and columns an answer may cite" would be inviting exactly the claim
    the gate then refuses, which is worse than no block at all.
    """
    from app.engines.antihallucination import EvidenceLedger

    led = EvidenceLedger()
    led.learn_columns(["beauty", "eval"])
    assert not led.has_grounding, "premise: nothing has been measured"
    assert led.known_columns(), "premise: but the names are known"

    assert loop(led)._citable_facts() == ""
