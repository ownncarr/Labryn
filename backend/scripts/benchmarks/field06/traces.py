"""Every AGENT trace this repository holds, from both places it keeps them.

Read-only. The live store is opened through a `mode=ro` URI so a probe that
imports this after repointing `LABRYNN_STATE_DIR` still reads the real corpus
and still cannot write it -- the same discipline as
`scripts/benchmarks/field05/corpus.py`, which is what proves the corpus did not
move across a session.

TWO SOURCES, kept apart on purpose:

  * `db`   -- `steps.payload.agentAction` in the live store. 49 agent runs
              (45 `loop-*`, 4 `run-*`) / 278 steps. This is what the
              ROADMAP audit counted.
  * `json` -- the benchmark run artifacts committed under
              `scripts/benchmarks/**/*.json` that carry a `steps` list of
              `{index, thought, tool, args, observation, ok, ...}`.
              44 runs / 286 steps.

They are NOT pooled by default: a DABstep run and a field run are different
populations and a pooled median hides which one moved. Every figure a probe
prints names its source.
"""
from __future__ import annotations

import glob
import json
import os
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]          # backend/
LIVE_DB = pathlib.Path(os.environ.get(
    "FIELD06_LIVE_DB",
    pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Labrynn" / "state" / "labrynn.db"))


def _ro(db: pathlib.Path) -> sqlite3.Connection:
    uri = "file:" + db.as_posix() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def db_runs() -> list[dict]:
    """Agent runs from the live store. Chat turns are excluded by construction:
    a `chat-*` run has no `agentAction` on its step payload."""
    conn = _ro(LIVE_DB)
    objectives = dict(conn.execute("SELECT id, objective FROM runs").fetchall())
    status = dict(conn.execute("SELECT id, status FROM runs").fetchall())
    states = dict(conn.execute("SELECT id, state FROM runs").fetchall())
    by_run: dict[str, list] = {}
    for run_id, seq, payload in conn.execute(
            "SELECT run_id, seq, payload FROM steps ORDER BY run_id, seq"):
        try:
            p = json.loads(payload)
        except Exception:
            continue
        act = p.get("agentAction")
        if not isinstance(act, dict) or not act.get("tool"):
            continue
        by_run.setdefault(run_id, []).append((seq, act))
    conn.close()
    out = []
    for run_id, pairs in by_run.items():
        pairs.sort(key=lambda kv: kv[0])
        st = {}
        try:
            st = json.loads(states.get(run_id) or "{}") or {}
        except Exception:
            st = {}
        out.append({
            "source": "db",
            "run_id": run_id,
            "objective": objectives.get(run_id) or "",
            "status": status.get(run_id) or "",
            "stopped": (st.get("stoppedReason") or st.get("stopped_reason")
                        or st.get("stopped") or ""),
            "answer": st.get("answer") or "",
            "state": st,
            "steps": [a for _, a in pairs],
        })
    return out


def json_runs() -> list[dict]:
    out = []
    for f in sorted(glob.glob(str(ROOT / "scripts" / "benchmarks" / "**" / "*.json"),
                              recursive=True)):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        steps = d.get("steps")
        if not (isinstance(steps, list) and steps
                and isinstance(steps[0], dict) and "tool" in steps[0]):
            continue
        out.append({
            "source": "json",
            "run_id": pathlib.Path(f).name,
            "objective": d.get("question") or d.get("task") or "",
            "status": d.get("status") or "",
            "stopped": d.get("stopped") or "",
            "answer": d.get("answer") or "",
            "state": d,
            "steps": steps,
        })
    return out


def all_runs() -> list[dict]:
    return db_runs() + json_runs()


if __name__ == "__main__":
    import collections
    runs = all_runs()
    by = collections.Counter(r["source"] for r in runs)
    print("runs", dict(by))
    for src in ("db", "json"):
        rs = [r for r in runs if r["source"] == src]
        n = [len(r["steps"]) for r in rs]
        n.sort()
        print(src, "runs", len(rs), "steps", sum(n),
              "median", n[len(n) // 2] if n else 0, "max", max(n) if n else 0)
    print("stopped", collections.Counter(r["stopped"] for r in runs))
