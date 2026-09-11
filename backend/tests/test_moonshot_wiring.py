"""The moonshot fires at a dead end, and nowhere else.

`moonshot.consider()` shipped complete with no caller — the tenth
complete-but-unwired mechanism in this codebase. This file covers the wiring,
and the wiring has exactly two jobs:

  * consult the engine at the ONE moment it is allowed to speak (discovery
    proposed nothing and nothing is untested), and
  * put whatever it proposes back on the ordinary queue, so a moonshot is
    planned, tested, adjudicated and gated like any other claim.

It also covers a defect that was invisible by construction. LangGraph SILENTLY
DROPS a key a node returns that the state TypedDict does not declare — no
error, no warning, the value is simply gone. `discover.completion_report` had
always computed WHY a run stopped, and because `LabrynnState` did not declare
`completion_reason`, that value evaporated on the way out and the difference
between "nothing left to ask" and "the cap fired with questions still open" was
readable only by matching prose. `test_the_state_actually_carries_the_new_keys`
is the guard that makes a future key of this kind fail loudly instead.
"""

import pytest

from app.engines import discover as discovery
from app.engines import moonshot as MS
from app.engines.state import LabrynnState


# ---------------------------------------------------------------------------
# The trap that hid the defect
# ---------------------------------------------------------------------------
def test_langgraph_drops_an_undeclared_key():
    """The measurement this whole file rests on, pinned rather than trusted.

    If LangGraph ever starts preserving undeclared keys, this fails and tells
    the next reader that the workaround it forced is no longer necessary.
    """
    from langgraph.graph import END, START, StateGraph

    class _Tiny(dict):
        pass

    from typing import Optional, TypedDict

    class _S(TypedDict):
        declared: int
        other: Optional[str]

    g = StateGraph(_S)
    g.add_node("n", lambda s: {"declared": 1, "undeclared_key": [1, 2]})
    g.add_edge(START, "n")
    g.add_edge("n", END)
    out = g.compile().invoke({"declared": 0, "other": None})
    assert out["declared"] == 1
    assert "undeclared_key" not in out, (
        "LangGraph now preserves undeclared keys; the comment in state.py "
        "explaining why completion_reason had to be declared is out of date"
    )


def test_the_state_actually_carries_the_new_keys():
    """Both keys are DECLARED, which is the only reason they survive a node.

    Asserted against the TypedDict's annotations rather than against a comment:
    a key documented in prose and absent from the class is exactly the state
    this test exists to prevent recurring.
    """
    for key in ("completion_reason", "moonshot"):
        assert key in LabrynnState.__annotations__, (
            f"{key} is not declared on LabrynnState, so LangGraph will drop it "
            f"silently and every consumer will read None"
        )


# ---------------------------------------------------------------------------
# It is consulted at the dead end and NOWHERE else
# ---------------------------------------------------------------------------
def test_the_consult_is_guarded_by_exhaustion(monkeypatch):
    """The guard is `discovery.exhausted`, read from the same function the
    router reads. Two notions of "the conventional path is finished" is the
    duplicate-fact defect this codebase keeps paying for."""
    import inspect

    # The CLASS, imported directly. `from app.engines import orchestrator`
    # returns the module-level singleton instance, not the module — the package
    # rebinds the name — so the obvious import reads an object that has no
    # class attribute of that name.
    from app.engines.orchestrator import LabrynnOrchestrator
    from tests.conftest import code_text

    src = code_text(inspect.getsource(LabrynnOrchestrator._next_actions_node))
    assert "moonshot.consider(" in src, "the moonshot is not consulted at all"
    consult = src.index("moonshot.consider(")
    guard = src.rindex("discovery.exhausted(", 0, consult)
    between = src[guard:consult]
    assert "if " in src[max(0, guard - 40):guard] or "if " in between, (
        "moonshot.consider is not behind an exhaustion check"
    )


def test_an_open_question_means_the_engine_is_never_asked():
    """Belt and braces, at the level that matters: even if the wiring called it
    on every iteration, the engine's own gate refuses while anything is
    untested. Asserted against both, so neither alone is load-bearing."""
    untested = [{"id": "h1", "statement": "x drives y", "status": "untested"}]
    assert discovery.exhausted(untested, []) is False
    state = MS.Exhaustion(
        dead_ends=tuple(MS.DeadEnd(what=f"a{i}", why=f"r{i}") for i in range(9)),
        untried=("an untested hypothesis: x drives y",),
    )
    assert state.engaged is False


# ---------------------------------------------------------------------------
# What it proposes goes back on the queue
# ---------------------------------------------------------------------------
def test_a_carried_proposal_reopens_the_queue(temp_workspace, monkeypatch):
    """The loop must CONTINUE into its own moonshots rather than ending beside
    them. A carried proposal is untested, so exhaustion flips back to False and
    the router keeps going — which is also what silences the engine until that
    proposal has been walked to its end."""
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-wire", name="wire")
    store.create_run("run-w", "proj-wire", "why did churn rise?")

    closed = [
        {"id": f"h{i}", "statement": f"approach {i}", "status": "refuted",
         "reason": f"it failed because {i}"}
        for i in range(3)
    ]
    assert discovery.exhausted(closed, []) is True, "the precondition did not hold"

    shot = MS.Moonshot(
        engaged=True, because="test",
        proposals=(MS.Proposal(
            idea="measure the thing nobody measures",
            move="question_the_measurement",
            from_dead_end="approach 0",
            first_step="derive the alternative quantity from the existing table",
        ),),
    )
    carried = MS.carry_forward("proj-wire", "run-w", shot)
    assert carried, "nothing was carried"
    assert discovery.exhausted(closed + carried, []) is False, (
        "a carried moonshot left the queue closed, so the loop would end beside "
        "its own proposal instead of testing it"
    )


def test_the_node_puts_what_it_carried_back_on_the_queue():
    """The line the test above could not reach.

    `carry_forward` returning rows is the ENGINE's contract; adding them to
    `hypotheses` is the WIRING's, and deleting that line passed every
    behavioural test here because they all called the engine directly. Found by
    the mutation sweep, not by reading it.
    """
    import inspect

    from app.engines.orchestrator import LabrynnOrchestrator
    from tests.conftest import code_text

    src = code_text(inspect.getsource(LabrynnOrchestrator._next_actions_node))
    carry = src.index("moonshot.carry_forward(")
    after = src[carry:]
    assert "hypotheses += carried" in after or "hypotheses.extend(carried)" in after, (
        "the node carries proposals forward and never puts them on the queue, so "
        "the run would end beside its own moonshot instead of testing it"
    )


def test_a_silent_moonshot_leaves_the_queue_closed(temp_workspace, monkeypatch):
    """NON-VACUITY. If carrying always reopened the queue the run could never
    finish, and the test above would pass against a loop that never stops."""
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-quiet", name="quiet")
    store.create_run("run-q", "proj-quiet", "q")

    closed = [{"id": "h0", "statement": "a", "status": "refuted", "reason": "r"}]

    # A silent report that nonetheless CARRIES proposals. An empty one proved
    # nothing: with no proposals the loop below has nothing to iterate and
    # deleting the `engaged` check passed anyway. `engaged` is the field that
    # must decide, because it is the one the gate computes.
    silent = MS.Moonshot(
        engaged=False,
        because="conventional paths remain",
        proposals=(MS.Proposal(
            idea="an idea from a report that was never entitled to speak",
            move="change_the_regime",
            from_dead_end="approach 0",
            first_step="do the thing",
        ),),
    )
    assert MS.carry_forward("proj-quiet", "run-q", silent) == [], (
        "a moonshot that did not engage put proposals on the queue anyway"
    )
    assert discovery.exhausted(closed, []) is True


# ---------------------------------------------------------------------------
# It can never be mistaken for a result
# ---------------------------------------------------------------------------
def test_the_status_sentence_calls_a_moonshot_speculation():
    """Named in the sentence a human reads, not only in a field a client might
    not render. The `speculative: true` flag protects a machine consumer; this
    protects the person reading the run summary."""
    import inspect

    # The CLASS, imported directly. `from app.engines import orchestrator`
    # returns the module-level singleton instance, not the module — the package
    # rebinds the name — so the obvious import reads an object that has no
    # class attribute of that name.
    from app.engines.orchestrator import LabrynnOrchestrator
    from tests.conftest import code_text

    src = code_text(inspect.getsource(LabrynnOrchestrator._next_actions_node))
    assert "SPECULATIVE" in src, (
        "the status message does not mark moonshot proposals as speculation"
    )
    assert "nothing has " in src and "measured these" in src


def test_the_report_that_leaves_carries_the_quarantine():
    """Every proposal on the wire says it is speculative and carries no
    confidence — the property that makes the engine safe to be wild."""
    shot = MS.Moonshot(
        engaged=True, because="b",
        proposals=(MS.Proposal(idea="i", move="change_the_regime",
                               from_dead_end="approach 0", first_step="s"),),
    )
    payload = shot.as_dict()
    for row in payload["proposals"]:
        assert row["speculative"] is True
        assert row["kind"] == "moonshot"
        assert "confidence" not in row
