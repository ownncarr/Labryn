"""A proposal shown to the model and thrown away is a fortune cookie.

`moonshot.carry_forward`'s own docstring says what it is for: it "is what makes
the engine part of the machine rather than a decoration on the end of it. A
moonshot that only printed would be a fortune cookie; one that enters the
hypothesis queue gets planned, tested, adjudicated and gated exactly like any
other claim -- and if it is nonsense, the harness that refuses unmeasured claims
will say so, in public, with a measurement."

`orchestrator.py` called it. `agent_loop` -- the path benchmarks and most runs
take -- called `consider` and then printed the proposals into an observation.
Every moonshot the agent loop ever produced was computed and handed to nobody.

AND IT COST THE ENGINE ITS OWN BRAKE. The same docstring: "a carried-forward
proposal is an UNTESTED hypothesis, and `survey` counts every untested
hypothesis as a road not taken. So the moment this engine speaks, its own output
vetoes it from speaking again until every proposal has been walked to its end."
Without the call there was nothing to count, so nothing stopped a run generating
fresh moonshots at every deadlock.

Every test calls the code. None reads source text except where it asserts that
one call sits beside another, which invoking a method cannot establish.
"""
import pytest

from app.engines import moonshot


class _Prop:
    def __init__(self, idea, first_step="measure it", move="analogy",
                 from_dead_end="the obvious model did not converge"):
        self.idea, self.move = idea, move
        self.from_dead_end, self.first_step = from_dead_end, first_step
        self.sources = ()


class _Shot:
    def __init__(self, engaged=True, proposals=()):
        self.engaged = engaged
        self.proposals = list(proposals)
        self.reframe = None


# ---------------------------------------------------------------------------
# What carrying forward produces
# ---------------------------------------------------------------------------
@pytest.fixture
def carried(monkeypatch):
    """`carry_forward` persists through `store.save_hypotheses`, whose FK wants
    a real run row. The write is not what these assert on -- the SHAPE of the
    rows is -- so the persistence is captured rather than performed."""
    import app.store as store

    written: list = []
    monkeypatch.setattr(store, "save_hypotheses",
                        lambda run_id, project_id, rows: written.append(rows))

    def _carry(*proposals, engaged=True):
        return moonshot.carry_forward(
            "p1", "r1", _Shot(engaged=engaged, proposals=proposals)), written
    return _carry


def test_a_carried_proposal_is_an_untested_hypothesis(carried):
    rows, written = carried(_Prop("try X"))
    assert rows, "the proposal never became a row"
    assert rows[0]["status"] == "untested"
    assert rows[0]["origin"] == moonshot.MOONSHOT_ORIGIN
    assert rows[0]["statement"] == "try X"
    assert written, "the rows were built and never persisted"


def test_a_carried_row_says_it_is_speculation(carried):
    """It sits in the same queue as measured claims. Nothing may read it as
    one."""
    rows, _ = carried(_Prop("try X"))
    assert "SPECULATION" in rows[0]["rationale"].upper()
    assert "confidence" not in rows[0], (
        "a number beside a moonshot would be read as a probability that it works")


def test_a_proposal_with_no_first_step_is_not_carried(carried):
    """A hypothesis nothing can test would sit in the queue forever, vetoing
    the engine permanently and blocking the loop behind an item that can never
    close."""
    rows, _ = carried(_Prop("try X", first_step="  "))
    assert rows == []


def test_a_declined_moonshot_carries_nothing(carried):
    rows, _ = carried(_Prop("try X"), engaged=False)
    assert rows == []


# ---------------------------------------------------------------------------
# The agent loop calls it
# ---------------------------------------------------------------------------
def test_the_agent_loop_carries_proposals_forward():
    """THE MEASURED GAP. `consider` was called and `carry_forward` was not, so
    every proposal was prose in one observation and then gone."""
    import inspect

    from app.engines.agent_loop import AgentLoop

    src = inspect.getsource(AgentLoop)
    considered = src.count("_moonshot.consider(")
    carried = src.count("_moonshot.carry_forward(")
    assert considered, "premise: the loop consults the engine"
    assert carried, (
        "the loop generates proposals and never puts them on the queue, so they "
        "are shown to the model once and discarded")


def test_it_is_carried_only_when_the_engine_engaged():
    """A declined moonshot has no proposals and the queue must not be touched --
    `consider` declining is the normal case and the whole point of the gate."""
    import inspect

    from app.engines.agent_loop import AgentLoop

    src = inspect.getsource(AgentLoop)
    engaged = src.split('if getattr(shot, "engaged", False):')[1][:1400]
    assert "_moonshot.carry_forward(" in engaged, (
        "carrying must sit inside the engaged branch; carrying unconditionally "
        "would write rows for a moonshot that declined to speak")


def test_a_store_failure_never_stops_the_run(monkeypatch):
    """The deadlock message is what the run has left. Losing the queue write is
    worth strictly less than losing that."""
    import inspect

    from app.engines.agent_loop import AgentLoop

    src = inspect.getsource(AgentLoop)
    engaged = src.split('if getattr(shot, "engaged", False):')[1][:1400]
    guarded = engaged.split("_moonshot.carry_forward(")[0]
    assert "try:" in guarded, "an unguarded store write can end the run at a deadlock"
