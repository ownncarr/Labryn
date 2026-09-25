"""PART 3. Two multi-turn shapes nobody has tested.
Production line: continuity_context -> parse. 3 replicates each."""
import time
from app.engines.objective import continuity_context, parse

CASES = {
 # (a) A TURN THAT FAILED, AND A FOLLOW-UP THAT REFERS TO WHAT FAILED. ICEHOUSE.
 "A / ICEHOUSE  'that didn't work, try the other file'": (
   ["In pond_a_harvest.csv, give me the total block_kg cut per week, "
    "counting only draws where sawdust_depth_cm is at least 15."],
   "That didn't work - try it on the other file instead."),

 # (b) A USER CORRECTING THE HARNESS, NOT THE QUESTION. HERBARIUM.
 "B / HERBARIUM 'no, that number is wrong, check it again'": (
   ["From sheet_register.csv, how many specimens did Hallowes mount in 1954? "
    "Only count sheets whose sheet_condition is 'sound'."],
   "No, that number is wrong. Check it again."),
}
for label, (prior, follow) in CASES.items():
    ctx = continuity_context(prior, current=follow)
    print("="*76); print(label)
    print("CONTEXT RENDERED TO THE MODEL:"); print("   " + ctx.replace("\n", "\n   ")[:400])
    for r in range(3):
        t=time.time(); c=parse(follow, context=ctx); sec=round(time.time()-t,1)
        print(f"  rep{r+1} ({sec}s) parsed={getattr(c,'parsed',None)} "
              f"subjects={getattr(c,'subjects',None)} agg={getattr(c,'aggregation',None)} "
              f"measure={getattr(c,'measure',None)} grouping={getattr(c,'grouping',None)}")
        print(f"        constraints={[str(x) for x in (getattr(c,'constraints',None) or [])]}")
        print(f"        source={getattr(c,'source',None)!r}")
