"""How many recorded steps take the step-ref route, and how many ever saw it
advertised. Replays distill's OWN refusal ladder over every recorded run."""
import json, pathlib, re
from app.engines import distill
B = pathlib.Path("scripts/benchmarks")
STEPREF = re.compile(r"^step-\d+:[A-Za-z_][A-Za-z0-9_]*$")

units = 0; steps_total = 0; uptake = 0; blockable = 0; units_with_block = 0
readfile_calls = 0
def unit(steps, name):
    global units, steps_total, uptake, blockable, units_with_block, readfile_calls
    steps = steps or []
    if not steps: return
    units += 1; steps_total += len(steps)
    here = 0
    for s in steps:
        if s.get("tool") == "read_file":
            readfile_calls += 1
            if STEPREF.match(str((s.get("args") or {}).get("path") or "").strip()):
                uptake += 1
                print(f"   UPTAKE! {name} step {s.get('index')} -> {(s.get('args') or {}).get('path')}")
    # a step is BLOCKABLE if distill's own refusals would pass it
    for pos, s in enumerate(steps[:-2]):          # frontier = len-KEEP_VERBATIM
        body = s.get("observation") or ""
        if (s.get("tool") not in distill.NOT_OURS and s.get("ok")
                and len(body) >= distill.MIN_CHARS):
            blk = distill.distil("r", s.get("index"), s.get("tool"), body,
                                 ok=True, resolver=lambda r, b=body: b)
            if blk is not None:
                here += 1
    blockable += here
    if here: units_with_block += 1

for f in sorted(B.glob("*_run.json")) + sorted(B.glob("*_turns.json")):
    try: b = json.loads(f.read_text(encoding="utf-8", errors="replace"))
    except Exception: continue
    if isinstance(b, dict) and "turns" in b:
        for i, t in enumerate(b["turns"] or []): unit((t.get("result") or t).get("steps"), f"{f.stem}#t{i+1}")
    else: unit((b.get("result") or b).get("steps"), f.stem)
for f in sorted(pathlib.Path("f03_runs").glob("*.json")):
    b = json.loads(f.read_text(encoding="utf-8"))
    unit([{"index": s["i"], "tool": s["tool"], "ok": s["ok"], "args": s["args"],
           "observation": "x"*s["obs_len"]} for s in b["step_args"]], f.stem)

print(f"\nrun-units            {units}")
print(f"steps recorded       {steps_total}")
print(f"read_file calls      {readfile_calls}")
print(f"STEP-REF UPTAKE      {uptake}")
print(f"observations that WOULD render a block   {blockable}")
print(f"run-units with >=1 such observation      {units_with_block}")
