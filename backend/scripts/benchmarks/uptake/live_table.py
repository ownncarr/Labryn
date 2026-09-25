"""The live round, as one table. Reads `runs/*.json`, writes nothing."""
from __future__ import annotations
import collections, glob, json, os, statistics, sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
root = os.path.join(os.path.dirname(__file__), "runs")
rows = []


def _stop(d):
    # `run_artifact.result_fields` names it `stopped`; runs filed before
    # this driver adopted that writer carry `stopped_reason`.
    return d.get("stopped") or d.get("stopped_reason")

for path in sorted(glob.glob(os.path.join(root, "*.json"))):
    d = json.load(open(path, encoding="utf-8"))
    rows.append(d)

print(f"{'run':8s} {'steps':>5s} {'blkT':>4s} {'refs':>4s} {'modelTook':>9s} "
      f"{'served':>6s} {'resolve':>7s} {'mock':>5s} {'wall':>6s}  stop")
for d in rows:
    print(f"{d['tag']:8s} {d['n_steps']:5d} {d['TURNS_WITH_A_BLOCK']:4d} "
          f"{len(d['DISTINCT_REFS_ADVERTISED']):4d} {len(d['MODEL_TOOK_THE_REF']):9d} "
          f"{len(d['HARNESS_SERVED']):6d} {len(d['RESOLVE_CALLS']):7d} "
          f"{str(d['is_mock']):>5s} {d['wall_sec']:6.0f}  {_stop(d)}")

steps = sum(d["n_steps"] for d in rows)
served = sum(len(d["HARNESS_SERVED"]) for d in rows)
took = sum(len(d["MODEL_TOOK_THE_REF"]) for d in rows)
blk = [d["TURNS_WITH_A_BLOCK"] for d in rows]
print()
print(f"run-units {len(rows)}   filed steps {steps}")
print(f"MODEL took the advertised ref        {took}")
print(f"HARNESS served a persisted obs       {served}"
      f"   ({100*served/max(steps,1):.1f}% of steps)")
print(f"distill.resolve() calls              "
      f"{sum(len(d['RESOLVE_CALLS']) for d in rows)}")
print(f"run-units with >=1 served            "
      f"{sum(1 for d in rows if d['HARNESS_SERVED'])} of {len(rows)}")
if len(blk) > 1:
    print(f"block-turn spread                    min {min(blk)} max {max(blk)} "
          f"median {statistics.median(blk)}")
stops = collections.Counter(_stop(d) for d in rows)
print("stops:", dict(stops))
