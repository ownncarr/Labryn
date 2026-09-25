# BUILD_UNITS — AGENT 2, HARNESS ARCHITECT (2026-09-25)

FIELD_01 **F4, F5, F6, F7** shipped; **F8 shipped in two halves and refused in
two**. Gate 3 committed before any code at `f6ce298`.

Tree: `C:\Users\Admin\Desktop\Onkar\Labryn\backend`, branched from `c2231db` on
`main`. Files I own and touched: `app/engines/agent_loop.py`,
`app/engines/recovery.py`, plus `app/engines/distill.py` (F6 lands there and
nowhere else — see §F6) and two test files.
`app/engines/antihallucination.py` is **AGENT A's** and was not touched by me.

## PROVENANCE OF EVERY NUMBER

Re-derived at this tree, not inherited. **No live model run was taken**, so no
number here depends on the provider or on a 195 s decision wall.

    measurement                                   where it came from
    observation_cap(131072) = 28,835              executed, agent_loop
    observation_cap(0)      =  6,000              executed
    MAX_OBSERVATION_CHARS   =  6,000              executed
    _PAGES_BEFORE_A_SCRIPT  =      3              executed
    delivered(6,000 chars, run_python, cap=       executed AT BASE, before the
      28,835) -> unchanged, announced=False         edit: F4 confirmed live
    preamble, alpha_reachable fixture   9,244     pytest, real fixture, base
    preamble, alpha_reachable fixture   9,244     pytest, real fixture, after
    index holes: 14 of 55 run-units (25.5%)       scan of scripts/benchmarks
    steps missing from the record: 20             same scan
    filed steps across the corpus: 326            same scan
    double judge: 7,922 paired judgements,        231 recorded (answer, ledger)
      231 runs, 0 differing                         pairs, ONE process
    block check: 252 paired judgements,           9 harness checks x 14 holed
      8 of 9 checks identical, 1 moves LOOSER       run-units

The store was read `mode=ro` and is **not mine**: `runs 127 / run_nodes 2821 /
run_edges 4074 / projects 104 / steps 170` against the round's baseline of
`121 / 2702 / 3924 / 101 / 147`. **+6 runs is exactly AGENT 1's six
`field_f02-curl-*` run-units.** Attributed by identity, not by count. I ran
nothing live.

---

## THE SHARED DEFECT, AND WHY IT IS TWO INVARIANTS

F4 and F5 are the same organ — *what the loop hands the model, and in what
unit* — and both are this codebase's dominant class: **a fact is written in two
places; one is the truth, the other is what the system acts on.** They are
**not one invariant**, and collapsing them would have produced a test that
tests nothing:

* **F4 is a NUMBER disagreement.** Same unit (characters), two values.
  *Invariant: the checker tests the limit the PRODUCER applied.*
* **F5 is a UNIT disagreement.** Same fact, two units.
  *Invariant: a guard's threshold is expressed in the unit of the thing it
  protects.*

An invariant covering both would have to say "producer and checker agree",
which is true of every defect in this file.

---

## F5 — THE GUARD COUNTS PAGES; WHAT IT PROTECTS IS CHARACTERS

**Invariant.** A guard's threshold is expressed in the unit of the thing it
protects. `_PAGES_BEFORE_A_SCRIPT` states the most this harness will pay for
one queryable file; a file that cannot be FINISHED inside that many pages is a
route that cannot complete, and that is decidable before the first page.

**Engine boundary.** `agent_loop._paging_instead_of_querying` (the decision)
and the `read_file` dispatch (the fetch). Nothing else moved.

**General fix.** Two halves.
1. `reach = _PAGES_BEFORE_A_SCRIPT * observation_cap(self._window_tokens())`.
   Both sides derived — the existing constant times THIS model's delivery cap —
   so the threshold now moves with the page size instead of being left behind
   by it. A queryable file larger than `reach` is refused on page one, with a
   tail that names `search_files` rather than the offset route it cannot honour.
   The page-count path is untouched and still fires at three.
2. `read_file` fetches `observation_cap(window)` instead of `MAX_READ_BYTES`.
   Every page was reading 200,045 characters to deliver 28,604.

**Why this helps real users.** "Here is our 40 MB order export, what is the
total by region?" The run reads two 28 KB slices, carries them through every
remaining turn and returns a partial report. The harness can see, before the
first read, that reading is not a route.

**Why this is not benchmark-specific.** No file name, no corpus literal, no new
suffix case — `_QUERYABLE_SUFFIXES` already existed. Both sides of the
comparison are derived. The guard still declines to fire when no grounded or
scripted route is reachable.

**Synthetic regression.**
`tests/test_a_guard_counts_what_it_protects.py`, puppetry and windmill.
`test_the_threshold_MOVES_WITH_THE_DELIVERY_CAP` is the only test that can see
the invariant: one file, two windows, two answers. A page-unit implementation
gives the same answer to both. Distractors: a long DOCUMENT of the same size is
never refused (the measured win of the raised cap), a queryable file one page
under the budget is admitted at page 0 and at page 2, and a file that cannot be
stat-ed falls through rather than refusing.

**Risk.** The size test compares `st_size` (BYTES) to a cap in CHARACTERS, so a
multibyte-heavy file is over-stated and could be refused when it would just
fit. Stated on the constant. It is the safe direction for an
orders-of-magnitude test and a file within one page of the boundary is not the
case that kills runs.

**Acceptance criteria.** Met: a queryable file needing more than
`_PAGES_BEFORE_A_SCRIPT` pages is refused before its first read, in both
domains; a document of the same size is not; the page-count path is unchanged
at three; the threshold differs between two windows on ONE file; 0 of 231
recorded (answer, ledger) pairs change verdict.

---

## F4 — THE ANNOUNCEMENT CANNOT FIRE AT ANY WINDOW THE DEFAULT MODEL HAS

**Invariant.** A checker tests the limit the producer applied. `maybe_self_
capped` compared a fixed 6,000-character slice against a window-derived cap, so
the equality could only hold below ~27k tokens and the 22 Sep fix was inert.

**Engine boundary.** `agent_loop.delivered`, one branch. The 23 dispatch slices
are untouched.

**General fix.** `tool in _SELF_CAPPING_TOOLS and len(body) ==
MAX_OBSERVATION_CHARS` — the handlers' own constant. And the note it produces
is different from the ordinary cut marker, because the ordinary one says *the
rest is still there*, which is true of `read_file`'s bytes on disk and **false
here**: the handler discarded the remainder, so no offset returns it. The cap
still holds where the two limits coincide.

**Why this helps real users.** A script prints 40 KB of diagnostics, the agent
is shown 6 KB with nothing saying so, and the next three steps reason about
output it never saw. Already recorded once in this project as the `manual.md`
incident and still live for everything that is not `read_file`.

**Why this is not benchmark-specific.** No model id, no `131072`, no `28835`,
no `27270`, no vendor. No second truncation pass. No tool name special-cased
beyond the set that already exists. `observation_cap` is not lowered.

**Synthetic regression.** Announced at BOTH windows; the note never says "still
there" and never names a continuation offset; a tool that caps nothing is not
announced at the same length (distractor); one character short is not announced
(distractor); the cap still holds at the floor.

**Risk.** An observation naturally exactly 6,000 characters long is announced
as cut. That false-positive was already the documented trade of this check; it
is now reachable at every window rather than at none. The cost is ~215
characters of note on a step that was probably cut anyway.

**Acceptance criteria.** Met: `delivered` announces at the live window, which
it provably did not before (measured at base, `announced=False`); the marker
makes no promise about recoverability; `read_file` is unchanged, asserted.

---

## F6 — THE STEP-REF ROUTE HAS BEEN REACHED ZERO TIMES

**Invariant.** A route named to the model must name the CALL, not only the
address. An address with no verb is not reachability.

**Engine boundary.** `distill.Distilled.render()` — and nowhere else. Stated
plainly because it is outside the three files I was given: `capabilities.py`'s
`read_file` entry is pipeline-promotion refusal prose that never reaches the
action prompt (read, confirmed), and anything in `ACTION_SCHEMA` costs preamble
against 36 tokens of headroom. `render()` is the moment the observation LEAVES
the window, it already printed the ref, and it is free.

**General fix.** The block now prints the object to emit:
`{"tool": "read_file", "path": "step-8:inspect_rows"}`. This is `delivered`'s
measured lesson one layer down — told a signature, three runs wrote their
arguments into the path — and the sentence `demote_finished_reads` already
speaks for the tool it owns.

**Why this helps real users.** A long session where an early measurement
scrolls out of the prompt. The cheap route back exists and is invisible from
where the decision is made, so the run re-reads the file, pays the step, and
risks the cut.

**Why this is not benchmark-specific.** No tool-name list, no
`inspect_rows`, no figure. No new tool: **0 declared tools, 0 enum members, 0
schema properties, preamble EQUALITY at 9,244.** No step-ref parse is added to
any failed path.

**Synthetic regression.** Two refs in two domains; the emit-able object is
present and carries the block's OWN ref; two blocks do not leak refs into each
other (distractor).

**Risk.** Adds ~70 characters to a block that is only built when it is already
smaller than the bytes it replaces (`len(block.render()) >= len(body)` still
refuses it). And it is a reachability change measured at **zero uses**: I can
show the route is now named at the moment it is useful; I cannot show it is
taken without a live corpus, and **one run would not show it either** — the
measured route spread is 47%.

**Acceptance criteria.** Met for what is decidable without a corpus: the call
is named, at the decision point, at no preamble cost. **Not met, and stated:
that a model then takes it.** That is a measurement for AGENT 1 over more runs
than three.

---

## F7 — A STEP CONSUMES AN INDEX AND LEAVES NO RECORD

**Invariant.** Every index a turn consumes carries a record of what happened in
it. The index is never renumbered.

**Engine boundary.** `agent_loop._refused_turn`, and the five `continue` sites
in the step loop.

**General fix.** The history append and the step record are made ONE call.
Five sites wrote the first and none wrote the second; a sixth added later would
have forgotten it for the same reason, which is the drift this file keeps
paying for. The record carries the turn's own `i`, its real arguments, `ok`
False and one error class, `RefusedBeforeExecution`.

**Why this helps real users.** "Why did this take 14 steps?" — and three of
them are unaccounted for in the record the product hands you. `len(steps)`
reads as the step count and is short.

**Why this is not benchmark-specific.** No hardcoded reason (the observation is
the refusal the gate itself composed), no second step list, no renumbering.

**Synthetic regression.** Two domains: indices `[0, 1, 2]` contiguous with the
middle one refused, the history line and the step present together, the filed
step carrying the refused `path` and neither `tool` nor `thought` in `args`,
and an executed step still saying it ran (distractor). Plus a positive
assertion added to `test_step_budget` so the scope change there cannot become a
hole.

**THE HONEST STEP-COUNT DELTA, WITH A COUNT.** Re-derived over
`scripts/benchmarks`: **14 of 55 run-units (25.5%) have an index gap, and 20
steps are missing from the record** against 326 filed. Replayed, those runs
would file **326 -> 346 steps, +6.1%**. Every added step lands in an existing
hole: `min(index)` and `max(index)` are unchanged for every run, so no run
grows a step it did not take.

**Risk, measured rather than asserted.** A refused step now enters
`result.steps`, which nine harness checks walk. Inserting one at every gap in
all 14 holed run-units, 252 paired judgements: **8 of 9 identical**, including
every finish-refusal check. The one that moves is `_run_terms`, which gains the
tool name and the arguments of a turn the model DID emit — and coverage in
`objective.check` degrades to `UNCHECKED` without terms, so **more terms can
only satisfy a slot, never fail one.** The direction is loosening. Nothing
blocks.

**Acceptance criteria.** Met: indices contiguous, gaps filled and not closed,
the record says what happened, no refusal check changes verdict.

---

## F8 — TWO HALVES SHIPPED, TWO REFUSED

### Shipped: a call that was NOT RUN is not an attempt

**Invariant.** The failure taxonomy reasons about what a TOOL did. A turn the
harness refused before execution is a record, not an attempt.

**Engine boundary.** `recovery.NOT_RUN` and `recovery.attempts_from_steps` —
the one place a run's steps become failure history, not the call sites.

**General fix.** `attempts_from_steps` skips `RefusedAsFutile` and
`RefusedBeforeExecution`. This is F8 defect 3 at the root: the nesting existed
because `detail=observation[:400]` of a refused step is this module's own
prose, so `_assess` quoted its own refusal back as the reason a tool failed.

`PagingInsteadOfQuerying` is deliberately NOT in the set, with the reason on the
constant: that refusal names a route the run can take next turn, so its
accumulation is the escalation signal.

**The futile stop is untouched** — it counts `RefusedAsFutile` on
`result.steps` directly, and the real failures that drive `_assess` are still
attempts, so the two refusals the trace shows still happen.

**Synthetic regression.** Two domains: a run with one real failure and two
refusals yields ONE attempt and no attempt whose detail contains "NOT RUN";
distractor — a `PagingInsteadOfQuerying` refusal and a `terminal_permanent`
failure are both still attempts.

### Shipped: the enumerated routes reach the filed step

`Recovery.to_dict()` has carried `options` since the contract landed;
`Step.to_dict()` had no field for it, so **0 of 67 filed steps carried one**
and a reader could not tell an exhausted refusal from one taken with three
routes open. `Step.options` carries the same tuple, absent rather than empty —
the rule `Recovery.to_dict` already states for the same value.

### REFUSED: "the loop does not TAKE an option"

**On frequency.** ONE recorded opportunity. This project's measured noise floor
is three tasks and its standing rule is *frequency, measured, before
capability*. And the round that closed F1 measured the design this would need:
**a merge has to decide what to inherit, and the harness has no grounds to make
that choice** — 1 of 6 against 6 of 6. Choosing one of three enumerated routes
for the model is that same decision, made by the same party that has no grounds
for it.

### REFUSED: "the stop does not read the option set"

The contract is right — `exhausted = not untried and not unreadable` — and
**every correct implementation of it changes a filed stop reason.** Gating the
stop on `exhausted` makes it unreachable whenever the registry names any
adjacent tool, which is nearly always, and `dabstep_19`'s four consecutive
refusals are the case the gate exists for.

**What I would build if the frequency were there, named so it need not be
rediscovered:** withdraw the tool from `reachable` instead of ending the run,
at `agent_loop.py:11611`, where the grounding gate already narrows the offered
set. The model then *cannot* re-send it — this project's own measured lesson
that a harness beats advice — the enumerated routes become the only moves, and
`dabstep_19`'s four retries become structurally impossible. ~15 lines, plus a
guard against withdrawing the last non-`finish` tool. It converts
`futile_loop_partial` into some other ending on **every** run that reaches this
gate. **One recorded opportunity is not enough to authorise that.**

---

## NOTHING BLOCKS

* **Preamble EQUALITY at 9,244**, through the real
  `tests/test_prompt_compression.alpha_reachable` fixture, before and after.
  0 declared tools, 0 enum members, 0 schema properties.
* **Double judge: 7,922 paired judgements over 231 recorded (answer, ledger)
  pairs, 0 runs differing.** ONE process, one judge module, the LEDGER as the
  variable: side A as recorded, side B with every evidence item longer than the
  delivery cap cut to it, which is what `read_file` now fetches. Compared on
  `safe`, `certifiable`, `vacuous`, `confidence`, verdict count and every
  verdict's (kind, text, verdict, `unresolved`, `supporting_ref`).
  **The zero is structural and says so: 0 of 231 recorded runs hold an evidence
  item longer than one delivery cap**, so the fetch change cannot move a
  verdict on anything recorded. It proves the corpus is unaffected; it does not
  prove no corpus could be. `read_file` grounds only for DOCUMENT suffixes
  (`_document_read_kind`), never for the queryable ones the guard is about.
* **Block check: 252 paired judgements** over the 9 harness checks that walk
  `result.steps`, on all 14 holed run-units with a refused step inserted at
  every gap. 8 of 9 identical; `_run_terms` gains terms, and coverage without
  terms is `UNCHECKED`, so the direction is loosening.
* **The filed tuple is unchanged** except the step count, which F7 deliberately
  makes honest: **+20 steps over 326 across the corpus (+6.1%)**, all of them
  in existing holes.
* **Known reds are the known reds**, confirmed by running them:
  `test_integration_wiring` (2) and `test_promoted_tools_replay` (4). Neither
  is mine and neither moved.
* **Suites run** (the full suite is 3+ hours, so these are the affected ones,
  said plainly): Gate 1
  `test_no_benchmark_vocabulary_reaches_the_model`, plus
  `test_paging_a_file_a_script_could_query`, `test_recovery`,
  `test_persistence_mode`, `test_a_distilled_block_is_an_index_not_a_source`,
  `test_read_step_tool`, `test_step_persistence_is_uniform`,
  `test_the_observation_helper_does_not_eat_itself`, `test_prompt_compression`,
  `test_budget_headroom`, `test_agent_loop_wiring`, `test_step_budget`,
  `test_a_step_that_returns_nothing_is_not_a_step_that_worked`,
  `test_reread_is_not_progress`, `test_the_recovery_map_hands_over_the_fact`,
  `test_the_agent_reads_the_run_it_already_recorded`, `test_jsonl_read_parity`,
  `test_profile_reads_whole_file`, `test_degraded_reading_boundary`,
  `test_a_document_read_is_citable_whichever_door_opened_it`,
  `test_a_long_document_names_its_cost`,
  `test_a_plain_text_document_reaches_the_document_route`, `test_finish_gate`,
  `test_gate_refusal_is_actionable`,
  `test_a_partial_report_needs_no_model_and_survives_the_gate`,
  `test_a_finished_run_can_be_inspected`, `test_grounded_routes`,
  `test_a_citation_names_the_observation_that_carries_the_figure`, and the new
  file. **All green.**
* **No `git stash`, no `checkout --`, no `restore`** in the main tree. Single
  files, staged by path, so AGENT A's `antihallucination.py` was never added.

## ONE TEST WAS EDITED, AND WHY

`test_step_budget.py::test_a_script_only_run_is_actually_told_inside_a_real_loop`
asserted that NO step's observation carries harness prose, because
`step.observation` feeds the ledger, `on_step` and `_partial_answer`. F7 makes
a refused turn a step, and its observation IS harness prose.

The assertion is **scoped to `s.ok`, not weakened**: every consumer its own
comment names reads executed steps only — the ledger is written on the dispatch
path, `_partial_answer` selects `s.ok` (read, confirmed), and `on_step` streams
what the dispatch path built. `_refused_turn` touches none of them. Two
positive assertions were ADDED beside it so the scope cannot become a hole: the
indices must be contiguous, and a refused turn must be filed as not having run.

## WHAT THE LOOP STILL HANDS THE MODEL THAT IT CANNOT SEE

Found while doing this, not fixed, and each is a finding rather than a plan:

1. **The 28,835 of headroom is still bought and unused by nine tools.** F4 now
   ANNOUNCES the 6,000-character slice at every window; it does not raise it.
   Five self-capping tools file observations of exactly 6,000 characters while
   the run is paying for a window four times that. Raising it means 23
   mechanical edits in the file whose own comment records a regex rewrite
   eating the helper it was rewriting, and it changes what the gate is handed on
   every step of every run. It needs its own round and its own double judge.
2. **`_refused_turn` writes the artifact and the history, not the run graph or
   the `steps` table.** Deliberate — a turn that never executed has no grounding
   verdict, and `record_agent_step` writes a node's attrs by first observation —
   but it means the artifact's step count and the store's now differ by these
   20. Stated so nobody discovers it as a bug.
3. **A real file named `step-3:foo` still cannot be read.** The step-ref regex
   is matched before the filesystem is consulted. Impossible on Windows,
   possible on POSIX, and F6's brief names it as a thing not to break — it was
   already broken and I did not fix it.
4. **`read_file` truncation is announced in two vocabularies.** The workspace
   reader appends `[TRUNCATED at N bytes of M]` and `delivered` appends
   `[CUT: ...]`, and with F5's fetch change they now land within ~200 characters
   of each other on every paged read. Only one survives the cut today. That is
   luck, not design.
