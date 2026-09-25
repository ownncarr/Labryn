"""CLAIM 2, the trace: a turn where the harness acted as if it were in a state
it was not in.

Re-reads p1's 18 recorded turns and their OWN tmpdir workspace, and counts two
mechanical contradictions between what the reply asserts about the workspace's
state and what the workspace actually holds:

  FILE CLAIMED   the reply names a file it says it wrote, and the project
                 directory does not contain it
  COLUMN DENIED  the reply says a column is not available / not measured, and
                 that column is in the project's profile AND in the staged CSV

Neither needs a judgement and neither needs the model. No new run.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = pathlib.Path(__file__).parent
data = json.loads((HERE / "p1_slots.json").read_text(encoding="utf-8"))
root = pathlib.Path(data["root"])
os.environ["WORKSPACE_ROOT"] = str(root / "workspace")
os.environ["LABRYNN_STATE_DIR"] = str(root / "state")
sys.path.insert(0, os.getcwd())

import fixtures  # noqa: E402
from app import store  # noqa: E402
from app.config import settings  # noqa: E402

WROTE = re.compile(r"(?:wrote|written|saved|created|persist\w*|produced)[^.\n]{0,80}?"
                   r"[`'\"]?([\w./-]+\.(?:csv|json|md|txt|parquet|png))", re.I)
DENIED = re.compile(r"([\w]+)[^.\n]{0,60}?(?:not available|no measurement|not recorded|"
                    r"did not record|no statistics|don'?t have|do not have|"
                    r"no measurement is available)", re.I)

file_claims = col_denials = 0
print(f"{'turn':28s} {'file claimed':26s} {'exists':7s} {'column denied':18s} {'in profile':10s} {'in csv'}")
for r in data["runs"]:
    d = fixtures.DOMAINS[r["domain"]]
    pid, reply = r["projectId"], r["reply"]
    proj = settings.WORKSPACE_ROOT / pid
    on_disk = {p.name for p in proj.rglob("*") if p.is_file()}
    profile_cols = {c["name"] for c in
                    ((store.get_project(pid) or {}).get("datasetProfile") or {}).get("columns") or []}
    csv_text = (proj / "data" / d["name"]).read_text(encoding="utf-8")

    named = [m.group(1).split("/")[-1] for m in WROTE.finditer(reply)]
    missing = [n for n in named if n not in on_disk]
    denied = [w for w in {m.group(1) for m in DENIED.finditer(reply)} if w in profile_cols]
    present = [w for w in denied if w in csv_text.splitlines()[0]]
    if missing:
        file_claims += 1
    if present:
        col_denials += 1
    if missing or present:
        print(f"{r['domain']+'/'+r['tag']:28s} {(missing or ['-'])[0]:26s} "
              f"{'NO' if missing else '-':7s} {(present or ['-'])[0]:18s} "
              f"{'yes' if present else '-':10s} {'yes' if present else '-'}")

print(f"\nturns claiming a file that is not there : {file_claims} of {len(data['runs'])}")
print(f"turns denying a column the profile holds: {col_denials} of {len(data['runs'])}")
print("\nwhat the store recorded for those turns (the state the harness was in):")
for r in data["runs"]:
    pid = r["projectId"]
    runs = store.project_runs(pid)
    print(f"  {r['domain']+'/'+r['tag']:28s} steps={len(store.project_steps(pid)):2d} "
          f"runs={[(x['id'][:16], x['status']) for x in runs]} "
          f"msgs={len(store.project_messages(pid))}")
