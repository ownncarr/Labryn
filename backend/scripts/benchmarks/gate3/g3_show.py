import sys, json
import app.engines.antihallucination as A
import g3_corpus
want = sys.argv[1]
ps, _ = g3_corpus.pairs(A)
for name, ans, led, body in ps:
    if name != want: continue
    print("=== ANSWER ==="); print(ans)
    print("=== time_points:", led.time_points(), " measured_cols:", led.measured_columns_original()[:20])
    print("=== profiled:", led.profiled_files())
    g = A.AntiHallucinationEngine.check(ans, led)
    for v in g.verdicts:
        print(f"  {v.claim.kind.value:12s} {v.claim.text!r:20s} {v.verdict.value:14s} blocks={v.blocks} span={v.claim.span}")
        print(f"      sentence={A._sentence_containing(v.claim.context or '', v.claim.span[0])!r}")
        print(f"      reason={v.reason[:150]}")
