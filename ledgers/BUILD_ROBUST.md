# MILESTONE 6 — THE ROBUSTNESS LAYER (BUILDER-8)

Base commit: `e3feaa3`. Every number below names the commit it was measured at,
or says "working tree" (Standing Order 4).

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Committed ahead of `app/engines/sensitivity.py` so the ordering is provable in
`git log`, not asserted here.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and the sentence needs no benchmark noun.

**The user:** an analyst who has to put a number in front of someone who can
overrule them. **The workflow:** they ask the tool whether the effect they just
measured survives the choices they made while measuring it — which rows they
dropped, which covariates they held, which half of the data they happened to
look at. Today the tool answers that question **once**, on one axis
(conditioning), prints the verdict into a step observation, and then the final
answer does not contain it. The analyst is shown a robust-looking number and
is never told what it was robust *to*, or what it was not tested against.

That is the bug a real user files: *"it told me the effect held after
controlling for four things, and then the summary it gave me to forward didn't
say so."* No dataset name is required to state it.

### 2. What does this still REFUSE?

Three refusals, all mechanical, and each has a case:

- **It refuses to say `stable` when fewer than two variants of an axis could be
  re-computed.** An axis that could not be probed returns `inconclusive`, and
  one that has nothing to probe (no controls to drop, no missing values to
  impute, a deterministic estimator with no seed) returns `not_applicable` and
  is NAMED in the report rather than silently counted as agreement.
- **It refuses to say `stable` when the perturbation moved the estimate further
  than the primary confidence interval is wide**, even if no verdict flipped.
  A number that moves more under an arbitrary analyst choice than under
  sampling is not stable; it just has not crossed a line yet. That case returns
  `inconclusive`.
- **It refuses to let the model supply the verdict.** No axis takes a string
  from an LLM, and no axis asks one whether a finding holds. Every verdict is a
  comparison between numbers the harness re-computed itself.

### 3. Would this exist if the model were better?

**Yes — it is harness.** A better model would still have to re-fit the model
seven ways to know the answer, and re-fitting is arithmetic, not judgement. A
model asked "does this still hold?" produces agreement, not a measurement:
that is the exact failure mode the charter's reject condition names ("depends
on one LLM behaving nicely"). The only thing a better model changes here is
whether it *remembers* to ask — which is why the block must be appended by the
harness and not offered as a tool.

---

# PART 1 — WHY THE EXISTING PASS REACHES NO ANSWER

*(measured; see Part 2 for the run)*
