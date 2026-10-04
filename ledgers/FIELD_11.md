# FIELD_11 — AGENT A, FIELD AUDITOR (2026-10-04). Round 4.

Traces only. **No fix is proposed and nothing under `app/` or `frontend/` is
written by this seat.** I own `backend/scripts/benchmarks/field10/**` and this
file. Start commit `8132f3a`. A seat named TERMINATE owns
`app/engines/agent_loop.py` and `app/engines/prompt_compiler.py` this round.

## THE BRIEF, verbatim from the user

> "As a model gets bigger and smarter, the response quality should increase and
> not decrease. Find the area which is making bigger models overthink. Find
> core problem areas."

A measurement, not a fix request. The prior round's limit-task figures
(`scripts/benchmarks/field10/p1_*.json`) invert the user's expectation on both
axes at once: `gpt-oss-120b` used the most tools, never called `finish` on
either domain, and was the SLOWEST (302 s vs 137 s).

---

## GATE 3 — THREE QUESTIONS, COMMITTED BEFORE ANY PROBE CODE

**Q1. On fresh limit-task runs at `8132f3a` (the join fix in), does any byte of
the prompt actually sent name the step index or the ceiling — and does the 120b
call `finish` once the join bug cannot eat its budget?**

PREDICTION: **ZERO bytes, in every arm.** Not a wording problem: `PromptState`
(`prompt_compiler.py:543-599`) has twenty fields and not one could carry a step
count or a ceiling, so a budget signal has no slot to travel in. The only
`steps left` strings in the loop (`agent_loop.py:8631`, `:8653`) sit in the
moonshot/deadlock branch and carry **no number** even when they do fire. And I
predict the 120b **still fails to call `finish` on at least 1 of 2** fresh
control runs — i.e. the join bug was not the whole of it.

**Q2. Does a per-turn step clock, injected probe-side (nothing under `app/`
touched), make the 120b conclude?**

PREDICTION: **YES on the 120b** — `finish` on >=2 of 3 clocked runs against <=1
of 3 unclocked — and **no measurable effect on the 8b and 20b**, which already
conclude. If that holds, the inversion is harness-caused and the missing signal
costs about twenty tokens. SECOND, RISKIER HALF: I predict the clock **lowers
the 120b's tool breadth** (below the 8 wanted tools it reached unclocked) and
may therefore not raise the check score — the clock would then buy an answer by
buying less investigation, which is a trade to disclose rather than a free win.

**Q3. Does a much larger budget (36 steps, no clock) make the 120b conclude?**

PREDICTION: **NO.** If persistence without a clock is the mechanism, doubling
the ceiling doubles the rope and the model still never decides to stop: it dies
at 36 instead of 18 with wall-clock roughly doubled. If it DOES conclude at 36,
then the 120b is merely slower per unit of progress, the defect is "a budget
too small for a bigger model", and that is a different fix. **This is the
question that separates "no clock" from "not enough steps", and it is the one
I most expect to be wrong about.**

Scored at the end of this file.

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**TRUCKLE** (`truckles.csv`) and **BAVIN** (`bavins.csv`). Every identifier
`grep -riw`'d four ways — `ledgers/`, `backend/tests/`, `backend/scripts/`,
`backend/app/` — BEFORE any probe existed. **0 hits each:**

    truckles  truckle_id press_code curd_room rind_firmness firmness_index
              whey_mass pressed_on hoop_count salt_rub
              Hollinsclough Marchbank Tydderley   room_lookup scald_log
    bavins    bundle_id stack_code faggot_stack bind_tightness tightness_index
              sarking_mass bound_on withy_count bark_grade
              Peddimore Oakenclough Stirchley    stack_lookup bind_log

REJECTED as already spent (non-zero): `tenter` (6), `marlpit` (62), `quern`
(7), `querns` (2), `hung_on` (2), `dye_lot` (2).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed**, with
`__pycache__` cleared first. No domain word of mine reaches `app/`; this seat
writes nothing there.

---

*(findings below, written after the probes ran)*

---

# WHAT WAS MEASURED, AND WHERE IT WAS MEASURED

Every live figure in this file was taken on a process that echoed a
per-process `PONG-<nonce>` back verbatim. `describe_active_model()`'s flag is
never trusted; it is RECORDED beside the nonce and twice in this round it
disagreed with reality in both directions.

**THE A/B RUNS ARE PINNED.** The first matrix attempt ran out of the shared
checkout and another seat edited `app/engines/agent_loop.py` at 21:12:16,
mid-matrix -- the second run died on `AttributeError: 'AgentLoop' object has no
attribute '_measured_step_cost'`. An A/B whose arms run different product bytes
measures the edit, not the arm. Everything in the matrix below was re-run from
`git worktree` at `8132f3a`, clean apart from this seat's own untracked probes.

**TWO RUNS ARE DECLARED AND DISCARDED:** `K-120b-truckle-c1` and
`K-120b-bavin-k1`, taken off the dirty tree before I noticed. The first is
quoted once below as ORIENTATION ONLY and is not in any count.

**A CONFOUND I DID NOT CONTROL, as in FIELD_09:** `ps -W` showed three other
`backend/.venv` python processes. Wall-clock is an upper bound under unknown
concurrent load, and that matters here because wall-clock is one of the two
axes the user's expectation inverts on.

**AND THE PINNED TREE NEEDED `.env` COPIED IN.** `backend/.env` is gitignored,
so a worktree has no provider. The nonce guard caught all fourteen runs
immediately with `flag said is_mock=True` -- the one case where the flag and
the nonce agreed, and the only reason the matrix was not silently scored
against a mock.

---

# A CLOSED CYCLE THE HARNESS AUTHORS BOTH HALVES OF

    Failure:  the futility guard sends the model to `run_python`; `run_python`
              sends it back to `transform_data`; `transform_data` is refused
              again. Eleven of eighteen steps, and the note claims each one
              was free.
    Layer:    recovery engine / grounding contract

Error-class census over the pre-fix limit-task stores, read cold in a separate
process with no provider (`p2_clock.py trace`):

    gpt-oss-120b  hackle    RefusedAsFutile  8  retryable_modified 2   of 18
    gpt-oss-120b  saltern   RefusedAsFutile 11  retryable_modified 2   of 18
    gpt-oss-20b   hackle    RefusedAsFutile  1  RefusedBeforeExecution 3
    gpt-oss-20b   saltern   RefusedBeforeExecution 3
    qwen3-8b      hackle    NotApplicableHere 1 RefusedBeforeExecution 1
    qwen3-8b      saltern   InvalidArguments 1

**61% of the 120b's saltern budget went to a tool the harness had already
refused.** The refusal note, `app/engines/recovery.py:419-427`, as it reached
the model on step 17 of 18 (`run-913e86ef-agent-17`):

    NOT RUN. transform_data has failed 2 DIFFERENT ways this run
    (retryable_modified; steps 2, 4), each time with different arguments. The
    arguments are not the problem - two corrections that both failed is what
    rules them out - so a third shape will fail too and NO STEP WAS SPENT ON IT.
    What failed last time: InvalidArguments: join right 'data/floor_lookup.csv'
    does not exist
    ...
    Either another tool has to answer this question, or the question needs
    restating. Say which.

**"no step was spent on it" is false, and the row carrying the sentence is the
proof.** `agentAction.index` on that row is **17**. `for i in
range(_budget.HARD_CEILING)` at `agent_loop.py:5996` has already advanced,
`_persist_step` has written the row (`agent_loop.py:7144`), and the futile
branch at `:7189` ends in `continue`, which advances `i` again. The turn is
consumed in full and the model is told it was free -- so a model trying to be
frugal has no reason to stop re-sending, and the 120b re-sent eleven times.

**The note's two options exclude concluding.** "Either another tool has to
answer this question, or the question needs restating." There is no third
clause offering `finish` with what is already held, on the one message a
circling run reads most often.

**THE CYCLE ITSELF.** The refusal's own `STILL OPEN` block names the route:

    1. ANOTHER TOOL, named by this one's own registration: run_python --
       needs code, which the failed call did not carry

The 120b took it. Its `run_python` step is correct code -- read both files,
`merge(lookup, on='shed_code')`, `groupby(...).mean()`, sort, subtract the
margin -- and the harness's reply to it was:

    GROUNDING: none. You wrote this script, so what it printed is your word,
    not a measurement - nothing in this output can support a figure in your
    final answer.
    ...
    transform_data on the ORIGINAL file takes it: derive, then aggregate ...

So the futility guard points at `run_python` and `run_python` points back at
`transform_data`, which is refused on sight. The 120b-saltern then called
`transform_data` **six more times** after its own script had already computed
the answer. Both signposts are the harness's own prose, and together they close
a loop with no exit -- and nothing in the prompt tells the model how many
times round it can afford to go.

### Smallest failing behaviour

Make any tool fail twice for an argument reason, then call it a third time. The
refusal arrives, the step row is written, the index advances, and the text says
the step was free.

### Not-allowed fixes

* Do NOT weaken the `run_python` grounding rule. It is the reason a model's own
  arithmetic is not evidence, and FIELD_09 recorded what re-admitting it cost.
* Do NOT exempt `transform_data` from the futility guard. The guard was right
  on the facts it had. What is wrong is that it prices the turn at zero and
  offers no door to an answer.

---

# A FIGURE THE HARNESS ITSELF RE-DERIVED WAS WITHHELD FROM THE USER

    Failure:  `run_python`'s result block was independently re-derived and
              ADMITTED (`groundingKind: replayed_derivation`), and the partial
              door refuses to quote it by design. The user got a column schema
              instead.
    Layer:    partial answer composer

Run `run-e4f151bf`, 120b, hackle. The step row, cold:

    step 16   tool run_python   groundingKind: replayed_derivation

`replayed_derivation` is the harness's own recomputation agreeing with the
model's -- the strongest grounding label in the product. `_partial_answer`
excludes it anyway, and says so in its own docstring,
`agent_loop.py:8293-8296`:

    # `run_python` stays excluded even when its result block WAS
    # independently re-derived and admitted: what would be quoted is still
    # the script's own stdout, and generated source never leaves.

What the user holds instead, `output:run-e4f151bf.answer`, 4,363 characters,
first lines:

    This run measured 3 step(s) with profile_dataset, rank_signals,
    screen_leakage, but stopped before writing a final conclusion.

    Evidence checked so far:
    - Step 0 (profile_dataset)
    fileName: hackle runs (final) 3.csv
    fileSize: 890
    columns[8]{name,type,sampleValues,levels,nullCount,distinctCount,min,max,mean}:
      run_id,text,R0001|R0002|R0003|R0004|R0005,...
    previewRows[10]{run_id,shed_code,yarn_twist,...}
    targetCandidate: laid_on

`basis: measured_from_rows` and `flags[5]{column,check,severity,detail}`
follow. **The run says it "measured 3 step(s)" and it took 18** -- correct
about measuring steps, and read by a user as a run that barely started.

**MY OWN INSTRUMENT'S BLIND SPOT, recorded because it would read as a clean
check.** `p1_limit`'s `noHarnessTextLeak` PASSES on this answer: it looks for
four named markers (`groundingKind`, `certifiable`, `max_steps_partial`,
`RefusedBefore`) and this is a different dialect of the same thing. No marker
list can see `previewRows[10]{...}`.

**And the rescue composer exists and fired for a SMALLER model.** The 20b's
saltern partial, cold off `output:run-14b2bfdb`:

    Answer: F1 leads with 61.400; the next highest is F2 at 57.567, so the
    measured lead is 3.833.

3.833 is correct to the digit -- this probe computes the truth from the same
rows it writes and `demo()` asserts it. `_measured_lead_summary`
(`agent_loop.py:8415-8441`) composed it deterministically with no model call,
and it reads **only** steps where `step.tool == "transform_data"`
(`:8424`). The 120b -- whose `transform_data` was refused eleven times and
whose aggregate therefore lived in `run_python` -- gets nothing from it. The
one path that hands a ceiling-stopped run its answer is keyed on the single
tool the bigger model was blocked from using.

Note what the 20b's rescue reports: `F1` and `F2`, the CODES. The readable
names were in the lookup -- the join the whole task is built around.

---

# CONCLUDING IS THE MOST HEAVILY GATED ACTION IN THE LOOP

    Failure:  `finish` passes ~15 distinct refusal gates; a longer, more
              detailed answer offers more surface to them, so a better writer
              is refused more often and pays a step each time.
    Layer:    finish door

Fifteen distinct refusal headlines stand in front of an answer --
`agent_loop.py:1074 :8669 :8734 :8826 :8863 :9043 :10020 :10113 :10123 :10166
:10393 :10451 :10560 :10703 :10812 :11034 :11146 :13395`.

The six finish refusals the 20b took, quoted off its own step rows
(`run-f6587dc1`, `run-14b2bfdb`):

    finish@2   REQUESTED DELIVERABLE MISSING: the user asked for a durable
               output ... but no step created a file artifact
    finish@4   FINISH REFUSED by the evidence gate. The answer contains central
               deliverable claims that no recorded step verifies
    finish@5   ungrounded: 2024 appears in no recorded observation for this run,
               and is not a difference, ratio or percentage
    finish@6   ungrounded: 'highest' ranks something this run never ranked; the
               recorded ordering covers floor_code
    finish@7   this sentence asserts a joint relationship over crust_depth,
               floor_code, and ...
    finish@10  4 claim(s) that nothing this run measured supports

**`ungrounded: 2024` is the YEAR in the protocol note's own sentence** ("The
2024 report concluded that ..."). The task asks the model to adjudicate that
report; the gate refuses the answer for naming its year. Each of these six cost
a step, and `run-f6587dc1` then died with *"The token budget ran out before the
agent wrote its conclusion"*.

This is a capability penalty independent of any clock: the gate counts claims,
and a model that writes a fuller answer makes more claims. The 8b's winning
answer is 300 characters.

### Not-allowed fixes

* Do NOT exempt a vocabulary by name. FIELD_09 recorded why
  (`api/workflows.py:54`, the deny-list shape that cost a leak).
* Do NOT drop the artifact gate. The task names three deliverables and the user
  is owed them.

---

# A THIRD PENALTY: THE BUDGET CONSTANTS ARE ONE MODEL'S, MEASURED ONCE

    Failure:  the token and call ceilings are `max_steps x` a constant measured
              on a single alpha run, with no per-model term. A model with a
              longer reasoning trace spends a shared budget faster.
    Layer:    budget derivation

    agent_loop.py:796    MEASURED_CALLS_PER_STEP  = 3.2
    agent_loop.py:1045   MEASURED_TOKENS_PER_STEP = 27_000
    agent_loop.py:1304   return max(DEFAULT_MAX_TOKENS,
                             int(max_steps * MEASURED_TOKENS_PER_STEP) + ...)
    agent_loop.py:5626   max_calls=math.ceil(max_steps * MEASURED_CALLS_PER_STEP)
                             + FINISH_CALLS

Both docstrings say what they are -- *"MEASURED on an alpha run of 28
professional tasks"* -- and neither is a function of the model. The capability
board the factory ALREADY READS, recorded in every run JSON of this round, says
`max_output_tokens` is **8,192** for the 8b, **32,768** for the 20b and
**117,964** for the 120b: a 14x spread across the three models, against one
shared per-step constant.

Measured consequence: `gpt-oss-20b` exhausted its 513,000-token budget
(`max(200_000, 18 x 27_000 + 27_000)`) in **11** steps -- about 47k per step
against a 27k constant -- on BOTH domains, and both stop details read *"The
token budget ran out before the agent wrote its conclusion"*. Two of the six
pre-fix runs died at a ceiling derived from another model's trace length.

**CREDIT WHERE IT IS DUE AND IT MATTERS FOR THE FIX:** `_measured_step_cost`
(`agent_loop.py:7881`) already does the right thing for the HEADROOM check --
"total spend divided by steps taken is a fact about this run". Its own
docstring names `MEASURED_CALLS_PER_STEP`'s 3.2 as the thing it refuses to be.
The two sibling ceilings at `:1304` and `:5626` were not given the same
treatment, and they are the ones that decide how big the run is.

---

---

# THE SLOWEST MODEL IS NOT SLOW. IT IS GIVEN MORE STEPS.

    Failure:  the user's wall-clock observation and the user's quality
              observation are ONE mechanism, not two. Per model call the
              biggest model is no slower than the middle one, and the SMALLEST
              model is by far the slowest.
    Layer:    the same one -- step count

Wall-clock decomposed on the pre-fix stores, from the step rows' own
timestamps and `durationSec` (tool execution time), against the wall-clock the
driving process measured:

| run | steps | wall s | **s / step** | model s | tool s |
|---|---|---|---|---|---|
| qwen3-8b hackle | 6 | 206.0 | **34.3** | 205.8 | 0.21 |
| qwen3-8b saltern | 5 | 178.6 | **35.7** | 178.4 | 0.19 |
| gpt-oss-20b hackle | 11 | 136.8 | **12.4** | 136.6 | 0.25 |
| gpt-oss-20b saltern | 11 | 184.1 | **16.7** | 183.8 | 0.31 |
| gpt-oss-120b hackle | 18 | 239.2 | **13.3** | 236.1 | 3.06 |
| gpt-oss-120b saltern | 18 | 302.1 | **16.8** | 299.3 | 2.78 |

**Per step the 120b and the 20b are indistinguishable (13.3/16.8 against
12.4/16.7) and the 8b is 2.1-2.9x slower than either.** Tool execution is
0.2-3.1 seconds of a 136-302 second run: over 98% of every run is model calls.

So "the biggest model was the slowest" is a STEP-COUNT statement. 302 seconds
is 18 x 16.8; 137 seconds is 11 x 12.4. Nothing about the 120b's latency
inverts the user's expectation -- the harness simply let it spend three times
as many turns as the 8b and charged the difference to the clock.

**This collapses two apparent problems into one.** Whatever governs how many
steps a model takes before concluding governs BOTH axes the user named. The 8b
is the fastest end to end and the slowest per call, which is the same fact read
twice.

### Real-user equivalent

A user who concludes "the big model is slow" would reach for a faster provider
and get a worse answer for the same wait. The lever is where the run stops, not
which model answers.

---

---

# THE SINGLE NUMBER: THE BIGGER THE MODEL, THE MORE OF ITS BUDGET THE HARNESS SPENDS ON NOTHING

    Failure:  the share of a run's turns that execute no tool rises
              monotonically with model size, and every one of them is charged
              against the conclusion while the refusal text says it was free.
    Layer:    recovery engine / finish door, priced by the agent loop

Per run, read cold off the step rows. `notRun` counts
`RefusedAsFutile` + `RefusedBeforeExecution` -- turns where the harness
declined to execute anything at all. `failed` counts turns that ran and
errored.

| run | steps | notRun | failed | charged, nothing delivered |
|---|---|---|---|---|
| qwen3-8b hackle | 6 | 1 | 1 | 33% |
| qwen3-8b saltern | 5 | 0 | 1 | 20% |
| gpt-oss-20b hackle | 11 | 4 | 2 | 55% |
| gpt-oss-20b saltern | 11 | 3 | 0 | 27% |
| gpt-oss-120b hackle | 18 | 8 | 2 | **56%** |
| gpt-oss-120b saltern | 18 | 11 | 2 | **72%** |

**Across its two domains the 120b paid for 19 of 36 turns on which the harness
executed nothing.** The 8b paid for 1 of 11.

The mechanism is not that the big model is worse at calling tools. Its calls
are better: it is the only model in the set that read the protocol, chose the
join the question requires, and -- when the join was blocked -- wrote correct
pandas that computed the answer. Each of those decisions walked it into a
different guard, and every guard charges a turn and tells it the turn was free.

### Why this matters

This is the user's question answered at the level of a number. Capability
converts into DEEPER CORRECT ATTEMPTS, deeper attempts meet more guards, each
guard costs a turn, and nothing in the prompt lets the model see the running
total. The harness's cost structure is therefore not neutral with respect to
model quality -- it is regressive in it.

---

---

# THE CLOCK: WHAT EXISTS, WHAT DOES NOT, AND THE FLAG THAT SWALLOWS THE FIX

    Failure:  at the measured commit the harness discloses its budget on the
              TOKEN ceiling only. The STEP ceiling arrives in total silence --
              and the two doors share one flag, so disclosing either one
              silences the other for the rest of the run.
    Layer:    agent loop (the disclosure) / prompt compiler (no slot for it)

## What reaches the model, at `8132f3a`, checked on the bytes

A prompt built through the product's own compiler on a fully populated state,
all three profiles (`p2_clock.py bytes` -> `p2_bytes.json`):

    prompt chars                        20,075   (stable 19,500 / volatile 573)
    occurrences of "budget"                  2   -- both qualitative, no number
    occurrences of "how many steps"          0
    budget-needle hits (16 phrasings)        1   -- "last step", a FALSE
                                                   POSITIVE: the bytes are
                                                   `summarise(answer)` described
                                                   as "the name the plan uses
                                                   for its last step"

The needle list is deliberately wide, including bare `ceiling`, because a false
positive weakens my own claim and that is the right way round for a claim of
absence.

And the preamble asks the model to ration the thing it is not shown.
`agent_loop.py:2643-2644`, verbatim:

    "BE DELIBERATELY LAZY. Every step spends budget the CONCLUSION needs, and a run that "
    "measures well and never gets to write an answer has produced nothing.",

and at `:2657`:

    "These three are gated and the gate will refuse you, so an unasked-for attempt costs a step and returns nothing."

**It is a type-level absence, not a wording one.** `PromptState`
(`prompt_compiler.py:543-599`) has **20 fields** and none of them could carry a
step index or a ceiling:

    affordances attempt_ledger citable dataset_path handing_off handoff
    history_kept history_len objective objective_contract plan_approach
    plan_progress plan_steps reachable read_ledger recall standing untested
    workspace_state workspace_tree

The only name that matches the search is `plan_steps`, a `bool` guard on
whether the plan block renders. The nearest thing to a clock that DOES reach
the model is `plan_progress` -- `"2 of 6 done"` -- and it counts PLAN steps.
The plan has six; the loop has eighteen. A model reading it is told it is a
third of the way through a different budget.

## The one disclosure that does exist, and the door it is not on

`agent_loop.py:6028` at `8132f3a`:

                if remaining < 2 * reserve and not self._told_last_step:
                    ...
                    self._told_last_step = True
                    history.append(self._last_step_notice(remaining, reserve))

`_last_step_notice` (`:7789` at `8132f3a`) is good prose and says the right
thing -- *"THIS IS YOUR LAST STEP. About N tokens remain and a finish turn
costs about R ... A partial answer that says what is settled and what is not is
a correct answer"*. **It is gated on `remaining`, which is TOKENS.** There is
no equivalent on the step ceiling at this commit: `_settle_at_ceiling` is the
first thing the run does about step 18, and by then nothing can be said to the
model because there is no turn left to say it in.

That is the asymmetry. Of the six pre-fix runs, the two that died on tokens
(`gpt-oss-20b`, both domains) had a door that announces itself; the two that
died on steps (`gpt-oss-120b`, both domains) did not.

## CREDIT, AND THE LIMIT MY MEASUREMENT CAN SPEAK TO

While this ran, the seat holding `agent_loop.py` added `_final_step_notice`
(working tree `:7933`, called at `:6145`) -- the step-ceiling twin, whose
docstring quotes the same grep this file ran:

    WHY IT IS A FACT AND NOT ADVICE. The harness has always known this
    number and never said it. `grep "steps remaining|steps left|max_steps"`
    over `prompt_compiler.py` returns nothing ... Telling it is the harness
    disclosing its own clock, which is the opposite of telling the model to
    try harder: the thing that changes is what the model KNOWS, not how hard
    it is being asked to work.

That is the right diagnosis and I am not re-litigating it. Three limits my
numbers do speak to, offered as measurements rather than as review:

**1. `_told_last_step` IS ONE FLAG FOR TWO FACTS.** Both doors read
`if not self._told_last_step` and both set it True; the only reset
(working tree `:7361`) is on a ceiling WIDENING. So a run whose token notice
fires at step 5 can never be told "this is step 18 of the 18 this run has",
and a run told the step fact is never told the token fact. The shared
`_LAST_STEP_INSTRUCTION` at `:1310` is commented "One copy, because there are
TWO ways to arrive at one ... Two copies of it would drift" -- correct about
the INSTRUCTION, and the FLAG is shared too, where sharing is not safe.

**2. IT FIRES ONE STEP FROM THE END, AND THE DAMAGE IS DONE BY THEN.** The
120b had spent 8 and 11 of its 18 turns on refused calls BEFORE step 18. A
notice on the last step cannot undo a course that needed changing at step 6.
The arm below tests the other shape -- the count on EVERY turn -- for exactly
this reason.

**3. "IT MUST BE finish(answer)" IS AN INSTRUCTION THE FINISH DOOR CAN
REFUSE.** Fifteen refusal gates stand in front of `finish`, and a finish
refused on the last step leaves the run with no turn to try again -- so the
notice converts "I ran out of steps" into "I was refused on my last step" and
the user still gets the partial dump. MEASURED on the clocked 120b run below,
which called `finish` at step 5 and took `RefusedBeforeExecution`.

---
