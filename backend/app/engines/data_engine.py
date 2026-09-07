import os
from pathlib import Path
from typing import Any, Optional
import pandas as pd
import numpy as np

from app.schemas.dataset import ColumnDataType, ColumnProfile, DatasetProfile


class DataEngine:
    """Ingestion, schema profiling, cleaning, and dataset transformation engine."""

    TARGET_KEYWORDS = [
        "churn", "churned", "is_churn", "target", "label", "status",
        "converted", "conversion", "outcome", "default", "attrition"
    ]

    @classmethod
    def profile_file(cls, file_path: str | Path) -> DatasetProfile:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        file_size = os.path.getsize(path)
        ext = path.suffix.lower()

        if ext == ".csv":
            df = pd.read_csv(path, nrows=5000)
            total_rows = sum(1 for _ in open(path, "r", encoding="utf-8", errors="ignore")) - 1
        elif ext == ".parquet":
            df = pd.read_parquet(path)
            total_rows = len(df)
        elif ext in [".json", ".jsonl"]:
            df = pd.read_json(path)
            total_rows = len(df)
        else:
            df = pd.read_csv(path, nrows=5000)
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
    def _infer_column_type(cls, series: pd.Series) -> ColumnDataType:
        if pd.api.types.is_numeric_dtype(series):
            return "numeric"
        if pd.api.types.is_bool_dtype(series):
            return "boolean"
        if pd.api.types.is_datetime64_any_dtype(series):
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
