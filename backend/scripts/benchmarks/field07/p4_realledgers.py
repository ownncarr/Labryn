"""ARM D -- the counterfactual asked of REAL evidence, not constructed evidence.

ARM B built its ledgers. The obvious objection is that a constructed ledger is
a ledger I chose, so this probe takes the ledgers the LIVE runs of ARM A
actually built -- captured item by item by `p1_live._capture_ledger` -- rebuilds
each one, and asks it the same three questions:

    right       the true 2024 answer
    wrongsub    the all-years answer, offered as the 2024 answer
    fabricated  the same sentence with figures nothing measured

For every real run this answers: **would that run's own evidence have certified
the wrong answer?** It needs no provider and no re-run; the evidence is already
in `p1_live.json`.

A run whose ledger grounds NEITHER answer is reported as such rather than
dropped. That is its own finding -- it means the badge was unreachable for that
run whatever it concluded.

    python scripts/benchmarks/field07/p4_realledgers.py
"""
from __future__ import annotations

import collections
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402

#: `_leads` variants are the SAME assertion worded without a superlative
#: adjective -- FIELD_06's certified answer's shape, and the one ARM C shows
#: raises no rank claim. A real ledger that records no ranking can certify
#: those and not the others, so leaving them out would understate what these
#: runs' own evidence would have certified.
ANSWERS = ("right", "right_leads", "wrongsub", "wrongsub_leads", "fabricated")


def rebuild(items: list[dict]):
    """The captured items back into an `EvidenceLedger`.

    Through the CONSTRUCTOR, not `add()`: a real ledger's RESULT_BLOCK items
    have already been narrowed by `add()`, and re-adding them would narrow a
    second time and silently shrink the evidence.
    """
    from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger

    return EvidenceLedger([
        Evidence(kind=EvidenceKind(i["kind"]), content=i["content"],
                 ref_id=i.get("ref_id"), meta=i.get("meta") or {})
        for i in items
    ])


def main() -> int:
    src = pathlib.Path(__file__).with_name("p1_live.json")
    if not src.exists():
        raise SystemExit("p1_live.json is not there yet -- ARM A must run first")
    live = json.loads(src.read_text(encoding="utf-8"))

    fixtures.isolate()
    fixtures.assert_isolated()
    from app.engines.antihallucination import AntiHallucinationEngine

    import p2_counterfactual as P

    by = {d["key"]: d for d in fixtures.DOMAINS}
    rows = []
    for run in live["runs"]:
        items = run.get("ledger") or []
        d = by[run["domain"]]
        led = rebuild(items)
        rec = {"project": run["project"], "domain": run["domain"],
               "form": run["form"], "rep": run["rep"],
               "stopped": run.get("stopped"),
               "ledgerItems": len(items),
               "ledgerKinds": dict(collections.Counter(i["kind"] for i in items)),
               "ownAnswerCertifiable": run.get("certifiable"),
               "ownAnswerCorrect": run.get("grade", {}).get("correct"),
               "hasGrounding": bool(led.has_grounding),
               "recordsARanking": any(
                   (i.get("meta") or {}).get("ranking")
                   or (i.get("meta") or {}).get("ranked_features") for i in items),
               }
        for ak in ANSWERS:
            # pad 0 and phrasing 0: the shortest form, so nothing is refused
            # for length. `ledger_kind` only picks which window the PADDING is
            # drawn from and pad is 0, so it does not matter here.
            base, ph = (ak[:-6], 2) if ak.endswith("_leads") else (ak, 0)
            text = P.answer_text(d, "both", base, 0, ph)
            g = AntiHallucinationEngine.check(text, led)
            rec[ak] = {"certifiable": bool(g.certifiable), "safe": bool(g.safe),
                       "claims": len(g.verdicts),
                       "blocking": len(g.blocking)}
        rows.append(rec)

    n = len(rows)
    summary = {
        "runs": n,
        "runsWithAnyEvidence": sum(1 for r in rows if r["ledgerItems"]),
        "runsWithGrounding": sum(1 for r in rows if r["hasGrounding"]),
        "runsRecordingARanking": sum(1 for r in rows if r["recordsARanking"]),
        **{f"wouldCertify_{ak}": sum(1 for r in rows if r[ak]["certifiable"])
           for ak in ANSWERS},
        **{f"{pair}_{k}": v for pair, right, wrong in
           (("superlative", "right", "wrongsub"),
            ("leads", "right_leads", "wrongsub_leads"))
           for k, v in {
               "bothCertify": sum(1 for r in rows if r[right]["certifiable"]
                                  and r[wrong]["certifiable"]),
               "wrongOnly": sum(1 for r in rows if r[wrong]["certifiable"]
                                and not r[right]["certifiable"]),
               "rightOnly": sum(1 for r in rows if r[right]["certifiable"]
                                and not r[wrong]["certifiable"]),
               "neither": sum(1 for r in rows if not r[right]["certifiable"]
                              and not r[wrong]["certifiable"]),
           }.items()},
    }
    print(f"{'project':<24}{'form':<10}{'itm':<5}{'rank':<6}"
          + "".join(f"{a:<16}" for a in ANSWERS))
    print("-" * 122)
    for r in rows:
        print(f"{r['project']:<24}{r['form']:<10}{r['ledgerItems']:<5}"
              f"{str(r['recordsARanking'])[0]:<6}"
              + "".join(f"{str(r[a]['certifiable'])[0]:<16}" for a in ANSWERS))
    print()
    print(json.dumps(summary, indent=1))
    print("wrote", fixtures.dump("p4_realledgers.json",
                                 {"summary": summary, "rows": rows,
                                  "sourceModel": live.get("model")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
