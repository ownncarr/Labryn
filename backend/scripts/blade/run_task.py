"""Stage a BLADE dataset as a Labrynn workspace, and run it.

Usage: blade_stage.py <dataset_name> [max_steps]

Copies the benchmark's own data.csv and turns its info.json field descriptions
into a codebook, which is what BLADE gives its own baseline agents. Nothing
task-specific is added.
"""
import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import json, pathlib, shutil, os

# run from backend/; python puts THIS file's dir on the path, not the cwd
sys.path.insert(0, os.getcwd())

BLADE = pathlib.Path(os.environ.get(
    "BLADE_DATASETS",
    r"C:/bladework/.venv/Lib/site-packages/blade_bench/datasets"))
NAME = sys.argv[1]
MAX_STEPS = int(sys.argv[2]) if len(sys.argv) > 2 else 25

info = json.loads((BLADE / NAME / "info.json").read_text(encoding="utf-8"))
question = info["research_questions"][0]
desc = info["data_desc"]

# Per-attempt project, for the reason run_dabstep.py states at length: the
# project is the unit of persistence (workspace files, `findings` and `mem`
# rows fed back by `recall`), so repeating a task under one name measures the
# system once and then twice with its own previous conclusions in hand. This
# README already warned about the workspace half ("clear workspace/blade-<name>/
# between runs"); the store half it could not reach.
project = f"blade-{NAME}{os.environ.get('LABRYNN_RUN_TAG', '')}"
ws = pathlib.Path("workspace") / project / "data"
ws.mkdir(parents=True, exist_ok=True)
shutil.copy(BLADE / NAME / "data.csv", ws / f"{NAME}.csv")

lines = [f"# {NAME}", "", desc.get("dataset_description", ""), "", "## Columns", ""]
for f in desc.get("fields", []):
    p = f.get("properties", {})
    bits = [f"- **{f['column']}** (`{p.get('dtype','')}`)"]
    if p.get("description"):
        bits.append(f": {p['description']}")
    if p.get("samples"):
        bits.append(f"  examples: {p['samples']}")
    if p.get("num_unique_values") is not None:
        bits.append(f"  distinct: {p['num_unique_values']}")
    lines.append("".join(bits))
(ws / "codebook.md").write_text("\n".join(lines), encoding="utf-8")

from app.engines.agent_loop import AgentLoop

loop = AgentLoop(project, max_steps=MAX_STEPS, save_pipeline=False,
                 dataset_path=f"data/{NAME}.csv")
out = pathlib.Path(sys.argv[0]).parent / f"blade_{NAME}_run.json"
objective = (
    question + f"\n\nThe dataset is data/{NAME}.csv and data/codebook.md "
    "describes every column. Decide which variables answer the question, "
    "transform the data as needed, and fit a statistical model."
)


def _quarantined():
    """Endpoints this process routed around. See run_dabstep.py for why here."""
    try:
        from app.engines.llm_factory import quarantined_endpoints

        return quarantined_endpoints()
    except Exception:
        return ()


def _steps_from(result=None):
    """`Step.to_dict()`, not a hand-built copy of it. See run_dabstep.py."""
    source = (getattr(result, "steps", None) if result is not None else None)
    if source is None:
        source = getattr(loop.state, "steps_so_far", [])
    return [s.to_dict() for s in (source or [])]


def _write(result=None, *, interrupted: str = ""):
    steps = _steps_from(result)
    out.write_text(json.dumps({
        "dataset": NAME, "question": question,
        "status": "interrupted" if interrupted else getattr(result, "run_status", None),
        "stopped": "interrupted" if interrupted else getattr(result, "stopped_reason", ""),
        "detail": interrupted or getattr(result, "stopped_detail", "") or "",
        "answer": "" if result is None else (result.answer or ""),
        "health": result.health() if hasattr(result, "health") else {},
        # The gate's own verdict, for the reason run_dabstep.py states.
        "gate": getattr(result, "gate", None),
        "evidence_count": getattr(result, "evidence_count", 0),
        "gate_refusals": getattr(result, "gate_refusals", 0),
        "usage": getattr(result, "usage", {}) or {},
        # Per-PROCESS state, so it cannot be read from the corridor.
        "quarantined_endpoints": list(_quarantined()),
        "steps": steps,
    }, indent=2, default=str), encoding="utf-8")
    return steps


try:
    result = loop.run(objective, f"data/{NAME}.csv")
except KeyboardInterrupt:
    steps = _write(None, interrupted="KeyboardInterrupt")
    print("=" * 74)
    print("QUESTION :", question)
    print("status=interrupted stopped=interrupted steps=%s" % len(steps))
    print("RUN JSON:", out)
    raise SystemExit(130)

steps = _write(result)

print("=" * 74)
print("QUESTION :", question)
print("status=%s stopped=%s steps=%s" % (
    getattr(result, "run_status", None), getattr(result, "stopped_reason", ""),
    len(steps)))
print("detail:", getattr(result, "stopped_detail", "") or "(none)")
for s in steps:
    print("  %2d %-18s ok=%-5s %s" % (
        s["index"], s["tool"] or "<none>", s["ok"],
        s["observation"][:80].replace("\n", " ")))
print()
print("ANSWER:", (result.answer or "")[:1200])
print()
print("SPEND :", loop.context_usage.spend)
print("RUN JSON:", out)
