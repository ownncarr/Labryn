"""Stage a DABstep task as a Labrynn workspace, and run it.

Usage: run_dabstep.py <task_id> [max_steps]

DABstep gives every task the SAME context directory -- payments.csv, fees.json,
merchant_data.json, the two code tables and the manual -- and a question. All of
that is copied in verbatim; nothing task-specific is added, and the task's own
`guidelines` (the answer FORMAT the benchmark requires) rides with the question
exactly as the benchmark states it.

The gold answer is deliberately NOT passed to the run. It is written into the
artifact afterwards so `grade.py` can score it, which is the only place it may
appear: a runner that knows the answer is a runner that can leak it.
"""
import json
import os
import pathlib
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# run from backend/; python puts THIS file's dir on the path, not the cwd
sys.path.insert(0, os.getcwd())

HERE = pathlib.Path(__file__).resolve().parent
DAB = pathlib.Path(os.environ.get("DABSTEP_DIR", "_dab"))

#: The context every DABstep task is given. Copied whole, because deciding
#: which of these a question needs is the task.
CONTEXT = (
    "payments.csv", "fees.json", "merchant_data.json",
    "merchant_category_codes.csv", "acquirer_countries.csv",
    "payments-readme.md", "manual.md",
)

TASK_ID = str(sys.argv[1])
MAX_STEPS = int(sys.argv[2]) if len(sys.argv) > 2 else 25

tasks = {str(json.loads(line)["task_id"]): json.loads(line)
         for line in (DAB / "scorable.jsonl").read_text(encoding="utf-8").splitlines()
         if line.strip()}
if TASK_ID not in tasks:
    raise SystemExit(f"no task {TASK_ID}; {len(tasks)} available")
task = tasks[TASK_ID]

#: THE GOLD DOES NOT LEAK FROM THIS FILE -- verified, the header's claim holds:
#: `task["answer"]` is read in exactly two places, both AFTER `loop.run`.
#: IT LEAKS FROM THE PROJECT NAME. The project is the unit of persistence: the
#: workspace directory survives, and so do the project's `findings` and `mem`
#: rows, which `agent_loop` feeds back through `recall(project_id=...)`. A
#: SECOND run of the same task therefore starts holding the first run's
#: conclusions -- and measured on this machine,
#: `workspace/dabstep-1464/fee_ids.txt` is the exact 416-id gold answer, left
#: there by a previous run. Repeating a task n>=3 times under one project name
#: does not measure the system three times; it measures it once and then twice
#: with the answer on disk.
#:
#: So the corridor gives every attempt its own project. One env var, because
#: the alternative -- wiping -- cannot reach the store rows and would still
#: leave recall contaminated.
project = f"dabstep-{TASK_ID}{os.environ.get('LABRYNN_RUN_TAG', '')}"
ws = pathlib.Path("workspace") / project / "data"
ws.mkdir(parents=True, exist_ok=True)
for name in CONTEXT:
    src = DAB / name
    if src.exists():
        shutil.copy(src, ws / name)

from app.engines.agent_loop import AgentLoop  # noqa: E402

# `payments.csv` as the dataset: it is the transaction table every question is
# ultimately about, and the others are lookups beside it.
loop = AgentLoop(project, max_steps=MAX_STEPS, save_pipeline=False,
                 dataset_path="data/payments.csv")
objective = (
    str(task["question"])
    + "\n\nThe context files are in data/: payments.csv (the transactions), "
    "fees.json (the fee rules), merchant_data.json, "
    "merchant_category_codes.csv, acquirer_countries.csv, and manual.md which "
    "defines every term. Read manual.md before deciding what a term means."
    + f"\n\nANSWER FORMAT (required): {task['guidelines']}"
)
out = HERE / f"dabstep_{TASK_ID}_run.json"


def _quarantined():
    """Endpoints this process routed around. Never the reason a run is lost."""
    try:
        from app.engines.llm_factory import quarantined_endpoints

        return quarantined_endpoints()
    except Exception:
        return ()


def _steps_from(result=None):
    """`Step.to_dict()`, not a hand-built copy of it.

    The hand-built copy dropped `durationSec` -- which is on the Step and is
    the only per-step timing that exists -- so no timing claim about a run was
    falsifiable from its artifact. It also dropped `groundingKind` and
    `produced`. A second spelling of "what a step is" that omits fields is the
    duplication defect this repository keeps meeting; the producer owns it.
    """
    source = (getattr(result, "steps", None) if result is not None else None)
    if source is None:
        source = getattr(loop.state, "steps_so_far", [])
    return [s.to_dict() for s in (source or [])]


def _write(result=None, *, interrupted: str = ""):
    steps = _steps_from(result)
    out.write_text(json.dumps({
        "dataset": f"dabstep-{TASK_ID}",
        "task_id": TASK_ID,
        "level": task.get("level"),
        "question": task["question"],
        "guidelines": task.get("guidelines", ""),
        # Written AFTER the run, never handed to it.
        "expected": task.get("answer", ""),
        "status": "interrupted" if interrupted else getattr(result, "run_status", None),
        "stopped": "interrupted" if interrupted else getattr(result, "stopped_reason", ""),
        "detail": interrupted or getattr(result, "stopped_detail", "") or "",
        "answer": "" if result is None else (result.answer or ""),
        "health": result.health() if hasattr(result, "health") else {},
        # THE GATE'S OWN VERDICT, not just the boolean derived from it. A live
        # certification bug survived four stored runs because nothing on disk
        # said what the gate decided -- `answer_certified` reads a key the gate
        # does not emit, and no artifact carried the gate to contradict it.
        "gate": getattr(result, "gate", None),
        "evidence_count": getattr(result, "evidence_count", 0),
        "gate_refusals": getattr(result, "gate_refusals", 0),
        "usage": getattr(result, "usage", {}) or {},
        # WHICH ENDPOINTS THIS RUN ROUTED AROUND. Captured HERE and not by the
        # corridor, because the quarantine is per-PROCESS state and the corridor
        # runs every attempt as a subprocess -- it can never see this from the
        # outside. PULSE grepped every stored log and jsonl in the repo for the
        # quarantine firing and got zero hits, so nobody can say whether it ever
        # fires. Thirty empty rows answers that with data; a non-empty one means
        # the payoff he declined to build for is real.
        "quarantined_endpoints": list(_quarantined()),
        "steps": steps,
    }, indent=2, default=str), encoding="utf-8")
    return steps


try:
    result = loop.run(objective, "data/payments.csv")
except KeyboardInterrupt:
    steps = _write(None, interrupted="KeyboardInterrupt")
    print("=" * 74)
    print("TASK     :", TASK_ID, f"({task.get('level')})")
    print("QUESTION :", task["question"][:200])
    print("status=interrupted stopped=interrupted steps=%s" % len(steps))
    print("RUN JSON:", out)
    raise SystemExit(130)

steps = _write(result)

print("=" * 74)
print("TASK     :", TASK_ID, f"({task.get('level')})")
print("QUESTION :", task["question"][:200])
print("EXPECTED :", str(task.get("answer"))[:120])
print("ANSWER   :", (result.answer or "")[:400])
print("status=%s stopped=%s steps=%s" % (
    getattr(result, "run_status", None), getattr(result, "stopped_reason", ""),
    len(steps)))
print("RUN JSON:", out)
