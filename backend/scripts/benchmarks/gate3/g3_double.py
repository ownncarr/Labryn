"""DOUBLE JUDGE: live module vs BASE module loaded BY PATH from a detached
worktree, in one process, over the pinned corpus. No model, no writes."""
import importlib.util, sys, pathlib, collections
import app.engines.antihallucination as LIVE
import g3_corpus

BASE_PATH = pathlib.Path(sys.argv[1]).resolve()
spec = importlib.util.spec_from_file_location("base_antihallucination", BASE_PATH)
BASE = importlib.util.module_from_spec(spec)
sys.modules["base_antihallucination"] = BASE
spec.loader.exec_module(BASE)

assert BASE is not LIVE, "base is live"
assert BASE.__file__ != LIVE.__file__, (BASE.__file__, LIVE.__file__)
print(f"BASE {BASE.__file__}\nLIVE {LIVE.__file__}\nbase is not live: {BASE is not LIVE}")

live_pairs, drift = g3_corpus.pairs(LIVE)
base_pairs, _ = g3_corpus.pairs(BASE)
assert [p[0] for p in live_pairs] == [p[0] for p in base_pairs]
print(f"runs compared: {len(live_pairs)}   drifted-since-pin: {len(drift)}")

FIELDS = ("kind", "text", "span", "verdict", "reason", "unresolved",
          "supporting_ref", "provenance")
comparisons = 0
verdict_diffs = []
cert_flips, safe_flips, conf_moves, summary_moves = [], [], [], []
dropped = added = 0
for (n, ans, lled, body), (_, _, bled, _) in zip(live_pairs, base_pairs):
    L = LIVE.AntiHallucinationEngine.check(ans, lled).to_dict()
    B = BASE.AntiHallucinationEngine.check(ans, bled).to_dict()
    for k in ("safe", "certifiable", "vacuous", "confidence", "claims_checked",
              "blocking_count"):
        comparisons += 1
    if L["certifiable"] != B["certifiable"]:
        cert_flips.append((n, B["certifiable"], L["certifiable"]))
    if L["safe"] != B["safe"]:
        safe_flips.append((n, B["safe"], L["safe"]))
    if L["confidence"] != B["confidence"]:
        conf_moves.append((n, B["confidence"], L["confidence"]))
    if L["summary"] != B["summary"]:
        summary_moves.append(n)
    lk = {(v["kind"], v["text"], tuple(v["span"])): v for v in L["verdicts"]}
    bk = {(v["kind"], v["text"], tuple(v["span"])): v for v in B["verdicts"]}
    dropped += len([k for k in bk if k not in lk])
    added += len([k for k in lk if k not in bk])
    for k in set(lk) & set(bk):
        for f in FIELDS:
            comparisons += 1
            if lk[k].get(f) != bk[k].get(f):
                verdict_diffs.append((n, k, f, bk[k].get(f), lk[k].get(f)))

print(f"\ngate judgements                 {2*len(live_pairs)}")
print(f"FIELD-LEVEL COMPARISONS         {comparisons}")
print(f"VERDICT-LEVEL DIFFERENCES ON PRE-EXISTING CLAIMS  {len(verdict_diffs)}")
import collections as _c
bykind = _c.Counter((k[0], f) for _, k, f, _b, _l in verdict_diffs)
print("   BY (kind, field):")
for (kd, f), n in sorted(bykind.items()):
    print(f"      {kd:12s} {f:16s} {n}")
print("   kinds touched:", sorted({k[0] for _, k, _f, _b, _l in verdict_diffs}))
print("   runs touched :", len({n for n, *_ in verdict_diffs}))
print(f"claims dropped / added          {dropped} / {added}")
print(f"confidence moved                {len(conf_moves)}")
print(f"summary string moved            {len(summary_moves)}")
print(f"safe flips                      {len(safe_flips)}")
print(f"certifiable flips               {len(cert_flips)}")
print("\nEVERY SAFE FLIP:")
for n, b, l in safe_flips: print(f"   {n:26s} safe {b} -> {l}")
print("EVERY CERTIFIABLE FLIP:")
for n, b, l in cert_flips: print(f"   {n:26s} certifiable {b} -> {l}")
