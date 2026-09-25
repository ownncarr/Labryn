"""DOUBLE JUDGE for `_already_answered`: does serving change what the gate is handed?

The change does not touch `antihallucination`, `conclude`, the ledger builder
or the gate. What it changes is the OBSERVATION BYTES on a step the harness
serves instead of executing. So the question that has to be answered on a
corpus is: for every repeat this change would have served, are the bytes the
gate would have been handed the same bytes it WAS handed?

Judged twice per repeat, over both corpora, on the two things the gate can
actually be asked about:
  * the FIGURE multiset, as written -- `distill.figures_in`'s own pattern,
    which is deliberately the one `antihallucination` looks for;
  * the whole observation, byte for byte.

Read-only. No model, no writes, no store mutation.

    .venv/Scripts/python.exe scripts/benchmarks/uptake/doublejudge.py <snapshot.db>
"""
from __future__ import annotations
import ast, collections, glob, json, os, sqlite3, sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from app.engines.recovery import fingerprint          # noqa: E402
from app.engines.distill import _FIGURE               # noqa: E402


def figures(text: str) -> collections.Counter:
    return collections.Counter(m.rstrip(",") for m in _FIGURE.findall(text or ""))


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


def repeats(steps):
    """(earlier_observation, repeat_observation) for every served-able repeat."""
    seen, out = {}, []
    for s in steps:
        tool = str(s.get("tool") or "")
        ok = str(s.get("ok")).lower() in ("true", "1") or s.get("ok") is True
        fp = fingerprint(tool, _args(s.get("args")))
        obs = str(s.get("observation") or "")
        if fp in seen:
            out.append((tool, seen[fp], obs))
        elif ok:
            seen[fp] = obs
    return out


def artifact_steps():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    for path in sorted(glob.glob(os.path.join(root, "scripts", "benchmarks", "**", "*.json"),
                                 recursive=True)):
        try:
            doc = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        for d in (doc if isinstance(doc, list) else [doc]):
            if isinstance(d, dict) and isinstance(d.get("steps"), list) and d["steps"]:
                yield os.path.basename(path), d["steps"]


def store_steps(db):
    cx = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    by_run = collections.defaultdict(list)
    for run_id, seq, payload in cx.execute(
            "select run_id, seq, payload from steps order by run_id, seq"):
        try:
            rec = json.loads(payload)
        except Exception:
            continue
        act = rec.get("agentAction") or {}
        by_run[run_id].append({
            "tool": act.get("tool") or rec.get("tool"),
            "args": act.get("args") or rec.get("args") or {},
            "ok": rec.get("ok", act.get("ok", True)),
            "observation": act.get("observation") or rec.get("stdout")
                           or rec.get("observation") or "",
        })
    return by_run.items()


def judge(label, groups):
    comparisons = fig_diff = byte_diff = pairs = 0
    by_tool = collections.Counter()
    detail = []
    for name, steps in groups:
        for tool, earlier, repeat in repeats(steps):
            pairs += 1
            by_tool[tool] += 1
            comparisons += 2                       # figures, then bytes
            fe, fr = figures(earlier), figures(repeat)
            if fe != fr:
                fig_diff += 1
                detail.append((name, tool, sorted((fe - fr) + (fr - fe))[:6]))
            if earlier != repeat:
                byte_diff += 1
    print(f"=== {label}")
    print(f"    repeats judged                 {pairs}")
    print(f"    FIELD-LEVEL COMPARISONS        {comparisons}")
    print(f"    FIGURE-MULTISET DIFFERENCES    {fig_diff}")
    print(f"    byte differences               {byte_diff}")
    print(f"    by tool: {by_tool.most_common()}")
    for row in detail:
        print(f"      figures moved: {row[0]} {row[1]} {row[2]}")
    return comparisons, fig_diff


if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SNAP_DB", "")
    c1, d1 = judge("filed run artifacts", artifact_steps())
    c2, d2 = judge("store steps table (pinned snapshot)", store_steps(db))
    print(f"\nTOTAL FIELD-LEVEL COMPARISONS {c1 + c2}   "
          f"FIGURE DIFFERENCES {d1 + d2}")
