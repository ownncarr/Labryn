import json, pathlib, collections, sqlite3
from app.engines.agent_loop import _SELF_CAPPING_TOOLS, MAX_OBSERVATION_CHARS, delivered, observation_cap
B = pathlib.Path("scripts/benchmarks")
lens = collections.Counter(); exact = []; tot = 0
def walk(steps, src):
    global tot
    for s in steps or []:
        t = s.get("tool"); o = s.get("observation") or ""
        if t in _SELF_CAPPING_TOOLS:
            tot += 1
            lens[len(o)] += 1
            if len(o) == MAX_OBSERVATION_CHARS: exact.append((src, s.get("index"), t))
for f in sorted(B.glob("*_run.json")) + sorted(B.glob("*_turns.json")):
    try: b = json.loads(f.read_text(encoding="utf-8", errors="replace"))
    except Exception: continue
    if isinstance(b, dict) and "turns" in b:
        for i, t in enumerate(b["turns"] or []): walk((t.get("result") or t).get("steps"), f"{f.stem}#t{i+1}")
    else: walk((b.get("result") or b).get("steps"), f.stem)
print(f"self-capping observations in artifacts: {tot}")
print(f"EXACTLY {MAX_OBSERVATION_CHARS}: {len(exact)}")
for e in exact[:20]: print("   ", e)
print("top lengths:", lens.most_common(6))
near = sorted(l for l in lens if 5500 <= l <= 6000)
print("lengths in [5500,6000]:", [(l, lens[l]) for l in near])

print("\n=== EXECUTED: what a body of exactly 6,000 gets ===")
cap = observation_cap(131072)
for tool in ("profile_dataset", "read_file"):
    body = "x" * 6000
    out = delivered(body, tool, cap)
    print(f"  {tool:16s} cap={cap} len_in=6000 len_out={len(out)} announced={'[CUT:' in out}")
    if "[CUT:" in out: print("     note:", repr(out[6000:]))
print("  one char short:", "[CUT:" in delivered("x"*5999, "profile_dataset", cap))
