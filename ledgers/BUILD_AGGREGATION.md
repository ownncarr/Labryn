# BUILD_AGGREGATION — BUILDER-A1: the slot that was recorded and checked by nobody

> The failure: DABstep 2697 answered `F:8666.42` against gold `E:13.57`, and the
> gate certified it. BUILDER-Z2 named the root cause and BUILD_WIRED §7 ranked it
> first: **`contract.aggregation` says one operation, the run performed another,
> and no check anywhere in this repository fires on that.** `objective.py`
> declared the slot UNCHECKED, always, by name — correctly, because it was being
> compared against the wrong thing.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written into this file and committed before `objective.py` was opened to edit.
The order is the point: the builder is also the reviewer.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence carries no benchmark noun.** A workshop manager asks
*"what was our shortest turnaround on a lathe recalibration last quarter?"* The
run reads the job ledger, groups by machine, adds the hours up and answers with a
figure. The figure is real, it is measured, it cites the step that produced it
and the gate certifies it. **It is a total where a minimum was asked for**, and
nothing in the sentence "the shortest turnaround was 47.5 hours" says which of
the two it is.

That is not a grounding failure and it is not a coverage failure either: the run
touched the right file, the right machine and the right quarter, so every
existing check passes. The only thing that went wrong is the OPERATION, and the
operation is the one thing the harness had written down and never compared.

The workflow is not exotic. *Lowest, highest, average, per-unit, change since,
share of* — an operator word is in most questions a working analyst asks, and the
bug is filed the first time one of them is checked by hand.

### 2. What does this still REFUSE?

This is a new check in the relaxation direction — a slot moving from
"UNCHECKED, always" to "sometimes checkable" — so the question is what it still
declines to claim.

* **It refuses to read the answer text.** `F:8666.42` does not say whether it is
  a minimum or a total, and no lexicon over the prose recovers that. A check
  that tried would be guessing, and it would guess on every correct answer too.
* **It refuses to fire on absence.** A contract asking for `min` against a run
  whose operations name no aggregation at all is **UNCHECKED**, never violated.
  A minimum computed by `sorted(rows)[0]` names no operation, and a check that
  read that silence as a violation would cry wolf on correct work — the failure
  mode this module is under standing orders not to have.
* **It refuses to decide the near-misses.** `min` against a run that evidences
  `min` *and* `sum` is SATISFIED: summing on the way to a minimum is how a
  minimum of a derived quantity is computed, and calling that a violation would
  refuse the correct shape of the correct answer.
* **It refuses to call an unexaminable slot passed.** `UNCHECKED` stays
  first-class and is never folded into `satisfied`.
* **It refuses to BLOCK.** `check()` returns findings. A new status is a
  finding, never a refusal, and BUILDER-Z3 pinned that property with a paired
  filed-tuple measurement that this round re-runs rather than quotes.

### 3. Would this exist if the model were better?

**Yes, and this is the clearest case of the three so far.** The comparison is
between two records the HARNESS holds: a typed contract filed before any tool
ran, and the arguments the run actually passed. Neither is prose, so neither can
be asserted past. A better model chooses the right operation more often; it
cannot make its own choice auditable, because the audit is *did the thing you
did match the thing you committed to before you looked* — and only a harness that
wrote both down can ask it.

It is also the question a model is structurally worst at answering about itself:
2697's model summed, sorted, read the lowest row and believed it had answered a
question about the lowest fee. It was not confused. It was consistent with a
reading of the question it never wrote down.

---

## 1. THE ANSWER: AGGREGATION IS NOT CHECKABLE, AND THE LEAD IS WRONG FOR A STRUCTURAL REASON

The brief's lead was right that the answer text cannot settle it and right to
send me at the run's operations instead. I built that probe and measured it, and
it does not work — **not because of this corpus, but because of two properties
of what an operation set IS.**

**Corpus: 93 real (contract, run) pairs** — 13 from the recorded benchmark
artifacts in `backend/scripts/benchmarks/dabstep_*_run.json`, 80 from the run
corpus in the store (87 runs / 1,304 nodes, 324 `tool_call` nodes carrying
`tool` and `inputs`). Each pair is a contract extracted by
`app/engines/objective.parse` against the run's own objective, and the run's
terms rebuilt exactly the way `agent_loop._run_terms` builds them.

```
pairs                                              93
runs whose terms evidence ANY aggregation          37  (40%)
pairs whose CONTRACT carries an aggregation        72  (77%)
  of those:  contracted operation is evidenced     21
             no operation evidenced at all         41
             ONLY A DIFFERENT operation evidenced  10   <- the firing case
  TRUE disagreements among those 10                 0
  CORRECT runs the rule would have called wrong    10
```

Given the structured arguments as well — everything the harness recorded, not
only what `_run_terms` passes on — the firing case grows to 15 and the true
disagreements stay at **0**.

### THE TWO REASONS, NEITHER OF THEM A PROPERTY OF THIS CORPUS

**1. Selection is not a named operation.** *"which unit has the longest AVERAGE
loss"* contracts to `max`. The run computes the average with a tool that names
it in its arguments, then reads the top row of a sorted table. The mean is in
the record; the maximum is in nobody's arguments. **All ten false violations
were this shape.** `min` and `max` are the two aggregations a run performs by
LOOKING, so they are exactly the two that leave no trace — and they are also the
two the motivating failure is about.

**2. Aggregations compose, so the bag holds intermediates.** Two runs in the
corpus answer *"how many rows record a singer in the 'alto' voice_part"* with
`derive is_alto = (voice_part == 'alto')` then `aggregate {is_alto: sum}`. The
contract says `count`, the operations say `sum`, and the runs are correct. A
mean is a sum over a count; a share and a rate are the same; a difference is two
values subtracted. **The contract names the aggregation of the ANSWER and the
run records the aggregations of its STEPS**, and a bag of intermediates cannot
settle a claim about the final one.

The subset where composition cannot confound — `median` and `trend`, which no
incidental sum or count produces — occurred **0 times in 95 real questions**.
Building for it would be debt by the rule that outranks the three gates.

### WHAT IT *COULD* BE CHECKED AGAINST, NAMED SO THE NEXT ROUND DOES NOT RE-DERIVE IT

Arithmetic over the **cited observation**: *is this figure the minimum of that
column, or its total?* That is decidable, it needs no vocabulary and no model,
and it survives both confounds because it asks about the ANSWER'S value rather
than about the operation bag. It needs a declared `(slot, ref, value)` binding —
`finish_with_claims`, which is built, env-gated and **OFF** — and it belongs
wherever that lands, **not in `objective.py`, which deliberately reads nothing.**

---

## 2. THE FREQUENCY, RE-MEASURED — AND ONE CLAIM RETRACTED

`app/engines/objective.parse`, working tree, `backend/.venv`. Provider confirmed
**after** a real call: `is_mock: False, provider: openrouter,
model: openai/gpt-oss-120b`. 95/95 parsed. Store before and after: **87 runs /
1,304 nodes**, checked not assumed.

| corpus | n | `aggregation` != none |
|---|---|---|
| A — `_dab/all.jsonl`, fresh sample, **seed 23** (X1 used 11) | 60 | **48.3%** |
| B — the workspace tasks in `scripts/benchmarks/harness_eval.py` | 8 | 87.5% |
| C — the 13 recorded run artifacts | 13 | 46.2% |
| D — distinct objectives of the runs in the store corpus | 14 | 64.3% |
| **all four** | **95** | **53.7%** |

X1 measured 52.5% on corpus A and warned the figure was *"probably an
under-estimate"*. **A fresh 60-question sample at a different seed gives 48.3%.
The warning does not survive re-measurement**; treat the slot as filled on
roughly half of real questions and nothing sharper.

### THE CLAIM THAT DOES NOT REPRODUCE

`BUILD_FINISH`, `ROADMAP` and `BUILD_WIRED` §7 all state that on the artifact
that opened this wave **the contract says `minimum` and the run reported a
total.** Re-extracted at HEAD `dd704da`, six times, against the live provider:

```
aggregation: none   none   none   none   none   none     (6/6)
answer_type: category      subjects: ('<the spelled-out subject>',)
```

**The contract records no aggregation at all**, stably. The extractor is not
wrong to: the question asks *which* option to choose, so the answer's
aggregation is `none` and the "lowest" is a **selection criterion**, which this
type has no slot for. So the check the last three ledgers asked for **could not
have fired on that artifact even if it existed**, and the root cause named there
is not the root cause. That is the strongest available evidence for building
proportionately, and it is why this round ships a measurement and a comment
rather than a check.

*(Standing Order 3 in action: the figure was quoted from a peer through three
ledgers. It took one re-run to fall over.)*

### WHAT THE EXISTING CHECK ACTUALLY SAYS ON THAT ARTIFACT

Run at HEAD with the run's own terms, for the record:

```
unchecked  answer_type        satisfied  output_format      satisfied  filter:store
violated   subject:<spelled-out name>   -- the run used the ABBREVIATION throughout
violated   filter:month                 -- the run filtered by a day-of-year range
violated   filter:transaction_type      -- the run filtered by the boolean column
unchecked  aggregation                  -- recorded as 'none'
```

**Three violations, and all three are false.** Every one is a synonym or a
spelling gap, not a missing restriction. The coverage half is where this
artifact's real defect lives, and it is over-reporting, not under-reporting.

---

## 3. `_DISTINCTIVE_CHARS` — THE TRADE, WITH NUMBERS ON BOTH SIDES

### SIDE A — what a floor of 4 cannot reach

**829 distinct column names** from every dataset the agent was *given* (the
`data/` directories of the workspace projects, plus the benchmark inputs;
machine-generated placeholder headers removed).

```
shorter than 4 characters    27 of 829   3.3%
shorter than 3 characters     6 of 829   0.7%
```

So the exposure is real and it is small. Moving the floor 4 -> 3 covers 3.3% of
real column names that the fallback cannot otherwise reach; 3 -> 2 covers a
further 0.7%.

### SIDE B — what a floor of 3 lets in

**41 distinct three-character words** across the 450-question corpus. Ranked by
the share of questions containing them:

```
the 96%   for 54%   fee 47%   pay 24%   and 20%   are 18%
eur 17%   aci 16%   ids 14%   mcc 11%   one 7%    use 6%
```

**Document frequency does not separate a name from a function word** — `fee`
(47%) sits between `for` (54%) and `pay` (24%). And because `_covered` matches
on a SUBSTRING of the normalised key, a bare three-letter word matches an
enormous share of real run-term bags:

```
set  74 of 93 bags     for 46     are 39     and 26     the 8     per 6
```

One subject phrase containing `for` or `set` would be carried, in half to
four-fifths of runs, by a word that means nothing — **a check that cannot fail**,
which is the defect this module already deleted once from `_DIRECTION`
(`with`, `against` and `per` were removed for exactly this).

### THE DECIDING NUMBER — AND THE TWO CASES THE FLOOR WAS BLAMED FOR

109 subject checks, built from real contracts against the runs that answered
them:

```
floor 4:  52 of 109 violated
floor 3:  51 of 109 violated     one recovery, and the word that did it is a real column name
floor 2:  51 of 109 violated     no further recovery
subjects a three-character FUNCTION word alone would have carried:  0 of 109
```

**One recovery in 109 is 0.9%, against a measured noise floor of three tasks in
ten.** And both cases the last two ledgers blamed on this constant are
unaffected by the floor **at 4, at 3 and at 2**, measured on the artifact itself:

* the abbreviation case is not a short-word case. The subject is spelled out in
  the question and abbreviated in the data; every word of the phrase is nine
  characters or longer, so there is no short word to admit. `_covered` confirms
  the abbreviation **is** in the run's terms and `_phrase_covered` returns
  `False` at every floor. **An abbreviation is a synonym problem, and no floor
  reaches it.**
* the other blamed a contract field the extractor no longer produces: today's
  contract carries `store` / `month` / `transaction_type` where the ledger
  recorded `merchant` / `month` and the three-letter field. The diagnostic is
  `False` at floor 2 as well.

So *"a veto would have refused a correct answer for a three-letter column
name"* — repeated in three ledgers — **is not reproducible at HEAD.** The floor
was blamed for a defect it does not cause.

### THE CHOICE: 4, AND THE BIGGER TERM NAMED

**Kept at 4.** 0.9% recovery, zero measured false carries but a named exposure
of six function words that match most real run-term bags, and neither motivating
case fixed. The measurement is written into the constant's comment so the next
builder inherits the numbers instead of the intuition.

**The lever that actually matters is 14x larger and is one line in a file this
round could not touch.** `agent_loop._run_terms` keeps only `str` / `int` /
`float` argument values, so every structured argument is discarded before the
check sees it — and structured arguments are where `transform_data` puts the
column it grouped by, the field it filtered on **and the aggregation it applied**
(the store's 77 `transform_data` calls carry `mean` 15x, `count` 10x, `sum` 6x,
`max` 4x, `min` 3x inside arguments that never arrive). Same 109 checks, same
contracts, terms rebuilt with structured arguments flattened:

```
                        subjects violated     constraint fields violated
scalar only (today)       52 / 109  (48%)         31 / 58  (53%)
all arguments             45 / 109  (41%)         24 / 58  (41%)
```

**Fourteen false violations removed by passing on what the harness already
recorded.** `_DISTINCTIVE_CHARS` removes one. Anybody reaching for the floor
again should take this first.

---

## 4. WHAT SHIPPED

`app/engines/objective.py` — no behaviour change to any status, no new field, no
schema change.

1. **`_check_aggregation`**, split out of `check`, reporting **two
   distinguishable kinds of UNCHECKED**: *the question fixed no aggregation* and
   *one was fixed and nothing here can verify it*. They printed the same status
   and the same sentence shape before, and they are not the same fact — at 53.7%
   / 46.3% they are roughly half the traffic each, so folding them together
   halves every rate anybody computes off this slot. `UNCHECKED` stays
   first-class and is never folded into `satisfied`.
2. **The measured negative result, written into the `AGGREGATIONS` comment** —
   the route, the corpus, the two structural confounds, the zero, and where a
   decidable version would have to live. *The comment is the specification*, and
   the specification was half-written: it said the answer text could not settle
   it and said nothing about the run's operations, which is why three rounds in
   a row reached for them.
3. **The `_DISTINCTIVE_CHARS` measurement, written into the constant** — both
   sides, the one recovery, the six function words, and the bigger term.

`tests/test_the_aggregation_slot_stays_unchecked.py` — 14 tests, 7 behaviours,
each asserted in both domains.

### WHAT WAS DELIBERATELY NOT BUILT

* **No aggregation check.** Measured: 0 true disagreements, 10 false ones.
* **No `run_ops` parameter.** A new argument to `check()` that only
  `agent_loop.py` could fill, in a round where `agent_loop.py` is read-only, is
  a slot nothing fills — the exact debt `choices` was deleted for.
* **No lowering of the floor.** 0.9%.

---

## 5. PROOF NOTHING VETOES

Three independent proofs, executed rather than quoted.

**a. Exhaustive, in the new suite.** Every member of `AGGREGATIONS` x four
answers x three run-term shapes, in both domains: the `aggregation` slot is
`UNCHECKED` every time, is never `SATISFIED` or `VIOLATED`, and never appears in
`violations()`. `test_changing_only_the_aggregation_changes_only_the_aggregation_row`
holds the other half — varying the aggregation across the whole enum leaves
every OTHER slot's verdict byte-identical, so no shape or coverage check can be
steered by it.

**b. Double-judge over the real corpus.** `objective.py` at HEAD `dd704da`,
loaded from a **detached worktree** by `importlib.spec_from_file_location` into
the same process, judged beside the working tree on the same 93 (contract, run)
pairs:

```
paired slot judgements                                550
differences in  slot                                    0
differences in  status                                  0
differences in  violations()                            0
differences in  detail                                 93   (all of them the aggregation row)
detail differences outside the aggregation slot         0
```

**c. The filed tuple, unchanged, from the round that pinned it.**
`test_the_objective_reaches_a_reader.py` — including
`test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`, which drives
the same scripted run twice and compares answer · stopped_reason ·
stopped_detail · run_status · completed · gate · evidence_count · step count —
**passes unchanged.**

And structurally, verified by hash against HEAD: `OBJECTIVE_SCHEMA` identical,
`SYSTEM` identical, `AGGREGATIONS` identical, `_DISTINCTIVE_CHARS` 4 -> 4. No
property reaches the per-turn wire schema, so the preamble delta is 0 for the
same reason it was 0 when the module landed.

---

## 6. GATE 1 AND GATE 2

**Gate 1.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` —
**7 passed.** Nothing added to `objective.py` names a dataset, a task, a column
or an expected answer; the two blamed words are referred to by their SHAPE (*"an
abbreviation"*, *"a field the contract no longer extracts"*) so the comment
survives the scan and still says the true thing.

**Gate 2 — two domains sharing no vocabulary**, and neither is in the
twenty-six excluded pairs:

* **a lighthouse watch roster** — `lamp_id`, `keeper`, `watch_hours`,
  `visibility`, `beam_rotations`
* **a taxidermy studio ledger** — `mount_id`, `preparator`, `bench_days`,
  `preservative`, `species`

No shared noun, no shared column name. Both confounds are rebuilt in each: a run
that averages and then selects, and a run that counts by summing a boolean. All
7 behaviours run in both, 14 tests, green.

### TEST STATE

Per-suite, in the working tree, at the commit this ledger describes:

```
tests/test_the_aggregation_slot_stays_unchecked.py          14 passed   (new)
tests/test_the_objective_contract.py                        36 passed
tests/test_no_benchmark_vocabulary_reaches_the_model.py      7 passed
test_the_objective_reaches_a_reader + test_the_objective_contract +
test_a_declared_binding_is_not_a_verified_one + test_reachability +
test_agent_loop_wiring + test_finish_gate                  190 passed
```

**No whole-repo count is claimed** — the shared tree holds another builder's
edits and a repo-wide number would be measuring them. The three known
pre-existing reds reproduce exactly and none is this round's:
`test_prompt_compression::test_every_schema_property_survives_compression` and
two in `test_integration_wiring.py`.

---

## 7. WHAT REMAINS UNCHECKABLE, RANKED

1. **The aggregation itself.** Not from the answer text, not from the operation
   bag. The decidable version is arithmetic over the **cited observation** and
   it needs `finish_with_claims`, which is **OFF** at 9,244 with a 94-token
   charge it cannot pay. Nothing moves here until somebody holds the binding
   validity rate that switch exists to collect.
2. **The selection criterion has no slot.** *"which option, at the lowest
   cost"* fixes `category` as the answer and `none` as the aggregation, and the
   word "lowest" is recorded nowhere. **This — not an aggregation mismatch — is
   what the artifact that opened the wave actually needed**, and it is a new
   slot, so it gets measured before it is built, the way `choices` was.
3. **Synonyms and abbreviations.** Three of three violations on that artifact
   are spelling gaps. This is the coverage half over-reporting, it is the reason
   nothing may be wired to a veto, and it is bigger than every other item here.
4. **`agent_loop._run_terms` discards structured arguments** — 14 false
   violations across 109 + 58 checks, one line, in a file this round could not
   open.
5. **Whether a constraint was applied correctly.** Unchanged: coverage sees that
   the run touched the field, never that it filtered to the right value. That
   needs the rows, and this module reads nothing, on purpose.
