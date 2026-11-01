"""What KIND of dataset this is - decided once, with its evidence, from the file.

WHO ACTUALLY READS THIS, TODAY: one caller, `context_engine.render_dataset`,
and only when the chat route hands it a nature it computed off the event loop.
`model_engine._order_info`, `timeseries`, `walkforward`, `leadlag` and
`agent_loop`'s two inline `order_column` calls still each ask the question
themselves, so for them this module changes nothing yet. That is a wiring gap,
not a claim: do not write "everyone downstream reads it" here until a grep for
`dataset_nature` outside this module and its test returns those call sites.

THE MEASUREMENT THAT FORCED THIS MODULE. `test_hypothesis` fires its temporal
path on 3 of 59 calls (5%), not because temporal data is rare but because the
only thing that ever reaches it is an order-column detection performed inline,
inside one branch of one tool, and only when `stratify_by` is absent. Every
other consumer of the same file - `model_engine`'s splitter, `walkforward`,
`multivariate`, `screen_leakage`, the pipeline capabilities - re-asks the
question or never asks it. And the cost of not asking is recorded: on 200 pairs
of INDEPENDENT RANDOM WALKS the ordinary cross-sectional test reported
significance 176/200 = 88%, against 89-99% on genuinely related pairs. No
discrimination whatsoever. So "are these rows ordered in time" is not a detail
of one tool; it decides which answers are valid at all.

This module DETECTS ALMOST NOTHING ITSELF. Every verdict below is produced by
the engine that already owns that question:

    ordering   -> data_engine.order_column           (THE canonical detector)
    target     -> the profiler's own targetCandidate (DataEngine._detect_target_candidate)
    protected  -> ethics.screen_columns
    leakage    -> verification_engine.screen_leakage
    grouping   -> the frame, against multivariate's own stratum thresholds

A second implementation of any of them is the duplicate-fact defect this
codebase keeps paying for; if you find yourself writing a date regex here, stop.

The one exception, named so nobody believes the sentence above too literally:
`_completeness` derives panel-ness (`n_periods` against the rows the axis
placed) from `order_column`'s own verdict fields. Nothing else in the repo
computes it, so it has no second owner to disagree with - and equally nothing
to check it against; `timeseries` and `walkforward` handle repeated timestamps
their own way and are not compared with it anywhere.

THREE RULES THIS TYPE ENFORCES:

1. DERIVED, NEVER STORED AS TRUTH. The cache key is the file's sha256, hashed
   on every call. A nature that outlives the bytes it described is a lie with
   provenance - and so is memoising the DIGEST on (path, mtime, size), which is
   how this module first shipped: the memo cannot produce two digests for one
   (path, mtime, size), so the sha in the key had no discriminating power at
   all and an mtime-preserving rewrite (robocopy /COPY:T, cp -p, rsync -t, a
   restore from backup, any exFAT mount's 2-second granularity) was served the
   predecessor's nature under a digest that was not the file's.
2. ABSENCE IS A VALUE. `ordering == UNREAD` (the file could not be read) and
   `ordering == CROSS_SECTIONAL` (it was read and holds no time axis) are
   different facts and stay different all the way to the consumer. Likewise a
   list that is `None` (never screened) versus `()` (screened, nothing found).
3. EVERY FIELD CARRIES ITS WHY, AND CARRIES IT AS A COUNT WHEN THERE IS NO
   COLUMN TO NAME. A consumer that refuses a test must be able to name the
   column that made the data temporal; a consumer told "none" must be able to
   say how many columns were looked at to get there. "no target candidate" and
   "nothing recognised over these 3 columns" are different sentences to a user.
   (The earlier wording demanded a column name from every field, which the
   cross-sectional path - the one most uploads take - cannot give: there is no
   column to name when the answer is that no column qualified.)

NOT CHEAP. `describe` reads the file twice (the leakage screen's sample and the
profiler's whole-file pass), hashes it, and runs the order + leakage screens:
48s measured on a 12.6 MB / 200k-row CSV. NEVER call it on the asyncio event
loop - `asyncio.to_thread` it, and note that `render_dataset` deliberately does
not call it for you (see its docstring for the incident).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Sequence

logger = logging.getLogger("labrynn.dataset_nature")

#: The three states of the ordering question. UNREAD is not a flavour of
#: cross-sectional: it is the absence of an answer, and a consumer that treats
#: it as "no time axis" has invented a fact about a file nobody opened.
TEMPORAL = "temporal"
CROSS_SECTIONAL = "cross_sectional"
UNREAD = "unread"

#: What a consumer should DO when the rows are ordered. Stated once, here,
#: because a constraint the agent is told up front costs nothing and a refusal
#: it discovers after choosing a test costs a whole turn (house rule 6).
TEMPORAL_GUIDANCE = (
    "a level regression between two integrated series will be REFUSED; use the "
    "temporal path (test_hypothesis routes to timeseries.analyse when it is not "
    "stratified, and test_precedence answers ordering questions directly), or "
    "difference the series first"
)


@dataclass(frozen=True)
class DatasetNature:
    """One dataset's nature, every field beside the evidence that produced it.

    Frozen because it is shared out of an LRU cache: two consumers hold the same
    object and neither may edit the other's copy. `leakage` is the screen's own
    dict and is therefore read-only by convention rather than by the type.
    """

    file_name: str
    #: The sha256 of the bytes this describes. None only when they were unread.
    sha256: Optional[str]

    ordering: str  # TEMPORAL | CROSS_SECTIONAL | UNREAD
    order_column: Optional[str]
    order_reason: str
    #: True/False once the rows are ordered; None when there is no ordering to
    #: judge - "not applicable" is not "has gaps".
    order_complete: Optional[bool]
    order_completeness_reason: str
    #: `data_engine.order_column`'s full verdict, verbatim, for consumers that
    #: need `monotone_frac` (folds may be ordered only when the rows are).
    order_detail: Optional[dict[str, Any]]

    target: Optional[str]
    target_reason: str

    #: None = never screened (unread file). () = screened, none found.
    protected: Optional[tuple[dict[str, Any], ...]]
    protected_reason: str

    #: `verification_engine.screen_leakage`'s output verbatim, or None if the
    #: screen never ran.
    leakage: Optional[dict[str, Any]]
    leakage_reason: str

    grouping: Optional[tuple[dict[str, Any], ...]]
    grouping_reason: str

    @property
    def is_temporal(self) -> bool:
        """Only TEMPORAL is temporal. UNREAD is not False, it is unknown."""
        return self.ordering == TEMPORAL

    @property
    def was_read(self) -> bool:
        return self.ordering != UNREAD

    @property
    def quarantined_columns(self) -> tuple[str, ...]:
        return tuple((self.leakage or {}).get("quarantined_columns") or ())

    def order_for(self, exclude: Sequence[str] = ()) -> tuple[Optional[str], str]:
        """The order column USABLE for a test that already uses `exclude`.

        A caller measuring `order_date` against `revenue` cannot also order the
        rows by `order_date` - the axis would be the thing under test. This is
        the one place that question is answered, so `test_hypothesis` and
        `test_precedence` stop each deciding it in their own branch, and the
        answer arrives with the sentence a refusal needs.
        """
        skip = {str(c) for c in exclude}
        if not self.is_temporal or not self.order_column:
            return None, self.order_reason
        if self.order_column in skip:
            return None, (
                f"'{self.order_column}' orders these rows, but it is one of the columns "
                "under test, so it cannot also be the axis; this test is cross-sectional."
            )
        return self.order_column, self.order_reason

    # There is deliberately no `to_dict()`. Nothing serialises a nature - no API
    # response, no store column - and the one it had shipped with published a
    # `sha256` field that only this module's cache ever had a use for. A
    # serialiser with no reader is a second copy of the type waiting to drift.

    def as_prompt_block(self) -> str:
        """What the model is told BEFORE it picks a test, on the chat route.

        Every line is a measurement plus the column that produced it, because a
        constraint the model cannot attribute is one it cannot honour.

        TWO FACTS ARE DELIBERATELY ABSENT, because the same prompt already
        carries them from their owners and the model cannot reconcile two
        numbers for one question:

          target     - `context_engine.render_dataset` prints it once, using
                       `target_reason` when a nature is present.
          protected  - `ethics.Screening.as_prompt_block()` is appended to this
                       same turn (api/projects.py). It shipped here too, and the
                       two counts differed BY CONSTRUCTION: this block reported
                       `len(screening.unjudgeable)` and ethics reports
                       `len(self.unknown)`, which ethics.py documents as the
                       strictly wider set - 0 against 3 on a 3-column file,
                       under an identical closing caveat. `protected` remains a
                       FIELD for programmatic consumers; it is ethics that
                       renders it.
        """
        head = f"=== DATASET NATURE ({self.file_name}; measured once from the file) ==="
        if not self.was_read:
            # Not a verdict about the rows. Saying "cross-sectional" here would
            # be a claim about a file nothing opened.
            return "\n".join([head, f"NOT MEASURED: {self.order_reason}"])
        lines = [head, f"Ordering: {self.ordering.upper()} - {self.order_reason}"]
        if self.is_temporal:
            lines.append(f"Ordering completeness: {self.order_completeness_reason}")
            lines.append(f"CONSEQUENCE: {TEMPORAL_GUIDANCE}.")
        lines.append(f"Leakage: {self.leakage_reason}")
        lines.append(f"Subgroup reversal candidates: {self.grouping_reason}")
        return "\n".join(lines)


def _unread(file_name: str, why: str) -> DatasetNature:
    """The file could not be read. EVERY measured field is None, not empty.

    `protected=()` would say "screened, nothing sensitive here"; the truth is
    that nothing was screened, and a fail-closed gate downstream must be able to
    tell those apart (house rule 5).
    """
    return DatasetNature(
        file_name=file_name,
        sha256=None,
        ordering=UNREAD,
        order_column=None,
        order_reason=f"the file could not be read, so nothing was measured: {why}",
        order_complete=None,
        order_completeness_reason=f"not judged: {why}",
        order_detail=None,
        target=None,
        target_reason=f"not judged: {why}",
        protected=None,
        protected_reason=f"not screened: {why}",
        leakage=None,
        leakage_reason=f"not screened: {why}",
        grouping=None,
        grouping_reason=f"not judged: {why}",
    )


def _ordering_verdict(df, columns: list[str]) -> tuple[Optional[dict[str, Any]], str]:
    """Ask THE canonical detector, once, and say what it was asked.

    `notes` carries `order_column`'s own account of the DECISION - which
    candidates parsed as dates and were refused the axis, and why. A run that
    went cross-sectional because a date column was an entity attribute reads
    differently from one where no column parsed at all, and the reader should
    not have to infer which from the test's name.
    """
    from app.engines.data_engine import order_column

    notes: list[str] = []
    try:
        found = order_column(df, notes=notes)
    except Exception:  # pragma: no cover - a pathological frame
        logger.warning("order detection failed", exc_info=True)
        found = None
    detail = (" " + " ".join(f"NOTE: {n}." for n in notes)) if notes else ""
    if found:
        return found, (
            f"the rows are ordered by '{found['column']}', which parses as a "
            f"{found['kind']} ({found['unit']}) on {found['coverage']:.0%} of its values "
            f"over {found['n_periods']} distinct time points and arrives "
            f"{found['monotone_frac']:.0%} non-decreasing (data_engine.order_column)"
            + detail
        )
    shown = ", ".join(columns[:12]) + (" ..." if len(columns) > 12 else "")
    if notes:
        return None, (
            f"these rows are CROSS-SECTIONAL: all {len(columns)} column(s) were put "
            f"through data_engine.order_column and {len(notes)} parsed as a date but "
            f"none EARNED the time axis (checked: {shown})." + detail
            + " That is what was checked - it is not a claim about anything else in "
            "these rows."
        )
    return None, (
        f"no column orders these rows in time: all {len(columns)} column(s) were put "
        f"through data_engine.order_column and none produced a time key "
        f"(checked: {shown}). That is what was checked - it is not a claim about "
        "anything else in these rows."
    )


def _completeness(found: dict[str, Any], rows: int) -> tuple[bool, str]:
    """Is the order CLEAN, or does the axis repeat / fail to parse?

    A date column with duplicate timestamps is a PANEL, not a series, and the
    difference is invisible in a boolean: sorting by it leaves an arbitrary
    within-period order, and every series method then averages rows it was never
    told were siblings. `n_periods` against the rows the axis actually placed is
    the whole test.
    """
    column = found["column"]
    placed = int(round(float(found["coverage"]) * rows))
    duplicates = max(placed - int(found["n_periods"]), 0)
    unparsed = rows - placed
    problems = []
    if duplicates:
        problems.append(
            f"{found['n_periods']} distinct values cover {placed} row(s), so periods repeat "
            f"({duplicates} duplicate placement(s)) - these rows are a PANEL, and a series "
            "method would silently average rows sharing a period"
        )
    if unparsed:
        problems.append(
            f"{unparsed} row(s) hold no parseable value for it, so they cannot be placed on "
            "the axis at all"
        )
    if problems:
        return False, f"INCOMPLETE - '{column}': " + "; ".join(problems)
    return True, (
        f"COMPLETE - '{column}' places every one of the {rows} row(s) on a distinct point, "
        "so the rows form a series"
    )


def _target_verdict(profile: dict[str, Any]) -> tuple[Optional[str], str]:
    """The PROFILER's candidate, plus which of its own rules produced it.

    The pick is not recomputed here - `DataEngine._detect_target_candidate` owns
    it and the profile already carries the answer. Only the WHY is derived, by
    reading the same keyword list the picker reads.
    """
    from app.engines.data_engine import DataEngine

    target = profile.get("targetCandidate")
    if not target:
        # WHY THE FIELD IS EMPTY, not merely that it is. The profiler withholds
        # a pick it made only positionally -- the last column, when no name
        # carried an outcome keyword -- so an empty field has two causes that
        # read identically here: a file with no columns at all, and a file
        # whose columns simply name no outcome. A reason a consumer cannot
        # attribute cannot become a sentence a user can act on, and "the
        # profile names none" is attributable to nothing.
        rule = str(profile.get("targetCandidateRule") or "")
        checked = len(profile.get("columns") or ())
        if rule == "positional_guess":
            return None, (
                f"no target candidate: {checked} column(s) checked and none "
                "carried an outcome keyword, so the profiler's positional "
                "fallback was withheld rather than offered as a finding")
        return None, (
            f"no target candidate: {checked} column(s) checked, none matched")
    normalized = str(target).lower().strip().replace(" ", "_").replace("-", "_")
    hit = next((k for k in DataEngine.TARGET_KEYWORDS if k in normalized), None)
    if hit:
        return str(target), (
            f"'{target}' - its name carries the outcome keyword '{hit}' "
            "(DataEngine.TARGET_KEYWORDS)"
        )
    return str(target), (
        f"'{target}' - NO column name matched any outcome keyword, so this is the "
        "profiler's positional fallback (the last column) and is a guess, not a finding"
    )


def _grouping_candidates(df, *, target: Optional[str], order: Optional[str]):
    """Columns inside which an association could REVERSE.

    The thresholds are `multivariate`'s own - it is the module that will refuse
    a stratum for being too small or a column for having too many levels, so
    offering a candidate it would reject is offering a control that refuses
    itself (house rule 6).
    """
    from app.engines.multivariate import MAX_LEVELS, MIN_STRATUM_ROWS

    skip = {c for c in (target, order) if c}
    out: list[dict[str, Any]] = []
    for col in df.columns:
        name = str(col)
        if name in skip:
            continue
        try:
            counts = df[col].value_counts(dropna=True)
        except Exception:  # pragma: no cover - an unhashable column
            continue
        if int(counts.size) > MAX_LEVELS:
            continue
        usable = int((counts >= MIN_STRATUM_ROWS).sum())
        if usable < 2:
            continue
        out.append({
            "column": name,
            "levels": int(counts.size),
            "usableLevels": usable,
            "reason": (
                f"'{name}' has {usable} level(s) of at least {MIN_STRATUM_ROWS} rows "
                f"(multivariate.MIN_STRATUM_ROWS), so an effect measured across all rows "
                f"can reverse inside them - stratify_by='{name}' checks that"
            ),
        })
    return tuple(out)


def _describe(path: Path, sha256: str) -> DatasetNature:
    from app.engines.data_engine import DataEngine
    from app.engines.ethics import screen_columns
    # `_read_sample` is the reader `screen_leakage` uses on its own, with the
    # row cap it documents. Reading the file a second way here would hand the
    # leakage screen a different frame than it would have chosen for itself.
    from app.engines.verification_engine import _read_sample, screen_leakage

    try:
        df = _read_sample(path)
        profile = DataEngine.profile_file(path).model_dump()
    except Exception as e:
        # Deliberately broad: pandas raises a dozen unrelated types for "this is
        # not a readable table" and every one of them means the same thing to a
        # consumer - nothing was measured. What it must NOT do is fall through
        # to a cross-sectional verdict.
        logger.info("dataset nature unread for %s: %s", path.name, e)
        return _unread(path.name, f"{type(e).__name__}: {e}")

    columns = [str(c.get("name")) for c in (profile.get("columns") or [])]
    rows = int(len(df))
    found, order_reason = _ordering_verdict(df, columns)
    if found:
        complete, completeness_reason = _completeness(found, rows)
    else:
        # Carries the COUNT, because there is no column to name here and "not
        # judged" on its own is indistinguishable from "not looked at" (rule 3).
        complete, completeness_reason = None, (
            f"not judged: none of the {len(columns)} column(s) checked orders these rows, "
            "so there is no ordering to be complete or incomplete"
        )

    target, target_reason = _target_verdict(profile)

    screening = screen_columns(profile)
    protected = tuple(c.to_dict() for c in screening.protected)
    protected_reason = (
        "; ".join(f"'{c['name']}' ({c['category']}, from {c['basis']}, {c['certainty']})"
                  for c in protected)
        if protected else
        f"none recognised by ethics.screen_columns over {len(columns)} column(s); "
        f"{len(screening.unjudgeable)} column(s) had no values to judge - unrecognised "
        "is not the same as safe"
    )

    leakage = screen_leakage(profile, frame=df, target=target)
    quarantined = leakage.get("quarantined_columns") or []
    leakage_reason = (
        "quarantined by verification_engine.screen_leakage: "
        + "; ".join(
            f["detail"] for f in leakage.get("flags", []) if f.get("severity") == "quarantine"
        )
        if quarantined else
        # WITH NO TARGET THERE IS NOTHING TO LEAK INTO, and saying "against
        # target 'none'" reads as a screen that ran and found nothing -- the
        # opposite of what happened. A reason has to be attributable to a
        # column of the file or to a count of what was examined; `'none'` is
        # neither, so this branch said the screen was clean when it had not
        # been performed. Three states, not two.
        f"verification_engine.screen_leakage ran against target '{target}'; "
        f"nothing quarantined, "
        f"{len(leakage.get('advisories') or [])} advisory flag(s)"
        if target else
        f"verification_engine.screen_leakage did NOT run: no target column, so "
        f"none of the {len(profile.get('columns') or ())} column(s) could be "
        f"screened for leakage into one"
    )

    grouping = _grouping_candidates(
        df, target=target, order=found["column"] if found else None
    )
    grouping_reason = (
        "; ".join(g["reason"] for g in grouping) if grouping else
        f"no column of {path.name} has two or more levels big enough to estimate an "
        "effect inside, so no subgroup reversal can be checked on these rows"
    )

    return DatasetNature(
        file_name=path.name,
        sha256=sha256,
        ordering=TEMPORAL if found else CROSS_SECTIONAL,
        order_column=found["column"] if found else None,
        order_reason=order_reason,
        order_complete=complete,
        order_completeness_reason=completeness_reason,
        order_detail=found,
        target=target,
        target_reason=target_reason,
        protected=protected,
        protected_reason=protected_reason,
        leakage=leakage,
        leakage_reason=leakage_reason,
        grouping=grouping,
        grouping_reason=grouping_reason,
    )


@lru_cache(maxsize=32)
def _nature_cached(resolved_path: str, sha256: str, sidecar_sha256: str = "") -> DatasetNature:
    """THE cache, keyed on the file's CONTENT.

    Both the data and a same-stem schema sidecar contribute to the key, so
    changing a declared target or exclusion cannot reuse an old verdict.
    """
    return _describe(Path(resolved_path), sha256)


def describe(file_path: str | Path) -> DatasetNature:
    """This dataset's nature. Never cached across content. NOT for the event loop.

    THE ENTRY POINT. A consumer calls this instead of re-deriving an order
    column, a target, a protected screen or a leakage screen of its own.

    THE DIGEST IS COMPUTED EVERY CALL, on purpose. Memoising it on (path,
    mtime_ns, size) - the way `_profile_cached` memoises the profile - makes the
    sha in `_nature_cached`'s key inert: that memo cannot return two digests for
    one (path, mtime, size), so an mtime-preserving rewrite of the same length
    was served the PREVIOUS file's nature, carrying a `sha256` that was not the
    file's own digest. Measured price of hashing instead: 0.02s on a 12.6 MB
    CSV, against the ~48s of reading and screening the memo was guarding, so the
    saving was never the point of that memo either.
    """
    from app.engines.data_engine import sha256_file

    path = Path(file_path)
    try:
        resolved = str(path.resolve())
        sidecar = path.with_suffix(".names")
        sidecar_digest = (
            sha256_file(sidecar) if sidecar.is_file() and sidecar.stat().st_size <= 256_000
            else ""
        )
        return _nature_cached(resolved, sha256_file(resolved), sidecar_digest)
    except OSError as e:
        return _unread(path.name, f"{type(e).__name__}: {e}")


def describe_quietly(file_path: str | Path | None) -> Optional[DatasetNature]:
    """`describe`, for callers that only want a prompt block and must not fail
    over one.

    Returns None when there is no path at all - a third state again: nobody
    asked. It is NOT an unread file, and it is NOT a cross-sectional dataset.
    """
    if not file_path:
        return None
    try:
        return describe(file_path)
    except Exception:  # pragma: no cover - defensive; describe swallows OSError
        logger.warning("dataset nature failed for %s", file_path, exc_info=True)
        return None
