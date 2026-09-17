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
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, fields, replace
from typing import Any, Callable, Iterator, NamedTuple, Optional, Sequence

#: Below this many rows, proportional checks are noise rather than signal: a
#: 2-row table losing 1 row is a 50% collapse and means nothing.
_MIN_ROWS_FOR_RATIO = 20

#: A drop steeper than this, with no operation that declares it filters, is
#: reported. Not a law -- a legitimate filter can drop 99% -- which is why the
#: check only fires when the OPERATION does not declare filtering.
_COLLAPSE_RATIO = 0.5

#: Operations that may legitimately change the row count, and in which
#: direction.
#:
#: THESE ARE THE ENGINE'S OWN OP NAMES, and `demo()` asserts it. The first
#: version of this file was written in pandas vocabulary -- `drop_duplicates`,
#: `groupby`, `fillna`, `merge`, `query`, `head` -- and SEVENTEEN of the
#: twenty-six names were not operations that exist, while seven real ops
#: (`dedupe`, `drop`, `impute`, `match_rules`, `outliers`, `select`, `sort`)
#: appeared nowhere. The comment sitting here congratulated itself on three
#: checks sharing one set instead of keeping three copies that could disagree
#: -- while the set disagreed with the only consumer it has.
#:
#: Measured cost of that: `dedupe` read as an unexplained collapse, `scale`
#: read as a proportion escaping its bounds, and a groupby mean of an integer
#: column -- the most common analysis operation in this product -- read as a
#: silent retype. Every one failed the step.
_MAY_DROP_ROWS = frozenset({"filter", "dedupe", "outliers", "aggregate",
                            "pivot", "resample", "join", "match_rules"})
_MAY_ADD_ROWS = frozenset({"join", "pivot", "resample"})

#: Operations that exist to add or change columns, plus the ones that change a
#: type as an unavoidable consequence of what they do: an aggregate's mean of an
#: integer column is a float, a join's unmatched rows make an integer column
#: nullable, an impute's fill value may widen.
_MAY_RETYPE = frozenset({"astype", "encode", "scale", "impute", "derive",
                         "aggregate", "pivot", "resample", "join",
                         "match_rules", "rename"})

#: Operations whose PURPOSE is to move numbers onto a different scale. A
#: proportion leaving [0, 1] under one of these is the operation working --
#: z-scores are negative by construction -- so the bounds check does not apply.
#: `aggregate` is deliberately NOT here: summing a rate is the defect.
_MAY_RESCALE = frozenset({"scale", "encode", "derive", "astype"})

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
    #: Did the check actually RUN. False means the harness was blind here, which
    #: is a different fact from "it looked and disliked what it saw" -- and it
    #: is the only one worth a subagent's time. Kept on the violation because
    #: `escalations` used to select on severity=="note" and therefore escalated
    #: every ordinary aggregate: half of all clean transforms bought an 8-step
    #: LLM worker under a comment promising the gate was narrow.
    ran: bool = True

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
    # SELECT/AGGREGATE/PIVOT NAME WHAT THEY KEEP, NOT WHAT THEY DROP. The
    # first version asked whether the LOST columns were named in the arguments,
    # which is backwards for every op that survives by selection -- so a plain
    # `select` of two columns reported the other six as vanishing unannounced,
    # and every aggregate and pivot did the same. Measured: 8 of 16 realistic
    # transforms raised this, and because `escalations` selected on any note,
    # half of all clean work bought an 8-step LLM worker.
    declared = {str(v) for v in _flatten(h.args)}
    if set(h.after.columns) <= declared | set(h.before.columns) & declared:
        return Check(True, True, "the surviving columns are named in the arguments")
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
    # A WIDENING IS NOT A RETYPE DEFECT. int64 -> float64 is a fact of pandas
    # life -- a mean, a fill, an unmatched join row -- and halting on it broke
    # the most common analysis op in the product. The measured defect was
    # float64 -> OBJECT: a number becoming text, which is what silently moves a
    # coefficient. So the check is the numeric/non-numeric crossing, not
    # inequality.
    moved = [f"{c}: {h.before.dtypes[c]} -> {h.after.dtypes[c]}"
             for c in h.before.dtypes
             if c in h.after.dtypes
             and _numeric(h.before.dtypes[c]) != _numeric(h.after.dtypes[c])]
    if not moved:
        return Check(True, True, "every shared column kept its type")
    return Check(True, False,
                 f"{h.operation} does not change what a column IS, but "
                 + "; ".join(moved))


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
    # A JOIN IS NOT EXEMPT, it is the whole point. The first version exempted
    # every op in _MAY_ADD_ROWS and _MAY_RETYPE -- which is to say it exempted
    # `join`, the exact operation its own docstring cites ("a key did not
    # match"). Measured: a left join that left 95 of 100 rows null passed
    # clean and was not even escalated.
    #
    # A join legitimately nulls SOME rows. What it may not do quietly is null
    # MOST of them, because that is a key that does not match, and every mean
    # downstream then has a denominator nobody announced.
    rows = h.after.rows or 0
    if h.operation in _MAY_RETYPE and h.operation not in _MAY_ADD_ROWS:
        return Check(True, True, f"{h.operation} may introduce nulls")
    # NEW COLUMNS COUNT. Looking only at columns present BEFORE misses the
    # signature of the defect this check exists for: a left join whose key does
    # not match brings its right-hand columns in almost entirely null, and those
    # columns did not exist a moment ago. Measured: 195 of 200 rows unmatched,
    # and this check saw nothing at all because `extra` was not in `before`.
    added = {c: h.after.nulls[c] - h.before.nulls.get(c, 0)
             for c in h.after.nulls
             if h.after.nulls[c] > h.before.nulls.get(c, 0)}
    if not added:
        return Check(True, True, "no column gained nulls")
    if h.operation in _MAY_ADD_ROWS:
        # Tolerated up to the point where the join stopped matching.
        heavy = {c: n for c, n in added.items()
                 if rows >= _MIN_ROWS_FOR_RATIO and n > rows * _COLLAPSE_RATIO}
        if not heavy:
            return Check(True, True,
                         f"{h.operation} nulled some rows, which it may")
        return Check(True, False,
                     f"{h.operation} left most rows with no value in "
                     + ", ".join(f"{c} ({n} of {rows})" for c, n in heavy.items())
                     + " -- that is a key that did not match, and every mean "
                       "downstream now has a denominator nobody announced")
    return Check(True, False,
                 f"{h.operation} introduced missing values: "
                 + "; ".join(f"{c}: {h.before.nulls[c]} -> {h.after.nulls[c]}"
                             for c in added))


def _a_proportion_stays_a_proportion(h: Handoff) -> Check:
    """A column that was bounded in [0, 1] leaving it.

    Almost always a rate averaged as if it were a total, or a percentage added
    to a fraction. The clash this codebase already gates on at the ANSWER; this
    catches it at the seam where it happened, which is where it can still be
    fixed rather than merely refused.
    """
    if not (h.before.known and h.after.known):
        return Check(False, False, "one side of the handoff has no recorded shape")
    if h.operation in _MAY_RESCALE:
        return Check(True, True, f"{h.operation} exists to move numbers onto "
                                 "another scale")
    if not h.before.ranges:
        return Check(True, True, "nothing numeric was bounded before this operation")
    escaped = []
    for col, (lo, hi) in h.before.ranges.items():
        if col not in h.after.ranges:
            continue
        if not (_finite(lo) and _finite(hi)) or lo < 0.0 or hi > 1.0:
            continue  # was not a proportion to begin with
        # AN INTEGER COLUMN INSIDE [0, 1] IS AN INDICATOR, NOT A PROPORTION.
        # Counting the flagged rows per group is the point of a 0/1 column, and
        # reading that as "a rate summed as a total" halted an entirely correct
        # analysis. A proportion is a float.
        if not _numeric(h.before.dtypes.get(col, ""), floats_only=True):
            continue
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


# ---------------------------------------------------------------------------
# THE MODEL BOUNDARY
# ---------------------------------------------------------------------------
# The seam above is between two SHAPES of a table. This one is between a table
# and a CLAIM, and it is where a confidently wrong answer is actually made: a
# split that puts the same row on both sides, a time series cut at random, a
# feature that restates the target. None of those raises, none of them shows up
# in the shape of anything, and every one of them moves the score UPWARDS --
# which is the direction nobody investigates.
#
# THE OP NAMES ARE DEFINED HERE AND IMPORTED BY `model_engine`, the same
# correction the op vocabulary above needed: a seam recorded under a name the
# checks do not know is a seam nothing watches, and it looks identical to a
# clean one. `demo()` asserts these do not collide with `data_engine.OP_NAMES`,
# because a model check firing on an `aggregate` would be the mirror mistake.

#: The handoff from the loaded frame to the design matrix the folds are cut in.
SPLIT = "split"
#: The handoff from the design matrix to the number the run will report.
SCORE = "score"

#: A headline skill score at or above this is NOTED. It is not evidence of a
#: defect -- see `_a_score_is_not_too_good_for_the_task` -- so it never halts.
_TOO_GOOD = 0.99


def fold_facts(splits: Any, *, order_key: Any = None, ids: Any = None) -> dict[str, Any]:
    """What a split actually did, counted where it happened.

    `splits` is what every sklearn splitter yields: ``(train_positions,
    test_positions)`` per fold. `order_key` and `ids` are positionally aligned
    with the rows the splitter saw -- the time axis and the entity key, if the
    caller has them.

    RECORDED, NOT INFERRED, for the same reason as every other handoff: fold
    membership exists only inside the call that produced it, and a reader
    reconstructing it later from the splitter's name would be guessing at
    exactly the thing that went wrong. Counting is not judging -- whether an
    overlap of 17 ids is legitimate is the check's question, not this one's.

    Never raises. A fact it could not count is `None`, and a check reading
    `None` reports that it could not run rather than that it passed.

    ponytail: plain Python sets over the fold indices, so this module keeps its
    stdlib-only import list (it is imported by `data_engine` itself). That is
    O(rows) per fold -- about 0.1s on the 100k-row cap, next to four
    cross-validated fits. If a bigger cap ever makes it visible, vectorise with
    numpy HERE; do not count fewer folds.
    """
    out: dict[str, Any] = {"nFolds": 0, "folds": [], "idsTotal": None}
    try:
        # NaN/NaT keys are DROPPED FROM THE COMPARISON, not compared. Every
        # comparison against NaT is False, so leaving them in makes `min()`
        # return a value nothing is after, and the look-ahead count comes back
        # 0 -- a fail-open in the one check whose whole job is to fail closed.
        keys = list(order_key) if order_key is not None else None
        id_values = [str(v) for v in ids] if ids is not None else None
        if id_values is not None:
            out["idsTotal"] = len(set(id_values))
        for train, test in splits:
            tr = [int(i) for i in train]
            te = [int(i) for i in test]
            fold: dict[str, Any] = {
                "train": len(tr), "test": len(te),
                "sharedRows": len(set(tr) & set(te)),
                "sharedIds": None, "trainAfterTest": None,
            }
            if id_values is not None:
                fold["sharedIds"] = len({id_values[i] for i in tr}
                                        & {id_values[i] for i in te})
            if keys is not None:
                readable = [keys[i] for i in te if keys[i] == keys[i]]
                if readable and tr:
                    earliest = min(readable)
                    fold["trainAfterTest"] = sum(
                        1 for i in tr if keys[i] == keys[i] and keys[i] > earliest)
            out["folds"].append(fold)
        out["nFolds"] = len(out["folds"])
    except Exception as exc:
        out["error"] = f"fold membership could not be counted: {type(exc).__name__}: {exc}"
    return out


def _cv(h: Handoff) -> Any:
    """The fold facts on a split handoff, or None."""
    cv = h.args.get("cv")
    return cv if isinstance(cv, dict) and cv.get("folds") else None


def _near_perfect_association() -> Optional[float]:
    """The quarantine threshold, from the module that owns it.

    `verification_engine.NEAR_PERFECT_ASSOCIATION` is already the one number
    that decides "this column restates the target" for the leakage screen and
    the dependency graph. Retyping it here would make a third answer to a
    question that has one -- the mistake the op vocabulary above cost a whole
    review to learn. Imported lazily because `verification_engine` pulls in the
    data stack and this module is imported by `data_engine` itself.
    """
    try:
        from app.engines.verification_engine import NEAR_PERFECT_ASSOCIATION

        return float(NEAR_PERFECT_ASSOCIATION)
    except Exception:
        return None


def _train_and_test_do_not_share_rows(h: Handoff) -> Check:
    """A row, or an entity, on both sides of a fold boundary.

    The score then contains some amount of the model recalling rows it was
    fitted on, and there is no metric that says so: contamination moves the
    number UP, and a good number is the one nobody asks about.

    THE CEILING, stated. An entity key NOBODY DECLARED is not caught here:
    `idColumn` is only set when the engine chose to split on it. That is
    deliberate -- the same entity appearing in two folds of a TIME split is the
    normal shape of panel data, and halting on it would stop correct work every
    run, which is how a checker gets switched off.
    """
    if h.operation != SPLIT:
        return Check(True, True, "not a train/test split")
    cv = _cv(h)
    if cv is None:
        return Check(False, False,
                     "no fold membership was recorded at this split, so nothing "
                     "could be counted on either side of it")
    id_col = cv.get("idColumn")
    bad = []
    for i, f in enumerate(cv["folds"]):
        if f.get("sharedRows"):
            bad.append(f"fold {i}: {f['sharedRows']} of its {f.get('test')} test "
                       f"rows are also training rows")
        if id_col and f.get("sharedIds"):
            bad.append(f"fold {i}: {f['sharedIds']} of {cv.get('idsTotal')} "
                       f"'{id_col}' values appear on both sides")
    if not bad:
        return Check(True, True,
                     f"{len(cv['folds'])} folds, no row or declared id on both sides")
    return Check(True, False,
                 "train and test are not disjoint, so part of this score is the "
                 "model recalling rows it was fitted on: " + "; ".join(bad))


def _an_ordered_split_keeps_the_future_out_of_training(h: Handoff) -> Check:
    """A split that declares itself time-ordered, with training rows after test.

    No judgement in this one: the split SAID its folds are ordered, and the row
    positions say they are not. That is a contradiction between two facts, which
    is why it halts while its neighbour below only notes.
    """
    if h.operation != SPLIT:
        return Check(True, True, "not a train/test split")
    cv = _cv(h)
    if cv is None:
        return Check(False, False, "no fold membership was recorded at this split")
    if not cv.get("timeColumn"):
        return Check(True, True, "this split did not claim to be time-ordered")
    blind = [i for i, f in enumerate(cv["folds"]) if f.get("trainAfterTest") is None]
    if blind:
        return Check(False, False,
                     f"the folds are ordered by '{cv['timeColumn']}' but folds "
                     f"{blind} carried no readable order values, so look-ahead "
                     "could not be counted")
    bad = [f"fold {i}: {f['trainAfterTest']} of its {f['train']} training rows come "
           f"after the earliest of its {f['test']} test rows"
           for i, f in enumerate(cv["folds"]) if f["trainAfterTest"]]
    if not bad:
        return Check(True, True,
                     f"all {len(cv['folds'])} folds train only at or before their "
                     f"test window on '{cv['timeColumn']}'")
    return Check(True, False,
                 f"the folds claim to be ordered by '{cv['timeColumn']}' "
                 f"({cv.get('splitter')}) and are not: " + "; ".join(bad))


def _a_time_ordered_frame_is_not_split_at_random(h: Handoff) -> Check:
    """Rows that have a time axis, cut into folds that ignore it.

    A NOTE, not a halt, and the line between this and the check above is the
    line between a contradiction and a judgement. Random CV over a file that
    happens to carry a date is ordinary practice in cross-sectional work; the
    same split over a series is look-ahead leakage. Nothing in a shape says
    which one this is, so this reports the count and lets a reader decide.
    """
    if h.operation != SPLIT:
        return Check(True, True, "not a train/test split")
    cv = _cv(h)
    if cv is None:
        return Check(False, False, "no fold membership was recorded at this split")
    if cv.get("timeColumn"):
        return Check(True, True, "the folds are time-ordered")
    order = cv.get("orderColumn")
    if not order:
        return Check(True, True, "nothing orders these rows in time")
    after = [(i, f) for i, f in enumerate(cv["folds"]) if f.get("trainAfterTest")]
    if not after:
        return Check(True, True,
                     f"'{order}' orders these rows but no fold trains on a row "
                     "later than its test window")
    worst_i, worst = max(after, key=lambda pair: pair[1]["trainAfterTest"])
    return Check(True, False,
                 f"'{order}' orders these rows in time over "
                 f"{cv.get('orderPeriods')} distinct periods, but the folds are "
                 f"{cv.get('splitter')}: in {len(after)} of {len(cv['folds'])} of "
                 f"them the model trains on the future of its own test window "
                 f"(worst is fold {worst_i}, {worst['trainAfterTest']} of "
                 f"{worst['train']} training rows). Sort the rows by "
                 f"'{order}' before training, or say why these rows are not a series")


def _the_target_does_not_survive_in_the_features(h: Handoff) -> Check:
    """The answer, or a restatement of it, inside the design matrix.

    Three shapes, all of which produce a real, reproducible, spectacular and
    worthless number: the target column itself left in; a column the leakage
    screen already QUARANTINED still fitted -- quarantine surfaces a column, it
    does not remove it, so nothing downstream stops it being modelled; and a
    feature whose correlation with the target is at the screen's own
    near-perfect threshold.
    """
    if h.operation != SPLIT:
        return Check(True, True, "not a train/test split")
    design = h.args.get("design")
    if not isinstance(design, dict) or not h.after.known:
        return Check(False, False,
                     "no fitted design was recorded at this split, so what the "
                     "model was given could not be compared to the target")
    features = set(h.after.columns)
    bad = []
    target = design.get("target")
    if target and target in features:
        bad.append(f"the target '{target}' is itself one of the {len(features)} "
                   "fitted features")
    survived = sorted(set(design.get("quarantined") or ()) & features)
    if survived:
        bad.append(f"{len(survived)} of {len(features)} fitted columns were "
                   f"quarantined by the leakage screen and fitted anyway: "
                   + ", ".join(survived))
    correlations = {c: float(r) for c, r in (design.get("targetCorrelation") or {}).items()
                    if c in features}
    threshold = _near_perfect_association()
    if correlations and threshold is None:
        return Check(False, False,
                     "the near-perfect-association threshold could not be read "
                     "from verification_engine, so a feature restating the "
                     "target could not be judged")
    near = {c: r for c, r in correlations.items() if abs(r) >= (threshold or 2.0)}
    if near:
        bad.append("at or past the screen's own quarantine threshold of "
                   f"{threshold:g}: "
                   + ", ".join(f"{c} (r={r:+.4f})" for c, r in sorted(near.items())))
    if not bad:
        return Check(True, True,
                     f"none of the {len(features)} fitted features restates "
                     f"'{target}'")
    return Check(True, False,
                 "the target survived into what the model was fitted on, so the "
                 "score measures the answer being read rather than predicted: "
                 + "; ".join(bad))


def _a_score_is_not_too_good_for_the_task(h: Handoff) -> Check:
    """Near-perfect skill, reported as somewhere to look.

    A NOTE, AND IT CANNOT BE MORE THAN A NOTE, deliberately. A score is not
    evidence about its own honesty: a deterministic relationship in the data --
    a formula column, a lookup, a physical identity -- produces exactly this
    number without a defect anywhere, and halting a run over a high score would
    mean this harness refuses the easy problems and accepts the hard ones. What
    IS true is that near-perfect skill and undetected leakage look identical
    from here, and the checks above are the ones that can tell them apart. So
    this says what the number was, next to what the trivial predictor got, and
    stops.
    """
    if h.operation != SCORE:
        return Check(True, True, "not a scoring handoff")
    score = h.args.get("score")
    if not isinstance(score, dict):
        return Check(False, False, "no score was recorded at this seam")
    value = score.get("value")
    if value is None:
        return Check(True, True, "nothing was selected, so there is no score to read")
    value = float(value)
    metric = score.get("metric") or "score"
    if value < _TOO_GOOD:
        return Check(True, True, f"{metric}={value:.4f} is not near-perfect")
    baseline = score.get("baseline")
    return Check(True, False,
                 f"{score.get('model')} scores {metric}={value:.4f} against a "
                 f"trivial baseline of "
                 + (f"{float(baseline):.4f}" if baseline is not None else "nothing measured")
                 + f" on {score.get('rows')} rows and {score.get('features')} "
                 f"features ({score.get('task')}). Removing {value:.1%} of the "
                 "trivial predictor's loss is what undetected leakage and a "
                 "genuinely deterministic relationship look like in equal "
                 "measure -- this is a note, not a finding")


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
    _train_and_test_do_not_share_rows,
    _an_ordered_split_keeps_the_future_out_of_training,
    _a_time_ordered_frame_is_not_split_at_random,
    _the_target_does_not_survive_in_the_features,
    _a_score_is_not_too_good_for_the_task,
)

#: Checks whose failure is worth interrupting the run for. The rest are
#: recorded and reported. Laundering and an unexplained retype change the
#: NUMBER; a column vanishing is usually the model doing what it meant to.
_HALTING = frozenset({
    # Most rows losing a value is a number-moving defect by this module's own
    # standard: every mean downstream gets a smaller denominator and nothing
    # says so. It was a note while it was also exempt on `join` -- the op its
    # own docstring cites -- so it could neither see the defect nor stop it.
    "_nulls_are_not_injected",
    "_a_dtype_does_not_change_by_accident",
    "_a_proportion_stays_a_proportion",
    "_provenance_does_not_launder",
    "_rows_do_not_collapse_without_a_filter",
    # THE MODEL BOUNDARY. Each of these three is a fact contradicting another
    # fact, not a judgement: rows on both sides of a split the splitter says are
    # disjoint; training rows after the test window of folds that say they are
    # ordered; the target inside the matrix the model was fitted on. Each one
    # moves the reported score UP, which is the direction nobody investigates,
    # so each is worth the step it costs.
    #
    # NOT HERE, deliberately: `_a_time_ordered_frame_is_not_split_at_random`
    # (random CV over a file that carries a date is ordinary cross-sectional
    # practice) and `_a_score_is_not_too_good_for_the_task` (a score is not
    # evidence about its own honesty). Both report their numbers as notes.
    "_train_and_test_do_not_share_rows",
    "_an_ordered_split_keeps_the_future_out_of_training",
    "_the_target_does_not_survive_in_the_features",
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
                                 "note", ran=False))
            continue
        if verdict.verdict():
            continue
        severity = ("note" if not verdict.ran
                    else "halt" if check.__name__ in _HALTING else "note")
        out.append(Violation(h, check.__name__, verdict.why, severity,
                             ran=verdict.ran))
    return out


class FlowLedger:
    """Every handoff this run made, in order, with its verdicts.

    ONE WRITER, like `RunState`: the code performing the handoff. Readers do not
    reconstruct the flow from step transcripts -- reconstruction is where two
    readers come to disagree about what happened, and this codebase has six
    different rules for "did this run ground anything" for exactly that reason.
    """

    def __init__(self, mirror: Optional["FlowLedger"] = None) -> None:
        self._handoffs: list[Handoff] = []
        self._violations: list[Violation] = []
        #: Every handoff recorded here is recorded there too. A per-call ledger
        #: mirrors into the RUN's, so step 5 can see what step 2 did without
        #: either ledger renumbering the other's `seq`.
        self._mirror = mirror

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
        if self._mirror is not None:
            self._mirror._adopt(h, found)
        return found

    def _adopt(self, h: Handoff, found: Sequence[Violation]) -> None:
        """Take a handoff another ledger recorded, with its verdicts.

        NOT re-inspected. The checks are pure functions of the handoff, so a
        second call returns the same answers for a second pass over every fold
        index -- and `_train_and_test_do_not_share_rows` is set work over those.
        Only `seq` is this ledger's own: it numbers the RUN's handoffs, which is
        what lets the per-call ledger keep its own numbering.
        """
        mine = replace(h, seq=len(self._handoffs))
        self._handoffs.append(mine)
        self._violations.extend(replace(v, handoff=mine) for v in found)
        if self._mirror is not None:
            self._mirror._adopt(mine, found)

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
        # BLINDNESS, not disapproval. Selecting on severity=="note" escalated
        # every ordinary select, aggregate and pivot.
        unchecked = {v.handoff.seq for v in self._violations if not v.ran}
        out = []
        for h in self._handoffs:
            # RESHAPING IS NOT SUSPICIOUS BY ITSELF. The first version escalated
            # on "rows changed and columns changed", which is the DEFINITION of
            # an aggregate -- so every groupby in the product bought an 8-step
            # LLM worker, under a comment promising the gate was narrow.
            #
            # What earns a second opinion is where a predicate cannot reach:
            #   * the harness was BLIND (a check could not run);
            #   * a JOIN, which is the one op whose correctness lives entirely
            #     in a key relationship no shape can show -- a fan-out, a
            #     mismatched key, a silent inner-join drop;
            #   * a row count that moved a long way under an op that does NOT
            #     declare it reshapes, which no check covers because no check
            #     knows what that op was for.
            moved = (h.before.rows is not None and h.after.rows is not None
                     and h.before.rows >= _MIN_ROWS_FOR_RATIO
                     and abs(h.after.rows - h.before.rows)
                     > h.before.rows * _COLLAPSE_RATIO)
            declares = h.operation in _MAY_DROP_ROWS or h.operation in _MAY_ADD_ROWS
            if (h.seq in unchecked
                    or h.operation == "join"
                    or (moved and not declares)):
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
                 "why": v.why, "severity": v.severity, "ran": v.ran}
                for v in self._violations
            ],
            "halting": len(self.halting()),
            "escalations": [h.seq for h in self.escalations()],
        }


# ---------------------------------------------------------------------------
# REACHING THE RUN'S LEDGER FROM INSIDE A TOOL CALL
# ---------------------------------------------------------------------------
# `transform_dataset` and `run_tournament` are plain functions dispatched
# through `capabilities.REGISTRY`, whose `input_schema` is DERIVED from each
# handler's signature -- so a `run_flow` parameter would be published to the
# model as a tool argument and type-checked at the boundary. The ledger travels
# out of band instead.
#
# THIS IS TRANSPORT, NOT OWNERSHIP. The ledger itself lives on `RunState.flow`,
# which is where the isolation already is: `AgentLoop.state` is thread-overlaid,
# so `_detached_evidence` installs a fresh record and a subagent's handoffs land
# in ITS ledger. This var is pointed at whichever record is current, and a
# thread nobody scoped reads None and mirrors nowhere.

_RUN_FLOW: "ContextVar[Optional[FlowLedger]]" = ContextVar(
    "labrynn_run_flow", default=None)


def run_ledger() -> Optional[FlowLedger]:
    """This run's ledger, or None outside a run."""
    return _RUN_FLOW.get()


@contextmanager
def run_scope(ledger: Optional[FlowLedger]) -> "Iterator[Optional[FlowLedger]]":
    """Point `run_ledger()` at `ledger` for the duration, then put it back.

    BOUNDED, AND THAT IS THE WHOLE POINT. A set-and-never-reset form is read by
    whatever runs on the thread next -- measured: a `transform_dataset` after
    `AgentLoop.run` returned appended to the finished run's record, and every
    non-loop caller on that thread would have done the same. `None` is a real
    argument: it is how a diagnostic probe records nowhere.
    """
    token = _RUN_FLOW.set(ledger)
    try:
        yield ledger
    finally:
        _RUN_FLOW.reset(token)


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
    # NOT `Shape("scalar", ...)`. An object this function could not read is
    # UNKNOWN, and the catch-all that used to sit here returned known=True --
    # so five of the six checks reported "ran and passed" on a value nothing had
    # been able to look at. That is precisely the fail-open this module's own
    # docstring says the Check type makes impossible, arriving one layer below
    # the type. An unrecognised object is absent.
    return Shape(source=source, authored_by_model=authored)


def _flatten(obj: Any) -> list[Any]:
    """Every leaf in a nested structure, so a check can ask 'was this named'."""
    if isinstance(obj, dict):
        return [x for v in obj.values() for x in _flatten(v)] + list(obj.keys())
    if isinstance(obj, (list, tuple, set, frozenset)):
        return [x for v in obj for x in _flatten(v)]
    return [obj]


def _numeric(dtype: str, floats_only: bool = False) -> bool:
    """Is this dtype a number, as pandas spells it.

    ONE SPELLING, used by the dtype check and the bounds check. Two copies of
    "what counts as numeric" is how two checks come to disagree about the same
    column -- the defect this whole module watches for, reproduced inside it.
    """
    d = str(dtype).lower()
    if floats_only:
        return d.startswith("float")
    return d.startswith(("int", "float", "uint")) or d in {"bool", "boolean"}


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

    # 9. THE OP VOCABULARY IS THE ENGINE'S, not pandas's. This assertion is the
    #    whole fix for the worst defect this file has had: the three sets were
    #    written in pandas vocabulary and 17 of 26 names were not operations
    #    that exist, so `dedupe`, `scale` and a groupby mean of an integer
    #    column all failed the step. One import, one comparison, and that class
    #    of mistake is not committable.
    from app.engines.data_engine import OP_NAMES

    vocabulary = _MAY_DROP_ROWS | _MAY_ADD_ROWS | _MAY_RETYPE | _MAY_RESCALE
    unknown = vocabulary - set(OP_NAMES)
    assert not unknown, (
        f"these are not operations the engine has: {sorted(unknown)}. "
        "A name here that the engine does not use exempts nothing and guards "
        "nothing; a real op missing from here halts correct work."
    )

    # 9a. THE MIRROR MISTAKE. The model-boundary ops must not collide with a
    #     data op, or every `aggregate` in the product would be asked which
    #     column it split on and answer nothing.
    assert not ({SPLIT, SCORE} & set(OP_NAMES)), (
        f"a model-boundary op name is also a data op: {sorted({SPLIT, SCORE} & set(OP_NAMES))}")

    # 9c. THE MODEL BOUNDARY, both halves. A contaminated split is caught with
    #     its numbers; the same split done correctly says nothing at all.
    dirty = {"cv": {"folds": [{"train": 80, "test": 20, "sharedRows": 7,
                               "sharedIds": None, "trainAfterTest": 0}],
                    "splitter": "KFold", "timeColumn": None, "orderColumn": None,
                    "idColumn": None},
             "design": {"target": "y", "quarantined": [], "targetCorrelation": {}}}
    dshape = Shape("table", 100, ("x",), {"x": "float64"}, {"x": 0}, {}, None, False)
    v = led.record("data_engine", "model_engine", SPLIT, dshape, dshape, dirty)
    assert any(x.check == "_train_and_test_do_not_share_rows" and x.severity == "halt"
               for x in v), v
    assert "7 of its 20 test rows" in " ".join(x.why for x in v), \
        "a violation without the numbers sends the reader back to the data"

    clean = {"cv": {"folds": [{"train": 80, "test": 20, "sharedRows": 0,
                               "sharedIds": 0, "trainAfterTest": 0}],
                    "splitter": "TimeSeriesSplit", "timeColumn": "date",
                    "orderColumn": "date", "idColumn": "customer"},
             "design": {"target": "y", "quarantined": [], "targetCorrelation": {"x": 0.3}}}
    assert not led.record("data_engine", "model_engine", SPLIT, dshape, dshape, clean), \
        "an ordinary time-ordered fit must raise nothing, not even a note"

    # 9b. CHECKS is the whole registry -- no check may exist and not be wired.
    #
    # BY SIGNATURE, not by name prefix. The prefix list that used to sit here
    # (`_a_`, `_rows_`, `_nulls_`, `_provenance_`) described the four checks
    # that existed when it was written, so a fifth check under any other name
    # was invisible to the assertion that exists to find exactly that -- and the
    # model-boundary checks added later are named `_train_...`, `_an_...`,
    # `_the_...`. A check IS a function of one `Handoff` returning a `Check`;
    # that is what this asks. (`from __future__ import annotations` makes the
    # annotations strings, which is why these compare against names.)
    here = globals()
    defined = {n for n, o in here.items()
               if isinstance(o, types.FunctionType)
               and getattr(o, "__annotations__", {}).get("return") == "Check"
               and getattr(o, "__annotations__", {}).get("h") == "Handoff"}
    wired = {c.__name__ for c in CHECKS}
    assert len(defined) >= len(CHECKS), (
        f"the scan itself broke: it found {len(defined)} check-shaped functions "
        f"for {len(CHECKS)} wired checks")
    assert defined <= wired, f"a check exists but is not in CHECKS: {defined - wired}"
    assert _HALTING <= wired, f"_HALTING names a check that does not exist: {_HALTING - wired}"

    # 10. The report is data, and escalations select rather than include all.
    rep = led.report()
    assert rep["halting"] >= 2, "the halting cases above must reach the report"
    assert len(rep["handoffs"]) == len(led.handoffs), "the report drops handoffs"
    assert len(rep["violations"]) == len(led.violations), "the report drops violations"
    assert len(led.escalations()) < len(led.handoffs), \
        "escalating every handoff is the same as escalating none"

    # 11. THE RUN ACCUMULATES WHAT EACH CALL DID, and a scope stops at its edge.
    run = FlowLedger()
    assert run_ledger() is None, "a ledger exists before anything scoped one"
    with run_scope(run):
        for op in ("filter", "dedupe"):
            FlowLedger(mirror=run_ledger()).record("data_engine", "data_engine",
                                                   op, before=before, after=before)
        assert [h.operation for h in run.handoffs] == ["filter", "dedupe"], \
            "two calls in one run did not land in one ledger"
        assert [h.seq for h in run.handoffs] == [0, 1], "the run renumbers its own"

        inner = FlowLedger()
        with run_scope(inner):
            call = FlowLedger(mirror=run_ledger())
            found = call.record("data_engine", "data_engine", "filter",
                                before=before, after=after)
            assert found, "the per-call check stopped firing under a scope"
            assert [h.seq for h in call.handoffs] == [0], "the call renumbers per call"
        assert len(inner.handoffs) == 1, "the scoped ledger kept its own handoff"
        assert len(inner.violations) == len(found), "verdicts did not travel with it"
        assert inner.violations[0].handoff.seq == 0, "the mirror re-sequenced wrongly"
        assert len(run.handoffs) == 2, \
            "a scoped ledger's handoffs reached the ledger outside it"
        assert run_ledger() is run, "the outer scope did not resume"

        # NOWHERE is a real destination: a diagnostic probe records into no run.
        with run_scope(None):
            FlowLedger(mirror=run_ledger()).record("data_engine", "data_engine",
                                                   "filter", before=before,
                                                   after=before)
        assert len(run.handoffs) == 2, "an unscoped probe reached the run"
    assert run_ledger() is None, "the scope outlived the run"

    print(f"flow_inspector: ok ({len(led.handoffs)} handoffs, "
          f"{len(led.violations)} violations, {len(led.halting())} halting)")


if __name__ == "__main__":  # pragma: no cover
    # The self-check imports the engine's op registry, so it needs the package
    # on the path when this file is run directly.
    import pathlib as _pl
    import sys as _sys

    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[2]))
    demo()
