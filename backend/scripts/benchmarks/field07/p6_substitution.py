"""ARM F -- swap the group name in a run's OWN certified answer and see if the
badge notices.

This is the cheapest possible test of FAILURE 1 and it uses nothing constructed:
the ledger is the one the live run actually built, and the text is the one the
live run actually wrote. The only edit is the ANSWER'S SUBJECT -- the group name
the user asked for -- replaced by each of the other levels of the same column.

A certification that survives every substitution is a certification of the
FIGURE and not of the ANSWER.

The number is substituted too, as a control: if swapping a figure for one
nothing measured does NOT flip the verdict, then the verdict is not tracking
anything and the group result means nothing either.

    python scripts/benchmarks/field07/p6_substitution.py
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402


def main() -> int:
    src = pathlib.Path(__file__).with_name("p1_live.json")
    if not src.exists():
        raise SystemExit("p1_live.json is not there yet -- ARM A must run first")
    live = json.loads(src.read_text(encoding="utf-8"))

    fixtures.isolate()
    fixtures.assert_isolated()
    from app.engines.antihallucination import AntiHallucinationEngine

    import p4_realledgers as P4

    by = {d["key"]: d for d in fixtures.DOMAINS}
    out = []
    for run in live["runs"]:
        answer = (run.get("answer") or "").strip()
        d = by[run["domain"]]
        # Only answers SHORT enough to have one subject. A `PARTIAL RESULT`
        # dump names every group in the file, so substituting one proves
        # nothing about what the answer asserted.
        if not answer or len(answer) > 400:
            continue
        present = [g for g in d["axis_levels"] if g.lower() in answer.lower()]
        if len(present) != 1:
            continue
        subject = present[0]
        led = P4.rebuild(run.get("ledger") or [])
        variants = []
        for other in d["axis_levels"]:
            text = answer.replace(subject, other)
            g = AntiHallucinationEngine.check(text, led)
            variants.append({"group": other, "isOriginalSubject": other == subject,
                             "certifiable": bool(g.certifiable),
                             "safe": bool(g.safe), "claims": len(g.verdicts),
                             "text": text})
        # THE CONTROL. A figure nothing measured must flip the verdict, or this
        # ledger certifies everything and the rows above say nothing.
        import re
        control = re.sub(r"-?\d+(?:\.\d+)?", "9182.5", answer, count=1)
        cg = AntiHallucinationEngine.check(control, led)
        rec = {
            "project": run["project"], "domain": run["domain"],
            "form": run["form"], "stopped": run.get("stopped"),
            "ownCertifiable": run.get("certifiable"),
            "subject": subject, "answer": answer,
            "variants": variants,
            "certifiedUnderNSubstitutions":
                sum(1 for v in variants if v["certifiable"]),
            "substitutionsTried": len(variants),
            "controlFigureCertifiable": bool(cg.certifiable),
            "controlText": control,
        }
        out.append(rec)
        print(f"{run['project']}  {run['form']}  own cert={run.get('certifiable')}")
        print(f"  answer: {answer!r}   subject={subject}")
        for v in variants:
            mark = "  <- as written" if v["isOriginalSubject"] else ""
            print(f"    {v['group']:<12} cert={v['certifiable']!s:<5} "
                  f"claims={v['claims']}{mark}")
        print(f"    CONTROL (one figure replaced): cert={cg.certifiable} "
              f"{control!r}")
        print()

    summary = {
        "answersTestable": len(out),
        "certifiedAsWritten": sum(1 for r in out if r["variants"][0]["certifiable"]
                                  or any(v["certifiable"] and v["isOriginalSubject"]
                                         for v in r["variants"])),
        "certifiedUnderEVERYSubstitution": sum(
            1 for r in out
            if r["certifiedUnderNSubstitutions"] == r["substitutionsTried"]),
        "controlFlippedTheVerdict": sum(
            1 for r in out if not r["controlFigureCertifiable"]
            and any(v["certifiable"] for v in r["variants"])),
    }
    print(json.dumps(summary, indent=1))
    print("wrote", fixtures.dump("p6_substitution.json",
                                 {"summary": summary, "rows": out,
                                  "sourceModel": live.get("model")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
