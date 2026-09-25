"""FIELD_03 Part 1 driver. OBSERVER ONLY -- it wraps two functions to RECORD
what they returned and calls straight through. No behaviour changes.

  python f03_run.py <tag> <fixture-dir> <question-file> [--steps N]
"""
from __future__ import annotations
import argparse, json, os, pathlib, shutil, sys, time
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.getcwd())

ap = argparse.ArgumentParser()
ap.add_argument("tag"); ap.add_argument("fixture", type=pathlib.Path)
ap.add_argument("question", type=pathlib.Path); ap.add_argument("--steps", type=int, default=18)
a = ap.parse_args()

project = f"f03-{a.tag}"
root = pathlib.Path("workspace") / project
root.mkdir(parents=True, exist_ok=True)
for item in sorted(a.fixture.iterdir()):
    t = root / item.name
    if not t.exists():
        (shutil.copytree if item.is_dir() else shutil.copy)(item, t)

# `run_artifact.result_fields` is the ONE spelling of a result every benchmark
# runner shares, and this driver hand-copied `stopped_reason` and `answer`
# instead. That is the shape `test_a_benchmark_artifact_carries_the_whole_result`
# forbids and the reason it forbids it: three runners each hand-copied a
# different SUBSET, and an absent key and a null value are indistinguishable
# downstream -- a dropped field reads as a zero, and one such reading had
# `agent_loop.py` edited on the strength of it before the finding was walked
# back. This driver observes; it may not also invent a result shape.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.engines import distill
from app.engines.agent_loop import AgentLoop
from app.engines.llm_factory import describe_active_model

OBS = {"distil_turns": [], "resolve_calls": []}
_dh, _rs = distill.distil_history, distill.resolve

def distil_history(*args, **kw):
    hist, blocks = _dh(*args, **kw)
    OBS["distil_turns"].append([b.ref for b in blocks])   # [] == a turn with no block
    return hist, blocks

def resolve(run_id, ref):
    out = _rs(run_id, ref)
    OBS["resolve_calls"].append({"ref": ref, "resolved": bool(out),
                                 "chars": len(out or "")})
    return out

distill.distil_history = distil_history
distill.resolve = resolve

objective = a.question.read_text(encoding="utf-8").strip()
t0 = time.time()
loop = AgentLoop(project, max_steps=a.steps, save_pipeline=False)
result = loop.run(objective)
wall = round(time.time() - t0, 1)

steps = [s.to_dict() if hasattr(s, "to_dict") else dict(s) for s in (result.steps or [])]
uptake = [s for s in steps
          if s.get("tool") == "read_file"
          and str((s.get("args") or {}).get("path", "")).startswith("step-")]
from run_artifact import result_fields  # noqa: E402

body = {
    "tag": a.tag, "project": project, "question": objective, "wall_sec": wall,
    "model": describe_active_model()["model"], "is_mock": describe_active_model()["is_mock"],
    "run_id": getattr(loop, "run_id", None),
    # THE HARNESS'S HALF, FROM ITS ONE SPELLING. The probe's own keys follow.
    **result_fields(result),
    # Kept beside `answer` rather than replacing it: this probe reads heads and
    # a 1,500-character cut is what its tables were built against. The WHOLE
    # answer is in `result_fields`, so nothing is lost by having both.
    "answer_head": (getattr(result, "answer", "") or "")[:1500],
    "n_steps": len(steps),
    "indices": [s.get("index") for s in steps],
    "tools": [s.get("tool") for s in steps],
    "step_args": [{"i": s.get("index"), "tool": s.get("tool"), "ok": s.get("ok"),
                   "args": s.get("args"), "errorClass": s.get("errorClass"),
                   "obs_len": len(s.get("observation") or ""),
                   "obs_head": (s.get("observation") or "")[:240]} for s in steps],
    "BLOCKS_PER_TURN": OBS["distil_turns"],
    "TURNS_WITH_A_BLOCK": sum(1 for t in OBS["distil_turns"] if t),
    "DISTINCT_REFS_ADVERTISED": sorted({r for t in OBS["distil_turns"] for r in t}),
    "RESOLVE_CALLS": OBS["resolve_calls"],
    "STEPREF_UPTAKE": [{"i": s.get("index"), "path": (s.get("args") or {}).get("path"),
                        "ok": s.get("ok"), "errorClass": s.get("errorClass"),
                        "obs_head": (s.get("observation") or "")[:200]} for s in uptake],
}
out = pathlib.Path("f03_runs") / f"{a.tag}.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(body, indent=2, default=str), encoding="utf-8")
print(f"{a.tag}: steps={len(steps)} turns_with_block={body['TURNS_WITH_A_BLOCK']} "
      f"refs={len(body['DISTINCT_REFS_ADVERTISED'])} UPTAKE={len(uptake)} "
      f"stop={body['stopped']} wall={wall}s")
