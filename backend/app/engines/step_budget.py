"""How many steps a run gets, decided by what it is doing with them.

MEASURED, DABstep dev split. Four of ten tasks ended at exactly 25 steps with
no answer — 1273, 1305, 1871, 2697 — and a fixed ceiling cannot tell those two
situations apart:

    a run three steps from an answer, cut off
    a run that has learned nothing since step 9 and is rewriting the same
      failing script

Both hit 25 and both report `max_steps`. One needed more room and the other
needed to stop and say so. A constant answers neither.

WHAT COUNTS AS PROGRESS, AND WHY IT IS NOT "A STEP SUCCEEDED"
------------------------------------------------------------
A step that runs without raising is not progress: a script that prints a number
the harness cannot certify has moved nothing. What this reads instead is what
the run has to SHOW, from the structures it already keeps — no new bookkeeping,
because a second record of what happened is the one that drifts:

    grounded evidence   items in the ledger. The harness measured something.
    known columns       nodes in the dependency graph. The data got less opaque.
    hypotheses          registered claims. The question got sharper.
    adjudications       verdicts reached. A claim was settled either way.

A REFUTED hypothesis is progress. This is the point of counting verdicts rather
than successes: a run that proves its idea wrong has learned exactly as much as
one that proves it right, and a budget that only rewarded confirmation would
pay for optimism.

THE ASYMMETRY IS DELIBERATE
---------------------------
Extending is cheap and cutting is dangerous: a run cut short has nothing, while
a run given ten more steps has spent ten more steps. So the two rules are not
mirror images.

    EXTEND   on any progress in the recent window, up to a hard ceiling.
    CUT      only on BOTH no progress at all AND repeated failure — the
             recovery engine's own record of a run circling. Either alone is
             not enough: a run can think quietly for several steps, and a run
             can fail repeatedly while still learning from each failure.

And a cut never ends the run where it stands. It leaves `_MIN_REMAINING` steps,
because a run told to stop still has to write up what it found, and taking that
away converts a partial result into nothing.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional, Sequence

logger = logging.getLogger(__name__)

#: Steps added when a run is making progress near its ceiling. A window rather
#: than a doubling: the question "is this still going somewhere" should be
#: asked again soon, not answered once for the rest of the run.
EXTEND_BY = 10

#: The ceiling no extension passes, whatever the run is doing. Not a judgement
#: about analysis — a bound on cost, so a productive-looking loop cannot bill
#: forever.
HARD_CEILING = 80

#: How far back to look for progress. Long enough that a run may plan, read a
#: document and think without being called stuck; short enough that a genuinely
#: stuck run is noticed while it still has budget to say so.
WINDOW = 8

#: Failures within the window before a run counts as circling. Two is a
#: coincidence; the recovery engine already escalates at that point.
CIRCLING_FAILURES = 3

#: Steps a cut always leaves. A run told to stop must still be able to write up
#: what it established — cutting to zero turns a partial result into nothing,
#: which is the outcome `_finish_partial` exists to prevent.
_MIN_REMAINING = 3


@dataclass(frozen=True)
class Progress:
    """What a run has to show, at one moment.

    EVERY FIELD IS KEYED BY IDENTITY, and that is the whole design. The first
    version counted evidence-ledger items, which grow by one on every grounded
    step — so a run that profiled the same file over and over looked like it was
    learning and extended its ceiling forever. Re-measuring something is not
    progress, and a budget that cannot tell the difference pays for repetition.

    A graph node, a registered hypothesis and an adjudication are all
    deduplicated by the structure that holds them: doing the same work twice
    leaves these numbers where they were, which is the truth about it.
    """

    columns: int = 0        # nodes in the dependency graph
    relations: int = 0      # measured edges between them
    hypotheses: int = 0     # claims registered
    adjudicated: int = 0    # claims settled, either way
    #: DISTINCT grounded evidence — the same rule as the rest, applied to the
    #: ledger. MEASURED, DABstep 1273: the run spent all 25 of its steps in
    #: `run_python` and called no grounding tool, so every field above stayed at
    #: zero for the whole run. It was never extended (no progress) and never cut
    #: (fewer than three failures): the engine was structurally blind to the one
    #: task shape it was built for. A cross-checked result block IS new evidence
    #: — the harness re-derived it from the raw file in a channel that never saw
    #: the claim — and counting those makes such a run legible without counting
    #: the model's own output. Keyed on (kind, content), so five profiles of the
    #: same file are one item: measured, 5 grounded adds, 1 distinct content.
    evidence: int = 0

    @property
    def total(self) -> int:
        return (self.columns + self.relations + self.hypotheses
                + self.adjudicated + self.evidence)

    def gained_over(self, earlier: "Progress") -> int:
        """How much was learned since `earlier`. Never negative."""
        return max(0, self.total - earlier.total)


def _testable(registered: Any) -> int:
    """Registered claims that NAME SOMETHING MEASURABLE.

    `record_hypothesis` keys on `feature or f"h{len(registered)+1}"`, so a call
    that names no feature mints a fresh key every time. Counting those made
    progress free: two calls to a tool that measures nothing, with the ceiling
    about to bind, bought an extension — and because the baseline resets on
    every change, one more call bought the next one. It could also reverse a
    cut.

    A hypothesis that names no feature cannot be tested, and an untestable claim
    is not a sharper question. Counted here rather than fixed in
    `record_hypothesis`, because the loose key is that tool's own business and
    the budget should not be the reason it changes.
    """
    try:
        return sum(1 for r in registered.values()
                   if isinstance(r, dict) and str(r.get("feature") or "").strip())
    except Exception:  # pragma: no cover - an exotic container
        return 0


def snapshot(loop: Any) -> Progress:
    """Read the run's progress off the structures it already maintains.

    Defensive throughout: a budget decision must never be the thing that ends a
    run, so a structure that is missing or unreadable counts as zero rather
    than raising.
    """
    def size(value: Any) -> int:
        try:
            return len(value) if value is not None else 0
        except Exception:  # pragma: no cover - an exotic container
            return 0

    def grounded(ledger: Any) -> int:
        """Distinct grounded evidence, keyed by what it says.

        `GROUNDING_KINDS` is READ from the engine that owns it rather than
        listed here — a second copy of that set is the one that drifts when a
        kind is added, and it would drift silently, because a budget that
        undercounts simply declines to extend.
        """
        try:
            from app.engines.antihallucination import GROUNDING_KINDS

            return len({(e.kind, e.content) for e in ledger.items
                        if e.kind in GROUNDING_KINDS})
        except Exception:  # pragma: no cover - a ledger that will not be read
            return 0

    graphs = getattr(loop, "graphs", None)
    dependency = getattr(graphs, "dependency", None) if graphs else None
    graph = getattr(dependency, "graph", None)
    ledger = getattr(loop, "ledger", None)
    return Progress(
        columns=size(getattr(graph, "nodes", None)),
        relations=size(getattr(graph, "edges", None)),
        hypotheses=_testable(getattr(loop, "registered", None)),
        adjudicated=size(getattr(loop, "adjudications", None)),
        evidence=grounded(ledger) if ledger is not None else 0,
    )


@dataclass(frozen=True)
class Decision:
    """What the ceiling should be, and why."""

    cap: int
    reason: str = ""
    changed: bool = False
    #: A DEADLOCK THAT IS NOT CIRCLING, and the ceiling stays where it is.
    #:
    #: MEASURED, DABstep 1273: 25 steps, two failures, and `evidence.labrynn`
    #: written as `{"items": []}` with zero graph nodes. The run was not failing
    #: — its scripts ran, printed numbers, and none of it was admissible — so
    #: the cut rule (which needs repeated failure) never fired, and the extend
    #: rule (which needs progress) never fired either. Twenty-five steps of
    #: nothing, and no rule in this engine had anything to say about it.
    #:
    #: Cutting would be the wrong answer: the run is not wasting steps on a
    #: loop, it is working in a way the harness cannot certify, and taking its
    #: budget away does not teach it that. What it needs is to be TOLD, once,
    #: with the untried paths attached — which is exactly the deadlock note.
    nudge: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"cap": self.cap, "reason": self.reason, "changed": self.changed,
                "nudge": self.nudge}


def _recent_failures(steps: Sequence[Any], window: int) -> int:
    recent = list(steps)[-window:]
    out = 0
    for step in recent:
        ok = step.get("ok", True) if isinstance(step, dict) else getattr(step, "ok", True)
        if not ok:
            out += 1
    return out


def reconsider(
    *,
    cap: int,
    step_index: int,
    steps: Sequence[Any],
    now: Progress,
    window_start: Progress,
    since_change: Optional[Progress] = None,
    last_nudge: int = 0,
    hard_ceiling: int = HARD_CEILING,
) -> Decision:
    """Should this run get more steps, fewer, the same — or a word?

    Called after each step. `window_start` is the progress snapshot from
    `WINDOW` steps ago — the caller keeps it, because this function holds no
    state and a budget engine with memory of its own is another thing to get
    out of sync with the run.

    `last_nudge` is the step a deadlock was last pointed out at, for the same
    reason: the caller owns it. A note repeated every step is a note nobody
    reads, and the per-step grounding note this escalates from is already being
    ignored — repeating it faster is not the fix.
    """
    gained = now.gained_over(window_start)
    # For EXTENDING: what has been learned since the ceiling last moved. Falls
    # back to the window when the cap has never changed, which is the same
    # question on a run's first extension.
    gained_since_change = now.gained_over(since_change or window_start)
    failures = _recent_failures(steps, WINDOW)
    remaining = cap - step_index

    # CUT: nothing learned in the window AND the run is failing repeatedly.
    # Both, because either alone is normal — a run may think quietly for
    # several steps, and a run may fail repeatedly while learning from each
    # failure.
    if gained == 0 and failures >= CIRCLING_FAILURES and remaining > _MIN_REMAINING:
        return Decision(
            cap=step_index + _MIN_REMAINING,
            changed=True,
            reason=(
                f"nothing was established in the last {WINDOW} steps and {failures} of "
                f"them failed. The remaining budget is cut to {_MIN_REMAINING} steps so "
                "the run writes up what it has rather than spending the rest of its "
                "ceiling on the same ground."
            ),
        )

    # EXTEND: still learning, and running out of room. Extending is cheap and
    # being cut off three steps from an answer is not, so this side is
    # deliberately easier to trigger than the cut above.
    # EXTENDING REQUIRES PROGRESS SINCE THE LAST EXTENSION, not merely progress
    # somewhere in the window. Early in a run the window covers every step
    # taken, so a single finding at step 1 went on justifying extension at
    # steps 4, 8, 12 — measured: a run given 2 steps kept growing its ceiling on
    # the strength of one profile. The question a second extension has to answer
    # is "you were given more room, did you use it", and only a baseline taken
    # at the last change can answer it.
    # AND NOT BELOW A FULL WINDOW. A caller who says 2 means 2: that is a smoke
    # check, a cheap preview or a test, not a run that bumped into a ceiling it
    # did not choose. Proportionality alone was not enough — measured, a run
    # capped at 2 was extended to 4, consumed twice the work its caller had
    # planned for and left by a different door entirely.
    #
    # The floor is `WINDOW` rather than a number picked for the occasion,
    # because that is the span this engine's whole notion of progress is defined
    # over. Below it there has not yet been a window to judge, so "is this run
    # still going somewhere" is a question the engine cannot honestly answer,
    # and extending would be a guess wearing a measurement's clothes.
    # AND THE PROGRESS MUST BE CLEAN. A window carrying `CIRCLING_FAILURES` or
    # more does not earn an extension even when something was established:
    # measured on DABstep 2697, a run failing 15 of 51 steps still grounded an
    # item every few attempts, renewed its ceiling on each one, and ran to twice
    # its budget with no answer.
    #
    # This is NOT the cut rule in disguise. That rule refuses to cut a run that
    # is failing but learning, and still does — such a run keeps every step its
    # caller gave it. What it no longer gets is MORE, because "we will not stop
    # you" and "here are ten more steps" are different decisions and the engine
    # was conflating them.
    if (gained_since_change > 0 and remaining <= 2
            and failures < CIRCLING_FAILURES
            and cap >= WINDOW and cap < hard_ceiling):
        # PROPORTIONATE, never a fixed lump. A flat +10 on a ceiling of 2 is a
        # sixfold increase, and it showed: a run given 2 steps ran to 4 and then
        # past the point its caller had planned for, leaving by a different door
        # entirely. The extension is a fraction of what the caller thought
        # reasonable, so a small deliberate budget stays small and a large one
        # gets a useful window.
        new_cap = min(hard_ceiling, cap + max(1, min(EXTEND_BY, cap)))
        if new_cap > cap:
            return Decision(
                cap=new_cap,
                changed=True,
                reason=(
                    f"{gained_since_change} new finding(s) since the ceiling last moved, with "
                    f"{remaining} "
                    f"step(s) left. The ceiling goes to {new_cap}: a run still learning "
                    "should not stop because of a number chosen before it started."
                ),
            )

    # NUDGE: a whole window and nothing to show for it, without the repeated
    # failure that would make it circling. This is the run that is SUCCEEDING at
    # steps which establish nothing — scripts that execute, print a number, and
    # leave no evidence the harness can stand behind.
    #
    # LAST, and deliberately so: a run that qualified for an extension above is
    # by definition learning, and a run that qualified for a cut has already
    # been told. Only what falls through both reaches here.
    #
    # The ceiling is untouched. The run is not wasting steps on a loop and has
    # done nothing to deserve losing its budget; what it has not had is anyone
    # telling it that the way it is working produces nothing admissible.
    if gained == 0 and step_index >= WINDOW and step_index - last_nudge >= WINDOW:
        return Decision(
            cap=cap,
            nudge=True,
            reason=(
                f"{step_index} steps in and nothing has been established that the "
                f"harness can stand behind — no measurement, no relation, no settled "
                f"claim in the last {WINDOW} steps. The run is not failing, which is "
                "why this is worth saying out loud: work that runs cleanly and "
                "grounds nothing spends the whole ceiling and ends with no result."
            ),
        )
    return Decision(cap=cap)
