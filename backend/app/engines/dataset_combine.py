"""How two source files are put together, and when they must not be.

MEASURED, on the dataset builder as it stood. Two files, a shared `region`
column that is not unique on the right:

    input  revenue total 300.0   (2 rows)
    output revenue total 700.0   (5 rows)

The lineage recorded "2 -> 5 rows" as though that were a fact about the data
rather than a fault in the join. Every statistic computed on that dataset is
wrong, and nothing anywhere said so.

`data_engine.join` already refuses exactly this, in words:

    The key MUST be unique on the right. A left join on a non-unique key
    multiplies rows, and the fan-out is invisible in the result -- you just get
    a bigger, wrong frame that every downstream statistic is computed over.
    Refuse rather than produce it.

The rule was written down, tested, and enforced in ONE module. The module whose
entire job is building datasets had its own combination code, which picked
`shared[0]` -- the first column name the two files happened to have in common
-- and merged on it without checking anything.

THE FOUR OUTCOMES, and why each is a different fact
---------------------------------------------------
    JOIN       a shared key that IDENTIFIES rows on the right. One row in, one
               row out; the right-hand columns are added. The key may be
               SEVERAL columns, and it had to become so: `_key_quality` was
               `key: str` by signature, so no composite was ever tried, and on
               two real panels -- entity x period, the shape of most research
               data -- the entity alone was non-unique and the only route left
               was the rollup below. Measured: every row of one country from
               1949 to 2023 carrying the same mean, beside a SUMMED period
               column. The time axis was the thing the question was about.
    STACK      the two files are the same KIND of thing -- jan.csv and feb.csv,
               one schema, different periods. Rows are appended.
    AGGREGATE  a shared key that does NOT identify rows on the right AND no
               combination of shared columns does either -- the measured
               300 -> 700 case. The source is rolled up to one row per key and
               THEN joined, which is `data_engine.join`'s own stated remedy.
               Five reps in a region cannot be joined onto one revenue row;
               "5 reps, 15 total quota, 3.0 mean quota" can, and it is a fact
               about the region rather than an invention. The decision SAYS
               WHAT THE ROLLUP COST -- how many rows went into each one, and
               which columns stopped varying -- because "rolled up to one row
               per 'Code'" is honest and nobody reads it as "I collapsed your
               time axis".
    REFUSE     nothing in common at all, or an overlap so thin the added
               columns would be empty. The old code concatenated the first of
               these into a union of columns measured at 50% null -- two
               unrelated tables in one frame, every row half missing.

REFUSING WAS NOT ENOUGH. The first version of this module stopped at the
refusal, which protected the totals and threw away a usable source: the reps
file really does say something about each region, and "could not join it" is a
worse answer than "here is what it says per region". Only the last case is a
genuine dead end, and it is the one where there is nothing to compute.

Nothing here is specific to any domain. Which columns get summed, averaged or
counted is decided from their DTYPE, so the same code builds a dataset out of
whatever files a user brings.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

import pandas as pd

logger = logging.getLogger(__name__)

#: How much of the two schemas must match before the files are treated as the
#: same KIND of thing and stacked. High on purpose: two files that share three
#: of ten columns are related, not interchangeable, and stacking them produces
#: the half-null frame this module exists to stop.
STACK_SCHEMA_OVERLAP = 0.8

#: How much of the base's key values must appear on the right before a join is
#: worth making. A join that matches 2% of rows adds a column that is 98% null
#: and reads, to every downstream profile, as a column with almost no data.
MIN_KEY_OVERLAP = 0.05


@dataclass
class Decision:
    """What was done with one source, and why."""

    source: str
    action: str              # "join" | "stack" | "base" | "refused"
    reason: str
    key: str = ""
    rows_before: int = 0
    rows_after: int = 0
    #: Set only on a refusal: what the user could do to make it joinable.
    remedy: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source, "action": self.action, "reason": self.reason,
            "key": self.key, "rowsBefore": self.rows_before,
            "rowsAfter": self.rows_after, "remedy": self.remedy,
        }

    def __str__(self) -> str:
        head = f"{self.action.upper()} {self.source}"
        if self.key:
            head += f" on '{self.key}'"
        if self.rows_before or self.rows_after:
            head += f" ({self.rows_before} -> {self.rows_after} rows)"
        return f"{head}: {self.reason}" + (f" {self.remedy}" if self.remedy else "")


@dataclass
class Combination:
    frame: pd.DataFrame
    decisions: list[Decision] = field(default_factory=list)

    @property
    def refused(self) -> list[Decision]:
        return [d for d in self.decisions if d.action == "refused"]


def _schema_overlap(a: pd.DataFrame, b: pd.DataFrame) -> float:
    """Jaccard over column names. 1.0 means the same schema."""
    left, right = set(map(str, a.columns)), set(map(str, b.columns))
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


@dataclass(frozen=True)
class _Scored:
    """One candidate join key, with the two facts that decide it."""

    key: str
    unique: bool         # does it identify rows on the right? THE load-bearing one
    overlap: float       # how much of the base finds a match
    duplicates: int
    #: Does it identify rows on the LEFT too? Not required — a many-to-one join
    #: is perfectly normal — but it BREAKS TIES, and the tie is common and
    #: consequential. Joining `month` and `sku` tables, both columns can be
    #: unique on the right with full overlap; `sku` is the key and `month` is a
    #: coincidence, and only left-uniqueness tells them apart.
    unique_left: bool = False


#: How many columns a composite key may hold.
#:
#: A key wider than this is not a key, it is the row: a join on eight columns
#: matches only records that agree on all eight, and any one of them changing
#: between the two files drops the row silently. Four covers the shapes that
#: actually occur — entity x period, entity x period x measure, and a
#: three-part geography — and refuses the row-identity match.
MAX_KEY_COLUMNS = 4


def _key_values(df: pd.DataFrame, key: tuple[str, ...]) -> pd.Series:
    """The key's values as ONE hashable series, rows missing any part dropped.

    A composite key is null wherever any of its columns is null, which is why
    the drop happens on the FRAME and not on the assembled series: a tuple
    containing a NaN is a perfectly hashable value that matches nothing, and it
    would count as a key present on both sides.

    ponytail: `zip` over the columns rather than `.apply(tuple, axis=1)`, which
    is two orders of magnitude slower and this runs over whole files. If keys
    ever need ordering rather than equality, a MultiIndex is the upgrade.
    """
    sub = df[list(key)].dropna()
    if len(key) == 1:
        return sub[key[0]]
    return pd.Series(list(zip(*(sub[c] for c in key))), index=sub.index)


def _as_key(key: Any) -> tuple[str, ...]:
    """One column name or several, as a tuple. Callers may pass either."""
    return (key,) if isinstance(key, str) else tuple(key)


def _key_quality(base: pd.DataFrame, right: pd.DataFrame,
                 key: Any) -> tuple[bool, float, int]:
    """`(unique on the right, overlap of base keys into right, right duplicates)`.

    Uniqueness is the load-bearing half: it is what decides whether a join adds
    columns or multiplies rows.

    `key` is one column name or a sequence of them. It was `key: str` by
    signature, which is why no composite was ever tried and why a panel — entity
    x period, the shape of most research data — could not be joined at all: the
    entity alone does not identify its rows, so the only route left was a rollup
    that collapses the period axis.
    """
    key = _as_key(key)
    right_keys = _key_values(right, key)
    duplicates = int(right_keys.duplicated().sum())
    unique = duplicates == 0
    base_keys = _key_values(base, key)
    if base_keys.empty:
        return unique, 0.0, duplicates
    overlap = float(base_keys.isin(set(right_keys)).mean())
    return unique, overlap, duplicates


def _grown_key(base: pd.DataFrame, right: pd.DataFrame,
               scored: list[_Scored]) -> Optional[tuple[str, ...]]:
    """A composite key that identifies rows on the right, or None.

    GREEDY, and every column in it has to earn its place. Enumerating subsets
    also finds a working key, and on two real panels — which share an entity
    name, an entity code and a period — several subsets are unique on the right.
    Taking the first or the widest of those joins correctly and REPORTS a key
    with a passenger column in it, and the reported key is what the lineage
    tells the user they were joined on.

    So: seed with the single column closest to identifying rows, then add only a
    column that strictly REDUCES duplicates, then drop anything the key stays
    unique without. The last pass is not decoration — the seed was chosen before
    the key was known, so the seed itself can be the passenger.

    ponytail: greedy, not exhaustive. It can miss a key whose first column
    looks no better than the rest; the backward pass means what it does return
    is minimal. Exhaustive subsets up to MAX_KEY_COLUMNS if that ever bites.
    """
    shared = [s.key for s in scored]
    if len(shared) < 2:
        return None

    def quality(key: tuple[str, ...]) -> tuple[bool, float, int]:
        try:
            return _key_quality(base, right, key)
        except Exception:  # pragma: no cover - an unhashable column
            return False, 0.0, 10**9

    current = (min(scored, key=lambda s: s.duplicates).key,)
    unique, overlap, duplicates = quality(current)
    while not unique and len(current) < MAX_KEY_COLUMNS:
        best: Optional[tuple[tuple[int, float], str, bool, float, int]] = None
        for column in shared:
            if column in current:
                continue
            u, o, d = quality(current + (column,))
            # MUST TIGHTEN. A column that leaves the duplicate count where it
            # was is carried, not used, and an overlap under the floor buys
            # uniqueness by matching nothing.
            if d >= duplicates or o < MIN_KEY_OVERLAP:
                continue
            rank = (d, -o)
            if best is None or rank < best[0]:
                best = (rank, column, u, o, d)
        if best is None:
            break
        _rank, column, unique, overlap, duplicates = best
        current += (column,)

    if not unique or overlap < MIN_KEY_OVERLAP:
        return None

    for column in list(current):
        if len(current) == 1:
            break
        trial = tuple(c for c in current if c != column)
        u, o, _d = quality(trial)
        if u and o >= MIN_KEY_OVERLAP:
            current = trial
    return current


def choose_key(base: pd.DataFrame, right: pd.DataFrame) -> tuple[Optional[list[str]], str]:
    """The best shared column OR COLUMNS to join on, or `(None, why not)`.

    Chosen by EVIDENCE — uniqueness on the right first, then how much of the
    base actually matches — rather than by `shared[0]`, which is whichever
    column name the two files happened to share first and carries no claim to
    being a key at all.

    A list, always, even for one column: the single-column signature is what
    made a panel unjoinable, and a return type that can only express one answer
    is how that kind of gap survives a rewrite.
    """
    shared = [c for c in base.columns if c in right.columns]
    if not shared:
        return None, "the two files share no column"

    scored: list[_Scored] = []
    for key in shared:
        try:
            unique, overlap, duplicates = _key_quality(base, right, key)
        except Exception:  # pragma: no cover - an unhashable column
            continue
        try:
            unique_left = not base[key].dropna().duplicated().any()
        except Exception:  # pragma: no cover
            unique_left = False
        scored.append(_Scored(key=key, unique=unique, overlap=overlap,
                              duplicates=duplicates, unique_left=unique_left))
    if not scored:
        return None, "no shared column could be compared"

    usable = [s for s in scored if s.unique and s.overlap >= MIN_KEY_OVERLAP]
    if usable:
        # Among keys that identify rows on the right: prefer one that also
        # identifies them on the LEFT, then the one that matches most of the
        # base. Overlap alone cannot separate `month` from `sku` when both are
        # unique on the right and both match everything — and only one of them
        # is the key.
        return [max(usable, key=lambda s: (s.unique_left, s.overlap)).key], ""

    # NO SINGLE COLUMN IDENTIFIES ROWS — which is not the same as no key. Tried
    # before either refusal below, because the measured failure was a true
    # composite key reported as "no shared column identifies rows".
    grown = _grown_key(base, right, scored)
    if grown:
        return list(grown), ""

    # Nothing usable: say which failure it was, because the two have different
    # remedies and a single "could not join" tells the user nothing.
    unique_but_thin = [s for s in scored if s.unique]
    if unique_but_thin:
        best = max(unique_but_thin, key=lambda s: s.overlap)
        return None, (
            f"the only shared key that identifies rows ('{best.key}') matches "
            f"{best.overlap:.0%} of this dataset's rows, below the {MIN_KEY_OVERLAP:.0%} "
            "worth joining on — the added columns would be almost entirely empty"
        )
    worst = min(scored, key=lambda s: s.duplicates)
    return None, (
        f"no shared column or combination of shared columns identifies rows in the "
        f"incoming file: '{worst.key}' has {worst.duplicates} duplicate value(s) there "
        "and no combination of up to "
        f"{MAX_KEY_COLUMNS} shared columns removes them, so joining on it would "
        "MULTIPLY this dataset's rows rather than widen it"
    )


def _fan_out_key(base: pd.DataFrame, right: pd.DataFrame) -> Optional[str]:
    """The shared column worth rolling the right side up by, if there is one.

    A key that does NOT identify rows on the right is useless for a direct join
    and ideal for an aggregate: it is precisely the column the right side has
    many rows per. Chosen by overlap with the base, because a rollup nothing
    matches adds only empty columns.
    """
    best, best_overlap = None, 0.0
    for column in [c for c in base.columns if c in right.columns]:
        try:
            unique, overlap, _dupes = _key_quality(base, right, column)
        except Exception:  # pragma: no cover - an unhashable column
            continue
        if unique or overlap < MIN_KEY_OVERLAP:
            continue
        if overlap > best_overlap:
            best, best_overlap = column, overlap
    return best


def aggregate_to_key(df: pd.DataFrame, key: str, stem: str = "") -> tuple[pd.DataFrame, list[str]]:
    """One row per `key`, so a many-row source can be joined without fan-out.

    THE POINT. `data_engine.join`'s own remedy for a non-unique key is
    "aggregate the right side first" — and refusing the source instead throws
    away real data that had a perfectly good use. Five sales reps in a region
    cannot be joined onto one revenue row, but "5 reps, 15 total quota, 3.0
    mean quota" can, and it is a fact about the region rather than an invention.

    NOTHING IS INVENTED AND NOTHING IS AMBIGUOUS. Every produced column is
    named for the operation that made it — `quota_sum`, `quota_mean`,
    `rep_distinct`, `<stem>_row_count` — so no aggregate can be mistaken for a
    raw value. Sum AND mean are both kept for numerics because which one
    matters is the caller's question, not this function's guess.

    Derived per column from its DTYPE, so it works on any file with any columns
    and has nothing specific to any domain in it.
    """
    grouped = df.groupby(key, dropna=False)
    out = pd.DataFrame(index=grouped.size().index)
    notes: list[str] = []

    label = re.sub(r"[^A-Za-z0-9]+", "_", stem).strip("_") or "source"
    out[f"{label}_row_count"] = grouped.size()
    notes.append(f"{label}_row_count (rows per {key!r})")

    for column in df.columns:
        if str(column) == str(key):
            continue
        series = df[column]
        if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
            out[f"{column}_sum"] = grouped[column].sum()
            out[f"{column}_mean"] = grouped[column].mean()
            notes.append(f"{column}_sum, {column}_mean")
        else:
            out[f"{column}_distinct"] = grouped[column].nunique()
            notes.append(f"{column}_distinct")
    return out.reset_index(), notes


def combine(frames: Sequence[tuple[Path, pd.DataFrame]]) -> Combination:
    """Put the sources together, refusing anything that would corrupt totals."""
    if not frames:
        return Combination(pd.DataFrame())

    base_path, base = frames[0]
    base = base.copy()
    out = Combination(base, [Decision(
        source=base_path.name, action="base",
        reason=f"{len(base)} rows, {len(base.columns)} columns",
        rows_after=len(base),
    )])

    for path, df in frames[1:]:
        before = len(out.frame)

        # SAME KIND OF THING -> stack. Checked first: two files with an
        # identical schema are periods of one table, and joining them on a
        # shared column would be nonsense even when one exists.
        if _schema_overlap(out.frame, df) >= STACK_SCHEMA_OVERLAP:
            out.frame = pd.concat([out.frame, df], ignore_index=True, sort=False)
            out.decisions.append(Decision(
                source=path.name, action="stack",
                reason=(f"the same columns as what is built so far, so these are more "
                        f"rows of the same thing"),
                rows_before=before, rows_after=len(out.frame),
            ))
            continue

        key, why_not = choose_key(out.frame, df)

        if key is None and _fan_out_key(out.frame, df):
            # USE IT ANYWAY, correctly. The key does not identify rows on the
            # right, so a plain join would multiply the left — but the source
            # still holds real information about each key, and aggregating to
            # one row per key is exactly the remedy `data_engine.join` names.
            # Refusing here threw away usable data; this keeps it, and keeps
            # the totals intact because the aggregated side is now unique.
            roll = _fan_out_key(out.frame, df)
            rolled, produced = aggregate_to_key(df, roll, stem=path.stem)
            # WHAT THE ROLLUP COST, in words. MEASURED: on two real panels the
            # decision read "'Code' does not identify its rows, so it was rolled
            # up to one row per 'Code'" — true, honest, and nobody reads it as
            # "I collapsed your time axis". Every row of one country then
            # carried the same mean for every year, and the question the frame
            # was built to answer could no longer be asked of it.
            #
            # So the decision names the depth of the collapse and the columns
            # that stopped varying. Derived from the frame, so it says this of
            # whatever columns the file brought.
            depth = int(df.groupby(roll, dropna=False).size().max())
            lost = [str(c) for c in df.columns if str(c) != str(roll)]
            shown = ", ".join(lost[:6]) + (", ..." if len(lost) > 6 else "")
            # Read BEFORE the merge: afterwards the frame carries the rolled-up
            # columns too, and the remedy would name them as shared.
            in_common = ", ".join(str(c) for c in out.frame.columns if c in df.columns)
            out.frame = out.frame.merge(
                rolled, on=roll, how="left", suffixes=("", f"__{path.stem}"))
            out.decisions.append(Decision(
                source=path.name, action="aggregated", key=roll,
                reason=(f"'{roll}' does not identify its rows — up to {depth} rows share "
                        f"one {roll!r} there — so it was rolled up to one row per {roll!r} "
                        f"first. Its other columns ({shown}) are now AGGREGATES over those "
                        f"rows and no longer vary within a {roll!r}: " + "; ".join(produced)),
                rows_before=before, rows_after=len(out.frame),
                remedy=(
                    f"If a column in {path.name} has to keep its own value per row, join on "
                    f"a key that includes it. This dataset and that file share only "
                    f"{in_common[:120]}, and no combination of those identifies its rows."
                ),
            ))
            if len(out.frame) != before:  # pragma: no cover - defends an invariant
                logger.error("aggregate-then-join still changed the row count")
            continue

        if key is None:
            out.decisions.append(Decision(
                source=path.name, action="refused", reason=why_not,
                rows_before=before, rows_after=before,
                remedy=(
                    "Attach a file that shares a key with this one."
                    if "share no column" in why_not else
                    "Widen the overlap, or attach a source that covers more of these rows."
                ),
            ))
            continue

        _unique, overlap, _dupes = _key_quality(out.frame, df, key)
        # A COMPOSITE KEY IS NAMED IN FULL. `key` is a list of one or more
        # columns, and the merge takes the whole list — which is the difference
        # between joining a panel and rolling its period axis away.
        label = " + ".join(str(c) for c in key)
        out.frame = out.frame.merge(
            df, on=key, how="left", suffixes=("", f"__{path.stem}"))
        out.decisions.append(Decision(
            source=path.name, action="join", key=label,
            reason=(f"'{label}' identifies its rows"
                    + (" (no single shared column does)" if len(key) > 1 else "")
                    + f", and {overlap:.0%} of this dataset's rows find a match"),
            rows_before=before, rows_after=len(out.frame),
        ))
        # A left join on a key unique to the right CANNOT change the row count.
        # If it did, the uniqueness check and the merge disagree, and the frame
        # is already wrong — so this is an assertion about the world, not a
        # style check.
        if len(out.frame) != before:  # pragma: no cover - defends an invariant
            logger.error(
                "join on %r changed the row count %d -> %d despite a unique key",
                label, before, len(out.frame),
            )
    return out
