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
AGGREGATIONS = (
    "none", "count", "sum", "mean", "median", "min", "max",
    "share", "rate", "difference", "trend",
)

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

    def __str__(self) -> str:
        if not self.parsed:
            return f"objective NOT PARSED: {self.question[:80]}"
        bits = [f"answer: {self.answer_type}"]
        if self.subjects:
            bits.append("about " + ", ".join(self.subjects))
        if self.aggregation != "none":
            bits.append(f"as a {self.aggregation}")
        if self.unit:
            bits.append(f"in {self.unit}")
        for c in self.constraints:
            bits.append(f"{c.kind}: {c}")
        if self.grouping:
            bits.append("per " + ", ".join(self.grouping))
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


def _phrase_covered(phrase: str, haystack: Sequence[str]) -> bool:
    """Does any DISTINCTIVE word of this phrase appear among these terms?

    The looser rule, used for subjects only. See `_DISTINCTIVE_CHARS` below for
    the two measured cases that made the strict rule wrong here.
    """
    if _covered(phrase, haystack):
        return True
    words = [w for w in _tokens(phrase) if len(w) >= _DISTINCTIVE_CHARS]
    return any(_covered(w, haystack) for w in words)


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
#: ten). The same 109 checks lose SEVEN false violations from a change
#: elsewhere -- `agent_loop._run_terms` keeps only `str`/`int`/`float` argument
#: values, so a column named inside a structured argument reads as untouched --
#: and the constraint half loses seven more. The floor is the small term.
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
    out.append(_check_aggregation(
        contract, text, [str(c) for c in cited if str(c or "").strip()]))
    return tuple(out)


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
    """
    if contract.aggregation not in ("min", "max"):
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
            best = (min if contract.aggregation == "min" else max)(values)
            hits.append((cells[row], "" if values[row] == best else
                         f"{cells[row]}={values[row]:g}, and the "
                         f"{contract.aggregation} of {name!r} is {best:g} at "
                         f"{cells[values.index(best)]!r}"))
    if len(hits) != 1:
        return unchecked("the cited observation does not carry this label in "
                         "exactly one ranked table")
    named, wrong = hits[0]
    if not wrong:
        return SlotCheck("aggregation", SATISFIED,
                         f"the answer names {named!r}, which is the "
                         f"{contract.aggregation} row of the cited observation")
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
        ok = _covered(c.field, terms)
        out.append(SlotCheck(f"{c.kind}:{c.field}", SATISFIED if ok else VIOLATED,
                             f"the run touched {c.field!r}" if ok else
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
    "required": ["answer_type", "subjects"],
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
    contract = ObjectiveContract(
        question=str(question or ""),
        answer_type=_one_of(d.get("answer_type"), ANSWER_TYPES, ACCOUNT),
        subjects=_strings(d.get("subjects")),
        aggregation=_one_of(d.get("aggregation"), AGGREGATIONS, "none"),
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
