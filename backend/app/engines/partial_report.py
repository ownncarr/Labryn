"""What a run established, without asking the model to remember it.

THE PREMISE IS THAT THERE IS NO MODEL
--------------------------------------
Every other summary in this product is written by the thing that just stopped
answering. A run that profiled a file, transformed it and ran a test has
finished the work; if the provider drops while the model is writing the
conclusion, the deliverable is thrown away and the user is handed "the run is
incomplete". The harness measured all of it. Nothing about restating that needs
a model, and a module that needed one would be useless at the exact moment it
is called.

So: **zero model calls, and a useful report from the run graph alone.** If a
part of this report needed a model to phrase it, that part would belong in the
answer, not here.

WHY NOT `handoff.py`, WHICH HAS THE NAME
-----------------------------------------
`handoff.build` is a MODEL-facing artifact: what a fresh context window needs in
order to carry on -- objective, plan, constraints, what is ruled out. Its reader
is the next prompt. This is USER-facing and its reader is a person holding a run
that stopped. Different reader, different source (`handoff` reads `runs` /
`findings` / `hypotheses`; this reads the run graph), different failure mode.
Merging them would be the mixed-concern engine `LOOP.md` says to split.

WHY NOT `run_ledger`, WHICH HAS THE VIEW
-----------------------------------------
`run_ledger` derives its view from `project_steps`, and BUILD_RUNGRAPH Part IX.3
records that that table is EMPTY on a script-driven agent run -- one writer was
removed and the API's is the only one left. The run graph is written by BOTH
execution paths. A partial report is for the run that went wrong, so it reads
the source that is populated when things go wrong.

WHAT IT IS AND IS NOT ALLOWED TO DO
------------------------------------
Five fields, and every one of them NAMES THE PRODUCER IT QUOTES:

    established   run_graph step.attrs.evidence (the grounding kind the ledger
                  admitted) + step.attrs.filesWritten + any `conclude.Conclusion`
                  the caller hands in, whose `verdict` is already quoted from
                  the engine that computed it
    open          run_graph.obligations (which is `agent_loop._abandonment_reason`,
                  persisted) + the gate's own blocking verdicts + run_graph.attest
                  + failed steps' `errorClass` -- with `recovery.NOT_RUN`
                  separating a call the harness REFUSED before it executed from
                  one that ran and failed -- + `Conclusion.caveats`, quoted
    stop          the stopped_reason the loop recorded, and the sentence
                  `agent_loop.STOP_REASONS` already keeps for that door
    next action   a plan step's own `action` field, where the loop classified
                  the abandonment as unexplained. NEVER text. See below.
    links         run graph node ids -- the addresses `run_graph.why` resolves

NOTHING HERE RE-CLASSIFIES. `classify_stop` already ran, in the loop, with
`CompletionResult.kind` in hand; its output is the word on the output node and
this quotes it. `_abandonment_reason` already decided unreachable / attempted /
unexplained from the two facts only the loop holds; this reads its rows. A
second opinion is this codebase's standing defect and it would disagree first on
the failure path, which is the only path this module runs on.

THE NEXT ACTION IS DERIVED FROM STATE, NEVER FROM PROSE
---------------------------------------------------------
BUILDER-S2 measured scanning a run's own answer for members of the tool enum:
**18 names returned where one capability was selected, and 8 of the 18 appeared
only under a heading the run wrote as "Unavailable / blocked paths"** -- a
text-derived next action recommends precisely the capabilities the run correctly
declined. Precision 1 in 18. So the one candidate here is an `action` field off
the filed plan, and when there is none this says NOTHING. An empty next action
is an outcome.

AND THE STOP DOOR'S REMEDY IS DELIBERATELY NOT A SECOND CANDIDATE. It was, in
the first draft, and the rendered report then printed `STOP_REASONS[door]`
VERBATIM under two headings -- because that table holds one sentence per door
and that sentence is both the explanation and the remedy. A fact written in two
places is this codebase's standing defect, and a report that repeats itself
under a new heading is the "measurement dump" item 9 was written against. The
remedy is said once, under WHY IT STOPPED, and the NEXT ACTION section points
there.

ITS OWN PROSE GOES THROUGH THE GATE THAT JUDGES THE MODEL
-----------------------------------------------------------
A partial report is prose the harness authors, so it is exposed to exactly the
failure BUILDER-W3 measured: `walkforward.moat_sentence` blocking 13 of 13
figures, `sensitivity.report` 2 of 6, every one of them a figure derived for
presentation. MEASURED here, at `f381078`, on this codebase's OWN existing
partial-report line:

    "the step ceiling of 25 was reached before the agent wrote a conclusion"
        -> 1 claim, 1 BLOCKING (NUMERIC '25')

That line is live today in `stopped_detail`. So every line that reaches
`narrative` is put through `AntiHallucinationEngine.check` and DROPPED if
anything in it blocks -- the real judge, not a rule of my own about what the
judge would say. Dropped, never reworded, and **the drop is announced**: the
structured payload still carries the line, and the narrative says a line was
withheld. A report that quietly omits something reads as complete.

Note what that means in the ordinary case: with no ledger, nothing is carried,
so any line with a figure in it is withheld and the figures live in the payload.
That is the same rule `conclude._say` enforces one layer down, reached from the
other side -- there by construction, here by asking.

WHAT THIS STILL CANNOT SAY: see BUILD_HANDOFF.md section 8.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional, Sequence

from app.engines import run_graph
from app.engines.antihallucination import (
    AntiHallucinationEngine,
    EvidenceLedger,
    GateResult,
)
from app.engines.conclude import Conclusion
from app.engines.recovery import NOT_RUN as _NOT_RUN

logger = logging.getLogger("labrynn.partial_report")

#: How many items of one kind reach the report. A partial report that grows with
#: the run defeats its own purpose, which is the failure the transcript it
#: replaces already has.
_MAX_PER_SECTION = 12

#: Said once, because it is the sentence that makes an omission visible rather
#: than silent. It carries no figure and no identifier by construction: a line
#: announcing a withheld line that is itself withheld would be the joke version
#: of this module.
WITHHELD = (
    "A further line is in the structured report and is not quoted here, because the "
    "check that judges the agent's own answers refused something in it against this "
    "run's evidence."
)


# ======================================================================
# THE THREE SMALL RECORDS
# ======================================================================
@dataclass(frozen=True)
class Item:
    """One fact, the producer that said it, and where to look it up.

    `source` is not decoration. Every item in this report is QUOTED from
    somewhere, and an item whose origin a reader cannot name is one they have to
    take on the harness's word -- which is the thing this whole module exists to
    stop doing.
    """

    text: str
    #: A dotted address of the CODE that produced `text`. Never "the harness".
    source: str
    #: Evidence addresses. Run graph node ids resolve through `run_graph.why`;
    #: ledger refs (`step-3:test_hypothesis`) resolve through `EvidenceLedger`.
    refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "source": self.source, "refs": list(self.refs)}


@dataclass(frozen=True)
class Stop:
    """Why the run stopped, in the loop's own word and the loop's own sentence.

    Both are READ. `agent_loop.classify_stop` already mapped
    `CompletionResult.kind` onto a door, and `STOP_REASONS` already holds one
    sentence per door -- including the generated `*_partial` entries, which are
    derived from each door's own text so a door whose remedy changes cannot come
    to say two things. Re-deriving either here is how the budget door's name came
    to be stamped on every other door's failure.
    """

    reason: str
    explanation: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {"reason": self.reason, "explanation": self.explanation,
                "source": self.source}


@dataclass(frozen=True)
class PartialReport:
    """What was established, what remains open, why it stopped, what to do, and
    where to look."""

    project_id: str
    run_id: str
    established: tuple[Item, ...]
    #: NOT the complement of `established`, and NOT `not settled`. Every entry
    #: names a producer that positively recorded something as unfinished.
    #: BUILDER-W3's warning for item 7 applies here: `settled` is a property of
    #: the VERDICT WORD, not of evidence strength, so it contributes one clearly
    #: labelled source among several and can never be the whole list.
    open: tuple[Item, ...]
    stop: Stop
    #: None is a real answer. See the module docstring.
    next_action: Optional[Item]
    #: The routes the harness ENUMERATED for a refused call and the run did not
    #: take, quoted off `agentAction.options` -- the tuple `recovery.assess`
    #: returned for that call, which `Step.options` already carries and which
    #: `agent_step_record` already persists. QUOTED, NEVER RE-DERIVED: a second
    #: option search here would be a second opinion about one fact, and the two
    #: would disagree first on the run that mattered.
    #:
    #: It is NOT a recommendation and deliberately does not become one.
    #: `_next_action`'s `action` is a capability name off the FILED PLAN,
    #: because a next action derived from prose lands on the run's correct
    #: refusals one time in eighteen. These strings are the harness's own, not
    #: the model's, but parsing a tool name back out of them would be the same
    #: move. They are DISCLOSED, and the reader decides.
    routes_not_taken: tuple[str, ...] = ()
    links: tuple[str, ...] = ()
    #: SLOT ONE: the answer this run returned, in the AGENT'S words, read off
    #: the output node. Empty when the agent never wrote one -- and empty is
    #: also what a harness-authored answer leaves here, which is not the same
    #: fact and is why `answer_is_the_agent_s` exists beside it.
    #:
    #: Kept as its own field rather than folded into the prose because a reader
    #: has to be able to separate the answer from the evidence for it, and a
    #: renderer cannot separate what arrives already joined.
    answer: str = ""
    #: False on a run whose `answer` field was written by the harness, not by
    #: the agent. DERIVED FROM ONE RECORDED FIELD, never from the text: the
    #: output node's `status` is `partial` exactly when `agent_loop.
    #: _finish_partial` put its own write-up there, three lines after it set
    #: the stop reason that produces that status. Matching the write-up's first
    #: line instead would be the deny-list shape `api/workflows.py:54` records
    #: costing a leak.
    answer_is_the_agent_s: bool = False
    #: How many claims in that answer the REAL gate blocked when it judged it,
    #: counted off the output node. A count and a pointer, never the verdict
    #: text: same answer this module already gives for evidence addresses and
    #: for enumerated routes, and for the same reason.
    answer_blocked_claims: int = 0
    #: Prose every line of which the gate accepted. May be short; never invented.
    narrative: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "projectId": self.project_id,
            "runId": self.run_id,
            "established": [i.to_dict() for i in self.established],
            "open": [i.to_dict() for i in self.open],
            "stop": self.stop.to_dict(),
            "nextAction": self.next_action.to_dict() if self.next_action else None,
            "routesNotTaken": list(self.routes_not_taken),
            "links": list(self.links),
            "answer": self.answer,
            "answerIsTheAgentS": self.answer_is_the_agent_s,
            "answerBlockedClaims": self.answer_blocked_claims,
            "narrative": self.narrative,
        }

    def survives(self, ledger: EvidenceLedger) -> GateResult:
        """This report's own prose, judged by the gate that judges the model.

        Same contract as `Conclusion.survives`, and for the same reason: a
        harness-authored summary that the harness's own verification panel marks
        unsupported is indistinguishable, to a reader, from a model invention.
        """
        return AntiHallucinationEngine.check(self.narrative, ledger)


# ======================================================================
# THE ONE RULE ABOUT PROSE -- ASK THE JUDGE, DO NOT PREDICT IT
# ======================================================================
def admits(text: str, ledger: EvidenceLedger) -> bool:
    """Would the gate let this line stand against this run's evidence?

    The REAL judge, not a rule about what the judge would say. `conclude.carried`
    is the per-figure version of this and is right where the caller knows which
    figures a clause contains; here the lines are QUOTED from five different
    producers and their figures are not enumerable in advance. MEASURED at
    `f381078`: "Planned step 3 (screen_leakage) was never executed" extracts 0
    claims while "the step ceiling of 25 was reached" extracts 1 and blocks --
    the difference is not predictable from reading them, which is the whole of
    Standing Order 2.
    """
    if not str(text).strip():
        return False
    try:
        return not AntiHallucinationEngine.check(str(text), ledger).blocking
    except Exception:  # pragma: no cover - a report must never fail a run
        logger.debug("could not judge %r", text[:80], exc_info=True)
        return False


# ======================================================================
# READING THE GRAPH
# ======================================================================
def _output_attrs(g: Any, run_id: str) -> dict[str, Any]:
    for node in getattr(g, "nodes", []) or []:
        if node.id == f"output:{run_id}":
            return dict(node.attrs or {})
    return {}


def _steps(g: Any, run_id: str) -> list[Any]:
    """This run's executed steps, in the order they ran.

    Selected on `attrs.runId` and `attrs.tool` rather than on node KIND:
    `_KIND_BY_TOOL` files a recording step as `hypothesis` and a test as `test`,
    and a step that read a file and wrote one is a `transform`. A kind filter
    would silently drop exactly the steps a partial report is about.
    """
    out = [n for n in (getattr(g, "nodes", []) or [])
           if (n.attrs or {}).get("runId") == run_id and (n.attrs or {}).get("tool")]
    return sorted(out, key=lambda n: int((n.attrs or {}).get("seq") or 0))


def _file_nodes(g: Any, label: str) -> list[str]:
    return [n.id for n in (getattr(g, "nodes", []) or [])
            if n.kind in (run_graph.FILE, run_graph.DATASET) and n.label == label]


# ======================================================================
# THE FIVE FIELDS
# ======================================================================
def _established(g: Any, run_id: str,
                 conclusions: Sequence[Conclusion]) -> tuple[list[Item], list[str]]:
    """What the harness MEASURED, and the addresses that hold it.

    Three producers, none of them this module:

    * `step.attrs.evidence` -- the grounding kind the anti-hallucination ledger
      admitted this step's output as, written by `run_graph._record_step`. A
      step the ledger admitted nothing from is not established work, and that is
      the same line `_partial_answer` draws when it refuses to quote a
      `run_python` step: a number the model's own script printed is the model's
      word.
    * `step.attrs.filesWritten` -- at a CONTENT HASH, so an artifact-recovery
      run with no statistics at all still has something established to report.
    * `Conclusion` -- whose `verdict` is quoted from the engine that computed it
      and whose `statement` already survives the gate against its own ledger.
    """
    items: list[Item] = []
    links: list[str] = []
    for node in _steps(g, run_id):
        attrs = node.attrs or {}
        links.append(node.id)
        tool = str(attrs.get("tool") or "")
        kind = str(attrs.get("evidence") or "")
        if attrs.get("status") == "ok" and kind:
            items.append(Item(
                f"{tool} ran and the harness admitted its output as {kind} evidence.",
                "run_graph:step.attrs.evidence", (node.id,)))
        for path in list(attrs.get("filesWritten") or [])[:_MAX_PER_SECTION]:
            refs = tuple(_file_nodes(g, path)) or (node.id,)
            links.extend(refs)
            items.append(Item(f"This run wrote {path}.",
                              "run_graph:step.attrs.filesWritten", refs))
    # TRUNCATE THE GRAPH ITEMS, NOT THE CONCLUSIONS. A cap applied to the joined
    # list drops whatever is last, and the conclusions are last -- so a long run
    # would lose its ADJUDICATED VERDICTS to keep its twelfth "this run wrote a
    # file". The cheapest fact to rediscover goes first, which is `handoff`'s
    # rule and the same one applied here.
    # THE LATEST steps, not the first. `_partial_answer` keeps
    # `measured[-_PARTIAL_STEPS_KEPT:]` and that precedent is right: a run cut
    # off at step 30 has its most informative work at the end, and keeping the
    # first twelve would report the profiling and drop the analysis.
    items = items[-_MAX_PER_SECTION:]
    for c in conclusions:
        # The statement when the producer's own figures survived; otherwise the
        # verdict WORD, which is quoted and carries no figure. Never both: the
        # statement already contains the verdict's meaning, and saying it twice
        # is the second copy.
        text = c.statement or (
            f"The {c.kind.value.replace('_', ' ')} returned {c.verdict}." if c.verdict else "")
        if text:
            items.append(Item(text, f"conclude.from_{c.kind.value}", tuple(c.refs)))
            links.extend(c.refs)
    return items, list(dict.fromkeys(links))


def _open(g: Any, run_id: str, out: Mapping[str, Any],
          conclusions: Sequence[Conclusion],
          obligations: Sequence[Mapping[str, Any]]) -> list[Item]:
    """What remains open -- every entry a POSITIVE record by some producer.

    NOT the complement of `established`, and NOT `not settled`. Six sources, in
    the order a reader needs them; `settled` is the last and the weakest, and it
    is labelled as what it is.

    `obligations` is passed in rather than read here, because `_next_action`
    needs the same rows and a module that reads one fact twice is the shape that
    starts disagreeing with itself.
    """
    items: list[Item] = []

    # 1. The plan steps the run did not discharge, WITH THE LOOP'S OWN REASON.
    #    `_abandonment_reason` separates "this workspace never offered the tool"
    #    from "it was called and failed" from "it was offered and never called",
    #    and only the third is an accusation. Not filtered here: hiding the
    #    first is how a report starts reading like one.
    for row in obligations or []:
        detail = str(row.get("detail") or "").strip()
        if detail:
            items.append(Item(detail,
                              "agent_loop._abandonment_reason via run_graph.obligations"))

    # 2. Claims the gate refused in the answer the run did manage to write.
    for v in list(out.get("blockedBy") or [])[:_MAX_PER_SECTION]:
        if isinstance(v, Mapping) and v.get("reason"):
            items.append(Item(str(v["reason"]),
                              "antihallucination.ClaimVerdict via run_graph.record_result"))

    # 3. Files this run touched whose bytes are no longer the bytes it recorded.
    #    `attest` ANSWERS rather than blocks, so this is reported and never used
    #    to withhold anything.
    for row in list(out.get("unattested") or [])[:_MAX_PER_SECTION]:
        if isinstance(row, Mapping) and row.get("path"):
            items.append(Item(
                f"{row['path']} was touched by this run and the registry now calls it "
                f"{row.get('verdict')}.",
                "run_graph.attest via run_graph.record_result"))

    # 4. Steps that did not complete. The error CLASS, which the step node
    #    already carries; no second classification of an exception.
    #
    #    AND A CALL THAT WAS NOT RUN IS NOT A CALL THAT FAILED. `recovery`
    #    already owns that distinction and states it in its own words --
    #    "What the taxonomy reasons about is what a TOOL did when it ran; a
    #    refusal is what this module already decided about those runs" -- and
    #    it names the classes in ONE place, `recovery.NOT_RUN`. This section
    #    did not read it, so every refusal the harness took before execution
    #    was reported to the user as the tool having been called and failed.
    #
    #    MEASURED over the live store at `d73dfd0`, by building the report for
    #    every run that has a step in its graph: **23 of 139 reports and 74 of
    #    555 open items** said "was called and did not complete" about a class
    #    in `recovery.NOT_RUN`. That is the harness blaming a tool for a
    #    decision the harness made, in the one document a user reads when a run
    #    has gone wrong -- and it is the same fact written in two places, which
    #    is fixed here the way this codebase fixes it: one spelling, quoted
    #    from the module that owns it, never restated as a literal.
    for node in _steps(g, run_id):
        attrs = node.attrs or {}
        if attrs.get("status") != "ok":
            error_class = str(attrs.get("errorClass") or "")
            if error_class in _NOT_RUN:
                items.append(Item(
                    f"{attrs.get('tool')} was NOT RUN: the harness refused the call "
                    f"before it executed ({error_class}).",
                    "recovery.NOT_RUN via run_graph:step.attrs.errorClass", (node.id,)))
            else:
                items.append(Item(
                    f"{attrs.get('tool')} was called and did not complete "
                    f"({error_class or 'error'}).",
                    "run_graph:step.attrs.errorClass", (node.id,)))

    # 5. What the PRODUCING ENGINE says is open, quoted. Nothing here checks that
    #    a caveat is true or that the engine emitted the ones it should have: an
    #    engine reporting no failure conditions produces no caveats, which is not
    #    the same as there being none.
    for c in conclusions:
        for caveat in c.caveats:
            items.append(Item(str(caveat), f"conclude.from_{c.kind.value}: caveats"))

    # 6. LAST, WEAKEST, AND LABELLED. `settled` is a property of the verdict
    #    WORD -- a SUPPORTED adjudication on twelve rows settles exactly as one
    #    on twelve thousand does. It is a legitimate open signal (a reproduction
    #    the engine calls `not_attempted` is open by the engine's own word) and
    #    it is NEVER the whole list: sources 1-5 above are records of things that
    #    happened, and this one is a record of a word.
    for c in conclusions:
        if not c.settled and c.verdict:
            items.append(Item(
                f"The {c.kind.value.replace('_', ' ')} reached no terminal verdict: the "
                f"producing engine returned {c.verdict}.",
                "conclude._UNSETTLED (the verdict WORD, not the strength of the evidence)",
                tuple(c.refs)))
    return items[: _MAX_PER_SECTION * 2]


def _stop(out: Mapping[str, Any]) -> Stop:
    """The door, quoted."""
    reason = str(out.get("stoppedReason") or "").strip()
    explanation = ""
    source = "run_graph:output.attrs.stoppedReason"
    if reason:
        try:
            from app.engines.agent_loop import STOP_REASONS

            explanation = str(STOP_REASONS.get(reason) or "")
            if explanation:
                source = f"agent_loop.STOP_REASONS[{reason!r}] via " + source
        except Exception:  # pragma: no cover - defensive
            logger.debug("could not read STOP_REASONS", exc_info=True)
    if reason and not explanation:
        # A DOOR THIS HARNESS HAS NO SENTENCE FOR. Not hypothetical: the
        # benchmark corridor files `crashed`, `timeout` and `unsummarisable` as
        # stop reasons, and MEASURED over the 63 runs in
        # `scripts/benchmarks/qa_log.jsonl`, 13 of them carry one of those three
        # -- words the loop's own `STOP_REASONS` table has never held, because
        # they describe the DRIVING PROCESS dying rather than a door the loop
        # went through.
        #
        # An empty explanation must not fall through to the withheld notice: the
        # gate did not refuse this, nobody wrote it. The word is still reported,
        # because the word is what the record holds and inventing a sentence for
        # it would be the fabrication `classify_stop`'s last branch refuses.
        #
        # THE WORD IS NAMED HERE because this is now the only place it reaches a
        # reader: the head line used to carry it and no longer does (see
        # `_narrative`). It stays under WHY IT STOPPED, which is where this
        # module says the door is said once, and the test that measured the 13
        # of 63 is what caught the loss.
        # NOT `{reason!r}`: the quotes make the gate read it as a column claim
        # (`agent_loop._undelimited` records the same trap, "a JSON key is a
        # quoted identifier and the gate reads one as a column claim"), and the
        # whole sentence was WITHHELD -- so naming the word cost the reader the
        # explanation as well. Measured, not reasoned: both domains.
        explanation = (f"This run's record says it stopped at {reason}, and the "
                       "harness keeps no explanation for that reason.")
        source = "run_graph:output.attrs.stoppedReason (no entry in agent_loop.STOP_REASONS)"
    if not reason:
        # ABSENT, not guessed. A run whose record carries no stop reason is a run
        # nobody closed out -- the process died, or an older loop wrote the row.
        # Naming a door here would manufacture a remedy for a failure nobody
        # classified, which is the fabrication `classify_stop`'s own last branch
        # exists to refuse.
        reason = ""
        explanation = ("This run's record carries no stop reason, so the harness cannot say "
                       "why it ended.")
        source = "run_graph:output.attrs.stoppedReason (absent)"
    return Stop(reason, explanation, source)


def _routes_not_taken(run_id: str) -> tuple[str, ...]:
    """The routes the harness enumerated for refused calls in this run.

    READ FROM THE STEPS TABLE, which is where the fact already lives.
    `recovery.assess` returns the tuple once, `Step.options` carries it, and
    `store.agent_step_record` persists it under `agentAction.options`. Writing
    it a second time onto the graph node would be a second carrier for one
    fact, which is this codebase's standing defect -- and the report already
    has both ids it needs to read the first one.

    ORDERED AND DEDUPLICATED, first occurrence wins: a run that refuses the
    same call twice enumerates the same routes twice, and a reader counting
    them would read one route as two.

    `()` on any failure. A report must never fail a run, which is the rule the
    graph load above already follows.
    """
    try:
        from app import store

        rows = store.run_steps(run_id) or []
    except Exception:  # pragma: no cover - a report must never fail a run
        logger.warning("could not read steps for %s", run_id, exc_info=True)
        return ()
    seen: dict[str, None] = {}
    for row in rows:
        action = row.get("agentAction") if isinstance(row, Mapping) else None
        for option in (action or {}).get("options") or []:
            text = str(option or "").strip()
            if text:
                seen.setdefault(text, None)
    return tuple(seen)


def _next_action(obligations: Sequence[Mapping[str, Any]]) -> Optional[Item]:
    """What to do, DERIVED FROM STATE. One candidate, or nothing.

    THE STOP DOOR'S REMEDY IS NOT A CANDIDATE, AND THE FIRST DRAFT OF THIS
    FUNCTION HAD IT AS THE FIRST ONE. `STOP_REASONS` holds ONE sentence per
    door and that sentence is both the explanation and the remedy -- so
    `stop.explanation` and `next_action.text` came out byte-identical, and the
    rendered report said the same thing twice under two headings. That is a
    fact written in two places, which is this codebase's standing defect, and a
    report that repeats itself under a new heading is exactly the "measurement
    dump" item 9 was written against. The remedy is said ONCE, under WHY IT
    STOPPED, where the door's own table put it.

    What remains is the one thing the run's own state says and the door does
    not: a plan step that was OFFERED, never called, and never failed --
    `_abandonment_reason`'s `unexplained`, the only one of its three verdicts
    that is the run's to answer for. `unreachable` is a workspace limitation
    and `attempted` already has a cause on the record; recommending either
    would send the reader at something the harness knows will not work.

    The `action` field is a capability name off the FILED PLAN. No answer, no
    observation and no `thought` is read: BUILDER-S2 measured answer-scanning
    for tool names at 18 names where one capability was selected, 8 of them
    under a heading the run wrote as "Unavailable / blocked paths". A
    text-derived next action recommends the run's correct refusals.

    None is a real answer, and it is the common one.
    """
    for row in obligations or []:
        if row.get("reason") == run_graph.UNEXPLAINED and row.get("action"):
            # WORDED FOR SOMEONE WHO WILL FORWARD THIS, which it was not.
            # FIELD_09 quoted the old sentence off three live runs -- "A planned
            # step selected run_python and nothing in this run called it. Re-run
            # and take that step." -- on an answer that said the column was
            # absent, and called it "the harness's plan bookkeeping, not an
            # analyst's next step... item 10 one level out". The imperative is
            # gone and the last clause says what this slot cannot know: the
            # record says the step is missing, not that taking it would change
            # the answer.
            #
            # THE CAPABILITY NAME STAYS, in parentheses and attributed to the
            # PLAN that named it. It is the recorded fact; dropping it would
            # leave a next action nobody could act on, which is the other half
            # of the same failure. CEILING: it is still an internal word, and
            # the registry's one-line summary for each capability would read
            # better. Not done here -- that is a second producer deciding how
            # to describe a tool, and this module quotes rather than describes.
            return Item(
                f"This run's own plan named a step it never took "
                f"({row['action']}), so what it reported rests on less than the "
                f"plan proposed. The record says that step is missing; nothing "
                f"here judges whether taking it would change the answer.",
                "run_graph.obligations: the filed plan's own action field, where "
                "agent_loop._abandonment_reason returned " + run_graph.UNEXPLAINED)
    return None


# ======================================================================
# THE RENDER
# ======================================================================
def _answer_slot(answer: str, by_the_agent: bool, blocked: int) -> list[str]:
    """SLOT ONE, and the only lines in this report the harness did not write.

    NOT PUT THROUGH `admits`, which is this module's rule for every other line
    and is the wrong rule for this one. `build`'s own docstring blesses calling
    it with no ledger, and the mainstream caller does -- so `admits` here would
    be an EMPTY ledger judging the one line in the report that the REAL gate
    has already judged, with the live ledger, at the moment the answer was
    formed. Every answer carrying a figure would be withheld: 96 of the 134
    answers in the store, measured.

    So the answer is quoted as it was written and the recorded verdict is
    reported beside it. `blocked` is a COUNT off the output node, never the
    verdict text: the same answer this module already gives for evidence
    addresses and for enumerated routes, and for the same reason -- a judge's
    reason is prose written about one claim, and reciting it here would put
    text through no check at all.

    THREE STATES, each a different fact, and none of them an error:
    an answer the agent wrote, an answer the HARNESS wrote at a door the agent
    never reached, and no answer. The second is not quoted, because what it
    contains is the sections below.
    """
    lines = ["THE ANSWER THIS RUN GAVE (the agent's words, not the harness's)"]
    if answer and by_the_agent:
        lines.append(f"  - {answer}")
        if blocked > 0:
            lines.append(
                f"  - {blocked} claim(s) in that answer did not trace to anything this "
                "run recorded, and the check that judges the agent's answers held them "
                "back rather than certifying them. The answer is quoted above exactly "
                "as it was written; each held-back claim is named on this run's output "
                "record, beside the reason it was held.")
    elif not by_the_agent:
        lines.append(
            "  - The agent did not write one. This run was stopped at a door before it "
            "reached a conclusion, so the answer it returned is the harness's own "
            "write-up of the measurements below -- which is why it is not quoted a "
            "second time here.")
    else:
        lines.append(
            "  - This run returned no answer. Everything below is what the harness "
            "measured without one, which is less than an answer and is not nothing.")
    return lines


def _section(title: str, items: Iterable[Item], ledger: EvidenceLedger) -> list[str]:
    lines = [title]
    withheld = False
    for item in items:
        if admits(item.text, ledger):
            lines.append(f"  - {item.text}")
        else:
            withheld = True
    if withheld:
        lines.append(f"  - {WITHHELD}")
    if len(lines) == 1:
        # An empty section and an unread one are different facts, and this is the
        # empty one. `handoff`'s rule, and the reason `files_written is None`
        # there does not mean the same thing as `[]`.
        lines.append("  - Nothing under this heading was recorded for this run.")
    return lines


def _narrative(report_parts: Mapping[str, Any], ledger: EvidenceLedger) -> str:
    established = report_parts["established"]
    open_items = report_parts["open"]
    stop: Stop = report_parts["stop"]
    nxt: Optional[Item] = report_parts["next_action"]
    links: Sequence[str] = report_parts["links"]
    answer = str(report_parts.get("answer") or "").strip()
    # DEFAULTS TO TRUE, so a caller that knows nothing about authorship gets the
    # honest reading of an EMPTY answer -- "this run returned no answer" -- and
    # not the claim that the harness wrote one. The two no-answer branches say
    # different things and only one of them can be guessed safely.
    by_the_agent = bool(report_parts.get("answer_is_the_agent_s", True))

    # NAMED FOR ITS READER, NOT FOR A DOOR, and both halves of that were wrong
    # before. It said "PARTIAL REPORT" on 219 `complete` runs of the live
    # store's 292 -- this module is built on EVERY door -- and it put the door
    # as a bare kind string (`unanswerable`, `futile_loop_partial`) in the
    # first line a person reads, over a run that had correctly established
    # what was missing. A refusal that is right and reads like a breakage is
    # the failure, not the refusal.
    #
    # THE DOOR IS SAID ONCE, under WHY IT STOPPED, in the English sentence
    # `STOP_REASONS` keeps for it -- which is this module's own existing rule
    # for the remedy, applied to the name as well. The raw word is still a
    # first-class field (`stop.reason`) for a renderer that wants it.
    #
    # AND THE COMMENT THIS REPLACES WAS FALSE OF THIS MODULE. It said the first
    # line "is written to be a TITLE" because `workflows._finding_title` takes
    # it; that function takes the RESULT (`workflows.py:1220`,
    # `_finding_title(result)`) and this narrative is never `result.answer`.
    # The identical comment at `agent_loop.py:8150` is true there, because
    # `_partial_answer`'s output IS the answer. It was carried across.
    head = ("REPORT ON THIS RUN -- written by the harness from the run's own "
            "record, with no model called.")
    # THE SECOND SENTENCE WAS FALSE ON EVERY RUN THAT ANSWERED, and this module
    # is built on every door rather than only the partial ones -- 96 of the 134
    # answers in the store were written by the agent, and each of those reports
    # told its reader the agent never wrote an interpretation. Now the claim is
    # made only where it holds, and where it does not the exception is named.
    parts = [head, "",
             "Everything below was MEASURED or RECORDED while the run executed, and each "
             "line names the part of the harness that produced it. "
             + ("The one exception is the answer under the first heading, which is the "
                "agent's own and is quoted as it was written."
                if (answer and by_the_agent) else
                "None of it is the agent's interpretation: the agent never wrote one."),
             ""]
    parts += _answer_slot(answer, by_the_agent,
                          int(report_parts.get("answer_blocked_claims") or 0)) + [""]
    parts += _section("WHAT WAS ESTABLISHED", established, ledger) + [""]
    parts += _section("WHAT REMAINS OPEN", open_items, ledger) + [""]
    parts += ["WHY IT STOPPED"]
    parts += ([f"  - {stop.explanation}"] if admits(stop.explanation, ledger)
              else [f"  - {WITHHELD}"])
    parts += ["", "NEXT ACTION"]
    # SAYS NOTHING rather than guessing, and POINTS AT THE REMEDY rather than
    # reprinting it. A recommendation derived from prose lands on the run's
    # correct refusals one time in eighteen; a remedy printed twice is a second
    # copy of a sentence the door already owns.
    routes: Sequence[str] = report_parts.get("routes_not_taken") or ()
    if nxt and admits(nxt.text, ledger):
        parts += [f"  - {nxt.text}"]
    elif routes:
        # THE SENTENCE THAT WAS FALSE. MEASURED over the live store's 8 runs
        # whose output node says `futile_loop*`: re-running the harness's own
        # option search against each run's recorded graph returns 1-3 routes on
        # 8 OF 8 -- and SIX of those eight reports printed the line below,
        # telling the reader the harness had nothing it could derive while its
        # own ledger held routes it had enumerated and not taken.
        #
        # A COUNT AND A POINTER, NOT A RECOMMENDATION. The strings are not
        # reprinted here: they are harness prose written for the model, and
        # `admits` would have to judge every one of them against the ledger.
        # They travel in `routesNotTaken`, a first-class field, the same answer
        # this module already gives for evidence addresses.
        parts += [f"  - The harness enumerated {len(routes)} route(s) for a call it "
                  "refused and the run did not take them; they are in this report's "
                  "`routesNotTaken`. It has no next action it can derive from the "
                  "FILED PLAN, which is what this line otherwise reports."]
    else:
        parts += ["  - The harness has no next action it can derive from this run's state. "
                  "What this run needs is under WHY IT STOPPED, in the words the harness "
                  "keeps for that door."]
    # THE ADDRESSES ARE DATA AND THEY STAY IN A CELL. MEASURED, and it is the
    # one thing in this module I got wrong by reading instead of running: a
    # content-addressed file node id is `file:<path>@<sha256[:12]>`, and the gate
    # extracts digit RUNS out of that hex as NUMERIC claims. Rendering the
    # evidence list into the prose took ONE test domain's report to 1 BLOCKING
    # claim on the "figure" 51737, while the OTHER domain's hex happened to
    # contain no extractable digit run and passed -- the same code, green in one
    # domain and refused in the other, which is precisely what Gate 2 is for and
    # precisely the hash behaviour BUILD_CONCLUDE section 3 records.
    #
    # BUILDER-W3's answer to the same problem was to keep the hash out of the
    # prose and put it in `figures`. Same answer here: `links` is a first-class
    # field of the report and of `to_dict()`, and the narrative points at it
    # rather than reciting it. An address is not a claim, but the judge cannot
    # know that, and a report whose certification depends on which hex digits a
    # file happened to hash to is not certified by anything.
    # NOT "EVIDENCE", which is slot two's name. These are ADDRESSES, the
    # answer to "what did you use", and a reader or an auditor reading the
    # four slots in order found the word EVIDENCE last of all six headings.
    parts += ["", "WHERE TO LOOK THIS UP"]
    parts += ["  - Every line above is addressed in the structured report, which carries "
              "the run graph node ids they were read from."
              if links else "  - This run recorded no evidence addresses."]
    return "\n".join(parts)


# ======================================================================
# THE ENTRY POINT
# ======================================================================
def build(project_id: str, run_id: str, *,
          conclusions: Sequence[Conclusion] = (),
          ledger: Optional[EvidenceLedger] = None) -> PartialReport:
    """A partial report for one run, from the run graph. No model is called.

    `conclusions` is OPTIONAL and the report is useful without it -- the run
    graph alone carries the grounding kinds, the files, the obligations, the
    failures and the door. Handing in `conclude.Conclusion` objects adds the
    adjudicated verdicts, which the graph does not hold.

    `ledger` is OPTIONAL and its absence is SAFE, not lossy: with an empty
    ledger nothing is carried, so any line containing a figure is withheld from
    the prose and stays in the structured payload. The failure mode of a missing
    ledger is a quieter report, never a less true one.
    """
    led = ledger if ledger is not None else EvidenceLedger()
    try:
        from app import store

        g = store.load_run_graph(project_id, run_id)
    except Exception:  # pragma: no cover - a report must never fail a run
        logger.warning("could not load the run graph for %s/%s", project_id, run_id,
                       exc_info=True)
        g = None
    if g is None:
        stop = _stop({})
        # KEYWORDS, because a field was inserted into the middle of this
        # dataclass once and this call silently handed the NARRATIVE to `links`
        # -- a positional constructor is a list that two call sites have to
        # agree about, and they did not.
        return PartialReport(
            project_id, run_id, (), (), stop, next_action=None,
            narrative=_narrative({"established": [], "open": [], "stop": stop,
                                  "next_action": None, "links": []}, led))

    obligations = run_graph.obligations(project_id, run_id) or []
    out = _output_attrs(g, run_id)
    established, links = _established(g, run_id, conclusions)
    open_items = _open(g, run_id, out, conclusions, obligations)
    stop = _stop(out)
    nxt = _next_action(obligations)
    routes = _routes_not_taken(run_id)
    if out:
        links.append(f"output:{run_id}")
    # SLOT ONE, READ FROM THE SAME NODE AS THE OTHER FOUR. No new argument and
    # no new call site: `agent_loop` calls this AFTER `run_graph.record_result`
    # -- by its own comment, "because it reads the graph that call just wrote"
    # -- and that call writes `output:<run>` with the whole answer, its status
    # and the gate's blocking verdicts. A keyword on this function would be a
    # second carrier for a fact already in this module's declared source, and
    # it would be fillable only by the one caller that happened to pass it.
    #
    # `status == "partial"` IS THE AUTHORSHIP FACT, and it is one recorded
    # field. `LoopResult.run_status` returns it exactly when `stopped_reason`
    # is in `PARTIAL_REASONS`, and the only assignment of such a reason in the
    # loop sits three lines under `result.answer = self._partial_answer(...)`
    # -- so a `partial` run is, by construction, one whose answer field holds
    # the harness's write-up. Reading the write-up's own first line instead
    # would be the deny-list shape `api/workflows.py:54` records costing a
    # leak, and quoting it would nest this report inside itself: those answers
    # measure 6,292-7,104 characters against 102 for the agent's own.
    answer = str(out.get("answer") or "")
    by_the_agent = str(out.get("status") or "") != "partial"
    blocked = len(out.get("blockedBy") or [])
    parts = {"established": established, "open": open_items, "stop": stop,
             "next_action": nxt, "routes_not_taken": routes, "links": links,
             "answer": answer, "answer_is_the_agent_s": by_the_agent,
             "answer_blocked_claims": blocked}
    return PartialReport(
        project_id, run_id, tuple(established), tuple(open_items), stop,
        next_action=nxt, routes_not_taken=routes, links=tuple(links),
        answer=answer if by_the_agent else "",
        answer_is_the_agent_s=by_the_agent, answer_blocked_claims=blocked,
        narrative=_narrative(parts, led))
