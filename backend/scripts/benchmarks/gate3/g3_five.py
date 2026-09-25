import app.engines.antihallucination as A
import g3_corpus
FIVE = {"dab-batch-1861","dab-batch-5","dabstep-1753","dabstep-5","verify-dab-1871"}
ps,_ = g3_corpus.pairs(A)
for n, ans, led, body in ps:
    if n not in FIVE: continue
    g = A.AntiHallucinationEngine.check(ans, led)
    kinds = {}
    for v in g.verdicts: kinds[(v.claim.kind.value, v.verdict.value)] = kinds.get((v.claim.kind.value, v.verdict.value),0)+1
    print(f"\n### {n}  stop={body.get('stopped_reason')} status={body.get('status')} "
          f"completed={body.get('completed')} cert={g.certifiable} conf={g.confidence}")
    print("   verdict mix:", sorted(kinds.items()))
    print("   summary:", g.summary()[:200])
    # is any sentence NOT a harness record line?  print the prose head
    print("   head:", repr(ans[:200]))
