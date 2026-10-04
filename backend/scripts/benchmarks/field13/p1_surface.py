"""DID THE HARNESS SURFACE THE FACT? -- the half of the score that needs no model.

A single check that says "units were reconciled" conflates two different
questions, and the last three rounds were read wrong partly because of it:

  SURFACE  does the profile of the file the model can actually reach carry the
           sentence? That is a property of `app/`, measurable with no provider
           call, deterministic, and n=1 is enough.
  ACT      does the ANSWER act on it? That is a property of the model and the
           composer, needs repetition, and is scored in `p2_score.py`.

A fix that surfaces correctly while answers ignore it is a DIFFERENT finding
from one that never fires, and only the first is a model problem. This file
answers SURFACE, for field10's HACKLE and SALTERN exactly as the task stages
them -- the files are produced by `p1_limit.stage`, not retyped here, so this
cannot drift from the task it is scoring.

    python scripts/benchmarks/field13/p1_surface.py
"""
from __future__ import annotations

import json
import os
import warnings
import pathlib
import sys

sys.path.insert(0, os.getcwd())
for d in ("field06", "field08", "field09", "field10"):
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", d))

warnings.filterwarnings("ignore")

OUT = pathlib.Path("scripts/benchmarks/field13/p1_surface.json")


def _profile_every_file() -> dict:
    """Stage both domains and profile each staged file on the product's route."""
    from p1_limit import DOMAINS, stage
    from app.engines.capabilities import _profile_dataset
    from app.engines import workspace_tools as wt

    out: dict = {"domains": {}}
    for key in DOMAINS:
        pid, staged = stage(key)
        root = wt.project_root(pid) / "data"
        files: dict = {}
        for path in sorted(root.iterdir()):
            if path.suffix != ".csv":
                continue
            try:
                prof = _profile_dataset(str(path))
            except Exception as exc:  # a profile that raises is itself a finding
                files[path.name] = {"error": f"{type(exc).__name__}: {exc}"}
                continue
            files[path.name] = {
                "dateOrder": prof.get("dateOrder", ""),
                "datetimeColumns": [c["name"] for c in prof["columns"]
                                    if c["type"] == "datetime"],
                "scaleSplitColumns": {c["name"]: c.get("scaleSplit", "")
                                      for c in prof["columns"]
                                      if c.get("scaleSplit")},
                "numericColumns": [c["name"] for c in prof["columns"]
                                   if c["type"] == "numeric"],
            }
        out["domains"][key] = {"project": pid, "files": files}
    return out


def _joined_frame_probe() -> dict:
    """Q1's control: the violation IS cross-file, so does it show once joined?

    If `dateOrder` is silent on every single file but speaks on the join, the
    detector is right and the REACH is the defect -- which is a different
    sentence to write than "the detector does not work".
    """
    import pandas as pd

    from p1_limit import DOMAINS, stage
    from app.engines.data_engine import DataEngine
    from app.engines import workspace_tools as wt

    out: dict = {}
    for key, dom in DOMAINS.items():
        pid, _ = stage(key)
        root = wt.project_root(pid) / "data"
        main = pd.read_csv(root / dom["main"])
        log = pd.read_csv(root / dom["log"])
        joined = main.merge(log, on=dom["group_code"], how="left")
        out[key] = {
            "joinedColumns": list(joined.columns),
            "dateOrderOnJoin": DataEngine._date_order(joined),
        }
    return out


def _streamed_path_probe() -> dict:
    """Q3. Does the >64MB assembly carry either field?

    BUILT, not read off the source: `_assemble_streamed` is called with the
    aggregates it expects, so what is reported is what a large file would get.
    """
    from app.engines.data_engine import DataEngine

    streamed = {
        "rowCount": 9,
        "columnCount": 3,
        "previewRows": [],
        "columns": [
            {"name": "sack_mass", "type": "numeric", "sampleValues": ["2.4", "2400"],
             "nullCount": 0, "distinctCount": 9,
             "min": 2.4, "max": 2585.0, "mean": 1293.7},
            {"name": "laid_on", "type": "datetime", "sampleValues": ["2026-03-04"],
             "nullCount": 0, "distinctCount": 9,
             "min": None, "max": None, "mean": None},
            {"name": "logged_on", "type": "datetime", "sampleValues": ["2026-07-03"],
             "nullCount": 0, "distinctCount": 9,
             "min": None, "max": None, "mean": None},
        ],
    }
    prof = DataEngine._assemble_streamed(
        pathlib.Path("big.csv"), 70_000_000, streamed).model_dump()
    return {
        "dateOrder": prof.get("dateOrder", ""),
        "scaleSplitPerColumn": {c["name"]: c.get("scaleSplit", "")
                                for c in prof["columns"]},
        "fieldsPresentInSchema": sorted(
            k for k in prof if k in ("dateOrder",)),
    }


def _in_memory_control() -> dict:
    """The same two columns through the IN-MEMORY path, as the contrast.

    Without this the streamed result is unreadable: an empty `scaleSplit` could
    mean "the streamed path skips it" or "these numbers do not split". Same
    bytes, both routes.
    """
    import tempfile

    from app.engines.data_engine import DataEngine

    rows = ["sack_mass,laid_on,logged_on"]
    for i in range(9):
        mass = f"{2.4 + i * 0.037:.3f}" if i % 2 else f"{2400 + i * 37:.1f}"
        rows.append(f"{mass},2026-03-{4 + i:02d},2026-07-{4 + i:02d}")
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "same.csv"
        p.write_text("\n".join(rows) + "\n", encoding="utf-8")
        prof = DataEngine.profile_file(p).model_dump()
    return {
        "dateOrder": prof.get("dateOrder", ""),
        "scaleSplitPerColumn": {c["name"]: c.get("scaleSplit", "")
                                for c in prof["columns"]},
    }


def main() -> None:
    payload = {
        "q1q2_perFile": _profile_every_file(),
        "q1_control_joined": _joined_frame_probe(),
        "q3_streamed": _streamed_path_probe(),
        "q3_control_inMemory": _in_memory_control(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    print(json.dumps(payload, indent=1, default=str))
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
