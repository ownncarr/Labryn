import ast
import json
import operator
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence
import pandas as pd
import numpy as np

import logging

from app.engines import flow_inspector as _flow
from app.engines.llm.schema import pairs_to_mapping
from app.engines.table_io import read_csv
from app.schemas.dataset import ColumnDataType, ColumnProfile, DatasetProfile

logger = logging.getLogger("labrynn.data_engine")


@lru_cache(maxsize=64)
def _profile_cached(resolved_path: str, mtime_ns: int, size: int) -> DatasetProfile:
    """Profile a file, memoised on (path, mtime, size).

    Profiling reads the WHOLE file (see `profile_file`), and one investigation
    profiles the same unchanged file many times — screen_leakage alone makes
    three passes, and every pipeline run computes provenance. The key includes
    mtime and size, so a file that changes under us is re-profiled; the only way
    to get a stale answer is a modification that alters neither.
    """
    return DataEngine._profile_uncached(Path(resolved_path))


#: How many distinct values a column may have before its levels stop being a
#: vocabulary and start being the data. `_infer_column_type` calls a column
#: categorical below 25 distinct values; this is deliberately more generous,
#: because a 40-level region column is still a vocabulary a reader can name —
#: but it is bounded, because the profile is sent to the model.
MAX_LEVELS = 50


class DataEngine:
    """Ingestion, schema profiling, cleaning, and dataset transformation engine."""

    TARGET_KEYWORDS = [
        "churn", "churned", "is_churn", "target", "label", "status",
        "converted", "conversion", "outcome", "default", "attrition"
    ]

    @classmethod
    def profile_file(cls, file_path: str | Path) -> DatasetProfile:
        """Profile a file. Every statistic describes the WHOLE file.

        This used to read `nrows=5000` and then count the file's real rows
        separately, so `rowCount` was true while `mean`, `min`, `max`,
        `nullCount` and `distinctCount` were first-5,000-row statistics printed
        beside it with nothing to say they were. Measured on a sorted 9,000-row
        file: mean 7,499.5 against a true 13,499.5, max 14,998 against 26,998,
        and a populated column reported as 0 distinct — next to a correct
        rowCount of 9,000. Those figures also enter the evidence ledger the
        anti-hallucination gate grounds claims against, so a prefix statistic
        became a certified one.

        There is deliberately no row ceiling and therefore no sampling to
        disclose: a sampled number silently labelled as the population value is
        the bug class this whole module exists to avoid, and DatasetProfile has
        nowhere to say "these are estimates".
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        try:
            stat = path.stat()
            profile = _profile_cached(
                str(path.resolve()), stat.st_mtime_ns, stat.st_size
            ).model_copy(deep=True)
            return cls._bind_declared_roles(path, profile)
        except OSError:
            return cls._bind_declared_roles(path, cls._profile_uncached(path))

    @staticmethod
    def _bind_declared_roles(path: Path, profile: DatasetProfile) -> DatasetProfile:
        from app.engines.table_io import declared_roles

        roles = declared_roles(path, [column.name for column in profile.columns])
        if roles:
            profile.declaredExcludedColumns = roles["excluded"]
            profile.declaredSchemaSource = roles["source"]
            if roles["target"]:
                profile.targetCandidate = roles["target"]
                profile.targetCandidateRule = "sidecar_declaration"
        return profile

    @classmethod
    def _profile_uncached(cls, path: Path) -> DatasetProfile:
        file_size = os.path.getsize(path)
        ext = path.suffix.lower()

        # Above 64 MB, aggregate in ONE STREAMING PASS instead of loading the
        # file. This is the upgrade path the comment below names, taken now
        # that huge files matter: measured on a 508 MB / 8.6-million-row CSV,
        # 17 MB peak against ~483 MB for the whole-file read, and the peak no
        # longer grows with the file at all.
        #
        # It is NOT the sampling that comment rejects. Every aggregate still
        # describes the whole file, because `nullCount` and `distinctCount`
        # default to 0 with nowhere to say "not measured" — a sampled null
        # count reported as the population's says "no nulls" when it means
        # "did not count", which is the same defect as a not-measured RAM
        # reading printed as `0 MB`.
        from app.engines import profile_stream

        if profile_stream.should_stream(path):
            try:
                streamed = profile_stream.stream_profile(path)
            except (MemoryError, ValueError) as e:
                logger.warning("streaming profile failed for %s: %s", path.name, e)
                raise
            return cls._assemble_streamed(path, file_size, streamed)

        # ponytail: the whole file lands in memory. A CSV larger than RAM raises
        # MemoryError, which is a loud, honest failure; the alternative — read a
        # prefix and report its statistics as the file's — is the defect above.
        # If huge files ever matter, stream the aggregates in chunks; do not
        # reintroduce a silent nrows cap.
        if ext == ".parquet":
            df = pd.read_parquet(path)
        elif ext in [".json", ".jsonl"]:
            # .jsonl is one object per line and needs lines=True; without it
            # pandas raises "Trailing data" and the whole profile fails. The
            # sibling loader in dataset_synthesis_engine already got this right.
            df = pd.read_json(path, lines=(ext == ".jsonl"))
        else:
            df = read_csv(path)
        total_rows = len(df)

        columns_profile: list[ColumnProfile] = []
        for col_name in df.columns:
            col_series = df[col_name]
            col_type = cls._infer_column_type(col_series)
            null_count = int(col_series.isna().sum())
            # DISTINCT COUNT HASHES, and a collection is unhashable. Asking a
            # nested column how many distinct values it has raised
            # `TypeError: unhashable type: 'list'` and took the whole file's
            # profile with it — so a JSON dataset with a list in any column
            # could not be profiled at all.
            #
            # `-1` rather than 0: "not countable here" and "no distinct values"
            # are different facts, and 0 would read as an empty column.
            distinct_count = (
                -1 if col_type == "nested" else int(col_series.nunique(dropna=True))
            )
            # `pd.isna` on a LIST returns an array of per-element answers, and
            # `not <array>` is `ValueError: The truth value of an empty array is
            # ambiguous` — the third scalar assumption in this loop that a
            # column of lists walks into. `_is_missing` answers the scalar
            # question for any value.
            sample_vals = [
                "null" if _is_missing(v) else str(v)
                for v in col_series.dropna().head(5).tolist()
            ]

            min_val = None
            max_val = None
            mean_val = None
            if col_type == "numeric":
                valid_num = pd.to_numeric(col_series, errors="coerce").dropna()
                if not valid_num.empty:
                    min_val = float(valid_num.min())
                    max_val = float(valid_num.max())
                    mean_val = float(valid_num.mean())

            # The full level list, when it is short enough to be worth having.
            # Capped because this profile is sent to the model: an id column
            # with 100,000 levels is not a vocabulary, it is the dataset.
            # Gated on CARDINALITY, not on the inferred type. `_infer_column_type`
            # only calls a column categorical below 25 distinct values, so a
            # 30-level region column typed `text` is exactly the vocabulary a
            # reader names and exactly what a type gate would exclude — the
            # cap was unreachable until this was fixed. Numeric and datetime
            # columns are excluded because their values are measurements, not
            # a vocabulary.
            # `nested` is excluded for the same reason as the count above:
            # `unique()` hashes. A column of lists has no vocabulary of levels
            # anyway — what a caller needs from it is the shape, which the
            # sample values already show.
            levels: list[str] = []
            if (col_type not in ("numeric", "datetime", "nested")
                    and 0 < distinct_count <= MAX_LEVELS):
                levels = sorted(str(v) for v in col_series.dropna().unique())

            columns_profile.append(
                ColumnProfile(
                    name=str(col_name),
                    type=col_type,
                    sampleValues=sample_vals,
                    levels=levels,
                    nullCount=null_count,
                    distinctCount=distinct_count,
                    scaleSplit=cls._scale_split(col_series)
                    if col_type == "numeric" else "",
                    min=min_val,
                    max=max_val,
                    mean=round(mean_val, 2) if mean_val is not None else None,
                )
            )

        # Detect likely target candidate. A positional fallback is recorded as
        # provenance, not exposed as the active target the model should follow:
        # it is a convention, not a data-derived target.
        target_rule = cls._target_rule(list(df.columns))
        target_cand = cls._detect_target_candidate(df.columns.tolist())
        exposed_target = None if target_rule == "positional_guess" else target_cand

        # Clean preview rows
        preview_df = df.head(10).replace({np.nan: None})
        preview_rows = preview_df.to_dict(orient="records")

        return DatasetProfile(
            fileName=path.name,
            fileSize=file_size,
            rowCount=max(total_rows, len(df)),
            columnCount=len(df.columns),
            columns=columns_profile,
            previewRows=preview_rows,
            dateOrder=cls._date_order(df),
            targetCandidate=exposed_target,
            targetCandidateRule=target_rule,
            filePath=str(path.resolve()),
        )

    @classmethod
    def _assemble_streamed(
        cls, path: Path, file_size: int, streamed: dict
    ) -> DatasetProfile:
        """Build the profile from streamed aggregates.

        Deliberately reuses `_detect_target_candidate` rather than re-deriving
        the rule: two implementations of "which column looks like the target"
        is how the streaming path and the in-memory path come to disagree about
        the same file, and this codebase has paid for that shape repeatedly.
        """
        columns = [
            ColumnProfile(
                name=c["name"],
                # ColumnDataType is a Literal, not an Enum — it is not
                # callable and has no members to iterate. The streaming pass
                # already returns one of its values.
                type=c["type"],
                sampleValues=c["sampleValues"],
                nullCount=c["nullCount"],
                # None means the distinct ceiling was hit, i.e. UNKNOWN. The
                # schema cannot express that, so 0 would read as "no distinct
                # values" — the least true answer available. Carry the row
                # count instead: an upper bound is at least not a claim of
                # emptiness, and `sampleValues` shows the column is populated.
                distinctCount=(
                    c["distinctCount"] if c["distinctCount"] is not None
                    else streamed["rowCount"]
                ),
                min=c["min"],
                max=c["max"],
                # Rounded to 2dp exactly as the in-memory path does above.
                # Without this the same file reported -2.52 through one path
                # and -2.5204280155642023 through the other, which is two
                # different answers to one question and precisely what
                # `test_the_streaming_profile_matches_the_whole_file_profile`
                # is for.
                mean=round(c["mean"], 2) if c["mean"] is not None else None,
            )
            for c in streamed["columns"]
        ]
        profile = DatasetProfile(
            fileName=path.name,
            fileSize=file_size,
            rowCount=streamed["rowCount"],
            columnCount=streamed["columnCount"],
            columns=columns,
            previewRows=streamed["previewRows"],
            filePath=str(path.resolve()),
        )
        # ONE LIST, BOTH ANSWERS. `columns` here holds ColumnProfile objects,
        # not strings, and deriving the names twice is how the pick and its
        # provenance come to disagree about which columns they looked at.
        for column, raw in zip(profile.columns, streamed.get("columns") or ()):
            if column.type == "numeric":
                column.scaleSplit = cls._scale_split_from_decades(
                    (raw or {}).get("decades") or {})

        # SAID, NOT LEFT EMPTY. The ordering test needs every pair of dates on
        # every row, which a one-pass streaming profile does not hold, so it
        # genuinely did not run here. Leaving "" would make "not computed"
        # identical to "computed and found nothing" -- three states collapsed
        # into two, which is the defect this codebase keeps paying for.
        profile.dateOrder = (
            "not computed: this file was profiled in one streaming pass, which "
            "does not hold the rows needed to compare two date columns. "
            "Nothing here says the dates are consistent."
            if sum(1 for c in profile.columns if c.type == "datetime") > 1
            else ""
        )

        names = [c.name for c in profile.columns]
        profile.targetCandidateRule = cls._target_rule(names)
        target_cand = cls._detect_target_candidate(names)
        profile.targetCandidate = (
            None if profile.targetCandidateRule == "positional_guess"
            else target_cand
        )
        return profile

    @classmethod
    def _infer_column_type(cls, series: pd.Series) -> ColumnDataType:
        # NESTED FIRST, because every check below it hashes values and a
        # collection is unhashable.
        #
        # MEASURED, DABstep 1273/1305: `fees.json` holds lists in three columns
        # and `series.nunique()` two lines down raised `TypeError: unhashable
        # type: 'list'` — so the whole FILE could not be profiled. The run was
        # never told the cells were lists, wrote five scripts that treated them
        # as scalars, and died on that same error until its steps ran out.
        # Labrynn could not profile any JSON with nested values, which is most
        # real JSON.
        if _holds_collections(series):
            return "nested"
        if pd.api.types.is_numeric_dtype(series):
            return "numeric"
        if pd.api.types.is_bool_dtype(series):
            return "boolean"
        if pd.api.types.is_datetime64_any_dtype(series):
            return "datetime"
        # A CSV time column is a STRING. Typing it by dtype alone meant every
        # profile said "text"/"categorical", and both leakage screens key on
        # this field -- `verification_engine.screen_leakage` tests
        # `c["type"] == "datetime"` -- so a file ordered by `month` produced zero
        # temporal advisories. The values are asked instead of the dtype.
        if order_kind(series) is not None:
            return "datetime"
        if series.nunique() < 25 and len(series) > 50:
            return "categorical"
        return "text"

    #: How far apart two groups of magnitudes must sit before they are read as
    #: two scales rather than one spread.
    #:
    #: Two decades -- a hundredfold gap. Chosen because the unit pairs people
    #: actually mix are 10^3 (g/kg, m/km, B/KB) or 10^2 (m/cm, currency major
    #: and minor units), and because ordinary wide data is CONTINUOUS across
    #: its range: populations and incomes fill the decades between their
    #: extremes, so they have no gap to find. It is the EMPTINESS between the
    #: groups that distinguishes a unit mix from a long tail, never the width.
    _SCALE_GAP_DECADES = 2.0

    #: How much of the column each side must hold. A single mistyped cell three
    #: decades out is an outlier and belongs to the outlier check; two crews
    #: entering a column in different units leaves two POPULATED groups.
    _SCALE_MIN_SIDE = 0.15

    @classmethod
    def _scale_split(cls, series: Any) -> str:
        """Does this numeric column hold two populated scales, decades apart?

        THE SIGNATURE OF A MIXED UNIT IS A GAP, NOT A RANGE. Sorting the
        magnitudes and looking for the widest empty stretch separates a column
        entered in two units from one that is merely wide: a population column
        spans six decades and fills every one of them, while a mass column
        holding grams and kilograms has nothing between.

        Returns a sentence naming both groups, or "" when there is no split.
        Reading magnitudes, "" can never mean "the units agree" -- only that
        no split was visible here, which is why the field's own comment says so.

        NO UNIT IS NAMED OR GUESSED. There is no table of unit words here and
        there must not be: the column could be mass, distance, currency or
        bytes, and a harness that guessed would be wrong in a new domain. The
        reader is told what the numbers do; naming the units is their job.
        """
        import math

        try:
            values = [float(v) for v in series.dropna().tolist()]
        except (TypeError, ValueError):
            return ""
        magnitudes = sorted(math.log10(abs(v)) for v in values if v)
        if len(magnitudes) < 4:
            return ""

        # The widest empty stretch, and where it sits.
        gap, at = 0.0, 0
        for i in range(1, len(magnitudes)):
            step = magnitudes[i] - magnitudes[i - 1]
            if step > gap:
                gap, at = step, i
        if gap < cls._SCALE_GAP_DECADES:
            return ""

        low, high = magnitudes[:at], magnitudes[at:]
        share = min(len(low), len(high)) / len(magnitudes)
        if share < cls._SCALE_MIN_SIDE:
            return ""

        lo_lo, lo_hi = 10 ** low[0], 10 ** low[-1]
        hi_lo, hi_hi = 10 ** high[0], 10 ** high[-1]
        return (
            f"two value scales about {round(gap)} orders of magnitude apart: "
            f"{len(low)} value(s) from {lo_lo:g} to {lo_hi:g} and "
            f"{len(high)} from {hi_lo:g} to {hi_hi:g}. If one quantity was "
            f"entered in two different units, a mean over the column is "
            f"meaningless until they are reconciled."
        )

    #: How consistently one date must follow another before it is reported.
    #:
    #: Not 1.0: a real log has a late correction or a backdated row, and a rule
    #: that needed every row would be silenced by one of them. Not 0.5 either,
    #: which is two columns that merely overlap. What is being claimed is a
    #: SYSTEMATIC order, so the exceptions are counted and stated beside it.
    _ORDER_SHARE = 0.9

    @classmethod
    def _scale_split_from_decades(cls, decades: dict) -> str:
        """The same two-scale test, from a magnitude histogram.

        THE STREAMING PATH HAD NEITHER DETECTOR, and that is worse than it
        sounds: above the in-memory ceiling both fields went empty, and an
        empty field is indistinguishable from one where the test ran and found
        nothing. A column entered in two units is MORE likely in a large export
        than a small one, so the silence fell exactly where the risk was.

        `_scale_split` needs the values; this needs only how many fall in each
        power-of-ten bucket, which a streaming pass can keep in constant
        memory. The decision is the same one -- an empty run of buckets wide
        enough to be two scales, populated on both sides -- so the two paths
        cannot disagree about a file.

        The bucket is a floor, so the reported bounds are the DECADES the
        values occupy rather than the values themselves. That is a real loss of
        precision against the in-memory sentence and it is stated in the words:
        "about", and a decade range rather than a min and a max.
        """
        counts = {int(k): int(v) for k, v in (decades or {}).items() if int(v) > 0}
        total = sum(counts.values())
        if total < 4 or len(counts) < 2:
            return ""

        occupied = sorted(counts)
        gap, at = 0, 0
        for i in range(1, len(occupied)):
            step = occupied[i] - occupied[i - 1]
            if step > gap:
                gap, at = step, i
        if gap < cls._SCALE_GAP_DECADES:
            return ""

        low = occupied[:at]
        high = occupied[at:]
        low_n = sum(counts[d] for d in low)
        high_n = sum(counts[d] for d in high)
        if min(low_n, high_n) / total < cls._SCALE_MIN_SIDE:
            return ""

        return (
            f"two value scales about {gap} orders of magnitude apart: "
            f"{low_n} value(s) in the 1e{low[0]}-1e{low[-1]} range and "
            f"{high_n} in 1e{high[0]}-1e{high[-1]}. If one quantity was "
            f"entered in two different units, a mean over the column is "
            f"meaningless until they are reconciled."
        )

    @classmethod
    def _date_order(cls, frame: Any) -> str:
        """Which datetime columns systematically follow which others.

        A COLUMN RECORDED AFTER AN OUTCOME CANNOT PREDICT IT, and nothing about
        the correlation says so -- the association computes perfectly, ranks
        highly, and is worthless. The ordering lives in the dates, so this
        reads the dates.

        Pairwise and direction-aware: for every pair of datetime columns, the
        share of rows on which one strictly follows the other. Reported with
        the exceptions counted, because "always" and "on 46 of 48 rows" are
        different facts and the second one invites a look at the other two.

        NO COLUMN NAME IS INTERPRETED. There is no list of words meaning
        "event" or "log" or "outcome": which column is the outcome is the
        reader's question, and a harness that guessed would be wrong in the
        first domain nobody thought of. What is reported is the ORDER.
        """
        import pandas as _pd

        try:
            dated: list[tuple[str, Any]] = []
            for name in list(frame.columns):
                column = frame[name]
                # A NUMERIC COLUMN IS NOT A DATE, and `to_datetime` will insist
                # otherwise: it reads a plain integer as nanoseconds since the
                # epoch, so a row counter becomes a column of dates in 1970 and
                # every real date "follows" it on every row. Caught by the
                # fixture that had a counter beside two timestamps -- the
                # detector reported three orderings, two of them about an
                # integer.
                if _pd.api.types.is_numeric_dtype(column):
                    continue
                series = _pd.to_datetime(column, errors="coerce", utc=True)
                if series.notna().sum() >= 4:
                    dated.append((str(name), series))
        except Exception:  # pragma: no cover - a profile must not raise
            return ""
        if len(dated) < 2:
            return ""

        findings: list[str] = []
        for i, (a_name, a) in enumerate(dated):
            for b_name, b in dated[i + 1:]:
                both = a.notna() & b.notna()
                n = int(both.sum())
                if n < 4:
                    continue
                after = int((b[both] > a[both]).sum())
                before = int((a[both] > b[both]).sum())
                for later, earlier, hits in ((b_name, a_name, after),
                                             (a_name, b_name, before)):
                    if hits / n < cls._ORDER_SHARE:
                        continue
                    exceptions = n - hits
                    tail = ("" if not exceptions
                            else f" ({exceptions} row(s) do not)")
                    findings.append(
                        f"{later!r} is recorded after {earlier!r} on "
                        f"{hits} of {n} rows{tail}")
                    break
        if not findings:
            return ""
        return ("; ".join(findings)
                + ". Anything recorded later cannot have caused or predicted "
                  "anything recorded earlier, however well the two correlate.")

    @classmethod
    def _detect_target_candidate(cls, columns: list[str]) -> Optional[str]:
        """The pick. `_target_rule` beside it says WHICH rule produced it.

        Rule 3 is a CONVENTION, not a measurement: most supervised files put
        the label last, and most exports do not. Measured over ten ordinary
        column sets with no outcome column at all, this named a target on ten
        of ten and refused on none -- `notes`, `recorded_at`, `racked_on`,
        `label_printer_id`, `net_pay` were all elected by position. The
        convention is worth keeping; the SILENCE about which rule produced it
        is not, because the one caller that pre-registers hypotheses off it
        cannot tell a keyword hit from a coin flip. See ledgers/FIELD_12.md.
        """
        for col in columns:
            normalized = col.lower().strip().replace(" ", "_").replace("-", "_")
            if normalized in cls.TARGET_KEYWORDS:
                return col
        for col in columns:
            normalized = col.lower()
            if any(k in normalized for k in cls.TARGET_KEYWORDS):
                return col
        return columns[-1] if columns else None

    @classmethod
    def _target_rule(cls, columns: list[str]) -> str:
        """Which of the three rules produced `_detect_target_candidate`.

        READS THE SAME KEYWORD LIST, deliberately. `dataset_nature` already
        re-derives this for its own prose, and a THIRD derivation is how two
        answers to one question appear. This is the producer's own answer, so
        every reader downstream gets the pick and its provenance from the same
        place that made it.
        """
        for col in columns:
            normalized = col.lower().strip().replace(" ", "_").replace("-", "_")
            if normalized in cls.TARGET_KEYWORDS:
                return "keyword"
        for col in columns:
            if any(k in col.lower() for k in cls.TARGET_KEYWORDS):
                return "keyword_substring"
        return "positional_guess" if columns else "none"


# ===========================================================================
# COMPOSABLE DATA VERBS
# ===========================================================================
# The mechanical work Labrynn is supposed to own. Before this everything routed
# through raw `run_python`, so the shape of a transformation lived in a string
# of generated source: unreplayable, unauditable, and impossible to re-point at
# next month's file.
#
# ONE capability with a typed op list, not fifteen tools. A pipeline step then
# has a named `dataset_path` argument the runtime can rebind, and a record of
# exactly what it did — which a blob of Python never has.

_JOIN_HOWS = ("left", "inner", "outer", "right")


#: Binary operators `derive` admits. Arithmetic only: no comparison, no boolean,
#: no bitwise. Comparisons are admitted separately below as 0/1 indicator
#: measurements, not as row selectors; `filter` remains the operation that drops
#: rows.
_ARITH_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}


_COMPARE_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
}


#: The origin a date is counted from. It cancels in any difference, so which
#: instant it is never affects an interval — it only has to be the SAME one on
#: both sides, which is why it is a constant and not a per-column minimum.
#: UTC-aware so that one expression reads naive and tz-aware columns alike:
#: `to_datetime(..., utc=True)` makes a naive column UTC and converts an aware
#: one, and subtracting a naive epoch from an aware column raises.
_EPOCH = pd.Timestamp("1970-01-01", tz="UTC")

#: The unit a date is read in. DAYS, and the choice is forced rather than
#: preferred: a duration has no natural number attached to it, so SOMETHING
#: picks the unit, and until now the something was `pd.to_numeric`, which
#: returns the integer count of whatever storage resolution pandas happened to
#: use. Days is the unit `.dt.days` gives, the unit a calendar date is
#: expressed in, and — as a float rather than a truncated integer — lossless
#: for sub-day timestamps. It is also SAID, in `derive`'s note, which the old
#: unit never was.
_DAY = pd.Timedelta(days=1)


def _as_days(values: "pd.Series") -> Optional["pd.Series"]:
    """A DATE column as float days since `_EPOCH`, or None when it is not dates.

    THE DEFECT THIS CLOSES, measured on a real 275-row study file. Two date
    columns, cast to datetime and subtracted by `derive`:

        truth                       mean 15.4655 days
        what the harness reported   1,336,215,272,727.27

    Both are the same interval. `pd.to_numeric` on a datetime column does not
    refuse and does not warn — it returns the integer count of the column's
    storage resolution since the epoch, here microseconds — so the subtraction
    was arithmetically perfect and eleven orders of magnitude away from the
    quantity anybody meant. It then aggregated, grounded and certified, because
    nothing downstream can tell a number from a number. A tool that answers a
    different question than the one asked, with full confidence, is this
    system's most expensive defect class.

    NUMBERS WIN, and that ordering is the whole safety of reading text as
    dates. `to_datetime` parses "2012" and "1970" happily, so a column of years
    or of numeric codes would silently become timestamps; a column that already
    reads as numbers is therefore never re-read as dates. Only a column with NO
    numeric reading at all is offered to the parser, which is exactly the
    column `derive` used to refuse outright.

    Returns None rather than raising: the caller has a numeric path and a
    refusal of its own, and a helper that decided the error message would be
    making the caller's decision for it.
    """
    if not pd.api.types.is_datetime64_any_dtype(values):
        if not pd.to_numeric(values, errors="coerce").isna().all():
            return None
    parsed = pd.to_datetime(values, errors="coerce", utc=True)
    if parsed.isna().all():
        return None
    return (parsed - _EPOCH) / _DAY


def _comparison_operand(df: "pd.DataFrame", node: ast.AST, used: list[str]) -> Any:
    if isinstance(node, ast.Name):
        if node.id not in df.columns:
            near = [c for c in df.columns if c.lower() == node.id.lower()]
            hint = f" Did you mean {near[0]!r}?" if near else ""
            raise TransformError(
                f"derive: no column named {node.id!r} in this file.{hint} "
                f"Columns are: {', '.join(map(str, df.columns[:20]))}"
            )
        used.append(node.id)
        return df[node.id]
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (str, int, float, bool)) or node.value is None:
            return node.value
    raise TransformError(
        f"derive: {type(node).__name__} is not allowed in a comparison. "
        "Use one column compared with a literal or another column."
    )


def _safe_comparison(df: "pd.DataFrame", node: ast.Compare, used: list[str]) -> "pd.Series":
    if len(node.ops) != 1 or len(node.comparators) != 1:
        raise TransformError(
            "derive: chained comparisons are ambiguous as a stored column. "
            "Create one indicator at a time, e.g. amount > 0."
        )
    fn = _COMPARE_OPS.get(type(node.ops[0]))
    if fn is None:
        raise TransformError(
            f"derive: {type(node.ops[0]).__name__} is not a supported comparison. "
            "Use == != > >= < <=."
        )
    left = _comparison_operand(df, node.left, used)
    right = _comparison_operand(df, node.comparators[0], used)
    ordered = isinstance(node.ops[0], (ast.Gt, ast.GtE, ast.Lt, ast.LtE))
    if ordered:
        if isinstance(left, pd.Series):
            left = pd.to_numeric(left, errors="coerce")
        if isinstance(right, pd.Series):
            right = pd.to_numeric(right, errors="coerce")
        if not isinstance(left, pd.Series) and isinstance(left, str):
            raise TransformError("derive: ordered comparisons need numeric values, not text")
        if not isinstance(right, pd.Series) and isinstance(right, str):
            raise TransformError("derive: ordered comparisons need numeric values, not text")

    compared = fn(left, right)
    if not isinstance(compared, pd.Series):
        raise TransformError(
            "derive: comparison uses no column, so it would write the same "
            "constant into every row rather than measuring anything."
        )
    missing = pd.Series(False, index=compared.index)
    if isinstance(left, pd.Series):
        missing = missing | left.isna()
    if isinstance(right, pd.Series):
        missing = missing | right.isna()
    return compared.astype("boolean").mask(missing).astype("Int64")


def _safe_arithmetic(df: "pd.DataFrame", expression: str, dated: Optional[list[str]] = None
                     ) -> tuple["pd.Series", list[str]]:
    """Evaluate `expression` over `df`'s columns. Returns (series, columns used).

    `dated`, when given, is APPENDED TO with the columns that were read as
    dates. An out-parameter rather than a third return value because the caller
    has to SAY it converted — a conversion nobody reports is the unstated unit
    this exists to end — and the two-tuple is what every caller unpacks.

    NOT `eval`, and deliberately not `pandas.eval`/`df.eval` either.

    The expression is written by a language model and this process holds the
    user's datasets, their stored credentials and a live database handle.
    `df.eval` reaches `@`-prefixed locals and backtick-quoted names and has a
    considerably larger surface than its docs suggest; `eval` needs no comment.
    An allow-list over a parsed AST is the only form of this that can be
    reasoned about: every node type that is not named here is refused BY NAME,
    so a new Python syntax feature cannot quietly become reachable.

    Admitted: column names, numeric literals, + - * / ** %, unary minus,
    parentheses, absolute value, square root, and one comparison that writes
    a 0/1 indicator column.
    """
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise TransformError(f"derive: {expression!r} is not a valid expression ({exc.msg})")

    used: list[str] = []

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Compare):
            return _safe_comparison(df, node, used)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "int"
            and len(node.args) == 1
            and not node.keywords
            and isinstance(node.args[0], ast.Compare)
        ):
            return _safe_comparison(df, node.args[0], used)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"abs", "sqrt"}
            and len(node.args) == 1
            and not node.keywords
        ):
            value = walk(node.args[0])
            return abs(value) if node.func.id == "abs" else np.sqrt(value)
        if isinstance(node, ast.BinOp):
            fn = _ARITH_OPS.get(type(node.op))
            if fn is None:
                raise TransformError(
                    f"derive: {type(node.op).__name__} is not an arithmetic operator. "
                    "Only + - * / ** % are allowed."
                )
            return fn(walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = walk(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise TransformError(
                    f"derive: {node.value!r} is not a number. Only columns and "
                    "numeric literals can appear in an expression."
                )
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in df.columns:
                near = [c for c in df.columns if c.lower() == node.id.lower()]
                hint = f" Did you mean {near[0]!r}?" if near else ""
                raise TransformError(
                    f"derive: no column named {node.id!r} in this file.{hint} "
                    f"Columns are: {', '.join(map(str, df.columns[:20]))}"
                )
            series = _as_days(df[node.id])
            if series is not None:
                if dated is not None:
                    dated.append(node.id)
            else:
                series = pd.to_numeric(df[node.id], errors="coerce")
                if series.isna().all() and len(df):
                    raise TransformError(
                        f"derive: {node.id!r} holds no numeric values and does not read "
                        "as dates either, so arithmetic on it would produce a column of "
                        "nulls. If it is a number stored as text, cast it first: "
                        f"{{'op':'astype','map':{{{node.id!r}:'numeric'}}}}."
                    )
            used.append(node.id)
            return series
        raise TransformError(
            f"derive: {type(node).__name__} is not allowed in an expression. "
            "Use column names, numbers, + - * / ** %, abs(value), sqrt(value), "
            "or int(column > value). Other calls, attributes, boolean logic and "
            "indexing are not allowed."
        )

    result = walk(tree)
    if not isinstance(result, pd.Series):
        # A constant expression ("1 + 1") names no column and measures nothing.
        #
        # ponytail: CEILING — this tests the expression's SHAPE, not its values,
        # so `amount * 0 + 7.5` gets past it: it touches a column, so it returns
        # a Series, and the Series is the model's constant in every row. The
        # figure is the model's, laundered through a grounding tool. Not closed
        # here because the obvious closure — refusing a derived column that came
        # out constant — refuses legitimate work too (a flag that happens to be
        # true for every surviving row after a filter is constant and correct).
        # Closing it properly means testing whether the value VARIES WITH the
        # columns it claims to use, which is a real check and not a one-liner.
        raise TransformError(
            f"derive: {expression!r} uses no column, so it would write the same "
            "constant into every row rather than measuring anything."
        )
    return result, sorted(set(used))


class TransformError(ValueError):
    """A transformation could not be applied as specified.

    Raised rather than silently skipped: a step that quietly did nothing is how
    a pipeline reports success on data it never touched.
    """


def _need(op: dict, key: str, what: str):
    value = op.get(key)
    if value in (None, "", [], {}):
        raise TransformError(f"{op.get('op')!r} requires {key!r} ({what})")
    return value


def _need_mapping(op: dict, key: str, what: str) -> dict:
    """A required column -> value map, in either shape the wire may carry.

    A free-form map cannot survive the closed-object wire profile as an object
    (see `llm.schema.mapping_schema`), so it travels as a list of
    {column, value} pairs. Both forms arrive here and both are dicts by the
    time any op sees them.
    """
    value = _need(op, key, what)
    folded = pairs_to_mapping(value)
    if not isinstance(folded, dict) or not folded:
        raise TransformError(
            f"{op.get('op')!r} requires {key!r} ({what}); got {type(value).__name__} "
            f"{str(value)[:120]}. Send it as [{{\"column\": \"amount\", \"value\": \"sum\"}}]."
        )
    return folded


#: Where a frame carries the alternate names its aggregated columns answer to.
#: On `DataFrame.attrs` rather than a parameter, so every one of the ~20
#: `_cols` call sites gets it without being touched.
ALIAS_KEY = "labrynn_agg_alias"


def _agg_aliases(agg: dict) -> dict[str, str]:
    """`{"amount": "sum"}` -> `{"amount_sum": "amount"}`.

    The name `DataFrame.groupby(...).agg(amount_sum=("amount", "sum"))` would
    have produced, pointing at the name the dict form actually produced. A
    non-string aggfunc (a list, a callable) has no such spelling and is skipped
    rather than guessed at. So is a non-mapping `agg` — `pivot` reports its
    aggfunc as a bare string, which names no column at all.
    """
    out: dict[str, str] = {}
    if not isinstance(agg, dict):
        return out
    for col, how in agg.items():
        if isinstance(col, str) and isinstance(how, str) and how.strip():
            out[f"{col}_{how.strip().lower()}"] = col
    return out


#: How many values to look at before deciding a column holds collections.
#: A sample, because this runs on every column of every profile and a list in
#: the first hundred rows is not a rarity to hunt for — it is the shape of the
#: column.
_NESTED_SCAN = 200


def _is_missing(value: Any) -> bool:
    """Is this one value missing? Answers for collections too.

    `pd.isna` is element-wise: handed a list it returns an ARRAY, and using
    that in a boolean context raises. A collection is a present value whatever
    it contains — an empty list is not a null.
    """
    if isinstance(value, (list, dict, set, tuple)):
        return False
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):  # pragma: no cover - an exotic scalar
        return False


def _holds_collections(series: pd.Series) -> bool:
    """Does this column hold lists, dicts, sets or tuples in its cells?

    Checked by LOOKING AT VALUES, not at the dtype: pandas types a column of
    lists as `object`, exactly as it types a column of strings, so the dtype
    cannot tell them apart — and the difference decides whether `.nunique()`,
    `groupby` or a merge on the column will raise.

    Never raises: this is the first thing every profile asks, and a profiler
    that dies on an odd column is how a whole file becomes unreadable.
    """
    try:
        sample = series.dropna().head(_NESTED_SCAN)
    except Exception:  # pragma: no cover - a column that cannot even be sliced
        return False
    for value in sample:
        if isinstance(value, (list, dict, set, tuple)):
            return True
    return False


#: JSON/JavaScript literals, and the Python spellings pandas requires.
#:
#: `df.query("is_credit == true")` raises `KeyError: 'true'` -- pandas resolves a
#: bare word as a COLUMN NAME, so the message names a column the user never
#: mentioned and says nothing about booleans.
_JSON_LITERALS = (("true", "True"), ("false", "False"),
                  ("null", "None"), ("nil", "None"), ("none", "None"))

#: A literal only where it stands alone: not inside `true_positives`, not inside
#: a quoted string like `status == 'true'`.
_LITERAL_RE = re.compile(
    r"""(?P<s>'[^']*'|"[^"]*")|(?<![\w.])(?P<w>true|false|null|nil|none)(?![\w.])""",
    re.IGNORECASE,
)


def _py_literals(query: str) -> str:
    """`true` -> `True` in a query expression. Strings left untouched.

    MEASURED, DABstep 1273 on gpt-oss-120b: the model wrote
    `card_scheme == 'GlobalCard' and is_credit == true` and the step died with
    `KeyError: 'true'`. That spelling is not a mistake anyone should have to
    stop making -- the data it had just read is JSON, where `true` IS the
    boolean, and every model that has seen more JS than Python will write it.
    Rejecting it teaches nothing and costs a step; accepting it costs one
    substitution.

    THE REGEX EXISTS TO PROTECT STRINGS. A blind replace turns
    `status == 'not true'` into `status == 'not True'` -- changing the DATA
    being matched rather than the syntax around it, which is the silent-wrong
    version of this bug and worse than the crash it replaces. Quoted runs are
    matched first and passed through whole, so only bare words are rewritten.
    """
    if not query:
        return query
    mapping = {a: b for a, b in _JSON_LITERALS}

    def sub(m: "re.Match[str]") -> str:
        if m.group("s") is not None:
            return m.group("s")
        return mapping[m.group("w").lower()]

    return _LITERAL_RE.sub(sub, query)


#: Below this share of open cells a column is data with gaps, not a constraint
#: left unscoped.
_UNSET_NOTE_FLOOR = 0.08
#: And at least this many, so a tiny frame cannot clear the share on one null.
_UNSET_NOTE_MIN_ROWS = 5
#: HOW MANY COLUMNS MAKE IT A RULES TABLE. This is the discriminator that keeps
#: the note off ordinary data: a dataset has nulls SCATTERED -- one column with
#: missing readings -- while a rules table is systematically unscoped across
#: SEVERAL columns at once, because most rules constrain only a few fields.
#: `fees.json`: account_type 72% open, aci 11%, is_credit 10%, capture_delay,
#: monthly_volume, merchant_category_code all likewise. A survey file with one
#: sparse question clears neither test.
_RULES_TABLE_MIN_OPEN_COLUMNS = 2

#: A column is UNCONSTRAINED, rather than merely sparse, above this share.
#:
#: Two different questions were sharing one threshold. "Did this filter drop
#: rows with no value?" is answered at a low bar -- a handful matters. "Is this
#: frame a table of CONSTRAINTS?" is not: ordinary data has scattered gaps, and
#: `payments.csv` has `ip_address` 20% and `email_address` 10% empty, which
#: cleared an 8% floor and got a transactions file classified as a rules table.
#:
#: A rules table is not a little bit empty. `fees.json` leaves
#: `monthly_fraud_level` unset in 90% of rows, `monthly_volume` 80%,
#: `account_type` 72%, `intracountry` 56% -- because most rules constrain only a
#: few fields. 40% separates the two cleanly with room on both sides.
#:
#: STATED PLAINLY: this number was CALIBRATED ON TWO FILES, one of each kind.
#: The reasoning generalises -- an unconstrained column is majority-empty, a
#: sparse one is not -- but the constant is a judgement, not a measurement, and
#: a third file could sit between them. Everything it gates FAILS OPEN: the
#: filter note stays silent and the finish gate does not refuse, so a frame this
#: misclassifies loses a warning rather than gaining a wrong one. That is the
#: only reason a tuned constant is acceptable here.
_RULES_TABLE_OPEN_SHARE = 0.40


def is_rules_table(frame: "pd.DataFrame") -> dict[str, int]:
    """The unconstrained columns, if `frame` is a table of rules. {} if not.

    ONE DEFINITION, because two callers ask it: the note a filter attaches when
    it drops unset rows, and the finish gate that refuses a "nothing matched"
    answer. Two spellings of "is this a rules table" would disagree the moment
    either moved, and the gate is the one that turns a wrong answer into a
    refusal -- it must not fire on data the note stays quiet about.
    """
    if frame is None or len(frame) == 0:
        return {}
    found: dict[str, int] = {}
    for col in frame.columns:
        n = int(frame[col].map(_rule_cell_is_open).sum())
        if n >= _UNSET_NOTE_MIN_ROWS and n / len(frame) >= _RULES_TABLE_OPEN_SHARE:
            found[str(col)] = n
    return found if len(found) >= _RULES_TABLE_MIN_OPEN_COLUMNS else {}


def _unset_rows_dropped(before: pd.DataFrame, after: pd.DataFrame, query: str) -> str:
    """Say how many dropped rows were dropped for being UNSET, not for not matching.

    THE DEFECT THIS REPORTS, measured twice on DABstep (1273 and 1464). A rules
    table encodes "this rule is not scoped by that field" as an EMPTY cell, and
    `filter` treats empty as a value that fails the test. So
    `is_credit == True` drops 21 rules that apply to credit AND to everything
    else, and the answer comes out 0.117667 against a true 0.120132 -- close
    enough to look right, which is the dangerous kind of wrong.
    `match_rules` exists precisely for this and is almost never chosen.

    A MEASUREMENT, NOT ADVICE. The affordance block and the tool description
    both already explain when to use `match_rules`, and two models of very
    different sizes ignored both. This is a count taken from the frame the
    filter just ran on -- "21 of the 134 rows you dropped had no value there at
    all" is a fact about this data, and it appears in the observation at the
    moment the mistake is made rather than in a preamble read once.

    NEVER RAISES, never changes the result. Filtering a column with nulls is
    perfectly ordinary; this only says what happened.
    """
    try:
        dropped = len(before) - len(after)
        if dropped <= 0 or before.empty:
            return ""

        def open_share(col: Any) -> tuple[int, float]:
            n = int(before[col].map(_rule_cell_is_open).sum())
            return n, n / len(before)

        # IS THIS A RULES TABLE AT ALL? Asked of the whole frame before anything
        # is said about one column, because the answer is what separates
        # "unscoped constraint" from "missing measurement".
        open_cols = list(is_rules_table(before))
        if not open_cols:
            return ""

        # Only columns this query actually names: a note about a column the
        # filter never touched would be worse than silence.
        named = [c for c in open_cols
                 if re.search(rf"(?<![\w.]){re.escape(str(c))}(?![\w])", query)]
        lines = []
        for col in named[:3]:
            n, _ = open_share(col)
            kept = int(after[col].map(_rule_cell_is_open).sum()) if len(after) else 0
            if n - kept > 0:
                lines.append(f"{n - kept} with {col!r} unset")
        if not lines:
            return ""
        # "MAY", precisely. In a compound query a row can be dropped by a
        # DIFFERENT clause, so this count is an upper bound on what the unset
        # cells cost -- claiming those rows definitely belong would be the same
        # over-reach the note exists to warn about.
        return (
            f"\nNOTE — of the {dropped} row(s) this dropped, " + ", ".join(lines)
            + " (empty/null), and this frame looks like a RULES TABLE "
            f"({len(open_cols)} columns are mostly unset). In one of those an "
            "empty cell means the rule is NOT SCOPED by that column and applies "
            "anyway, so some of those rows may belong in your result. "
            "match_rules(selectors={...}) reads a cell as a constraint instead "
            "of a value; `filter` cannot."
        )
    except Exception:  # pragma: no cover - a note must never break a transform
        return ""


def _cols(df: pd.DataFrame, requested) -> list[str]:
    """Resolve a column list, failing loudly on a name that is not there.

    A typo'd column silently dropped from a list is the same bug class as a
    target-column typo reported as 'no signal': the user acts on a result that
    was computed over different columns than they asked for.
    """
    if requested in (None, "", [], "*"):
        return list(df.columns)
    names = [requested] if isinstance(requested, str) else list(requested)
    # An aggregate's output under the name pandas' OTHER spelling would have
    # given it. Consulted only for a name that is not already a real column,
    # so a frame holding a literal `x_sum` always resolves to that column.
    alias = df.attrs.get(ALIAS_KEY) or {}
    names = [alias.get(c, c) if c not in df.columns else c for c in names]
    missing = [c for c in names if c not in df.columns]
    if missing:
        raise TransformError(f"column(s) {missing} are not in the frame; have {list(df.columns)}")
    return names


def _numeric_cols(df: pd.DataFrame, requested) -> list[str]:
    """The numeric columns among `requested`. Filters UNCONDITIONALLY.

    The filter used to apply only when the caller passed nothing — so naming a
    column explicitly, which the tool schema invites, skipped it. `scale` and
    `outliers` then coerced a text column and assigned the result: measured,
    `outliers` on a name column turned alice/bob/carol/dave into four nulls and
    reported `rows_affected: 0, rowsIn 4, rowsOut 4`. Four real values
    destroyed, every count identical, and the damage carried into the next op
    and into the written CSV.

    `astype` already counts coerced nulls and says so, with the comment "doing
    that silently is how a column of '1,234' becomes a column of nulls nobody
    notices". This is the same coercion with no counter, so the honest thing is
    not to perform it at all.
    """
    names = _cols(df, requested)
    numeric = [c for c in names if pd.api.types.is_numeric_dtype(df[c])]
    dropped = [c for c in names if c not in numeric]
    if dropped and requested not in (None, "", [], "*"):
        # Named and skipped is a different fact from "not selected", and the
        # caller asked for these by name — saying nothing is what made the
        # destruction invisible.
        logger.warning(
            "skipping non-numeric column(s) %s: this operation would coerce them "
            "and the coercion is not counted anywhere", dropped,
        )
    return numeric


#: Aggregations that produce a TOTAL — a quantity a group size divides into.
#: A `mean` is already a rate and a `max` is not a quantity of anything, so
#: neither has a denominator and neither is checked. Read off the aggregation
#: the caller asked for, so a new one added to pandas needs no edit here.
_TOTALLING_AGGS = frozenset({"sum", "count", "size", "nunique"})


def _unwrap_whole_frame(out, detail, whole_frame, rows_in):
    """Strip the internal one-group column and say what was actually measured.

    The label matters as much as the number. A reader handed `0.123217` with a
    column called `__labrynn_all_rows` beside it learns nothing about scope;
    `over_rows: 46` says the figure is over the forty-six rows that reached this
    step, which is exactly the question anyone checking a scalar asks first.
    """
    if not whole_frame:
        return out, detail
    out = out.drop(columns=[_WHOLE_FRAME_KEY], errors="ignore")
    detail = dict(detail)
    detail["by"] = []
    detail["scope"] = "whole frame"
    detail["over_rows"] = int(rows_in)
    detail["note"] = (
        (detail.get("note", "") + " ") if detail.get("note") else ""
    ) + (f"no grouping column was given, so this is one figure over all "
         f"{int(rows_in)} row(s) reaching this step -- not a per-group result.")
    return out, detail


def rate_disagreements(
    df: pd.DataFrame, out: pd.DataFrame, by: Sequence[str], agg: dict
) -> list[dict[str, Any]]:
    """Where ranking these groups by a total disagrees with ranking them by rate.

    MEASURED, DABstep task 49: a run that had 2,955 fraud in 29,760 NL
    transactions and 2,493 in 22,976 BE transactions answered NL, because NL
    has more fraud. BE has more fraud PER TRANSACTION, which is what was asked.
    Both numbers were in hand.

    Returns one entry per totalled column whose top group CHANGES when divided
    by the group size — and nothing at all otherwise. Equal-sized groups rank
    identically either way, so this is silent on them by construction: the
    disagreement is the trigger, which is why there is no threshold here to get
    wrong.
    """
    sizes = df.groupby(list(by), dropna=False, observed=True).size()
    if len(sizes) < 2 or sizes.nunique() <= 1:
        # One group, or all the same size: a denominator cannot reorder them.
        return []

    found: list[dict[str, Any]] = []
    for column, how in (agg or {}).items():
        if not isinstance(how, str) or how.strip().lower() not in _TOTALLING_AGGS:
            continue
        if column not in out.columns:
            continue
        totals = pd.to_numeric(out[column], errors="coerce")
        if totals.isna().all():
            continue
        keys = out[list(by)].astype(str).agg(" | ".join, axis=1)
        denominators = keys.map(
            {" | ".join(map(str, k if isinstance(k, tuple) else (k,))): v
             for k, v in sizes.items()}
        )
        denominators = pd.to_numeric(denominators, errors="coerce")
        if denominators.isna().any() or (denominators <= 0).any():
            continue
        rates = totals / denominators
        # A RATE THAT DOES NOT VARY COMPARES NOTHING.
        #
        # MEASURED: this fired on a column whose per-group total IS the group's
        # row count, so every rate was 1.0 and the "ranking" came out of
        # floating-point noise. Reporting that beside a real disagreement
        # teaches a reader to skip both.
        #
        # The test is relative, so it holds whatever the units are, and it is
        # decided by the values rather than by any column's name.
        spread = float(rates.max() - rates.min())
        scale = float(abs(rates.mean())) or 1.0
        if spread <= 1e-9 * max(scale, 1.0) or spread / scale < 1e-6:
            continue
        by_total, by_rate = int(totals.idxmax()), int(rates.idxmax())
        if by_total == by_rate:
            continue
        found.append({
            "column": column,
            "topByTotal": keys.iloc[by_total],
            "total": float(totals.iloc[by_total]),
            "totalGroupSize": int(denominators.iloc[by_total]),
            "topByRate": keys.iloc[by_rate],
            "rate": float(rates.iloc[by_rate]),
            "rateGroupSize": int(denominators.iloc[by_rate]),
            "note": (
                f"Ranking by {column!r} puts {keys.iloc[by_total]!r} first "
                f"({totals.iloc[by_total]:.4g} over {int(denominators.iloc[by_total])} rows). "
                f"Ranking by {column!r} PER ROW puts {keys.iloc[by_rate]!r} first "
                f"({rates.iloc[by_rate]:.4g} per row over "
                f"{int(denominators.iloc[by_rate])} rows). These groups are different "
                "sizes, so the total and the rate are different questions and they "
                "have different answers here. Say which one you are reporting."
            ),
        })
    return found


#: The internal column that makes "no grouping" a group of one. Named to be
#: unmistakable if it ever leaks into an output the user sees -- it is stripped
#: before returning, and the test suite asserts that.
_WHOLE_FRAME_KEY = "__labrynn_all_rows"

#: What that single group is called while it exists.
_WHOLE_FRAME_LABEL = "all rows"


class DataTransformer:
    """Applies one typed operation to a frame. One method per verb."""

    @staticmethod
    def select(df, op):
        cols = _cols(df, _need(op, "columns", "column names to keep"))
        return df[cols], f"kept {len(cols)} column(s)"

    @staticmethod
    def drop(df, op):
        cols = _cols(df, _need(op, "columns", "column names to drop"))
        return df.drop(columns=cols), f"dropped {cols}"

    @staticmethod
    def rename(df, op):
        mapping = _need_mapping(op, "map", "old->new column names")
        _cols(df, list(mapping))
        # `_cols` validates the KEYS. Nothing validated that the VALUES do not
        # collide, so {"a": "b"} on a frame with a and b produced columns
        # ["b", "b"] with columnsOut unchanged — so the count guard saw nothing
        # — and re-reading the output silently renamed one of them to "b.1".
        after = [mapping.get(c, c) for c in df.columns]
        clashed = sorted({c for c in after if after.count(c) > 1})
        if clashed:
            raise TransformError(
                f"renaming to {clashed} would give two columns the same name. One of them "
                "would be unreachable and re-reading the file would silently rename it. "
                "Drop or rename the other column first."
            )
        return df.rename(columns=mapping), f"renamed {mapping}"

    @staticmethod
    def filter(df, op):
        query = _need(op, "query", "a pandas query expression, e.g. amount > 0")
        out = df.query(_py_literals(query))
        note = f"query {query!r} kept {len(out)} of {len(df)} row(s)"
        return out, note + _unset_rows_dropped(df, out, query)

    @staticmethod
    def match_rules(df, op):
        """WHICH ROWS OF A RULES TABLE APPLY TO A CASE. The other missing op.

        Sixteen ops existed and every one of them treats a cell as a VALUE.
        None of them could read a cell as a CONSTRAINT -- and a rules table is
        a table of constraints, where a field left empty means the rule is not
        scoped by that field at all. That is the shape of every fee schedule,
        tax table, insurance eligibility matrix, shipping-rate card and feature
        flag there is, and it had no grounded path: the agent had to hand-roll
        the matching in `run_python`, whose output is its own word unless it
        replays.

        MEASURED, DABstep 1464 -- "the fee IDs that apply to account_type = R
        and aci = B". The rules file holds 1,000 rows, 720 of them with
        `account_type: []` and 112 with `aci: []`, and the file's own manual
        says at line 95 that an unset field "applies to all possible values of
        that field". The run returned 50 IDs against a true 416: exactly the
        rules naming R and B EXPLICITLY. Its logic was internally consistent
        and wrong in one place -- it read an empty constraint as excluding
        everything instead of excluding nothing -- and the 50 it found were a
        strict SUBSET of the truth, which is the hardest kind of wrong answer
        to notice. Matching with empty-means-unconstrained returns 416,
        identical to the expected set.

        THREE CELL SHAPES, and the distinction is the whole operation:

            empty      NaN, None, [], "", "[]"     the rule is not scoped by
                                                   this field: it MATCHES.
            list-like  ['R', 'D'] or "['R', 'D']"  matches if the value is in it.
            scalar     'R'                         matches if equal.

        A STRING THAT LOOKS LIKE A LIST IS ONE. A rules table arrives as JSON
        (real lists) or as CSV (the same lists, stringified by whatever wrote
        it), and an op that handled only the first would work on the file and
        fail on its own export.

        REPORTS WHAT WAS UNCONSTRAINED, per field, and that is not decoration:
        "416 matched, 366 of them because account_type was empty" is the figure
        that tells a reader whether this is a real selection or a near-total
        one, and it is exactly what the failing run could not see about itself.
        """
        # `_need_mapping`, NOT `op.get`. `selectors` is a free-form
        # column -> value map, and its own docstring records why that cannot
        # cross the wire as an object: a closed-object schema profile drops it,
        # so it travels as a list of {column, value} pairs and arrives here as
        # a dict either way. Reading it with `op.get` would have worked on a
        # provider that carries free-form maps and silently received {} on one
        # that does not -- and an empty selector set matches the WHOLE table,
        # so the failure would have been a confident answer of every rule.
        selectors = _need_mapping(
            op, "selectors",
            "the case to match, as column -> value; a rules table with no case "
            "to match against is just the table")
        missing = [c for c in selectors if c not in df.columns]
        if missing:
            raise TransformError(
                f"match_rules: no column(s) {missing} in this file. Its columns "
                f"are {list(df.columns)[:12]}."
            )

        keep = pd.Series(True, index=df.index)
        notes: list[str] = []
        for column, want in selectors.items():
            decided = df[column].map(lambda cell, w=want: _rule_cell_matches(cell, w))
            unconstrained = int(df[column].map(_rule_cell_is_open).sum())
            keep &= decided.astype(bool)
            notes.append(
                f"{column}={want!r} admitted by {int(decided.sum())} rule(s), "
                f"{unconstrained} of them unconstrained by {column}"
            )
        out = df[keep]
        # THE NEAR-TOTAL WARNING. A selection that keeps almost everything is
        # usually a selector no rule scopes on, and reporting that as a match is
        # how a whole table passes for a specific answer.
        share = (len(out) / len(df)) if len(df) else 0.0
        tail = ""
        if share >= 0.9 and len(df) > 10:
            tail = (f" -- {share:.0%} of the table, which usually means a selector "
                    "no rule actually scopes on")
        return out, (f"{len(out)} of {len(df)} rule(s) apply: "
                     + "; ".join(notes) + tail)

    @staticmethod
    def derive(df, op):
        """A NEW COLUMN FROM ARITHMETIC ON EXISTING ONES. The missing op.

        MEASURED, across nine alpha runs: `run_python` was 27% of every step
        taken and failed 21% of the time, and the largest single cause was that
        there was no grounded way to compute a RATE. Task 05A -- "which regions
        have the worst outbreak this period?" -- spent SEVEN consecutive
        `run_python` steps on `cases_reported / population * 100000`, one of
        them writing a subset of the file to disk with the stated reason "so
        built-in profiling and ranking tools can ground metrics". The agent was
        working around the harness. It then answered that population-adjusted
        rankings "could not be determined", because a figure a script prints is
        the model's word and does not ground.

        Fifteen ops existed -- select, drop, rename, filter, astype, dedupe,
        impute, encode, scale, outliers, pivot, resample, aggregate, sort, join
        -- and every one of them RESHAPES. None of them could divide one column
        by another. Rates, ratios, per-capita figures, differences and percent
        changes are the most common operations in data analysis and had no
        grounded path at all.

        `transform_data` is already a grounding tool, so a column derived here
        is admissible evidence the moment it exists, and `rank_signals` can then
        rank by it.

        AND DATES ARE NUMBERS HERE, in DAYS. "Arithmetic on existing columns"
        read as "numeric columns only" for as long as this op existed, and the
        second most common derivation in analysis — an interval between two
        dates: tenure, age, days-to-ship, time-to-churn — was therefore either
        refused outright (a date column parses as no number at all) or, after
        an `astype`, computed in whatever storage resolution pandas happened to
        be using. See `_as_days` for the measurement. A date column named in an
        expression is now read as float days and the note SAYS it was, so a
        difference of two dates is a number of days.

        NOT `eval`, and not `df.eval` either: the expression comes from a
        language model and this process holds the user's data and credentials.
        `_safe_arithmetic` walks a parsed AST and admits column names, numeric
        literals, the six operators in `_ARITH_OPS` — + - * / ** % — and
        unary abs/sqrt. Anything else is refused by name.
        """
        name = str(_need(op, "name", "the new column's name")).strip()
        expression = str(_need(op, "expression",
                               "arithmetic over existing columns, e.g. "
                               "cases_reported / population * 100000"))
        if not name:
            raise TransformError("derive: 'name' cannot be empty")
        out = df.copy()
        if name in out.columns:
            raise TransformError(
                f"derive: {name!r} already exists. Deriving over a column silently "
                "replaces the measured values with computed ones; rename or drop it first."
            )
        dated: list[str] = []
        series, used = _safe_arithmetic(out, expression, dated)

        # Division by zero yields inf, not an error, and an inf that reaches a
        # mean makes every downstream figure inf without saying so.
        infinite = int(np.isinf(series).sum()) if series.dtype.kind == "f" else 0
        if infinite:
            series = series.replace([np.inf, -np.inf], np.nan)
        out[name] = series

        nulls = int(series.isna().sum())
        note = f"{name} = {expression} over [{', '.join(used)}]"
        if dated:
            # SAID, because the unit is the answer. A date read as a number is a
            # count of something, and which something decides whether this
            # column is 15 or 1,336,215,272,727.
            note += f"; {', '.join(dated)} read as DAYS, so a difference of two is in days"
        if infinite:
            note += f"; {infinite} division-by-zero result(s) became null"
        if nulls - infinite:
            note += f"; {nulls - infinite} row(s) null because an input was null"
        finite = series.dropna()
        if len(finite):
            note += (f"; range {float(finite.min()):.4g} to {float(finite.max()):.4g}, "
                     f"n={len(finite)}")
        return out, note

    @staticmethod
    def astype(df, op):
        mapping = _need_mapping(op, "map", "column -> numeric|datetime|string|category|boolean")
        out = df.copy()
        notes = []
        for col, kind in mapping.items():
            _cols(out, [col])
            before_null = int(out[col].isna().sum())
            if kind == "numeric":
                out[col] = pd.to_numeric(out[col], errors="coerce")
            elif kind == "datetime":
                out[col] = pd.to_datetime(out[col], errors="coerce")
            elif kind in ("string", "text"):
                out[col] = out[col].astype("string")
            elif kind == "category":
                out[col] = out[col].astype("category")
            elif kind == "boolean":
                out[col] = out[col].astype("boolean")
            else:
                raise TransformError(f"astype: unknown kind {kind!r} for {col!r}")
            # Coercion turns unparseable values into NaN. Doing that silently is
            # how a column of "1,234" becomes a column of nulls nobody notices.
            new_null = int(out[col].isna().sum()) - before_null
            notes.append(f"{col}->{kind}" + (f" ({new_null} value(s) became null)" if new_null else ""))
        return out, "; ".join(notes)

    @staticmethod
    def dedupe(df, op):
        subset = _cols(df, op.get("subset")) if op.get("subset") else None
        out = df.drop_duplicates(subset=subset, keep=op.get("keep", "first"))
        return out, f"removed {len(df) - len(out)} duplicate row(s) on {subset or 'all columns'}"

    @staticmethod
    def impute(df, op):
        strategy = str(op.get("strategy") or "median")
        cols = _cols(df, op.get("columns"))
        out = df.copy()
        filled = {}
        if strategy == "drop":
            out = out.dropna(subset=cols)
            return out, f"dropped {len(df) - len(out)} row(s) with nulls in {cols}"
        for col in cols:
            n = int(out[col].isna().sum())
            if not n:
                continue
            if strategy in ("mean", "median"):
                series = pd.to_numeric(out[col], errors="coerce")
                value = series.mean() if strategy == "mean" else series.median()
                if pd.isna(value):
                    raise TransformError(f"impute {strategy}: {col!r} has no numeric values to average")
            elif strategy == "mode":
                modes = out[col].mode(dropna=True)
                if modes.empty:
                    raise TransformError(f"impute mode: {col!r} is entirely null")
                value = modes.iloc[0]
            elif strategy == "constant":
                if "value" not in op:
                    raise TransformError("impute constant requires 'value'")
                value = op["value"]
            else:
                raise TransformError(f"impute: unknown strategy {strategy!r}")
            out[col] = out[col].fillna(value)
            filled[col] = {"filled": n, "with": _jsonable(value)}
        return out, {"strategy": strategy, "filled": filled}

    @staticmethod
    def encode(df, op):
        cols = _cols(df, _need(op, "columns", "categorical columns to encode"))
        method = str(op.get("method") or "onehot")
        out = df.copy()
        if method == "onehot":
            widths = {c: int(out[c].nunique(dropna=True)) for c in cols}
            # One-hot on a high-cardinality column produces thousands of columns
            # and silently blows up every downstream fit. Refuse, do not truncate.
            wide = {c: w for c, w in widths.items() if w > int(op.get("max_cardinality", 50))}
            if wide:
                raise TransformError(
                    f"one-hot would add {sum(wide.values())} columns for {list(wide)}; "
                    "use method='ordinal' or raise max_cardinality deliberately"
                )
            out = pd.get_dummies(out, columns=cols, drop_first=bool(op.get("drop_first")), dtype=int)
            return out, {"method": "onehot", "cardinality": widths,
                         "columns_after": len(out.columns)}
        if method == "ordinal":
            mapping = {}
            for col in cols:
                levels = sorted(str(v) for v in out[col].dropna().unique())
                codes = {v: i for i, v in enumerate(levels)}
                out[col] = out[col].astype(str).map(codes).astype("Int64")
                mapping[col] = codes if len(codes) <= 25 else {"levels": len(codes)}
            return out, {"method": "ordinal", "mapping": mapping}
        raise TransformError(f"encode: unknown method {method!r}")

    @staticmethod
    def scale(df, op):
        cols = _numeric_cols(df, op.get("columns"))
        method = str(op.get("method") or "standard")
        out = df.copy()
        params = {}
        for col in cols:
            s = pd.to_numeric(out[col], errors="coerce")
            if method == "standard":
                mu, sd = float(s.mean()), float(s.std(ddof=0))
                if sd == 0:
                    raise TransformError(f"scale standard: {col!r} is constant (sd=0)")
                out[col] = (s - mu) / sd
                params[col] = {"mean": mu, "sd": sd}
            elif method == "minmax":
                lo, hi = float(s.min()), float(s.max())
                if hi == lo:
                    raise TransformError(f"scale minmax: {col!r} is constant")
                out[col] = (s - lo) / (hi - lo)
                params[col] = {"min": lo, "max": hi}
            elif method == "robust":
                med = float(s.median())
                iqr = float(s.quantile(0.75) - s.quantile(0.25))
                if iqr == 0:
                    raise TransformError(f"scale robust: {col!r} has a zero IQR")
                out[col] = (s - med) / iqr
                params[col] = {"median": med, "iqr": iqr}
            else:
                raise TransformError(f"scale: unknown method {method!r}")
        # The fitted constants are recorded, so a later file can be scaled the
        # same way instead of re-fitting to itself and shifting the units.
        return out, {"method": method, "params": params}

    @staticmethod
    def outliers(df, op):
        cols = _numeric_cols(df, op.get("columns"))
        method = str(op.get("method") or "iqr")
        action = str(op.get("action") or "flag")
        threshold = float(op.get("threshold", 3.0 if method == "zscore" else 1.5))
        out = df.copy()
        mask = pd.Series(False, index=out.index)
        bounds = {}
        for col in cols:
            s = pd.to_numeric(out[col], errors="coerce")
            if method == "iqr":
                q1, q3 = float(s.quantile(0.25)), float(s.quantile(0.75))
                iqr = q3 - q1
                lo, hi = q1 - threshold * iqr, q3 + threshold * iqr
            elif method == "zscore":
                mu, sd = float(s.mean()), float(s.std(ddof=0))
                lo, hi = mu - threshold * sd, mu + threshold * sd
            else:
                raise TransformError(f"outliers: unknown method {method!r}")
            bounds[col] = {"low": lo, "high": hi}
            hit = (s < lo) | (s > hi)
            mask = mask | hit.fillna(False)
            if action == "clip":
                out[col] = s.clip(lo, hi)
        n = int(mask.sum())
        if action == "remove":
            out = out[~mask]
        elif action == "flag":
            out["is_outlier"] = mask.astype(int)
        return out, {"method": method, "action": action, "threshold": threshold,
                     "rows_affected": n, "bounds": bounds}

    @staticmethod
    def join(df, op, base_dir: Path):
        right_name = str(_need(op, "right", "path to the right-hand file, relative to the dataset"))
        if Path(right_name).is_absolute() or ".." in Path(right_name).parts:
            raise TransformError(f"join right {right_name!r} must be relative to the dataset's directory")
        # BOTH SPELLINGS OF ONE PATH. `right` is documented relative to the
        # DATASET's directory, while `path` -- the argument beside it in the
        # same call, and every path every other tool in the loop takes -- is
        # relative to the WORKSPACE. So a model that wrote `data/x.csv` for
        # both got the main table read and the join told its file "does not
        # exist", while the file sat right there.
        #
        # MEASURED, FIELD_10: a 120b run spent its whole 18-step budget on
        # this. Two corrections, then six refusals, then the run ended partial
        # with no answer -- and the only thing wrong was which directory the
        # second argument was counted from. One notion, two conventions, is
        # this project's dominant defect class.
        #
        # CONTAINMENT IS UNCHANGED: the duplicate leading segment is dropped
        # only when it names the dataset's own directory, so the resolved file
        # still has to sit under `base_dir` and the check below still decides.
        candidates = [right_name]
        parts = Path(right_name).parts
        if len(parts) > 1 and parts[0] == base_dir.name:
            candidates.append(str(Path(*parts[1:])))

        right_path = None
        tried: list[str] = []
        for candidate in candidates:
            attempt = (base_dir / candidate).resolve()
            try:
                attempt.relative_to(base_dir.resolve())
            except ValueError:
                raise TransformError(
                    f"join right {right_name!r} escapes the dataset's directory")
            tried.append(str(attempt))
            if attempt.exists():
                right_path = attempt
                break

        if right_path is None:
            # THE MESSAGE NAMES WHERE IT LOOKED. "does not exist" is true and
            # useless: the model cannot tell a missing file from a path counted
            # from somewhere it did not expect, so it re-sends the same call.
            raise TransformError(
                f"join right {right_name!r} does not exist. Looked in: "
                + "; ".join(tried)
                + f". `right` is relative to the dataset's own directory "
                  f"({base_dir.name}/), so name the file as it sits beside the "
                  f"dataset -- not as a workspace path.")
        right = _read_any(right_path)
        on = _cols(df, _need(op, "on", "join key column(s)"))
        _cols(right, on)
        how = str(op.get("how") or "left")
        if how not in _JOIN_HOWS:
            raise TransformError(f"join: how must be one of {_JOIN_HOWS}")
        # The key MUST be unique on the right. A left join on a non-unique key
        # multiplies rows, and the fan-out is invisible in the result — you just
        # get a bigger, wrong frame that every downstream statistic is computed
        # over. Refuse rather than produce it.
        if right.duplicated(subset=on).any():
            dupes = int(right.duplicated(subset=on).sum())
            raise TransformError(
                f"join key {on} is not unique in {right_name!r} ({dupes} duplicate row(s)); "
                "a join on a non-unique key multiplies rows. Aggregate the right side first, "
                "or name a key that identifies its rows."
            )
        out = df.merge(right, on=on, how=how, suffixes=("", f"__{right_path.stem}"))
        return out, {"right": right_name, "on": on, "how": how, "right_rows": len(right)}

    @staticmethod
    def pivot(df, op):
        index = _cols(df, _need(op, "index", "row key column(s)"))
        columns = _cols(df, _need(op, "columns", "the column whose values become columns"))
        values = _cols(df, _need(op, "values", "the column(s) to aggregate"))
        aggfunc = str(op.get("aggfunc") or "mean")
        out = pd.pivot_table(df, index=index, columns=columns, values=values,
                             aggfunc=aggfunc, observed=True)
        out.columns = ["_".join(str(p) for p in c) if isinstance(c, tuple) else str(c)
                       for c in out.columns]
        out = out.reset_index()
        return out, {"index": index, "columns": columns, "values": values, "aggfunc": aggfunc}

    @staticmethod
    def resample(df, op):
        on = _cols(df, _need(op, "on", "the datetime column"))[0]
        freq = str(_need(op, "freq", "a pandas offset alias such as D, W, ME"))
        agg = str(op.get("agg") or "mean")
        out = df.copy()
        out[on] = pd.to_datetime(out[on], errors="coerce")
        bad = int(out[on].isna().sum())
        out = out.dropna(subset=[on])
        if out.empty:
            raise TransformError(f"resample: no parseable datetimes in {on!r}")
        numeric = [c for c in out.columns if c != on and pd.api.types.is_numeric_dtype(out[c])]
        grouped = out.set_index(on).resample(freq)
        out = (grouped.size().rename("row_count").to_frame()
               if agg == "count" else grouped[numeric].agg(agg))
        out = out.reset_index()
        return out, {"on": on, "freq": freq, "agg": agg, "unparseable_dropped": bad}

    @staticmethod
    def aggregate(df, op):
        """Group and summarise. `weights` makes every `mean` a WEIGHTED mean.

        MEASURED. Survey files carry a design weight — `survey_wave.csv` has a
        `weight` column — and an unweighted mean over them is not an estimate of
        the population, it is an estimate of the respondents. Nothing in the
        engine supported weights, so both survey tasks computed them in
        `run_python`, whose output cannot be cited: the one number the whole
        analysis rests on arrived ungroundable.

        Expressible before this as derive -> aggregate -> derive (multiply,
        sum both, divide), which is three ops and two intermediate columns for
        the most common operation in survey work — and every one of those steps
        is a place to get it subtly wrong. One argument does it correctly,
        including the part that is easy to miss: a row with a null weight
        contributes to neither the numerator nor the denominator.
        """
        # NO `by` MEANS THE WHOLE FRAME, which is how a single computed number
        # gets grounded. See the module note: without this the only way to
        # measure "the average fee over these rows" was to invent a constant
        # column by hand, and a run that could not think of that trick had no
        # grounded route to a scalar at all.
        raw_by = op.get("by")
        whole_frame = not raw_by
        if whole_frame:
            # Copied, because adding a column to the caller's frame would leave
            # `__labrynn_all_rows` in whatever that caller does next.
            df = df.copy()
            df[_WHOLE_FRAME_KEY] = _WHOLE_FRAME_LABEL
            by = [_WHOLE_FRAME_KEY]
        else:
            by = _cols(df, raw_by)
        agg = _need_mapping(op, "agg", "column -> aggregation, e.g. amount: sum")

        # COUNTING ROWS HAD NO SPELLING, and the frame is the wrong place to
        # look for one: a row count belongs to no column.
        #
        # MEASURED, DABstep task 5 ("which issuing country has the most
        # transactions"). The model asked for `agg: {count: count}` -- naming
        # the OUTPUT column, which is what the word means everywhere else --
        # and got "column 'count' is not in the frame" twice in a row. It
        # burned two of six steps, then worked around it with
        # `{psp_reference: count}`, which is right only while that column has
        # no nulls and produces a column named `psp_reference` holding a count.
        #
        # So: a key that is NOT a column, whose aggregation is count/size, is a
        # request to count rows under that name. The guard is the "not a
        # column" half -- a real column named `count` still aggregates itself,
        # and nothing that used to work changes. It is recorded in `detail` so
        # the reading is stated rather than silently assumed.
        row_counts = {
            name: how for name, how in agg.items()
            if name not in df.columns
            and str(how).lower() in ("count", "size", "n", "rows")
        }
        agg = {k: v for k, v in agg.items() if k not in row_counts}
        if not agg and not row_counts:
            raise TransformError(
                "agg is empty; give at least one column -> aggregation, or a "
                "name -> count to count rows")
        _cols(df, list(agg))
        weights = op.get("weights")
        if not weights:
            grouped = df.groupby(by, dropna=False, observed=True)
            out = (grouped.agg(agg).reset_index() if agg
                   else grouped.size().reset_index(name="__labrynn_rows"))
            # `size()` counts ROWS; `count` on a column counts NON-NULLS, and
            # the two differ by exactly the nulls. The row count is the one
            # asked for here, so it is the one computed -- attaching a column
            # `count` would have quietly answered the other question.
            if row_counts:
                sizes = grouped.size()
                for name in row_counts:
                    if agg:
                        out[name] = out[by].merge(
                            sizes.rename(name).reset_index(), on=by, how="left"
                        )[name].values
                    else:
                        out[name] = out.pop("__labrynn_rows")
            detail: dict[str, Any] = {"by": by, "agg": agg}
            if row_counts:
                detail["row_counts"] = {
                    name: "rows per group (size), not non-nulls of a column"
                    for name in row_counts
                }
            # A total and a rate are different questions whenever the groups are
            # different sizes, and they have different answers more often than
            # anyone expects. Reported, never resolved: see `rate_disagreements`.
            #
            # Skipped for the whole frame: with one group there is no ranking to
            # disagree about, and running it would compare a list against itself.
            if not whole_frame:
                disagreements = rate_disagreements(df, out, by, agg)
                if disagreements:
                    detail["rate_disagreements"] = disagreements
            return _unwrap_whole_frame(out, detail, whole_frame, len(df))

        _cols(df, [weights])
        w = pd.to_numeric(df[weights], errors="coerce")
        if w.isna().all():
            raise TransformError(
                f"aggregate: {weights!r} holds no numeric values, so it cannot weight anything."
            )
        if (w < 0).any():
            raise TransformError(
                f"aggregate: {weights!r} contains negative values; a design weight is a "
                "count of people a respondent stands for and cannot be negative."
            )
        work = df.copy()
        work["__w"] = w

        weighted = [c for c, how in agg.items() if str(how).lower() == "mean"]
        plain = {c: how for c, how in agg.items() if str(how).lower() != "mean"}
        frames = []
        if plain:
            frames.append(work.groupby(by, dropna=False, observed=True).agg(plain))
        for col in weighted:
            values = pd.to_numeric(work[col], errors="coerce")
            # A row missing EITHER the value or the weight is out of both sums.
            usable = values.notna() & work["__w"].notna()
            tmp = work.loc[usable, by + ["__w"]].copy()
            tmp["__num"] = values[usable] * work.loc[usable, "__w"]
            grouped = tmp.groupby(by, dropna=False, observed=True)[["__num", "__w"]].sum()
            frames.append((grouped["__num"] / grouped["__w"]).rename(col).to_frame())

        out = pd.concat(frames, axis=1).reset_index() if frames else work[by].drop_duplicates()
        # `effective_n` — Kish's, so a reader can see how much the weighting
        # cost in precision. A weighted mean over 900 respondents with an
        # effective n of 300 has the standard error of 300, and reporting the
        # 900 beside it is the overconfidence weighting is supposed to remove.
        counts = work.groupby(by, dropna=False, observed=True)["__w"].agg(
            n="size", sum_w="sum", sum_w2=lambda s: float((s.astype(float) ** 2).sum()))
        eff = (counts["sum_w"] ** 2 / counts["sum_w2"]).replace([np.inf, -np.inf], np.nan)
        out = out.merge(
            pd.DataFrame({"n": counts["n"], "effective_n": eff.round(1)}).reset_index(),
            on=by, how="left")
        return _unwrap_whole_frame(
            out,
            {"by": by, "agg": agg, "weights": weights,
             "weighted_columns": weighted,
             "note": f"mean(s) weighted by {weights!r}; `effective_n` is Kish's "
                     "and is the n that governs precision, not `n`"},
            whole_frame, len(df))

    @staticmethod
    def sort(df, op):
        by = _cols(df, _need(op, "by", "column(s) to sort on"))
        asc = op.get("ascending", True)
        return df.sort_values(by=by, ascending=asc).reset_index(drop=True), {"by": by, "ascending": asc}


#: name -> verb. `join` is dispatched separately: it is the only op that needs
#: the dataset's directory, to resolve its right-hand file inside the project.

#: What an EMPTY constraint looks like across the shapes a rules table arrives
#: in. The bracket forms are here because a JSON list survives a trip through
#: CSV as its own repr, so a rules file exported once has string cells where
#: the original had lists.
_OPEN_CELL = ("", "[]", "{}", "()", "none", "null", "nan", "na", "-")


def _rule_cell_is_open(cell: Any) -> bool:
    """Is this constraint UNSET, meaning the rule is not scoped by this field?

    The one semantic decision `match_rules` rests on, written once so the
    matcher and the count it reports cannot come to disagree about it.
    """
    if cell is None:
        return True
    if isinstance(cell, (list, tuple, set, dict)):
        return len(cell) == 0
    try:
        if pd.isna(cell):
            return True
    except (TypeError, ValueError):
        pass
    return str(cell).strip().lower() in _OPEN_CELL


def _rule_cell_matches(cell: Any, want: Any) -> bool:
    """Does this constraint admit `want`? An unset constraint admits anything."""
    if _rule_cell_is_open(cell):
        return True
    if isinstance(cell, (list, tuple, set)):
        return any(str(x).strip() == str(want).strip() for x in cell)
    text = str(cell).strip()
    # A STRINGIFIED LIST IS A LIST. "['R', 'D']" is what a JSON rules file looks
    # like after one round trip through CSV, and reading it as a scalar makes
    # every list-valued rule unmatchable.
    if text[:1] in ("[", "(") and text[-1:] in ("]", ")"):
        try:
            parsed = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            parsed = None
        if isinstance(parsed, (list, tuple, set)):
            return any(str(x).strip() == str(want).strip() for x in parsed)
        # Unparseable: membership on the raw text rather than claiming no
        # match, because the alternative silently drops a rule that plainly
        # mentions the value.
        return str(want).strip() in text
    return text == str(want).strip()


_OPS = {
    name: getattr(DataTransformer, name)
    for name in ("select", "drop", "rename", "filter", "astype", "dedupe", "impute",
                 "encode", "scale", "outliers", "pivot", "resample", "aggregate", "sort",
                 "derive", "match_rules")
}

OP_NAMES = tuple(sorted(list(_OPS) + ["join"]))


# ---------------------------------------------------------------------------
# The ops, as pandas anyone can run.
#
# A run that transformed its data through this engine can say WHAT it did --
# the op log records it -- but not hand anyone code that does it. That matters
# wherever the result has to leave the engine: a reproduction script, an export,
# a reviewer who wants to check a filter rather than take its word for it.
#
# EVERY EMITTER IS A MIRROR OF THE OP DIRECTLY ABOVE IT and is written to be
# read beside it. What is NOT emitted is as deliberate as what is: an op whose
# pandas equivalent is only approximately right would produce code that runs,
# looks correct, and reproduces a different frame -- strictly worse than a line
# saying the step could not be exported. So the unsupported ones are NAMED.
#
# `test_every_op_is_either_emitted_or_named` asserts these two sets cover
# `OP_NAMES` exactly, so an op added tomorrow fails that test rather than
# silently vanishing from every script this produces.
# ---------------------------------------------------------------------------

def _emit_cols(requested) -> str:
    """`_cols`'s resolution, as a source EXPRESSION.

    `_cols` reads a BARE STRING as one column name and `"*"` as every column.
    `list()` of a string is one entry per CHARACTER, so an emitter that took
    that shortcut wrote `df[['r','e','g','i','o','n']]` for a `select` on
    `region` that had just SUCCEEDED -- the op ran, the exported code raises
    KeyError. Same shortcut, same bug, in select/drop/sort/dedupe.
    """
    if requested == "*":
        return "list(df.columns)"
    names = [requested] if isinstance(requested, str) else list(requested)
    return repr(names)


class _ColumnRef(ast.NodeTransformer):
    """`amount` -> `_n['amount']`, so emitted arithmetic reads the COERCED frame."""

    def visit_Name(self, node):  # noqa: N802 - ast's own spelling
        return ast.copy_location(
            ast.Subscript(value=ast.Name(id="_n", ctx=ast.Load()),
                          slice=ast.Constant(node.id), ctx=ast.Load()),
            node,
        )


#: Node types `_safe_arithmetic` admits, minus the operators -- those are
#: `_ARITH_OPS`, shared so the two cannot disagree about what is arithmetic.
_EMIT_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.UAdd, ast.USub,
               ast.Constant, ast.Name, ast.Load)


def _emit_expression(expression: str) -> tuple[str, list[str]]:
    """`_safe_arithmetic` as source: the per-column coercion, then the arithmetic.

    NOT `df.eval`, and the difference is not stylistic. `_safe_arithmetic`
    reads every column through `pd.to_numeric(..., errors='coerce')`; `.eval`
    coerces nothing. MEASURED on object columns holding digits --
    a=['10','20','30'], pop=['2','5','0'], `a + pop` -- the op returns
    [12, 25, 30] int64 and `.eval` returns ['102','205','300'] strings. It
    runs, it looks right, and every number is wrong. Nullable Int64 diverges
    the same way (op Float64, `.eval` object).

    Refuses anything outside the op's own allow-list rather than unparsing it,
    so an expression this cannot mirror exactly becomes a NAMED gap instead of
    exported code that means something else.
    """
    tree = ast.parse(expression.strip(), mode="eval")
    used: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used.append(node.id)
        elif isinstance(node, ast.BinOp):
            if type(node.op) not in _ARITH_OPS:
                raise TransformError(
                    f"{type(node.op).__name__} is not one of + - * / ** %")
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise TransformError(f"{node.value!r} is not a number")
        elif not isinstance(node, (*_EMIT_NODES, *_ARITH_OPS)):
            raise TransformError(
                f"{type(node).__name__} is not allowed in a derive expression")
    if not used:
        raise TransformError(f"{expression!r} names no column")
    return ast.unparse(_ColumnRef().visit(tree)), list(dict.fromkeys(used))


def _emit_select(op) -> str:
    return f"df = df[{_emit_cols(_need(op, 'columns', 'column names to keep'))}]"


def _emit_drop(op) -> str:
    return f"df = df.drop(columns={_emit_cols(_need(op, 'columns', 'column names to drop'))})"


def _emit_rename(op) -> str:
    return f"df = df.rename(columns={dict(_need_mapping(op, 'map', 'old->new'))!r})"


def _emit_filter(op) -> str:
    # `_py_literals` is what the op itself runs, so a JSON `true` becomes the
    # same `True` here as it does there rather than a query that fails.
    return f"df = df.query({_py_literals(str(_need(op, 'query', 'a query')))!r})"


def _emit_dedupe(op) -> str:
    subset = _emit_cols(op["subset"]) if op.get("subset") else "None"
    # `keep` is passed to pandas BY VALUE by the op, and `False` is one of the
    # three values pandas accepts. `str()` of it is 'False', which is not.
    return (f"df = df.drop_duplicates(subset={subset}, "
            f"keep={op.get('keep', 'first')!r})")


def _emit_sort(op) -> str:
    return (f"df = df.sort_values(by={_emit_cols(_need(op, 'by', 'column(s)'))}, "
            f"ascending={op.get('ascending', True)!r}).reset_index(drop=True)")


def _emit_derive(op) -> str:
    name = str(_need(op, "name", "the new column's name")).strip()
    expression = str(_need(op, "expression", "arithmetic over existing columns"))
    # `replace([inf, -inf], nan)` mirrors the op's own handling -- without it a
    # division by zero reaches a mean as inf and takes every downstream figure
    # with it, silently.
    #
    # THE REPLACEMENT IS A FLOAT nan, NOT None. MEASURED: `None` makes pandas
    # cast the whole column to OBJECT, and an object column of numbers is read
    # by statsmodels as CATEGORICAL -- the same `smf.ols` on the op's frame and
    # on this frame reported different intercepts (0.1 vs 1.0), and at 300 rows
    # raised "endog has evaluated to an array with multiple columns". The two
    # frames print identically and write identical CSVs. That is exactly the
    # failure this emitter split exists to prevent: code that runs, looks
    # right, and rebuilds a different frame.
    # AND THE DATE READING IS MIRRORED TOO, in full, because a mirror that
    # drops a coercion is the thing this split exists to prevent: the op reads
    # a date column as DAYS (`_as_days`) and `pd.to_numeric` alone reads the
    # same column as a count of microseconds since the epoch. Both scripts run,
    # both look right, and their columns differ by eleven orders of magnitude.
    # Written out rather than imported because exported code has to stand on
    # pandas alone.
    arithmetic, used = _emit_expression(expression)
    return (f"_num = lambda s: pd.to_numeric(s, errors='coerce')\n"
            f"_days = lambda s: (pd.to_datetime(s, errors='coerce', utc=True) "
            f"- pd.Timestamp('1970-01-01', tz='UTC')) / pd.Timedelta(days=1)\n"
            f"_n = df[{used!r}].apply(lambda s: _days(s) if "
            f"pd.api.types.is_datetime64_any_dtype(s) or _num(s).isna().all() "
            f"else _num(s))\n"
            f"df[{name!r}] = ({arithmetic}).replace("
            f"[float('inf'), float('-inf')], float('nan'))")


#: op name -> a function returning the pandas that reproduces it.
_EMITTERS = {
    "select": _emit_select,
    "drop": _emit_drop,
    "rename": _emit_rename,
    "filter": _emit_filter,
    "dedupe": _emit_dedupe,
    "sort": _emit_sort,
    "derive": _emit_derive,
}

#: Ops deliberately NOT emitted, each with the reason a mirror would be wrong.
#: This is not a backlog -- it is the list of places where "we could not export
#: this step" is the honest output.
UNEMITTED_OPS = {
    "astype": "its per-column coercions record how many values became null, "
              "which a plain .astype() does not reproduce",
    "impute": "the fill VALUES are measured from the data at run time, so "
              "re-running the strategy on a different frame fills differently",
    "encode": "one-hot column names depend on the categories present, and it "
              "refuses high-cardinality columns rather than widening",
    "scale": "the centre and spread are fitted parameters; re-fitting them "
             "elsewhere is a different transform with the same name",
    "outliers": "its bounds are fitted, and flag/remove/clip are three "
                "different frames",
    "pivot": "its column flattening is this engine's convention, not pandas'",
    "resample": "it coerces and drops unparseable dates first, and that drop "
                "is part of the result",
    "aggregate": "weighted means, row_counts and multi-stage rollups have no "
                 "single-expression equivalent",
    "match_rules": "reading a blank cell as an UNSET constraint is this "
                   "engine's semantics and has no pandas equivalent at all",
    "join": "its right-hand side is a file resolved inside the project, which "
            "a standalone script has no way to locate",
}


def pandas_for(operations: Iterable[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """An op log as runnable pandas, plus what could not be expressed.

    Returns ``(lines, gaps)``. Every op is in exactly one of them -- an op that
    produced neither would be a step that vanished from the script without
    anyone being told, which is the whole failure this is written to avoid.
    """
    lines: list[str] = []
    gaps: list[str] = []
    for step in operations or []:
        # AN OP THAT IS NOT AN OBJECT IS REPORTED, NOT RAISED.
        #
        # MEASURED across a 62-run benchmark: an `ops` value that had been
        # through a log arrived as the STRING "[{'op': 'filter', ...}]",
        # `list()` of it gave one entry per CHARACTER, and `'['.get` raised
        # AttributeError out of `analysis_spec.from_steps` -- which
        # `artifact_engine` calls on EVERY finished run. It cost 4 of the 12
        # BLADE datasets and 773,000 tokens, and it is a plain crash, not a
        # model defect.
        #
        # This guard was added once and lost to a concurrent edit of this file.
        # The contract is that every op lands in `lines` or `gaps`; raising
        # satisfies neither, and a spec builder runs AFTER the work is done --
        # it is the last thing in the system that should be able to fail a run.
        if not isinstance(step, dict):
            gaps.append(
                f"an operation arrived as {type(step).__name__}, not an object, "
                "so it is not in the code"
            )
            continue
        name = str(step.get("op") or "").strip()
        # NOT named `emit`: that is the streaming vocabulary, and
        # `test_stream_contract` scans for calls of that name to keep every SSE
        # event name literal. A local here reads to that scan as a sixth
        # dynamic emitter and fails a guard that is doing its job.
        write = _EMITTERS.get(name)
        if write is None:
            gaps.append(
                f"the '{name}' step is not in the code: "
                + UNEMITTED_OPS.get(name, "no emitter and not a known op")
            )
            continue
        try:
            lines.append(write(step))
        except Exception as exc:
            gaps.append(f"the '{name}' step could not be written out: {exc}")
    return lines, gaps

#: Ops whose output rows STAND FOR their input rows rather than being a
#: selection of them. Every input row is folded into some output row, so the
#: population the result describes is still the whole file.
#:
#: This is the distinction "was this measured over every candidate" actually
#: turns on, and it is a property of the VERB, not of the row count. The first
#: version of that check compared row counts (`rowsAfter < rowsBefore`) and
#: refused three honest pipelines outright: `[aggregate by merchant, day;
#: aggregate by merchant]` — the standard two-stage roll-up, which drops
#: nothing and keeps every merchant — plus `dedupe`, plus every `pivot` and
#: `resample`. It also passed a filter whose rows an outer join put back, since
#: the arithmetic came out even. A roll-up is not a subset and a restored row
#: count is not a population.
#:
#: `dedupe` is here because a duplicated export is a defect in the FILE, not a
#: population: the distinct records are what the file was trying to say, and
#: every candidate survives the collapse. `outliers` is deliberately NOT here
#: even though it is cleaning — `action: "remove"` cuts exactly the extreme
#: values a superlative is about.
ROLLUP_OPS = frozenset({"aggregate", "pivot", "resample", "dedupe"})


def selecting_ops(operations: Iterable[dict[str, Any]]) -> list[str]:
    """The ops in a `transform_dataset` log that SELECTED rows away.

    Reads the log `transform_dataset` already returns, so nothing is re-read to
    learn it. Order-independent by construction: a filter is a selection
    wherever in the pipeline it sits, which is what stops "move the filter after
    the aggregate" from being a way around a scope check.
    """
    return [
        str(step.get("op") or "")
        for step in operations or []
        if str(step.get("op") or "") not in ROLLUP_OPS
        and int(step.get("rowsAfter") or 0) < int(step.get("rowsBefore") or 0)
    ]


#: How an op DEMANDS an argument, as a source pattern. Both derivations below
#: read the implementations through this, because they were separate copies of
#: the same regex and adding `_need_mapping` to one of them silently dropped
#: `map` out of the argument vocabulary -- which is precisely the dropped-key
#: defect `_op_argument_names` exists to prevent, committed by its own parser.
_NEED_CALL = r"""_need(?:_mapping)?\(\s*op\s*,\s*["'](\w+)["']"""


def _op_argument_names() -> tuple[str, ...]:
    """Every key the op implementations actually read, read OFF them.

    THE DEFECT THIS PREVENTS, measured. `ACTION_SCHEMA` declares the shape of an
    op entry, and a validating provider DROPS any key that shape does not
    declare -- silently, so the model believes it sent the argument. The first
    version of that schema was hand-listed and carried 7 of these 23.

    `sort` was one of the 16 missing. It has always supported `ascending`, so
    the model asked for a descending sort, the key never arrived, the rows came
    back ascending, and it tried again -- six `transform_data` calls in one run,
    ending with the agent deriving a NEGATIVE column to reverse the order by
    hand. `aggregate`, `join`, `pivot`, `resample`, `astype` and `dedupe` were
    all broken in exactly the same way at the same time.

    Parsed from the source rather than listed beside it, because a list beside
    it is what drifted. An op that gains an argument gains it here the same day,
    and `test_derive_op` fails if the schema has not declared it.
    """
    import inspect
    import re

    src = inspect.getsource(DataTransformer)
    found = re.findall(
        _NEED_CALL + r"""|op\.get\(\s*["'](\w+)["']""", src)
    return tuple(sorted({a or b for a, b in found}))


OP_ARGUMENT_NAMES = _op_argument_names()


def _op_signatures() -> dict[str, dict[str, tuple[str, ...]]]:
    """Per op: which arguments it REQUIRES and which it merely reads.

    `_need(op, "x")` raises without `x`; `op.get("x")` has a default. That
    distinction is already written into every implementation, so it is read off
    them rather than restated -- the schema and the code cannot then disagree
    about what `aggregate` needs.

    THE DEFECT. The ops schema required only `op`, so `{"op": "aggregate"}` was
    a VALID entry the provider was happy to emit, and the harness refused it a
    step later with "'aggregate' requires 'agg'". Measured across one batch:
    that refusal, and its twin for `by`, appear in two of the five runs that
    failed to complete -- 09B spent 39 steps and 18 `transform_data` calls
    largely on this. The tool-level fix for the same defect is
    `agent_loop.REQUIRED_ARGS`; this is it one level down, inside the op list.
    """
    import inspect
    import re

    out: dict[str, dict[str, tuple[str, ...]]] = {}
    for name in OP_NAMES:
        fn = getattr(DataTransformer, name, None)
        if fn is None:
            continue
        try:
            src = inspect.getsource(fn)
        except (OSError, TypeError):
            continue
        required = tuple(sorted(set(
            re.findall(_NEED_CALL, src))))
        optional = tuple(sorted(set(
            re.findall(r"""op\.get\(\s*["'](\w+)["']""", src)) - set(required)))
        out[name] = {"required": required, "optional": optional}
    return out


OP_SIGNATURES = _op_signatures()


def _jsonable(value: Any) -> Any:
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _read_any(path: Path) -> pd.DataFrame:
    ext = path.suffix.lower()
    if ext == ".parquet":
        return pd.read_parquet(path)
    if ext in (".json", ".jsonl"):
        return pd.read_json(path, lines=(ext == ".jsonl"))
    return read_csv(path)


def sha256_file(path: Path | str, chunk: int = 1 << 20, length: int = 16) -> str:
    """Content hash, shortened for cache keys unless a full digest is requested.

    Recorded on every pipeline run: "the same data" and "a file that changed
    underneath us" are otherwise indistinguishable after the fact.
    """
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()[:length]


#: How many result rows travel back WITH the transformation record.
#:
#: MEASURED. An `aggregate` with no `by` computes exactly one figure over every
#: row that reached it — the grounded route from "the answer is a quantity I
#: have to compute" to a quantity that can be quoted — and the record described
#: that computation in full while omitting the number it produced: 0.62 sat in
#: the written CSV and nowhere in what the caller got back. So the only way to
#: read a figure the harness had just measured was to spend a second step
#: opening the file, and a run that did not think of that had computed its
#: answer and could not see it. DABstep 1273 never found the route at all.
#:
#: The tool that measured the figure is the one that has to say it. Deliberately
#: small: this answers "what did that come to", it is not a replacement for
#: `inspect_rows`, which is how a table of any size is read back.
RESULT_PREVIEW_ROWS = 20

#: And the rows are dropped WHOLE rather than truncated if they are wide. A cell
#: cut in half is a figure that reads as a different figure, which is worse than
#: no figure at all.
#:
#: MEASURED AGAINST THE WIRE FORM, not the compact one, and that distinction is
#: the whole reason for the number. This budget was first enforced on
#: `json.dumps(rows)` while every caller serialises the record with `indent=2`
#: — pretty-printing costs per KEY, so the expansion runs from about 1.1x on
#: long float values to nearly 1.9x on short ones, and a gate measuring the
#: compact form has no idea which it is admitting. It admitted previews whose
#: wire body overran the parent loop's 6,000-character observation ceiling, and
#: truncation cuts from the END: `readBackAs` and `note`, the path back to the
#: file, both live there. A run that cannot name the file it just wrote guesses,
#: which is the failure that broke three of eight runs in one batch and is why
#: `readBackAs` exists at all.
#:
#: The number is what fits under the SMALLEST ceiling in the product — the
#: subagent's 4,000 — with room for the rest of the head. Verified by sweeping
#: 500 (rows x columns) shapes: 56 carry a preview, the largest head that
#: results is 2,519 characters, and none exceeds either ceiling. Stated here
#: rather than imported from the loop because the transform engine must not
#: depend on its callers; if a caller's ceiling drops below 4,000 this is the
#: constant that moves.
#:
#: The ordering half of the fix is in the caller — `agent_loop`'s transform_data
#: branch puts the head keys first — because `readBackAs` and `note` do not
#: exist until it adds them.
RESULT_PREVIEW_CHARS = 2000

#: What the callers actually do to this record, so the guard above measures the
#: same bytes they will. Kept beside the budget: two ways of serialising one
#: record is how a budget comes to be enforced against a string nobody sends.
_WIRE_FORM = dict(indent=2, default=str)

#: Said, not silently omitted. A block the model was never told how to read is
#: furniture; an ABSENCE it was never told about is worse, because the obvious
#: reading of "no result key" is "the tool measured nothing".
#:
#: AND THE ROUTE HAS TO CARRY THE ANSWER, or naming it is worse than silence.
#: This sentence said only "read them back", and a selection of a few hundred
#: keys came back fifty at a time however the read was asked for — the one
#: answer shape that no aggregate can stand in for, sent down a route that
#: could not carry it. `inspect_rows` prices an explicit `limit` in characters
#: rather than rows, so the two arguments that make it fit are named here, at
#: the moment the result is too big to inline.
_READ_BACK = ("; read them back with inspect_rows, narrowing `columns` to the key you "
              "need and raising `limit` when the answer is the list itself.")


def _result_preview(df: pd.DataFrame) -> dict[str, Any]:
    """The output rows themselves, when there are few enough to simply show.

    `to_json` rather than `to_dict`: pandas renders numpy scalars, NaT and NaN
    as real JSON, so what comes back survives serialisation by any caller
    instead of arriving as `"0.62"` through somebody's `default=str`.

    Either `result` or `resultNote` always comes back, never neither: both
    branches that decline to show the rows say so and say where the rows are.
    """
    if len(df) > RESULT_PREVIEW_ROWS:
        return {"resultNote": (
            f"{len(df)} result rows — more than the {RESULT_PREVIEW_ROWS} this record "
            f"carries inline{_READ_BACK}"
        )}
    try:
        rows = json.loads(df.to_json(orient="records", date_format="iso"))
    except Exception:  # pragma: no cover - unserialisable cell contents
        return {"resultNote": f"The result rows did not serialise{_READ_BACK}"}
    if len(json.dumps(rows, **_WIRE_FORM)) > RESULT_PREVIEW_CHARS:
        return {"resultNote": (
            f"The {len(df)} result row(s) are too wide to include here{_READ_BACK}"
        )}
    return {"result": rows}


def sensitivity(dataset_path: str, ops: list[dict[str, Any]]) -> dict[str, Any]:
    """RE-RUN the op list under the defensible alternative, and report the delta.

    THE EXPERIMENT LABRYNN OWES ITS OWN ANSWER.
    `reproduce.fragility` already asks exactly this question -- "does the
    verdict survive a defensible change to an arbitrary choice?" -- and its
    docstring was written from this failure: a reproduction that reported 324
    against a claimed 330 "differed from the paper by ONE cleaning decision
    nobody wrote down... Both policies are defensible. Only one reproduces the
    paper. A reproduction that does not say which it chose has not reproduced
    anything -- it has picked a number."

    But that machinery is gated behind the paper-reproduction protocol, so an
    ORDINARY analytical answer never got it. A run could make a silent modelling
    choice, compute a figure from it, and have the figure filed as grounded
    because the arithmetic replays. Replayable means the sum can be repeated. It
    says nothing about whether the choice behind it was right, and the two are
    routinely confused.

    MEASURED, DABstep 1273: `filter is_credit == True` drops 21 fee rules whose
    `is_credit` is UNSET -- rules that apply to credit and to everything else.
    The answer came out 0.117667 against a true 0.120132: close enough to look
    right, computed from a choice nothing ever tested.

    WHAT MAKES IT GENERAL. The alternative is not "use match_rules" and is not
    about fees. It is: a filter tested a column where some cells hold NO VALUE,
    and dropping those rows is one reading while keeping them is the other. That
    shape is every rules table, eligibility matrix, rate card and feature flag
    there is -- and where no such cell exists, this returns nothing and costs a
    file read.

    NOTHING IS DECIDED HERE. Both numbers are reported and the caller says which
    reading it meant. A harness that silently picked the other one would have
    replaced the run's unexamined choice with its own.
    """
    out: dict[str, Any] = {"ran": False}
    try:
        variants = [
            (i, op) for i, op in enumerate(ops)
            if isinstance(op, dict) and str(op.get("op") or "") == "filter"
        ]
        if not variants:
            return out
        source = Path(dataset_path)
        if not source.exists():
            return out
        frame = _read_any(source)
        # Only where the frame is shaped like a table of CONSTRAINTS. On
        # ordinary data an empty cell is a missing measurement and dropping it
        # is not a choice worth a second run.
        open_cols = [
            c for c in frame.columns
            if int(frame[c].map(_rule_cell_is_open).sum()) >= _UNSET_NOTE_MIN_ROWS
            and frame[c].map(_rule_cell_is_open).mean() >= _UNSET_NOTE_FLOOR
        ]
        if len(open_cols) < _RULES_TABLE_MIN_OPEN_COLUMNS:
            return out

        alt_ops: list[dict[str, Any]] = []
        touched: list[str] = []
        for i, op in enumerate(ops):
            if not isinstance(op, dict) or str(op.get("op") or "") != "filter":
                alt_ops.append(op)
                continue
            query = str(op.get("query") or "")
            named = [c for c in open_cols
                     if re.search(rf"(?<![\w.]){re.escape(str(c))}(?![\w])", query)]
            if not named:
                alt_ops.append(op)
                continue
            touched.extend(named)
            # PER CLAUSE, NOT PER QUERY.
            #
            # The first version appended `or col.isna()` to the WHOLE query,
            # which re-admits rows that fail every OTHER condition too: on
            # DABstep 1273 that pulled in unset rules belonging to other card
            # schemes and produced 0.120404 where the correct relaxation gives
            # 0.120132. The alternative reading is "this one test does not
            # exclude a row that has no value for it" -- it says nothing about
            # the conjunction around it.
            alt_query = query
            for col in named:
                alt_query = re.sub(
                    rf"(?<![\w.])({re.escape(str(col))}\s*[=!<>]=?\s*[^\s)]+)",
                    rf"(\1 or {col}.isna())",
                    alt_query,
                    count=1,
                )
            alt_ops.append({**op, "query": alt_query})

        if not touched:
            return out
        # persist=False: AN EXPERIMENT MUST LEAVE NOTHING BEHIND. Without it this
        # wrote `<source dir>/<stem>__transformed.csv` -- the same basename as the
        # run's own output, holding the OTHER reading's number -- and
        # `resources._written` stamped the probe's file as the run's product.
        # AND NOTHING IN THE RUN'S FLOW RECORD EITHER, for the same reason. The
        # probe re-runs the caller's own ops under the other reading; its
        # handoffs beside the run's would be a second account of one step, by a
        # reading the run did not choose.
        with _flow.run_scope(None):
            alt = transform_dataset(dataset_path, alt_ops, output_path=None,
                                    persist=False)
        return {
            "ran": True,
            "columns": sorted(set(touched)),
            "result": alt.get("result"),
            "rowsOut": alt.get("rowsOut"),
        }
    except Exception:  # pragma: no cover - an experiment must never break a run
        return {"ran": False}


def transform_dataset(
    dataset_path: str,
    ops: list[dict[str, Any]],
    output_path: Optional[str] = None,
    output_root: Optional[str] = None,
    *,
    persist: bool = True,
) -> dict[str, Any]:
    """Apply typed operations to a dataset and write the result.

    Returns a full record of what happened — one entry per op with the row and
    column counts either side of it, plus the fitted constants where an op has
    them (scale, encode, outliers). That record is the difference between a
    transformation and a script: it can be shown, checked and replayed.

    `persist=False` computes the record and WRITES NOTHING. It is for a
    DIAGNOSTIC PROBE — `sensitivity` re-runs the caller's own op list under the
    other defensible reading and wants only the number that reading gives.

    MEASURED, and the reason the flag exists. One `transform_data` call left TWO
    same-named files holding DIFFERENT NUMBERS: `<root>/rules__transformed.csv`
    = "fee 10.0" (the run's answer, at the workspace root because the loop
    passes `output_root`) and `<root>/data/rules__transformed.csv` = "fee 10.5"
    (the probe's, beside the SOURCE because the probe passes no root).
    `resources._written` keyed on the basename, so the PROBE's byproduct was the
    file stamped origin='written', producedByRunId=<this run>, and the run's real
    output was not listed at all. A figure read off the resource shelf could
    therefore be attributed to a computation the run explicitly did not choose.
    An experiment must leave behind nothing that can be mistaken for the answer.
    """
    source = Path(dataset_path)
    if not source.exists():
        raise FileNotFoundError(f"dataset not found: {dataset_path}")
    if not isinstance(ops, list) or not ops:
        raise TransformError("ops must be a non-empty list of objects, each with an 'op' key")

    base_dir = source.parent
    df = _read_any(source)
    start_rows, start_cols = len(df), len(df.columns)
    log: list[dict[str, Any]] = []
    #: Names an earlier op's output ALSO answers to. See `_agg_aliases`.
    aliases: dict[str, str] = {}

    # WATCHING THE SEAM BETWEEN OPS. The `log` below already records rows either
    # side of each op, which is why a row collapse has always been visible. It
    # records neither the COLUMN SET nor the DTYPES, which is why a retype has
    # never been: an op that turns float64 into object leaves every number in
    # `log` identical and moves a regression coefficient downstream. The
    # inspector fingerprints both sides and asks whether the change is one this
    # op could legitimately have made.
    #
    # MIRRORED INTO THE RUN'S LEDGER. This one is per-call and stays per-call --
    # `flow.report()` below is one step's observation and other code reads it --
    # but the run's record of what happened to its data must not end when this
    # function returns. See `flow_inspector.run_ledger`.
    flow = _flow.FlowLedger(mirror=_flow.run_ledger())
    after_op: Any = None

    for i, raw in enumerate(ops):
        if not isinstance(raw, dict):
            raise TransformError(f"op {i} is not an object")
        name = str(raw.get("op") or "").strip()
        # CARRIED FORWARD, not recomputed. The frame at the top of this
        # iteration is the frame the previous one fingerprinted as `after`;
        # re-reading it costs a full isna + min/max pass over every column,
        # which on a wide frame is ~0.25s of pure watching per op.
        before_op = after_op if after_op is not None else _flow.shape_of(df)
        if name == "join":
            df, detail = DataTransformer.join(df, raw, base_dir)
        elif name in _OPS:
            df, detail = _OPS[name](df, raw)
        else:
            raise TransformError(f"unknown op {name!r}; available: {list(OP_NAMES)}")
        # NOT a refusal here. This function's job is to apply the ops it was
        # given and report faithfully what happened; deciding that a suspicious
        # transformation should cost the run a step is the loop's call, made
        # with the objective in hand. Refusing at this depth would also make the
        # sensitivity probe -- which re-runs the same ops under the other
        # defensible reading -- unable to run the very comparison it exists for.
        after_op = _flow.shape_of(df)
        flow.record("data_engine", "data_engine", name,
                    before=before_op, after=after_op, args=raw)
        # Carried on the frame itself, and re-set every iteration: `attrs`
        # propagation through pandas is not guaranteed, and the op that needs
        # the alias is usually the one straight after the aggregate.
        aliases.update(_agg_aliases(detail.get("agg") if isinstance(detail, dict) else None))
        df.attrs[ALIAS_KEY] = aliases
        log.append({
            "index": i, "op": name,
            "rowsBefore": start_rows if i == 0 else log[-1]["rowsAfter"],
            "rowsAfter": len(df),
            "columnsAfter": len(df.columns),
            "detail": detail,
        })
        if df.empty:
            raise TransformError(
                f"op {i} ({name}) left zero rows. Nothing downstream of an empty frame is "
                "meaningful, so the transformation stops here rather than reporting success."
            )

    if not persist:
        # NOTHING IS WRITTEN. See `persist` in the docstring: a probe that leaves
        # a same-named file holding a different number is how a figure comes to
        # be attributed to a computation nobody chose.
        return {
            **_result_preview(df),
            "sourcePath": str(source.resolve()),
            "outputPath": "",
            "persisted": False,
            "rowsIn": start_rows,
            "rowsOut": len(df),
            "columnsIn": start_cols,
            "columnsOut": len(df.columns),
            "columns": [str(c) for c in df.columns],
            "operations": log,
            # WHAT THE INSPECTOR SAW AT EACH SEAM. Carried on the PROBE branch
            # too: a check that only watches the persisted path is blind on
            # exactly the branch that produced the two-files-one-basename
            # defect described above.
            "flow": flow.report(),
            "outputSha256": "",
        }

    out_name = str(output_path or f"{source.stem}__transformed.csv")
    # ONE ROOT FOR BOTH PATHS OF THE SAME CALL.
    #
    # `dataset_path` arrives already resolved against the workspace root, and
    # `output_path` was then joined onto the SOURCE FILE'S DIRECTORY -- two
    # rules for two arguments of one call, which the model has no way to guess
    # and every reason to get wrong.
    #
    # MEASURED, BLADE `reading`. The model sent
    #   path="data/reading.csv", output_path="data/reading_dyslexic.csv"
    # -- both spelled the same way, the only sane assumption -- and the file
    # landed at `data/data/reading_dyslexic.csv`. The harness then reported
    # that doubled path back as `readBackAs` and told the run to use it; the
    # run spent FIFTEEN consecutive `list_files` calls hunting for its own
    # output and died at its ceiling having measured one thing, on 612,489
    # tokens.
    #
    # The mismatch was known and papered over rather than closed: `readBackAs`
    # exists for it, and `_norm` two thousand lines away compares BASENAMES
    # because "a run names output_path='avg_fee.txt' and the file lands at
    # data/avg_fee.txt". Both workarounds stop being needed when the two
    # arguments agree.
    #
    # `output_root` is optional so the callers that hand this function a bare
    # filesystem path keep landing beside the source; the agent loop, which
    # knows the workspace root because it resolved `path` against it, passes it.
    #
    # CONTAINMENT IS POST-JOIN, NOT A SPELLING BLOCKLIST. The guard here was
    # `is_absolute() or ".." in parts`, and on Windows three spellings the agent
    # loop forwards verbatim walked through it and wrote OUTSIDE the workspace:
    # "/etc/passwd" (rooted with no drive, so `is_absolute()` is FALSE) landed at
    # C:\etc\passwd, "D:pwned.csv" (drive-relative to another drive) at
    # D:\pwned.csv, and "file:///C:/pwned.csv" resolved to C:pwned.csv and landed
    # in the repo. `wt.contained_path` joins first and then asks where the result
    # actually is -- which is the question -- and it fails CLOSED.
    #
    # `is_absolute()` survives as its own refusal because `output_path` is
    # documented as relative: an absolute path that happens to point INSIDE the
    # root would otherwise start being accepted, a contract change nobody asked
    # for.
    from app.engines import workspace_tools as _wt

    if Path(out_name).is_absolute():
        raise TransformError("output_path must be a simple relative file name")
    root = Path(output_root) if output_root else base_dir
    try:
        target = _wt.contained_path(root, out_name)
    except _wt.WorkspacePathError as e:
        raise TransformError(
            f"output_path must stay inside the directory it is resolved against: {e}"
        ) from e
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".parquet":
        df.to_parquet(target, index=False)
    else:
        df.to_csv(target, index=False)

    return {
        # THE RESULT LEADS. Callers cap the serialised record at an observation
        # ceiling and cut from the END — `operations` alone runs to thousands of
        # characters on a long pipeline — so a figure the caller is entitled to
        # quote must not be the part that gets trimmed off.
        **_result_preview(df),
        "sourcePath": str(source.resolve()),
        "outputPath": str(target),
        "rowsIn": start_rows,
        "rowsOut": len(df),
        "columnsIn": start_cols,
        "columnsOut": len(df.columns),
        "columns": [str(c) for c in df.columns],
        "operations": log,
        # WHAT THE INSPECTOR SAW AT EACH SEAM. Data, not a refusal: the
        # caller decides what a halting violation is worth. See
        # `app/engines/flow_inspector.py`.
        "flow": flow.report(),
        "outputSha256": sha256_file(target),
    }


# ===========================================================================
# THE CANONICAL ORDER-COLUMN DETECTOR
# ===========================================================================
# ONE definition of "which column orders these rows in time", detected by
# PARSING THE VALUES.
#
# What it replaces, and why. `model_engine._detect_time_column` — since DELETED,
# because the replacement shipped and the superseded one sat there uncalled —
# accepted a column only if it was datetime dtype OR its NAME contained one of
# date/time/ts/timestamp/period. Measured on 400 rows of the same daily values
# under ten different column names:
#
#   date (str)      -> TimeSeriesSplit      as_of (str, SAME BYTES) -> KFold
#   timestamp (int) -> TimeSeriesSplit      epoch (int, SAME BYTES) -> KFold
#   month/week/quarter (str) -> KFold, and they entered as ONE-HOT FEATURES
#
# and both leakage screens keyed on `is_datetime64_any_dtype`, which is false
# for every string a CSV ever produced, so both stayed silent: 0 findings and 0
# temporal flags across all nine string/int cases. A shuffled fold on
# time-ordered rows trains on July and tests on June, and nothing said so.
#
# Rules, in order, and every one of them is about the VALUES:
#   1. datetime dtype;
#   2. an all-digit / integer column that parses as a calendar or epoch code
#      under a PLAUSIBILITY RANGE (year 1800-2200, YYYYMM, YYYYMMDD, epoch
#      seconds, epoch milliseconds). The range is what stops a 1..n row id --
#      which `pd.to_datetime` happily reads as nanoseconds since 1970 -- from
#      being called a clock;
#   3. a period label: YYYY-MM, YYYYQn, YYYY-Wnn, YYYY;
#   4. anything else `pd.to_datetime` parses on >=95% of its present values.
# A name is used ONLY to break a tie between two equally good columns, never as
# the gate. That is the whole fix.
#
# THE AMBIGUOUS BRANCHES, AND THE RULE THAT SEPARATES THEM
# --------------------------------------------------------
# Rule 2 has two encodings whose values are indistinguishable from an ordinary
# integer measurement, because they are only a RANGE:
#
#   `year`          any integer in 1800-2200 -- `sqft`, `year_built`,
#                   `engine_cc`, a 4-digit product code, `order_id 1801..2200`
#   `epoch_seconds` any integer in 3e8-4e9 (3.7 BILLION wide) -- revenue in
#   `epoch_millis`  cents, byte counts, a population, `user_id 1_500_000_000`
#
# Measured through `test_hypothesis` on pure cross-sections with no time
# dimension at all: 100% of such frames re-routed to the temporal engine, 100%
# stamped a false `time_points` on the evidence ledger, and when the fake clock
# correlated with the target power fell 100% -> 60% with 33.5% refused as
# "spurious regression". A file exported sorted by its primary key is the
# ORDINARY case, and there the real numeric feature was dropped as "the time
# axis". `yyyymm` and `yyyymmdd` are NOT in this class: their digits have to
# satisfy month/day structure, which a measurement does not.
#
# So the two wide branches must earn it, from the VALUES (a name is still only
# a tiebreak in `order_column`, never a gate):
#
#   year   the column must REPEAT (a year is a period many rows share; an id is
#          not), the rows must actually arrive in that order, and no value may
#          lie in the future -- observed data does not carry the year 2200.
#   epoch  the GCD of the steps between distinct values must be a calendar
#          unit (>= 60s / 60_000ms). Daily data steps by 86400 even with gaps;
#          hourly by 3600; a sorted id or a sorted money column steps by 1 or
#          by nothing in particular.
#
# ponytail: ceilings, stated rather than papered over. A cross-section SORTED
# by a 4-digit measurement that happens to lie in 1800-<this year> and repeats
# (`sqft` 1800-2000) is still read as a year. Two shapes are now refused that
# were accepted: a bare integer `year` with exactly ONE row per year, and an
# unnamed irregular second-resolution epoch column. Both fall back to file row
# order, which is what those files are already sorted by, and the leak the
# detector exists to stop -- reading a period's target level off another row in
# the SAME period -- cannot occur when no period repeats. Upgrade path: return
# a confidence and let inference demand more of it than fold selection does.

#: A column must parse this well before it can order anything.
ORDER_COVERAGE = 0.95

#: And it must hold at least this many DISTINCT values. A column with one value
#: places every row at the same instant, which is not an ordering - a daily
#: extract stamped with its own extraction date is the common case, and calling
#: it a time axis is how a forecast gets staged on a snapshot. Named rather than
#: written as a `2` inside `order_kind`, because `context_engine.order_columns`
#: answers the same question from sampled profile values and has to apply the
#: same rule; when the two disagree the chat prompt says one thing and the
#: refusal gate does another.
ORDER_MIN_DISTINCT = 2

#: Values screened before committing to a full-column date parse.
#:
#: MEASURED on DABstep's payments.csv, 138,236 rows x 21 columns: profiling it
#: took 53.9s, and 53.4s of that was `_infer_column_type` asking `order_kind`
#: whether each column is a time axis. `pd.to_datetime(..., format="mixed")`
#: means "parse every element individually", so 373,281 values went through
#: dateutil's pure-Python parser -- to establish that columns of card numbers
#: and country codes are not dates. `order_kind` then discarded the work three
#: lines later on `coverage < ORDER_COVERAGE`.
#:
#: So the whole column is parsed only when a SAMPLE of it looks like dates.
#: Nulls can only lower coverage, so a sample of non-null values that fails
#: the screen guarantees the full column fails the real check -- the screen can
#: never admit something the full check would reject, it only skips work whose
#: answer is already known.
_ORDER_SCREEN_N = 500

#: The screen threshold is deliberately BELOW `ORDER_COVERAGE`. At n=500 a
#: column whose true coverage is exactly 0.95 samples with a standard deviation
#: near 0.01, so screening at 0.95 would reject real date columns by sampling
#: luck. A genuine non-date column scores near zero and is rejected either way;
#: the margin costs nothing and removes the false-negative risk.
_ORDER_SCREEN_FLOOR = 0.80


def _screen_values(series: pd.Series) -> pd.Series:
    """Non-null values to screen on: a fixed random sample, or all of them.

    Random rather than `.head()`: a file whose dates only start part-way down
    -- a backfilled column, an export with a header block -- would be screened
    on its empty prefix and wrongly skipped. Seeded, so profiling the same file
    twice cannot give two answers.
    """
    present = series.dropna()
    if len(present) <= _ORDER_SCREEN_N:
        return present
    return present.sample(_ORDER_SCREEN_N, random_state=0)


_YEAR_LO, _YEAR_HI = 1800, 2200

#: Units whose only evidence is a range, so they must earn it. See above.
#:
#: `parsed` is here because it is the MOST ambiguous of them: it means every
#: earlier, stricter reader declined the column and `pd.to_datetime(...,
#: format="mixed")` was asked to guess at free text. A guess that succeeds is
#: not evidence -- pandas succeeds on a great deal that is not a date.
#:
#: MEASURED, BLADE `reading`. `page_id` holds '1-1','1-2','2-1','2-2','3-1',
#: '3-2' -- six page labels. Every one parses, as the first and second of
#: January, February and March in the YEAR 1. Coverage 1.00, six distinct
#: values, so every gate above passed and `_earned_clock` waved it through
#: because "parsed" was not on this tuple. A randomised cross-sectional reading
#: experiment was then analysed as a time series: Newey-West standard errors,
#: effective n cut from 264 to 222.93, on an axis that does not exist.
#:
#: Nothing new is asked of it. `_YEAR_LO`/`_YEAR_HI` are declared directly
#: above and were already the test for a plausible calendar year; they were
#: simply never applied to this branch.
_AMBIGUOUS_UNITS = ("year", "epoch_seconds", "epoch_millis", "parsed")

#: The smallest step between two distinct clock readings that is a calendar
#: unit rather than a counter increment.
_EPOCH_TICK = {"epoch_seconds": 60, "epoch_millis": 60_000}


def _future_year() -> int:
    """The last year observed data may plausibly carry."""
    from datetime import date

    return date.today().year + 1


def _century_only(year: str, text: str) -> bool:
    """Did the source text give the year, in two digits, and nothing be missing but its century?

    ``year`` is the parsed four-digit year, ``text`` the value it came from.
    True only when the text carries THREE numeric fields (a day, a month and a
    year -- so pandas supplied no part of the date itself) and the year's last
    two digits are one of them.

    '03/12/12' -> 2012  True   (a real MM/DD/YY date)
    '99-01'    -> 1999  False  (two fields: pandas supplied the day)
    '12:26'    -> today False  (two fields, and the year is not in them)
    """
    fields = re.findall(r"\d+", text)
    return len(fields) >= 3 and year[-2:] in fields


@lru_cache(maxsize=512)
def _refused(message: str) -> None:
    """One refusal, one line, for the life of the process.

    `_earned_clock` sits BELOW every cache in this codebase. `dataset_nature`
    memoises its verdict per sha256, but nothing else does: `order_kind` is
    called per column by `DataEngine._infer_column_type`, again by
    `verification_engine.screen_leakage` on the live frame, again by
    `order_column`, and `order_key` is called per column by
    `context_engine.order_columns` every time the chat prompt is rendered (up
    to five times a turn, every turn) -- none of which route through that
    cache. MEASURED, BLADE `reading`: the same `page_id` refusal printed dozens
    of times in one run. The verdict is the information; the repeat count is
    not, and a line repeated fifty times is read as fifty problems.

    This is not the refusal being silenced: the sentence still names the column
    and the disqualifying value, and it is still emitted at WARNING. It is
    emitted once per distinct sentence.

    ponytail: process-lifetime dedupe, bounded at 512 sentences. Two different
    files whose columns produce a byte-identical sentence log once between
    them -- the sentence names the column and the value, so that is the same
    fact twice. Upgrade path: key it on the file's sha256 if a run ever needs
    to see the same refusal twice.
    """
    logger.warning("%s", message)


def _earned_clock(
    unit: str,
    vals: "pd.Series",
    monotone_frac: float,
    raw: "Optional[pd.Series]" = None,
) -> bool:
    """Does an ambiguous integer column carry positive evidence of being a clock?

    ``vals`` is the present sort key. Values only -- the column name is never
    consulted here, so two columns holding the same bytes cannot disagree.

    ``raw`` is the column as it arrived, ALIGNED TO ``vals`` (same length, same
    order), used by the ``parsed`` branch to ask what was IN THE TEXT versus
    what `pd.to_datetime` supplied from its own defaults. Optional, and every
    check that needs it is skipped when it is absent or mis-aligned: a caller
    with no source text gets the old, more permissive answer rather than a
    refusal it cannot explain. Everything below indexes it BY POSITION -- a
    frame may carry duplicate index labels and `.reindex` raises on those.
    """
    if unit not in _AMBIGUOUS_UNITS:
        return True
    if unit == "parsed":
        # A GUESSED DATE MUST LAND IN A PLAUSIBLE CALENDAR -- the same window
        # the `year` branch below enforces.
        #
        # The window is applied ASYMMETRICALLY, and the asymmetry is measured,
        # not stylistic. A parse BELOW `_YEAR_LO` can only be a mis-parse: no
        # extract carries the year 1, it is what a bare label like '1-1' turns
        # into, and one such value sorts its row centuries before the rest. A
        # parse ABOVE `_YEAR_HI` is the opposite case -- '9999-12-31' is the
        # standard ERP/SAP "no end date" sentinel, and refusing a genuine
        # 199-of-200-row date column over one of them is a false negative that
        # costs the whole analysis. So one early value is fatal and late ones
        # are tolerated up to `1 - ORDER_COVERAGE`: the SAME 5% slack the
        # coverage gate already grants to values that do not parse at all.
        # No new threshold, and the two kinds of unparseable value are now
        # forgiven alike instead of one being free and the other absolute.
        name = getattr(vals, "name", None) or "column"
        v = pd.Series(vals).reset_index(drop=True)
        if raw is not None and len(raw) != len(v):  # pragma: no cover - caller bug
            raw = None
        text = None if raw is None else pd.Series(
            np.asarray(raw, dtype=object)).astype(str)
        years = v.dt.year
        below = years < _YEAR_LO
        above = years > _YEAR_HI
        bad = None
        if bool(below.any()):
            bad = below
        elif float(above.mean()) > 1.0 - ORDER_COVERAGE:
            bad = above
        if bad is not None:
            at = int(np.argmax(bad.to_numpy()))
            src = "" if text is None else f"{text.iloc[at]!r} -> "
            _refused(
                f"order: {name} refused as a time axis -- {src}{v.iloc[at]} is "
                f"outside {_YEAR_LO}-{_YEAR_HI} "
                f"({int(bad.sum())} of {len(v)} values)"
            )
            return False
        if text is None:
            return True

        # WHOSE CENTURY IS IT? `pd.to_datetime(..., format="mixed")` fills in
        # what the text omits, and then the filled-in part reads as evidence:
        # '68-02' becomes 2068-02-01 and '1:30' becomes TODAY at 01:30. Both
        # landed inside the window above, so the window alone cannot see them.
        #
        # Cheapest honest test: is the parsed year actually spelled out in the
        # source text? Screened on the same sample as everything else here.
        #
        # THE CENTURY IS NOT THE YEAR. A two-digit year is a real, ordinary
        # encoding -- '03/12/12' is the 12th of March 2012 -- and there pandas
        # invented only the leading '20', not the date. MEASURED, BLADE
        # `fertility`: `DateTesting`, `StartDateofLastPeriod` and
        # `StartDateofPeriodBeforeLast` are genuine MM/DD/YY date columns, and
        # the first cut of this gate refused all three (the survey arrives in
        # neither date's order, so `monotone_frac` was ~0.58). They then typed
        # as text, which is exactly the blindness `_infer_column_type`'s own
        # comment says parsing the values exists to remove.
        #
        # So the two-digit case is separated from the shelf-bin case by what
        # pandas had to SUPPLY, which is what this whole branch is about: a bin
        # label '99-01' carries two numeric fields and pandas supplied the day;
        # '03/12/12' carries three and pandas supplied only the century. Three
        # fields plus the year's own last two digits among them is the test,
        # and it relaxes exactly ONE of the three corroborations below -- the
        # row order. The future-year check still applies, and it is the check
        # the century guess actually needs: '68-02' -> 2068 fails it.
        at = _screen_values(years).index
        spelled = short = 0.0
        if len(at):
            spelled = float(np.mean([
                str(years.iat[k]) in text.iat[k] for k in at
            ]))
            short = float(np.mean([
                _century_only(str(years.iat[k]), text.iat[k]) for k in at
            ]))
        if spelled >= ORDER_COVERAGE:
            # The text said which century. Trust it, future dates included --
            # a contract end, a maturity and a scheduled delivery are ordinary
            # data and refusing them would cost a working temporal analysis.
            return True

        # It did not. Now the column must earn it, exactly as the `year` branch
        # makes a bare integer earn it.
        reason = None
        if int(v.dt.normalize().nunique()) == 1:
            # Every row on ONE date with only the time varying, and no year in
            # the text: the date is pandas' default, not data. Durations and
            # clock-times ('1:30', '2:45') are the measured case, and one of
            # them outranked the real date column beside it because a sorted
            # duration is perfectly monotone.
            reason = "every value lands on one date the text never gives"
        elif short < ORDER_COVERAGE and monotone_frac < ORDER_COVERAGE:
            # The rule the `year` branch already carries, for the same reason:
            # a label whose century was invented is only credible if the rows
            # actually arrive in that order.
            reason = f"the rows do not arrive in that order ({monotone_frac})"
        elif int(years.max()) > _future_year():
            reason = f"it reaches the year {int(years.max())}"
        if reason is None:
            return True
        _refused(
            f"order: {name} refused as a time axis -- {text.iat[0]!r} parses to "
            f"{v.iat[0]}, a year no value spells out in full, and {reason}"
        )
        return False
    v = np.sort(np.unique(vals.to_numpy(dtype="int64")))
    if v.size < 2:
        return False
    steps = np.diff(v)
    if unit == "year":
        if int(v[0]) < _YEAR_LO or int(v[-1]) > _future_year():
            return False
        if monotone_frac < ORDER_COVERAGE:
            # A shuffled bare integer is not a clock, it is a measurement that
            # happens to fall in the window. `year_built` in a house file is
            # the case that took a whole cross-section into the temporal engine.
            return False
        # THE REPETITION RULE. A year is a PERIOD: many rows share one. An id
        # is one per row. This is the rule the module's own ponytail comment
        # promised and never implemented.
        return int(v.size) < int(vals.size)
    tick = _EPOCH_TICK[unit]
    return int(np.gcd.reduce(steps)) >= tick


#: Period LABELS, as ``(unit, pattern, year group, sub-period group)``.
#:
#: PERIOD NOTATION HAS MORE SPELLINGS THAN ANY OTHER TIME COLUMN, and every
#: pattern here used to be year-first only, so ``2020 Q1`` and ``2020-Q1``
#: parsed and ``Q1 2020`` -- the ordinary written form -- did not:
#: ``order_kind(["Q1 2020", ...])`` returned None, and a downstream wrapper was
#: blamed for a value the canonical detector never produced. The sub-period is
#: on either side of the year, so both orders are listed and the group indices
#: say which is which. Same class as "handle every spelling of the call".
def _order_patterns():
    import re

    y, s = r"(\d{4})", r"([1-4])"
    return (
        # A bare 4-digit label is as ambiguous as a bare 4-digit integer and is
        # gated by `_earned_clock`; an FY prefix is evidence IN THE VALUES, so
        # it is a different unit and needs no corroboration.
        ("fiscal_year", re.compile(r"^\s*[Ff][Yy]\s*" + y + r"\s*$"), 1, None),
        ("year", re.compile(r"^\s*" + y + r"\s*$"), 1, None),
        ("quarter", re.compile(r"^\s*(?:[Ff][Yy]\s*)?" + y + r"\s*[-/ ]?\s*[Qq]\s*" + s + r"\s*$"), 1, 2),
        ("quarter", re.compile(r"^\s*[Qq]\s*" + s + r"\s*[-/ ]?\s*(?:[Ff][Yy]\s*)?" + y + r"\s*$"), 2, 1),
        ("half", re.compile(r"^\s*(?:[Ff][Yy]\s*)?" + y + r"\s*[-/ ]?\s*[Hh]\s*([12])\s*$"), 1, 2),
        ("half", re.compile(r"^\s*[Hh]\s*([12])\s*[-/ ]?\s*(?:[Ff][Yy]\s*)?" + y + r"\s*$"), 2, 1),
        ("week", re.compile(r"^\s*" + y + r"\s*[-/ ]?\s*[Ww]\s*(\d{1,2})\s*$"), 1, 2),
        ("week", re.compile(r"^\s*[Ww]\s*(\d{1,2})\s*[-/ ]?\s*" + y + r"\s*$"), 2, 1),
        ("month", re.compile(r"^\s*" + y + r"\s*[-/]\s*(\d{1,2})\s*$"), 1, 2),
        ("month", re.compile(r"^\s*(\d{1,2})\s*[-/]\s*" + y + r"\s*$"), 2, 1),
    )


def _digit_key(values: pd.Series):
    """Sortable key for an integer-coded calendar/epoch column, or None.

    Returns ``(key, kind, unit)``. Every branch carries a plausibility range;
    without one, `pd.to_datetime` reads a 1..n row identifier as nanoseconds
    since the epoch and every id column becomes a clock.
    """
    nums = pd.to_numeric(values, errors="coerce")
    present = nums.dropna()
    if present.empty:
        return None
    arr = present.to_numpy(dtype=float)
    if not np.all(np.equal(np.mod(arr, 1), 0)):
        return None
    v = arr.astype("int64")
    lo, hi = int(v.min()), int(v.max())

    if _YEAR_LO <= lo and hi <= _YEAR_HI:
        return nums, "period", "year"
    if 180001 <= lo and hi <= 220012:
        months = v % 100
        if bool(np.all((months >= 1) & (months <= 12))):
            return nums, "period", "yyyymm"
    if 18000101 <= lo and hi <= 22001231:
        m, d = (v // 100) % 100, v % 100
        if bool(np.all((m >= 1) & (m <= 12))) and bool(np.all((d >= 1) & (d <= 31))):
            return nums, "period", "yyyymmdd"
    # 1979-2096 in seconds, then the same window in milliseconds.
    if 3e8 <= lo and hi <= 4e9:
        return nums, "datetime", "epoch_seconds"
    if 3e11 <= lo and hi <= 4e12:
        return nums, "datetime", "epoch_millis"
    return None


def _period_key(values: pd.Series):
    """Sortable key for a period LABEL column (YYYY-MM / YYYYQn / YYYY-Wnn / YYYY)."""
    text = pd.Series(values).astype(str).where(pd.Series(values).notna(), other=None)
    present = text.dropna()
    if present.empty:
        return None
    # Same screen as `order_kind`, for the same reason: this loop ran
    # `.str.extract` over the WHOLE column once per pattern -- 110 full-column
    # regex passes on the measured file, 18.5s of the 53.9 -- to reject every
    # one of them. A pattern that does not match a sample cannot match the
    # column well enough to pass the check below.
    screen = _screen_values(present)
    for unit, pattern, y_at, s_at in _order_patterns():
        if len(screen) >= ORDER_MIN_DISTINCT:
            probe = screen.str.extract(pattern)
            if float(probe.iloc[:, y_at - 1].notna().mean()) < _ORDER_SCREEN_FLOOR:
                continue
        m = present.str.extract(pattern)
        if float(m.iloc[:, y_at - 1].notna().mean()) < ORDER_COVERAGE:
            continue
        year = pd.to_numeric(m.iloc[:, y_at - 1], errors="coerce").dropna()
        if year.empty or year.min() < _YEAR_LO or year.max() > _YEAR_HI:
            continue
        if s_at is None:
            key = year
        else:
            sub = pd.to_numeric(m.iloc[:, s_at - 1], errors="coerce")
            limit = {"quarter": 4, "half": 2, "week": 53, "month": 12}[unit]
            sub = sub.reindex(year.index)
            if sub.isna().any() or sub.max() > limit or sub.min() < 1:
                continue
            key = year * 100 + sub
        out = pd.Series(np.nan, index=pd.Series(values).index, dtype=float)
        out.loc[key.index] = key.to_numpy(dtype=float)
        return out, "period", unit
    return None


def _has_ambiguous_partial_dates(raw: pd.Series, parsed: pd.Series) -> bool:
    missing = pd.Series(raw)[pd.Series(parsed).isna()]
    ambiguous = missing[missing.astype(str).str.fullmatch(r"\s*\d{1,2}[-/]\d{1,2}\s*")]
    if ambiguous.empty:
        return False
    _refused(f"order: {getattr(raw, 'name', None) or 'column'} refused as a time axis -- {ambiguous.iloc[0]!r} is an ambiguous partial date")
    return True


def order_key(series: pd.Series):
    """The sortable key for one column, or None if its values do not order time.

    This is the single primitive: :func:`order_kind` describes the column and
    :func:`order_column` picks the best one in a frame, and both are this
    function plus bookkeeping. Sort with this, never by re-parsing at the call
    site -- re-parsing is how two files with byte-identical values got two
    different answers.
    """
    s = pd.Series(series)
    if pd.api.types.is_datetime64_any_dtype(s):
        return s
    if pd.api.types.is_bool_dtype(s):
        return None
    found = _digit_key(s) or _period_key(s)
    if found is not None:
        return found[0]
    if pd.api.types.is_numeric_dtype(s):
        # A number that matched no calendar code is a measurement, not a clock.
        return None
    try:
        parsed = pd.to_datetime(s, errors="coerce", format="mixed")
    except Exception:
        return None
    if _has_ambiguous_partial_dates(s, parsed):
        return None
    if float(parsed.notna().mean()) < ORDER_COVERAGE:
        return None
    # The SAME evidence gate `order_kind` applies, because this branch is the
    # same last-resort guess. `context_engine._order_coverage` asks THIS
    # function whether a column orders time and prints the answer in the chat
    # prompt; without the gate here, a shelf-bin or duration column would be
    # named as the time axis in the prompt and refused by `dataset_nature` a
    # moment later -- the exact disagreement `ORDER_MIN_DISTINCT` above was
    # written to stop. The stricter branches (`_digit_key`, `_period_key`)
    # already carry their own plausibility ranges and return above.
    vals = parsed.dropna()
    steps = vals.diff().dropna()
    monotone = float((steps >= pd.Timedelta(0)).mean()) if len(steps) else 1.0
    if not _earned_clock("parsed", vals, round(monotone, 6), raw=s[parsed.notna()]):
        return None
    return parsed


def order_kind(series: pd.Series) -> Optional[dict[str, Any]]:
    """Describe one column as a time axis, or None.

    ``{"kind": "datetime"|"period", "unit", "coverage", "monotone_frac",
    "n_periods"}``. ``monotone_frac`` is a MEASUREMENT, not a gate: a caller
    that is going to sort the rows itself wants the column even when the file
    arrives shuffled, and a caller that is only warning about look-ahead
    leakage wants to know that it arrived shuffled. The one exception is
    `_earned_clock`, where a column whose century the TEXT never gave has to
    corroborate the guess with the row order -- there it is a gate, for the
    same reason it has always been one on a bare integer `year`.
    """
    s = pd.Series(series)
    if pd.api.types.is_datetime64_any_dtype(s):
        key, kind, unit = s, "datetime", "datetime64"
    elif pd.api.types.is_bool_dtype(s):
        return None
    else:
        found = _digit_key(s) or _period_key(s)
        if found is not None:
            key, kind, unit = found
        elif pd.api.types.is_numeric_dtype(s):
            return None
        else:
            # Screen a sample before parsing 138,000 values to discover the
            # column holds country codes. See `_ORDER_SCREEN_N`.
            sample = _screen_values(s)
            if len(sample) >= ORDER_MIN_DISTINCT:
                try:
                    probe = pd.to_datetime(sample, errors="coerce", format="mixed")
                except Exception:
                    return None
                if float(probe.notna().mean()) < _ORDER_SCREEN_FLOOR:
                    return None
            try:
                key = pd.to_datetime(s, errors="coerce", format="mixed")
            except Exception:
                return None
            if _has_ambiguous_partial_dates(s, key):
                return None
            kind, unit = "datetime", "parsed"
    key = pd.Series(key)
    coverage = float(key.notna().mean())
    if coverage < ORDER_COVERAGE:
        return None
    vals = key.dropna()
    if len(vals) < 3 or int(vals.nunique()) < ORDER_MIN_DISTINCT:
        return None
    steps = vals.diff().dropna()
    zero = pd.Timedelta(0) if pd.api.types.is_timedelta64_dtype(steps) else 0
    monotone_frac = round(float((steps >= zero).mean()), 6)
    # TIES ARE NOT EVIDENCE OF ORDER, and `monotone_frac` counts them as if they
    # were: it asks `step >= 0`, so a column with one value per 20 rows scores
    # 0.95 for standing still. MEASURED on a 300-player x 20-referee dyad table
    # whose birthdays are in no order at all: `monotone_frac` 0.9758, because 19
    # of every 20 steps are a tie and only the 1-in-20 entity boundary carries a
    # direction. `ordered_frac` asks the question the ties cannot answer -- of
    # the steps that MOVE, how many move forward -- and scores the same column
    # 0.50. Both are reported: a panel legitimately has ties, so a caller
    # measuring "is this file sorted" wants `monotone_frac`, and a caller asking
    # "did anything here actually arrive in order" wants this one. 1.0 when
    # nothing moves, which is the vacuous case, not an ordered one.
    moved = steps[steps != zero]
    ordered_frac = round(float((moved > zero).mean()), 6) if len(moved) else 1.0
    if not _earned_clock(unit, vals, monotone_frac, raw=s[key.notna()]):
        return None
    return {
        "kind": kind,
        "unit": unit,
        "coverage": round(coverage, 6),
        "monotone_frac": monotone_frac,
        "ordered_frac": ordered_frac,
        "n_periods": int(vals.nunique()),
    }


# ---------------------------------------------------------------------------
# PARSING IS NOT EARNING. `order_kind` above answers "do these values spell a
# date"; it is also what types a column as `datetime` for both leakage screens,
# so it must keep saying yes to a birthday -- a birthday IS a date. What it
# cannot answer is the SECOND question `order_column` is actually asked: is
# this column the clock THIS analysis runs on.
#
# MEASURED, BLADE `soccer` (the Silberzahn many-analysts file, the real
# 28 MB copy): 146,028 player-referee dyads, 27 columns, ONE order candidate --
# `birthday`, coverage 1.00, 1,726 distinct values, `monotone_frac` 0.4966. The
# question was "are dark-skinned players more likely to be shown a red card",
# which has no time dimension at all, and the run emitted
# `TEST: timeseries feature=avgSkin target=redCards n=124621 ordered by
# birthday`. Newey-West errors on an axis of players' dates of birth.
#
# A birthday is an ATTRIBUTE OF AN ENTITY, not a clock. Neither signal below is
# safe alone, so the axis is refused only when BOTH say nothing corroborates it:
#
#   THE ROWS DO NOT ARRIVE IN ITS ORDER. A file built around a time axis is
#   exported in it. Alone this is fatal: `test_the_three_ordered_modules_detect_
#   their_own_axis` deliberately SHUFFLES a monthly frame and requires all three
#   ordered modules to find `month` and sort it, so `monotone_frac` must stay a
#   measurement in `order_kind`, never a gate.
#
#   IT IS AN ATTRIBUTE OF A FINER COLUMN. Another column that REPEATS (so it is
#   a grouping, not a row id) holds exactly one value of this date per level,
#   and has strictly MORE levels than the date has distinct values -- so the
#   date is a property of that column's entities. MEASURED on the same file:
#   `playerShort` (2,053 levels) determines `birthday` (1,726), and `player`
#   (2,034, full names that collide) does not, so the test is not trivially
#   true. Alone this is fatal too: an invoice-line table where `invoice_no`
#   (5,000) determines `invoice_date` (400) has the identical shape and
#   `invoice_date` IS the clock -- which is exactly the case the row order
#   corroborates, so the conjunction keeps it.
#
# ponytail: the two ceilings, stated. (1) ONE ROW PER ENTITY -- a 2,053-row
# player table has no repeating determinant for `birthday` (the player key is a
# row id), so only the name hint below catches it. (2) A genuinely SHUFFLED
# invoice ledger is refused: it is an entity attribute and the rows are not in
# its order, so nothing in the values says it is a clock. Upgrade path for
# both: the caller states the axis, which `timeseries.analyse(order_by=...)`
# and `walkforward(order_col=...)` already accept and pass through as-given.

#: Name fragments that WEAKLY suggest a date describes an entity rather than
#: timing a process. DEMOTE-ONLY, and only alongside the row-order evidence
#: above -- a hand-written name list is the drift class this codebase keeps
#: meeting, so nothing may be admitted BY a name and nothing is refused by one
#: alone. Deliberately short and deliberately about dates that are near-always
#: an entity's own: `release_date` is NOT here, because in a table of releases
#: it is the clock.
_ATTRIBUTE_NAME_HINTS = ("birth", "dob", "founded", "inception")


def _attribute_of(
    df: "pd.DataFrame", column: str, n_periods: int
) -> Optional[tuple[str, int]]:
    """The column whose entities this date is an ATTRIBUTE of, plus its levels.

    ``(other, levels)`` when ``other`` repeats, has strictly more levels than
    the date has distinct values, and holds exactly one value of the date per
    level -- a functional dependency from the finer column to the coarser date.
    None when no column in the frame claims it.

    `levels >= rows` is what keeps a row id out: an id determines EVERY column
    trivially and would demote every date in every table that carries one.
    """
    rows = len(df)
    for other in df.columns:
        if str(other) == str(column):
            continue
        try:
            levels = int(df[other].nunique(dropna=True))
        except (TypeError, ValueError):  # pragma: no cover - unhashable column
            continue
        if levels < 2 or levels >= rows or levels <= n_periods:
            continue
        try:
            pair = pd.DataFrame({"k": df[other], "v": df[column]}).dropna()
            if len(pair.drop_duplicates()) == int(pair["k"].nunique()):
                return str(other), levels
        except (TypeError, ValueError):  # pragma: no cover - unhashable column
            continue
    return None


def _earned_axis(df: "pd.DataFrame", info: dict[str, Any]) -> Optional[str]:
    """Why this parsed date column is NOT this frame's time axis, or None.

    Returns the sentence a reader needs to see the decision. None means the
    column earned the role and the frame is temporal.
    """
    column = info["column"]
    # `ordered_frac`, not `monotone_frac`: see `order_kind`. Ties would hand a
    # dyad table 0.98 for standing still, and this is the one place the number
    # is a GATE rather than a report.
    arrives = float(info.get("ordered_frac", info["monotone_frac"]))
    shuffled = f"{arrives:.0%} of its moves go forward"
    if arrives >= ORDER_COVERAGE:
        # The file arrives in this order. That IS the corroboration: whatever
        # the column is named, the rows were built along it.
        return None
    owner = _attribute_of(df, column, int(info["n_periods"]))
    if owner is not None:
        return (
            f"'{column}' parses as a date but is an ATTRIBUTE of '{owner[0]}': it holds "
            f"one value for each of that column's {owner[1]} entities ({info['n_periods']} "
            f"distinct dates over {len(df)} rows) and the rows do not arrive in its order "
            f"({shuffled}), so it describes the rows rather than timing them"
        )
    hit = next((h for h in _ATTRIBUTE_NAME_HINTS if h in str(column).lower()), None)
    if hit is not None:
        return (
            f"'{column}' parses as a date but is named for an entity's own date "
            f"('{hit}') and the rows do not arrive in its order ({shuffled}), so nothing "
            "here says it is the clock this process runs on (name heuristic, weak: it "
            "can only refuse an axis, never supply one)"
        )
    return None


#: Name fragments used ONLY to break a tie between two equally good columns.
_ORDER_NAME_HINTS = (
    "date", "time", "ts", "timestamp", "period", "month", "week", "quarter",
    "year", "day", "as_of", "asof", "effective", "observed", "reported",
    "fiscal", "dt", "epoch",
)


def order_column(
    df: "pd.DataFrame",
    *,
    exclude: Sequence[str] = (),
    notes: "Optional[list[str]]" = None,
) -> Optional[dict[str, Any]]:
    """The column that orders these rows in time, or None. THE canonical detector.

    ``{"column", "kind", "unit", "coverage", "monotone_frac", "n_periods"}``.
    Candidates are ranked by ``monotone_frac`` first (a column the file is
    already sorted by is the axis the file was built on), then by how many
    distinct periods it carries, then by a name hint, then by column position --
    so the answer does not depend on which of two identical columns comes first.

    Then the top-ranked candidate has to EARN the role (`_earned_axis`): parsing
    as a date proves a column IS a date, not that it is the clock of this
    analysis. A refused candidate does not veto the frame -- the next candidate
    is asked, so a file carrying both `birthday` and `match_date` still finds
    its axis.

    ``notes`` is an optional list the decision is written into: one sentence per
    refused candidate, plus the runners-up when more than one column parsed, so
    a consumer can SAY which way it went instead of leaving a reader to infer it
    from the absence of a time axis. `dataset_nature._ordering_verdict` passes
    one; every other caller may ignore it.
    """
    skip = {str(c) for c in exclude}
    ranked: list[tuple[tuple, dict[str, Any]]] = []
    for position, col in enumerate(df.columns):
        if str(col) in skip:
            continue
        try:
            info = order_kind(df[col])
        except Exception:  # pragma: no cover - a pathological column
            continue
        if info is None:
            continue
        rank = (
            info["monotone_frac"],
            info["n_periods"] / max(len(df), 1),
            1.0 if any(h in str(col).lower() for h in _ORDER_NAME_HINTS) else 0.0,
            -position,
        )
        ranked.append((rank, {"column": str(col), **info}))

    ranked.sort(key=lambda r: r[0], reverse=True)
    for _, info in ranked:
        why = _earned_axis(df, info)
        if why is None:
            if notes is not None and len(ranked) > 1:
                others = [i["column"] for _, i in ranked if i["column"] != info["column"]]
                notes.append(
                    f"'{info['column']}' was chosen as the axis; "
                    f"{len(others)} other column(s) also parse as dates and were "
                    f"outranked ({', '.join(others)}) -- the choice between them is a "
                    "ranking, not a measurement"
                )
            return info
        _refused(f"order: {why}")
        if notes is not None:
            notes.append(why)
    return None
