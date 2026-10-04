"""What the user asked for, as a type, before any tool runs.

THE FIELD RESULT THIS EXISTS FOR
--------------------------------
A run answered a question with a figure it had genuinely measured, cited the
step that produced it, and the certification gate passed it: one claim, kind
`numeric`, verdict `grounded`, provenance `measured`, a real `supporting_ref`,
`blocks: False`. Nothing malfunctioned. **It was the wrong QUANTITY.**

That is not a grounding failure. Grounding proves *this value came from data*.
Nothing in this system proved *this value answers the question*, because nothing
in this system had ever written the question down in a form code could compare
an answer against. `BUILD_SUFFICIENCY.md` §8.1 says so in as many words:
"`answerable` means a claim exists that the certifier will accept. It does not
mean it is about what was asked."

So this module writes the question down. Not as prose — prose is what we already
had, and a restated objective is a second copy of the question, not a check on
it — but as a **typed form the harness fills before the run and reads after it.**

WHY IT IS A HARNESS ARTIFACT AND NOT A PROMPT
---------------------------------------------
Headroom under the alpha run's preamble ceiling is a couple of hundred tokens
and the ceiling is meant to bite. The cheapest possible always-present top-level
property in the loop's tool union was measured at 325 (10.5 tokens x 31 tool branches, because `_as_union` repeats a top-level
property on every branch). A structured objective field in that schema was
priced at +644 to +1,225. **The contract cannot travel with the run.** It is
extracted once, by a separate constrained call, and the harness checks the
answer against it. Nothing here reaches the loop's per-turn prompt; see
`test_the_objective_contract.py`.

WHY A CONSTRAINED CALL IS NOT ADVICE
------------------------------------
Six times this project has measured that telling a model what to do does not
work, and "depends on one LLM behaving nicely" is a reject condition. This is
not that. :data:`OBJECTIVE_SCHEMA` is the same mechanism `planner.PLAN_SCHEMA`
uses with `"enum": list(PLANNABLE)`: the model fills a form whose values are
constrained at decode time, and **the harness computes every check itself, from
the filled form, with no model in the loop.** The model cannot decline an enum.
And what it returns is VALIDATED here (:func:`_validated`) rather than trusted:
an internally inconsistent contract is demoted to :data:`ACCOUNT` with the
reason recorded, so a bad extraction cannot start refusing correct answers.

There is deliberately **no regex fallback**. With no provider, :func:`parse`
returns an unparsed contract and every check comes back `UNCHECKED`.
`understanding.py` removed exactly such a regex for exactly this reason: a
router that is wrong is not more useful than an honest "no model configured",
and it silently misreads every non-English user.

WHAT THE NINE NAMES IN THE ASK MAP ONTO, AND WHY THEY ARE SEVEN FIELDS
----------------------------------------------------------------------
The ask names `answer_type`, target entity, metric, filters, grouping,
timeframe, units, output format and exclusion rules. They are not nine
independent things and storing them as nine fields would be a second
description of the same objective -- the defect class this project has paid for
at least six times.

======================  =================================================
ask                     field here
======================  =================================================
answer_type             :attr:`ObjectiveContract.answer_type`
target entity, metric   :attr:`ObjectiveContract.subjects` (what the answer
                        must be ABOUT) + :attr:`aggregation` (how they are
                        combined). One field, because a relationship question
                        has TWO targets and no metric, and a scalar question
                        has one of each -- `metric_field` singular cannot hold
                        the first and `target` cannot hold the second.
filters                 :class:`Constraint` with `kind="filter"`
exclusion rules         :class:`Constraint` with `kind="exclusion"`
timeframe               :class:`Constraint` with `kind="timeframe"`
grouping                :attr:`ObjectiveContract.grouping`
units                   :attr:`ObjectiveContract.unit`
output format           :attr:`ObjectiveContract.output_format`
======================  =================================================

A filter, an exclusion and a timeframe are the same shape -- a field, an
operator and a value -- and they are CHECKED identically, by whether the run
touched the field at all. They are reported separately because a reader wants
them separately. One type, three views.

WHAT THIS IS NOT
----------------
It does not block, and `check()` returns findings rather than a verdict. Slots
wired to a veto would be new ways to kill a correct run. It does not
decide whether the metric asked for is the RIGHT metric. And `UNCHECKED` is a
first-class status that is never folded into `satisfied`: a contract whose
unexaminable slots came back green would be decoration, which is the one thing
this item was warned against.
"""
from __future__ import annotations

import logging
import math
import re
import statistics
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Sequence

logger = logging.getLogger("labrynn.objective")

# ======================================================================
# THE VOCABULARY OF ANSWER SHAPES
# ======================================================================
#: What the answer must BE. A shape, never a domain.
#:
#: THE MEMBERSHIP RULE, and it is the only thing that kept this list from
#: becoming a taxonomy of tabular analytics: **a member exists if and only if it
#: carries a check no other member carries.** Two members with the same check
#: are one member wearing two names, and an enum that grows by intuition is how
#: a benchmark's schema acquires a general-sounding name.
#:
#: Read the list for what it can express, not for what it enumerates. A
#: relationship between two variables is `RELATIONSHIP`; whether a published
#: figure reproduces is `AGREEMENT`; which version of a file was used is
#: `ARTIFACT`. None of those three is a tabular aggregation, and an enum that
#: could not say them would be a tabular schema under a general name.
NUMBER = "number"              # a scalar quantity
CATEGORY = "category"          # one value drawn from the data's own domain
SET = "set"                    # several such values, as a list
BOOLEAN = "boolean"            # a yes/no
RELATIONSHIP = "relationship"  # how two or more things move together
AGREEMENT = "agreement"        # whether an observed value matches a stated one
ARTIFACT = "artifact"          # a file, a version, an id, a location
ACCOUNT = "account"            # prose: an explanation, a method, a summary

ANSWER_TYPES = (
    NUMBER, CATEGORY, SET, BOOLEAN, RELATIONSHIP, AGREEMENT, ARTIFACT, ACCOUNT,
)

#: RANKING IS DELIBERATELY ABSENT, and this is the note that stops it being
#: re-added by intuition. An ordered answer's only distinguishable check is that
#: it states an order, and the honest way to test that is an ordinal marker --
#: which fires as a violation on `NL, BE, ES`, a perfectly good top-three that
#: carries its order in the comma. A check that cries wolf on correct answers is
#: deleted by the next person it annoys (LOOP, Gate 1's own note). An ordered
#: answer is a `SET`; add `RANKING` when a consumer can actually verify order,
#: not before.

#: How the subjects are combined into the answer. RECORDED, NEVER CHECKED HERE
#: -- see :func:`check`. This is the slot the objective-drift detector needs:
#: the field result that opened this work reported a TOTAL where a DIFFERENCE
#: was asked for, and no code anywhere held the word "difference".
#:
#: WHY IT IS STILL UNCHECKED, AFTER THE ONE ROUTE THAT LOOKED PROMISING WAS
#: MEASURED AND FAILED. The obvious candidate is not the answer text -- a bare
#: figure never says which operation produced it -- but the RUN'S OPERATIONS:
#: the harness records every tool and every argument, so a contract asking for
#: a minimum against a run that only ever summed looks like a mismatch code
#: could see. It was built as a probe and measured over 93 real
#: (contract, run) pairs assembled from the recorded run corpus and the stored
#: benchmark artifacts. It found ZERO true disagreements and would have
#: reported 10 CORRECT runs as violations. Two structural reasons, neither of
#: them a property of that corpus:
#:
#:   1. **Selection is not a named operation.** "which unit has the longest
#:      AVERAGE duration" contracts to `max`; the run computes a mean and then
#:      reads the top row of a sorted table. The mean is in the arguments, the
#:      max is in nobody's arguments, so the operation bag says `mean` and a
#:      conflict rule fires on a correct run. 10 of the 10 false violations
#:      were this.
#:   2. **Aggregations compose, so the bag holds intermediates.** A count of
#:      matching rows is computed as the `sum` of a boolean; a mean, a share
#:      and a rate are all a sum over a count. The contract names the
#:      aggregation of the ANSWER and the run records the aggregations of its
#:      STEPS, and a bag of intermediates cannot settle a claim about the
#:      final one. Two more false violations appeared as soon as the probe was
#:      given the structured arguments as well.
#:
#: The subset where composition cannot confound -- `median` and `trend`, which
#: no incidental sum or count produces -- occurred 0 times in 95 real
#: questions. A check for a mismatch that never occurs is debt.
#:
#: THE ROUTE THAT DOES WORK, BUILT AND MEASURED THE ROUND AFTER: arithmetic
#: over the CITED OBSERVATION. Hand :func:`check` the TEXT of the observation
#: the answer rests on and it computes `min`, `max`, `sum`, `mean`, `median`
#: and `count` of each column and asks which one the reported figure is. It
#: survives both confounds above, because it asks about the ANSWER'S VALUE
#: rather than about the operation bag, and it keeps this module reading
#: nothing: the CALLER resolves the ref. See :func:`_check_aggregation`.
#:
#: WHERE IT IS DECIDABLE AND WHERE IT IS NOT -- measured against the live
#: provider on two domains sharing no vocabulary, 8 triples and 10 pairs:
#:
#:   * **The answer is a FIGURE.** "the lowest X", "the total X" and "the
#:     average X" contracted to three DISTINCT aggregations in 8 of 8 triples,
#:     `sum` 8/8 and `mean` 8/8. Here the slot names the aggregation of the
#:     answer's own value and the arithmetic settles it.
#:   * **The answer is a LABEL** -- "WHICH unit has the lowest X". Here the
#:     slot records the SUPERLATIVE, not the quantity: 6 of 10 questions
#:     contracted IDENTICALLY with and without the word "average" in them, and
#:     the four that differed only dropped to `none`. So `min` on a category
#:     answer means "a superlative was asked", never "the minimum of the raw
#:     column", and the direction (`min` vs `max`) was right 9/9. The check
#:     therefore verifies only what that supports: the answer must name the
#:     extreme ROW of the cited table. Whether the TABLE holds the right
#:     quantity is a question this contract cannot pose, and inferring it from
#:     the word "average" would fire on every correct lowest-average answer.
#:
#: SO THIS DOES NOT CATCH THE GROUP-THEN-SELECT FAILURE, and that is worth
#: stating plainly because two recorded artifacts are exactly it: a run groups
#: rows, aggregates each group with the WRONG function, then correctly selects
#: the extreme of what it built. Arithmetic over the cited observation reports
#: SATISFIED on both -- correctly, because the answer IS the extreme of the
#: cited column. The error is one level up, in a table the record does not
#: contain, and separating it from the correct answer to the same-contracting
#: question would need a slot for the per-group measure that the contract does
#: not have. That slot gets MEASURED before it is built, the way `choices` was.
#: **AND THAT SLOT IS NOW `select` + `measure`, BELOW.** It was measured first,
#: the way this comment promised: 72 paired extractions, two domains, live
#: provider. `aggregation` is no longer extracted alone -- it is DERIVED from
#: the two when the model leaves it at "none", so its enum, its meaning and
#: every consumer of it are unchanged, and it is now right on the pairs the
#: one-slot form got right one time in three.
AGGREGATIONS = (
    "none", "count", "sum", "mean", "median", "min", "max",
    "share", "rate", "difference", "trend",
)

#: WHICH ROW THE QUESTION SINGLES OUT, independent of what is measured. The
#: half of `aggregation` that is a SELECTION rather than a computation.
SELECTIONS = ("none", "min", "max")

#: THE PER-GROUP SUMMARY THE QUESTION ASKS FOR, before anything is singled out.
#: "the lowest fee" is `select=min, measure=none`; "the lowest AVERAGE fee" is
#: `select=min, measure=mean`. Two questions, two different right answers, and
#: until this slot existed they left identical records -- which is why a run
#: that averaged where it should have selected could not be told from a run
#: that did exactly what was asked.
#:
#: WHY TWO SLOTS AND NOT A WIDER ENUM, measured rather than assumed. The
#: one-slot form was asked both questions three times each in two domains:
#: **6 of 10 pairs contracted IDENTICALLY** and the four that differed only
#: dropped to `none`. The two-slot form, same provider, 12 pairs x 3 repeats
#: x 2 domains -- the measurement is in `ledgers/BUILD_SELECTMEASURE.md` §2 and
#: the headline is that the pair SEPARATES where the single slot collapsed.
#:
#: NOT `dataset_spec.Metric.measure`, which names the COLUMN being measured.
#: Here it names the FUNCTION applied per group. Same word, two modules, two
#: meanings; neither reads the other.
MEASURES = ("none", "count", "sum", "mean", "median", "min", "max")

#: The measures under which a selected value is still an ELEMENT of the column
#: it came from. `min` and `max` of a group are members of the group; a mean, a
#: median, a sum and a count are computed and need not be. **This is the only
#: bit of `measure` the check consumes**, and it is measured separately from
#: the slot's literal value for a reason: the extractor sometimes echoes the
#: selection into the measure (`select=min, measure=min` on "the lowest fee"),
#: which is wrong as a slot value and CORRECT as this bit -- the min of the
#: per-group minima is the min of the column. §2 reports both rates.
_ELEMENT_MEASURES = frozenset({"none", "min", "max"})

#: Neither `select` nor `measure` recorded. **Distinguishable from "none" on
#: purpose**: "the question fixed no per-group measure" is a fact about the
#: question, and "we do not know what the question fixed" is a fact about us.
#: A contract filed before these slots existed, rebuilt through `from_dict`,
#: carries this -- reading it as "none" would silently promise that a question
#: nobody asked this of asked for raw values.
UNRECORDED = ""

#: The SHAPE the answer is asked to arrive in. Not styling -- each of these has
#: a structural test, except `prose`, which has none and says so.
VALUE_ONLY = "value_only"          # the value and nothing else
VALUE_WITH_LABEL = "value_with_label"  # the value, named
LIST = "list"                      # several items, delimited
TABLE = "table"                    # rows and columns
PROSE = "prose"                    # sentences
OUTPUT_FORMATS = (VALUE_ONLY, VALUE_WITH_LABEL, LIST, TABLE, PROSE)

#: Operators a constraint can carry. Small on purpose: a constraint is checked
#: by whether the run touched its FIELD, so the operator is for the reader and
#: for whoever builds the answer, not for the check.
OPS = ("eq", "ne", "in", "not_in", "gt", "lt", "ge", "le", "between", "contains")

FILTER, EXCLUSION, TIMEFRAME = "filter", "exclusion", "timeframe"
CONSTRAINT_KINDS = (FILTER, EXCLUSION, TIMEFRAME)

# ======================================================================
# CHECK STATUSES
# ======================================================================
SATISFIED = "satisfied"
VIOLATED = "violated"
#: NOT a pass. The slot was recorded and this module could not examine it --
#: either because nothing it needs was supplied, or because the slot is not
#: mechanically examinable at all. Folding this into `satisfied` is the failure
#: this status exists to prevent: a nine-slot contract reporting nine greens on
#: three real checks is worse than three checks honestly labelled.
UNCHECKED = "unchecked"
STATUSES = (SATISFIED, VIOLATED, UNCHECKED)


@dataclass(frozen=True)
class Constraint:
    """A filter, an exclusion or a timeframe. One shape, because they are one.

    `field` is the only part the check uses, and that is not a shortcut: this
    module cannot see the rows, so it cannot tell whether `month == "March"`
    was applied correctly. It can tell whether the run touched `month` at all,
    and a run that never touched the field it was told to filter on has not
    answered the question whatever number it produced.
    """

    field: str
    op: str = "eq"
    value: str = ""
    kind: str = FILTER

    def __str__(self) -> str:
        return f"{self.field} {self.op} {self.value}".strip()


@dataclass(frozen=True)
class SlotCheck:
    """One slot's verdict, naming the slot and what was compared."""

    slot: str
    status: str
    detail: str = ""

    def __str__(self) -> str:
        return f"{self.slot}: {self.status} -- {self.detail}"


@dataclass(frozen=True)
class ObjectiveContract:
    """What the answer has to be, filed before the evidence exists.

    `parsed` is False for a contract nobody extracted -- no provider, or an
    extraction that failed. Every check on an unparsed contract returns
    `UNCHECKED`, which is the honest reading: we do not know what was asked in
    any form code can compare against.
    """

    question: str
    answer_type: str = ACCOUNT
    subjects: tuple[str, ...] = ()
    aggregation: str = "none"
    #: See :data:`SELECTIONS`, :data:`MEASURES` and :data:`UNRECORDED`. Default
    #: `UNRECORDED`, not "none": a hand-built or restored contract has not said
    #: the question fixed no measure, it has said nothing.
    #:
    #: **AND `select` IS THE PRECEDENCE OVER `grouping`.** Two slots carry one
    #: fact -- how many results the answer holds -- and until this was written
    #: down they disagreed in silence. Measured over the 54 recorded
    #: objective-check records in the live store: all 6 contracts with
    #: `select` in (`min`, `max`) ALSO filed a non-empty `grouping` and
    #: `output_format: value_only`, because "which X has the lowest mean Y"
    #: groups by X on the way to ONE answer. The rule, and every reader in
    #: this module shares this one spelling of it:
    #:
    #:     `grouping` commits the ANSWER to one result per group only when the
    #:     question singles out no row. When `select` is `min` or `max` the
    #:     grouping is the INTERMEDIATE the summary was computed over, and the
    #:     answer owes exactly one result.
    #:
    #: `UNRECORDED` is neither: a restored contract has not said which of the
    #: two its grouping is, and :func:`_check_breakdown` reports that rather
    #: than guessing. See :meth:`__str__` and :func:`_check_breakdown`.
    select: str = UNRECORDED
    measure: str = UNRECORDED
    unit: str = ""
    output_format: str = PROSE
    constraints: tuple[Constraint, ...] = ()
    grouping: tuple[str, ...] = ()
    parsed: bool = False
    #: Why a slot is not what the model said: a demotion, an unknown field, a
    #: dropped value. Reasons, in the order they were decided.
    notes: tuple[str, ...] = field(default_factory=tuple)

    # -- the three views of `constraints` ------------------------------
    @property
    def filters(self) -> tuple[Constraint, ...]:
        return tuple(c for c in self.constraints if c.kind == FILTER)

    @property
    def exclusions(self) -> tuple[Constraint, ...]:
        return tuple(c for c in self.constraints if c.kind == EXCLUSION)

    @property
    def timeframe(self) -> tuple[Constraint, ...]:
        return tuple(c for c in self.constraints if c.kind == TIMEFRAME)

    @property
    def fields(self) -> tuple[str, ...]:
        """Every field name this objective commits the run to touching.

        Subjects, constraint fields and grouping, de-duplicated in the order a
        reader meets them. This is what a router or a drift detector wants, and
        computing it here is what stops three consumers computing it three ways.
        """
        seen: list[str] = []
        for name in (*self.subjects, *(c.field for c in self.constraints), *self.grouping):
            if name and name not in seen:
                seen.append(name)
        return tuple(seen)

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answerType": self.answer_type,
            "subjects": list(self.subjects),
            "aggregation": self.aggregation,
            "select": self.select,
            "measure": self.measure,
            "unit": self.unit,
            "outputFormat": self.output_format,
            "constraints": [
                {"field": c.field, "op": c.op, "value": c.value, "kind": c.kind}
                for c in self.constraints
            ],
            "grouping": list(self.grouping),
            "parsed": self.parsed,
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ObjectiveContract":
        """Rebuild a stored contract, so the contract filed is the one checked.

        Re-extracting from the question instead would produce a DIFFERENT
        contract under the same run and quietly void the pre-registration --
        `planner.Plan.from_dict` carries the same warning for the same reason.
        """
        return cls(
            question=str(d.get("question") or ""),
            answer_type=_one_of(d.get("answerType"), ANSWER_TYPES, ACCOUNT),
            subjects=_strings(d.get("subjects")),
            aggregation=_one_of(d.get("aggregation"), AGGREGATIONS, "none"),
            # A CONTRACT FILED BEFORE THESE SLOTS EXISTED HAS NEITHER KEY, and
            # it comes back `UNRECORDED` rather than "none" -- see
            # :data:`UNRECORDED`. Every stored contract in the project predates
            # them, so this is the common path, not the edge.
            select=_one_of(d.get("select"), SELECTIONS, UNRECORDED),
            measure=_one_of(d.get("measure"), MEASURES, UNRECORDED),
            unit=str(d.get("unit") or ""),
            output_format=_one_of(d.get("outputFormat"), OUTPUT_FORMATS, PROSE),
            constraints=tuple(
                Constraint(
                    field=str(c.get("field") or ""),
                    op=_one_of(c.get("op"), OPS, "eq"),
                    value=str(c.get("value") or ""),
                    kind=_one_of(c.get("kind"), CONSTRAINT_KINDS, FILTER),
                )
                for c in (d.get("constraints") or [])
                if str(c.get("field") or "")
            ),
            grouping=_strings(d.get("grouping")),
            parsed=bool(d.get("parsed")),
            notes=_strings(d.get("notes")),
        )

    def requirement(self) -> str:
        """The contract as a REQUIREMENT a model can act on, in plain words.

        `__str__` is a pipe-delimited LOG form -- `answer: <type> | about
        <subject> | as a <aggregation> | per <group>` -- and it is right for a
        verdict line, a ledger and `api/runs.py`. It is wrong for a prompt, and
        shipping it to one cost a real answer:

        MEASURED on a review run. `b303f24` put `str(self)` in the prompt under
        "THE ANSWER HAS TO BE:", and the model returned that pipe-delimited
        string verbatim as its ANSWER -- the figures it had correctly computed
        gone, the template echoed. That is not the model misreading: told the
        answer "has to be" a pipe-delimited string, returning one is the
        obedient reading. **The prompt asked for a syntax the harness did not
        mean.**

        So this says what the answer must ESTABLISH, as prose, with no
        delimiter to copy and no colon-keyed fields to fill in. It names the
        measure, the grouping, the unit and the restrictions, because those are
        the slots `check()` scores -- one vocabulary, two renderings, and
        neither is a second opinion about what was asked.

        `""` when nothing was parsed, so the caller's `parsed` guard and this
        agree rather than the caller having to know about "NOT PARSED".
        """
        if not self.parsed:
            return ""
        parts: list[str] = []
        what = ", ".join(self.subjects) if self.subjects else "the figure asked for"
        if self.aggregation != "none":
            parts.append(f"report the {self.aggregation} of {what}")
        else:
            parts.append(f"report {what}")
        if self.grouping:
            # The same precedence `__str__` and `check()` apply: a question
            # that singles out one row groups on the WAY to one answer, and
            # saying "for each" there would ask for a breakdown it does not owe.
            if self.select not in (UNRECORDED, "none"):
                parts.append(
                    f"computed per {', '.join(self.grouping)} and then reduced to "
                    f"the {self.select}")
            else:
                parts.append(f"for each {', '.join(self.grouping)}")
        if self.unit:
            parts.append(f"expressed in {self.unit}")
        for c in self.constraints:
            text = str(c).strip()
            if text:
                parts.append(f"restricted to {text}")
        sentence = ", ".join(parts) + "."
        return sentence[0].upper() + sentence[1:]

    def __str__(self) -> str:
        if not self.parsed:
            return f"objective NOT PARSED: {self.question[:80]}"
        bits = [f"answer: {self.answer_type}"]
        if self.subjects:
            bits.append("about " + ", ".join(self.subjects))
        if self.aggregation != "none":
            bits.append(f"as a {self.aggregation}")
        # Only when it says something the derived `aggregation` above cannot:
        # a per-group summary AND a selection over it are two facts and the one
        # word can only carry one of them.
        if (self.measure not in (UNRECORDED, "none")
                and self.select not in (UNRECORDED, "none")):
            bits.append(f"{self.measure} per group, then the {self.select}")
        if self.unit:
            bits.append(f"in {self.unit}")
        for c in self.constraints:
            bits.append(f"{c.kind}: {c}")
        if self.grouping:
            # THE SAME PRECEDENCE THE CHECK APPLIES, so a reader of the
            # sentence and a reader of the verdict are told the same thing.
            # "per loft" on a question that singles out one loft reads as a
            # breakdown the answer owes, and it is not one.
            bits.append(
                ("summarised per " if self.select not in (UNRECORDED, "none")
                 else "per ") + ", ".join(self.grouping))
        return " | ".join(bits)


# ======================================================================
# SMALL HELPERS
# ======================================================================
def _one_of(raw: Any, allowed: Sequence[str], fallback: str) -> str:
    value = str(raw or "").strip().lower()
    return value if value in allowed else fallback


def _strings(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()
    out: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text)
    return tuple(out)


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", str(text).lower()) if t]


def _key(text: str) -> str:
    """A name compared on letters and digits only.

    A contract writes `order_value`, a profile writes `Order Value` and a step
    argument writes `orderValue`. Three spellings of one field, and a coverage
    check that missed two of them would report a correct run as ignoring its
    own filter.
    """
    return "".join(_tokens(text))


def _covered(name: str, haystack: Sequence[str]) -> bool:
    """Does `name` appear among these terms?

    Substring on the normalised key, so `month` is found inside
    `transaction_month` -- the contract names the concept and the data names
    the column, and requiring them to be identical would fail on every real
    schema.
    """
    key = _key(name)
    if not key:
        return False
    return any(key in _key(term) for term in haystack)


#: PUBLIC NAMES for the two name primitives above, and the only reason they
#: exist: `scout_contract` addresses an acquired cell by (entity, period, field)
#: and has to answer "is this the same name" for every one of the three. That
#: question has exactly one right answer in this project and it is `_key` /
#: `_covered` -- a contract writes `order_value`, a profile writes `Order Value`
#: and a step argument writes `orderValue`. A second spelling over there would
#: be this repository's dominant defect: a fact in two places, one of them the
#: truth and the other what the system acts on.
#:
#: Aliases rather than renames, so the sixty-odd call sites in this module and
#: every test that reaches a private name are untouched. Nothing above moves.
name_key = _key
covers_name = _covered


def _phrase_covered(phrase: str, haystack: Sequence[str]) -> bool:
    """Does any DISTINCTIVE word of this phrase appear among these terms?

    The looser rule, used for subjects only. See `_DISTINCTIVE_CHARS` below for
    the two measured cases that made the strict rule wrong here.

    TWO ROUTES, AND THE SECOND ONE IS WHY THE FLOOR CAN STAY AT 4.

    * a word at or above the floor is looked for as a SUBSTRING, as before;
    * a word of ANY length is looked for as a WHOLE TERM -- `_key(word)` equal
      to `_key(term)`, not inside it.

    An abbreviated column name is ordinary data (`sac`, `swe`, `roi`, `bmi`,
    `ph`, `vin`, `sku`), and the floor cannot see one: it drops every word
    shorter than four characters before the search, so a subject spelled
    `ACI option` against a run that grouped by the column `aci` was reported
    as a subject the run never mentioned. That was measured on a real run
    (`field_t5h`) and it is 7 of 59 violations over the corpus in
    `BUILD_ALIAS.md` §2.

    THE FLOOR IS NOT THE FIX AND IT DOES NOT MOVE, because the two routes fail
    differently. The measured argument for 4 is entirely about the SUBSTRING
    route: a bare `set` is inside 74 of 93 recorded run-term bags, `for` 46,
    `are` 39, and a subject carrying any of them would be covered by a word
    that means nothing. NONE of that reaches equality. `set` is equal to a term
    only when the run's vocabulary holds a thing called `set`; `the` only when
    a column is named `the`. So the short word is admitted on the one test that
    cannot be carried by an accident of spelling, and the floor keeps guarding
    the route that can.
    """
    if _covered(phrase, haystack):
        return True
    words = _tokens(phrase)
    if any(_covered(w, haystack) for w in words if len(w) >= _DISTINCTIVE_CHARS):
        return True
    keys = {_key(term) for term in haystack}
    return any(w in keys for w in words)


def _words_of(texts: Sequence[str]) -> set[str]:
    """Every whole word in these texts, for the two whole-word tests below."""
    out: set[str] = set()
    for text in texts:
        out.update(_tokens(text))
    return out


def _spelled_out_in(name: str, words: set[str]) -> bool:
    """Is every word of this NAME present, as a whole word, in that vocabulary?

    Not `_covered`: this asks whether somebody actually SAID the name, so a
    fragment is not an answer. `date` is not said by "candidate", and
    `merchant_name` is not said by a text that only says "merchant".
    """
    parts = _tokens(name)
    return bool(parts) and all(p in words for p in parts)


#: A subject is a PHRASE and a field name is a NAME, so they are matched
#: differently, and this is the measured reason rather than a preference.
#:
#: `parse` records subjects in the question's own words -- "courier spend",
#: "nut-cracking efficiency of western chimpanzees" -- while a run's terms carry
#: the data's words. Requiring the whole phrase would report EVERY correct run
#: as having ignored its own subject: the first was reported missing against a
#: run whose terms said `sum of spend`, and the second could not match anything
#: any dataset would ever be called. So a subject is covered when any word of it
#: long enough to be distinctive is covered.
#:
#: Four characters, and it is a floor not a tuning knob: it is the shortest word
#: that is not a preposition, an article or a conjunction. Constraint fields keep
#: the strict whole-key rule, because a field name is a name and matching one on
#: a fragment is how a check stops meaning anything.
#:
#: LOWERING IT TO 3 WAS PROPOSED TWICE AND MEASURED ONCE. Two ledgers blamed
#: this constant for a false negative on a recorded run -- a three-character
#: column name reading as uncovered -- and both named the same two words. On
#: that artifact today, with the contract re-extracted, BOTH ARE UNAFFECTED BY
#: THE FLOOR AT 4, AT 3 AND AT 2:
#:
#:   * the abbreviation case is not a short-word case at all. The subject is
#:     spelled out in the question and abbreviated in the data, so the phrase
#:     has no three-character word to admit; every word in it is nine
#:     characters or more and none of them is in the run's terms. Lowering the
#:     floor cannot reach it. An abbreviation is a SYNONYM problem.
#:   * the other was a field the contract no longer extracts.
#:
#: What the floor actually buys, measured over 109 subject checks built from
#: real contracts against the runs that answered them: moving 4 -> 3 recovers
#: exactly ONE, and 3 -> 2 recovers none. Against that, of the 41 distinct
#: three-character words in a 450-question corpus the six most frequent are
#: `the` (in 96% of questions), `for` (54%), `and` (20%), `are` (18%), `one`
#: and `use`; and because `_covered` matches on a SUBSTRING, a bare `set`
#: matches 74 of those 93 run-term bags, `for` 46 and `are` 39. One subject
#: phrase containing any of them would be carried in most runs by a word that
#: means nothing -- a check that cannot fail, which this module has already
#: deleted once from `_DIRECTION`.
#:
#: One recovery in 109 is under this system's own noise floor (three tasks in
#: ten), and the bigger term has since been taken. `agent_loop._run_terms` used
#: to keep only `str`/`int`/`float` argument values, so a column named inside a
#: structured argument read as untouched; BUILDER-G1 widened it to flatten a
#: structured argument into its scalars. MEASURED over 113 (contract, run)
#: pairs -- contracts parsed once and shared by both sides, this module loaded
#: from a detached worktree so that only `_run_terms` varied:
#:
#:     subject checks     138    violated  54 -> 48
#:     constraint checks   90    violated  44 -> 36
#:     cleared 14   newly violated 0   other status changes 0
#:
#: Fourteen, against this floor's one. The prediction in the old text was 7+7;
#: the measured split was 6+8, the same total. The floor is still the small
#: term, and it is still 4 for the reasons above.
#:
#: WHAT THE WIDENING DID NOT FIX, and it is this floor's own exposure: a
#: four-character distinctive word matches as a SUBSTRING, so the subject
#: `voice_part` is covered by the column `departed_at`. Measured on
#: `loop-5a2e5c49aa`, which touched neither. It clears through
#: `ledger.known_columns()` at HEAD as well, so it is NOT new -- but a longer
#: haystack meets it more often, and whoever narrows `_phrase_covered` to
#: whole-token matching should start there.
#:
#: STILL TRUE, AND STILL NOT FIXED. `_phrase_covered('voice_part',
#: ['departed_at'])` is True at this commit -- executed, not assumed. The
#: whole-term route added beside the substring route does not reach it, and
#: deliberately: whole-term EQUALITY would not carry `part` either, but
#: REPLACING the substring route with it is a NARROWING, and a narrowing turns
#: SATISFIED rows into VIOLATED ones, which is the direction that cries wolf.
#: Both sizes are measured over the same 127 (contract, run) pairs:
#:
#:     violations false for want of a WIDER match      24 of 59
#:     subject SATISFIEDs resting on the substring
#:       route ALONE -- what a narrowing would flip     8 of 141  (5.7%)
#:
#: The 24 are adjudicated one by one in `BUILD_ALIAS.md` §2; the 8 are not,
#: and an unknown fraction of them are correct matches that a narrowing would
#: newly accuse. So the round that had to choose widened, where the error
#: direction was known. Narrowing is still available, and it wants that
#: adjudication -- 8 rows, by hand -- before it ships, not after.
_DISTINCTIVE_CHARS = 4

_DIGIT = re.compile(r"\d")
#: A path, an extension or an opaque id. Language-free on purpose -- an artifact
#: answer is the one shape that must not depend on what language the user wrote
#: the question in.
_ARTIFACT_SHAPE = re.compile(r"[/\\]|\.[A-Za-z][A-Za-z0-9]{1,5}\b|\b[0-9a-f]{7,}\b")
_LIST_SHAPE = re.compile(r"[,;\n]|\band\b")
_TABLE_SHAPE = re.compile(r"\|.*\|")

#: THE TWO ENGLISH VOCABULARIES IN THIS MODULE, both small, both named here so
#: the limit is visible rather than buried. Everything else -- numerals, paths,
#: delimiters, field coverage -- is language-free.
#:
#: The limit, stated: a `boolean` or `agreement` answer written in another
#: language checks as `UNCHECKED`, not as violated. Cry-wolf on a correct answer
#: is the failure mode this module must not have, so an unrecognised polarity is
#: reported as unexamined rather than wrong.
_AFFIRM = frozenset({"yes", "true", "does", "do", "is", "are", "was", "were",
                     "can", "will", "confirmed", "reproduces", "matches",
                     "agrees", "consistent", "supported"})
_DENY = frozenset({"no", "not", "false", "cannot", "doesn", "isn", "aren",
                   "wasn", "weren", "won", "never", "fails", "differs",
                   "diverges", "inconsistent", "unsupported", "contradicts",
                   "unable", "inapplicable"})
#: How two things move together. A direction, not a magnitude.
#:
#: EVERY MEMBER HERE CARRIES DIRECTION ON ITS OWN. `with`, `against` and `per`
#: were in this set and are not any more: they appear in nearly every English
#: sentence, so the check they were part of could never fail, and a check that
#: cannot fail is not a check. The null answers are here on purpose -- "no
#: association" is a direction, and the honest one.
_DIRECTION = frozenset({"increase", "increases", "increased", "increasing",
                        "decrease", "decreases", "decreased", "decreasing",
                        "rise", "rises", "rising", "fall", "falls", "falling",
                        "higher", "lower", "greater", "less", "fewer",
                        "positive", "negative", "inverse", "inversely",
                        "proportional", "associated", "association",
                        "correlated", "correlation", "predicts", "predicted",
                        "stronger", "weaker", "longer", "shorter",
                        "none", "unrelated", "independent", "flat", "null"})


def _polarity(answer: str) -> Optional[bool]:
    """True, False, or None for "this text states no polarity"."""
    words = set(_tokens(answer))
    if words & _DENY:
        return False
    if words & _AFFIRM:
        return True
    return None


# ======================================================================
# THE CITED OBSERVATION, AS ARITHMETIC
# ======================================================================
#: A table declared by an observation, e.g. ``rows[6]{unit,hours}:`` followed by
#: its rows. Every tool in this project that returns rows writes this header,
#: and a markdown pipe table and a bare CSV block are normalised into the same
#: shape by :func:`_tables`. Deliberately not a parser for arbitrary prose: a
#: table this cannot read is UNCHECKED, which is the honest status for it.
_TABLE_HEADER = re.compile(r"\{([^{}\n]{2,400})\}\s*:\s*$")
#: One figure in an answer. Thousands separators survive; a trailing period does
#: not, because "the total is 47." is a sentence and 47 is the figure.
_FIGURE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_RULE_CELL = re.compile(r"^:?-{2,}:?$")


def _as_float(cell: str) -> Optional[float]:
    text = str(cell).strip().replace(",", "")
    if not text or not _DIGIT.search(text):
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _tables(text: str) -> list[dict[str, tuple[str, ...]]]:
    """Every column-per-name table this observation text declares.

    THREE WRITTEN SHAPES, ONE SCANNER, because they are one shape once the
    delimiters are normalised: a tool's ``name[n]{a,b}:`` block, a markdown pipe
    table, and a bare comma-separated block whose first line is its header. A
    fourth shape is not added speculatively -- an unreadable observation is
    UNCHECKED and says so, which costs a miss and never a false alarm.
    """
    tables: list[dict[str, tuple[str, ...]]] = []
    cols: Optional[list[str]] = None
    rows: list[list[str]] = []

    def close() -> None:
        nonlocal cols, rows
        if cols and rows:
            tables.append({name: tuple(r[i] for r in rows)
                           for i, name in enumerate(cols)})
        cols, rows = None, []

    for raw in str(text or "").splitlines():
        line = raw.strip()
        if line.startswith("|") and line.endswith("|") and len(line) > 2:
            line = ",".join(p.strip() for p in line[1:-1].split("|"))
        header = _TABLE_HEADER.search(line)
        if header:
            close()
            names = [c.strip() for c in header.group(1).split(",")]
            if len(names) > 1 and len(set(names)) == len(names) and all(names):
                cols, rows = names, []
            continue
        cells = [c.strip() for c in line.split(",")]
        if all(_RULE_CELL.match(c or "-") for c in cells):
            continue  # a markdown rule row
        if cols is not None and len(cells) == len(cols):
            rows.append(cells)
            continue
        close()
        # A bare CSV header: several distinct non-numeric names on one line.
        if (len(cells) > 1 and len(set(cells)) == len(cells)
                and all(c and _as_float(c) is None and len(c) <= 64 for c in cells)):
            cols, rows = cells, []
    close()
    return tables


#: The members of `AGGREGATIONS` that are a function of ONE column, so the
#: only ones arithmetic over a cited table can settle. `share`, `rate`,
#: `difference` and `trend` each need a denominator, a second column or an
#: order the table does not carry, and asking for one of them is UNCHECKED.
_COLUMN_FUNCTIONS = frozenset({"min", "max", "sum", "mean", "median", "count"})


def _aggregates(values: Sequence[float]) -> dict[str, float]:
    """Every aggregation of one column that is a function of the column alone.

    `share`, `rate`, `difference` and `trend` are absent because none of them is:
    each needs a second column, a denominator or an order the table does not
    carry. Asked for one of those, the check reports UNCHECKED rather than
    computing something adjacent to it.
    """
    return {
        "min": min(values),
        "max": max(values),
        "sum": math.fsum(values),
        "mean": math.fsum(values) / len(values),
        "median": float(statistics.median(values)),
        "count": float(len(values)),
    }


#: How many recorded values of a column it takes before this module will claim
#: to know the GRAIN that column is written at. A dataset profile records five
#: sample values plus a min and a max, so a profiled numeric column clears this
#: comfortably and a table that happens to mention one number does not.
_GRAIN_EVIDENCE = 3


def _decimals(cell: str) -> Optional[int]:
    """Decimal places this literal is written to, trailing zeros ignored.

    LEXICAL, NOT ARITHMETIC, and deliberately: `8.4700` and `8.47` are the same
    value at the same grain, and a float round-trip would put a tail on both.
    Scientific notation returns None -- its grain is not on the page.
    """
    text = str(cell).strip().replace(",", "")
    if not text or "e" in text.lower() or _as_float(text) is None:
        return None
    if "." not in text:
        return 0
    return len(text.split(".", 1)[1].rstrip("0"))


def _grain(sources: Sequence[str]) -> dict[str, int]:
    """The decimal grain each SOURCE column is recorded at, by column name.

    Read out of the dataset profiles the caller hands in -- their per-column
    row carries `sampleValues`, `min` and `max`, which are seven literal values
    the column actually takes. `mean` is read by NOBODY here: it is itself a
    computed number and would teach this function that the column holds
    computed numbers. The profile's `previewRows` block is not read either,
    and that is the same rule rather than an oversight: it has no `name`
    column, so it is indistinguishable from any other result table, and the
    paragraph below is about exactly that.

    ONLY THE PROFILE'S OWN COLUMN TABLE IS READ, and that is not fastidiousness
    -- it is the bug this function shipped with for ten minutes. A run's DERIVED
    tables are filed under the same evidence kind as the profile of the file
    they came from, so a caller selecting sources by kind hands in the computed
    table too. Read as a grain source it teaches this function that the source
    column holds ten-decimal numbers, and the check it feeds then certifies the
    exact table it exists to catch. A grain may come from a row of
    `columns[n]{name,type,sampleValues,...}` and from nowhere else.

    A column is only recorded once :data:`_GRAIN_EVIDENCE` of its literals have
    been seen, so a single stray figure cannot set a grain that then refuses a
    correct answer.
    """
    seen: dict[str, list[int]] = {}

    def note(name: str, cells: Iterable[str]) -> None:
        key = _key(str(name))
        if not key:
            return
        for cell in cells:
            for part in str(cell).split("|"):
                places = _decimals(part)
                if places is not None:
                    seen.setdefault(key, []).append(places)

    for chunk in sources:
        for table in _tables(chunk):
            names = table.get("name")
            if not names or not ("sampleValues" in table or "min" in table):
                continue
            # A profile's column table: one ROW per column of the file.
            for i, raw in enumerate(names):
                note(raw, [table[f][i] for f in ("sampleValues", "min", "max")
                           if f in table and i < len(table[f])])
    return {name: max(places) for name, places in seen.items()
            if len(places) >= _GRAIN_EVIDENCE}


def _states(reported: float, printed: str, computed: float) -> bool:
    """Is `computed` the figure the answer printed, at the precision it printed?

    THE TOLERANCE IS THE ANSWER'S OWN PRECISION, not a constant. A run that
    records 8666.418300000001 and writes "8666.42" has stated the same figure to
    fewer digits, and a check that called that a different quantity would fire
    on every correctly rounded answer in the corpus. The gate's own grounding
    judgement says the same thing in the same words, so this agrees with it by
    construction rather than by coincidence.
    """
    places = len(printed.split(".")[1]) if "." in printed else 0
    return abs(reported - computed) <= max(0.5 * 10 ** (-places),
                                           abs(reported) * 1e-9)


# ======================================================================
# THE CHECKS
# ======================================================================
def check(
    contract: ObjectiveContract,
    answer: str,
    *,
    run_terms: Iterable[str] = (),
    cited: Iterable[str] = (),
    sources: Iterable[str] = (),
) -> tuple[SlotCheck, ...]:
    """Compare a finished answer against the contract filed before the run.

    `run_terms` is every string the RUN actually touched -- step arguments,
    column names, evidence labels, file paths. The caller supplies them; this
    module deliberately reaches into nothing, so it cannot be broken by a change
    to the loop and cannot be accused of a second reading of the run's history.

    THE TWO FAMILIES OF CHECK, because they have different powers:

    * **shape**, over the answer text alone -- `answer_type`, `unit`,
      `output_format`. These work with no run history at all.
    * **coverage**, over `run_terms` -- `subjects`, every `Constraint`,
      `grouping`. These ask whether the run touched the field the question
      committed it to, and without `run_terms` they are `UNCHECKED`, not passed.
    * **arithmetic**, over `cited` -- `aggregation`. `cited` is the TEXT of the
      observations the answer rests on, resolved by the caller (the gate's
      `supporting_ref`, a declared binding, or the run's last observations).
      Without it the slot is `UNCHECKED`, not passed, exactly as before. The
      caller resolves refs so this module still reads nothing.
    * **breakdown**, over the answer text alone -- whether an answer that was
      to hold one result per group holds more than one at all. Separate from
      the `grouping` coverage check, which asks only whether the RUN reached
      the field, and separate from `output_format`, which a one-row table
      satisfies.
    * **elementhood**, over `cited` AND `sources` -- `measure`. `sources` is
      the text of the DATASET PROFILES the run recorded, which state what each
      source column actually holds. Selected under `measure: none` the answer's
      table must contain values that column could hold; computed under a
      `measure` it need not. Without profiles the slot is `UNCHECKED`.

    Nothing here blocks. The return is findings; deciding what a finding means
    for certification belongs to the relevance gate, which has its own
    paired-judgement discipline.
    """
    text = str(answer or "")
    terms = [str(t) for t in run_terms if str(t or "").strip()]

    if not contract.parsed:
        return (SlotCheck(
            "contract", UNCHECKED,
            "the objective was never parsed, so there is nothing to check against",
        ),)

    out: list[SlotCheck] = [_check_shape(contract, text)]
    out.append(_check_unit(contract, text))
    out.append(_check_output_format(contract, text))
    out.extend(_check_coverage(contract, text, terms))
    chunks = [str(c) for c in cited if str(c or "").strip()]
    out.append(_check_aggregation(contract, text, chunks))
    out.append(_check_measure(
        contract, chunks, [str(s) for s in sources if str(s or "").strip()]))
    # A NEW ROW, NOT A NEW SLOT AND NOT A NEW SCHEMA PROPERTY. Every consumer
    # of this return iterates the rows and renders by status, so the verdict
    # reaches the relevance gate, the certification badge, the durable record
    # and the frontend panel without a byte of prompt. Headroom is 36 tokens;
    # this costs nought.
    out.append(_check_breakdown(contract, text))
    return tuple(out)


def _check_measure(
    contract: ObjectiveContract, cited: Sequence[str], sources: Sequence[str],
) -> SlotCheck:
    """Was the answer SELECTED from the data, when the question asked for that?

    THE FAILURE, IN ONE SENTENCE. A run is asked which unit had the lowest
    reading, groups the rows, takes the MEAN of each group, picks the lowest of
    those and answers with a unit's name. Every step is real and the cited
    table backs the answer exactly, so `_check_aggregation` says SATISFIED --
    correctly, because the answer IS the minimum of the column it cites. The
    question asked for the lowest reading; it was handed the lowest average
    reading, and those are different units whenever one unit is erratic.

    WHY THE TWO-SLOT CONTRACT MAKES THAT DECIDABLE AND THE ONE-SLOT ONE COULD
    NOT. `aggregation: min` says only "a superlative was asked". `select: min,
    measure: none` says "the smallest, of the recorded values themselves" --
    and a smallest recorded value is an ELEMENT of its column. A mean is not.
    So the question becomes arithmetic: can the source column hold the numbers
    the cited table is made of?

    WHAT IT COMPARES, AND WHY IT IS FILTER-PROOF. The GRAIN: the number of
    decimal places the source column's own recorded values are written to,
    taken from the dataset profile. A filter cannot add decimal places to a
    column and neither can a selection; only a computation can. That matters
    because every other tell tried here dies on filters -- a filtered minimum
    is legitimately larger than the column minimum, and a per-group table
    legitimately has one row per group whichever function built it.

    IT DECIDES ON :data:`_ELEMENT_MEASURES`, NEVER ON THE SLOT'S LITERAL VALUE,
    and that distinction is the measurement rather than a nicety. The extractor
    fills `measure` exactly right 83% of the time and fills this BIT right 100%
    of the time, because every miss is the same one: it echoes the selection
    into the measure, writing `measure=min` on "the lowest reading". As a slot
    value that is wrong; as a prediction about the answer it is right, since
    the minimum of the per-group minima IS the minimum of the column. A check
    wired to `measure == "none"` would be wired to the 83% number -- and it
    was, for one commit, which is how the recorded case that motivated the
    whole slot came back UNCHECKED on a live extraction that had understood
    the question perfectly.

    IT FIRES ONLY WHEN **EVERY** VALUE IS OFF-GRAIN, and that is the whole
    false-positive discipline. A column with mixed precision can produce one
    selected value finer than the profile happened to sample; it cannot produce
    a table in which NOT ONE value is a number the column can hold. That costs
    misses -- a mean lands on the grain often enough -- and a miss here is an
    UNCHECKED, while a false positive is a correct answer called wrong on a
    check the relevance gate reads.
    """
    if contract.measure == UNRECORDED:
        return SlotCheck("measure", UNCHECKED,
                         "not recorded: this contract was filed before the "
                         "slot existed, or the extraction did not fill it")
    unchecked = (lambda why: SlotCheck(
        "measure", UNCHECKED,
        f"recorded as {contract.measure!r} and NOT checked: {why}"))

    if contract.measure not in _ELEMENT_MEASURES:
        return unchecked("the question fixed a per-group summary that computes "
                         "a new value, and a table showing only the result "
                         "cannot say which function built it")
    if contract.select in (UNRECORDED, "none"):
        return SlotCheck("measure", UNCHECKED,
                         "the question fixed no per-group summary and singles "
                         "out no row, so nothing here is selected from anything")
    if not cited:
        return unchecked("no cited observation was supplied, so there is no "
                         "table to test for selected values")
    if not sources:
        return unchecked("no source profile was supplied, so what the source "
                         "column can hold is unknown")

    grain = _grain(sources)
    if not grain:
        return unchecked("no source profile records enough literal values of "
                         "any column to say what grain it is written at")

    # EVERY matched column, and a violation outranks a satisfied one. More
    # than one cited observation can carry the same column -- a profile's own
    # preview rows beside the table the answer was read off -- and the first
    # one encountered is an accident of ordering, not a verdict. A run that
    # cited a raw extract AND a synthesised table still answered from the
    # synthesised one.
    settled: Optional[SlotCheck] = None
    for table in (t for chunk in cited for t in _tables(chunk)):
        for name, cells in table.items():
            places = grain.get(_key(name))
            if places is None or len(cells) < 2:
                continue
            seen = [_decimals(c) for c in cells]
            if any(p is None for p in seen):
                continue  # not a numeric column of this table
            if all(p > places for p in seen):
                worst = max(p for p in seen)
                return SlotCheck(
                    "measure", VIOLATED,
                    f"the question asked for the {contract.select} of values "
                    f"the data records, and every value in the cited {name!r} "
                    f"column is written to more decimal places than the source "
                    f"column ever is ({worst} against {places}), so none of "
                    "them is a value that column holds -- this table was "
                    "computed, not selected from")
            settled = settled or SlotCheck(
                "measure", SATISFIED,
                f"the question asked for the {contract.select} of values the "
                f"data records, and the cited {name!r} column is written at the grain "
                f"the source column records ({places} decimal places), so its "
                "rows can be selected values")
    return settled or unchecked(
        "no column of the cited observation shares a name with a profiled "
        "source column, so nothing here can be compared")


def _check_aggregation(
    contract: ObjectiveContract, text: str, cited: Sequence[str],
) -> SlotCheck:
    """Is the figure the answer reports the aggregation the contract asked for?

    ARITHMETIC OVER THE CITED OBSERVATION, and the two words carry the design.
    *Arithmetic*: the check computes `min`, `max`, `sum`, `mean`, `median` and
    `count` of a column and compares numbers. No lexicon, no model, nothing that
    can learn a domain. *The cited observation*: the table the answer rests on,
    handed in by the caller -- this module still reads nothing.

    WHY NOT THE RUN'S OPERATIONS, which is where the last three rounds looked.
    Measured over 93 real (contract, run) pairs: 10 firings, 0 true. Selection
    leaves no trace (a minimum is performed by LOOKING at a sorted table) and
    aggregations compose (a count answered by a derive and a sum is correct).
    See :data:`AGGREGATIONS` for the full record.

    THE TWO UNCHECKED KINDS SURVIVE, and they are still not the same fact:
    "the question fixed no aggregation" and "one was fixed and nothing here
    could verify it". Anybody measuring how often this slot is examinable needs
    the second population without the first, and at roughly half the traffic
    each, folding them together halves every rate computed off this slot. The
    second kind now says WHICH thing was missing -- no cited observation, no
    readable table, no single figure in the answer -- because those are
    different fixes for whoever reads it.

    FIRING IS DELIBERATELY NARROW, because a false positive here is worse than
    a miss: this is the slot a relevance gate would be wired to, and the first
    correct answer it refuses is the last time anybody trusts it. It fires ONLY
    when no column's contracted aggregation reproduces the reported figure AND
    some other aggregation of one column reproduces it exactly. Anything
    ambiguous is UNCHECKED.
    """
    if contract.aggregation == "none":
        return SlotCheck("aggregation", UNCHECKED,
                         "the question fixed no aggregation, so there is "
                         "nothing to check")
    unchecked = (lambda why: SlotCheck(
        "aggregation", UNCHECKED,
        f"recorded as {contract.aggregation!r} and NOT checked: {why}"))

    if contract.aggregation not in _COLUMN_FUNCTIONS:
        return unchecked(f"{contract.aggregation!r} is not a function of one "
                         "column -- it needs a denominator, a second column or "
                         "an order the table does not carry")
    if not cited:
        return unchecked("no cited observation was supplied, so there is no "
                         "column to take it over")
    tables = [t for chunk in cited for t in _tables(chunk)]
    columns = [(name, vals) for t in tables for name, cells in t.items()
               if len(cells) > 1
               and (vals := [v for v in map(_as_float, cells) if v is not None])
               and len(vals) == len(cells)]
    if not columns:
        return unchecked("the cited observation carries no readable table with "
                         "a numeric column")

    figures = _FIGURE.findall(text)
    if len(set(figures)) != 1:
        # A LABEL IS ALSO AN ANSWER, and `min`/`max` are the two aggregations
        # that name a row rather than produce a number. "which unit" is
        # answered by a name, and the arithmetic that settles it is argmin.
        return _check_selection(contract, text, tables, columns, unchecked)
    printed = figures[0]
    reported = _as_float(printed)
    if reported is None:  # pragma: no cover - _FIGURE only matches numbers
        return unchecked("the answer's figure could not be read as a number")

    asked_for: list[tuple[str, float]] = []
    instead: list[tuple[str, str, float]] = []
    for name, values in columns:
        aggs = _aggregates(values)
        if _states(reported, printed, aggs[contract.aggregation]):
            return SlotCheck("aggregation", SATISFIED,
                             f"the answer reports {printed}, which is the "
                             f"{contract.aggregation} of {name!r} in the cited "
                             "observation")
        asked_for.append((name, aggs[contract.aggregation]))
        for other, value in aggs.items():
            if other != contract.aggregation and _states(reported, printed, value):
                instead.append((other, name, value))
    if not instead:
        return unchecked("the answer's figure is no aggregation of any column "
                         "in the cited observation, so this compares nothing")
    other, name, _ = instead[0]
    want = dict((n, v) for n, v in asked_for)[name]
    return SlotCheck(
        "aggregation", VIOLATED,
        f"the answer reports {printed}, which is the {other} of {name!r} in the "
        f"cited observation; the question asked for the "
        f"{contract.aggregation}, which is {want:g}")


def _check_selection(
    contract: ObjectiveContract,
    text: str,
    tables: Sequence[dict[str, tuple[str, ...]]],
    columns: Sequence[tuple[str, list[float]]],
    unchecked,
) -> SlotCheck:
    """The label route: `min` and `max` answered by naming a row, not a figure.

    Only these two, and that is not an omission. A sum has no row and a mean
    has no row; `min` and `max` are the aggregations whose result is an ELEMENT
    of the column, so they are the only two a label can be checked against.

    IT READS `select` WHEN THERE IS ONE, and that is the slot doing the work it
    was added for rather than a second reading of `aggregation`. "Which car had
    the highest TOTAL time" ranks a table of totals by its maximum: the
    selection is `max` and the summary is `sum`, and before the two were
    separable this route saw only `sum` and declined a label it could have
    settled. Which column the rows were built from is `_check_measure`'s
    question, not this one's.
    """
    direction = (contract.select if contract.select in ("min", "max")
                 else contract.aggregation)
    if direction not in ("min", "max"):
        return unchecked("the answer states no single figure, and "
                         f"{contract.aggregation!r} does not name a row")
    label = str(text or "").strip()
    if not label or len(label) > 64:
        return unchecked("the answer states no single figure and is not one "
                         "label either")
    hits: list[tuple[str, str]] = []
    for table in tables:
        numeric = {n: v for n, v in columns if n in table}
        if len(numeric) != 1:
            continue  # which column the label ranks on is undetermined
        name, values = next(iter(numeric.items()))
        for other, cells in table.items():
            if other == name or _key(label) not in {_key(c) for c in cells}:
                continue
            row = [_key(c) for c in cells].index(_key(label))
            best = (min if direction == "min" else max)(values)
            hits.append((cells[row], "" if values[row] == best else
                         f"{cells[row]}={values[row]:g}, and the "
                         f"{direction} of {name!r} is {best:g} at "
                         f"{cells[values.index(best)]!r}"))
    if len(hits) != 1:
        return unchecked("the cited observation does not carry this label in "
                         "exactly one ranked table")
    named, wrong = hits[0]
    if not wrong:
        return SlotCheck("aggregation", SATISFIED,
                         f"the answer names {named!r}, which is the "
                         f"{direction} row of the cited observation")
    return SlotCheck("aggregation", VIOLATED,
                     f"the answer names {wrong}")


def _check_shape(contract: ObjectiveContract, text: str) -> SlotCheck:
    """Does the answer have the SHAPE the question asked for?

    One branch per answer type, and each branch is the reason that type exists.
    """
    kind = contract.answer_type
    if kind == NUMBER:
        ok = bool(_DIGIT.search(text))
        return SlotCheck("answer_type", SATISFIED if ok else VIOLATED,
                         "a quantity was asked for; the answer carries "
                         + ("a figure" if ok else "no figure at all"))
    if kind == BOOLEAN:
        pol = _polarity(text)
        if pol is None:
            return SlotCheck("answer_type", UNCHECKED,
                             "a yes/no was asked for and no polarity was "
                             "recognised in this text")
        return SlotCheck("answer_type", SATISFIED, f"states {pol}")
    if kind == AGREEMENT:
        pol = _polarity(text)
        has_figure = bool(_DIGIT.search(text))
        if pol is None or not has_figure:
            missing = []
            if pol is None:
                missing.append("a verdict")
            if not has_figure:
                missing.append("a figure to compare")
            return SlotCheck("answer_type", VIOLATED,
                             "an agreement with a stated value was asked for; "
                             "the answer is missing " + " and ".join(missing))
        return SlotCheck("answer_type", SATISFIED,
                         "carries a figure and a verdict on it")
    if kind == ARTIFACT:
        ok = bool(_ARTIFACT_SHAPE.search(text))
        return SlotCheck("answer_type", SATISFIED if ok else VIOLATED,
                         "an artifact was asked for; the answer names "
                         + ("a path, extension or identifier" if ok
                            else "nothing that looks like one"))
    if kind == SET:
        ok = bool(_LIST_SHAPE.search(text.strip()))
        return SlotCheck("answer_type", SATISFIED if ok else VIOLATED,
                         "several values were asked for; the answer is "
                         + ("delimited" if ok else "a single undelimited value"))
    if kind == RELATIONSHIP:
        # DIRECTION ONLY. Whether the answer is about the right things is the
        # per-subject coverage check, which consults the run's terms as well as
        # the answer -- an answer may legitimately name the column where the
        # question named the concept. Testing subjects here TOO would be a
        # second reading of one slot, and the second one drifts.
        ok = bool(set(_tokens(text)) & _DIRECTION)
        return SlotCheck("answer_type", SATISFIED if ok else VIOLATED,
                         "how these move together was asked for; the answer "
                         + ("states a direction" if ok
                            else "states no direction, only that work was done"))
    if kind == CATEGORY:
        # A category is a value from the DATA's own domain, so the only honest
        # test is whether anything recorded carries it -- and that is the subject
        # coverage check, not a second one here.
        return SlotCheck("answer_type", UNCHECKED,
                         "a value from the data was asked for; whether the run "
                         "holds it is the subject coverage check")
    return SlotCheck("answer_type", UNCHECKED,
                     "prose was asked for and prose has no shape to check")


def _check_unit(contract: ObjectiveContract, text: str) -> SlotCheck:
    if not contract.unit:
        return SlotCheck("unit", UNCHECKED, "no unit was asked for")
    if _covered(contract.unit, [text]) or contract.unit in text:
        return SlotCheck("unit", SATISFIED, f"the answer states {contract.unit!r}")
    return SlotCheck("unit", VIOLATED,
                     f"the answer was to be in {contract.unit!r} and does not say so")


def _check_output_format(contract: ObjectiveContract, text: str) -> SlotCheck:
    fmt, stripped = contract.output_format, text.strip()
    if fmt == VALUE_ONLY:
        # ONLY WHERE THE ANSWER REALLY IS A VALUE, and this restriction is
        # measured rather than tidy. Over 58 real questions the extractor chose
        # `value_only` 38 times: 34 on a number, a category or an artifact, and
        # 4 on a yes/no -- including two study questions whose honest answer is
        # several sentences of prose. **A yes/no or a relationship that explains
        # itself is not malformed; a scalar buried in an essay is.** Checking
        # the first would have reported two correct research answers as wrong,
        # which is the cry-wolf failure this module must not have.
        if contract.answer_type not in (NUMBER, CATEGORY, ARTIFACT):
            return SlotCheck("output_format", UNCHECKED,
                             f"a {contract.answer_type} answer may legitimately "
                             "explain itself, so brevity is not a requirement here")
        # A bare value, generously read: up to six whitespace-separated tokens,
        # because "1,234.56 EUR" and "NL" are both value-only and a one-token
        # rule would fail the first.
        ok = len(stripped.split()) <= 6
        return SlotCheck("output_format", SATISFIED if ok else VIOLATED,
                         "the value alone was asked for; the answer is "
                         f"{len(stripped.split())} tokens")
    if fmt == LIST:
        ok = bool(_LIST_SHAPE.search(stripped))
        return SlotCheck("output_format", SATISFIED if ok else VIOLATED,
                         "a list was asked for; the answer is "
                         + ("delimited" if ok else "not delimited"))
    if fmt == TABLE:
        ok = bool(_TABLE_SHAPE.search(stripped))
        return SlotCheck("output_format", SATISFIED if ok else VIOLATED,
                         "a table was asked for; the answer "
                         + ("has delimited rows" if ok else "has no rows"))
    return SlotCheck("output_format", UNCHECKED,
                     f"{fmt!r} has no structural test")


def _check_coverage(
    contract: ObjectiveContract, text: str, terms: Sequence[str],
) -> list[SlotCheck]:
    """Did the run touch what the question committed it to touching?

    THE REASON THIS IS THE HALF THAT CATCHES THE FIELD FAILURE. A run that
    reports a total where a filtered figure was asked for has a real number, a
    real citation and a real provenance -- and it never touched the field it was
    told to filter on. That absence is visible without understanding a single
    thing about the domain.

    A subject may legitimately appear in the ANSWER rather than in the run's
    terms (the answer names the entity it is about), so subjects consult both.
    A constraint field may not: a filter the answer merely mentions was not
    applied.

    AND A FIELD NAME THE QUESTION NEVER SAID IS NOT A REQUIREMENT, which is the
    second half of this round. `parse` runs BEFORE the first tool call --
    `AgentLoop._profiled_columns()` reads a project whose `datasetProfile` does
    not exist yet -- so on a question like *"which option has the lowest fee in
    May"* the extractor is asked to name a field while being shown no fields,
    and it writes one: `date`. The data's column is `month`, the run filtered
    `month == 'May'`, and the check reported "the run never touched 'date'".

    **A guessed name cannot carry an accusation.** So when the question does
    not contain the field's own words, the field name is dropped as evidence
    and the constraint falls back to its VALUE -- the part of the constraint
    the questioner really did supply. SATISFIED if the run touched the value,
    UNCHECKED if not, never VIOLATED. A field the question DID name is
    unchanged and still fires: *"ran the 'delicates' program"* says `program`,
    and a run that never went near it is still reported.

    17 of 59 violations over the recorded corpus are this, and they are the
    largest single kind. `BUILD_ALIAS.md` §2 and §4.
    """
    out: list[SlotCheck] = []
    subject_pool = [*terms, text]
    for name in contract.subjects:
        if not terms and not _phrase_covered(name, [text]):
            out.append(SlotCheck(f"subject:{name}", UNCHECKED,
                                 "no run terms were supplied and the answer does "
                                 "not name it"))
            continue
        ok = _phrase_covered(name, subject_pool)
        out.append(SlotCheck(f"subject:{name}", SATISFIED if ok else VIOLATED,
                             "named by the run or the answer" if ok else
                             "the question is about this and nothing in the run "
                             "or the answer mentions it"))
    for c in contract.constraints:
        if not terms:
            out.append(SlotCheck(f"{c.kind}:{c.field}", UNCHECKED,
                                 "no run terms were supplied, so whether the run "
                                 "touched this field is unknown"))
            continue
        if _covered(c.field, terms):
            out.append(SlotCheck(f"{c.kind}:{c.field}", SATISFIED,
                                 f"the run touched {c.field!r}"))
            continue
        # AN ABSENT QUESTION IS NOT EVIDENCE THAT THE QUESTIONER DID NOT SAY
        # THE WORD, and the first draft of this block treated it as if it
        # were: a contract carrying no question text silenced EVERY constraint
        # check, because no field is spelled out in nothing. Caught by
        # `test_the_objective_contract`'s two domains rather than by reading,
        # on contracts filed with a placeholder question. The relaxation needs
        # a question it can actually read; with none, the strict rule stands.
        asked = _words_of([contract.question])
        if asked and not _spelled_out_in(c.field, asked):
            said = _words_of(terms)
            if c.value and _spelled_out_in(c.value, said):
                out.append(SlotCheck(
                    f"{c.kind}:{c.field}", SATISFIED,
                    f"the question never says {c.field!r} -- the extractor "
                    f"supplied that name -- and the run touched {c.value!r}, "
                    "which is what the question did restrict to"))
            else:
                out.append(SlotCheck(
                    f"{c.kind}:{c.field}", UNCHECKED,
                    f"the question never says {c.field!r}, so that name is the "
                    f"extractor's and not a requirement; and {c.value!r} does "
                    "not appear in the run either, so which column this is "
                    "cannot be settled here"))
            continue
        out.append(SlotCheck(f"{c.kind}:{c.field}", VIOLATED,
                             f"the question restricts to {c} and the run never "
                             f"touched {c.field!r}"))
    for name in contract.grouping:
        if not terms:
            out.append(SlotCheck(f"grouping:{name}", UNCHECKED,
                                 "no run terms were supplied"))
            continue
        ok = _covered(name, terms)
        out.append(SlotCheck(f"grouping:{name}", SATISFIED if ok else VIOLATED,
                             f"the run touched {name!r}" if ok else
                             f"the answer was to be broken down by {name!r} and "
                             "the run never touched it"))
    return out


#: How many results an answer has to state before it is a BREAKDOWN of
#: anything. Two, and the number is not a taste: one result is the thing a
#: breakdown is a breakdown OF, so a single figure cannot be one in any domain.
_BREAKDOWN_RESULTS = 2


def _results_in(text: str) -> int:
    """How many separate results an answer states, read as generously as possible.

    THE WIDEST OF TWO READINGS ON PURPOSE, and the direction of the generosity
    is the whole design. This check exists to catch an answer that promised one
    result per group and delivered none; a reading that is too wide MISSES one
    of those, and a reading that is too narrow REPORTS A CORRECT ANSWER AS
    WRONG. This module has a standing note that a check which cries wolf on
    correct answers is deleted by the next person it annoys, so a miss is the
    affordable error and a false alarm is not.

    So: the tallest table `_tables` can find, or the count of every figure the
    prose states, whichever is larger. A year in a sentence counts as a figure
    and will silence this check on a one-result answer that mentions one. That
    is the cost, paid knowingly, and it is why the bar is two rather than the
    number of groups -- the contract does not know how many groups the data
    holds and inventing a count would fail a correct answer about a column with
    one level in it.
    """
    rows = 0
    for table in _tables(text):
        for cells in table.values():
            rows = max(rows, len(cells))
            break
    return max(rows, len(_FIGURE.findall(text)))


def _check_breakdown(contract: ObjectiveContract, text: str) -> SlotCheck:
    """Did the ANSWER carry one result per group, when one per group was asked?

    THE HALF `grouping` WAS MISSING, AND THE MEASUREMENT THAT FOUND IT. Over
    the 54 recorded objective-check records in the live store the per-field
    `grouping:` check is SATISFIED **21 times out of 21** -- a check that has
    never once failed, because it asks whether the RUN touched the field and
    nothing asks whether the ANSWER carried the breakdown. In the same 21
    records, 15 answers were VIOLATED on `output_format`. The run went to the
    right column and the per-group result died before the reader saw it, and
    the slot built to notice that reported green every time.

    IT IS A SEPARATE VERDICT FROM `output_format` BECAUSE IT IS A SEPARATE
    REQUIREMENT. `output_format: table` says the answer must have delimited
    rows; a table with ONE row satisfies it and is still not a breakdown.
    Three of this module's own regressions are exactly that answer.

    AND IT IS SILENT WHERE THE GROUPING IS AN INTERMEDIATE -- see the
    precedence written on :attr:`ObjectiveContract.select`. 6 of the 6 corpus
    contracts with a selection filed a grouping that the answer did not owe a
    breakdown of, and firing on those six is the cry-wolf failure this module
    must not have. `UNRECORDED` is reported as unrecorded, never read as
    "none": every contract stored before those slots existed carries it, and
    reading it as "none" would demand a breakdown of runs nobody asked this of.
    """
    if not contract.grouping:
        return SlotCheck("breakdown", UNCHECKED,
                         "the question asks for one overall result, so there is "
                         "no breakdown to look for")
    named = ", ".join(repr(g) for g in contract.grouping)
    if contract.select == UNRECORDED:
        return SlotCheck("breakdown", UNCHECKED,
                         f"whether the question singles out one row was never "
                         f"recorded, so whether {named} is the answer's own "
                         f"breakdown or the grouping a summary was computed over "
                         f"cannot be settled here")
    if contract.select != "none":
        return SlotCheck("breakdown", UNCHECKED,
                         f"the question singles out the {contract.select} row, so "
                         f"{named} is the grouping that summary was computed over "
                         f"and the answer owes one result, not one per group")
    if not text.strip():
        return SlotCheck("breakdown", UNCHECKED,
                         "there is no answer text to read")
    found = _results_in(text)
    if found >= _BREAKDOWN_RESULTS:
        return SlotCheck("breakdown", SATISFIED,
                         f"one result per {named} was asked for and the answer "
                         f"states {found}")
    return SlotCheck("breakdown", VIOLATED,
                     f"one result per {named} was asked for and the answer states "
                     f"{found} -- the run may have reached the field, but the "
                     f"breakdown is not in what the reader was given")


def violations(checks: Iterable[SlotCheck]) -> tuple[SlotCheck, ...]:
    """The findings a reader acts on. One definition, so consumers share it."""
    return tuple(c for c in checks if c.status == VIOLATED)


# ======================================================================
# EXTRACTION
# ======================================================================
OBJECTIVE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "answer_type": {
            "type": "string",
            "enum": list(ANSWER_TYPES),
            "description": (
                "What the answer has to BE. 'number' a quantity. 'category' one "
                "value drawn from the data itself. 'set' several such values. "
                "'boolean' a yes or no. 'relationship' how two or more things "
                "move together. 'agreement' whether an observed value matches a "
                "value the question already states. 'artifact' a file, version, "
                "identifier or location. 'account' an explanation, a method or a "
                "summary in prose. Pick the shape the asker would accept, not "
                "the work needed to get there."
            ),
        },
        "subjects": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "What the answer must be ABOUT: the thing measured, the entity "
                "asked after, or -- for a relationship -- BOTH sides of it. Use "
                "the words the question uses. One entry for a plain quantity; "
                "two or more for a relationship."
            ),
        },
        "aggregation": {
            "type": "string",
            "enum": list(AGGREGATIONS),
            "description": (
                "How the subjects are combined. 'difference' when the question "
                "asks what CHANGES, by how much something would move, or for a "
                "gap between two figures -- not the level itself. 'none' when "
                "nothing is combined."
            ),
        },
        "select": {
            "type": "string",
            "enum": list(SELECTIONS),
            "description": (
                "Which single row or value the request singles out of what is "
                "measured. 'min' the smallest, 'max' the largest, 'none' when "
                "it singles none out. Independent of 'measure': 'the lowest "
                "cost' and 'the lowest average cost' both single out the "
                "smallest."
            ),
        },
        "measure": {
            "type": "string",
            "enum": list(MEASURES),
            "description": (
                "The summary the request asks to be computed over each group "
                "BEFORE anything is singled out. 'none' when the request asks "
                "about the recorded values themselves and names no summary of "
                "them -- this is the common case and 'none' is a real answer, "
                "not a missing one. 'mean' only if it says average or mean; "
                "'sum' only if it says total or combined; 'count' only if it "
                "asks how many. If no summary is named, it is 'none'."
            ),
        },
        "unit": {
            "type": "string",
            "description": (
                "The unit the answer must be in, if the question fixes one: a "
                "currency, a percentage, a duration, a count of something. Empty "
                "when the question fixes none."
            ),
        },
        "output_format": {
            "type": "string",
            "enum": list(OUTPUT_FORMATS),
            "description": (
                "The form the answer arrives in. 'value_only' when the asker "
                "wants the value and nothing else. 'prose' when they want it "
                "explained. Judge from what they asked for; do not assume."
            ),
        },
        "constraints": {
            "type": "array",
            "description": (
                "Every restriction the question puts on WHICH data counts. One "
                "entry per restriction. Leave empty when the question restricts "
                "nothing."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "field": {
                        "type": "string",
                        "description": "What is restricted, as the question names it.",
                    },
                    "op": {"type": "string", "enum": list(OPS)},
                    "value": {"type": "string", "description": "What it is restricted to."},
                    "kind": {
                        "type": "string",
                        "enum": list(CONSTRAINT_KINDS),
                        "description": (
                            "'filter' keeps only matching data. 'exclusion' "
                            "removes matching data. 'timeframe' is a filter on "
                            "time -- a period, a date range, a month, a season."
                        ),
                    },
                },
                "required": ["field", "kind"],
            },
        },
        "grouping": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "What the answer must be broken down BY, when the question asks "
                "for one result per something ('for each', 'per', 'by'). Empty "
                "for a single overall answer."
            ),
        },
    },
    # `select` and `measure` are REQUIRED because that is the form the
    # extraction rate in `ledgers/BUILD_SELECTMEASURE.md` §2 was measured on,
    # and an optional slot measures a different thing. A model that omits one
    # anyway lands on `UNRECORDED`, which is the honest reading and is checked
    # as "not recorded", never as "none".
    "required": ["answer_type", "subjects", "select", "measure"],
}

SYSTEM = [
    "You are writing down what a request asks for, before any work is done, so that "
    "the finished answer can be checked against it automatically.",
    "",
    "Record only what the request actually commits to. An empty slot is correct and "
    "common; an invented one is a false requirement that will later reject a correct "
    "answer.",
    "- Use the requester's own words for fields and subjects. Do not translate them "
    "into names you expect the data to have.",
    "- A restriction the request states is a constraint. A restriction you think would "
    "be sensible is not.",
    "- Separate WHAT is asked for from HOW it would be worked out. A request for how "
    "much something would CHANGE is a difference, whatever is summed on the way there.",
    "- If the request asks two unrelated things, describe only the one you were given.",
]


def unparsed(question: str, reason: str = "") -> ObjectiveContract:
    """The honest degenerate: we do not know what was asked, in a typed form.

    Returned with no provider and on every extraction failure. It is not a
    fallback contract -- every check over it is `UNCHECKED` -- and that is the
    point: a guessed contract would refuse correct answers for reasons nobody
    could trace.
    """
    return ObjectiveContract(
        question=str(question or ""),
        notes=(reason,) if reason else (),
    )


def _derive_aggregation(
    stated: str, select: str, measure: str,
) -> tuple[str, tuple[str, ...]]:
    """Keep `aggregation` meaning what it always meant, now that it has help.

    THE PROBLEM THIS SOLVES, MEASURED. Adding `select` and `measure` to the
    same call CANNIBALISES `aggregation`: over 72 live paired extractions the
    model returned `aggregation: none` on 100% of them, because the superlative
    it used to put there now has a slot of its own. Left alone, that would take
    every consumer of the slot dark on exactly the superlative questions it was
    built for -- `_check_aggregation`'s arithmetic, the eval scorer's
    `relevance_filed`, the handoff brief and the inspector panel all read it,
    and none of them would have been told.

    SO IT IS DERIVED, NOT REDEFINED. The enum is untouched, the meaning is
    untouched, and a model that still answers the slot directly is believed --
    `share`, `rate`, `difference` and `trend` live only there and reach nothing
    else. The derivation runs only on "none".

    IT PREFERS `select`, AND THAT ORDER IS A MEASURED CORRECTION. The first
    draft preferred `measure`, on the reasoning that the summary is the
    operation that produced the number. Scored over 230 real runs it put a
    FALSE VIOLATION on a correct answer: a question asking which option costs
    least, answered with that option's total, contracts to
    `select=min, measure=sum` -- and `aggregation: sum` then demands that the
    reported figure be the SUM of the cited column when it is the MINIMUM of
    it, which is exactly right. **`aggregation` names the aggregation of the
    ANSWER'S OWN VALUE over the table it cites**, which is what
    `_check_aggregation` computes; `measure` names how that table was built,
    which is `_check_measure`'s question and nobody else's. Where the two
    disagree the selection is the one the answer is.

    And it is an IMPROVEMENT on the one-slot form rather than a re-wrapping of
    it: the single slot was right on the qualified half of a pair one time in
    three, and this is right whenever `measure` is, which §2 measures.
    """
    if stated != "none":
        return stated, ()
    for source, value in (("select", select), ("measure", measure)):
        if value not in (UNRECORDED, "none") and value in AGGREGATIONS:
            return value, (f"aggregation derived from {source}={value!r}: the "
                           f"model left the single slot at 'none'",)
    return stated, ()


#: How many earlier asks of the same conversation reach :func:`parse`, and how
#: much of each. A BOUND, not a transcript: turn 20 costs what turn 4 costs.
#:
#: Both numbers are measured, not chosen. `openai/gpt-oss-20b`, two domains
#: sharing no vocabulary, three replicates each, one process:
#:
#:   * a three-turn chain whose last ask refers past the middle turn --
#:     **K=1 was wrong 6 of 6** (it recovered the middle turn's restriction and
#:     invented a quantity), **K>=2 correct 6 of 6.** One prior ask is not
#:     enough, and that is the whole argument for a number above 1.
#:   * the third slot is slack, priced at ~31 tokens. The rendered block costs
#:     113 tokens at three ordinary asks and 322 at the clip ceiling, inside a
#:     call whose budget is 8,000 and which is NOT the run preamble.
CONTINUITY_ASKS = 3
CONTINUITY_CHARS = 400


#: A SENTENCE, roughly: everything up to a terminator, or the last run of text
#: without one. It does not have to be right about abbreviations -- a split
#: that is one sentence out changes which bytes are dropped, never whether the
#: rule below is applied.
_CLIP_SENTENCE = re.compile(r"[^.!?\n]*[.!?\n]+|[^.!?\n]+")

#: WHAT A SENTENCE NAMES, as a SHAPE and not as words: a token carrying a digit
#: or an underscore. `holdfast_score`, `4`, `bed_a_cuts`, `2031`, `brake_block_
#: mm`, `soak_hours`, `24`. There is deliberately **no letter in this pattern**
#: -- `test_the_clip_has_no_vocabulary_in_it` greps this module to keep it that
#: way, because every previous attempt at this problem became a word list.
_CLIP_NAMED = re.compile(r"\w*[\d_]\w*")


def _elide(ask: str) -> str:
    """Clip a long ask by DROPPING WHAT NAMES NOTHING, not by position.

    POSITION HAS NOW BEEN WRONG TWICE, IN OPPOSITE DIRECTIONS, and that is the
    whole reason this function no longer reads one. Both are AGENT 1
    measurements, both 6 of 6 with zero overlap, re-derived in BUILD_CLIP2:

      * `ask[:CONTINUITY_CHARS]` -- head only -- lost a 509-character ask's
        closing *"exclude every batch whose soak_hours is below 24"*, and the
        follow-up filed `constraints: []` on 3 of 3.
      * head + tail, keeping both ends, lost a 752-character ask whose
        requirement sat in the MIDDLE -- and the tail budget it spent bought
        *"thanks again for turning this round so quickly for us."* The premise
        this module used to state, *"an ask names its subject first and its
        constraints last"*, is measured FALSE. A requirement can sit anywhere.
        What sits last, reliably, is the courtesy.

    Re-derived over two fresh domains x three requirement positions, plus the
    shipped suite's own fixture and a requirement that names nothing:
    **head-clipping 5 of 9, middle-elision 6 of 9, this rule 9 of 9.**

    THE RULE. A sentence's claim on the budget is what it NAMES. Sentences are
    ranked by how many tokens they carry that contain a digit or an underscore
    -- a field, a file, a threshold, a year -- and at equal evidence the
    CHEAPEST sentence wins, because the clip's job is to keep as much of the
    ask as the bound allows and the sentence costing most per unit of named
    content is the first thing that should go. The survivors are then restored
    to the ASK'S OWN ORDER and every gap is marked. Nothing is reordered,
    nothing is rewritten, nothing is inserted.

    This is NOT "keep the sentences that look like constraints", which is the
    lexicon this problem keeps attracting: no word is read, the subject
    sentence scores as highly as the filter sentence, and a sentence naming
    only a file or a year is kept with no constraint in it at all.

    WHAT IT STILL LOSES, named rather than claimed absent: a requirement that
    names neither a field nor a value, competing for the budget against filler
    that also names nothing. There the evidence rule is silent and the tie
    falls to cost, which recovered the measured case but is a heuristic and
    not a proof.

    THE BUDGET IS UNCHANGED. `CONTINUITY_CHARS` still bounds the result, so
    the measured cost -- 322 tokens at the clip ceiling, flat in turn count --
    does not move. Nothing here is bought by spending more.
    """
    marker = "[...]"
    if CONTINUITY_CHARS <= len(marker) + 2:  # pathological bound; keep the head
        return ask[:CONTINUITY_CHARS].rstrip()
    sents = [m.group(0).strip() for m in _CLIP_SENTENCE.finditer(ask)]
    sents = [s for s in sents if s]
    if not sents:  # whitespace only
        return ask[:CONTINUITY_CHARS].rstrip()
    ranked = sorted(
        range(len(sents)),
        key=lambda i: (-len(_CLIP_NAMED.findall(sents[i])), len(sents[i]), i),
    )
    kept: set[int] = set()
    spent = 0
    for i in ranked:
        # +8 per sentence pays for the join and for a marker on either side of
        # it, so the truncation below is a guarantee rather than a scissor.
        cost = len(sents[i]) + len(marker) + 3
        if spent + cost <= CONTINUITY_CHARS:
            kept.add(i)
            spent += cost
    if not kept:  # one sentence longer than the whole bound: keep its head
        head = ranked[0]
        room = CONTINUITY_CHARS - len(marker) - 1
        return sents[head][:room].rstrip() + " " + marker
    out: list[str] = []
    previous = -1
    for i in sorted(kept):
        if i != previous + 1:
            out.append(marker)
        out.append(sents[i])
        previous = i
    if previous != len(sents) - 1:
        out.append(marker)
    return " ".join(out)[:CONTINUITY_CHARS].rstrip()


def continuity_context(prior_asks: Sequence[str], *, current: str = "") -> str:
    """The earlier asks of this conversation, as text :func:`parse` can resolve.

    THE FAILURE THIS EXISTS FOR. `parse` has always taken `context` and always
    rendered it. Nothing ever passed one, so every ask after the first was
    extracted as if the conversation had no past: the follow-up's own words
    survived and everything it referred BACK to was dropped, then filled with
    an invented target and certified at confidence 1.0 against the empty
    contract that resulted. A follow-up keeps exactly what it restates and
    loses exactly what it refers back to -- which is the definition of a
    follow-up, so the loss is structural and not a model weakness.

    WHY TEXT AND NOT A MERGED CONTRACT, which is the design question and was
    decided by execution rather than by preference. Parsing each turn alone and
    merging the typed contracts -- filling any slot the current turn left at its
    default, unioning the constraints -- was **correct on 1 of 6 replicates**,
    and that one was the empty-subjects case. The other five keep a subject the
    extractor invented, because the slot is not empty, it is filled with the
    wrong thing. Every merge also carries two timeframes, the revoked one and
    the new one, because "the same slot" is not expressible in a tuple of
    constraints. Handing the earlier asks to ONE extraction was correct on 6 of
    6, including the revocation case.

    **REVOCATION IS STRUCTURAL HERE.** This function contributes no slot value.
    The contract `parse` files is whatever THIS turn's extraction returned, so a
    quantity the user just overrode cannot be inherited by a rule that has to be
    right -- there is no rule and nothing to inherit. Measured: an earlier turn
    asking for the *highest* and a follow-up saying *"actually I meant the
    lowest"* filed `min` in 3 of 3 replicates in each of two domains, while the
    quantity named only in the earlier turn came back correctly.

    `prior_asks` are oldest first. Nothing here decides whether this turn IS a
    follow-up: there is no phrase list, no empty-slot trigger and no model asked
    to classify. Every ask after the first gets the same bytes, because two
    doors that return the same bytes may not be priced differently.

    `current` is dropped if it appears among the earlier asks, so a resumed or
    re-filed run cannot quote itself back to the extractor as its own context.
    """
    seen: set[str] = set()
    kept: list[str] = []
    for ask in reversed([str(a or "").strip() for a in prior_asks]):
        if not ask or ask == str(current or "").strip() or ask in seen:
            continue
        seen.add(ask)
        kept.append(ask if len(ask) <= CONTINUITY_CHARS else _elide(ask))
        if len(kept) == CONTINUITY_ASKS:
            break
    if not kept:
        return ""
    kept.reverse()
    return "\n".join(["Earlier asks in this conversation, oldest first:"]
                     + [f"{i}. {ask}" for i, ask in enumerate(kept, 1)])


def _validated(
    contract: ObjectiveContract, known_fields: Sequence[str] = (),
) -> ObjectiveContract:
    """The harness checking the model's form, rather than trusting it.

    Two demotions, each because the contract would otherwise CHECK something
    it cannot: a relationship with one side, and an agreement with no subject.
    A demoted contract keeps everything else -- the constraints are still worth
    checking even when the shape was wrong.
    """
    notes = list(contract.notes)
    answer_type = contract.answer_type

    if answer_type == RELATIONSHIP and len(contract.subjects) < 2:
        notes.append(
            f"demoted {RELATIONSHIP} -> {ACCOUNT}: a relationship needs two "
            f"subjects and {len(contract.subjects)} were extracted"
        )
        answer_type = ACCOUNT
    if answer_type == AGREEMENT and not contract.subjects:
        notes.append(
            f"demoted {AGREEMENT} -> {ACCOUNT}: nothing was named to agree about"
        )
        answer_type = ACCOUNT

    # Unknown field names are NOTED, never dropped. `clarify.py` refuses an
    # option naming a column the data lacks, and that is right for a question
    # put to the USER; here the same strictness would delete a real constraint
    # whose field is an entity value or a concept the schema spells differently,
    # and a silently deleted constraint is a requirement that stops being
    # checked without anybody being told.
    if known_fields:
        unknown = [f for f in contract.fields if not _covered(f, known_fields)]
        if unknown:
            notes.append(
                "not found among the known fields, kept anyway: "
                + ", ".join(repr(u) for u in unknown)
            )

    if answer_type == contract.answer_type and tuple(notes) == contract.notes:
        return contract
    return ObjectiveContract(
        question=contract.question,
        answer_type=answer_type,
        subjects=contract.subjects,
        aggregation=contract.aggregation,
        select=contract.select,
        measure=contract.measure,
        unit=contract.unit,
        output_format=contract.output_format,
        constraints=contract.constraints,
        grouping=contract.grouping,
        parsed=contract.parsed,
        notes=tuple(notes),
    )


def parse(
    question: str,
    *,
    known_fields: Sequence[str] = (),
    context: str = "",
) -> ObjectiveContract:
    """Extract the contract for ONE ask, before any tool runs.

    ONE ask, and that is a contract of its own. A turn can carry two ("find me
    the report AND explain what that test does") and one typed form cannot hold
    two answer types. `understanding.understand` already splits a turn into
    intents each carrying its own `ask`; this is called per ask, and a caller
    that passes a whole two-part turn gets a contract for whichever half the
    model picked, which is why the schema says to describe only the one given.

    `known_fields` are the columns or names the workspace actually holds. They
    do not constrain the extraction -- they annotate it, so a reader can see
    that the question named something the data does not have.
    """
    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover - no provider package at all
        return unparsed(question, "no language model is configured")

    volatile = [f"THE REQUEST:\n{question}"]
    if context:
        volatile.append(f"CONTEXT THE REQUEST ASSUMES:\n{context}")
    if known_fields:
        volatile.append(
            "NAMES THE DATA ACTUALLY HOLDS (use the request's words anyway; this "
            "is only so you can tell a field name from a value):\n"
            + ", ".join(str(f) for f in known_fields[:80])
        )

    with turn_scope("objective") as scope:
        res = LabrynnLLM(scope=scope, temperature=0).complete(
            PromptPlan(stable=SYSTEM, volatile=volatile),
            schema=OBJECTIVE_SCHEMA,
            budget=Budget(max_total_tokens=8_000, max_calls=2, scope=scope),
        )
    if not res.ok or not isinstance(res.data, dict):
        logger.info("Objective extraction unavailable (%s).", res.reason)
        return unparsed(question, f"extraction unavailable: {res.reason}")

    d = res.data
    select = _one_of(d.get("select"), SELECTIONS, UNRECORDED)
    measure = _one_of(d.get("measure"), MEASURES, UNRECORDED)
    aggregation, notes = _derive_aggregation(
        _one_of(d.get("aggregation"), AGGREGATIONS, "none"), select, measure)
    contract = ObjectiveContract(
        question=str(question or ""),
        answer_type=_one_of(d.get("answer_type"), ANSWER_TYPES, ACCOUNT),
        subjects=_strings(d.get("subjects")),
        aggregation=aggregation,
        select=select,
        measure=measure,
        notes=notes,
        unit=str(d.get("unit") or "").strip(),
        output_format=_one_of(d.get("output_format"), OUTPUT_FORMATS, PROSE),
        constraints=tuple(
            Constraint(
                field=str(c.get("field") or "").strip(),
                op=_one_of(c.get("op"), OPS, "eq"),
                value=str(c.get("value") or "").strip(),
                kind=_one_of(c.get("kind"), CONSTRAINT_KINDS, FILTER),
            )
            for c in (d.get("constraints") or [])
            if isinstance(c, dict) and str(c.get("field") or "").strip()
        ),
        grouping=_strings(d.get("grouping")),
        parsed=True,
    )
    return _validated(contract, known_fields)
