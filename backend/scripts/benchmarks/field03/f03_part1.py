import json, pathlib
rows=[]
for f in sorted(pathlib.Path("f03_runs").glob("*.json")):
    b=json.load(f.open(encoding="utf-8"))
    turns=len(b["BLOCKS_PER_TURN"])
    rows.append((b["tag"], turns, b["TURNS_WITH_A_BLOCK"], len(b["DISTINCT_REFS_ADVERTISED"]),
                 len(b["RESOLVE_CALLS"]), len(b["STEPREF_UPTAKE"]), b["n_steps"],
                 b["stopped_reason"], b["wall_sec"], b["is_mock"]))
print(f"{'run':8s} {'turns':>5s} {'blkTurns':>8s} {'refs':>4s} {'resolve':>7s} {'UPTAKE':>6s} {'steps':>5s}  {'stop':28s} {'wall':>6s}")
for r in rows:
    print(f"{r[0]:8s} {r[1]:5d} {r[2]:8d} {r[3]:4d} {r[4]:7d} {r[5]:6d} {r[6]:5d}  {r[7]:28s} {r[8]:6.0f}  mock={r[9]}")
T=sum(r[1] for r in rows); B=sum(r[2] for r in rows); R=sum(r[3] for r in rows)
U=sum(r[5] for r in rows); S=sum(r[6] for r in rows)
wall=[r for r in rows if "model_unavailable" in str(r[7])]
print(f"\nrun-units {len(rows)}   model turns {T}   turns carrying a block {B} ({B/T:.0%})")
print(f"distinct refs ADVERTISED {R}   filed steps {S}")
print(f"STEP-REF UPTAKE: {U} / {S} filed steps = {U/S:.1%}   (resolve() calls: {sum(r[4] for r in rows)})")
print(f"turns-with-a-block SPREAD across run-units: min {min(r[2] for r in rows)}  max {max(r[2] for r in rows)}")
print(f"195s model wall hit on {len(wall)}/{len(rows)} run-units = {len(wall)/len(rows):.0%}")
