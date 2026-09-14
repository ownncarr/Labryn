"""The relationship map has to be REACHABLE BY THE AGENT, and it has to stop
being read as a causal claim once it is.

This codebase has shipped eleven complete-but-unwired mechanisms, and
`multivariate.association_strength` — the primitive the whole map is built on —
sat unused as a general capability from the day it was written. A module nobody
can call is indistinguishable, from the user's side, from a module nobody wrote.

Two groups here:

  1. WIRING. `test_tool_contract` holds the name sets in lockstep generically;
     these assert the specific tool through each of them, and run the
     `_execute` branch for real rather than reading the source for an `if`. A
     branch that exists and raises is the same outage as a branch that is
     missing.
  2. WHAT IT MAY GROUND. The output is a MEASUREMENT — computed by the harness
     from the user's rows — and it must be quotable as one. It is not a causal
     claim, and "X drives Y" must stay unsupported with a full map in the
     ledger. Both halves are asserted, because a test of only the second half
     passes when the tool grounds nothing at all.

And the partial-exit half of the same round: a run that measured something and
then died — on a MALFORMED RESPONSE, or simply at the step ceiling — used to
report itself as a budget problem or as a flat failure with `answer=None`. Both
send the user somewhere that cannot help.
"""
import ast
import inspect
import json

import pytest

from app.engines import agent_loop, relationships
from app.engines.agent_loop import (
    ACTION_SCHEMA,
    PARTIAL_REASONS,
    STOP_REASONS,
    _GROUNDING_TOOLS,
    AgentLoop,
    partial_reason,
)
from app.engines.antihallucination import (
    CAUSAL_KINDS,
    AntiHallucinationEngine as Gate,
    ClaimKind,
    Evidence,
    EvidenceLedger,
    Verdict,
)
from app.engines.capabilities import CapabilityRegistry, register_builtins
from app.engines.pipeline_engine import PRODUCES_NO_FILE, REPLAYABLE, _TOOL_TO_CAPABILITY
from app.engines.planner import PLANNABLE

TOOL = "map_relationships"


def _registry_ids() -> set[str]:
    """Every REGISTERED id, not the currently-available subset — `available()`
    filters on the live environment, which is not a contract."""
    return set(register_builtins(CapabilityRegistry())._caps)


def _dataset(project_id: str) -> str:
    """A real file with a real relationship in it, small enough to condition.

    `c` drives both `a` and `b`, so the a/b pair is exactly the entry a
    correlation matrix gets wrong — the case the map exists to report.
    """
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(11)
    n = 120
    c = rng.normal(0, 1, n)
    pd.DataFrame({
        "a": c + rng.normal(0, 0.3, n),
        "b": 2 * c + rng.normal(0, 0.3, n),
        "c": c,
    }).to_csv(wt.project_root(project_id) / "d.csv", index=False)
    return "d.csv"


@pytest.fixture()
def mapped(temp_workspace):
    """The tool run through `_execute`, exactly as a turn of the loop runs it."""
    path = _dataset("proj-rel")
    loop = AgentLoop("proj-rel")
    observation, ok, error_class = loop._execute(TOOL, {"path": path}, 0)
    assert ok, f"{TOOL} failed in the loop: {observation}"
    assert error_class is None
    return observation


@pytest.fixture()
def mapped_body(temp_workspace):
    """The capability's OWN return value, as a dict.

    These tests used to `json.loads` the observation to reach `status`, `map`
    and `summary`. That coupled them to the observation's ENCODING, and the
    encoding changed: observations are emitted as TOON now, which is 70%
    smaller and — on `profile_dataset` — the difference between the model
    seeing 13 of 21 columns and seeing all of them.

    The fix is not a decoder. The tool's structured result is what these
    assertions are actually about, so it is read from the capability, and the
    OBSERVATION is asserted separately for what belongs to it: that it carries
    the same figures the gate will have to ground. Nothing in the product parses
    an observation back, and nothing here should either.
    """
    from app.engines import workspace_tools as wt

    pid = "proj-rel-body"
    path = _dataset(pid)
    # The capability name AND its argument name come from the same mapping the
    # loop dispatches through, so a rename moves both together rather than
    # leaving this fixture asserting against a tool that no longer exists.
    capability, arg_map = _TOOL_TO_CAPABILITY[TOOL]
    kwarg = arg_map.get("path", "dataset_path")
    registry = register_builtins(CapabilityRegistry())
    return registry.invoke(capability, **{kwarg: str(wt.resolve_in_project(pid, path))})


# ----------------------------------------------------------------------
# 1. WIRING — the name sets, against the real registry
#
# SIX of the seven. `pipeline_graph.KIND_CAPABILITIES` still lists this
# capability under no node kind, so it is registered, REPLAYABLE and
# unreachable from the graph authoring UI — `api/graph.py::_palette()` builds
# the node picker from that dict, and `validate()` refuses a hand-posted pair
# against it. Not asserted here because that is not this file's to fix; stated
# because a header claiming seven would be the false claim this round exists
# to stop.
# ----------------------------------------------------------------------
def test_the_tool_is_offered_to_the_model():
    assert TOOL in ACTION_SCHEMA["properties"]["tool"]["enum"]


def test_the_tool_is_specified_in_the_prompt_a_dataset_TURN_actually_builds():
    """THE SURFACE THAT MATTERS: the prompt the loop builds, not the catalogue.

    The first version of this test read `TOOL_CATALOGUE` — the UNCOMPRESSED
    SYSTEM_RULES block — and passed while every real turn shipped something
    else. `_build_prompt` sends `compressed_rules(reachable_tools(...))`, and
    the tool was missing from `_DATASET_REACHABLE`, so all 978 chars of its
    specification were replaced by a 121-char headline and stamped with
    `_ONE_LINE_NOTE`: "this workspace cannot use them right now". The model was
    told the tool was unusable on exactly the turns it applies. A guard on the
    catalogue cannot see that; this one is built from the same two calls the
    loop makes.
    """
    enum = ACTION_SCHEMA["properties"]["tool"]["enum"]
    reachable = agent_loop.reachable_tools(enum, dataset_path="/x/d.csv")
    assert "profile_dataset" in reachable, "reachable_tools read nothing"
    assert TOOL in reachable, "a dataset run is not offered the map at all"

    # The TOOLS sections only: HOW TO THINK also names the tool, and that line
    # is passed through whatever is reachable, so counting it here would hide a
    # missing specification behind a rule that mentions it.
    #
    # And a line SPECIFIES the tool only when it LEADS with it. `query_graph`'s
    # description says "CHECK IT BEFORE map_relationships" — a cross-reference,
    # in the TOOLS block, that made this count 2 and read as a duplicate
    # specification. The head-token rule is `_tool_catalogue`'s own, so the
    # test and the parser agree about what a specification is instead of one
    # matching substrings.
    def _specifies(line: str) -> bool:
        return line.strip().split("(")[0].split(" ")[0].strip() == TOOL

    rendered = [
        line for line in agent_loop.compressed_rules(reachable)
        if _specifies(line) and line.label == agent_loop.CAT_TOOLS
    ]
    assert len(rendered) == 1, f"the tool appears {len(rendered)} times in the TOOLS block"
    line = rendered[0]
    # A headline is `_clip`ped to `_ONE_LINE_CHARS` + " …". Anything longer is
    # the full specification, which is the only form that carries arguments.
    assert len(line) > agent_loop._ONE_LINE_CHARS + 8, (
        "compressed to a headline: the model gets the name and no case law: " + line
    )
    assert not line.endswith("…"), "truncated"
    # WHEN to reach for it, not just what it does: `rank_signals` is the
    # strictly-more-familiar neighbour and absorbs this one's traffic unless the
    # description says what it buys.
    assert "profile_dataset" in line, "the description never says when this is the next step"
    assert "rank_signals" in line, "the description never separates it from its neighbour"
    # And the note that made the compressed form a REFUSAL must not be talking
    # about this tool. It is emitted once, for whatever is still on one line.
    assert agent_loop._ONE_LINE_NOTE not in line


def test_the_tool_is_plannable():
    assert TOOL in PLANNABLE


def test_the_tool_promotes_to_a_registered_replayable_capability():
    assert TOOL in _TOOL_TO_CAPABILITY
    capability, args = _TOOL_TO_CAPABILITY[TOOL]
    assert capability in _registry_ids()
    assert capability in REPLAYABLE
    # The rename the promotion needs: the loop takes `path`, the capability
    # declares `dataset_path`, and a promotion that passes the wrong name is a
    # pipeline that validates at design time and fails when the schedule fires.
    declared = _registry_ids() and register_builtins(CapabilityRegistry()).get(capability)
    assert set(args.values()) <= set(declared.input_schema["properties"])


def test_a_capability_that_returns_no_file_is_declared_as_one(mapped_body):
    """`PRODUCES_NO_FILE` is DERIVED here from the capability's own output.

    The set is a claim about what a capability returns, and it is pinned
    elsewhere as an exact literal — so a text-output capability registered
    without being added to it disagreed with three other statements of the same
    fact and nothing failed. `run()` records a node's file only from a `path`
    key; without membership `pipeline_graph` lets the edge through, and at run
    time the downstream node keeps the run's SEED dataset and files last
    month's CSV as this node's result, with the run stored `complete`.

    Derived, not asserted: the map is INVOKED and its keys are read.
    """
    body = mapped_body
    assert body.get("status") == "ok", "the map did not run, so this guard read nothing"
    capability = _TOOL_TO_CAPABILITY[TOOL][0]
    assert ("path" in body) == (capability not in PRODUCES_NO_FILE), (
        f"{capability} returns keys {sorted(body)} and its PRODUCES_NO_FILE "
        f"membership is {capability in PRODUCES_NO_FILE}"
    )


def test_the_capability_id_is_the_one_the_map_stamps_on_its_own_edges(mapped):
    """`relationships.py` writes `{"capability": ...}` into every edge's
    evidence. That string is a LINEAGE POINTER: if it names something the
    registry does not have, the edge cites a capability nobody can run."""
    stamped = {
        value.value
        for node in ast.walk(ast.parse(inspect.getsource(relationships)))
        if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values)
        if isinstance(key, ast.Constant) and key.value == "capability"
        and isinstance(value, ast.Constant) and isinstance(value.value, str)
    }
    assert stamped, (
        "no capability literal was found in relationships.py, so this guard read nothing"
    )
    assert stamped <= _registry_ids(), f"edges cite unregistered capabilities: {sorted(stamped)}"


def test_the_execute_branch_actually_runs_and_returns_the_map(mapped, mapped_body):
    """Behavioural, not a source scan: a branch that exists and raises is the
    same outage as a branch that was never written."""
    body = mapped_body
    assert body["status"] == "ok"
    assert body["map"], "no pair cleared the threshold on data built to have one"
    # The summary leads, so an EMPTY map still reads as a result rather than as
    # a tool that did not run.
    assert mapped.startswith(body["summary"][:40])


def test_a_missing_path_refuses_with_what_to_send(temp_workspace):
    """House rule 6: a control that will refuse must say what to do instead.

    The argument names are DERIVED from the capability's own `required` list
    and the promotion rename, not typed here: `assert "path" in observation`
    passed on any sentence containing the word, including one that never said
    what to send.
    """
    loop = AgentLoop("proj-rel-empty")
    observation, ok, error_class = loop._execute(TOOL, {}, 0)
    assert not ok
    assert error_class == "InvalidArguments"

    capability, rename = _TOOL_TO_CAPABILITY[TOOL]
    loop_name = {v: k for k, v in rename.items()}
    required = register_builtins(CapabilityRegistry()).get(capability).input_schema["required"]
    assert required, "the capability requires nothing, so this guard checked nothing"
    for arg in required:
        assert f"'{loop_name[arg]}'" in observation, (
            f"the refusal never names the missing argument {loop_name[arg]!r}: {observation}"
        )
    # …and says WHAT to put there. A name alone is a diagnosis, not an
    # instruction, and the next turn spends a call finding out.
    assert "dataset" in observation, observation


# ----------------------------------------------------------------------
# 2. WHAT IT MAY GROUND
# ----------------------------------------------------------------------
def test_the_map_grounds_its_own_figures(mapped, mapped_body):
    """The non-vacuous half. A measurement the agent may run and may not quote
    is a measurement it will re-derive by hand in run_python."""
    ledger = EvidenceLedger()
    ledger.add(Evidence(kind=_GROUNDING_TOOLS[TOOL], content=mapped,
                        ref_id="step-0:map_relationships"))
    edge = mapped_body["map"][0]
    result = Gate.check(
        f"The two columns move together at a strength of {edge['strength']} "
        f"on {edge['n']} rows.",
        ledger,
    )
    numeric = [v for v in result.verdicts if v.claim.kind is ClaimKind.NUMERIC]
    assert numeric, "no figure was extracted, so this test asserts nothing"
    assert all(v.verdict is Verdict.GROUNDED for v in numeric), result.summary()


def test_the_map_cannot_ground_a_causal_sentence(mapped):
    """THE JUDGEMENT, pinned. An edge is an association; "X drives Y" is not."""
    ledger = EvidenceLedger()
    ledger.add(Evidence(kind=_GROUNDING_TOOLS[TOOL], content=mapped,
                        ref_id="step-0:map_relationships"))
    result = Gate.check("Column a drives column b.", ledger)
    causal = [v for v in result.blocking if v.claim.kind is ClaimKind.CAUSAL]
    assert causal, "a full relationship map licensed a causal sentence"
    assert not result.safe
    # And the structural reason it can never be admitted by accident: the kind
    # chosen for this tool is not in CAUSAL_KINDS, which is empty by
    # construction. Changing that is a decision in antihallucination.py, never a
    # side effect of adding a name to `_GROUNDING_TOOLS`.
    assert _GROUNDING_TOOLS[TOOL] not in CAUSAL_KINDS


# ----------------------------------------------------------------------
# 3. A PARTIAL RUN NAMES THE DOOR IT LEFT BY
# ----------------------------------------------------------------------
class _DyingLLM:
    """Answers once, then returns what the re-run's first task actually got.

    `stop: schema_failure | run_status: failed | findings: 0` — after the run
    had profiled the file, screened it for leakage and recorded a hypothesis
    that correctly named the confound.
    """

    TRUNCATION = ("response truncated at the output token limit; result would be "
                  "incomplete: $: expected type ['object'], got list")

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append(prompt.full_text())
        if self._actions:
            return CompletionResult(ok=True, source="model", data=self._actions.pop(0))
        return CompletionResult(ok=False, source="unavailable", reason=self.TRUNCATION)


def test_a_schema_failure_that_measured_something_is_partial_and_says_so(
    temp_workspace, monkeypatch
):
    """The reported reason must be the TRUE one.

    `_finish_partial` is reachable from every exit now, which saved the three
    good steps — and it stamped `budget_partial` on all of them, so a malformed
    response arrived at the user as "raise your token budget", the one action
    that could not possibly help.
    """
    path = _dataset("proj-rel-die")
    llm = _DyingLLM([{"thought": "look first", "tool": "profile_dataset", "path": path}])
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)

    result = AgentLoop("proj-rel-die", max_steps=4).run("what relates to what?", path)

    assert result.steps and result.steps[0].ok, "nothing was measured, so nothing is partial"
    assert result.run_status == "partial"
    assert result.stopped_reason in PARTIAL_REASONS
    # NAMES THE DOOR, in the reason and in the sentence the user reads.
    assert "schema" in result.stopped_reason
    assert "budget" not in result.stopped_reason
    assert "budget" not in result.stopped_explanation.lower(), result.stopped_explanation
    assert "maxTokens" not in (result.answer or ""), result.answer
    assert "Try a different model" in result.stopped_explanation


def test_a_budget_partial_still_tells_the_user_to_raise_the_budget():
    """The other door, unchanged: the fix must not make every exit generic."""
    assert partial_reason("budget_exhausted") == "budget_partial"
    assert "maxTokens" in STOP_REASONS["budget_partial"]


def _stop_reasons_the_loop_can_emit() -> set[str]:
    """Every reason the module ASSIGNS, read out of its own source.

    Enumerated from the emitters rather than from `STOP_REASONS` itself: a test
    that iterates the dict can only ever prove the dict agrees with itself, and
    the bug this exists to catch is a new exit with no entry — "an unexplained
    stop", which reaches the user as "The run stopped for an unrecorded
    reason."
    """
    from tests.conftest import code_text

    tree = ast.parse(code_text(inspect.getsource(agent_loop)))
    emitted: set[str] = set()
    doors: set[str] = set()
    for node in ast.walk(tree):
        # `result.stopped_reason = "max_steps"` and the LoopResult(...) kwarg.
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == "stopped_reason":
                    emitted.add(node.value.value)
        if isinstance(node, ast.keyword) and node.arg == "stopped_reason":
            if isinstance(node.value, ast.Constant):
                emitted.add(node.value.value)
        # `classify_stop` maps the LLM layer's refusal onto a door, and every
        # door reaches `_finish_partial`, so each has a partial twin.
        if isinstance(node, ast.FunctionDef) and node.name == "classify_stop":
            doors |= {
                sub.value.value
                for sub in ast.walk(node)
                if isinstance(sub, ast.Return) and isinstance(sub.value, ast.Constant)
            }
    assert emitted and doors, "no stop reasons were read out of agent_loop.py"
    return emitted | doors | {partial_reason(d) for d in doors | {"budget_exhausted"}}


def test_every_stop_reason_the_loop_can_emit_has_an_explanation():
    reasons = _stop_reasons_the_loop_can_emit()
    # The scan is real: these are reasons this round's work either added or
    # depends on, and a scan that found none of them read the wrong thing.
    assert {"schema_failure", "schema_failure_partial", "budget_partial", "uncertified"} <= reasons
    missing = sorted(r for r in reasons if not STOP_REASONS.get(r))
    assert not missing, f"the loop can stop with no explanation for: {missing}"


def test_a_partial_reason_is_reported_as_partial_and_never_as_failed():
    """`run_status` reads PARTIAL_REASONS, which is DERIVED from the naming rule.

    It was a literal holding one name, so the second partial reason would have
    reported `failed` while carrying a partial write-up as its answer.
    """
    from app.engines.agent_loop import LoopResult

    for reason in PARTIAL_REASONS:
        assert LoopResult(stopped_reason=reason).run_status == "partial"
    assert len(PARTIAL_REASONS) > 1, "only one door can settle partially again"


def test_the_step_ceiling_settles_partially_too(temp_workspace, monkeypatch):
    """The door the generalisation missed, asserted where it happens: a RUN.

    `max_steps_partial` was generated into STOP_REASONS and into
    PARTIAL_REASONS by the naming rule and had NO PRODUCER — there was no
    `_finish_partial` call at the bottom of `run`, so a run that measured two
    things and ran out of steps still reported `run_status='failed'`,
    `answer=None`, zero findings. That is the alpha defect the round claims to
    have generalised to "ANY exit", at the one exit it was not wired to.
    """
    path = _dataset("proj-rel-steps")
    step = {"thought": "look", "tool": "profile_dataset", "path": path}
    # Never finishes: the ceiling is the only way out.
    llm = _DyingLLM([step, step, step, step])
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)

    result = AgentLoop("proj-rel-steps", max_steps=2).run("what relates to what?", path)

    # THE COUNT IS NO LONGER FIXED, and that is the point of `step_budget`: a
    # run that is still learning when it reaches its ceiling gets more room,
    # bounded by `step_budget.HARD_CEILING`. This run grounds a profile on
    # every step, so it earns an extension — and still ends at a ceiling, still
    # partially, which is what this test is about. Asserting the exact number
    # would be asserting that the ceiling is a constant, which it is not.
    assert result.steps and all(s.ok for s in result.steps), "nothing was measured"
    assert len(result.steps) >= 2
    assert result.stopped_reason == "max_steps_partial"
    assert result.run_status == "partial"
    assert result.answer and "PARTIAL RESULT" in result.answer
    # The write-up names THIS door, not "unknown" and not the budget.
    assert "max_steps" in result.answer
    assert "budget" not in result.stopped_explanation.lower(), result.stopped_explanation


def test_a_ceiling_that_measured_nothing_is_still_a_plain_failure(
    temp_workspace, monkeypatch
):
    """Absence is a real value. `_finish_partial` returns False when no step
    MEASURED anything, and the run keeps the bare `max_steps` reason — without
    that half, every dead run arrives dressed as a partial result, which is the
    same lie as the one this door used to tell in the other direction."""
    path = _dataset("proj-rel-empty-steps")
    # Succeeds, grounds nothing: `write_file` is deliberately not in
    # `_GROUNDING_TOOLS` (bytes appearing is not a measurement).
    step = {"thought": "note it", "tool": "write_file", "path": "notes.md",
            "content": "nothing measured yet"}
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", _DyingLLM([step, step]))

    result = AgentLoop("proj-rel-empty-steps", max_steps=2).run("anything", path)

    assert result.steps and all(s.ok for s in result.steps)
    assert result.stopped_reason == "max_steps"
    assert result.run_status == "failed"
    assert result.answer is None
