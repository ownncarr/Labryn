# BUILD_DURABLE — the objective contract reaches the durable record

Wave 4, the fourth writer of the same defect. BUILDER-B2. Measured against HEAD
`95f2121`, shared working tree.

The contract, its per-slot findings and the declared bindings are computed on
every door of `AgentLoop.run` and **do not reach `run_graph`'s output node or
any benchmark artifact.** `LoopResult.to_dict()` carries them (BUILDER-Z3);
`workflows.py` overwrote the key with the question string (BUILDER-A2 fixed);
`run_artifact.result_fields` never carried them; `run_graph.record_result` does
not persist them. Four writers, one fact, and the corpus every measurement in
this project is taken on holds none of it.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

Committed before a line of the build existed.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence needs no benchmark noun.** A bell-tower steeple keeper
asks how many minutes the Tuesday band rang the quarter-peal on the tenor. The
run answers, the gate certifies, and the harness records — in that process, at
that return — that no step it took ever touched the `ringer` column, and that
the model's claim that this figure answers that slot was never confirmed by
anything. Both findings exist. Both die with the process.

Six weeks later the keeper reopens the run to decide whether to reuse the
number. The durable record says the answer, the stop reason, the gate's
verdict, which files were touched and which plan steps were abandoned — and
says **nothing at all** about whether the answer was to the question asked. So
the reviewer re-derives by hand what the harness already wrote down and threw
away.

It is worse than a gap in one screen: **it is a gap in the corpus.** Every rate
this project quotes is computed over stored runs and benchmark artifacts.
"How often does a violated slot mean a wrong answer" — the exact rate every
relevance builder has deferred the gate until somebody holds — **cannot be
computed at all**, because the numerator has never been written to disk. The
bug is filed the first time anyone tries to measure the thing the last three
rounds each said must be measured before a gate is built.

### 2. What does this still REFUSE?

This is a WRITE-DOWN path, so the question is what it refuses to write.

* **It refuses to write a declaration as a verification.** `slotVerified` is
  `None` on every row today. The rows are persisted **verbatim, under the names
  the loop filed them**, so `grounded`, `slotDeclared` and `slotVerified` reach
  the record as three keys and never as one. Nothing here computes a tier, and
  a writer that collapsed them would be doing the damage the read path was
  built to prevent, one layer below where anyone would look for it.
* **It refuses to fold `UNCHECKED` into satisfied.** Every check row is stored
  with its own `status` string as `objective.check` returned it. No count, no
  share, no rollup is computed at the write side: a stored rate is a second
  source for a fact whose first source is right beside it, and BUILDER-A2's
  `evidenceNote` is this codebase's standing example of how those diverge.
  **No aggregation check is added** — BUILDER-A1 measured 10 firings and 0 true
  disagreements over 93 pairs, and `aggregation` stays UNCHECKED always.
* **It refuses to turn a VIOLATED slot into a verdict.** A violation is stored
  as a finding with the engine's own `detail`. Nothing in this path reads
  `violations` to decide anything; A2's own live proof run scored a violation
  on a CORRECT answer, and a record that filed that as a judgement would be
  worse than no record.
* **It refuses to guess when nothing was filed.** `LoopResult.objective` is
  `None` when the check could not be taken at all — a different fact from a
  contract nobody could parse (`parsed: false`, one UNCHECKED row) and from a
  contract that was checked and found nothing. All three reach the record
  distinguishable, by the rule `artifact: 2` already established: the VERSION
  says the writer offered the field, so a null is the run's silence and an
  absent key is the writer's.
* **It refuses to back-fill.** The 87 stored runs carry no contract. Section 6
  measures what could be reconstructed and declines it: `objective.parse` is a
  live model call, and a contract re-extracted today is not the contract the
  run was judged under. BUILD_OBJECTIVE is explicit that a contract is rebuilt
  through `from_dict` and never re-parsed.
* **It refuses to block.** `record_result` is the last call before the return
  and it already may not raise. Nothing added reads `answer`, `gate`,
  `run_status`, `stopped_reason` or `completed`, and Section 5 pins the full
  filed tuple identical with and without a violating contract.

### 3. Would this exist if the model were better?

**Yes, and a better model makes it matter more.** A stronger model fills the
contract more accurately and binds better — and a binding is still the model
asserting about its own work. The reason the record exists is that **nothing
can verify the assertion**, which is a property of the harness. A perfect model
still cannot be audited by a reader who was not in the run, and a fact computed
in a process that then exits has not been recorded: it has been thought.

This is also the plainest case of the three-question test there is. The
finding is **already computed**. Nothing here makes the model do anything, asks
it for anything, or appears in any prompt. It is a writer.

### GATE 2 — the two domains, named before the code

* a **campanology peal register** — `tower`, `ringer`, `peal_minutes`, `method_name`
* a **fish-ladder counting station** — `weir`, `smolt_count`, `ladder_pool`, `passage_window`

Neither is one of the twenty-eight excluded pairs; they share no noun.
