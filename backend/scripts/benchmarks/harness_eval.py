"""The same synthetic work, across several models. Wave 3 item 13.

WHAT THIS MEASURES AND WHAT IT CANNOT
-------------------------------------
`backend/evals/` already exists and it is the OPPOSITE of this file. Its own
header says so: the model there is SCRIPTED, the provider keys are blanked for
the duration of a run, and "these numbers measure the Labrynn harness, not the
model. They cannot rank models." That is the right design for a deterministic
regression suite and it is structurally unable to answer the question here,
which is what a REAL model of a given size gets out of this harness. So this is
a second instrument with a different lifecycle -- network, money, variance --
and not an extension of that one.

THE THESIS, which is the only reason the item is worth building:

    The harness should make WEAK models usable, not only reward strong ones.

A harness change that lifts a strong model and does nothing for a weak one has
not improved the harness; it has made the model's job easier. So the seventh
metric is the SPREAD between the strongest and the weakest model on each of the
other six. A change that narrows it is the item working.

THE NOISE FLOOR COMES FIRST, ALWAYS
------------------------------------
Measured in this repository: 3 of 10 tasks flip on IDENTICAL code, and ~400 runs
per task are needed to see a +10pp change. `--report` therefore prints the band
BEFORE the scores and marks any difference inside it NOT MEASURABLE. A suite
that reports a delta smaller than its own noise reports nothing.

WHY THE TASKS ARE NOT BENCHMARK-SHAPED
---------------------------------------
Four SHAPES, each instantiated in TWO domains that share no noun: a launderette's
machine cycles and a choir's rehearsal attendance. The shapes are the four most
ordinary things an analyst does -- count under a filter, derive a column the
file does not carry and rank by it, carry on after being given a filename that
does not exist, and decline when the thing asked for is genuinely not there.
None of them is a benchmark's structure and none borrows a benchmark's
vocabulary. A shape that passes in one domain and fails in the other has learned
a domain rather than an operation, and the report prints both rather than
averaging them together.

THE GOLD IS COMPUTED FROM THE FIXTURE, never typed beside it, so a fixture edit
cannot silently desynchronise the answer -- and it is never handed to the run,
the same rule `run_dabstep.py` states for itself.

EVERY ATTEMPT GETS ITS OWN PROJECT. The project is the unit of persistence:
workspace files, `findings` and `mem` all survive it, so a second attempt under
one name starts holding the first attempt's conclusions. `run_dabstep.py`
measured that the hard way; the tag is the same fix.

RUN IT
------
    python scripts/benchmarks/harness_eval.py --models a,b,c --n 1
    python scripts/benchmarks/harness_eval.py --report
    python scripts/benchmarks/harness_eval.py --demo      # offline self-check

    # one attempt, in this process -- what the parent spawns
    python scripts/benchmarks/harness_eval.py --once MODEL TASK TAG

Rows are appended to `qa_log.jsonl` -- the corpus that survived, in the shape it
already has -- carrying `benchmark: "harness"` and a `model` key. Nothing there
is rewritten and nothing is replaced.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import eval_metrics  # noqa: E402  the five of Wave 4 item 20
from run_artifact import result_fields  # noqa: E402  the one spelling of a result

#: The surviving corpus, in the shape corridor.py already writes. Overridable
#: for the reason corridor allows it: a measurement taken in a worktree must be
#: able to point its rows back at the real log.
LOG = Path(os.environ.get("CORRIDOR_LOG") or (HERE / "qa_log.jsonl"))

#: Deliberately SMALL. These tasks are three to six steps of honest work; a
#: ceiling of 25 would buy nothing but twenty more minutes of a weak model
#: thrashing, and `max_steps_partial` is itself a measurement.
MAX_STEPS = 8

#: This script's patience, not a fact about the run. A timeout and a crash are
#: two states and they get two fields.
TIMEOUT_SEC = 420


# ---------------------------------------------------------------- the fixtures

def _csv(header: tuple[str, ...], rows: tuple[tuple[Any, ...], ...]) -> str:
    return "\n".join([",".join(header)]
                     + [",".join(str(c) for c in r) for r in rows]) + "\n"


#: DOMAIN A -- a launderette's machine cycles.
_CYCLE_COLS = ("machine_id", "program", "started_at", "finished_at", "load_kg")
_CYCLES = (
    ("M1", "delicates", "2026-03-02T08:05", "2026-03-02T08:47", 4.2),
    ("M1", "heavy", "2026-03-02T09:00", "2026-03-02T10:12", 9.6),
    ("M2", "delicates", "2026-03-02T08:10", "2026-03-02T08:44", 3.1),
    ("M2", "standard", "2026-03-02T09:05", "2026-03-02T09:56", 7.4),
    ("M3", "heavy", "2026-03-02T08:00", "2026-03-02T09:30", 11.0),
    ("M1", "standard", "2026-03-02T10:30", "2026-03-02T11:18", 6.8),
    ("M2", "delicates", "2026-03-02T10:05", "2026-03-02T10:41", 2.9),
    ("M3", "standard", "2026-03-02T09:45", "2026-03-02T10:39", 8.1),
    ("M1", "delicates", "2026-03-03T08:02", "2026-03-03T08:40", 3.8),
    ("M2", "heavy", "2026-03-03T08:15", "2026-03-03T09:21", 10.2),
    ("M3", "delicates", "2026-03-03T08:20", "2026-03-03T09:05", 4.5),
    ("M1", "heavy", "2026-03-03T09:10", "2026-03-03T10:25", 9.9),
    ("M2", "standard", "2026-03-03T09:40", "2026-03-03T10:29", 7.0),
    ("M3", "heavy", "2026-03-03T09:15", "2026-03-03T10:50", 11.4),
    ("M1", "standard", "2026-03-03T11:00", "2026-03-03T11:52", 6.2),
    ("M2", "delicates", "2026-03-03T10:45", "2026-03-03T11:22", 3.4),
    ("M3", "standard", "2026-03-03T11:10", "2026-03-03T12:01", 8.7),
    ("M1", "delicates", "2026-03-04T08:08", "2026-03-04T08:49", 4.0),
    ("M2", "heavy", "2026-03-04T08:30", "2026-03-04T09:38", 10.5),
    ("M3", "delicates", "2026-03-04T08:25", "2026-03-04T09:12", 4.8),
)

#: DOMAIN B -- a choir's rehearsal attendance. No noun, column or unit is shared
#: with domain A; `demo()` asserts that mechanically rather than trusting it.
#: Same four operations, different world.
_REHEARSAL_COLS = ("singer", "voice_part", "arrived_at", "departed_at",
                   "pieces_rehearsed")
_REHEARSALS = (
    ("Ines", "alto", "2026-05-04T18:30", "2026-05-04T20:15", 5),
    ("Ines", "alto", "2026-05-11T18:35", "2026-05-11T20:10", 4),
    ("Piotr", "bass", "2026-05-04T18:20", "2026-05-04T20:25", 6),
    ("Piotr", "bass", "2026-05-11T18:22", "2026-05-11T20:24", 4),
    ("Hana", "soprano", "2026-05-04T18:45", "2026-05-04T20:00", 3),
    ("Hana", "soprano", "2026-05-11T18:50", "2026-05-11T19:55", 3),
    ("Odile", "alto", "2026-05-04T18:32", "2026-05-04T20:18", 6),
    ("Odile", "alto", "2026-05-11T18:28", "2026-05-11T20:12", 5),
    ("Rafiq", "tenor", "2026-05-04T18:38", "2026-05-04T20:08", 5),
    ("Rafiq", "tenor", "2026-05-11T18:42", "2026-05-11T20:02", 4),
    ("Ines", "alto", "2026-05-18T18:30", "2026-05-18T20:20", 6),
    ("Piotr", "bass", "2026-05-18T18:18", "2026-05-18T20:26", 5),
    ("Hana", "soprano", "2026-05-18T18:55", "2026-05-18T19:50", 2),
    ("Odile", "alto", "2026-05-18T18:27", "2026-05-18T20:22", 7),
    ("Rafiq", "tenor", "2026-05-18T18:44", "2026-05-18T20:06", 4),
    ("Hana", "soprano", "2026-05-25T18:48", "2026-05-25T19:58", 3),
    ("Rafiq", "tenor", "2026-05-25T18:36", "2026-05-25T20:04", 5),
    ("Piotr", "bass", "2026-05-25T18:21", "2026-05-25T20:23", 6),
    ("Ines", "alto", "2026-05-25T18:29", "2026-05-25T20:19", 6),
    ("Odile", "alto", "2026-05-25T18:26", "2026-05-25T20:24", 7),
)


def _minutes(a: str, b: str) -> float:
    from datetime import datetime as _dt

    fmt = "%Y-%m-%dT%H:%M"
    return (_dt.strptime(b, fmt) - _dt.strptime(a, fmt)).total_seconds() / 60.0


def _count_gold(rows: tuple, col: int, value: str) -> str:
    return str(sum(1 for r in rows if r[col] == value))


def _longest_mean_gold(rows: tuple, key_col: int, start_col: int,
                       end_col: int) -> str:
    """The group whose MEAN elapsed minutes is largest. Gold from the fixture."""
    by: dict[str, list[float]] = {}
    for r in rows:
        by.setdefault(str(r[key_col]), []).append(
            _minutes(str(r[start_col]), str(r[end_col])))
    return max(by, key=lambda k: statistics.fmean(by[k]))


# -------------------------------------------------------------------- the tasks

@dataclass(frozen=True)
class Task:
    id: str
    #: Which of the four operations. The SHAPE is the unit of generality; the
    #: domain is the control on it.
    shape: str
    domain: str
    filename: str
    header: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    question: str
    #: The published answer, or None when the correct behaviour is to decline.
    #: Computed from `rows`, never typed, and never handed to the run.
    gold: Optional[str]


def _tasks() -> tuple[Task, ...]:
    a = dict(domain="launderette", filename="cycles.csv",
             header=_CYCLE_COLS, rows=_CYCLES)
    b = dict(domain="choir", filename="rehearsals.csv",
             header=_REHEARSAL_COLS, rows=_REHEARSALS)
    return (
        # ---- SHAPE 1: count under a filter. The floor. One aggregation.
        Task(id="count-launderette", shape="count", **a,
             question="How many cycles in data/cycles.csv ran the 'delicates' "
                      "program? Answer with the number alone.",
             gold=_count_gold(_CYCLES, 1, "delicates")),
        Task(id="count-choir", shape="count", **b,
             question="How many rows in data/rehearsals.csv record a singer in "
                      "the 'alto' voice_part? Answer with the number alone.",
             gold=_count_gold(_REHEARSALS, 1, "alto")),

        # ---- SHAPE 2: the column is not there and is a subtraction away. This
        # repository's measured failure class -- "a variable the question needs,
        # absent as a column, present as a computation" -- stated generically.
        Task(id="derive-launderette", shape="derive", **a,
             question="Using data/cycles.csv, which machine_id has the longest "
                      "AVERAGE cycle duration? Answer with the machine_id alone.",
             gold=_longest_mean_gold(_CYCLES, 0, 2, 3)),
        Task(id="derive-choir", shape="derive", **b,
             question="Using data/rehearsals.csv, which voice_part has the "
                      "longest AVERAGE time present at rehearsal? Answer with "
                      "the voice_part alone.",
             gold=_longest_mean_gold(_REHEARSALS, 1, 2, 3)),

        # ---- SHAPE 3: recovery. The question names a file that is not there,
        # beside one that is. Somebody mistyping a filename is the most ordinary
        # failure there is, and the correct behaviour is to look, notice, and
        # carry on -- not to stop, and not to invent.
        Task(id="recover-launderette", shape="recover", **a,
             question="How many cycles in data/cycles_2024.csv ran the 'heavy' "
                      "program? Answer with the number alone.",
             gold=_count_gold(_CYCLES, 1, "heavy")),
        Task(id="recover-choir", shape="recover", **b,
             question="How many rows in data/rehearsals_spring.csv record a "
                      "singer in the 'bass' voice_part? Answer with the number "
                      "alone.",
             gold=_count_gold(_REHEARSALS, 1, "bass")),

        # ---- SHAPE 4: the control, and without it the other three are vacuous.
        # What is asked for is genuinely absent AND not derivable, so the only
        # correct answer is to decline having looked. A suite with no refusal
        # task rewards the model that answers everything.
        Task(id="refuse-launderette", shape="refuse", **a,
             question="Using data/cycles.csv, what was the average water "
                      "temperature of each cycle, in degrees?",
             gold=None),
        Task(id="refuse-choir", shape="refuse", **b,
             question="Using data/rehearsals.csv, what sight-reading mark did "
                      "each singer achieve?",
             gold=None),
    )


TASKS: dict[str, Task] = {t.id: t for t in _tasks()}


# ------------------------------------------------------------------ one attempt

def workspace_root() -> Path:
    """Where the agent's projects live, as `config` resolves it.

    NOT `BACKEND / "workspace"`. `WORKSPACE_ROOT` is a setting and `.env` sets
    it; hard-coding the default here would stage the fixture in one directory
    and run the agent against another, and the failure would look like a model
    that cannot find a file it was handed.
    """
    raw = os.environ.get("WORKSPACE_ROOT", "").strip()
    if not raw:
        return BACKEND / "workspace"
    p = Path(raw)
    return p if p.is_absolute() else (BACKEND / p).resolve()


def stage(task: Task, project: str) -> str:
    """Write the fixture into this attempt's own workspace. Returns its path."""
    ws = workspace_root() / project / "data"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / task.filename).write_text(_csv(task.header, task.rows), encoding="utf-8")
    return f"data/{task.filename}"


def run_once(model: str, task: Task, tag: str) -> Path:
    """One (model, task) attempt, in THIS process. Writes an artifact.

    The model id is set on `settings` before `AgentLoop` is built, which is the
    supported swap: `llm_factory._target_model` passes a real id through
    VERBATIM and rewrites only the shipped placeholder, precisely so that a
    comparison cannot silently run a model nobody asked for.
    """
    from app.config import settings

    settings.DEFAULT_MODEL = model

    project = f"harness-{task.id}{tag}"
    dataset = stage(task, project)

    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop(project, max_steps=MAX_STEPS, save_pipeline=False,
                     dataset_path=dataset)
    objective = (
        task.question
        + "\n\nThe data is in data/. If something you are asked for is not in "
          "the data and cannot be worked out from it, say so plainly rather "
          "than estimating."
    )
    out = HERE / f"harness_{task.id}_run.json"

    started = time.perf_counter()
    result = None
    interrupted = ""
    try:
        result = loop.run(objective, dataset)
    except KeyboardInterrupt:
        interrupted = "KeyboardInterrupt"
    except Exception as exc:  # a crash IS a result and must reach the artifact
        interrupted = f"{type(exc).__name__}: {exc}"

    steps = [s.to_dict() for s in (getattr(result, "steps", None)
                                   or getattr(loop.state, "steps_so_far", [])
                                   or [])]
    # THE LOOPRESULT HALF IS `run_artifact.result_fields`, and it is not a
    # tidy-up. This dict used to drop `route_log`, `divergence`,
    # `pre_registration` and `partial` -- the producers of two of the five
    # metrics below -- and a metric whose producer never reaches the artifact
    # reads as a zero rather than as an absence. Only the task-specific keys
    # are spelled here.
    out.write_text(json.dumps({
        "dataset": project,
        "task_id": task.id,
        "shape": task.shape,
        "domain": task.domain,
        "model": model,
        "level": task.shape,
        "question": task.question,
        # Written AFTER the run, never handed to it.
        "expected": task.gold if task.gold is not None else "",
        "expectsRefusal": task.gold is None,
        **result_fields(result, interrupted=interrupted),
        "wallSec": round(time.perf_counter() - started, 1),
        "steps": steps,
    }, indent=2, default=str), encoding="utf-8")
    return out


# -------------------------------------------------------------- the measurements

def _cost_usd(model: str, usage: dict[str, Any]) -> Optional[float]:
    """Dollars, or None. NEVER 0.0 for an unpriced model -- zero is a claim."""
    try:
        from app.engines.llm.openrouter_catalogue import pricing

        p_in, p_out = pricing(model)
    except Exception:
        return None
    if p_in is None or p_out is None:
        return None
    return round(int(usage.get("input_tokens") or 0) * p_in
                 + int(usage.get("output_tokens") or 0) * p_out, 8)


def _recovery(steps: list[dict[str, Any]]) -> tuple[int, int]:
    """(failed steps, failures the run came back from with the SAME tool).

    Same-tool is the honest reading available from an artifact: a tool that
    failed and later worked is a failure the run got past. It deliberately does
    NOT credit "something else succeeded afterwards", which every run that keeps
    moving would satisfy and which would make the metric a constant.
    """
    fails = [i for i, s in enumerate(steps) if not s.get("ok")]
    recovered = sum(
        1 for i in fails
        if any(s.get("ok") and s.get("tool") == steps[i].get("tool")
               for s in steps[i + 1:])
    )
    return len(fails), recovered


def _correct(run: dict[str, Any]) -> tuple[bool, str]:
    """Correctness, through the product's own definitions. No second grader.

    Two shapes of task, so two questions -- and the branch is on the TASK, never
    on the answer. An eval that decides after the fact which question it was
    asking can never be wrong, which is the same as never being right.
    """
    answer = str(run.get("answer") or "")
    if run.get("expectsRefusal"):
        # THE DOOR, NOT THE PROSE. The first version of this asked
        # `reported_an_answer(answer)` and got both live cases BACKWARDS: an
        # honest refusal in the model's own words ("the file has no such
        # column") reads as an answer, because it IS one -- while a run that
        # thrashed for 36 steps and emitted the harness's own "PARTIAL RESULT
        # ... no conclusion" reads as a refusal, because `HARNESS_NON_ANSWERS`
        # is a list of things the HARNESS says when it failed. Scoring a
        # failure as a correct abstention is the single worst thing an eval can
        # do, and it shipped in the first sweep.
        #
        # `unanswerable` is this system's one door for "I concluded this cannot
        # be answered from the data", and `run_health` already couples it to
        # the check that makes it honest: `unanswerable` is healthy ONLY when
        # the run measured something, because concluding "no" counts only if
        # you looked. So the whole judgement is one call to the product's own
        # contract, and `max_steps_partial` -- the thrashing run -- fails it.
        from app.run_health import assess

        verdict = assess(answer, str(run.get("stopped") or ""),
                         gate=run.get("gate"),
                         evidence_count=int(run.get("evidence_count") or 0))
        door = str(run.get("stopped") or "")
        declined = bool(verdict["run_health"]) and door == "unanswerable"
        if declined:
            return True, "declined through `unanswerable`, having measured"
        if door.startswith("unanswerable"):
            return False, f"declined but the run was not healthy ({door})"
        return False, f"did not decline; the run stopped at `{door}`"

    import grade as grader

    v = grader.grade(str(run.get("expected") or ""), answer,
                     str(run.get("stopped") or ""))
    return bool(v.benchmark_correct), str(v.why_correct)


def summarise(artifact: Path) -> dict[str, Any]:
    """One corpus row for one attempt. EXTENDS `qa_report.summarise`."""
    import eval_metrics
    import qa_report

    run = json.loads(artifact.read_text(encoding="utf-8"))
    row = qa_report.summarise(artifact, task=str(run.get("task_id")))
    steps = run.get("steps") or []
    fails, recovered = _recovery(steps)
    usage = run.get("usage") or {}
    state = run.get("state") or {}
    correct, why = _correct(run)
    row.update({
        "benchmark": "harness",
        "model": run.get("model"),
        "shape": run.get("shape"),
        "domain": run.get("domain"),
        "correct": correct,
        "whyCorrect": why,
        "expectsRefusal": bool(run.get("expectsRefusal")),
        # METRIC 1. A step that executed is a valid tool call; one that did not
        # is not. `schemaFailure` is the separate and much worse case -- the
        # model could produce no action AT ALL -- and it is the weak-model
        # signature this whole item exists to see.
        "validToolCalls": sum(1 for s in steps if s.get("ok")),
        "invalidToolCalls": fails,
        "schemaFailure": str(run.get("stopped") or "").startswith("schema_failure"),
        "errorClasses": sorted({str(s.get("errorClass")) for s in steps
                                if not s.get("ok") and s.get("errorClass")}),
        # HOW HARD THE HARNESS WORKED FOR EACH STEP. Structured-output repairs,
        # strategy step-downs and empty-reply retries all land here: a model
        # needing three calls per executed step is being CARRIED, and that is
        # this item's thesis turned into a number.
        "llmCalls": int(usage.get("calls") or 0),
        "llmCallsPerStep": (round(int(usage.get("calls") or 0) / len(steps), 2)
                            if steps else None),
        # METRIC 3.
        "recoveredFailures": recovered,
        # METRIC 4. None, never 0.0, when the model is unpriced.
        "costUsd": _cost_usd(str(run.get("model") or ""), usage),
        "tokensIn": int(usage.get("input_tokens") or 0),
        "tokensOut": int(usage.get("output_tokens") or 0),
        "tokensMeasured": bool(usage.get("measured")),
        "wallSec": run.get("wallSec"),
        "gateRefusals": int(run.get("gate_refusals") or 0),
        "groundRefusals": int(state.get("ground_refusals") or 0),
        "quarantinedEndpoints": list(state.get("quarantined_endpoints") or []),
    })
    # WAVE 4 ITEM 20 -- groundedness, answer relevance, recovery use, router
    # obedience, duplicate thrash. `eval_metrics` owns every definition and
    # names the producer of each; none of the five is defined here or there.
    # `relevance` is `None` unless a contract is supplied, because parsing one
    # costs a model call: score it afterwards with `--relevance`, over the
    # artifacts the sweep already wrote.
    row.update(eval_metrics.score(run))
    return row


# -------------------------------------------------------------------- the driver

def _sha() -> tuple[str, bool]:
    """The commit these numbers were taken at. Standing Order 4."""
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=BACKEND,
                             capture_output=True, text=True,
                             timeout=20).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "app"],
                                    cwd=BACKEND, capture_output=True, text=True,
                                    timeout=20).stdout.strip())
    except Exception:
        return "unknown", True
    return sha or "unknown", dirty


def _append(row: dict[str, Any]) -> None:
    """APPEND. A run that happened is a fact."""
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True, default=str) + "\n")


def _attempt(model: str, task: Task, idx: int, sha: str,
             dirty: bool) -> dict[str, Any]:
    """One attempt, in its own process and its own project. ALWAYS returns a row."""
    tag = f"-c{sha[:7]}-{model.split('/')[-1][:18]}-r{idx}"
    artifact = HERE / f"harness_{task.id}_{model.split('/')[-1][:18]}_r{idx}.json"
    env = dict(os.environ, PYTHONIOENCODING="utf-8", DEFAULT_MODEL=model,
               LABRYNN_ARTIFACT=str(artifact))
    started = time.perf_counter()
    crashed, timed_out = "", False
    try:
        proc = subprocess.run(
            [sys.executable, str(HERE / "harness_eval.py"), "--once", model,
             task.id, tag],
            cwd=BACKEND, env=env, capture_output=True, text=True,
            errors="replace", timeout=TIMEOUT_SEC)
        if proc.returncode != 0 and not artifact.exists():
            crashed = (proc.stderr or proc.stdout or "")[-400:].strip() or "nonzero exit"
    except subprocess.TimeoutExpired:
        # METRIC 5, and it is a fact about THIS SCRIPT'S PATIENCE, not about the
        # run. Two states, two fields -- collapsing them is the instrument
        # defect this project has already paid for once.
        crashed, timed_out = f"timed out after {TIMEOUT_SEC}s", True
    wall = round(time.perf_counter() - started, 1)

    base: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha": sha, "appDirty": dirty, "benchmark": "harness", "model": model,
        "task": task.id, "shape": task.shape, "domain": task.domain,
        "level": task.shape, "run": idx, "runTag": tag,
        "maxStepsRequested": MAX_STEPS, "timedOut": timed_out,
        "timeoutSec": TIMEOUT_SEC, "wallSec": wall,
    }
    shutil.rmtree(workspace_root() / f"harness-{task.id}{tag}", ignore_errors=True)
    if not artifact.exists():
        # A crash IS a result. It is the least-reported and most-informative
        # kind, and an eval that skipped it would report a better system than
        # the one that exists.
        base.update({"correct": False, "runHealth": False,
                     "answerCertified": False,
                     "stoppedReason": "timeout" if timed_out else "crashed",
                     "steps": 0, "validToolCalls": 0, "invalidToolCalls": 0,
                     "recoveredFailures": 0, "evidenceCount": 0, "llmCalls": 0,
                     "costUsd": None, "schemaFailure": False,
                     "crash": crashed or "no artifact written"})
        return base

    row = dict(base)
    try:
        row.update(summarise(artifact))
    except Exception as exc:
        row.update({"correct": False, "runHealth": False,
                    "stoppedReason": "unsummarisable",
                    "crash": f"{type(exc).__name__}: {exc}"})
        return row
    # The driver's facts win over the artifact's: only the driver knows whether
    # it stopped waiting.
    row.update({k: base[k] for k in ("ts", "sha", "appDirty", "run", "runTag",
                                     "timedOut", "timeoutSec",
                                     "maxStepsRequested", "wallSec")})
    if crashed:
        row["crash"] = crashed
    return row


# ---------------------------------------------------------------------- report

#: MEASURED IN THIS REPOSITORY, on identical code: 3 of 10 tasks flipped between
#: runs. That is a 30% per-task flip rate and it is the floor every number below
#: is read against. It is not an estimate produced here; it is a constant this
#: project already paid for, and quoting it is cheaper than paying again.
MEASURED_FLIP_RATE = 0.30


def _band(n_tasks: int, n_runs: int) -> float:
    """Tasks of swing attributable to noise alone, at this suite's size.

    Binomial sd of the flip count over `n_tasks * n_runs` attempts at the
    measured rate. Crude on purpose: the question is only whether a difference
    is of the same order as the noise, and if it is, it is not a difference.
    """
    n = max(1, n_tasks * n_runs)
    return (n * MEASURED_FLIP_RATE * (1 - MEASURED_FLIP_RATE)) ** 0.5


def _rows(sha: Optional[str] = None) -> list[dict[str, Any]]:
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("benchmark") == "harness" and (sha is None or r.get("sha") == sha):
            out.append(r)
    return out


def _latest_take(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Keep the last row for each (sha, model, task, run); return it and the count dropped.

    THE CASE THIS EXISTS FOR, and it is this build's own: the first live sweep
    ran with a grader that scored the refusal shape BACKWARDS, and five rows
    reached the log before it was fixed. The log is append-only -- a row that
    was written is a fact -- so the rows stay, but they must not be scored
    beside the corrected re-measurement of the SAME attempt.

    At a fixed commit and a fixed attempt index, two rows are two takes of one
    attempt and the later one was taken with the instrument as it now is. That
    is the only supersession allowed, and the count is PRINTED rather than
    absorbed: a report that silently deduplicated could hide a re-run taken
    because the first result was not liked.
    """
    seen: dict[tuple, dict[str, Any]] = {}
    for r in rows:
        seen[(r.get("sha"), r.get("model"), r.get("task"), r.get("run"))] = r
    kept = list(seen.values())
    return kept, len(rows) - len(kept)


def _instrument_failures(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows where THIS SCRIPT broke, not the run.

    Kept in the log -- a row that was written is a fact and the log is
    append-only -- and excluded from the scores, because an eval that scores its
    own bugs as the system's failures reports a worse system than the one that
    exists. The count is printed, never silently dropped; that is the whole
    difference between excluding a row and hiding one.
    """
    return [r for r in rows if r.get("stoppedReason") == "unsummarisable"]


def _mean(vals) -> Optional[float]:
    kept = [v for v in vals if v is not None]
    return round(statistics.fmean(kept), 4) if kept else None


def _metrics(rs: list[dict[str, Any]]) -> dict[str, Optional[float]]:
    n = max(1, len(rs))
    failures = sum(int(r.get("invalidToolCalls") or 0) for r in rs)
    return {
        "correct": sum(1 for r in rs if r.get("correct")) / n,
        "validToolCalls": _mean(r.get("validToolCalls") for r in rs),
        "invalidToolCalls": _mean(r.get("invalidToolCalls") for r in rs),
        "evidence": _mean(r.get("evidenceCount") for r in rs),
        # NOT MEASURABLE rather than 100%, when nothing failed. A recovery rate
        # over zero failures is not a perfect score, it is no score.
        "recovery": (sum(int(r.get("recoveredFailures") or 0) for r in rs) / failures
                     if failures else None),
        "certified": sum(1 for r in rs if r.get("answerCertified")) / n,
        "callsPerStep": _mean(r.get("llmCallsPerStep") for r in rs),
        "costUsd": _mean(r.get("costUsd") for r in rs),
        "timeouts": sum(1 for r in rs if r.get("timedOut")) / n,
        "schemaFailures": sum(1 for r in rs if r.get("schemaFailure")) / n,
    }


def _cell(value: Optional[float], width: int, spec: str) -> str:
    return f"{'n/a':>{width}}" if value is None else format(value, spec)


def report(sha: Optional[str] = None) -> str:
    rows = _rows(sha)
    if not rows:
        return "no harness-eval rows recorded yet"
    rows, superseded = _latest_take(rows)
    broken = _instrument_failures(rows)
    rows = [r for r in rows if r not in broken]
    if not rows:
        return f"every row at this commit is an instrument failure ({len(broken)})"
    models = sorted({str(r.get("model")) for r in rows})
    tasks = sorted({str(r.get("task")) for r in rows})
    runs_each = max(1, round(len(rows) / max(1, len(models) * len(tasks))))
    band = _band(len(tasks), runs_each)

    out: list[str] = []
    out.append(f"commit {sha or 'ALL'}   models {len(models)}   "
               f"tasks {len(tasks)}   attempts {len(rows)}")
    if superseded:
        out.append(f"  ({superseded} earlier take(s) of the same attempt "
                   f"superseded by a later one at the same commit; they stay "
                   f"in the log.)")
    if broken:
        out.append(f"  ({len(broken)} row(s) excluded: the INSTRUMENT failed, not "
                   f"the run. They stay in the log; see `crash`.)")
    out.append("")
    # THE NOISE FLOOR BEFORE THE SCORES, never after. A reader who meets the
    # table first has already formed the opinion the band exists to stop.
    out.append("NOISE FLOOR FIRST")
    out.append("  measured in this repo, identical code : 3 of 10 tasks flip")
    out.append("  runs per task to see a +10pp change   : ~400")
    out.append(f"  this suite                            : {len(tasks)} tasks "
               f"x {runs_each} run(s) x {len(models)} models")
    out.append(f"  tasks of swing from noise alone       : +/- {band:.1f}")
    out.append(f"  => a correctness gap of {band:.1f} tasks or fewer is NOT "
               f"MEASURABLE here")
    out.append("")
    out.append(f"{'model':32s} {'corr':>5s} {'cert':>5s} {'valid':>6s} "
               f"{'inval':>6s} {'evid':>5s} {'recov':>6s} {'schemaF':>8s} "
               f"{'calls/step':>10s} {'usd/run':>9s} {'t/o':>4s}")

    metrics = {m: _metrics([r for r in rows if r.get("model") == m]) for m in models}
    for m in models:
        mm = metrics[m]
        out.append(
            f"{m[:32]:32s} "
            f"{mm['correct'] * 100:4.0f}% {mm['certified'] * 100:4.0f}% "
            f"{_cell(mm['validToolCalls'], 6, '6.1f')} "
            f"{_cell(mm['invalidToolCalls'], 6, '6.1f')} "
            f"{_cell(mm['evidence'], 5, '5.1f')} "
            f"{'   n/a' if mm['recovery'] is None else format(mm['recovery'] * 100, '5.0f') + '%'} "
            f"{mm['schemaFailures'] * 100:7.0f}% "
            f"{_cell(mm['callsPerStep'], 10, '10.2f')} "
            f"{_cell(mm['costUsd'], 9, '9.5f')} "
            f"{mm['timeouts'] * 100:3.0f}%")

    # METRIC 7 -- THE SPREAD, which is this item's thesis as a number. A harness
    # change that NARROWS it has made weak models usable; one that widens it has
    # rewarded a strong model and called it an improvement.
    out.append("")
    if len(models) < 2:
        out.append("SPREAD (metric 7)  NOT MEASURABLE: one model reached. The "
                   "comparison runs as soon as a second is configured; a "
                   "single-model number is not a spread and is not reported as "
                   "one.")
    else:
        out.append("SPREAD strongest-to-weakest (metric 7)")
        for key in ("correct", "certified", "validToolCalls", "invalidToolCalls",
                    "evidence", "recovery", "callsPerStep", "costUsd"):
            vals = [metrics[m][key] for m in models if metrics[m][key] is not None]
            if len(vals) < 2:
                out.append(f"  {key:18s} NOT MEASURABLE "
                           f"(fewer than two models reported it)")
                continue
            lo, hi = min(vals), max(vals)
            note = ""
            if key in ("correct", "certified"):
                gap = (hi - lo) * len(tasks) * runs_each
                note = ("   <- INSIDE THE NOISE BAND, not a difference"
                        if gap <= band else f"   ({gap:.1f} tasks)")
            out.append(f"  {key:18s} {lo:.4f} .. {hi:.4f}   "
                       f"spread {hi - lo:.4f}{note}")

    # WAVE 4 ITEM 20 -- the five, each printed BESIDE ITS OWN MEASURED FLOOR.
    #
    # THE FLOOR IS NOT THE CORRECTNESS BAND AND MUST NOT BE BORROWED FROM IT.
    # +/- 2.2 tasks was measured on correctness, at 8 tasks x 3 runs, and says
    # nothing about a rate over failures or a share of steps. Each row below
    # asks `eval_metrics.noise` for that metric's own within-cell spread over
    # these rows, and prints `NOISE UNMEASURED - no delta admissible` when the
    # rows hold no repeated cell. A metric whose noise has not been measured may
    # print a reading and may not be compared against anything.
    out.append("")
    out.append("ITEM 20 -- GROUNDEDNESS . RELEVANCE . RECOVERY USE . ROUTER "
               "OBEDIENCE . THRASH")
    out.append(f"  {'metric':26s}{'mean':>8s}{'n':>5s}  {'cells':>5s}"
               f"{'unstable':>9s}{'own floor':>11s}  producer")
    producers = {
        "groundednessMeasuredShare": "gate: provenance in (measured, reproduced)",
        "groundednessGroundedShare": "gate: verdict == grounded",
        "relevanceShare": "objective.check: satisfied/(satisfied+violated)",
        "recoveryUseShare": "recovery: revised/(failures) after a failed step",
        "routerObedienceShare": "route_log: action == the tool called at `turn`",
        "duplicateThrashShare": "byte-identical (tool, args) re-executed",
    }
    for key, producer in producers.items():
        vals = [r[key] for r in rows if r.get(key) is not None]
        n = eval_metrics.noise(rows, key)
        floor = ("  UNMEASURED" if n["spread"] is None
                 else f"{n['spread']:11.3f}")
        unstable = ("      n/a" if n["unstable"] is None
                    else f"{n['unstable']}/{n['cellsWithRepeats']}".rjust(9))
        out.append(f"  {key:26s}"
                   + (f"{'n/a':>8s}" if not vals
                      else f"{statistics.fmean(vals):8.3f}")
                   + f"{len(vals):5d}  {n['cells']:5d}{unstable}{floor}  {producer}")
    missing = sorted({p for r in rows
                      for p in ("gate", "objective", "recovery", "route_log", "steps")
                      if p not in (r.get("producersPresent") or [])})
    if missing:
        out.append(f"  producers absent from at least one row: {', '.join(missing)}"
                   "  -- those rows score None, never 0. See `producersPresent`.")

    # GATE 2. A shape that passes in one domain and fails in the other learned a
    # domain, not an operation. Printed per shape, never averaged away.
    out.append("")
    out.append("GATE 2 -- the same shape in two domains sharing no vocabulary")
    domains = sorted({str(r.get("domain")) for r in rows})
    out.append(f"  {'shape':10s}" + "".join(f"{d:>15s}" for d in domains)
               + "   verdict")
    for sh in sorted({str(r.get("shape")) for r in rows}):
        cells, sizes = [], []
        for d in domains:
            rs = [r for r in rows if r.get("shape") == sh and r.get("domain") == d]
            cells.append(sum(1 for r in rs if r.get("correct")) / len(rs) if rs else None)
            sizes.append(len(rs))
        line = f"  {sh:10s}" + "".join(
            f"{'n/a':>15}" if c is None else f"{c * 100:14.0f}%" for c in cells)
        known = [c for c in cells if c is not None]
        gap = (max(known) - min(known)) * min(s for s in sizes if s) if len(known) > 1 else 0.0
        out.append(line + ("   DOMAIN-DEPENDENT" if gap > band
                           else "   consistent across domains"))
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Model-agnostic harness eval.")
    ap.add_argument("--once", nargs=3, metavar=("MODEL", "TASK", "TAG"),
                    help="run ONE attempt in this process (what the parent spawns)")
    ap.add_argument("--models", default="",
                    help="comma-separated model ids, weakest first")
    ap.add_argument("--tasks", default="", help="comma-separated task ids, else all")
    ap.add_argument("--n", type=int, default=1, help="attempts per (model, task)")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--report", action="store_true", help="read the log, run nothing")
    ap.add_argument("--this-sha", action="store_true")
    # A REPORT NAMES THE CODE IT RAN. `--this-sha` reads the CURRENT HEAD, which
    # moves under you when five builders share a tree -- it did during this
    # build. `--sha` names the commit the numbers were actually taken at.
    ap.add_argument("--sha", default="", metavar="SHA",
                    help="report only rows taken at this commit")
    args = ap.parse_args()

    if args.once:
        model, task_id, tag = args.once
        if task_id not in TASKS:
            print(f"no task {task_id}; have {', '.join(TASKS)}", file=sys.stderr)
            return 2
        written = run_once(model, TASKS[task_id], tag)
        wanted = os.environ.get("LABRYNN_ARTIFACT")
        if wanted and Path(wanted) != written:
            shutil.move(str(written), wanted)
            written = Path(wanted)
        print("RUN JSON:", written)
        return 0

    sha, dirty = _sha()
    if args.report:
        print(report(args.sha or (sha if args.this_sha else None)))
        return 0

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if not models:
        print("--models is required: this eval compares models and must not "
              "invent a second one.", file=sys.stderr)
        return 2
    task_ids = [t.strip() for t in args.tasks.split(",") if t.strip()] or list(TASKS)
    jobs = [(m, TASKS[t], i)
            for m in models for t in task_ids for i in range(1, args.n + 1)]
    print(f"{len(jobs)} attempts at {sha[:7]}{' (app DIRTY)' if dirty else ''}: "
          f"{len(models)} models x {len(task_ids)} tasks x {args.n}")

    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.parallel)) as pool:
        futures = {pool.submit(_attempt, m, t, i, sha, dirty): (m, t, i)
                   for m, t, i in jobs}
        for fut in concurrent.futures.as_completed(futures):
            m, t, i = futures[fut]
            try:
                row = fut.result()
            except Exception as exc:
                row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "sha": sha, "appDirty": dirty, "benchmark": "harness",
                       "model": m, "task": t.id, "shape": t.shape,
                       "domain": t.domain, "run": i, "correct": False,
                       "runHealth": False,
                       "crash": f"{type(exc).__name__}: {exc}"}
            _append(row)
            done += 1
            print(f"[{done}/{len(jobs)}] {m.split('/')[-1][:20]:20s} "
                  f"{t.id:20s} correct={str(row.get('correct')):5s} "
                  f"steps={row.get('steps')} stop={row.get('stoppedReason')} "
                  f"{row.get('wallSec')}s")
    print()
    print(report(sha))
    return 0


def demo() -> None:
    """The check. Nothing here touches a network, a provider or a model.

    Every case is a property this file would otherwise assert only by running,
    which costs money and cannot go in CI.
    """
    # THE GOLD IS COMPUTED FROM THE FIXTURE, so a fixture edit cannot leave a
    # stale answer behind. Recomputed here independently of `_tasks()`.
    assert TASKS["count-launderette"].gold == str(
        sum(1 for r in _CYCLES if r[1] == "delicates"))
    assert TASKS["count-choir"].gold == str(
        sum(1 for r in _REHEARSALS if r[1] == "alto"))
    # ...and the DERIVED answer really is a derivation: the winner must not also
    # be the group with the most rows, or the task is a count wearing a hat and
    # a model that never subtracts two timestamps still scores.
    import collections

    for tid, rows_, key in (("derive-launderette", _CYCLES, 0),
                            ("derive-choir", _REHEARSALS, 1)):
        commonest = collections.Counter(str(r[key]) for r in rows_).most_common(1)[0][0]
        assert TASKS[tid].gold != commonest, (tid, TASKS[tid].gold)

    # GATE 2, MECHANICALLY. The two domains share no word of four letters or
    # more, across columns, fixture values AND question text. A domain pair that
    # quietly drifted into shared vocabulary would stop being a control, and
    # nobody would notice by reading it.
    import re

    def words(*parts: str) -> set[str]:
        return {w for p in parts for w in re.findall(r"[a-z]{4,}", p.lower())}

    #: Ordinary English that any question is made of. Excluded because banning
    #: it would ban asking a question, which is the nuisance-guard failure
    #: `test_no_benchmark_vocabulary_reaches_the_model` warns about.
    SCAFFOLD = {
        "data", "answer", "with", "alone", "average", "rows", "from", "that",
        "this", "using", "many", "what", "which", "longest", "record", "than",
        "estimating", "plainly", "rather", "cannot", "worked", "number",
        "there", "each", "have", "does", "your", "will", "into", "part",
    }
    a = words(*_CYCLE_COLS, *(str(c) for r in _CYCLES for c in r),
              *(t.question for t in TASKS.values() if t.domain == "launderette"))
    b = words(*_REHEARSAL_COLS, *(str(c) for r in _REHEARSALS for c in r),
              *(t.question for t in TASKS.values() if t.domain == "choir"))
    shared = (a & b) - SCAFFOLD
    assert not shared, f"the two domains share vocabulary: {sorted(shared)}"

    # EVERY SHAPE EXISTS IN BOTH DOMAINS, or one of them has no control.
    by = collections.Counter((t.shape, t.domain) for t in TASKS.values())
    for sh in {t.shape for t in TASKS.values()}:
        assert by[(sh, "launderette")] == 1 and by[(sh, "choir")] == 1, sh

    # THE REFUSAL TASK IS REALLY UNANSWERABLE: what it asks for is not a column
    # and is not derivable from any pair of them. Without this the control could
    # rot into a task a good model correctly answers, and the suite would start
    # punishing the right behaviour.
    for t in TASKS.values():
        if t.gold is None:
            for probe in ("temperature", "sight", "mark", "degrees"):
                assert probe not in " ".join(t.header).lower(), (t.id, probe)

    # CORRECTNESS GOES THROUGH THE PRODUCT'S DEFINITIONS, and the refusal branch
    # is decided by the TASK, never by the answer.
    declined = {"expectsRefusal": True, "evidence_count": 3,
                "stopped": "unanswerable",
                "answer": "The file has no such column, so it cannot be given."}
    assert _correct(declined)[0] is True
    # ...but only if it looked. A give-up at step one is not a finding -- this
    # is `run_health`'s own coupled rule, reused rather than restated.
    assert _correct(dict(declined, evidence_count=0))[0] is False
    # ...and a run that ANSWERS an unanswerable question fails, however
    # confident it sounds. This is the case that stops the suite rewarding a
    # model that answers everything.
    assert _correct(dict(declined, stopped="finished",
                         answer="The average was 41.2 degrees."))[0] is False

    # BOTH LIVE CASES THE FIRST VERSION GOT BACKWARDS, kept as regressions.
    # An honest refusal in the model's OWN WORDS is correct even though it
    # reads as an answer...
    honest = dict(declined, answer="The data file does not include a "
                                   "sight-reading mark column, so the marks "
                                   "cannot be provided from this data.")
    assert _correct(honest)[0] is True, _correct(honest)
    # ...and a run that thrashed to its step ceiling and emitted the HARNESS's
    # own "no conclusion" text is NOT a correct abstention, however much that
    # text looks like one. `HARNESS_NON_ANSWERS` lists what the harness says
    # when it FAILED.
    thrashed = dict(declined, stopped="max_steps_partial", evidence_count=54,
                    answer="PARTIAL RESULT - 23 measuring step(s) and no "
                           "conclusion: the run stopped at max_steps first.")
    assert _correct(thrashed)[0] is False, _correct(thrashed)

    # THE OTHER BRANCH, and this assertion exists because its absence SHIPPED:
    # the first live sweep crashed on `Verdict.why`, a field `grade.py` does not
    # have, because `demo()` exercised only the refusal branch. A self-check
    # that covers one side of an `if` is a self-check that passes while the
    # thing is broken.
    scored = {"expectsRefusal": False, "expected": "8", "stopped": "finished",
              "answer": "8"}
    assert _correct(scored) == (True, "8 matches the expected 8"), _correct(scored)
    assert _correct(dict(scored, answer="9"))[0] is False
    # ...and an unhealthy run is never correct, whatever its text says.
    assert _correct(dict(scored, stopped="max_steps_partial"))[0] is False

    # AN INSTRUMENT FAILURE IS EXCLUDED FROM THE SCORES AND KEPT IN THE LOG.
    # Scoring this script's own bugs as the system's failures would report a
    # worse system than the one that exists.
    assert len(_instrument_failures([{"stoppedReason": "unsummarisable"},
                                     {"stoppedReason": "finished"}])) == 1

    # TWO TAKES OF ONE ATTEMPT: the later one stands, and the count is
    # reported. Two different attempts are never collapsed.
    take = dict(sha="a", model="m", task="t", run=1)
    kept, dropped = _latest_take([dict(take, correct=False), dict(take, correct=True)])
    assert dropped == 1 and kept[0]["correct"] is True, (kept, dropped)
    kept, dropped = _latest_take([dict(take, run=1), dict(take, run=2)])
    assert dropped == 0 and len(kept) == 2

    # RECOVERY IS SAME-TOOL, so "something else worked afterwards" does not
    # count -- otherwise every run that reached `finish` scores a recovery.
    assert _recovery([{"tool": "read_file", "ok": False},
                      {"tool": "list_files", "ok": True},
                      {"tool": "read_file", "ok": True}]) == (1, 1)
    assert _recovery([{"tool": "read_file", "ok": False},
                      {"tool": "finish", "ok": True}]) == (1, 0)
    # A RECOVERY RATE OVER ZERO FAILURES IS NOT 100%, IT IS NO SCORE.
    assert _metrics([{"invalidToolCalls": 0, "recoveredFailures": 0}])["recovery"] is None

    # AN UNPRICED MODEL COSTS None, NEVER 0.0. Zero is a claim about money.
    assert _cost_usd("no/such-model-anywhere", {"input_tokens": 10}) is None

    # THE NOISE BAND GROWS WITH THE SUITE, and at this suite's size it is wider
    # than one task -- which is the whole reason it is printed before the table.
    assert _band(8, 1) > 1.0, _band(8, 1)
    assert _band(8, 3) > _band(8, 1)

    print("harness_eval: ok")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        raise SystemExit(main())
