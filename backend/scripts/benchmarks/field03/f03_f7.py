"""F7: does a REFUSED turn's arguments reach objective coverage?
Runs the REAL AgentLoop._run_terms and the REAL objective.check."""
from app.engines.agent_loop import AgentLoop, Step
from app.engines import objective as O

class Stub:
    _run_terms = AgentLoop._run_terms

# TRAMWAY. A run that measured NOTHING about `brake_block_mm`, then wrote a
# finish the harness REFUSED, whose draft answer names it.
executed = Step(index=0, thought="", tool="profile_dataset",
                args={"path": "car_log.csv"}, observation="ok", ok=True, duration_sec=0.1)
refused_finish = Step(
    index=1, thought="", tool="finish",
    args={"answer": "Mean brake_block_mm by depot is 12.4 for Ashfield.",
          "cites": [{"slot": "brake_block_mm", "ref": "step-0:profile_dataset"}]},
    observation="REFUSED by the finish gate", ok=False, duration_sec=0.0,
    error_class="RefusedBeforeExecution")

s = Stub()
before = s._run_terms([executed])
after  = s._run_terms([executed, refused_finish])
print("terms WITHOUT the refused finish:", before)
print("terms WITH    the refused finish:", after)
print("gained:", sorted(set(after) - set(before)))

contract = O.parse("From car_log.csv give the mean brake_block_mm by depot.")
print("\ncontract subjects:", getattr(contract, "subjects", None))
for label, terms in (("WITHOUT refused finish", before), ("WITH refused finish", after)):
    chk = O.check(contract, "", run_terms=terms)
    print(f"  {label}:")
    for c in chk: print("     ", c.slot, c.status, "|", getattr(c,"detail","") or getattr(c,"note",""))
