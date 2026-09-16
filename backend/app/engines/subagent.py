"""Subagents — a second context, not a second opinion.

Why this exists, precisely
--------------------------
Two reasons, and neither of them is "specialisation":

  1. **Context isolation.** Context is the fundamental constraint. Reading five
     papers to answer one methodological question costs tens of thousands of
     tokens of page text, and every one of those tokens sits in the main loop's
     window for the rest of the run, crowding out the observations the answer
     actually rests on. A subagent reads them somewhere else and returns a
     summary.

  2. **Unbiased grading.** An agent shown its own work praises it. Asked to
     grade a finding it produced, it confidently reports quality a human reader
     would call mediocre — so the agent doing the work is not the one grading
     it. `adversary` never sees the reasoning that produced the finding; it sees
     the finding and the data.

"It would be nice to have a specialist for X" is NOT a reason, and this module
has exactly three subagents because exactly three earn it.

The counterweights, which are not footnotes
-------------------------------------------
* **Multi-agent systems typically consume 3 to 10 times more tokens than
  single-agent approaches.** A subagent that could have been a tool call is a
  10x bill for a rounding error. Each of the three below is context-hungry
  (pages, columns, a whole dataset) and returns something small; that ratio is
  the entire justification, and a fourth subagent has to show the same ratio.

* **A reviewer prompted to find gaps will usually report some, even when the
  work is sound, because that is what it was asked to do.** Chasing every
  finding leads to over-engineering. So `adversary`'s verdict is ADVISORY: it
  is reported to the model and to the user, and it does not gate anything. The
  gate is the evidence ledger, which is not a matter of opinion.

* **The decomposition rule is context-centric, not problem-centric.** Split
  where context genuinely isolates. Planning, implementation and testing stay
  in ONE loop because they share context — a "planner subagent" and a "tester
  subagent" would spend their tokens rebuilding what the main loop already
  knows.

What a subagent is not
----------------------
* It gets **no conversation history from the parent**. Its prompt is its own
  objective, the project context it is given, and its tool results. A subagent
  that inherits the transcript has bought nothing — it pays the multi-agent
  token multiple and still fills the window it was supposed to protect.
* It may not spawn subagents. The dispatch below refuses any tool outside its
  spec's allow-list, so a subagent cannot reach the parent's `delegate` branch
  even though it holds the parent's `_execute`. That allow-list is the whole
  enforcement: a `MAX_DEPTH` counter beside it was a second mechanism for one
  rule, read by nothing, and it is gone.
* **Nothing a subagent does is evidence in the parent's run.** Its summary is
  not, because `delegate` is absent from `agent_loop._GROUNDING_TOOLS`; and its
  MEASUREMENTS are not, because `AgentLoop._detached_evidence` swaps the ledger
  (and the multiplicity denominator, and the pre-registration ledger) out for
  the duration of the delegation. That context manager is the single place this
  rule lives and the single place it is justified — this file used to assert it
  in prose while `_execute` wrote the parent's ledger straight through.
  `literature`'s CHECKED CLAIMS are not an exception: they are external
  knowledge, labelled as such, and they ground nothing either.

Budget
------
A subagent spends the PARENT'S budget object on the PARENT'S scope. It is not
given a `turn_scope`: a fresh bucket would make the subagent's cost invisible
to the run that paid for it, and the whole point of the 3-10x figure above is
that somebody has to see it. The parent's `Budget.max_calls` therefore bounds
the parent and its subagents TOGETHER, which is the only accounting that can
stop a delegation loop from outspending the run.
"""
from __future__ import annotations

import json
import logging
import time

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.engines import affordances as _affordances

logger = logging.getLogger("labrynn.subagent")

#: Observation text handed back to a subagent, per tool call. Smaller than the
#: parent's 6,000: a subagent exists to keep bulk out of the parent, and it
#: cannot do that by hoarding the same bulk itself.
MAX_OBSERVATION_CHARS = 4_000


#: Tools NO subagent may have, whatever its spec says, each with the reason it
#: is refused. The dispatch reads this through `spec.tools`, so a tool added to
#: the parent reaches every subagent unless its name is here — the allow-lists
#: used to be typed out per spec, which is why a subagent spent 183 steps unable
#: to read a PDF that was sitting in the workspace it was sent to examine.
#:
#: `delegate` is the load-bearing one and it is not a preference. A subagent
#: holds the PARENT'S `_execute`, which knows how to delegate, so depth is
#: bounded by refusing the name rather than by not offering it. A subagent does
#: not spawn subagents in this build.
#:
#: The VALUES are the refusal a worker is shown — `_dispatch` reads this map for
#: the reason rather than stating delegation's reason for every refused tool, so
#: there is one copy of "why not this one" and the dispatch cannot drift from it.
#:
#: Note what this does NOT change: `delegate` stays out of
#: `agent_loop._GROUNDING_TOOLS`, so a subagent's SUMMARY still grounds nothing
#: in the parent's run, and `_detached_evidence` still keeps its MEASUREMENTS
#: out of the parent's ledger. Widening what a subagent can DO must not widen
#: what its prose can PROVE, and those two are separate mechanisms on purpose.
REFUSED_TO_SUBAGENTS: dict[str, str] = {
    "delegate": "a subagent does not spawn subagents; depth is bounded here",
    "finish": "only the parent ends the run — a subagent ends with report(summary)",
    "summarise": "an exact alias of finish in the parent's _execute; same reason",
    # Both of these WRITE something the user sees, attributed to a run whose
    # ledger deliberately does not contain the work behind it. A published
    # signal version or a promoted pipeline produced by an unseen worker is
    # exactly the laundering `_detached_evidence` exists to prevent, one layer
    # out: it would carry the run's name and none of the run's evidence.
    "publish_signal": "publishing is an act on the user's workspace and the parent's "
                      "ledger does not contain the work behind it",
    "design_pipeline": "promoting or editing the workspace's pipeline draft is the "
                       "parent's act, done with the user",
}


@dataclass(frozen=True)
class SubagentSpec:
    """One subagent: what it is for, what it may touch, how long it may run."""

    name: str
    #: Why this one earns its token multiple. Read by `catalogue()` into the
    #: parent's system prompt, so the model is told the same thing this file
    #: says rather than a second description that drifts from it.
    purpose: str
    rules: tuple[str, ...]
    max_steps: int
    #: Tools this spec has that the parent does not — `record_claim` is the only
    #: one. Kept separate so `tools` can be derived from the parent's enum
    #: rather than retyped beside it.
    local_tools: tuple[str, ...] = ()
    #: Parent tools this spec withholds ON TOP of `REFUSED_TO_SUBAGENTS`, each
    #: because it is not this worker's job. Kept SHORT: the default is that a
    #: subagent has what the parent has, and every name here is an argument that
    #: has to be made rather than a list somebody forgot to extend.
    withheld: tuple[str, ...] = ()
    #: False when this subagent's job is not the user's rows. The MEASURING
    #: tools are then withheld, DERIVED from `agent_loop._GROUNDING_TOOLS` — the
    #: set that defines what a measurement is here — rather than copied, so
    #: adding a measuring tool cannot quietly hand it to a worker whose output
    #: is claims about the literature.
    measures_data: bool = True
    #: Verdict vocabulary for `report`, or () when this subagent has no verdict.
    #: The FIRST entry is what an unfinished or malformed run reports.
    verdicts: tuple[str, ...] = ()

    @property
    def tools(self) -> tuple[str, ...]:
        """The bounded tool set. Anything outside it is refused at dispatch.

        DERIVED from the parent's own enum, in the parent's own order, so the
        answer to "what can a subagent do" cannot drift from the answer to "what
        can the agent do". The import is deferred because `agent_loop` imports
        this module at its top, and nothing reads this during either import.
        """
        from app.engines.agent_loop import (
            ACTION_SCHEMA, _EXTERNAL_SOURCE_KIND, _GROUNDING_TOOLS,
        )

        out = set(REFUSED_TO_SUBAGENTS) | set(self.withheld)
        if not self.measures_data:
            # The tools that measure THE USER'S ROWS, which is not the same set
            # as "the tools that ground". `fetch_source`, `open_page`,
            # `fetch_api` and `read_document` also ground, as EXTERNAL_SOURCE —
            # they bring material IN, which is precisely what a literature
            # worker is for, so they stay. Reading the kind rather than the key
            # is what keeps those two ideas apart; the first cut of this line
            # took the whole map and left `literature` unable to open the PDF it
            # had been sent to read.
            out |= {
                tool for tool, kind in _GROUNDING_TOOLS.items()
                if kind is not _EXTERNAL_SOURCE_KIND
            }
        # dict.fromkeys, not set(): the enum's order is the order the parent's
        # prompt lists them in, and a tool list that reshuffles per process is
        # one more thing that cannot be diffed.
        enum = dict.fromkeys(ACTION_SCHEMA["properties"]["tool"]["enum"])
        return tuple([t for t in enum if t not in out] + list(self.local_tools))

    @property
    def arg_keys(self) -> tuple[str, ...]:
        """Argument keys the schema exposes, derived from the tools it has.

        There is no tool-to-arguments map anywhere in this product, and writing
        one here would be a second copy of every tool's contract — the defect
        this file already avoids by reading `ACTION_SCHEMA` for descriptions. So
        it takes every argument the parent declares except the ones belonging to
        actions a subagent cannot perform, plus its own local keys.

        These lists used to be per-spec and short, on the reasoning that a large
        surface degrades selection accuracy. That reasoning survives in the
        TOOLS block the prompt builds, which now says when each tool is the
        right one; an argument key the schema omits is not a smaller surface, it
        is a tool that silently runs without its argument.
        """
        from app.engines.agent_loop import ACTION_SCHEMA

        skip = {
            "thought", "tool",          # the schema declares its own
            "answer",                   # finish only, and finish is refused
            "subagent",                 # delegate only, and delegate is refused
        }
        parent = [k for k in ACTION_SCHEMA["properties"] if k not in skip]
        return tuple(parent + [k for k in _LOCAL_ARGS if k not in parent])


LITERATURE = SubagentSpec(
    name="literature",
    purpose=(
        "Read the external literature on a method, a definition or a published finding, "
        "and come back with CHECKED CLAIMS rather than pages. Reading five papers in the "
        "main context destroys it; this reads them somewhere else."
    ),
    rules=(
        "You are reading the outside world so that the main investigation does not have to.",
        "Search, then READ. A snippet is what a ranker chose to show for a query; nobody "
        "read the page and nobody checked it.",
        "Record what a page SAYS with record_claim, quoting the page's own words exactly. "
        "A quote that is not in the page is refused, because a citation to something never "
        "said survives review and is worse than no citation.",
        "When a SECOND page from a DIFFERENT publisher carries a claim you already "
        "recorded, record it against the same claim_id. That is what makes it corroborated; "
        "one site agreeing with itself is one source.",
        "What a page says is not what is true, and none of this measures anything about the "
        "user's data. Your claims are leads for the main loop to go and measure.",
        "Then report: what the literature says, where it disagrees with itself, and what it "
        "does NOT settle. 'The sources do not agree on this' is a complete answer.",
    ),
    max_steps=8,
    local_tools=("record_claim",),
    # Its output is CHECKED CLAIMS with quotes, never figures. The measuring
    # tools come off by `measures_data=False` (derived from _GROUNDING_TOOLS),
    # and these four come off by name for the same reason stated differently:
    # a number this worker produced would arrive in the parent as prose that
    # reads exactly like a measurement and grounds nothing, which is the
    # confusion the whole knowledge layer exists to prevent. It keeps every
    # READING tool — the workspace ones included, because the method it is sent
    # to check is often described in a PDF sitting right here.
    measures_data=False,
    withheld=("run_python", "record_hypothesis", "write_file", "edit_file"),
)

ADVERSARY = SubagentSpec(
    name="adversary",
    purpose=(
        "Try to REFUTE one finding, in a fresh context, with no sight of the reasoning that "
        "produced it. The agent that did the work is not the one that grades it."
    ),
    rules=(
        "You are given a FINDING and the data it came from. You are NOT given the reasoning "
        "that produced it, on purpose: you are here to see whether it survives someone who "
        "has no stake in it.",
        "Your job is to break it. Re-measure it. Look for the confounder, the leak, the "
        "subgroup where the sign reverses, the handful of rows carrying the whole effect, "
        "the test that cannot support the claim it is being used for.",
        "Default to REFUTED when you are uncertain. 'Stands' means you tried to break it and "
        "could not; it does not mean you found nothing to say.",
        "Be specific or be quiet. 'Could be confounded' is not a refutation — name the "
        "column, run the adjusted test, and report the number.",
    ),
    max_steps=10,
    # Withholds NOTHING beyond the universal refusals. An adversary asked to
    # break a finding and handed six tools could not screen for leakage, could
    # not reach the data dictionary that says what a column means, could not
    # fetch the external series that would settle a confounder, and could not
    # re-cut the file to test the subgroup where the sign reverses — so it
    # "could not refute" for want of a door, and a grader that cannot refute
    # clears things. Writing is included because it already had `run_python`,
    # which can write anything: excluding write_file would have been theatre.
    withheld=(),
    # REFUTED first: it is what an unfinished, malformed or model-less run
    # reports. A grader whose silence reads as approval is not a grader.
    verdicts=("refuted", "stands"),
)

SCREEN = SubagentSpec(
    name="screen",
    purpose=(
        "Screen a wide dataset for leakage and for assumptions that will not hold. The work "
        "is context-hungry — every column, its nulls, its relationship to the target — and "
        "the output is a verdict."
    ),
    rules=(
        "You are looking for the columns that will make a model look spectacular and be "
        "worthless: proxies for the target, post-outcome fields, ids that encode the answer, "
        "columns that could not exist at prediction time.",
        "Run screen_leakage and read what it quarantined, then look at what it did NOT "
        "catch: a column is a leak because of what it MEANS, and the screen only sees "
        "numbers.",
        "Also report the assumptions that will bite: a 3% positive rate, a column that is "
        "40% missing, two columns that are identical, a target that is a transformation of a "
        "feature.",
        "Report the columns by name, with the reason and the measured figure behind each.",
    ),
    max_steps=8,
    # Same: nothing beyond the universal refusals. `read_document` matters most
    # here and was missing — a column is a leak because of what it MEANS, the
    # screen only sees numbers, and what a column means is written in the data
    # dictionary, which is a PDF.
    withheld=(),
    verdicts=("clean", "leakage_found", "undetermined"),
)

FLOW = SubagentSpec(
    name="flow",
    purpose=(
        "Trace what actually happened to the data between one operation and the next, and "
        "say whether the numbers that came out can mean what they are about to be used for. "
        "The deterministic inspector already catches what a predicate can decide; this is "
        "for the mistakes that are arithmetically valid and analytically wrong."
    ),
    rules=(
        "You are given the FLOW: one record per operation, with the rows, the columns, the "
        "types and the numeric ranges on either side of it. Read what changed, not what the "
        "run said it did.",
        "The deterministic checks have already run and are not your job. A retype, a row "
        "collapse under an op that does not filter, a proportion leaving [0, 1], a "
        "model-authored file becoming an input — those are decided. Yours are the ones no "
        "predicate can decide.",
        "Look for the arithmetic that is valid and the analysis that is not: a mean of means "
        "where the groups are different sizes, a join that multiplied the rows and therefore "
        "every total downstream, a grouping key that is not unique where the analysis needs "
        "it to be, a filter that removed the very population the objective is about, a "
        "denominator that changed between two figures being compared.",
        "GO AND LOOK. You have the data. 'The join may have fanned out' is not a finding — "
        "count the key's duplicates in the right-hand table and report the number. Be "
        "specific or be quiet.",
        "Say which FIGURE is affected and how, not merely which operation looks odd. An "
        "operation nobody's answer depends on is not worth a step.",
        "'The flow is sound' is a real answer and you should give it when the operations do "
        "what the objective needs. A reviewer who always finds something is measuring its "
        "own thoroughness, and the run then learns to ignore it.",
    ),
    max_steps=8,
    # It has to MEASURE to be worth anything -- the whole point is that it goes
    # and counts the duplicate keys rather than speculating about them -- so
    # `measures_data` stays True and the grounding tools stay on.
    #
    # `delegate` is refused universally, so there is no recursion to withhold.
    # Writing stays for the same reason the adversary keeps it: it already has
    # `run_python`, which can write anything, so removing `write_file` would be
    # theatre rather than a boundary.
    withheld=(),
    # SUSPECT FIRST: it is what an unfinished, malformed or model-less run
    # reports. An inspector whose silence reads as approval is not an inspector
    # -- it is the `(leakage or {}).get(...)` failure with a bigger budget, and
    # this codebase has already certified a finding that way once.
    verdicts=("suspect", "sound", "wrong"),
)

SPECS: dict[str, SubagentSpec] = {
    s.name: s for s in (LITERATURE, ADVERSARY, SCREEN, FLOW)
}


def catalogue(short: bool = False) -> str:
    """The subagent list as the parent's system prompt states it.

    Derived from SPECS so the prompt cannot come to advertise a subagent that
    does not exist, or describe one differently from this file.

    `short` keeps the first sentence of each purpose and nothing else. It exists
    because `delegate` is now always reachable, so this text is paid for on
    EVERY call of every run rather than only on turns an affordance surfaced it
    — and the full form is 607 characters, enough to push the preamble past the
    compression budget `test_prompt_compression` holds. The names and what each
    is FOR survive the trim, which is what the prompt has to carry; the argument
    for why each earns its place stays in this module, where a reader looking
    for it can find it.
    """
    def line(spec: SubagentSpec) -> str:
        purpose = spec.purpose.strip()
        if short:
            head, sep, _rest = purpose.partition(". ")
            purpose = head + "." if sep else purpose
        return f"    {spec.name} — {purpose}"

    return "\n".join(line(s) for s in SPECS.values())


# ----------------------------------------------------------------------
# The action schema
# ----------------------------------------------------------------------
#: Argument schemas that have no counterpart in the parent's ACTION_SCHEMA.
#: Everything else is READ from it (see `_schema`) so a description cannot drift
#: between what the parent is told a tool takes and what a subagent is told.
_LOCAL_ARGS: dict[str, dict[str, Any]] = {
    "text": {
        "type": "string",
        "description": "For record_claim: the claim IN YOUR OWN WORDS, one sentence.",
    },
    "quote": {
        "type": "string",
        "description": (
            "For record_claim: the page's own words carrying the claim, copied EXACTLY. "
            "A quote that is not in the page is refused."
        ),
    },
    "claim_id": {
        "type": "string",
        "description": (
            "For record_claim: the id of a claim you already recorded, when THIS page "
            "corroborates it. Omit it to record a new claim."
        ),
    },
}


#: The one tool with no counterpart in the parent's TOOLS block, so the only one
#: whose line is written here. Everything else is READ from the parent's prompt.
_LOCAL_TOOL_LINES: dict[str, str] = {
    "record_claim": (
        "  record_claim(text, url, quote, claim_id)  — record what a page SAYS, quoting "
        "it exactly. The quote is checked against the page you read; a claim_id marks a "
        "SECOND publisher corroborating one you already recorded"
    ),
}


def tool_prompt(spec: SubagentSpec) -> str:
    """This subagent's tools, described in the PARENT'S OWN WORDS.

    Read out of `agent_loop.SYSTEM_RULES`, filtered to what this spec may call.
    Not copied: those lines are where the measured fix lives — twelve tools went
    183 steps uncalled because nothing said when each was the right choice
    rather than `run_python` — and a subagent handed a bare comma-separated list
    of 21 names is the exact condition that produced the zeroes. A second set of
    descriptions here would be the one that goes stale, and it would be the one
    the subagent is trained on.

    A tool with no line in the parent's block is still OFFERED — the enum is the
    authority on what may be called, the block only on how it is described — and
    arrives named-but-undescribed, which is what it is in the parent too. There
    is no such tool today (`knowledge_context` was the example until it got a
    line), so the fallback is live and currently has no instance; do not read
    the empty case as dead code.
    """
    from app.engines.agent_loop import SYSTEM_RULES

    allowed = set(spec.tools)
    lines: list[str] = []
    for line in SYSTEM_RULES[SYSTEM_RULES.index("TOOLS") + 1:]:
        if not line:  # the blank line that closes the block
            break
        # The tool a line describes is its first token up to the open paren.
        # `delegate`'s line and the subagent catalogue fail this and are dropped,
        # which is the point: a refused tool must not be described to the agent
        # that will be refused it (house rule 6).
        name = line.strip().split("(")[0].strip()
        if name in allowed:
            lines.append(line)
    lines.extend(_LOCAL_TOOL_LINES[t] for t in spec.tools if t in _LOCAL_TOOL_LINES)
    described = {ln.strip().split("(")[0].strip() for ln in lines}
    undescribed = [t for t in spec.tools if t not in described]
    if undescribed:
        # Named rather than silently absent: a tool in the enum and not in the
        # block is callable, and a worker that cannot see it will not call it.
        lines.append("  also available, undescribed: " + ", ".join(undescribed))
    tail = "  report(summary" + (", verdict)" if spec.verdicts else ")")
    return "TOOLS" + "\n" + "\n".join(lines + [tail])


def _schema(spec: SubagentSpec) -> dict[str, Any]:
    """The one action this subagent may emit, bounded by its spec."""
    from app.engines.agent_loop import ACTION_SCHEMA

    props: dict[str, Any] = {
        "thought": {"type": "string", "description": "One sentence: why this action."},
        "tool": {
            "type": "string",
            "enum": list(spec.tools) + ["report"],
            "description": "The tool to invoke, or 'report' when you are done.",
        },
        "summary": {
            "type": "string",
            "description": (
                "For 'report': what you found, for a reader who saw none of this. State "
                "what you could NOT settle as plainly as what you could."
            ),
        },
    }
    if spec.verdicts:
        props["verdict"] = {
            "type": "string",
            "enum": list(spec.verdicts),
            "description": f"For 'report': one of {', '.join(spec.verdicts)}.",
        }
    for key in spec.arg_keys:
        # The parent's description wins where there is one; `_LOCAL_ARGS` only
        # covers the keys the parent has no equivalent of.
        source = ACTION_SCHEMA["properties"].get(key) or _LOCAL_ARGS.get(key)
        if source is None:  # pragma: no cover - caught by test_subagents
            raise KeyError(f"{spec.name} declares arg {key!r} with no schema anywhere")
        props[key] = source
    return {"type": "object", "properties": props, "required": ["thought", "tool"]}


# ----------------------------------------------------------------------
# The result
# ----------------------------------------------------------------------
@dataclass
class SubagentResult:
    name: str
    objective: str
    ok: bool
    summary: str
    #: The subagent's verdict, or None where its spec has no verdict vocabulary.
    #: For `adversary` this is "refuted" unless it explicitly reported "stands".
    verdict: Optional[str] = None
    steps: int = 0
    #: Why it did not report, when it did not. Never folded into `summary`:
    #: "the model stopped answering" and "I found nothing" are different facts
    #: and a reader must be able to tell them apart.
    detail: Optional[str] = None
    #: Structured payload the parent may read — `literature` puts the checked
    #: claims here. Never raw pages, never a transcript.
    payload: dict[str, Any] = field(default_factory=dict)
    #: One line per tool this subagent actually ran. NOT a transcript: no
    #: thoughts, no code, no full observations. It exists because a subagent's
    #: tool calls build no Step of their own, so without it a run that executed
    #: python and ran statistics showed an operator a single "delegate" activity
    #: and nothing about what happened inside it. Rendered by `observation()`,
    #: which is what reaches `on_step`, the SSE stream and `save_run_state`.
    trace: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "subagent": self.name, "objective": self.objective, "ok": self.ok,
            "summary": self.summary, "verdict": self.verdict, "steps": self.steps,
            "detail": self.detail, "payload": self.payload, "trace": self.trace,
        }

    def observation(self) -> str:
        """What the parent loop sees. A summary — never the transcript.

        The header states what this is, first, for the same reason the search
        results do: a confident paragraph of prose reads exactly like a finding,
        and the sentence saying it is not has to arrive before it.
        """
        head = (
            f"SUBAGENT {self.name} — a SUMMARY, not a measurement. It ran in its own "
            "context and its observations are not in this run's evidence ledger, so "
            "nothing here grounds a figure: to cite a number, measure it yourself."
        )
        body = [head, f"objective: {self.objective}"]
        if self.verdict is not None:
            body.append(f"VERDICT: {self.verdict}")
        if not self.ok:
            body.append(f"DID NOT REPORT: {self.detail or 'no reason recorded'}")
        # Facts before prose, and before the truncation below can reach them:
        # what it RAN is checkable, what it SAYS is a model's account of it.
        if self.trace:
            body.append(
                "WHAT IT RAN (in its own context; none of it is evidence in this run):\n"
                + "\n".join(self.trace)
            )
        else:
            # Absence is a real value: a subagent that ran nothing and one that
            # ran six tools must not produce the same observation.
            body.append("WHAT IT RAN: no tool at all — everything below is prose.")
        if self.summary:
            body.append(self.summary)
        if self.payload:
            body.append(json.dumps(self.payload, indent=2, default=str))
        return "\n".join(body)[:MAX_OBSERVATION_CHARS]


# ----------------------------------------------------------------------
# Dispatch
# ----------------------------------------------------------------------
def _dispatch(
    spec: SubagentSpec,
    tool: str,
    action: dict[str, Any],
    *,
    project_id: str,
    execute: Callable[..., tuple[str, bool, Optional[str]]],
    pages: dict[str, dict[str, Any]],
    claims: dict[str, Any],
    registry: Any,
    step_index: int = 0,
) -> tuple[str, bool]:
    """Run one subagent tool. Returns (observation, ok).

    The allow-list check is the depth bound and the tool bound at once: the
    subagent holds the PARENT'S `_execute`, which knows how to delegate, so
    without this line a subagent could spawn subagents by naming the tool the
    schema did not offer it.
    """
    if tool not in spec.tools:
        # The REASON comes from `REFUSED_TO_SUBAGENTS`, which is where the
        # reasons are written. It used to be hardcoded here as delegation's
        # reason for every refused tool, so a `screen` worker that tried to
        # publish a figure was answered with a non-sequitur about spawning
        # subagents while the real reason — the parent's ledger does not contain
        # the work behind it — was read by nothing in production at all.
        reason = REFUSED_TO_SUBAGENTS.get(tool)
        why = (
            f"Refused to every subagent: {reason}. " if reason
            else f"It is not part of the {spec.name} spec. "
        )
        return (
            f"{tool!r} is not available to the {spec.name} subagent. " + why
            + "It may use: " + ", ".join(spec.tools) + ".",
            False,
        )

    # `read_page` and `record_claim` are handled HERE rather than through the
    # parent's `_execute` because they need the page OBJECT — its sha256, its
    # final url, its text — and the parent's branch returns prose for a model to
    # read. `knowledge._evidence` refuses a claim whose quote is not in the page
    # it names, and it can only do that with the page itself.
    if tool == "read_page":
        from app.engines.capabilities import CapabilityError

        url = str(action.get("url") or "").strip()
        if not url:
            return "read_page needs 'url'.", False
        try:
            page = registry.invoke("web_read_page", url=url)
        except CapabilityError as e:
            return f"{e.message}\nremediation: {e.remediation}", False
        pages[str(page.get("url") or url)] = page
        pages[str(page.get("finalUrl") or url)] = page
        return (
            f"READ {page.get('finalUrl') or url} ({page.get('how')}), "
            f"{page.get('charCount')} characters. CITATION: {page.get('citation')}\n"
            "This is what the page SAYS. Quote it exactly in record_claim.\n"
            + str(page.get("text") or "")
        )[:MAX_OBSERVATION_CHARS], True

    if tool == "record_claim":
        from app.engines import knowledge

        url = str(action.get("url") or "").strip()
        page = pages.get(url)
        if page is None:
            return (
                f"No page read at {url!r} in this subagent. read_page it first, and pass the "
                "SAME url back here — a claim is recorded against the page that carries it.",
                False,
            )
        try:
            existing = claims.get(str(action.get("claim_id") or ""))
            if existing is not None:
                claim = knowledge.corroborate(existing, page, str(action.get("quote") or ""))
            else:
                claim = knowledge.add_claim(
                    project_id, str(action.get("text") or ""), page,
                    str(action.get("quote") or ""),
                )
        except knowledge.ClaimRefused as e:
            # The refusal is written to be relayed and says what to do; it is a
            # normal turn, not a broken tool.
            return str(e), False
        claims[claim.id] = claim
        return (
            f"RECORDED {claim.id}: {claim.text}\n"
            f"verdict now: {claim.verdict} ({claim.independent_sources} independent "
            "source(s)). A claim reaches the main loop only once it is corroborated or "
            "at least re-derived — recording it is not checking it.",
            True,
        )

    # `step_index` is the PARENT'S step — the one the delegation happened at.
    # It was a literal 0: every subagent measurement was stamped
    # `ref_id="step-0:..."` over the parent's genuine step 0, and
    # `first_test_step.setdefault(feature, 0)` froze that feature's first test at
    # step 0, so a hypothesis registered at step 0 and tested at step 2 was
    # reported as NOT pre-registered. See `AgentLoop._detached_evidence`.
    observation, ok, _error_class = execute(tool, action, step_index)
    # ponytail: this cut is still silent, unlike the parent's (`agent_loop.delivered`
    # announces its own and names the offset that continues a read). Left alone
    # because the difference that made silence expensive there does not exist here:
    # this surface has no `read_file`, so there is nothing a subagent can re-fetch
    # the front of forever. If it ever gains one, give `delivered` a `cap` argument
    # and call it here -- do not grow a second marker.
    return str(observation)[:MAX_OBSERVATION_CHARS], bool(ok)


# ----------------------------------------------------------------------
# The loop
# ----------------------------------------------------------------------
def run(
    name: str,
    objective: str,
    *,
    project_id: str,
    execute: Callable[..., tuple[str, bool, Optional[str]]],
    llm: Any,
    budget: Any,
    registry: Any,
    context: str = "",
    step_index: int = 0,
) -> SubagentResult:
    """Run one subagent to a summary.

    `llm` and `budget` are the PARENT'S — see the module docstring: the cost of
    this lands in the parent's scope, because a subagent's tokens are the run's
    tokens and a separate bucket would hide them.

    `context` is the project context this subagent needs and NOTHING ELSE. The
    parent's history is not passed and there is no parameter that could carry
    it; the isolation is the entire point, so it is structural rather than a
    rule someone has to remember. `step_index` travels the other way — it is the
    parent's step number, so the work done here is stamped with the step that
    caused it instead of a hardcoded 0 — and carries nothing back in.
    """
    from app.engines import identity as _identity
    from app.engines.llm import PromptPlan

    spec = SPECS.get(name)
    if spec is None:
        return SubagentResult(
            name=str(name), objective=objective, ok=False, summary="",
            detail=(
                f"No subagent named {name!r}. Available: " + ", ".join(SPECS)
                + " — each is for a different job; read what they are for before choosing."
            ),
        )

    verdict = spec.verdicts[0] if spec.verdicts else None
    pages: dict[str, dict[str, Any]] = {}
    claims: dict[str, Any] = {}
    history: list[str] = []
    trace: list[str] = []
    schema = _schema(spec)
    stable = [
        # The identity line comes from `identity.short_account()`, never written
        # here: a second definition drifts, and this one would drift three ways
        # at once.
        _identity.short_account(),
        f"In this run you are the {spec.name} subagent — a bounded worker inside that "
        "investigation, not a second conversation with the user.",
        spec.purpose,
        *spec.rules,
        "You are running in your OWN context. You cannot see the conversation that sent "
        "you here and you will not see what happens after you report — so say everything "
        "that matters in the report, and do not assume shared knowledge.",
        "Each turn you emit ONE action as JSON. You receive its real output, then choose "
        "again. Call report when you are done, or when further work would not change the "
        "answer.",
        "You may not delegate. There are no subagents below you.",
        tool_prompt(spec),
    ]
    steps = 0
    detail: Optional[str] = None
    for i in range(spec.max_steps):
        volatile = [f"OBJECTIVE: {objective}"]
        if context:
            volatile.append(f"CONTEXT:\n{context}")
        # The same workspace-derived affordance block the parent gets, SCOPED to
        # what this spec may actually call — `build` drops any offer naming a
        # tool outside the allow-list, so a subagent is never told to do
        # something its own dispatch would then refuse (house rule 6).
        #
        # Rebuilt EVERY TURN, like the parent's. It was built once before this
        # loop, on the reasoning that the workspace does not change much under a
        # handful of steps — which is wrong for every spec that exists:
        # `literature` holds fetch_source/fetch_api/open_page, `adversary` and
        # `screen` hold transform_data/train_model/write_file. A literature
        # worker that fetched a file on step 1 then read "THERE IS NO DATASET
        # HERE ... ACQUISITION is the only move" on the seven turns where it
        # should have been reading the file it had just fetched. The block's own
        # rule is EVERY LINE MUST BE TRUE OF THIS WORKSPACE AT THIS MOMENT, and
        # a paragraph carried forward unchanged cannot honour it.
        affordances = _affordances.build(project_id, tools=spec.tools, llm=llm)
        if affordances:
            volatile.append(affordances)
        if history:
            volatile.append("YOUR WORK SO FAR:\n" + "\n\n".join(history[-6:]))
        volatile.append(
            f"Step {i + 1} of {spec.max_steps}. Emit the next single action as JSON."
        )
        res = llm.complete(PromptPlan(stable=stable, volatile=volatile),
                           schema=schema, budget=budget)
        if not res.ok or not isinstance(res.data, dict):
            # The parent's budget refusing here is normal and is reported as
            # itself: the subagent shares that budget, so "the run has spent
            # its calls" is the truth about both.
            detail = res.reason or "the LLM layer gave no reason"
            logger.info("subagent %s halted: %s", spec.name, detail)
            break

        action = res.data
        tool = str(action.get("tool") or "").strip()
        if tool == "report":
            reported = str(action.get("verdict") or "").strip()
            if spec.verdicts:
                # An unrecognised or absent verdict falls to the FIRST entry,
                # which for `adversary` is "refuted". A grader that abstains has
                # not cleared anything.
                verdict = reported if reported in spec.verdicts else spec.verdicts[0]
            return SubagentResult(
                name=spec.name, objective=objective, ok=True,
                summary=str(action.get("summary") or "").strip(),
                verdict=verdict, steps=steps, trace=trace,
                payload=_payload(spec, project_id),
            )

        started = time.perf_counter()
        observation, ok = _dispatch(
            spec, tool, action, project_id=project_id, execute=execute,
            pages=pages, claims=claims, registry=registry, step_index=step_index,
        )
        steps += 1
        history.append(
            f"[{steps}] {tool} ({'ok' if ok else 'FAILED'}):\n{observation}"
        )
        # The audit line. First line of the real observation only: enough for an
        # operator to see WHAT was measured, short enough that the parent's step
        # record stays a record rather than a second transcript.
        head_line = next((ln for ln in observation.splitlines() if ln.strip()), "")
        trace.append(
            f"  [{steps}] {tool} — {'ok' if ok else 'FAILED'} "
            f"({time.perf_counter() - started:.2f}s): {head_line[:160]}"
        )
    else:
        detail = (
            f"reached its {spec.max_steps}-step ceiling without reporting; the work it did "
            "is real, its conclusion does not exist"
        )

    # No report. NOT an empty summary passed off as a finding: `ok=False` and
    # the reason travel together, and `verdict` stays at the spec's default,
    # which for the adversary is "refuted".
    return SubagentResult(
        name=spec.name, objective=objective, ok=False, summary="", verdict=verdict,
        steps=steps, detail=detail, trace=trace, payload=_payload(spec, project_id),
    )


def _payload(spec: SubagentSpec, project_id: str) -> dict[str, Any]:
    """Structured output for the parent, or {} where a spec has none.

    `literature` returns `knowledge.for_context` — the ONLY admissible route for
    an external claim into a prompt. `list_claims` would also return the
    unchecked and the contradicted ones, which is exactly the set this filter
    exists to hold back, so it is not consulted here at any price.

    `withheld` travels with it because absence is a real value: "nothing has
    been checked yet" and "there is nothing" are different facts, and a bare
    empty list makes them look identical.
    """
    if spec is not LITERATURE:
        return {}
    from app.engines import knowledge

    held = knowledge.withheld(project_id)
    return {
        "checkedClaims": knowledge.for_context(project_id),
        "withheldCount": len(held),
        "withheldNote": (
            "Claims recorded but not admissible yet (unchecked, contradicted or stale). "
            "They are not evidence and they are not nothing — look at the knowledge base."
        ) if held else "",
    }
