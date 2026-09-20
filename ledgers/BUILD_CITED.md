# BUILD_CITED — BUILDER-H1: the carrier D3 specified and nobody built

> The brief: `objective.check`'s arithmetic family (`aggregation`, and F1's new
> `measure`) reads `cited` — the TEXT of the observations the answer rests on.
> `agent_loop.py` passes `run_terms=` and `sources=` and **not** `cited=`,
> because `_cited_observations` has never existed. Field t5h, run today,
> reported both slots UNCHECKED for exactly that reason. The engines are right
> and the fact dies before it reaches the checker.
>
> **The ref-coverage rate is in §1 and it is stated before the design, because
> the design is conditional on it — and because the number says this carrier
> changes almost nothing on the corpus.**

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written into this file and committed before `agent_loop.py` was opened to
edit. The builder is also the reviewer, so the order is the whole point.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the bug is not "the check is wrong" — it is "the check never ran".**
A bell-foundry metallurgist asks *"which alloy batch rang at the lowest strike
tone?"*. The run reads the tuning log, groups by batch, averages the strike
frequency per batch, picks the lowest row and answers with a batch id. She
opens the run record to see what the harness checked, and the arithmetic slot
says **UNCHECKED — no cited observation was supplied**. Not "checked and
passed". Not "checked and flagged". *Never asked.*

That is a filed bug in any product: the record advertises a check the product
cannot perform, and the sentence carries no benchmark noun. It is also the
worse half of the disclosure family — a slot that says UNCHECKED forever is
indistinguishable, to a reader skimming, from a slot that is merely quiet.

### 2. What does this still REFUSE?

This is a CARRIER, not a check, so the honest form is: what does it decline to
hand over?

* **It refuses to hand over a table the answer never pointed at.** Two routes,
  both ref-resolved: a declared binding, then the gate's `supporting_ref`.
  **There is no "use the run's last observations" fallback**, and §3 re-measures
  why. `objective.check`'s docstring names three routes; two of them are safe
  and the third was measured false by D3 and is measured false again here.
  Standing Order 2 — the comment is the specification, and this one is wrong.
* **It refuses to widen coverage.** 5.2% of recorded runs carry a resolvable
  ref (§1) and this method does not and cannot change that. It moves a fact
  that already exists across a boundary; it does not manufacture one.
* **It refuses to block.** It returns a list of strings into an argument whose
  documented empty state is UNCHECKED. Nothing downstream of it is a veto.

### 3. Would this exist if the model were better?

**Yes, and more so.** A better model cites MORE — `finish_with_claims` fires
more often, `supporting_ref` resolves more often — and every one of those refs
is inert until something carries the observation text to the checker. The
carrier's value grows with model quality; it is pure harness.

---

## 1. REF COVERAGE, MEASURED BEFORE THE DESIGN

Corpus: every project directory under `backend/workspace/` carrying all three
of `evidence.labrynn`, `findings.labrynn`, `userintent.labrynn`. **268 triples**
at this commit (F1's round held 230; the corpus grew today). Read-only, no run
executed, **model-independent** — these are replays over stored artifacts, so
the mid-session switch from `openai/gpt-oss-120b` to `openai/gpt-oss-20b` does
not touch a single number in this file except where §6 says otherwise.

```
triples                                                     268
  with an answer                                            234
  with a recorded gate                                      235
  with >= 1 verdict                                         185
gate verdicts, total                                      7,404
  carrying a non-empty supporting_ref                       154   2.1%
runs with >= 1 supporting_ref                                14   5.2%
runs where such a ref RESOLVES to non-empty observation text 14   5.2%
```

**5.2%.** F1's §9 item 3 said ~95% of runs resolve no refs at all; re-measured
on a corpus 17% larger, it is 94.8%. **This method changes nothing on 254 of
268 recorded runs, and that is stated plainly rather than buried.** The 14 are
worth it because they are where a wrong answer gets certified with a citation
attached — the population the arithmetic slots were built to serve — but
nobody should read this round as widening reach.

### The second route fires zero times, and that is a finding

`_declared_bindings` (`finish_with_claims` → `self._cites`) is the first-priority
route in D3's spec. Over the recorded corpus it is **unmeasurable and, where it
is visible at all, empty**:

```
findings.labrynn bodies carrying a `bindings` key at all      0 / 268
run JSON artifacts under scripts/benchmarks/ with a
  non-empty `bindings`                                        0 / 32
```

Two separate facts, and both matter:

1. **The durable artifact drops it.** `result.bindings` is computed at
   `record_result`'s one return and is NOT written into `findings.labrynn` —
   the body carries `answer, stopped_reason, completed, gate, divergence,
   pre_registration, uncounted_tests` and nothing else. A binding therefore
   cannot be replayed, audited or rate-measured from the store at all. **That
   is a persistence gap in a file this round does not own**, and it is filed
   here rather than fixed.
2. **Where the field IS present — the 32 recorded run JSONs — it is empty on
   all 32.** `finish_with_claims` has produced no binding in any recorded run.

**Therefore question 2 of the brief — "do the two routes ever disagree about
which observation the answer rests on?" — is UNANSWERABLE on this corpus, and
answering it with a number would be inventing one.** Route A fires zero times,
so there is no pair to disagree. The priority order is kept as D3 specified it
(a binding is the model naming the ref explicitly; a `supporting_ref` is the
harness matching one), and both are unioned rather than short-circuited, so the
order only decides sequence in the list, never inclusion. The disagreement rate
becomes measurable the moment either (1) is fixed or `finish_with_claims` is
used; until then it is open.
