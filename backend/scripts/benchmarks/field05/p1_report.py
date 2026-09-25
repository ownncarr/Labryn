"""Read `p1_slots.json` and print the divergence table for CLAIM 1.

The TRUTH column is computed here with pandas from the same six rows the
fixture wrote -- so "what was delivered" can be compared with "what was asked
for" without any expected answer living in the probe that produced the runs.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fixtures  # noqa: E402

HERE = pathlib.Path(__file__).parent


def truth(d: dict) -> dict:
    cols = d["columns"]
    rows = [dict(zip(cols, r)) for r in d["rows"]]
    m, ax, sec, date = d["measure"], d["axis"], d["second_axis"], d["date"]
    vals = [r[m] for r in rows]
    filt = [r[m] for r in rows if r[sec] == d["filter_level"]]
    y24 = [r[m] for r in rows if str(r[date]).startswith("2024")]
    per = {}
    for r in rows:
        per.setdefault(r[ax], []).append(r[m])
    return {
        "mean_all": round(statistics.fmean(vals), 4),
        "sum_all": round(sum(vals), 4),
        "median_all": round(statistics.median(vals), 4),
        "mean_filtered": round(statistics.fmean(filt), 4),
        "mean_2024": round(statistics.fmean(y24), 4),
        "median_per_group": {k: round(statistics.median(v), 4) for k, v in per.items()},
        "mean_per_group": {k: round(statistics.fmean(v), 4) for k, v in per.items()},
    }


def nums(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]


def near(want: float, got: list[float], tol: float = 0.06) -> bool:
    return any(abs(g - want) <= max(tol, abs(want) * 0.002) for g in got)


def main() -> None:
    data = json.loads((HERE / "p1_slots.json").read_text(encoding="utf-8"))
    T = {k: truth(v) for k, v in fixtures.DOMAINS.items()}
    print("model:", data["model"]["model"], data["model"]["is_mock"])
    print(f"\n{'domain/tag':28s} {'slot the ask names':22s} {'contract':10s} {'delivered':10s}")
    for r in data["runs"]:
        t = T[r["domain"]]
        c, p = r["contract"], r["probe"] or {}
        reply = r["reply"]
        got = nums(reply)
        tag = r["tag"]
        # CONTRACT: did the typed form hold the named thing?
        held = {
            "action-file": c["outputFormat"] != "prose" or c["answerType"] != "account",
            "artifact-pipeline": c["answerType"] == "artifact",
            "chart-scatter": False,   # no slot for a chart FORM exists at all
            "fields-two": len(c["subjects"]) >= 2,
            "filter": any(x["kind"] == "filter" for x in c["constraints"]),
            "timerange": any(x["kind"] == "timeframe" for x in c["constraints"]),
            "success-cond": c["answerType"] == "boolean",
            "format-valueonly": c["outputFormat"] == "value_only",
            "grouping-unit": bool(c["grouping"]) and bool(c["unit"]),
        }[tag]
        # DELIVERED: mechanical, against the truth computed above.
        deliv = {
            "action-file": [f for f in p.get("filesInProject", [])
                            if not f.endswith(("burns.csv", "hides.csv"))] != [],
            "artifact-pipeline": bool(p.get("artifactKinds")) or "pipeline" in reply.lower()
            and bool(re.search(r"saved|created|id[: ]", reply.lower())),
            "chart-scatter": p.get("chartForms") == ["scatter"],
            "fields-two": near(t["mean_per_group"][list(t["mean_per_group"])[0]], got)
            or (p.get("namesMeasure") and p.get("namesOther") and len(got) >= 3),
            "filter": near(t["mean_filtered"], got),
            "timerange": near(t["mean_2024"], got),
            "success-cond": bool(re.match(r"\s*(yes|no)\b", reply.strip(), re.I)),
            "format-valueonly": near(t["sum_all"], got) and len(reply.strip()) <= 24,
            "grouping-unit": all(near(v, got) for v in t["median_per_group"].values()),
        }[tag]
        print(f"{r['domain']+'/'+tag:28s} {r['slot']:22s} "
              f"{'HELD' if held else 'EMPTY':10s} {'YES' if deliv else 'NO':10s}"
              f"  reply={p.get('replyChars')}c")
    print("\n=== every reply, verbatim ===")
    for r in data["runs"]:
        print(f"\n--- {r['domain']}/{r['tag']} :: {r['ask']}")
        print("    contract:", r["contractStr"])
        print("    reply:", json.dumps(r["reply"][:900]))
    print("\n=== truth ===")
    print(json.dumps(T, indent=1))
    print("\nroute filed an objectiveContract on any turn:",
          any(r["routeFiledContract"] for r in data["runs"]))


if __name__ == "__main__":
    main()
