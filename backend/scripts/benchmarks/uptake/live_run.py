"""BUILD_UPTAKE live driver. OBSERVER ONLY -- it wraps three functions to
RECORD what they returned and calls straight through. No behaviour changes.

Derived from FIELD_03's `f03_run.py` so the two rounds' numbers are comparable;
the addition is `_already_answered`, which is the route the harness now takes.

  python scripts/benchmarks/uptake/live_run.py <tag> <fixture-dir> <question> [--steps N]
"""
from __future__ import annotations
import argparse, json, os, pathlib, shutil, sys, time
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.getcwd())

ap = argparse.ArgumentParser()
ap.add_argument("tag"); ap.add_argument("fixture", type=pathlib.Path)
ap.add_argument("question", type=pathlib.Path); ap.add_argument("--steps", type=int, default=14)
a = ap.parse_args()

project = f"upt-{a.tag}"
root = pathlib.Path("workspace") / project
root.mkdir(parents=True, exist_ok=True)
for item in sorted(a.fixture.iterdir()):
    t = root / item.name
    if not t.exists():
        (shutil.copytree if item.is_dir() else shutil.copy)(item, t)

from app.engines import distill
from app.engines.agent_loop import AgentLoop
from app.engines.llm_factory import describe_active_model
# EVERY FIELD THE HARNESS PRODUCED, from the one writer that knows them all.
# A runner that hand-copies `LoopResult` drops the fields its author did not
# need, and a dropped field reads downstream as a zero -- guarded by
# tests/test_a_benchmark_artifact_carries_the_whole_result.py.
sys.path.insert(0, os.path.join("scripts", "benchmarks"))
from run_artifact import result_fields

OBS = {"distil_turns": [], "resolve_calls": [], "served": [], "asked": 0}
_dh, _rs = distill.distil_history, distill.resolve
_aa = AgentLoop._already_answered


def distil_history(*args, **kw):
    hist, blocks = _dh(*args, **kw)
    OBS["distil_turns"].append([b.ref for b in blocks])
    return hist, blocks


def resolve(run_id, ref):
    out = _rs(run_id, ref)
    OBS["resolve_calls"].append({"ref": ref, "resolved": bool(out),
                                 "chars": len(out or "")})
    return out


def already_answered(self, tool, action):
    OBS["asked"] += 1
    out = _aa(self, tool, action)
    if out is not None:
        OBS["served"].append({"tool": tool, "args": action,
                              "chars": len(out),
                              "ref": out.split("\n", 1)[0]})
    return out


distill.distil_history = distil_history
distill.resolve = resolve
AgentLoop._already_answered = already_answered

objective = a.question.read_text(encoding="utf-8").strip()
t0 = time.time()
loop = AgentLoop(project, max_steps=a.steps, save_pipeline=False)
result = loop.run(objective)
wall = round(time.time() - t0, 1)

steps = [s.to_dict() if hasattr(s, "to_dict") else dict(s) for s in (result.steps or [])]
model_uptake = [s for s in steps
                if s.get("tool") == "read_file"
                and str((s.get("args") or {}).get("path", "")).startswith("step-")]
body = {
    # SPREAD, not copied key by key. Spelling a key `result_fields` owns beside
    # the spread destroys one of two facts silently -- guarded by
    # tests/test_the_contract_reaches_the_durable_record.py.
    **result_fields(result),
    "tag": a.tag, "project": project, "wall_sec": wall,
    "model": describe_active_model()["model"],
    "is_mock": describe_active_model()["is_mock"],
    "run_id": getattr(loop, "run_id", None),
    "n_steps": len(steps),
    "tools": [s.get("tool") for s in steps],
    "step_args": [{"i": s.get("index"), "tool": s.get("tool"), "ok": s.get("ok"),
                   "args": s.get("args"), "errorClass": s.get("errorClass"),
                   "obs_len": len(s.get("observation") or ""),
                   "obs_head": (s.get("observation") or "")[:200]} for s in steps],
    "BLOCKS_PER_TURN": OBS["distil_turns"],
    "TURNS_WITH_A_BLOCK": sum(1 for t in OBS["distil_turns"] if t),
    "DISTINCT_REFS_ADVERTISED": sorted({r for t in OBS["distil_turns"] for r in t}),
    "RESOLVE_CALLS": OBS["resolve_calls"],
    "MODEL_TOOK_THE_REF": model_uptake,
    "HARNESS_ASKED": OBS["asked"],
    "HARNESS_SERVED": OBS["served"],
}
out = pathlib.Path("scripts/benchmarks/uptake/runs") / f"{a.tag}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(body, indent=2, default=str), encoding="utf-8")
print(f"{a.tag}: steps={len(steps)} blockTurns={body['TURNS_WITH_A_BLOCK']} "
      f"refs={len(body['DISTINCT_REFS_ADVERTISED'])} "
      f"modelTook={len(model_uptake)} harnessServed={len(OBS['served'])} "
      f"resolveCalls={len(OBS['resolve_calls'])} "
      f"stop={body['stopped']} wall={wall}s", flush=True)
