"""What to do when a step fails — enforced, rather than described.

THE MEASUREMENT THAT PRODUCED THIS MODULE. Across the 131 recorded runs in the
alpha harness:

    44%  of runs contain at least one failed step
    14%  of runs repeat the SAME error class
    120  of 191 total failures are argument errors
     17  steps of 09B's 39 went to one repeating error
     11  of 29 in 08B; 11 of 34 in 05B

Nothing in the loop noticed. A step failed, the observation carried the error
and a sentence of remediation, the model sent the same shape again, and the
budget drained. On the worst runs that is nearly half the run spent re-failing.

WHY THIS IS NOT A NEW POLICY. `capabilities.ErrorClass` has always said exactly
what a caller should do, in its own docstring — "retry semantics, not prose":

    RETRYABLE_TRANSIENT     same args, after backoff
    RETRYABLE_MODIFIED      corrected args only
    TERMINAL_PERMANENT      replan; never retry
    CAPABILITY_UNAVAILABLE  degrade honestly; NOT a failure

`RETRYABLE_MODIFIED` means, in as many words, that re-sending the same
arguments cannot work. That is the class 120 of those 191 failures carry, and
re-sending the same arguments is exactly what happened. The classification was
computed on every single error and then discarded — the dominant defect in this
codebase — and this module is the thing that finally reads it.

So the rule here is not invented. It is the enum's own contract:

    an identical call that already failed with a non-transient class
    IS NOT EXECUTED AGAIN

which costs nothing when the model was going to succeed anyway, and refuses
only what the taxonomy already declared futile.

WHAT IT DELIBERATELY DOES NOT DO. It does not retry on the model's behalf, does
not repair arguments, and does not decide the run is over. Repair belongs to
whoever owns the schema; ending a run belongs to the loop. This module answers
one question — "has this exact thing already been proven not to work?" — and
says what changed and what must change. A recovery engine that silently fixed
calls would hide the model's confusion instead of correcting it, and the next
turn would be planned on a false picture of what the tools accept.
"""
from __future__ import annotations

import ast
import hashlib
import json
import logging
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

from app.engines.capabilities import ErrorClass

logger = logging.getLogger(__name__)


#: How many times an identical call may be repeated when the failure really is
#: transient. The taxonomy says "same args, after backoff" for this class, so
#: repetition is CORRECT here and must not be refused on the first recurrence —
#: a flaky network that fails twice and succeeds on the third attempt is the
#: case this allowance exists for. Beyond it, the transience is not transient.
MAX_TRANSIENT_ATTEMPTS = 3

#: How many failures of the same (tool, error class) — with DIFFERENT arguments
#: each time — before the loop is told it is circling. Different arguments are
#: evidence of effort, so this is looser than the identical-call rule and only
#: ever escalates the message; it never refuses.
SIMILAR_FAILURES_BEFORE_ESCALATION = 2

#: How many DISTINCT argument shapes of one tool may fail non-transiently before
#: the tool itself is refused for the rest of the run.
#:
#: MEASURED by replaying the 65 recorded steps of the BLADE corpus: at 2 this
#: refuses 13 doomed tool executions and destroys ZERO successes — no run in the
#: corpus ever succeeded with a tool after two distinct shapes of it had failed.
#: At 3 it refuses nothing, because `meaningful_args` collapses the corpus's
#: argument variants to exactly two shapes per tool.
#:
#: It is deliberately the same number as the escalation above: the escalation
#: was what stood here, it fired as prose, and `crofoot` ignored it 15 times.
CIRCLING_SHAPES_BEFORE_REFUSAL = 2
RESOURCE_ADDRESSED_TOOLS = frozenset({"fetch_source", "fetch_api", "open_page", "read_page"})


class Response(str, Enum):
    """What the loop should do with a call it is about to make."""

    PROCEED = "proceed"    # nothing here has been proven futile; run it
    ESCALATE = "escalate"  # run it, but say plainly that this is circling
    REFUSE = "refuse"      # do not run it; the taxonomy says it cannot work


#: The loop's `_execute` returns a few hand-rolled error strings beside the
#: `ErrorClass` values that `CapabilityError` carries, so the vocabulary
#: reaching this module is mixed. They are mapped here, ONCE, with the reason
#: for each — and `tests/test_recovery.py` reads the literals straight out of
#: `agent_loop`'s source and fails if one appears that is not mapped, so the
#: two cannot drift apart in silence.
LEGACY_ERROR_CLASSES = {
    # "the arguments you sent are not acceptable" is the definition of
    # RETRYABLE_MODIFIED: correctable, but never by sending them again.
    "InvalidArguments": ErrorClass.RETRYABLE_MODIFIED,
    # The call named another tool's argument and none of its own, so it was not
    # run. Same class as above and for a sharper reason: the refusal names the
    # argument this tool reads, so the next attempt has everything it needs and
    # an identical retry is exactly what must not happen. MEASURED, BLADE
    # `teachingratings`: ten `list_files` calls carrying `url`, all ok=True on
    # the default glob, because nothing classified this at all.
    "WrongArgument": ErrorClass.RETRYABLE_MODIFIED,
    # THE TOOL IS FINE AND THIS WORKSPACE IS NOT THE PLACE FOR IT. No argument
    # changes that, so it is TERMINAL rather than retryable-modified: `reproduce`
    # with no document in the workspace cannot be fixed by sending better
    # arguments, and telling the run to correct them is what produced eight
    # identical attempts on BLADE `teachingratings`.
    "NotApplicableHere": ErrorClass.TERMINAL_PERMANENT,
    # A consent gate declined. Re-asking with the same call cannot grant it.
    "NotRequested": ErrorClass.TERMINAL_PERMANENT,
    # Genuinely ambiguous — a script that raised may raise for a reason the
    # next attempt fixes, or may be deterministic. Treated as transient, which
    # is the FORGIVING reading: it buys MAX_TRANSIENT_ATTEMPTS before refusing
    # rather than refusing at once.
    "ExecutionFailed": ErrorClass.RETRYABLE_TRANSIENT,
    # THIS MODULE'S OWN VERDICT, written back onto the step it refused.
    #
    # MEASURED end-to-end: without it, a refusal recorded `RefusedAsFutile`,
    # `classify` returned None for it, and the next identical call read "the
    # last attempt had unknown retry semantics" and was ALLOWED THROUGH. The
    # engine flip-flopped — refuse, execute, refuse, execute — and recovered
    # half the steps it should have.
    "RefusedAsFutile": ErrorClass.TERMINAL_PERMANENT,
    # The flow inspector could not explain what an operation did to the data.
    # RETRYABLE_MODIFIED because that is exactly the shape: the ops are
    # correctable, and resending them unchanged cannot help.
    #
    # THE MAPPING IS WHAT RE-ARMS THE CIRCLING GUARD, which is the point.
    # Unmapped, `classify` returned None, and the CIRCLING selector counts only
    # attempts whose `kind is not None` -- so a model doing precisely what the
    # refusal asks ("correct the operation") produces a fresh fingerprint every
    # time, is never counted as circling, and can spend the whole step budget
    # rewriting ops that each fail for the same reason.
    "FlowInspection": ErrorClass.RETRYABLE_MODIFIED,
    # A run of steps that returned nothing at all. RETRYABLE_MODIFIED is
    # exactly the shape: asking somewhere else is not a correction, asking
    # for something else is. See `AgentLoop._produced_something` for the
    # measured run that spent 674,443 tokens on eleven of these.
    "ProducedNothing": ErrorClass.RETRYABLE_MODIFIED,
    # The run was paging a structured file a script could query whole.
    # RETRYABLE_MODIFIED: another offset is not a correction, another
    # TOOL is. Mapped for the same reason the two above are -- an
    # unmapped class is invisible to the circling guard that bounds it.
    "PagingInsteadOfQuerying": ErrorClass.RETRYABLE_MODIFIED,
}


def classify(error_class: Optional[str]) -> Optional[ErrorClass]:
    """The `ErrorClass` behind whatever string the loop recorded.

    Returns None for an unrecognised class, and every caller treats None as
    "no opinion" — an unknown failure must never be refused on a guess.
    """
    if not error_class:
        return None
    try:
        return ErrorClass(str(error_class))
    except ValueError:
        return LEGACY_ERROR_CLASSES.get(str(error_class))


def meaningful_args(action: Optional[dict]) -> dict[str, Any]:
    """The arguments of a call that actually SAY something.

    `{"path": "data/x.csv", "pattern": ""}` and `{"path": "data/x.csv"}` are the
    same call. An empty string, an empty list and a null are how a model spells
    "I am not using this argument" when a schema declares it, so treating them
    as content makes two identical calls look different.

    THE BUG THIS FIXES, MEASURED on the BLADE `reading` task. Five of a run's
    six steps were `list_files` over the same workspace. The first three carried
    a stray `{"value_key": ""}` and the attempt ledger correctly marked them
    `x3`; the fourth carried `{"url": ""}` instead -- a different key, same
    empty value, same call -- which started a NEW entry at `x1` and took the
    repeat warning off the board exactly when it was needed. The run then spent
    its last steps re-listing a directory it had already listed four times.

    IT LIVES HERE, not in `agent_loop`, because `fingerprint` is its THIRD
    caller and the most important one. The routing helpers and the attempt
    ledger were given this predicate and the REFUSAL GUARD was not, so the one
    thing that can actually stop an identical retry could be evaded by adding
    `{"unused": null}` to it -- and `_nullable` deliberately teaches models to
    spell "unused" as null, so varying WHICH key is nulled produced a fresh
    fingerprint on every byte-identical call. `agent_loop` imports it BY
    `agent_loop`, so a definition living there could never be reached from
    here; `agent_loop` re-exports it instead and all three callers share one.
    """
    return {k: v for k, v in (action or {}).items()
            if k not in ("tool", "thought") and v not in (None, "", [], {})}


def fingerprint(tool: str, args: Any) -> str:
    """A stable identity for "this exact call".

    Sorted keys so argument ORDER is not mistaken for a different call, and
    everything that does not change WHAT WAS ASKED dropped, so a re-send that
    differs only in the model's commentary is correctly seen as identical —
    `thought` in particular changes every turn, and an argument spelled `null`
    or `""` says nothing at all. See `meaningful_args`.
    """
    payload: Any = args
    if isinstance(args, dict):
        payload = meaningful_args(args)
    try:
        blob = json.dumps(payload, sort_keys=True, default=str)
    except Exception:  # pragma: no cover - default=str makes this near-impossible
        blob = repr(payload)
    return hashlib.sha256(f"{tool}\x00{blob}".encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Attempt:
    """One call that already failed."""

    tool: str
    fingerprint: str
    error_class: Optional[str]
    step: int
    detail: str = ""

    @property
    def kind(self) -> Optional[ErrorClass]:
        return classify(self.error_class)


@dataclass(frozen=True)
class Recovery:
    """The verdict on a call the loop is about to make."""

    response: Response
    note: str = ""
    identical: int = 0          # prior failures of this EXACT call
    similar: int = 0            # prior failures of this tool with this class
    kind: Optional[ErrorClass] = None
    blocked_steps: tuple = field(default_factory=tuple)
    #: PERSISTENCE MODE ONLY, and empty everywhere else. The alternatives the
    #: harness enumerated for this refusal — see `next_options`. A tuple rather
    #: than a flag because the give-up gate is "is this empty", and a boolean
    #: would make the stop unactionable for exactly the reason
    #: `moonshot.Exhaustion` gives about its own fields.
    options: tuple = field(default_factory=tuple)

    @property
    def refuses(self) -> bool:
        return self.response is Response.REFUSE

    def to_dict(self) -> dict[str, Any]:
        out = {
            "response": self.response.value,
            "identical": self.identical,
            "similar": self.similar,
            "errorClass": self.kind.value if self.kind else None,
            "blockedSteps": list(self.blocked_steps),
            "note": self.note,
        }
        # ABSENT, NOT EMPTY, when the mode is off. Every consumer of this dict
        # filed a run before persistence mode existed, and a key that appears
        # on every recovery — carrying `[]` on all 261 recorded steps — is a
        # change to what a default run writes down. The mode is opt-in; so is
        # its key.
        if self.options:
            out["options"] = list(self.options)
        return out


def _field(step: Any):
    """Read one field off a `Step` or off a plain dict.

    Both shapes reach this module — the harness passes objects, the tests pass
    dicts — and every walker here needs the same two lines to cope. One copy,
    because two would default to empty on a shape change and never raise.
    """
    if isinstance(step, dict):
        return step.get
    return lambda k, d=None, _s=step: getattr(_s, k, d)


#: Error classes the harness stamps on a turn it refused BEFORE the tool ran.
#:
#: MEASURED, FIELD_01 F8 defect 3: step 7 of `f01-dove-r1` turn 2 opened
#: EVERY REFUSAL BELOW COSTS THE RUN A STEP, and until FIELD_10 three of them
#: said the opposite. `agent_loop._refused_turn` says so in capitals in its own
#: docstring -- the door `continue`s back into a `for i in range(max_steps)` --
#: so "no step was spent on it" was false in the one place the model could act
#: on it.
#:
#: MEASURED, and the share rises with the model: refused-before-execution turns
#: were 9.1% of an 8b run, 31.8% of a 20b run and 52.8% of a 120b run (19 of 36
#: steps), every one announced as free. A model told a dead end is cheap keeps
#: paying for it, and the most persistent model pays most -- which is a harness
#: that penalises capability. See ledgers/BUILD_TERMINATE.md.
#:
#: "What failed last time: NOT RUN. transform_data has failed 2 DIFFERENT ways
#: this run ... What failed last time: InvalidArguments: column(s) ..." -- step
#: 6's whole refusal nested inside step 7's, and a third refusal would nest a
#: nested nest. The mechanism is that `attempts_from_steps` reads every `ok`
#: False step as an attempt and quotes its observation as the reason the tool
#: failed, and the observation of a refusal is the harness's own prose.
#:
#: A CALL THAT WAS NOT RUN IS NOT AN ATTEMPT. The observation says so in its
#: first two words. What the taxonomy reasons about is what a TOOL did when it
#: ran; a refusal is what this module already decided about those runs, so
#: feeding it back in is the module reading its own output as evidence.
#:
#: `PagingInsteadOfQuerying` is deliberately NOT here, and the distinction is
#: not caution. That refusal names a route the run can take on its very next
#: turn with a different tool, so its accumulation is the signal that a run is
#: ignoring the redirection -- the escalation is the point. These two carry no
#: such route, because they ARE the escalation.
NOT_RUN = frozenset({"RefusedAsFutile", "RefusedBeforeExecution"})


def attempts_from_steps(steps: Iterable[Any]) -> list[Attempt]:
    """The failure history, DERIVED from the run's own steps.

    No separate ledger: the loop already records every step with its tool, its
    arguments and its error class, and a second copy of that would be one more
    thing to drift. Accepts either `Step` objects or plain dicts so the harness
    and the tests can both feed it.
    """
    out: list[Attempt] = []
    for s in steps or []:
        get = _field(s)
        if get("ok", True):
            continue
        # NOT RUN IS NOT AN ATTEMPT. See `NOT_RUN`: the counts and the quoted
        # reason both belong to what a tool DID, and a refused turn did
        # nothing. Dropped here rather than at the call sites because this is
        # the one place the run's steps become failure history.
        if str(get("error_class", "") or "") in NOT_RUN:
            continue
        tool = str(get("tool", "") or "")
        if not tool:
            continue
        out.append(Attempt(
            tool=tool,
            fingerprint=fingerprint(tool, get("args", {}) or {}),
            error_class=get("error_class", None),
            step=int(get("index", 0) or 0),
            detail=str(get("observation", "") or "")[:400],
        ))
    return out


def assess(
    tool: str,
    args: Any,
    history: Sequence[Attempt],
    *,
    steps: Sequence[Any] = (),
    root: str = "",
) -> Recovery:
    """Should this call be made?

    Consulted BEFORE execution, because the whole value is in not spending a
    step on a call the taxonomy already proved cannot work.

    Persistence is not a mode. It is the public recovery contract: a refused
    futile retry still refuses, and that refusal always carries the alternatives
    the harness can compute from the capability registry, input schemas and
    workspace listing. `_assess` remains the private raw verdict for attribution
    tests, but product code gets a refusal with next routes rather than a dead
    end.
    """
    verdict = _assess(tool, args, history)
    if not verdict.refuses:
        return verdict
    ex = exhaustion(tool, args, history, steps=steps, root=root)
    return replace(verdict, options=ex.untried,
                   note=f"{verdict.note}\n\n{_options_note(ex)}")


def _assess(tool: str, args: Any, history: Sequence[Attempt]) -> Recovery:
    """The verdict itself, unchanged. See `assess`."""
    fp = fingerprint(tool, args)
    identical = [a for a in history if a.tool == tool and a.fingerprint == fp]
    same_tool = [a for a in history if a.tool == tool]

    # CIRCLING, AND IT IS CHECKED FIRST FOR A REASON.
    #
    # The identical-call guard below returns UNCONDITIONALLY, so the circling
    # check that used to sit after it could not fire for a model alternating two
    # fingerprints -- every call matched `identical` and returned there. MEASURED
    # over 62 runs: the string "CIRCLING" appears ONCE. A branch that cannot be
    # reached is not a looser rule, it is no rule.
    #
    # AND IT REFUSES NOW. It emitted `ESCALATE` -- a note -- and the note was
    # read and ignored: `crofoot` spent 15 of its 21 steps on `test_precedence`
    # returning InvalidArguments and `caschools` 8 of 13 on `reproduce`, each
    # attempt a different spelling of one mistake.
    #
    # DISTINCT SHAPES, NOT FAILURE COUNT. Two different argument shapes that
    # both failed the same non-transient way is the evidence: `RETRYABLE_MODIFIED`
    # says the arguments are correctable, and two corrections that failed
    # identically are what rules the arguments out as the problem. Counting
    # failures instead would refuse a tool that had failed twice on ONE shape,
    # which the identical guard already handles better.
    #
    # THE THRESHOLD IS MEASURED, not chosen. Replayed over the 65 recorded steps
    # of the BLADE corpus: 2 distinct shapes refuses 13 doomed tool executions
    # and destroys ZERO successes -- no run anywhere in the corpus ever succeeded
    # with a tool after two distinct shapes of it had failed. At 3 it refuses
    # nothing at all, because `meaningful_args` collapses the corpus's variants
    # to exactly two shapes per tool.
    #
    # TRANSIENT SHAPES ARE NOT COUNTED. `run_python` reports `ExecutionFailed`,
    # which maps to RETRYABLE_TRANSIENT, so iterating on a script that raises is
    # untouched by this -- it is the one place where trying another shape is the
    # whole method.
    counted = [
        attempt for attempt in same_tool
        if not (tool in RESOURCE_ADDRESSED_TOOLS
                and attempt.kind is ErrorClass.TERMINAL_PERMANENT)
    ]
    shapes = {a.fingerprint for a in counted
              if a.kind is not None and a.kind is not ErrorClass.RETRYABLE_TRANSIENT}
    if len(shapes) >= CIRCLING_SHAPES_BEFORE_REFUSAL:
        circling = [a for a in counted if a.fingerprint in shapes]
        steps = tuple(sorted({a.step for a in circling}))
        classes = sorted({a.kind.value for a in circling if a.kind})
        return Recovery(
            Response.REFUSE, identical=len(identical), similar=len(same_tool),
            kind=circling[-1].kind, blocked_steps=steps,
            # WHAT WAS OBSERVED, NOT A DIAGNOSIS OF IT. This said "The
            # arguments are not the problem — two corrections that both failed
            # is what rules them out", and the inference is unsound: two
            # attempts rule nothing out unless they explored the space, and
            # both failures can share one cause the next argument would fix.
            #
            # MEASURED, FIELD_SCOUT, twice in one survey and wrong both times.
            # One run needed a different query parameter on the same endpoint
            # and later found it; the other needed four preamble lines trimmed
            # off a CSV. The arguments WERE the problem in both, and the brake
            # told the model they were not — steering two runs away from the
            # only fix available to them. A brake that stops thrashing is worth
            # having; a brake that explains the thrashing wrongly is worse than
            # one that says nothing, because the model acts on the explanation.
            #
            # The stop stands. Only the causal claim goes, replaced by the two
            # readings that are actually open, so the model picks rather than
            # being told.
            note=(
                f"NOT RUN. {tool} has failed {len(shapes)} DIFFERENT ways this run "
                f"({', '.join(classes)}; steps {', '.join(str(s) for s in steps)}), each "
                "time with different arguments, AND A THIRD ATTEMPT STILL COSTS YOU A "
                "STEP. Two failures do not establish which of these is true, so decide "
                "it from the errors rather than from the count: either the arguments are "
                "still wrong in a way neither correction touched — read the failure below "
                "literally, it may name a single field — or this tool cannot answer this "
                f"question at all.\nWhat failed last time: "
                f"{circling[-1].detail.strip()}\n"
                "If it is the first, change the one thing the error names. If it is the "
                "second, use another tool or restate the question. Say which you chose."
            ),
        )

    if identical:
        steps = tuple(a.step for a in identical)
        # THE STRONGEST SIGNAL AMONG THEM, not the most recent one.
        #
        # A call proven futile stays futile: a later attempt whose class is
        # weaker or unreadable cannot un-prove what an earlier one established.
        # Reading only `identical[-1]` made the engine flip-flop in exactly
        # that way — a refusal recorded a class the map did not know, the next
        # identical call saw "unknown" and ran, and half the steps this exists
        # to save were spent anyway.
        non_transient = [a for a in identical
                         if a.kind is not None and a.kind is not ErrorClass.RETRYABLE_TRANSIENT]
        kind = non_transient[-1].kind if non_transient else identical[-1].kind
        # The taxonomy's own words. TRANSIENT is the one class where repeating
        # the same call is the CORRECT response, so it gets an allowance.
        if kind is ErrorClass.RETRYABLE_TRANSIENT:
            if len(identical) < MAX_TRANSIENT_ATTEMPTS:
                return Recovery(
                    Response.ESCALATE, identical=len(identical), similar=len(same_tool),
                    kind=kind, blocked_steps=steps,
                    note=(
                        f"RETRY {len(identical) + 1} of {MAX_TRANSIENT_ATTEMPTS}: this exact "
                        f"{tool} call already failed at step {steps[-1]} with a transient "
                        "error, which is the one kind worth repeating unchanged. If it fails "
                        "again, the failure is not transient and the approach has to change."
                    ),
                )
            return Recovery(
                Response.REFUSE, identical=len(identical), similar=len(same_tool),
                kind=kind, blocked_steps=steps,
                note=(
                    f"NOT RUN. This exact {tool} call has now failed {len(identical)} times "
                    f"(steps {', '.join(str(s) for s in steps)}), which is the limit for a "
                    "failure treated as transient. It is not transient. Change the approach "
                    "rather than the timing — a different tool, different arguments, or say "
                    "plainly that this cannot be done and why."
                ),
            )
        if kind is None:
            # AN UNRECOGNISED CLASS IS NOT AN UNLIMITED LICENCE TO REPEAT.
            #
            # "No opinion" was read as "proceed", forever. MEASURED:
            # `InvalidArguments` is refused on the 1st identical retry, while
            # `WorkspacePathError` — which the map does not know, and which ate
            # 4 of 7 steps in one run — was waved through on the 1st and on the
            # 5th alike. The guard was strictest about the failures it
            # understood and absent for the ones it did not.
            #
            # DERIVED, NOT ENUMERATED. Adding names to `LEGACY_ERROR_CLASSES`
            # fixes one string and leaves the hole open for the next, and
            # `tests/test_recovery.py` already parses `agent_loop` for the
            # strings `_execute` returns and fails on an unmapped one — so
            # anything still arriving here is by definition a string nobody
            # predicted. Unknown semantics get the MOST FORGIVING reading any
            # known class gets, the transient allowance, and are refused past
            # it. Fail open, but not forever.
            if len(identical) < MAX_TRANSIENT_ATTEMPTS:
                return Recovery(
                    Response.ESCALATE, identical=len(identical), similar=len(same_tool),
                    kind=None, blocked_steps=steps,
                    note=(
                        f"REPEAT {len(identical) + 1} of {MAX_TRANSIENT_ATTEMPTS}: this exact "
                        f"{tool} call already failed at step {steps[-1]}, with an error whose "
                        "retry semantics are not classified. Nothing about the call has "
                        "changed, so expect the same result unless you change it."
                    ),
                )
            return Recovery(
                Response.REFUSE, identical=len(identical), similar=len(same_tool),
                kind=None, blocked_steps=steps,
                note=(
                    f"NOT RUN. This exact {tool} call has now failed {len(identical)} times "
                    f"(steps {', '.join(str(s) for s in steps)}) with an error whose retry "
                    f"semantics are not classified — and {MAX_TRANSIENT_ATTEMPTS} identical "
                    "attempts is the allowance even for a failure believed transient. "
                    f"IT STILL COST YOU A STEP.\nWhat failed last time: "
                    f"{identical[-1].detail.strip()}\n"
                    "Change the arguments, use a different tool, or state that this cannot "
                    "be done."
                ),
            )
        # RETRYABLE_MODIFIED, TERMINAL_PERMANENT, CAPABILITY_UNAVAILABLE: all
        # three mean the identical call cannot succeed. This is the 120-of-191
        # case, and the step is saved rather than spent.
        return Recovery(
            Response.REFUSE, identical=len(identical), similar=len(same_tool),
            kind=kind, blocked_steps=steps,
            note=_refusal_note(tool, kind, steps, identical[-1]),
        )

    similar = [a for a in counted if a.kind is not None]
    if len(similar) >= SIMILAR_FAILURES_BEFORE_ESCALATION:
        classes = sorted({a.kind.value for a in similar if a.kind})
        return Recovery(
            Response.ESCALATE, identical=0, similar=len(similar),
            kind=similar[-1].kind, blocked_steps=tuple(a.step for a in similar),
            note=(
                f"CIRCLING: {tool} has now failed {len(similar)} times this run "
                f"({', '.join(classes)}), each time with different arguments. The arguments "
                "are not the problem. Either this tool cannot answer the question and "
                "another one has to, or the question needs restating — say which, rather "
                "than trying a third shape."
            ),
        )
    return Recovery(Response.PROCEED, similar=len(same_tool))


def _refusal_note(tool: str, kind: ErrorClass, steps: tuple, last: Attempt) -> str:
    """Why this identical call is not being run, in the taxonomy's own terms."""
    where = ", ".join(str(s) for s in steps)
    reason = {
        ErrorClass.RETRYABLE_MODIFIED: (
            "that failure class means the call is correctable but ONLY by changing the "
            "arguments — sending them again cannot produce a different result"
        ),
        ErrorClass.TERMINAL_PERMANENT: (
            "that failure is permanent; no repetition of it will succeed"
        ),
        ErrorClass.CAPABILITY_UNAVAILABLE: (
            "the capability is not available in this run, which repeating will not change"
        ),
    }.get(kind, "that failure class does not admit an unchanged retry")
    tail = last.detail.strip()
    return (
        f"NOT RUN — this is byte-for-byte the {tool} call that already failed at step {where}, "
        f"and {reason}. IT STILL COST YOU A STEP.\n"
        f"What failed last time: {tail}\n"
        "Change the arguments, use a different tool, or state that this cannot be done."
    )



# ---------------------------------------------------------------------------
# THE SAME QUESTION, ASKED OF A SUCCESS
# ---------------------------------------------------------------------------
# MEASURED, DABstep 2697: 25 steps, no answer, and five of them spent on one
# file — four `read_file` calls and a `run_python` written to print part of it
# back.
#
# WHAT THOSE STEPS ACTUALLY WERE, and the reason this function is small.
# `workspace_tools.read_file` returned that manual whole: 22,126 characters,
# far inside its 200,000-byte ceiling, untruncated. The LOOP then delivered
# `observation[:MAX_OBSERVATION_CHARS]` — 6,000 of those characters, ending
# inside section 5.1.2, with nothing saying it had been cut. The run's own step
# descriptions are the tell: "Read sections 5 to 10", "Read the rest of
# manual.md starting from section 5.1.2". That is not a model re-reading what
# it holds. That is a model reaching for 73% of a document it was never given,
# down the only road left open to it.
#
# So the fix for 2697 is not here. It is `agent_loop.delivered` announcing the
# cut and `read_file(path, offset)` making the rest reachable. What is left for
# this function is the genuine case: a step that handed back, in full, bytes
# the model already has in front of it. That is the case `step_budget.Progress`
# and `snapshot` key by IDENTITY for — re-measuring is not progress — applied
# to what a tool hands back rather than to the evidence ledger.
#
# WHY IT LIVES BESIDE `assess`. Same question, different answer to "did it
# work?": `assess` reads the failure history and asks whether this exact call
# was already proven futile; this asks whether this exact OUTPUT was already
# delivered. A second module owning "this run is doing the same thing again"
# is the duplication this codebase keeps paying for.

#: Shortest observation worth comparing. Below it, two steps agreeing is
#: coincidence rather than a repeat — "ok", a row count, a bare path recur for
#: no reason at all — and a step that returned less than this cost little to
#: spend anyway. A floor, not a measured constant.
MIN_RESTATEMENT_CHARS = 200

SELF_CAPPING_TOOLS = frozenset({
    "run_python",
    "read_document",
    "read_page",
    "inspect_rows",
    "profile_dataset",
    "transform_data",
    "test_hypothesis",
    "rank_signals",
    "screen_leakage",
})


def _content_key(text: str) -> str:
    """Identity of an observation's BYTES.

    Hashed and not compared by path or by call: the same file reached by two
    spellings is the same bytes and is a repeat, while a file the run WROTE
    between two reads is genuinely new and is not. Only what came back can tell
    those apart, so only what came back is keyed.
    """
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def restated(
    tool: str, content: str, steps: Sequence[Any], cap: int, window: int,
) -> str:
    """"You are looking at this twice", or "" when the step delivered something new.

    THREE CONDITIONS, AND EACH ONE IS A CLAIM THE NOTE MAKES.

    1. BYTE-EQUAL, NOT CONTAINED. Equality of what was delivered, via hash.
       Containment — "this output appears inside an earlier one" — was tried and
       is wrong twice over: `run_python`'s observation is wrapped in an
       `exit_ok=... --- stdout ---` preamble, so a script printing part of a file
       is never a substring of the read that fetched it and the case containment
       was reached for is the case it misses; and a file EDITED down to a prefix
       of itself is contained by its own older copy, so a run verifying a
       truncation it just made would be told nothing had changed at the moment
       something demonstrably had.

    2. NEITHER SIDE WAS CUT. `cap` is the caller's `MAX_OBSERVATION_CHARS`.
       Above it the model was handed a prefix, so a re-read is how it reaches
       the remainder — legitimate, now answerable with `read_file`'s `offset`,
       and never something to call uninformative. Comparing stored observations
       instead of delivered ones is what made the previous version of this
       assert "this run already held every byte of it" about 6,000 characters of
       a 22,126-character file.

    3. THE EARLIER STEP IS STILL IN THE PROMPT. `window` is `_HISTORY_KEEP`.
       Past it the turn is dropped from the prompt and its content is gone —
       the handoff re-derives objective, plan and dead ends, not file contents
       — so fetching those bytes again is the only way to have them. "You
       already read this at step 1" is actionable advice only while step 1 is
       still on the page; said about an evicted turn it points the model at
       something it cannot reach.

    INFORMATION, NEVER A REFUSAL. The step ran and its output is handed back
    whole — a harness that silently deduplicated it would leave the model
    reading an empty result, concluding its request failed, and retrying: one
    step saved and two spent.
    """
    body = str(content or "")
    # AT THE CAP IS INDISTINGUISHABLE FROM CUT, AND A LENGTH CANNOT SETTLE IT.
    #
    # Condition 2 says "neither side was cut" and infers it from a LENGTH. But
    # eighteen `_dispatch` return sites slice their own output to exactly
    # `MAX_OBSERVATION_CHARS` before this function ever sees it, so a
    # demonstrably truncated observation arrives at `len == cap` and reads as
    # complete -- `test_two_observations_that_were_each_cut_are_not_called_
    # complete`, still xfail.
    #
    # TIGHTENING THIS TO `<` WAS TRIED AND IS WRONG, and the proof is in the
    # suite: `test_reaching_past_a_cut_is_not_a_repeat` passes `cap=len(long)`
    # to mean "a cap that FITS these bytes" and requires the note to fire, and
    # the xfail above passes a body sliced to `cap` and requires silence. Same
    # two numbers, opposite answers. **A length is not the signal; the
    # truncation FACT is**, and it is never recorded -- the cut happens in
    # `_dispatch` and the inference happens here, which is this project's
    # dominant defect class. Closing this needs the single-announcer item in
    # `agent_loop`, not a comparison operator. See BUILD_WIRESTAT §6.
    if not (MIN_RESTATEMENT_CHARS <= len(body) <= cap):
        return ""
    if tool in SELF_CAPPING_TOOLS and len(body) == cap:
        return ""
    key = _content_key(body)
    # Only the turns the next prompt will actually carry. `steps` excludes the
    # step being judged and the prompt's window includes it, so the visible
    # prior turns are one fewer than `window`.
    # `[-0:]` IS THE WHOLE LIST, WHICH IS THE OPPOSITE OF WHAT THE GUARD SAYS.
    #
    # This was `[-max(0, window - 1):]`. The `max(0, ...)` was written for
    # `window == 1` -- the prompt carries only the turn being judged -- and at
    # that value it produces `[-0:]`, a slice Python reads as "from the start",
    # so the guard hands back EVERY prior step at exactly the moment none is
    # visible. MEASURED: one prior step and window=1, and the note fires saying
    # step 1 is "still in the HISTORY above" when the prompt carries no prior
    # turn at all. Latent while only `_HISTORY_KEEP` is passed, and one tuning
    # away from pointing a reader at something they cannot see.
    keep = max(0, window - 1)
    visible = list(steps or [])[-keep:] if keep else []
    for s in visible:
        get = _field(s)
        prior = str(get("observation", "") or "")
        prior_tool = str(get("tool", "") or "")
        if (not get("ok", True) or len(prior) > cap
                or (prior_tool in SELF_CAPPING_TOOLS and len(prior) == cap)
                or _content_key(prior) != key):
            continue
        where = int(get("index", 0) or 0)
        prior_tool = prior_tool or "an earlier step"
        return (
            f"ALREADY IN FRONT OF YOU: this {tool} returned, byte for byte, what step "
            f"{where}'s {prior_tool} returned — and step {where} is still in the HISTORY "
            "above. Nothing was refused and the output is real; it is a second copy of "
            "something you already have, so the step bought no information and a third "
            "copy will buy none either."
            + (" If you were after a part of this file you have NOT seen, it was cut: "
               "read_file(path, offset=N) continues past the cut, and re-reading from "
               "the start returns this same prefix."
               if tool == "read_file" else
               " If something is missing, it is not in here — it has to come from "
               "somewhere else.")
        )
    return ""


# ---------------------------------------------------------------------------
# THE FAILURE-TO-RECOVERY MAP
# ---------------------------------------------------------------------------
# WAVE 3 ITEM 8. The ask names five recoveries and one constraint: "table-driven,
# not ad hoc prompt advice."
#
# THE CONSTRAINT IS THE HARD PART, because this project has measured six times
# that telling the model what to do does not work. So a row whose whole content
# is a longer sentence in an error message is the failure mode, not the feature.
# The distinction every row below is held to:
#
#     SUPPLYING A FACT THE HARNESS HOLDS     works
#     ADVISING A STRATEGY                    does not
#
# and the three tiers, best first:
#
#   harness-recovers        the harness performs the recovery; nothing is asked
#   harness-names-the-fact  the harness states a fact it holds AND the exact
#                           call that uses it; the model re-sends
#   prose                   a sentence. Present only where measurement says the
#                           class does not occur, so no code is owed it yet.
#
# NO SECOND TAXONOMY. Every `trigger` below is a value some existing producer
# already computes, named with its producer. `CompletionResult.kind`,
# `ErrorClass`, `EnvironmentUnavailable.details["unmet_requirement"]`,
# `Capability.id` and `check_sign_reversal`'s `verdict` are all pre-existing and
# none of them is redefined here. A list beside the thing it describes is the
# defect class this codebase has paid for at least four times; this is a list of
# POINTERS to those things.
#
# FREQUENCY, MEASURED BEFORE CAPABILITY, which `LOOP.md` says outranks the other
# three gates. Counted over the run-graph corpus BUILDER-W6's sweep rebuilt --
# `run_nodes` where `kind='tool_call'` and `project_id LIKE 'harness-%'`, 85 runs,
# 287 tool calls, 102 of them failed:
#
#     RefusedAsFutile           48   (derivative: this module refusing a repeat
#                                     of one of the failures below)
#     retryable_modified        20   of which 13 are an unsupported call or
#                                    attribute inside a `derive` expression
#     ExecutionFailed           13
#     capability_unavailable    10   ALL TEN a dataset path that does not exist
#     NotApplicableHere          5
#     InvalidArguments           3
#     ProducedNothing            3
#
# Two rows are frequency-justified (13 and 10). Three are not, and say so.


@dataclass(frozen=True)
class RecoveryRow:
    """One error class and what the harness does about it.

    `handler` is None when the recovery is already performed somewhere else;
    `performed_by` then names where, so the row records a fact rather than
    duplicating a mechanism. A row with a handler is consulted by `note`.
    """

    trigger: str            # the value, exactly as its producer computes it
    producer: str           # where that value is computed
    action: str             # the recovery, in the ask's own words
    tier: str               # harness-recovers | harness-names-the-fact | prose
    occurrences: int        # measured, W6's run-graph corpus. -1 = not countable there
    handler: Optional[Any] = None
    performed_by: str = ""


def _rewrite_note(**facts: Any) -> str:
    return transform_rewrite_note(facts.get("ops"))


def _missing_path_note(**facts: Any) -> str:
    # The root travels with the facts; absent, the listing declines.
    return what_is_actually_there(facts.get("path"), str(facts.get("root") or ""))


RECOVERY_MAP: tuple[RecoveryRow, ...] = (
    RecoveryRow(
        trigger="transport",
        producer="llm/client.py CompletionResult.kind, from _CallError.kind",
        action="reroute and retry once, then report the FIRST failure",
        tier="harness-recovers",
        occurrences=-1,          # an llm_call property; not on tool_call nodes
        handler=None,
        performed_by="llm/client.py:695 (BUILDER-W1). False-positive rate 0/12. "
                     "Endpoint quarantine at llm/client.py:1022.",
    ),
    RecoveryRow(
        trigger="retryable_modified/data_transform",
        producer="capabilities.data_transform -> InvalidArguments, raised from "
                 "data_engine._safe_arithmetic's allow-list walk",
        action="rewrite the transform op",
        tier="harness-names-the-fact",
        occurrences=13,
        handler=_rewrite_note,
    ),
    RecoveryRow(
        trigger="capability_unavailable/dataset",
        producer="capabilities.Environment.unmet('dataset'), filled by "
                 "probe_environment's Path(...).exists()",
        action="inspect what the workspace actually holds",
        tier="harness-names-the-fact",
        occurrences=10,
        handler=_missing_path_note,
    ),
    RecoveryRow(
        trigger="not_binary",
        producer="NONE -- agent_loop.py:10006 is a bare string with no classified "
                 "error behind it. That is the finding, not an omission here.",
        action="derive a binary target",
        tier="prose",
        occurrences=0,
        handler=None,
        performed_by="agent_loop.py:10006 already names the correction, and "
                     "`derive` already accepts int(col > x) and col == 'v'. "
                     "SPECULATIVE: zero occurrences in the corpus.",
    ),
    RecoveryRow(
        trigger="not_identified",
        producer="multivariate.check_sign_reversal -> reversal['verdict']",
        action="report confounding, not no-effect",
        tier="harness-recovers",
        occurrences=0,
        handler=None,
        performed_by="multivariate.identification_note builds the block and "
                     "contradicts a no-effect sentence naming the same pair. "
                     "NOT WIRED: zero callers in app/; the seam is written out "
                     "verbatim and RED in tests/"
                     "test_the_identification_verdict_reaches_the_reader.py:354.",
    ),
)

_BY_TRIGGER = {row.trigger: row for row in RECOVERY_MAP}


def note(trigger: str, **facts: Any) -> str:
    """The recovery for `trigger`, as a fact the caller can append. "" if none.

    THE TABLE IS THE DISPATCH, not a document beside one. A caller names the
    classification its producer already computed and gets back either the fact
    or nothing; it never branches on the class itself. Adding a recovery is
    adding a row.
    """
    row = _BY_TRIGGER.get(trigger)
    if row is None or row.handler is None:
        return ""
    try:
        return str(row.handler(**facts) or "")
    except Exception:  # a recovery hint must never replace the real error
        logger.debug("recovery handler for %s failed", trigger, exc_info=True)
        return ""


# --- ROW: capability_unavailable/dataset ------------------------------------

#: How many neighbouring names to print. A directory listing is a fact and a
#: 400-line one is a fact nobody reads; the closest names by spelling come
#: first so the cap cannot hide the file that was meant.
NEIGHBOURS_SHOWN = 12


def what_is_actually_there(given: Optional[str], root: str = "") -> str:
    """The files that ARE at the path that is not -- or "".

    IT NEVER LEAVES THE PROJECT, AND IT FAILS CLOSED. `root` is the
    workspace this run owns. Without one, or for any path resolving
    outside it, this returns "" and names nothing.

    THE DEFECT THIS CLOSES, measured by AGENT 1. `_missing_path_note`
    passed the model's raw string straight in, so a BARE RELATIVE
    FILENAME -- the norm -- listed the PROCESS CWD, which is the backend
    repo root. Executed on `orders.csv` it printed `.env, .env.bak,
    .env.bak-20b, .env.prev-openrouter-rename` and then said "The path to
    send, exactly as written: .env". Those names reached the step record
    and the provider request body, and the advice was wrong as well as
    leaky: 0 of 12 offered names existed inside the project.

    Containment was never breached -- `resolve_in_project` refuses the
    read -- so this is a DISCLOSURE and a correctness defect, not an
    escape. The guard is here rather than at the two call sites for the
    reason the sandbox guard learned the same way: a check a caller can
    forget is a check that gets forgotten, and one of the two callers
    already joined the root while the other did not.

    MEASURED, BUILD_EVAL Finding 4: the `recover` shape scored 0 of 18 -- every
    model, every domain, every attempt, and the only shape in that sweep with
    ZERO spread between the strongest and weakest model. The question named a
    file one token different from the run's own attached dataset;
    `probe_environment` reported "dataset path does not exist: <the missing
    one>" and named nothing that was present. The strong model quit honestly in
    one step, the weak one repeated the byte-identical call until this module's
    futility guard stopped it, and all ten `capability_unavailable` failures in
    the corpus are this.

    THE PRECEDENT, AND IT IS THIS REPOSITORY'S OWN. `agent_loop.py:5645-5670`
    records the identical defect being closed for the `run_python` lane:
    "three steps for a fact the harness had in `_written` the whole time ...
    the side that wrote the file is the only one that knows where it went, so
    telling the caller is its job, not the model's to infer." Same sentence,
    different lane. Here the harness holds a directory listing.

    IT NAMES, IT DOES NOT SUBSTITUTE. No file is opened in place of the one
    asked for. This module's header says why, about its own refusals, and the
    argument does not stop applying because the fix is mine: a harness that
    silently redirected a read would leave the next turn planned on a false
    picture of what the workspace contains.

    THE SPELLING IS THE CALLER'S. Candidates are built by swapping the basename
    of the path as it was PASSED, so an absolute argument gets absolute
    candidates and a relative one gets relative -- and both are accepted by
    `workspace_tools.resolve_in_project`, which admits an absolute path that is
    already inside the project. A candidate the caller cannot send verbatim is
    not a recovery.
    """
    import difflib
    import os

    path = str(given or "").strip()
    if not path:
        return ""
    # THE LEAK IS THE RELATIVE PATH, and that is exactly what is refused.
    # `orders.csv` has no directory, so the walk below starts at `.` -- the
    # PROCESS CWD, the backend repo root -- and lists `.env` and its backups.
    # An ABSOLUTE path is a location its caller already resolved (the
    # capability lane hands over a path it built), so it is listed as before.
    base = str(root or "").strip()
    target = Path(path)
    if not base and not target.is_absolute():
        return ""
    try:
        base_real = Path(base).resolve() if base else None
        target_real = (target if target.is_absolute()
                       else (base_real / target)).resolve()
        if base_real is not None:
            # With a root, never leave it, however many ancestors are missing.
            target_real.relative_to(base_real)
    except (OSError, ValueError):
        return ""
    directory, wanted = os.path.dirname(path), os.path.basename(path)
    try:
        # The first ancestor that exists. A wrong directory and a wrong file
        # name are the same mistake to a caller and want the same answer.
        #
        # WALK THE RESOLVED PATH, NOT THE RAW ONE. The guard above proved
        # `target_real` is inside the project; walking `Path(path).parent`
        # instead sends a bare filename to `.` -- the PROCESS CWD -- which is
        # exactly the leak the guard was added for. Proving the path and then
        # listing a different one is the two-places defect in one function.
        probe = target_real.parent
        stop = base_real.parent if base_real is not None else None
        while not probe.exists() and probe != probe.parent and probe != stop:
            probe = probe.parent
        if base_real is not None and base_real not in (probe, *probe.parents):
            return ""
        if not probe.is_dir():
            return ""
        names = sorted(p.name for p in probe.iterdir() if p.is_file())
    except OSError:
        return ""
    same_dir = probe == Path(path).parent
    if not names:
        return (f"NOTHING IS THERE: {probe} holds no files at all, so no spelling "
                f"of {wanted!r} will find anything. The file has to be written or "
                "attached before it can be read.")

    close = difflib.get_close_matches(wanted, names, n=3, cutoff=0.5)
    shown = close + [n for n in names if n not in close]
    more = len(shown) - NEIGHBOURS_SHOWN
    shown = shown[:NEIGHBOURS_SHOWN]

    lines = [
        "WHAT IS ACTUALLY THERE (the harness looked; this is a listing, not a guess): "
        f"{probe} holds {len(names)} file(s): " + ", ".join(shown)
        + (f", and {more} more." if more > 0 else ".")
    ]
    if same_dir:
        pick = close[0] if close else shown[0]
        # NOT `!r`. A Windows path through `repr` comes out with every separator
        # doubled -- `'C:\\Users\\...'` -- and a caller copying that verbatim
        # sends a path that is not the one on disk. Caught by execution: the
        # test asserting the exact call appears in the message failed on it.
        lines.append(
            "Re-send the same call with one of those names in place of "
            f"{wanted!r}. The path to send, exactly as written:\n    "
            + os.path.join(directory, pick)
            + "\nNothing was opened on your behalf."
        )
    else:
        lines.append(
            f"The directory {directory!r} does not exist either; the listing above is "
            f"its nearest existing ancestor. Re-send with a path under {probe}."
        )
    return "\n".join(lines)


# --- ROW: retryable_modified/data_transform ---------------------------------

#: Unsupported ways of spelling a duration, and the multiplier that says the
#: same thing in the operators `derive` accepts.
#:
#: WHY A MULTIPLIER IS THE WHOLE ANSWER. `data_engine._as_days` reads a date
#: column as FLOAT DAYS SINCE AN EPOCH -- a convention chosen in that function
#: for a measured reason (a real 275-row file reported a 15.47-day mean as
#: 1,336,215,272,727.27 before it existed). So the subtraction the model already
#: wrote is correct and complete; only the unit is wrong, and the unit is a fact
#: about THIS HARNESS that no model could infer from the schema. That is the
#: line between supplying a fact and advising a strategy.
_DAYS_PER = {
    "total_seconds": 86400.0,
    "days": 1.0,
    "timedelta64[s]": 86400.0, "timedelta64[m]": 1440.0,
    "timedelta64[h]": 24.0, "timedelta64[D]": 1.0,
}

#: Calls whose whole job is a conversion `derive` has already done.
#: `to_datetime` and friends are redundant because `_as_days` parses the column;
#: `int`/`float` around arithmetic is redundant because the result is already
#: numeric. Dropped, not translated -- there is nothing to translate them into.
_REDUNDANT_CALLS = {"to_datetime", "to_timestamp", "to_date", "float", "int", "astype"}


def _scaled(value: "ast.AST", factor: float) -> "ast.AST":
    """`value` in days, expressed in the unit `factor` counts per day."""
    if factor == 1.0:
        return value
    return ast.BinOp(left=value, op=ast.Mult(), right=ast.Constant(value=factor))


class _Rewriter(ast.NodeTransformer):
    """Unsupported spellings -> the same quantity in `derive`'s own operators."""

    def visit_Call(self, node):  # noqa: N802
        # THE RECEIVER IS VISITED BY HAND, and `generic_visit` deliberately is
        # not called first. `generic_visit` descends into `node.func`, where
        # `visit_Attribute` sees `.total_seconds` and rewrites it to a BinOp --
        # leaving a Call whose callee is `(a - b) * 86400.0`, which unparses to
        # `((a - b) * 86400.0)()` and is refused by the allow-list below. The
        # rewrite then silently produced nothing on the single most common
        # failing expression in the corpus. Caught by execution, not by reading.
        func = node.func
        # int(col > x) is the ONE call shape derive admits. Leave it alone.
        if (isinstance(func, ast.Name) and func.id == "int"
                and len(node.args) == 1 and isinstance(node.args[0], ast.Compare)):
            node.args = [self.visit(node.args[0])]
            return node
        if isinstance(func, ast.Attribute):
            inner = self.visit(func.value)
            unit = _DAYS_PER.get(func.attr)
            if unit is not None and not node.args:
                return _scaled(inner, unit)
            if func.attr == "astype" and len(node.args) == 1:
                arg = node.args[0]
                key = arg.value if isinstance(arg, ast.Constant) else getattr(arg, "id", "")
                unit = _DAYS_PER.get(str(key))
                if unit is not None:
                    return _scaled(inner, unit)
                return inner                # .astype(int) / .astype(float)
            if func.attr in _REDUNDANT_CALLS and len(node.args) == 1:
                return self.visit(node.args[0])   # pd.to_datetime(col)
            func.value = inner
            node.args = [self.visit(a) for a in node.args]
            return node
        if isinstance(func, ast.Name) and func.id in _REDUNDANT_CALLS and len(node.args) == 1:
            return self.visit(node.args[0])       # to_timestamp(col)
        return self.generic_visit(node)

    def visit_Attribute(self, node):  # noqa: N802
        node = self.generic_visit(node)
        unit = _DAYS_PER.get(node.attr)
        if unit is not None:
            return _scaled(node.value, unit)
        if node.attr == "dt":
            return node.value               # col.dt.days -> col
        return node


def rewrite_derive_expression(expression: Any) -> str:
    """The same expression in operators `derive` accepts, or "".

    FAILS CLOSED, and that is the refusal this row carries. The rewrite is
    re-parsed and walked against `derive`'s OWN allow-list -- `_ARITH_OPS` and
    `_COMPARE_OPS` are imported from `data_engine` rather than restated, because
    a second copy of an operator table is how the enumerations in this codebase
    start disagreeing. Anything that does not come out inside that grammar
    produces nothing at all and the original error stands unchanged.

    It never RUNS the rewrite. Column names are not checked (there is no frame
    here), so this claims only "this is the same expression in the grammar
    `derive` reads" -- never "this will succeed".
    """
    from app.engines.data_engine import _ARITH_OPS, _COMPARE_OPS

    text = str(expression or "").strip()
    if not text:
        return ""
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return ""
    try:
        out = ast.fix_missing_locations(_Rewriter().visit(tree))
        rewritten = ast.unparse(out).strip()
    except Exception:
        return ""
    if rewritten == text:
        return ""

    def admitted(node) -> bool:
        if isinstance(node, ast.Expression):
            return admitted(node.body)
        if isinstance(node, ast.BinOp):
            return (type(node.op) in _ARITH_OPS
                    and admitted(node.left) and admitted(node.right))
        if isinstance(node, ast.UnaryOp):
            return isinstance(node.op, (ast.UAdd, ast.USub)) and admitted(node.operand)
        if isinstance(node, ast.Compare):
            return (len(node.ops) == 1 and type(node.ops[0]) in _COMPARE_OPS
                    and admitted(node.left)
                    and isinstance(node.comparators[0], (ast.Name, ast.Constant)))
        if isinstance(node, ast.Call):
            return (isinstance(node.func, ast.Name) and node.func.id == "int"
                    and len(node.args) == 1 and isinstance(node.args[0], ast.Compare)
                    and not node.keywords and admitted(node.args[0]))
        if isinstance(node, ast.Constant):
            return isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
        return isinstance(node, ast.Name)

    try:
        return rewritten if admitted(ast.parse(rewritten, mode="eval")) else ""
    except SyntaxError:  # pragma: no cover - unparse produced something unparseable
        return ""


def transform_rewrite_note(ops: Any) -> str:
    """Every `derive` in this op list that can be said in `derive`'s grammar.

    Reads the OP LIST, not the error message. `TransformError` for an
    unsupported node does not quote the expression it refused
    (`data_engine.py:550`), so recovering it from the text is impossible -- and
    the op list is right there in the arguments the caller already passed.
    """
    lines: list[str] = []
    for op in (ops if isinstance(ops, (list, tuple)) else ()):
        if not isinstance(op, dict) or str(op.get("op") or "") != "derive":
            continue
        fixed = rewrite_derive_expression(op.get("expression"))
        if fixed:
            lines.append(
                f"  {str(op.get('expression')).strip()!r}"
                f"  ->  {{'op':'derive','name':{str(op.get('name') or 'value')!r},"
                f"'expression':{fixed!r}}}"
            )
    if not lines:
        return ""
    return (
        "THE SAME MEASUREMENT IN THE OPERATORS `derive` ACCEPTS (the harness "
        "rewrote it; it did NOT run it):\n" + "\n".join(lines)
        + "\nSubtracting two date columns here yields FLOAT DAYS -- that is what "
        "this harness does to a date column before any arithmetic, so the "
        "multipliers above are the unit conversion and nothing else was changed. "
        "Re-send the whole op list with those expressions."
    )


# ---------------------------------------------------------------------------
# PERSISTENT RECOVERY: THE REFUSAL STANDS, AND IT NAMES SOMEWHERE ELSE TO GO
# ---------------------------------------------------------------------------
# THE ASK. "Labrynn blocks futile retries too early for work-for-hours mode.
# Failure should trigger an option search, not a dead-end refusal." So this is
# a public recovery contract, not a retune or a caller-selectable mode.
#
# WHY IT IS NOT "RAISE THE THRESHOLD". Re-derived over the 261 recorded steps
# of the 37 run artifacts in this tree (5 `scripts/blade/blade_*_run.json` +
# 32 `scripts/benchmarks/*_run.json`), working tree at 7f9f5f6:
#
#     threshold 2 (shipped)   19 refusals   0 successes destroyed
#     threshold 3             18 refusals   0 successes destroyed
#     circling branch off     11 refusals   0 successes destroyed
#
# Moving 2 -> 3 changes exactly ONE step in 261 (`dabstep_19` step 5). The
# constant is nearly inert in both directions, so retuning it is not a lever;
# the RESPONSE is the only thing left to change.
#
# TWO CORRECTIONS TO THE COMMENT ON `CIRCLING_SHAPES_BEFORE_REFUSAL`, because
# Standing Order 2 applies to it and it was executed rather than read:
#
#   - "destroys ZERO successes" REPRODUCES exactly, at every threshold from 1
#     to 99, on both corpora. 0 of 261. That half is true and it is the half
#     the design rests on.
#   - "refuses 13 doomed tool executions" and "at 3 it refuses nothing" DO NOT
#     reproduce. The circling branch uniquely refuses 8 at threshold 2 and 7 at
#     3. The 65-step corpus those numbers were taken on is not in this tree:
#     `scripts/blade/` holds 5 artifacts and 56 steps, `crofoot` and
#     `teachingratings` survive only as evidence files that record successful
#     items with no arguments and no error class, and the constant's own commit
#     (035be6d) tracks no BLADE artifact at all.
#
# WHY THE REFUSAL IS KEPT IN BOTH MODES. A doomed retry is not persistence, it
# is a loop, and "persistence mode means do not refuse" would reinstate the
# measured failure the refusal exists to prevent. What changes is that the
# refusal of THAT TOOL WITH THAT SHAPE arrives with a list of what else there
# is, and that stopping requires the list to be empty.
#
# THE ENUMERATION IS HARNESS-COMPUTED, NEVER MODEL-PROPOSED. Measured seven
# times in this codebase: advice loses. Every option below is derived from
# something the harness already holds and audits -- `Capability.avoid_when`
# (which `tests/test_engine_discovery.py` requires to name a registered
# capability id), `Capability.replay.tool` (the loop tool name that promotes
# into it), `Capability.input_schema`, the directory listing, and the files
# this run itself wrote.
#
# WHICH OF THE SIX KINDS IN THE ASK ARE COMPUTABLE, stated rather than fudged:
#
#     adjacent tools        YES  -- `avoid_when` + `replay.tool`; 18 of the 19
#                                   loop tools in the registry name one
#     schema rewrites       YES  -- `transform_rewrite_note` (already here) and
#                                   the capability's own required properties
#     file-path variants    YES  -- `what_is_actually_there` (already here),
#                                   gated on the named path being ABSENT
#     derived-data route    YES, NARROWLY -- the files this run itself produced
#                                   that the failing call did not name
#     fallback engine       NO   -- there is no registry field that names one.
#                                   `avoid_when` is the only declared
#                                   alternative-naming field in the system and
#                                   enumerating it produces "adjacent tools".
#                                   A second list off one source is the
#                                   duplicate-table defect this codebase has
#                                   paid for four times. Declined.
#     ask-user              NO   -- not an option, a TERMINAL STATE. It is what
#                                   is left when the four above are empty.
#                                   Enumerating it would make the option set
#                                   never empty and the give-up gate
#                                   unreachable, which is the opposite of what
#                                   was asked for.
#
# MEASURED BEFORE BUILDING, at the 19 moments the recorded corpus actually
# refused: 19/19 had at least one computable option, 17/19 had an adjacent tool
# that run had not yet tried, 10/19 named a path that is not on disk, 8/19 had
# produced a file the failing call did not name, and 0/19 had a derive
# expression this module can rewrite. The planner has something to enumerate;
# the rewrite row does not fire on this corpus and says so.

#: Options printed into the failure message. The FULL set always reaches
#: `Recovery.options` and the exhaustion ledger -- this caps only what is
#: spent on the observation, where `observation_cap` is 7,040 tokens at the
#: default 32k window and every byte displaces real content.
MAX_OPTIONS_IN_NOTE = 4

#: Longest single option line reproduced in the note. `what_is_actually_there`
#: returns a directory listing that can be several hundred bytes on a wide
#: workspace, and a refusal that spends a fifth of the observation budget on
#: one option is not a recovery.
MAX_OPTION_CHARS = 320

#: Argument names that carry a workspace path, as `agent_loop.REQUIRED_ARGS`
#: and `replay.arg_map` spell them. Listed here because this module cannot
#: import the loop that imports it.
_PATH_ARGS = ("path", "dataset_path", "file_path", "output_path")


def _literal(value: Any) -> str:
    """A value spelled the way the caller must send it.

    NOT `repr`. A Windows path through `repr` comes out with every separator
    doubled and a caller copying it verbatim sends a path that is not the one
    on disk -- the identical defect `what_is_actually_there` records having
    been caught by execution, one screen up.
    """
    return "'" + value + "'" if isinstance(value, str) else repr(value)


def _capabilities():
    """The registry, or () if it cannot be read.

    Imported at call time, matching `rewrite_derive_expression` below: an
    option search that cannot read the registry must degrade to "no options I
    can name", never take a module down.
    """
    try:
        from app.engines.capabilities import REGISTRY

        return REGISTRY.list()
    except Exception:  # pragma: no cover - a registry that will not import
        logger.debug("capability registry unreadable", exc_info=True)
        return ()


def _call(cap: Any, args: Any) -> str:
    """The exact call to send for `cap`, filled from the arguments in hand.

    THE TIER THIS MODULE ALREADY DEFINES. `RECOVERY_MAP`'s own scale puts
    "harness states a fact it holds AND the exact call that uses it" above
    prose, so an alternative arriving as a bare tool name is the weaker thing
    on this module's own terms. `replay.arg_map` is agent-argument ->
    capability-argument, so it is inverted here to get back to the names the
    model actually sends.
    """
    tool = cap.replay.tool
    inverse = {v: k for k, v in (cap.replay.arg_map or {}).items()}
    needed = [inverse.get(p, p) for p in (cap.input_schema.get("required") or ())]
    have = meaningful_args(args) if isinstance(args, dict) else {}
    missing = [n for n in needed if n not in have]
    if needed and not missing:
        inner = ", ".join(n + "=" + _literal(have[n]) for n in needed)
        return tool + "(" + inner + ")"
    if missing:
        return tool + " -- needs " + ", ".join(missing) + ", which the failed call did not carry"
    return tool


def _adjacent_tools(tool: str, args: Any, history: Sequence[Attempt]) -> list[str]:
    """The tools this tool's OWN REGISTRATION names as the alternative.

    `avoid_when` is declaration (7) on `Capability`, and the engine-discovery
    audit already refuses a registration whose `avoid_when` does not contain a
    registered capability id or the word "never" -- so this reads a
    declaration kept true by a test, not a table this module invented. 18 of
    the 19 loop tools in the registry name at least one alternative that has a
    loop tool name of its own.

    AN ALTERNATIVE THAT HAS ALREADY FAILED NON-TRANSIENTLY IN THIS RUN IS NOT
    OFFERED, because offering it is how an option search becomes the loop it
    was built to end.
    """
    import re as _re

    caps = _capabilities()
    mine = next((c for c in caps if c.replay.tool == tool), None)
    if mine is None:
        return []
    spent = {a.tool for a in history
             if a.kind is not None and a.kind is not ErrorClass.RETRYABLE_TRANSIENT}
    out: list[str] = []
    for cap in caps:
        if cap.id == mine.id or not cap.replay.tool or cap.replay.tool in spent:
            continue
        if _re.search(r"\b" + _re.escape(cap.id) + r"\b", mine.avoid_when or ""):
            out.append("ANOTHER TOOL, named by this one's own registration: "
                       + _call(cap, args))
    return out


def _schema_rewrites(tool: str, args: Any) -> list[str]:
    """The same call said in a shape the schema accepts.

    Two routes and both are facts. The derive rewriter is already in this
    module and already fails closed against `data_engine`'s own operator
    allow-list; the second reads the capability's declared required
    properties, which is where "you did not send a required argument" comes
    from without asking anybody.
    """
    out: list[str] = []
    if not isinstance(args, dict):
        return out
    rewrite = transform_rewrite_note(args.get("ops"))
    if rewrite:
        out.append(rewrite)
    cap = next((c for c in _capabilities() if c.replay.tool == tool), None)
    if cap is None:
        return out
    inverse = {v: k for k, v in (cap.replay.arg_map or {}).items()}
    required = {inverse.get(p, p) for p in (cap.input_schema.get("required") or ())}
    missing = sorted(required - set(meaningful_args(args)))
    if missing:
        out.append("SCHEMA: " + tool + " again carrying the required argument(s) it "
                   "left out -- " + ", ".join(missing))
    return out


def _path_variants(args: Any, root: str) -> list[str]:
    """What is on disk where the failed call pointed, when nothing is.

    GATED ON ABSENCE, AND THAT GATE IS THE MEASUREMENT.
    `what_is_actually_there` lists neighbours whenever the PARENT directory
    exists and never checks the file itself, so calling it unguarded reports a
    path variant for every call that carries any path at all -- 18 of the 19
    recorded refusal moments instead of the true 10.
    """
    import os

    if not isinstance(args, dict):
        return []
    for key in _PATH_ARGS:
        value = args.get(key)
        if not isinstance(value, str) or not value:
            continue
        full = os.path.join(root, value) if root else value
        if os.path.exists(full):
            continue
        listing = what_is_actually_there(full, root)
        if listing:
            return ["A DIFFERENT FILE: " + listing]
    return []


def _derived_route(args: Any, steps: Sequence[Any]) -> list[str]:
    """Files THIS RUN wrote that the failing call did not name.

    The narrow half of the ask's "derived-data route", and the only half that
    is a fact rather than a strategy: the loop records `produced` on every
    step, so the harness knows what the run derived and the failed call's own
    arguments say which of them it ignored. 8 of the 19 recorded refusal
    moments have at least one.

    THE WIDER READING IS NOT A FIFTH KIND. "Prefer a route that grounds" is
    already answered by `Capability.evidence` and `.grounds`, and that belongs
    to ranking the list above rather than to another entry in it.
    """
    if not isinstance(args, dict):
        return []
    named = {v for v in args.values() if isinstance(v, str)}
    made: list[str] = []
    for s in steps or []:
        for produced in (_field(s)("produced", None) or ()):
            name = str(produced)
            if name and name not in named and name not in made:
                made.append(name)
    if not made:
        return []
    return ["ALREADY ON DISK, written by this run and not named by the failed call: "
            + ", ".join(made[:6])]


def next_options(
    tool: str,
    args: Any,
    history: Sequence[Attempt],
    *,
    steps: Sequence[Any] = (),
    root: str = "",
) -> tuple:
    """Everything the harness can offer instead of the call it just refused.

    Deterministic, ordered, and COMPLETE -- the note truncates, this does not,
    because the give-up gate asks whether this is empty and a truncated set
    would authorise a stop the untruncated one forbids.
    """
    return tuple(
        _adjacent_tools(tool, args, history)
        + _schema_rewrites(tool, args)
        + _path_variants(args, root)
        + _derived_route(args, steps)
    )


def exhaustion(
    tool: str,
    args: Any,
    history: Sequence[Attempt],
    *,
    steps: Sequence[Any] = (),
    root: str = "",
) -> Any:
    """The give-up ledger: what was attempted, why it closed, what is left.

    `moonshot.Exhaustion` AND `moonshot.DeadEnd`, REUSED WHOLE rather than
    restated. That module already answered this exact question for the
    moonshot engine -- "every field is EVIDENCE, not a verdict, and a bare
    boolean would make the refusal unactionable" -- and a second vocabulary
    for one idea is the defect this codebase keeps paying for. The mapping:

        attempted tools          DeadEnd.what   (the call, by fingerprint)
        why each one closed      DeadEnd.why    (its error class and what it
                                                 said; `informative` already
                                                 counts a reasonless one apart)
        remaining options        Exhaustion.untried
        why none apply           Exhaustion.because / .unreadable

    THE ONE PROPERTY DELIBERATELY NOT REUSED IS `engaged`, and that is not an
    oversight. `engaged` additionally requires `informative`, which is
    `MIN_DEAD_ENDS = 3` avenues closed WITH a stated reason -- a floor on
    creative informativeness, measured in that module for the question "is
    this record rich enough to reason unconventionally from". Read here as the
    give-up gate, it would forbid stopping a run that has NO OPTIONS LEFT and
    only two dead ends, which is precisely the budget burn `Response.REFUSE`
    was measured to prevent. The gate is `exhausted` below. `untried` vetoes
    first and alone inside `engaged` too, so this uses the field in the sense
    its own docstring gives it.
    """
    from app.engines.moonshot import DeadEnd, Exhaustion

    try:
        left = next_options(tool, args, history, steps=steps, root=root)
    except Exception as e:  # pragma: no cover - an unreadable registry
        # UNREADABLE, NOT EMPTY, and `moonshot` draws the same distinction for
        # the same reason: an option set nobody could compute and an option
        # set with nothing in it are opposite facts, and reporting the first
        # as the second would authorise a stop on an import error.
        logger.debug("option search failed for %s", tool, exc_info=True)
        return Exhaustion(unreadable=str(e))

    seen = set()
    ends = []
    for a in history:
        key = (a.tool, a.fingerprint)
        if key in seen:
            continue
        seen.add(key)
        ends.append(DeadEnd(
            what=a.tool + " (shape " + a.fingerprint + ", step " + str(a.step) + ")",
            why=((a.kind.value + ": " if a.kind else "") + a.detail.strip()[:160]),
            kind="tool_call",
        ))
    return Exhaustion(dead_ends=tuple(ends), untried=left)


def exhausted(ledger: Any) -> bool:
    """May this run be given up?

    Only when the option set is empty AND it was computable at all. Two
    conditions rather than one, because an unreadable registry produces an
    empty `untried` for a reason that is not exhaustion.
    """
    return not getattr(ledger, "untried", ()) and not getattr(ledger, "unreadable", "")


def _options_note(ledger: Any) -> str:
    """The option set, or the itemised emptiness that permits giving up."""
    left = tuple(getattr(ledger, "untried", ()) or ())
    if not left:
        attempted = ", ".join(
            d.what for d in (getattr(ledger, "dead_ends", ()) or ())
        )[:MAX_OPTION_CHARS]
        return (
            "NOTHING ELSE IS LEFT, and the harness looked rather than guessed: no "
            "other tool's registration names an alternative this run has not "
            "already failed, the schema admits no rewrite of this call, the file "
            "it names is where it should be, and no file this run wrote answers "
            "it.\nAttempted: " + (attempted or "nothing recorded") + ".\n"
            "Why this is the end: "
            + (getattr(ledger, "because", "") or "no options remain") + ".\n"
            "This is the point to say what is missing and ask, rather than to "
            "keep going."
        )
    shown = [o if len(o) <= MAX_OPTION_CHARS else o[:MAX_OPTION_CHARS - 1] + "…"
             for o in left[:MAX_OPTIONS_IN_NOTE]]
    more = len(left) - len(shown)
    body = "\n".join("  " + str(i) + ". " + o for i, o in enumerate(shown, 1))
    return (
        "STILL OPEN -- " + str(len(left)) + " route(s) the harness enumerated from "
        "the capability registry, the input schemas and the workspace listing. None "
        "of this was proposed by a model:\n" + body
        + ("\n  (+" + str(more) + " more on the record)" if more > 0 else "")
    )
