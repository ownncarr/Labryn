"""What `order_columns`' change costs the AFFORDANCE BLOCK, on three shapes.

The block is in the prompt and is paid against the observation budget, so a
change to the function that feeds it has to be priced. Run this in a detached
worktree at the base commit and again in the working tree and diff the output;
identical output means the block did not move.

    WORKSPACE_ROOT=<tmp> LABRYNN_STATE_DIR=<tmp> python \
        scripts/benchmarks/timeaxis/affordance_delta.py

Three shapes, chosen because they are the three answers `_ordering` can give:
an accepted clock, no clock at all, and a clock refused by a guard.
"""
from __future__ import annotations

import json
import logging
import sys

sys.path.insert(0, ".")
logging.getLogger("labrynn.data_engine").propagate = False

from app import store  # noqa: E402
from app.engines import affordances  # noqa: E402
from app.engines.agent_loop import ACTION_SCHEMA, estimate_tokens  # noqa: E402

TOOL_ENUM = ACTION_SCHEMA["properties"]["tool"]["enum"]


def col(name, type_, samples, distinct):
    return {"name": name, "type": type_, "sampleValues": samples,
            "distinctCount": distinct}


SHAPES = {
    "accepted-clock": {
        "fileName": "d.csv", "rowCount": 40, "columnCount": 2,
        "columns": [col("survey_year", "numeric", ["2019", "2020", "2021"], 5),
                    col("silt_depth_cm", "numeric", ["3", "4", "5"], 12)],
    },
    "no-clock-at-all": {
        "fileName": "d.csv", "rowCount": 40, "columnCount": 2,
        "columns": [col("shaft_grain", "numeric", ["310", "342", "298"], 12),
                    col("fletcher", "text", ["ida", "raj"], 2)],
    },
    "clock-refused-by-a-guard": {
        "fileName": "d.csv", "rowCount": 5000, "columnCount": 2,
        "columns": [col("survey_year", "numeric", ["2023", "2023", "2023"], 1),
                    col("groyne_ref", "numeric", ["4802", "4920", "4571"], 5000)],
    },
}


def main() -> None:
    for i, (label, profile) in enumerate(SHAPES.items()):
        pid = "shape-%d" % i
        store.upsert_project(pid, name=label, objective="how does it move",
                             dataset_profile=profile, dataset_path="d.csv")
        block = affordances.build(pid, tools=TOOL_ENUM, dataset_path="d.csv")
        print("%-26s bytes=%5d tokens=%4d" % (
            label, len(block.encode("utf-8")), estimate_tokens(block)))
        for line in block.splitlines():
            if "ORDERED IN TIME" in line or "NO DATASET PROFILE" in line:
                print("      | " + line.strip()[:120])


if __name__ == "__main__":
    main()
