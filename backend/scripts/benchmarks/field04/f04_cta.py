"""CLAIM 5 -- how often the pipeline CTA's condition is true, and on what.

`ChatPanel.isPipelineWorthy(lastAgentStep, steps.length)` needs BOTH:

    steps.length >= 2            -- `activeProject.steps`, hydrated from the
                                    project listing, not from this turn
    gate.safe && gate.certifiable && !gate.blocking_count && gate.claims_checked

`f04_deliver.py` measured the second half firing on turns that measured nothing
(a certifiable gate over a reply about the file's shape). This probe measures
the first half: whether two ordinary chart asks are enough to put the step count
over the line, and then whether a later prose turn's gate certifies -- which
together are the whole condition.

It also reads `GET /api/projects` back, because that listing is what the client
counts, and a step the API does not send is a step the CTA cannot see.

    python scripts/benchmarks/field04/f04_cta.py [reps]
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
    ("C1-chart", "bar chart of {m} by {a}"),
    ("C2-chart", "line chart of {o} by {a}"),
    ("P1", "which {a} stands out?"),
    ("P2", "and why might that be?"),
    ("P3", "how many rows are in this file?"),
    ("P4", "name the columns."),
    ("P5", "is anything unusual about {o}?"),
    ("P6", "summarise this in one sentence."),
]


def main() -> None:
    from app.engines.llm_factory import describe_active_model
    from app import store

    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    cl = F.client()
    out = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            pid = F.stage(domain, prefix="f04t")
            rows = []
            for label, template in TURNS:
                text = template.format(m=domain["measure"], a=domain["axis"],
                                       o=domain["other"])
                t0 = time.time()
                code, body = F.say(cl, pid, text)
                gate = body.get("gate")
                # What the CLIENT counts. CORRECTED: the LIST route sends
                # `summary=True` and therefore `steps=[]` by design, so a first
                # pass of this probe read 0 on every turn and scored the CTA
                # unreachable. The open workspace is hydrated from the DETAIL
                # route, which carries the bodies -- that is the number the CTA
                # actually reads.
                detail = cl.get(f"/api/projects/{pid}").json()
                client_steps = len(detail.get("steps") or [])
                listing = cl.get("/api/projects").json()
                mine = next((p for p in listing if p.get("id") == pid), {})
                list_steps = len(mine.get("steps") or [])
                list_count = mine.get("stepCount")
                gate_ok = bool(
                    gate and gate.get("safe") and gate.get("certifiable")
                    and not (gate.get("blocking_count") or 0)
                    and (gate.get("claims_checked") or 0) > 0
                )
                rows.append({
                    "turn": label, "text": text, "status": code,
                    "wall": round(time.time() - t0, 1),
                    "method": (body.get("understanding") or {}).get("method"),
                    "GATE_OK": gate_ok,
                    "gate": gate,
                    "STORE_STEPS": len(store.project_steps(pid)),
                    "CLIENT_STEPS": client_steps,
                    "LIST_STEPS": list_steps,
                    "LIST_STEPCOUNT": list_count,
                    "CTA_FIRES": bool(client_steps >= 2 and gate_ok),
                })
                print(f"  rep{rep} {dname:<12} {label:<9} store_steps={rows[-1]['STORE_STEPS']} "
                      f"client_steps={client_steps} gate_ok={gate_ok} "
                      f"CTA={rows[-1]['CTA_FIRES']} {rows[-1]['wall']}s")
            out.append({"rep": rep, "domain": dname, "project": pid, "turns": rows})

    fires = sum(1 for r in out for t in r["turns"] if t["CTA_FIRES"])
    total = sum(len(r["turns"]) for r in out)
    print(f"\nCTA CONDITION TRUE ON {fires} / {total} turns")
    p = pathlib.Path(__file__).with_name("f04_cta.json")
    p.write_text(json.dumps({"model": describe_active_model(),
                             "fires": fires, "turns": total, "runs": out},
                            indent=2, default=str), encoding="utf-8")
    print(f"wrote {p}")


if __name__ == "__main__":
    main()
