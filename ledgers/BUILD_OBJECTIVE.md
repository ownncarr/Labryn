# BUILD_OBJECTIVE — the Typed Objective Contract

Wave 4 item 1. BUILDER-X1. HEAD `1175773`, `app/engines/objective.py` new.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

Written into this file before `objective.py` existed; the commit that adds the
module adds the rest of this ledger.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence contains no benchmark noun.** A logistics analyst asks
*"what did we spend on expedited shipping for the Nordic depots last March?"*
Labrynn measures a figure, records it, cites the step that produced it, and the
gate certifies it — and the figure is total shipping spend for the year across
every depot. Every word of that certification is true. The number is real, it is
measured, it is traceable, and **it is a different quantity from the one asked
for**, and the user cannot tell, because a plausible number with a citation looks
exactly like a correct one.

The workflow is not exotic: it is **any question carrying a filter, a timeframe
or a grouping**, which is most questions a working analyst asks. The bug is filed
the first time the user checks one answer by hand.

### 2. What does this still REFUSE?

This is a new capability, so the question is what it refuses to CLAIM.

* **It refuses to call a slot checked that it did not check.** `UNCHECKED` is a
  first-class status, never folded into `satisfied`. A contract whose nine names
  all came back green because six of them were unexaminable is exactly the
  decoration this item was warned against.
* **It refuses to guess without a provider.** `parse()` with no model returns
  `parsed=False`, `answer_type="account"` and empty slots. There is no regex
  path. `understanding.py` already paid for that lesson ("a router that is wrong
  is not more useful than an honest 'no model configured'") and a regex over the
  question is named in the brief as the thing that fails.
* **It refuses an internally inconsistent extraction.** `relationship` with
  fewer than two subjects, `agreement` with none, `choices` that are not
  distinct — each is DEMOTED to `account` with the reason recorded in `notes`,
  so a malformed contract cannot start refusing correct answers. The harness
  checks the model's form; it does not take it on trust.
* **It refuses to judge the metric.** `aggregation` is recorded and never
  checked here. Deciding that `8666.42` is a total where a difference was asked
  for is the drift detector's job (item 18) and it needs this slot to exist
  before it can do it.
* **It refuses to BLOCK.** `check()` returns findings. Nothing here vetoes a
  finish. Nine slots wired to a veto would be nine new ways to kill a correct
  run, and the certification path is item 2's, under item 2's double-judge
  discipline.

### 3. Would this exist if the model were better?

**Yes — this is harness, and the test is auditability, not competence.** A
better model would fill the contract more accurately; it would not make the
contract unnecessary, because the value is that the requirements of the question
are written down in a typed form **before any evidence exists**, so the answer
can be compared to them afterwards by code. That is the same argument
`planner.py` makes for filing a plan: *"stating 'I will test tickets against
churn' before looking is a prediction; the same sentence written afterwards is a
story, and only the harness can tell them apart."* A perfect model still cannot
be audited by a user who was not watching.
