"""GATE 3, questions 1 and 2: how often a recorded ask names a time axis the
guard refuses, and WHICH guard refused it.

Reads a PINNED COPY of the store (never the live file: two other agents write
to it) and every stored dataset profile, replays `context_engine.order_columns`
over each profile column, and classifies every rejection into the three classes
the brief names apart:

  refused:min_distinct    the ORDER_MIN_DISTINCT floor (a constant column)
  refused:out_of_range    a value pandas parsed to a year outside 1800-2200
  refused:unearned_parse  a parse the century/monotone corroboration rejected
  refused:no_key          the canonical detector made no key at all
  refused:four_digit_id   four digits, one distinct value per row

Run:  python scripts/benchmarks/timeaxis/measure_refusals.py <snapshot.db>
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import sys
from collections import Counter

sys.path.insert(0, ".")

from app.engines.context_engine import _order_coverage, order_columns  # noqa: E402
from app.engines.data_engine import ORDER_MIN_DISTINCT, _refused  # noqa: E402

LOG = "labrynn.data_engine"


class _Catch(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


CATCH = _Catch()
logging.getLogger(LOG).addHandler(CATCH)
logging.getLogger(LOG).setLevel(logging.WARNING)
logging.getLogger(LOG).propagate = False

# MEASUREMENT-ONLY vocabulary. This never reaches the harness; it exists to
# count how many recorded asks use temporal language at all.
TIME_WORDS = re.compile(
    r"\b(over time|trend|trends|forecast|season|seasonal|monthly|yearly|annual|"
    r"time series|timeseries|by year|by month|per year|per month|growth|"
    r"year over year|earliest|latest|chronolog\w*)\b", re.I)


def classify(col: dict, rows) -> tuple[str, str]:
    """(verdict, detail) for one profile column, mirroring order_columns exactly."""
    name = str(col.get("name") or "")
    if not name:
        return "skipped", "no name"
    distinct = col.get("distinctCount")
    if isinstance(distinct, int) and distinct < ORDER_MIN_DISTINCT:
        return "refused:min_distinct", "distinctCount=%s" % distinct
    dtype = str(col.get("type") or col.get("dtype") or "").lower()
    if "date" in dtype or "time" in dtype:
        return "accepted", "declared by the profiler"
    samples = [str(v).strip() for v in (col.get("sampleValues") or []) if str(v).strip()]
    if not samples:
        return "skipped", "no samples"
    # `_refused` is an lru_cache: one sentence per process. Cleared per column so
    # this probe sees every refusal, not only the first of each wording.
    _refused.cache_clear()
    before = len(CATCH.lines)
    coverage = _order_coverage(samples, name)
    said = CATCH.lines[before:]
    if coverage < 1.0:
        if any("outside" in s for s in said):
            return "refused:out_of_range", said[-1]
        if any("refused as a time axis" in s for s in said):
            return "refused:unearned_parse", said[-1]
        return "refused:no_key", "coverage=%s samples=%s" % (coverage, samples[:3])
    if all(len(s) == 4 and s.isdigit() for s in samples):
        d, n = col.get("distinctCount"), rows
        if isinstance(d, int) and isinstance(n, int) and n and d >= n:
            return "refused:four_digit_id", "distinct=%s rows=%s" % (d, n)
    return "accepted", "parsed from the values"


def main(db: str) -> None:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    verdicts: Counter = Counter()
    refused: list[tuple] = []
    profiles = 0
    for row in conn.execute("SELECT id, dataset_profile FROM projects"):
        raw = row["dataset_profile"]
        if not raw:
            continue
        try:
            prof = json.loads(raw)
        except Exception:
            continue
        if not isinstance(prof, dict) or not prof.get("columns"):
            continue
        profiles += 1
        rows = prof.get("rowCount")
        order_columns(prof)
        for col in prof["columns"]:
            if not isinstance(col, dict):
                continue
            v, detail = classify(col, rows)
            verdicts[v] += 1
            if v.startswith("refused"):
                refused.append((row["id"], str(col.get("name")), v, detail))

    print("profiles replayed: %d" % profiles)
    print("--- column verdicts (every column of every stored profile) ---")
    for k, n in verdicts.most_common():
        print("%6d  %s" % (n, k))

    asks = [(r["id"], r["objective"] or "") for r in conn.execute(
        "SELECT id, objective FROM projects")]
    asks += [(r["project_id"], r["objective"] or "") for r in conn.execute(
        "SELECT project_id, objective FROM runs")]
    asks = [(p, o) for p, o in asks if o.strip()]
    by_project: dict = {}
    for pid, cname, v, d in refused:
        by_project.setdefault(pid, []).append((cname, v, d))

    hits = []
    temporal = 0
    for pid, text in asks:
        if TIME_WORDS.search(text):
            temporal += 1
        for cname, v, d in by_project.get(pid, []):
            if not cname:
                continue
            c = re.escape(cname)
            # "the user says so" = the ask puts the column in a TIME role, not
            # merely mentions it. Three shapes, measurement-only.
            axis = re.search(
                r"\b(by|per|over|across|against|sorted by|ordered by|versus|vs)\s+"
                + c + r"\b", text, re.I)
            astime = re.search(
                c + r"\b[^.]{0,40}\b(as|is|for)\s+(the\s+)?"
                r"(year|date|time|time axis|x-axis|clock)", text, re.I)
            near = re.search(r"\b" + c + r"\b", text, re.I) and TIME_WORDS.search(text)
            if axis or astime or near:
                shape = "axis-role" if axis else (
                    "named-as-time" if astime else "temporal-ask")
                hits.append((pid, cname, v, shape, text[:100].replace("\n", " ")))

    print("\n--- asks ---")
    print("recorded asks with text: %d" % len(asks))
    print("asks using temporal language at all: %d" % temporal)
    print("(ask, refused column) pairs where the ask puts it in a TIME role: %d"
          % len(hits))
    for h in hits[:30]:
        print("   ", h)

    print("\n--- distinct (class, column) pairs ---")
    seen: Counter = Counter()
    for pid, cname, v, d in refused:
        seen[(v, cname)] += 1
    print("distinct columns refused: %d" % len(seen))
    for (v, cname), n in seen.most_common():
        if v != "refused:no_key":
            print("%4d  %-26s %s" % (n, v, cname))
    print("--- a sample of each class ---")
    shown = set()
    for pid, cname, v, d in refused:
        if v in shown:
            continue
        shown.add(v)
        print("%-26s %-20s %s" % (v, cname, d[:120]))


if __name__ == "__main__":
    main(sys.argv[1])
