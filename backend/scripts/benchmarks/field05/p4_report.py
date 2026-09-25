"""The CLAIM 4 table: what the harness's verdict fields did across every live
turn this round recorded, p1 (18) and p4 (8).

`correct` is decided here, against the truth `p1_report.truth` computes from the
same six rows -- so the probes that produced the runs hold no expected answer.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import fixtures  # noqa: E402
from p1_report import near, nums, truth  # noqa: E402

T = {k: truth(v) for k, v in fixtures.DOMAINS.items()}
rows = []

p1 = json.loads((HERE / "p1_slots.json").read_text(encoding="utf-8"))
for r in p1["runs"]:
    p = r["probe"] or {}
    rows.append(dict(probe="p1", domain=r["domain"], tag=r["tag"], reply=r["reply"],
                     safe=p.get("gateSafe"), cert=p.get("gateCertifiable"),
                     parts=p.get("partKinds")))
p4 = json.loads((HERE / "p4_disclosure.json").read_text(encoding="utf-8"))
for r in p4["turns"]:
    g = r["gate"] or {}
    rows.append(dict(probe="p4", domain=r["domain"], tag=r["tag"], reply=r["reply"],
                     safe=g.get("safe"), cert=g.get("certifiable"),
                     parts=[p["kind"] for p in r["parts"]]))

# Which replies carry a figure that IS the right answer to their own ask.
WANT = {
    "filter": "mean_filtered", "timerange": "mean_2024",
    "format-valueonly": "sum_all", "answerable": "mean_all",
}
for r in rows:
    key = WANT.get(r["tag"])
    r["correct"] = bool(key) and near(T[r["domain"]][key], nums(r["reply"]))
    r["hasFigure"] = bool(re.search(r"\d", r["reply"]))

gated = [r for r in rows if r["cert"] is not None]
print(f"live turns recorded this round: {len(rows)}   gated: {len(gated)}")
print(f"  certifiable True : {sum(1 for r in gated if r['cert'])} of {len(gated)}")
print(f"  safe True        : {sum(1 for r in gated if r['safe'])} of {len(gated)}")
ok = [r for r in rows if r["correct"]]
print(f"\nturns whose figure is EXACTLY the right answer to their own ask: {len(ok)}")
for r in ok:
    print(f"    {r['probe']} {r['domain']+'/'+r['tag']:26s} safe={r['safe']} cert={r['cert']} "
          f"parts={r['parts']}  reply={json.dumps(r['reply'][:70])}")
safe_true = [r for r in gated if r["safe"]]
print(f"\nturns the gate called safe=True: {len(safe_true)}")
for r in safe_true:
    print(f"    {r['probe']} {r['domain']+'/'+r['tag']:26s} correct={r['correct']} "
          f"figure={r['hasFigure']}  reply={json.dumps(r['reply'][:70])}")
kinds = {}
for r in rows:
    for k in r["parts"] or []:
        kinds[k] = kinds.get(k, 0) + 1
print("\npart kinds across all turns:", kinds)
print("(p1 ran at 6ae0b53, before f486a72 added the conclusion part; p4 after.)")
