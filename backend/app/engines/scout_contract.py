"""The dataset a run owes, as an ADDRESS SPACE, and what is still empty in it.

WHAT THIS IS FOR
----------------
`objective.ObjectiveContract` writes down what ONE answer owes, because a run
once measured a real figure, cited it, certified, and answered the wrong
quantity. This module is that move at the arity a dataset request actually has.

A dataset request has an enumerable address space: population x period x
required field. Ask for three figures for eleven entities over four quarters
and you have asked for 132 cells. Without that written down, acquisition has no
stopping condition -- the next action can only ever be "follow the next link",
which is a crawl toward infinity -- and nobody can say which of the 132 is
empty. With it, the next action is **"find authoritative evidence for the
2024 Q4 cell"**, named by the gap.

THE OUTPUT IS A LIST OF ADDRESSES, NOT A RATIO
----------------------------------------------
`"72% covered"` is a dashboard. `"headcount for entity X in 2024 Q4 has no
value"` is an instruction. :func:`required_evidence` returns the addresses; the
ratio exists and is scored against the contract's declared floor, but it is
never the answer to "what is missing".

THREE STATES, NOT TWO, AND THE MIDDLE ONE IS WHY
------------------------------------------------
A cell nobody sought, a cell sought and not found, and a cell found empty are
three different facts, and a count collapses all three into "absent". This
codebase has been bitten by that collapse repeatedly -- a dataset profile once
rendered `0 rows . 0 cols . 0 B` for a file it had failed to fetch, which reads
as a measurement of an empty file and was a measurement of nothing. So the
states are in this module's own vocabulary (:data:`CELL_STATES`) rather than
left to a caller to infer from a blank.

A FOURTH TERMINAL STATE: THE CLEAN REFUSAL
------------------------------------------
Some cells are not obtainable from sources a contract permits, and saying so
plainly is a RESULT. `UNOBTAINABLE` settles a cell. It is not a free pass: a
refusal counts only when it names a reason AND a source consulted, because
otherwise "unobtainable" becomes the one word that turns every unsought cell
green. See :func:`_settle`.

COMPOSITION, NOT INHERITANCE -- the decision and the reason
-----------------------------------------------------------
:class:`DatasetContract` HOLDS an `ObjectiveContract` and reuses its
vocabulary: `Constraint`, `SlotCheck`, the three check statuses, and the name
matcher (`objective.name_key` / `objective.covers_name`). Not one of them is
re-implemented here.

It does not SUBCLASS it, and "it has extra fields" is not the reason -- extra
fields are an argument for a wider type, not a second one. The reason is
**arity and renderer**:

* `objective.check(contract, answer, ...)` judges ONE answer string against
  slots. This judges a GRID of acquired cells. Those are different unit of
  judgement, so a subclass would inherit a `check` that cannot be called on it.
* `ObjectiveContract.requirement()` renders *"Report the mean of X."* An
  acquisition requirement is not a report instruction, and an inherited
  renderer that says the wrong thing is worse than a sibling type: `b303f24`
  put the sister method `__str__` into a prompt and the model returned the
  template verbatim as its answer. A subtype that inherits prose which lies
  about what it is asking for is that incident waiting for a second seat.
* The roadmap's own field list for this contract begins with *objective*. The
  dataset contract CONTAINS the objective; it is not a kind of it.

So: one vocabulary, two types, no rival spelling of anything.

WHAT IS DELIBERATELY NOT HERE
-----------------------------
* **No crawler, no fetching, no network.** `acquire.py` already holds
  provenance, SSRF and redirect guards, licence detection, sniffing, download,
  unpack and verify. This module reads nothing and calls nothing; a caller
  hands it :class:`Cell` records built from whatever acquisition recorded.
* **No prose parsing.** No English phrase table, no request recogniser. The
  measured precedents are decisive: a recogniser of request phrasings managed
  35% on its own task shape, and a staleness flag matching the substring `old`
  fired on *gold*, *sold*, *threshold* and *household*. A contract is drafted
  by a constrained call or by code and then FILED; this module parses only its
  own stored dict.
* **No extraction schema and no tool.** Nothing here reaches the model's
  per-turn prompt, so nothing here spends from the 36 tokens of headroom under
  the preamble ceiling. A `DATASET_SCHEMA` for a drafting call is scaffolding
  until there is a caller for it.
* **No `requirement()` prose.** The only prose a model needs from this type is
  the named gap, and :meth:`EvidenceMap.next_actions` is it. A general
  requirement renderer with no reader is a second copy of the contract.
"""

import logging
from typing import Any, Iterable, Optional, Sequence

from .objective import (
    SATISFIED,
    UNCHECKED,
    VIOLATED,
    ObjectiveContract,
    SlotCheck,
    covers_name,
    name_key,
)

logger = logging.getLogger("labrynn.scout_contract")

# ======================================================================
# THE SOURCE HIERARCHY, AND IT IS A TWO-PART PERMISSION
# ======================================================================
#: Best first. A weak source may help Scout FIND a value while being barred
#: from SUPPORTING it -- the same distinction the claim gate already draws
#: between a lead and a citation. Which tiers may support is the contract's
#: call (:attr:`DatasetContract.supporting_tiers`); the ORDER is fixed here
#: because "which of these two sources is better" must have one answer.
PRIMARY = "primary"                                  # filings, official datasets, papers
AUTHORITATIVE_SECONDARY = "authoritative_secondary"  # institutional reports, major databases
SECONDARY = "secondary"                              # news, trade press
DISCOVERY_ONLY = "discovery_only"                    # blogs, aggregators, forums, snippets
SOURCE_TIERS = (PRIMARY, AUTHORITATIVE_SECONDARY, SECONDARY, DISCOVERY_ONLY)

#: The tier nobody recorded. NOT a tier, and never admitted to support a value
#: however permissive `supporting_tiers` is. An empty licence means UNKNOWN and
#: not "you may use this"; an empty tier means UNKNOWN and not "good enough".
UNRANKED = ""

# ======================================================================
# WHAT IS KNOWN ABOUT ONE CELL -- five states, and three of them are "absent"
# ======================================================================
#: No acquisition attempt has been recorded for this address.
UNSOUGHT = "unsought"
#: Sought. Sources were read. None carried a value for this address. A fact
#: about OUR SEARCH.
NOT_FOUND = "not_found"
#: Located in a source, and the source states no value there. A fact about the
#: PUBLISHER, which is why it cannot share a name with the one above.
EMPTY = "empty"
#: A value, recorded verbatim as the source stated it.
PRESENT = "present"
#: Sought, and the search concluded that no source this contract permits
#: publishes it. Terminal, and a result rather than a defect -- but only with a
#: reason and a source consulted. See :func:`_settle`.
UNOBTAINABLE = "unobtainable"
CELL_STATES = (UNSOUGHT, NOT_FOUND, EMPTY, PRESENT, UNOBTAINABLE)

# ======================================================================
# WHAT TO DO ABOUT ONE CELL -- the verdict, which is not the state
# ======================================================================
#: A value this contract will stand behind.
FILLED = "filled"
#: Nothing more to do and no value: the publisher states none and the contract
#: allows that, or the cell is honestly unobtainable. `state` says which.
SETTLED = "settled"
#: Actionable. The detail names the address and what is wrong with it.
OPEN = "open"
#: Admissible sources disagree. A question, never a number to pick between.
CONFLICTED = "conflicted"
#: A value exists and no source permitted to support it carries it, or the
#: record is missing a provenance part the contract requires.
UNSUPPORTED = "unsupported"
CELL_STATUSES = (FILLED, SETTLED, OPEN, CONFLICTED, UNSUPPORTED)

#: Everything that still wants an action. `next_actions` returns exactly these.
_ACTIONABLE = (OPEN, CONFLICTED, UNSUPPORTED)

# ======================================================================
# POLICIES
# ======================================================================
#: Report every value with its source and ask why they differ. The roadmap's
#: position: three sources reporting 13,420 / 14,100 / 13,875 is not a number
#: to pick between, it is a question about dates, definitions and scope.
INVESTIGATE = "investigate"
#: A strictly better tier wins and the superseded values are named in the
#: detail. A tie is still a conflict.
PREFER_TIER = "prefer_tier"
#: AVERAGING IS DELIBERATELY ABSENT AND THIS IS THE NOTE THAT KEEPS IT ABSENT.
#: An average of disagreeing sources is a value no source stated, so it has no
#: provenance by construction -- it fails the one promise this whole direction
#: is built on, and it fails it silently, because the number often looks right.
#: The mechanical guarantee is in :func:`_adjudicate`: the value it returns is
#: always one of the recorded strings, verbatim.
CONFLICT_POLICIES = (INVESTIGATE, PREFER_TIER)

#: Every required cell owes a value; a publisher's silence is still a gap.
REQUIRED = "required"
#: A cell the source explicitly reports as having no value is settled. Note
#: that this admits `EMPTY` only -- never `NOT_FOUND`, which is our failure to
#: find rather than the publisher's statement of absence.
EMPTY_IF_SOURCE_SAYS = "empty_if_source_says"
#: IMPUTATION IS DELIBERATELY ABSENT. A filled cell carries provenance; an
#: imputed one carries a model of the other cells, and the two cannot sit in
#: one column under one promise.
MISSING_POLICIES = (REQUIRED, EMPTY_IF_SOURCE_SAYS)

#: The parts of a cell's provenance a contract can require. Names are
#: :class:`Cell` attributes, so a requirement is checked by reading the record
#: rather than by a parallel table of what each name means.
PROVENANCE_PARTS = ("source", "locator", "retrieved", "transform", "tier")
#: `transform` is NOT in the default: a value copied verbatim had no
#: transformation, and requiring the field would force every such cell to
#: record the word "none", which is a lie about a measurement.
DEFAULT_PROVENANCE = ("source", "locator", "retrieved")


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


def address_of(entity: str, period: str, field: str) -> str:
    """One spelling of a cell's address, so every sentence names it the same.

    Three consumers rendering this three ways is how "the 2024 Q4 cell" and
    "cell 3 of row 7" end up in one report meaning the same thing.
    """
    bits = [str(field or "the field")]
    if entity:
        bits.append(f"for {entity}")
    if period:
        bits.append(f"in {period}")
    return " ".join(bits)


def _number(text: Any) -> Optional[float]:
    """The figure a cell holds, or None when it does not hold one.

    Thousands separators, surrounding space and a trailing percent sign only.
    Nothing here converts units or scales -- `"17.4 billion"` is NOT a number
    to this function, because guessing that it is 17400000000 is a
    transformation, and a transformation has to be recorded on the cell
    (`Cell.transform`) rather than inferred at comparison time.
    """
    raw = str(text or "").strip().replace(",", "").replace(" ", "")
    if raw.endswith("%"):
        raw = raw[:-1]
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _same_value(a: str, b: str) -> bool:
    """Are these two recordings of one value, or a disagreement?

    `"13875"` and `"13,875"` are one value and calling them a conflict would
    manufacture a question out of punctuation. `"13875"` and `"13420"` are two.
    Non-numeric values compare on letters and digits, the same normalisation
    every other name comparison in this project uses.
    """
    na, nb = _number(a), _number(b)
    if na is not None and nb is not None:
        return na == nb
    return name_key(a) == name_key(b)


# ======================================================================
# A CELL
# ======================================================================
class Cell:
    """What acquisition recorded about ONE address. Not a row, not a file.

    Deliberately a plain class and not a frozen dataclass: the attribute that
    names which field this is must be called `field`, matching
    `objective.Constraint.field`, and a dataclass body that binds the name
    `field` loses `dataclasses.field` for every attribute after it. The house
    vocabulary wins; the decorator does not.

    Several Cells may share one address. That is the point -- two of them
    agreeing is corroboration and two of them disagreeing is a conflict, and
    both are facts the map reports rather than collapses.
    """

    __slots__ = PROVENANCE_PARTS + (
        "entity", "period", "field", "state", "value", "reason",
    )

    def __init__(
        self,
        entity: str = "",
        period: str = "",
        field: str = "",
        state: str = UNSOUGHT,
        value: str = "",
        *,
        source: str = "",
        tier: str = UNRANKED,
        locator: str = "",
        retrieved: str = "",
        transform: str = "",
        reason: str = "",
    ) -> None:
        self.entity = str(entity or "")
        self.period = str(period or "")
        self.field = str(field or "")
        self.state = _one_of(state, CELL_STATES, UNSOUGHT)
        #: Verbatim as the source stated it. A string, because `"13,875"` and
        #: `"1.3875e4"` are evidence about the source's own rendering and
        #: parsing them on the way in destroys that.
        self.value = str(value or "")
        #: The source itself -- a URL, a file, an API endpoint.
        self.source = str(source or "")
        self.tier = _one_of(tier, SOURCE_TIERS, UNRANKED)
        #: WHERE in the source: page, table, row, cell, sheet. This is the
        #: roadmap's differentiator at cell granularity, and the part most
        #: likely to be missing.
        self.locator = str(locator or "")
        #: When it was retrieved. Not when the figures were knowable -- that is
        #: the publisher's `Last-Modified` and belongs on `acquire.Provenance`.
        self.retrieved = str(retrieved or "")
        #: What was done to the source's own rendering to get `value`.
        self.transform = str(transform or "")
        #: Why a refusal is a refusal. Required for `UNOBTAINABLE` to settle
        #: anything; otherwise free notes.
        self.reason = str(reason or "")

    @property
    def address(self) -> tuple[str, str, str]:
        """The identity, on letters and digits only.

        A contract says `2024 Q4` and a source's table header says `2024Q4`.
        Requiring them to be identical strings would report a cell that was
        acquired as never sought.
        """
        return (name_key(self.entity), name_key(self.period), name_key(self.field))

    def missing_provenance(self, required: Sequence[str]) -> tuple[str, ...]:
        """Which required provenance parts this record does not carry."""
        return tuple(
            part for part in required
            if part in PROVENANCE_PARTS and not str(getattr(self, part, "") or "").strip()
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity": self.entity,
            "period": self.period,
            "field": self.field,
            "state": self.state,
            "value": self.value,
            "source": self.source,
            "tier": self.tier,
            "tierKnown": bool(self.tier),
            "locator": self.locator,
            "retrieved": self.retrieved,
            "transform": self.transform,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Cell":
        return cls(
            entity=str(d.get("entity") or ""),
            period=str(d.get("period") or ""),
            field=str(d.get("field") or ""),
            state=_one_of(d.get("state"), CELL_STATES, UNSOUGHT),
            value=str(d.get("value") or ""),
            source=str(d.get("source") or ""),
            tier=_one_of(d.get("tier"), SOURCE_TIERS, UNRANKED),
            locator=str(d.get("locator") or ""),
            retrieved=str(d.get("retrieved") or ""),
            transform=str(d.get("transform") or ""),
            reason=str(d.get("reason") or ""),
        )

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Cell) and self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return f"Cell({address_of(self.entity, self.period, self.field)}: {self.state})"

    def __str__(self) -> str:
        return address_of(self.entity, self.period, self.field)


# ======================================================================
# THE CONTRACT
# ======================================================================
class DatasetContract:
    """What a dataset run owes, filed before acquisition starts.

    There is no `parsed` flag here, unlike `ObjectiveContract`, and that is
    deliberate: the condition that makes this contract checkable is mechanical
    -- does it enumerate any cells -- and a boolean beside that could disagree
    with it. :meth:`cells_required` is the only authority on whether there is
    anything to check.
    """

    __slots__ = (
        "objective", "unit_of_observation", "population", "periods",
        "required_fields", "supporting_tiers", "minimum_coverage",
        "conflict_policy", "missing_policy", "provenance_required", "notes",
    )

    def __init__(
        self,
        objective: Optional[ObjectiveContract] = None,
        *,
        unit_of_observation: str = "",
        population: Sequence[str] = (),
        periods: Sequence[str] = (),
        required_fields: Sequence[str] = (),
        supporting_tiers: Sequence[str] = (PRIMARY, AUTHORITATIVE_SECONDARY),
        minimum_coverage: float = 1.0,
        conflict_policy: str = INVESTIGATE,
        missing_policy: str = REQUIRED,
        provenance_required: Sequence[str] = DEFAULT_PROVENANCE,
        notes: Sequence[str] = (),
    ) -> None:
        #: The analysis this dataset is being built FOR. Composed, not
        #: inherited -- see the module docstring. `None` becomes an unparsed
        #: contract, which is honest: nobody said what the dataset is for.
        self.objective = objective if objective is not None else ObjectiveContract(question="")
        #: What one row IS, in the user's words: "one company per quarter".
        #: Recorded for a reader and for the drafting call, and NOT checked
        #: here -- there is no mechanical test for it, and a slot that is
        #: permanently `UNCHECKED` is noise that teaches readers to skim.
        self.unit_of_observation = str(unit_of_observation or "")
        #: The entities, ENUMERATED. An un-enumerated population ("all listed
        #: firms") cannot have a coverage figure at all, which is not a
        #: limitation of this module but the reason enumeration is Scout's job
        #: before any cell is sought: you cannot name a missing address in a
        #: set you never bounded.
        self.population = _strings(population)
        self.periods = _strings(periods)
        self.required_fields = _strings(required_fields)
        self.supporting_tiers = tuple(
            t for t in _strings(supporting_tiers) if t in SOURCE_TIERS)
        self.minimum_coverage = _fraction(minimum_coverage)
        self.conflict_policy = _one_of(conflict_policy, CONFLICT_POLICIES, INVESTIGATE)
        self.missing_policy = _one_of(missing_policy, MISSING_POLICIES, REQUIRED)
        self.provenance_required = tuple(
            p for p in _strings(provenance_required) if p in PROVENANCE_PARTS)
        self.notes = _strings(notes)

    # -- the address space ---------------------------------------------
    def cells_required(self) -> tuple[tuple[str, str, str], ...]:
        """Every address this contract owes, as (entity, period, field).

        An empty population means ONE unnamed row and an empty period list
        means ONE unnamed period -- a cross-section and a snapshot are real
        dataset shapes and should not need a placeholder entity. Empty
        `required_fields` means NO cells, and that is not "complete": see
        :meth:`checks`, where it makes coverage `UNCHECKED`.
        """
        if not self.required_fields:
            return ()
        entities = self.population or ("",)
        periods = self.periods or ("",)
        return tuple(
            (e, p, f)
            for e in entities
            for p in periods
            for f in self.required_fields
        )

    def supports(self, tier: str) -> bool:
        """May a source at this tier SUPPORT a value, as opposed to find one?"""
        return bool(tier) and tier in self.supporting_tiers

    def vocabulary(self) -> tuple[str, ...]:
        """Every name this dataset carries, for the objective cross-check."""
        return (
            *self.required_fields, *self.population, *self.periods,
            self.unit_of_observation,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective.to_dict(),
            "unitOfObservation": self.unit_of_observation,
            "population": list(self.population),
            "periods": list(self.periods),
            "requiredFields": list(self.required_fields),
            "supportingTiers": list(self.supporting_tiers),
            "minimumCoverage": self.minimum_coverage,
            "conflictPolicy": self.conflict_policy,
            "missingPolicy": self.missing_policy,
            "provenanceRequired": list(self.provenance_required),
            "cellsRequired": len(self.cells_required()),
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "DatasetContract":
        """Rebuild a stored contract, so the contract FILED is the one checked.

        Re-deriving it from the request instead would produce a different
        contract under the same run and void the pre-registration --
        `ObjectiveContract.from_dict` and `planner.Plan.from_dict` carry the
        same warning for the same reason.
        """
        return cls(
            ObjectiveContract.from_dict(d.get("objective") or {}),
            unit_of_observation=str(d.get("unitOfObservation") or ""),
            population=_strings(d.get("population")),
            periods=_strings(d.get("periods")),
            required_fields=_strings(d.get("requiredFields")),
            supporting_tiers=_strings(d.get("supportingTiers")),
            minimum_coverage=_fraction(d.get("minimumCoverage")),
            conflict_policy=_one_of(d.get("conflictPolicy"), CONFLICT_POLICIES, INVESTIGATE),
            missing_policy=_one_of(d.get("missingPolicy"), MISSING_POLICIES, REQUIRED),
            provenance_required=_strings(d.get("provenanceRequired")),
            notes=_strings(d.get("notes")),
        )

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, DatasetContract) and self.to_dict() == other.to_dict()

    def __str__(self) -> str:
        """The LOG form. Pipe-delimited, and it must never reach a prompt.

        `b303f24` put the sister method on `ObjectiveContract` into a prompt
        under "THE ANSWER HAS TO BE:" and the model returned the delimited
        string verbatim as its answer. The prose a model needs from this type
        is `EvidenceMap.next_actions`, which names a gap and cannot be copied
        as a template.
        """
        bits = [f"{len(self.cells_required())} cells"]
        if self.unit_of_observation:
            bits.append(f"one row per {self.unit_of_observation}")
        bits.append(f"{len(self.population) or 'no named'} entities")
        bits.append(f"{len(self.periods) or 'no named'} periods")
        if self.required_fields:
            bits.append("fields: " + ", ".join(self.required_fields))
        bits.append("supported by " + (", ".join(self.supporting_tiers) or "NO tier"))
        bits.append(f"floor {self.minimum_coverage:.2f}")
        bits.append(f"conflicts: {self.conflict_policy}")
        bits.append(f"missing: {self.missing_policy}")
        return " | ".join(bits)


def _fraction(raw: Any) -> float:
    """A coverage floor in [0, 1]. A nonsense floor becomes 1.0, not 0.0.

    The direction matters: an unreadable floor that defaults to 0 would accept
    an empty dataset, which is the failure this whole module exists to make
    impossible.
    """
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 1.0
    if value != value or value < 0.0 or value > 1.0:  # NaN, or out of range
        return 1.0
    return value


# ======================================================================
# THE VERDICT ON ONE CELL
# ======================================================================
class CellVerdict:
    """One address, what is known about it, and what to do about it.

    `status` is the action and `state` is the fact, and they are kept apart on
    purpose: two cells can both be `SETTLED` because the publisher reports
    nothing and because nobody permitted publishes it, and a reader needs to
    know which.
    """

    __slots__ = ("entity", "period", "field", "status", "state", "detail", "value", "sources")

    def __init__(
        self, entity: str, period: str, field: str, status: str, state: str,
        detail: str, value: str = "", sources: Sequence[str] = (),
    ) -> None:
        self.entity, self.period, self.field = entity, period, field
        self.status = status
        self.state = state
        #: Written as an INSTRUCTION naming the address, because this string is
        #: what `next_actions` hands a model. "Find evidence for X in Q4" is
        #: actionable; "coverage 72%" is not.
        self.detail = detail
        self.value = value
        self.sources = tuple(sources)

    @property
    def address(self) -> str:
        return address_of(self.entity, self.period, self.field)

    @property
    def actionable(self) -> bool:
        return self.status in _ACTIONABLE

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity": self.entity, "period": self.period, "field": self.field,
            "address": self.address, "status": self.status, "state": self.state,
            "detail": self.detail, "value": self.value, "sources": list(self.sources),
        }

    def __str__(self) -> str:
        return f"{self.address}: {self.status} -- {self.detail}"


# ======================================================================
# THE REQUIRED-EVIDENCE MAP
# ======================================================================
class EvidenceMap:
    """Which cells are filled, which are settled, and which are still open.

    The last of those three is the product. A contract nothing reads is a
    comment; this is the thing that reads it.
    """

    __slots__ = ("contract", "cells")

    def __init__(self, contract: DatasetContract, cells: Sequence[CellVerdict]) -> None:
        self.contract = contract
        self.cells = tuple(cells)

    def _with(self, *statuses: str) -> tuple[CellVerdict, ...]:
        return tuple(c for c in self.cells if c.status in statuses)

    @property
    def required(self) -> int:
        return len(self.cells)

    @property
    def filled(self) -> tuple[CellVerdict, ...]:
        return self._with(FILLED)

    @property
    def settled(self) -> tuple[CellVerdict, ...]:
        return self._with(SETTLED)

    @property
    def open_cells(self) -> tuple[CellVerdict, ...]:
        """Everything that still wants an action, conflicts included."""
        return self._with(*_ACTIONABLE)

    @property
    def coverage(self) -> Optional[float]:
        """Filled over required, or **None** when the contract enumerates none.

        None rather than 1.0, and this is the whole reason the property exists
        rather than a caller dividing: 0/0 is not "complete". A profile once
        rendered `0 rows . 0 cols . 0 B` for a file it had failed to fetch, and
        a contract with no required fields reporting full coverage is the same
        bug with higher stakes.
        """
        if not self.cells:
            return None
        return len(self.filled) / len(self.cells)

    def next_actions(self, limit: int = 0) -> tuple[str, ...]:
        """What to do next, each one named by the gap that wants it.

        The roadmap's stopping condition, in one call: while this is non-empty
        the run has somewhere specific to go, and when it empties the run is
        done whatever the frontier still holds. `limit` 0 means all of them.
        """
        out = tuple(c.detail for c in self.open_cells)
        return out[:limit] if limit > 0 else out

    def checks(self) -> tuple[SlotCheck, ...]:
        """The contract's slots, scored. Same `SlotCheck` the objective uses.

        TWO SLOTS FOR COVERAGE, NOT ONE, because there are two questions and
        one slot answering both would have to lie to one of them:

        * `open_cells` -- did the RUN do its job? Every required cell is
          filled or settled, and a clean refusal is a pass here. This is what
          acquisition is scored on.
        * `coverage` -- is the DATASET what was declared? Filled over required
          against the contract's own floor. A shortfall made entirely of honest
          refusals still fails this one, and the detail says so in those words,
          because "we could not get it" is a true statement that does not turn
          a 40%-populated table into the table the user asked for.
        """
        out = [self._slot_open(), self._slot_coverage(), self._slot_provenance(),
               self._slot_conflicts(), self._slot_objective()]
        return tuple(out)

    def _slot_open(self) -> SlotCheck:
        if not self.cells:
            return SlotCheck("open_cells", UNCHECKED,
                             "this contract enumerates no cells, so there is "
                             "nothing to have left open")
        still = self.open_cells
        if not still:
            return SlotCheck(
                "open_cells", SATISFIED,
                f"every one of the {self.required} required cells is filled "
                f"({len(self.filled)}) or settled ({len(self.settled)})")
        named = "; ".join(c.address for c in still[:_NAMED])
        more = f" (+{len(still) - _NAMED} more)" if len(still) > _NAMED else ""
        return SlotCheck("open_cells", VIOLATED,
                         f"{len(still)} of {self.required} cells are still "
                         f"open: {named}{more}")

    def _slot_coverage(self) -> SlotCheck:
        got = self.coverage
        if got is None:
            return SlotCheck("coverage", UNCHECKED,
                             "this contract enumerates no cells -- no required "
                             "fields -- so coverage is not 100%, it is unknown")
        floor = self.contract.minimum_coverage
        if got >= floor:
            return SlotCheck("coverage", SATISFIED,
                             f"{len(self.filled)} of {self.required} cells "
                             f"filled, at or above the declared floor of {floor:.2f}")
        shortfall = self.required - len(self.filled)
        how = (f"{len(self.settled)} of the {shortfall} unfilled cells are "
               f"settled rather than defects" if self.settled
               else f"{shortfall} cells carry no value")
        return SlotCheck("coverage", VIOLATED,
                         f"{len(self.filled)} of {self.required} cells filled, "
                         f"below the declared floor of {floor:.2f}; {how}")

    def _slot_provenance(self) -> SlotCheck:
        bad = self._with(UNSUPPORTED)
        if bad:
            named = "; ".join(f"{c.address} ({c.detail})" for c in bad[:_NAMED])
            return SlotCheck("provenance", VIOLATED,
                             f"{len(bad)} cells hold a value no permitted, "
                             f"fully-provenanced source supports: {named}")
        if not self.filled:
            return SlotCheck("provenance", UNCHECKED,
                             "no cell holds a value, so there is no provenance "
                             "to check -- which is not the same as clean")
        return SlotCheck("provenance", SATISFIED,
                         f"all {len(self.filled)} filled cells carry "
                         + ", ".join(self.contract.provenance_required or ("nothing required",)))

    def _slot_conflicts(self) -> SlotCheck:
        bad = self._with(CONFLICTED)
        if bad:
            named = "; ".join(c.detail for c in bad[:_NAMED])
            return SlotCheck("conflicts", VIOLATED,
                             f"{len(bad)} cells are disputed and the policy is "
                             f"{self.contract.conflict_policy}: {named}")
        corroborated = sum(1 for c in self.filled if len(c.sources) > 1)
        # THE THIN GREEN, SAID OUT LOUD. No conflict was found is not the same
        # as sources agreeing: with one source per cell nothing COULD conflict,
        # and a reader who is not told the corroboration count will read this
        # slot as agreement.
        return SlotCheck("conflicts", SATISFIED,
                         f"no disputed cells; {corroborated} of "
                         f"{len(self.filled)} filled cells rest on more than "
                         f"one admissible source")

    def _slot_objective(self) -> SlotCheck:
        """Can this dataset answer the analysis it is being built for?

        The composition earning its keep. The objective already folds its
        subjects, constraint fields and grouping into `fields`, so one loop
        catches "the analysis needs a column this dataset was never going to
        carry" BEFORE a single cell is acquired.
        """
        obj = self.contract.objective
        if not obj.parsed:
            return SlotCheck("objective_fields", UNCHECKED,
                             "no objective was parsed for this dataset, so "
                             "there is nothing to check the fields against")
        vocabulary = self.contract.vocabulary()
        absent = tuple(f for f in obj.fields if not covers_name(f, vocabulary))
        if absent:
            return SlotCheck("objective_fields", VIOLATED,
                             "the objective needs " + ", ".join(absent)
                             + ", which this dataset does not carry")
        return SlotCheck("objective_fields", SATISFIED,
                         "every field the objective commits to is in this "
                         "dataset: " + (", ".join(obj.fields) or "none named"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "required": self.required,
            "filled": len(self.filled),
            "settled": len(self.settled),
            "open": len(self.open_cells),
            # `None` travels as null on purpose; see `coverage`.
            "coverage": self.coverage,
            "cells": [c.to_dict() for c in self.cells],
            "nextActions": list(self.next_actions()),
            "checks": [{"slot": c.slot, "status": c.status, "detail": c.detail}
                       for c in self.checks()],
        }

    def __str__(self) -> str:
        got = self.coverage
        where = "coverage unknown" if got is None else f"coverage {got:.0%}"
        return (f"{self.required} cells required | {len(self.filled)} filled | "
                f"{len(self.settled)} settled | {len(self.open_cells)} open | {where}")


#: How many addresses a slot's detail names before it says "+N more". A slot
#: detail is read in a log line and a badge; naming 132 cells there would be
#: unreadable, and the full list is always on `cells` and `next_actions`.
_NAMED = 3


# ======================================================================
# THE ONE ENTRY POINT
# ======================================================================
def required_evidence(
    contract: DatasetContract, acquired: Iterable[Cell] = (),
) -> EvidenceMap:
    """Which cells this contract still needs, by name.

    Deterministic end to end: no model is asked whether a cell is covered. The
    house rule is *the LLM proposes, the runtime executes, the evidence
    decides*, and a coverage verdict a model could influence is a coverage
    verdict a model can talk its way past.

    Records whose address is not in the contract are IGNORED, not an error: a
    run that acquired something extra has not broken its contract, and the
    contract is the only authority on what is owed.
    """
    by_address: dict[tuple[str, str, str], list[Cell]] = {}
    for cell in acquired:
        by_address.setdefault(cell.address, []).append(cell)

    out: list[CellVerdict] = []
    for entity, period, field in contract.cells_required():
        key = (name_key(entity), name_key(period), name_key(field))
        out.append(_resolve(contract, entity, period, field, by_address.get(key, ())))
    return EvidenceMap(contract, out)


def _resolve(
    contract: DatasetContract, entity: str, period: str, field: str,
    records: Sequence[Cell],
) -> CellVerdict:
    """One address's verdict, from every record filed against it."""
    where = address_of(entity, period, field)

    def verdict(status: str, state: str, detail: str, value: str = "",
                sources: Sequence[str] = ()) -> CellVerdict:
        return CellVerdict(entity, period, field, status, state, detail, value, sources)

    if not records:
        return verdict(OPEN, UNSOUGHT,
                       f"find evidence for {where}: nothing has been sought yet")

    # A RECORD THAT CLAIMS A VALUE AND CARRIES NONE IS NOT A VALUE. This is the
    # `0 rows . 0 cols . 0 B` class at cell granularity, and admitting it would
    # fill a cell with the empty string under full provenance.
    claimed = [r for r in records if r.state == PRESENT]
    present = [r for r in claimed if str(r.value).strip()]
    hollow = len(claimed) - len(present)

    if present:
        admissible: list[Cell] = []
        barred: list[tuple[Cell, str]] = []
        for rec in present:
            why = _inadmissible(contract, rec)
            if why:
                barred.append((rec, why))
            else:
                admissible.append(rec)
        if admissible:
            return _adjudicate(contract, verdict, where, admissible)
        # A weak or unprovenanced source may have FOUND this -- that is the
        # roadmap's two-part permission -- and it may not fill the cell.
        rec, why = barred[0]
        others = f" ({len(barred) - 1} more like it)" if len(barred) > 1 else ""
        return verdict(
            UNSUPPORTED, PRESENT,
            f"find a supporting source for {where}: {rec.value!r} was found at "
            f"{rec.source or 'an unrecorded source'} but {why}{others}",
            rec.value, [r.source for r, _ in barred if r.source])

    settled = _settle(contract, verdict, where, records)
    if settled is not None:
        return settled

    if hollow:
        return verdict(
            OPEN, NOT_FOUND,
            f"find evidence for {where}: {hollow} record(s) are filed as "
            f"holding a value and carry none, which is not a value")

    sought = [r for r in records if r.source]
    return verdict(
        OPEN, NOT_FOUND,
        f"find evidence for {where}: sought in "
        f"{len(sought) or len(records)} source(s), no value found",
        sources=[r.source for r in sought])


def _inadmissible(contract: DatasetContract, rec: Cell) -> str:
    """Why this record may not SUPPORT a value, or "" when it may.

    Tier before provenance, because the tier decides whether the record is
    allowed to be in this conversation at all, and listing a discovery-only
    blog's missing locator first would suggest that supplying one would help.
    """
    if not contract.supports(rec.tier):
        named = rec.tier or "unrecorded"
        return (f"its source tier is {named}, which may find a value and may "
                f"not support one")
    missing = rec.missing_provenance(contract.provenance_required)
    if missing:
        return "it carries no " + ", ".join(missing)
    return ""


def _settle(
    contract: DatasetContract, verdict: Any, where: str, records: Sequence[Cell],
) -> Optional[CellVerdict]:
    """Is this cell terminally resolved WITHOUT a value? None if not.

    Two ways, and both are results rather than defects:

    * the search concluded nothing permitted publishes it, and SAID WHY;
    * the source reports no value there and the contract allows that.

    THE REFUSAL HAS TO EARN IT. `UNOBTAINABLE` with no reason and no source
    consulted is not a refusal, it is an unsought cell wearing a terminal
    state, and admitting it would make one word turn any empty dataset green.
    That record falls through to `OPEN` with the reason named.
    """
    refusals = [
        r for r in records
        if r.state == UNOBTAINABLE and r.reason.strip() and r.source.strip()
    ]
    if refusals:
        rec = refusals[0]
        return verdict(
            SETTLED, UNOBTAINABLE,
            f"{where} is unobtainable from permitted sources: {rec.reason} "
            f"(consulted {rec.source})",
            sources=[r.source for r in refusals])

    bare = [r for r in records if r.state == UNOBTAINABLE]
    if bare:
        lacks = "a reason" if not bare[0].reason.strip() else "a source consulted"
        return verdict(
            OPEN, UNOBTAINABLE,
            f"find evidence for {where}: it is recorded unobtainable without "
            f"{lacks}, which is not a refusal this map accepts")

    empties = [r for r in records if r.state == EMPTY]
    if empties and contract.missing_policy == EMPTY_IF_SOURCE_SAYS:
        rec = empties[0]
        return verdict(
            SETTLED, EMPTY,
            f"{where} is reported as having no value by "
            f"{rec.source or 'the source consulted'}, which this contract allows",
            sources=[r.source for r in empties if r.source])
    if empties:
        rec = empties[0]
        return verdict(
            OPEN, EMPTY,
            f"find a source that reports {where}: "
            f"{rec.source or 'the source consulted'} states no value there and "
            f"this contract requires one",
            sources=[r.source for r in empties if r.source])
    return None


def _adjudicate(
    contract: DatasetContract, verdict: Any, where: str, admissible: Sequence[Cell],
) -> CellVerdict:
    """One value, or a named disagreement. **Never a computed value.**

    Every `value` this can return is `rec.value` for some record, verbatim.
    That is the mechanical guarantee against averaging: the function has no
    arithmetic in it, so there is no path by which a figure no source stated
    reaches a cell.
    """
    groups: list[list[Cell]] = []
    for rec in admissible:
        for group in groups:
            if _same_value(group[0].value, rec.value):
                group.append(rec)
                break
        else:
            groups.append([rec])

    if len(groups) == 1:
        group = groups[0]
        rec = group[0]
        return verdict(
            FILLED, PRESENT,
            f"{where} = {rec.value} from {rec.source} at "
            f"{rec.locator or 'an unrecorded location'}"
            + (f", corroborated by {len(group) - 1} more" if len(group) > 1 else ""),
            rec.value, [r.source for r in group if r.source])

    spread = "; ".join(
        f"{g[0].value} ({g[0].tier}, {g[0].source or 'source unrecorded'})"
        for g in groups)

    if contract.conflict_policy == PREFER_TIER:
        best = min(SOURCE_TIERS.index(r.tier) for g in groups for r in g)
        winners = [g for g in groups
                   if any(SOURCE_TIERS.index(r.tier) == best for r in g)]
        if len(winners) == 1:
            rec = next(r for r in winners[0] if SOURCE_TIERS.index(r.tier) == best)
            return verdict(
                FILLED, PRESENT,
                f"{where} = {rec.value} from {rec.source} ({rec.tier}); "
                f"superseded, not averaged: {spread}",
                rec.value, [r.source for r in winners[0] if r.source])
        # A TIE AT THE BEST TIER IS STILL A QUESTION. Picking one of two
        # primaries by list order would be a coin toss wearing a policy's name.

    return verdict(
        CONFLICTED, PRESENT,
        f"adjudicate {where}: {len(groups)} admissible sources disagree and "
        f"this contract says {contract.conflict_policy} -- {spread}. Different "
        f"dates, scopes or definitions, not a number to pick between",
        sources=[r.source for g in groups for r in g if r.source])
