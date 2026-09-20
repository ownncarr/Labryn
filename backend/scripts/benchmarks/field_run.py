"""Run ONE field task: stage a fixture as a project, run the loop, file the artifact.

    python scripts/benchmarks/field_run.py <task-id> <fixture-dir> <question-file>
        [--dataset data/x.csv] [--steps 25] [--model <id>] [--project <name>]

WHY A DRIVER AND NOT FIVE SCRIPTS. The five field tasks differ in what they
stage and what they ask; they must not differ in how they are measured. One
entry point means every task's artifact is written by `run_artifact
.result_fields` -- the one spelling all the benchmark runners share, built
after THREE runners were found to have hand-copied the result and all three
dropped `route_log`, `divergence`, `pre_registration` and `partial`. A fourth
hand-rolled writer would have re-made that bug on the exact runs meant to
expose it.

EVERY ATTEMPT GETS ITS OWN PROJECT (`--project` / `LABRYNN_RUN_TAG`), which is
`run_dabstep`'s contamination rule: wiping cannot reach the store rows and
would still leave `recall` contaminated.

NOTHING HERE GRADES. The gold answer is never passed to the run and never
loaded by this file; comparison happens afterwards, by a human reading the
artifact against the fixture's own GOLD note. A runner that knows the answer
is a runner that can leak it.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, os.getcwd())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("task_id")
    ap.add_argument("fixture", type=pathlib.Path)
    ap.add_argument("question", type=pathlib.Path)
    ap.add_argument("--dataset", default="")
    ap.add_argument("--steps", type=int, default=25)
    ap.add_argument("--model", default="")
    ap.add_argument("--project", default="")
    args = ap.parse_args(argv)

    project = args.project or f"field-{args.task_id}"
    root = pathlib.Path("workspace") / project
    root.mkdir(parents=True, exist_ok=True)
    # Copied, not symlinked: the sandbox runs with cwd inside the project and a
    # link would let a step reach back out of it.
    for item in sorted(args.fixture.iterdir()):
        target = root / item.name
        if target.exists():
            continue
        (shutil.copytree if item.is_dir() else shutil.copy)(item, target)

    from app.engines.agent_loop import AgentLoop  # noqa: E402
    from run_artifact import result_fields  # noqa: E402

    objective = args.question.read_text(encoding="utf-8").strip()
    kwargs = {"max_steps": args.steps, "save_pipeline": False}
    if args.dataset:
        kwargs["dataset_path"] = args.dataset
    if args.model:
        kwargs["model"] = args.model

    loop = AgentLoop(project, **kwargs)
    result = loop.run(objective)

    staged = sorted(p.relative_to(root).as_posix()
                    for p in root.rglob("*") if p.is_file())
    body = {
        "task": args.task_id,
        "project": project,
        "question": objective,
        "model_requested": args.model or "(default)",
        "staged_files": staged,
        **result_fields(result),
        # STEPS ARE THE CALLER'S, and this driver forgot them on its first
        # run: `result_fields` owns what the HARNESS produced, and each
        # runner adds its own step list. The artifact then said `steps:
        # None` for a run that made three tool calls -- absent read as
        # empty, one more time. `Step.to_dict()`, never a hand-built copy:
        # the hand-built one dropped durationSec, groundingKind and
        # produced, so no timing claim was falsifiable from an artifact.
        "steps": [st.to_dict() if hasattr(st, "to_dict") else st
                  for st in (getattr(result, "steps", None)
                             or getattr(loop.state, "steps_so_far", []) or [])],
    }
    out = HERE / f"field_{args.task_id}_run.json"
    out.write_text(json.dumps(body, indent=2, default=str), encoding="utf-8")

    print("=" * 78)
    print(f"TASK      : {args.task_id}   project={project}   model={args.model or 'default'}")
    print(f"STAGED    : {len(staged)} files")
    print(f"STATUS    : {body.get('status')}  stopped={body.get('stopped')}"
          f"  steps={len(body.get('steps') or [])}")
    print(f"ANSWER    : {str(body.get('answer'))[:600]}")
    print(f"ARTIFACT  : {out}")
    return 0


if __name__ == "__main__":  # pragma: no cover - a driver
    raise SystemExit(main())
