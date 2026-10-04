# FIELD_09 — AGENT A, FIELD AUDITOR (2026-10-04). Round 3, after the user's review.

Traces only. **No fix is proposed and nothing under `app/` or `frontend/` is
written by this seat.** I own `backend/scripts/benchmarks/field09/**` and this
file. Start commit `f8be049`.

The user has reviewed the product and named the next fix: **answer composition
quality**. This file measures what a reader actually holds, whether the missing
material already exists somewhere, and whether `f8be049` closed the template
echo.

---

## GATE 3 — THREE QUESTIONS, COMMITTED BEFORE ANY PROBE CODE

**Q1. On fresh live runs of four different shapes (a single figure, a per-group
breakdown, a comparison, a failed/partial run), how many of the four slots does
the reader hold — and is `next step` the single missing slot every time?**

PREDICTION: **2 of 4 on the finished shapes** (answer + evidence; caveat and
next step both absent), **3 of 4 on an adjudicated run** (the harness's own
verdict supplies the caveat), and on a **partial** run the slot that is missing
is **ANSWER**, not next step — the reader holds a harness document. So I predict
FIELD_08's "the shape is not scrambled; one slot is absent" is **too strong**:
which slot is missing depends on the door the run left by, and the fix therefore
cannot be a single appended sentence.

**Q2. For an answer that lacks a slot, does the material for that slot already
exist in that run's own persisted record? Per slot, naming the producer.**

PREDICTION, per slot:
* EVIDENCE — **YES, always.** The figures are in the step rows and in the
  grounded claims; 252 of 252 grounded claims carry a `supporting_ref`.
* CAVEAT — **YES on a run with a gate verdict or an obligation** (`blockedBy`,
  `obligations`, both already in the output node's attrs), **NO on a clean
  complete run.** The clean run has nothing to caveat with because nothing
  refused anything.
* NEXT STEP — **NO on a complete run.** `partial_report.next_action` derives
  from a plan step the loop classified as an UNEXPLAINED abandonment, and a
  complete run has none; `conclude.NEXT_CAPABILITY_PRODUCER` refuses to publish
  the 42.9% signal as a value. So I predict the "recorded but unrendered"
  hypothesis is **TRUE for the runs that stopped and FALSE for the user's own
  case**, and that `partial_report.build` on a complete run returns a nearly
  empty report. If so, a reader is the wrong build for the user's complaint.

**Q3. Is the `f8be049` template echo gone on a live near-miss recovery run?**

PREDICTION: **YES, the pipe-delimited form is gone.** And a second prediction
against the commit message that fixed it: the figures were **never lost**. I
expect the echoed answer to end in the correct per-group means, which would make
"the per-bay means it had correctly computed were gone" wrong — what the reader
lost was the PROSE, not the numbers. I therefore predict the fix moves that
answer from 1 slot to **2 of 4**, and that composition quality is unchanged by
it.

Scored at the end of this file.

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**SKEP** (`skeps.csv`) and **CULLET** (`cullets.csv`). Every identifier
`grep -riw`'d against all of `ledgers/`, `backend/tests/` and
`backend/scripts/` BEFORE any probe existed — **0 hits each**:

    skeps.csv   skep_id skep_row wax_purity_pct comb_weight_kg cure_days
                drawn_on  Marlhanger Quillet Brandreth
    cullets.csv cullet_id melt_bay silica_pct frit_mass_kg anneal_hours
                melted_on  Culverhay Snapehill Trowbarrow

REJECTED as already spent (non-zero): `apiary` (48), `glasshouse` (17),
`limekiln` (12), `cooperage` (15), `kiln` (65), `retting` (10), `fulling` (6),
`withe` (5), `flax` (4), `scutch` (3).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, and no domain
word of mine reaches `app/` — this seat writes nothing there.

---

# RETARGET, MID-SESSION

The user replaced the stopping milestone while this ran
(`MILESTONE_DEFENSIBLE_DELIVERABLE_V1`, `5a7f9cf`), and this seat now owns its
**acceptance test**. Gate 3's three questions above were committed before any
code and are scored as written; a fourth, committed late and marked as such, is
scored beside them.

**Q4 (committed after the retarget, before `p2_acceptance.py` ran).** Does the
acceptance run pass all eight conjunctive post-restart checks, and which of the
six unmeasured items hold? PREDICTION: **FAIL**, on "the user does not need
another prompt" and on "final answer is readable"; items 3 and 4 HOLD; item 2
holds at the file level and fails at the column level.

## THE LIVE CORPUS DID NOT MOVE

`scripts/benchmarks/field05/corpus.py`, before and after every live run:

    projects 275  runs 292  steps 430  messages 557
    run_nodes 4017  run_edges 6029  plans 34  gate_results 134
    status: complete 219 / partial 38 / failed 35

Identical. Every live run went to `%TEMP%\labrynn-field06-field09-*`, and
field06's `assert_isolated()` is REUSED by path.

**AS SHIPPED, NOT REPAIRED.** `p3_silence.repair_adapter` reported
`applied: false - the pydantic-v1/v2 Field mismatch is no longer present` on
every run. The provider was verified by a **per-process nonce**, never by a
flag: `PONG-CBAFD5C1`, `PONG-C7372E13`, `PONG-25B6D050`, `PONG-99673D71`, each
echoed back verbatim. These are the first "as shipped" live figures in this
round.

**A CONFOUND I DID NOT CONTROL.** `ps -W` showed four other `backend/.venv`
python processes (the dev API among them). Wall-clock figures are upper bounds
under unknown concurrent load.

---

# THE HEADLINE: THE DELIVERABLE WAS BUILT, WRITTEN TO DISK, AND REACHED NOBODY

    Failure:  the run computed the exact table the request asked for, wrote it
              to the workspace, and the user holds a sentence ending in a colon
    Layer:    artifact delivery / verification gate / answer composition

The acceptance ask, verbatim, on a four-file messy workspace with no dataset
declared. Run `run-01369313`, domain SKEP, driven through
`api/workflows.run_agent_execution` - the function `POST /{id}/agent` runs.

**Step 8 did the work.** `transform_data`, its own observation, read cold:

    args    {"path": "data/skep yields (final) 2.csv",
             "ops": [{"op":"aggregate","by":["skep row"],
                      "agg":[{"column":"Wax Purity %","value":"mean"}]}],
             "output_path": "data/agg_wax_purity_by_row.csv"}
    obs     result[3]{skep row,Wax Purity %}:
              Brandreth,95.75
              Marlhanger,92.675
              Quillet,87.875
            rowsIn 12  rowsOut 3
            outputPath ...\data\agg_wax_purity_by_row.csv
    filesWritten   None          <-- THE RECORD SAYS IT WROTE NOTHING

Those three figures are correct to the digit - this probe declares the truth
independently in `DOMAINS[...]["truth"]` and its `demo()` asserts it. The file
is on disk, 75 bytes, confirmed by `rglob` after restart. And:

    graph `file` nodes for this run, minus the staged inputs : []
    agentAction.filesWritten, over all 10 step rows          : []

**So the deliverable exists and no reader can find it.** `transform_data`'s
`output_path` registers no file node - V1's criterion 10 named this; this is
what it costs the acceptance test.

**Step 9 then tried to hand the figures over, and the gate refused it.** The
finish payload, read cold off the step row:

    Dataset contains 12 rows and 6 columns, all values present and ordered by
    the date in *drawn on*.
    No statistically significant association was found between any predictor
    and *drawn on* in this sample (p > 0.05 for all tests).
    Aggregated mean Wax Purity % by skep row:
    <<<LABRYNN_RESULT>>>{"measure":"mean","of":"Wax Purity %","by":"skep row",
      "group":"Brandreth","value":95.75,"unit":"%","n":4}<<<END>>>
    <<<LABRYNN_RESULT>>>{..."group":"Marlhanger","value":92.675,...,"n":4}<<<END>>>
    <<<LABRYNN_RESULT>>>{..."group":"Quillet","value":87.875,...,"n":4}<<<END>>>

    Caveats: the sample size is very small, limiting statistical power. ...

    observation:
    FINISH REFUSED by the evidence gate (the harness, not you). Your answer
    contains 3 claim(s) that nothing this run measured supports:
      - ungrounded: 'all' quantifies over the whole population...
        HERE: Dataset contains 12 rows and 6 columns, >>>all<<< values present
      - ungrounded: 'all' quantifies over the whole population...
        HERE: ...05 for >>>all<<< tests).
      - ungrounded: 'trends' describes change over time, but the evidence
        covers no time point(s); a single snapshot cannot show a trend

**Three refusals, and not one of them is about a figure.** Two are the word
`all` in "all values present" - a profiling fact the harness itself measured
(`nullCount 0` on every column) - and one is the word `trends` in a caveat the
model wrote against itself. The answer carrying the result blocks, the correct
means, the n per group and a caveat was thrown out over vocabulary, and the
model's next attempt is what the user holds:

    ... A useful descriptive summary is the mean Wax Purity % by skep row:

    **Next steps**
    1. Acquire a larger dataset that includes a churn or failure outcome.
    ...
    4. If the goal is to forecast churn, consider adding temporal features and
       using test_precedence to assess lead-lag relationships.

    These recommendations are grounded in the current data and the results of
    the performed analyses.

**The table is announced and absent.** The sentence ends in a colon.

### Real-user equivalent

The analyst asked for a table, the harness computed the table, and the analyst
has a colon. To get the numbers they must ask again - which is the milestone's
one new FAIL condition, reached not because the work was not done but because
three separate layers each dropped it: the writer filed no artifact, the gate
refused the answer that quoted it, and the retry dropped the figures to get
past the gate.

### Not allowed fixes

* Do NOT relax the `ungrounded` check for `all` / `trends` by name. A
  vocabulary exemption list is the deny-list shape `api/workflows.py:54`
  records costing a leak. The defect is that a REFUSED FINISH gets no second
  path to the artifact it already wrote - not that the words are allowed.
* Do NOT render `<<<LABRYNN_RESULT>>>` blocks from a refused step.
  `store.is_admissible_step` and `43330f8` settled that: 33 of 33 such blocks
  in the live corpus are `groundingKind` present-and-empty, i.e. correctly
  refused, and rendering them re-creates a measured defect.

---

# THE ACCEPTANCE TEST, SCORED. FAIL - best run 5 of 8.

Three live runs of the milestone's ask, verbatim, two domains. The eight checks
are conjunctive on ONE run, so the best run is the score.

| run | domain | steps | wall | 8 checks | failed |
|---|---|---|---|---|---|
| `run-6fde7b37` | SKEP | 4 | 45.4 s | **4 / 8** | artifact - answerReadable - gateClean - noSecondPrompt |
| `run-01369313` | SKEP (real table newest) | 10 | 121.9 s | **5 / 8** | artifact - gateClean - noSecondPrompt |
| `run-15f1976f` | CULLET (real table newest) | 7 | 156.3 s | **3 / 8** | artifact - answerReadable - gateClean - progressVisible - noSecondPrompt |

Every check is read COLD, in a separate process, off
`%TEMP%\labrynn-field06-field09-<tag>\.labrynn\labrynn.db`, with no provider.

**`gateClean` fails on all three for the same reason: there is no gate verdict
at all.** `gate` is `None` on the output node of every agent run, and
`gate_results` holds no row for them. An absent verdict is not a clean one, and
after restart nobody can tell whether the gate ever ran.

**`artifactOrExplicitRefusal` fails on all three.** Nothing was written, and
the explicit-refusal half has no producer on this route: `43330f8` shipped the
counted refusal sentence into the CHAT reply (`api/projects.py`), and an agent
run's `answer` never carries one. MY OWN MEASUREMENT FAULT, recorded because it
changed the score by one check on two runs: the first pass counted every
`file`/`dataset` graph node, which passes on the input the user uploaded. The
probe now subtracts the staged inputs.

---

# THE FILE CHOICE IS POSITIONAL, NOT CONTENT-DRIVEN. ITEMS 2 AND 3.

    Failure:  the run profiles the file at the top of the listing and never
              opens another, including the note that states the question
    Layer:    planner

`workspace_tools.list_files:401` sorts **newest first**. Staged in the order
main / stale / note / other, the newest file is the 3-row decoy from the other
domain - and run `run-6fde7b37` spent all four of its steps on it:

    0 profile_dataset  {"path": "data/cullets.csv"}
    1 screen_leakage   {"path": "data/cullets.csv", "target": "melted_on"}
    2 rank_signals     {"path": "data/cullets.csv", "target": "melted_on"}
    3 map_relationships{"path": "data/cullets.csv"}

and concluded, as a `complete` run:

    The available cullets dataset contains only three observations, which is
    far too small to support any statistically valid analysis of churn
    predictors ... To proceed, you would need a larger, more complete dataset
    that includes the relevant variables (e.g., monthly usage, tenure,
    promotional offers, churn outcome) ...

The 12-row table was two files away. **THE CONTROL** - the same task with the
real table written LAST, so it is newest - profiled the right file on the first
step, in both domains. So this is not "it picked the wrong file", it is **"it
picks the first file"**, and those need different fixes.

**`list_files` was never called on any of the three runs, and
`data/field_notes.txt` was never opened on any of them.** The note says, in
plain English, which row draws the purest wax and that the `*_old` file is a
partial extract not to be used. Item 3 - "inspect the available data/files
before deciding what to do" - fails three times out of three, and the stale
near-duplicate was never compared with anything.

---

# THE TARGET IS THE DATE COLUMN, SO THE ANALYSIS IS VACUOUS. ITEM 4.

    Failure:  `targetCandidate` selects the date column, and every statistical
              engine then runs against it and correctly finds nothing
    Layer:    engine logic / planner

Three runs, three domains' worth of columns, one choice every time:

    run-6fde7b37  target "melted_on"   (a date)
    run-01369313  target "drawn on"    (a date)
    run-15f1976f  target "melted on"   (a date)

Every answer's central sentence is a consequence of it: *"no statistically
significant association between any of the predictors ... and the target *drawn
on*"*. The question in the note is a group mean, which needs no target at all.
Item 4 does not fail at the engine - `screen_leakage`, `rank_signals` and
`map_relationships` are reasonable picks - it fails one level up, at what they
were pointed at.

---

# A FABRICATED SUBJECT REACHES THE FINAL ANSWER, FROM THE PRE-REGISTERED PLAN

    Failure:  the plan pre-registers a hypothesis about a subject that appears
              in no file and in no user word, and the answer reports on it
    Layer:    planner

`churn` appears in two of three final answers. It is in neither domain, neither
file, nor the ask. Its source, read off the workspace after restart
(`research_direction.labrynn`):

    "hypotheses": [{
      "key": "plan-h1",
      "hypothesis": "Feature X has a statistically significant positive
                     association with churn.",
      "falsifier": "The association between X and churn is not statistically
                    significant (p>0.05) after adjusting for multiple
                    comparisons.",
      "source": "plan", "registeredAtStep": -1, "tested": false }]

and the answer dutifully reports: *"The target column is drawn on, a date
field, not a churn indicator, so the pre-registered churn hypotheses cannot be
tested on this data."* The same plan's step 6 is
`summarise - "Compile cleaned data, results, visualizations, caveats, and next
steps into a report"`, `executed_at_step: null`. **The plan contained the
deliverable step and it never ran.**

This is not a hardcoded string - `grep -rn churn app/**/*.py` finds it only in
comments and docstrings about past defects. It is model-authored, at plan time,
for a request that states no outcome, and it then steers the whole run. A third
party reading that answer sees Labrynn analysing something the user never
mentioned.

---

# ITEM 1 FAILS ON THE MILESTONE'S OWN ASK, AT A SECOND STYLE RULE

    Failure:  the model asked a structured clarification; one empty optional
              field threw the whole question away
    Layer:    tool contract

The same ask on the chat route, run `c1`, one user message:

    clarifyAsked        False
    clarifyOptions      []
    clarifyRefused      "refusing to ask without saying what could not be
                         determined. A question with no stated blocker is a
                         conversational tic, and the user cannot tell whether
                         answering it will change anything."
    proseQuestion       ''                      <-- nothing carried the turn

`app/engines/clarify.py:123-127`: `ClarifyQuestion.validate` raises when
`because` is empty, and the caller discards the question, its header and all of
its options. **This is the SECOND instance of one defect at a second line** -
FIELD_08 found `clarify.py:141` discarding a whole question over an authored
"Other" label. A fix at 141 does not cover 123, and 123 is the one that fires
on the request building stops on.

And what the user holds instead, in full - 210 characters:

    No files are present in this workspace - none were uploaded.

    Nothing has been measured in this workspace yet, so there was nothing to
    check this answer against. Treat it as unverified rather than as a finding.

Four files were in `data/`. **`grep -n "list_files|workspace_tree"
app/api/projects.py` returns nothing: the chat route never lists the
workspace.** It answers "what have you got" from the project row, and a file the
row does not name does not exist to it. `workspace_tools.list_files` has no
caller on that route at all - the "route with no caller" shape, in the one place
a user starts.

DECLARED: my staging deliberately leaves `datasetPath` unset, because a run
handed the right path has recovered from nothing. A real single-file upload sets
it. The defect class - the chat route cannot see the disk - stands regardless,
and "I uploaded several messy files" is exactly the case it misses.

### Item 10, "refuse without sounding broken"

Three refusals, quoted, for whoever builds this:

* 64 characters, run `run-15f1976f`, after 7 steps and 156 seconds on the
  correct file: **"I could not determine the main question from the available
  data."** The question was in `field_notes.txt`, unopened.
* the chat reply above: *"Treat it as unverified rather than as a finding."*
  Correct, and it reads as an error.
* V1's `unanswerable` + "check the dataset is attached and readable" - still the
  shape. `run-6fde7b37` is `complete`/`unanswerable` and its answer prescribes
  acquiring data about `churn`.

---

# ITEM 9 AND THE DECISIVE QUESTION: THE SLOTS, AND WHETHER THE MATERIAL EXISTS

`p1_slots.py` scores every answer in the live store twice from the same bytes -
what the ANSWER holds (field08's `p5_answer_shape.shape`, imported, blind spots
inherited) and what the RECORD holds (`partial_report.build` re-run against the
same graph, plus the output node's own attrs). n = 134.

    slot present in the answer   answer 96  evidence 100  caveat 51  next 15
    producer HELD material       --         evidence 116  caveat 124 next 54
    RECORDED BUT UNSAID          --         evidence  29  caveat  77 next 51
    four-section report PERSISTED on 0 of 134

    by door:
      complete n=71  slots a71 e42 c26 n1   unsaid e29 c39 n36
      failed   n=25  slots a25 e20 c11 n0   unsaid e 0 c14 n10
      partial  n=38  slots a 0 e38 c14 n14  unsaid e 0 c24 n 5

**THE MATERIAL EXISTS, and my own Gate-3 prediction that it would not is
REFUTED by my own probe.** I predicted `next` would be empty on complete runs
because `next_action` needs an unexplained abandonment. It fires on **36 of 71
complete runs**. 51 of 134 answers are missing a next step the harness already
derived.

**AND RENDERING IT VERBATIM WOULD NOT HELP, which is the second half nobody has
said.** What `partial_report.next_action` actually holds, quoted off three
complete runs:

    {"text": "A planned step selected screen_leakage and nothing in this run
              called it. Re-run and take that step.",
     "source": "run_graph.obligations: the filed plan's own action field, where
                agent_loop._abandonment_reason returned unexplained"}

    {"text": "A planned step selected run_python and nothing in this run called
              it. Re-run and take that step."}      <-- on an answer that says
                                                        the column is absent

That is the harness's plan bookkeeping, not an analyst's next step. Put in a
deliverable the user is meant to forward, "Re-run and take that step" naming an
internal tool is item 10 one level out. The slot is **derived, unstored,
unrendered, and not yet in the user's vocabulary** - three different problems,
and a reader alone fixes only the middle one.

**THE BRIEF'S PREMISE FOR THIS BUILD IS WRONG, and it changes the build.** I
was told `partial_report.build` composes the four-section document the user
sees, at 2,388-7,104 characters. It does not. There are **two** composers:

    agent_loop.py:8198    "PARTIAL RESULT - N measuring step(s)" / WHAT WAS
                          MEASURED / STILL OPEN    <- this is what the user
                          holds, it IS `result.answer`, 2,388-7,104 chars
    partial_report.py:631 WHAT WAS ESTABLISHED / WHAT REMAINS OPEN / WHY IT
                          STOPPED / NEXT ACTION    <- built on every door,
                          persisted on 0 of 134 runs, rendered by nothing

The second is the one with the four headings and it has never reached a user.
It is also not persisted - `to_dict()` carries `partial` (`agent_loop.py:5058`)
but `run_graph.record_result` does not write it, so after restart it must be
**recomputed**, which `p1_slots` does. Whoever builds the reader is building a
recomputation, not a lookup, and that is a different reachability argument.

MY OWN MEASUREMENT FAULT, recorded because its first pass read as a finding:
`state_root()` is `$LABRYNN_STATE_DIR/.labrynn`, not `$LABRYNN_STATE_DIR`.
Writing the audited copy to the variable's own value made `store` create a fresh
database one directory down, `load_run_graph` returned 0 nodes, and the probe
reported "0 established, 0 open on all 134 runs" - which I almost reported as
`partial_report.build` being empty on every persisted run. The destination is
now asked for, and the copy asserts its own row count.

### And criterion 6 is NOT the binding constraint

Run `run-01369313`'s answer carries **all four slots, in order, 1,061
characters, not a harness document** - it passes V1's criterion 6 outright. It
is still not a deliverable anyone could forward: the table is a colon, the
subject is fabricated, and an internal tool name is in the next steps. The
user's named next fix is real and it is not sufficient; **a better composer
would have written a more persuasive wrong answer.**

---

# ITEM 12, PROGRESS

Captured frame by frame with wall clock, on the product's own emitter.

    run-6fde7b37   45.4 s   15 frames   largest silence 14.7 s
    run-01369313  121.9 s   33 frames   largest silence 25.0 s
    run-15f1976f  156.3 s   24 frames   largest silence 49.6 s

Event names, all three runs: `connected`, `context_usage_updated`,
`finding_added`, `step_created`, `tasks_updated`, `workflow_completed`. The
49.6-second silence fails the check. Under the declared concurrency confound
these are upper bounds, and that is the one place it matters.

---

# ITEMS 7 / 13 AND ITEM 14, WHAT HELD

* **Steps persist and survive restart: 3 of 3 runs**, read cold in a separate
  process - 4, 10 and 7 rows with their tools and arguments intact. The
  strongest result in this file, as it was in FIELD_08's.
* **Evidence refs: partial.** `evidenceCount` 5 / 10 / 4, so the check passes.
  Per CLAIM it does not: `claims 2 withRef 0`, `claims 5 withRef 2`,
  `claims 1 withRef 0` - **2 of 8 claims across the three runs carry a
  supporting ref.** The milestone's standing mapping carries over "252 of 252
  grounded claims"; on these runs most claims are not grounded claims, which is
  a different and weaker fact than the mapping reads as.
* **No harness text leaked into any of the three answers** (`_HARNESS_TO_MODEL`
  markers, 0 of 3). But `run-01369313` ends its next steps with *"using
  test_precedence to assess lead-lag relationships"* - an internal tool name in
  the user's deliverable, which the marker list does not cover and a third party
  would read as leakage.
* **Item 14, "what did you use":** `run-6fde7b37` names `data/cullets.csv` as
  what it used, truthfully - and that is the wrong file. Verifiability without
  file selection told the user, correctly, that the harness analysed the decoy.

---

# f8be049 RE-MEASURED INDEPENDENTLY. THE ECHO IS GONE.

Driven live through field08's own `p6_milestone.py nearmiss` - reused by path,
not retyped, so the case is the one the user reported. `PONG-0601` echoed,
`is_mock False`, adapter repair `applied: false`.

BEFORE, the bytes the user actually saw, recovered from the store their review
wrote (`%TEMP%\labrynn-field06-field08-nm`, run `loop-3de01f6f80`, 129 chars):

    answer: set | about liquor_degrees, tanyard bay | as a mean | per tanyard
    bay: Linthwaite: 41.625, Shalbourne: 43, Wrayholt: 41.5

AFTER, at `f8be049` (101 chars):

    The mean liquor degrees per tanyard bay are:
    - Linthwaite: 41.625
    - Shalbourne: 43.0
    - Wrayholt: 41.5

**AND A CORRECTION AGAINST THE COMMIT THAT FIXED IT.** Its message says *"the
per-bay means it had correctly computed were gone and the template came back
instead."* The figures were **never gone** - they are in the echoed string,
after the template, correct to the digit. What the reader lost was the prose
frame, not the numbers. The fix moves that answer from 1 readable slot to **2 of
4** (answer + evidence; no caveat, no next step), which is exactly the shape of
the user's own 2-of-4 integration answer, recovered from the same review:

    The mean liquor degrees per tanyard bay are:
    - Shalbourne: 43.0
    - Linthwaite: 41.625
    - Wrayholt: 41.5
    The bay with the highest mean liquor degree is Shalbourne.

So `f8be049` closed a real regression and **did not move composition quality**.

---

# agent_loop.py:13101 - CONFIRMED, AND CLOSED BY ANOTHER SEAT

Confirmed at `f8be049` before the fix landed:

    tests/test_two_producers_one_sentence.py
      test_a_refusal_that_enumerated_routes_files_them
      test_a_refusal_that_enumerated_nothing_files_nothing
    -> 2 failed, 30 passed
    AttributeError: 'AgentLoop' object has no attribute 'run_id'
    raised at agent_loop.py:13101, inside `_persist_step`'s own `except`

**What the handler was trying to report:** `logger.exception("could not persist
step %s of run %s", step.index, self.run_id)` - that `store.append_step` had
failed for this step. It dereferenced `self.run_id`, which is what the body it
caught had already failed on, so it re-raised the same error and the docstring's
promise ("A ROW MUST NOT KILL A RUN, which is why the whole body is guarded")
was false on exactly the failure it was guarding.

**No real run hits it.** `self.run_id` is assigned unconditionally at
`agent_loop.py:5499` in `__init__`; the thirteen files that reach
`_persist_step` without it all construct `AgentLoop.__new__(AgentLoop)` and are
all under `backend/tests/`. Exposure in production: zero. Green at `d3f9a94` -
32 passed. Not my fix and not re-litigated.

---

# GATE 3, SCORED

**Q1 - how many slots on fresh live runs, and is `next step` the single missing
one? PREDICTION WRONG on the count, RIGHT on the shape.** I predicted 2 of 4 on
finished runs. Measured: **4 slots on two of three runs** (one in order, one
not) and 2 on the third. Fresh answers carry far more of the shape than the
historical corpus's 1-of-133 - because the corpus is historical and composition
has moved. I was RIGHT that the missing slot varies by door (`run-15f1976f`
lacks evidence and next; the corpus's 38 partial runs lack ANSWER), so
FIELD_08's "one slot is absent" is too strong. And the finding neither of us
predicted: **a run can pass criterion 6 outright and still be undeliverable.**

**Q2 - does the material exist, per slot? REFUTED on the slot I was most
confident about, by my own probe.** I predicted `next` would be absent on
complete runs; it is present on 36 of 71. Caveat: 77 of 134 recorded and unsaid.
RIGHT that evidence is always held. The prediction I should have made and did
not: that what `next_action` holds is a tool name and a re-run instruction, so
the reader is necessary and not sufficient.

**Q3 - is the echo gone? RIGHT, on both halves**, including the secondary
prediction that the figures were never lost and that the fix would leave
composition at 2 of 4. This is the only one of the four I called cleanly.

**Q4 (late-committed) - FAIL, and on the checks I named.** RIGHT that the
acceptance test fails and that `noSecondPromptNeeded` and `answerReadable` would
be among the failures. WRONG about items 3 and 4: I predicted both HOLD and
**both fail**, 3 of 3 runs - nothing inspects the workspace and the target is the
date column every time. WRONG about item 2's level: I predicted it holds at the
file level and fails at the column level. It fails at the FILE level - the run
does not recover from a name, it takes the newest entry - while the messy COLUMN
names (`Wax Purity %`, `comb weight (kg)`, `drawn on`) were handled correctly
throughout, including through `transform_data`'s aggregate. The messiness I
thought would break it was the half that worked.

---

# WHAT I COULD NOT REPRODUCE, AND WHAT I REFUSED

* **REFUTED: "`partial_report.build` composes the four-section document the user
  sees, 2,388-7,104 characters."** Two composers; the one the user sees is
  `agent_loop.py:8198` with different headings; `partial_report`'s is persisted
  on 0 of 134 runs. The brief's premise for the build is wrong.
* **REFUTED, my own prediction: the next-step material does not exist on
  complete runs.** It exists on 36 of 71.
* **CORRECTED: `f8be049`'s own commit message** - the figures were not lost.
* **NOT REPRODUCED: the template echo.** Gone, live, at HEAD.
* **REFUSED to score `answerReadable` by my own marker lists in anything under
  `app/`.** They are a reporting instrument with three declared blind spots.
  `run-6fde7b37` has all four slot TYPES and is about a dataset the user never
  uploaded; no marker list can see that.
* **REFUSED to propose a fix.** Nothing under `app/` or `frontend/` was written
  by this seat. `agent_loop.py`, `partial_report.py`, `conclude.py`,
  `clarify.py`, `workspace_tools.py`, `api/workflows.py` and `api/projects.py`
  were READ.
