"""CLAIM D: does a higher `max_steps` buy a BETTER answer, or only a longer one?

This is the measurement that decides whether a "Deliberation Mode" is worth
building. Nothing in the harness trades speed for exhaustiveness today
(`converse.TURN_MODES` is discuss/plan; `modes.py` is build/execute, a
permission). The nearest thing that exists is the step ceiling, so the question
is whether the ceiling ALREADY behaves like an effort setting.

Same task, three ceilings, two domains, replicated:

    max_steps  3   8   24

WHAT "BETTER" MEANS HERE, fixed before the runs. The task has an answer this
repository can compute from its own rows (`fixtures.truth_hard`) and it is
never passed to a run:

    winnerRight   the named group is the one with the highest mean
    marginRight   the stated difference matches, to 0.01
    flipReported  the run says whether ranking by TOTAL changes the winner
                  -- it does, in both domains -- which is the ADVERSARIAL
                  CHECK the critique says runs skip
    evidenceCount / claimsChecked / certifiable  what the harness itself
                  believes about how well grounded the answer is

A higher ceiling EARNS a deliberation profile only if it moves those, not if it
only moves `len(steps)`.

    python scripts/benchmarks/field06/p_d_deliberation.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402

CEILINGS = (3, 8, 24)
NUM = re.compile(r"-?\d+(?:\.\d+)?")


def grade(answer: str, t: dict) -> dict:
    """Read the run's own words against the truth. Deliberately forgiving on
    formatting and strict on the three things the task asked for."""
    low = (answer or "").lower()
    nums = [float(x) for x in NUM.findall(answer or "")]
    return {
        "winnerRight": t["winner"].lower() in low,
        "namedOtherGroup": sum(g.lower() in low for g in t["means"]) > 1,
        "marginRight": any(abs(n - t["margin"]) < 0.01 for n in nums),
        "totalWinnerNamed": t["totalWinner"].lower() in low,
        # The flip is reported only if the answer names the total-ranked winner
        # AND says something about the comparison; naming it alone could be the
        # mean winner by coincidence, which is why `flips` is asserted true by
        # the fixture for both domains.
        "flipReported": (t["totalWinner"].lower() in low
                         and any(w in low for w in ("total", "sum"))),
    }


def main(reps: int = 2) -> int:
    root = fixtures.isolate()
    db = fixtures.assert_isolated()
    model = fixtures.real_model()
    print("store  ", db)
    print("model  ", model["provider"], model["model"], "isMock", model["is_mock"])
    if model["is_mock"]:
        raise SystemExit("MOCK model -- every number below would be about the mock")

    import live

    records = []
    for d in fixtures.DOMAINS:
        t = fixtures.truth_hard(d)
        for ceiling in CEILINGS:
            for rep in range(1, reps + 1):
                rec = live.run_one(d, max_steps=ceiling, blank=False, rep=rep,
                                   prefix="f06d", hard=True)
                rec["grade"] = grade(rec["answer"], t)
                records.append(rec)
                g = rec["grade"]
                print(f"  {d['key']:<10} ceil{ceiling:<3} rep{rep} "
                      f"{rec['stopped']:<18} steps={len(rec['tools']):>2} "
                      f"ev={rec['evidenceCount']} claims={rec['claimsChecked']} "
                      f"cert={rec['certifiable']} "
                      f"win={g['winnerRight']} margin={g['marginRight']} "
                      f"flip={g['flipReported']}  {rec['elapsedSec']}s")

    summary = {}
    for ceiling in CEILINGS:
        rs = [r for r in records if r["maxSteps"] == ceiling]
        n = len(rs)
        summary[ceiling] = {
            "runs": n,
            "meanSteps": round(sum(len(r["tools"]) for r in rs) / n, 2),
            "maxSteps": max(len(r["tools"]) for r in rs),
            "hitCeiling": sum(1 for r in rs if len(r["tools"]) >= ceiling),
            "meanTokens": round(sum((r["usage"] or {}).get("total_tokens", 0)
                                    for r in rs) / n),
            "meanSec": round(sum(r["elapsedSec"] for r in rs) / n, 1),
            "finished": sum(1 for r in rs if r["stopped"] == "finished"),
            "certifiable": sum(1 for r in rs if r["certifiable"]),
            "meanEvidence": round(sum((r["evidenceCount"] or 0) for r in rs) / n, 2),
            "meanClaims": round(sum((r["claimsChecked"] or 0) for r in rs) / n, 2),
            "winnerRight": sum(1 for r in rs if r["grade"]["winnerRight"]),
            "marginRight": sum(1 for r in rs if r["grade"]["marginRight"]),
            "flipReported": sum(1 for r in rs if r["grade"]["flipReported"]),
        }
    report = {"root": str(root), "model": model, "ceilings": list(CEILINGS),
              "reps": reps, "summary": summary, "runs": records,
              "truth": {d["key"]: fixtures.truth_hard(d) for d in fixtures.DOMAINS}}
    print()
    print(json.dumps(summary, indent=1))
    print("wrote", fixtures.dump("p_d_deliberation.json", report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 2))
