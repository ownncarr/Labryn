"""Turn a benchmark run into a durable record, so the raw artifact can go.

WHY NOT A `qa_reports/` DIRECTORY OF PROSE. The finding that matters from a run
is a defect, and a defect's durable form in this repository is a TEST -- every
fix in this pass carries one whose docstring records the measured run, the step
counts and the numbers. A second place lessons live would drift from the tests
the moment either changed, which is the defect this effort keeps meeting. So
this stores what a test cannot: the SHAPE of a run, in a form you can diff
across runs to see whether anything moved.

WHAT IT DELIBERATELY DOES NOT STORE. Not observations, not the answer text, not
arguments -- those are the bulk, they are what `.gitignore` already keeps out,
and none of them is comparable between two runs of different tasks. What is
comparable is: did it finish, how much did it measure, which tools did it spend
itself on, and what fraction of its steps failed.

THE TOOL MIX IS THE POINT. The clearest signal in this effort's failures was
never in an observation -- it was that BLADE `teachingratings` spent 11 of 16
steps on one tool and `boxes` 14 of 18 steps failing. Neither is visible in a
pass/fail column and both are obvious in one line here.

    python scripts/benchmarks/qa_report.py scripts/blade/blade_boxes_run.json
    python scripts/benchmarks/qa_report.py --show
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path
from typing import Any, Optional

#: Committed, because it is small by construction: one flat object per run, no
#: observations. The artifacts it summarises are gitignored.
LOG = Path(__file__).resolve().parent / "qa_log.jsonl"


def _health(answer: str, stopped: str, gate: Optional[dict[str, Any]] = None,
            evidence_count: int = 0) -> dict[str, Any]:
    """The run-health contract, from the product rather than a second copy.

    `app.run_health` owns "did this run work" for the whole system, and it is
    its own module precisely so a reporting tool does not pay 2.8 seconds and
    2,428 modules -- and start an orchestrator, emitting checkpoint warnings --
    to classify a string. A private reimplementation here would be the defect
    `grade.py`'s header describes: a report that "manufactures the belief that
    the system works".
    """
    root = Path(__file__).resolve().parents[2]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from app.run_health import assess

    # THE GATE AND THE EVIDENCE COUNT ARE THREADED THROUGH, not defaulted away.
    # `assess` now reads `gate["certifiable"]`, and its own docstring states the
    # consequence: "NO GATE MEANS NOT CERTIFIED, never certified by default...
    # the fix for them is to carry the gate, not to let an absent one pass."
    # Without this every QA row reported `answerCertified: False` -- honest, but
    # blind, and indistinguishable from a run the gate actually refused. The
    # artifacts have carried `gate` and `evidence_count` since the Round-2
    # runner fix; an artifact written before that has neither, and reads
    # uncertified, which is the truthful answer for a run whose gate was lost.
    return assess(answer, stopped, gate=gate, evidence_count=evidence_count)


def summarise(path: Path, task: Optional[str] = None) -> dict[str, Any]:
    """One flat record for one run artifact."""
    run = json.loads(path.read_text(encoding="utf-8"))
    steps = run.get("steps") or []
    tools = collections.Counter(s.get("tool", "?") for s in steps)
    failed = sum(1 for s in steps if not s.get("ok"))
    top_tool, top_n = (tools.most_common(1) or [("", 0)])[0]
    stopped = str(run.get("stopped") or run.get("stopped_reason") or "")
    health = _health(str(run.get("answer") or ""), stopped or str(run.get("status") or ""),
                     gate=run.get("gate"), evidence_count=int(run.get("evidence_count") or 0))

    return {
        "task": task or path.stem.replace("_run", ""),
        "status": run.get("status"),
        "stoppedReason": health["stopped_reason"],
        "runHealth": health["run_health"],
        "answerCertified": health["answer_certified"],
        "nextAction": health["next_action"],
        # How much the run actually measured. A certified answer and an
        # uncertified one look identical without it.
        "evidenceCount": health["evidence_count"],
        "steps": len(steps),
        "failedSteps": failed,
        # The two numbers that separated every flailing run in this effort from
        # every working one, and neither is a pass/fail column.
        "failureDensity": round(failed / len(steps), 3) if steps else 0.0,
        "toolMonoculture": round(top_n / len(steps), 3) if steps else 0.0,
        "busiestTool": top_tool,
        "toolMix": dict(tools.most_common()),
        "question": str(run.get("question") or "")[:200],
    }


def record(path: Path, task: Optional[str] = None) -> dict[str, Any]:
    """Summarise and APPEND. Append-only: a run that happened is a fact, and
    rewriting the log to make a later run look better is the one thing a QA
    record must not allow."""
    row = summarise(path, task)
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def _rows() -> list[dict[str, Any]]:
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]


def show() -> str:
    rows = _rows()
    if not rows:
        return "no runs recorded yet"
    out = [f"{'task':22s} {'health':7s} {'cert':5s} {'steps':>5s} {'fail%':>6s} "
           f"{'mono%':>6s}  busiest"]
    for r in rows:
        out.append(
            f"{str(r.get('task'))[:22]:22s} "
            f"{'ok' if r.get('runHealth') else 'FAILED':7s} "
            f"{'yes' if r.get('answerCertified') else 'no':5s} "
            f"{r.get('steps', 0):5d} "
            f"{r.get('failureDensity', 0) * 100:5.0f}% "
            f"{r.get('toolMonoculture', 0) * 100:5.0f}%  {r.get('busiestTool', '')}")
    healthy = sum(1 for r in rows if r.get("runHealth"))
    out.append("")
    out.append(f"{healthy}/{len(rows)} runs healthy; "
               f"{sum(1 for r in rows if r.get('answerCertified'))} certified")
    return "\n".join(out)


def demo() -> None:
    """The check. Both cases are runs this effort actually produced."""
    flailing = {
        "status": "partial", "stopped": "max_steps_partial",
        "answer": "PARTIAL RESULT - 1 measuring step and no conclusion",
        "steps": [{"tool": "list_files", "ok": False} for _ in range(11)]
                 + [{"tool": "profile_dataset", "ok": True}],
    }
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "blade_teachingratings_run.json"
        p.write_text(json.dumps(flailing), encoding="utf-8")
        row = summarise(p)

    assert row["task"] == "blade_teachingratings", row
    # A failed run is never healthy and never certified, whatever it emitted --
    # the whole reason `grade.py` exists.
    assert row["runHealth"] is False and row["answerCertified"] is False
    # The two signals a pass/fail column cannot carry.
    assert row["failureDensity"] > 0.9, row
    assert row["toolMonoculture"] > 0.9 and row["busiestTool"] == "list_files", row

    healthy = dict(flailing, status="complete", stopped="finished",
                   answer="The association is 0.13.",
                   steps=[{"tool": "profile_dataset", "ok": True},
                          {"tool": "test_hypothesis", "ok": True}])
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "blade_reading_run.json"
        p.write_text(json.dumps(healthy), encoding="utf-8")
        row = summarise(p)
    assert row["runHealth"] is True and row["failureDensity"] == 0.0, row
    assert row["toolMonoculture"] == 0.5, row
    # NO GATE IN THE ARTIFACT MEANS NOT CERTIFIED. `assess` says so in its own
    # docstring, and the fix is to carry the gate, not to let an absent one
    # pass. Artifacts written before the Round-2 runner fix have none.
    assert row["answerCertified"] is False, row

    # AND THE GATE, WHEN IT IS THERE, DECIDES. Three ways, because a column
    # that reads False whether the gate refused or was merely missing is a
    # column that cannot tell a refusal from a lost field.
    for gate, evidence, certified in (
        ({"certifiable": True, "blocking_count": 0}, 4, True),
        ({"certifiable": False, "blocking_count": 2}, 4, False),
    ):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "blade_reading_run.json"
            p.write_text(json.dumps(dict(healthy, gate=gate, evidence_count=evidence)),
                         encoding="utf-8")
            row = summarise(p)
        assert row["answerCertified"] is certified, (gate, row)
        assert row["evidenceCount"] == evidence, row

    print("qa_report: ok")


if __name__ == "__main__":  # pragma: no cover
    args = [a for a in sys.argv[1:]]
    if not args or args[0] == "--show":
        print(show())
    elif args[0] == "--check":
        demo()
    else:
        for name in args:
            print(json.dumps(record(Path(name)), indent=1, sort_keys=True))
