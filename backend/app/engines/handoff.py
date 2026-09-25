"""A structured handoff: what a FRESH context needs to carry on this investigation.

Why a handoff rather than a longer summary
------------------------------------------
For long-running work, clearing the context window ENTIRELY and starting again
from a structured artifact beats compacting the transcript. Two teams reported
it independently: SDK compaction alone was "not sufficient", and "the key
insight here was finding a way for agents to quickly understand the state of
work when starting with a fresh context window" -- solved with a progress file
read alongside the commit history, not with a better summariser.

The failure compaction produces here has a name: GOAL DRIFT. A summary keeps the
gist and loses the specifics, and the specifics are the whole instruction set --
the bound the user put on the work at turn 2, the avenue that was already tested
and closed at turn 40. Twelve locally-sensible steps later the run is answering
a question nobody asked. `planner.PLANNABLE` already anchors the goal by
committing, in advance, to what will be MEASURED; this module is what carries
that anchor across a context that no longer exists.

Why it is DERIVED, and never written down
-----------------------------------------
Every fact below already lives somewhere: `runs.objective`, the filed plan (a
pre-registration), `findings`, `hypotheses` and the verdict each earned, the
project's constraints, the user's own fact ledger, and the steps that recorded
writing a file. A hand-maintained progress file would be a second copy that has
to be updated on every state change and can therefore come to disagree with the
ledger -- and a progress file that disagrees with the run is worse than none,
because it is believed. So this is a VIEW, for the same reason `run_ledger` is:
it can be wrong about presentation, it cannot disagree with the run.

What a summary loses, and what this therefore must not
------------------------------------------------------
Two things, named because they are the two that cost the most to lose:

  * THE CONSTRAINTS THE USER GAVE. Measured elsewhere in this product: a
    standing preference stated at turn 2 was simply absent by turn 40. They are
    carried verbatim, from `memory` and from the project's own bounds, and they
    are never what a reduction drops.
  * WHAT HAS ALREADY BEEN RULED OUT. An agent that re-runs a dead end has
    drifted exactly as far as one that forgot the objective, and it costs a
    whole run to find out. Ruled-out is the single most expensive fact to
    rediscover, so it is also never dropped.

Absence is visible
------------------
A handoff that quietly omits something reads as complete, and the reader spends
the next hour acting as though it were. So `not_included` is rendered every
time, it names the transcript this replaces, and every budget reduction adds a
line to it saying what went and how to get it back. An unread list and an empty
list are different: `files_written is None` means nobody could read it, `[]`
means it was read and there were none.

TYPED, NOT PROSE -- AND THIS IS WHY IT MATTERS MOST AT A MODEL SWITCH
--------------------------------------------------------------------
This artifact was built before the engines it should read. `objective: str` was
prose while `objective.py` holds the typed contract; `open_question` was prose
while `run_graph.obligations` holds the typed one; `files_written` was paths
while the run graph addresses a file as `file:<path>@<sha256[:12]>`. Evidence
refs, recovery facts, the harness's own recommended next capability and the
prompt profile in force were absent entirely. Each of those has a typed producer
that landed after this module did, and none of their output reached the one
artifact that carries a run across a change of model.

They are here now, and a MODEL SWITCH is the case that makes the difference
load-bearing rather than cosmetic. A switch is the one event where carrying the
transcript is not merely expensive but WRONG: the new model would be reading
another model's voice, reasoning and mistakes as though they were its own
memory. What it must read instead is exactly what this artifact now carries --
the objective contract, the open obligations, the evidence refs and the file
hashes -- because those are facts about the INVESTIGATION and not about whoever
was answering. `model_session` records the switch; this is what continues across
it; `distill` is what turns the older observations into refs rather than prose.

EVERY REF CARRIED HERE RESOLVED AT BUILD TIME. `distill`'s rule, adopted whole:
the resolver runs before the artifact is constructed, and a ref with no row
behind it is not carried and is named in `not_included`. A handoff that hands a
fresh model a citation pointing at nothing is worse than one that admits it lost
it -- the model spends the run acting as though the evidence were in hand.

Bounded
-------
A handoff that grows with the run defeats its own purpose -- that is how the
transcript it replaces failed. The render is capped, the reductions are ordered
cheapest-to-rediscover first (a directory listing re-derives the file list; a
finding is one store read away by id), and the objective, the constraints, the
plan, the ruled-out set and the open question are outside the ladder entirely.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from app import store
from app.engines import memory, run_ledger
from app.engines.context_engine import ContextBudget, estimate_tokens, render_objective

logger = logging.getLogger("labrynn.handoff")

HANDOFF_HEADER = (
    "=== HANDOFF (derived from the store; no transcript, nothing summarised by a model) ==="
)

#: The ladder, cheapest-to-rediscover first, with the sentence the handoff says
#: about each when it takes that rung. Order is the whole design: a file list is
#: one directory listing away and a finding is one store read away, while the
#: five above cost a re-run or cannot be recovered at all.
_REDUCTIONS: tuple[tuple[str, str], ...] = (
    (
        "file_hashes",
        "the content hash beside each file -- the paths are still here, and hashing the "
        "file again re-derives it (which also tells you whether the bytes still match)",
    ),
    (
        "evidence_refs",
        "the index of this run's recorded observations -- each is one store read away by "
        "its own id, and the figures established from them are in the findings above",
    ),
    (
        "files_written",
        "the list of files this workspace's runs wrote -- list the workspace to re-derive it",
    ),
    (
        "finding_bodies",
        "the text of each finding -- its id, measured impact and gate verdict are still here, "
        "and the full text is in the store under that id",
    ),
    (
        "findings",
        "the finding rows themselves -- they are in the store for this project, by id",
    ),
)

#: What the artifact never carries, whatever the budget. Stated every time, and
#: it is the DEFAULT of `not_included` rather than something `build` attaches:
#: attached in the derivation only, a Handoff constructed any other way rendered
#: the "NOT IN THIS HANDOFF" header with nothing under it, which reads as
#: "nothing was omitted" -- the exact misreading this block exists to prevent.
_ALWAYS_OMITTED: tuple[str, ...] = (
    "the transcript of the context this replaces -- every prompt, thought and reply in it is "
    "gone and cannot be recovered from here. Anything that mattered is above or it is lost.",
    "the previous model's reasoning, IF THE MODEL CHANGED. Nothing above is another model's "
    "voice: every line of it was derived from the store. You are not continuing someone "
    "else's conversation, you are continuing this investigation.",
    "the raw output of each step -- persisted as the run's steps; read the ones you need by id.",
    "any code that was generated -- this product never shows it, on any path.",
    "the dataset's rows -- reference the file and profile it if you need the schema.",
)


def default_handoff_budget() -> int:
    """Tokens one rendered handoff may occupy: half of what the window has for content.

    Derived from `ContextBudget`, which is the same object the consumer budgets
    with, so there is no second formula over one number -- the shape that once
    let a fact ledger render 41,213 unevictable tokens and turn `"hi"` into a
    budget error. When `assemble_prompt_context` carries a handoff it re-renders
    against its OWN remaining target anyway, so this default only governs a
    standalone caller.
    """
    return max(600, ContextBudget.detect().available // 2)


# ----------------------------------------------------------------------
# THE ARTIFACT
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Handoff:
    """Where this investigation stands, sufficient to continue it from nothing."""

    project_id: str
    run_id: str
    run_status: str
    objective: str
    #: THE TYPED CONTRACT, as `objective.ObjectiveContract.to_dict()` filed it --
    #: answer type, subjects, aggregation, unit, output format, constraints and
    #: grouping. `objective` above is the question in PROSE and stays, because
    #: the question is what a reader recognises; this is what the answer has to
    #: BE, and it is the half a summary loses first.
    #:
    #: None means no contract was filed for this run, which is a different fact
    #: from one filed with `parsed: false` (no provider for the extraction). Both
    #: render as what they are; neither is smoothed into the other.
    contract: Optional[dict[str, Any]] = None
    #: The project's own bounds (RAM, time, hardware), as stored.
    constraints: dict[str, Any] = field(default_factory=dict)
    #: What the user said, in their words: constraints, preferences, corrections.
    standing: list[str] = field(default_factory=list)
    plan_approach: str = ""
    #: `{action, detail, status}` per pre-registered step, from the run ledger.
    plan_steps: list[dict[str, Any]] = field(default_factory=list)
    #: True when plan progress was INFERRED by matching tool names rather than
    #: recorded. Carried, not smoothed over: a fresh agent that reads an
    #: inferred "done" as recorded will skip a step that never ran.
    plan_provisional: bool = False
    #: `{id, title, impact, confidence, gate, body}` per established finding.
    findings: list[dict[str, Any]] = field(default_factory=list)
    #: `{statement, why}` per closed avenue. Never dropped.
    ruled_out: list[dict[str, Any]] = field(default_factory=list)
    #: What is still unanswered, most-committed-to first.
    open_question: list[str] = field(default_factory=list)
    #: None means the index could not be read -- which is NOT the same fact as
    #: an empty list, and must not render as one.
    files_written: Optional[list[str]] = None
    #: path -> `sha256[:12]`, for the files the run graph has a content hash
    #: for. THE HASH IS THE POINT: a path says which file, a hash says which
    #: BYTES, and a fresh context told "you wrote report.csv" cannot tell the
    #: file it is looking at from a later overwrite of it. `file:<path>@<sha>`
    #: is the run graph's own address for a file and this is the same one.
    #: A path with no hash is simply absent from here and still present above.
    artifacts: dict[str, str] = field(default_factory=dict)
    #: `{ref, tool}` per recorded observation whose ref RESOLVED when this was
    #: built. Not the observations themselves -- an index, `distill`'s rule:
    #: the block can never become the place the evidence lives.
    evidence_refs: list[dict[str, Any]] = field(default_factory=list)
    #: `{slot, ref, value}` per figure an ANSWER in this workspace cited, where
    #: the ref still resolves. This is the provenance a final write-up would
    #: otherwise lose when the model that established the figures is gone.
    cited: list[dict[str, Any]] = field(default_factory=list)
    #: `{planStep, action, reason}` per obligation the run took on and did not
    #: discharge -- `run_graph.obligations`, typed, rather than prose in
    #: `open_question`. Outside the reduction ladder: an obligation nobody
    #: carries is one nobody discharges.
    obligations: list[dict[str, Any]] = field(default_factory=list)
    #: What has already been TRIED AND FAILED, per `recovery.Attempt`. Never
    #: dropped, for `ruled_out`'s reason one level down: a fresh context that
    #: re-issues the call that already failed has drifted exactly as far as one
    #: that re-ran a closed avenue, and it costs a step to find out.
    recovery: list[str] = field(default_factory=list)
    #: The capability the HARNESS routed to on the last turn, if any. Carried
    #: because `_route` computes it from state the fresh context no longer has,
    #: and an empty string means the harness recommended nothing rather than
    #: that it recommended waiting.
    recommended: str = ""
    #: `model_session.ModelSessionState.to_dict()` for the model that will read
    #: this, plus the switch that brought it here. None when nothing recorded a
    #: session -- which is every handoff on a run that never changed model.
    session: Optional[dict[str, Any]] = None
    #: What this artifact never carries, stated so it cannot read as complete.
    #: Defaulted, not filled in by `build`, so the promise belongs to the
    #: ARTIFACT and not to one derivation of it.
    not_included: list[str] = field(default_factory=lambda: list(_ALWAYS_OMITTED))

    # ------------------------------------------------------------------
    def render(self, budget_tokens: Optional[int] = None) -> str:
        """The handoff as text, inside a fixed budget, saying what it dropped.

        Walks the reduction ladder until it fits. If even the smallest render is
        over, it is returned anyway: an over-budget handoff still names its own
        omissions, and the consumer reports the overrun (`AssembledContext`
        already has `over_budget` for exactly this). Silently returning nothing
        would hand a fresh agent a blank slate and no way to know it.
        """
        ceiling = default_handoff_budget() if budget_tokens is None else max(200, int(budget_tokens))
        text = ""
        for stage in range(len(_REDUCTIONS) + 1):
            text = self._render(_REDUCTIONS[:stage])
            if estimate_tokens(text) <= ceiling:
                return text
        return text

    # ------------------------------------------------------------------
    def _render(self, reductions: tuple[tuple[str, str], ...]) -> str:
        """The render with each offered rung taken ONLY IF IT MAKES IT SMALLER.

        Measured, never predicted. Every rung costs a line in NOT IN THIS
        HANDOFF, and twice now a rung has cost more than it saved: on a
        workspace that wrote no files, "none recorded." became a longer sentence
        about how to list the workspace; and over findings whose description is
        empty, giving up the bodies gives up nothing. Both made the render GROW
        as it reduced.

        That is not merely wasteful, it is a dead rung: a stage LARGER than the
        one above it can never fit a budget that the smaller one missed, so the
        ladder skips it and falls to the next rung down -- from every finding row
        straight to none of them, taking with it the ids that are the only handle
        back to the store, while the text says the ids are "still here".

        Predicting the payoff per rung ("are there any bodies?") is what this
        was, and it is wrong the moment one finding has a body and twenty do not
        -- the rung pays for one short line and costs a long one. So it asks the
        renderer instead. A rung that does not shrink this handoff is not taken,
        and therefore not claimed: the ladder cannot grow, and the NOT IN THIS
        HANDOFF block cannot name something the render still contains.
        """
        taken: tuple[tuple[str, str], ...] = ()
        text = self._render_stage(())
        for rung in reductions:
            smaller = self._render_stage(taken + (rung,))
            if len(smaller) < len(text):
                taken, text = taken + (rung,), smaller
        return text

    def _render_stage(self, reductions: tuple[tuple[str, str], ...]) -> str:
        dropped = {name for name, _ in reductions}
        lines = [
            HANDOFF_HEADER,
            f"run {self.run_id or 'none'} ({self.run_status}); "
            f"workspace {self.project_id}. You are resuming it with no memory of it.",
            "",
            # ONE renderer for goal + bounds, the same one the prompt context
            # uses. A second spelling of "RAM <= N MB" is how the default in one
            # copy drifts from the default in the other.
            render_objective(self.objective, self.constraints),
        ]

        # WHO IS READING THIS, AND WHAT THEY CAN HOLD. First, because a reader
        # that has just been handed an investigation should know in the first
        # screen whether the model it is running on can hold the harness at all
        # -- and because a switch that nobody recorded is indistinguishable
        # afterwards from a run that never switched.
        if self.session:
            lines.append("")
            lines.extend(_session_lines(self.session))

        lines.append("")
        lines.append(_contract_block(self.contract))

        lines.append("")
        lines.append(
            "STANDING INSTRUCTIONS FROM THE USER (their words; these outrank your own judgement):"
        )
        if self.standing:
            lines.extend(f"  - {s}" for s in self.standing)
        else:
            lines.append(
                "  none recorded in this workspace. That is what the ledger holds -- it is not "
                "a licence to assume they have no preferences."
            )

        lines.append("")
        if self.plan_steps or self.plan_approach:
            lines.append(
                "THE PLAN, PRE-REGISTERED BEFORE THE RUN (the goal anchor; execute against it):"
            )
            if self.plan_approach:
                lines.append(f"  approach: {self.plan_approach}")
            for s in self.plan_steps:
                detail = f" -- {s['detail']}" if s.get("detail") else ""
                lines.append(f"  [{s.get('status', 'unknown')}] {s.get('action', '')}{detail}")
            if self.plan_provisional:
                lines.append(
                    "  NOTE: which of these ran was INFERRED by matching tool names, not "
                    "recorded. Do not report a step as done on the strength of this line."
                )
        else:
            lines.append(
                "THE PLAN: none was filed for this run, so there is no pre-registration to "
                "execute against and no committed list of what would be measured."
            )

        lines.append("")
        lines.append(
            "ALREADY RULED OUT -- DO NOT RE-RUN THESE (re-testing a closed avenue is drift, "
            "and it costs a whole run to find out):"
        )
        if self.ruled_out:
            lines.extend(f"  - {r['statement']} ({r['why']})" for r in self.ruled_out)
        else:
            lines.append("  nothing has been ruled out yet -- every avenue is still open.")

        # NEVER IN THE LADDER. The same argument as ALREADY RULED OUT, one level
        # down: a call that already failed costs a step to re-discover and the
        # step is the expensive unit here. `recovery.attempts_from_steps` owns
        # the judgement; this only renders it.
        if self.recovery:
            lines.append("")
            lines.append(
                "ALREADY TRIED AND FAILED -- DO NOT RE-ISSUE THESE (the call failed once "
                "and the workspace has not changed in the way that would fix it):")
            lines.extend(f"  - {r}" for r in self.recovery)

        lines.append("")
        if "findings" in dropped:
            lines.append(
                f"ESTABLISHED SO FAR: {len(self.findings)} finding(s) recorded, not listed here "
                "(see below). Read them from the store before claiming anything."
            )
        elif self.findings:
            lines.append(f"ESTABLISHED SO FAR ({len(self.findings)}; full text in the store by id):")
            for f in self.findings:
                bits = [f"  - [{f['id']}] {f['title']}"]
                if f.get("impact"):
                    bits.append(f"impact: {f['impact']}")
                if f.get("confidence") is not None:
                    bits.append(f"confidence: {f['confidence']}")
                # "not run" and "not certifiable" are different verdicts, and a
                # missing gate row must never render as a failed gate -- nor as
                # a passed one.
                bits.append(f"gate: {f.get('gate') or 'not run'}")
                lines.append(" | ".join(bits))
                if f.get("body") and "finding_bodies" not in dropped:
                    lines.append(f"      {f['body']}")
        else:
            lines.append(
                "ESTABLISHED SO FAR: no finding has been recorded. Nothing here is measured yet."
            )

        # THE PROVENANCE OF WHAT IS ABOVE. An index, never a source: the
        # observation behind each ref is one store read away by that id, and it
        # resolved when this was built or it is not here.
        if self.cited and "evidence_refs" not in dropped:
            lines.append("")
            lines.append(
                f"FIGURES ALREADY CITED FROM THIS WORKSPACE ({len(self.cited)}) -- cite the "
                "same ref if you restate one, or the answer loses its provenance:")
            for c in self.cited:
                slot = f"{c['slot']}: " if c.get("slot") else ""
                lines.append(f"  - {slot}{c.get('value', '')}   [{c.get('ref', '')}]")
        if self.evidence_refs and "evidence_refs" not in dropped:
            lines.append("")
            lines.append(
                f"RECORDED OBSERVATIONS YOU CAN STILL READ ({len(self.evidence_refs)}; every "
                "one of these resolved when this handoff was built):")
            lines.append("  " + ", ".join(
                f"{e['ref']}" for e in self.evidence_refs))

        # When this rung has been taken the block is absent HERE and named in
        # NOT IN THIS HANDOFF below, with how to get it back.
        if "files_written" not in dropped:
            lines.append("")
            if self.files_written is None:
                lines.append(
                    "FILES WRITTEN: NOT READ -- the resource index could not be read, so this "
                    "list is missing, not empty. Assume files may exist; look before you write."
                )
            elif self.files_written:
                # WITH THE HASH WHERE THERE IS ONE. A path says which file; a
                # hash says which bytes, which is the difference between "you
                # wrote this" and "this is still what you wrote".
                shown = [
                    f"{name}@{self.artifacts[name]}"
                    if name in self.artifacts and "file_hashes" not in dropped else name
                    for name in self.files_written
                ]
                lines.append(
                    f"FILES WRITTEN BY THIS WORKSPACE'S RUNS ({len(self.files_written)}): "
                    + ", ".join(shown)
                )
            else:
                lines.append("FILES WRITTEN BY THIS WORKSPACE'S RUNS: none recorded.")

        lines.append("")
        lines.append("STILL OPEN -- START HERE:")
        if self.open_question:
            lines.extend(f"  {i + 1}. {q}" for i, q in enumerate(self.open_question))
        else:
            lines.append(
                "  nothing is outstanding: every pre-registered hypothesis has a verdict and "
                "every planned step ran. Report, or ask the user what to do next."
            )
        # TYPED, from `run_graph.obligations`, beside the prose ones rather than
        # merged into them: these are capabilities the run SELECTED and did not
        # use, which is a stronger fact than an unanswered question and the
        # reason is recorded per row. Absent rather than guessed when the record
        # was written by an older loop -- see `run_graph._obligations`.
        if self.obligations:
            lines.append("")
            lines.append(
                f"OBLIGATIONS THIS RUN TOOK ON AND DID NOT DISCHARGE ({len(self.obligations)}):")
            for o in self.obligations:
                why = o.get("reason") or "no reason recorded"
                step = f"step {o['planStep']}: " if o.get("planStep") is not None else ""
                lines.append(f"  - {step}{o.get('action', '')} ({why})")
        if self.recommended:
            lines.append("")
            lines.append(
                f"THE HARNESS ROUTED TO `{self.recommended}` ON THE LAST TURN. That is a "
                "recommendation computed from state, not an instruction, and the previous "
                "model may have had a reason to go past it that is not recorded here.")

        lines.append("")
        lines.append("NOT IN THIS HANDOFF (so you do not read it as the whole record):")
        lines.extend(f"  - {n}" for n in self.not_included)
        lines.extend(f"  - {why}" for _, why in reductions)
        return "\n".join(lines)


# ----------------------------------------------------------------------
# THE TWO TYPED BLOCKS THAT ARE RENDERED RATHER THAN QUOTED
# ----------------------------------------------------------------------
def _contract_block(contract: Optional[dict[str, Any]]) -> str:
    """The typed objective contract, or the honest absence of one.

    THREE STATES, NOT TWO, and collapsing any pair of them is the misreading
    this block exists to prevent: no contract filed at all; a contract filed
    that nobody could parse (no provider for the extraction, `parsed: false`);
    and a contract with slots. The first two both mean "code cannot check the
    answer against the ask" and they mean it for different reasons, and the fix
    is different -- one is a wiring gap, the other is a missing API key.
    """
    if contract is None:
        return (
            "WHAT THE ANSWER HAS TO BE: no objective contract was filed for this run, so "
            "there is no typed target to check an answer against. The question above is "
            "all there is; read it as the whole specification.")
    if not contract.get("parsed"):
        notes = "; ".join(str(n) for n in (contract.get("notes") or [])) or "no reason recorded"
        return (
            "WHAT THE ANSWER HAS TO BE: a contract was filed and NOT PARSED "
            f"({notes}). Nothing below was extracted, so no slot can be checked -- that is "
            "UNCHECKED, which is not the same as satisfied and must not be reported as it.")
    bits = [f"  answer type: {contract.get('answerType')}"]
    for name, label in (("subjects", "about"), ("grouping", "per")):
        values = [str(v) for v in (contract.get(name) or []) if str(v)]
        if values:
            bits.append(f"  {label}: " + ", ".join(values))
    if contract.get("aggregation") and contract.get("aggregation") != "none":
        bits.append(f"  aggregation: {contract['aggregation']}")
    if contract.get("unit"):
        bits.append(f"  unit: {contract['unit']}")
    if contract.get("outputFormat"):
        bits.append(f"  output format: {contract['outputFormat']}")
    for c in contract.get("constraints") or []:
        bits.append(
            f"  {c.get('kind', 'filter')}: {c.get('field', '')} {c.get('op', '')} "
            f"{c.get('value', '')}".rstrip())
    return "WHAT THE ANSWER HAS TO BE (filed before any evidence existed):\n" + "\n".join(bits)


def _session_lines(session: dict[str, Any]) -> list[str]:
    """Which model is reading this, what it can hold, and whether it switched.

    THE SHORTFALL IS SPELLED OUT IN TOKENS when there is one, because that is
    the difference between a run that dies with a provider error naming none of
    this and one that was told before it started. `MinimumContract` computes it;
    nothing here recomputes it.
    """
    lines = [f"YOU ARE RUNNING ON {session.get('key') or 'an unrecorded model'}."]
    switch = session.get("switch") or {}
    if switch:
        lines.append(
            f"  THE MODEL CHANGED: {switch.get('previousKey')} -> {switch.get('newKey')} "
            f"(reason: {switch.get('reason')}). Nothing above came from that model's "
            "transcript; all of it was re-derived from the store.")
    fit = session.get("fit") or ""
    if fit:
        lines.append(f"  {fit}")
    unmeasured_fields = session.get("unmeasured") or []
    if unmeasured_fields:
        lines.append(
            "  UNMEASURED for this model, so do not plan against them: "
            + ", ".join(str(f) for f in unmeasured_fields))
    return lines


# ----------------------------------------------------------------------
# DERIVATION
# ----------------------------------------------------------------------
#: The kinds this module renders SOMEWHERE ELSE, plus the one kind that is an
#: observation rather than an instruction. Everything else in the user's ledger
#: is a standing instruction, so the standing kinds are what is LEFT of
#: `memory.KINDS` -- the derivation runs in the safe direction. Listing the
#: standing kinds instead (the previous spelling, `k for k in memory.KINDS if k
#: in ("constraint", "preference", "correction")`) was a no-op filter dressed as
#: a guard: the literal is already a subset, so the filter could not change the
#: result, and the authoritative list was the literal. A fourth standing kind
#: added to `memory.KINDS` would have been a live fact in the ledger, absent from
#: the handoff, with the block printing the other three as the complete set.
#: `test_every_kind_the_user_can_record_reaches_the_handoff` adds one and fails
#: if it reaches neither this list nor the render.
_RENDERED_ELSEWHERE = (
    "ruled_out",       # `_ruled_out`, under ALREADY RULED OUT
    "open_question",   # `_open_question`, under STILL OPEN
    "hunch",           # `_open_question` too, last: a lead, not an instruction
)

#: Hypothesis statuses that CLOSE an avenue. `not_supported` is in it for the
#: reason `context_engine.render_ruled_out` documents: raw-significant but
#: withdrawn by multiplicity correction is still tested, and leaving it out lets
#: the agent re-propose what it just withdrew.
_CLOSED_STATUSES = ("refuted", "not_supported")


def _standing(mem: memory.Memory) -> list[str]:
    """The user's own instructions, oldest first, with the kind that qualifies them.

    `memory.KINDS` is read HERE rather than filtered once at import, so that a
    kind added to it is carried by the next handoff rather than by the next
    restart -- and so the guard can add one and watch it come through.
    """
    standing = tuple(k for k in memory.KINDS if k not in _RENDERED_ELSEWHERE)
    return [
        f"{f.kind.replace('_', ' ')}: {f.statement}"
        for f in mem.live
        if f.kind in standing
    ]


def _verdict_of(entry: dict[str, Any]) -> str:
    """The adjudicated verdict on one pre-registration, or "" when there is none.

    Same two spellings `context_engine.render_finding` reads, because they are
    the same objects: `adjudicate` writes `verdict`, older rows carry
    `standing_verdict`.
    """
    verdict = entry.get("verdict") or {}
    if not isinstance(verdict, dict):
        return str(verdict)
    return str(verdict.get("verdict") or verdict.get("standing_verdict") or "")


def _ruled_out(tested: list[dict[str, Any]], pre_reg: list[dict[str, Any]], mem: memory.Memory):
    """Every closed avenue, from the three places one can be closed.

    Deduplicated on the statement, because a pre-registered hypothesis that was
    refuted appears both in the hypothesis rows and in the pre-registration
    report -- the same fact, recorded twice by two subsystems, and listing it
    twice would make the most important block in the handoff read as noise.
    """
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(statement: str, why: str) -> None:
        key = " ".join(str(statement).split()).casefold()
        if key and key not in seen:
            seen.add(key)
            out.append({"statement": str(statement).strip(), "why": why})

    for h in tested:
        if h.get("status") not in _CLOSED_STATUSES:
            continue
        why = str(h.get("status"))
        # "not measured" must not print as a number. An effect the store does
        # not hold is stated as absent, not as zero and not as a guess.
        why += f"; measured effect {h['effect']}" if h.get("effect") is not None else "; no effect recorded"
        if h.get("sampleN") is not None:
            why += f"; n={h['sampleN']}"
        add(h.get("statement") or "", why)

    for entry in pre_reg:
        verdict = _verdict_of(entry)
        if "refut" not in verdict.lower():
            continue
        add(
            entry.get("hypothesis") or "",
            f"pre-registered and {verdict}; falsified if: {entry.get('falsifier') or 'unrecorded'}",
        )

    for f in mem.live:
        if f.kind == "ruled_out":
            add(f.statement, "the user ruled this out")
    return out


def _open_question(
    tested: list[dict[str, Any]],
    pre_reg: list[dict[str, Any]],
    plan_steps: list[dict[str, Any]],
    mem: memory.Memory,
) -> list[str]:
    """What is outstanding, most-committed-to first.

    The order is the commitment order: a pre-registered hypothesis with no
    verdict is a promise the run made before it saw any data, a planned step is
    the same promise one rung weaker, and the user's own open question is what
    they asked for. Nothing here is invented -- if all three are empty the
    render says so rather than manufacturing a next step.
    """
    out: list[str] = []
    for entry in pre_reg:
        if entry.get("tested") or _verdict_of(entry):
            continue
        out.append(
            f"test the pre-registered claim: {entry.get('hypothesis') or ''} "
            f"(falsified if: {entry.get('falsifier') or 'unrecorded'})"
        )
    for h in tested:
        if h.get("status") == "untested" and h.get("statement"):
            out.append(f"test the recorded hypothesis: {h['statement']}")
    for s in plan_steps:
        # "not done" rather than `in ("pending", "skipped")`. `run_ledger` gives a
        # planned step exactly one of done/pending/skipped, so re-typing its two
        # unrun spellings here would be the same fact in two modules: rename one
        # there and this filter silently matches nothing, and every unrun step
        # drops out of STILL OPEN with no test failing. Asking "did it run" reads
        # the ledger's vocabulary instead of copying it.
        if s.get("status") != "done":
            detail = f" -- {s['detail']}" if s.get("detail") else ""
            out.append(f"run the planned step {s.get('action', '')}{detail}")
    out.extend(f"the user's open question: {f.statement}" for f in mem.live if f.kind == "open_question")
    # Last, because it is the weakest commitment in the list: nobody promised to
    # test it. It is still the user's own lead, and dropping it is how a fresh
    # agent ends up re-proposing what the user already suggested at turn 2.
    out.extend(f"the user's untested hunch: {f.statement}" for f in mem.live if f.kind == "hunch")
    return out


def _files_written(project_id: str) -> Optional[list[str]]:
    """Names of files the runs in this workspace recorded writing, or None.

    Goes through `resources`, which owns the per-tool extraction of "which path
    did this step write" (`write_file` names it in its args, `transform_data`
    reports it as `outputPath`). Re-deriving that here would be a second copy
    walking fewer steps -- the defect this codebase pays for most often.

    None on failure, never []: "the index could not be read" and "nothing was
    written" are different facts, and the render keeps them different.
    """
    try:
        from app.engines import resources

        written = resources._written([project_id])
    except Exception:  # pragma: no cover - a view must never fail a resume
        logger.debug("Could not read written files for %s", project_id, exc_info=True)
        return None
    return sorted({name for (pid, name) in written if pid == project_id})


def _artifacts(project_id: str) -> dict[str, str]:
    """path -> `sha256[:12]`, newest version per path, from the run graph.

    THE GRAPH ALREADY HOLDS THE HASH. A file node's id IS
    `file:<path>@<sha256[:12]>` and its attrs carry the full digest, so hashing
    anything here would be a second answer to a question the graph settled --
    and it would disagree the moment the bytes on disk moved on, which is
    exactly the case the hash exists to detect.

    Rows come back oldest first (`run_graph_nodes` orders by created_at, rowid),
    so the last write wins, which is what `supersedes` means.
    """
    out: dict[str, str] = {}
    try:
        from app.engines import run_graph

        for kind in (run_graph.FILE, run_graph.DATASET):
            for node in store.run_graph_nodes(project_id, kind):
                attrs = node.get("attrs") or {}
                path, digest = attrs.get("path"), attrs.get("sha256")
                if isinstance(path, str) and isinstance(digest, str) and digest:
                    out[path] = digest[:12]
    except Exception:  # pragma: no cover - a view must never fail a resume
        logger.debug("Could not read artifact hashes for %s", project_id, exc_info=True)
    return out


def _evidence_refs(run_id: str) -> list[dict[str, Any]]:
    """Every recorded observation of this run whose ref RESOLVES, as an index.

    Through `distill.observations`, which is the one function that knows where a
    step's bytes actually live (`stdout`, or `agentAction.observation`, and
    asking all of them rather than guessing which execution path wrote the row).
    A second reader walking fewer of those keys is the defect this codebase pays
    for most often.

    Resolution is the ADMISSION TEST, not a later check: what is listed here
    resolved when this was built, so a fresh context is never sent to a ref that
    points at nothing.
    """
    if not run_id:
        return []
    try:
        from app.engines import distill

        rows = distill.observations(run_id)
    except Exception:  # pragma: no cover - a view must never fail a resume
        logger.debug("Could not index this run's observations", exc_info=True)
        return []
    out = []
    for ref, body in rows.items():
        if not body:
            continue
        tool = ref.split(":", 1)[1] if ":" in ref else ""
        out.append({"ref": ref, "tool": tool})
    return out


def _cited(project_id: str, run_ids: set[str]) -> list[dict[str, Any]]:
    """Figures answers in this workspace cited, where the ref still resolves.

    THIS IS THE PROVENANCE A SWITCH WOULD OTHERWISE DESTROY. A final write-up
    run restates the figures earlier runs established; if it cannot see which
    ref each one came from it either re-derives them (paying twice, and getting
    a second answer when the sample differs) or states them with no citation at
    all. `_declared_bindings` already wrote the rows; nothing read them across a
    run boundary.

    Only rows the harness itself GROUNDED are carried. A row the model declared
    and the harness could not re-read is an assertion, and passing an assertion
    forward as a citation is how an ungrounded figure acquires a provenance it
    never had.
    """
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        from app.engines import distill

        from app.engines import run_graph

        for run in store.project_runs(project_id):
            rid = str(run.get("id") or run.get("run_id") or "")
            state = run.get("state") if isinstance(run.get("state"), dict) else {}
            # THE NODE IS PREFERRED AND THE BLOB IS THE FALLBACK. Measured over
            # 291 live runs, `state["bindings"]` has been written **zero**
            # times -- the key has never existed in that column -- while
            # `record_result` writes it onto the output node on every path. So
            # this loop has always had nothing to iterate, and a handoff has
            # never carried a single grounded citation forward.
            node = run_graph.output_attrs(project_id, rid)
            bindings = node.get("bindings") or (state or {}).get("bindings") or {}
            for row in (bindings or {}).get("cites") or []:
                if not isinstance(row, dict) or not row.get("grounded"):
                    continue
                ref, value = str(row.get("ref") or ""), str(row.get("value") or "")
                key = f"{ref}|{value}"
                if not ref or key in seen:
                    continue
                # Resolved NOW, not when it was written. A ref that grounded in
                # a run whose steps were never persisted is a ref this handoff
                # cannot honour, and carrying it would be the dangling link
                # every refusal in this module exists to prevent.
                if distill.resolve(rid, ref) is None:
                    continue
                seen.add(key)
                out.append({"slot": str(row.get("slot") or ""), "ref": ref, "value": value})
    except Exception:  # pragma: no cover - a view must never fail a resume
        logger.debug("Could not read cited figures for %s", project_id, exc_info=True)
    return out


def _recovery(run_id: str) -> list[str]:
    """What has already been tried and failed, from `recovery`'s own reading.

    `attempts_from_steps` is the function the attempt ledger already uses, so
    what counts as a failure is decided once. It is fed `agentAction` -- the
    loop's `Step.to_dict()` as `api.workflows._loop_step_record` persists it --
    and NOT the outer store row: the outer row is shaped like an
    `InvestigationStep` for the API's validator, and `ok` is absent from it, so
    every attempt would read as having succeeded and the block would be
    permanently empty.

    `errorClass` IS RESPELLED HERE, and that is a gap rather than a preference.
    `Step.to_dict()` writes `errorClass`; `attempts_from_steps` reads
    `error_class`, which is right for the live `Step` objects the loop hands it
    and silently None for every persisted row. Fixing it in `recovery` would be
    the smaller diff and it is one line in a module three other tracks are
    reading this wave, so it is respelled at this one call site and named.
    `ponytail: one-site respelling; move it into recovery._field when that
    module is next open.`
    """
    if not run_id:
        return []
    try:
        from app.engines import recovery

        actions = []
        for row in store.run_steps(run_id) or []:
            action = row.get("agentAction") if isinstance(row, dict) else None
            if isinstance(action, dict):
                actions.append({**action, "error_class": action.get("errorClass")})
        attempts = recovery.attempts_from_steps(actions)
    except Exception:  # pragma: no cover - a view must never fail a resume
        logger.debug("Could not read recovery facts for %s", run_id, exc_info=True)
        return []
    out = []
    for a in attempts:
        why = f" [{a.error_class}]" if a.error_class else ""
        detail = " ".join(str(a.detail or "").split())[:200]
        out.append(f"{a.tool}{why}: {detail or 'failed, with no detail recorded'}")
    return out


def _obligations(project_id: str, run_id: str) -> list[dict[str, Any]]:
    """`run_graph.obligations`, read and not re-derived.

    The judgement is `AgentLoop.divergence_report`'s and the record is the run
    graph's; a second opinion here would disagree first on the failure path,
    which is where it matters.
    """
    if not run_id:
        return []
    try:
        from app.engines import run_graph

        return list(run_graph.obligations(project_id, run_id))[:20]
    except Exception:  # pragma: no cover - a view must never fail a resume
        logger.debug("Could not read obligations for %s", run_id, exc_info=True)
        return []


def build(
    project_id: str,
    run_id: Optional[str] = None,
    *,
    live: Optional[dict[str, Any]] = None,
) -> Handoff:
    """Derive the handoff for one run from what the store already holds.

    `live` is the in-flight run's own state, in the shape `save_run_state`
    persists (`LoopResult.to_dict()`), for the facts the store does not have
    YET. It matters: the agent loop persists a step as it happens but writes its
    pre-registration ledger only when the run ENDS, so a handoff taken mid-run
    without it would show no pre-registered hypotheses at all and a fresh agent
    would re-register -- or quietly abandon -- claims the run had already
    committed to. Same key, same shape, same source; never a second spelling.
    """
    ledger = run_ledger.build_ledger(project_id, run_id, live_state=live)
    project = store.get_project(project_id) or {}
    mem = memory.load(project_id)

    run = store.get_run(str(ledger.get("workflowId") or "")) if ledger.get("workflowId") else None
    state = (run or {}).get("state") or {}
    # The live report wins while a run is in flight; the persisted one is the
    # record once it has ended. Both are the output of
    # `AgentLoop.pre_registration_report()`, so there is one shape to read.
    # Three carriers, one stated precedence. The live report wins while a run
    # is in flight; then the OUTPUT NODE, which `record_result` writes on every
    # path; then the blob, which held `preRegistration` on 4 of 291 live runs
    # because its other writer saves the per-run counters instead. Same key,
    # same shape, same source -- never a second spelling.
    from app.engines import run_graph

    _node = run_graph.output_attrs(project_id, str(ledger.get("workflowId") or ""))
    pre_reg = list((live or {}).get("preRegistration")
                   or _node.get("preRegistration")
                   or state.get("preRegistration") or [])

    plan_row = store.get_plan(str(ledger["planId"])) if ledger.get("planId") else None
    plan = (plan_row or {}).get("plan") or {}
    plan_steps = [
        {"action": t.get("action", ""), "detail": t.get("detail", ""), "status": t.get("status", "")}
        for t in ledger.get("planned") or []
    ]

    gates = {
        g.get("findingId"): (g.get("gate") or {})
        for g in store.project_gate_results(project_id)
    }
    findings = []
    for f in store.project_findings(project_id):  # retracted ones already removed
        if not isinstance(f, dict):
            continue
        gate = gates.get(f.get("id"))
        findings.append({
            "id": f.get("id") or "no-id",
            "title": f.get("title") or "untitled finding",
            "impact": f.get("metricImpact"),
            "confidence": f.get("confidence"),
            # A gate that never ran is reported as absent. `certifiable` false
            # is a verdict; no row at all is not, and collapsing them would
            # either launder an ungated claim or condemn one.
            "gate": (
                ""
                if gate is None
                else ("certifiable" if gate.get("certifiable") else f"NOT certifiable -- {gate.get('summary') or 'no summary'}")
            ),
            "body": " ".join(str(f.get("description") or "").split())[:400],
        })

    tested = ledger.get("tested") or []
    this_run = str(ledger.get("workflowId") or "")
    # THE CONTRACT THE RUN FILED, never re-extracted. `ObjectiveContract
    # .from_dict` carries `planner.Plan.from_dict`'s warning word for word: a
    # second extraction from the same question produces a DIFFERENT contract
    # under the same run and quietly voids the pre-registration. The live run's
    # own is preferred while it is in flight, for `preRegistration`'s reason --
    # the persisted one is written when the run ENDS.
    contract = (live or {}).get("objectiveContract")
    if not isinstance(contract, dict):
        contract = state.get("objectiveContract")
        contract = contract.get("contract") if isinstance(contract, dict) and "contract" in contract else contract
    contract = contract if isinstance(contract, dict) else None

    return Handoff(
        project_id=project_id,
        run_id=this_run,
        run_status=str(ledger.get("status") or "idle"),
        # The run's own objective; the project's only if there has been no run.
        objective=str(ledger.get("objective") or project.get("objective") or ""),
        contract=contract,
        constraints=project.get("constraints") or {},
        standing=_standing(mem),
        plan_approach=str(plan.get("approach") or ""),
        plan_steps=plan_steps,
        plan_provisional=bool(ledger.get("provisional")),
        findings=findings,
        ruled_out=_ruled_out(tested, pre_reg, mem),
        open_question=_open_question(tested, pre_reg, plan_steps, mem),
        files_written=_files_written(project_id),
        artifacts=_artifacts(project_id),
        evidence_refs=_evidence_refs(this_run),
        cited=_cited(project_id, {this_run}),
        obligations=_obligations(project_id, this_run),
        recovery=_recovery(this_run),
        # FROM THE LIVE RUN ONLY. `_route`'s answer is computed from the turn's
        # reachable set and does not survive into the store, so a handoff built
        # off the store alone has no honest way to state it -- and inventing one
        # here would be a second router reading fewer sources.
        recommended=str((live or {}).get("recommended") or ""),
        session=(live or {}).get("session") if isinstance((live or {}).get("session"), dict) else None,
    )
