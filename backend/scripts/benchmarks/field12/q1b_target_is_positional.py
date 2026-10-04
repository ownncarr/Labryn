"""Q1b -- the REAL invented subject: `columns[-1]`.

Q1 found that `orchestrator.py:641`'s "churn" default is nearly dead (the
profiler always sets the key, so `.get(k, default)` returns the key's value),
and that the live mechanism is `DataEngine._detect_target_candidate`
(`data_engine.py:297`), whose final line is

    return columns[-1] if columns else None

-- a POSITIONAL guess, published to the model as "Target candidate: X"
(`context_engine.py:796`) with nothing saying it is a guess.

Two domains, Gate 2 clean: TENTERGROUND and TUNDISH. Plus ordinary
non-benchmark column sets a real user would upload, because the point is what
happens off the fixtures.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())
from app.engines.data_engine import DataEngine  # noqa: E402

OUT = pathlib.Path("scripts/benchmarks/field12/q1b_result.json")

CASES = {
    # Gate-2 domains
    "tenterground": ["tenter_id", "hooking_frame", "stretch_pct",
                     "cloth_mass_kg", "tenter_hours", "racked_on"],
    "tundish": ["tundish_id", "teeming_shop", "dross_pct", "pour_mass_kg",
                "teem_hours", "poured_on"],
    # Ordinary files a real user uploads. None of these has an outcome column.
    "sales_export": ["order_id", "region", "units", "unit_price",
                     "order_date", "notes"],
    "sensor_log": ["device", "reading_c", "humidity_pct", "recorded_at"],
    "payroll": ["employee_id", "department", "gross_pay", "tax", "net_pay"],
    # Files whose LAST column is harmless but whose MIDDLE column trips the
    # substring loop -- the second failure mode.
    "freight": ["shipment_id", "lane", "conversion_factor", "cost_usd",
                "tonnes"],
    "qc_bench": ["batch", "target_mass_kg", "actual_mass_kg", "operator"],
    "warehouse": ["sku", "label_printer_id", "picks", "shift"],
    "support_desk": ["ticket_id", "queue", "status_code", "handled_min"],
    "lending": ["loan_id", "branch", "default_rate_pct", "principal"],
}


def main() -> int:
    out = {}
    for name, cols in CASES.items():
        pick = DataEngine._detect_target_candidate(cols)
        # which of the three rules fired
        exact = [c for c in cols if c.lower().strip().replace(" ", "_")
                 .replace("-", "_") in DataEngine.TARGET_KEYWORDS]
        substr = [c for c in cols
                  if any(k in c.lower() for k in DataEngine.TARGET_KEYWORDS)]
        rule = ("exact-keyword" if exact else
                "substring-keyword" if substr else "LAST COLUMN (positional)")
        out[name] = {
            "columns": cols,
            "targetCandidate": pick,
            "rule": rule,
            "published_to_model": f"Target candidate: {pick}",
            "is_an_outcome": False,  # none of these files has one
        }
    out["_summary"] = {
        "cases": len(CASES),
        "positional": sum(1 for k, v in out.items()
                          if k != "_summary" and v["rule"].startswith("LAST")),
        "substring_false_positive": sum(
            1 for k, v in out.items()
            if k != "_summary" and v["rule"] == "substring-keyword"),
        "cases_with_a_real_outcome_column": 0,
        "cases_where_the_harness_declined_to_name_one": sum(
            1 for k, v in out.items()
            if k != "_summary" and v["targetCandidate"] is None),
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out["_summary"], indent=2))
    for k, v in out.items():
        if k == "_summary":
            continue
        print(f"{k:14s} {v['rule']:26s} -> {v['targetCandidate']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
