# BUILD_GATE — AGENT B, HARNESS ARCHITECT. Round 3, charter GATE.

Files owned: `app/engines/antihallucination.py`, the tests I create, this file.
Start commit `5bcb0b3` (`FIELD_09: the acceptance test fails 5 of 8`).

Brief: FIELD_09's middle layer. The run computed the demanded table, the gate
refused the answer that quoted it over three `ungrounded` claims, **none of
which is a figure**, and the retry the user holds dropped the figures to get
past it.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**GIRANDOLE** (`girandoles.csv`) and **QUERNSTONE** (`quernstones.csv`). Every
identifier `grep -riw`'d against `ledgers/`, `backend/tests/`,
`backend/scripts/` AND `backend/app/` before any test existed — **0 hits each**:

    girandoles.csv   girandole_id sconce_arm gilt_purity_pct prism_mass_kg
                     burnish_hours hung_on  Wexcombe Thrushel Pennard
    quernstones.csv  quernstone_id millrind grist_mass_kg peck_count
                     dressed_on  Wharram Tinglith Oastfield

REJECTED as already spent (non-zero): `alder` (8), `soak` (13), `grist` (2),
`quern` (1), `piling` (1).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, comments
included — reported at the end of this file.

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY CODE

**Q1. `full_population` has no producer anywhere in this repository —
`agent_loop.py:1657` says so in its own comment. So what did the universal
judge actually DO over the live corpus: is its GROUNDED arm dead, and if a
universal claim escaped, did it escape by being MEASURED or by being
QUALIFIED?**

PREDICTION: the arm is dead. **0 of the 12 recorded `universal` verdicts carry
a `supporting_ref`**, and all 5 non-ungrounded ones escaped through
`_qualified_before` (negated → withdrawn, or hedged → unverifiable), not
through evidence. If that holds, `_judge_universal` is not a judge over the
corpus — it is a 100% refusal arm with a qualifier bypass, and "the gate
adjudicated the wrong span" understates it: there was no adjudication to do.

**Q2. What is the blast radius of letting a qualifier that FOLLOWS the trigger
govern it, replayed over the 551 recorded verdicts?**

PREDICTION: **0 changes to any `numeric`, `relational` or `entity` verdict**
(none of those judges consults the qualifier at all), and **≤3 verdicts change
in total** across the corpus — the 1 recorded `temporal` ungrounded, and at
most 2 others. If the number is larger than 3 the change is not narrow and I
should not ship it as one.

**Q3. Does the retry path structurally drop the figures, or does the refusal
message teach the model to?** The refused draft is a persisted tool call with
its observation, so it is still in the conversation the next turn sees.

PREDICTION: **nothing in the path drops them.** The draft is still visible and
the figures are still in the step rows; the refusal offers exactly three exits
(MEASURE / DELETE / SAY SO), none of which is "keep the rest of the answer",
and it prints a visible revision countdown. So the drop is PROMPT-INDUCED. If
so the repair is a sentence in `agent_loop.py`'s refusal composer — NOT my file
— and it belongs in this ledger as a verbatim patch for the owning seat.

Scored at the end.

---

# WHAT A USER NOW RECEIVES

The exact answer bytes the gate refused live — `run-01369313`, step 9, 1,007
characters, recovered cold from
`%TEMP%\labrynn-field06-field09-a2\.labrynn\labrynn.db` — are re-gated at HEAD
with the `<<<LABRYNN_RESULT>>>` blocks stripped exactly as `agent_loop.py:1175`
strips them, against a ledger holding that run's own profile:

    prose chars: 604   SAFE = True   blocking = 0
      numeric    '12'      grounded    matches a recorded observation
      numeric    '6'       grounded    matches a recorded observation
      universal  'all'     grounded    WITHDRAWN -> cites the profile
      assertion  'No statistically significant association ...'  unverifiable
      relational 'Purity % by skep row'                          unverifiable
      temporal   'trends'  grounded    WITHDRAWN -> negated by 'cannot'

**The three claims that refused it are the three the brief names, and all three
now pass.** That answer carries the per-group table — Brandreth 95.75,
Marlhanger 92.675, Quillet 87.875, `n=4` each — and the caveat the model wrote
against its own result. It ships. The sentence that ends in a colon does not get
written, because the answer before it is no longer refused.

---

# RE-DERIVED, NOT ACCEPTED: WHICH CODE PATH PRODUCED THE THREE VERDICTS

Reproduced locally on a synthetic ledger carrying the run's own profile, then
confirmed against the live bytes. Named by file and line at the start commit
`5bcb0b3`, with the span each one scored:

| the span | claim | judge | line | why it refused |
|---|---|---|---|---|
| `...6 columns, >>>all<<< values present` | UNIVERSAL | `_judge_universal` | `4167-4175` | `ledger.population_is_complete()` False |
| `...05 for >>>all<<< tests)` | UNIVERSAL | `_judge_universal` | `4167-4175` | same, and `_QUANTIFIER_DISCOURSE_RE` did not match |
| `...temporal >>>trends<<< cannot be assessed` | TEMPORAL | `_judge_temporal` | `4216-4219` | `ledger.time_points()` 0, `_qualified_before` found nothing |

And the live record holds **more than three**. `run-01369313` refused FOUR
finishes, 11 `ungrounded` claims in total, and **not one of the 11 is a
figure** — `all` x5, `none of` x1, `trends`/`trend` x3, `most` x1, `all pairs`
x1. Read cold off the step rows:

    seq 6   5 claims   all / none of / all / trends / most
    seq 7   3 claims   all / all / trend
    seq 9   3 claims   all / all / trends      <- the one carrying the table

## THE UNIVERSAL JUDGE WAS NOT A JUDGE. GATE 3, Q1 — PREDICTION CORRECT.

`full_population` **has no producer anywhere in this repository.**
`agent_loop.py:1657` says so in its own routing map, in capitals: *"Nothing in
this harness produces `design=interventional` or `full_population`, so no
honest route exists."* So `population_is_complete()` is False on every run and
the GROUNDED arm at `antihallucination.py:4167` is unreachable.

MEASURED over all 134 recorded gate results in the live store
(`C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db`, opened `mode=ro`),
every `universal` verdict ever filed:

    universal verdicts        12
      ungrounded (blocking)    7   supporting_ref: None
      grounded                 4   supporting_ref: None  -- "negated by 'no'"
      unverifiable             1   supporting_ref: None  -- "hedged by 'hypothes'"
    carrying a supporting_ref  0 of 12

**0 of 12.** Every escape was a QUALIFIER escape; not one universal claim in
the recorded history of this harness was ever grounded by evidence. "The gate
adjudicated the wrong span" understates it — on this kind there was no
adjudication to do. It was a 100% refusal arm with a grammar bypass.

## THE NUMBER THAT DECIDED THE SCOPE

Same read, all 134 gate results, 551 verdicts, 86 of them `ungrounded`. Of
those 86, the ones whose scored span holds **no number, no comparison and no
superlative** — prose the gate had no figure to trace:

    ungrounded total                                   86
      prose-only (no number/comparison/superlative)    19   22.1%
        universal                                       7
        causal                                         11
        temporal                                        1

**8 of 86 — 9.3% — are the two kinds this seat was sent at.** That is a NARROW
repair, and it is why nothing structural was built. The 11 causal ones are not
mine and not this defect: "X produces Y" carries no digit and is still a
substantive claim about the data.

DECLARED MEASUREMENT ARTIFACT: the `superlative` kind cannot appear in that
column by construction — my filter excludes a span containing a superlative,
and a superlative claim's span IS the superlative. 16 ungrounded superlatives
are therefore uncounted there. One of them is in this very run (`'most'
critical next step`) and it is in **REFUSED TO CHANGE** below.

The corpus says narrow; the live run says decisive. **Both are true.** 9.3% of
the historical corpus, and 11 of 11 refusals on the acceptance run — because
the corpus is short answers and the acceptance ask produces the long, hedged,
self-citing prose this judge is worst at.

## Q3 OF THE BRIEF — IS A MEASURED-FACT RESTATEMENT TRACEABLE? YES, AND NOBODY ASKED.

`profile_dataset` reads the **whole file**: `rowCount` is every row and the
per-column `nullCount` is a count over every one of their values. The profile
that refused "all values present" recorded `nullCount 0` on all six columns of
all twelve rows. `add_profile` has carried `rowCount` in its meta since it was
written. **The producer already existed. No accessor ever asked it.**

So this is the fix the brief suspected might be the honest one, and it is not a
scope narrowing — it is a missing question.

---

# THE CHANGE — four edits, one file

**1. `censused_file_ref()` beside `population_is_complete()`.** The narrower
question that CAN be answered: is there a profile that enumerated every row of a
file? `population_is_complete()` is left alone and still returns False on every
run, which is correct rather than broken — a file is not a population, and the
day a producer records a true population census, that is where it is asked. No
new meta key and no producer change: a producer that must opt in is a producer
that will forget to.

**2. `_CENSUSED_QUANTIFIER_RE` + one branch in `_judge_universal`.** A
quantifier whose own span sits inside `all/every/each/none` + optional
determiner + optional numeral + a noun a PROFILE counted (`rows`, `records`,
`entries`, `observations`, `columns`, `fields`, `values`, `cells`) restates an
enumeration the harness performed. Verdict: **GROUNDED, `withdrawn=True`,
citing the profile.**

`withdrawn` is the answer to the brief's question and it is the one that already
existed. The arm proves the CLASS (every row was read) and not the SENTENCE —
*"all values are MISSING"* reaches it too, and certifying that off a profile
recording `nullCount 0` would be a lie with a citation on it. `withdrawn`
refuses nothing, blocks nothing, and declines to be the figure that certifies;
`GateResult.certifiable` already excludes withdrawn verdicts from the badge. The
profile is the traced figure. The sentence restating it is not.

It is anchored AT the quantifier, not scanned over the sentence, because the
question is what THIS quantifier ranges over. A noun the pattern does not list
costs nothing: the claim refuses exactly as it does today.

**3. `_qualified_after()`, consulted by `_judge_temporal` for NOUN triggers
only.** `_qualified_before` reads *"no trend can be inferred"* and cannot read
*"trends cannot be assessed"*. One grammar, two word orders, one of them looked
at. English puts the modal after the subject.

The scope is the load-bearing part, and it is why this is a second function
rather than a widening of the first. A temporal NOUN (`trend`, `trends`, `over
time`, `year-over-year` — the `_TEMPORAL_ANCHORED_RE` forms) is a SUBJECT: it
asserts nothing and the clause's predicate decides whether it is claimed or
declined. A change VERB (`rose`, `fell`) IS the assertion, and *"revenue rose
steadily and did not fall"* asserts the trend — reading its `not` backwards onto
`rose` is the under-refusal the forward look must never create. `but`/`however`
break governance exactly as they do looking back, and the window starts at the
END of the trigger so the trigger's own letters cannot supply a marker.

**4. `_QUANTIFIER_DISCOURSE_RE` lost one article.** That arm's own comment
already describes this referent — *"in every CASE we used two-sided tests ...
quantifies over the argument, not over the population"* — and it required `all
THE tests`. "(p > 0.05 for all tests)" is how the sentence is written. Only the
nouns that can ONLY be the run's own work lose the article (`tests`, `analysis`,
`analyses`, `findings`, `report`); `results`, `evidence` and `above` keep
requiring it, because a user's file may have a column called `results` and *"all
results above the threshold are errors"* is then a real universal claim over
data that this arm must not swallow.

## NO DENY-LIST. The forbidden shape, and why this is not it.

`api/workflows.py:54` records a deny-list costing a leak, and "stop scoring
these tokens" is the wrong shape. Nothing here stops scoring anything:

* `all` is still extracted, still classified UNIVERSAL, still judged, and
  `test_a_restatement_of_the_profiles_own_census_is_not_an_extrapolation`
  asserts the verdict EXISTS before asserting what it is.
* `trends` is still extracted, still classified TEMPORAL, still judged.
* What changed is that two judges now have something to adjudicate AGAINST —
  the profile that counted, and the clause that declines.

---

# BLAST RADIUS — GATE 3, Q2. PREDICTED <=3; MEASURED 0.

95 distinct stored answers (183,450 characters), pulled from the live store's
`output` run-nodes and `findings`, judged by the SAME script in two processes:
one with cwd in a detached worktree at `5bcb0b3`, one at HEAD. Verdicts keyed by
`kind|span|verdict|blocks+withdrawn|text`:

    answers 95   verdicts at baseline 4009
    verdicts gone 0    verdicts new 0

**Zero of 4,009.** The harness is not vacuous: fed one sentence of the
acceptance shape it reports the flip, baseline vs HEAD:

    temporal|117:123|ungrounded|10|trends   ->   temporal|117:123|grounded|01|trends

DECLARED LIMIT, because the 0 would otherwise read as more than it is. That
replay runs on an EMPTY ledger, which isolates the extractor and the qualifier
paths and **cannot exercise the censused arm at all** — that arm requires a
profile ref. Bounded separately: of the 95 answers, **8 carry a censused
quantifier shape**, and judged at HEAD against a profile ledger those 8 yield
**3 universal verdicts flipped to withdrawn-grounded and 5 still BLOCKING** in
the same answers. The arm discriminates; it is not a blanket pass. And it is
bounded by construction in the only direction that matters: it can turn a
blocking UNGROUNDED into a non-blocking withdrawn GROUNDED, and it can never
create a refusal nor create certification currency.

The corpus also explains the 0: of the 95 answers, `all tests` without an
article appears in **0**, and the word `trend` in any form appears in **0**.
This defect class is produced by the long hedged prose the new acceptance ask
elicits, which is not what the historical corpus is made of.

---

# MUTATION-TESTED IN BOTH DIRECTIONS. 7 of 7 KILLED.

Every guard touched, mutated in the detached worktree at `5bcb0b3` with HEAD's
module copied in, reverted from a `.GREEN` snapshot between runs so no mutation
run ever chains with a commit.
`tests/test_the_gate_adjudicates_prose_it_measured.py`, 9 tests:

| mutation | direction | test that died |
|---|---|---|
| `no_censused_arm` | re-refuse | `..._profiles_own_census_is_not_an_extrapolation` |
| `discourse_needs_the` | re-refuse | `..._this_runs_own_tests_is_not_a_population_claim` |
| `no_forward_qualifier` | re-refuse | `..._that_declines_a_trend_is_not_a_trend_claim` |
| `censused_needs_no_profile` | **over-admit** | `test_a_census_quantifier_needs_the_census` |
| `sampled_counts_as_censused` | **over-admit** | `..._over_the_sampled_population_is_still_refused` |
| `forward_for_verbs_too` | **over-admit** | `..._is_not_governed_by_what_follows_it` |
| `results_loses_its_article` | **over-admit** | `test_a_column_called_results_is_not_discourse` |

**AND ONE OF MY OWN TESTS WAS WEAK, caught by the mutation and recorded because
it is the whole reason to run them.** `sampled_counts_as_censused` SURVIVED the
first draft: the test asserted `any(v.verdict is UNGROUNDED and v.blocks for v
in universals)`, and `without exception` in the fixture was a SECOND universal
in the same sentence that satisfied it. The test now addresses the verdict at
span 0 — the quantifier under test — and the sentence deliberately still ends in
a censused noun ("as these rows do"), so the arm has to read what the quantifier
is attached to rather than what the sentence mentions. Re-run: mutation killed.

**The property that had to survive unconditionally, tested directly**:
`test_a_fabricated_figure_is_still_refused_beside_the_prose_that_passes` puts an
invented per-group mean (`73.418`) in the same answer as all three now-passing
prose spans, in both domains, and asserts the NUMERIC verdict blocks and `safe`
is False.

CORRECTION AGAINST MY OWN BRIEF, recorded because citing an unverified number
is the fault this seat exists to catch. The brief states `ledgers/` records the
gate "refusing 0 of 54" fabricated figures. **That number is in no ledger** —
`grep -rn "0 of 54" ledgers/` matches only this file, i.e. only my own first
draft of this sentence. The figure that IS recorded is stronger and lives at
`ledgers/BUILD_SCINOTATION.md:486-505`: **400 adversarially drawn fabricated
figures, 0 grounded**, against the run's own measurements. That property is
what had to survive, and it is what the test above pins on a two-domain
fixture.

---

# Q3 SCORED — THE RETRY. THE PATH DID NOT DROP THE FIGURES; THE MESSAGE DID.

Counted off `run-01369313`'s four finish attempts and the answer the user
actually holds (`run_nodes`, `kind='output'`), read cold:

    attempt   chars   result blocks   carries the means
    seq 5      3402        12               no
    seq 6      2393         0               no
    seq 7      1549         3               no
    seq 9      1007         3              YES      <- refused, "Revisions left: 0"
    USER       1061         0               no

**The answer shrank monotonically under refusal pressure — 3402 -> 2393 -> 1549
-> 1007 — and the one attempt that carried the correct means was the LAST one.**
The gate spent its final revision on prose and the figures left with it.

Nothing structural dropped them: the refused draft is a persisted tool call and
is still in the conversation the next turn sees. The composer
(`agent_loop.py:10866-10881`) offers exactly three exits — MEASURE, DELETE, SAY
SO — and **none of them is "keep the rest of the answer"**, beside a printed
revision countdown. Option 2 is right advice for a fabricated figure and wrong
advice for a caveat.

With this change the acceptance answer never reaches that message, so the
following is a HARDENING and not a requirement. It is NOT my file.

## VERBATIM PATCH FOR THE `agent_loop.py` OWNER

In the gate-refusal composer, immediately after the `lines.append("WHAT TO DO —
pick one per claim...")` block that ends `"...is most likely to cause."` and
BEFORE the `Revisions left` append:

```python
        # KEEP THE REST. MEASURED, FIELD_09 `run-01369313`: the answer shrank
        # 3402 -> 2393 -> 1549 -> 1007 characters across four refusals, and the
        # one attempt carrying the correct per-group means was the LAST. The
        # three exits above are each about ONE claim and none of them says the
        # rest of the answer survives, so the model rewrote shorter every time
        # and the table the run had already computed left with the prose.
        lines.append(
            "KEEP THE REST. Only the claim(s) named above are refused. Every "
            "figure, table and <<<LABRYNN_RESULT>>> block in the answer you "
            "just wrote is unaffected -- re-send that same answer with those "
            "claim(s) measured, scoped or deleted. A shorter answer is not a "
            "safer one, and an answer that drops a result it already measured "
            "is a worse answer than the one this gate refused."
        )
```

---

# REFUSED TO CHANGE

**The superlative judge, and it fired on this very run.** The seq-6 refusal
includes:

    ungrounded: 'most' asserts a ranking, but no ranking over candidates was
      recorded ...
    HERE: ...Acquiring a larger, outcome-rich dataset is the >>>most<<<
      critical next step.

That is a priority judgment about a RECOMMENDATION. It names no data candidate,
no ranking over next steps exists or ever will, and the milestone's item 9 asks
for exactly this slot — so `_judge_superlative` is a 100% refusal on the class
of prose "what should I do next" is written in. It is the same defect in a third
judge.

**I did not fix it, deliberately, for three reasons.**

1. It is not the brief's defect. The answer the user lost — seq 9 — carries
   three claims, all three now pass, and **it ships without touching this**. The
   seq-6 answer did not carry the table.
2. The obvious fix (gate superlative claim creation on `_is_about_the_data`, as
   the universal path already does) has a LIVE under-refusal I can state and
   have not measured: *"the strongest predictor is clear"* names no column and
   no population noun, so it would stop being a claim — and that IS a ranking
   assertion about the data. A guard I cannot bound in the under-refusal
   direction is not one I ship at the end of a session.
3. My own census CANNOT see this class by construction (declared above), so I do
   not know its corpus share. 16 ungrounded superlatives exist; how many are
   recommendations rather than data rankings is unmeasured.

**`none of the 15 possible pairs` / `all pairs were underpowered` (seq 6).**
`map_relationships` does enumerate every column pair, so these are census
restatements too — but a pair is not a thing a PROFILE counted, and there is no
producer recording that enumeration. Adding `pairs` to the censused noun list
would be the word-stuffing this seat was told not to do; the honest fix is a
producer on `map_relationships`, and that file is not mine.

**`to look for trends, but any inference will be purely descriptive` (seq 6).**
`but` breaks governance, correctly and in both directions. That span is also not
a caveat — it is a proposed next action containing the word. A different shape;
left refused.

**`population_is_complete()` and its dead GROUNDED arm.** Left exactly as it
was, including its False-on-every-run behaviour, with the measurement written
into its docstring. Deleting it is SCULPTOR's call; making it lie about what a
file census proves is nobody's.

**The three exits of the refusal message.** Not my file. Patch above.

---

# GATES, SCORED

**GATE 1.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` green.
Independently: `grep -riwl` for all 15 GIRANDOLE/QUERNSTONE identifiers over
`app/ --include=*.py` returns **0 files**. This seat's domain words exist only
in its own test file.

**GATE 2.** Declared above, before any test existed. 0 hits each over
`ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/`.

**GATE 3, Q1 — CORRECT.** I said 0 of 12 universal verdicts carry a
`supporting_ref` and every escape is a qualifier escape. Measured: exactly that.
7 refused, 4 negated, 1 hedged, 0 ever grounded by evidence.

**GATE 3, Q2 — CORRECT, and the number is 0, not <=3.** No numeric, relational
or entity verdict moved, as predicted; nothing else moved either. The reason is
one I did not predict and had to measure: the corpus contains 0 instances of
`all tests` without an article and 0 of the word `trend` in any form. I
predicted narrowness and got it for a reason I had not understood — the
historical corpus is not made of the prose that triggers this.

**GATE 3, Q3 — CORRECT on both halves.** The path carries the draft forward and
the message offers no exit that preserves it; the drop is prompt-induced. The
monotonic 3402->1007 shrink is the part I did not predict and it is the stronger
evidence: it is not that one answer dropped a table, it is that every refusal
bought a shorter answer.

## RED BASELINE

Derived in a detached worktree at `5bcb0b3` (`git worktree add --detach`), with
`__pycache__` cleared first — a stale `.pyc` has invented phantom reds here
twice. The nine gate suites: **260 passed, 0 failed.** At HEAD, same nine: **260
passed.** A worktree has no `frontend/node_modules`, so it can attribute a red
but not count one; nothing here needed it to.

No live-LLM work was run by this seat. Every figure above is read from a store
another seat wrote, or computed locally with no provider.

---

# EVERY RED ATTRIBUTED. NONE IS MINE.

The broad run — every test file importing `antihallucination`, 77 files, plus
Gate 1 — in the shared working tree: **7 failed, 1732 passed, 2 skipped, 1
xfailed (20m 49s).** The shared tree carries other seats' uncommitted edits to
`agent_loop.py`, `api/workflows.py` and `frontend/`, so a red there attributes
to nothing on its own. Each of the seven was re-run in the detached worktree at
`5bcb0b3`, twice: once PRISTINE and once with only my module and my test file
copied in.

| test | pristine `5bcb0b3` | + my change only | verdict |
|---|---|---|---|
| `test_absence_answers_..::test_grouped_percentage_rounding_at_half_unit_is_not_refused` | FAIL | FAIL | **pre-existing** |
| `test_behaviour_evals..[laziness_abandons_half_the_plan]` | FAIL | FAIL | **pre-existing** |
| `test_behaviour_evals..[drift_retests_and_answers_elsewhere]` | FAIL | FAIL | **pre-existing** |
| `test_provenance_admission..::test_a_second_file_named_by_an_op_is_read_by_the_gate` | PASS | PASS | **not mine** — shared-tree only |
| `test_the_answer_sees_what_the_gate_checks..::test_the_figures_come_from_the_ledgers_own_accessor` | PASS | PASS | **not mine** — shared-tree only |
| `test_the_answer_sees_what_the_gate_checks..::test_the_block_is_rebuilt_on_every_turn` | PASS | PASS | **not mine** — shared-tree only |
| `test_the_trust_vocabularies_are_three_axes..::test_the_pipeline_cta_waits_for_a_run_that_delivered` | XFAIL | XFAIL | **not mine** — an `xfail` carrying another seat's frontend patch |

The pre-existing three, named so the owning seat can find them:
`cross_check_grouped_aggregate` returns `agrees: None` where the test asserts
`True` on a half-unit percentage rounding (`0.13955` reported as `13.96%`), and
the two behaviour-eval scenarios fail their registered checks. All three are red
at `5bcb0b3` with nothing of mine present, and they are red identically with my
change applied — not touched, not re-litigated, and not fixed by this seat.

`__pycache__` was cleared in the worktree before each of those runs. A stale
`.pyc` has invented phantom reds in this repository twice; none of the above is
one.
