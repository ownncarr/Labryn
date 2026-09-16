"""What crossed the boundary between two engines, and whether it survived.

THE PROBLEM THIS SOLVES. Labrynn has ~78 engines and a value travels through
many of them before it reaches an answer: a file is profiled, transformed,
modelled, verified, quoted. Every engine is individually careful. Nothing
watches the SEAMS. So a column that silently retypes from float64 to object
between `transform_data` and `model_train` does not raise -- it changes a
regression coefficient, and the run reports the new number with full
confidence. That is the failure mode this codebase keeps meeting: not a crash,
a confidently wrong result, which is the only kind of regression that matters.

Three measured instances of exactly this shape, none of which raised:
  * an emitter fidelity test used `check_dtype=False`, so a `derive` divergence
    that moves a coefficient passed;
  * `path` and `output_path` resolved against different roots, so a run wrote
    `data/data/x.csv` and then read a DIFFERENT file with the same basename and
    different numbers -- figure mis-attribution, no error anywhere;
  * a refused measurement stayed in the step's stdout, and a later reader
    admitted it as evidence because it only looked at the step.

WHAT THIS IS. A ledger of HANDOFFS. Each one records what a value looked like
before an operation and after it, where it came from, and who is about to read
it. Then a set of pure checks reads consecutive handoffs and asks whether the
change is one the operation could legitimately have made. A `filter` may drop
rows; it may not invent a column. A `derive` may add a column; it may not
retype an existing one. Nothing may turn a proportion into 1.4.

RECORDED, NOT INFERRED. This is the same correction the provenance code needs:
"who wrote this file" is currently answered by diffing filesystem mtimes, which
fails open on any exception and does not survive a restart. A handoff is
written by the code performing it, at the moment it performs it, with the
arguments it was given. A fact recorded at the seam cannot be re-derived
wrongly later, because there is nothing left to derive.

FAIL CLOSED, ALWAYS. Every check returns `Check(ran, passed, why)` and a check
that could not run is NOT a check that passed. That distinction is not
theoretical here: elsewhere in this codebase a leakage screen that threw an
exception left `leakage = None`, the caller did `(leakage or {}).get(...)`, the
conjunction was satisfied, and a finding built on a target proxy certified
itself. An absent check is not a passed check, and the type is what makes that
unforgettable rather than something each caller has to remember.

WHAT THIS DELIBERATELY DOES NOT DO. It does not judge whether an analysis is
the RIGHT one. "Should this have been a median rather than a mean", "is this
join a fan-out", "does this grouping answer the question asked" are semantic
questions that a deterministic check cannot answer and should not pretend to.
Those go to an inspector subagent -- see `escalations()`, which selects the
handoffs worth a second opinion rather than sending all of them. A subagent on
every handoff would be slow, and worse, would put a language model's guess in
front of facts that are simply true or false.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, fields
from typing import Any, Callable, NamedTuple, Optional

#: Below this many rows, proportional checks are noise rather than signal: a
#: 2-row table losing 1 row is a 50% collapse and means nothing.
_MIN_ROWS_FOR_RATIO = 20

#: A drop steeper than this, with no operation that declares it filters, is
#: reported. Not a law -- a legitimate filter can drop 99% -- which is why the
#: check only fires when the OPERATION does not declare filtering.
_COLLAPSE_RATIO = 0.5

#: Operations that may legitimately change the row count, and in which
#: direction. DERIVED INTO the checks rather than re-listed inside each one:
#: three checks need this fact and three hand-written copies is how two of them
#: come to disagree.
_MAY_DROP_ROWS = frozenset({"filter", "dropna", "drop_duplicates", "sample",
                            "head", "query", "groupby", "aggregate", "pivot",
                            "resample", "join", "merge", "split"})
_MAY_ADD_ROWS = frozenset({"join", "merge", "concat", "append", "resample",
                           "pivot", "explode", "unstack"})

#: Operations that exist to add or change columns. Anything else changing a
#: column's TYPE is doing it by accident.
_MAY_RETYPE = frozenset({"derive", "cast", "astype", "parse_dates", "encode",
                         "normalise", "normalize", "scale", "fillna", "rename"})


class Check(NamedTuple):
    """Did the check run, and did it pass.

    `ran=False` is NOT `passed=True`. Read `passed` on its own and a screen that
    crashed reads exactly like a screen that found nothing -- which is how a
    leakage screen that threw once certified a finding built on a target proxy.
    `verdict()` is the only correct way to collapse this to a boolean, and it
    treats "could not check" as a failure.
    """

    ran: bool
    passed: bool
    why: str = ""

    def verdict(self) -> bool:
        """True only if the check ran AND passed."""
        return self.ran and self.passed


@dataclass(frozen=True, slots=True)
class Shape:
    """What a value looked like at one side of a boundary.

    Deliberately NOT the value. A flow ledger that kept payloads would be a
    second copy of every intermediate table -- memory, and worse, a second place
    a figure could be read from. This keeps only what a check needs to notice
    that something changed in a way the operation cannot explain.
    """

    kind: str = "absent"          # table | series | scalar | mapping | sequence | absent
    rows: Optional[int] = None
    columns: tuple[str, ...] = ()
    dtypes: dict[str, str] = field(default_factory=dict)
    nulls: dict[str, int] = field(default_factory=dict)
    #: (min, max) per numeric column. Enough to notice a proportion leaving
    #: [0, 1] or a count going negative, without keeping the column.
    ranges: dict[str, tuple[float, float]] = field(default_factory=dict)
    #: Where it came from, if it came from a file.
    source: Optional[str] = None
    #: None means UNKNOWN, and unknown is not "no". A check that treats unknown
    #: provenance as clean is the laundering hole, not a guard against it.
    authored_by_model: Optional[bool] = None

    @property
    def known(self) -> bool:
        return self.kind != "absent"


@dataclass(frozen=True, slots=True)
class Handoff:
    """One value crossing one boundary, with what was done to it."""

    seq: int
    from_engine: str
    to_engine: str
    operation: str
    before: Shape = field(default_factory=Shape)
    after: Shape = field(default_factory=Shape)
    args: dict[str, Any] = field(default_factory=dict)
    ok: bool = True
    note: str = ""

    @property
    def where(self) -> str:
        return f"{self.from_engine} -> {self.to_engine} [{self.operation}]"


@dataclass(frozen=True, slots=True)
class Violation:
    """A handoff a check could not explain."""

    handoff: Handoff
    check: str
    why: str
    #: "halt" stops the step and hands the reason back to the model so it can
    #: correct course; "note" is recorded and reported but does not interrupt.
    #: The split exists because a wrong-but-recoverable shape change is worth a
    #: step, and a merely surprising one is not worth killing a run over.
    severity: str = "halt"

    def __str__(self) -> str:
        return f"{self.handoff.where}: {self.why}"


# ---------------------------------------------------------------------------
# The checks. Each is a pure function of ONE handoff.
# ---------------------------------------------------------------------------
# Pure and single-argument on purpose: a check that reached for run state could
# read a fact some other site derives differently, and then two sites would
# disagree about whether the same handoff was legal. Everything a check needs
# is in the handoff, because the code that performed the operation put it there.

def _a_column_does_not_vanish_unannounced(h: Handoff) -> Check:
    """Columns present before and absent after, where nothing selected them."""
    if not (h.before.known and h.after.known):
        return Check(False, False, "one side of the handoff has no recorded shape")
    if h.before.kind != "table" or h.after.kind != "table":
        return Check(True, True, "not a table-to-table handoff")
    lost = tuple(c for c in h.before.columns if c not in h.after.columns)
    if not lost:
        return Check(True, True, "every column survived")
    # A select/drop/aggregate says in its own arguments which columns it keeps.
    declared = {str(v) for v in _flatten(h.args)}
    undeclared = tuple(c for c in lost if c not in declared)
    if not undeclared:
        return Check(True, True, "the lost columns are named in the arguments")
    return Check(True, False,
                 f"{h.operation} dropped {', '.join(undeclared)} without naming "
                 f"{'it' if len(undeclared) == 1 else 'them'} in its arguments")


def _a_dtype_does_not_change_by_accident(h: Handoff) -> Check:
    """A column that retypes under an operation that does not retype.

    THE MEASURED CASE. A `derive` emitted a column as object where the engine
    produced float64. Nothing raised, the suite was green because the fidelity
    test passed `check_dtype=False`, and the difference moved a regression
    coefficient. A dtype change is either the point of the operation or a bug.
    """
    if not (h.before.known and h.after.known):
        return Check(False, False, "one side of the handoff has no recorded shape")
    if not (h.before.dtypes or h.after.dtypes):
        return Check(True, True, "this handoff carries no typed columns")
    if h.operation in _MAY_RETYPE:
        return Check(True, True, f"{h.operation} may change types")
    moved = [f"{c}: {h.before.dtypes[c]} -> {h.after.dtypes[c]}"
             for c in h.before.dtypes
             if c in h.after.dtypes and h.before.dtypes[c] != h.after.dtypes[c]]
    if not moved:
        return Check(True, True, "every shared column kept its type")
    return Check(True, False,
                 f"{h.operation} does not change types, but " + "; ".join(moved))


def _rows_do_not_collapse_without_a_filter(h: Handoff) -> Check:
    """Most of the data disappearing under an operation that does not filter."""
    before, after = h.before.rows, h.after.rows
    if before is None or after is None:
        return Check(False, False, "row counts were not recorded on both sides")
    if h.operation in _MAY_DROP_ROWS:
        return Check(True, True, f"{h.operation} may drop rows")
    if before < _MIN_ROWS_FOR_RATIO:
        return Check(True, True, "too few rows for a ratio to mean anything")
    if after > before and h.operation not in _MAY_ADD_ROWS:
        return Check(True, False,
                     f"{h.operation} does not add rows, but {before} became {after} "
                     "-- a fan-out like this is how a join silently multiplies a total")
    if after >= before * _COLLAPSE_RATIO:
        return Check(True, True, f"{before} -> {after} rows, within tolerance")
    return Check(True, False,
                 f"{h.operation} does not filter, but {before} rows became {after}")


def _nulls_are_not_injected(h: Handoff) -> Check:
    """A column gaining nulls it did not have.

    New nulls under a non-filling operation mean a key did not match, a cast
    failed silently, or a merge missed -- and every one of those reaches a mean
    as a smaller denominator that nothing announces.
    """
    if not (h.before.known and h.after.known):
        return Check(False, False, "one side of the handoff has no recorded shape")
    if not (h.before.nulls or h.after.nulls):
        return Check(True, True, "this handoff carries no counted columns")
    if h.operation in _MAY_ADD_ROWS or h.operation in _MAY_RETYPE:
        return Check(True, True, f"{h.operation} may introduce nulls")
    gained = [f"{c}: {h.before.nulls[c]} -> {h.after.nulls[c]}"
              for c in h.before.nulls
              if c in h.after.nulls and h.after.nulls[c] > h.before.nulls[c]]
    if not gained:
        return Check(True, True, "no column gained nulls")
    return Check(True, False,
                 f"{h.operation} introduced missing values: " + "; ".join(gained))


def _a_proportion_stays_a_proportion(h: Handoff) -> Check:
    """A column that was bounded in [0, 1] leaving it.

    Almost always a rate averaged as if it were a total, or a percentage added
    to a fraction. The clash this codebase already gates on at the ANSWER; this
    catches it at the seam where it happened, which is where it can still be
    fixed rather than merely refused.
    """
    if not (h.before.known and h.after.known):
        return Check(False, False, "one side of the handoff has no recorded shape")
    if not h.before.ranges:
        return Check(True, True, "nothing numeric was bounded before this operation")
    escaped = []
    for col, (lo, hi) in h.before.ranges.items():
        if col not in h.after.ranges:
            continue
        if not (_finite(lo) and _finite(hi)) or lo < 0.0 or hi > 1.0:
            continue  # was not a proportion to begin with
        a_lo, a_hi = h.after.ranges[col]
        if not (_finite(a_lo) and _finite(a_hi)):
            continue
        if a_lo < -1e-9 or a_hi > 1.0 + 1e-9:
            escaped.append(f"{col}: [{lo:g}, {hi:g}] -> [{a_lo:g}, {a_hi:g}]")
    if not escaped:
        return Check(True, True, "every bounded column stayed bounded")
    return Check(True, False,
                 "a column bounded in [0, 1] left those bounds, which is what "
                 "averaging a rate as though it were a total looks like: "
                 + "; ".join(escaped))


def _provenance_does_not_launder(h: Handoff) -> Check:
    """A model-authored file must not become an input that grounds an answer.

    UNKNOWN IS NOT CLEAN. `authored_by_model is None` means nobody recorded it,
    and treating that as False is exactly the hole: the one measured laundering
    route ran through a step where no snapshot was taken at all, so the file's
    authorship was never established and every downstream check read the silence
    as innocence.
    """
    if h.after.source is None:
        return Check(True, True, "this handoff did not read from a file")
    if h.after.authored_by_model is None:
        return Check(False, False,
                     f"nothing recorded who wrote {h.after.source}, so its "
                     "admissibility is unknown rather than clean")
    if h.after.authored_by_model:
        return Check(True, False,
                     f"{h.after.source} was written by this run, so measuring it "
                     "measures what the model decided, not what the data says")
    return Check(True, True, "the source is not model-authored")


#: Every check, in one tuple. `inspect_handoff` iterates this; adding a check is
#: adding a function here and nothing else. A list of check NAMES kept anywhere
#: else would be the drift seam -- so there isn't one, and `demo()` asserts that
#: every module-level `_check`-shaped function is in here.
CHECKS: tuple[Callable[[Handoff], Check], ...] = (
    _a_column_does_not_vanish_unannounced,
    _a_dtype_does_not_change_by_accident,
    _rows_do_not_collapse_without_a_filter,
    _nulls_are_not_injected,
    _a_proportion_stays_a_proportion,
    _provenance_does_not_launder,
)

#: Checks whose failure is worth interrupting the run for. The rest are
#: recorded and reported. Laundering and an unexplained retype change the
#: NUMBER; a column vanishing is usually the model doing what it meant to.
_HALTING = frozenset({
    "_a_dtype_does_not_change_by_accident",
    "_a_proportion_stays_a_proportion",
    "_provenance_does_not_launder",
    "_rows_do_not_collapse_without_a_filter",
})


def inspect_handoff(h: Handoff) -> list[Violation]:
    """Run every check against one handoff.

    A check that could not run produces a violation too, at "note" severity --
    the run is not stopped for it, but "we did not look" is on the record
    instead of being indistinguishable from "we looked and it was fine".
    """
    out: list[Violation] = []
    for check in CHECKS:
        try:
            verdict = check(h)
        except Exception as exc:  # a check must never break the run it guards
            out.append(Violation(h, check.__name__,
                                 f"the check itself raised {type(exc).__name__}: {exc}",
                                 "note"))
            continue
        if verdict.verdict():
            continue
        severity = ("note" if not verdict.ran
                    else "halt" if check.__name__ in _HALTING else "note")
        out.append(Violation(h, check.__name__, verdict.why, severity))
    return out


class FlowLedger:
    """Every handoff this run made, in order, with its verdicts.

    ONE WRITER, like `RunState`: the code performing the handoff. Readers do not
    reconstruct the flow from step transcripts -- reconstruction is where two
    readers come to disagree about what happened, and this codebase has six
    different rules for "did this run ground anything" for exactly that reason.
    """

    def __init__(self) -> None:
        self._handoffs: list[Handoff] = []
        self._violations: list[Violation] = []

    def record(self, from_engine: str, to_engine: str, operation: str,
               before: Optional[Shape] = None, after: Optional[Shape] = None,
               args: Optional[dict[str, Any]] = None, ok: bool = True,
               note: str = "") -> list[Violation]:
        """Record one handoff and return anything the checks could not explain."""
        h = Handoff(
            seq=len(self._handoffs), from_engine=from_engine, to_engine=to_engine,
            operation=str(operation or "?"), before=before or Shape(),
            after=after or Shape(), args=dict(args or {}), ok=ok, note=note,
        )
        self._handoffs.append(h)
        found = inspect_handoff(h)
        self._violations.extend(found)
        return found

    @property
    def handoffs(self) -> tuple[Handoff, ...]:
        return tuple(self._handoffs)

    @property
    def violations(self) -> tuple[Violation, ...]:
        return tuple(self._violations)

    def halting(self) -> tuple[Violation, ...]:
        return tuple(v for v in self._violations if v.severity == "halt")

    def escalations(self) -> tuple[Handoff, ...]:
        """Handoffs worth a subagent's second opinion.

        SELECTED, not all of them. A language model asked about every handoff is
        slow and, worse, puts a guess in front of facts that are simply true or
        false -- the deterministic checks above already settle those. What a
        subagent is for is the question no predicate can answer: whether the
        operation was the RIGHT one for the objective. So it is offered the
        handoffs where something is off but the checks could not say what:

          * a check could not run (the shape was never recorded), so the
            deterministic layer is blind here rather than satisfied;
          * the operation reshaped the data substantially -- a changed row count
            AND a changed column set -- which is where a wrong grouping key or a
            fan-out join hides while every individual check passes.
        """
        unchecked = {v.handoff.seq for v in self._violations if v.severity == "note"}
        out = []
        for h in self._handoffs:
            reshaped = (
                h.before.known and h.after.known
                and h.before.rows is not None and h.after.rows is not None
                and h.before.rows != h.after.rows
                and set(h.before.columns) != set(h.after.columns)
            )
            if h.seq in unchecked or reshaped:
                out.append(h)
        return tuple(out)

    def report(self) -> dict[str, Any]:
        """The flow, as data, for a gate or a measure to read."""
        return {
            "handoffs": [
                {"seq": h.seq, "where": h.where, "operation": h.operation,
                 "rowsBefore": h.before.rows, "rowsAfter": h.after.rows,
                 "columnsBefore": list(h.before.columns),
                 "columnsAfter": list(h.after.columns),
                 "source": h.after.source, "ok": h.ok, "note": h.note}
                for h in self._handoffs
            ],
            "violations": [
                {"seq": v.handoff.seq, "where": v.handoff.where, "check": v.check,
                 "why": v.why, "severity": v.severity}
                for v in self._violations
            ],
            "halting": len(self.halting()),
            "escalations": [h.seq for h in self.escalations()],
        }


# ---------------------------------------------------------------------------
# Building a Shape from a real value
# ---------------------------------------------------------------------------

def review_brief(report: dict[str, Any], objective: str) -> str:
    """The flow, written out for an inspector subagent to judge.

    ONE RENDERING, here, rather than a format string at the call site. The
    subagent's rules in `subagent.FLOW` promise it "one record per operation,
    with the rows, the columns, the types and the numeric ranges on either side
    of it" -- and a promise made in one file about text built in another is the
    drift seam this codebase keeps meeting. Whatever this emits is what that
    worker was told it would get.

    Deliberately says what the deterministic layer ALREADY decided, so the
    subagent does not spend its steps re-finding a retype the checks caught. Its
    value is entirely in the questions no predicate can answer.
    """
    lines = [
        f"OBJECTIVE: {objective}",
        "",
        "WHAT HAPPENED TO THE DATA, one line per operation:",
    ]
    for h in report.get("handoffs", ()):
        lines.append(
            f"  op {h['seq']} {h['operation']}: "
            f"{h.get('rowsBefore')} -> {h.get('rowsAfter')} rows, "
            f"{len(h.get('columnsBefore') or ())} -> "
            f"{len(h.get('columnsAfter') or ())} columns"
        )
        gained = [c for c in (h.get("columnsAfter") or ())
                  if c not in (h.get("columnsBefore") or ())]
        lost = [c for c in (h.get("columnsBefore") or ())
                if c not in (h.get("columnsAfter") or ())]
        if gained:
            lines.append(f"      added: {', '.join(gained)}")
        if lost:
            lines.append(f"      dropped: {', '.join(lost)}")

    decided = report.get("violations") or []
    if decided:
        lines += ["", "ALREADY DECIDED by the deterministic checks -- do not "
                      "spend a step re-finding these:"]
        lines += [f"  - [{v['severity']}] {v['why']}" for v in decided]

    escalated = report.get("escalations") or []
    lines += [
        "",
        "WHAT IS LEFT FOR YOU. " + (
            f"Operations {', '.join(str(s) for s in escalated)} reshaped the data "
            "in ways the checks could not judge, or could not see at all."
            if escalated else
            "No operation was flagged; read the flow anyway and say whether "
            "these steps answer the objective."
        ),
        "",
        "The arithmetic ran. The question is whether the figures it produced "
        "can mean what the objective needs them to mean.",
    ]
    return "\n".join(lines)


def shape_of(value: Any, source: Optional[str] = None,
             authored_by_model: Optional[bool] = None) -> Shape:
    """Fingerprint a value without keeping it.

    Never raises. A fingerprint that threw would take down the operation it was
    only supposed to be watching -- but note the failure mode is `kind="absent"`,
    and every check treats an absent shape as COULD NOT RUN rather than as fine.
    Silence here costs a "we did not look" on the record, never a false pass.
    """
    if value is None:
        return Shape(source=source, authored_by_model=authored_by_model)
    try:
        return _shape_of(value, source, authored_by_model)
    except Exception:
        return Shape(source=source, authored_by_model=authored_by_model)


def _shape_of(value: Any, source: Optional[str],
              authored: Optional[bool]) -> Shape:
    cols = getattr(value, "columns", None)
    if cols is not None and hasattr(value, "dtypes"):        # DataFrame
        names = tuple(str(c) for c in cols)
        nulls = {str(c): int(value[c].isna().sum()) for c in cols}
        dtypes = {str(c): str(value[c].dtype) for c in cols}
        ranges = {}
        for c in cols:
            col = value[c]
            if str(col.dtype).startswith(("int", "float", "uint")):
                try:
                    lo, hi = col.min(), col.max()
                    ranges[str(c)] = (float(lo), float(hi))
                except (TypeError, ValueError):
                    pass
        return Shape("table", int(len(value)), names, dtypes, nulls, ranges,
                     source, authored)
    if hasattr(value, "dtype") and hasattr(value, "__len__"):  # Series/ndarray
        name = str(getattr(value, "name", "") or "value")
        nulls = {}
        try:
            nulls = {name: int(value.isna().sum())}
        except AttributeError:
            pass
        return Shape("series", int(len(value)), (name,),
                     {name: str(value.dtype)}, nulls, {}, source, authored)
    if isinstance(value, dict):
        return Shape("mapping", len(value), tuple(str(k) for k in value),
                     {}, {}, {}, source, authored)
    if isinstance(value, (list, tuple)):
        return Shape("sequence", len(value), (), {}, {}, {}, source, authored)
    if isinstance(value, (int, float, bool, str)):
        rng = ({"value": (float(value), float(value))}
               if isinstance(value, (int, float)) and not isinstance(value, bool)
               and _finite(value) else {})
        return Shape("scalar", None, (), {}, {}, rng, source, authored)
    return Shape("scalar", None, (), {}, {}, {}, source, authored)


def _flatten(obj: Any) -> list[Any]:
    """Every leaf in a nested structure, so a check can ask 'was this named'."""
    if isinstance(obj, dict):
        return [x for v in obj.values() for x in _flatten(v)] + list(obj.keys())
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [x for v in obj for x in _flatten(v)]
    return [obj]


def _finite(x: Any) -> bool:
    try:
        return math.isfinite(float(x))
    except (TypeError, ValueError):
        return False


def demo() -> None:
    """The check. Every assertion is a failure this engine exists to catch."""
    import types

    # A check that could not run must NOT read as a pass.
    assert Check(False, True).verdict() is False, "absent is not passed"
    assert Check(True, True).verdict() is True

    led = FlowLedger()

    # 1. A dtype changing under an operation that does not retype.
    before = Shape("table", 100, ("a", "b"), {"a": "float64", "b": "int64"},
                   {"a": 0, "b": 0}, {}, None, False)
    after = Shape("table", 100, ("a", "b"), {"a": "object", "b": "int64"},
                  {"a": 0, "b": 0}, {}, None, False)
    v = led.record("data_engine", "model_engine", "select", before, after)
    assert any(x.check == "_a_dtype_does_not_change_by_accident" for x in v), v
    assert any(x.severity == "halt" for x in v), "a silent retype must halt"

    # 2. A rate averaged as a total: [0,1] leaves its bounds.
    b2 = Shape("table", 50, ("rate",), {"rate": "float64"}, {"rate": 0},
               {"rate": (0.0, 1.0)}, None, False)
    a2 = Shape("table", 50, ("rate",), {"rate": "float64"}, {"rate": 0},
               {"rate": (0.0, 4.2)}, None, False)
    v = led.record("data_engine", "artifact_engine", "select", b2, a2)
    assert any(x.check == "_a_proportion_stays_a_proportion" for x in v), v

    # 3. Laundering: a model-authored file becoming an input.
    b3 = Shape("table", 10, ("x",), {"x": "int64"}, {"x": 0}, {}, None, False)
    a3 = Shape("table", 10, ("x",), {"x": "int64"}, {"x": 0}, {},
               "out.csv", True)
    v = led.record("workspace", "data_engine", "read", b3, a3)
    assert any(x.check == "_provenance_does_not_launder" and x.severity == "halt"
               for x in v), v

    # 4. UNKNOWN provenance is not clean provenance.
    a4 = Shape("table", 10, ("x",), {"x": "int64"}, {"x": 0}, {}, "mystery.csv", None)
    v = led.record("workspace", "data_engine", "read", b3, a4)
    assert any(x.check == "_provenance_does_not_launder" for x in v), \
        "unrecorded authorship must read as unknown, never as clean"

    # 5. A legitimate filter must NOT be flagged -- a checker that cries wolf
    #    gets switched off, and then it guards nothing.
    b5 = Shape("table", 100, ("a",), {"a": "int64"}, {"a": 0}, {}, None, False)
    a5 = Shape("table", 20, ("a",), {"a": "int64"}, {"a": 0}, {}, None, False)
    assert not led.record("data_engine", "data_engine", "filter", b5, a5), \
        ("a filter may drop rows, and must raise no note either -- a checker "
         "that cries wolf on ordinary work is one somebody switches off")

    # 6. A fan-out join that multiplies a total.
    a6 = Shape("table", 400, ("a",), {"a": "int64"}, {"a": 0}, {}, None, False)
    v = led.record("data_engine", "data_engine", "select", b5, a6)
    assert any(x.check == "_rows_do_not_collapse_without_a_filter" for x in v), v

    # 7. shape_of never raises, and its failure is ABSENT, not clean.
    class Hostile:
        columns = property(lambda self: (_ for _ in ()).throw(RuntimeError("no")))
    assert shape_of(Hostile()).kind in {"scalar", "absent"}
    assert shape_of(None).known is False

    # 8. shape_of on ordinary values.
    assert shape_of({"a": 1}).kind == "mapping"
    assert shape_of([1, 2, 3]).rows == 3
    assert shape_of(0.5).ranges == {"value": (0.5, 0.5)}

    # 9. CHECKS is the whole registry -- no check may exist and not be wired.
    here = globals()
    defined = {n for n, o in here.items()
               if isinstance(o, types.FunctionType) and n.startswith("_a_")
               or isinstance(o, types.FunctionType) and n.startswith("_rows_")
               or isinstance(o, types.FunctionType) and n.startswith("_nulls_")
               or isinstance(o, types.FunctionType) and n.startswith("_provenance_")}
    wired = {c.__name__ for c in CHECKS}
    assert defined <= wired, f"a check exists but is not in CHECKS: {defined - wired}"
    assert _HALTING <= wired, f"_HALTING names a check that does not exist: {_HALTING - wired}"

    # 10. The report is data, and escalations select rather than include all.
    rep = led.report()
    assert rep["halting"] >= 2, "the halting cases above must reach the report"
    assert len(rep["handoffs"]) == len(led.handoffs), "the report drops handoffs"
    assert len(rep["violations"]) == len(led.violations), "the report drops violations"
    assert len(led.escalations()) < len(led.handoffs), \
        "escalating every handoff is the same as escalating none"
    print(f"flow_inspector: ok ({len(led.handoffs)} handoffs, "
          f"{len(led.violations)} violations, {len(led.halting())} halting)")


if __name__ == "__main__":  # pragma: no cover
    demo()
