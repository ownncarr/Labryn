"""One delimiter decision for every engine reading a local delimited table."""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

import pandas as pd


def declared_roles(path: str | Path, columns: list[str]) -> dict[str, Any]:
    """Bind positional columns only when a same-stem sidecar explicitly names them."""
    path = Path(path)
    if columns != [f"column_{index + 1}" for index in range(len(columns))]:
        return {}
    sidecar = path.with_suffix(".names")
    if not sidecar.is_file() or sidecar.stat().st_size > 256_000:
        return {}
    content = sidecar.read_text(encoding="utf-8", errors="replace")
    declared_width = re.search(
        r"(?im)^\s*(?:number of )?(?:attributes|columns|fields)\s*:\s*(\d+)\b",
        content,
    )
    if declared_width and int(declared_width.group(1)) != len(columns):
        return {}
    numbered = {
        int(match.group(1)): match.group(2).strip()
        for match in re.finditer(r"(?m)^\s*(\d+)\)\s+([^\r\n]+)", content)
        if 1 <= int(match.group(1)) <= len(columns)
    }
    target = re.search(
        r"(?i)\b(?:predicting|target|outcome|label)\s+field\s+(\d+)\b",
        content,
    )
    target_index = int(target.group(1)) if target else None
    if target_index not in numbered:
        target_index = None
    excluded = [
        columns[index - 1]
        for index, label in sorted(numbered.items())
        if re.match(r"(?i)^(?:id|identifier|record\s*(?:id|number))\b", label)
    ]
    if not target_index and not excluded:
        return {}
    return {
        "target": columns[target_index - 1] if target_index else None,
        "excluded": excluded,
        "source": str(sidecar),
    }


def separator(path: str | Path) -> str:
    path = Path(path)
    if path.suffix.lower() == ".tsv":
        return "\t"
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as source:
        sample = source.read(32_768)
    if not sample.strip():
        return ","
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def _headerless_mixed_table(path: str | Path, delimiter: str) -> bool:
    """Recognise data rows, not arbitrary numeric column names, in mixed tables.

    This is intentionally narrow: all-numeric tables and short files can be
    ambiguous, so they keep their existing interpretation until specified.
    """
    with Path(path).open("r", encoding="utf-8-sig", errors="replace", newline="") as source:
        rows = list(csv.reader((next(source, "") for _ in range(3)), delimiter=delimiter))
    if len(rows) < 3 or len(rows[0]) < 8 or any(len(row) != len(rows[0]) for row in rows):
        return False

    def numeric(value: str) -> bool:
        try:
            float(value)
        except ValueError:
            return False
        return bool(value.strip())

    numeric_columns = [index for index, value in enumerate(rows[0]) if numeric(value)]
    if len(numeric_columns) < len(rows[0]) * 0.75 or len(numeric_columns) == len(rows[0]):
        return False
    if any(not numeric(row[index]) for row in rows[1:] for index in numeric_columns):
        return False
    text_columns = [index for index in range(len(rows[0])) if index not in numeric_columns]
    return all(
        not numeric(row[index]) and 0 < len(row[index].strip()) <= 8
        for row in rows[1:] for index in text_columns
    )


def read_csv(path: str | Path, **kwargs: Any) -> Any:
    if "sep" not in kwargs and "delimiter" not in kwargs:
        kwargs["sep"] = separator(path)
    if "header" not in kwargs and "names" not in kwargs and "skiprows" not in kwargs:
        delimiter = kwargs.get("sep", kwargs.get("delimiter"))
        if isinstance(delimiter, str) and len(delimiter) == 1:
            if _headerless_mixed_table(path, delimiter):
                kwargs["header"] = None
                with Path(path).open("r", encoding="utf-8-sig", errors="replace", newline="") as source:
                    width = len(next(csv.reader(source, delimiter=delimiter)))
                kwargs["names"] = [f"column_{index + 1}" for index in range(width)]
    return pd.read_csv(path, **kwargs)
