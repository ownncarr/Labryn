"""ARM A -- the live 2x2. Does `certifiable` track correctness in real runs?

    certified x correct, on live runs, at the largest n one provider key will
    give in one sitting.

DESIGN, and every choice in it is there to protect a margin of the 2x2:

  * TWO TASK FORMS, not one. FIELD_06 ran only the hard form and got 1 correct
    answer in 12, which cannot populate a 2x2 -- a table with an empty row
    measures nothing. The all-years form is the same four operations without
    the year filter, and FIELD_06's evidence says that form IS answered
    correctly sometimes. Running both is what gives the `correct` margin
    variance. It also confounds difficulty with length, so every table below is
    reported STRATIFIED BY FORM as well as pooled.
  * ONE CEILING (8) for every run. FIELD_06 measured that 3 -> 24 changes
    tokens 2.24x and certification not at all, so varying it here would spend
    the run budget on a question already answered and add a confound to this
    one.
  * SERIAL. FIELD_06 declared that it ran two live probes concurrently against
    one provider key and 10 of 24 runs died `model_unavailable`. This file runs
    one loop at a time in one process and nothing else live runs beside it.
  * THE LEDGER IS CAPTURED. `Gate.check(text, ledger)` is a function of two
    arguments; ARM B re-runs it with MY texts against THESE ledgers, so the
    counterfactual is asked of real evidence and not only of constructed
    evidence.

Ground truth is computed by `fixtures` from its own rows and is never passed to
a run, never written into the workspace, and imported here only by `grade`,
after `loop.run()` has returned.

    python scripts/benchmarks/field07/p1_live.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import sys
import time
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402

CEILING = 8


def _capture_ledger(loop) -> list[dict]:
    """The run's evidence, flattened so ARM B can rebuild it.

    Rebuilt through `EvidenceLedger(items)` rather than `add()`, because a real
    ledger's RESULT_BLOCK items have already been narrowed by `add()` and
    re-adding them would narrow twice.
    """
    ledger = getattr(loop, "ledger", None)
    items = getattr(ledger, "_items", None) if ledger is not None else None
    if not items:
        return []
    return [{"kind": str(getattr(e.kind, "value", e.kind)),
             "content": e.content, "ref_id": e.ref_id, "meta": e.meta}
            for e in items]


def run_one(domain: dict, hard: bool, rep: int) -> dict:
    from app.engines.agent_loop import AgentLoop

    pid, rel = fixtures.stage(domain, prefix="f07a")
    loop = AgentLoop(pid, max_steps=CEILING, dataset_path=rel,
                     save_pipeline=False)
    t0 = time.time()
    ask = fixtures.question_hard(domain) if hard else fixtures.question(domain)
    try:
        result = loop.run(ask)
    except Exception:                      # a crashed run is a datum, not a stop
        return {"domain": domain["key"], "project": pid, "rep": rep,
                "form": "2024" if hard else "allyears", "crashed": True,
                "traceback": traceback.format_exc()[-1200:],
                "answer": "", "certifiable": None, "ledger": _capture_ledger(loop)}
    elapsed = round(time.time() - t0, 1)
    steps = [s.to_dict() if hasattr(s, "to_dict") else s
             for s in (getattr(result, "steps", None) or [])]
    gate = getattr(result, "gate", None) or {}
    return {
        "domain": domain["key"], "project": pid, "rep": rep,
        "form": "2024" if hard else "allyears",
        "crashed": False,
        "elapsedSec": elapsed,
        "status": result.run_status,
        "stopped": result.stopped_reason,
        "detail": (result.stopped_detail or "")[:400],
        "answer": (result.answer or ""),
        "evidenceCount": getattr(result, "evidence_count", None),
        "gateRefusals": getattr(result, "gate_refusals", None),
        "certifiable": gate.get("certifiable"),
        "safe": gate.get("safe"),
        "claimsChecked": gate.get("claims_checked"),
        "blockingCount": gate.get("blocking_count"),
        "gate": gate,
        "usage": getattr(result, "usage", None),
        "tools": [s.get("tool") for s in steps],
        "ledger": _capture_ledger(loop),
    }


def two_by_two(rows: list[dict]) -> dict:
    """certified x correct. `None` certifiable (a crashed or gateless run) is
    counted as NOT certified and reported separately -- a run that never
    reached the gate is a run the badge never appeared on."""
    cells = {"certified_correct": 0, "certified_wrong": 0,
             "uncertified_correct": 0, "uncertified_wrong": 0}
    for r in rows:
        c = bool(r.get("certifiable"))
        k = bool(r.get("grade", {}).get("correct"))
        cells[f"{'certified' if c else 'uncertified'}_"
              f"{'correct' if k else 'wrong'}"] += 1
    n = len(rows)
    cert = cells["certified_correct"] + cells["certified_wrong"]
    corr = cells["certified_correct"] + cells["uncertified_correct"]
    return {
        "n": n, **cells,
        "certifiedN": cert, "correctN": corr,
        "pCorrectGivenCertified": (round(cells["certified_correct"] / cert, 3)
                                   if cert else None),
        "pCorrectGivenUncertified": (round(cells["uncertified_correct"] / (n - cert), 3)
                                     if n - cert else None),
        "noGateRow": sum(1 for r in rows if r.get("certifiable") is None),
    }


def main(reps: int = 6) -> int:
    root = fixtures.isolate()
    db = fixtures.assert_isolated()
    model = fixtures.real_model()
    print("store  ", db)
    print("model  ", model["provider"], model["model"], "isMock", model["is_mock"],
          "|", model["probe_reply"])
    if model["is_mock"]:
        raise SystemExit("MOCK model -- every number below would be about the mock")

    import grade as grader

    records: list[dict] = []
    for rep in range(1, reps + 1):
        for d in fixtures.DOMAINS:
            for hard in (False, True):
                rec = run_one(d, hard=hard, rep=rep)
                t = fixtures.truth_hard(d) if hard else fixtures.truth(d)
                rec["grade"] = grader.grade(rec["answer"], t)
                records.append(rec)
                g, a = rec["grade"], rec["answer"].replace("\n", " ")[:90]
                print(f"  {d['key']:<9} {rec['form']:<9} rep{rep} "
                      f"{str(rec.get('stopped'))[:20]:<20} "
                      f"cert={str(rec['certifiable']):<5} "
                      f"claims={str(rec['claimsChecked']):<4} "
                      f"correct={str(g['correct']):<5} "
                      f"(lead={str(g['meanLeaderRight'])[0]} "
                      f"margin={str(g['marginRight'])[0]} "
                      f"tot={str(g['totalLeaderRight'])[0]}) "
                      f"{rec.get('elapsedSec')}s | {a}")
                # Written after EVERY run: a probe that dies at run 19 of 24
                # must not lose the first 18.
                fixtures.dump("p1_live.json", {
                    "root": str(root), "model": model, "ceiling": CEILING,
                    "repsRequested": reps, "runs": records,
                    "pooled": two_by_two(records),
                    "byForm": {f: two_by_two([r for r in records if r["form"] == f])
                               for f in ("allyears", "2024")},
                    "truth": {d["key"]: {"allyears": fixtures.truth(d),
                                         "2024": fixtures.truth_hard(d)}
                              for d in fixtures.DOMAINS},
                })

    print()
    print("POOLED  ", json.dumps(two_by_two(records)))
    for f in ("allyears", "2024"):
        print(f"{f:<9}", json.dumps(two_by_two([r for r in records if r["form"] == f])))
    print("wrote", pathlib.Path(__file__).with_name("p1_live.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 6))
