"""What can be concluded from this evidence — as a fact, not as a sentence.

WHY THIS IS AN ADAPTER AND NOT A SIXTH CONCLUSION BUILDER
---------------------------------------------------------
The brief for this module asked for deterministic conclusion builders for five
evidence types. A census of all five found that **every one of them is already
computed, deterministically, by the engine that produced the evidence**:

    statistical test        multivariate.analyse / verification_engine diagnostics
    robustness report       sensitivity.judge -> sensitivity.robustness (STABLE/FRAGILE/...)
    reproduction comparison reproduce.adjudicate  (REPRODUCED / NOT_REPRODUCED / ...)
    artifact attestation    run_graph.attest      (REGISTERED / MODIFIED / SUPERSEDED / ...)
    hypothesis adjudication adjudicate.adjudicate (SUPPORTED / REFUTED / ...)

Four of the five also already write a PROSE sentence. Writing a sixth would be
this project's standing defect: a fact written in two places, one of which is
the truth and the other of which is what the system acts on. So nothing here
re-derives a verdict. `Conclusion.verdict` is a string QUOTED out of the
producing engine's own result dict.

THE DEFECT THAT IS ACTUALLY THERE, AND IT IS MEASURED
------------------------------------------------------
The conclusions the harness already writes DO NOT SURVIVE THE GATE THAT JUDGES
THE MODEL. Measured at `6d3672c` against a ledger holding every figure the
analysis recorded (the transcript is in `ledgers/BUILD_CONCLUDE.md` §3):

    adjudicate reason (SUPPORTED)       4 claims   0 blocking   certifiable
    Adjudication.headline()             1 claim    0 blocking
    magnitude.sentence()                0 claims   0 blocking   (vacuous)
    sensitivity.report()                6 claims   2 BLOCKING
    walkforward.moat_sentence()        13 claims  13 BLOCKING   <- every figure
    reproduce.adjudicate().detail       4 claims   2-4 BLOCKING

`moat_sentence` is LIVE: it reaches the product through
`schemas/model.py`. `reproduce.report()` is appended to `result.answer`
by the agent loop. So the harness is already shipping sentences that its own
verification panel marks unsupported, and a reader who trusts the panel — which
is the only reason the panel exists — cannot tell a harness fact from a model
invention.

The cause is uniform and it is not carelessness. Every one of those sentences
interpolates a figure the producing engine DERIVED FOR PRESENTATION: a delta
(`off by 0.0329`), a tolerance (`0.005 was registered`), a re-computation count
(`12 refits`), a rounded share (`{share:.2f}%`), a fold count. None of those is
an observation, so no pool in the ledger carries it, so the gate refuses it —
correctly. The figures are real and useful; what is wrong is that they are in a
SENTENCE, where they are claims, instead of in a labelled CELL, where they are
data.

THE ONE RULE THIS MODULE ENFORCES
----------------------------------
**A figure may enter `statement` only if `ledger.numbers()` carries it**, tested
with `_is_grounded_number` — the judge's own predicate, over the judge's own
pool. Everything else the engine computed still travels, in `figures`, where a
renderer shows it beside its label and the gate never sees a claim.

That is the whole mechanism, and it is why the statements certify. It is also
the reason this module does not need to touch `antihallucination.py` at all:
the gate was already right about every one of those refusals.

WHAT ITEMS 2, 9 AND 7 GET FROM THIS
------------------------------------
    statement   prose that survives the gate  -> the partial report renders it
    figures     the skeleton, label + value   -> the partial report tabulates it
    relation    reported vs measured, PAIRED  -> the reproduction comparison
    settled     did this settle its question  -> the sufficiency gate queries it
    caveats     what the engine says is open  -> "what remains open"
    refs        evidence addresses            -> "evidence links"

The model phrases; none of the six fields above is a model's to author.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable, Optional, Sequence

from app.engines.antihallucination import (
    EvidenceLedger,
    GateResult,
    AntiHallucinationEngine,
    Verdict,
    _is_grounded_number,
)
from app.engines.reproduce import tolerance_of_written

logger = logging.getLogger("labrynn.conclude")


class ConclusionKind(str, Enum):
    """The five evidence types, named after the engine that adjudicates each."""

    STATISTICAL_TEST = "statistical_test"
    ROBUSTNESS = "robustness"
    REPRODUCTION = "reproduction"
    ATTESTATION = "attestation"
    ADJUDICATION = "adjudication"


#: Verdict words that do NOT settle the question the evidence was gathered to
#: answer. Each entry is QUOTED from the producing engine's own enum -- they are
#: not re-spelled here, and a value this module does not recognise is treated as
#: settling nothing, because a verdict nobody can classify is not one to build a
#: "we have enough" decision on.
#:
#: This is the only judgement in the file, and it exists because it is the query
#: the Evidence Sufficiency Gate makes and NOTHING ELSE COMPUTES IT.
#: `Adjudication.blocks` is a different question and cannot stand in for it: a
#: REFUTED hypothesis blocks the finish AND settles the question completely.
_UNSETTLED: dict[ConclusionKind, frozenset[str]] = {
    # reproduce.Verdict
    ConclusionKind.REPRODUCTION: frozenset({"underspecified", "not_attempted", "infeasible"}),
    # adjudicate.AdjudicationVerdict
    ConclusionKind.ADJUDICATION: frozenset({"inconclusive", "test_mismatch", "assumption_violated"}),
    # sensitivity.INCONCLUSIVE / NOT_APPLICABLE
    ConclusionKind.ROBUSTNESS: frozenset({"inconclusive", "not_applicable", "skipped", "error"}),
    # run_graph.VERDICTS
    ConclusionKind.ATTESTATION: frozenset({"untracked", "missing"}),
    # multivariate / capabilities `status`
    ConclusionKind.STATISTICAL_TEST: frozenset({"refused", "error", "unavailable", "skipped"}),
}


@dataclass(frozen=True)
class Figure:
    """One number the harness holds, with what it is and whose it is.

    `written` is a STRING and is the value AS THE ENGINE WROTE IT. Formatting a
    float here would mint a figure nobody observed -- `f"{0.12335:.3f}"` is
    `0.123`, which is a different number from the one in the ledger and is
    exactly the defect this module exists to stop.
    """

    label: str
    written: str
    #: "measured" (this run computed it), "reported" (a source states it), or
    #: "derived" (the engine computed it for presentation: a delta, a count, a
    #: tolerance). DERIVED FIGURES NEVER ENTER A STATEMENT.
    role: str = "measured"

    def to_dict(self) -> dict[str, Any]:
        return {"label": self.label, "written": self.written, "role": self.role}


@dataclass(frozen=True)
class Relation:
    """Two figures that are measurements of THE SAME QUANTITY, and whether they agree.

    THIS IS THE THING THE GATE CANNOT EXPRESS, and `BUILD_PROVENANCE` §7 item 1
    is exact about why: `GateResult.reported` can say "a source states this and
    no measurement here carries it", and can never say "your 1.02 should have
    been 0.9017". One `supporting_ref` names one observation, and nothing in the
    gate pairs a figure to a quantity.

    What closes that is not a better heuristic -- §4c refused same-sentence,
    nearest-value and shared-column-word pairing, and refusing them was right,
    because a fabricated mismatch in front of a reader who trusts this harness
    is worse than no mismatch at all. What closes it is that **THE PAIRING IS
    GIVEN**. A reproduction claim registered by `reproduce.Claim` names its
    quantity and its claimed value; the recomputation is the measurement of that
    same quantity. The relation is then arithmetic, not inference.

    So this is constructible exactly where a caller can name the quantity, and
    nowhere else. `quantity` is required and is never inferred.
    """

    quantity: str
    reported: Figure
    measured: Figure
    agrees: bool
    #: How `agrees` was decided, in words, so a reader is never left guessing
    #: what "agrees" meant. Never "close" or "consistent" -- `selfcontradiction`
    #: records why those are not decidable without knowing the source's claimed
    #: precision, and this uses the precision the source WROTE, which is.
    basis: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"quantity": self.quantity, "reported": self.reported.to_dict(),
                "measured": self.measured.to_dict(), "agrees": self.agrees,
                "basis": self.basis}


@dataclass(frozen=True)
class Conclusion:
    """What can be concluded, as a fact the harness owns."""

    kind: ConclusionKind
    #: QUOTED from the producing engine. Never re-derived here.
    verdict: str
    #: Prose carrying ONLY figures `ledger.numbers()` carries. May be empty when
    #: no clause survived, and an empty statement is an honest outcome: it says
    #: the structured payload is the whole of what can be stated.
    statement: str
    figures: tuple[Figure, ...] = ()
    relation: Optional[Relation] = None
    settled: bool = False
    caveats: tuple[str, ...] = ()
    refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "verdict": self.verdict,
            "statement": self.statement,
            "figures": [f.to_dict() for f in self.figures],
            "relation": self.relation.to_dict() if self.relation else None,
            "settled": self.settled,
            "caveats": list(self.caveats),
            "refs": list(self.refs),
        }

    def survives(self, ledger: EvidenceLedger) -> GateResult:
        """This conclusion's own statement, judged by the gate that judges the model.

        Not a test helper. A conclusion builder that emits a sentence the gate
        refuses manufactures the exact thing the gate exists to catch, so the
        check has to be available to every caller and not only to the suite.
        """
        return AntiHallucinationEngine.check(self.statement, ledger)

    def declares(self, ledger: EvidenceLedger) -> "Declaration":
        """The six fields an engine output owes a composer. See `Declaration`.

        A ledger is REQUIRED and that is the contract, not an inconvenience.
        Two of the six -- what evidence this rests on, and which claim kinds it
        licenses -- are not properties of the conclusion alone; they are what
        the JUDGE said when it read this conclusion's own sentence against this
        run's own evidence. `to_dict()` has no ledger, so it cannot carry them,
        and a version of them that did would be an author's assertion rather
        than a measurement. That is also why `to_dict()` still emits its eight
        keys and this is a second method rather than two more of them.
        """
        return declaration_of(self, ledger)


# ======================================================================
# THE OUTPUT CONTRACT -- Wave 3 item 5
# ======================================================================
#: WHO OWNS "THE NEXT RECOMMENDED CAPABILITY", AND WHAT IT WAS MEASURED AT.
#:
#: Carried as an ADDRESS and never as a capability name. There are already TWO
#: producers of this at run level -- `AgentLoop._route`, live and inside the
#: turn, and `partial_report.next_action`, post-mortem and out of the graph --
#: and a third computed here would be a second opinion about a decision neither
#: of them asked for. A conclusion does not hold the two things `_route` reads:
#: the filed plan, and the set of capabilities reachable THIS TURN. Computing a
#: recommendation without them would not be a worse version of the router, it
#: would be a different function wearing the router's name.
#:
#: The accuracy travels WITH the address, because the number is the reason the
#: field is a pointer. BUILDER-W8 measured the route over 85 runs / 301 turns
#: of the run-graph corpus: it was the tool the run called next on 42.9% of the
#: turns it fired, and a constraint built on it would have overruled the run on
#: the other 57.1%. A recommendation is a fine thing to publish at that number.
#: An authority is not, and a field a caller can read as a value is read as one.
NEXT_CAPABILITY_PRODUCER = (
    "agent_loop.AgentLoop._route -- RUN level, computed from the filed plan and "
    "the capabilities reachable this turn. MEASURED over 85 runs / 301 turns of "
    "the run-graph corpus: the route was the tool the run called next on 42.9% "
    "of the turns it fired. A RECOMMENDATION, never an authority; "
    "partial_report.next_action is the same question asked of the graph after "
    "the run."
)

#: WHO OWNS "WHETHER ENOUGH EXISTS TO ANSWER", AND IN WHICH DIRECTION.
#:
#: Also an address, and for a stronger reason than the one above.
#: `conclude.sufficiency()` computes `answerable` over a RUN's conclusions and
#: BUILDER-W9 published it as a veto on measurements: a run took 36 steps
#: against a requested budget of 8 because nothing distinguishes "evidence
#: accumulated" from "nearer an answer", and the strong model's one correct step
#: in that eval was an honest REFUSAL that a prefer-to-finish rule would have
#: talked it out of. Re-exposing the same question as a positive per-output
#: signal would undo that refusal by the back door -- a caller reading
#: `answerable: true` off ONE engine's output would be finishing on strictly
#: less than `sufficiency()` looked at.
#:
#: So the direction travels with the address too, in the imperative, because
#: this is the field a hurried caller will misuse.
ANSWERABLE_PRODUCER = (
    "conclude.sufficiency(conclusions, ledger).answerable -- RUN level, over "
    "ALL of a run's conclusions, and a VETO: necessary for finishing and never "
    "sufficient. `if not answerable: refuse` is supported. `if answerable: "
    "finish` is NOT, because nothing in this system can decide whether a "
    "statable claim is the claim the objective asked for."
)


@dataclass(frozen=True)
class Declaration:
    """What one engine output declares about itself, so a composer needs no switch.

    THE SIX FIELDS THE ITEM ASKS FOR, and the census that produced this shape is
    in `ledgers/BUILD_CONTRACT.md` section 3. Four of the six were already on
    `Conclusion` and are RESTATED here, not recomputed; two were not, and both
    of those are MEASURED from the judge rather than declared by an author; and
    the last two are ADDRESSES of the run-level producers that own them, because
    a value there would be a second opinion (see the two constants above).

        evidence         MEASURED. The EvidenceKinds the judge actually CITED
                         when it grounded this output's own sentence, reached
                         through `ledger.by_ref(verdict.supporting_ref)`. Empty
                         when the statement grounded nothing -- including when
                         the statement is empty, which is a real outcome and not
                         a failure to compute.
        supports         MEASURED. The ClaimKinds the judge returned GROUNDED
                         for this output's own sentence. This is what the output
                         LICENSES, evidenced rather than asserted: an engine
                         cannot claim to support a causal sentence by saying so.
        result           QUOTED. `Conclusion.verdict`, which is itself a string
                         copied out of the producing engine's result dict.
        caveats          QUOTED. `Conclusion.caveats`, the producing engine's
                         own words. Their quality is the producing engine's.
        next_capability  an ADDRESS + the accuracy it was measured at.
        answerable       an ADDRESS + the direction it may be used in.

    WHAT THIS IS NOT. It is not a parallel contract. Every field above is either
    a field of `Conclusion` restated or a read of `GateResult`, and nothing here
    computes a verdict, a figure, a sentence or a recommendation. `Conclusion`
    remains the one shape; this is the question a composer asks OF one.
    """

    evidence: tuple[str, ...]
    supports: tuple[str, ...]
    result: str
    caveats: tuple[str, ...] = ()
    next_capability: str = NEXT_CAPABILITY_PRODUCER
    answerable: str = ANSWERABLE_PRODUCER

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence": list(self.evidence),
            "supports": list(self.supports),
            "result": self.result,
            "caveats": list(self.caveats),
            "next_capability": self.next_capability,
            "answerable": self.answerable,
        }


def declaration_of(conclusion: Conclusion, ledger: EvidenceLedger) -> Declaration:
    """`Conclusion.declares` as a free function, for callers holding one loose.

    ONE PASS OVER THE JUDGE'S OWN VERDICTS. `survives` is called once and both
    measured fields are read off the same `GateResult`, so the two can never
    disagree about what was grounded -- two calls could, if a ledger were
    mutated between them, and this module's whole rule is that a second, looser
    copy of a judgement is where the disagreement starts.

    UNGROUNDED, CONTRADICTED and UNVERIFIABLE verdicts contribute NOTHING. A
    claim the judge refused is not a claim type this output supports, and an
    UNVERIFIABLE one is explicitly not a pass -- counting either would make the
    declaration GROW as an output got worse, which is the shape of every badge
    this project has had to take back.

    Sorted, because a declaration is a SET and two of them are meant to be
    compared. Never raises: a composer that cannot read a declaration must still
    be able to read the conclusion.
    """
    evidence: set[str] = set()
    supports: set[str] = set()
    try:
        verdicts = conclusion.survives(ledger).verdicts
    except Exception:  # pragma: no cover - a declaration must never fail a read
        logger.debug("could not judge %s", conclusion.kind, exc_info=True)
        verdicts = ()
    for v in verdicts:
        if v.verdict is not Verdict.GROUNDED:
            continue
        kind = getattr(getattr(v, "claim", None), "kind", None)
        if kind is not None:
            supports.add(str(getattr(kind, "value", kind)))
        # PER ITEM, not per loop. A ledger that cannot resolve ONE address must
        # not silently truncate the declaration at that address: a consumer
        # grouping on `evidence` would then see a shorter list with no sign that
        # anything was cut. Both fields only ever UNDER-report, and they
        # under-report independently.
        try:
            cited = ledger.by_ref(getattr(v, "supporting_ref", None))
        except Exception:  # pragma: no cover - an unresolvable ref names nothing
            logger.debug("could not resolve a supporting ref", exc_info=True)
            continue
        if cited is not None:
            evidence.add(str(getattr(cited.kind, "value", cited.kind)))
    return Declaration(tuple(sorted(evidence)), tuple(sorted(supports)),
                       conclusion.verdict, conclusion.caveats)


# ======================================================================
# THE ONE RULE
# ======================================================================
def carried(written: str, ledger: EvidenceLedger) -> bool:
    """Does the ledger carry this figure, as the judge would ask it?

    `_is_grounded_number` over `ledger.numbers()` is verbatim what
    `_judge_numeric` does. A second, looser copy of "what carries this" is how a
    builder starts disagreeing with the verdict its own output will earn --
    the shape `ref_of` and `_provenance_of` are both written to avoid.
    """
    try:
        return _is_grounded_number(str(written), ledger.numbers())
    except Exception:  # pragma: no cover - a malformed figure is simply not carried
        logger.debug("could not test %r against the ledger", written, exc_info=True)
        return False


def _say(ledger: EvidenceLedger, *clauses: tuple[str, Sequence[Figure]]) -> str:
    """Join the clauses whose every figure the ledger carries. Drop the rest.

    DROPPED, NOT REWORDED. A clause that cannot be said with grounded figures is
    not said; the figures still travel in `Conclusion.figures`, where a renderer
    shows them in a labelled cell. A number in a cell beside its label is data;
    the same number in a sentence is a claim, and the gate is right to check it.
    """
    out = []
    for text, figs in clauses:
        if all(f.role != "derived" and carried(f.written, ledger) for f in figs):
            out.append(text)
    return " ".join(out)


def _w(value: Any) -> str:
    """A value as written. `None`/non-finite become "", which no clause survives."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float):
        # `repr` is the shortest string that round-trips, so it is the closest
        # available to how the producing engine held the figure. Never a format
        # spec: rounding here mints a number nobody observed.
        return repr(value) if value == value and value not in (float("inf"), float("-inf")) else ""
    return str(value)


def _settled(kind: ConclusionKind, verdict: str) -> bool:
    return bool(verdict) and str(verdict).strip().lower() not in _UNSETTLED[kind]


def _strs(values: Optional[Iterable[Any]]) -> tuple[str, ...]:
    return tuple(str(v) for v in (values or []) if str(v).strip())


# ======================================================================
# THE FIVE ADAPTERS — each reads the dict its engine ALREADY returns
# ======================================================================
def from_statistical_test(result: dict[str, Any], ledger: EvidenceLedger,
                          *, refs: Sequence[str] = ()) -> Conclusion:
    """`multivariate.analyse` / `capabilities._hypothesis_test` output.

    Reads the keys those engines already set. `magnitude`'s own `sentence` is
    deliberately NOT quoted into `statement`: it interpolates a share rounded to
    two places (`{share:.2f}%`), which is a figure no observation carries. Its
    band and flags travel as figures and caveats instead.
    """
    status = _w(result.get("status") or "ok")
    stat = Figure("statistic", _w(result.get("statistic")
                                  if result.get("statistic") is not None
                                  else result.get("pearson_r", result.get("welch_f"))))
    p = Figure("p_value", _w(result.get("p_value")))
    n = Figure("n", _w(result.get("n")))
    mag = result.get("magnitude") or {}
    figures = [stat, p, n]
    for key in ("eta_squared", "omega_squared"):
        if result.get(key) is not None:
            figures.append(Figure(key, _w(result[key])))
    if mag.get("varianceExplained") is not None:
        # DERIVED: `magnitude` computes a share for the reader. Real, and not an
        # observation, so it may never enter the prose.
        figures.append(Figure("varianceExplained", _w(mag["varianceExplained"]), "derived"))

    test = _w(result.get("test")) or "the test"
    statement = _say(
        ledger,
        (f"The {test} reports a statistic of {stat.written}.", [stat]),
        (f"Its p-value is {p.written}.", [p]),
        (f"It was computed over {n.written} rows.", [n]),
    )
    caveats = _strs(v.get("detail") if isinstance(v, dict) else v
                    for v in (result.get("violations") or []))
    caveats += _strs(mag.get("flags"))
    if result.get("reason"):
        caveats += (str(result["reason"]),)
    return Conclusion(ConclusionKind.STATISTICAL_TEST, status, statement,
                      tuple(figures), None, _settled(ConclusionKind.STATISTICAL_TEST, status),
                      caveats, tuple(refs))


def from_robustness(rob: dict[str, Any], ledger: EvidenceLedger,
                    *, refs: Sequence[str] = ()) -> Conclusion:
    """`sensitivity.robustness()` / `verification_engine._bivariate_robustness()` output.

    `sensitivity.report()` is the existing renderer and it blocks on two counts
    (§3). The verdict word it prints is right and is quoted; the refit COUNT it
    prints is a figure no observation carries, so it moves to `figures`.
    """
    verdict = _w(rob.get("verdict"))
    primary = rob.get("primary") or {}
    est = Figure("estimate", _w(primary.get("estimate")))
    p = Figure("p_value", _w(primary.get("p_value")))
    n = Figure("n", _w(primary.get("n")))
    axes = [a for a in (rob.get("axes") or []) if isinstance(a, dict)]
    figures = [est, p, n,
               Figure("axes_tested", _w(len(axes)), "derived"),
               Figure("refits", _w(rob.get("refits")), "derived")]

    # The verdict is the engine's. The prose around it names no figure at all,
    # so it cannot introduce one -- and the estimate clause is gated like the
    # rest.
    said = {"STABLE": "The finding survived every alternative specification that was re-computed.",
            "FRAGILE": "The finding does not survive at least one alternative specification.",
            "INCONCLUSIVE": "Too few alternative specifications were usable to call this stable.",
            }.get(verdict.upper(), "")
    statement = " ".join(x for x in [
        said,
        # NOT "the PRIMARY estimate", though that is `sensitivity`'s own word
        # for it. MEASURED: "primary" is in the gate's superlative lexicon, so
        # the harness's own vocabulary made the harness's own sentence block --
        # the same way `moat_sentence` blocks on "hardest" and "most". A
        # conclusion builder has to be judged by the gate, not read by its
        # author, which is the whole of Standing Order 2 here.
        _say(ledger, (f"The estimate is {est.written} at p {p.written}.", [est, p])),
    ] if x)
    caveats = _strs(rob.get("failure_conditions")) + _strs(rob.get("not_tested"))
    caveats += tuple(f"{a.get('axis')}: {a.get('detail')}" for a in axes
                     if str(a.get("verdict", "")).upper() in ("FRAGILE", "INCONCLUSIVE"))
    return Conclusion(ConclusionKind.ROBUSTNESS, verdict, statement, tuple(figures), None,
                      _settled(ConclusionKind.ROBUSTNESS, verdict), caveats, tuple(refs))


def from_reproduction(claim: dict[str, Any], attempt: dict[str, Any], ledger: EvidenceLedger,
                      *, refs: Sequence[str] = ()) -> Conclusion:
    """`reproduce.Claim.to_dict()` + `reproduce.Attempt.to_dict()`.

    THE ONE THAT CARRIES A RELATION, and the only one that can: the claim names
    the quantity and the figure a source states, and the attempt carries what
    this run computed OF THAT SAME QUANTITY. The pairing is given by the
    registration, so nothing here guesses it.

    `agrees` is decided by the precision the SOURCE WROTE, using
    `reproduce.tolerance_of_written` -- the existing implementation, not a
    second copy of it. `selfcontradiction` records why "close" and "consistent"
    are not decidable without that precision, and why exactness is. With the
    precision in hand, both are.
    """
    verdict = _w(attempt.get("verdict"))
    quantity = _w(claim.get("quantity")) or "the figure"
    reported = Figure(quantity, _w(claim.get("claimed")), "reported")
    measured = Figure(quantity, _w(attempt.get("computed")), "measured")
    figures = [reported, measured]
    tol = claim.get("tolerance")
    if tol is not None:
        # DERIVED: a registered parameter, not an observation.
        figures.append(Figure("tolerance", _w(tol), "derived"))

    relation = None
    if reported.written and measured.written:
        slack = tolerance_of_written(reported.written)
        try:
            agrees = abs(float(measured.written) - float(reported.written)) <= slack
        except (TypeError, ValueError):
            agrees = False
        else:
            relation = Relation(
                quantity, reported, measured, agrees,
                "the two figures are equal at the precision the source wrote"
                if agrees else
                "the two figures are not equal at the precision the source wrote",
            )

    # NOTE WHAT IS ABSENT: no delta, no tolerance, no "off by". Those are the
    # two figures `reproduce.adjudicate`'s own detail line blocks on, and they
    # are above, in `figures`, where they are data.
    statement = _say(
        ledger,
        (f"A source this run read states {quantity} as {reported.written}.", [reported]),
        (f"This run computed {measured.written}.", [measured]),
        (("They are the same figure at the precision the source wrote."
          if relation and relation.agrees else
          "They are not the same figure at the precision the source wrote."),
         [reported, measured] if relation else [Figure("_", "", "derived")]),
    )
    caveats: tuple[str, ...] = ()
    if _w(attempt.get("detail")) and not _settled(ConclusionKind.REPRODUCTION, verdict):
        caveats = (str(attempt["detail"]),)
    return Conclusion(ConclusionKind.REPRODUCTION, verdict, statement, tuple(figures),
                      relation, _settled(ConclusionKind.REPRODUCTION, verdict),
                      caveats, tuple(refs))


def from_attestation(attestation: dict[str, Any], ledger: EvidenceLedger,
                     *, refs: Sequence[str] = ()) -> Conclusion:
    """`run_graph.attest()` output.

    THE HASH IS NOT IN THE STATEMENT, AND THAT IS THE WHOLE DESIGN OF THIS ONE.
    BUILDER-S1 measured that `"The restored file has SHA256 c8935c..."` extracts
    ZERO claims, and re-measured here: zero, whether the hash is bare or quoted
    in backticks (`_IDENT_RE` caps an identifier at 48 characters and a sha256
    is 64). A sentence stating a hash therefore comes back `safe=True,
    claims_checked=0` -- it passes the gate BY BEING INVISIBLE TO IT, which is
    the most dangerous shape available: a reader sees no refusal and concludes
    the hash was checked.

    The order BUILDER-S1 named was "a hash extractor (ENTITY shape) first, then
    the conclusion". This round does not build the extractor, and the reason is
    not frequency alone: **an extractor without an `EvidenceKind` for what the
    registry attests makes this WORSE, not better.** A hash pulled out as a
    claim has no pool that can carry it, so it becomes UNGROUNDED and BLOCKING,
    and the attestation conclusion would start refusing the very answers it
    exists to support. The extractor and the evidence kind have to land
    together, and the evidence kind is a verdict-moving change.

    So the statement says only what `run_graph` itself decided -- the verdict --
    and the hash travels in `figures`, where it is data and no judge is being
    asked a question it cannot answer.
    """
    verdict = _w(attestation.get("verdict"))
    path = _w(attestation.get("path")) or "the file"
    figures = [Figure("sha256", _w(attestation.get("sha256")), "derived"),
               Figure("bytes", _w(attestation.get("bytes")), "derived"),
               Figure("knownVersions", _w(attestation.get("knownVersions")), "derived")]
    statement = {
        "registered": f"The bytes now at {path} are bytes a recorded run produced.",
        "modified": f"{path} is tracked, and the bytes now there are not bytes any run recorded.",
        "superseded": f"The bytes now at {path} were recorded, but are not the version asked for.",
        "untracked": f"{path} exists and no run ever recorded it.",
        "missing": f"There is nothing on disk at {path}.",
    }.get(verdict.strip().lower(), "")
    caveats = () if attestation.get("recoverable", True) else (
        "no preserved copy of this path is recoverable",)
    return Conclusion(ConclusionKind.ATTESTATION, verdict, statement, tuple(figures), None,
                      _settled(ConclusionKind.ATTESTATION, verdict), caveats, tuple(refs))


def from_adjudication(adjudication: dict[str, Any], ledger: EvidenceLedger,
                      *, refs: Sequence[str] = ()) -> Conclusion:
    """`adjudicate.Adjudication.to_dict()` output.

    THE ONE THAT ALREADY PASSED. Measured: `adjudicate`'s own `reason` produces
    4 claims, 0 blocking, and CERTIFIES. It is also the only one of the six that
    is wired all the way to the answer today, which is unlikely to be a
    coincidence -- a sentence that reaches a reader gets corrected.

    So this adapter quotes the engine's reason rather than replacing it, and
    only drops it when a figure in it is not carried. `standing_verdict` is
    preferred over `verdict` because `Adjudication` already decides that an
    earlier blocking verdict outranks a later one, and re-deciding it here would
    be the second copy.
    """
    verdict = _w(adjudication.get("standing_verdict") or adjudication.get("verdict"))
    observed = adjudication.get("observed") or {}
    figures = [Figure(str(observed.get("statistic_name") or "statistic"),
                      _w(observed.get("value"))),
               Figure("p_value", _w(observed.get("p_value"))),
               Figure("n", _w(observed.get("n")))]
    reason = _w(adjudication.get("reason"))
    # The engine's own sentence, kept only if EVERY figure in it is carried.
    # `AntiHallucinationEngine.check` is the arbiter, not a regex of my own:
    # asking the real judge is the only way to know what the real judge says.
    statement = reason
    if reason and AntiHallucinationEngine.check(reason, ledger).blocking:
        statement = _say(
            ledger,
            (f"The pre-registered adjudication is {verdict.upper()}." if verdict else "", []),
            (f"The test reported p {figures[1].written} over {figures[2].written} rows.",
             [figures[1], figures[2]]),
        )
    caveats = _strs(adjudication.get("unevaluable_falsifiers"))
    if adjudication.get("mismatch_kind"):
        caveats += (f"mismatch: {adjudication['mismatch_kind']}",)
    return Conclusion(ConclusionKind.ADJUDICATION, verdict, statement, tuple(figures), None,
                      _settled(ConclusionKind.ADJUDICATION, verdict), caveats, tuple(refs))


# ======================================================================
# THE EVIDENCE SUFFICIENCY GATE — Wave 3 item 7, a QUERY over the above
# ======================================================================
#: What a caller that supplies no open items is told, so an empty answer can
#: never be mistaken for a resolved one. An empty `unresolved` on a run that
#: adjudicated nothing would read as "nothing is open", which is the opposite of
#: the truth.
_NOTHING_ADJUDICATED = (
    "No producing engine has adjudicated anything in this run, so there is no "
    "conclusion to state and nothing here has been settled."
)


@dataclass(frozen=True)
class Note:
    """One line, and the CODE that produced it.

    Deliberately the same shape as `partial_report.Item`, and deliberately not
    imported from it: `partial_report` imports this module, so the dependency
    only runs one way. Two three-field records is cheaper than a cycle.
    """

    text: str
    source: str
    refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "source": self.source, "refs": list(self.refs)}


@dataclass(frozen=True)
class Sufficiency:
    """Have we got enough to answer, what may be said, and what is still open.

    THE THREE QUESTIONS THE ITEM ASKS, and the one it does not get.

        answerable    do we already have enough evidence to answer
        statable      what claim can be safely stated
        unresolved    what remains unresolved

    **`answerable` IS A NECESSARY CONDITION ON FINISHING AND NEVER A SUFFICIENT
    ONE.** A caller may use it to REFUSE a finish. A caller may not use it to
    COMMAND one, and the reason is measured rather than cautious:

    * `BUILD_EVAL` Finding 2: the weak model took 36 steps against a requested
      budget of 8 because `step_budget` counts ledger items as progress, so a
      run can accumulate evidence indefinitely without ever getting nearer an
      answer. "Enough to stop looking" is therefore NOT "enough has happened".
    * `BUILD_EVAL`'s shape table: the strong model's single correct step was an
      honest REFUSAL. A rule that prefers finishing whenever something is
      statable would have talked it out of the one answer it got right.

    What is missing is not a threshold. It is that nothing in this system can
    decide whether a statable claim is the claim the OBJECTIVE asked for.
    Pairing a claim to a question by shared words is the heuristic
    `BUILD_PROVENANCE` §4c refused for figures, and it is no better here. So
    this gate answers "is there something we could say" and refuses "is there
    anything left worth doing"; §7 of `BUILD_SUFFICIENCY.md` states the gap
    rather than closing it with a guess.

    AND `answerable` IS NOT `not unresolved`. They are computed from different
    things and both are routinely true at once: a certified statement beside a
    caveat the producing engine emitted is the ordinary case, not a
    contradiction. `BUILD_CONCLUDE` §8.4 and `BUILD_HANDOFF` §4 both record the
    version of this mistake made from the other side -- "open" computed as "not
    settled" -- and two tests here hold the line in both directions.
    """

    answerable: bool
    statable: tuple[Note, ...] = ()
    unresolved: tuple[Note, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "answerable": self.answerable,
            "statable": [n.to_dict() for n in self.statable],
            "unresolved": [n.to_dict() for n in self.unresolved],
        }


def sufficiency(conclusions: Sequence[Conclusion], ledger: EvidenceLedger,
                *, open_items: Sequence[Note] = ()) -> Sufficiency:
    """Do we already have enough to answer, and what is still open.

    `open_items` are quoted verbatim -- they are `partial_report`'s five records
    of things that HAPPENED (an abandoned plan step, a refused claim, a file
    that moved, a step that failed, an engine's caveat), and re-deriving them
    here would be the second copy this codebase keeps paying for. A caller with
    no run graph passes none and gets a quieter answer, never a falser one.

    A claim is STATABLE when the gate that judges the model CERTIFIES it. Not
    "the statement is non-empty", not "the ledger carries its figures" -- the
    same `AntiHallucinationEngine.check` the answer will face, through
    `Conclusion.survives`, because a sufficiency gate that used a looser test
    than the certifier would declare an answer available that the certifier
    then refuses. That is `carried()`'s rule one layer out.
    """
    statable: list[Note] = []
    # `partial_report.Item` is accepted as-is: it carries the same three fields
    # and normalising here keeps a two-line conversion out of every caller.
    unresolved: list[Note] = [Note(str(i.text), str(i.source), tuple(i.refs))
                              for i in open_items]
    for c in conclusions:
        where = f"conclude.from_{c.kind.value}"
        gate = c.survives(ledger)
        if c.statement and gate.certifiable:
            statable.append(Note(c.statement, f"{where}: statement, certified by "
                                              "antihallucination.AntiHallucinationEngine.check",
                                 c.refs))
        elif c.statement:
            unresolved.append(Note(
                f"A conclusion was reached ({c.verdict}) and its sentence cannot be stated: "
                f"{gate.summary()}",
                f"{where}: statement, refused by "
                "antihallucination.AntiHallucinationEngine.check", c.refs))
        else:
            unresolved.append(Note(
                f"A conclusion was reached ({c.verdict}) and nothing about it can be put in "
                "prose: every figure it holds was derived for presentation or is not carried "
                "by this run's evidence.",
                f"{where}: empty statement", c.refs))
        for caveat in c.caveats:
            unresolved.append(Note(caveat, f"{where}: caveats (quoted from the producing engine)",
                                   c.refs))
        if not c.settled:
            # LAST, WEAKEST, AND LABELLED AS THE VERDICT WORD IT IS. `settled`
            # is a property of the word the producing engine chose, not of the
            # strength of the evidence behind it -- a SUPPORTED adjudication on
            # 12 rows settles exactly as one on 12,000 does.
            unresolved.append(Note(
                f"The producing engine's verdict is {c.verdict!r}, which is not a terminal "
                "verdict for this evidence type.",
                f"{where}: conclude._UNSETTLED (the verdict WORD, not the evidence strength)",
                c.refs))
    if not conclusions:
        unresolved.append(Note(_NOTHING_ADJUDICATED, "conclude.sufficiency: no conclusions given"))
    return Sufficiency(bool(statable), tuple(statable), tuple(unresolved))
