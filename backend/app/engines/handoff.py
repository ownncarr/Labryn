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

NOT WIRED UP YET
----------------
Nothing in production builds one. `orchestrator` assembles its prompt context
without a `handoff=`, and the agent loop has no context-clear event to build one
at -- it windows `history[-8:]` instead. So this module and
`assemble_prompt_context`'s `handoff` parameter are exercised from tests only,
and the claim "the handoff carries a cleared context" is true of the artifact and
not yet of the product. Wiring it is two edits in files this module does not own:
a clear-context path in `agent_loop` that calls `build`, and `handoff=` at
`orchestrator.py`'s `assemble_prompt_context` call.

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
                lines.append(
                    f"FILES WRITTEN BY THIS WORKSPACE'S RUNS ({len(self.files_written)}): "
                    + ", ".join(self.files_written)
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

        lines.append("")
        lines.append("NOT IN THIS HANDOFF (so you do not read it as the whole record):")
        lines.extend(f"  - {n}" for n in self.not_included)
        lines.extend(f"  - {why}" for _, why in reductions)
        return "\n".join(lines)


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
    pre_reg = list((live or {}).get("preRegistration") or state.get("preRegistration") or [])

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
    return Handoff(
        project_id=project_id,
        run_id=str(ledger.get("workflowId") or ""),
        run_status=str(ledger.get("status") or "idle"),
        # The run's own objective; the project's only if there has been no run.
        objective=str(ledger.get("objective") or project.get("objective") or ""),
        constraints=project.get("constraints") or {},
        standing=_standing(mem),
        plan_approach=str(plan.get("approach") or ""),
        plan_steps=plan_steps,
        plan_provisional=bool(ledger.get("provisional")),
        findings=findings,
        ruled_out=_ruled_out(tested, pre_reg, mem),
        open_question=_open_question(tested, pre_reg, plan_steps, mem),
        files_written=_files_written(project_id),
    )
