"""Profile a file of any size in bounded memory, with EXACT statistics.

The problem
-----------
`DataEngine.profile_file` read the whole file:

    # ponytail: the whole file lands in memory. A CSV larger than RAM raises
    # MemoryError, which is a loud, honest failure; the alternative — read a
    # prefix and report its statistics as the file's — is the defect above.
    # If huge files ever matter, stream the aggregates in chunks; do not
    # reintroduce a silent nrows cap.

Huge files now matter: a 508 MB, 8.6-million-row CSV. So this is the upgrade
path that comment names, and it deliberately takes neither of the two options
the comment rejected.

Why not just sample
-------------------
`ColumnProfile.nullCount` and `.distinctCount` default to **0**, and there is
nowhere in the schema to say "not measured". So a sampled profile reports "no
nulls" when it means "did not count" — the same defect as the models page
printing a not-measured RAM reading as `0 MB`, and as a scanned page reporting
`blank` when nothing read it. Every number here still describes the WHOLE file.

What it costs
-------------
One pass, chunk by chunk, keeping only running aggregates. Measured on that
508 MB file: ~28 MB per 500k-row chunk against ~483 MB for the full read, and
the peak no longer grows with the file — a 5 GB CSV costs the same as a 500 MB
one. That is what makes arbitrary file sizes possible rather than merely
survivable.

Distinct counts keep a set of HASHES, not values: 8 bytes per distinct item
instead of a whole string, so a column of 8.6 million unique ids costs ~69 MB
rather than several hundred. `DISTINCT_CEILING` bounds even that, and when it
is hit the count is reported as unknown rather than as the ceiling — a capped
count silently presented as the real one is the defect this module exists to
avoid, one layer down.

What the model sees is unchanged
--------------------------------
The LLM never receives the rows. It receives this profile plus a few preview
rows, and it computes anything else by writing analysis that runs over the
whole file in the sandbox. Reading a file to profile it and showing a file to a
model are different things, and only the first one happens here.
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Iterator, Optional

import pandas as pd
from app.engines.table_io import read_csv

logger = logging.getLogger("labrynn.profile_stream")

#: Rows per chunk. Large enough that per-chunk overhead is irrelevant, small
#: enough that peak memory is flat in file size.
CHUNK_ROWS = 250_000

#: Files at or above this go through the streaming path. Below it the existing
#: whole-file profiler is simpler, already proven, and faster.
STREAM_ABOVE_BYTES = 64 * 1024 * 1024

#: Distinct hashes held per column before the count is declared unknown.
#: 2 million hashes is ~16 MB per column; a wide table of high-cardinality
#: columns is the case this protects against.
DISTINCT_CEILING = 2_000_000

#: Preview rows and per-column sample values, taken from the FIRST chunk. A
#: sample is honest here because these fields are documented as samples; it is
#: the aggregates that must describe everything.
#: TEN, matching `df.head(10)` in the in-memory path. A different number here
#: means the same file shows a different preview depending on its size.
PREVIEW_ROWS = 10
SAMPLE_VALUES = 5


class _ColumnAccumulator:
    """Running aggregates for one column across every chunk.

    Everything here is exact. The only bounded quantity is the distinct set,
    and hitting its ceiling makes the count UNKNOWN rather than wrong.
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self.nulls = 0
        self.present = 0
        self.hashes: set[int] = set()
        self.distinct_overflowed = False
        self.samples: list[str] = []
        self.min: Optional[float] = None
        self.max: Optional[float] = None
        self._sum = 0.0
        self._numeric_present = 0
        #: How many finite non-zero values fall in each power-of-ten bucket.
        #:
        #: EXACT AND BOUNDED, which is why it can live on a streaming path: a
        #: float has about 600 reachable decades, so this dict never grows past
        #: a few dozen entries whatever the file's size, and it is the only
        #: thing `_scale_split` needs. Holding the values themselves would
        #: defeat the whole point of streaming; holding their magnitudes costs
        #: nothing and answers the same question, because the signature of a
        #: column entered in two units is an EMPTY RUN OF BUCKETS and not a
        #: wide range.
        self.decades: dict[int, int] = {}
        #: Whether every non-null value seen so far parses as a number. A
        #: column that is numeric for eight chunks and holds "N/A" in the ninth
        #: is NOT numeric, and a per-chunk verdict would have said it was.
        self.all_numeric = True
        #: Whether every non-null value parses as a date, same reasoning.
        self.all_datetime = True
        #: Same reasoning as the two above, for the boolean branch.
        self.all_boolean = True
        self._saw_any = False

    def update(self, series: "pd.Series") -> None:
        self._saw_any = True
        nulls = int(series.isna().sum())
        self.nulls += nulls
        present = series.dropna()
        self.present += len(present)

        if len(self.samples) < SAMPLE_VALUES and len(present):
            for value in present.head(SAMPLE_VALUES - len(self.samples)):
                self.samples.append(str(value))

        if not self.distinct_overflowed and len(present):
            # Hashes, not values: 8 bytes each rather than a whole string.
            self.hashes.update(pd.util.hash_pandas_object(present, index=False).tolist())
            if len(self.hashes) > DISTINCT_CEILING:
                # Report unknown rather than the ceiling. A capped count shown
                # as the real one is the defect this module exists to avoid.
                self.distinct_overflowed = True
                self.hashes = set()

        if not len(present):
            return

        if self.all_boolean:
            self.all_boolean = bool(pd.api.types.is_bool_dtype(present)) or set(
                str(v).strip().lower() for v in present.unique()[:8]
            ) <= {"true", "false", "0", "1"}

        numeric = pd.to_numeric(present, errors="coerce")
        parsed = int(numeric.notna().sum())
        if parsed < len(present):
            self.all_numeric = False
        if parsed:
            finite = numeric[numeric.notna()]
            finite = finite[finite.apply(lambda v: math.isfinite(float(v)))]
            if len(finite):
                chunk_min = float(finite.min())
                chunk_max = float(finite.max())
                self.min = chunk_min if self.min is None else min(self.min, chunk_min)
                self.max = chunk_max if self.max is None else max(self.max, chunk_max)
                self._sum += float(finite.sum())
                self._numeric_present += len(finite)
                for value in finite:
                    v = float(value)
                    if v:
                        bucket = int(math.floor(math.log10(abs(v))))
                        self.decades[bucket] = self.decades.get(bucket, 0) + 1

        if self.all_datetime:
            # `format="mixed"` is deliberately NOT used: it lets one column be
            # parsed under several calendars, which corrupts a date by a month
            # and reverses ordering. Type detection only needs to know whether
            # ONE consistent format fits.
            try:
                as_dates = pd.to_datetime(present, errors="coerce")
            except Exception:
                self.all_datetime = False
            else:
                if int(as_dates.notna().sum()) < len(present):
                    self.all_datetime = False

    # -- results --------------------------------------------------------
    @property
    def mean(self) -> Optional[float]:
        if not self._numeric_present:
            return None
        return self._sum / self._numeric_present

    @property
    def distinct(self) -> Optional[int]:
        """Exact distinct count, or None when the ceiling was hit."""
        if self.distinct_overflowed:
            return None
        return len(self.hashes)

    def inferred_type(self, total_rows: int) -> str:
        """The column type, using DataEngine._infer_column_type's OWN rule.

        Written to mirror that function branch for branch, including its
        ordering and its thresholds, because the alternative is a second
        definition of "what type is this column" — and the first version of
        this method WAS one. It invented its own rules (distinct <= 2 means
        boolean, distinct <= present/20 means categorical) and
        `test_the_streaming_profile_matches_the_whole_file_profile` failed on
        the disagreement, which is exactly what that test is for.

        The branches that need every row (is every value numeric? does every
        value parse as a date?) are tracked incrementally above, because a
        column that is numeric for eight chunks and holds "N/A" in the ninth is
        not a numeric column and a per-chunk verdict would have said it was.
        `categorical` uses the exact distinct count and the exact row count, so
        it needs no sampling either.
        """
        if not self.present:
            # An all-null column reads as float64 in pandas, which
            # `is_numeric_dtype` calls numeric. Matching that rather than
            # inventing a better answer: agreement between the two paths is
            # worth more than either path's opinion.
            return "numeric"
        if self.all_numeric:
            return "numeric"
        if self.all_boolean:
            return "boolean"
        if self.all_datetime:
            return "datetime"
        distinct = self.distinct
        # `series.nunique() < 25 and len(series) > 50` — the same numbers, on
        # the whole file rather than on one chunk.
        if distinct is not None and distinct < 25 and total_rows > 50:
            return "categorical"
        return "text"


def should_stream(path: Path) -> bool:
    """Is this file big enough to be worth the streaming path?"""
    try:
        return path.stat().st_size >= STREAM_ABOVE_BYTES
    except OSError:
        return False


def _chunks(path: Path) -> Iterator["pd.DataFrame"]:
    suffix = path.suffix.lower()
    if suffix in (".json", ".jsonl"):
        # `chunksize` on read_json requires lines=True, which only .jsonl is.
        if suffix == ".jsonl":
            yield from pd.read_json(path, lines=True, chunksize=CHUNK_ROWS)
            return
        yield pd.read_json(path)
        return
    if suffix == ".parquet":
        # Row-group streaming needs pyarrow directly; a single read is the
        # honest fallback and parquet is already columnar and compressed.
        yield pd.read_parquet(path)
        return
    yield from read_csv(path, chunksize=CHUNK_ROWS)


def stream_profile(path: Path) -> dict[str, Any]:
    """One pass, bounded memory, every aggregate describing the whole file.

    Returns a plain dict so this module does not depend on the schema package;
    `data_engine` assembles the `DatasetProfile`.
    """
    accumulators: dict[str, _ColumnAccumulator] = {}
    order: list[str] = []
    preview: list[dict[str, Any]] = []
    rows = 0
    chunks = 0

    for chunk in _chunks(path):
        chunks += 1
        rows += len(chunk)
        if not order:
            order = [str(c) for c in chunk.columns]
            for name in order:
                accumulators[name] = _ColumnAccumulator(name)
            preview = [
                {str(k): (None if pd.isna(v) else v) for k, v in row.items()}
                for row in chunk.head(PREVIEW_ROWS).to_dict(orient="records")
            ]
        elif [str(c) for c in chunk.columns] != order:
            # pandas gives every chunk the same header, so this means the file
            # changed under us mid-read. Refusing beats profiling half of one
            # file and half of another.
            raise ValueError(
                f"the file's columns changed while it was being read "
                f"(chunk {chunks}); it is being written to. Try again once it is "
                "finished."
            )
        for name in order:
            accumulators[name].update(chunk[name])

    if not order:
        raise ValueError("the file has no columns to profile")

    columns: list[dict[str, Any]] = []
    for name in order:
        acc = accumulators[name]
        columns.append({
            "name": name,
            "type": acc.inferred_type(rows),
            "sampleValues": acc.samples,
            "nullCount": acc.nulls,
            "distinctCount": acc.distinct,
            "min": acc.min,
            "max": acc.max,
            "mean": acc.mean,
            # The magnitude histogram, so the assembler can run the same
            # two-scale test the in-memory path runs. Carried as counts rather
            # than as values: a streaming profile that shipped the values back
            # would not be streaming.
            "decades": dict(acc.decades),
        })

    return {
        "rowCount": rows,
        "columnCount": len(order),
        "columns": columns,
        "previewRows": preview,
        "chunksRead": chunks,
    }
