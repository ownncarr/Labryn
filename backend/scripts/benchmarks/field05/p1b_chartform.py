"""Addendum to p1: the chart artifact's FORM.

`p1_slots.py` read `artifact["spec"]["form"]`; `engines/artifacts.py:204` puts
`form` at the TOP level of the artifact, so that column of the p1 table read
None and measured nothing. Re-derived here from the same two projects in p1's
own tmpdir store -- no new model call, no new run.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = pathlib.Path(__file__).parent
data = json.loads((HERE / "p1_slots.json").read_text(encoding="utf-8"))
root = pathlib.Path(data["root"])
os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
sys.path.insert(0, os.getcwd())

from app.api.projects import _artifacts_for  # noqa: E402
from app.config import state_root  # noqa: E402

print("store:", state_root() / "labrynn.db")
for r in data["runs"]:
    if r["tag"] != "chart-scatter":
        continue
    arts = _artifacts_for(r["projectId"])
    print(f"\n{r['domain']}  ask: {r['ask']}")
    print("  reply:", json.dumps(r["reply"]))
    for a in arts:
        print("  artifact:", {k: v for k, v in a.items() if k != "points"})
        pts = a.get("points") or []
        print("  points:", pts[:8], "…" if len(pts) > 8 else "", "n=", len(pts))
