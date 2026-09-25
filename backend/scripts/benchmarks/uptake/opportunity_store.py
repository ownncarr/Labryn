"""Recompute-opportunity rate over the PINNED store snapshot (read-only copy)."""
from __future__ import annotations
import collections, json, os, sqlite3, sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from app.engines.recovery import fingerprint  # noqa: E402

DB = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SNAP_DB", "")


def scan(steps):
    seen, rep, ident, scrolled = {}, 0, 0, 0
    tools = collections.Counter()
    for i, s in enumerate(steps):
        tool = str(s.get("tool") or "")
        ok = bool(s.get("ok", True))
        args = s.get("args") if isinstance(s.get("args"), dict) else {}
        fp = fingerprint(tool, args)
        obs = str(s.get("observation") or "")
        if fp in seen:
            j, prev = seen[fp]
            rep += 1
            tools[tool] += 1
            if prev.strip() == obs.strip():
                ident += 1
            # the earlier observation had left the 2-newest-turn verbatim window
            if i - j > 2:
                scrolled += 1
        elif ok:
            seen[fp] = (i, obs)
    return len(steps), rep, ident, scrolled, tools


cx = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

# --- steps table -------------------------------------------------------
by_run = collections.defaultdict(list)
for run_id, seq, payload in cx.execute("select run_id, seq, payload from steps order by run_id, seq"):
    try:
        rec = json.loads(payload)
    except Exception:
        continue
    act = rec.get("agentAction") or {}
    by_run[run_id].append({
        "tool": act.get("tool") or rec.get("tool"),
        "args": act.get("args") or rec.get("args") or {},
        "ok": rec.get("ok", act.get("ok", True)),
        "observation": act.get("observation") or rec.get("stdout") or rec.get("observation") or "",
    })

# --- run_nodes (step nodes) --------------------------------------------
ncols = [r[1] for r in cx.execute("pragma table_info(run_nodes)")]
nodes = collections.defaultdict(list)
for row in cx.execute("select * from run_nodes"):
    d = dict(zip(ncols, row))
    if d.get("kind") != "step":
        continue
    try:
        meta = json.loads(d.get("meta") or "{}")
    except Exception:
        meta = {}
    nodes[d.get("run_id")].append((d.get("seq") if "seq" in d else 0, meta))

def report(label, groups):
    tot = collections.Counter(); tools = collections.Counter(); rw = 0
    for rid, steps in groups.items():
        n, rep, ident, scr, t = scan(steps)
        tot["steps"] += n; tot["rep"] += rep; tot["ident"] += ident; tot["scr"] += scr
        tools += t; rw += bool(rep)
    print(f"=== {label}: {len(groups)} runs, {tot['steps']} steps")
    print(f"    repeat-of-earlier-OK-call steps {tot['rep']}  ({100*tot['rep']/max(tot['steps'],1):.1f}%)")
    print(f"    ...byte-identical result        {tot['ident']}")
    print(f"    ...earlier obs had scrolled     {tot['scr']}")
    print(f"    runs with >=1                   {rw} ({100*rw/max(len(groups),1):.0f}%)")
    print("    by tool:", tools.most_common(10))

report("store.steps", by_run)
print("run_nodes kinds:", collections.Counter(r[0] for r in cx.execute("select kind from run_nodes")).most_common())
print("run_nodes columns:", ncols)
