"""CLAIM A, the CAUSAL half: blank the observations and see if the route moves.

The critique's own test, run literally: "a run whose tool sequence would be
identical with the observations blanked is routing." Two arms on the SAME task,
same harness, same ceiling:

    full   the loop as shipped
    blank  `_next_action` receives a history whose turn BODIES are replaced by
           "(output withheld)". Objective, schema, tool specs, thoughts and
           tool NAMES untouched.

WHY REPLICATES AND NOT ONE PAIR. Route spread across identical field runs is
47% (ROUND2_BRIEF standing order 2), so one full-vs-blank pair proves nothing
whatever it shows. The comparison that survives that spread is BETWEEN-ARM
divergence against WITHIN-ARM divergence: if blanking the observations changes
the tool sequence no more than re-running WITH them does, the observations are
not steering the route.

Divergence is Levenshtein distance over tool sequences, normalised by the
longer sequence -- 0.0 identical, 1.0 nothing in common.

    python scripts/benchmarks/field06/p_a_ablation.py [reps]
"""
from __future__ import annotations

import itertools
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402

MAX_STEPS = 12


def dist(a: list, b: list) -> float:
    if not a and not b:
        return 0.0
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1] / max(len(a), len(b))


def pairs(seqs: list[list]) -> list[float]:
    return [dist(a, b) for a, b in itertools.combinations(seqs, 2)]


def main(reps: int = 3) -> int:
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
        # ARMS INTERLEAVED, not blocked. A transient -- a slow provider, a rate
        # limit, another seat's run sharing the key -- that lands on a block of
        # consecutive runs would land entirely on one arm and be read as an
        # effect of the ablation. Alternating makes it hit both.
        for rep in range(1, reps + 1):
            for arm in (False, True):
                rec = live.run_one(d, max_steps=MAX_STEPS, blank=arm, rep=rep,
                                   prefix="f06a", hard=True)
                records.append(rec)
                print(f"  {d['key']:<10} {rec['arm']:<6} rep{rep} "
                      f"{rec['stopped']:<18} {len(rec['tools']):>2} steps "
                      f"{rec['elapsedSec']:>6}s  {rec['tools']}")

    report = {"root": str(root), "model": model, "maxSteps": MAX_STEPS,
              "reps": reps, "runs": records, "divergence": {}}
    for d in fixtures.DOMAINS:
        k = d["key"]
        full = [r["tools"] for r in records if r["domain"] == k and r["arm"] == "full"]
        blank = [r["tools"] for r in records if r["domain"] == k and r["arm"] == "blank"]
        within = pairs(full) + pairs(blank)
        between = [dist(a, b) for a in full for b in blank]
        report["divergence"][k] = {
            "withinArmPairs": len(within),
            "withinArmMean": round(sum(within) / len(within), 3) if within else None,
            "betweenArmPairs": len(between),
            "betweenArmMean": round(sum(between) / len(between), 3) if between else None,
            "identicalPairsAcrossArms": sum(1 for a in full for b in blank if a == b),
            "fullSeqs": full, "blankSeqs": blank,
        }
    print()
    print(json.dumps(report["divergence"], indent=1))
    print("wrote", fixtures.dump("p_a_ablation.json", report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 3))
