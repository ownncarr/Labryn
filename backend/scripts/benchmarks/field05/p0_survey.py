"""READ-ONLY survey of the live corpus, for claims 1, 2 and 3.

Answers, from the record rather than from a re-run:
  * how many recorded runs filed an objective contract at all, and on which
    route (claim 1: "the harness does not know what output was asked for");
  * what state the corpus actually records -- `runs.status`, step kinds, graph
    node kinds -- before deciding a state machine is absent (claim 2);
  * what a `partial` run carries, and whether the half that worked is named
    anywhere a reader could reach (claim 3).

`mode=ro`. Nothing here writes.
"""
from __future__ import annotations

import collections
import json
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.getcwd())

from corpus import live_db  # noqa: E402  (same directory)


def conn():
    return sqlite3.connect("file:" + live_db().as_posix() + "?mode=ro", uri=True)


def main() -> None:
    c = conn()
    c.row_factory = sqlite3.Row
    runs = c.execute("SELECT id, project_id, status, objective, state, error FROM runs").fetchall()
    print("runs:", len(runs))

    route = collections.Counter()
    contract = collections.Counter()
    contract_parsed = collections.Counter()
    slots = collections.Counter()
    for r in runs:
        kind = ("chat-chart" if r["id"].startswith("chat-chart-")
                else "chat-other" if r["id"].startswith("chat-")
                else "agent/graph")
        route[kind] += 1
        try:
            st = json.loads(r["state"] or "{}")
        except Exception:
            st = {}
        oc = st.get("objectiveContract") if isinstance(st, dict) else None
        has = isinstance(oc, dict)
        contract[(kind, has)] += 1
        if has:
            contract_parsed[bool(oc.get("parsed"))] += 1
            for k in ("answerType", "subjects", "aggregation", "select", "measure",
                      "unit", "outputFormat", "constraints", "grouping"):
                v = oc.get(k)
                empty = v in (None, "", (), [], "none", "prose", "account")
                slots[(k, "EMPTY" if empty else "filled")] += 1
    print("\nby route:", dict(route))
    print("objectiveContract present:", {f"{k[0]}/{k[1]}": v for k, v in contract.items()})
    print("  of those, parsed:", dict(contract_parsed))
    print("  slot fill (filled vs default/empty):")
    for k in ("answerType", "subjects", "aggregation", "select", "measure",
              "unit", "outputFormat", "constraints", "grouping"):
        print(f"    {k:14s} filled={slots[(k,'filled')]:3d}  empty/default={slots[(k,'EMPTY')]:3d}")

    # ---- claim 2: what state IS recorded -----------------------------
    print("\n-- runs.status --", dict(collections.Counter(r["status"] for r in runs)))
    stopped = collections.Counter()
    keys = collections.Counter()
    for r in runs:
        try:
            st = json.loads(r["state"] or "{}")
        except Exception:
            continue
        if not isinstance(st, dict):
            continue
        for k in st:
            keys[k] += 1
        sr = st.get("stoppedReason") or st.get("stopped_reason")
        if sr:
            stopped[sr] += 1
    print("state keys (top 25):", keys.most_common(25))
    print("stoppedReason:", dict(stopped))

    try:
        kinds = c.execute("SELECT kind, COUNT(*) FROM run_nodes GROUP BY kind").fetchall()
        print("run_nodes kinds:", [(k[0], k[1]) for k in kinds])
    except sqlite3.Error as exc:
        print("run_nodes:", exc)
    try:
        cols = [d[1] for d in c.execute("PRAGMA table_info(steps)").fetchall()]
        print("steps columns:", cols)
        tools = c.execute("SELECT tool, COUNT(*) FROM steps GROUP BY tool ORDER BY 2 DESC").fetchall()
        print("steps by tool:", [(t[0], t[1]) for t in tools][:20])
    except sqlite3.Error as exc:
        print("steps:", exc)

    # ---- claim 3: what a partial run leaves behind --------------------
    print("\n-- partial runs --")
    parts = [r for r in runs if r["status"] == "partial"]
    print("count:", len(parts))
    shown = 0
    for r in parts:
        try:
            st = json.loads(r["state"] or "{}")
        except Exception:
            st = {}
        ans = (st.get("answer") or "") if isinstance(st, dict) else ""
        if shown < 3:
            print("\n  id:", r["id"], "| err:", (r["error"] or "")[:160])
            print("  stoppedReason:", st.get("stoppedReason"))
            print("  answer[:600]:", re.sub(r"\s+", " ", str(ans))[:600])
            shown += 1
    lens = [len(str((json.loads(r["state"] or "{}") or {}).get("answer") or "")) for r in parts]
    print("\n  partial answers: empty=%d nonempty=%d" % (
        sum(1 for n in lens if n == 0), sum(1 for n in lens if n > 0)))

    print("\n-- failed runs --")
    fails = [r for r in runs if r["status"] == "failed"]
    ferr = collections.Counter((r["error"] or "")[:90] for r in fails)
    for k, v in ferr.most_common(10):
        print(f"  {v:3d}  {k}")
    fa = 0
    for r in fails:
        try:
            st = json.loads(r["state"] or "{}")
        except Exception:
            st = {}
        if isinstance(st, dict) and (st.get("answer") or st.get("steps")):
            fa += 1
    print("  failed runs carrying an answer or steps in state:", fa, "of", len(fails))


if __name__ == "__main__":
    main()
