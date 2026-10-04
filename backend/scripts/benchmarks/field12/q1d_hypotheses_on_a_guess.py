"""Q1d -- what the run PRE-REGISTERS when the target is the positional guess.

`investigation.py:280` reads `targetCandidate` with no default and no
disclosure, and feeds it straight to `rank_candidate_signals`. Q1b showed the
candidate is `columns[-1]` on any file without an outcome keyword. This probe
asks what hypotheses the run then commits to.

Gate 2 domain: TENTERGROUND. No provider call (`form_hypotheses` is the
measured path, not the model path).
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile

sys.path.insert(0, os.getcwd())
from app.engines.data_engine import DataEngine          # noqa: E402
from app.engines.investigation import InvestigationEngine  # noqa: E402

OUT = pathlib.Path("scripts/benchmarks/field12/q1d_result.json")

# A file with NO outcome column. Last column is a date; there is also a
# free-text column, so both positional outcomes are exercised.
HEADER = ("tenter_id,hooking_frame,stretch_pct,cloth_mass_kg,tenter_hours,"
          "racked_on")
ROWS = [f"T-{i},{['Wrayburn','Stidcombe','Helmsby'][i%3]},"
        f"{3.0+(i%7)*0.3:.2f},{38+(i%11)*0.8:.2f},{4+(i%4)},"
        f"2026-03-{(i%27)+1:02d}" for i in range(120)]

HEADER_TEXT = ("tenter_id,hooking_frame,stretch_pct,cloth_mass_kg,"
               "tenter_hours,inspector_note")
ROWS_TEXT = [r.rsplit(",", 1)[0] + "," + ["passed", "re-racked", "ok"][i % 3]
             for i, r in enumerate(ROWS)]


def run(name: str, header: str, rows: list[str]) -> dict:
    tmp = pathlib.Path(tempfile.mkdtemp()) / "tenterground.csv"
    tmp.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    profile = DataEngine.profile_file(tmp).model_dump()
    target = profile.get("targetCandidate")
    try:
        hyps = InvestigationEngine.generate_initial_hypotheses(
            objective="Which hooking frame stretches most, and by how much?",
            dataset_profile=profile,
            dataset_path=str(tmp),
        )
        err = None
    except Exception as exc:          # noqa: BLE001
        hyps, err = [], f"{type(exc).__name__}: {exc}"
    return {
        "file": name,
        "columns": header.split(","),
        "targetCandidate": target,
        "target_is_a_real_outcome": False,
        "error": err,
        "hypotheses": [
            {"statement": h.get("statement"),
             "target_feature": h.get("target_feature"),
             "status": h.get("status"),
             "discloses_that_the_target_is_a_guess":
                 "guess" in json.dumps(h, default=str).lower()
                 or "fallback" in json.dumps(h, default=str).lower()}
            for h in (hyps or [])[:5]
        ],
    }


def main() -> int:
    out = {"last_column_is_a_date": run("date_last", HEADER, ROWS),
           "last_column_is_free_text": run("text_last", HEADER_TEXT, ROWS_TEXT)}
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# --- APPENDED: the case that is not a dead end ----------------------------
# Q1b showed `payroll` -> targetCandidate `net_pay` (positional). A NUMERIC
# last column makes the associations computable, so the run does not refuse --
# it PRE-REGISTERS hypotheses about a column nobody nominated.
NUM_HEADER = ("tundish_id,teeming_shop,dross_pct,pour_mass_kg,teem_hours,"
              "reheat_minutes")
NUM_ROWS = [
    f"U-{i},{['Calderstone','Nethergate','Oxbarrow'][i%3]},"
    f"{1.0+(i%9)*0.2:.2f},{180+(i%13)*4:.1f},{3+(i%5)},{20+(i%17)+ (i%9)*2}"
    for i in range(140)
]


def main2() -> int:
    out = {"last_column_is_numeric_but_not_an_outcome":
           run("num_last", NUM_HEADER, NUM_ROWS)}
    p = pathlib.Path("scripts/benchmarks/field12/q1d_numeric_result.json")
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0
