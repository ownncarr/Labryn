# BUILD_RELEVANCE — the objective contract reaches a reader

Wave 4 items 2, 3 and 16, in the only form they can take before anything can
VERIFY relevance: **the findings the harness already computes are published.**
BUILDER-A2. Measured against HEAD `dd704da`, working tree.

`BUILD_WIRED.md` §7.3 named this item in its own words:

> *"Nothing CONSUMES `result.objective` yet. It is computed on every door and
> serialised ... **This is the defect this round closed one level out** — an
> engine reaching no importer — arriving again one level further out."*

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

Written into this file, and committed, before a line of the build existed.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence needs no benchmark noun.** A site supervisor asks what
the night shift drew on the east feeder last quarter. Labrynn answers with a
figure, cites the step that measured it, and the gate certifies it. Four months
later somebody opens that run to decide whether to reuse the number.

The harness **already knows** — on that run, in that process — that no step the
run took ever touched the shift column, and that the model's own claim that this
figure answers that slot was never confirmed by anything. It computed both
findings at the one return, filed them on `LoopResult`, and **the reader opening
the run cannot see either.** The person who was not watching the run is exactly
the person the record exists for.

The workflow is review: *is this number the answer to my question?* The bug is
filed the first time a reviewer checks an answer by hand and discovers the
system had already written down the doubt.

### 2. What does this still REFUSE?

This is a read path, so the question is what it refuses to SHOW.

* **It refuses to render a declaration as a verification.** `slotVerified` is
  always `None` today. The panel does not omit that tier, and does not shade it
  green next to `slotDeclared`; it names it as absent, **derived from the data**
  — the moment any row carries a non-`None` `slotVerified`, the absence note
  stops being emitted with no edit. That is `_unwritten_kinds`'s pattern, which
  exists because a hardcoded *"no writer exists yet"* went stale within a day.
* **It refuses to turn a VIOLATED slot into a verdict.** A violation renders as
  a FINDING with the engine's own `detail` and a note naming the measurement
  that limits it — the covering floor, **read from `objective` at serve time**
  rather than copied into a sentence, because BUILDER-A1 is measuring that floor
  right now and a copied number is the next thing to go stale. `slotInContract:
  false` on the real 2697 artifact is a known FALSE NEGATIVE; a screen that
  printed it as "this answer is wrong" would be repeating `F:8666.42`'s mistake
  with the sign flipped.
* **It refuses to compute anything.** No `objective.check` call at read time, no
  re-derivation from a second table. What is served is what the loop filed,
  under the names it filed them. One fact with two sources is how they start to
  disagree — `runs.py`'s own house rule, and `evidenceNote` is the standing
  example.
* **It refuses to guess when nothing was filed.** A run that filed no check says
  the check could not be taken; a run whose contract nobody could parse says
  that instead, with `parsed: false` and its one UNCHECKED row. Neither is
  rendered as a pass.
* **It refuses to block.** Two GETs, no new write operation, no veto anywhere
  on the path. `check()` returns findings and BUILDER-Z3 pinned that nothing
  blocks; a read path cannot be where that changes.

### 3. Would this exist if the model were better?

**Yes, and a better model makes it matter more, not less.** A stronger model
fills the contract more accurately and declares better bindings — and a
declaration is still the model asserting about its own work. The reason this
exists is that **nothing can verify it**, which is a property of the harness and
not of the model; the value is that a reader who was not in the run can see the
three tiers apart instead of one badge that collapses them. `F:8666.42` was
produced by no malfunction at all.

