# BUILD_TERMINATE — AGENT B, HARNESS ARCHITECT. Charter TERMINATE.

Files owned: `app/engines/agent_loop.py`, `app/engines/prompt_compiler.py`, the
tests I create, this file. Start commit `8132f3a`.

THE BRIEF, which is the user's complaint verbatim: *"As a model gets bigger and
smarter, the response quality should increase and not decrease. Find the area
which is making bigger models overthink. Find core problem areas."* Their bar:
8b solves ≥75% slowly, 20b every time moderately, >20b every time faster.

AND A STANDING CONSTRAINT added mid-round, in the user's words: *"so that
development moves in the right direction and nothing is hardcoded and labrynn
generalises well."* It binds my own fix first — a termination signal derived
from the shape of the task we happened to measure would be the defect I was
sent to fix wearing a different hat.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**NOCKING BENCH** and **POMACE LOFT**. Every identifier `grep -riw`'d against
`ledgers/`, `backend/tests/`, `backend/scripts/` AND `backend/app/` before any
test existed — **0 hits each**:

    nocking bench   nocking_bench bench_code arrow_spine spine_weight
                    vane_set vane_count cresting_depth nocked_on
                    Elverton Harnsey Pickthorn
    pomace loft     pomace_loft loft_code cheese_stack rack_cloth
                    must_gravity milled_on Crowmarsh Tythebarn Wadborough

REJECTED as already spent (non-zero): `fulling` (9), `fletching` (8), `cope`
(6), `marl` (5), `shaft_grain` (3), `crucible` (2), `clapper_mass` (2),
`pressed_on` (2), `press_code` (2), `nock` (1), `teasel` (1).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, comments
included — reported at the end of this file.

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY CODE

The six limit-task runs were taken on a provider another seat drove, and their
isolated stores survive at
`%TEMP%\labrynn-field06-field09-L-{8b,20b,120b}-{hackle,saltern}\.labrynn\labrynn.db`.
Every figure below is read cold from those, opened `mode=ro`. **No live-LLM
work by this seat** — the Field Auditor has the provider.

**Q1. Does this harness own a working "this is your last step" notice, and did
it fire on either of the two ceilings that actually stopped these runs?**

PREDICTION: it owns one, and it fired on **0 of the 4 runs that were cut off
without finishing**. `_last_step_notice` exists, is measured
(*"an agent told 'this is your last step, conclude' behaves completely
differently from one cut off mid-thought"*), and is wired to the TOKEN ceiling
only. The STEP ceiling — `if i >= self.max_steps: self._settle_at_ceiling(...)`
— has no notice at all, and `grep "steps remaining|steps left|max_steps"` over
`prompt_compiler.py` returns nothing. On the token side I predict the notice
window is one CALL wide (`remaining < 2 * reserve`) while a step is 3.2 calls by
this file's own `MEASURED_CALLS_PER_STEP`, so a single step can jump the window
entirely. If that holds, the one mechanism this harness has for ending a run on
purpose is connected to neither ceiling in a way a step can be trusted not to
jump.

**Q2. Was the brief's hypothesis — "the model is never told its step budget" —
the mechanism that killed the 120b?** It is mine to refute.

PREDICTION: **NO, and the step records refute it.** I predict the 120b was not
guillotined while working: a MAJORITY of its steps were calls the harness
refused before execution, each refusal telling it in writing that *"no step was
spent on it"* while `_refused_turn`'s own docstring says *"every turn consumes
`i`"*. I predict >50% across its two runs and <10% on the 8b's. If so, a
per-turn clock would have told the 120b "step 12 of 18" about a budget it had
been told it was not spending — the clock is the same fault (the harness
withholding its own arithmetic) but it is not the mechanism, and shipping it
alone would be a cosmetic answer to the user's complaint.

**Q3. Does the redirect this harness already sends change the model's next
action?** `agent_loop.py:7188` appends *"That route is blocked, but the run is
not exhausted. Use a different available option now instead of repeating
&lt;tool&gt;"* from the SECOND futile refusal onward.

PREDICTION: **NO — the same refused tool follows it ≥75% of the time.** I
predict the redirect was delivered 17 times across the two 120b runs and that
the very next action was the same refused tool in at least 13 of them. If that
holds, this seat has a MEASURED licence to refuse the "add words" shape, on the
strongest possible evidence: the words were already there.

Scored at the end.

---

# THE MECHANISM, AND THE NUMBER THAT PROVES IT

**The harness confiscates a run's step budget and tells the model the
confiscation is free — and the share it confiscates rises with the model's
persistence.** Read cold off the six limit-task stores, counting the steps whose
observation is a harness refusal issued BEFORE the tool ran:

    model          steps   refused before execution   called finish?
    qwen3-8b         11        1   (  9.1%)            yes / no (429)
    gpt-oss-20b      22        7   ( 31.8%)            3x each, all refused
    gpt-oss-120b     36       19   ( 52.8%)            NEVER, either domain

    per run:  8b-hackle 1/6   8b-saltern 0/5
              20b-hackle 4/11  20b-saltern 3/11
              120b-hackle 8/18  120b-saltern 11/18

**9.1% -> 31.8% -> 52.8% is monotone in model size**, and that is the user's
complaint — "as a model gets bigger the response quality decreases" — stated as
arithmetic. It is not that the big model wasted its own budget. The harness took
it, one step at a time, while telling it in writing that nothing was being
taken:

| statement | file | says |
|---|---|---|
| the ground-gate dispatch comment | `agent_loop.py` | "A REFUSAL COSTS NO STEP" |
| `_ground_refusal`, finish branch | `agent_loop.py` | "no step was spent on this one" |
| `_ground_refusal`, tool branch | `agent_loop.py` | "No step was spent on this call." |
| the circling refusal, x3 | `recovery.py` | "no step was spent on it" |
| **`_refused_turn`'s own docstring** | `agent_loop.py` | **"every turn consumes `i`"** |

The docstring is the one that is right. `continue` returns to a
`for i in range(...)` and the `i >= self.max_steps` test at the top of the loop
does not care why the turn ended.

## AND THE 120b'S OWN RUN, STEP BY STEP, WHICH IS WHERE THIS STOPS BEING A RATIO

`L-120b-hackle`, 18 steps. Steps 0-3 did real work (profile, hypothesis,
leakage screen, signal rank). Step 4 asked for the join the protocol requires
and got `InvalidArguments: join right 'data/shed_lookup.csv' does not exist` —
one argument counted from the wrong directory, fixed at my own start commit
`8132f3a`. Step 7 was a corrected retry, refused the same way. **Steps 8-17
were ten more attempts at the same call, eight of which the harness refused
without running and announced as free.** At step 16 it gave up on the tool,
wrote a `run_python` script, and computed the per-group means correctly. At step
17 it went back to `transform_data`, was refused, and the run ended.

`L-120b-saltern` is the same shape with eleven refusals instead of eight.

**The 8b never met this trap because it never attempted the join.** It answered
off `rank_signals` and `map_relationships` and finished at step 6. So the
harness did not merely fail to help the more capable model — **it penalised the
run that attempted the harder, correct method and rewarded the one that did
not.** One wrong argument convention became total run failure, twice, on one
model only.

## Q3 — THE HARNESS ALREADY ADDED THE WORDS, AND THEY DID NOTHING

`agent_loop.py:7188` appends, from the SECOND futile refusal onward: *"That
route is blocked, but the run is not exhausted. Use a different available option
now instead of repeating `transform_data`: ..."*. Counted off the step records,
with the next action the model actually emitted:

    redirects delivered                                  17
      next action was the SAME refused tool              12
      next action was something else                      3
      no next action (the run ended on that step)         2

**12 of 17, or 12 of the 15 where a next action existed — 80%.** That is this
seat's licence to refuse the "add words" shape, on the strongest evidence
available: the words were already there, in the model's own context, naming the
tool and listing the alternatives, and the model re-sent the same call.

# WHAT A RUN NOW DOES THAT IT DID NOT

**1. A run meeting its STEP ceiling is told, on the step before it dies.** This
harness has owned a measured last-step notice since it had a token budget —
`_last_step_notice`, whose own comment says *"an agent told 'this is your last
step, conclude' behaves completely differently from one cut off mid-thought"* —
and it was wired to ONE of the two ceilings that can end a run. The step ceiling
fired with no warning of any kind: `grep "steps remaining|steps left|max_steps"`
over `prompt_compiler.py` returns nothing, and in `agent_loop.py` "steps left"
appears only inside the rare moonshot/deadlock branch. **A run's step budget
reached the model on no turn of any run.** It now reaches it on exactly one —
the last — as `[budget] THIS IS YOUR LAST STEP. This is step 18 of the 18 this
run has...`, sharing the existing notice's instruction verbatim.

The asymmetry is why this is the capability fault and not a nicety: **the step
ceiling is the ceiling a persistent run meets.** A model that concludes early
never reaches it and never needed the notice. The 120b reached it on both
domains, having called `finish` zero times.

**2. The token ceiling's notice window is one STEP wide instead of one CALL.**
It was `remaining < 2 * reserve`. A step is 3.2 calls by this file's own
`MEASURED_CALLS_PER_STEP` — a structured-output repair, a strategy step-down, a
gate refusal and an adjudication bounce each spend a CALL inside one step — so
the check at the top of a step could see room and the next check could be past
zero. MEASURED: both 20b runs stopped at step 11 of 18 with `remaining` at
**-22,345** and **-21,927** against reserves of **16,895** and **16,428**, so
one step moved `remaining` by **at least 39,240 across a window 16,895 wide**.
Both had called `finish` three times and had the measurements.

The widening is `_measured_step_cost`: **this run's own total spend divided by
the steps it took**, floored at `reserve` so the window can never be narrower
than the one it replaces. Not a multiplier — a constant here would be a number
fitted to whatever task was last measured, and on a run whose steps are cheap it
would announce a last step four steps away, which is the false statement
`_deadlock_note` refuses to make in its own header.

**3. "Last" stays true on a MOVABLE ceiling.** `step_budget.reconsider` may
widen `self.max_steps` at the end of a step, so a run told "this is your last
step" could be handed four more. The widening branch clears the told-flag and
the real last step announces itself.

**4. Four statements stop lying about what a refused turn costs.** The three in
`agent_loop.py` now say a refused call costs a step;
`test_a_refused_turn_costs_a_step_and_nothing_says_otherwise` drives a ceiling
of refused turns, asserts the ceiling is reached in exactly that many turns with
exactly those indices, and greps the comment-stripped source so the sentence
cannot come back. **NO BEHAVIOURAL CLAIM IS MADE FOR THE WORDING** — this seat
ran nothing live. What is claimed is that the prose and the arithmetic now
agree.

# THE STANDING CONSTRAINT, HELD ON MY OWN FIX FIRST

The user's words: *"nothing is hardcoded and labrynn generalises well."* Both
notices are built from three numbers and nothing else: the step about to be
taken, the ceiling currently in force, and what this run has spent divided by
the steps it took. They read no filename, no column, no phrasing of the
question, and no word of the objective.
`test_the_notice_says_nothing_about_the_task` checks the notice against every
token of BOTH fresh domains' vocabularies and asserts the two notices are **one
sentence with two numbers in it** — a notice that varied with the task would
differ between domains, and that is the failure the test is shaped to catch.

## THREE LEADS IN MY OWN FILES, TWO FIXED AND ONE BOUNDED

**LEAD 1 — A FABRICATED SUBJECT WAS IN SIX LIVE PREAMBLE STRINGS.** FIELD_09
measured a noun in no file and in no user word reaching the FINAL ANSWER of 2 of
3 live runs as a pre-registered hypothesis; `planner.py` was fixed at `ebe2f10`
and `agent_loop.py` still supplied it on every call of every run:

| site | what it supplied |
|---|---|
| the `args` schema description | a column VALUE invented for the example |
| HOW TO THINK, the rival kinds | a correlated PAIR invented for the example |
| HOW TO THINK, curiosity | an OUTCOME invented for the example |
| DO NOT RUN AHEAD | a USER QUESTION invented for the example |
| HOW TO REPORT | a FINDING invented for the example |
| the `<<<LABRYNN_RESULT>>>` block | FOUR column names, in the one block the model is told to emit |

All six now teach the SHAPE and name no subject: the four rival kinds are still
named one by one (*reverse causation (the outcome drives the predictor), a
confounder (a third column drives both), selection, coincidence*), the reporting
example keeps `Pearson r = 0.357, p = 2e-16, n = 500` and loses its invented
pair, and the result block's slots say what goes in them.
`test_the_preamble_still_teaches_every_shape_it_taught` is the half that
matters: **deleting the examples would pass the removal test and make the prompt
worse**, which is the measured harm of the static 26-tool list ("a block the
model has not been told how to READ is a block it treats as furniture").

**THE BUDGET IS UNMOVED AND THE EQUALITY HOLDS.** `preamble_tokens(alpha
reachable)` is **9,244** before and after, headroom exactly **36**, measured on
the same `affordances.build` workspace `test_prompt_compression` pins. The rules
half went 21,196 -> 21,197 characters, which is inside its own floor division;
the schema half did not move at all, because `design_pipeline` is not in the
alpha reachable set, so that description is not in the wire the alpha run pays
for -- CHECKED rather than assumed: `"design_pipeline" in reach` is False, and
neither the old sentence nor the new one appears in the wire JSON. It IS in the
wire of any turn where that tool is reachable, and the new sentence is shorter
than the one it replaces, so the budget cannot move the wrong way there either.
Eight other mentions of the noun survive in `#:` COMMENTS and docstrings, where they record the measured defect — the
coordinator's distinction, and the reason this was not a bulk replace.

**LEAD 2 — "STALE" WAS A SUBSTRING MATCH AND THE SUBSTRING WAS `old`.**
`_workspace_triage_note` flagged any file whose lowercased RELATIVE PATH
contained `old`, `stale`, `backup`, `archive`, `prior`, `last season` or
`last_campaign`, and printed ` STALE/DISTRACTOR` beside it in a note telling the
model to pick "the main non-stale table". So on a real workspace
`household.csv`, `threshold.csv`, `goldfield.csv` and everything under a
directory called `folder/` were all distractors. Three changes:

* **token match, not substring** — the name is split on non-alphanumerics, so a
  word has to BE the word;
* **a hint, not a verdict** — the mark is now `(name hint: may be superseded;
  confirm)` and the note says plainly that it reads the FILENAME ONLY and is not
  evidence. That is `screen_leakage`'s own epistemics for exactly this
  situation, borrowed rather than reinvented: *"This is a hint only; it never
  quarantines on its own and must be confirmed against the data."* It is what
  resolves `archive_2026.csv`, which may be a user's only current file;
* **the two fitted tokens deleted and nothing added.** `last season` could never
  match a token at all (it carries a space) so it was dead code wearing a rule's
  clothes, and `last_campaign` is a phrase from a measured task no fixture here
  exercises. `_SUPERSEDED_NAME_WORDS` is five words and
  `test_the_superseded_word_list_does_not_grow_one_entry_per_benchmark` holds it
  at five.

**LEAD 3 — TWO FIXTURE SUPERLATIVES WERE DECIDING HOW REAL QUESTIONS GET
GATED.** `_ASKS_A_LEAD` read `difference between (?:the )?(?:top|highest|lowest|
richest|purest)`. `richest` and `purest` are the superlatives of two domains
THIS REPOSITORY INVENTED for its own regressions — a placer box, and a
girandole's `gilt_purity_pct` — sitting in the predicate that decides whether a
USER'S question asked for a margin. Deleted; the three generic English
superlatives kept.

**AND GATE 1 CANNOT SEE THIS CLASS, which is why it survived.**
`test_no_benchmark_vocabulary_reaches_the_model` checks what is SAID to the
model. This was a predicate that DECIDES for it, and no gate reads those. That
is written into the code beside the pattern and it is the generalisable finding
of this lead, worth more than the two words.

---

# REFUSED, WITH THE PRICE OF EACH REFUSAL

**A PER-TURN STEP CLOCK ("step 7 of 18" on every turn). REFUSED.** This was the
brief's own hypothesis and it is the shape I was most expected to ship. Priced:
the block is affordable (volatile, so `ALPHA_RUN_CEILING` is untouched;
`prompt_compiler._volatile_blocks` plus one `PromptState` field plus one line in
the byte-gate's `_drive`). I refused it on the measurement. **A clock would have
told the 120b "step 12 of 18" about a budget it had been told it was not
spending** — 10 of its first 12 steps were refusals announced as free — and a
number repeated on every turn is the shape this project has measured being
ignored twice: the per-step grounding note was ignored on eight consecutive
steps, and the futility redirect was ignored on 12 of 15. The notice that ships
fires ONCE, at the only moment it is actionable, and is the same sentence a
measured notice already uses. If a later seat wants the per-turn clock, the
thing to measure first is whether the model's NEXT action changes after it, the
way Q3 measured the redirect.

**MAKING A REFUSED TURN ACTUALLY FREE (not charging `i`). REFUSED, and this is
the one I most wanted.** It would make all four false statements true at once
and hand the 120b back 19 of its 36 steps. It is unsafe at the end of a session
for a reason I can state in numbers: the only remaining bound on a refused turn
would be `max_calls`, which is `ceil(max_steps * 3.2) + 2` — **60 calls on an
18-step run** — so the 120b, which emitted 11 refusals when they cost steps,
could emit about forty when they do not. The futility door cannot stop it
(`recovery.exhausted` is False whenever any route remains, which the ledger
records as true on 8 of 8 recorded `futile_loop` runs) and the ground door only
stops a run that has ground NOTHING. **The refund needs a cap on consecutive
refused turns, and that cap is a behaviour change to the loop's accounting that
I cannot bound in the under-direction without live runs.** Priced for the next
seat: the cap belongs beside `MAX_GROUND_REFUSALS`, the number to measure is how
many consecutive refusals a run has ever recovered from, and the corpus to
measure it on is the `steps` table of every store a field seat has written.

**UN-OFFERING A TOOL THE HARNESS HAS PROVEN FUTILE. REFUSED — it is not a
constraint.** Dropping it from `reachable` is budget-positive (a declared tool
costs +94 even unoffered) and removes its catalogue line from the preamble. But
`_ground_refusal`'s own docstring records why it would be advice with extra
steps: *"the wire schema does NOT narrow what may be emitted: `_as_union`'s
catch-all branch carries every tool left out of `reachable`, on purpose."* The
model could still emit it, recovery would still refuse it, and the step would
still be spent. Shipping it would let me claim a constraint for a change whose
only effect is on what the prompt advertises — and I cannot measure that effect
without the provider.

**THE RECOGNISER CLASS (`_ASKS_A_LEAD`, `_answer_not_self_contained`,
`_missing_requested_deliverable`). TWO WORDS FIXED, THE CLASS REFUSED.** These
are English-shaped regexes deciding what a question means, and a phrasing they
miss is a gate that silently stops applying. I deleted only what is demonstrably
FITTED — two invented domains' superlatives — and left the generic English
alone, because narrowing a refusal gate on judgement rather than measurement is
an under-refusal I cannot bound, and `ledgers/BUILD_GATE.md` records the same
refusal for the same reason ("a guard I cannot bound in the under-refusal
direction is not one I ship at the end of a session"). What would settle it:
replay all three recognisers over the objectives of every run in every field
store and count how many a human reader would say asked for a margin, a
deliverable or a self-contained answer against how many each predicate caught.
That is a measurement, not an afternoon of adding words.

**THE PARTIAL WRITE-UP THAT CARRIED A RAW `profile_dataset` DUMP TO THE USER.
NOT MY FILE** (`partial_report.py`). Unchanged by this seat.

## VERBATIM PATCH FOR THE `recovery.py` OWNER

Three strings in that file tell the model a refused call was free. They are the
ones that fired 19 times on the 120b, and `_refused_turn`'s docstring in
`agent_loop.py` contradicts them. Replace, at `recovery.py:423`, `:505` and
`:555` respectively:

```python
        #  :423, the circling refusal
        "corrections that both failed is what rules them out -- so a third shape "
        f"will fail too AND IT STILL COSTS YOU A STEP.\nWhat failed last time: "

        #  :505
                    f"IT STILL COST YOU A STEP.\nWhat failed last time: "

        #  :555
        f"and {reason}. IT STILL COST YOU A STEP.\n"
```

MEASURED, FIELD_10: `transform_data` was refused as futile 8 times on
`L-120b-hackle` and 11 times on `L-120b-saltern`, 19 of that model's 36 steps,
every one of them announced as free. `agent_loop.py`'s three copies of the same
claim are corrected in this commit;
`test_a_refused_turn_costs_a_step_and_nothing_says_otherwise` greps only
`agent_loop.py`, so this patch is not pinned by anything and will not be noticed
if it is skipped.

---

# GATES, SCORED

**GATE 2.** Declared above, before any test existed. 0 hits each for all 20
identifiers over `ledgers/`, `backend/tests/`, `backend/scripts/` and
`backend/app/`; eleven candidates rejected with their counts. Independently,
`test_no_domain_noun_of_this_file_reaches_the_model` asserts all 20 are absent
from the rendered preamble AND from `agent_loop.py` with comments stripped.

**GATE 1.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` green —
reported with the sweep below. **AND A FINDING ABOUT GATE 1 ITSELF**, which is
worth more than this seat's compliance with it: that gate checks what is SAID to
the model. It cannot see a benchmark noun in a PREDICATE that decides for the
model, which is exactly where `richest` and `purest` were living. Pointing a
gate at the predicates is a job for a seat that owns them all; this is recorded
beside the pattern and here.

**GATE 3, Q1 — HALF CORRECT, AND THE HALF I COULD NOT MEASURE IS DECLARED.**
I predicted the notice fired on 0 of the 4 runs that were cut off. On the STEP
ceiling that is correct by construction and is 0 of 2: no such notice existed,
in `agent_loop.py` or in `prompt_compiler.py`, on any turn of any run. The
window arithmetic is correct too: the window was one CALL wide against a 3.2-
call step, and the live swing was at least 39,240 tokens across a 16,895-wide
window. **What I could NOT measure is whether the token notice actually failed
to fire on the two 20b runs**: the stores hold no per-step usage, so
`remaining` at step 10 is unrecoverable and both "it was jumped" and "it fired
and was ignored" fit the record. I will not report 0 of 4 as measured. The
measured statement is **0 of 2 on the step ceiling, by construction, and a
window demonstrably narrower than one step on the other two** — proved by
execution rather than inference in
`test_the_notice_survives_a_step_that_costs_more_than_one_call`, which is RED at
`8132f3a` and green here.

**GATE 3, Q2 — CORRECT, on both halves and in the right direction.** I
predicted >50% of the 120b's steps and <10% of the 8b's were refused before
execution. Measured: **52.8% and 9.1%**, with the 20b at 31.8% in between — a
monotone dose-response I did not predict and which is the stronger result. The
brief's hypothesis is refuted in its stated form: no run was guillotined at
`max_steps` while making progress. `L-120b-hackle` stopped on `futile_loop`,
`L-120b-saltern` ran out the ceiling with 11 of its last 12 steps refused, and
both 20b runs died on tokens. The clock was missing; the budget was being eaten.

**AND A CORRECTION TO THE BRIEF'S OWN TABLE, recorded because this seat exists
to check figures.** The brief reports `qwen3-8b saltern 8/13, wall 179s, did not
finish`. The store says that run stopped after 5 steps because **the provider
returned 429 and the circuit breaker opened** (`runs.error`: *"provider rate
limited this call (openrouter/qwen/qwen3-8b)"*). It is not a harness failure and
it is not evidence about the 8b's termination behaviour; the 8b's only
completed run finished at step 6. One of the six rows in the measurement that
produced this round's brief is a rate limit.

**GATE 3, Q3 — DIRECTION CORRECT, MY NUMBER OFF BY ONE.** I predicted 17
deliveries and *at least 13* followed by the same refused tool. Measured: **17
deliveries, 12 same-tool** — so the prediction as written is WRONG. Of the 15
deliveries where a next action existed at all (two were the run's final step) it
is 12, or 80%, above the threshold I set; the raw figure is 71%. Both are
reported because quoting the one that clears my own bar and not the one that
does not is how a ledger stops meaning anything.

---

# WHAT WAS NOT TOUCHED, DELIBERATELY

**`prompt_compiler.py` is unchanged.** I own it and the per-turn block would
have gone in it. Having refused the per-turn clock on the measurement above,
there is nothing for it to carry — so `test_the_prompt_is_compiled_not_written`'s
byte-for-byte acceptance gate is untouched and `_volatile_blocks` emits the same
bytes it did at `8132f3a`. Both notices ride in `history`, which is where the
existing token notice has always ridden, and they are built on at most ONE turn
of a run.

**THE PER-TURN COST IS ZERO AND THAT IS WHY IT CLEARS THE WALL-CLOCK BAR.** A
per-turn objective contract was refused once in this project at **+8.4s on a
14.0s turn**. Nothing here adds a per-turn model call, a per-turn engine call or
a per-turn I/O: the widened window is one in-memory `LEDGER.totals` lookup and
two integer operations, and the notices are two f-strings built on one turn in
the life of a run. The preamble is byte-equal in token terms (9,244) and the
volatile prompt is unchanged on every turn except the last.

**`partial_report.py`, `conclude.py`, `antihallucination.py`, `data_engine.py`,
`api/**`, `frontend/**`, `recovery.py` and
`backend/scripts/benchmarks/field10/**`** — other seats'. The one patch I would
otherwise have made in `recovery.py` is written out verbatim above.

## A BOUND ON THE FITTED-VOCABULARY CLASS, since one instance proves nothing

`grep -riwl` over `app/ --include=*.py` for all 20 domain nouns this week's
seats invented — `skep`, `cullet`, `girandole`, `quernstone`, `placer`,
`saggar`, `bodger`, `osier`, `withe`, `hackle`, `saltern`, `bloomhook`, `swage`,
`trammel`, `fyke`, `rushlight`, `garboard`, `lazybed`, `millrind`, `sconce` —
returns **0 files** apart from my own comment naming two of them. So no fixture
NOUN is living in production code.

**That grep would not have found this defect, and that is the finding.**
`richest` and `purest` are not the nouns; they are the superlatives a reader
would form FROM them, and no vocabulary gate greps for a word a fixture
implies. The class is therefore not bounded by a noun sweep, and the honest
statement is that one instance was found by reading the predicate, not by a
search that could be re-run. Pointing a gate at the predicates — "what decides
for the model" rather than "what is said to it" — is the generalisable repair
and it belongs to a seat that owns all three recognisers.

---

# THE UNDER-REFUSAL CHECK ON LEAD 3, from the repository's own corpus

`grep -rn "richest|purest" tests/` finds one objective that reaches
`_ASKS_A_LEAD` in anger: `test_the_harness_only_answers_what_was_asked.py:46`,
*"what is the gap between the richest and poorest withy_bolt yard?"*. It is
**still recognised after the deletion**, through `gap` — so the one case in this
repository that could have regressed does not, and that file is in the
regression set reported below. The other two matches are `clarify` options and a
README sentence, neither of which reaches this predicate.

---

# MUTATION-TESTED IN BOTH DIRECTIONS. 13 of 13 KILLED.

Every guard added or changed, mutated in the detached worktree at `8132f3a`
with HEAD's module copied in, restored from a `.GREEN` snapshot between every
run so no mutation run ever chains with a commit. `__pycache__` cleared before
each run.

| mutation | direction | test that died |
|---|---|---|
| `no_step_ceiling_notice` | re-cut-off | `..._step_ceiling_announces_itself_before_it_fires` |
| `window_stays_one_call_wide` | re-step-over | `..._notice_survives_a_step_that_costs_more_than_one_call` |
| `step_cost_unfloored` | narrower window | `..._window_is_the_runs_own_spend_and_never_narrower...` |
| `a_refused_turn_is_free_again` | false statement | `..._refused_turn_costs_a_step_and_nothing_says_otherwise` |
| `name_match_is_a_substring_again` | **over-flag** | `..._filename_that_merely_contains_old_is_not_called_a_distractor` |
| `name_hint_is_a_verdict_again` | **over-claim** | `..._filename_hint_is_a_hint_and_never_a_verdict` |
| `fitted_word_back_in_the_list` | fitted | `..._superseded_word_list_does_not_grow_one_entry_per_benchmark` |
| `fitted_superlatives_back` | fitted | `..._lead_recogniser_reads_english_not_two_fixture_domains` |
| `subject_back_in_the_result_block` | supplied subject | `..._rendered_preamble_supplies_no_subject_of_its_own` |
| `notice_fires_two_steps_early` | **OVER-ADMIT** | `..._step_ceiling_announces_itself_before_it_fires` |
| `step_cost_is_a_constant` | **fitted constant** | `..._window_is_the_runs_own_spend...` |
| `no_flag_reset_when_the_ceiling_widens` | **OVER-ADMIT (a lie)** | `..._ceiling_that_moves_takes_the_notice_with_it` |
| `the_worked_examples_deleted` | **OVER-CORRECTION** | `..._preamble_still_teaches_every_shape_it_taught` |

**AND ONE OF MY OWN TESTS WAS WEAK, caught by the mutation, recorded because it
is the whole reason to run them.** `no_flag_reset_when_the_ceiling_widens`
SURVIVED the first pass. The fixture stubbed the widening at `step_index >= 2`
on a ceiling of 3, so the notice had not fired yet when the ceiling moved,
clearing the flag was a no-op, and the test could not see the mutation. This is
exactly the failure mode the brief names: *a guard just widened to stop a run
being guillotined has had its "does not conclude prematurely" case untested by
construction.* The widening is now stubbed on the reconsider that FOLLOWS the
notice, and the run has a second real last step that must announce itself.

**A SECOND FAULT IN MY OWN ASSERTION, found while fixing the first.** The
rewritten test counted prompts CONTAINING the notice and asserted 2; it got 3.
The notice goes into `history`, and history is carried into every later turn —
so a prompt containing the notice is not a prompt that fired it. Occurrences are
now counted inside the FINAL prompt, which holds every notice the run sent. The
original test passed only because its ceiling put the single notice on the last
prompt; it was right by luck.

**Re-run after both fixes: KILLED.** 13 of 13.

---

# ONE DEFECT I CAUSED, AND THE LATENT ONE IT EXPOSED

The 15-file regression came back **8 failed against a 7-failed baseline**. The
new red was `test_relationships_wiring.py::test_a_ceiling_that_measured_nothing_
is_still_a_plain_failure`, and it was mine.

**`len(history)` was being read as a step count.** The grounding gate narrows
the offered set at `_GROUND_BY` steps and may end a run past it, and both
conditions were written `len(history) >= _GROUND_BY`. My last-step notice
appends to `history`, so it moved the gate forward by one and a `write_file`
that used to run was refused.

**And this file already knew `history` is not a step count** — 300 lines below
the gate, in its own words: *"`history` takes appends that are not steps (the
last-step notice, the gate refusals), so index N of one list is not index N of
the other."* The fault predates this round and was worse than a one-off:

* `_workspace_triage_note` is appended BEFORE step 1, so on a workspace holding
  any readable file the gate narrowed **one step earlier** than on an empty one.
  A gate that fires at a different step depending on whether the user attached a
  file is keyed on the workspace, not on the run — which is exactly the class
  this round's standing constraint is about;
* every gate refusal appended its own entry and moved the gate again.

Both sites now read the loop's own counters — `i` at the dispatch and
`len(self._steps_so_far)` at the narrowing, which is the same list object as
`result.steps` and so cannot drift. The gate is now deterministic in steps and
independent of what the user uploaded. **The direction is declared: on a
workspace with a triage note the narrowing now fires one step LATER than it did,
so a read-file monoculture gets one more step before it is cut off. That is the
behaviour the number `_GROUND_BY = 3` always said.**

---

# THE CHANGE — EIGHT EDITS, ONE FILE

`app/engines/agent_loop.py`. `prompt_compiler.py` untouched.

1. **`_final_step_notice(step, cap)`** — the step ceiling's last-step notice,
   two integers and no task vocabulary.
2. **One `if` at the top of the loop** — fires it on the last step, reading the
   ceiling CURRENTLY in force so a widening that already happened is reflected.
3. **`_measured_step_cost(steps_taken, floor)`** — this run's own spend per
   step, floored at the caller's reserve.
4. **The token notice's window** — `2 * reserve` becomes
   `reserve + _measured_step_cost(i, reserve)`: one STEP wide, never narrower
   than before.
5. **`_LAST_STEP_INSTRUCTION`** — the advice, held once, because two ceilings
   arrive at the same instruction and two copies of it would drift.
6. **`self._told_last_step = False` in the widening branch** — "last" stays true
   on a movable ceiling.
7. **Six live preamble strings and `_ASKS_A_LEAD`, `_SUPERSEDED_NAME_WORDS`, the
   triage mark** — the generalisation leads, above.
8. **Two `len(history) >= _GROUND_BY` conditions** become step counts.

Three false statements about what a refused turn costs are corrected in the
same file; three more are left for `recovery.py`'s owner with a verbatim patch.

---

# WHAT THIS DOES NOT CLAIM

**It does not claim the 120b now passes.** This seat ran nothing live — the
Field Auditor has the provider, and every figure in this ledger is read from a
store another seat wrote or computed locally. What is claimed is that on its
last step a run now receives the instruction this harness's own comment says
changes behaviour completely (*"an agent told 'this is your last step,
conclude' behaves completely differently from one cut off mid-thought"*), where
before it received nothing; and that the two 20b runs' failure mode — a notice
window a third as wide as one of their steps — is closed by execution, not by
argument.

**The re-measurement that would settle it** is the limit task re-run at HEAD on
all three models and two domains, scored on `calledFinish` and on the 13 checks,
with the step records kept so the refused-turn share can be recomputed. The
number to watch is not the check count: it is **`finish` calls by the 120b**,
which is 0 of 2 today, and the refused-turn share, which is 52.8%.

**And one thing in the user's bar is not addressed by anything here.** Their
third clause is *"anything above 20b should solve every time, FASTER"*. The
120b's 239s and 302s walls were spent largely on refused calls, so removing
those would cut the wall — but nothing in this change removes them. It tells
the run when its budget ends; it does not stop the budget being eaten. That is
the refund-plus-cap work priced above, and it is the next thing this seat would
do with a provider.

---

# RED BASELINE, AND EVERY RED ATTRIBUTED

Derived in a detached worktree at `8132f3a` (`git worktree add --detach`), with
`__pycache__` cleared before every run — a stale `.pyc` has invented phantom
reds in this repository twice. The worktree has no `frontend/node_modules`, so
it can attribute a red but not count one; nothing below needed it to.

**THE SEAT'S OWN SUITES, at pristine `8132f3a` with ONLY my two test files
copied in: 17 of 21 RED.** Every test earns its place and the four that pass are
the ones that should: the two "a run with room left is not told it is on its
last step" cases (no such notice existed to fire wrongly), the preamble budget
equality (36 before and after), and this file's own Gate 1. At HEAD: **21 of 21
pass**, 22 with the strengthened moved-ceiling fixture.

**THE 13-FILE BUDGET/PROMPT RADIUS, pristine `8132f3a`: 7 failed, 212 passed, 1
xfailed.** All seven are other seats':

| test | why |
|---|---|
| `test_budget_headroom::test_a_budget_exhausted_run_with_measurements_finishes_and_is_not_failed` | asserts `"PARTIAL RESULT"` in the answer; that string exists nowhere in `app/` any more |
| `test_budget_headroom::test_a_finished_run_does_not_save_a_pipeline_by_itself` | pre-existing, cause not diagnosed by this seat |
| `test_budget_headroom::test_an_unread_turn_offers_and_does_not_grant` | pre-existing, cause not diagnosed by this seat |
| `test_budget_headroom::test_a_turn_that_asked_for_a_pipeline_gets_one` | pre-existing, cause not diagnosed by this seat |
| `test_step_budget::test_the_untried_paths_are_stated_in_the_users_write_up` | pre-existing, cause not diagnosed by this seat |
| `test_step_budget::test_a_run_that_measured_something_still_writes_it_up` | `"PARTIAL RESULT"` |
| `test_relationships_wiring::test_the_step_ceiling_settles_partially_too` | `"PARTIAL RESULT"` |

`grep -rn "PARTIAL RESULT" app/engines/*.py` returns **nothing**, so **three of
the seven** are one rename in the partial composer that three test files were
never told about — counted by locating the assertion inside its own test
function rather than by counting matches in the file, which would have reported
four. Named here so the owning seat can find them; not touched by this
seat.

**THE GROUND-GATE RADIUS, which my `len(history)` change moves.** Three files —
`test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing`,
`test_agent_loop_wiring`, `test_a_document_read_is_citable_whichever_door_opened_it`
— at pristine `8132f3a`: **6 failed, 98 passed**. The four reds these files show
at HEAD are **all four present in that pristine six**:

    test_a_failed_grounding_call_buys_the_repair_turns_it_would_normally_get
    test_never_reaching_for_one_still_stops_on_schedule
    test_agent_run_persists_steps_and_gates_its_answer
    test_repeated_futile_refusals_stop_before_the_step_ceiling

so none is mine, and two that are red at `8132f3a`
(`test_an_empty_ledger_may_not_quit_and_then_may_not_read`,
`test_a_run_that_will_not_ground_is_stopped_rather_than_bounced`) are green at
HEAD. **DECLARED LIMIT on that comparison**: the pristine run is at `8132f3a`
and the HEAD run is in the shared tree, which has since taken six FIELD_11
commits, so the two greens cannot be attributed to this change rather than to
one of those. What the comparison does establish is the only thing it is used
for — that no red in that radius is new.

Nothing else touched `app/engines/agent_loop.py` or
`app/engines/prompt_compiler.py` between `8132f3a` and the commit below
(`git log 8132f3a..HEAD -- <both paths>` is empty), so this commit reverts no
other seat's work.

---

# HANDOVER

**1. THE RE-MEASUREMENT.** Re-run `scripts/benchmarks/field10/p1_limit.py` at
this commit on all three models and both domains. The number that answers the
user is not the 13-check score: it is **`finish` calls by the 120b (0 of 2
today)** and **the refused-turn share (52.8%)**. The read side needs one
addition to report the second — `p1_limit.py`'s `case_read` already walks the
step rows, and a step whose observation starts `NOT RUN`/`FINISH REFUSED` is the
whole predicate. That file is the Field Auditor's.

**2. THE REFUND, WITH ITS CAP.** Priced above: a refused turn costing no step
would hand the 120b back 19 of 36 steps, and the only remaining bound would be
`max_calls` at 3.2x — about forty refusals on an 18-step run. The cap belongs
beside `MAX_GROUND_REFUSALS`; the number to measure first is how many
CONSECUTIVE refused turns a run has ever recovered from, over the `steps` table
of every field store. If that number is small, the cap is small and the refund
is safe.

**3. THE THREE `recovery.py` SENTENCES.** Verbatim patch above. Nothing pins
them.

**4. A GATE POINTED AT THE PREDICATES, not at the prose.** Gate 1 checks what is
said to the model. `richest`/`purest` lived in a predicate and no gate reads
those. A noun sweep would not have found it either, because they are
superlatives a fixture IMPLIES rather than words it contains. Whoever owns
`_ASKS_A_LEAD`, `_answer_not_self_contained` and `_missing_requested_deliverable`
together should replay all three over the objectives of every recorded run and
count what each catches against what a reader would say the question asked.

**5. `len(history)` IS NOT A STEP COUNT, anywhere.** Two sites are fixed here.
`agent_loop.py:9758` (`self._switch_mark = len(history)`) is a different use —
a position, not a count — and is correct as it stands; I checked it rather than
assume. `prompt_compiler.PromptState.history_len` is also a true length and is
rendered as one.

## THE COMBINED RUN AT HEAD: 11 failed, 334 passed, 1 xfailed — ZERO NEW REDS

All 18 files above, in the shared working tree at HEAD with `__pycache__`
cleared (4m 40s). Every one of the eleven is named in the two baseline tables:
the seven of the budget/prompt radius, and the four of the ground-gate radius
that are red at pristine `8132f3a` with nothing of mine present. **The 22 tests
this seat added are among the 334.**

    FAILED test_budget_headroom::test_a_budget_exhausted_run_with_measurements_finishes_and_is_not_failed
    FAILED test_budget_headroom::test_a_finished_run_does_not_save_a_pipeline_by_itself
    FAILED test_budget_headroom::test_an_unread_turn_offers_and_does_not_grant
    FAILED test_budget_headroom::test_a_turn_that_asked_for_a_pipeline_gets_one
    FAILED test_step_budget::test_the_untried_paths_are_stated_in_the_users_write_up
    FAILED test_step_budget::test_a_run_that_measured_something_still_writes_it_up
    FAILED test_relationships_wiring::test_the_step_ceiling_settles_partially_too
    FAILED test_a_run_that_observed_nothing...::test_a_failed_grounding_call_buys_the_repair_turns...
    FAILED test_a_run_that_observed_nothing...::test_never_reaching_for_one_still_stops_on_schedule
    FAILED test_agent_loop_wiring::test_agent_run_persists_steps_and_gates_its_answer
    FAILED test_agent_loop_wiring::test_repeated_futile_refusals_stop_before_the_step_ceiling

`test_relationships_wiring::test_a_ceiling_that_measured_nothing_is_still_a_
plain_failure` — the one red this round CAUSED, before the `len(history)` fix —
is green.

NO LIVE-LLM WORK WAS RUN BY THIS SEAT. Every figure in this ledger is read from
a store another seat wrote (opened `mode=ro`) or computed locally with no
provider.
