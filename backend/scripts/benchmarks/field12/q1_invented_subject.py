"""Q1 -- does any path still INVENT a subject the data never named?

The planner's worked example is fixed (BUILD_DISCOVER claim E). This probe
tests the two survivors the brief names:

  A. `orchestrator.py:641`  target = dataset_profile.get("targetCandidate", "churn")
  B. `DataEngine.TARGET_KEYWORDS` leading with "churn"

Gate 2 domain: TENTERGROUND. `tenter_id hooking_frame stretch_pct
cloth_mass_kg tenter_hours racked_on Wrayburn Stidcombe Helmsby` -- 0 hits
`-riw` against ledgers/, backend/tests/, backend/scripts/, backend/app/.

No provider call. Everything here is a pure function of a profile dict.

    python scripts/benchmarks/field12/q1_invented_subject.py
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile

sys.path.insert(0, os.getcwd())

from app.engines.data_engine import DataEngine  # noqa: E402

OUT = pathlib.Path("scripts/benchmarks/field12/q1_result.json")

ROWS = [
    "tenter_id,hooking_frame,stretch_pct,cloth_mass_kg,tenter_hours,racked_on",
    "T-1,Wrayburn,3.4,41.2,6,2026-03-02",
    "T-2,Stidcombe,5.1,38.7,7,2026-03-03",
    "T-3,Helmsby,4.0,44.9,5,2026-03-04",
    "T-4,Wrayburn,3.9,40.1,6,2026-03-05",
]


def main() -> int:
    out: dict = {}

    tmp = pathlib.Path(tempfile.mkdtemp()) / "tenterground.csv"
    tmp.write_text("\n".join(ROWS) + "\n", encoding="utf-8")
    profile = DataEngine.profile_file(tmp).model_dump()

    # --- B. the keyword list on a real user's columns -----------------
    out["B_target_keywords"] = DataEngine.TARGET_KEYWORDS
    out["B_detected_on_tenterground"] = profile.get("targetCandidate")
    out["B_key_present_in_profile"] = "targetCandidate" in profile
    # The keyword that WOULD win if a real column happened to contain one.
    out["B_pick_is_keyword_ordered"] = {
        kw: DataEngine._detect_target_candidate(
            ["tenter_id", "hooking_frame", kw, "status"])
        for kw in ("outcome", "label", "churn")
    }

    # --- A. the orchestrator default, three ways the state can arrive --
    # Reproduce line 641 exactly rather than importing a graph node, so the
    # measurement is of the expression and not of a mock around it.
    def line_641(dataset_profile: dict):
        return dataset_profile.get("targetCandidate", "churn")

    out["A_profile_as_profiler_produces_it"] = line_641(profile)
    out["A_profile_key_absent"] = line_641({"fileName": "tenterground.csv"})
    out["A_profile_key_none"] = line_641({"targetCandidate": None})
    out["A_profile_empty"] = line_641({})

    # Does the value reach a STRING THE USER OR THE MODEL SEES?
    # orchestrator.py:647 ff. -> ContextEngine instruction, and :683 -> the
    # step title. Reproduce both format strings with each outcome.
    for name, target in (("from_profiler", out["A_profile_as_profiler_produces_it"]),
                         ("key_absent", out["A_profile_key_absent"])):
        out[f"A_instruction_{name}"] = (
            f"Test whether 'hooking_frame' is associated with '{target}' "
            "using an executed statistical test.")
        out[f"A_step_title_{name}"] = f"Test: hooking_frame vs {target}"

    # How every OTHER reader of the same key spells it, for comparison.
    out["A_other_readers"] = {
        "projects.py:2162": 'str(profile.get("targetCandidate") or "")',
        "orchestrator.py:463": 'dataset_profile.get("targetCandidate")',
        "investigation.py:280": 'dataset_profile.get("targetCandidate")',
        "context_engine.py:796": "profile.get('targetCandidate') or 'none detected'",
        "orchestrator.py:641": 'dataset_profile.get("targetCandidate", "churn")',
    }

    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
