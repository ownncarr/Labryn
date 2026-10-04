# BUILD_DISCOVER — AGENT B, HARNESS ARCHITECT, charter DISCOVER (2026-10-04)

Milestone items owned: **1** (ask one useful clarification), **2** (recover from
wrong/missing names), **3** (inspect the available files before deciding).
Brief: `ledgers/FIELD_09.md`, with `ledgers/FIELD_08.md` for the first instance
of the clarify defect.

Files this seat owns and may write: `app/engines/clarify.py`,
`app/engines/understanding.py`, the file-listing path
(`app/engines/workspace_tools.py` — `list_files:400`, `workspace_tree:869`,
`_fields_of:803`), `tests/**` it creates, and this ledger. `agent_loop.py`,
`api/**`, `frontend/**`, `antihallucination.py`, `partial_report.py`,
`conclude.py`, `run_ledger.py` belong to other live seats; where a fix lands in
one of those, the patch is written into this ledger verbatim and not applied.

Start commit `5bcb0b3`.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**NITREBED** (`nitrebeds.csv`) and **FELLMONGER** (`fellmongers.csv`). Every
identifier `grep -riw`'d three ways — against `ledgers/`, `backend/tests/` and
`backend/scripts/` — and then a fourth time repo-wide, BEFORE any probe or test
existed. **0 hits each:**

    nitrebeds.csv    nitrebed_id crust_bed nitrate_pct lixiviate_mass_kg
                     leach_hours raked_on   Quarmby Fenwold Durnholt
    fellmongers.csv  fellmonger_id scud_shed grease_pct pelt_mass_kg
                     lime_hours pulled_on   Brackmoor Cadgwith Oxhey

REJECTED as already spent (non-zero, repo-wide `-riw`): `fleece` (6 —
BUILD_FORMALIZER, BUILD_RELEVANCE ×2, BUILD_SCINOTATION,
`test_the_objective_reaches_a_reader.py` ×4), `staithe` (3 — BUILD_PERSIST2,
`test_a_file_the_harness_wrote_is_not_filed_as_raw_input.py` ×2), `marlpit`
(field06 `p_d_deliberation.json`, dozens), `drying_days` (8 — uptake runs +
`pugmill_output.csv`), `burn_hours` (3), `fired_on` (1 — BUILD_RELEVANCE).
`pulling` occurs 3× as ordinary English prose (`store.py`,
`relationships.py`, `inbox/WARDEN.md`) and never as an identifier; the column
was renamed `scud_shed` anyway so the `-iw` grep for it is clean at 0.

The two domains share no word with each other, and nothing here is a word the
brief lists as spent this week (SKEP, CULLET, COPPERSMITH, WITHE, BRINE_PAN,
SHEARHULK, DIPPING_RACK, FYKE).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` must be green
INCLUDING COMMENTS after every commit of this seat. No domain word above may
appear anywhere under `app/`.

---

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY CODE

Committed in this commit. No probe, no test and no source edit exists yet.
Scored at the bottom of this file.

**Q1. Does the harness actually fail to look at the workspace — claim A — or
does it look and fail to discriminate?**

PREDICTION: **claim A is HALF REFUTED.** `list_files` was indeed never called
as a STEP, which is what FIELD_09 measured, but the workspace listing reaches
the model anyway on every single turn: `agent_loop.py:12232` computes
`tree = wt.workspace_tree(self.project_id)` into the compiled prompt, and
`affordances.build` calls `wt.list_files(project_id)` in-process as well
(`affordances.py:1083`). So `data/field_notes.txt` was NAMED in front of the
model on all three runs and was never opened. I therefore predict the defect is
not "the harness never enumerates" but **"the enumeration carries no fact that
separates the candidates"**: I expect the tree for that four-file workspace to
show, per file, a path, a byte count, and — only for `.csv`/`.json` —
field names; **0 row counts, and nothing at all for the `.txt` note**, whose
annotation comes back `""` because `_fields_of` handles only tabular suffixes.
If that holds, the lazy fix is in the listing's CONTENT, not in forcing a tool
call, and "make the agent read every file" is refused on both cost and
measurement grounds.

**Q2. Of the clarify rules that can discard a whole question, which actually
fire, and how many are repairable without inventing anything?**

PREDICTION: **≥ 80% of discarded questions are repairable by form alone.**
`Question.validate` holds nine rules. I predict the two that fire in the field
are the two FIELD_08 and FIELD_09 each caught — the blank `because`
(`clarify.py:123`) and the authored "Other" label (`clarify.py:141`) — and that
both are FORM objections to a question whose text and remaining options are
intact and usable. I predict the fabrication guard (an option naming a column
the data does not have) fires on **0** of the live corpus, which would make the
one rule that is genuinely a safety rule the one rule that never fires, while
the two that cost whole questions are cosmetic. I also predict the corpus
cannot answer this directly — `Understanding` is not persisted; only the
`clarify_pending` journal (`store.save_socratic`, kind `clarify_pending`) is,
and by construction it holds only the questions that PASSED — so the honest
frequency is low-n and I expect **fewer than 10 recoverable refusal records in
the whole store.** If so I will say the number is low-n rather than dress it up.

**Q3. Validator, caller, or both — and is a refusal to ask ever better than
asking imperfectly?**

PREDICTION: **both, with the validator carrying the overwhelming majority of
the value, and the answer to the second question is NO for form and YES for
fabrication.** A repaired question is CLICKABLE, and clickable is what
`clarify.resume` binds on — its four refusals mean a prose question cannot
resume a task, so the caller-side degrade recovers item 1 and leaves item 11
still failing. The validator repair recovers items 1 and 11 together. So I
predict the measured difference is: prose degrade = question visible, 0 of the
resume path restored; validator repair = question visible AND the resume path
restored. I predict I will therefore ship the repair as primary and the prose
degrade as the floor for what repair refuses, and that the floor is worth
roughly one corpus question, i.e. nearly nothing, and is shipped for the
unmeasurable tail rather than for a number.

---

# WHAT THE HARNESS NOW DOES BEFORE DECIDING THAT IT DID NOT

Three things, all measured without a provider, all pinned by synthetic
regressions that fail at the start commit.

**1. The listing tells two files apart.** The acceptance workspace's stale
partial extract and its real table share all six column names; before this they
differed in the prompt by a byte count and nothing else. Measured, same four
files, staged in the audited order so the decoy is newest:

    BEFORE, workspace_tree -- the bytes the prompt carries every turn
      data/fellmongers.csv          (182 bytes)  fields: fellmonger_id, scud_shed, ...
      data/field_notes.txt          (224 bytes)
      data/nitrebeds_old.csv        (188 bytes)  fields: nitrebed_id, crust_bed, ...
      data/nitrebeds (final) 2.csv  (534 bytes)  fields: nitrebed_id, crust_bed, ...

    AFTER
      data/fellmongers.csv          (182 bytes)   3 rows  fields: fellmonger_id, ...
      data/field_notes.txt          (224 bytes)  opens: Handover note The question
                                                 we need answered: which crust bed
                                                 yields the highest mean
                                                 nitrate_pct? Use "nitrebeds
                                                 (final) 2.csv" -- the file...
      data/nitrebeds_old.csv        (188 bytes)   3 rows  fields: nitrebed_id, ...
      data/nitrebeds (final) 2.csv  (534 bytes)  12 rows  fields: nitrebed_id, ...

The question the run was supposed to answer is now IN the prompt, the 3-row
decoy is visibly a stub, and the stale extract is visibly a quarter of the
table. It costs no second read: the row count falls out of the peek already
being taken for the header, and it is labelled a floor (`80+ rows`) whenever the
peek did not hold the whole file.

**2. A malformed clarification loses the field that was malformed.** The audited
turn's question -- a good one, with two real options -- is asked instead of
discarded:

    in    question "Which crust bed should the comparison be over"
          options  Quarmby / Durnholt / Other        because  (absent)
    was   nothing. clarifyAsked False, clarifyOptions [], proseQuestion ''
    now   "Which crust bed should the comparison be over?"   [Which one?]
          options  Quarmby / Durnholt        allowsOther true
          repairs  3, logged

and it RESUMES: `clarify.pending` then `clarify.resume("Durnholt")` returns the
original task plus the answer, which is item 11 and is the whole difference
between a clickable question and a prose one.

**3. A refused clarification still reaches the user.** `_prose_form` now reads
the refused structure, which is the only field populated in exactly that case.

---

# THE NUMBERS

## The corpus did not move

Read-only, through a `mode=ro` URI, before and after every measurement here.
Identical to FIELD_09's baseline:

    projects 275  runs 292  steps 430  messages 557
    run_nodes 4017  plans 34  gate_results 134

**No live-LLM run was made by this seat** -- other seats are serialising
provider access. Every figure below is either a read-only query against the
live store or a deterministic probe with no provider, which is why none of them
is a behaviour claim.

## The clarify path has never once produced a clickable question

    socratic table, by kind             program 18  ·  clarify_pending 0
    agent messages (role <> 'user')                              278
      containing a question mark                                  47
      ENDING in a question mark                                   20
      a question plus an enumerated list                          24
    messages.conclusion populated                                  0 of 278

**`clarify_pending` holds 0 rows.** Across 275 projects not one structured
question has ever been recorded, so `clarify.resume` has never had a record to
bind to and items 1 and 11 have never fired end to end on real traffic. Over the
same traffic 20 replies end on a question mark and 24 pair a question with an
enumerated list: two dozen questions the user was asked in PROSE and could not
click, which is what the discard leaves behind.

That 0 also means the corpus **cannot** give a refusal-reason distribution --
the journal records only questions that PASSED, and none did. So the frequency
half of Q2 is unanswerable from the corpus and the structural half is what
settles it. Low-n, said plainly rather than dressed up.

## The validator's rules, by what they cost

Eleven checks. Eight of them destroyed a question that repair keeps:

| rule | before | now |
|---|---|---|
| question text empty | refuse | **refuse** -- nothing to ask |
| not phrased as a question | refuse | append `?` |
| header missing | refuse | `FALLBACK_HEADER` |
| header over 16 chars | refuse | clip |
| `because` blank | refuse | keep the question, record the omission |
| more than 4 options | refuse | keep the first 4 |
| an option with no label | refuse | drop that option |
| an authored "Other" | refuse | drop that option |
| two options, one label | refuse | drop the duplicate |
| an option naming a column the data lacks | refuse | drop that option |
| fewer than 2 options survive | refuse | **refuse** -- one option is a statement |

## Red baseline, detached worktree at `5bcb0b3`

    tests/test_a_badly_formed_question_is_repaired_not_discarded.py
    tests/test_the_listing_says_what_is_in_each_file.py
    -> 16 failed, 7 passed

The 7 that pass at the start commit are exactly the mutation guards -- nothing
asked is refused, one surviving option is refused, an all-fabricated question is
refused, two questions in a turn are refused, a blank object stays silent, an
unreadable file does not raise, a `.py` is not quoted. Those must not move, and
the worktree proves they had not moved before the fix either.

## Gates

* **Gate 1** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` green,
  INCLUDING comments, after the change. No NITREBED or FELLMONGER word appears
  anywhere under `app/`.
* **Gate 2** above: 0 hits, grepped four ways, before any code existed.
* **Gate 3** predictions committed at `c11e115`, before any probe or edit.
* **Alpha preamble** `test_the_figure_rule_costs_no_preamble` --
  `preamble_tokens` still **EQUALITY 9,244**. The tree is a per-turn block and
  not the stable prefix, so the 36 tokens of headroom are untouched.

---

# GATE 3, SCORED

**Q1 -- does the harness fail to look, or look and fail to discriminate? RIGHT,
and claim A is HALF REFUTED.** `workspace_tree` is computed into the compiled
prompt at `agent_loop.py:12232` on every turn and `affordances.build` calls
`list_files` in-process at `affordances.py:1083`, so `data/field_notes.txt` was
NAMED in front of the model on all three audited runs. I predicted and measured
exactly: 0 row counts in the tree, `""` for the note (every annotator branch was
tabular), the two nitrebed files annotated identically. The one thing I did not
predict and should have: those two files are not merely unranked, they are
**indistinguishable** -- which is stronger than "the listing is positional", and
is why a reordering could not have fixed it.

**Q2 -- which rules fire, and how much is repairable? RIGHT on the structure;
my corpus hedge was right for the wrong reason.** I predicted "fewer than 10
recoverable refusal records"; measured **0**, because `Understanding` is not
persisted AND the one journal that exists records successes only. I predicted
>= 80% repairable; measured 8 of 11 rules repaired, 3 refusing, two of which are
the same "fewer than 2 survive" door. **REFUTED, my own prediction that the
fabrication guard is "the one rule that is genuinely a safety rule":** it is
repairable too, and dropping the invented option is STRICTLY safer than
refusing the question, because the refusal deleted the fabrication and the
honest alternatives together. I had the safety/style split one rule wrong, in
the direction that mattered most.

**Q3 -- validator, caller, or both? RIGHT, both, and the split is as
predicted.** The repair recovers a CLICKABLE question, which `resume` binds
(`test_a_repaired_question_still_resumes_the_task_it_asked_about`); the prose
degrade recovers a readable question that `resume`, by its own four refusals,
will not bind. Repair fixes items 1 and 11 together; the floor fixes item 1
alone, is worth no measurable number, and is shipped for the two cases repair
refuses.

---

# THE DESIGN QUESTION, ANSWERED

**Validator, caller, or both -- with a number.**

**The validator, primarily; the caller as the floor.** The deciding number is
not the refusal rate, which is 0-recordable and therefore useless. It is this:
**a repaired question is clickable and a prose question is not**, and
clickability is the entire difference between item 1 and items 1+11. `resume`
binds only when the answer is one of the labels THIS question offered, or the
client names the question's id -- both of which need the structured record the
discard destroys.

    caller only       item 1 recovered (the user is asked); item 11 not.
                      0 of the resume path restored.
    validator repair  items 1 and 11, on 8 of 11 rules.
    both              + the unrepairable rules still reach the user as prose.

A fix in the caller alone produces a user who is asked a question nobody can
answer in a way the harness recognises -- which is the status quo of all 24
prose questions in the corpus, dressed as a fix.

**Is a refusal to ask ever better than asking imperfectly? NO for form, YES for
fabrication -- and the "yes" turns out not to mean "refuse the question".**

The milestone permits exactly one clarification, which raises the price of
spending it badly, and that is the strongest argument for the strict validator.
It does not survive contact with the alternative. The choice is not "perfect
question or imperfect question", it is **"imperfect question or no question"**,
because the caller has one handler. A question missing its stated blocker is
worse than one that has it and enormously better than silence: the user sees
what is being chosen and can click it. Measured against the 24 questions already
reaching users with no stated blocker at all, asking imperfectly is not even a
regression -- it is the status quo plus a button.

The one case where refusing genuinely beats asking is an option naming a column
the data does not have, because a plausible invention rendered identically to a
real choice is the exact defect the framing modal was deleted for. But the right
UNIT of refusal there is the option, not the question. A model that offered three
honest choices and one invented column was being treated as though it had
invented all four; once the invention is dropped there is nothing dishonest left
to refuse. The two places refusal is still the answer are the two where no
question survives: nothing was asked, or fewer than two usable choices remain.
Both are pinned in the refusing direction by tests that passed at the start
commit and still pass.

---

# WHAT I COULD NOT REPRODUCE, AND WHAT IS REFUTED

* **CLAIM A -- "the harness never looks at the workspace" -- HALF REFUTED.**
  `list_files` was never called as a STEP, which is true and is what FIELD_09
  measured. But the listing reaches the model on every turn through
  `workspace_tree` (`agent_loop.py:12232`), and `list_files` IS called
  in-process by `affordances.build` (`affordances.py:1083`). The names were in
  front of the model, `field_notes.txt` among them. The brief's conclusion --
  "a harness that does not enumerate cannot satisfy the milestone" -- is aimed
  one layer off: it enumerates, and the enumeration was uninformative. This
  changed the build: no new tool call, no forced read, no "inspect first"
  instruction.
* **CLAIM B -- "file choice is POSITIONAL, not relevant" -- CONFIRMED, and
  sharpened.** `list_files` sorts `modified` descending and the decoy was first
  in my staging too. The deeper fact is that the two candidate tables carried
  IDENTICAL annotations, so there was no relevance signal for position to win
  over. "Nothing in the run ever compared the candidates" is right, and the
  reason is that nothing in the prompt was comparable.
* **CLAIM C -- "the chat route cannot list files at all" -- CONFIRMED.**
  `grep -n "list_files\|workspace_tree" app/api/projects.py` returns nothing,
  and `composed_blocks` (`projects.py:3453`) is assembled from `chat_ctx`,
  `run_ledger.render_run_status`, the program block, the measured block and
  `boundaries.pipeline_state_brief` -- not one of which reads the disk. The
  sentence the user saw is model-authored, which makes it worse rather than
  better: the model was never told, so it said. **The fix is in
  `app/api/projects.py`, not my file.** Verbatim patch below.
* **CLAIM D -- "`clarify.py:123` discards a whole structured question over one
  empty optional field" -- CONFIRMED and FIXED.** Second instance of FIELD_08's
  defect: same caller, same total discard, different line.
* **CLAIM E -- "a fabricated subject reaches the final answer ... it is not a
  hardcoded string; `grep -rn churn app/**/*.py` finds it only in comments and
  docstrings" -- REFUTED. `churn` is in a LIVE SYSTEM PROMPT STRING.**

      app/engines/planner.py:153   "Be concrete. 'Explore the data' is not a
                                    step. 'Rank features by association with
                                    churn, then test the top three' is."

  That is `planner.SYSTEM`, sent as `PromptPlan(stable=SYSTEM, ...)` at
  `planner.py:351`, and `agent_loop.run` builds a plan through it on every run
  that arrives without one (`agent_loop.py:5824`,
  `self._adopt_plan(self._plan_for(objective))`). It is the planner's ONLY
  concrete worked example, and the request the milestone stops on names no
  outcome -- so the single concrete subject in front of the model at plan time
  is `churn`, and `plan-h1` came back "Feature X has a statistically
  significant positive association with churn". The plan is then the prompt's
  spine for the rest of the run, which is why the answer reports on it.

  Six more live preamble strings repeat it (`agent_loop.py:2514, 2515, 2542,
  2579, 2589, 2679`), so the vocabulary stays in front of the model after plan
  time. And a THIRD instance, on the other route, is a literal default:

      app/engines/orchestrator.py:641
          target = dataset_profile.get("targetCandidate", "churn")

  reached from `api/workflows.py:729` (`run_graph_execution`) and NOT from the
  agent route the acceptance test used -- so it did not fire on those three
  runs, and it will fire the moment a graph run has no target candidate.
  `DataEngine.TARGET_KEYWORDS` (`data_engine.py:46`) also leads with `churn`;
  that is a third mechanism and it did not fire here, because the audited runs
  picked the DATE column.

  **Where the fix belongs: `app/engines/planner.py`, and it is one line.** Not
  my file, not applied, verbatim below.
* **A FOURTH "ROUTE WITH NO CALLER", found while tracing item 1 and recorded
  because it bounds the whole item.** `clarify.build`'s refusal message names
  the tool a model is supposed to call -- and `grep -rn ask_user app/` has
  exactly one hit, which IS that message. **There is no `ask_user` tool.** It is
  not in `ACTION_SCHEMA`, so an AGENT run cannot ask the user anything: item 1
  is reachable only from the chat route, where `understanding` produces a
  question as a by-product of classification. Everything this seat fixed in
  `clarify` is therefore on the chat route, and the acceptance test's agent run
  still has no way to ask a question at all. That is `agent_loop.py` and
  `ACTION_SCHEMA`, not my file, and it is the ceiling on item 1 until someone
  owns it.
* **NOT ATTEMPTED, AND NOT CLAIMED: any behaviour change.** No live run. I have
  measured that the discriminating facts are now PRESENT where they were
  absent; I have NOT measured that a model therefore chooses differently. The
  repo's own precedent for the mechanism is `_peek_of`'s docstring -- DABstep
  1681, where adding field names to the tree changed which file a run opened --
  and that is evidence for the SHAPE of the fix, not for this instance of it.
  Whoever runs the next live acceptance pass should treat "did it open the note"
  as the one check that matters.

---

# THE TWO PATCHES THAT ARE NOT MINE, VERBATIM

## C. The chat route cannot see the disk -- `app/api/projects.py`

One block, beside the five already appended for exactly this reason ("Handed the
facts rather than asked not to invent them"). After the `measured_block` append
at `projects.py:3474`, inside the same `if not small_talk:`:

    # WHAT IS ON THE DISK, handed to the writer. Measured: asked about
    # four files sitting in `data/`, this route replied "No files are
    # present in this workspace - none were uploaded." Nothing lied;
    # nothing looked. `chat_ctx`, `run_ledger`, the program block, the
    # measured block and `pipeline_state_brief` are all store reads, so a
    # file the project row does not name does not exist to this route, and
    # `workspace_tools.list_files` has no caller on it at all. The agent
    # route has had these same facts in its prompt every turn
    # (`agent_loop.py:12232`); this is that block and nothing new.
    composed_blocks.append(
        "WHAT THIS WORKSPACE HOLDS ON DISK, read off it just now:\n"
        + _wt.workspace_tree(project_id)
    )

with `from app.engines import workspace_tools as _wt` beside the other local
imports at `projects.py:2842`. `workspace_tree` returns `"(workspace is empty)"`
on an empty project, which is the one case the current reply gets right and this
keeps right. It is bounded -- 60 entries, then one line naming what it skipped
-- and it is the same text the agent route already pays for.

## E. The fabricated subject -- `app/engines/planner.py:153`

    -    "Be concrete. 'Explore the data' is not a step. 'Rank features by association with "
    -    "churn, then test the top three' is.",
    +    "Be concrete. 'Explore the data' is not a step. 'Rank features by association with "
    +    "the outcome column this data actually has, then test the top three' is.",

The example is the only concrete subject in the planner's prompt, and on a
request that states no outcome it is the only outcome the model has. Replacing
the noun with a reference to the data's own column keeps the instruction ("be
concrete") and removes the invention. It costs nothing measured: `planner.SYSTEM`
is the plan call's stable prefix, not the agent preamble the EQUALITY 9,244
assert covers.

Recommended separately, for whoever owns `orchestrator.py`:
`dataset_profile.get("targetCandidate", "churn")` becomes `... or ""`, with the
node refusing rather than analysing a column it named itself.

---

# WHAT I REFUSED, AND WHY

* **REFUSED to make the agent read every file.** The brief forbids it and the
  measurement agrees: enumerating is already free and already happening. What
  was missing was a dozen tokens per file, which is what `_peek_of` adds,
  bounded by the 8 KB peek and the 60-entry cap, with the cut named.
* **REFUSED to re-order the listing.** It is the obvious reading of "file choice
  is positional" and it is a second positional accident: `workspace_tree(pid)`
  has no query to rank against, so any new order -- biggest first, most columns
  first -- would be as arbitrary as newest first, and it would break three
  documented callers that rely on newest-first (`affordances._documents`'
  truncation branch among them). The listing now states what its order IS, which
  is a fact, and carries the facts a reader needs in order to overrule it.
* **REFUSED to raise the note quote past 140 characters.** On the audited note
  that clip stops just before "the file ending _old ... must not be used", and
  including it was tempting. It is an index, not a substitute for `read_file`:
  140 characters already carry the question, the row counts already flag the
  stub, and a workspace of twenty `.md` files would otherwise pay twenty times
  over for prose nobody asked for.
* **REFUSED to delete the `because` rule, the "Other" rule or the fabrication
  guard.** All three are correct and FIELD_08 says so. Each now costs its own
  field. The fabrication guard is the one I thought hardest about and it ended
  up STRICTER in effect rather than looser: the invented option never reaches
  the payload, and a question whose every option is invented is still refused.
* **REFUSED to change `clarify_refused`'s meaning.** It is served to the client
  as `clarifyRefused` and read by `frontend/**`, which is not my file. A
  repaired question is ASKED, so reporting it there would put a refusal notice
  on a success. The repairs are logged instead, which keeps the only thing the
  total refusal bought: "the model never names its blocker" stays observable.
* **REFUSED to touch `agent_loop.py`, `api/**`, `frontend/**`, `planner.py` or
  `orchestrator.py`.** Read, diagnosed, patches written above, nothing applied.
* **REFUSED to claim the fix works.** No live run. See the last bullet of the
  refutation list.

## Open for the seat that owns the gate

The tree now carries a row count. It is prompt text and grounds nothing -- the
same epistemic class as the field names that have been there all along -- but it
is a NUMBER in front of a model whose answers are grounded against the ledger,
so an answer citing "12 rows" without having profiled anything would be refused
as ungrounded. That is the gate working, and it costs a turn. `profile_dataset`
remains the only citable source for a shape, and the annotation is labelled a
hint rather than a measurement. Worth watching on the next live pass; not worth
withholding the one fact that separates a table from a stub.

---

# THE REGRESSION SWEEP, AND FIVE REDS ATTRIBUTED ELSEWHERE

Every test file that imports `clarify`, `understanding` or `workspace_tools`,
or asserts on the tree or the prompt -- 78 files -- re-run on a clean tree with
nothing else running:

    5 failed, 1546 passed, 2 xfailed in 714.73s

**All five reds are RED AT THE START COMMIT `5bcb0b3` TOO**, measured in a
detached worktree there, so not one of them is this seat's:

    test_absence_answers_are_durable_findings
      ::test_grouped_percentage_rounding_at_half_unit_is_not_refused
    test_agent_loop_wiring::test_agent_run_persists_steps_and_gates_its_answer
    test_a_run_that_observed_nothing_...
      ::test_a_failed_grounding_call_buys_the_repair_turns_it_would_normally_get
      ::test_never_reaching_for_one_still_stops_on_schedule
    test_budget_headroom::test_a_finished_run_does_not_save_a_pipeline_by_itself

They are all about the finish door and the grounding budget.
`test_a_finished_run_does_not_save_a_pipeline_by_itself` gets
`stopped_reason == "unanswerable"` where it wants `"finished"`, on a scripted
answer that is literally "I could not determine this from the available data."
-- the shape FIELD_08 quotes the harness refusing separately. `agent_loop`,
`conclude` and `antihallucination`, none of them this seat's files. Recorded,
not touched.

**MY OWN MEASUREMENT FAULT, recorded because its first pass read as three
regressions.** An earlier sweep reported 8 failures, three of which
(`test_prompt_compression::test_the_measurement_state_is_the_one_the_loop_puts_it_in`
and both of `test_provenance_admission`) are **green on the clean re-run and
green in isolation in both worktrees**. They failed only in the batch I ran
beside a second concurrent pytest process, and while another seat had
`agent_loop.py` modified on disk mid-edit. Two pytest processes over one
`%TEMP%` is a confound I introduced and did not control; the clean figure above
is the one to read.

Green, and mine:

    tests/test_a_badly_formed_question_is_repaired_not_discarded.py   14 passed
    tests/test_the_listing_says_what_is_in_each_file.py                9 passed
    tests/test_clarify.py                                             41 passed
    tests/test_clarify_replaces_the_prose_question.py                 23 passed
    tests/test_clarify_resumes_the_task_it_asked_about.py                green
    tests/test_a_clarify_question_survives_the_turn_that_asked_it.py      green
    tests/test_the_route_reaches_the_clarify_engine.py                    green
    tests/test_degraded_understanding.py                                 green
    tests/test_no_benchmark_vocabulary_reaches_the_model.py        GATE 1 green
    test_a_figure_is_one_measurement.py::..._costs_no_preamble  EQUALITY 9,244

**The live corpus did not move**, re-counted read-only after every run:
`projects 275 / runs 292 / steps 430 / messages 557 / run_nodes 4017 /
plans 34 / gate_results 134 / complete 219 / partial 38 / failed 35` --
identical to FIELD_09's baseline, status split included.
