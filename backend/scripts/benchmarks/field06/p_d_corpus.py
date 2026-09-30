"""CLAIM D, the observational half: in the corpus we already have, are LONGER
runs better-grounded runs?

This is NOT the experiment -- it is confounded, and stating the confound is the
point. A run is long because its task was hard, so length and difficulty move
together and nothing here separates them. What it CAN do is rule one thing in
or out cheaply: if longer runs already certified more often, a deliberation
profile would have an existence proof before anyone built one.

    python scripts/benchmarks/field06/p_d_corpus.py
"""
from __future__ import annotations

import collections
import json
import pathlib
import statistics as st
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import traces  # noqa: E402

BANDS = ((3, "1-3 steps"), (7, "4-7 steps"), (15, "8-15 steps"), (10 ** 6, "16+ steps"))


def band(n: int) -> str:
    for ceiling, name in BANDS:
        if n <= ceiling:
            return name
    return BANDS[-1][1]


def main() -> None:
    rows = collections.defaultdict(list)
    for r in traces.json_runs():
        g = (r["state"] or {}).get("gate")
        if not isinstance(g, dict):
            continue
        rows[band(len(r["steps"]))].append({
            "steps": len(r["steps"]),
            "evidence": r["state"].get("evidence_count") or 0,
            "certifiable": bool(g.get("certifiable")),
            "claims": g.get("claims_checked") or 0,
            "finished": r["stopped"] == "finished",
        })
    out = {}
    for _c, name in BANDS:
        v = rows.get(name) or []
        if not v:
            continue
        out[name] = {
            "runs": len(v),
            "meanSteps": round(st.mean(x["steps"] for x in v), 1),
            "meanEvidence": round(st.mean(x["evidence"] for x in v), 1),
            "meanClaims": round(st.mean(x["claims"] for x in v), 1),
            "certifiable": f"{sum(x['certifiable'] for x in v)}/{len(v)}",
            "finished": f"{sum(x['finished'] for x in v)}/{len(v)}",
        }
    print(json.dumps(out, indent=1))
    p = pathlib.Path(__file__).with_name("p_d_corpus.json")
    p.write_text(json.dumps({"confound": "length and task difficulty move "
                                         "together; this cannot separate them",
                             "bands": out}, indent=1), encoding="utf-8")
    print("wrote", p)


if __name__ == "__main__":
    main()
