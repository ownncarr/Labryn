import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Sequence
import pandas as pd
import numpy as np

import logging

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
            return _profile_cached(
                str(path.resolve()), stat.st_mtime_ns, stat.st_size
            ).model_copy(deep=True)
        except OSError:
            return cls._profile_uncached(path)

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
            df = pd.read_csv(path)
        total_rows = len(df)

        columns_profile: list[ColumnProfile] = []
        for col_name in df.columns:
            col_series = df[col_name]
            col_type = cls._infer_column_type(col_series)
            null_count = int(col_series.isna().sum())
            distinct_count = int(col_series.nunique(dropna=True))
            sample_vals = [
                str(v) if not pd.isna(v) else "null"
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

            columns_profile.append(
                ColumnProfile(
                    name=str(col_name),
                    type=col_type,
                    sampleValues=sample_vals,
                    nullCount=null_count,
                    distinctCount=distinct_count,
                    min=min_val,
                    max=max_val,
                    mean=round(mean_val, 2) if mean_val is not None else None,
                )
            )

        # Detect likely target candidate
        target_cand = cls._detect_target_candidate(df.columns.tolist())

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
            targetCandidate=target_cand,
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
        profile.targetCandidate = cls._detect_target_candidate(
            [c.name for c in profile.columns]
        )
        return profile

    @classmethod
    def _infer_column_type(cls, series: pd.Series) -> ColumnDataType:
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

    @classmethod
    def _detect_target_candidate(cls, columns: list[str]) -> Optional[str]:
        for col in columns:
            normalized = col.lower().strip().replace(" ", "_").replace("-", "_")
            if normalized in cls.TARGET_KEYWORDS:
                return col
        for col in columns:
            normalized = col.lower()
            if any(k in normalized for k in cls.TARGET_KEYWORDS):
                return col
        return columns[-1] if columns else None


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


def _cols(df: pd.DataFrame, requested) -> list[str]:
    """Resolve a column list, failing loudly on a name that is not there.

    A typo'd column silently dropped from a list is the same bug class as a
    target-column typo reported as 'no signal': the user acts on a result that
    was computed over different columns than they asked for.
    """
    if requested in (None, "", [], "*"):
        return list(df.columns)
    names = [requested] if isinstance(requested, str) else list(requested)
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
        mapping = _need(op, "map", "old->new column names")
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
        out = df.query(query)
        return out, f"query {query!r} kept {len(out)} of {len(df)} row(s)"

    @staticmethod
    def astype(df, op):
        mapping = _need(op, "map", "column -> numeric|datetime|string|category|boolean")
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
        right_path = (base_dir / right_name).resolve()
        try:
            right_path.relative_to(base_dir.resolve())
        except ValueError:
            raise TransformError(f"join right {right_name!r} escapes the dataset's directory")
        if not right_path.exists():
            raise TransformError(f"join right {right_name!r} does not exist")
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
        by = _cols(df, _need(op, "by", "grouping column(s)"))
        agg = _need(op, "agg", "column -> aggregation, e.g. amount: sum")
        _cols(df, list(agg))
        out = df.groupby(by, dropna=False, observed=True).agg(agg).reset_index()
        return out, {"by": by, "agg": agg}

    @staticmethod
    def sort(df, op):
        by = _cols(df, _need(op, "by", "column(s) to sort on"))
        asc = op.get("ascending", True)
        return df.sort_values(by=by, ascending=asc).reset_index(drop=True), {"by": by, "ascending": asc}


#: name -> verb. `join` is dispatched separately: it is the only op that needs
#: the dataset's directory, to resolve its right-hand file inside the project.
_OPS = {
    name: getattr(DataTransformer, name)
    for name in ("select", "drop", "rename", "filter", "astype", "dedupe", "impute",
                 "encode", "scale", "outliers", "pivot", "resample", "aggregate", "sort")
}

OP_NAMES = tuple(sorted(list(_OPS) + ["join"]))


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
    return pd.read_csv(path)


def sha256_file(path: Path | str, chunk: int = 1 << 20) -> str:
    """Content hash, truncated to 16 hex chars — enough to tell two files apart.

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
    return h.hexdigest()[:16]


def transform_dataset(
    dataset_path: str,
    ops: list[dict[str, Any]],
    output_path: Optional[str] = None,
) -> dict[str, Any]:
    """Apply typed operations to a dataset and write the result.

    Returns a full record of what happened — one entry per op with the row and
    column counts either side of it, plus the fitted constants where an op has
    them (scale, encode, outliers). That record is the difference between a
    transformation and a script: it can be shown, checked and replayed.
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

    for i, raw in enumerate(ops):
        if not isinstance(raw, dict):
            raise TransformError(f"op {i} is not an object")
        name = str(raw.get("op") or "").strip()
        if name == "join":
            df, detail = DataTransformer.join(df, raw, base_dir)
        elif name in _OPS:
            before_cols = list(df.columns)
            df, detail = _OPS[name](df, raw)
            del before_cols
        else:
            raise TransformError(f"unknown op {name!r}; available: {list(OP_NAMES)}")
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

    out_name = str(output_path or f"{source.stem}__transformed.csv")
    if Path(out_name).is_absolute() or ".." in Path(out_name).parts:
        raise TransformError("output_path must be a simple relative file name")
    target = (base_dir / out_name).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".parquet":
        df.to_parquet(target, index=False)
    else:
        df.to_csv(target, index=False)

    return {
        "sourcePath": str(source.resolve()),
        "outputPath": str(target),
        "rowsIn": start_rows,
        "rowsOut": len(df),
        "columnsIn": start_cols,
        "columnsOut": len(df.columns),
        "columns": [str(c) for c in df.columns],
        "operations": log,
        "outputSha256": sha256_file(target),
    }


# ===========================================================================
# THE CANONICAL ORDER-COLUMN DETECTOR
# ===========================================================================
# ONE definition of "which column orders these rows in time", detected by
# PARSING THE VALUES.
#
# What it replaces, and why. `model_engine._detect_time_column` accepted a
# column only if it was datetime dtype OR its NAME contained one of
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

_YEAR_LO, _YEAR_HI = 1800, 2200

#: Units whose only evidence is a range, so they must earn it. See above.
_AMBIGUOUS_UNITS = ("year", "epoch_seconds", "epoch_millis")

#: The smallest step between two distinct clock readings that is a calendar
#: unit rather than a counter increment.
_EPOCH_TICK = {"epoch_seconds": 60, "epoch_millis": 60_000}


def _future_year() -> int:
    """The last year observed data may plausibly carry."""
    from datetime import date

    return date.today().year + 1


def _earned_clock(unit: str, vals: "pd.Series", monotone_frac: float) -> bool:
    """Does an ambiguous integer column carry positive evidence of being a clock?

    ``vals`` is the present sort key. Values only -- the column name is never
    consulted here, so two columns holding the same bytes cannot disagree.
    """
    if unit not in _AMBIGUOUS_UNITS:
        return True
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
    for unit, pattern, y_at, s_at in _order_patterns():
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
    if float(parsed.notna().mean()) < ORDER_COVERAGE:
        return None
    return parsed


def order_kind(series: pd.Series) -> Optional[dict[str, Any]]:
    """Describe one column as a time axis, or None.

    ``{"kind": "datetime"|"period", "unit", "coverage", "monotone_frac",
    "n_periods"}``. ``monotone_frac`` is a MEASUREMENT, not a gate: a caller
    that is going to sort the rows itself wants the column even when the file
    arrives shuffled, and a caller that is only warning about look-ahead
    leakage wants to know that it arrived shuffled.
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
            try:
                key = pd.to_datetime(s, errors="coerce", format="mixed")
            except Exception:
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
    if not _earned_clock(unit, vals, monotone_frac):
        return None
    return {
        "kind": kind,
        "unit": unit,
        "coverage": round(coverage, 6),
        "monotone_frac": monotone_frac,
        "n_periods": int(vals.nunique()),
    }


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
) -> Optional[dict[str, Any]]:
    """The column that orders these rows in time, or None. THE canonical detector.

    ``{"column", "kind", "unit", "coverage", "monotone_frac", "n_periods"}``.
    Candidates are ranked by ``monotone_frac`` first (a column the file is
    already sorted by is the axis the file was built on), then by how many
    distinct periods it carries, then by a name hint, then by column position --
    so the answer does not depend on which of two identical columns comes first.
    """
    skip = {str(c) for c in exclude}
    best: Optional[dict[str, Any]] = None
    best_rank = None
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
        if best_rank is None or rank > best_rank:
            best, best_rank = {"column": str(col), **info}, rank
    return best
