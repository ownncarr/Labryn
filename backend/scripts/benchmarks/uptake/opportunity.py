"""How often does a run re-issue a call an earlier successful step already answered?

Read-only. Walks (a) the filed run artifacts under scripts/benchmarks and
(b) the step store, counting steps whose (tool, meaningful_args) fingerprint
matches an EARLIER OK step of the same run. That is the recompute opportunity:
the moment a persisted observation could be served instead of an execution.

Run:  .venv/Scripts/python.exe scripts/benchmarks/uptake/opportunity.py
"""
from __future__ import annotations
import ast, collections, glob, json, os, sqlite3, sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from app.engines.recovery import fingerprint  # noqa: E402


def _args(raw):
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        for parse in (json.loads, ast.literal_eval):
            try:
                v = parse(raw)
                if isinstance(v, dict):
                    return v
            except Exception:
                pass
    return {}


def scan(steps):
    """-> (n_steps, n_repeat_of_ok, n_repeat_identical_bytes, tools)"""
    seen = {}
    rep = ident = 0
    tools = collections.Counter()
    for s in steps:
        tool = str(s.get("tool") or "")
        ok = str(s.get("ok")).lower() in ("true", "1")
        fp = fingerprint(tool, _args(s.get("args")))
        obs = str(s.get("observation") or "")
        if fp in seen:
            rep += 1
            tools[tool] += 1
            if seen[fp].strip() == obs.strip():
                ident += 1
        elif ok:
            seen[fp] = obs
    return len(steps), rep, ident, tools


def main():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    tot = collections.Counter()
    tools = collections.Counter()
    runs_with = 0
    runs = 0
    per_run = []
    for path in sorted(glob.glob(os.path.join(root, "scripts", "benchmarks", "**", "*.json"), recursive=True)):
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        docs = doc if isinstance(doc, list) else [doc]
        for d in docs:
            if not isinstance(d, dict):
                continue
            steps = d.get("steps")
            if not isinstance(steps, list) or not steps:
                continue
            runs += 1
            n, rep, ident, t = scan(steps)
            tot["steps"] += n; tot["rep"] += rep; tot["ident"] += ident
            tools += t
            if rep:
                runs_with += 1
                per_run.append((os.path.basename(path), n, rep, ident))
    print("=== ARTIFACT CORPUS ===")
    print(f"run-units {runs}   steps {tot['steps']}")
    print(f"steps repeating an earlier OK call   {tot['rep']}  ({100*tot['rep']/max(tot['steps'],1):.1f}%)")
    print(f"  ...of which byte-identical result  {tot['ident']}")
    print(f"run-units with >=1 such repeat       {runs_with} of {runs}  ({100*runs_with/max(runs,1):.0f}%)")
    print("by tool:", tools.most_common(12))
    for r in sorted(per_run, key=lambda x: -x[2])[:12]:
        print(f"   {r[0]:46s} steps {r[1]:3d} repeats {r[2]:3d} identical {r[3]:3d}")

    db = os.path.join(root, "backend", ".labrynn", "labrynn.db")
    if not os.path.exists(db):
        db = os.path.join(root, ".labrynn", "labrynn.db")
    print("\n=== STORE", db, "===")
    if not os.path.exists(db):
        print("absent"); return
    cx = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    for t in ("runs", "run_nodes", "run_edges", "projects", "steps", "mem"):
        try:
            print(f"  {t:12s}", cx.execute(f"select count(*) from {t}").fetchone()[0])
        except Exception as e:
            print(f"  {t:12s} ?", e)
    cols = [r[1] for r in cx.execute("pragma table_info(steps)")]
    print("  steps columns:", cols)
    by_run = collections.defaultdict(list)
    for row in cx.execute("select * from steps order by rowid"):
        d = dict(zip(cols, row))
        blob = d.get("data") or d.get("payload") or d.get("json") or ""
        try:
            rec = json.loads(blob) if isinstance(blob, str) else {}
        except Exception:
            rec = {}
        act = rec.get("agentAction") or {}
        by_run[d.get("run_id")].append({
            "tool": act.get("tool") or rec.get("tool"),
            "args": act.get("args") or rec.get("args"),
            "ok": rec.get("ok", act.get("ok", True)),
            "observation": act.get("observation") or rec.get("stdout") or "",
        })
    st = collections.Counter(); stools = collections.Counter(); rw = 0
    for rid, steps in by_run.items():
        n, rep, ident, t = scan(steps)
        st["steps"] += n; st["rep"] += rep; st["ident"] += ident; stools += t
        rw += bool(rep)
    print(f"  runs with step rows {len(by_run)}   steps {st['steps']}")
    print(f"  repeats {st['rep']}  identical {st['ident']}  runs with >=1 repeat {rw}")
    print("  by tool:", stools.most_common(10))


if __name__ == "__main__":
    main()
