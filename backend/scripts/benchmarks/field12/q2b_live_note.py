"""Q2b -- the LIVE `_workspace_triage_note`, on a workspace whose only table
is legitimately named `gold_prices.csv`.

Calls `app.engines.agent_loop._workspace_triage_note` itself, not a copy of its
predicate, so what is printed is the exact text the model is handed before its
first decision. No provider call.

Gate 2 domain: TENTERGROUND (`tenter_id hooking_frame stretch_pct
cloth_mass_kg tenter_hours racked_on`, 0 hits four ways).
"""
from __future__ import annotations

import os
import pathlib
import sys
import uuid

sys.path.insert(0, os.getcwd())
from app.engines import workspace_tools as wt          # noqa: E402
from app.engines.agent_loop import _workspace_triage_note  # noqa: E402

OUT = pathlib.Path("scripts/benchmarks/field12/q2b_note.txt")

ROWS = (
    "tenter_id,hooking_frame,stretch_pct,cloth_mass_kg,tenter_hours,racked_on\n"
    "T-1,Wrayburn,3.4,41.2,6,2026-03-02\n"
    "T-2,Stidcombe,5.1,38.7,7,2026-03-03\n"
    "T-3,Helmsby,4.0,44.9,5,2026-03-04\n"
)

ASK = ("These are our cloth-drying runs. Which hooking frame stretches most, "
       "and by how much?")


def main() -> int:
    blocks = []
    for label, files in (
        # ONE table, legitimately named. Nothing here is superseded.
        ("only_table_is_called_gold", {
            "data/gold_prices.csv": ROWS,
            "note.txt": "Use the cloth-drying export. Report the top frame "
                        "and the margin over the next one.\n",
        }),
        # The same workspace with a genuinely stale sibling, to show the flag
        # working as designed -- and to show it cannot tell them apart.
        ("good_and_stale_both_flagged", {
            "data/gold_prices.csv": ROWS,
            "data/tenterground_v1.csv": ROWS,   # the ACTUALLY superseded one
            "note.txt": "Ignore tenterground_v1.csv, it was the draft.\n",
        }),
    ):
        pid = f"field12-{label}-{uuid.uuid4().hex[:6]}"
        root = wt.project_root(pid)
        for rel, body in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
        note = _workspace_triage_note(pid, ASK)
        blocks.append(f"===== {label} =====\n{note}\n")
        print(blocks[-1])
    OUT.write_text("\n".join(blocks), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
