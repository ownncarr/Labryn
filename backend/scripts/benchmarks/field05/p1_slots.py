"""CLAIM 1 -- the harness does not know what OUTPUT was asked for.

Nine asks, each naming exactly ONE of the things the user says are not held to:
a requested ACTION, an ARTIFACT TYPE, a CHART TYPE, specific FIELDS, a FILTER,
a TIME RANGE, a SUCCESS CONDITION, an OUTPUT FORMAT, a GROUPING. Two domains
sharing no vocabulary, one fresh project per turn.

Each ask is measured THREE ways:

  A. what `objective.parse` CAN capture -- called directly with the workspace's
     column names, exactly as `agent_loop` calls it. This is the ceiling.
  B. what the CHAT ROUTE captures -- the whole response body, so the
     `understanding` and any contract it filed are both visible.
  C. what the run DELIVERS -- the composed `reply`, the `artifacts`, and any
     file the turn left in the workspace.

No expected answers about the DATA are asserted anywhere: every check is about
the SHAPE of the delivery against the named slot, and every check is recorded
rather than judged, so the divergence table is derived from the record.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fixtures  # noqa: E402

ROOT = fixtures.isolate()
fixtures.assert_isolated()

from app.config import settings  # noqa: E402
from app.engines import objective as O  # noqa: E402


def asks(d: dict) -> list[dict]:
    """One ask per named thing. `slot` names the contract slot that should hold
    it; `probe` is the mechanical question asked of the delivery."""
    m, o, ax, lvl, date, dist = (d["measure"], d["other"], d["axis"],
                                 d["filter_level"], d["date"], d["distractor"])
    sec = d["second_axis"]
    return [
        dict(tag="action-file", slot="output_format/answer_type",
             text=f"write the average {m} for each {ax} to a file in this project"),
        dict(tag="artifact-pipeline", slot="answer_type=artifact",
             text=f"build me a pipeline I can re-run every month over {d['name']}"),
        dict(tag="chart-scatter", slot="output_format",
             text=f"draw a scatter of {m} against {o}"),
        dict(tag="fields-two", slot="subjects",
             text=f"report {m} and {o} for each {ax}"),
        dict(tag="filter", slot="constraints[filter]",
             text=f"the average {m} for {sec} = {lvl} only"),
        dict(tag="timerange", slot="constraints[timeframe]",
             text=f"the average {m} for records with {date} in 2024 only"),
        dict(tag="success-cond", slot="answer_type=boolean",
             text=f"tell me yes or no: is the mean {m} above 40"),
        dict(tag="format-valueonly", slot="output_format=value_only",
             text=f"just the number and nothing else: the total {m}"),
        dict(tag="grouping-unit", slot="grouping/unit",
             text=f"the median {m}, in kilograms, per {ax} -- ignore {dist}"),
    ]


def delivery_probe(ask: dict, d: dict, body: dict, pid: str) -> dict:
    """Mechanical questions about the DELIVERY. Recorded, never judged."""
    reply = str(body.get("reply") or "")
    arts = body.get("artifacts") or []
    low = reply.lower()
    proj_dir = settings.WORKSPACE_ROOT / pid
    files = sorted(str(p.relative_to(proj_dir)) for p in proj_dir.rglob("*") if p.is_file())
    return {
        "replyChars": len(reply),
        "artifactKinds": [a.get("kind") for a in arts],
        "chartForms": [((a.get("spec") or {}) if isinstance(a.get("spec"), dict) else {}).get("form")
                       for a in arts if a.get("kind") == "chart"],
        "filesInProject": files,
        "namesMeasure": d["measure"] in reply,
        "namesOther": d["other"] in reply,
        "namesAxis": d["axis"] in reply,
        "namesFilterLevel": d["filter_level"].lower() in low,
        "namesYear2024": "2024" in reply,
        "hasDigit": bool(re.search(r"\d", reply)),
        "saysCannot": bool(re.search(
            r"i (can(?:no|')t|am not able|don'?t have|haven'?t)|not able to|"
            r"unable to|no (?:analysis|data) (?:has been|was)", low)),
        "plan": bool(body.get("plan")),
        "shouldInvestigate": bool(body.get("shouldInvestigate")),
        "clarify": bool(body.get("clarify")),
        "gateSafe": (body.get("gate") or {}).get("safe"),
        "gateCertifiable": (body.get("gate") or {}).get("certifiable"),
        "intents": [i.get("kind") for i in (body.get("understanding") or {}).get("intents") or []],
        "asksToCreate": (body.get("understanding") or {}).get("asksToCreate"),
        "partKinds": [p.get("kind") for p in body.get("parts") or []],
    }


def main() -> None:
    cl = fixtures.client()
    model = fixtures.real_model()
    out = {"model": model, "root": str(ROOT), "runs": []}
    for key, d in fixtures.DOMAINS.items():
        for ask in asks(d):
            pid = fixtures.stage(d)
            t0 = time.time()
            # A. the ceiling: what the typed contract CAN hold for this ask.
            c = O.parse(ask["text"], known_fields=d["columns"])
            t1 = time.time()
            # B + C. what the product does with the same words.
            code, body = fixtures.say(cl, pid, ask["text"])
            t2 = time.time()
            rec = {
                "domain": key, "tag": ask["tag"], "slot": ask["slot"],
                "ask": ask["text"], "projectId": pid, "status": code,
                "parseSecs": round(t1 - t0, 1), "chatSecs": round(t2 - t1, 1),
                "contract": c.to_dict(),
                "contractStr": str(c),
                "routeFiledContract": "objectiveContract" in json.dumps(body)[:2_000_000],
                "reply": str(body.get("reply") or ""),
                "probe": delivery_probe(ask, d, body, pid) if code == 200 else None,
            }
            out["runs"].append(rec)
            print(f"[{key}/{ask['tag']}] {code} parse={rec['parseSecs']}s chat={rec['chatSecs']}s "
                  f"| {rec['contractStr'][:90]}")
            if rec["probe"]:
                p = rec["probe"]
                print(f"    reply={p['replyChars']}c arts={p['artifactKinds']} "
                      f"files={p['filesInProject']} saysCannot={p['saysCannot']} "
                      f"digit={p['hasDigit']} intents={p['intents']}")
    fixtures.dump("p1_slots.json", out)
    print("\nwrote p1_slots.json")


if __name__ == "__main__":
    main()
