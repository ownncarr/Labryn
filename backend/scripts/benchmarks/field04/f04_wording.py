"""CLAIM 4, the smallest failing behaviour: ONE measurement, TWO wordings.

    A  "give me a table of the average {m} for each {a}"
    B  "bar chart of the average {m} for each {a}"

Same project, same file on disk, same numbers, same turn index (each on its own
fresh workspace so neither can inherit the other's chart word). B is computed
deterministically from the rows by `_direct_chart_step`'s `groupby(x).mean()`.
A is handed to the model, which has no rows in its context.

What this records is whether the two wordings agree about whether the data
exists. It is the same question twice.

    python scripts/benchmarks/field04/f04_wording.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

sys.path.insert(0, ".")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures as F  # noqa: E402

PAIR = [
    ("A-table", "give me a table of the average {m} for each {a}"),
    ("B-chart", "bar chart of the average {m} for each {a}"),
]


def main() -> None:
    from app.engines.llm_factory import describe_active_model

    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    cl = F.client()
    out = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            for label, template in PAIR:
                text = template.format(m=domain["measure"], a=domain["axis"])
                pid = F.stage(domain, prefix="f04w")
                t0 = time.time()
                code, body = F.say(cl, pid, text)
                arts = body.get("artifacts") or []
                # The numbers, when there are any.
                numbers = []
                for a in arts:
                    for g in (a.get("groups") or []):
                        numbers.append((g.get("label"), g.get("values")))
                out.append({
                    "rep": rep, "domain": dname, "wording": label, "text": text,
                    "project": pid, "status": code,
                    "wall": round(time.time() - t0, 1),
                    "method": (body.get("understanding") or {}).get("method"),
                    "ARTIFACTS": [a.get("kind") for a in arts],
                    "NUMBERS": numbers,
                    "REPLY": (body.get("reply") or "")[:500],
                })
                print(f"  rep{rep} {dname:<12} {label:<8} artifacts={out[-1]['ARTIFACTS']} "
                      f"numbers={len(numbers)} {out[-1]['wall']}s")

    p = pathlib.Path(__file__).with_name("f04_wording.json")
    p.write_text(json.dumps({"model": describe_active_model(), "rows": out},
                            indent=2, default=str), encoding="utf-8")
    print(f"\nwrote {p}")


if __name__ == "__main__":
    main()
