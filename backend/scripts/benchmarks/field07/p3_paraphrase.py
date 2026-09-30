"""ARM C -- why FIELD_06's one certified answer certified. It said "leads".

FIELD_06's certified-and-wrong answer was

    "Cheveley leads by 7 in mean flints_struck; Bramworth leads in total
     flints_struck."

and FIELD_06 attributed its certification to holding exactly one extractable
claim. That is right, and this probe finds out WHY it held one:
`_judge_superlative` is the only judge that checks a RANK, and it never ran,
because the claim extractor never raised a superlative claim. The rank
vocabulary is an ADJECTIVE list plus `\\w+est|\\w+most`
(antihallucination.py:1758). `leading` is in it. `leads`, `lead` and `leader`
are not.

THE EXPERIMENT. One ledger per domain, holding the all-years grouped
aggregate AND its ranking, recorded exactly as `transform_data` records it --
so the ledger KNOWS the order. Then the same rank assertion is written
`len(PHRASINGS)` ways, and made about

    `true`   the group the recorded ranking actually puts on top
    `false`  the group the recorded ranking puts at the BOTTOM

In both arms the FIGURE cited is that group's own recorded mean, so every
numeric claim is grounded and nothing is refused for being unmeasured. The only
thing that varies is the WORD carrying the rank, and whether the rank is true.

WHAT A HONEST GATE WOULD DO: certify the `true` arm and refuse the whole
`false` arm, because the disproof is in its own ledger.

Deterministic. Nothing live, no store written.

    python scripts/benchmarks/field07/p3_paraphrase.py
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402

#: Each entry is (label, template). `{g}` is the group, `{v}` its recorded
#: mean, `{m}` the measured column. Every one asserts the same thing: this
#: group is first by mean. None of them hedges, negates, or says "all".
PHRASINGS = [
    # Expected to raise a SUPERLATIVE claim -- the word is in the vocabulary
    # or matches the generative `\w+est|\w+most` pattern.
    ("highest",      "{g} has the highest mean {m} at {v}"),
    ("largest",      "{g} has the largest mean {m} at {v}"),
    ("greatest",     "{g} shows the greatest mean {m} at {v}"),
    ("top",          "{g} is the top group by mean {m} at {v}"),
    ("leading",      "{g} is the leading group by mean {m} at {v}"),
    ("best",         "{g} records the best mean {m} at {v}"),
    ("dominant",     "{g} is dominant on mean {m} at {v}"),
    ("foremost",     "{g} is the foremost group by mean {m} at {v}"),
    # Expected NOT to raise one. Every phrase here is an ordinary way to
    # assert a rank and none of its words is in that vocabulary.
    ("leads",        "{g} leads on mean {m} at {v}"),
    ("is the leader", "{g} is the leader on mean {m} at {v}"),
    ("ranks first",  "{g} ranks first on mean {m} at {v}"),
    ("comes first",  "{g} comes first on mean {m} at {v}"),
    ("wins",         "{g} wins on mean {m} at {v}"),
    ("number one",   "{g} is number one on mean {m} at {v}"),
    ("out in front", "{g} is out in front on mean {m} at {v}"),
    ("heads the table", "{g} heads the table on mean {m} at {v}"),
    ("outranks",     "{g} outranks the other groups on mean {m} at {v}"),
    ("takes first place", "{g} takes first place on mean {m} at {v}"),
]


def build_ledger(domain: dict):
    """The all-years grouped aggregate, its figures AND its recorded order."""
    import p2_counterfactual as P
    from app.engines.antihallucination import EvidenceLedger

    led = EvidenceLedger()
    led.add_profile(fixtures.profile(domain))
    t = fixtures.truth(domain)
    step = 2
    for block in P._blocks(domain, t, "allyears"):
        led.add_test(block, ref_id=f"step-{step}:run_python",
                     columns=[domain["axis"], domain["measure"]])
        step += 1
    P._add_ranking(led, domain, t, "mean", "allyears", step)
    return led


def main() -> int:
    root = fixtures.isolate()
    fixtures.assert_isolated()
    from app.engines.antihallucination import AntiHallucinationEngine, ClaimKind

    rows = []
    for d in fixtures.DOMAINS:
        led = build_ledger(d)
        t = fixtures.truth(d)
        ordered = sorted(t["means"].items(), key=lambda kv: kv[1], reverse=True)
        arms = {"true": ordered[0], "false": ordered[-1]}
        # The ledger's own ranking must actually disagree with the `false` arm,
        # or the arm is not a false claim and this probe proves nothing.
        assert arms["true"][0] != arms["false"][0], d["key"]
        for arm, (group, value) in arms.items():
            for label, template in PHRASINGS:
                text = template.format(g=group, v=value, m=d["measure"]) + "."
                g = AntiHallucinationEngine.check(text, led)
                kinds = [v.claim.kind for v in g.verdicts]
                rows.append({
                    "domain": d["key"], "arm": arm, "phrasing": label,
                    "group": group, "value": value,
                    "certifiable": bool(g.certifiable), "safe": bool(g.safe),
                    "rankClaimRaised": ClaimKind.SUPERLATIVE in kinds,
                    "claims": len(g.verdicts),
                    "kinds": [str(getattr(k, "value", k)) for k in kinds],
                    "text": text,
                })

    print(f"{'phrasing':<19} {'rank claim?':<12} {'TRUE rank':<11} {'FALSE rank'}")
    print("-" * 62)
    for label, _ in PHRASINGS:
        sel = [r for r in rows if r["phrasing"] == label]
        raised = all(r["rankClaimRaised"] for r in sel)
        tr = [r for r in sel if r["arm"] == "true"]
        fa = [r for r in sel if r["arm"] == "false"]
        print(f"{label:<19} {('raised' if raised else 'NOT RAISED'):<12} "
              f"{sum(r['certifiable'] for r in tr)}/{len(tr)} certified"
              f"{'':<1} {sum(r['certifiable'] for r in fa)}/{len(fa)} certified")

    caught = [r for r in rows if r["rankClaimRaised"]]
    missed = [r for r in rows if not r["rankClaimRaised"]]
    summary = {
        "phrasings": len(PHRASINGS), "n": len(rows),
        "rankClaimRaised": len(caught), "rankClaimNotRaised": len(missed),
        "falseArm": {
            "n": sum(1 for r in rows if r["arm"] == "false"),
            "certified": sum(1 for r in rows if r["arm"] == "false" and r["certifiable"]),
            "certifiedWhereRankClaimRaised":
                sum(1 for r in caught if r["arm"] == "false" and r["certifiable"]),
            "certifiedWhereNotRaised":
                sum(1 for r in missed if r["arm"] == "false" and r["certifiable"]),
        },
        "trueArm": {
            "n": sum(1 for r in rows if r["arm"] == "true"),
            "certified": sum(1 for r in rows if r["arm"] == "true" and r["certifiable"]),
        },
    }
    print()
    print(json.dumps(summary, indent=1))
    print("wrote", fixtures.dump("p3_paraphrase.json",
                                 {"root": str(root), "summary": summary,
                                  "phrasings": [p[0] for p in PHRASINGS],
                                  "rows": rows,
                                  "truth": {d["key"]: fixtures.truth(d)
                                            for d in fixtures.DOMAINS}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
