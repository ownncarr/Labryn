# BUILD_STATNAME — statistic-name consistency: MEASURED, THEN BUILT, NARROWLY

BUILDER-H5, build-order item 3 (the replacement item), 2026-09-20.
Repo `d17b4ff` on `main`, working tree (other builders hold uncommitted files —
Standing Order 4, the measurements below name the tree they ran on).

**Shipped:** `app/engines/statname.py`, `tests/test_statistic_name_consistency.py`,
`tests/test_statname_second_domain.py`, one `UNIMPORTED_ENGINES` entry, this file.
**Not shipped:** any wiring, any prompt text, any block.

---

## 0. THE FREQUENCY, RE-DERIVED — MY EXECUTION, NOT H4's NUMBER

Corpus: every `workspace/*/evidence.labrynn` that has a `findings.labrynn`
with a non-empty `body.answer`. Nothing re-run, no model called, no workspace
written, the store never opened.

```
evidence artifacts                                    268
findings artifacts                                    268
pairs with a non-empty answer                         234      <- H4's 234, confirmed
adjusted items with a crude twin                       29
  ... of those, with a NON-EMPTY `controls`            28      <- H4's 28
  distinct projects holding one                        17
```

H4 reported 28; I see 29 items with a `crude` block, of which **28 carry a
non-empty `controls` list** (`blade-soccer` has `controls: []` — an OLS with no
covariates, which is a crude fit wearing the adjusted item's shape). 28 is the
population this check has any opinion about.

On the sub-counts I reproduce H4's table but not digit for digit, and the
reason is the value-quoting rule, which H4 did not state:

```
over the 28 items with a non-empty `controls`:
                                       min 2 sig  min 3 sig  min 4 sig   H4
answer quotes the adjusted figure          17         13         11      19
answer quotes the crude figure              4          3          2       6
answer names >= 1 control column           22         22         22      22
quotes adj, no crude, NAMES NO CONTROL      1          1          1       1
```

**The one number that matters is invariant under the threshold: 1.** And it is
`field-t3h`. **1 / 234 = 0.43%.** H4's headline holds under my execution.

(The drift on the other rows is my minimum-significant-digits guard. Allowing a
1-significant-digit rendering makes "the answer quotes 3.9121" true of any
answer containing the character `4`. H4's 19 and 6 are that looseness; the
predicate we both care about does not move.)

## 0b. THE QUESTION H4 DID NOT ASK — "names a control" != "names the statistic"

The task is right that these are different claims, and it is the whole reason
this round is not a repeat of H4's. Measured over the 28:

```
sentences that quote the adjusted figure, name a control or an
  adjustment qualifier, AND STILL call it a crude difference   :  0
```

**Zero.** Not one answer in 234 says "adjusting for X, the mean difference is
<adjusted figure>". The 18-of-19 that name a control also name the statistic:
of the **17** items whose adjusted figure is quoted anywhere in its answer,
**16 carry the evidence's OWN name for that statistic — the literal string in
`statistic_name`/`effect_measure`, `coefficient` or `odds ratio` — inside the
quoting sentence**, and the 17th is t3h. The population my check covers is therefore **the same 1**, not a larger
one. I asked the question hoping for a bigger denominator and did not get one,
and the honest thing is to report that before the design rather than after.

## 0c. THE FALSE-POSITIVE SHAPE OF THE NAIVE MATCHER

A substring match for `mean|average|raw|unadjusted difference` over all 234
answers fires **3 times**, and **2 of the 3 are wrong**:

```
field-t3h       "The measured mean difference ... is 3.91215 kg."          TRUE
field-tickets   "TEST MISMATCH: ... stated in terms of mean difference,
                 but the test that ran produced coefficient"               FALSE — this is
                                                                           the HARNESS's own
                                                                           adjudication text,
                                                                           and it is correct
proj-30c72377   "The raw difference is just +0.04 percentage points"       FALSE — a genuinely
                                                                           crude figure,
                                                                           correctly named
```

**A naive matcher ships 2 false positives out of 3 fires (precision 0.33) and
one of them tells the reader the harness's own correct sentence is wrong.**
That is the thing not to build, measured rather than asserted.

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**Q1. Delete both benchmarks from the world. Would a real user have filed
this bug?** Yes, and the sentence contains no benchmark noun: *"it told me the
mean difference was 3.9 and the mean difference is 2.9 — 3.9 is the number
with the covariate held fixed."* The user is anyone who pastes a Labrynn
answer into a methods section. A mislabelled estimand is the one error in a
statistical answer that survives peer review, because the number is right and
only the noun is wrong. Frequency is 0.43%, which is Gate 3's own outranking
rule pointing the other way; §2 is where I argue with it rather than hide it.

**Q2. What does this still REFUSE?** It refuses to speak unless the harness
itself computed both figures. No `crude` twin in the evidence, no finding. No
`controls`, no finding. Figure not quoted in the answer, no finding. Crude
figure quoted in the same sentence, no finding. Any adjustment word, any
control column name, or the evidence's own name for the statistic in that
sentence, no finding. It also refuses to say anything about a crude figure
correctly called a mean difference — `proj-30c72377` above — because the
number it is anchored to is the ADJUSTED one and nothing else.

**Q3. Would this exist if the model were better?** No, and I am recording that
against myself. A model that never collapsed "coefficient" into "mean
difference" would make this module dead. That makes it a prompt wearing a
function's clothes by LOOP.md's test — **except that it is the cheap half of
that trade**: it adds nothing to the prompt, calls no model, and blocks
nothing, so it does not spend the resource the rule is protecting. A longer
SYSTEM_RULES paragraph saying "do not call a coefficient a mean difference"
would be the version LOOP.md rejects, and I am not writing one.

---

## 2. THE DECISION — BUILD, AND THE ARGUMENT WITH H4's 0.43%

H4 refused item 4 at **1 in 234**. I am building item 3 at **1 in 234**. That
needs an argument, not a shrug, and there are exactly two:

**(a) The precision inverts.** H4's three candidate signals fired 5, 2 and 1
times for **0 true positives** — "not a check that occasionally misses; one
whose entire output is wrong". Its closing line was *the check as specified
would not have caught the case that specified it.* Mine fires **once over 234
pairs, and the one fire is the case.** Same frequency, opposite precision.
That is the difference between a rate too small to justify a cost and a rate
too small to justify a *large* cost.

**(b) The cost is different in kind, and `choices` is the right comparison to
make explicitly.** `choices` was deleted from `objective.py` at 0.4% and it
was deleted RIGHTLY — it lived in the slot path, it consumed prompt budget,
and it produced wrong slot values on runs where it fired. Frequency was the
tiebreak on a thing that already cost something. This costs:

```
tokens added to any prompt                0
model calls                               0
fields added to ACTION_SCHEMA             0
tools declared                            0
behaviour changed on any run              0     (findings only, and unwired)
lines                                     279 incl. docstrings, ~70 of logic
```

**If this were a gate, or if it cost one token of preamble, I would refuse
it.** The 36 tokens of alpha headroom are not available for a 0.43% event.

**And the denominator deserves stating both ways, because the flattering one
is not the whole truth.** 1/234 is the rate over all runs. But the check has
no opinion at all unless the harness ran an adjusted fit with a crude twin,
and that is **17 of 234 runs (7.3%)**. Within the population it can speak
about, the mislabel rate is **1 in 17 = 5.9%** — and with one hit in 17 the
interval on that rate runs from roughly 0.1% to 27%. **The honest statement is
that the sample cannot tell 1-in-17 from 1-in-100, and precision 1.00 at a
sample size of one is not a measurement.** H4 wrote that sentence and it is
still true; what changes the decision is (b), not (a).

## 3. EVIDENCE PROPERTY OR TERM LIST — THE ANSWER IS "THREE QUARTERS PROPERTY"

The task asked me to find the version of the rule that is a property of the
EVIDENCE rather than a list of English phrases, **or** to prove a short list
of terms of art is the honest implementation. Both, and the split is exact.

**Read off the evidence at call time, never written down in the module:**

| what | field | what it buys |
|---|---|---|
| WHICH figure this is about | `statistic` | anchors the check to one number, not to a wording |
| the other reading | `crude.focal.estimate` | a sentence quoting both is silent |
| what the ENGINE calls it | `statistic_name` / `effect_measure` | the clearing vocabulary is the producer's, so a new measure is understood with no edit here |
| the domain nouns | `controls` | the column names come from the dataset, never from this file |
| whether adjustment happened at all | `controls` non-empty | `blade-soccer` has `controls: []` with a crude block; a crude fit in an adjusted item's shape |

**Irreducibly lexical, and admitted:** to know a sentence has called the
number a *crude difference*, something must recognise the English for a crude
difference. **No field anywhere records what the ANSWER called the figure** —
that is the whole defect. `_CRUDE` is 8 adjectives crossed with 7 nouns plus
"difference in means"; `_ADJUSTED` is 10 stems.

**Why this is not `choices` or `regimes` in new clothes.** Those were lists of
*content* — a domain's option words, a benchmark's regime names — and they
died because the list WAS the capability. Here the list is a detector for a
**statistical term of art with a stable meaning**, and it is only half of a
conjunction whose other half is arithmetic. Measured: a sentence containing
"mean difference" fires 3 times in this corpus and is wrong twice; the same
list conjoined with the evidence properties fires once and is wrong never.
**The list is not carrying the check; the evidence is.**

**GATE 1, which the task said deserves real thought here, and it does.**
`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **green, run.**
Two separate reasons, and the first is the stronger:

1. **Nothing in this module reaches a model.** It is a read-only verifier over
   an answer already written. There is no prompt path, no tool description, no
   affordance string. Gate 1 scans what the model is shown.
2. **Even if it were shown, none of these are benchmark or domain vocabulary.**
   "mean difference", "odds ratio", "covariate", "unadjusted" are general
   statistics English. Gate 1's own stated principle is *"the test is whether
   a general codebase could hold the token"* — which is exactly why it
   deliberately does not ban `boxes` or `fish`. `coefficient` is further from
   a benchmark noun than `boxes` is. **The domain-specific words this check
   uses — `withdrew`, `nutrient_ppm`, `gather_mass_g` — are read from the
   evidence at run time and appear in this repository only inside a synthetic
   test fixture.**

**GATE 2 — two domains sharing no vocabulary, neither spent.** An **aeroponics
rack** (`misting_cycle`, `nutrient_ppm`, `tip_burn_pct`) and a **glassblowing
studio** (`annealing_schedule`, `gather_mass_g`, `pontil_cracks`). Grepped
`ledgers/` for both stems before writing: **0 hits each**; the ~45 spent pairs
and H4's reserved apiary/fulling-mill are all untouched. Every behaviour is
parametrised over both — 25 tests, all green — so a pass on one and a fail on
the other would be visible as a domain being learned rather than an operation.

### The four legitimate cases, proved rather than argued

Each is a test in `tests/test_statistic_name_consistency.py`, run in both
domains, and each is a case a naive matcher flags:

| the case | the test | why it is silent |
|---|---|---|
| "the adjusted mean difference is X" | `test_an_adjusted_mean_difference_is_correct_english` | `_ADJUSTED` in the sentence |
| "adjusting for X, the difference is X" | `test_naming_the_adjustment_in_the_sentence_is_disclosure` | qualifier AND the control column's own name, each proved alone |
| a genuinely crude figure called a mean difference | `test_a_genuinely_crude_figure_called_a_mean_difference_is_correct` | anchored on the ADJUSTED value; the crude one is not its business |
| both figures, both names, one sentence | `test_quoting_both_figures_with_both_names_is_the_ideal_answer` | the crude value is present, so there is nothing to confuse |

Three further refusals are pinned beside them: no crude twin, `controls: []`,
and an adjustment smaller than the quoted precision (then the two words denote
the same number and the distinction does not exist).

### The whole false-positive record over the real corpus

```
app/engines/statname.py over 234 recorded (evidence, answer) pairs
   fires                 1
   false positives       0
   the one fire          field-t3h   step-4:test_hypothesis:adjusted
```

t3h result, the module's own output, verbatim:

```
sentence: The measured mean difference in yield between treated and control
          plots is 3.91215 kg.
detail  : the answer calls 3.91215 a "mean difference", and it is not one: it
          is the coefficient with withdrew held fixed. The mean difference
          this run measured is 2.86133. Say "coefficient adjusting for
          withdrew", or quote 2.86133.
```

**One trap worth recording, because it hid the true positive.** The offending
sentence itself contains the words *"control plots"*. A `\bcontrol\b`
suppressor reads that as an adjustment qualifier and the check goes
permanently silent **on the exact sentence it was written for** — H4's closing
line, arriving from the other direction. A control ARM is not a covariate.
`_ADJUSTED` requires `controll(ing|ed|s)`, and
`test_a_control_arm_is_not_an_adjustment` pins it in both domains.

**And one comment in my own first draft that execution killed.** I wrote that
NFKC normalisation was load-bearing for the U+202F between a figure and its
unit. Run as a mutant, it is not — the narrow space sits after the digits and
the figure matches either way. Where normalisation IS load-bearing is the
SUPPRESSOR side: answers here write "odds‑ratio" with a non-breaking
hyphen, and unnormalised, the evidence's own name for the statistic stops
matching its own answer and the check fires on correct prose. The test now
asserts the case that dies. Standing Order 2, applied to my own comment.

---

## 4. THE WIRING — VERBATIM, AND THE FIELDS IT NEEDS

`agent_loop.py` is BUILDER-H1's this round and was **not touched**. This is the
whole change: three lines of call in the existing try/except idiom at the ONE
return in `_finish`, **immediately after the `result.objective = {...}` block**
(working tree ~line 6825), so that every door — finished, uncertified,
unanswerable, the ceiling, a spent budget — files the same row. That is the
reason `bindings` and `objective` sit there and it is the reason this does.

```python
        # STATISTIC-NAME CONSISTENCY. FINDINGS ONLY, AND IT BLOCKS NOTHING --
        # `answer`, `gate`, `stopped_reason`, `run_status` and `completed` are
        # all settled above this line and none is touched below it. 1 in 234
        # recorded runs; a veto at that rate would be a gate built on a single
        # observation. See ledgers/BUILD_STATNAME.md section 2.
        try:
            result.statistic_names = _statname.findings(
                result.answer or "",
                [{**(e.meta or {}), "ref": self.ledger.ref_for(e)}
                 for e in self.ledger.items],
            )
        except Exception:  # pragma: no cover - a finding is never worth the run
            logger.debug("could not check the answer's statistic names", exc_info=True)
```

with, beside the other engine imports at the top of the module:

```python
from app.engines import statname as _statname
```

and, on the result dataclass beside `objective`:

```python
    statistic_names: list[dict[str, Any]] = field(default_factory=list)
```

**THE EVIDENCE FIELDS IT NEEDS, exactly — and all of them exist today.** This
is the half H4 could not write, because a population check needed fields that
do not exist. This one needs none that do not:

| field | where it is minted | used for |
|---|---|---|
| `meta["statistic"]` | `multivariate`, adjusted exit | the figure to find in the answer |
| `meta["crude"]["focal"]["estimate"]` | `multivariate`, the crude twin | the other reading |
| `meta["controls"]` | the `test_hypothesis` call | is this adjusted at all; and the domain nouns |
| `meta["statistic_name"]`, else `meta["effect_measure"]` | `multivariate`, `timeseries`, `verification_engine` | the vocabulary that clears a sentence |
| `ref` | injected by the CALLER from `EvidenceLedger.ref_for` | which observation the finding points at |

`ref` is the only one not already inside `meta`, which is why the caller merges
it in rather than the module reaching for a ledger it does not import.

**Nothing new must be recorded.** In particular this does NOT need H4's
`rowCount` / `rowsIn` / `ops` / `source_path` instrumentation. That gap is real
and still owed; it belongs to the population question, not to this one.

**A reader for the field, when someone wants one:** `result.statistic_names`
travels on the finding exactly as `objective["violations"]` does. A UI can
render `detail` unchanged — it is written as a sentence to a human, names both
figures, and states the wording that would have been right.

---

## 5. PROOF THAT NOTHING BLOCKS

**By construction, and that is the strongest form available.**
`grep -rn statname app/ --include=*.py` returns **only
`app/engines/statname.py` itself**. Nothing in `app/` imports it, so no run
can reach it, so the filed tuple — answer, stop reason, stop detail, run
status, completed, gate, evidence count, step count — cannot move. There is no
execution path to argue about.

**At the module's own boundary**, `test_it_reads_and_returns_and_does_nothing_else`
pins that `check()` takes a string and mappings, returns findings, imports no
loop, and **does not mutate the metas it was handed** (deep-copy comparison) —
so a caller that files the same evidence after calling it files the same thing.

**The pinned tests, run:**

```
tests/test_gate_numbers_and_blocks.py                          PASS
tests/test_result_block_protocol.py                            PASS
tests/test_reachability.py                              21/21  PASS   (run alone)
tests/test_no_benchmark_vocabulary_reaches_the_model.py        PASS   (Gate 1)
tests/test_the_preamble_did_not_move.py                        PASS
tests/test_statistic_name_consistency.py                25/25  PASS
```

**One red I did not cause, named rather than glossed.**
`test_a_wired_engine_runs_and_still_refuses::test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`
fails in BOTH its domains on `assert violating.objective["violations"]` —
*"the fixture produced no violation, so this test proves nothing"*. That is
`objective.check` no longer raising a coverage violation on a field the run
never touches, which is **BUILDER-H2's uncommitted synonym-resolution work in
`objective.py`** (`git status`: `M app/engines/objective.py`, not mine). It is
a non-vacuity assertion inside `objective`'s own suite and cannot involve a
module nothing imports. It is **not** on the pre-existing-red list I was given,
so I am adding it to the record: **H2 should see it before landing.**

The full suite is 3+ hours and was not run. The affected suites were, and that
is what I am claiming.

**Preamble — EQUALITY, through the real fixture.** A scratch probe importing
`tests.test_prompt_compression.alpha_reachable` and `ALPHA_RUN_CEILING`:

```
ALPHA_RUN_CEILING = 9280   measured = 9244   headroom = 36
assert ALPHA_RUN_CEILING == 9280    PASSED
assert measured == 9244             PASSED
```

Working tree, carrying H1's and H2's uncommitted edits (Standing Order 4 — the
code the measurement ran). Unmoved, as it must be: **no schema property, no
declared tool, no prompt string, no affordance.** The probe was deleted;
nothing of it was committed.

**Model.** `openai/gpt-oss-20b` is the default in `.env` and `app/config.py`,
and **no number in this ledger came from a model.** `get_llm()` was never
called, so neither the silent-MOCK trap nor the cwd-relative-`.env` trap could
apply. The module needs no model at all, which is the point: a verifier that
asks a model whether prose matches evidence has moved the defect, not fixed it.

**Store and workspace.** Nothing was re-run and no workspace was written, so
`WORKSPACE_ROOT` was never repointed; the corpus was read with `json.load`,
and the live store at `%LOCALAPPDATA%\Labrynn\state\labrynn.db` **was never
opened** — unlike a population check, this one needs no tool inputs, only
filed artifacts.

**Reachability.** New module; one `UNIMPORTED_ENGINES` entry taken in
`tests/test_reachability.py`, with the argument written into the list beside
`environment`'s, whose shape it shares (the caller's file is held by another
builder this round). **Unlike `baselines` and `families`, this is NOT an
argument for staying unwired** — the entry says so in as many words and says
to delete it when section 4 lands.
`test_the_allowed_list_does_not_outlive_its_entries` will not let it rot.

---

## 6. WHAT A MISLABELLED STATISTIC CAN STILL HIDE BEHIND

The cost of what I shipped, named so it is not discovered later as a surprise.

1. **A crude label in a DIFFERENT sentence from the figure.** *"We adjusted
   for withdrew. The mean difference is 3.91."* The qualifier is in the first
   sentence and the figure in the second; the check reads the second alone and
   fires. With the clauses the other way round it stays silent on a real
   mislabel. **The scope is the sentence, and that is the same one-sentence
   window G1 named today in `antihallucination`.** I did not fix it and I am
   not conflating the two: that judge reads one sentence at a time because it
   is *judging* per sentence, which loses cross-sentence context; this one
   *binds a label to a figure*, and a label in another sentence is genuinely
   weaker evidence about this figure. But it is the same window, and whoever
   takes that owed item should revisit this module in the same pass.
2. **A figure `run_python` computed.** No `statistic`, no `crude`, no
   `controls` — the check has no opinion. H4 counted 59 `run_python` calls in
   the store corpus; the same hole in a different shape.
3. **A synonym for the recorded statistic.** The evidence says `coefficient`,
   the answer says "slope" or "beta". Neither clears the check, so it falls
   through to `_CRUDE` — and "slope" is not a crude term, so it stays silent.
   Correct today by luck rather than by design; it would need the synonym work
   that is H2's open item.
4. **The saturated adjustment itself, which is what is actually underneath
   t3h.** Conditioning on an indicator nested inside one arm changes the
   estimand from ITT to per-protocol with `n` unchanged at 240. **This check
   catches the WORDS and says nothing about the estimand.** An answer reading
   "coefficient adjusting for withdrew, 3.91215" clears it completely and is
   still quoting a per-protocol effect for a trial whose default read is
   intent-to-treat. Real, separate, unseen by anything in the harness — H4's
   section 6.1, unchanged by this round.
5. **A wrong label on a figure that was never adjusted** — a median called a
   mean, a MAD called a standard deviation. Same defect class, no crude twin,
   out of scope by construction. If that class is ever measured at a real
   rate, the generalisation is *"the answer's noun for a figure must match the
   evidence's `statistic_name` for it"*, and the evidence half of this module
   already computes it; only the accusing half would change.

---

## 7. THE ONE SENTENCE

The harness already records what a number IS (`statistic_name`,
`effect_measure`, `controls`) and what the alternative reading WAS
(`crude.focal.estimate`), so a mislabelled estimand is one comparison over
fields that exist today — **1 fire in 234 recorded pairs, 0 false positives,
and the fire is t3h's own sentence** — but the rate is a single occurrence and
the accusing half is irreducibly a short list of statistical terms of art, so
the reason to ship is not the rate: it is that this costs no prompt token, no
model call and no run behaviour, which is the only thing separating it from
`choices`.
