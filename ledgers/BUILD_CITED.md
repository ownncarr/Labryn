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

---

## 2. WHAT SHIPPED: TWO ROUTES, AND A THIRD DEFECT FOUND ON THE WAY

`app/engines/agent_loop.py`, two edits, both inside `record_result`'s one
return — D3's `BUILD_AGGCHECK §6` and F1's `BUILD_SELECTMEASURE §7`, landed
together:

```python
            checks = _objective.check(
                self._objective_contract or _objective.unparsed(objective),
                result.answer or "",
                run_terms=self._run_terms(result.steps),
                cited=self._cited_observations(result.gate),   # NEW
                sources=self._source_profiles(),
            )
```

**Route A — a declared binding** (`self._cites`, what `finish_with_claims`
filed). **Route B — the gate's `supporting_ref`.** Unioned, de-duplicated,
order A-then-B. **No route C.**

### THE DEFECT D3'S VERBATIM SNIPPET WOULD HAVE SHIPPED

D3's method resolved each ref with `EvidenceLedger.by_ref`. **One ref addresses
more than one observation, and `by_ref` returns the first.** Measured on the one
run in the whole corpus whose citation was perfect — `dabstep-2697`, ref
`step-8:inspect_rows`:

```
item 6  dataset_profile       53 chars  "data/fraud_fee_totals.csv has columns: aci, total_fee"
item 7  replayed_derivation  386 chars  rows[6]{aci,total_fee}:  B,36665.5517 ... F,8666.418300000001
```

`by_ref` hands over item 6. The arithmetic finds no numeric column in a
sentence, and the slot reports UNCHECKED — **on the run F1 named as the one
that must read SATISFIED.** Scored with `by_ref`, the faithful regime had
**0 non-UNCHECKED rows**; F1 measured 1. The difference was the carrier, not
the check.

The fix is to resolve the WHOLE address — every ledger item whose `ref_for`
matches — which is a loop over a list the caller already holds and is still
strictly ref-resolved. Nothing enters the list that the answer did not point
at. `by_ref` itself is untouched: it lives in `antihallucination.py`, which is
not this round's file, and its own contract ("the observation a
`supporting_ref` points at") is arguably fine — **it is the singular that is
wrong, and the caller is where the plural was needed.**

Standing Order 2 again: D3's snippet was a comment describing code, and the
code underneath `by_ref` did something the snippet's author had not executed.

---

## 3. THE FALLBACK, RE-MEASURED, AND REFUSED

`objective.check`'s docstring names three routes — *"the gate's
`supporting_ref`, a declared binding, or the run's last observations"*. The
third is not shipped. The CEILING regime (hand in every observation the run
recorded) is the most generous version of that route, so it bounds it:

```
over 268 triples, arithmetic slots only

FAITHFUL (shipped)   aggregation  unchecked 267  satisfied  1  violated 0
                     measure      unchecked 268  satisfied  0  violated 0
CEILING  (fallback)  aggregation  unchecked 257  satisfied 10  violated 1
                     measure      unchecked 258  satisfied  9  violated 1

the CEILING's two firings
  field-t5     measure      VIOLATED   -- TRUE. the recorded case.
  dab-batch-1  aggregation  VIOLATED   -- FALSE. a correct 138236 matched
               against the max of a `distinctCount` column inside a dataset
               PROFILE, metadata the answer never rested on. D3's, unchanged.
```

**One true positive and one false positive: the fallback ships at 50%
precision on a check whose entire claim is 0/230.** That decides it.

**And the 19 extra SATISFIED rows are the quieter half of the same problem.**
A slot that reads SATISFIED off a table the answer never pointed at is not a
neutral outcome — it is a false reassurance printed next to a certification,
and UNCHECKED is strictly more honest than a pass computed over the wrong
table.

**A third reason, new today.** `observation_cap` gives 7,040 tokens at a 32k
window against 28,835 at 131k. "The run's last observations" on a small-window
model is a TRUNCATED table, and a table missing its tail has a different min,
max, sum and mean from the one the run saw. The fallback would now guess at a
FRAGMENT of a table the answer never pointed at.

---

## 4. THE FALSE-POSITIVE RATE, AND THE DOUBLE JUDGE

Corpus: the same 268 triples. Contracts extracted once per distinct question by
`objective.parse` against the live provider — **173/173 parsed,
`openai/gpt-oss-20b`, `is_mock: False`, verified by a real call before reading
`describe_active_model()`**. `WORKSPACE_ROOT` repointed at a tmpdir for every
run of every script here.

### a. Both trees, same answer

```
                                       working tree     detached worktree @18e8c43
                                                        + only agent_loop.py swapped
runs the carrier delivered for            14 (56 obs)      14 (56 obs)
FAITHFUL aggregation  sat/viol             1 / 0            1 / 0
FAITHFUL measure      sat/viol             0 / 0            0 / 0
CEILING  firings                           2 (1 false)      2 (1 false)
```

Identical. **`objective.py` is uncommitted in the main tree right now
(BUILDER-H2 is in it), and it moves none of these numbers** — which is why the
scoring was run twice rather than asserted to be independent.

### b. The double judge, both modules in ONE process

Baseline `agent_loop.py` extracted with `git show 18e8c43:...` into a detached
worktree and loaded by `importlib.spec_from_file_location` beside the working
tree's, in the same interpreter. Each module builds the arguments
`objective.check` is handed **with its own methods** — the baseline's
`hasattr(_cited_observations)` is `False`, asserted in the script — and the
same contracts, answers and ledgers go through both.

```
runs judged by both        268
paired slot judgements   2,083
differences                  3

  dabstep-2697  aggregation  unchecked -> SATISFIED
      old: "no cited observation was supplied, so there is no column to take it over"
      new: "the answer reports 8666.42, which is the min of 'total_fee' in the cited observation"
  dabstep-2697  measure      unchecked -> unchecked, DETAIL changed
      new: "no column of the cited observation shares a name with a profiled source column"
  probe-yard    aggregation  unchecked -> unchecked, DETAIL changed
      new: "the cited observation carries no readable table with a numeric column"
```

**FALSE POSITIVES: 0 / 268, against F1's 0 / 230.** Three judgements moved on
two runs; one became a real SATISFIED and two stopped blaming a missing
citation for a different absence. **Nothing became VIOLATED.**

*(F1's bar was 4,482 paired slot judgements and G1's 6,855. 2,083 here is
smaller because this pairs ONE regime change over 268 runs rather than three
regimes; the population is the same corpus and is 17% larger than F1's.)*

---

## 5. THE FIVE REAL CASES

Replayed on the route each run actually took — the contract the run FILED, the
project's own `evidence.labrynn` and `findings.labrynn` gate. **No run was
re-executed; LOOP.md forbids citing a re-run as improvement and the measured
route spread is 47%.**

| case | gate refs | carrier | BASELINE | WIRED | CEILING |
|---|---|---|---|---|---|
| `field-t5` | **0 verdicts** | 0 obs | unchecked | **unchecked** | measure VIOLATED |
| `field-t5h` | **0 verdicts** | 0 obs | unchecked | **unchecked** | measure SATISFIED |
| `field-t3` | 9 verdicts, 3 refs | 3 obs | unchecked | **unchecked** | unchecked |
| `field-t1c` | 7 verdicts, 2 refs | 2 obs | unchecked | **unchecked** | unchecked |
| `dabstep-2697` | 1 verdict, 1 ref | **2 obs** | unchecked | **aggregation SATISFIED** | satisfied |

* **`field_t3` and `field_t1c` stay silent in every regime.** Required, met.
* **`dabstep-2697` reads SATISFIED**, as F1 requires — and only because of §2's
  whole-address fix. With F1's recorded `(select=min, measure=sum)` shape:
  `aggregation satisfied -- the answer reports 8666.42, which is the min of
  'total_fee' in the cited observation`. (Its own run predates the contract
  wiring, so the contract is extracted; under a 20B extraction the shape comes
  back `(none, none)` and the slot is UNCHECKED — **an extractor difference
  across today's model switch, not a carrier difference**, and F1's shape is
  applied explicitly to isolate the two.)
* **`field-t5h` is NOT violated.** No stop-ship. Its gate files zero verdicts
  (`claims_checked: 0`, a one-letter answer carries no numeric claim), so the
  carrier hands in nothing and the slot is UNCHECKED. Even at the ceiling,
  where the check CAN see the table, it reads **SATISFIED** — 3.44 is written
  at the source column's own two-decimal grain. The check gets the correct
  answer right in the only regime where it can see it.

### `field-t5` DOES NOT BECOME VIOLATED, and it cannot

The brief requires it. **It is not achievable by any ref-resolved route, and
the number says so twice:**

```
field-t5 gate: verdicts 0, supporting_refs 0, bindings null
```

A CATEGORY answer carries no numeric claim, so the gate produces no verdict, so
there is no ref, so the carrier hands over nothing. **This is F1's §9 item 3
verbatim — "t5 itself, faithfully wired: ... the caller hands in nothing" — and
D3's §1 before it.** Both builders predicted this outcome in writing; this
round measured it rather than discovering it.

There is a second, independent blocker on the same case: **`field-t5`'s
RECORDED contract has `select=''` and `measure=''`**, because it ran before
F1's slots existed. Even handed the table, the recorded contract cannot express
the elementhood question. The VIOLATED that F1 reports needs BOTH a re-extracted
contract AND the ceiling regime; re-extracted live today it reproduces exactly:

```
measure VIOLATED -- the question asked for the min of values the data records,
and every value in the cited 'fee' column is written to more decimal places
than the source column ever is (10 against 2), so none of them is a value that
column could hold
```

**So the only wiring that makes `field-t5` fire is the fallback that puts a
false violation on `dab-batch-1` in the same pass.** Per the brief's own
instruction — *"if the measurement says the fallback is unsafe, ship only the
ref-resolved path and say so with the number"* — the ref-resolved path shipped
and t5 stays UNCHECKED. **The fix for t5 is not in this file: it is a carrier
for CATEGORY answers, which have no numeric claim to hang a ref on.** §8.

---

## 6. WHAT MUST NOT CHANGE, AND DID NOT

**Nothing blocks.** `tests/test_a_wired_engine_runs_and_still_refuses.py` —
**20 passed** in the detached worktree at `18e8c43` with only this round's
`agent_loop.py` swapped in, including
`test_a_violated_slot_changes_nothing_about_how_the_run_is_filed` in both its
domains, which compares the filed tuple (answer, stop reason, stop detail, run
status, completed, gate, evidence count, step count) across a violating and a
clean contract.

> **A RED IN THE MAIN TREE THAT IS NOT THIS ROUND'S.** That same test fails in
> the working tree, both domains, `violations == []`. It passes at pristine
> `18e8c43`, and it passes at `18e8c43` **with this round's `agent_loop.py`
> copied in**. The cause is the uncommitted `objective.py` in the main tree
> (BUILDER-H2, synonym resolution) making the fixture's deliberately-absent
> field read as covered. Filed, not fixed, not mine. This is the
> "another builder holds an uncommitted engine module" transient, hitting a
> second test.

**The preamble.** `tests/test_the_preamble_did_not_move.py` — **2 passed**,
equality at **9,244** against the **9,280** ceiling, measured through the real
`test_prompt_compression.alpha_reachable` fixture. **0 tokens.** This round
adds no schema property, declares no tool and writes no preamble text.

**The store.** `%LOCALAPPDATA%\Labrynn\state\labrynn.db`, read `mode=ro`
throughout; every script ran with `WORKSPACE_ROOT` at a tmpdir.

```
              before   after
runs            104     104
steps            54      54
run_nodes     1,741   1,741
run_edges     2,347   2,347
projects         91      91
```

Unchanged. **These differ from the figures in the brief (98/16/1592/2164)
because other builders ran between then and this round's start; both readings
here are this round's own.**

**Test suites run** (not the full 3-hour suite — the affected ones, in the
detached worktree at `18e8c43` with this round's two files, so H2's uncommitted
`objective.py` cannot flatter them):

```
test_a_cited_observation_reaches_the_arithmetic  (new)
test_a_declared_binding_is_not_a_verified_one
test_a_selected_value_is_an_element_of_its_column
test_agent_loop_wiring
test_a_wired_engine_runs_and_still_refuses
test_the_objective_reaches_a_reader
test_the_aggregation_slot_stays_unchecked
test_a_citation_names_the_observation_that_carries_the_figure
test_the_preamble_did_not_move
test_no_benchmark_vocabulary_reaches_the_model
                                      -> 270 passed, 5 skipped, 0 failed
```

---

## 7. THE GATES

**Gate 1 — the vocabulary scan.** `test_no_benchmark_vocabulary_reaches_the_model`
green. Nothing added here names a dataset, a task or a column; the two new
domains are `bellfoundry` and `hydroponics`, neither of which any benchmark in
this project contains.

**Gate 2 — the second domain.** `tests/test_a_cited_observation_reaches_the_arithmetic.py`,
**16 passed**, every test parametrised over **a bell foundry** (alloy batches,
strike tone in hertz) and **a hydroponics bench** (nutrient troughs, solute
ppm). No shared noun, no shared verb, no shared unit — and neither pair appears
anywhere in `ledgers/` or `backend/tests/` (grepped: `bellfoundry`, `hydroponic`
return nothing; the ~45 spent pairs were checked individually).

The file pins four things, and the fourth is the point:

1. a gate `supporting_ref` carries its observation across;
2. **every** observation at that address does, not `by_ref`'s first — with the
   premise (`by_ref` returns the blurb) asserted in the test, so the test dies
   honestly if `by_ref` ever changes;
3. a declared binding carries one with no gate at all, and the two routes union
   without duplicating;
4. **no ref carries NOTHING, although the run recorded exactly the table an
   impatient carrier would reach for.**

**Gate 3 — three questions in writing before the code.** §0, committed at
`b3b5081`, before `agent_loop.py` was opened.

---

## 8. WHAT THE ARITHMETIC CHECKS STILL CANNOT SEE

Ranked, and the first item is the whole reach problem.

1. **94.8% of runs, because they point at nothing.** 14 of 268 carry a
   resolvable ref. The carrier moves what exists; it cannot manufacture a
   citation. Everything below this is a rounding error next to it.
2. **A CATEGORY answer can never carry a ref, by construction.** One letter, one
   name, one option — no numeric claim, no verdict, no `supporting_ref`. And a
   category answer is *exactly* the shape the group-then-select frontier is
   about, so **the two arithmetic slots are structurally blindest on the family
   they were built for.** `field-t5` and `field-t5h` are both this. **The fix
   is a carrier that binds a chosen LABEL to the table it was chosen from** —
   the gate has no verdict kind for "this name is the argmin of that column",
   and until it does, no wiring in `agent_loop.py` can reach these runs.
3. **A declared binding has never fired.** `finish_with_claims` produced zero
   bindings in every recorded artifact, so Route A is untested in production
   and the question "do the two routes disagree?" has no data. Two things would
   change that, and neither is in this file: the model using
   `finish_with_claims`, and —
4. **`result.bindings` is not written to `findings.labrynn`.** Computed at the
   one return, dropped on the way to disk. A binding cannot be replayed,
   audited or rate-measured from the store at all. **A persistence gap, filed
   here, in a file this round does not own.**
5. **`by_ref` is still singular for everyone else.** This round fixed the
   caller. Any other consumer of `by_ref` on a step that files two observations
   gets the first one — `antihallucination.py:2540` resolves a verdict's
   `supporting_ref` that way. Unmeasured. Not this round's file.
6. **Everything F1's §9 and D3's §7 already list**, unchanged by this round:
   a synthesised value that lands on the grain; no profile or no shared column
   name; the implied summary; whether the cited table is the RIGHT table;
   `share` / `rate` / `difference` / `trend`; a cited table with two numeric
   columns.
7. **A SATISFIED still means "could hold selected values", not "does".** F1's
   §9 closing sentence, unmoved. The carrier changes which runs get asked, not
   what an answer means.

---

## 9. WHAT WAS DELIBERATELY NOT BUILT

* **The last-observations fallback.** §3. One true positive, one false
  positive, 19 false reassurances, and a truncation risk that arrived today.
* **No change to `objective.py`.** The measurement never forced one. BUILDER-H2
  is in that file and F1 landed five commits there today.
* **No fix to `by_ref`.** §8 item 5 names the exposure; the file is
  `antihallucination.py` and the caller-side fix covers this round's need.
* **No writer for `result.bindings`.** §8 item 4. It is a persistence change in
  the artifact writer, it would need its own replay test, and the rate it
  unlocks is currently zero either way.
* **No label-to-table carrier for CATEGORY answers.** §8 item 2 is the real
  next build and it is a GATE change, not a caller change: something has to
  produce the verdict before anything can resolve its ref. Naming it is this
  round's contribution to it; building it on the last lap, unmeasured, is how
  the fallback would have got in through a side door.
