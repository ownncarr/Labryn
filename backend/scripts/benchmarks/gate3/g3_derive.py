"""Re-derive F3 and F2's stranded class at the LIVE tree. Read-only."""
import collections, sys
import app.engines.antihallucination as A
import g3_corpus

ps, drift = g3_corpus.pairs(A)
print(f"CORPUS PAIRS WITH AN ANSWER: {len(ps)}   drifted-since-pin: {len(drift)} {drift[:5]}")

cert = safe = 0
partials, bare_year_only, absence_runs = [], [], []
for name, ans, led, body in ps:
    g = A.AntiHallucinationEngine.check(ans, led)
    d = g.to_dict()
    cert += bool(d["certifiable"]); safe += bool(d["safe"])
    if g3_corpus.is_partial(ans, body):
        partials.append((name, d, ans, body))
    abs_v = [v for v in d["verdicts"] if v["kind"] == "absence"]
    if abs_v:
        absence_runs.append((name, d, abs_v, ans, body))
print(f"LIVE certifiable={cert} safe={safe}")

blocking = [p for p in partials if p[1]["blocking_count"] > 0]
print(f"\n=== F3 ===\npartial-report run-units: {len(partials)}   carrying blocking: {len(blocking)}")
kinds = collections.Counter()
for name, d, ans, body in blocking:
    for v in d["verdicts"]:
        if v.get("blocks"):
            kinds[(v["kind"], v["text"][:30])] += 1
for (k, t), n in kinds.most_common(10):
    print(f"   {n:3d}  {k:12s} {t!r}")

for name, d, ans, body in partials:
    blocks = [v for v in d["verdicts"] if v.get("blocks")]
    if blocks and all(v["kind"] == "temporal" and v["text"].strip().isdigit()
                      and len(v["text"].strip()) == 4 for v in blocks):
        bare_year_only.append((name, d, ans, body))
print(f"BLOCKED ON NOTHING BUT BARE YEARS: {len(bare_year_only)} of {len(partials)}"
      f" ({100*len(bare_year_only)/max(len(partials),1):.0f}%)")
for n, d, a, b in bare_year_only:
    print(f"   {n:26s} {str(b.get('stopped_reason')):26s} safe={d['safe']} conf={d['confidence']} "
          f"blocking={[v['text'] for v in d['verdicts'] if v.get('blocks')]}")

print(f"\n=== F2 STRANDED CLASS ===\nruns carrying an absence claim: {len(absence_runs)}")
allunv = [r for r in absence_runs if all(v["verdict"] == "unverifiable" for v in r[2])]
print(f"  of which EVERY absence verdict is UNVERIFIABLE: {len(allunv)}")
stranded = [r for r in absence_runs if not r[1]["certifiable"] and not r[1]["blocking_count"]
            and all(v["verdict"] == "unverifiable" for v in r[2])]
print(f"  certify nothing AND nothing blocks: {len(stranded)}")
for n, d, av, a, b in stranded:
    print(f"   {n:26s} stop={str(b.get('stopped_reason')):16s} kinds="
          f"{sorted({v['kind'] for v in d['verdicts']})} unresolved={d.get('unresolved_count')}")
