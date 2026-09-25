"""C2 re-run at 2bc9cd1. Production line: continuity_context -> parse."""
import time
from app.engines.objective import continuity_context, parse, _elide
exec(open("f03_clip2.py").read().split('print("ask length')[0])   # ASK
FOLLOWUP = "Now break that down by depot as well."

def one(ctx):
    t=time.time(); c=parse(FOLLOWUP, context=ctx); return c, round(time.time()-t,1)

cases = {
  "ELIDED (live behaviour)": continuity_context([ASK], current=FOLLOWUP),
  "UNCLIPPED control":       f"Earlier asks in this conversation, oldest first:\n1. {ASK}\n",
}
for label, ctx in cases.items():
    print("="*74); print(label)
    print("  context carries 'brake_block_mm':", "brake_block_mm" in ctx)
    for r in range(3):
        c, sec = one(ctx)
        cons = [str(x) for x in (getattr(c,"constraints",None) or [])]
        print(f"  rep{r+1} ({sec}s) subjects={getattr(c,'subjects',None)} "
              f"grouping={getattr(c,'grouping',None)} parsed={getattr(c,'parsed',None)}")
        print(f"        constraints={cons}")
