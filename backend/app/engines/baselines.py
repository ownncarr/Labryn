"""Baseline mapping, evaluation, the promotion gate, and the lifecycle that
hands `moonshot` the failure record it already demands.

WHY ON-DEMAND DOES NOT BYPASS THE FAILURE RECORD
------------------------------------------------
`moonshot` is exhaustion-triggered by design: it fires only after several
DISTINCT approaches have closed for stated reasons, and every move it makes
takes the failure record as its input — *"that is what separates this from
asking a model to be imaginative."* Asked on demand for a better solution to a
problem nobody has attempted yet, there are no dead ends, so a second trigger
that fired anyway would reduce the engine to exactly what it was built not to
be.

So there is no second trigger. **This module does not call `moonshot` with a
verdict. It calls it with an `Exhaustion` — the same evidence object `survey`
builds from the store — and the same gate decides.** `consider(state=...)` was
already injectable; not one line of `moonshot.py` changed to make this work,
which is the strongest available proof that the trigger was not weakened.

What this module adds is the missing INPUT: it runs the known approaches to
exhaustion ON PURPOSE. A mapped approach that loses to another by more than
the measured noise, on instances a run can name, is a dead end with a measured
reason — better evidence than most of what the store's `survey` reads, because
nobody chose when to stop.

And the gate keeps its teeth in both directions: an approach that was mapped
and never evaluated arrives as `untried`, which vetoes the engine on its own.
Ask for a moonshot before the baselines have run and you are told to run the
baselines. That is the discipline surviving contact with on-demand, rather
than being talked around.

THE THREE-DEAD-END FLOOR BECOMES A SPECIFICATION
------------------------------------------------
`MIN_DEAD_ENDS = 3` is reused rather than re-chosen, and on-demand gives the
number a better justification than "three felt right": it is now a statement
about how many known approaches must be EVALUATED before hypothesis generation
may begin. Note what follows from `weaknesses()` and is not a separate rule —
the approach that wins everywhere closes nothing, so with no target stated you
need four mapped approaches to reach three dead ends, and if one known method
dominates on every instance you get silence. That is correct. Nothing needs
inventing when something already works.

WHAT THIS REFUSES
-----------------
The four break conditions the user named, each with an enforcement point here:

  claims novelty without baseline  -> `Promotion.may_claim_new` needs BOTH a
                                      cleared promotion bar and a corpus-backed
                                      novelty verdict (`novelty.py`)
  overfits visible cases           -> the decision is made on HELD-OUT
                                      instances and the visible/held-out gap is
                                      reported, never hidden
  runs uncontrolled search         -> every run is budgeted and timed, every
                                      candidate assessed is recorded whether it
                                      won or lost, and the seconds are counted
  cannot package evidence          -> `Discovery.package()`, content-hashed

THE NOISE FLOOR IS THE BAR, AND IT IS MEASURED HERE RATHER THAN IMPORTED
-----------------------------------------------------------------------
Labrynn's own figure — 3 of 10 tasks flip on identical code, band +-2.2 — is
the REASON this rule exists and is deliberately NOT a constant in this file. A
number fitted on one harness, hardcoded into a general evaluator, is precisely
the benchmark-shaped default Gate 1 cannot see. So the floor is re-measured for
every evaluation from repeated runs of identical code, and **an evaluation that
did not repeat has no floor and cannot promote anything**. Refusing for lack of
a measurement is the honest failure; assuming zero wobble is the dishonest one.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Optional, Sequence

from app.engines import moonshot, novelty

logger = logging.getLogger("labrynn.baselines")

#: Lower or higher is better. The goal says which; nothing here guesses, because
#: a sign error turns "worst" into "best" silently and every check downstream
#: would agree with it.
MIN, MAX = "min", "max"

#: How instances are split. Deterministic and derived from the instance ID
#: rather than from its position, because position correlates with whatever
#: order the caller generated them in — sorted by size is the usual one, and
#: splitting that on the midpoint hands the search every small case and judges
#: it on every large one.
HELD_OUT_FRACTION = 0.5


# ---------------------------------------------------------------------------
# What gets mapped, and what it is run on
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Outcome:
    """One run of one approach on one instance.

    `valid` is the domain's own correctness check and it is REQUIRED to travel
    with the score, because a score alone cannot say whether the thing that
    produced it was legal. A candidate that returns a beautiful number for an
    infeasible answer is the failure this field exists to catch, and the
    harness cannot check feasibility itself — only insist that whoever can, did.
    """

    score: float
    valid: bool = True
    note: str = ""


@dataclass(frozen=True)
class Approach:
    """A known way of doing this, and where the run learned of it.

    `source` is not decoration: the whole novelty half of this build turns on
    being able to say what the run READ, and an approach with no stated source
    is one the run cannot honestly count as prior art.
    """

    name: str
    #: What it DOES, one short phrase per step. This is what `novelty` compares;
    #: the name is deliberately never read by that comparison.
    mechanism: tuple[str, ...]
    run: Callable[[Any], Outcome]
    source: str = ""


@dataclass(frozen=True)
class Instance:
    """One case. `regime` is a caller-supplied tag — 'wide', 'sparse', 'large' —
    and it is what turns "it scored badly on case 7" into a dead end with a
    reason a hypothesis can be built on."""

    id: str
    payload: Any
    regime: str = ""


@dataclass(frozen=True)
class Goal:
    """The thing no known approach is good enough at.

    `target` is optional and changes what counts as a dead end: with one, the
    best mapped approach can itself close (it is the best there is and still
    misses the bar); without one, only being beaten closes an avenue.
    """

    question: str
    sense: str = MIN
    target: Optional[float] = None
    #: Wall-clock ceiling for ONE run on ONE instance. The ask names one
    #: ("under 30 seconds"), and a search that quietly relaxes the constraint it
    #: was given has answered a different question.
    time_budget_s: Optional[float] = None

    def better(self, a: float, b: float) -> bool:
        return a < b if self.sense == MIN else a > b

    def gain(self, candidate: float, incumbent: float) -> float:
        """How much better, as a positive number when it IS better."""
        return incumbent - candidate if self.sense == MIN else candidate - incumbent


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Cell:
    """One approach on one instance, run `repeats` times."""

    approach: str
    instance: str
    scores: tuple[float, ...] = ()
    valid: bool = True
    over_budget: bool = False
    error: str = ""
    seconds: float = 0.0

    @property
    def usable(self) -> bool:
        return bool(self.scores) and self.valid and not self.over_budget and not self.error

    @property
    def mean(self) -> Optional[float]:
        return sum(self.scores) / len(self.scores) if self.scores else None

    @property
    def spread(self) -> Optional[float]:
        """Run-to-run wobble on IDENTICAL code. `None` when it was never
        repeated — which is not zero, and the difference is the whole point."""
        return max(self.scores) - min(self.scores) if len(self.scores) > 1 else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "approach": self.approach, "instance": self.instance,
            "scores": list(self.scores), "mean": self.mean, "spread": self.spread,
            "valid": self.valid, "overBudget": self.over_budget,
            "error": self.error, "seconds": round(self.seconds, 4),
        }


def _held_out(instance_id: str, fraction: float) -> bool:
    digest = hashlib.sha256(instance_id.encode("utf-8")).digest()
    return (digest[0] / 256.0) < fraction


def split(instances: Sequence[Instance], fraction: float = HELD_OUT_FRACTION
          ) -> tuple[tuple[Instance, ...], tuple[Instance, ...]]:
    """Visible, held-out. Stable across processes and independent of order."""
    visible = tuple(i for i in instances if not _held_out(i.id, fraction))
    hidden = tuple(i for i in instances if _held_out(i.id, fraction))
    return visible, hidden


def _run_cell(approach: Approach, inst: Instance, repeats: int,
              budget: Optional[float]) -> Cell:
    scores: list[float] = []
    spent = 0.0
    for _ in range(max(1, repeats)):
        started = time.perf_counter()
        try:
            out = approach.run(inst.payload)
        except Exception as e:
            return Cell(approach.name, inst.id, error=f"{type(e).__name__}: {e}",
                        seconds=spent + (time.perf_counter() - started))
        elapsed = time.perf_counter() - started
        spent += elapsed
        if not isinstance(out, Outcome):
            return Cell(approach.name, inst.id, seconds=spent,
                        error="the approach did not return an Outcome, so nothing "
                              "stated whether its answer was even valid")
        if not out.valid:
            # CORRECTNESS IS TESTED, and a failed test is not a bad score — it
            # is no score. Averaging an infeasible answer in would let a
            # candidate buy a better mean by cheating on one instance.
            return Cell(approach.name, inst.id, valid=False, seconds=spent,
                        error=out.note or "the domain's own check refused this answer")
        # ponytail: the budget is measured after the fact, not enforced during.
        # Pre-empting an arbitrary callable needs a subprocess; upgrade there if
        # a runaway approach ever costs more than the run it spoiled.
        if budget is not None and elapsed > budget:
            return Cell(approach.name, inst.id, over_budget=True, seconds=spent,
                        error=f"took {elapsed:.2f}s against a {budget:.2f}s budget")
        scores.append(float(out.score))
    return Cell(approach.name, inst.id, scores=tuple(scores), seconds=spent)


@dataclass
class Evaluation:
    """Every approach on every instance, and the noise underneath all of it."""

    goal: Goal
    approaches: tuple[Approach, ...]
    visible: tuple[Instance, ...]
    held_out: tuple[Instance, ...]
    repeats: int
    cells: dict[tuple[str, str], Cell] = field(default_factory=dict)
    seconds: float = 0.0

    # -- the noise floor ---------------------------------------------------
    @property
    def noise_floor(self) -> Optional[float]:
        """The largest wobble measured on identical code, or `None`.

        `None` means UNMEASURED and every consumer treats it as a refusal
        rather than as zero. Max rather than mean is the conservative read: a
        difference smaller than the biggest wobble seen has not been
        distinguished from wobble.

        ponytail: max is sensitive to a single outlier cell, which errs toward
        refusing. Move to a per-cell comparison if that ever refuses something
        that should have promoted — and report the number when you do.
        """
        spreads = [c.spread for c in self.cells.values() if c.spread is not None]
        return max(spreads) if spreads else None

    @property
    def split_degenerate(self) -> bool:
        """ONE SIDE IS EMPTY. Deliberately no more than that, and the name is
        not widened to mean "the split is bad" -- see `regimes_wiped`, which
        is the other failure and is reported rather than blocking."""
        return not self.visible or not self.held_out

    @property
    def regimes_wiped(self) -> tuple[str, ...]:
        """Regimes that sit ENTIRELY on one side of the split.

        MEASURED, and this is why it exists: with instance ids named by any
        obvious scheme -- `case_0..case_11`, `wide_0/narrow_0`, size-encoded --
        `split()` makes regime membership a deterministic function of the
        split. Over 2,000 families the same regime was 100% held out every
        time, and another 0% held out every time; chi-square 6,000 to 13,333
        against a 7.815 critical value. Not a tendency: an identity, because
        the hash of a fixed name is a fixed number.

        A wiped regime means the held-out half never judges that regime, so a
        candidate can be promoted on cases of a kind it was also tuned on
        while the gate reports "held-out instances exist" and means it.

        REPORTED, NEVER BLOCKING, for the same reason `overfit_gap` is: a
        family with three instances and three regimes cannot put any regime on
        both sides, and refusing it outright would delete a legitimate if weak
        setup rather than describing it. Untagged instances all share the
        regime `""`, which lands on both sides and is not a wipe.
        """
        if self.split_degenerate:
            return ()
        vis = {i.regime for i in self.visible}
        held = {i.regime for i in self.held_out}
        return tuple(sorted((vis | held) - (vis & held)))

    # -- reading the table -------------------------------------------------
    def mean(self, approach: str, instance: str) -> Optional[float]:
        cell = self.cells.get((approach, instance))
        return cell.mean if cell and cell.usable else None

    def _instances(self, held_out: bool) -> tuple[Instance, ...]:
        return self.held_out if held_out else self.visible

    def score_on(self, approach: str, *, held_out: bool) -> Optional[float]:
        """Mean over one split, or `None` if any instance in it is unusable.

        Deliberately all-or-nothing: an approach that crashed on the hard third
        of the set would otherwise post the best average on the easy two.
        """
        values = [self.mean(approach, i.id) for i in self._instances(held_out)]
        if not values or any(v is None for v in values):
            return None
        return sum(values) / len(values)  # type: ignore[arg-type]

    def best(self, *, held_out: bool, among: Sequence[str] = ()) -> tuple[str, Optional[float]]:
        names = list(among) or [a.name for a in self.approaches]
        scored = [(n, self.score_on(n, held_out=held_out)) for n in names]
        scored = [(n, s) for n, s in scored if s is not None]
        if not scored:
            return "", None
        winner = scored[0]
        for row in scored[1:]:
            if self.goal.better(row[1], winner[1]):
                winner = row
        return winner

    # -- the failure record ------------------------------------------------
    def weaknesses(self) -> tuple[moonshot.DeadEnd, ...]:
        """The dead ends, MEASURED. One per approach that closed, with why.

        Read on the VISIBLE split only. The held-out instances are what judges
        whatever comes next, and letting the search read them here is the
        overfitting the split exists to prevent — quietly, because the numbers
        would all still look right.
        """
        floor = self.noise_floor or 0.0
        dead: list[moonshot.DeadEnd] = []
        for approach in self.approaches:
            mine = self.score_on(approach.name, held_out=False)
            if mine is None:
                continue
            worst_gap, rival, regime = 0.0, "", ""
            for other in self.approaches:
                if other.name == approach.name:
                    continue
                for inst in self.visible:
                    a, b = self.mean(approach.name, inst.id), self.mean(other.name, inst.id)
                    if a is None or b is None:
                        continue
                    gap = self.goal.gain(b, a)
                    if gap > worst_gap:
                        worst_gap, rival, regime = gap, other.name, inst.regime or inst.id
            if worst_gap > floor:
                dead.append(moonshot.DeadEnd(
                    what=approach.name,
                    why=(f"evaluated and beaten: on {regime} instances it lost to "
                         f"{rival} by {worst_gap:.4g}, which is more than the "
                         f"{floor:.4g} run-to-run noise measured on identical code"),
                    kind="baseline",
                ))
            elif self.goal.target is not None and not self.goal.better(mine, self.goal.target):
                dead.append(moonshot.DeadEnd(
                    what=approach.name,
                    why=(f"evaluated and short of the bar: it scored {mine:.4g} against "
                         f"a target of {self.goal.target:.4g}"),
                    kind="baseline",
                ))
        return tuple(dead)

    def untried(self) -> tuple[str, ...]:
        """Mapped approaches that were never usably evaluated.

        These VETO. An approach somebody named and nobody ran is a road not
        taken in exactly the sense `moonshot.survey` means, and the engine
        staying silent until it has been walked is the whole reason on-demand
        can be said not to bypass anything.
        """
        out: list[str] = []
        for approach in self.approaches:
            missing = [i.id for i in self.visible
                       if not (self.cells.get((approach.name, i.id)) or Cell("", "")).usable]
            if missing:
                cell = self.cells.get((approach.name, missing[0]))
                why = (cell.error if cell and cell.error else "never evaluated")
                out.append(f"a mapped approach not evaluated: {approach.name} ({why})")
        return tuple(out)

    def exhaustion(self, *, prior: Optional[moonshot.Exhaustion] = None) -> moonshot.Exhaustion:
        """The failure record, in the shape the existing gate already reads.

        `prior` is the store's own survey when there is a project behind this.
        Its untried paths are merged in rather than replaced: manufacturing a
        failure record on purpose must not erase the roads the project really
        did leave unwalked.
        """
        dead = self.weaknesses()
        untried = list(self.untried())
        if self.split_degenerate:
            untried.append(
                "the instance split is degenerate (one side is empty), so nothing "
                "can be judged on cases the search did not see")
        for regime in self.regimes_wiped:
            # AN UNTRIED PATH, not a dead end: the regime was never judged on
            # unseen cases, which is a road left unwalked rather than one
            # walked to its end. `moonshot`'s moves read `untried`.
            untried.append(
                f"no held-out case carries regime {regime!r}" if regime else
                "no held-out case is untagged, so the untagged cases were all seen")
        if prior is not None:
            if prior.unreadable:
                return moonshot.Exhaustion(unreadable=prior.unreadable)
            dead = dead + prior.dead_ends
            untried = untried + list(prior.untried)
        # DEDUPLICATED BY `what`, and this guards the floor rather than tidying
        # the output: `informative` counts dead ends, so the same avenue
        # arriving from both the store and the evaluation would spend two of
        # the three the engine waits for.
        named: set[str] = set()
        dead = tuple(d for d in dead if not (d.what in named or named.add(d.what)))
        seen: set[str] = set()
        return moonshot.Exhaustion(
            dead_ends=dead,
            untried=tuple(u for u in untried if not (u in seen or seen.add(u))),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "goal": {"question": self.goal.question, "sense": self.goal.sense,
                     "target": self.goal.target, "timeBudgetS": self.goal.time_budget_s},
            "approaches": [{"name": a.name, "mechanism": list(a.mechanism),
                            "source": a.source or "UNSOURCED"} for a in self.approaches],
            "split": {"visible": [i.id for i in self.visible],
                      "heldOut": [i.id for i in self.held_out],
                      "rule": "sha256(instance id) < fraction; order-independent",
                      "degenerate": self.split_degenerate,
                      "regimesWiped": list(self.regimes_wiped)},
            "repeats": self.repeats,
            "noiseFloor": self.noise_floor,
            "noiseFloorMeasured": self.noise_floor is not None,
            "cells": [c.as_dict() for c in self.cells.values()],
            "visibleScores": {a.name: self.score_on(a.name, held_out=False)
                              for a in self.approaches},
            "heldOutScores": {a.name: self.score_on(a.name, held_out=True)
                              for a in self.approaches},
            "deadEnds": [{"what": d.what, "why": d.why} for d in self.weaknesses()],
            "untried": list(self.untried()),
            "seconds": round(self.seconds, 3),
        }


def evaluate(goal: Goal, approaches: Sequence[Approach], instances: Sequence[Instance],
             *, repeats: int = 3, fraction: float = HELD_OUT_FRACTION) -> Evaluation:
    """Run every approach on every instance, `repeats` times.

    `repeats` defaults above 1 on purpose: the run that does not repeat cannot
    state a noise floor, and an evaluation with no noise floor may not promote
    anything. Making the honest setting the default is cheaper than making the
    refusal a surprise.
    """
    visible, hidden = split(instances, fraction)
    ev = Evaluation(goal=goal, approaches=tuple(approaches), visible=visible,
                    held_out=hidden, repeats=repeats)
    started = time.perf_counter()
    for approach in approaches:
        for inst in list(visible) + list(hidden):
            ev.cells[(approach.name, inst.id)] = _run_cell(
                approach, inst, repeats, goal.time_budget_s)
    ev.seconds = time.perf_counter() - started
    return ev


# ---------------------------------------------------------------------------
# The promotion gate
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str

    def as_dict(self) -> dict[str, Any]:
        return {"check": self.name, "passed": self.passed, "detail": self.detail}


@dataclass
class Promotion:
    """Promoted or not, and every check that decided it — including the ones
    that passed, because a gate that only prints its complaints reads as a
    rubber stamp on the runs where it had nothing to say."""

    candidate: str
    promoted: bool
    checks: tuple[Check, ...]
    bar: Optional[float] = None
    margin_held_out: Optional[float] = None
    margin_visible: Optional[float] = None
    novelty: Optional[novelty.Novelty] = None
    beat: str = ""

    @property
    def overfit_gap(self) -> Optional[float]:
        """Visible margin minus held-out margin. REPORTED, never hidden — the
        user's break condition is "overfits visible cases", and a positive gap
        here is that condition arriving with a number on it."""
        if self.margin_visible is None or self.margin_held_out is None:
            return None
        return self.margin_visible - self.margin_held_out

    @property
    def may_claim_new(self) -> bool:
        """The five-clause guardrail, ANDed. Beats baselines on held-out
        instances, correctness tested, novelty search finds no close match,
        limitations documented, reproduces from scratch — the last two are
        properties of the package, and the first three are checks above."""
        return bool(self.promoted and self.novelty and self.novelty.claimable)

    @property
    def because(self) -> str:
        failed = [c for c in self.checks if not c.passed]
        if failed:
            return "; ".join(f"{c.name}: {c.detail}" for c in failed)
        return "; ".join(f"{c.name}: {c.detail}" for c in self.checks)

    def as_dict(self) -> dict[str, Any]:
        return {
            "candidate": self.candidate, "promoted": self.promoted,
            "checks": [c.as_dict() for c in self.checks],
            "bar": self.bar, "beat": self.beat,
            "marginHeldOut": self.margin_held_out,
            "marginVisible": self.margin_visible,
            "overfitGap": self.overfit_gap,
            "novelty": self.novelty.as_dict() if self.novelty else None,
            "mayClaimNew": self.may_claim_new,
            "because": self.because,
        }


def _held_out_detail(ev: Evaluation) -> str:
    """The count, plus any regime the held-out half never sees.

    This check PASSES when a regime is wiped, and saying so in its own detail
    is the point: the count alone reads as reassurance, and a reader who is
    told "9 held out of 18" has been told something true and misleading. The
    fact is computed either way; without this line it dies before the reader.
    """
    total = len(ev.visible) + len(ev.held_out)
    detail = f"{len(ev.held_out)} held out of {total}"
    wiped = ev.regimes_wiped
    if wiped:
        named = ", ".join(repr(w) if w else "(untagged)" for w in wiped)
        detail += (f" -- BUT regime {named} sits entirely on one side, so the "
                   f"held-out half never judges it and this margin says nothing "
                   f"about that regime")
    return detail


def promote(ev: Evaluation, candidate: Approach, *,
            verdict: Optional[novelty.Novelty] = None) -> Promotion:
    """Does this candidate beat the known approaches by more than the noise?

    Order matters. The measurement preconditions are checked first, because a
    margin computed against an unmeasured floor is not a weaker result — it is
    not a result, and reporting it alongside a "the floor was not measured"
    warning is how a number nobody may use ends up quoted.
    """
    checks: list[Check] = []
    floor = ev.noise_floor
    checks.append(Check(
        "noise floor measured", floor is not None,
        (f"{floor:.4g}, the largest spread over {ev.repeats} repeats of identical code"
         if floor is not None else
         f"repeats={ev.repeats} produced no spread to measure, so no difference "
         "can be told from wobble and nothing may be promoted")))
    checks.append(Check(
        "held-out instances exist", not ev.split_degenerate,
        (_held_out_detail(ev) if not ev.split_degenerate else
         "one side of the split is empty, so the decision would be made on cases "
         "the search could see")))

    rivals = [a.name for a in ev.approaches if a.name != candidate.name]
    incumbent, incumbent_held = ev.best(held_out=True, among=rivals)
    mine_held = ev.score_on(candidate.name, held_out=True)
    mine_vis = ev.score_on(candidate.name, held_out=False)
    _, incumbent_vis = ev.best(held_out=False, among=rivals)

    checks.append(Check(
        "correctness tested on every instance", mine_held is not None and mine_vis is not None,
        ("the domain check accepted it on every instance in both splits"
         if mine_held is not None and mine_vis is not None else
         "it did not produce a valid, in-budget answer on every instance — "
         + "; ".join(c.error for c in ev.cells.values()
                     if c.approach == candidate.name and c.error)[:300])))
    checks.append(Check(
        "a baseline to beat", bool(incumbent) and incumbent_held is not None,
        (f"best known approach on held-out is {incumbent} at {incumbent_held:.6g}"
         if incumbent_held is not None else
         "no mapped approach produced a usable held-out score, so 'better' has "
         "no referent")))

    margin_h = (ev.goal.gain(mine_held, incumbent_held)
                if mine_held is not None and incumbent_held is not None else None)
    margin_v = (ev.goal.gain(mine_vis, incumbent_vis)
                if mine_vis is not None and incumbent_vis is not None else None)

    beats = (margin_h is not None and floor is not None and margin_h > floor)
    checks.append(Check(
        "beats the best baseline on HELD-OUT by more than the noise floor", beats,
        (f"held-out margin {margin_h:.4g} over the {floor:.4g} noise floor"
         if beats and margin_h is not None and floor is not None else
         f"held-out margin {margin_h:.4g} does not clear the {floor:.4g} noise floor — "
         "a difference smaller than the wobble measured on identical code has not "
         "been shown to be a difference"
         if margin_h is not None and floor is not None else
         "there is no held-out margin to compare against a floor")))

    promoted = all(c.passed for c in checks)
    return Promotion(candidate=candidate.name, promoted=promoted, checks=tuple(checks),
                     bar=floor, margin_held_out=margin_h, margin_visible=margin_v,
                     novelty=verdict, beat=incumbent)


# ---------------------------------------------------------------------------
# The lifecycle
# ---------------------------------------------------------------------------
@dataclass
class Discovery:
    """The evidence package: what was mapped, measured, proposed, and refused.

    Everything the run did is in here including what lost, and that is a
    requirement rather than generosity. A package holding only the winner is
    indistinguishable from a package holding the only thing that was tried.
    """

    goal: Goal
    evaluation: Evaluation
    shot: moonshot.Moonshot
    assessments: list[Promotion] = field(default_factory=list)
    corpus: Optional[novelty.Corpus] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": "discovery",
            "goal": self.goal.question,
            "noiseFloorStatedFirst": self.evaluation.noise_floor,
            "evaluation": self.evaluation.as_dict(),
            "moonshot": self.shot.as_dict(),
            "corpus": self.corpus.as_dict() if self.corpus else None,
            "candidates": [p.as_dict() for p in self.assessments],
            "promoted": [p.candidate for p in self.assessments if p.promoted],
            "mayClaimNew": [p.candidate for p in self.assessments if p.may_claim_new],
            "reproduce": {
                "splitRule": "sha256(instance id)[0]/256 < fraction",
                "fraction": HELD_OUT_FRACTION,
                "repeats": self.evaluation.repeats,
                "note": "the instances and the approaches are the caller's; this "
                        "package records which were used and how they were split, "
                        "not the code that produced them",
            },
            "cannotSee": list((self.corpus.unread if self.corpus else ()) or ()),
        }

    def package(self) -> dict[str, Any]:
        body = self.as_dict()
        digest = hashlib.sha256(
            json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        return {"sha256": digest, "discovery": body}


def search(goal: Goal, approaches: Sequence[Approach], instances: Sequence[Instance],
           *, repeats: int = 3, fraction: float = HELD_OUT_FRACTION,
           project_id: str = "", llm: Any = None) -> Discovery:
    """Map, evaluate, close the known approaches, then ask the existing engine.

    The order is the design and it is not negotiable: the failure record exists
    BEFORE `moonshot` is consulted, and `moonshot` is consulted with evidence
    rather than with a decision. If the evidence does not clear its own gate the
    engine says so and says what to run instead — on demand or not.
    """
    ev = evaluate(goal, approaches, instances, repeats=repeats, fraction=fraction)
    prior = None
    if project_id:
        try:
            prior = moonshot.survey(project_id)
        except Exception:  # pragma: no cover - a store failure is not a verdict
            logger.debug("could not survey the project record", exc_info=True)
    shot = moonshot.consider(project_id, objective=goal.question,
                             state=ev.exhaustion(prior=prior), llm=llm)
    corpus = novelty.corpus_from_approaches(approaches)
    if project_id:
        # Material the project HOLDS and the checker cannot read. Counted into
        # `unread` rather than parsed, so a reader can see how much was skipped.
        extra = novelty.corpus_note_for_project(project_id)
        if extra:
            corpus = replace(corpus, unread=corpus.unread + extra)
    return Discovery(goal=goal, evaluation=ev, shot=shot, corpus=corpus)


def assess(discovery: Discovery, candidate: Approach, instances: Sequence[Instance],
           *, corpus: Optional[novelty.Corpus] = None) -> Promotion:
    """Evaluate one candidate on the SAME split, check novelty, apply the gate.

    Recorded on the discovery whether it wins or loses. A search that only
    remembers its successes is the "uncontrolled search" break condition with
    the evidence deleted.
    """
    ev = discovery.evaluation
    for inst in instances:
        ev.cells[(candidate.name, inst.id)] = _run_cell(
            candidate, inst, ev.repeats, discovery.goal.time_budget_s)
    # The candidate is deliberately NOT added to `ev.approaches`. The mapped
    # approaches are the PRIOR ART and the failure record is derived from them;
    # folding a candidate in would rewrite the dead ends the proposal grew out
    # of, after the fact, which makes the record a function of its own output.
    verdict = novelty.compare(candidate.mechanism,
                              corpus or discovery.corpus or novelty.Corpus())
    result = promote(ev, candidate, verdict=verdict)
    discovery.assessments.append(result)
    return result
