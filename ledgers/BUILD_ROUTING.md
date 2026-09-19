# BUILD_ROUTING — the identification verdict, and the route to `reproduce`

BUILDER-R3. Base `b19bea2`; Gate 3 committed first at `043fccb` (in `ARCH.md`,
so the ordering is in `git log` rather than asserted here); the code is
`2e80ddb`. Files touched: `app/engines/multivariate.py`,
`app/engines/adjudicate.py`, `app/engines/affordances.py`, and two new test
modules. `agent_loop.py` is another builder's and was not touched; the three
lines it needs are written out verbatim in PART 5 and held behind `strict=True`
xfails.

**Standing Order 4.** Every number below names the code it ran. Where it says
"working tree", three other builders' uncommitted work was also in it — a fact
that produced one false measurement, recorded in PART 6.

---

# PART 0 — GATE 3

Answered before the code, in `ARCH.md` at `043fccb`. Not repeated here.

---

# PART 1 — ITEM 6: THE IDENTIFICATION VERDICT

## 1.1 What was wrong, restated as one sentence

`check_sign_reversal` distinguishes **`confounded`** ("the control explains
it") from **`not_identified`** ("these rows cannot tell the two apart") and has
done for some time. The second verdict reached no reader. FIELD PART IV task 4,
at `b19bea2`: four tests returned `not_identified` with a detail naming a
variance inflation factor of 14.5, and the answer's closing sentence was *"once
we control for city size and footfall … the ad-spend effect disappears."*
`not_identified` absent from the answer, `identif` absent, `collinear` absent,
`standard error` absent, `inflat` absent.

**Those are opposite claims.** "Not identified" says the data cannot separate
two causes. "No effect" says one of them does nothing. The second closes a
budget line; the first says go and get data in which the two vary separately.

## 1.2 Why it was not fixed by asking the model to word it better

That shape is measured failing. BUILD_ROBUST part 1: six reversal verdicts
rendered into step observations, **zero** in the four answers. The charter's
reject condition names it — *depends on one LLM behaving nicely* — and it was
sitting inside the check built as the defence against exactly that. So the
harness does the conversion, on two paths, and the model is not asked to
remember anything.

## 1.3 PATH A — the block. `multivariate.identification_note(results, answer="")`

Pure function beside the verdict that produces it. Returns `""` when no result
carries `not_identified`, which is the common case and costs nothing.

When one does, it emits, in the harness's own voice:

```
IDENTIFICATION (the harness, not you): NOT IDENTIFIED — this comparison cannot
attribute the association to the feature or to the variables held with it.
  • firing_hours -> glaze_gloss, holding kiln_temp_c: Conditioning on
    kiln_temp_c inflates the standard error of the feature's own effect by more
    than 5x (variance inflation factor 14.0). ...
WHAT THIS DOES AND DOES NOT LICENCE. It licences: "these rows cannot tell the
two apart" ... It does NOT licence: "the feature has no effect", "the effect
disappears once we control for them", or "the control explains it". Those are
all stronger than what was measured, and a wide interval around zero is not a
measurement of zero. Collect data in which the two vary separately, or report
the unadjusted estimate AS unadjusted; there is no third answer available from
these rows.
```

**That third paragraph is the conversion.** It is not advice to the model: it is
printed to the reader, after the model's words, and nothing the model writes
removes it.

### The accusation paragraph, and the one thing that makes it safe

When `answer` is passed, sentences that assert absence **and name this pair**
are quoted back:

```
THE ANSWER ABOVE STATES THE READING THIS VERDICT REFUSES — "However, once we
control for city size and footfall, the ad-spend effect disappears.". That
sentence is not supported by the comparison it rests on. Where the two
disagree, the arithmetic above is what was measured.
```

Two decisions inside that:

* **The pair test is load-bearing, not tidiness.** `_adjudication_refusal` — a
  block the loop appends to the same answer — contains the literal words *"no
  effect"* (deliberately: it exists to say a reported null IS a result). A scan
  without the pair test finds them and reports the harness's own boilerplate as
  the model's overreach. Asserted:
  `test_a_sentence_that_does_not_name_the_pair_is_not_quoted`, which feeds the
  real `_adjudication_refusal([])` text in and requires no accusation.
* **Matching is on word PARTS of length 4+, not on the column string.** A
  reader writes `ad-spend` for a column called `ad_spend_eur`, and an exact
  match therefore never fires on the sentence that matters. This is the
  measured sentence, and it is the test.

## 1.4 PATH B — the verdict, on a seam that already ships

`adjudicate.observed_from_result` selected its multivariate branch with
`"reversal" in result` and **never opened the verdict inside**. So a
non-identified design arrived at adjudication indistinguishable from an
ordinary adjusted null, where a falsifier reading `OR <= 1.0` fires, a
direction test reads NULL, and a precise-enough null reaches
**`NULL_ESTABLISHED`** — whose own docstring calls it *"evidence OF absence"*.
The worst available answer, produced by the module whose job is to stop it.

`ObservedEffect` now carries `identification` and `identification_detail`, and
`adjudicate` has one new branch, placed **before** the mismatch check and the
falsifiers because every verdict below them reads the estimate as a measurement
of this feature's effect and here it is not one:

```
ASSUMPTION_VIOLATED — "THE DESIGN IS NOT IDENTIFIED, so this test cannot decide
the claim either way. <the detail> This is NOT a null result: 'the data cannot
tell these apart' and 'the feature has no effect' are opposite claims, and only
the first was measured. Report it as not identified (or report the unadjusted
estimate AS unadjusted); more rows of the same data cannot separate two
variables that move together."
```

`ASSUMPTION_VIOLATED` is not a new verdict and this is not a new home for it:
its docstring already named *"a design collinear in the feature"*. It was
simply never reached, because nothing read the key that says so.

**Why this matters more than the block:** `ASSUMPTION_VIOLATED` **blocks**, and
`AgentLoop.blocking_adjudications` → `_adjudication_refusal` is **already
appended to `result.answer`** at the finish seam. So on any run with a
pre-registered hypothesis the identification verdict reaches the reader today,
at `2e80ddb`, with **no change to `agent_loop.py` at all**. Blocking is also
durable: re-running the same hypothesis on a filtered subset cannot clear it.

## 1.5 THE PROOF THAT "NO EFFECT" CAN NO LONGER BE SAID OVER A `not_identified`

`tests/test_the_identification_verdict_reaches_the_reader.py`, **35 passed, 2
xfailed (strict)**, every behaviour parameterised over both domains.

| what is proved | the assertion |
|---|---|
| the block always carries the verdict, the pair and the numbers FIELD searched for and did not find (`inflates the standard error`, `variance inflation factor`) | `test_the_block_names_the_verdict_the_pair_and_the_refused_readings` |
| the block names all three refused readings, including the exact one the measured answer gave | same test: `has no effect`, `disappears once we control`, `the control explains it` |
| the measured sentence itself is quoted and contradicted, in both domains | `test_an_answer_that_says_no_effect_is_quoted_back_and_contradicted` |
| **six** ways of saying it are caught, not one phrase | `test_every_way_of_saying_it_is_caught` (no effect / no measurable impact / no longer significant / explained by / does not drive / vanishes) — 12 cases across the two domains |
| an honest answer is delivered the verdict and NOT accused | `test_an_honest_answer_is_not_accused` |
| the harness cannot quote itself | `test_a_sentence_that_does_not_name_the_pair_is_not_quoted`, `test_the_block_cannot_quote_its_own_rule_back_at_itself` |
| the adjudication is `ASSUMPTION_VIOLATED`, blocks, and its text reaches `_adjudication_refusal` naming the pair | `test_a_non_identified_design_is_assumption_violated_not_a_null`, `test_a_blocking_verdict_is_what_the_harness_appends_to_the_answer` |
| **no model can supply the verdict** — no `model`/`llm`/`client`/`prompt`/`verdict`/`explanation`/`adapter` parameter, no `llm_factory`/`openai`/`converse`/`complete(` in the source | `test_the_identification_note_cannot_be_told_an_answer` |

### The refusal that keeps this from being a removal (Gate 3 question 2)

A guard that fires on every adjusted null has not improved anything — it has
deleted the distinction. **The negative control is in the same generator**, and
it is one knob: the control's noise term.

```
spread 0.55  ->  focal VIF ~13.5-16.0  ->  not_identified   8 of 8 seeds
spread 0.80  ->  focal VIF ~ 6.9- 8.2  ->  confounded       8 of 8 seeds
```

At `spread=0.8` the verdict is `confounded`, which DOES licence "the control
explains it", `identification_note` returns `""`, and `adjudicate` judges the
numbers exactly as before. Asserted in both domains
(`test_a_control_that_really_does_explain_it_still_says_so`,
`test_the_identified_case_is_still_judged_on_its_numbers`).

The measured run's VIF was 14.5; the fixture's is ~14. That is a coincidence of
construction, not a fit — `NOTABLE_FOCAL_VIF` (10) and `MAX_FOCAL_VIF` (50)
were already in the module and neither was touched.

---

# PART 2 — ITEM 4: THE ROUTING RULE

## 2.1 The fault on record is the wrong one, and the correction matters

The record says *"reachable but not found — the route exists, is reachable, and
is never taken"*, and BUILD_REPRO §3 checked the four failure shapes and
settled on the precondition. **Measured at `b19bea2`, it is `route absent`:**

```
the ONE offer that names `reproduce` : affordances._documents
the suffixes it keys on              : extract.SUPPORTED_SUFFIXES
                                       = .pdf .jpg .jpeg .png .tif .tiff
                                         .webp .bmp .docx .xlsx .xlsm
the document in that workspace       : paper.md
".md" appears in                     : affordances._TEXT_DOC_SUFFIXES, and
                                       in no other list in the codebase
`_text_documents`' Offer.tools       : ()
```

`reachable_tools` is a regex scan of the **rendered affordance block** for tool
names. With no offer naming `reproduce`, it never entered the reachable set,
and its specification was compressed out of the schema the model was shown. The
run did not decline the protocol; it was never offered one. **No precondition,
no prompt and no wording reaches a tool nothing established was reachable.**

A paper in plain text is a paper. That is the whole bug.

## 2.2 The rule, and why it is not the rule that was asked for

Asked for: *objective contains reproduce/replicate/paper/table/figure →
reproduction capability required.*

**MEASURED over the 273 recorded objectives in `.labrynn/labrynn.db`** (the
whole run history on this machine, not a sample):

| pattern | fires on | of which are reproductions |
|---|---|---|
| `\btable\b` | 6 | 1 |
| `\bpaper\b` | 1 | 1 |
| `\bfigure\b` | 1 | 1 |
| `reproduc` as a stem | 1 | **0** |
| the user's five nouns, unioned | **6** | 1 |
| **the grammar rule below** | **1** | **1** |

The five false positives, quoted from disk:

```
"Profile the attached table and tell me which instrument grew most."
"data/customers.csv is our customer table. Which variable is most associated
 with churn ...?"
"Build me the regional rate table and tell me which comparisons are safe ..."
"... keep an audit log ... so the work is reproducible and auditable."
```

Three of the five nouns are wrong. `table` is a database word, a furniture word
and a results word; `reproducible` is an adjective about one's own logging.
Routing on them puts the reproduction preamble in front of one run in fifty
that has no paper in it, and the vocabulary gate's own charter says a guard
that cries wolf is deleted by the next person it annoys.

### What actually separates them: grammar, in two shapes

```python
_REPRODUCTION_OBJECTIVE = re.compile(
    r"\b(?:"
    r"reproduc(?:e|es|ed|ing|tion)"          # the VERB, in verb forms only --
    r"|replicat(?:e|es|ed|ing|ion)"          # which is why `reproducible`,
    r"|recomput(?:e|es|ed|ing)"              # an adjective about the work,
    r"|re-?creat(?:e|es|ed|ing)"             # does not match
    r"|(?:reported|published|stated|claimed|quoted|printed)\s+(?:\w+\s+){0,2}?"
    r"(?:figure|value|number|result|statistic|estimate|table|coefficient)s?"
    r")\b", re.IGNORECASE)                   # a PARTICIPLE marking a number as
                                             # somebody else's
```

Shape 1 is a verb of reproduction. Shape 2 is a participial modifier —
*"its reported figures"*, *"the published estimates"*, *"the stated results"* —
which is what makes `table` admissible **inside** it (`the reported table`) and
inadmissible on its own.

### THE NOUN-SWAP TEST, run mechanically

The audit's rule: *dispatch on the question's GRAMMAR is admissible; dispatch on
its NOUNS is contamination; swap every noun for one from an unrelated domain
and check it still fires.* `test_the_noun_swap` is one template filled twice:

```
BEAM    "{the girder report} states its own {deflections} in {Table} {3}.
         Recompute them from {data/strain_log.csv} and report your figures
         beside its reported {deflections}."
TUBER   "{the yield note} states its own {tuber masses} in {Figure} {2}.
         Recompute them from {data/plot_lifts.csv} and report your figures
         beside its reported {tuber masses}."
```

Three templates x two fillings that share no noun, unit or verb of art:
`assert beam == tuber is True`. And the inverse, `test_the_pattern_holds_no_
domain_word_at_all`: strings made of **nothing but** domain nouns — girder,
weld, deflection, specimen / tuber, spacing, plot, lifter / payment, merchant,
fee, transaction / school, district, enrolment, cohort — all return False.
Nothing in the pattern is a subject word.

### Against the vocabulary tripwire, as instructed

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed**, before
the work and after every change. The tripwire's own criterion is *"whether a
general codebase could hold the token"*, and every token in the pattern —
`reproduce`, `replicate`, `recompute`, `recreate`, `reported`, `published`,
`stated`, `figure`, `value`, `result`, `estimate`, `coefficient` — is ordinary
research English that a tariff engine or an HR report could legitimately use.
None is a dataset name, a schema column or a benchmark's subject. The tripwire
would be right to refuse `panda_nuts`; it has nothing to say about `recompute`,
and the noun-swap test above is the check the tripwire cannot perform.

## 2.3 The second trigger, which needed no objective — and the negative result that shaped it

The first design was content-only: *offer the protocol when the harness's own
reading of a document yields figures.* **It was measured and rejected.**
`reproduce.candidate_report` returns figures for **4 of 4** README files on this
disk — Python version numbers, ports, line counts, test totals. Content alone
routes every project with a readme into the reproduction protocol. That is the
cry-wolf shape, found before it shipped rather than after.

What survives is narrower and structural: **a figure sitting under a Table or
Figure caption** (`Reported.source`, which `reported_values` already computes;
`Section N` is deliberately excluded, because prose numbers its sections and
papers caption their results). Measured over **423 markdown documents** in this
repository:

```
documents scanned                          423
with a figure under a Table/Figure caption   4
  ../docs/POSITION.md      (source: "section 1")   <- excluded by the label rule
  ../ledgers/BUILD_EVIDENCE.md                     <- this project's own ledger
  ../ledgers/BUILD_REPRO.md                        <- this project's own ledger
  workspace/p4-paper/paper.md                      <- the paper
```

Two triggers, both **fail-open**, both only ever ADDING `reproduce`:

1. the objective's grammar (§2.2), and
2. the document reports a labelled figure.

Either alone routes the measured case. Neither removes a tool on a miss — which
is the property `_objective_asks_for_relationship_map` was flagged SUSPECT for
lacking, and the reason it is not repeated here.

## 2.4 Where the clause goes, and why not in `Offer.tools`

`Offer.tools` is the **gate**: `build()` drops an offer whose tools the
receiving agent cannot call. Putting `reproduce` there would delete the whole
*"WHAT THE DATA MEANS MAY BE WRITTEN HERE"* line — this offer's older and
unrelated job, which exists because a run once invented a fee formula with the
manual sitting unread beside it — for every subagent whose allow-list refuses
`reproduce`. The module's docstring records that exact bug happening before,
to the credential line. So the clause is `extra` / `extra_tools`, which is
rendered only to a receiver that can act on it and dropped **on its own**
otherwise. Asserted:
`test_the_documentation_line_survives_a_receiver_that_cannot_reproduce`.

## 2.5 Measured end to end, on the real workspaces

Working tree at `2e80ddb`, against the actual `workspace/` directories the
field cycle used:

```
project     objective passed   `reproduce` in reachable_tools
p4-paper    no                 True     <- the measured failure, fixed
p4-paper    yes (task 3's)     True
p4-churn    yes (task 3's)     False    <- no document: nothing to reproduce
p4-churn    no                 False
```

`tests/test_reproduction_routing.py`: **25 passed, 1 xfailed (strict)**.

## 2.6 Cost, measured

The document scan is bounded to the first 5 text documents and the parse is
cached on a digest of the bytes, so it is paid once per distinct document and
not once per turn.

```
6 documents (5 x 22 KB notes + 1 paper)
  cold, first turn   : 589 ms
  every later turn   :   1.3 ms      <- what a prompt build actually pays
  of which MINE      :    11 ms per distinct document
                        (`reported_values`; `candidate_report`, already
                         called here at b19bea2, is the other 120 ms)
affordances.build on the real p4-paper workspace: 462 ms cold, 129 ms warm,
against 139-153 ms for p4-churn, which has no text document at all
```

The cold turn is the pre-existing `candidate_report` cost BUILD_REPRO measured
at 210 ms and accepted; my addition is ~9% of it.

---

# PART 3 — GATE 2, THE TWO-DOMAIN PROOF

Four vocabularies, none sharing a noun with another and none sharing one with
the field runs this came from.

**Item 6** — one generator, two namings, every behaviour parameterised over both:

```
KILN     firing_hours -> glaze_gloss     holding kiln_temp_c
ORCHARD  bloom_days   -> fruit_set_rate  holding chill_units
```

`stable`/`confounded`/`not_identified`, the block, the accusation, the six
phrasings, the honest answer, the adjudication and the refusal are each reached
in **both**. A pass on one and a failure on the other would mean a domain was
learned rather than an operation.

**Item 4** — two documents and two objective fillings:

```
BEAM   "Table 3. Deflection and endurance by weld class"  — peak deflection
       4.80 mm, 2,350,000 cycles
TUBER  "Figure 2. Mean tuber mass and set count by row spacing" — 812 g,
       9.40 tubers per plant
```

plus a third, `ORDINARY_NOTES` — working notes with numbers, a `Section 2`
reference and a phone extension — as the negative control that must NOT route.

No benchmark id, dataset name, column name or expected answer appears in either
module.

---

# PART 4 — VERIFICATION, NAMING THE CODE THAT RAN

**Working tree at `2e80ddb`**, with three other builders' uncommitted work also
in it.

| run | result |
|---|---|
| `test_the_identification_verdict_reaches_the_reader.py` (new) | **35 passed, 2 xfailed** |
| `test_reproduction_routing.py` (new) | **25 passed, 1 xfailed** |
| `test_no_benchmark_vocabulary_reaches_the_model.py` (Gate 1) | **7 passed**, before the work and after every change |
| every test file naming `adjudicate`, `multivariate`, `affordances`, `reachable_tools` or `identification` — 60 files, plus Gate 1 | **1,395 passed, 8 failed, 4 xfailed** (9 min) |
| the 5 non-pre-existing failures, re-run settled | **66 passed** — see PART 6 |

### The failures, isolated

**Reproduced identically in a detached worktree at clean `b19bea2` carrying
none of this change** (`grep -c identification_note app/engines/multivariate.py`
→ 0, `grep -c objective_asks_for_reproduction app/engines/affordances.py` → 0):

```
test_integration_wiring::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
test_integration_wiring::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
test_prompt_compression::test_every_schema_property_survives_compression
```

Pre-existing, and already on the record — BUILD_ROBUST recorded the first two
and BUILD_REPRO the third, both at `e3feaa3`. The first two matter most to
check, because they are `adjudicate`'s: they fail at the baseline with my branch
absent.

**NOT RUN: the whole suite in one pass.** Three other builders were on the box
and the last full attempt recorded in `ARCH.md` took 22 minutes on a quiet tree.
What was run is every file that names one of my four surfaces, plus the three
gates. A file outside that set that this change breaks would not have been
caught here.

---

# PART 5 — THE THREE PATCHES THAT ARE NOT MINE TO APPLY

All three are additive, all three are held behind `strict=True` xfails that go
from red to a hard failure the moment they land, and **the work above is tested
without them**. Two of the three are the general path for item 6; one is the
second trigger for item 4. **The measured failures of both items are closed
without any of them** — item 6 through the blocking adjudication (§1.4), item 4
through the caption trigger (§2.3).

### 5a — `agent_loop.py`, `AgentLoop._finish_test` — carry the verdict off the result

`tests_run` is the only run-level record of a test, and it keeps
feature/target/p_value/source. It drops the reversal verdict exactly as it drops
the robustness block (BUILD_ROBUST §1.3). Without this, a run with **no
pre-registered hypothesis** — where nothing calls `adjudicate` — has nowhere to
carry the verdict.

```python
         self.tests_run.append({
             "feature": feature, "target": target, "p_value": p_value,
             "source": "test_hypothesis",
+            "reversal": result.get("reversal"),                 # <-- add
+            "controls": list(result.get("controls") or ()),     # <-- add
         })
```

Held by `test_the_run_records_the_identification_verdict_it_computed`.

### 5b — `agent_loop.py`, the finish seam in `_run` — put the block on the answer

**FIRST at the seam**, before the reproduction report, the rate-clash note and
the adjudication refusal, so it scans the MODEL'S words and not the harness's
own appended boilerplate. Insert immediately above the comment
`# THE REPRODUCTION VERDICT GOES ON THE ANSWER`:

```python
                # WHAT THE COMPARISON COULD NOT SAY. MEASURED, FIELD PART IV
                # task 4: four `not_identified` verdicts in one run's step
                # observations, zero in its answer, and the answer then
                # asserted the one reading the verdict refuses. Appended by
                # the HARNESS after the model's words, and not a gate: it
                # blocks nothing, certifies nothing and changes no stop
                # reason, exactly like the rate-clash note below it.
                _ident = _mv.identification_note(self.tests_run, answer or "")
                if _ident:
                    result.answer = (answer or "") + "\n\n---\n" + _ident
                    answer = result.answer
```

`_mv` is `app.engines.multivariate`, already imported under that alias inside
two methods of this file; a module-level import or a local one both work.
Requires 5a to have anything to read.

Held by `test_the_harness_appends_the_identification_block_to_the_answer`.

### 5c — `affordances.py` is done; `agent_loop.py` must pass it the question

`build()` already takes `objective` and defaults it to `""`, so the objective
trigger is **inert** until the call site passes it. At the existing
`_affordances.build(` call in `AgentLoop._prompt`:

```python
         affordances = _affordances.build(
             self.project_id,
             tools=ACTION_SCHEMA["properties"]["tool"]["enum"],
             dataset_path=dataset_path or self.dataset_path,
             llm=self.llm,
+            # Read for its GRAMMAR only, and it can only ADD an offer.
+            # `reachable_tools(...)` two lines below already takes
+            # `objective` for the same kind of decision, so this is not a new
+            # input to the prompt -- it is the same one reaching the module
+            # that owns the answer, instead of a second opinion beside it.
+            objective=objective,
         )
```

`objective` is in scope: the `reachable_tools(...)` call immediately below
already passes it.

Held by `test_the_loop_tells_the_affordance_block_what_was_asked`.

---

# PART 6 — THE MEASUREMENT THAT WAS WRONG, AND WHY

Three of the eight failures in the 9-minute run were **artefacts of another
builder saving `agent_loop.py` while the run was in progress**:

```
XPASS(strict) test_the_run_records_the_identification_verdict_it_computed
FAILED        test_a_blocking_verdict_is_what_the_harness_appends_to_the_answer [x2]
FAILED        test_engine_discovery::test_the_failure_scan_sees_a_raise_it_is_not_told_about
FAILED        test_a_recovered_artifact_reaches_the_user::test_one_capability_...
```

`inspect.getsource(AgentLoop.blocking_adjudications)` returned the body of
`_finish_test`. A code object carries a line number; the file under it had
moved — `_finish_test` went from line 7411 to 7417 when commit `126b1b3`
landed mid-run. So an xfail that should have been red reported XPASS, and two
green tests reported red, from one cause.

`ARCH.md` already carries the rule this violates — *the code a measurement runs
must not change while the measurement is running* — and I could not enforce it,
because the file belongs to someone else who is working in it right now. So the
correction is on my side: **every source-scanning assertion in both new modules
reads the file from disk and slices it by `def <name>(`**, never by
`inspect.getsource` on a module object. Re-run settled: the two failures and
the XPASS are gone, and all four transient files give **66 passed**.

The real state of the three patches, read from disk at `2e80ddb`:

```
"reversal" in _finish_test              : False
"identification_note" in the finish seam: False
"objective" in the _affordances.build call: False
```

All three xfails are correctly red.

---

# PART 7 — WHAT STILL CANNOT BE ROUTED, AND WHAT THE VERDICT STILL CANNOT SAY

Stated so nobody trusts either further than it goes.

## Routing

1. **A reproduction objective with no document in the workspace routes
   nowhere.** `p4-churn` with task 3's objective: `reproduce` not reachable.
   This is deliberate — *every line must be true of this workspace at this
   moment*, and a workspace holding no paper cannot offer to check one — but it
   means "go and fetch this paper, then reproduce it" gets the protocol only on
   the turn after the fetch lands. Whether that costs a run is unmeasured.
2. **`_text_documents` is gated on `has_data`.** A workspace holding a paper and
   no dataset yet gets the acquisition block instead, and no reproduction offer.
   The gate is older than this change and the reason given for it is sound (two
   blocks competing for the first move); it was not re-examined.
3. **A paper that states its figures in prose and captions nothing** — no
   `Table N`, no `Figure N` — fails the caption trigger, and until 5c lands it
   fails the objective trigger too, because nothing passes the objective. After
   5c it routes on the objective alone. This is the largest remaining hole and
   it is one line wide.
4. **`.pdf` is still `_documents`' business** and that offer is unchanged. Two
   offers now name `reproduce`; they cannot contradict each other (both are
   additive) but they are two places to edit.
5. **Nothing measures whether the model then CALLS it.** Routing puts the tool
   in the reachable set and its specification in the schema. Every claim here is
   about reachability. The charter's step 9 says a re-run can show a fix crashed
   and never that it helped, and three tasks is this system's noise floor — so
   no re-run was performed and none is claimed.
6. **The 273-objective measurement is this machine's history, not the world's.**
   One reproduction objective in 273 is a thin base for a frequency argument.
   What it establishes solidly is the NEGATIVE — that the five-noun rule has 5
   false positives in the corpus that exists — and that is the claim the design
   rests on.

## The identification verdict

7. **Only `not_identified` is converted.** `confounded` still says "the control
   explains it", because that is what `confounded` means. If the threshold
   between them (`NOTABLE_FOCAL_VIF = 10`) is in the wrong place, this delivers
   the wrong word confidently — and that threshold was not examined, let alone
   measured, by this work.
8. **The accusation is a text scan and text scans miss.** Six phrasings are
   asserted; a seventh exists. The BLOCK is unconditional and does not depend on
   the scan, so a miss costs the accusation paragraph and not the verdict — but
   an answer can still read as a null with the contradiction sitting below it,
   and a reader who stops at the model's words gets the wrong impression.
9. **The pair test can be fooled in both directions.** A sentence about an
   unrelated column whose name shares a 4-letter part (`rate`, `size`, `time`)
   can be quoted wrongly; a sentence that refers to the pair only by pronoun
   ("it disappears once we adjust") is not quoted at all.
10. **PATH B needs a pre-registered hypothesis.** A run that calls
    `test_hypothesis` without `record_hypothesis` calls nothing in `adjudicate`,
    so the blocking route is silent and only 5a+5b carry the verdict. How often
    that is the case is not measured.
11. **`not_identified` still says nothing about whether the effect is real.**
    It says this comparison cannot decide. The unadjusted estimate may be
    right, the control may be the whole story, or neither — and nothing here
    adjudicates that, because nothing can from these rows. That is the point,
    and it is also the limit.
