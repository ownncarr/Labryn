"""The measurement corridor: a fixed task set, N runs each, every attempt logged.

WHY THIS EXISTS. Commit `050cd85` reverted three verified fixes for "no measured
improvement", and its own message says why the measurement could not have seen
one: *"the variance between two runs of one task is larger than any effect
claimed for them."* Nothing on disk could contradict that, because nothing on
disk was better than n=1 -- four stored artifacts, one run each, four tasks out
of 361, and no log at all.

So this script's PRIMARY OUTPUT IS THE VARIANCE, not the score. A benchmark
number with no spread beside it is not a measurement, it is an anecdote with a
decimal point. Until the corridor says how much two runs of one task differ,
no Round-2 change can be called an improvement, and the previous attempt at
exactly this died on exactly that.

THREE RULES, and each one is a defect this repository has already paid for.

1. EVERY ATTEMPT IS LOGGED, including the crashes. `qa_report.py`'s own header
   states it: "a run that happened is a fact, and rewriting the log to make a
   later run look better is the one thing a QA record must not allow." A log
   that records only the good runs is the same defect as a grader that cannot
   tell a failure from a success.

2. THE COMMIT SHA IS IN EVERY ROW. A baseline is a statement about a version.
   Round 2 has four agents editing `app/` concurrently; a number without the
   sha it was taken at cannot be compared to anything.

3. EVERY ATTEMPT GETS ITS OWN PROJECT. The project is the unit of persistence --
   the workspace directory, and the `findings`/`mem` rows `recall()` feeds back
   into the next run of the same project. Repeating a task three times under one
   project name does not measure the system three times; it measures it once and
   then twice with its own previous conclusions in hand. Measured on this
   machine: `workspace/dabstep-1464/fee_ids.txt` holds that task's exact 416-id
   gold answer, left behind by an earlier run. `LABRYNN_RUN_TAG` is how the two
   runners give each attempt a fresh project; the workspace is deleted after the
   row is written, because a corridor pass otherwise costs 23 MB of payments.csv
   per attempt.

    python scripts/benchmarks/corridor.py             # one full pass, n=3
    python scripts/benchmarks/corridor.py --n 1 --only dabstep
    python scripts/benchmarks/corridor.py --tasks 1,59
    python scripts/benchmarks/corridor.py --report    # variance, no runs
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[1]
#: THE LOG IS THE COUNCIL'S MEMORY, so it lives in the main checkout even when
#: the runs do not. A baseline has to be taken against a KNOWN `app/`, and in a
#: round where four agents are editing `app/` concurrently the working tree is
#: neither the before nor the after -- so the pass is run from a detached
#: worktree at the baseline commit, with `CORRIDOR_LOG` pointing the rows back
#: here. `sha` and `appDirty` then say exactly what was measured.
LOG = Path(os.environ.get("CORRIDOR_LOG") or (HERE / "qa_log.jsonl"))

sys.path.insert(0, str(HERE))
sys.path.insert(0, str(BACKEND))

# THE PRODUCT OWNS THE SPELLING OF ITS OWN GATE KEYS, so it is imported and
# never retyped: the first version of this file wrote `gate.get("blocking")`, a
# key `GateResult.to_dict()` has never emitted, and would have logged `null` for
# the one field the corridor exists to observe -- the same dead key WARDEN was
# removing from `run_health.assess` in the same round.
#
# THE FALLBACK IS NOT A FAIL-OPEN. A baseline has to be runnable against the
# commit it is a baseline OF, and a tree from before WARDEN's fix has no such
# constant. The fallback is the key the gate is MEASURED to emit (verified on a
# stored artifact: `gate: {certifiable: false, blocking_count: 2}`), and the era
# is written onto every row, so no reader can mistake a pre-fix certification
# column for a post-fix one. Silence would be the fail-open; a recorded
# difference is not.
try:  # noqa: E402
    from app.run_health import GATE_CERTIFIABLE

    CERTIFIED_ERA = f"gate.{GATE_CERTIFIABLE}"
except ImportError:  # the tree predates the certification fix
    GATE_CERTIFIABLE = "certifiable"
    CERTIFIED_ERA = "PRE-FIX: run_health read gate['blocking'], a key that does not exist"

#: THE FIXED TASK SET. It is fixed so that two rounds' numbers mean the same
#: thing; changing it is allowed, but it invalidates every comparison to an
#: earlier pass and must be announced, not slipped in.
#:
#: THE CONFOUND IT IS BUILT AROUND, measured rather than assumed: of DABstep's
#: 295 `hard` tasks, 286 use the word "fee" and the remaining 9 ask which ACI or
#: MCC is "most expensive" -- which is the fee table by another name. So the
#: hard tier and the rule-table family are THE SAME SET. "hard vs easy" and
#: "rule-table vs not" cannot be varied independently on this benchmark, and any
#: report that treats them as two axes is reporting one axis twice. Difficulty
#: is therefore spanned by including the easy tier, and the rule-table family is
#: covered by the hard tier, with BLADE carrying the shapes neither has.
#:
#: WHAT IS DELIBERATELY EXCLUDED. DABstep 1273 is the most tuned-against task in
#: the repository -- 33 mentions across `app/` -- so its score measures the
#: codebase's memory as much as its ability. It belongs in an overfit canary
#: run, not in the corridor whose numbers we will trust.
DABSTEP: tuple[tuple[str, str, str], ...] = (
    # id,   level,  what shape of question it is
    ("1",    "easy", "scalar count -- the floor; one aggregation, no filter"),
    ("13",   "easy", "argmax over a DERIVED column (hour of day): transform, then reduce"),
    ("30",   "easy", "yes/no comparison between two segments -- a boolean conclusion"),
    ("19",   "easy", "a number to 6 decimals -- exercises numeric tolerance and rounding"),
    ("59",   "easy", "SET answer (3 country codes) behind a filter and a ranking"),
    ("62",   "easy", "ABSTENTION: the gold is 'Not Applicable'. Tells a real "
                     "abstention from a run that gave up -- the certification probe"),
    ("1433", "hard", "rule table -> ONE value ('most expensive MCC at 1 EUR')"),
    ("1683", "hard", "rule table -> a SET, with the record built by a lookup first. "
                     "The clean hard task: not named anywhere in app/"),
)

#: BLADE carries what DABstep structurally cannot: an open-ended modelling
#: question with no gold string, where the measured thing is which variables
#: were chosen and what was fitted. `reading` is the dataset this repo's own
#: README works through; `caschools` is a second one named nowhere in `app/`.
#: `affairs` is deliberately NOT here -- `app/run_health.py` quotes a measured
#: affairs run in its prose, which is the beginning of tuning against it.
#:
#: BLADE RUNS ARE GRADED ON HEALTH ONLY, and the log says so with
#: `correct: null`. Real BLADE correctness needs the notebook kernel and an LLM
#: judge (`scripts/blade/score.py`), which is minutes and money per submission
#: and cannot run inside a 30-attempt loop. Health, step count and stopped
#: reason are still the variance measurement the council asked for; pretending
#: they were a correctness score would be the grader defect wearing a new hat.
BLADE: tuple[tuple[str, str, str], ...] = (
    ("reading", "blade", "open modelling: pick a DV, an IV and controls, fit a model"),
    ("caschools", "blade", "open modelling on a second domain, named nowhere in app/"),
)

#: The step ceiling handed to every run. The budget engine narrows it per run
#: (measured: 25 requested, 15 and 19 granted), so this is a ceiling and not a
#: setting -- which is itself a source of variance the log records via `steps`.
MAX_STEPS = 25

#: A single attempt that has not finished in this long is recorded rather than
#: hanging the pass.
#:
#: CORRECTED 2026-09-18, and the old comment was wrong in a way that would have
#: corrupted this round's baseline. It read "a healthy serial attempt takes 6-10
#: minutes"; the completed attempts actually ran 73-815 s, and 815 s is 13.6 min
#: -- already outside the range its own justification claimed. PULSE then
#: measured the step cost: **58.1 s median, 61.7 s mean**. A run granted 17
#: steps therefore needs ~988 s and one granted 19 needs ~1,104 s BEFORE setup,
#: so a HEALTHY hard run sat barely inside 1,200 s and any above-median step
#: pushed it out -- where it was logged as a timeout, indistinguishable from a
#: genuine hang, ON EXACTLY THE HARD TIER THE CORRIDOR EXISTS TO MEASURE.
#:
#: 25 steps x 61.7 s = 1,543 s plus setup. 1,800 gives that headroom and is
#: still far below anything a real hang would reach.
TIMEOUT_SEC = 1800

#: DEFAULT 1, AND THE MEASUREMENT SAYS SO. `--parallel 4` was tried first and
#: all four attempts DEADLOCKED: 10 seconds of CPU each over 30 minutes, zero
#: steps taken, all four timed out. A single attempt in the same worktree
#: completed in 8 minutes using 213 seconds of CPU. Whatever the shared
#: resource is -- the machine runs one gRPC engine bus on :50051 that every
#: run's code execution goes through -- concurrent AgentLoops do not survive
#: it, and that is a product fact worth someone's attention rather than a
#: corridor setting to tune. The four timeouts are in `qa_log.jsonl`; an
#: attempt that happened is a fact, including this kind.
DEFAULT_PARALLEL = 1


def _sha() -> tuple[str, bool]:
    """The commit this baseline is OF, and whether the tree was dirty.

    Dirty matters: Round 2 has four agents editing `app/` concurrently, so a row
    whose sha is clean and a row whose sha is dirty are not the same measurement
    even when the sha string matches.
    """
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=BACKEND,
                             capture_output=True, text=True, timeout=30).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "app"],
                                    cwd=BACKEND, capture_output=True, text=True,
                                    timeout=60).stdout.strip())
        return sha or "unknown", dirty
    except Exception:
        return "unknown", True


def _machine_load(seconds: float = 1.0) -> dict[str, Any]:
    """How busy the machine was when this attempt started.

    THIS IS NOT TELEMETRY, IT IS THE DIFFERENCE BETWEEN A MEASUREMENT AND A
    RUMOUR. `DEFAULT_MAX_TIME_MIN` is 10, so a run has a WALL-CLOCK budget: if
    the machine is saturated it burns that budget waiting for a core and dies
    having taken zero steps. The failure is indistinguishable, in the artifact,
    from Labrynn thrashing -- same `crashed`, same `steps: 0`.

    MEASURED, and it cost this round two baseline attempts. The first pass was
    read as "concurrent AgentLoops deadlock": four attempts, 10 seconds of CPU
    each over 30 minutes, zero steps. Then a SERIAL attempt failed the same way,
    which the deadlock story could not explain. The machine was at 100% with
    SIX pytest suites running -- other council seats working in parallel, which
    is what a nine-agent round looks like. There was no deadlock. There was no
    core.

    So the load goes on every row. A reader who does not know whether an attempt
    was starved cannot tell a broken harness from a busy laptop, and would file
    the second as the first.
    """
    try:
        import psutil

        procs = [p for p in psutil.process_iter(["name"])
                 if str(p.info.get("name") or "").lower().startswith("python")]
        return {"cpuPercent": psutil.cpu_percent(interval=seconds),
                "pythonProcs": len(procs), "cores": psutil.cpu_count()}
    except Exception:  # never the reason an attempt cannot run
        return {}


#: Above this, an attempt is competing for a core and its wall clock -- and
#: therefore whether it finished at all -- says more about the machine than
#: about Labrynn. `--under-load` runs anyway; the rows still carry the number.
QUIET_CPU_PERCENT = 55.0


def _tool_sequence(steps: list[dict[str, Any]]) -> list[str]:
    """What the run actually spent itself on, in order, with `!` on a failure.

    The clearest signal in every failure so far was never in an observation and
    never in a pass/fail column: it was that 37 of 101 steps went to one tool
    that ran zero times. That is one line here and invisible everywhere else.
    """
    return [f"{s.get('tool') or '<none>'}{'' if s.get('ok') else '!'}" for s in steps]


def _run_once(bench: str, task: str, level: str, shape: str, idx: int,
              sha: str, dirty: bool) -> dict[str, Any]:
    """One attempt, in its own process and its own project. Always returns a row."""
    import grade as grader
    import qa_report

    tag = f"-c{sha[:7]}-r{idx}"
    if bench == "dabstep":
        script, arg, project = "scripts/benchmarks/run_dabstep.py", task, f"dabstep-{task}{tag}"
        artifact = HERE / f"dabstep_{task}_run.json"
    else:
        script, arg, project = "scripts/blade/run_task.py", task, f"blade-{task}{tag}"
        artifact = BACKEND / "scripts" / "blade" / f"blade_{task}_run.json"

    # DELETE THE ARTIFACT FIRST. Otherwise an attempt that dies before writing
    # leaves the PREVIOUS attempt's file in place and the corridor logs it
    # again, under this attempt's index -- a log that quietly duplicates its
    # best row is the defect this whole file exists to prevent.
    artifact.unlink(missing_ok=True)

    env = dict(os.environ, LABRYNN_RUN_TAG=tag, PYTHONIOENCODING="utf-8")
    load = _machine_load()
    started = time.perf_counter()
    crashed = ""
    # A TIMEOUT IS NOT A CRASH and must not be logged as one. A crash means the
    # process died; a timeout means WE stopped waiting, which is a fact about
    # this script's patience and not about the run. Collapsing them is the
    # council's signature defect -- two states, one field -- and it had got
    # inside the instrument, which is the one place we agreed it must not.
    timed_out = False
    try:
        proc = subprocess.run([sys.executable, script, arg, str(MAX_STEPS)],
                              cwd=BACKEND, env=env, capture_output=True,
                              text=True, errors="replace", timeout=TIMEOUT_SEC)
        if proc.returncode != 0 and not artifact.exists():
            crashed = (proc.stderr or proc.stdout or "")[-400:].strip() or "nonzero exit"
    except subprocess.TimeoutExpired:
        crashed = f"timed out after {TIMEOUT_SEC}s"
        timed_out = True
    wall = time.perf_counter() - started

    row: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha": sha, "appDirty": dirty, "benchmark": bench, "task": task,
        "level": level, "shape": shape, "run": idx, "runTag": tag,
        "wallSec": round(wall, 1), "maxStepsRequested": MAX_STEPS,
        # WHAT `answer_certified` MEANT WHEN THIS ROW WAS WRITTEN. WARDEN
        # changed it mid-round: it used to read `gate["blocking"]`, a key the
        # gate has never emitted, so it was `healthy and not None` -- every
        # healthy run certified. It now reads `gate["certifiable"]` and denies
        # certification to an abstention. Rows from before the change are NOT
        # comparable on that column and they are identifiable by the ABSENCE of
        # this key, which is why it is derived from the import rather than
        # typed: a row cannot claim an era its own code did not have.
        "certifiedMeans": CERTIFIED_ERA,
        # Whether this attempt had a machine to run on. Without it, a starved
        # run and a thrashing run are the same row.
        "load": load,
        "starved": bool(load.get("cpuPercent", 0) >= QUIET_CPU_PERCENT),
        "timedOut": timed_out,
        "timeoutSec": TIMEOUT_SEC,
    }

    if not artifact.exists():
        # A crash IS a result. It is the least-reported and most-informative
        # kind, and a corridor that skipped it would report a better system
        # than the one that exists.
        # TWO REASONS, TWO WORDS. `timeout` says this script stopped waiting;
        # `crashed` says the process died. A reader who cannot tell them apart
        # cannot tell a slow hard task from a hung one, and the corridor exists
        # to measure the hard tier.
        row.update({"correct": False, "runHealth": False, "answerCertified": False,
                    "stoppedReason": "timeout" if timed_out else "crashed",
                    "steps": 0, "failedSteps": 0,
                    "evidenceCount": 0, "toolSeq": [], "toolMix": {},
                    "tokens": None, "quarantinedEndpoints": None,
                    "crash": crashed or "no artifact written"})
        return row

    run = json.loads(artifact.read_text(encoding="utf-8"))
    steps = run.get("steps") or []
    summary = qa_report.summarise(artifact, task=f"{bench}-{task}")
    health = run.get("health") or {}
    gate = run.get("gate") or {}
    stopped = str(run.get("stopped") or "")
    answer, expected = str(run.get("answer") or ""), str(run.get("expected") or "")

    # `correct` is the GRADER's verdict, never this file's, and it is None --
    # not False -- for BLADE, which publishes no gold answer. A missing score
    # recorded as a zero is a lie the arithmetic would then spread.
    verdict = grader.grade(expected, answer, stopped) if bench == "dabstep" else None

    row.update({
        "correct": None if verdict is None else verdict.benchmark_correct,
        "whyCorrect": "" if verdict is None else verdict.why_correct[:220],
        "method": "" if verdict is None else verdict.method,
        "stoppedReason": stopped,
        "detail": str(run.get("detail") or "")[:200],
        # From the product's own `health()`, not recomputed here.
        "runHealth": bool(health.get("run_health", summary.get("runHealth"))),
        "answerCertified": bool(health.get("answer_certified",
                                           summary.get("answerCertified"))),
        "evidenceCount": int(run.get("evidence_count") or 0),
        "gateRefusals": int(run.get("gate_refusals") or 0),
        # The gate's own verdict, so what it decided can be audited later. A
        # live certification bug survived four stored runs because nothing on
        # disk recorded this.
        # THE KEY NAME IS IMPORTED, NOT RETYPED. The first version of this line
        # read `gate.get("blocking")` -- a key `GateResult.to_dict()` has never
        # emitted -- so every row would have recorded `null` for the one field
        # the corridor exists to observe. That is the identical defect WARDEN
        # was removing from `run_health.assess` in the same round, written a
        # second time by a second consumer from the same stale reading. A
        # stringly-typed key duplicated across a module boundary fails open;
        # importing it makes a typo an ImportError at load.
        "gateCertifiable": gate.get(GATE_CERTIFIABLE),
        "gateBlockingCount": gate.get("blocking_count"),
        "gateClaimsChecked": gate.get("claims_checked"),
        # The blocking verdicts themselves, trimmed. `blocking_count` says how
        # many; only this says WHAT, which is what an audit of a certification
        # decision actually needs.
        "gateBlockingVerdicts": [
            {"kind": v.get("kind"), "text": str(v.get("text") or "")[:80],
             "reason": str(v.get("reason") or "")[:120]}
            for v in (gate.get("verdicts") or [])
            if str(v.get("verdict") or "") not in ("grounded", "ok")
        ][:6],
        "steps": len(steps),
        "failedSteps": summary["failedSteps"],
        "failureDensity": summary["failureDensity"],
        "toolMonoculture": summary["toolMonoculture"],
        "busiestTool": summary["busiestTool"],
        "toolMix": summary["toolMix"],
        "toolSeq": _tool_sequence(steps),
        # Per-step timing, which the artifact dropped until Round 2: without it
        # no timing claim about a run is falsifiable.
        # THE RUN'S OWN LEDGER TOTAL, not a derivation from it. Until this
        # field existed, every token number in this project was inferred, and
        # PULSE said plainly that nobody -- including him -- could state a
        # benchmark run's token cost as a fact. `measured` rides along because
        # an estimated total and a counted one are different facts.
        "tokens": (run.get("usage") or {}).get("total_tokens"),
        "tokensMeasured": bool((run.get("usage") or {}).get("measured")),
        "llmCalls": (run.get("usage") or {}).get("calls"),
        # Empty list = the quarantine did not fire. That is a MEASUREMENT, and
        # it is the one PULSE needs: 30 empty rows kill the idea of persisting
        # it, a non-empty one makes the payoff real.
        "quarantinedEndpoints": run.get("quarantined_endpoints") or [],
        "stepSecTotal": round(sum(float(s.get("durationSec") or 0) for s in steps), 1),
        "stepSecMax": round(max((float(s.get("durationSec") or 0) for s in steps),
                                default=0.0), 1),
        "answer": answer[:300],
        "expected": expected[:300],
    })

    # The project directory is ~25 MB of copied context per attempt.
    shutil.rmtree(BACKEND / "workspace" / project, ignore_errors=True)
    return row


_LOG_LOCK = threading.Lock()


def _append(row: dict[str, Any]) -> None:
    """APPEND. Never overwrite, never rewrite, never drop a bad row."""
    with _LOG_LOCK, LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def rows(sha: Optional[str] = None) -> list[dict[str, Any]]:
    if not LOG.exists():
        return []
    out = [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines()
           if line.strip()]
    out = [r for r in out if "run" in r]  # older qa_report rows have no attempt index
    return [r for r in out if r.get("sha") == sha] if sha else out


def _need_n(p: float, delta: float) -> int:
    """Runs PER TASK PER ARM to detect a `delta` shift in correctness.

    Normal approximation at 80% power / alpha 0.05 two-sided: n = 16*p*(1-p)/d².
    Crude on purpose -- the point is the ORDER OF MAGNITUDE. If it says 60, then
    n=3 cannot see the effect and a claim built on n=3 is a claim about noise.
    """
    p = min(max(p, 0.05), 0.95)  # a floor, so p=0 does not report n=0
    return max(1, int(round(16 * p * (1 - p) / (delta * delta))))


def report(sha: Optional[str] = None, include_dirty: bool = False) -> str:
    """The variance table. `include_dirty` reads rows taken on a WORKING TREE.

    WHY THE ESCAPE HATCH EXISTS, and why it is opt-in. Dirty rows are excluded
    by default so a working-tree number can never be mistaken for a baseline at
    a commit. But the exclusion had a trap in it: a full n=3 pass against a
    dirty tree costs ~5.7 hours and would then print "no attempt was taken on a
    clean tree" -- five hours of real runs, an empty report, and nothing saying
    the rows were there all along.

    So the rows can be read, ON CONDITION that the reader asked for them and the
    header says what they are. That is the same bargain the starved and
    load-unrecorded rows get: kept, named, never silently counted.
    """
    data = rows(sha)
    if not data:
        return "no corridor attempts recorded yet"
    out: list[str] = []
    if include_dirty:
        out.append("!! INCLUDING WORKING-TREE ROWS. These name no commit: `sha` is "
                   "the last commit, NOT the code that ran. Not a baseline.")
        out.append("")
    # A ROW TAKEN AGAINST A DIRTY `app/` IS NOT PART OF A BASELINE, and in a
    # round where four agents edit `app/` concurrently it is not even part of a
    # consistent one. It STAYS IN THE LOG -- an attempt that happened is a fact
    # -- and is excluded from the aggregate with the exclusion stated, which is
    # the opposite of quietly dropping it.
    dirty_rows = [] if include_dirty else [r for r in data if r.get("appDirty")]
    if not include_dirty:
        data = [r for r in data if not r.get("appDirty")]
    # AND AN ATTEMPT THAT HAD NO CORE IS NOT A MEASUREMENT OF LABRYNN. Same
    # rule as the dirty rows: it stays in the log, it is named, it is excluded.
    # AND A ROW THAT CANNOT SAY WHETHER IT HAD A MACHINE IS NOT A MEASUREMENT.
    # The rows written before `load` existed look identical to clean ones and
    # would be read as a baseline -- which is the very confusion the field was
    # added to end, so they are excluded by the ABSENCE of it rather than
    # quietly trusted. Unknown is not clean; that lesson is already written into
    # `Step.provenance` one directory over.
    unknown_rows = [r for r in data if not r.get("load")]
    starved_rows = [r for r in data if r.get("load") and r.get("starved")]
    data = [r for r in data if r.get("load") and not r.get("starved")]
    if not data:
        return ("no attempt yet was taken on a clean tree AND a quiet machine "
                "AND recorded its load. In the log: "
                f"{len(dirty_rows)} dirty-tree, {len(starved_rows)} CPU-starved, "
                f"{len(unknown_rows)} with the machine load unrecorded.\n"
                "Nothing here is a baseline and reporting any of it as one would "
                "be the defect this corridor exists to prevent.")
    shas = sorted({(r.get("sha", "")[:7], bool(r.get("appDirty"))) for r in data})
    out.append(f"{len(data)} attempts at {len(shas)} commit(s): "
               + ", ".join(f"{s}{'+dirty' if d else ''}" for s, d in shas)
               + (f"  [{len(dirty_rows)} dirty-tree attempt(s) excluded]"
                  if dirty_rows else "")
               + (f"  [{len(starved_rows)} CPU-starved attempt(s) excluded -- the "
                  f"machine was busy, so they measure the laptop not Labrynn]"
                  if starved_rows else "")
               + (f"  [{len(unknown_rows)} attempt(s) excluded: machine load "
                  f"unrecorded, so it cannot be told from a starved one]"
                  if unknown_rows else ""))
    out.append("")
    out.append(f"{'task':16s} {'lvl':5s} {'n':>2s} {'ok':>5s} {'health':>6s} "
               f"{'steps(min..max)':>16s} {'spread':>7s} {'wall s':>8s}  stopped_reasons")

    by = collections.defaultdict(list)
    for r in data:
        by[(r["benchmark"], r["task"])].append(r)

    corrects, spreads = [], []
    for (bench, task), runs in sorted(by.items()):
        n = len(runs)
        scored = [r for r in runs if r.get("correct") is not None]
        ok = sum(1 for r in scored if r["correct"])
        health = sum(1 for r in runs if r.get("runHealth"))
        steps = [int(r.get("steps") or 0) for r in runs]
        walls = [float(r.get("wallSec") or 0) for r in runs]
        reasons = collections.Counter(str(r.get("stoppedReason") or "?") for r in runs)
        med = statistics.median(steps) or 1
        spread = (max(steps) - min(steps)) / med
        spreads.append(spread)
        if scored:
            corrects.append(ok / len(scored))
        out.append(
            f"{bench[:4]}-{task:<11s} {str(runs[0].get('level'))[:5]:5s} {n:2d} "
            f"{(f'{ok}/{len(scored)}' if scored else '  n/a'):>5s} {health}/{n:<4d} "
            f"{f'{min(steps)}..{max(steps)}':>16s} {spread:6.0%} "
            f"{statistics.median(walls):7.0f}  "
            + ", ".join(f"{k}x{v}" if v > 1 else k for k, v in reasons.most_common()))

    out.append("")
    # THE PRIMARY OUTPUT. Everything above is context for these three lines.
    unstable = sum(1 for (b, t), rs in by.items()
                   if len({str(r.get("stoppedReason")) for r in rs}) > 1)
    flips = sum(1 for (b, t), rs in by.items()
                if len({r.get("correct") for r in rs if r.get("correct") is not None}) > 1)
    out.append("VARIANCE -- the number that decides whether any other number means "
               "anything")
    out.append(f"  tasks whose stopped_reason was not the same every run : "
               f"{unstable}/{len(by)}")
    out.append(f"  tasks that were correct on one run and wrong on another: "
               f"{flips}/{len(by)}")
    out.append(f"  median step-count spread within a task, as a fraction of its "
               f"median: {statistics.median(spreads or [0]):.0%}")
    p = statistics.mean(corrects) if corrects else 0.0
    scored_all = [r for r in data if r.get("correct") is not None]
    hits = sum(1 for r in scored_all if r["correct"])
    out.append(f"  per-run correctness across the DABstep set: {p:.0%} "
               f"({hits}/{len(scored_all)} attempts)")
    out.append(f"  runs PER TASK needed to see a +10pp change: ~{_need_n(p, 0.10)}; "
               f"a +20pp change: ~{_need_n(p, 0.20)}")
    # THE HONEST SECOND HALF, and it is the one that makes this corridor usable.
    # The per-task number above is enormous whenever correctness sits mid-range,
    # because a coin needs a lot of flips. But a corridor sitting ON A FLOOR has
    # no variance to beat: if the baseline is 0 of N, then the binomial chance
    # of k successes under "nothing changed" is zero, and the first correct run
    # is already evidence. The unit of the claim is the WHOLE PASS, not one
    # task, and that is the only level at which n=3 can support anything.
    if hits == 0 and scored_all:
        out.append(f"  the DABstep arm is AT THE FLOOR (0/{len(scored_all)}). A "
                   f"change is detectable at this n only because there is no "
                   f"variance to beat: pooled over the pass, >=3 correct of "
                   f"{len(scored_all)} would be a real move. PER TASK, n=3 can "
                   f"still support nothing.")
    else:
        out.append(f"  NOT at the floor, so the per-task number above governs: a "
                   f"claim about ONE task at n=3 is a claim about noise.")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--n", type=int, default=3, help="runs per task (default 3)")
    ap.add_argument("--only", choices=("dabstep", "blade"), default=None)
    ap.add_argument("--tasks", default="", help="comma-separated ids, else the fixed set")
    ap.add_argument("--parallel", type=int, default=DEFAULT_PARALLEL,
                    help="attempts in flight at once within one sweep (default 1)")
    ap.add_argument("--wait-for-quiet", type=int, default=0, metavar="MIN",
                    help="wait up to MIN minutes for the machine to go quiet, then run")
    ap.add_argument("--under-load", action="store_true",
                    help="run even on a busy machine; rows are flagged `starved`")
    ap.add_argument("--report", action="store_true", help="read the log, run nothing")
    ap.add_argument("--this-sha", action="store_true", help="report only the current sha")
    ap.add_argument("--include-dirty", action="store_true",
                    help="report rows taken on a working tree (they name no commit)")
    args = ap.parse_args()

    sha, dirty = _sha()
    if args.report:
        print(report(sha if args.this_sha else None, include_dirty=args.include_dirty))
        return 0

    plan: list[tuple[str, str, str, str]] = []
    if args.only != "blade":
        plan += [("dabstep", t, lvl, shape) for t, lvl, shape in DABSTEP]
    if args.only != "dabstep":
        plan += [("blade", t, lvl, shape) for t, lvl, shape in BLADE]
    if args.tasks:
        keep = {t.strip() for t in args.tasks.split(",") if t.strip()}
        plan = [p for p in plan if p[1] in keep]
    if not plan:
        print("nothing selected")
        return 2

    # PREFLIGHT. A pass started on a busy machine does not produce bad numbers,
    # it produces 20-minute timeouts that LOOK like bad numbers -- which is the
    # more expensive outcome, because somebody files them as a Labrynn defect.
    load = _machine_load(seconds=2.0)
    cpu = float(load.get("cpuPercent") or 0.0)
    # A pass needs a quiet machine and this one is shared with eight other
    # seats, so the useful behaviour is to TAKE the window when it opens rather
    # than make somebody sit and watch for it.
    if args.wait_for_quiet and cpu >= QUIET_CPU_PERCENT and not args.under_load:
        deadline = time.time() + args.wait_for_quiet * 60
        print(f"machine at {cpu:.0f}% CPU; waiting up to "
              f"{args.wait_for_quiet} min for it to fall below "
              f"{QUIET_CPU_PERCENT:.0f}%", flush=True)
        while time.time() < deadline and cpu >= QUIET_CPU_PERCENT:
            load = _machine_load(seconds=30.0)
            cpu = float(load.get("cpuPercent") or 0.0)
        print(f"machine at {cpu:.0f}% CPU after waiting", flush=True)
    if cpu >= QUIET_CPU_PERCENT and not args.under_load:
        print(f"REFUSING TO START: the machine is at {cpu:.0f}% CPU with "
              f"{load.get('pythonProcs')} python processes running.\n"
              f"Every run has a wall-clock budget (DEFAULT_MAX_TIME_MIN), so a "
              f"starved attempt burns it and dies at zero steps -- a row that "
              f"is indistinguishable from Labrynn thrashing.\n"
              f"Wait for a quiet machine, or pass --under-load to record rows "
              f"that are flagged `starved` and excluded from every report.")
        return 3

    total = len(plan) * args.n
    print(f"corridor: {len(plan)} tasks x {args.n} runs = {total} attempts "
          f"at {sha[:7]}{' (app dirty)' if dirty else ''}; "
          f"machine at {cpu:.0f}% CPU")
    started = time.perf_counter()
    done = 0

    def _one(job: tuple[str, str, str, str], idx: int) -> dict[str, Any]:
        bench, task, level, shape = job
        row = _run_once(bench, task, level, shape, idx, sha, dirty)
        row["parallel"] = args.parallel
        _append(row)
        return row

    # RUN INDEX OUTERMOST. All of run 1 before any of run 2, so an interrupted
    # pass still holds one complete sweep of every task rather than three runs
    # of the first two and nothing of the rest.
    #
    # PARALLEL WITHIN A SWEEP ONLY, never across repeats of one task: the tasks
    # in a sweep are distinct, so their artifact paths and projects cannot
    # collide. Measured: one attempt costs minutes, most of it waiting on the
    # provider, so a serial pass of 30 attempts is a working day. `parallel` is
    # recorded on every row because it INFLATES `wallSec` through contention --
    # a timing number compared across different `parallel` values is comparing
    # two different experiments.
    for idx in range(1, args.n + 1):
        with ThreadPoolExecutor(max_workers=max(1, args.parallel)) as pool:
            for row in pool.map(lambda job: _one(job, idx), plan):
                done += 1
                print(f"  [{done:>3}/{total}] {row['benchmark']}-{row['task']} r{idx}  "
                      f"correct={row.get('correct')} health={row.get('runHealth')} "
                      f"stopped={row.get('stoppedReason')} steps={row.get('steps')} "
                      f"{row.get('wallSec')}s", flush=True)
    print(f"\nfull pass: {(time.perf_counter() - started) / 60:.1f} min\n")
    # If the tree was dirty, show the rows rather than an empty table after
    # hours of real runs.
    print(report(sha, include_dirty=dirty))
    return 0


def demo() -> None:
    """The check. Both cases are shapes the log must not lose."""
    import tempfile

    global LOG
    real = LOG
    try:
        with tempfile.TemporaryDirectory() as d:
            LOG = Path(d) / "qa_log.jsonl"
            base = {"sha": "abc1234", "appDirty": False, "benchmark": "dabstep",
                    "level": "easy", "shape": "x", "wallSec": 10.0,
                    # A row must say what the machine was doing, or the report
                    # will not count it. That is the point, so the fixture
                    # carries it rather than the report relaxing.
                    "load": {"cpuPercent": 9.0, "pythonProcs": 2, "cores": 8},
                    "starved": False}
            # One task correct twice and wrong once, with three different
            # stopped_reasons and a 3x step spread: the exact situation that
            # makes an n=3 claim meaningless, and it must be visible.
            for i, (correct, reason, steps) in enumerate(
                    [(True, "finished", 5), (False, "max_steps_partial", 15),
                     (True, "budget_partial", 9)], 1):
                _append(dict(base, task="59", run=i, correct=correct,
                             stoppedReason=reason, steps=steps, runHealth=correct))
            # A crash is an attempt and must survive into the report.
            _append(dict(base, task="1", run=1, correct=False, stoppedReason="crashed",
                         steps=0, runHealth=False, crash="boom"))
            text = report()
            assert len(rows()) == 4, "a crashed attempt was dropped from the log"
            assert "0/1" in text and "2/3" in text, text
            assert "was not the same every run : 1/2" in text, text
            assert "on one run and wrong on another: 1/2" in text, text
            # n=3 cannot see a 10pp change at any plausible rate.
            assert _need_n(0.5, 0.10) > 3 and _need_n(0.0, 0.10) > 3
            # A STARVED ATTEMPT AND ONE WITH NO LOAD RECORDED ARE BOTH KEPT AND
            # BOTH EXCLUDED. Measured this round: six concurrent pytest suites
            # took the machine to 100%, and a starved run's artifact is
            # identical to a thrashing run's -- zero steps, `crashed`.
            _append(dict(base, task="13", run=1, correct=False,
                         stoppedReason="crashed", steps=0, runHealth=False,
                         load={"cpuPercent": 100.0, "pythonProcs": 18, "cores": 8},
                         starved=True))
            blind = dict(base, task="30", run=1, correct=False,
                         stoppedReason="crashed", steps=0, runHealth=False)
            blind.pop("load")
            _append(blind)
            text = report()
            assert len(rows()) == 6, "an excluded attempt was dropped from the log"
            assert "CPU-starved attempt(s) excluded" in text, text
            assert "machine load unrecorded" in text, text
            assert "dabs-13" not in text and "dabs-30" not in text, text
    finally:
        LOG = real
    print("corridor: ok")


if __name__ == "__main__":  # pragma: no cover
    if "--check" in sys.argv:
        demo()
    else:
        raise SystemExit(main())
