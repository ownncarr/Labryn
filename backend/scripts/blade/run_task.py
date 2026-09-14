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

project = f"blade-{NAME}"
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
result = loop.run(
    question + f"\n\nThe dataset is data/{NAME}.csv and data/codebook.md "
    "describes every column. Decide which variables answer the question, "
    "transform the data as needed, and fit a statistical model.",
    f"data/{NAME}.csv",
)

steps = [
    {"index": i, "tool": s.tool, "args": s.args, "ok": s.ok,
     "observation": str(s.observation or "")}
    for i, s in enumerate(result.steps or [], 1)
]
out = pathlib.Path(f"../../../scratchpad_blade_{NAME}.json")
out = pathlib.Path(sys.argv[0]).parent / f"blade_{NAME}_run.json"
out.write_text(json.dumps({
    "dataset": NAME, "question": question,
    "status": getattr(result, "run_status", None),
    "stopped": getattr(result, "stopped_reason", ""),
    "detail": getattr(result, "stopped_detail", "") or "",
    "answer": result.answer or "",
    "steps": steps,
}, indent=2, default=str), encoding="utf-8")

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
