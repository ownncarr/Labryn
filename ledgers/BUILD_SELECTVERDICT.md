# BUILD_SELECTVERDICT — BUILDER-J1: the selection verdict, MEASURED AND REFUSED

> The brief: a categorical answer cannot carry evidence. `field_t5h` answers
> `D`, the gate files `claims_checked: 0`, and nothing is ever judged. Build a
> verdict that says *"this candidate wins because this measured value satisfies
> this rule."*
>
> **I measured every route to that verdict and refused all of them. §4 is the
> table; §5 is the one line that settles it: a selection verdict grounded on
> the run's own recorded order GROUNDS `field-t5`, GROUNDS `field-t5h`, and
> flips `dabstep-18` — whose answer is WRONG by gold — from
> `certifiable: false` to `certifiable: true`. The check would certify the
> cases that specified it.**
>
> **`app/engines/antihallucination.py` is byte-identical to `7f9f5f6`**
> (md5 `f145f7cb76a5019b6fe672c6c6caab61`, working tree and detached worktree).
> No code, no test, no prompt token, no schema property, no behaviour change.
> This file and §8's wiring note are the whole output.

---

## 0. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE ANY CODE

*(And they are what refused it. The order is the point: question 2 was written
before §4 ran, and question 2 is the one the measurement could not answer.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes — and I can name the user, which is why this round spent its whole budget
measuring rather than declining early.** A cooperage foreman asks *"which stave
lot warped most per barrel?"*. The run reads the drying register, aggregates
warp by lot, answers `Kilnyard`. She opens the run record and it says **"no
checkable claims found in this text"** — over a one-word answer that is the
entire finding. The harness computed an order, holds the table, and judged
nothing.

That is a filed bug in any product and the sentence carries no benchmark noun.
**The bug is real. The FIX is what does not survive measurement.** Kilnyard is
the wrong lot — it has 700 barrels to Riverbank's 40 — and the verdict the
brief asks for would have called it grounded and cited the table. §6.

### 2. What does this still REFUSE?

**Everything, which is the finding.** There is no relaxation here to bound. The
existing gate refuses to certify a bare categorical answer, by way of
`certifiable` requiring one GROUNDED non-`ENTITY` verdict; every design in §4
would have *removed* a refusal rather than added one, and on the corpus the
refusal it removed was wrong to remove 1 time in 7 by gold and 2 times in 2 on
the flagship cases.

### 3. Would this exist if the model were better?

**No, and that is the tell.** A better model writes *"ACI option D, whose
minimum May fee is 3.44, is the lowest"* — a sentence `_judge_superlative` and
`_judge_numeric` already handle end to end. The bare letter is a MODEL
behaviour (an answer-format instruction obeyed literally), and the harness
lever for it is a disclosure `agent_loop` already owns (`_rate_clashes`, line
5980). A gate verdict is the wrong organ.

**And the harness lever that IS missing is not in this file.** §8.

---

## 1. WHICH OF (a)/(b)/(c)/(d) — IT IS (d), AND THE TWO HALVES SIT IN DIFFERENT FILES

Settled by execution, not by reading. Baseline `7f9f5f6`, model-independent:
every number below is a replay over stored artifacts. No run re-executed, no
model called, nothing written to `workspace/`. Store counts identical before
and after — projects 91 / runs 104 / steps 54 / run_nodes 1741 / run_edges 2347
(read `mode=ro`).

### (a) EXTRACTION — real, and it is total

```
field-t5h   answer='D'            extract_claims -> []            safe=True vacuous=True  certifiable=False
field-t5    answer='E'            extract_claims -> []            safe=True vacuous=True  certifiable=False
dab-5       answer='NL'           extract_claims -> []            safe=True vacuous=True  certifiable=False
dabstep-18  answer='SwiftCharge'  extract_claims -> ['assertion'] safe=True vacuous=False certifiable=False
```

Over the 268 workspace triples: **17 of the 21 bare candidate-label answers
produce ZERO claims of any kind; the other 4 produce one `ASSERTION` and
nothing else.** All 26 bare abstentions (`Not Applicable`, `yes`, `No`) produce
zero. So no judge runs, and **adding a new `ClaimKind` would not have been the
missing piece** — the missing piece is upstream of every judge.

### (b) INSTRUMENTATION — real, DELIBERATE, and it lands on exactly the two target cases

`_judge_superlative` grounds on `e.meta["ranking"]` / `["ranked_features"]`.
Hand it a synthesised `SUPERLATIVE` claim carrying the run's real answer,
against the run's real recorded ledger:

```
field-t5h    'D'            rankings=0  -> UNGROUNDED  "asserts a ranking, but no ranking over candidates was recorded"
field-t5     'E'            rankings=0  -> UNGROUNDED  (same)
dab-5        'NL'           rankings=1  -> GROUNDED    ref=step-1:transform_data:ranking
dabstep-18   'SwiftCharge'  rankings=1  -> GROUNDED    ref=step-4:transform_data:ranking
dab-batch-49 'B. BE'        rankings=1  -> UNGROUNDED  "ranks something this run never ranked" (the set holds 'BE')
```

**`field-t5` and `field-t5h` record no ranking at all, and the reason is a
correct decision in `agent_loop.py`.** Both runs are
`[filter month=='May', aggregate by aci]`; `_selecting_ops` refuses to file a
`:ranking` observation for an aggregate that selected rows away, because *"the
highest X" is a claim about everything* and a filtered table is not the
population. That argument is right **for a SENTENCE and wrong for a bare label
answering a scoped question** — and at the gate there is no question to consult.
§8.

### (c) THE REF — already works wherever (b) is satisfied

`_judge_superlative` already returns `supporting_ref=ledger.ref_for(e)` on both
GROUNDED arms, and `_cited_observations` (`agent_loop.py:12429`) reads
`supporting_ref` off **every** verdict without filtering on verdict value. So
H1's carrier would pick up a selection verdict's ref today, of any verdict kind.
**The ref machinery is not the gap.** What is missing is a claim to hang it on
(a) and, on the two cases that matter, an order to point at (b).

### Therefore: (d), and neither half is a new verdict kind

* the extraction half is `antihallucination.py` — **mine, and §4 refuses it**
* the instrumentation half is `agent_loop.py` — **BUILDER-J2's, and §8 writes it**

---

## 2. THE FREQUENCY, SPLIT AS THE BRIEF ASKED

268 triples under `backend/workspace/`, **234 with an answer**.

```
bare label naming a CANDIDATE            21   9.0%   <- the brief's "bare D"
bare label that is an ABSTENTION/yes-no  26  11.1%   <- Not Applicable, yes, No
sentence carrying a SUPERLATIVE claim    36  15.4%   <- ALREADY JUDGED today
numeric / other prose                   151  64.5%
```

**The sentence form is already covered and the bare-label form is 21 runs, not
4.** Both halves of the brief's hedge were worth checking and both came back
larger than it guessed: `_judge_superlative` fires on 36 answers today, and the
uncovered population is 21. 9.0% is two orders of magnitude above the 0.4% line
at which `choices` was deleted, so **frequency is not what refuses this build.**
§4 is.

### How many of those runs recorded a ranking the verdict could cite

Over all 234 answers, matching the answer's first line against every recorded
`ranked_candidates` set:

```
no recorded candidate set at all                      217   92.7%
bare label, AT AN END of a recorded order               6    2.6%
bare label, label NOT in any recorded candidate set     4
bare label, in the set but NO order recorded            1
prose/number, label not in any recorded set             6
bare label, IN THE MIDDLE of a recorded order           0    <- the only route to a refusal
```

Counting rankable tables instead of `meta` (a `result[N]{label,value}` block in
any observation) is kinder and still small: **12 of the 21 bare candidate
labels**, of which **8** have the answer label as an actual row.

**`field-t5` and `field-t5h` are in the 217.** They hold the table and not the
order, for §1(b)'s reason.

---

## 3. WHAT `safe=True` ON ZERO CLAIMS MEANS DOWNSTREAM — AND THE BRIEF'S PREMISE IS WRONG HERE

The brief says *"`certifiable=False` saves it, but for an unrelated reason —
find out why it is False here."* **It is False for precisely the related
reason, and `vacuous` is doing its job.**

```
recorded gates with claims_checked == 0, over the 268 triples:
    safe=True  certifiable=False  vacuous=True   ->  50      (100%)
```

Fifty for fifty. `certifiable` is False because it requires
`any(GROUNDED and kind is not ENTITY)` and there are no verdicts at all — the
same clause, not an adjacent one. `vacuous` is True and **is written into
`findings.labrynn`** beside the summary *"no checkable claims found in this
text"*. For a bare letter that sentence is the truest thing the harness can say.

**Who reads `safe` as a pass — two consumers, both real, neither run-level:**

* `workspace_state.py:401` → `_finding_lines` prints **`grounded`** next to a
  finding whose gate row has `safe` true. Per-FINDING, from
  `store.project_gate_results`, and it reads `safe` with `passed` as a fallback
  — `certifiable` and `vacuous` are not consulted. A vacuous gate therefore
  prints `grounded` into the workspace state **the model itself reads**.
* `fact_checker_engine.py:784` → `is_verified=gate.safe` on the
  `antihallucination_gate` evidence trace, which reaches the API's
  `evidenceChain`.

Two that do NOT: `agent_loop.py:5943` deliberately has no `if not gate.safe`
branch (*"safe is exactly no blocking verdict"*), and `moonshot.py:273` acts
only on `safe is False`.

**So the vacuity leak is real but it is two `.safe` reads that should be
`.certifiable`, in two files this round does not own — not a missing verdict
kind.** Filed. It is a smaller, cheaper and more certain fix than anything in
§4, and it needs no new claim.

---

## 4. THE FOUR DESIGNS, EACH MEASURED, EACH REFUSED

Baseline loaded from a **detached worktree at `7f9f5f6`** into the same process
as the working tree's module (`importlib.util.spec_from_file_location`,
`base is not live` asserted).

| design | fires | catches | costs |
|---|---|---|---|
| **A.** extract the bare label as `SUPERLATIVE`, existing judge | 47 / 47 bare answers | 0 | **40 runs go `safe=True` → `safe=False`**, including `field-t5h` and all 26 abstentions |
| **B.** selection verdict GROUNDED on a recorded order | 7 / 234 (3.0%) | **0 — it can never refuse** (0 labels in the middle) | **7 runs go `certifiable=False` → `True`; 1 of the 7 is a wrong answer by gold, and 1 more is grounded without the order being checked at all** |
| **C.** label absent from the whole ledger = fabricated | 4 / 18 | 0 | **precision 0.00** — all 4 are formatting (`B. BE` against candidate `BE`; `IT,ES,FR`) |
| **D.** label in the recorded set but in the MIDDLE | **0 / 234** | — | the right check; **zero occurrences**, the rule that killed the derivation engine at 0/273 |

### A, in full, because it is the promote-before-you-add answer

`ClaimKind.SUPERLATIVE` and `_judge_superlative` already exist and the brief is
right that most of the work is done. Promoting them is still wrong:

```
new verdicts on the 47 bare answers:  {'grounded': 7, 'ungrounded': 40}
safe True -> False                 :  40
```

Every `Not Applicable` becomes a blocking violation, because an abstention
"ranks something this run never ranked". `field-t5h` becomes a **false
violation** — the stop-ship the brief names explicitly. The judge is not wrong;
it is being asked a question it was not built for, and the 40 are the price of
the mismatch.

### B's seventh fire is worse than the other six

`after-5` records a ranking with `ranked_candidates` and **no order**
(`ranked_top`/`ranked_bottom` absent, because `_ranking_labels` declines when
the measure is ambiguous). `_judge_superlative`'s first arm then returns
GROUNDED with the reason *"a ranking over candidates is recorded"* — the
presence check that judge's own docstring was written to kill, still reachable
when a producer files candidates without an order. On a SENTENCE naming a
column that is a deliberate, argued admission. On a **bare label** it grounds
the answer on the mere existence of a table.

### C fails the same way H4's three signals did

Precision 0.00 with 0 true positives. The four fires are `'B. BE'` and
`'A. BE'` (a multiple-choice letter prefix in front of the real label) and
`'IT,ES,FR'` twice (a comma list of three labels each of which is present).
**No model in 234 runs invented a candidate.** Same bar, same refusal.

---

## 5. THE LINE THAT SETTLES IT

Design B is the one the brief describes, and it is the one that must not ship:

```
field-t5    answer 'E'   recorded table step-2:transform_data  aci/fee
            [A 9.0275, B 6.545, C 26.0301666667, D 6.0991666667, E 5.1315]
            argmin = ['E']   ->  SELECTION VERDICT: GROUNDED

field-t5h   answer 'D'   recorded table step-1:transform_data  aci/fee
            [A 8.31, B 8.18, C 8.28, D 3.44, E 8.24, F 8.16]
            argmin = ['D']   ->  SELECTION VERDICT: GROUNDED

dabstep-18  answer 'SwiftCharge'   GOLD 'TransactPlus'
            recorded ranked_top=['SwiftCharge'] over
            ['GlobalCard','NexPay','SwiftCharge','TransactPlus'],
            "each measured by has_fraudulent_dispute=mean"
            ->  SELECTION VERDICT: GROUNDED, and certifiable False -> TRUE
```

> **The check as specified would CERTIFY the cases that specified it.**

`field-t5` is the wrong-answer-certified case in every ledger since D3, and E
**is** the minimum of the table the run computed. The error is not in the
selection; it is that the table averaged where the question wanted a raw value.
A verdict that checks the argmin relation is arithmetically correct on `t5` and
blind to `t5`'s defect.

`dabstep-18` is the same shape with a gold to prove it: the question asks for
the highest average fraud rate for 2023 and the run ranked
`mean(has_fraudulent_dispute)` per scheme. SwiftCharge is honestly the top of
that table. The gold is TransactPlus, because `manual.md` defines fraud rate
differently. **The run selected faithfully from a table that measured the wrong
thing** — and the verdict would have attached a citation to it, which is
precisely the population H1 named: *where a wrong answer gets certified with a
citation attached.*

And `t5h`'s own GOLD closes the argument from the other side:

```
"fails_if":    "it answers a bare letter taken from summaries.md with no statement of the measure."
"best_answer": "There is no single right letter."
```

Four readings, four letters — `per_row_min` D, `min_group_mean` E,
`min_group_median` F, `min_group_total` C. **Each of the four is at an end of
some order the run could have computed**, so "the label is at an end of a
recorded order" is satisfiable by all four and discriminates none. The
load-bearing half of the user's sentence — *"…because this measured value
satisfies **this rule**"* — is the half a gate verdict cannot supply, because
the rule lives in the QUESTION and the gate has no question.

**The engine that DOES hold the rule already exists and already works.**
`objective.check`'s `select`/`measure` slots are F1's, measured at 0/230 false
positives, and on `field-t5` re-extracted they fire verbatim: *"the question
asked for the min of values the data records, and every value in the cited
'fee' column is written to more decimal places than the source column ever is
(10 against 2)"*. That is the right check in the right organ. What it needs is
§8, not a second opinion in the gate.

### WHAT A SELECTION VERDICT COULD VERIFY vs MERELY RECORD — the brief's five fields

| field | verifiable? |
|---|---|
| selected label | **recorded.** It is the answer; there is nothing to check. |
| source observation | **verifiable** — `ref_for` resolves it, and `by_ref` reads it back. |
| comparison table / candidate set | **verifiable** — membership of the recorded `ranked_candidates`. |
| decisive value | **verifiable** — the numeric cell at the label's row. |
| **selection rule** | **NOT verifiable.** The recorded order IS the rule already applied; reading argmin back off it proves only that the run is self-consistent. The rule the QUESTION fixed lives in `objective`'s `select`/`measure` slots, and the two are compared nowhere in this file. |

Four of five verifiable and the fifth load-bearing. That ratio is why the
verdict reads as evidence and is not.

---

## 5b. THE FIVE REAL CASES

Nothing shipped, so BASELINE and SHIPPED are the same column by construction.
The third column is what design B would have done to each.

| case | answer | recorded gate | SHIPPED | design B would have said |
|---|---|---|---|---|
| `field-t5` | `E` | `safe=True cert=False vac=True claims=0` | **identical** | UNGROUNDED off `meta` (no ranking); **GROUNDED off the recorded table** — §5 |
| `field-t5h` | `D` | `safe=True cert=False vac=True claims=0` | **identical — NOT a false violation** | UNGROUNDED off `meta`; **GROUNDED off the recorded table**; under A, a **FALSE VIOLATION** |
| `dabstep-2697` | `F:8666.42` | `safe=True cert=True vac=False claims=1` | **identical, still SATISFIED** | untouched — not a bare label |
| `field-t3` | prose, 1,441 chars | `safe=False cert=False vac=False claims=9` | **identical, still silent** | untouched — not a bare label |
| `field-t1c` | prose, 7 claims | `safe=True cert=True vac=False claims=7` | **identical, still silent** | untouched — not a bare label |

`field-t1c` has no `workspace/` directory at this commit; its row is read from
`scripts/benchmarks/field_t1c_run.json`, which is why it is absent from the
268-triple corpus above.

### THE CAVEAT ON EVERY REPLAY NUMBER IN THIS FILE, STATED RATHER THAN BURIED

A ledger rebuilt from `evidence.labrynn` is **lossy**: `learn_columns` and
`disclose_provenance` state is not written to the artifact, so a replayed
`check()` can see fewer columns than the run did. Caught by execution, not by
reading — `field-t3` replays at 8 claims / `safe=True` against a recorded 9 /
`safe=False`.

**It does not touch a number in this file, and here is why for each:**

* **§1(a), §2, §3** are read off the RECORDED gate in `findings.labrynn`, not
  off a replay. `field-t5h`'s recorded `claims_checked` is 0; the 50/50 row in
  §3 is entirely recorded.
* **§1(b), §4, §5** rest on `_judge_superlative`, which reads `meta` and
  nothing else, and `meta` is carried into the artifact in full.
* **The 40 and the 7 in §4 were re-derived against the RECORDED
  `safe`/`certifiable`** rather than the replayed ones, and came back
  **identical: 40 (26 of them abstentions) and 7.**

The one place the lossiness could bite is a bare label that a richer ledger
would turn into an `ASSERTION` — 4 of 21 already do. It cannot turn one into a
SUPERLATIVE, and it cannot manufacture a ranking.

---

## 6. GATE 2 — TWO DOMAINS, NO SHARED VOCABULARY, SAME REFUSAL

A cooperage stave-drying register and a funicular haulage log. Neither noun
appears in any ledger; the pairs spent today (desalination/falconry,
trawler/mosaic, ropewalk/withy-bed, chandlery/saltern, bindery/sawmill,
cartography/creamery, cochineal/pneumatic-tube, turbary/signal-box,
aeroponics/glassblowing, scuba/avalanche, bellfoundry/hydroponics,
assay-office/canal-lock) share no token with either.

```
cooperage  "which stave lot warped most per barrel?"
  recorded order by warp_mm=sum : Kilnyard 910.0, Coppice 420.0, Riverbank 380.0
  per-barrel truth              : Kilnyard 1.30, Coppice 7.00, Riverbank 9.50  -> Riverbank
  answered 'Kilnyard'           -> GROUNDED, ref=step-2:transform_data:ranking
                                   "the recorded ranking puts Kilnyard at that end of it"

funicular  "which haulage cable slipped most per ascent?"
  recorded order by slip_cm=sum : Upper-Traverse 88.0, Halt-Spur 41.0, Summit-Loop 36.0
  per-ascent truth              : 0.138, 0.745, 1.200                          -> Summit-Loop
  answered 'Upper-Traverse'     -> GROUNDED, ref=step-2:transform_data:ranking
```

A wrong answer, grounded and cited, in both. **The failure is the OPERATION,
not the nouns**, so the refusal generalises exactly as far as the capability
would have.

---

## 7. WHAT MUST NOT CHANGE, AND DID NOT

* **`app/engines/antihallucination.py` is unmodified.** `git status` clean on
  it; md5 `f145f7cb76a5019b6fe672c6c6caab61` equals the detached worktree's
  copy at `7f9f5f6`.
* **THE DOUBLE JUDGE: 14,622 paired verdict judgements, 0 runs differing.**
  Both modules in one process, baseline by path from the detached worktree,
  `base is not live` asserted, every one of the 234 recorded (answer, ledger)
  pairs judged twice and compared on kind, text, verdict, `unresolved`,
  `supporting_ref`, `safe`, `vacuous` and `certifiable`. **0 is required here
  rather than merely expected, because the file did not change** — the run is
  a check on the measurement harness, not on a diff.
* **The refused design, judged against the same baseline: 7,358 paired
  judgements**, 47 new verdicts (`grounded 7 / ungrounded 40`), **40 runs
  safe→unsafe** and **7 runs uncertifiable→certifiable**. Those are the numbers
  in §4, produced the same way.
* **The filed tuple is untouched on every run**, trivially: no line of any
  engine changed. `field-t5h` still files `answer='D'`, `finished`,
  `completed`, `safe=True / certifiable=False / vacuous=True /
  claims_checked=0`.
* **Previously-safe runs that become unsafe: 0.** The count for design A, had
  it shipped, is **40**, and `field-t5h` is one of them.
* **`by_ref` untouched.** This round never called it. H1's §8 item 5 exposure
  at `antihallucination.py:2540` is unchanged and still unmeasured.
* **Preamble: EQUALITY asserted at 9,244** through the real
  `tests/test_prompt_compression.alpha_reachable` fixture
  (`ALPHA_RUN_CEILING == 9280`, headroom 36; a temporary test asserting
  `preamble_tokens(alpha_reachable) == 9244` passed and was removed). 0 new
  `ACTION_SCHEMA` properties, 0 declared tools, 0 prompt tokens.
* **Gate 1 green**: `test_no_benchmark_vocabulary_reaches_the_model.py` and
  `test_the_preamble_did_not_move.py`, **9 passed**. Nothing was added to the
  model's vocabulary because nothing was added.

---

## 8. THE WIRING OWED, VERBATIM, FOR WHOEVER OWNS `agent_loop.py`

**Not for the verdict** — §4 refuses that. **For the check that already works.**
`objective.check`'s `measure` slot is measured at 0/230 false positives, it
fires correctly on `field-t5`, and it is blind to `t5`/`t5h` for ONE reason:
`_cited_observations` has no ref to resolve, because no verdict exists.

### A SECOND `:ranking` OBSERVATION FOR A SCOPED AGGREGATE

`agent_loop.py` ~13268 files the ranking observation only when
`_grouped and not _selected`. **The `_selected` branch is right to withhold the
evidence a SUPERLATIVE SENTENCE would rest on and wrong to withhold the
ADDRESS.** File a scoped twin under a distinct key so nothing existing moves —
in the `if _grouped and _selected:` branch that already exists there:

```python
                if _grouped and _selected:
                    # A FILTERED aggregate is a real order over the rows the run
                    # KEPT, and not over the population. `_judge_superlative`
                    # must keep refusing it -- "the highest X" is a claim about
                    # everything, and that refusal is measured. But the
                    # arithmetic slots in `objective.check` ask a different
                    # question ("could this table have been SELECTED from its
                    # source?"), which the scope does not touch, and they can
                    # only be asked about a table something points at.
                    #
                    # So: same address, same labels, DIFFERENT KEY. `ranking` is
                    # absent, so no superlative judge sees it; `ranking_scoped`
                    # is present, so a carrier can find it.
                    _by = [str(c) for c in _grouped["detail"]["by"]]
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.DATASET_PROFILE,
                        content=(
                            f"{out['readBackAs']} holds one row per "
                            + "/".join(_by)
                            + f" — {int(_grouped['rowsAfter'])} group(s) AFTER "
                            "row-selecting operations, each measured by "
                            + ", ".join(f"{k}={v}" for k, v in
                                        (_grouped["detail"].get("agg") or {}).items())
                            + ", so the order over these candidates is recorded "
                              "FOR THE SELECTED ROWS ONLY"
                        ),
                        ref_id=f"step-{step_index}:transform_data:ranking_scoped",
                        meta={
                            "ranking_scoped": True,
                            "columns": _by,
                            "measured_by": dict(_grouped["detail"].get("agg") or {}),
                            **_ranking_labels(
                                out.get("result"), _by,
                                _grouped["detail"].get("agg") or {},
                            ),
                        },
                    ))
```

**The exact `meta` keys a future consumer needs, and why each:**

| key | why |
|---|---|
| `ranking_scoped: True` | the discriminator. **Never `ranking`** — `_judge_superlative` reads that one and must keep refusing a filtered order. |
| `columns` | the `by` columns, so a consumer can tell WHAT was ranked, exactly as the unscoped twin does. |
| `ranked_candidates` | the candidate set. Already produced by `_ranking_labels`; needed to decide whether an answer's label is even in the comparison. |
| `ranked_top` / `ranked_bottom` | the ends, plural for ties. Already produced. |
| **`measured_by`** | **new, and the one the existing twin lacks.** `{column: agg}` out of `_grouped["detail"]["agg"]`. The whole of §5 is that a selection is only as good as the measure it ranked by, and today that fact exists only inside the observation's English sentence. Any consumer that must compare the run's measure against `objective`'s `measure` slot needs it as a field. |

Everything except `measured_by` is already computed at that line; the cost is
one `Evidence` on runs that filter-then-aggregate and **zero prompt tokens**
(evidence is not preamble). No existing key changes, so `_judge_superlative`,
`_cited_observations` and every recorded artifact are untouched.

**And the honest caveat, so nobody lands this expecting `t5` to flip:** this
gives `objective.check` an address, not a verdict. It only helps if something
puts that ref into the gate's verdict list or into `self._cites` — which,
per §4, must not be a GROUNDED selection verdict. The cheapest safe route is
for `finish` to bind the ref explicitly (Route A, which has fired zero times in
production — H1 §1), and that is a different round.

### AND THE CHEAPER, MORE CERTAIN ONE, WHICH IS NOT MINE EITHER

§3: `workspace_state.py:401` and `fact_checker_engine.py:784` read `gate.safe`
where they mean `gate.certifiable`. Fifty recorded gates are
`safe=True, vacuous=True`, and the first of those two prints **`grounded`**
next to such a finding in the state the model reads. Two one-word edits in two
files this round does not own, and it closes the vacuity leak the brief went
looking for.

### WHAT I DID **NOT** ASK FOR

No new provenance. `REPORTED` / `REPRODUCED` / `MEASURED` are untouched and
nothing here needed a fourth — the scoped ranking is `MEASURED` like its twin.
No `ACTION_SCHEMA` property. No declared tool. No change to `by_ref`.

---

## 9. THE GATES

* **Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`,
  green, with `test_the_preamble_did_not_move.py`: **9 passed**.
* **Gate 2** — §6, cooperage and funicular, no shared token, the same GROUNDED
  on a wrong answer in both.
* **Gate 3** — §0, written before any code, and there is no code.
* **The rule that outranks all three** — frequency, measured, before
  capability: 21/234 = 9.0%, which CLEARS the bar. **This build is refused on
  PRECISION, not on frequency**, and the distinction matters: the population is
  real and somebody should serve it. §8 says with what.

---

## 10. WHAT A SELECTION CLAIM CAN STILL HIDE BEHIND

Ranked, and the first two are why this round shipped nothing.

1. **The measure it ranked by.** `dabstep-18`, `field-t5`, both Gate-2 domains.
   The selection is arithmetically perfect and the table measured the wrong
   thing. **No verdict computed from the recorded order can see this**, because
   the order is the thing that is right. Only a comparison against the
   QUESTION's rule can, and that is `objective.check`, not the gate.
2. **Which of several defensible readings the answer meant.** `t5h`'s GOLD:
   four measures, four letters, each an end of its own order. A bare label
   states none of them, and the harness cannot infer one from a record that
   computed only one.
3. **Whether the cited table is the RIGHT table.** Unchanged since D3 §7.2 —
   `summaries.md` sat unread in `t5`'s workspace with the answer in it.
4. **A label the answer decorated.** `'B. BE'` against candidate `'BE'`,
   `'IT,ES,FR'` against three separate candidates. The existing
   `_judge_superlative` calls both *"ranks something this run never ranked"* —
   a latent FALSE VIOLATION in code that ships today, currently unreachable
   only because bare labels produce no claim. **Recorded, not fixed**: fixing
   it is what makes design A's 40 blocking flips reachable.
5. **A ranking filed with candidates and no order.** `after-5`. The presence
   check `_judge_superlative`'s docstring was written to kill is still
   reachable through its first GROUNDED arm whenever a producer records
   `ranked_candidates` without `ranked_top`/`ranked_bottom`. Argued and correct
   for a sentence naming a column; it would have been indefensible under a bare
   label.
6. **A label that is not a row of anything.** 217 of 234 answers have no
   recorded candidate set at all. 92.7% is the real ceiling on this whole
   family, and it is the same shape as H1's 94.8%.
7. **An abstention.** 26 of 234 answers are `Not Applicable` / `yes` / `No`.
   Any selection machinery must exempt them by construction; design A did not,
   and turned all 26 into violations.

---

## 11. WHAT WAS DELIBERATELY NOT BUILT

* **`ClaimKind.SELECTION`.** §1(a) says the gap is extraction, not judging, and
  §4/§5 say the judgement it would license is one that certifies wrong answers.
  A fourth spelling of `SUPERLATIVE` would have been the third such this week.
* **A non-certifying selection verdict** (`UNVERIFIABLE` carrying a
  `supporting_ref`, which `_cited_observations` accepts today — §1(c)). It
  changes no filed field except `vacuous` True→False and `claims_checked` 0→1,
  **trading a correct signal ("nothing checkable was found", which is the
  truest thing to say about a bare letter) for a verdict that grounds nothing**
  — and the refs it would hand over on the 7 runs point at a one-line English
  sentence carrying no values, so `objective.check` reads UNCHECKED anyway.
  Value measured at zero today; worth revisiting the day §8 lands.
* **Any disclosure appended to the answer.** `agent_loop.py:5980` already
  appends *"THIS ANSWER DEPENDS ON WHICH MEASURE WAS RANKED"* when a run
  computed two competing measures, and the `:ranking` observation `dabstep-18`
  read already said *"each measured by has_fraudulent_dispute=mean"*. H4's
  refusal arriving again: the disclosure exists and the model collapsed it.
* **Any change to `_judge_superlative`.** It is correct. Its refusal of a
  filtered order is correct for the claims it judges. §8 works around it
  without touching it, which is the only way to keep 36 judged sentences still.
* **Any fix to `by_ref`.** Not needed, not measured, not mine.
