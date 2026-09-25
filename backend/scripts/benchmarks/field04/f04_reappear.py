"""CLAIM 2, the DIVERGENCE -- and the exit from the sticky chart gate.

`f04_persist.py` showed both scopes agreeing because the higher-precedence form
came second. This probe reverses the order, which is where the two scopes come
apart:

    T1 scatter   -> direct-chart path returns THIS TURN's scatter
    T2 bar chart -> direct-chart path returns THIS TURN's bar,
                    while `_artifacts_for(project)` still answers SCATTER,
                    because `from_steps` is `geo-map or scatter or bar` over
                    every step the project ever filed.

A user sees the bar in the turn they asked for it. A reload, a prose turn, or
any other reader of `_artifacts_for` hands them the scatter back.

T3..T8 are prose with no chart word in them, which is also how long the sticky
`MENTIONS_A_CHART` gate takes to let go: `_prior_user_turns` is the last four
user turns, so this records the turn on which the route stops charting and
starts answering.

    python scripts/benchmarks/field04/f04_reappear.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

sys.path.insert(0, ".")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures as F  # noqa: E402

TURNS = [
    ("T1-scatter", "scatter plot of {m} against {d}"),
    ("T2-bar", "bar chart of {m} by {a}"),
    ("T3-prose", "which {a} has the highest {m}?"),
    ("T4-prose", "and the lowest?"),
    ("T5-prose", "how many rows are in this file?"),
    ("T6-prose", "name the columns you can see."),
    ("T7-prose", "is there anything odd about the {o} values?"),
    ("T8-prose", "give me one sentence summarising the data."),
]


def main() -> None:
    from app.api.projects import _artifacts_for
    from app.engines.llm_factory import describe_active_model
    from app.engines import visualization
    from app import store

    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    cl = F.client()
    out = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            pid = F.stage(domain, prefix="f04r")
            rows = []
            for label, template in TURNS:
                text = template.format(
                    m=domain["measure"], a=domain["axis"],
                    d=domain["distractor"], o=domain["other"],
                )
                t0 = time.time()
                code, body = F.say(cl, pid, text)
                wall = round(time.time() - t0, 1)
                ret = body.get("artifacts") or []
                scope = _artifacts_for(pid)
                rows.append({
                    "turn": label, "text": text, "status": code, "wall": wall,
                    "method": (body.get("understanding") or {}).get("method"),
                    "responseKind": (body.get("understanding") or {}).get("responseKind"),
                    "RETURNED": [a.get("form") for a in ret if a.get("kind") == "chart"],
                    "RETURNED_titles": [a.get("title") for a in ret],
                    "SCOPE": [a.get("form") for a in scope if a.get("kind") == "chart"],
                    "SCOPE_titles": [a.get("title") for a in scope],
                    "DIVERGES": ([a.get("title") for a in ret]
                                 != [a.get("title") for a in scope]),
                    "gate_fires_on_message": bool(
                        visualization.MENTIONS_A_CHART.search(text)),
                    "steps": len(store.project_steps(pid)),
                    "reply_head": (body.get("reply") or "")[:220],
                })
                print(f"  rep{rep} {dname:<12} {label:<11} ret={rows[-1]['RETURNED']} "
                      f"scope={rows[-1]['SCOPE']} diverge={rows[-1]['DIVERGES']} "
                      f"method={rows[-1]['method']} {wall}s")
            out.append({"rep": rep, "domain": dname, "project": pid, "turns": rows})

    p = pathlib.Path(__file__).with_name("f04_reappear.json")
    p.write_text(json.dumps({"model": describe_active_model(), "runs": out},
                            indent=2, default=str), encoding="utf-8")
    print(f"\nwrote {p}")


if __name__ == "__main__":
    main()
