"""Forty-four seconds of a run with nothing on the wire.

MEASURED: 9 progress events for 11 steps, and the two finishing turns take
44.3 s -- 35% of the whole run -- with no frame emitted at all. `on_step`
fires when a STEP completes, and the gate, the conclusion and the report are
not steps. So the screen holds the last step's expression while the harness
does the work that decides what the user receives, and a thinking harness is
indistinguishable from a hung one.

A STEP EVENT CAN NEVER CLOSE THIS GAP, which is why the carrier is new rather
than widened: there is no step to attach to. `_emit_phase` is the same shape
and the same guard as `_emit_step` -- optional, never fatal, asked with
`getattr` -- and names the turn in words a person reads, because the one
reader is a person watching a screen.

THE CLIENT HALF WAS ALREADY LANDED AND INERT. The frontend seat shipped
`onPhase` -> `runPhase` -> the mark's state and left it with no producer. A
component with no caller is this project's most repeated defect, named eight
times; this commit is the caller.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a rushlight holder and a
garboard strake. `rushlight`, `tholepin`, `garboard` each grepped `-riw`
against `ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/`
-- 0 hits.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import json

import pytest

from app.engines import agent_loop as _al
from app.engines.agent_loop import AgentLoop, RunState
from app.api import workflows

RUSHLIGHT = {"phase": "gate"}
GARBOARD = {"phase": "report"}
DOMAINS = [pytest.param(RUSHLIGHT, id="rushlight"), pytest.param(GARBOARD, id="garboard")]


def test_reconnected_reader_receives_current_phase_and_training_progress():
    project_id = "proj-phase-replay"
    workflows.active_workflows[project_id] = {
        "steps": [],
        "findings": [],
        "phase": "gate",
        "trainingProgress": {"phase": "candidate_started", "candidate": "baseline"},
    }

    async def read_backlog():
        response = await workflows.stream_workflow(project_id)
        frames = []
        try:
            for _ in range(2):
                chunk = await anext(response.body_iterator)
                frames.append(json.loads(chunk.removeprefix("data: ").strip()))
        finally:
            await response.body_iterator.aclose()
        return frames

    try:
        frames = asyncio.run(read_backlog())
    finally:
        workflows.active_workflows.pop(project_id, None)
        workflows.active_event_queues.pop(project_id, None)

    assert [(frame["event"], frame["data"]) for frame in frames] == [
        ("run_phase", {"phase": "gate"}),
        ("training_progress", {"trainingProgress": {"phase": "candidate_started", "candidate": "baseline"}}),
    ]


def _bare() -> AgentLoop:
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = "proj-phase"
    lp.on_phase = None
    return lp


# ---------------------------------------------------------------------------
# 1. The carrier
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_phase_reaches_the_caller(d):
    seen: list[str] = []
    lp = _bare()
    lp.on_phase = seen.append

    lp._emit_phase(d["phase"])

    assert seen == [d["phase"]]


def test_no_callback_is_not_a_failure():
    _bare()._emit_phase("gate")


def test_a_loop_with_no_such_attribute_at_all_is_not_a_failure():
    """THE LESSON FROM `_emit_step`, which cost four green tests. Setting the
    callback to `None` proves only that a FALSY one is skipped; a loop built
    any way but `__init__` has no attribute at all."""
    lp = _bare()
    del lp.on_phase
    assert not hasattr(lp, "on_phase")

    lp._emit_phase("report")


@pytest.mark.parametrize("d", DOMAINS)
def test_a_callback_that_throws_does_not_kill_the_run(d):
    """MUTATION-TESTED: the guard is the whole reason this is a method."""
    lp = _bare()

    def _boom(name):
        raise RuntimeError("the client went away")

    lp.on_phase = _boom
    lp._emit_phase(d["phase"])          # must not raise


# ---------------------------------------------------------------------------
# 2. REACHABILITY. An emitter with no call site is the defect this closes.
# ---------------------------------------------------------------------------
def test_the_finishing_turns_actually_announce_themselves():
    """THE POINT OF THE COMMIT. The carrier existing proves nothing -- the
    measured gap is that the gate, the conclusion and the report emit nothing,
    so each must be preceded by a call."""
    src = inspect.getsource(_al)
    tree = ast.parse(src)

    announced: list[str] = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "_emit_phase"
                and node.args
                and isinstance(node.args[0], ast.Constant)):
            announced.append(node.args[0].value)

    assert "gate" in announced, "the gate still runs with nothing on the wire"
    assert "deciding" in announced, "model decisions still run without a named phase"
    assert "tool" in announced, "tools still run without a named phase"
    assert "concluding" in announced, "the conclusion is still silent"
    assert "report" in announced, "the report is still silent"
    assert len(announced) >= 4, (
        f"only {len(announced)} finishing turns announce themselves; the "
        "partial door has its own gate and must announce too")


def test_every_announced_phase_is_one_the_reader_was_promised():
    """ONE VOCABULARY. The docstring names the set a client may receive; a
    call site inventing a name outside it ships a word nothing can render."""
    src = inspect.getsource(_al)
    tree = ast.parse(src)
    allowed = set(AgentLoop._PHASES)

    for node in ast.walk(tree):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "_emit_phase"
                and node.args
                and isinstance(node.args[0], ast.Constant)):
            assert node.args[0].value in allowed, (
                f"{node.args[0].value!r} is not one of {sorted(allowed)}")


def test_the_route_passes_the_callback_to_the_loop():
    """THE OTHER HALF OF REACHABILITY. The loop can emit; this is that the API
    route asks it to. Without this the client's listener has no producer."""
    from app.api import workflows

    src = inspect.getsource(workflows)
    assert "def on_phase(" in src, "the route defines no phase bridge"
    assert "on_phase=on_phase" in src, (
        "the bridge exists and is never handed to the loop, so the emitter "
        "has no caller -- the defect this project has named eight times")
    assert '"run_phase"' in src, "nothing is emitted onto the wire"


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1."""
    src = inspect.getsource(AgentLoop._emit_phase).lower()
    for word in ("rushlight", "tholepin", "garboard"):
        assert word not in src, f"the emitter names {word!r}"
