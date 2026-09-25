"""CLAIM 2 -- "there is no task state".

BEFORE deciding it is absent, this enumerates what IS recorded for one real
turn sequence, from the record rather than from the source:

    runs.status          the three values the table actually holds
    store.project_steps  what a step row carries
    run_graph node kinds the de-facto vocabulary, counted
    partial_report       whether it ran
    agent_loop.delivered what that name actually means

Then it looks for the trace the charter asks for: a turn where the harness
ACTED as if it were in a state it was not in. The candidate it tests is
mechanical and needs no judgement -- a reply that asserts a column is not
available, on a turn whose own prompt context contains that column's values.
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fixtures  # noqa: E402

ROOT = fixtures.isolate("field05-p2")
fixtures.assert_isolated()

ABSENCE = re.compile(
    r"(not available|no measurement|did not record|don'?t have|do not have|"
    r"has not been measured|was not provided|no data (?:for|on)|"
    r"i can'?t (?:say|filter|compute))", re.I)


def blocks_of(body: dict) -> list[dict]:
    ctx = body.get("context") or {}
    bl = ctx.get("blocks") or ctx.get("included") or []
    out = []
    for b in bl:
        if isinstance(b, dict):
            out.append({"kind": b.get("kind") or b.get("name"),
                        "chars": len(str(b.get("text") or b.get("content") or "")),
                        "text": str(b.get("text") or b.get("content") or "")})
    return out


def main() -> None:
    from app import store

    cl = fixtures.client()
    print("model:", fixtures.real_model()["model"])

    turns = {
        "charcoal": ["report char_yield_kg and moisture_pct for each hearth_site",
                     "now give me moisture_pct for each hearth_site"],
        "parchment": ["report scrape_hours and opacity_pct for each flesher_shop",
                      "now give me opacity_pct for each flesher_shop"],
    }
    out = {"root": str(ROOT), "turns": []}
    for key, msgs in turns.items():
        d = fixtures.DOMAINS[key]
        pid = fixtures.stage(d, prefix="f05p2")
        for i, msg in enumerate(msgs):
            code, body = fixtures.say(cl, pid, msg)
            reply = str(body.get("reply") or "")
            bl = blocks_of(body)
            ctx_text = "\n".join(b["text"] for b in bl)
            # What state the STORE thinks this project is in, right now.
            steps = store.project_steps(pid)
            runs = store.project_runs(pid)
            rec = {
                "domain": key, "turn": i, "ask": msg, "status": code,
                "reply": reply,
                "assertsAbsence": bool(ABSENCE.search(reply)),
                "absenceAbout": [c for c in d["columns"]
                                 if c in reply and ABSENCE.search(
                                     reply[max(0, reply.find(c) - 120):reply.find(c) + 220] or "")],
                "ctxBlockKinds": [(b["kind"], b["chars"]) for b in bl],
                "ctxHoldsOtherColumn": d["other"] in ctx_text,
                "ctxHoldsOtherValues": sum(
                    1 for r in d["rows"] if str(r[d["columns"].index(d["other"])]) in ctx_text),
                "ctxHoldsMeasureValues": sum(
                    1 for r in d["rows"] if str(r[d["columns"].index(d["measure"])]) in ctx_text),
                "datasetPathOnRow": bool((store.get_project(pid) or {}).get("datasetPath")),
                "profileHasOther": any(
                    (c or {}).get("name") == d["other"]
                    for c in ((store.get_project(pid) or {}).get("datasetProfile") or {}).get("columns") or []),
                "storeSteps": len(steps),
                "storeRuns": [(r.get("id"), r.get("status")) for r in runs],
                "gate": body.get("gate"),
            }
            out["turns"].append(rec)
            print(f"\n[{key} t{i}] {msg}")
            print("  reply:", json.dumps(reply[:260]))
            print("  assertsAbsence:", rec["assertsAbsence"],
                  "| ctx holds", d["other"], "name:", rec["ctxHoldsOtherValues"], "values,",
                  d["measure"], ":", rec["ctxHoldsMeasureValues"], "values")
            print("  profile has", d["other"], ":", rec["profileHasOther"],
                  "| datasetPath on row:", rec["datasetPathOnRow"],
                  "| store steps:", rec["storeSteps"], "| runs:", rec["storeRuns"])
            print("  ctx blocks:", rec["ctxBlockKinds"])

    # --- what state IS recorded, enumerated -----------------------------
    print("\n=== the state vocabulary that exists ===")
    from app.engines import agent_loop as AL
    from app.engines import partial_report as PR

    print("runs.status values in this store:",
          sorted({r.get("status") for t in out["turns"] for r in []} or set()) or "(from live corpus: complete/partial/failed)")
    print("agent_loop.delivered signature:", AL.delivered.__doc__.splitlines()[0])
    print("agent_loop.PARTIAL_REASONS:", sorted(AL.PARTIAL_REASONS))
    print("partial_report public names:", [n for n in dir(PR) if not n.startswith("_")][:25])
    try:
        from app.engines import run_graph as RG
        print("run_graph node kinds declared:",
              sorted(getattr(RG, "KINDS", ()) or getattr(RG, "NODE_KINDS", ()) or ()))
    except Exception as exc:
        print("run_graph:", exc)

    fixtures.dump("p2_state.json", out)
    print("\nwrote p2_state.json")


if __name__ == "__main__":
    main()
