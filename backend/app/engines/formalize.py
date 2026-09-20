"""The ask, as a `baselines.Goal` — and a record of who supplied each field.

WHAT THIS IS FOR
----------------
`baselines.search()` is a finished optimization-discovery engine whose whole
value is that its refusals mean something: it gates promotion on beating the
best MAPPED approach, on a held-out split, by more than a noise floor
re-measured from repeats of identical code. It has exactly one door — a human
hand-writes a Python file defining `GOAL`, `APPROACHES` and `INSTANCES` — and
`tests/test_reachability.py` records that as a decision, not an oversight.

This module opens **half** of that door, and only half, deliberately.

THE HALF IT DOES NOT OPEN, WHICH IS THE POINT
---------------------------------------------
The user's constraint, verbatim:

    "Moonshot baselines must come from deterministic sources. The model may
     propose CANDIDATES, but not define the evaluation bar."

So :data:`FORMALIZE_SCHEMA` has **no property for an approach, a baseline, a
method or a candidate**, and :class:`Formalization` has no field to put one in.
That absence is the enforcement. A rule in the prose is advice, and this
project has measured six times that advice does not work; a form with no box
for it cannot be filled in. `novelty.compare(mechanism, corpus)` is the same
trick — no name is in scope, so the comparison cannot consult one.

WHAT `baselines` ACTUALLY READS, VERIFIED BY EXECUTION RATHER THAN BY ITS OWN
DOCSTRING (Standing Order 2)
-----------------------------------------------------------------------------
`Goal` has four fields and they are NOT equally dangerous. Read
`baselines.promote()` and `baselines.Evaluation.weaknesses()`:

* **`sense` is in the promotion bar.** `promote()` computes the margin with
  `ev.goal.gain(...)` and picks the incumbent with `ev.best(...)`, and both
  branch on `sense`. **Flip it and the worst mapped approach becomes the
  incumbent**, so a candidate that is worse than everything posts a positive
  held-out margin and can clear the gate. `sense` is the single most
  bar-relevant thing a model touches here.
* **`target` is NOT in the promotion bar at all.** `promote()` never reads it.
  It is read in ONE place, `weaknesses()`, where it can manufacture an extra
  dead end ("evaluated and short of the bar"). Dead ends feed
  `exhaustion()` → `moonshot.consider()`, and `MIN_DEAD_ENDS = 3` is what keeps
  the hypothesis generator silent. So an invented `target` cannot promote
  anything; it can **open a hypothesis generator that should have stayed
  shut** — buying past `baselines`' own "nothing needs inventing when
  something already works".
* **`time_budget_s`** is a wall-clock ceiling per run per instance. Relaxing it
  answers a different question than the one asked; inventing one fails runs
  that were fine.
* **`question`** is prose. It reaches `moonshot.consider(objective=...)` and
  the package; it decides nothing.

That asymmetry is why the policy below is not uniform.

THE PROVENANCE RECORD, AND WHY IT USES THE HOUSE VOCABULARY
------------------------------------------------------------
`ROADMAP.md`'s three trust tiers, and `objective.py`'s two distinguishable
UNCHECKED kinds, already say everything needed. No third vocabulary:

    grounded        the harness RE-LOCATED this value's quoted span in the ask
    slot_declared   the MODEL asserts it; nothing here confirmed it
    unstated        the ask fixed none          <- UNCHECKED kind one
    unquotable      one was asserted and nothing here could verify it
                                                <- UNCHECKED kind two

The two absence kinds are kept apart for the reason `objective.py` keeps its
two apart: anybody measuring how often a field is verifiable needs the second
population without the first, and folding them together destroys the rate.

**The verification is one rule, applied to every carried field:** the model
returns the span of the ask it read the value from, and the harness looks that
span up in the ask (whitespace-normalised, case-folded). Found → `grounded`.
Not found → the field was asserted, and the POLICY then differs:

    target, time_budget_s   DROPPED. A number that is not in the ask is a
                            requirement nobody set, and `target` opens the
                            hypothesis generator.
    sense, metric,          KEPT, marked `slot_declared`. Dropping `sense`
    instance_noun           leaves no Goal at all, and the only alternative is
                            a verb lexicon — which `understanding.py` deleted
                            for silently misreading every non-English user.
                            MEASURED here: a Spanish ask extracted correctly
                            three times out of three.

WHY A CONSTRAINED CALL AND NOT A REGEX
---------------------------------------
Reading "cut the fuel burnt per tonne landed" as `sense=min` is language
understanding and belongs to the model. There is deliberately **no regex
fallback**: with no provider, :func:`formalize` returns an unparsed result and
every field is `unstated`. A router that is wrong is not more useful than an
honest "no model configured" — `understanding.py` and `objective.py` both
record that decision.

WHAT THIS DOES NOT DO
---------------------
* **It does not block.** Every path returns a :class:`Formalization`; nothing
  raises, nothing gates a run.
* **It is not wired into the agent loop**, and the measurement below says it
  should not be casually: across the store's whole distinct-objective history
  (`select distinct objective from runs`, n=24), **zero** asks are optimization
  asks. A tool branch would cost the preamble on every turn of every run to
  serve traffic measured at nought. The verbatim wiring, for whoever owns that
  decision, is written out in `ledgers/BUILD_FORMALIZER.md`.
* **It does not supply `APPROACHES` or `INSTANCES`,** and
  :meth:`Formalization.still_needed` says so in the output rather than leaving
  a caller to discover it.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

logger = logging.getLogger("labrynn.formalize")

# ======================================================================
# THE PROVENANCE VOCABULARY — reused, not reinvented
# ======================================================================
#: The harness re-located this value's quoted span in the ask. A finding.
GROUNDED = "grounded"
#: The model asserts this answers this field. An assertion, never a finding.
SLOT_DECLARED = "slot_declared"
#: UNCHECKED kind one: the ask fixed none. Nothing is wrong.
UNSTATED = "unstated"
#: UNCHECKED kind two: one was asserted and the span did not re-locate.
UNQUOTABLE = "unquotable"
PROVENANCES = (GROUNDED, SLOT_DECLARED, UNSTATED, UNQUOTABLE)

#: Fields whose value is DROPPED when its span does not re-locate in the ask.
#: Both are numbers, and a number that is not in the ask is one the model made
#: up. `target` additionally opens `moonshot`'s hypothesis generator, which is
#: the specific harm; see the module docstring.
QUOTE_REQUIRED = ("target", "time_budget_s")


@dataclass(frozen=True)
class Field:
    """One formalized field, its value, and who supplied it.

    `quote` is the span the model said it read the value from, kept whether or
    not it re-located: a quote that FAILED is the evidence for `unquotable` and
    deleting it would leave a reader unable to see what was claimed.
    """

    name: str
    value: Any = None
    provenance: str = UNSTATED
    quote: str = ""
    detail: str = ""

    @property
    def carried(self) -> bool:
        return self.provenance in (GROUNDED, SLOT_DECLARED)

    def __str__(self) -> str:
        shown = "-" if self.value is None or self.value == "" else repr(self.value)
        return f"{self.name}: {shown} [{self.provenance}] {self.detail}".rstrip()

    def as_dict(self) -> dict[str, Any]:
        return {"field": self.name, "value": self.value,
                "provenance": self.provenance, "quote": self.quote,
                "detail": self.detail}


# ======================================================================
# THE RESULT
# ======================================================================
@dataclass(frozen=True)
class Formalization:
    """What an ask commits to, typed, with a provenance per field.

    `parsed` is False when nobody extracted anything — no provider, or a failed
    call. Every field is then `unstated`, which is the honest reading, and
    :attr:`goal` is None. It is not a fallback goal: a guessed direction would
    silently invert the promotion bar.
    """

    ask: str
    parsed: bool = False
    formalizable: bool = False
    missing: tuple[str, ...] = ()
    fields: tuple[Field, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    # -- reading it -----------------------------------------------------
    def get(self, name: str) -> Field:
        for f in self.fields:
            if f.name == name:
                return f
        return Field(name)

    def value(self, name: str) -> Any:
        return self.get(name).value

    @property
    def goal(self):
        """A real `baselines.Goal`, or None when the ask did not carry one.

        None is a RESULT, not an error. `moonshot_run.py` refuses a problem
        file with no GOAL and names what is missing; this does the same thing
        one step earlier, and :attr:`missing` is the naming.
        """
        if not (self.parsed and self.formalizable):
            return None
        from app.engines import baselines  # local: keeps import cost off `app`

        return baselines.Goal(
            question=self.ask,
            # No `or MIN` default. `Goal.sense` is in the promotion bar, and a
            # defaulted direction is an invented one wearing the dataclass's
            # own clothes; `formalizable` already requires it to be carried.
            sense=self.value("sense"),
            target=self.value("target"),
            time_budget_s=self.value("time_budget_s"),
        )

    def still_needed(self) -> tuple[str, ...]:
        """What a search needs that NO formalizer can supply from an ask.

        Stated in the output rather than left for a caller to discover, and
        stated even on a successful formalization, because the successful case
        is exactly the one where somebody is about to forget.
        """
        return (
            "APPROACHES: the known methods, each with a RUNNABLE implementation. "
            "Not extractable from an ask and deliberately not extracted — a model "
            "that supplies its own baselines supplies its own bar.",
            "INSTANCES: the problem family, as cases the approaches can be run on. "
            "A formalizer can name what one case IS "
            f"({self.value('instance_noun') or 'unnamed'}); it cannot produce one.",
        )

    @property
    def warnings(self) -> tuple[str, ...]:
        """Consequences a reader must see, derived from the fields themselves.

        DERIVED, never a fixed sentence about the codebase: the literal
        "no writer exists yet" in another module went stale within a day of a
        writer landing, and `BUILD_RELEVANCE.md` records it.
        """
        out: list[str] = []
        sense = self.get("sense")
        if sense.carried and sense.provenance == SLOT_DECLARED:
            out.append(
                "the direction was ASSERTED, not quoted: `baselines.promote` "
                "computes its margin with `goal.gain` and picks the incumbent "
                "with `goal.best`, so a wrong direction makes the WORST mapped "
                "approach the one to beat — check it before running a search"
            )
        for name in QUOTE_REQUIRED:
            f = self.get(name)
            if f.provenance == UNQUOTABLE:
                out.append(
                    f"{name}={f.value!r} was dropped: the span {f.quote!r} is "
                    f"not in the ask, so the figure was not read from it"
                )
        return tuple(out)

    # -- rendering it ---------------------------------------------------
    def as_dict(self) -> dict[str, Any]:
        g = self.goal
        return {
            "kind": "formalization",
            "ask": self.ask,
            "parsed": self.parsed,
            "formalizable": self.formalizable,
            "missing": list(self.missing),
            "provenance": [f.as_dict() for f in self.fields],
            "goal": None if g is None else {
                "question": g.question, "sense": g.sense,
                "target": g.target, "timeBudgetS": g.time_budget_s,
            },
            "stillNeeded": list(self.still_needed()),
            "warnings": list(self.warnings),
            "notes": list(self.notes),
        }

    def package(self) -> dict[str, Any]:
        """Content-hashed, and DELIBERATELY not folded into the discovery's hash.

        `baselines.Discovery.package()` hashes what the search DID. A
        formalization is an INPUT to that search, and hashing an input into a
        result's digest would give the same search two different hashes
        depending on whether its goal was hand-written or extracted. So the two
        packages merge at the call site — the keys do not collide — and a
        reader auditing one object sees both. See `ledgers/BUILD_FORMALIZER.md`.
        """
        body = self.as_dict()
        digest = hashlib.sha256(
            json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        return {"formalizationSha256": digest, "formalization": body}

    def render(self) -> str:
        """The per-field table a human reads before writing the problem file."""
        lines = [f"ask          : {self.ask}",
                 f"formalizable : {self.formalizable}"]
        if self.missing:
            lines.append("missing      : " + "; ".join(self.missing))
        for f in self.fields:
            lines.append(f"  {f}")
        for w in self.warnings:
            lines.append(f"  ! {w}")
        for s in self.still_needed():
            lines.append(f"  + {s}")
        return "\n".join(lines)


# ======================================================================
# THE EXTRACTION. ONE CONSTRAINED CALL, ONE NARROW SCHEMA.
# ======================================================================
#: Measured on the alpha fixture: a new top-level property on the loop's
#: `ACTION_SCHEMA` costs +644 to +1,225, because `_as_union` repeats a
#: top-level property across all 31 tool branches, and headroom under
#: `ALPHA_RUN_CEILING` is 36 tokens. A declared tool costs +94 even on a turn
#: it is not offered. A purpose-built narrow schema is 73.
#:
#: So this never touches the loop's preamble. It is its own constrained call,
#: the mechanism `objective.OBJECTIVE_SCHEMA` and `planner.PLAN_SCHEMA` use:
#: the model fills a form whose values are constrained at decode time, and the
#: harness does every check itself over the filled form.
#:
#: THERE IS NO PROPERTY HERE FOR AN APPROACH, A BASELINE, A METHOD OR A
#: CANDIDATE. See the module docstring; the absence is the enforcement.
#:
#: `regimes` WAS HERE AND WAS DELETED on its own measurement: across 54 live
#: extractions over 18 asks it came back empty 54 times. `objective.py` deleted
#: `choices` at 0.4% for the same reason. A property nothing fills is prompt
#: weight and one more thing a reader has to rule out.
FORMALIZE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "formalizable": {
            "type": "boolean",
            "description": (
                "True only if the request names a QUANTITY that should end up "
                "higher or lower than it is now. A request to count, look up, "
                "summarise, explain or compare is not one of these, however "
                "measurable its answer is. 'Make X better' with no quantity "
                "named is not one either."
            ),
        },
        "missing": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "When it is not formalizable: what the request would have to "
                "name. One short phrase per missing thing. Empty otherwise."
            ),
        },
        "metric": {
            "type": "string",
            "description": (
                "The quantity to be made higher or lower, in the requester's own "
                "words, with its unit if they gave one. Empty when they named none."
            ),
        },
        "sense": {
            "type": "string",
            "enum": ["min", "max"],
            "description": (
                "'min' when the requester wants the metric SMALLER, 'max' when "
                "they want it LARGER. Read the verb, not the subject: waste, "
                "cost, time and error are usually to be reduced, but say what "
                "THIS request asks for."
            ),
        },
        "sense_quote": {
            "type": "string",
            "description": (
                "The exact words from the request, copied character for "
                "character, that fix the direction. Empty if no phrase does."
            ),
        },
        "target": {
            "type": ["number", "null"],
            "description": (
                "A specific value the requester says the metric must reach or "
                "beat, if they state one. Null when they do not. Do NOT supply "
                "a figure that seems sensible, achievable or typical: a number "
                "that is not in the request is a requirement nobody asked for."
            ),
        },
        "target_quote": {
            "type": "string",
            "description": (
                "The exact words from the request, copied character for "
                "character, that state that value. Empty when target is null."
            ),
        },
        "time_budget_s": {
            "type": ["number", "null"],
            "description": (
                "In SECONDS, how long one attempt on one case may take, if the "
                "request limits it. Convert stated minutes or hours to seconds. "
                "This is a limit on the WORK, not on the metric: 'under 4% "
                "waste' is a target, 'under 4 seconds per panel' is this. Null "
                "when the request sets no limit."
            ),
        },
        "budget_quote": {
            "type": "string",
            "description": (
                "The exact words from the request, copied character for "
                "character, that state that limit. Empty when it is null."
            ),
        },
        "instance_noun": {
            "type": "string",
            "description": (
                "What ONE case is, in the requester's words and singular: the "
                "thing the metric is measured per. Empty if they do not say."
            ),
        },
    },
    "required": ["formalizable", "metric", "sense"],
}

SYSTEM = [
    "You are writing down the measurable goal inside a request, before any work is "
    "done, so that known methods can be run against it and compared.",
    "",
    "Record only what the request actually commits to. An empty field is correct and "
    "common; an invented one becomes a requirement the requester never set.",
    "- Copy quoted spans from the request character for character. A span you cannot "
    "copy exactly does not exist; leave it empty.",
    "- Numbers are the dangerous field. A target or a limit the request does not "
    "state is null, however obvious a value seems.",
    "- Distinguish a limit on the RESULT from a limit on the WORK. 'Get it under 40' "
    "is a target. 'Spend under 40 seconds on it' is a time budget.",
    "- Do not name methods, algorithms, approaches or baselines. You are not being "
    "asked how to do it, and nothing you say here will be used as one.",
]


# ======================================================================
# THE HARNESS HALF — every check below runs with no model in the loop
# ======================================================================
def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def locates(quote: str, ask: str) -> bool:
    """Is this span actually in the ask?

    Whitespace-normalised and case-folded, because a model that re-wraps a line
    or capitalises a sentence start has still quoted the ask, and a check that
    failed on that would report `unquotable` for a correct extraction — which
    costs a real target and teaches a reader to ignore the tier.

    An empty span never locates. Nothing is not a quote.

    AND NEITHER IS THE WHOLE ASK, which is a measured hole rather than a
    hypothetical one: on the ask "Balance the workload across the two presses"
    the live model returned `sense_quote` = that entire sentence. A span equal
    to the ask trivially re-locates, so it would have printed `grounded` — the
    tier reserved for a harness finding — for a direction nothing pointed at.
    A quote has to select part of the ask or it distinguishes nothing.
    """
    q, a = _flat(quote), _flat(ask)
    return bool(q) and q != a and q in a


def _grade(name: str, value: Any, quote: str, ask: str) -> Field:
    """One field's provenance, decided by string comparison and nothing else."""
    absent = value is None or (isinstance(value, str) and not value.strip())
    if absent:
        return Field(name, None if not isinstance(value, str) else "",
                     UNSTATED, "", "the ask fixed none")
    if locates(quote, ask):
        return Field(name, value, GROUNDED, quote,
                     f"read from the ask at {quote!r}")
    if name in QUOTE_REQUIRED:
        # DROPPED. A figure the model cannot point at in the ask is a bar it
        # set itself, and `target` in particular opens `moonshot`.
        return Field(name, None, UNQUOTABLE, quote,
                     (f"asserted as {value!r} and DROPPED: "
                      + (f"the span {quote!r} is not in the ask"
                         if quote else "no span of the ask was offered")))
    return Field(name, value, SLOT_DECLARED, quote,
                 (f"asserted; the span {quote!r} is not in the ask"
                  if quote else "asserted; no span of the ask was offered"))


def unparsed(ask: str, reason: str = "") -> Formalization:
    """The honest degenerate: we do not know what was asked, in a typed form.

    Returned with no provider and on every extraction failure. Not a fallback
    goal — :attr:`Formalization.goal` is None — because a guessed direction
    inverts the promotion bar and a guessed target opens the hypothesis
    generator. Refusing for lack of an extraction is the honest failure.
    """
    return Formalization(ask=str(ask or ""), notes=(reason,) if reason else ())


def _missing_from(fields: Sequence[Field], claimed: Sequence[str]) -> tuple[str, ...]:
    """What the ask did not name — COMPUTED HERE, not taken from the model.

    MEASURED, 12 refusal extractions: the model returned an empty `missing`
    list on 4 of them while correctly reporting `formalizable: false`. A
    refusal whose reason depends on the model remembering to give one is a
    refusal that sometimes says nothing, so the harness derives the list from
    which fields came back empty and appends the model's phrasing as detail.
    """
    out: list[str] = []
    by_name = {f.name: f for f in fields}
    if not (by_name.get("metric") and by_name["metric"].carried):
        out.append("a metric: the quantity that should end up higher or lower")
    if not (by_name.get("sense") and by_name["sense"].carried):
        out.append("a direction: whether that quantity should go up or down")
    extra = [str(c).strip() for c in claimed if str(c).strip()]
    if extra:
        out.append("also named by the extraction: " + ", ".join(extra))
    return tuple(out)


def formalize(ask: str, *, context: str = "") -> Formalization:
    """Turn ONE ask into a `baselines.Goal` and a provenance record.

    ONE ask, for the reason `objective.parse` gives: a turn can carry two and
    one typed form cannot hold two goals. `understanding.understand` already
    splits a turn into intents each carrying its own `ask`.

    Returns a value on every path. Nothing raises, nothing blocks.
    """
    ask = str(ask or "")
    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover - no provider package at all
        return unparsed(ask, "no language model is configured")

    volatile = [f"THE ASK:\n{ask}"]
    if context:
        volatile.append(f"CONTEXT THE ASK ASSUMES:\n{context}")

    try:
        # `turn_scope`, not a fixed label: a fixed scope makes `max_calls` a
        # process-lifetime cap and the engine silently degrades on the third
        # ask of a session. Measured, and recorded in `budget.py`.
        with turn_scope("formalize") as scope:
            res = LabrynnLLM(scope=scope, temperature=0).complete(
                PromptPlan(stable=SYSTEM, volatile=volatile),
                schema=FORMALIZE_SCHEMA,
                budget=Budget(max_total_tokens=6_000, max_calls=2, scope=scope),
            )
    except Exception as exc:  # pragma: no cover - a provider fault is not a verdict
        logger.info("Formalization unavailable (%s).", exc)
        return unparsed(ask, f"extraction unavailable: {exc}")

    if not res.ok or not isinstance(res.data, dict):
        logger.info("Formalization unavailable (%s).", res.reason)
        return unparsed(ask, f"extraction unavailable: {res.reason}")

    d = res.data
    fields = (
        _grade("metric", str(d.get("metric") or "").strip(), "", ask),
        _grade("sense", _sense(d.get("sense")), str(d.get("sense_quote") or ""), ask),
        _grade("target", _number(d.get("target")), str(d.get("target_quote") or ""), ask),
        _grade("time_budget_s", _positive(d.get("time_budget_s")),
               str(d.get("budget_quote") or ""), ask),
        _grade("instance_noun", str(d.get("instance_noun") or "").strip(), "", ask),
    )
    # `metric` and `instance_noun` are free text the model rewrites in its own
    # words as often as not, so they are graded with no quote and land as
    # `slot_declared` by construction. Passing the ask as their own quote would
    # manufacture `grounded` for a value nobody checked, which is the exact
    # failure the tiers exist to prevent.

    # A metric AND a direction, both carried, or there is no Goal. The model's
    # own `formalizable` is necessary and not sufficient: `sense` is
    # enum-constrained so it can never come back "unknown", and an ask that
    # named no direction would otherwise arrive with whichever of the two the
    # decoder preferred. MEASURED: on four asks that name nothing to optimise,
    # `sense` came back "max" on all twelve extractions.
    formalizable = (bool(d.get("formalizable"))
                    and fields[0].carried and fields[1].carried)
    missing = () if formalizable else _missing_from(fields, d.get("missing") or [])
    if not formalizable:
        # No goal, so nothing that would feed one may be carried. A `sense` the
        # model always returns (the enum has no "unknown") would otherwise sit
        # in the record looking like a reading of an ask that named nothing.
        fields = tuple(Field(f.name, None if f.name in QUOTE_REQUIRED else "",
                             UNSTATED, "", "the ask named nothing to optimise")
                       for f in fields)
    return Formalization(ask=ask, parsed=True, formalizable=formalizable,
                         missing=missing, fields=fields)


def _sense(value: Any) -> str:
    from app.engines import baselines

    v = str(value or "").strip().lower()
    return v if v in (baselines.MIN, baselines.MAX) else ""


def _number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _positive(value: Any) -> Optional[float]:
    """A time budget that is zero or negative is not a budget, it is a bug.

    `_run_cell` compares elapsed seconds against it, so a zero budget marks
    every run over-budget and the whole evaluation reports nothing usable —
    silently, because an unusable cell is a legitimate state.
    """
    n = _number(value)
    return n if n is not None and n > 0 else None


def main(argv: Optional[Sequence[str]] = None) -> int:  # pragma: no cover - a door
    """The human door: read the table, then write the problem file.

        backend> .venv/Scripts/python.exe -m app.engines.formalize "cut the ..."
    """
    import argparse

    ap = argparse.ArgumentParser(description="Formalize one ask into a baselines.Goal.")
    ap.add_argument("ask")
    ap.add_argument("--json", action="store_true", help="print the evidence package")
    args = ap.parse_args(list(argv) if argv is not None else None)

    result = formalize(args.ask)
    print(json.dumps(result.package(), indent=2, default=str) if args.json
          else result.render())
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
