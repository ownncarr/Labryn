"""Compile typed blocks into a prompt, instead of writing prompts in strings.

THE USER'S GOAL, VERBATIM: *"Same research state. Different compiled prompt.
Same harness guarantees."* And: *"Labrynn should not 'write prompts' directly in
random strings. It should compile from typed blocks."*

THE ACCEPTANCE GATE, WHICH IS WHY THIS FILE IS SHAPED THE WAY IT IS.
Phase 1 must emit BYTE-IDENTICAL output to what `agent_loop._next_action`
produces today for the default profile. A compiler that cannot reproduce the
existing prompt exactly is not a compiler; it is a SECOND PROMPT-ASSEMBLY PATH
beside the first, which is this codebase's dominant defect (*a fact written in
two places, one of which is the truth and the other what the system acts on*)
at the largest scale it could occur. `tests/test_the_prompt_is_compiled_not_
written.py` drives the real `_next_action` through a recorder and compares
`PromptPlan.parts()` element by element. It is a PERMANENT regression test, not
a one-off proof: until the wiring lands (see `WIRING_FOR_X2` at the bottom) the
arrangement genuinely does exist in two places, and that test is the mechanical
guard that they cannot drift apart silently.

WHAT THIS COMPILER OWNS AND WHAT IT CALLS -- the "promote before you add" line,
drawn once so nobody has to guess it again:

  CALLED, never restated. Every fact whose RENDERING already has an owner is
  taken as rendered text from that owner:
    * `compressed_rules(reachable)`   -> the stable prefix, already `Section`s
                                         labelled CAT_SYSTEM / CAT_TOOLS, so the
                                         tool-contract split is read off the
                                         labels rather than re-derived.
    * `reachable_tools(...)`          -> which tools this turn offers.
    * `workspace_state.build(...)`    -> what the workspace holds.
    * `handoff.build_handoff(...)`    -> the compacted record of this run.
    * `affordances.build(...)`        -> what having those files makes possible.
    * `_reading_ledger` / `_attempt_ledger` / `_citable_facts` / `recall`
                                      -> read, tried, citable, recalled.
    * `demote_finished_reads` / `history_window` -> which turns survive.
  Duplicating any of those templates here would be the second-copy defect at
  exactly the scale this track exists to prevent.

  OWNED, because after the wiring lands nobody else renders them. These six
  templates live inline in `_next_action` today and have no other owner:
  the OBJECTIVE/DATASET lines, the PLAN block, the PRE-REGISTERED list, the
  FILES join, the HISTORY header, and the closing instruction.

WHAT IS NOT HERE, AND WHY.
`max_tools_per_turn` is not implemented. Removing a tool from the menu is a
constraint, and the measured cousin of that constraint -- the router -- is right
42.9% of the time and would have overruled the run on 57.1% of the turns it
fired (BUILD_ROUTER). A mis-ordered tool costs nothing; a tool that is not on
the menu cannot be recovered from inside the turn. So this compiler varies
ORDER and VERBOSITY and refuses to vary the SET.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from typing import Any, Iterable, NamedTuple, Optional, Sequence

from app.engines.context_usage import (
    CAT_AFFORDANCES,
    CAT_HANDOFF,
    CAT_HISTORY,
    CAT_INSTRUCTION,
    CAT_OBJECTIVE,
    CAT_PLAN,
    CAT_RECALL,
    CAT_STATE,
    CAT_SYSTEM,
    CAT_TOOLS,
    compaction_buffer,
)
from app.engines.llm.client import PromptPlan, Section

# ---------------------------------------------------------------------------
# BLOCK KINDS
#
# The seven the user named, plus nothing. A kind is the compiler's handle on a
# block: it is what a profile policy orders and sets verbosity for. It is NOT a
# budget category -- that stays `CAT_*` so `ContextUsage` keeps working with no
# second enumeration of what a prompt contains.
# ---------------------------------------------------------------------------
OBJECTIVE = "ObjectiveBlock"
TOOL_CONTRACT = "ToolContractBlock"
EVIDENCE_SUMMARY = "EvidenceSummaryBlock"
RECOVERY_FACT = "RecoveryFactBlock"
OPEN_OBLIGATION = "OpenObligationBlock"
OUTPUT_SCHEMA = "OutputSchemaBlock"
SAFETY_BOUNDARY = "SafetyBoundaryBlock"

KINDS = (
    OBJECTIVE, TOOL_CONTRACT, EVIDENCE_SUMMARY, RECOVERY_FACT,
    OPEN_OBLIGATION, OUTPUT_SCHEMA, SAFETY_BOUNDARY,
)


@dataclass(frozen=True)
class Block:
    """One typed block. `text` is already rendered by whoever owns the fact.

    `anchor` is the name the omitted-context manifest uses and the name the
    model is given to refer back with. IT MUST RESOLVE. `_reading_ledger` once
    told a run that 45 KB it was HOLDING was unread; an id the agent cannot
    resolve is that same defect from the other side, and this project has
    already shipped it once. So an anchor is only ever the name of a block that
    is in this prompt, or -- when the block was dropped -- a `recover_with`
    string naming the tool call that brings it back.
    """

    kind: str
    category: str
    text: str
    anchor: str
    zone: str = "volatile"
    #: What the model should call to get this back if it is dropped. Empty
    #: means "cannot be recovered inside the turn", which is itself a reason
    #: not to drop it.
    recover_with: str = ""

    def __post_init__(self) -> None:
        assert self.kind in KINDS, f"unknown block kind {self.kind!r}"
        assert self.zone in ("stable", "volatile"), self.zone


class Omission(NamedTuple):
    """One line of the omitted-context manifest. Everything dropped is named."""

    anchor: str
    kind: str
    why: str
    recover_with: str
    tokens_saved: int


# ---------------------------------------------------------------------------
# MODEL CAPABILITY PROFILE
#
# "A profile field with no measurement behind it is a guess wearing a schema."
# So a field cannot be SET without a source. `Measured("", "")` is how a field
# says UNMEASURED out loud, and `__post_init__` refuses anything else.
# ---------------------------------------------------------------------------
UNMEASURED = ""


class Measured(NamedTuple):
    value: Any
    #: The ledger and table the number came from, or "" for UNMEASURED.
    source: str

    @property
    def is_measured(self) -> bool:
        return bool(self.source)


def unmeasured(note: str) -> "Measured":
    """A field nobody has measured. It carries the note, never a number."""
    return Measured(note, UNMEASURED)


@dataclass(frozen=True)
class ModelProfile:
    """What is KNOWN about a model, with the measurement beside each number.

    `context_window` is deliberately absent: `llm.detect_window` already reads
    it from the provider catalogue at runtime, and a constant here would be a
    second copy that goes stale the first time a provider raises a limit.
    """

    name: str
    tool_call_reliability: Measured
    json_reliability: Measured
    reasoning_depth: Measured
    repeat_execution_rate: Measured
    latency: Measured
    cost_per_run_usd: Measured
    prompt_style: Measured
    max_tools_per_turn: Measured
    needs_examples: Measured
    #: Attention policy. `IDENTITY` is the default and is what the byte-identity
    #: gate is proved against.
    placement: str = "IDENTITY"

    def __post_init__(self) -> None:
        for n in _MEASURED_FIELDS:
            v = getattr(self, n)
            assert isinstance(v, Measured), f"{n} must be a Measured, not {v!r}"

    def unmeasured_fields(self) -> list[str]:
        return [n for n in _MEASURED_FIELDS if not getattr(self, n).is_measured]


_MEASURED_FIELDS = (
    "tool_call_reliability", "json_reliability", "reasoning_depth",
    "repeat_execution_rate", "latency", "cost_per_run_usd",
    "prompt_style", "max_tools_per_turn", "needs_examples",
)

#: Where every measured number below came from, named once.
_EVAL = "BUILD_EVAL.md THE TABLE, 3 models x 8 tasks x 3 attempts at f381078"
_READPATH = "BUILD_READPATH.md by-model repeat table, 79 runs / 431 steps"
_ROUTER = "BUILD_ROUTER.md: router right 42.9%, would have overruled 57.1%"

#: The noise band that every one of these numbers sits inside. Stated with the
#: profiles, not somewhere else, because a profile read without it invites
#: exactly the over-reading the ledgers keep retracting.
NOISE_BAND_TASKS = 2.2


def _profile(name, valid, invalid, corr, repeat, usd) -> ModelProfile:
    return ModelProfile(
        name=name,
        # valid / (valid + invalid) executed steps per run.
        tool_call_reliability=Measured(round(valid / (valid + invalid), 3), _EVAL),
        # `schemaF` was 0% for all three models. Measured, and the honest
        # reading is that it has ZERO SPREAD and therefore discriminates
        # nothing -- it is here so nobody re-measures it hoping otherwise.
        json_reliability=Measured(1.0, _EVAL + " (schemaF column, 0% for all 3)"),
        reasoning_depth=Measured(corr, _EVAL + " (corr; spread 13.0 tasks vs +-2.2 band)"),
        repeat_execution_rate=Measured(repeat, _READPATH),
        # The sweep reports 86 wall-minutes at parallelism 4 for 72 runs. That
        # is a sweep total, not a per-model latency, and dividing it would be
        # inventing a number.
        latency=unmeasured("not isolated per model; BUILD_EVAL reports sweep wall time only"),
        cost_per_run_usd=Measured(usd, _EVAL + " (usd/run)"),
        # No experiment here has varied prompt STYLE and measured the effect.
        prompt_style=unmeasured("no experiment in this project has varied prompt style"),
        # NOT A NUMBER, ON PURPOSE. See the module docstring.
        max_tools_per_turn=unmeasured(
            "refused: narrowing the offered set is unrecoverable inside a turn; " + _ROUTER),
        needs_examples=unmeasured("no few-shot arm has been run against this harness"),
    )


PROFILES: dict[str, ModelProfile] = {
    "meta-llama/llama-3.1-8b-instruct": _profile(
        "meta-llama/llama-3.1-8b-instruct", 7.1, 3.3, 0.042, 0.397, 0.0123),
    "openai/gpt-oss-20b": _profile(
        "openai/gpt-oss-20b", 1.7, 0.7, 0.29, 0.016, 0.0027),
    "openai/gpt-oss-120b": _profile(
        "openai/gpt-oss-120b", 1.9, 0.3, 0.583, 0.000, 0.0076),
}

#: The profile the byte-identity gate is proved against. Every field UNMEASURED,
#: because "the model we happen to be pointed at" has not been measured -- and
#: an unmeasured default is honest where a copied one would be a guess.
DEFAULT_PROFILE = ModelProfile(
    name="default",
    tool_call_reliability=unmeasured("the configured model is not known to be one of the measured three"),
    json_reliability=unmeasured("as above"),
    reasoning_depth=unmeasured("as above"),
    repeat_execution_rate=unmeasured("as above"),
    latency=unmeasured("as above"),
    cost_per_run_usd=unmeasured("as above"),
    prompt_style=unmeasured("as above"),
    max_tools_per_turn=unmeasured("refused for every profile; " + _ROUTER),
    needs_examples=unmeasured("as above"),
    placement="IDENTITY",
)


def profile_for(model_name: str) -> ModelProfile:
    """The measured profile for this model, or the unmeasured default.

    Exact match only. A prefix match would silently hand `llama-3.1-70b` the
    8B model's 4%-correct numbers, and a profile that is wrong is worse than a
    profile that says it does not know.
    """
    return PROFILES.get((model_name or "").strip(), DEFAULT_PROFILE)


# ---------------------------------------------------------------------------
# ATTENTION POLICY
#
# The user's rule, verbatim: *"A 1M token model should not simply receive 1M
# tokens... context window size controls capacity, but attention policy
# controls quality."*
#
# PLACEMENT IS AN EMPIRICAL CLAIM ABOUT A MODEL, NOT A LAW, and Standing Order
# 4 binds it: a placement policy ships with the measurement that chose it or
# ships explicitly marked unmeasured. Nothing in this repository has measured
# block order against correctness, and the instrument that could says a
# correctness change below 2.2 tasks is not visible and needs ~400 runs per
# task. So `AS_SPECIFIED` is shipped, named, OFF BY DEFAULT and labelled
# UNMEASURED. Reordering is cheap to try and not cheap to believe.
#
# What it costs is measurable and was measured: reordering volatile blocks
# changes NO token count at all (the same blocks, the same text, joined by the
# same separator) and does not touch the preamble. So the risk of trying it is
# bounded at zero tokens and the only open question is quality.
# ---------------------------------------------------------------------------
PLACEMENTS: dict[str, str] = {
    "IDENTITY": "today's order, unchanged; the order the byte-identity gate proves",
    "AS_SPECIFIED": (
        "UNMEASURED. The order the user described: front = identity/rules/tool "
        "contract, middle = durable summaries and prior evidence, near end = "
        "objective, open obligations, capability, recovery facts, final lines = "
        "output schema and the single next instruction."
    ),
}

#: Under `AS_SPECIFIED`, the kinds that move to just before the closing
#: instruction. Everything else keeps its relative order, so the policy is a
#: STABLE PARTITION rather than a re-sort -- a re-sort would silently reorder
#: blocks nobody made a claim about.
_LATE_KINDS = (OBJECTIVE, OPEN_OBLIGATION, RECOVERY_FACT)


# ---------------------------------------------------------------------------
# CONTEXT WINDOW BUDGET
#
# PROMOTED, NOT INVENTED. Every slice below is computed by calling the code
# that already owns it. `ALPHA_RUN_CEILING` was already a share-based
# reservation with exactly one named slice; this gives the other slices names
# and one owner, and introduces no second reservation scheme.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class WindowBudget:
    total: int
    output_reserve: int
    schema_reserve: int
    system_reserve: int      # rules + tool contract, i.e. the preamble
    compaction_reserve: int
    recovery_reserve: int    # see below: 0 today, and that is a finding
    observation_cap: int
    evidence: int            # the remainder, which is what research gets

    @property
    def slices(self) -> dict[str, int]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def window_budget(
    window_tokens: int,
    reachable: Iterable[str],
    *,
    output_reserve: Optional[int] = None,
) -> WindowBudget:
    """Name every slice of the window, by calling the code that already sets it.

    `recovery_reserve` is 0 and that is not an oversight: nothing in this
    harness reserves room for recovery or failure notes today -- reroute
    notices and the attempt ledger are paid out of the evidence remainder like
    any other block. Naming it as zero is the honest report. Inventing a
    reserve would be a second reservation scheme beside `ALPHA_RUN_CEILING`,
    which is the one thing this was told not to do.
    """
    from app.engines.agent_loop import (
        compressed_action_schema,
        compressed_rules,
        observation_cap,
        preamble_tokens,
    )
    from app.engines.context_engine import DEFAULT_OUTPUT_RESERVE, estimate_tokens
    from app.engines.llm.client import _prepare_schema

    reachable = set(reachable)
    out = DEFAULT_OUTPUT_RESERVE if output_reserve is None else output_reserve
    # THE WIRE FORM, not the raw dict. `_prepare_schema` is the client's own
    # portability pass and what it emits is the bytes a call actually pays for;
    # measuring the dict reports a number no call ever sees (measured: 128
    # tokens light, at every reachability set).
    #
    # AND IT IS NOT IN THE PROMPT TEXT AT ALL. The client attaches it to the
    # request as a native structured-output field, so a budget that reasons
    # about "the prompt" as a string is describing something far smaller than
    # what the provider bills. At the invariant prefix measured by Track B it
    # is 3,888 of 8,926 tokens -- 44% -- which is why it is its own slice here
    # rather than folded into `system_reserve`.
    _, wire, _ = _prepare_schema(compressed_action_schema(reachable))
    schema_tokens = estimate_tokens(json.dumps(wire, sort_keys=True))
    # RULES ONLY. `preamble_tokens` is rules PLUS the wire schema, so taking it
    # whole here would count the schema twice. That these two slices still sum
    # back to `preamble_tokens` is asserted in the test suite rather than here:
    # a drift between them is a reporting bug, and raising inside a live run
    # over a reporting bug would end research that was going fine.
    system = estimate_tokens("\n\n".join(compressed_rules(reachable)))
    compaction = compaction_buffer(window_tokens)
    return WindowBudget(
        total=window_tokens,
        output_reserve=out,
        schema_reserve=schema_tokens,
        system_reserve=system,
        compaction_reserve=compaction,
        recovery_reserve=0,
        observation_cap=observation_cap(window_tokens),
        evidence=max(0, window_tokens - out - schema_tokens - system - compaction),
    )


# ---------------------------------------------------------------------------
# THE STATE THE COMPILER COMPILES
#
# Rendered text from the owner of each fact, plus the handful of raw values the
# six compiler-owned templates need. Nothing here is prose the compiler made up
# about a fact someone else owns.
# ---------------------------------------------------------------------------
@dataclass
class PromptState:
    objective: str = ""
    dataset_path: str = ""

    #: `workspace_state.build(...)`
    workspace_state: str = ""

    #: `history_window(...)` said a turn was dropped. Kept separate from
    #: `handoff` being non-empty on purpose: today's suppression of the PLAN
    #: and PRE-REGISTERED blocks keys on THIS, not on the handoff rendering to
    #: something, and collapsing the two would change behaviour in the one case
    #: where `build_handoff(...).render()` comes back empty.
    handing_off: bool = False
    #: `handoff.build_handoff(...).render()`
    handoff: str = ""

    #: The PLAN block's three inputs. `plan_steps` is the guard, exactly as
    #: `self.plan_steps` is today.
    plan_steps: bool = False
    plan_approach: str = ""
    plan_progress: str = ""

    #: (hypothesis, falsifier) for each registered-and-not-yet-tested entry.
    untested: Sequence[tuple[str, str]] = ()

    #: `recall.recall(...).render()`
    recall: str = ""

    #: `workspace_tools.workspace_tree(...)`, `_reading_ledger`, `_attempt_ledger`
    workspace_tree: str = ""
    read_ledger: str = ""
    attempt_ledger: str = ""

    #: `_citable_facts()`
    citable: str = ""
    #: `affordances.build(...)`, `_multiplicity_standing()`
    affordances: str = ""
    standing: str = ""

    #: The turns that survived `history_window` + `demote_finished_reads`, and
    #: how many there were before the window. Both are needed: the header names
    #: the ratio.
    history_kept: Sequence[str] = ()
    history_len: int = 0

    #: `reachable_tools(...)`, final for this turn.
    reachable: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Compiled:
    plan: PromptPlan
    schema: dict[str, Any]
    blocks: list[Block]
    manifest: list[Omission]
    budget: Optional[WindowBudget] = None

    def manifest_text(self) -> str:
        """The omitted-context manifest, as the model would be told it.

        Empty string when nothing was dropped, which is the default profile's
        answer and is why this never reaches the prompt today. A manifest that
        printed "nothing was omitted" every turn would be a per-turn cost for a
        fact the absence of the block already carries.
        """
        if not self.manifest:
            return ""
        return "\n".join(
            ["OMITTED FROM THIS PROMPT — named, because a summary that hides what "
             "it dropped is worse than the full text:"]
            + [f"  • {o.anchor} ({o.kind}): {o.why}. Recover with: {o.recover_with}"
               for o in self.manifest]
        )


# ---------------------------------------------------------------------------
# THE SIX TEMPLATES THIS COMPILER OWNS
#
# They live inline in `_next_action` today and have no other owner. Byte
# reproduction of each is what the acceptance gate checks, so they are copied
# here once and then never edited without that test being run.
# ---------------------------------------------------------------------------
_PLAN_HEADER = "PLAN (pre-registered before this run; it is the spine you execute against):"
_PLAN_FOOTER = (
    "Work the PENDING steps in order. If the evidence makes one pointless, say so "
    "in your `thought` and move on — the divergence is recorded either way, so "
    "skipping silently gains you nothing and costs the reader the reason."
)
_UNTESTED_HEADER = "PRE-REGISTERED AND NOT YET TESTED:"
_INSTRUCTION = "Emit the next single action as JSON."


def _volatile_blocks(state: PromptState) -> list[Block]:
    """Today's block list, in today's order, with a kind and an anchor each.

    THE ORDER IN THIS FUNCTION IS THE ACCEPTANCE GATE. Read it against
    `_next_action`; nothing else here changes what reaches the model.
    """
    out: list[Block] = []

    def add(kind, category, text, anchor, recover_with=""):
        out.append(Block(kind=kind, category=category, text=text,
                         anchor=anchor, recover_with=recover_with))

    add(OBJECTIVE, CAT_OBJECTIVE, f"OBJECTIVE: {state.objective}", "objective")
    if state.dataset_path:
        add(OBJECTIVE, CAT_OBJECTIVE, f"DATASET: {state.dataset_path}", "dataset")
    if state.workspace_state:
        add(EVIDENCE_SUMMARY, CAT_STATE, state.workspace_state, "workspace-state",
            "profile_dataset on the path named in FILES")
    if state.handing_off:
        add(EVIDENCE_SUMMARY, CAT_HANDOFF, state.handoff, "handoff")
    if state.plan_steps and not state.handing_off:
        add(OPEN_OBLIGATION, CAT_PLAN, "\n".join([
            _PLAN_HEADER,
            f"  approach: {state.plan_approach}",
            state.plan_progress,
            _PLAN_FOOTER,
        ]), "plan")
    if state.untested and not state.handing_off:
        add(OPEN_OBLIGATION, CAT_PLAN, "\n".join(
            [_UNTESTED_HEADER]
            + [f"  • {h}\n    falsified if: {f}" for h, f in state.untested]
        ), "pre-registered")
    if state.recall:
        add(EVIDENCE_SUMMARY, CAT_RECALL, state.recall, "recall")

    # THREE FACTS ABOUT ONE WORKSPACE, joined into one Section because that is
    # what today's prompt sends. The compiler holds them as three named pieces
    # so the manifest can name whichever one a profile drops, and joins them
    # here: the join is arrangement, which is exactly this function's job.
    # THREE FACTS ABOUT ONE WORKSPACE IN ONE SECTION, because that is what
    # today's prompt sends. The compiler holds them as three named inputs so
    # the manifest can name whichever one a profile drops, and joins them here
    # -- the join is arrangement, which is this function's job.
    #
    # AND IT IS THE CLEAREST THING THAT CANNOT BE COMPILED FROM TYPED STATE
    # TODAY: the attempt ledger is a RecoveryFactBlock fused into an
    # EvidenceSummaryBlock, so no placement policy can move recovery facts
    # without splitting this Section, and splitting it is a byte change. The
    # kind below is therefore EVIDENCE_SUMMARY, honestly, rather than a label
    # that claims a separation the bytes do not have.
    add(EVIDENCE_SUMMARY,
        CAT_STATE,
        "FILES:\n" + state.workspace_tree
        + (("\n\n" + state.read_ledger) if state.read_ledger else "")
        + (("\n\n" + state.attempt_ledger) if state.attempt_ledger else ""),
        "files")
    if state.citable:
        add(EVIDENCE_SUMMARY, CAT_STATE, state.citable, "measured-so-far")
    if state.affordances:
        add(TOOL_CONTRACT, CAT_AFFORDANCES, state.affordances, "affordances")
    if state.standing:
        add(SAFETY_BOUNDARY, CAT_AFFORDANCES, state.standing, "standing")
    if state.history_len:
        kept = list(state.history_kept)
        older = (
            f" (the last {len(kept)} turns of {state.history_len}; everything "
            "older is in the handoff above)" if state.handing_off else ""
        )
        add(EVIDENCE_SUMMARY, CAT_HISTORY,
            f"HISTORY{older}:\n" + "\n\n".join(kept), "history",
            "read_file on the path named in FILES")
    add(OUTPUT_SCHEMA, CAT_INSTRUCTION, _INSTRUCTION, "instruction")
    return out


def _stable_blocks(reachable: Iterable[str]) -> list[Block]:
    """The preamble, ABSORBED BY CALL. `compressed_rules` stays the authority.

    The kind is read off the `Section` label that function already sets, so the
    rules/tool-contract split is not decided a second time here.
    """
    from app.engines.agent_loop import compressed_rules

    return [
        Block(
            kind=TOOL_CONTRACT if getattr(s, "label", "") == CAT_TOOLS else SAFETY_BOUNDARY,
            category=getattr(s, "label", CAT_SYSTEM),
            text=str(s),
            anchor="tools" if getattr(s, "label", "") == CAT_TOOLS else "rules",
            zone="stable",
        )
        for s in compressed_rules(reachable)
    ]


def compile_prompt(
    state: PromptState,
    profile: ModelProfile = DEFAULT_PROFILE,
    *,
    window_tokens: int = 0,
) -> Compiled:
    """Typed state in, a prompt out. The default profile reproduces today byte
    for byte; everything a profile can change is order and verbosity.

    THE SET IS NEVER VARIED. `state.reachable` arrives already decided by
    `reachable_tools` and the grounding gate, and this function does not narrow
    it. See the module docstring for the measurement behind that refusal.
    """
    from app.engines.agent_loop import compressed_action_schema

    blocks = _stable_blocks(state.reachable) + _volatile_blocks(state)
    manifest: list[Omission] = []

    if profile.placement == "AS_SPECIFIED":
        volatile = [b for b in blocks if b.zone == "volatile"]
        # A STABLE PARTITION, not a sort: the closing instruction stays last,
        # the late kinds move in front of it in the order they already had, and
        # every other block keeps its relative position.
        tail = [b for b in volatile if b.kind == OUTPUT_SCHEMA]
        late = [b for b in volatile if b.kind in _LATE_KINDS and b not in tail]
        rest = [b for b in volatile if b not in late and b not in tail]
        blocks = [b for b in blocks if b.zone == "stable"] + rest + late + tail

    plan = PromptPlan(
        stable=[Section(b.category, b.text) for b in blocks if b.zone == "stable"],
        volatile=[Section(b.category, b.text) for b in blocks if b.zone == "volatile"],
    )
    return Compiled(
        plan=plan,
        schema=compressed_action_schema(state.reachable),
        blocks=blocks,
        manifest=manifest,
        budget=window_budget(window_tokens, state.reachable) if window_tokens else None,
    )


# ---------------------------------------------------------------------------
# WIRING_FOR_X2 -- `agent_loop.py` is not mine to edit.
#
# In `_next_action`, everything from `volatile: list[Section] = [...]` down to
# `prompt = PromptPlan(...)` / `schema = compressed_action_schema(reachable)`
# is replaced by building a `PromptState` from the SAME calls that are already
# there and compiling it. Nothing is recomputed; the engine calls keep their
# current positions (affordances must still be computed BEFORE `reachable`).
#
#     from app.engines import prompt_compiler as pc
#     ...
#     compiled = pc.compile_prompt(
#         pc.PromptState(
#             objective=objective,
#             dataset_path=dataset_path or "",
#             workspace_state=state,
#             handing_off=bool(handing_off),
#             handoff=handoff_text,          # "" unless handing_off
#             plan_steps=bool(self.plan_steps),
#             plan_approach=getattr(self.plan, "approach", ""),
#             plan_progress=self.plan_progress(),
#             untested=[(r["hypothesis"], r["falsifier"]) for r in registered],
#             recall=memory,
#             workspace_tree=wt.workspace_tree(self.project_id),
#             read_ledger=read_so_far,
#             attempt_ledger=tried,
#             citable=citable,
#             affordances=affordances,
#             standing=standing,
#             history_kept=_kept_turns if history else [],
#             history_len=len(history),
#             reachable=frozenset(reachable),
#         ),
#         pc.profile_for(getattr(self.llm, "model", "")),
#     )
#     prompt, schema = compiled.plan, compiled.schema
#
# Two notes X2 will need:
#   * `handoff_text` must be hoisted: today the `build_handoff(...).render()`
#     call is inline inside the `if handing_off:` append. Compute it into a
#     local (defaulting to "") and pass it; the `handing_off` flag stays the
#     guard, so behaviour is unchanged even if the render comes back empty.
#   * `registered` and `memory` are already locals with those names.
#
# `tests/test_the_prompt_is_compiled_not_written.py` proves the replacement is
# byte-identical BEFORE the wiring lands, and keeps proving it after.
# ---------------------------------------------------------------------------
