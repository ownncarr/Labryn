"""A run with an empty evidence ledger loses `read_file`, and loses `finish` first.

MEASURED over 62 benchmark runs. Thirteen grounded nothing; eight of those are
real runs sharing ONE shape — a `read_file` monoculture. They called only
`read_file`/`search_files` and made exactly one grounding attempt between them,
which failed. Run 1829 paged a 23.5 MB `payments.csv` through the context window
by hand at offsets 0 / 28601 / 57202 / 85803 / 114403 / 143003 — 0.6% of the
file, 558,638 tokens, no answer. `observation_cap(window_tokens)` is ~28,600
chars, so six of those slices exactly saturate the history window and are then
re-sent every turn. `profile_dataset` on the same file returns ~700 chars and
grounds.

First successful grounding step across the 49 runs that grounded: step 0 → 27,
step 1 → 14, step 2 → 6, step 3 → 1, step 8 → 1. No FINISHED run first grounded
later than step 2, which is what makes `_GROUND_BY = 3` free: the six runs it
touches are already failures.

THE GATE HAS TWO HALVES AND BOTH ARE TESTED HERE. `_next_action` narrows
`reachable`, which moves the specifications in the prompt; `_ground_refusal`
enforces it at dispatch. The second is not redundant: `_as_union` appends a
catch-all branch carrying every tool left OUT of `reachable`, so the wire enum
is still the whole enum and an unreachable tool stays emittable —
`test_the_wire_schema_does_not_enforce_this_by_itself` pins that, because a gate
that relied on the schema would be one more prompt-level nudge and this codebase
has measured those as not working roughly seven times.

Nothing here asserts on source text: every test runs a real `AgentLoop` against
a real workspace and reads what the run actually did.
"""
from app.engines import agent_loop
from app.engines.agent_loop import (
    _GROUND_BY,
    _GROUNDING_TOOLS,
    _LOCAL_GROUNDING,
    MAX_GROUND_REFUSALS,
    ACTION_SCHEMA,
    AgentLoop,
    compressed_action_schema,
)


class _SchemaSpy:
    """A scripted model that records the tool set every turn actually offered."""

    def __init__(self, actions, default=None):
        self._actions = list(actions)
        self._default = default
        self.offered: list[frozenset] = []
        self.gates: list = []
        self.loop = None

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        tools = _tools_in(schema)
        if tools is not None:
            self.offered.append(tools)
            self.gates.append(getattr(self.loop, "_ground_gate", None))
        nxt = self._actions.pop(0) if self._actions else self._default
        if nxt is None:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=dict(nxt))


def _tools_in(schema):
    """The tools a wire action schema admits, or None if this is not one."""
    if not isinstance(schema, dict) or not schema.get("anyOf"):
        return None
    names = set()
    for b in schema["anyOf"]:
        names.update(str(e) for e in
                     (((b.get("properties") or {}).get("tool") or {}).get("enum") or []))
    return frozenset(names) if names else None


def _csv(project_id: str) -> str:
    """Real rows in the workspace, so `profile_dataset` really measures."""
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(3)
    n = 120
    tickets = rng.poisson(3, n)
    pd.DataFrame({
        "tickets": tickets,
        "churn": 0.4 * tickets + rng.normal(0, 1, n),
    }).to_csv(wt.project_root(project_id) / "d.csv", index=False)
    return "d.csv"


def _run(monkeypatch, project, actions, *, dataset=None, steps=8, default=None):
    spy = _SchemaSpy(actions, default=default)
    monkeypatch.setattr(agent_loop, "LabrynnLLM", spy)
    loop = AgentLoop(project, max_steps=steps)
    spy.loop = loop
    result = loop.run("what drives churn?", dataset)
    return spy, result


def _read(path="d.csv", offset=0):
    return {"thought": "page through it", "tool": "read_file",
            "path": path, "offset": offset}


_PROFILE = {"thought": "measure it", "tool": "profile_dataset", "path": "d.csv"}
_FINISH = {"thought": "give up", "tool": "finish", "answer": "Not Applicable"}


def _tools_run(result):
    """Every tool the model ASKED for, refused ones included."""
    return [s.tool for s in result.steps]


def _tools_executed(result):
    """Every tool that actually RAN.

    THE DISTINCTION THIS WHOLE FILE IS ABOUT. A refused call is still a step --
    it carries `ok=False`, `errorClass="RefusedBeforeExecution"` and an
    observation beginning "NOT RUN." -- so counting steps by tool name counts
    the gate's own refusals as though the gate had let them through, which is
    the exact opposite of what it did.
    """
    return [s.tool for s in result.steps if s.ok]


# ---------------------------------------------------------------------------
# The premise: the schema alone does not enforce anything
# ---------------------------------------------------------------------------
def test_the_wire_schema_does_not_enforce_this_by_itself():
    """`_as_union`'s catch-all keeps every unreachable tool emittable, on purpose.

    If this ever stops being true the enforcement in `_ground_refusal` becomes
    belt-and-braces rather than the load-bearing half — but while it IS true, a
    gate that only narrowed `reachable` would be advice.
    """
    emittable = _tools_in(compressed_action_schema({"profile_dataset", "finish"}))
    assert "read_file" in emittable, (
        "the union no longer carries unreachable tools; the gate's enforcement "
        "half may now be redundant, but check before removing it"
    )
    assert emittable == frozenset(ACTION_SCHEMA["properties"]["tool"]["enum"])


# ---------------------------------------------------------------------------
# The gate fires
# ---------------------------------------------------------------------------
def test_an_empty_ledger_may_not_quit_and_then_may_not_read(temp_workspace, monkeypatch):
    """Hook B then Hook A, on one run, in the order the traces produced them.

    Before `_GROUND_BY` only the finish DOOR closes — runs 1871, 25, 2761 and
    1738 finished at step 1-2 with "Not Applicable" off a single .md file, and
    1871's expected answer was -0.94810300000017. At `_GROUND_BY` the allow-list
    narrows to the tools that can observe something.
    """
    project = "proj-ground-by"
    path = _csv(project)
    spy, result = _run(
        monkeypatch, project,
        [_read(path, 0), _FINISH, _read(path, 28601), _read(path, 57202)],
        dataset=path, default=_PROFILE,
    )

    assert len(spy.gates) > _GROUND_BY, "the run never reached the gate"
    # Before the gate: everything but the exit.
    for turn in range(_GROUND_BY):
        gate = spy.gates[turn]
        assert gate is not None, f"turn {turn} of an ungrounded run was not gated"
        assert "finish" not in gate, f"turn {turn} could still quit empty-handed"
        assert "read_file" in gate, f"turn {turn} lost read_file early"
    # At the gate: only what can ground.
    at_gate = spy.gates[_GROUND_BY]
    assert "read_file" not in at_gate, "the monoculture's own tool survived the gate"
    assert "run_python" not in at_gate and "write_file" not in at_gate
    assert at_gate <= set(_GROUNDING_TOOLS) | {"finish"}
    assert at_gate & set(_GROUNDING_TOOLS), "narrowed to nothing the model can do"

    # ENFORCED, not merely offered. `finish` does not produce a Step, so the
    # empty-handed answer is checked where it WOULD have landed.
    asked = _tools_run(result)
    ran = _tools_executed(result)
    assert result.answer != "Not Applicable", (
        "the empty-handed finish was executed anyway"
    )
    # ASKED FOR THREE, RAN TWO. This counted `_tools_run`, which includes the
    # calls the gate REFUSED -- and a refusal is still a step, carrying
    # `ok=False` and an observation that begins "NOT RUN.". So the count that
    # was supposed to prove the gate held was counting the gate's own refusals
    # as though it had not.
    assert asked.count("read_file") == 3, f"the script asked for three: {asked}"
    assert ran.count("read_file") == 2, (
        f"read_file survived the gate: turns 0 and 2 are before it, turn 3 is not. "
        f"The run executed {ran}"
    )
    # And the third was refused BY THE GATE, not by something else going wrong.
    third = [s for s in result.steps if s.tool == "read_file"][2]
    assert third.error_class == "RefusedBeforeExecution", third.error_class
    assert "NOT RUN" in (third.observation or "")
    assert "profile_dataset" in ran, (
        f"the run never reached a grounding tool; it executed {ran}"
    )
    # The refusal did not end the run: turn 2's read still went through, which is
    # the difference between closing a door and killing a run.
    assert ran[:2] == ["read_file", "read_file"]


def test_the_narrowed_turn_offers_the_tool_that_actually_grounds(temp_workspace, monkeypatch):
    """`profile_dataset` is the ~700-char answer to the 23.5 MB question."""
    project = "proj-ground-offer"
    path = _csv(project)
    spy, _ = _run(monkeypatch, project, [_read(path, o) for o in (0, 28601, 57202)],
                  dataset=path, default=_PROFILE)
    assert "profile_dataset" in spy.gates[_GROUND_BY]


def test_a_local_document_can_still_be_read_after_the_grounding_deadline(
    temp_workspace, monkeypatch
):
    from app.engines import workspace_tools as wt

    project = "proj-ground-paper"
    path = _csv(project)
    (wt.project_root(project) / "paper.md").write_text(
        "The method compares a measured baseline with a fitted model.", encoding="utf-8"
    )
    spy, result = _run(
        monkeypatch,
        project,
        [_read(path, offset) for offset in (0, 1, 2)]
        + [{"thought": "read the attached method", "tool": "read_document", "path": "paper.md"}],
        dataset=path,
        default=_PROFILE,
    )
    assert "read_document" in spy.gates[_GROUND_BY]
    assert any(step.tool == "read_document" and step.ok for step in result.steps)


def test_the_refusal_says_what_may_run_instead(temp_workspace, monkeypatch):
    """A refusal the model cannot act on is a wasted turn twice over."""
    project = "proj-ground-note"
    path = _csv(project)
    loop = AgentLoop(project, max_steps=4)
    # Hook B's shape: everything but the exit.
    loop._ground_gate = frozenset(
        set(ACTION_SCHEMA["properties"]["tool"]["enum"]) - {"finish"})
    quit_note = loop._ground_refusal("finish")
    assert "profile_dataset" in quit_note and str(_GROUND_BY) in quit_note
    assert loop._ground_refusal("read_file") == "", "Hook B must not take read_file"

    # Hook A's shape: only what can ground.
    loop._ground_gate = frozenset({"profile_dataset", "finish"})
    read_note = loop._ground_refusal("read_file")
    assert "profile_dataset" in read_note
    assert loop._ground_refusal("profile_dataset") == ""
    assert loop._ground_refusal("finish") == "", "the gate self-releases at _GROUND_BY"

    # No gate at all is no refusal at all.
    loop._ground_gate = None
    assert loop._ground_refusal("finish") == ""
    assert loop._ground_refusal("read_file") == ""


# ---------------------------------------------------------------------------
# The gate does not fire
# ---------------------------------------------------------------------------
def test_a_run_that_grounds_at_step_zero_is_untouched(temp_workspace, monkeypatch):
    """27 of the 49 grounded runs ground on their first step. None may be touched."""
    project = "proj-grounded-early"
    path = _csv(project)
    spy, result = _run(
        monkeypatch, project,
        [_PROFILE, _read(path, 0), _read(path, 1), _read(path, 2), _FINISH],
        dataset=path, default=_read(path, 3),
    )

    assert spy.loop.ledger.has_grounding, "the fixture never grounded; nothing was tested"
    assert len(spy.gates) > _GROUND_BY
    for turn in range(1, len(spy.gates)):
        assert spy.gates[turn] is None, f"turn {turn} of a grounded run was gated"
    ran = _tools_run(result)
    assert ran.count("read_file") == 3, f"a grounded run lost its reads: {ran}"


def test_a_legitimate_finish_at_step_one_still_lands(temp_workspace, monkeypatch):
    """The coordination case: one grounded step, then an answer, uninterrupted.

    A run that measures something and then answers is the majority shape and
    must not be double-blocked by this gate and the finish-gate beside it.
    """
    project = "proj-early-finish"
    path = _csv(project)
    spy, result = _run(
        monkeypatch, project,
        [_PROFILE, {"thought": "done", "tool": "finish",
                    "answer": "The dataset has 120 rows and 2 columns."}],
        dataset=path, default=None, steps=6,
    )
    assert _tools_run(result) == ["profile_dataset"]
    assert result.stopped_reason == "finished", (
        f"a grounded early finish did not go through: {result.stopped_reason} / "
        f"{result.stopped_detail}"
    )
    assert result.answer and "120" in result.answer
    assert spy.gates[1] is None


def test_the_gate_declines_when_nothing_in_reach_can_ground(temp_workspace, monkeypatch):
    """The load-bearing guard: no dataset, so nothing HERE can be measured.

    `_ALWAYS_REACHABLE` holds no grounding tool, the intersection is bare
    `finish`, and a gate that fired anyway would take away the only exit and
    offer nothing in its place.

    AND THE GUARD IS ABOUT LOCAL EVIDENCE, NOT ANY EVIDENCE. An empty workspace
    always carries the acquisition offer — "there is no dataset here,
    acquisition is the only move" — which names `fetch_source` and friends, and
    those became grounding tools the moment `EvidenceKind.EXTERNAL_SOURCE`
    landed. Counting them fired the gate on a run that had nothing at all and
    turned an honest "Not Applicable" into `model_unavailable`. The guard reads
    `_LOCAL_GROUNDING`, which is derived from the evidence KIND, so this stays
    right as either set grows.
    """
    project = "proj-no-ground"
    spy, result = _run(
        monkeypatch, project, [_FINISH], dataset=None, steps=4,
        default={"thought": "nothing here", "tool": "read_file", "path": "none.md"},
    )

    assert spy.gates, "no turn was recorded"
    assert not spy.loop.ledger.has_grounding
    # NON-VACUITY: a grounding tool really was on offer, and the gate declined
    # anyway because it was an acquisition one. Without this the test would pass
    # just as well on a turn that offered nothing at all.
    assert spy.offered and spy.offered[0] & set(_GROUNDING_TOOLS)
    for turn, gate in enumerate(spy.gates):
        assert gate is None, (
            f"turn {turn} was gated with no grounding tool in reach: the run was "
            "left with nothing to do and no way out"
        )
    assert result.answer == "Not Applicable", (
        "the only exit was taken away from a run that had no grounding tool to "
        f"take instead: {result.stopped_reason} / {result.stopped_detail}"
    )


def test_a_run_that_will_not_ground_is_stopped_rather_than_bounced(
        temp_workspace, monkeypatch):
    """A refusal costs no step but it still costs a CALL — ~8.4k of preamble.

    Bouncing a stuck model until `max_steps` would move the waste rather than
    remove it, which is the whole complaint against the prose nudge this
    replaces. After `MAX_GROUND_REFUSALS` the run stops on the reason that was
    already true at step `_GROUND_BY`.
    """
    project = "proj-wont-ground"
    path = _csv(project)
    spy, result = _run(monkeypatch, project, [], dataset=path, steps=12,
                       default=_read(path, 0))

    assert result.stopped_reason == "ungrounded", (
        f"{result.stopped_reason} / {result.stopped_detail}"
    )
    assert len(spy.gates) == _GROUND_BY + MAX_GROUND_REFUSALS + 1, (
        f"the gate bounced {len(spy.gates) - _GROUND_BY} times instead of "
        f"{MAX_GROUND_REFUSALS} before stopping"
    )
    assert len(spy.gates) < 12, "the run burned its whole ceiling on refusals"


# ---------------------------------------------------------------------------
# REACHING FOR A GROUNDING TOOL AND MISSING IS NOT THE SAME AS NEVER REACHING
# ---------------------------------------------------------------------------
def test_a_failed_grounding_call_buys_the_repair_turns_it_would_normally_get(
        temp_workspace, monkeypatch):
    """MEASURED, DABstep 1273, against the first version of this gate.

    STATUS: failed ungrounded, 3 steps, 153,448 tokens, no answer — on a task
    that reaches its published 0.120132 in 6 steps. It opened `list_files`,
    `read_file`, then `test_precedence` with no `feature`/`target`. The
    malformed call left `has_grounding` false, the gate's refusals ran out, and
    the run was killed for the one move the gate had left open.

    `has_grounding` counts grounding SUCCESSES, so it cannot tell a run that
    never reached for a grounding tool from one that reached and missed. The
    stop now asks the second question directly. The NARROWING still applies —
    `read_file` is still gone, which is the token defect — so what the attempt
    buys is only the turns to get the arguments right.
    """
    project = "proj-tried-and-missed"
    path = _csv(project)
    spy, result = _run(
        monkeypatch, project,
        # 1273's OWN OPENING, in order: look, page, then reach for a grounding
        # tool without the arguments it needs — and fall back to paging.
        [{"thought": "look", "tool": "list_files", "pattern": "*.csv"},
         _read(path, 0),
         {"thought": "does one precede the other", "tool": "test_precedence"}],
        dataset=path, steps=8, default=_read(path, 28601),
    )

    tried = [s for s in result.steps if s.tool in _LOCAL_GROUNDING]
    assert tried and not tried[0].ok, (
        f"the fixture did not produce a FAILED grounding call: {_tools_run(result)}"
    )
    assert not spy.loop.ledger.has_non_inventory_grounding, "the fixture measured data; nothing was tested"
    assert result.stopped_reason != "ungrounded", (
        "a run that reached for a grounding tool and got an error back was killed "
        "for it; that is DABstep 1273"
    )
    # And the narrowing still happened — this is not a licence to page the file.
    assert spy.gates[_GROUND_BY] is not None
    assert "read_file" not in spy.gates[_GROUND_BY]
    assert len(spy.gates) > _GROUND_BY + MAX_GROUND_REFUSALS + 1, (
        "the run was still stopped on the refusal allowance"
    )


def test_never_reaching_for_one_still_stops_on_schedule(temp_workspace, monkeypatch):
    """The other half of the same distinction, asserted against the same fixture
    shape so the two cannot drift: change nothing but the opening move."""
    project = "proj-never-tried"
    path = _csv(project)
    spy, result = _run(monkeypatch, project,
                       [{"thought": "look", "tool": "list_files", "pattern": "*.csv"}],
                       dataset=path, steps=7, default=_read(path, 0))

    assert not [s for s in result.steps if s.tool in _LOCAL_GROUNDING]
    assert result.stopped_reason == "ungrounded", (
        f"the monoculture was not stopped: {result.stopped_reason}, "
        f"steps {_tools_run(result)}"
    )
