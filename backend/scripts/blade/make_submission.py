"""Labrynn run JSON -> BLADE submission JSON.

Usage: blade_submit.py <blade_<name>_run.json> <out.json>

Pure translation. `analysis_spec` reads the analysis off the run; this only
reshapes it into the keys BLADE's schema declares. Anything the spec could not
recover is printed, never filled in.
"""
import json
import os
import sys

sys.path.insert(0, os.getcwd())
from app.engines import analysis_spec as aspec
from app.engines.analysis_spec import CONTROL, DV, IV, MODERATOR

run = json.load(open(sys.argv[1], encoding="utf-8"))
name = run["dataset"]
spec = aspec.from_steps(run["steps"], f"data/{name}.csv")

if spec is None:
    print(f"NO ANALYSIS: the run never completed a test_hypothesis "
          f"(status={run.get('status')} stopped={run.get('stopped')}).")
    print("detail:", run.get("detail") or "(none)")
    sys.exit(2)

by_role = {role: [v for v in spec.variables if v.role == role]
           for role in (IV, DV, CONTROL, MODERATOR)}
if not by_role[DV]:
    print("NO DEPENDENT VARIABLE: BLADE requires exactly one.")
    sys.exit(2)

dv = by_role[DV][0]
controls = [
    {"description": v.description, "columns": [v.column],
     "is_moderator": v.role == MODERATOR,
     "moderator_on": by_role[IV][0].column if v.role == MODERATOR and by_role[IV] else None}
    for v in by_role[CONTROL] + by_role[MODERATOR]
]

submission = {
    "dataset_name": name,
    "analyses": [{
        "cvars": {
            "ivs": [{"description": v.description, "columns": [v.column]}
                    for v in by_role[IV]],
            "dv": {"description": dv.description, "columns": [dv.column]},
            "controls": controls,
        },
        "transform_code": spec.transform_code,
        "m_code": spec.model_code,
    }],
}

with open(sys.argv[2], "w", encoding="utf-8") as f:
    json.dump(submission, f, indent=2)

print(spec)
print()
print("wrote", sys.argv[2])
