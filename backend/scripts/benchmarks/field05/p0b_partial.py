"""READ-ONLY. What a `partial` run actually holds, key by key (claim 3), and
whether any run ever filed an objective contract (claim 1).

`p0_survey` found `objectiveContract` in 0 of 291 runs and an empty `answer` in
36 of 38 partials. Both need the state blob opened rather than probed for one
key, because a fact written under a different spelling would read as absent.
"""
from __future__ import annotations

import collections
import json
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.getcwd())
from corpus import live_db  # noqa: E402


def main() -> None:
    c = sqlite3.connect("file:" + live_db().as_posix() + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    runs = c.execute(
        "SELECT id, project_id, status, objective, state, error, started_at, finished_at "
        "FROM runs ORDER BY started_at").fetchall()

    print("first run:", runs[0]["started_at"], "last run:", runs[-1]["started_at"])

    # Which keys exist on partial runs, and what carries the work.
    per_status = collections.defaultdict(collections.Counter)
    for r in runs:
        try:
            st = json.loads(r["state"] or "{}")
        except Exception:
            st = {}
        if isinstance(st, dict):
            for k in st:
                per_status[r["status"]][k] += 1
    for status in ("partial", "failed", "complete"):
        n = sum(1 for r in runs if r["status"] == status)
        print(f"\n== {status} ({n}) keys ==")
        print([(k, v) for k, v in per_status[status].most_common()
               if k in ("answer", "steps", "findings", "objective", "objectiveContract",
                        "stoppedReason", "stoppedExplanation", "research_program_state",
                        "is_complete", "error", "partial", "gate", "bindings")]
              or per_status[status].most_common(12))

    # Every spelling of a contract anywhere in the blob.
    hits = 0
    for r in runs:
        blob = r["state"] or ""
        if "objectiveContract" in blob or '"answerType"' in blob:
            hits += 1
    print("\nruns whose state blob mentions objectiveContract/answerType at all:", hits, "of", len(runs))

    # Do the graph nodes carry it? api/runs.py:230 reads node out-attrs.
    try:
        rows = c.execute(
            "SELECT COUNT(*) FROM run_nodes WHERE attrs LIKE '%objective%'").fetchone()
        print("run_nodes whose attrs mention 'objective':", rows[0])
        rows = c.execute(
            "SELECT attrs FROM run_nodes WHERE attrs LIKE '%answerType%' LIMIT 3").fetchall()
        print("run_nodes carrying answerType:", len(rows))
    except sqlite3.Error as exc:
        print("run_nodes:", exc)

    # Partial runs: is the measured half anywhere?
    print("\n== the 38 partials, one line each ==")
    for r in runs:
        if r["status"] != "partial":
            continue
        try:
            st = json.loads(r["state"] or "{}")
        except Exception:
            st = {}
        st = st if isinstance(st, dict) else {}
        ans = str(st.get("answer") or "")
        steps = st.get("steps")
        nsteps = len(steps) if isinstance(steps, list) else 0
        db_steps = c.execute("SELECT COUNT(*) FROM steps WHERE run_id = ?", (r["id"],)).fetchone()[0]
        nodes = c.execute("SELECT COUNT(*) FROM run_nodes WHERE run_id = ?", (r["id"],)).fetchone()[0]
        print(f"  {r['id']:22s} ans={len(ans):5d} state.steps={nsteps:3d} "
              f"steps_tbl={db_steps:3d} nodes={nodes:4d} err={re.sub(r'\\s+',' ',(r['error'] or ''))[:70]}")


if __name__ == "__main__":
    main()
