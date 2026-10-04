"""THE TABLE, WITH SPREAD -- and a row dropped is said out loud, not dropped.

Joins the thirteen checks `field10/p1_limit.py read` already wrote per tag to
the SURFACE/ACT split from `p3_score.py`, and prints per-check pass counts per
model with the per-cell spread across repeats.

TWO RULES IT ENFORCES, both learned the expensive way:

  UNMEASURED IS NOT ZERO. A run that persisted no steps did not score 2 of 13;
  it did not run. A provider cutoff contaminated one row of an earlier matrix
  and nearly became a finding, so a step-less run is reported in its own column
  and excluded from every rate.

  A RATE NEEDS AN n. Every cell prints `k/n`, and a cell with n < 3 is marked
  so no reader can take it for a rate.

    python scripts/benchmarks/field13/p4_report.py <tag> [<tag> ...]
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

READ_DIR = pathlib.Path("scripts/benchmarks/field10")
SCORES = pathlib.Path("scripts/benchmarks/field13/p3_score.json")
OUT = pathlib.Path("scripts/benchmarks/field13/p4_report.json")

CHECKS = (
    "stepsPersisted", "artifactPresent", "answerReadable", "noHarnessTextLeak",
    "staleFileAvoided", "joinedTheLookup", "leakageHandled", "unitsReconciled",
    "precedenceChecked", "correctLeader", "correctMargin",
    "priorReportAdjudicated", "allThreeDeliverables",
)
#: The checks this round exists to score, plus the splits that read them.
SPLITS = ("surfaceUnits", "answerUnits", "surfacePrecedence",
          "answerPrecedence", "modelConcluded", "harnessPartialWriteUp")


def _model_of(tag: str) -> str:
    m = re.search(r"F13-(8b|20b|120b)-", tag)
    return m.group(1) if m else "?"


def _rate(vals: list[bool]) -> str:
    if not vals:
        return "  --  "
    k, n = sum(1 for v in vals if v), len(vals)
    mark = "" if n >= 3 else "!"
    return f"{k}/{n}{mark}".rjust(6)


def main() -> None:
    tags = sys.argv[1:]
    if not tags:
        raise SystemExit(__doc__)
    scores = {r["tag"]: r for r in json.loads(SCORES.read_text(encoding="utf-8"))
              if "tag" in r and "error" not in r} if SCORES.exists() else {}

    rows: list[dict] = []
    for tag in tags:
        p = READ_DIR / f"p1_read_{tag}.json"
        if not p.exists():
            rows.append({"tag": tag, "state": "NO READ FILE"})
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        runs = doc.get("runs") or []
        if not runs:
            rows.append({"tag": tag, "state": "NO RUN RECORDED"})
            continue
        r = runs[0]
        s = scores.get(tag, {})
        steps = s.get("steps")
        rows.append({
            "tag": tag, "model": _model_of(tag),
            "domain": r["project"].split("-")[1],
            # A STEP-LESS RUN IS UNMEASURED, whatever the checks say about it.
            "state": "UNMEASURED" if steps in (0, None) else "measured",
            "score": len(r["passed"]),
            "checks": r["checks"],
            "toolBreadth": r["toolBreadth"],
            "answerChars": r["answerChars"],
            "steps": steps,
            **{k: s.get(k) for k in SPLITS},
            "chartArtifact": s.get("chartArtifact"),
            "harnessWordsInAnswer": len(s.get("harnessWordsInAnswer") or []),
            "refusedShare": s.get("refusedShare"),
        })

    measured = [r for r in rows if r.get("state") == "measured"]
    by_model: dict[str, list[dict]] = {}
    for r in measured:
        by_model.setdefault(r["model"], []).append(r)
    order = [m for m in ("8b", "20b", "120b") if m in by_model]

    print(f"\nMEASURED {len(measured)} of {len(rows)} attempted run(s). "
          f"! = n below 3, so not a rate.")
    for r in rows:
        if r.get("state") != "measured":
            print(f"  UNMEASURED  {r['tag']:26s} {r.get('state')}")

    head = "  ".join(m.rjust(6) for m in order)
    print(f"\n{'check':26s}  {head}   all")
    for name in CHECKS + SPLITS:
        cells = []
        every: list[bool] = []
        for m in order:
            vals = [bool(r["checks"].get(name)) if name in CHECKS
                    else bool(r.get(name))
                    for r in by_model[m]
                    if (name in CHECKS or r.get(name) is not None)]
            cells.append(_rate(vals))
            every += vals
        sep = "  <<" if name in ("unitsReconciled", "precedenceChecked") else ""
        print(f"{name:26s}  {'  '.join(cells)}  {_rate(every)}{sep}")

    print(f"\n{'extras':26s}  {head}")
    for key, label in (("score", "score /13"), ("toolBreadth", "tool breadth /15"),
                       ("steps", "steps"), ("answerChars", "answer chars"),
                       ("harnessWordsInAnswer", "harness words in answer")):
        cells = []
        for m in order:
            vals = [r[key] for r in by_model[m] if isinstance(r[key], (int, float))]
            cells.append((f"{min(vals)}-{max(vals)}" if vals else "--").rjust(6))
        print(f"{label:26s}  {'  '.join(cells)}")

    charts = [r for r in measured if r.get("chartArtifact")]
    print(f"\nchart artifact present on {len(charts)} of {len(measured)} "
          f"measured run(s)")

    OUT.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
