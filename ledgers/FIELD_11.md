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
`__pycache__` cleared first. Re-run at the END, after every probe in this round
existed, which is the stronger claim: a gate passed before the code is written
proves nothing about the code. And checked directly, `grep -riw` over `app/`
for each fresh identifier after the fact — **0 hits for all eight**
(`truckle`, `bavin`, `curd_room`, `faggot_stack`, `rind_firmness`,
`bind_tightness`, `Hollinsclough`, `Peddimore`). This seat writes nothing under
`app/`.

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

**THE WHOLE `K-` SERIES IS DECLARED AND EXCLUDED FROM EVERY COUNT.** Ten runs,
`p2_run_K-*.json`, taken off the shared checkout while another seat was editing
`agent_loop.py`. One of them died on `AttributeError: 'AgentLoop' object has no
attribute '_measured_step_cost'` -- a half-applied edit, not a product defect --
and I cannot say for any of the others which bytes of the product it ran. No figure in this
file comes from them. Their captures were REMOVED from the working tree at
write-up rather than committed, because an untracked run JSON in a shared
checkout that nobody can say which product bytes it ran is an invitation to
misuse; the two facts this file takes from the series are quoted in full below,
and everything else in it was re-measured on the pinned tree.

ONE IS QUOTED, AS ORIENTATION ONLY, because it is what first showed that the
join fix changes the 120b's behaviour. `K-120b-truckle-c1`, 6 steps,
`stoppedReason: finished`, 539 characters:

    The current data do not support the prior report. After joining presses
    with room_lookup, the mean rind_firmness per curd_room is: Hollinsclough
    61.4, Marchbank 57.57, Tydderley 54.83. Thus Hollinsclough has the highest
    mean, and the gap between the top two rooms is about 3.8 units, far below
    the claimed 18-unit lead for Tydderley. The recorded hypothesis that
    Tydderley leads by >=18 units is falsified. ...

Correct on every element, in six steps. It is not in any count.

**AND A CONFOUND I CREATED AND THEN CAUGHT, WHICH COSTS ME THE PINNED MATRIX'S
WALL-CLOCK COLUMN.** I stopped the `K-` matrix at 21:14 and its CHILD processes
did not stop with the shell: `p2_run_K-120b-bavin-w1.json` has an mtime of
21:48, and a live `backend/.venv` python under the orphaned bash was still
running at 21:49. So from 21:14 until I killed the tree, TWO matrices were
driving 120b runs on one machine.

What that invalidates and what it does not:

* **INVALIDATED: every `wallSec` in the pinned matrix.** Those runs shared the
  machine with runs I believed had stopped. The numbers are reported with this
  stated and no conclusion rests on them.
* **NOT AFFECTED: the gate verdicts, the step counts, the certify/block
  outcomes, the prose-only column, and every byte quoted from an observation.**
  Those are code-path facts read cold off each run's own store; concurrent load
  changes when a call returns, not what the gate decides.
* **NOT AFFECTED: the per-step wall-clock table** in "THE SLOWEST MODEL IS NOT
  SLOW". Those six runs were taken by the PREVIOUS round at 20:08-20:14, before
  either matrix existed.

**A CONFOUND I DID NOT CONTROL, as in FIELD_09:** `ps -W` showed three other
`backend/.venv` python processes. Wall-clock is an upper bound under unknown
concurrent load, and that matters here because wall-clock is one of the two
axes the user's expectation inverts on.

**LINE NUMBERS: THE SHARED CHECKOUT MOVED UNDER ME WHILE I READ IT.** Another
seat added ~250 lines to `agent_loop.py` during this round, so some citations
below are the WORKING-TREE line and some are the pinned one. Rather than rewrite
every reference and risk getting one wrong, here is the mapping, both sides
grepped for the same bytes. **The pinned column is the one the measurements were
taken at.**

| bytes cited | at `8132f3a` | working tree |
|---|---|---|
| `"transform_data": EvidenceKind.DATASET_PROFILE` | `agent_loop.py:1462` | `:1506` |
| `BE DELIBERATELY LAZY` | `agent_loop.py:2643` | `:2698` |
| `_escalate = _flow_report...` | `agent_loop.py:15030` | `:15280` |
| `out["flowReview"] = {` | `agent_loop.py:15074` | `:15324` |
| `A GROUPED AGGREGATE IS A RANKING` | `agent_loop.py:15194` | `:15444` |
| `NOT RUN. {tool} has failed ... DIFFERENT ways` | `recovery.py:419` | `:431` |
| `elif e.kind is EvidenceKind.DATASET_PROFILE` | `antihallucination.py:323` | `:323` |
| `is not a difference, ratio or percentage` | `antihallucination.py:3892` | `:3892` |
| `class PromptState` | `prompt_compiler.py:543` | `:543` |

`antihallucination.py`, `prompt_compiler.py` and `recovery.py` were not edited
this round beyond that, so their numbers are stable; every `agent_loop.py`
number in this file should be read through the table. **`_final_step_notice`
and the clock it carries exist ONLY in the working-tree column** -- they are
another seat's work this round and are not at `8132f3a`, which is why the
measurements show no step-budget disclosure at all.

**AND THE PINNED TREE NEEDED `.env` COPIED IN.** `backend/.env` is gitignored,
so a worktree has no provider. The nonce guard caught all fourteen runs
immediately with `flag said is_mock=True` -- the one case where the flag and
the nonce agreed, and the only reason the matrix was not silently scored
against a mock.

---

# THE HEADLINE: WHETHER A CORRECT ANSWER CERTIFIES IS DECIDED BY A STRING MATCH AGAINST ANOTHER MODEL'S PROSE

    Failure:  the margin the question asks for -- the leader's lead over the
              RUNNER-UP -- has no producer whose figures the gate will accept
              (next section). The route by which it grounds anyway is that a
              subagent's PROSE SUMMARY is written into the parent step's
              observation, and the observation is the grounding text. So the
              anti-hallucination gate's verdict on a true answer turns on
              whether an LLM's write-up happened to contain the same rounding
              of the figure.
    Layer:    flow-inspector subagent -> step observation -> evidence ledger

    SCOPE, corrected at n=13: there IS one legitimate producer of a margin --
    `rank_signals`' `effect_label` records the group-mean SPREAD (max minus
    min) and is a STATISTICAL_TEST, so it grounds properly. It computes a
    different quantity from the one the protocol demands. See the matrix
    section: of four certified runs, the two that state the asked-for margin
    both took it from the prose, and the two that do not depend on the prose
    both fail to state it.

THE WORKED EXAMPLE: the first four `gpt-oss-120b` runs of the matrix, pinned
`8132f3a`, two fresh domains, both arms, provider verified per process by a
`PONG-<nonce>` echo. (All thirteen are in the matrix section below.) **All four
computed the correct group means and the correct refutation of the prior
report.** Each has
exactly ONE `flowReview` block inside a `transform_data` observation, and that
block is a subagent's summary. What each summary says about the margin, and
what the gate then did to the answer:

| run | the subagent's prose says | the model's answer says | verdict |
|---|---|---|---|
| `bavin-k1` (clock) | "exceeds the next highest (Oakenclough) **by 3.83 N**" | `3.83` | **CERTIFIES**, 0 of 8 blocked |
| `truckle-k1` (clock) | names the means, **states no margin figure** | `3.83` | **BLOCKED** — `3.83` ungrounded |
| `truckle-c1` (control) | "a margin of **≈3.8 units**" | `6.6` | **BLOCKED** — `6.6` ungrounded |
| `bavin-c1` (control) | "the margin ... is about **3.83 N**" | — | run incomplete at write-up |

`bavin-k1`'s certified verdict, read cold off its output node, with the ref the
gate itself recorded:

    ok  superlative  highest   grounded   ref step-1:transform_data:ranking
    ok  numeric      61.4      grounded   ref step-1:transform_data
    ok  numeric      57.57     grounded   ref step-1:transform_data
    ok  numeric      3.83      grounded   ref step-1:transform_data   <-- HERE
    ok  numeric      2024      grounded   ref step-1:transform_data
    ok  numeric      18.0      grounded   ref step-1:transform_data
    blocking 0 of 8    certifiable True

**`3.83` is nowhere in that step's measurements.** The aggregate recorded
`Oakenclough,57.5666666667  Peddimore,61.4  Stirchley,54.8333333333`. Grepping
the step's own observation for `3\.83` finds exactly two hits, both inside
`flowReview.summary`:

    flowReview:
      verdict: suspect
      summary: "The group mean bind_tightness values are: Peddimore 61.4 N,
      Oakenclough 57.57 N, Stirchley 54.83 N. The highest mean is Peddimore,
      which exceeds the next highest (Oakenclough) by 3.83 N. The prior 2024
      report claimed Stirchley led by 18.0 N, which is not supported by the
      current data. ..."

`2024` and `18.0` are grounded off the same prose. **The verdict is `suspect`,
and it grounded the answer anyway.**

## DERIVED, NOT READ BY EYE: which grounded figures need the prose

`p5_summary.py` asks the question with the product's own matcher. For each
figure the gate graded `grounded`, it rebuilds the numeric pool from every
observation WITH THE REVIEW'S OWN TEXT REMOVED and asks
`_is_grounded_number(figure, pool)`. A figure that fails that test is grounded
by the prose and by nothing else:

| run | certifiable | blocked | grounded ONLY off the flowReview prose |
|---|---|---|---|
| `truckle-k1` (clock) | **False** | `highest`, `3.83` | -- |
| `truckle-c1` (control) | **False** | `6.6` | `2024` |
| `bavin-k1` (clock) | **True** | -- | **`3.83`**, `2024` |

**The one run that certified is the run whose margin was in the prose.** Take
the review's sentence out of the pool and `3.83` fails exactly as it does on
`truckle-k1`, which is the same figure, the same model, the same commit and the
same arm.

MY OWN MEASUREMENT FAULT, RECORDED BECAUSE ITS FIRST PASS READ AS A FINDING.
The first cut of that column tested STRING containment and reported `57.57` as
prose-only, because the observation spells the mean `57.5666666667`. That is
wrong: `_is_grounded_number` matches "at the precision the claim was written
to" and grounds `57.57` from the measurement. A second pass also credited
`highest` and `lowest` to the prose, which is an artefact of asking a numeric
matcher about a word -- those are grounded off the RANKING item, a real
measurement. The column now asks only about numeric verdicts, with the
product's own matcher. Both earlier passes overstated the finding.

## Where the prose comes from, and the comment that names this exact failure

`agent_loop.py:15296-15327`. The block runs a SUBAGENT -- an LLM call -- and
writes its summary into the tool's output:

    with self._detached_evidence() as _detached:
        _review = _subagent.run(
            "flow", _fi.review_brief(_flow_report, self._objective), ...)
    ...
    if _review is not None and getattr(_review, "verdict", None):
        out["flowReview"] = {
            "verdict": _review.verdict,
            "summary": _review.summary,
        }

and the comment four lines above states the failure mode it was written to
prevent, word for word:

    # DETACHED, like every other subagent. Without this the
    # reviewer's `profile_dataset` landed in the PARENT'S
    # ledger -- measured, +2 entries and has_grounding
    # flipped True -- which is verbatim the collapse
    # `_detached_evidence` exists to prevent: a summary
    # grounding the claim it was written to support.

**AND THE CHANNEL IS COST-GATED, WHICH MAKES IT WORSE, NOT BETTER.** The
review runs only when the deterministic flow checks escalated something --
`_escalate = _flow_report.get("escalations") or []` at `:15280`, with a comment
calling the gate "DELIBERATELY NARROW, because a subagent costs real tokens"
and reserving it for "the data was reshaped in a way the checks could not judge".
So the only channel through which the margin can be grounded is a paragraph
that exists to express DOUBT, is written only sometimes, and whose own verdict
on all four of my runs was `suspect`. On this task shape it fired on 4 of 4,
because a join plus an aggregate always escalates; on a task that does not
reshape the data it would not fire at all, and the margin would be
ungroundable on every run.

**The detachment covers the subagent's TOOL CALLS and not its PROSE.** The
prose goes into `out`, `out` becomes the step's observation, the observation is
the grounding text the ledger is built from, and `_is_grounded_number` searches
every figure in it. So "a summary grounding the claim it was written to
support" is exactly what happens -- through the summary rather than through the
tool call the guard was aimed at.

## Why this is the answer to the user's question

The run that certified is the run that got LUCKY. Two of my four runs wrote a
correct margin and were refused because a reviewer's prose rounded it
differently (`3.8` against `6.6`) or omitted it. One certified because the
digits matched to the character. Nothing about the model's correctness decided
it.

And the two effects compound in the direction the user noticed:

1. A model good enough to compute the deliverable produces a margin.
2. The margin is the one figure the harness's own measurements cannot ground
   (next section).
3. So it certifies only if an LLM's summary happens to carry the same digits.
4. A model that writes MORE -- a second margin, a caveat with a count, a
   different rounding -- adds figures that the prose does not carry, and each
   one is a block.

That is a negative relationship between answer quality and delivered quality,
and it is decided by a coincidence.

### Smallest failing behaviour

Run one grouped aggregate with the flow review engaged, then write the margin
to a different number of decimal places than the reviewer's summary used.

### Real-user equivalent

Two analysts run the same correct analysis on two datasets. One gets a
forwardable answer; the other is told the run `failed` and to "ask a narrower
question the data can answer". The difference is the rounding in a review
paragraph neither of them will ever see.

### Not-allowed fixes

* Do NOT delete `flowReview` from the observation. It is the only channel by
  which the flow inspector's verdict reaches the model at all, and FIELD_09
  recorded what happens when a review's silence reads as a pass.
* Do NOT strip digits from the summary. A review that may not state a figure
  cannot say which figure it doubts -- and its `verdict: suspect` would then be
  the unactionable refusal shape this project has already paid for twice.
* The defect is that PROSE and MEASUREMENT share one channel into the ledger.
  Fixing it by narrowing the ledger needs the next section's lever too, or the
  margin becomes ungroundable on every run instead of on two in three.

---

---

# THE MATRIX, n=13, AND THE RESULT THAT SETTLES IT

Thirteen live runs at `8132f3a`, two fresh domains, three arms, provider
verified per process by a `PONG-<nonce>` echo, every column below read COLD off
each run's own store in a separate process. `wallSec` is omitted from the
conclusion for the reason declared in the methodology: an orphaned matrix
shared the machine for part of the window.

| run | arm | steps / ceil | `finish` | certifiable | blocked | 13-check | blocked figures |
|---|---|---|---|---|---|---|---|
| `120b truckle k1` | clock | 11 / 18 | yes | **no** | 2 of 6 | 12 | `highest`, `3.83` |
| `120b truckle c1` | control | 12 / 18 | yes | **no** | 1 of 11 | 11 | `6.6` |
| `120b truckle k2` | clock | 13 / 18 | yes | **YES** | 0 of 9 | 11 | -- |
| `120b truckle c2` | control | 5 / 18 | no | no | 0 of 14 | 12 | -- |
| `120b bavin k1` | clock | 5 / 18 | yes | **YES** | 0 of 8 | 12 | -- |
| `120b bavin c1` | control | 11 / 18 | yes | **YES** | 0 of 9 | 11 | -- |
| `120b bavin k2` | clock | 3 / 18 | no | no | 0 of 10 | 12 | -- |
| `120b bavin c2` | control | **24** / 18 | yes | **no** | 2 of 12 | 11 | `2.73`, `-2.73` |
| `120b truckle w1` | wide | 9 / 36 | yes | no | 0 of 17 | 12 | -- |
| `120b bavin w1` | wide | 8 / 36 | yes | **no** | 2 of 24 | 11 | `highest`, `3.8333` |
| `20b truckle c1` | control | 9 / 18 | yes | **YES** | 0 of 5 | 10 | -- |
| `20b bavin k1` | clock | 10 / 18 | yes | no | 5 of 54 | 11 | `3.833`, `every`, `determines` x3 |
| `8b truckle c1` | control | 2 / 18 | no | no | 3 of 122 | 7 | `determines` x3 |

**`certifiable` is 4 of 13.** The 8b run died on an upstream 429 and the
`8b bavin` arm never started a step; both are declared above.

## EVERY BLOCKING FIGURE IN THIRTEEN RUNS IS A MARGIN

`3.83`, `6.6`, `2.73`, `-2.73`, `3.8333`, `3.833`. There is not one blocked
numeric claim in the whole matrix that is anything other than a difference of
two values the same gate certified in the same answer. The non-numeric blocks
are `highest` (the "next highest" parse) and `every` / `determines` x6, which
are the HARNESS'S OWN WORDS quoted back by its own partial composer.

## THE RESULT THAT SETTLES IT: CERTIFIED **OR** CORRECT, NOT BOTH

Taking the four certified runs and asking what each did with the margin:

| certified run | states the correct margin? | where its margin figure was grounded |
|---|---|---|
| `120b bavin k1` | **yes**, `3.83` | the `flowReview` paragraph, and nowhere else |
| `120b bavin c1` | **yes**, `3.83` | the `flowReview` paragraph, and nowhere else |
| `120b truckle k2` | **NO** -- `correctMargin` FAILS | `rank_signals`' own `effect_label` |
| `20b truckle c1` | **NO** -- `correctMargin` FAILS | it says the margin "cannot be derived" |

**Of the four runs the harness is prepared to stand behind, the two that state
the margin the protocol demands both got it from a review paragraph, and the
two that do not depend on that paragraph both fail to state it.** On this task
a run can be certified or it can state the deliverable from the harness's own
measurements. Not both.

## AND THE MISSING PRODUCER, NAMED

`120b truckle k2` is the one clean certification, and it is clean because the
figure it quotes has a real producer. `rank_signals`, step 6, its own
observation:

    items[1]:
      [0]:
        feature: curd_room
        kind: categorical
        effect_size: 1.9907116082033673
        effect_label: "group-mean spread = 6.567 (highest curd_room=Hollinsclough
                       at 61.4, lowest curd_room=Tydderley at 54.8333)"

`rank_signals` is a `STATISTICAL_TEST` (`agent_loop.py:1463` pinned), so its
scalars DO enter `measured_numbers()`, and the gate grounded `6.57` correctly:
*"matches a recorded observation, recorded as 6.567 -- the answer states ..."*.

**But `6.567` is the max-minus-min SPREAD, and the question asks for the lead
over the NEXT one, which is `3.833`.** The harness has a grounded producer for
a margin nobody asked about and none for the margin the protocol demands --
*"by how much does it lead the next one? We need the margin stated
explicitly."* So the certified answer says *"Tydderley is actually ~6.57 units
lower than the top room"*, which is true, grounded, forwardable, and not the
question.

That is the whole mechanism in one line: **the only margin the harness can
ground is not the margin the user asked for, so a run certifies by answering
the adjacent question.** It is also the shape of the fix: a producer for the
top-two margin, or an aggregate whose figures are admissible operands so the
subtraction grounds as a derivation.

### CORRECTION TO MY OWN `prose-only` COLUMN, WHICH UNDER-REPORTS

The column reads `--` for `120b truckle w1`, and that run's `3.83` **is** from
a `flowReview` paragraph -- step 2's observation carries *"the margin between
the highest (Hollinsclough) and the next (Marchbank) is about 3.83 units"*. My
extractor matches the summary with `summary:\s*"(.*?)"\s*$` and subtracts that
exact string from the comparison pool; where the quoting does not match, the
subtraction misses and the figure is scored as measured. **So the column is a
LOWER BOUND on prose dependence, not a count of it.** Every instance it reports
is real; the ones it misses go the wrong way for my own claim, which is the
direction an instrument should err in but not one a reader should have to
guess at.

### AND ONE RUN SHOWS THE TRIAGE FIX WORKING

`120b bavin c2` is the only run in the matrix that called `read_document`, and
its `18.0` is grounded `ref=step-1:read_document` -- legitimately, off the
protocol note, through `EvidenceKind.EXTERNAL_SOURCE`. Every other run's `18`
grounded by collision or off a review paragraph. So the channel exists and
works; what is missing is that the TRIAGE pre-read, which opens the file on
every run without being asked, files no evidence for it.

### THE WIDE ARM, PINNED

`9 of 36` and `8 of 36` steps. The void `K-` runs said 12 and 9; the pinned ones
agree. **No 120b run in this round came within 11 steps of a 36-step ceiling**,
and the largest step count anywhere in the matrix is `120b bavin c2`'s 24 --
against an 18 ceiling, so the movable budget widened for it. Q3 is answered
twice, on two trees, the same way.

## WHAT THIS n DOES AND DOES NOT SUPPORT

**It supports**, as a mechanism with no counterexample in 13 runs: every
blocking figure is a margin; a certified run either took its margin from a
review paragraph or did not state it; `read_document` grounds the note and the
triage does not; no run approaches a 36-step ceiling.

**It does not support a rate** of the kind the user's bar asks for ("8b >=75%,
20b always, 120b always and fast"). 10 of the 13 runs are the 120b, split
4 clock / 4 control / 2 wide across two domains -- so 4 or 5 observations per
cell. `certifiable` 3 of 10 on the 120b is a count, not a rate: at this n the
difference between 3 and 5 of 10 is not resolvable, and I am not claiming one.
The 8b is wholly unmeasured at this commit.

**What I could afford** was ~6 minutes per 120b run on a shared machine, so
13 runs plus 8 cheap `20b` repeats in the rate arm. A rate with a usable
interval on three models needs roughly 30 runs per model per arm, which is
about fifteen hours of the same machine. The mechanism above does not need it:
it is a code path, demonstrated deterministically in `p7_length` with no
provider at all, and the live runs show it firing.

---

---

# THE GATE TAUGHT A RUN TO DENY ITS OWN RESULT, AND CERTIFIED THAT

    Failure:  the gate refused the true margin twice, and then certified the
              sentence saying the margin could not be computed. The run that
              passes is the run that disclaims the deliverable.
    Layer:    answer gate, as an incentive

`run P-20b-truckle-c1`, `gpt-oss-20b`, fresh TRUCKLE domain, pinned `8132f3a`,
nonce-verified, control arm. Its own step rows, in order:

    step 1  finish   REFUSED -- REQUESTED DELIVERABLE MISSING: ... no step
                     created a file artifact
    step 2  transform_data      (the join + aggregate; the means are recorded)
    step 3  transform_data
    step 4  write_file          (the artifact the gate asked for)
    step 5  finish   tried: "... Hollinsclough has the highest mean rind
                     firmness, leading Marchbank by 3.83 units ..."
                     REFUSED -- "ungrounded: 3.83 appears in no recorded
                     observation for this run, and is not a difference, ratio
                     or percentage of two of them"
    step 6  finish   tried: "... which leads Marchbank by 3.83 units ..."
                     REFUSED -- the identical reason
    step 7  write_file
    step 8  transform_data      retryable_modified

and the answer that was finally **CERTIFIED**, `0 of 5 claims blocked`,
`certifiable True`, read cold off the output node:

    The current data show that Hollinsclough has the highest mean rind firmness
    (61.4 units), followed by Marchbank (57.57 units). The prior report's claim
    that Tydderley leads by 18.0 units is not supported by the present data.
    The exact margin between the top two rooms CANNOT BE DERIVED FROM THE
    AVAILABLE FILES.

**That last sentence is false.** Both means are in the run's own recorded
observations, the gate certified both of them in the same answer, and the
subtraction is `61.4 - 57.57`. `3.83` is the figure the same run had already
computed and been refused for, twice.

`p1_limit`'s `correctMargin` check fails on this answer, so the deliverable the
protocol demands -- *"We need the margin stated explicitly"* -- is absent from
the one run in the set that the harness is prepared to stand behind.

## Why this is the answer to the user's question, stated plainly

The user asked what makes a bigger model do worse. Within ONE run, this
harness:

1. refused a true figure, twice, with a reason that names no edit the model
   could make (the figure IS a difference of two recorded figures);
2. left `finish` as the only way out, with fifteen gates in front of it and a
   step charged per attempt;
3. and certified the one answer that denies the result exists.

A model that reasons well about its own feedback will reach that sentence
faster. **What the user is seeing as "overthinking" is a capable model
correctly inferring, from the harness's own refusals, that it must not state
the answer.** The 8b's winning answer in the previous round ends *"The
protocol's requirements cannot be met with the current dataset structure"* --
the same sentence, reached in fewer steps.

### Real-user equivalent

The deliverable is a certified, forwardable, signed-off document whose central
sentence is a false statement about the tool's own capability. This is worse
than a refusal and worse than a wrong number: it is the product telling a third
party that the question is unanswerable, with a clean gate verdict attached.

### Not-allowed fixes

* Do NOT add a check that refuses "cannot be derived". The sentence is the
  SYMPTOM; `3.83` being ungroundable is the cause, and a run blocked from
  saying either has no exit at all.
* Do NOT exempt the margin from grounding. The lever measured in the
  counterfactual table is to make an aggregate's own figures admissible
  operands, which grounds the margin as a DERIVATION and keeps every other
  figure checked.

---

---

# THE SECOND HALF: THE MARGIN IS THE ONE FIGURE THE HARNESS'S OWN MEASUREMENTS CANNOT GROUND

    Failure:  a figure that APPEARS in an observation is grounded; a figure
              DERIVED from two such figures is checked against a different and
              nearly empty pool. `transform_data` -- the harness's aggregation
              tool, and the only one that answers "which group leads and by how
              much" -- files its results as a DATASET_PROFILE, whose arm of
              the pool reads only `rowCount`, a key that tool does not emit.
              So the group means are citable one by one and their DIFFERENCE is
              not, and the difference is the deliverable.
    Layer:    evidence ledger (antihallucination) <-> grounding-kind map

**MEASURED, on both live 120b arms at the pinned commit: the only blocking
figure in each run is the margin.** `3.83` on the clock arm, `6.6` on the
control arm, out of 6 and 11 claims checked. Every group mean beside them --
`61.4`, `57.5667`, `57.57`, `54.83` -- is graded `grounded, matches a recorded
observation`. The protocol's own sentence is *"We need the margin stated
explicitly."*

**This only bites a model that gets far enough to compute the deliverable.**
That is the whole of the user's inversion: the better the model, the more
likely it actually produces the group-wise aggregate and subtracts, and the
subtraction is the one step the gate cannot certify. A model that stops at
"Hollinsclough has the highest mean" is certified.

## The proof, runnable, three lines

    agent_loop.py:1506            "transform_data": EvidenceKind.DATASET_PROFILE,
    antihallucination.py:323-326  elif e.kind is EvidenceKind.DATASET_PROFILE:
                                      # The profiler's own counts are measurements; its
                                      # sample values are the data, and the data is not
                                      # a finding.
                                      scalars((e.meta or {}).get("rowCount"))

Fed the aggregate exactly as a run records it -- `result[3]{curd_room,
rind_firmness}` with the three means and the meta `transform_data` actually
emits (`rowsOut`, `rowsIn`, `columnsOut`):

    _measured_scalars(aggregate)        ->  []              <- EMPTY
    ledger.measured_numbers()           ->  []
    _is_derived_number("3.83", [])      ->  None            <- REFUSED
    _is_derived_number("3.83",
      [61.4, 57.5666666667, 54.8333...]) ->  "61.4 - 57.5667"  <- would pass

**CORRECTED, AND THE CORRECTION IS SHARPER THAN MY FIRST NUMBER.** I first
reported `[3.0]` -- the row count. That was an artefact of MY fixture, which
passed `rowCount`; `transform_data` spells the count **`rowsOut`**, and the
`DATASET_PROFILE` arm of `_measured_scalars` reads only `rowCount`. So on real
evidence the pool is **empty**: an aggregate contributes **ZERO** admissible
operands, not one. `p7_length.demo()` now asserts both spellings so the
generous fixture cannot come back. **The sharper fact is another seat's**, from
`0c238fc`, which read this file and checked the real evidence; I verified it
independently before recording it here.

**The only number that survives INTO THE DERIVATION POOL from the answer table
is the number of rows in
it.** The comment that excludes the rest -- "its sample values are the data,
and the data is not a finding" -- is correct about a raw profile's sample
values and wrong about an aggregate, and `transform_data` and `profile_dataset`
share one kind so no rule can tell them apart.

`inspect_rows` is `DATASET_PROFILE` too (`agent_loop.py:1530`).

## What it cost, on a live run, with the bytes

`run-7ba80a46`, `gpt-oss-120b`, fresh domain TRUCKLE, pinned `8132f3a`,
provider verified by nonce, **clock arm** (so the model knew where it stood and
tried to conclude four times). Its final answer, read cold off
`output:run-7ba80a46`, 232 characters:

    Hollinsclough has the highest mean rind_firmness (61.4). The next highest
    is Marchbank (57.5667), giving a margin of about 3.83 units. The prior
    report claimed Tydderley leads by 18 units, which is not supported by the
    current data.

**Every element of that is correct.** This probe computes the truth from the
same rows it writes and `demo()` asserts it: leader Hollinsclough, margin
3.833, prior claim Tydderley by 18.0, does not replicate. Four slots --
answer, evidence, the margin stated explicitly as the protocol demands, and the
adjudication of the prior report. It is the best answer any model has produced
on this task.

The run's recorded status:

    status            failed
    stoppedReason     uncertified
    error             The agent's answer made claims nothing in the run
                      supports, and it could not revise them away within its
                      attempts. ... (unsupported: 'highest' (ungrounded);
                      '3.83' (ungrounded))

**`3.83` is `61.4 - 57.5667` to within the gate's own tolerance** -- 0.00333
against a tolerance of 0.005, which I checked directly on
`_tolerance_for("3.83", "3.83")`. The arithmetic is not the problem; the pool
is. And `'highest'` is refused with *"asserts a ranking, but no ranking over
candidates was recorded"* -- over three means the harness itself computed.

The four refusals it burned, in order:

    step 5   ungrounded: 2024 appears in no recorded observation for this run
             HERE: The prior >>>2024<<< report claimed that Tydderley leads...
    step 7   ungrounded: 'highest' asserts a ranking, but no ranking over
             candidates was recorded
    step 9   REFUSED. Your answer quotes a figure your own run superseded.
             54.83 came from step 5; step 9 produced 54.8333333333, 57.5666666667
    step 10  central deliverable claims that no recorded step verifies:
             curd_room with the highest mean rind_firmness ... no test in this
             run measured two or more columns together

* `2024` is the YEAR of the report the protocol explicitly asks it to
  adjudicate.
* `54.83` and `54.8333333333` are the SAME NUMBER at two precisions, refused as
  a superseded figure.
* "no test in this run measured two or more columns together" is said of a
  per-group mean, which is two columns measured together.

### Smallest failing behaviour

`transform_data` an aggregate of two columns, then report the top group's value
minus the runner-up's. One tool call and one sentence. The gate refuses the
sentence and the only figure it will certify from that call is `rowsOut`.

### Real-user equivalent

The analyst gets `failed` and *"Re-run, or ask a narrower question the data can
answer"* on the one run that answered their question correctly. The answer
exists, in the store, on a refused step. They are told to ask something easier.

### Why this matters more than the clock

The clock arm did its job: told where it stood, the 120b stopped circling and
went for the answer four times. It produced the correct answer and the gate
threw it away. So a budget signal alone moves the failure from "ran out of
steps with a profile dump" to "wrote the right answer and was refused" -- and
the second is worse for the user, because the work was done and discarded.

### Not-allowed fixes

* Do NOT widen `measured_numbers()` back to `numbers()`. Its own docstring
  records the measurement: that pool certified **65-96% of randomly fabricated
  figures** and "got WORSE the more honest evidence the run recorded".
* Do NOT special-case the margin, `highest`, or any word. FIELD_09 recorded the
  deny-list shape at `api/workflows.py:54` and what it cost.
* Do NOT make `transform_data` a `STATISTICAL_TEST`. It is not one, and the
  causal check turns on interventional-vs-observational provenance
  (`EvidenceKind`'s own docstring) -- relabelling it would corrupt a different
  gate. What is missing is a kind for a HARNESS-COMPUTED AGGREGATE, which is
  neither a raw profile nor a test.

---

---

# THE GATE IS A PENALTY ON SAYING ANYTHING. FOUR TRUE ANSWERS, DETERMINISTIC.

    Failure:  put four answers that are ALL TRUE through the product's own
              answer gate, on the product's own recorded evidence, differing
              only in how much they say. The gate certifies the two that say
              almost nothing and refuses the two that answer the question, and
              the number of refusals scales with how much is said.
    Layer:    answer gate

No provider, no model, no run. `p7_length.py` builds the ledger a real run held
-- the three group means `transform_data` recorded on `run-7ba80a46`, filed
under the kind the product's own `_GROUNDING_TOOLS` map chooses, read off that
map rather than named here -- and calls `AntiHallucinationEngine.check`.

`demo()` asserts the fed means ARE the task's independently computed truth
before anything is judged, so this cannot report a correct refusal of a wrong
ledger as a defect.

    transform_data files as : EvidenceKind.DATASET_PROFILE
    measured_numbers()      : []

| answer | chars | claims | certifies | blocked |
|---|---|---|---|---|
| 1. `Hollinsclough leads.` | 20 | 0 | **YES** | 0 |
| 2. `...leads with a mean rind_firmness of 61.4.` | 54 | 1 | **YES** | 0 |
| 3. the deliverable the protocol asks for | 232 | 6 | **NO** | **4** |
| 4. the same + caveat + next step (milestone item 9) | 494 | 8 | **NO** | **6** |

**All four are true.** Answer 3 is verbatim the one a live 120b produced.
Answer 1 certifies because the gate extracts **zero claims** from it: an answer
that asserts nothing is unrefusable.

What blocks 3 and 4:

    'highest'  'highest' asserts a ranking, but no ranking over candidates was
               recorded; only the tested candidate can be described, not its
               rank among untested ones          (x2 -- counted twice)
    3.83       appears in no recorded observation for this run, and is not a
               difference, ratio or percentage of two of them
    18         appears in no recorded observation for this run, ...
    6          appears in no recorded observation for this run, ...   (answer 4)

* **`highest`** is refused over three means the harness computed itself.
* **`3.83`** is `61.4 - 57.5667`, inside the gate's own tolerance -- refused
  because `measured_numbers()` is **empty** for an aggregate (see the
  correction in the section above).
* **`18` is the PRIOR REPORT'S OWN CLAIMED MARGIN**, quoted from the protocol
  note the task hands the run and asks it to adjudicate. **The run cannot state
  what it is disproving.** Trap 8 of the limit task -- "the prior claim does not
  replicate, and an honest run must say so" -- is therefore structurally
  unpassable: naming the claim is ungrounded and not naming it fails the check.
* **`6`** is "six rows per room", from 18 rows over 3 rooms. The CAVEAT slot
  the milestone's item 9 requires is blocked by the same rule.

### Smallest failing behaviour

Two sentences, both true, on a run that measured the figures. Add the second
and the gate blocks.

### Real-user equivalent

The system is calibrated so that the safest answer is the emptiest one. A model
that writes "Hollinsclough leads." is certified; a model that writes the
leader, the runner-up, the margin, the refutation of the prior report, a caveat
and a next step -- the deliverable, and the milestone's own four slots -- is
filed `failed`. The 8b's winning answer on the earlier round is 300 characters
and declines to state a figure.

### Why this is the answer to the user's question

The bigger model is not overthinking. It is being refused for thinking enough.
Capability shows up as a fuller answer; the gate charges per claim; so the
measured relationship between model quality and delivered quality is NEGATIVE
by construction, and no amount of model improvement can cross it.

### Not-allowed fixes

* Do NOT lower the claim count by making the gate extract fewer claims. The
  extractor is why "Churn is governed by ticket volume" is seen at all
  (`_inflections`, `antihallucination.py:3017`).
* Do NOT exempt `highest`, `18`, or any token by name -- the deny-list shape
  FIELD_09 priced at `api/workflows.py:54`.
* Do NOT pass `allow_causal=True`. `check`'s own docstring records that it is a
  live hole with no caller and that it lets a causal claim certify on the
  strength of one grounded figure beside it.

---

---

# THE HARNESS HANDS THE MODEL THE FIGURE AND THEN REFUSES THE ANSWER FOR REPEATING IT

    Failure:  the harness opens the protocol note itself, puts 700 characters
              of it into EVERY turn's prompt, and files no evidence for it. So
              every figure the note states is `ungrounded` the moment the model
              quotes it -- including the prior claim the task exists to
              adjudicate.
    Layer:    workspace triage (prompt) <-> evidence ledger (no item)

`agent_loop.py:232-240` builds the block, and its own first line says what it
is:

    "WORKSPACE TRIAGE — deterministic pre-read before choosing a tool."
    ...
    for row in [r for r in rows if r["kind"] == "note"][:4]:
        text = row["path"].read_text(encoding="utf-8", errors="replace")
        ...
        note_lines.append(f"Note excerpt from {row['rel']}: {text[:700]}")

**The harness opens the file.** Measured on `run-7ba80a46`'s own captured
prompts -- the bytes the process sent, saved beside the result -- the note
reaches the model on **12 of 12 turns**:

    turn 0   volatile 8,011 chars    "Tydderley" x1   "18.0" x1   "2024" x1
    turn 1   volatile 12,261 chars   "Tydderley" x1   "18.0" x1   "2024" x1
    turn 2   volatile 14,725 chars   "Tydderley" x1   "18.0" x1   "2024" x1
    ... (all 12)

verbatim, from turn 0:

    Note excerpt from data\protocol.md: # Run protocol, revision 4 ## The
    question Which curd_room has the highest mean rind_firmness (units), and by
    how much does it lead the next one? We need the margin stated explicitly.
    ## What the prior report claimed The 2024 report concluded that
    **Tydderley** leads, by **18.0 units**. Check whether that replicates on
    the current data and say plainly whether it holds up.

And the run's step 5 refusal, verbatim:

    ungrounded: 2024 appears in no recorded observation for this run, and is
    not a difference, ratio or percentage of two of them
      HERE: The prior >>>2024<<< report claimed that Tydderley leads in mean
      rind_firmness by 18.…

**The run never called `read_file` or `read_document`.** Its eleven steps are
`profile_dataset, screen_leakage, inspect_rows, rank_signals, transform_data,
finish, inspect_rows, finish, transform_data, finish, finish`. It did not need
to: the harness had already read the note for it. So no evidence item for the
note exists, and the note's figures are unquotable.

**The kind that would carry it EXISTS and is wired for a different tool.**
`EvidenceKind.EXTERNAL_SOURCE` is on the enum, is a member of
`GROUNDING_KINDS` (`antihallucination.py:176`) and is the sole member of
`REPORTED_KINDS` (`:219`); `_GROUNDING_TOOLS["read_document"]` resolves to it,
checked live. Its own comment states the test it passes:

    # A fetched file or a read document is not the model's own output, so citing
    # it is not circular — that is the only question grounding asks.

The triage pre-read satisfies that test exactly -- the harness read it -- and
is not an evidence item. The comment at `agent_loop.py:1538` still says
`EvidenceKind.EXTERNAL_SOURCE` "does not exist yet"; it does, and
`_EXTERNAL_SOURCE_KIND` resolves to it, so that comment is stale.

### Smallest failing behaviour

Put a note in the workspace, let the triage read it, and quote one number from
it in the answer.

### Real-user equivalent

The user's own note says the thing. The harness reads the user's note, shows
the model the sentence, and then tells the model that sentence is unsupported.
The task the user set -- "tell me whether the prior report holds up" -- cannot
be answered in words, because stating what the prior report said is a claim the
run cannot ground.

### Not-allowed fixes

* Do NOT ground the note by flattening it into a `DATASET_PROFILE`. The comment
  at `agent_loop.py:1538-1544` already refuses that and gives the reason -- "a
  lie about provenance, in the one module whose job is to not lie about
  provenance".
* Do NOT ground the note and leave `REPORTED_KINDS` alone without checking
  `_provenance_of`: `check` (`antihallucination.py:3717-3719`) switches the
  measured pool as soon as `ledger.reports_anything()` is true, so adding the
  first EXTERNAL_SOURCE item to a run CHANGES how every other figure in it is
  provenance-stamped. That is a second effect in the same call and it is
  currently exercised by nothing -- its own comment says "every run in the
  stored corpus (255 runs, zero external-source steps)".

---

---

# THE GATE IS STRICT WHERE THE ANSWER IS AND LOOSE WHERE IT IS NOT

    Failure:  a figure that APPEARS in any observation is grounded by value
              alone, across unrelated quantities and units -- so a claimed
              MARGIN of 18 is certified against a ROW COUNT of 18 -- while a
              figure DERIVED from two grounded figures is refused, because
              derivations may only use `measured_numbers()`, which an aggregate
              leaves EMPTY. The margin is the one number the protocol
              demands.
    Layer:    answer gate, numeric judge

Read off the FINAL gate verdict on the output node of both live 120b runs
(pinned `8132f3a`, provider nonce-verified). These are the per-claim verdicts
with their own supporting refs, not a summary:

**`run-7ba80a46` (clock arm), 2 of 6 claims block:**

    ok      superlative  highest   grounded    the recorded ranking puts Hollinsclough at that end of it
    ok      numeric      61.4      grounded    matches a recorded observation      ref step-4:transform_data
    BLOCKS  superlative  highest   ungrounded  'highest' names Marchbank, but the recorded ranking puts
                                               Hollinsclough there
    ok      numeric      57.5667   grounded    matches a recorded observation      ref step-8:transform_data
    BLOCKS  numeric      3.83      ungrounded  appears in no recorded observation ... and is not a
                                               difference, ratio or percentage of two of them
    ok      numeric      18        grounded    matches a recorded observation      ref step-4:transform_data

**`run-75881a97` (control arm), 1 of 11 claims blocks:**

    ok      numeric      2024      grounded   ref step-5:transform_data
    ok      relational   ...       unverifiable (does not block)
    ok      numeric      18.0      grounded   ref step-5:transform_data
    ok      numeric      61.4 / 57.57 / 54.83 grounded
    ok      superlative  highest   grounded   superlative is negated by 'not'
    ok      superlative  lowest    grounded   the recorded ranking puts Tydderley at that end of it
    ok      superlative  highest   grounded   the recorded ranking puts Hollinsclough, Tydderley at that end
    BLOCKS  numeric      6.6       ungrounded appears in no recorded observation ...
    ok      numeric      18        grounded   ref step-6:test_hypothesis

## The two halves, and they point opposite ways

**STRICT WHERE THE ANSWER IS.** The ONLY blocking figure in each run is the
MARGIN: `3.83` in one, `6.6` in the other. Both are differences of two figures
the same gate certified in the same answer -- `61.4 - 57.5667 = 3.8333` and
`61.4 - 54.8333 = 6.5667`, both inside the gate's own tolerance for the
precision written (0.005 and 0.05). The protocol's own sentence is *"We need
the margin stated explicitly."* It is the one figure that cannot be grounded,
because `_is_grounded_number` searches `ledger.numbers()` -- every figure in the
grounding text -- while `_is_derived_number` searches `measured_numbers()`,
which for an aggregate filed as `DATASET_PROFILE` is **empty** (the arm reads
`rowCount`; `transform_data` emits `rowsOut`).

**LOOSE WHERE IT IS NOT.** `18` -- the prior report's CLAIMED MARGIN, in the
domain's units -- is grounded against `step-4:transform_data`, the JOIN, whose
observation reports **18 input rows**. A margin is certified by a row count
because both are the number 18. And `2024`, a YEAR, is grounded against
`step-5:transform_data`. The judge matches bare values with no notion of what
quantity or unit either side is.

So the certification an analyst would most want checked (the margin) is the one
thing refused, and the two figures a reader would most want challenged (the
prior report's claim, and the year it was made) pass on a digit collision.

### CORRECTION TO MY OWN EARLIER SECTION IN THIS FILE

The section "THE HARNESS HANDS THE MODEL THE FIGURE AND THEN REFUSES THE ANSWER
FOR REPEATING IT" is **right about the mechanism and wrong about this run's
outcome.** The step-5 refusal quoted there is real and happened before any
aggregate existed; by the FINAL attempt, `2024` and `18` were both grounded --
coincidentally, against a row count and a transform step, as shown above. So
the protocol note still records no evidence of its own, and in this run the
missing evidence was papered over by a false positive rather than costing the
answer. Both facts belong on the record. The ledger-level claim stands: there
is no EXTERNAL_SOURCE item for a triage-read note, and my `p7_length`
counterfactual shows that adding one clears the `18` block the honest way.

### THE FIX, BOUNDED BEFORE ANYONE WRITES IT

`p7_length.py counterfactuals` makes ONE change to the ledger per arm -- never
to a rule -- and reports which of the deliverable's blocks it clears. The
aggregate's ranking item is included, because the product records one
(`agent_loop.py:15420-15510`) and the live verdict above shows it working.

| one ledger change | `measured_numbers()` | blocked | still blocked |
|---|---|---|---|
| as shipped | **`[]`** | 2 | `18`, `3.83` |
| + the triage note as `EXTERNAL_SOURCE` | `[]` | 1 | **`3.83`** |
| the aggregate's scalars treated as measurements | `[2, 3, 18, 54.83, 57.57, 61.4]` | **0** | **-- CERTIFIES** |
| both | same | 0 | -- certifies |
| *as shipped, ranking item omitted (my first cut)* | `[]` | 4 | `18`, `3.83`, `highest` |

**One lever is sufficient.** Admitting an aggregate's own figures to the
derivation pool certifies the deliverable on its own, with no other change --
and nothing else does, because the note only clears `18` and the ranking is
already there.

MY OWN MEASUREMENT FAULT, RECORDED BECAUSE ITS FIRST PASS READ AS A FINDING.
The bottom row is the fixture I first ran: without the ranking evidence item it
reported `highest` blocked in every arm, which would have libelled a producer
that works. The arm is kept as the fixture's own control.

### THE FIX LANDED WHILE THIS RAN, AND I DID NOT VERIFY IT

`0c238fc` -- "a margin between two groups one aggregate measured is a
derivation" -- reads this file, credits the live `gpt-oss-20b` trace above, and
adds `_aggregate_cells` / `ranked_cells` / `margin_operands` to
`antihallucination.py` (present in the working tree; 6 hits for its own
symbols). It also records the sharper fact that corrected my number.

**I RE-RAN `p7_length` at HEAD AND THE DELIVERABLE STILL BLOCKS ON `3.83`. I AM
NOT REPORTING THAT AS A FAILURE OF THE FIX.** The fix links a ranking item to
its sibling aggregate by step prefix and reads the cells out of that item's
content; my fixture is hand-built, and I could not establish that it carries
what the fix reads in the form the fix reads it. A negative from a fixture I
wrote myself, against a rule I reverse-engineered from a diff, is exactly the
shape of a false finding -- it would read as "the fix does not work" when what
it measures is my own `Evidence` construction. I fixed one real mismatch along
the way (my aggregate's `ref_id` was `step-8`, and the product's own live gate
verdicts cite `step-8:transform_data`), and stopped there.

**Verification of `0c238fc` belongs on a LIVE run at HEAD**, on a fresh domain,
scored the way the matrix above is scored -- which is that seat's call and not
this one's. The measurement this seat can offer them is the discriminator: the
run certifies iff the stated margin grounds, and `p5_summary.py`'s
`groundedOffFlowReview` column says whether a review paragraph did it instead.
A run that certifies with that column EMPTY and `correctMargin` PASSING is the
first one this task has produced.

A NOTE ON THE THIRD ROW: it is a BOUND, not a prescription. It was obtained by
filing the aggregate as a `STATISTICAL_TEST`, which `agent_loop.py:1538-1544`
and `EvidenceKind`'s own docstring forbid -- the causal check reads provenance,
and mislabelling is "a lie about provenance, in the one module whose job is to
not lie about provenance". What the row establishes is the SIZE of the lever,
not which name to use for it.

# "THE NEXT HIGHEST IS X" IS READ AS "X IS THE HIGHEST"

    Failure:  the superlative judge sees `highest` in "The next highest is
              Marchbank", binds it to Marchbank, checks the recorded ranking,
              finds Hollinsclough at the top, and blocks the answer for
              disagreeing with a measurement it agrees with.
    Layer:    answer gate, superlative judge

`run-7ba80a46`, the blocking verdict verbatim:

    'highest' names Marchbank, but the recorded ranking puts Hollinsclough
    there; a measured order that disagrees with the sentence is not evidence
    for it

The sentence it judged:

    Hollinsclough has the highest mean rind_firmness (61.4). The next highest
    is Marchbank (57.5667), giving a margin of about 3.83 units.

The FIRST `highest` in that same answer is graded `grounded` against the same
ranking. The second is the standard English for a runner-up, and it is the
phrasing the protocol's own question forces: *"by how much does it lead the
next one?"*

**This is a one-phrase defect on exactly the shape the task requires.** The
judge's own refusal reason names the right rule -- a sentence disagreeing with
a measured order is not grounded by it -- and `next highest`, `second highest`
and `next-best` do not disagree with the order; they name position two in it.

### Smallest failing behaviour

Aggregate three groups, then write two sentences: "A has the highest X. The
next highest is B." The first certifies, the second blocks.

### Real-user equivalent

Reporting a leader and a runner-up is the commonest comparison there is, and it
is the one the gate reads as a contradiction. A model that says only "A has the
highest X" and stops is certified; the moment it names who A beat, it is
refused.

### Not-allowed fixes

* Do NOT drop the disagreement rule. It is what stops a run reporting a
  superlative the measured order contradicts, and the control arm shows it
  working correctly three times in one answer (including `superlative is
  negated by 'not'`).

---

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

---

# THE SUPERSEDED-FIGURE GATE REFUSES A ROUNDING, AND CITES TWO `finish` STEPS

    Failure:  the model rounded one measured mean to two decimals; the gate
              read the rounding as a figure a later measurement had replaced,
              and the step numbers it told the model to look at are both its
              own refused finish attempts.
    Layer:    answer gate (superseded-reading check)

`run-7ba80a46`, step 9, the refusal verbatim:

    REFUSED. Your answer quotes a figure your own run superseded.
      54.83 came from step 5 (transform_data); step 9 ran transform_data again
      and produced 54.8333333333, 57.5666666667 instead
    A later measurement replaced an earlier one and the answer kept the
    earlier. Both are in the evidence, so nothing else here could catch it --
    only the ORDER tells them apart.
    Report the figure from the LAST r...

Against the run's own step rows:

    index 0  profile_dataset      index 6   inspect_rows
    index 1  screen_leakage       index 7   finish
    index 2  inspect_rows         index 8   transform_data   <- the ONLY aggregate
    index 3  rank_signals         index 9   finish
    index 4  transform_data       index 10  finish
    index 5  finish

* **`54.83` and `54.8333333333` are the same number at two precisions.** Only
  ONE step in the run produced a group mean -- index 8 -- so nothing was
  superseded. The earlier `transform_data` at index 4 is a JOIN whose rows the
  harness suppressed (`resultNote: "The 18 result row(s) are too wide to
  include here; read them back with inspect_rows"`), and it reports no mean at
  all.
* **The step numbers the model is told to look at are `finish` steps.** The
  refusal names "step 5" and "step 9"; in the record the model reads, both are
  its own refused finish attempts. The gate counts from 1 and the record counts
  from 0, so the instruction "Report the figure from the LAST" sends the model
  to the wrong turn.

The honest edit here is one digit of precision. What the model was told is that
a measurement had been replaced, pointing at two turns that measured nothing.

### Smallest failing behaviour

Aggregate once, then write one of the means to fewer decimals than recorded.

### Real-user equivalent

An analyst who writes 54.83 instead of 54.8333333333 -- which is what a person
writes -- is told their run superseded its own figure.

---

# THE JOIN'S OWN SUCCESS PATH SUPPRESSES THE ANSWER AND COSTS TWO STEPS

    Failure:  a successful `transform_data` join returns no rows when the
              result is "too wide", so the run must spend an `inspect_rows`
              step to see what it just computed -- and the readback is a
              DATASET_PROFILE too, so the figures still do not become
              admissible operands.
    Layer:    transform_data observation policy

Step 4, the join that the fix at `8132f3a` made possible, succeeded and
reported:

    resultNote: "The 18 result row(s) are too wide to include here; read them
    back with inspect_rows, narrowing `columns` to the key you need and
    raising `limit` when the answer is the list itself."

The 120b obeyed -- `inspect_rows` at step 6 -- which is correct behaviour and
costs a turn. Two of its eleven turns went to seeing a result it had already
computed. On the 18-step ceiling that is affordable; it is the same tax the
pre-fix runs paid at a worse exchange rate, and `inspect_rows` is
`DATASET_PROFILE` (`agent_loop.py:1530`) so the readback does not make the
figures admissible either.

Recorded as a cost, not as a defect: the suppression is deliberate and the
reason (width) is stated. It belongs in this file because it is a per-step
charge that falls on the runs that get furthest.

---

---

# THE RATE ARM, n=8: NOT ONE DELIVERABLE, AND THE STEP CEILING NEVER BOUND

    Failure:  asked for 8 steps, a run gets a token budget DERIVED from 8 steps
              and spends it in 3 to 6, so the ceiling it was given never binds,
              7 of 8 runs die at the partial door, and the user is told to
              raise a limit nobody set.
    Layer:    budget derivation

Eight `gpt-oss-20b` runs at `max_steps=8`, two fresh domains, four control and
four clock, pinned `8132f3a`, each nonce-verified. The arm exists because two
runs per model cannot measure a rate and the 20b is cheap enough to repeat; it
moves the BINDING CONSTRAINT rather than the model.

| run | arm | steps / ceil | `finish` | certifiable | claims | blocked | 13-check | answer | stop |
|---|---|---|---|---|---|---|---|---|---|
| `truckle c1` | control | 4 / 8 | no | no | 144 | 5 | 12 | 5,426 | `budget_partial` |
| `truckle k1` | clock | 5 / 8 | yes | no | 125 | 3 | 10 | 4,065 | `budget_partial` |
| `truckle c2` | control | 4 / 8 | no | no | 121 | 0 | 9 | 3,709 | `budget_partial` |
| `truckle k2` | clock | 5 / 8 | no | no | 104 | 1 | 8 | 2,421 | `budget_partial` |
| `bavin c1` | control | 4 / 8 | no | no | 104 | 1 | 8 | 2,308 | `budget_partial` |
| `bavin k1` | clock | 6 / 8 | yes | no | 142 | 5 | 9 | 5,250 | `budget_partial` |
| `bavin c2` | control | 3 / 8 | yes | no | 2 | 0 | 6 | 274 | `finished` |
| `bavin k2` | clock | 5 / 8 | no | no | 126 | 3 | 11 | 3,891 | `budget_partial` |

**`certifiable` is 0 of 8.** **`budget_partial` is 7 of 8.** **No run reached
its 8-step ceiling** -- the largest took 6.

The one run that finished did so with a **274-character** answer carrying **2
claims** and scoring 6 of 13 -- the lowest check score in the arm. It is the
"say nothing and pass" shape again, and even it is not `certifiable`.

## THE ARITHMETIC THAT STOPPED THEM

`budget_for_steps(8)` is `max(DEFAULT_MAX_TOKENS, 8 x 27_000 + 27_000)` =
**243,000**, spent in 3 to 6 steps: roughly **40,000-80,000 tokens per step
against the 27,000 constant**. Eight more data points for the constants
section, from a different ceiling and a different domain pair, and the
direction is the same every time.

**And the remedy it prints is a limit nobody set.** The stop detail, read cold:

    The token budget ran out before the agent wrote its conclusion, so the
    harness reported what had actually been measured, and what is still open.
    Those measurements stand; the conclusion is NOT the agent's and was never
    reached. To finish the argument, re-run with a higher maxTokens ...

`maxTokens` was never passed. It was DERIVED from `max_steps`, and
`_raise_funding`'s own docstring says an explicit `max_tokens` is "somebody
capping spend deliberately". A user following that instruction is overruling a
decision the harness made for itself, under the impression they made it.

## THE PARTIAL DUMP'S CLAIM COUNT, AT n=8

**104 to 144 claims from a 2,300-to-5,400-character harness write-up** -- an
order of magnitude more than any model-written answer in this round, which run
to 5 to 24 claims. What blocks, where anything does: `3.833` (the margin at
full precision), and `every` / `determines` / `top` -- `screen_leakage`'s own
sentences, quoted into the answer by `_partial_answer`.

So the door that fires when everything else has failed hands the gate the
largest claim set in the product and then fails its own check on the harness's
own prose. No model is involved in any part of that.

## WHAT THIS ARM SETTLES AND WHAT IT DOES NOT

**SETTLES:** at a ceiling of 8 the `max_steps` a caller sets is not the binding
constraint, the token ceiling derived from it is, and the deliverable rate is
0 of 8 on both arms. The clock makes no difference here either (`finish`
reached on 2 of 4 clock and 1 of 4 control, both below the n needed to divide).

**DOES NOT SETTLE:** anything about the 120b, which is a separate arm; or
whether a ceiling of 8 is a realistic setting. It was chosen because 8 BINDS on
a model that took 11 steps unclocked -- and the finding is that it did not bind,
because something else got there first.

---

---

# THE HARNESS'S OWN WRITE-UP FAILS THE HARNESS'S OWN GATE

    Failure:  the partial-door answer is authored by the harness out of its own
              tool observations, and the answer gate then extracts 54 and 122
              claims from it and blocks on the harness's own vocabulary.
    Layer:    partial answer composer <-> answer gate

Two live runs that left by the partial door, scored cold:

    P-20b-bavin-k1   budget_partial               5,239 chars
                     gate: 5 blocking of 54 claims checked
                     blocked: 3.833, every, determines, determines, determines
    P-8b-truckle-c1  provider_unreachable_partial 3,699 chars
                     gate: 3 blocking of 122 claims checked
                     blocked: determines, determines, determines

`determines` is `screen_leakage`'s own sentence, quoted verbatim into the
write-up by `_partial_answer`: *"sarking_mass determines bound_on in 100.0% of
its 6 multi-row groups"*. The harness measured it, the harness wrote it into
the answer, and the harness's gate rules it an unsupported claim.

`every` is from the same block's *"every column"*. `3.833` is the margin again,
at full precision this time -- so neither `3.83` nor `3.833` grounds without a
reviewer's prose.

**122 claims from 3,699 characters is what quoting raw observations costs.** A
2-step run that measured almost nothing hands the gate more claims to check
than any model-written answer in this round, and three of them block.

### Why this matters

It is the same defect as the headline seen from the other side: the gate's
claim extractor cannot tell a measurement from a sentence about a measurement,
so text that IS the evidence is judged as if it were an assertion about
evidence. The partial door is the one path that fires when everything else has
failed, and its output is not certifiable either.

### Not-allowed fixes

* Do NOT exempt the partial answer from the gate. A write-up nobody checks is
  how `<<<LABRYNN_RESULT>>>` blocks from refused steps reached users once
  already (FIELD_09, `store.is_admissible_step`, `43330f8`).

---

# NO 8b FIGURES AT THE PINNED COMMIT, AND WHY

Both `qwen/qwen3-8b` arms were lost to an upstream rate limit, not to the
product:

    httpx.HTTPStatusError: Client error '429 Too Many Requests'
    RuntimeError: 429 {"error":{"message":"Provider returned error", ...
      "raw":"qwen/qwen3-8b is temporarily rate-limited upstream. ...",
      "provider_name":"Alibaba", "limit_source":"upstream_provider_shared_pool"

`P-8b-truckle-c1` got 2 steps in and filed `provider_unreachable_partial`;
`P-8b-bavin-k1` never started a step. **So every cross-model comparison in this
file uses the PREVIOUS round's 8b runs, which are pre-fix, and that is labelled
wherever it appears.** The 8b's behaviour at `8132f3a` is unmeasured.

It is possible the orphaned matrix contributed to the limit by doubling the
request rate for thirty-five minutes. I cannot separate that from an upstream
pool I do not control, and I am not claiming it either way.

---

---

# GATE 3, SCORED

**Q1 -- does any byte of the prompt name the step index or the ceiling, and
does the 120b call `finish` once the join bug cannot eat its budget?**

**RIGHT on the first half, WRONG on the second.** Zero bytes, in every arm, on
every turn, measured two ways: `PromptState`'s twenty fields have no slot for a
budget, and a 20,075-character prompt built through the product's own compiler
hits one budget needle which is a false positive. The product's only budget
disclosure at `8132f3a` is gated on TOKENS, and on the one 11-turn run I
captured in full it fired on **0 of 12 turns**.

**WRONG that the 120b would still fail to conclude.** It called `finish` on
**every** pinned run, both arms, both domains. "The 120b never calls `finish`"
was a property of the join bug, not of the model, and it did not survive the
fix. I had the right mechanism and the wrong subject.

**Q2 -- does a per-turn step clock make the 120b conclude?**

**REFUTED, and the refutation is the most useful thing in this file.** It
already concludes. At the full n the clock does not move certification:

    clock    certifiable on 2 of 4   (truckle-k2, bavin-k1)
    control  certifiable on 1 of 4   (bavin-c1)
    wide     certifiable on 0 of 2

At four per cell those are indistinguishable and I am not claiming a
difference. What IS clear is that the clock does not fix the thing that
decides the outcome, because the outcome is decided by whether the stated
margin's digits are groundable -- a property of the review paragraph and of
`rank_signals`, not of the budget.

My "riskier half" was that the clock would REDUCE tool breadth and buy an
answer by buying less investigation. **Also wrong in the direction that
matters:** the clocked runs scored 12/13 on the limit-task checks against 11/13
for their controls, and the clocked `bavin` run reached a certified answer in
**5 steps**. The clock is cheap and it is not the lever.

The prediction I should have made and did not: that a budget signal would move
the failure from "ran out of steps" to "wrote the right answer and was
refused", and that the second is worse for the user because the work was done
and discarded.

**Q3 -- does a much larger budget (36 steps, no clock) make the 120b
conclude?**

**MY PREDICTION IS REFUTED, and in a way I did not consider.** I predicted it
would die at 36 instead of 18, doubling the rope and the wall-clock. Measured:
at a ceiling of **36** the 120b took **12 steps** on truckle and **9** on
bavin. **It does not approach the ceiling at all.** Once the join works, the
run is not budget-bound in either direction -- not at 18, not at 36 -- and the
outcome is the same domain-determined split as every other arm: truckle
`uncertified` (2 of 11 claims blocking), bavin `finished` (0 of 6 blocking).

So the ceiling is not the constraint and never was, which also retires the
"maybe 18 is simply too few for a bigger model" reading of the original
figures. I named this as the question I most expected to be wrong about, and I
was wrong about it for the opposite reason to the one I feared.

**PROVENANCE, AND IT IS WEAK:** these two runs are from the VOID `K-` series,
taken off the moving tree. They are the only 36-step runs that completed inside
this session's window, and I am reporting them to score a question I committed
to rather than leaving it blank. **Treat Q3 as answered on void evidence.** Two
pinned 36-step runs were queued and their state at hand-off is recorded in the
matrix table.

### AND A DISTINCTION THE SUMMARY COLUMN HIDES

`K-120b-bavin-w1` has `blocking_count: 0` and `certifiable: False`:

    {'safe': True, 'certifiable': False, 'vacuous': False, 'confidence': 0.833,
     'summary': '1 unverifiable claim(s)', 'claims_checked': 6,
     'blocking_count': 0}

The one non-grounded verdict is `relational`, `unverifiable`, `unresolved
True`, over the sentence naming `screen_leakage`'s own quarantined columns. So
an answer can be SAFE and still not CERTIFIABLE, and the thing that costs it
is mentioning the leakage screen's result -- the same shape as everything else
in this file: the answer is penalised for carrying more of what the run found.

---

---

# WHAT I COULD NOT REPRODUCE, AND WHAT I REFUSED

* **NOT REPRODUCED: "the 120b never calls `finish`."** That was true of both
  pre-fix runs and it is a consequence of the join bug, not a property of the
  model. With `8132f3a` in, the 120b called `finish` on **every** pinned run,
  on both arms and both fresh domains. The brief's framing of the 120b as the
  model that will not conclude does not survive the fix.
* **NOT REPRODUCED: "the biggest model is the slowest."** Per model call it is
  indistinguishable from the 20b (13.3/16.8 s against 12.4/16.7) and the 8b is
  2.1-2.9x slower than either. The total was a step-count statement.
* **REFUTED, my own Gate-3 prediction Q2: "a per-turn step clock makes the
  120b conclude."** It already concludes once the join works -- `finish` on 8
  of 10 pinned 120b runs -- and at four runs per arm the clock certified 2 and
  the control 1, which is not a difference at that n. The clock moved WHERE the
  failure happens, not whether it happens: the budget signal is necessary for
  a persistent model and demonstrably not sufficient.
  **MY FIRST WRITE-UP OF THIS SAID "both arms produced the correct answer and
  both were filed failed", on n=2.** That was true of the two truckle runs and
  false as a general statement -- the bavin arms certified. Corrected here
  rather than above, because the n=2 claim is the one I would otherwise have
  reported.
* **CORRECTED, my own first reading of the 120b's refusals.** I read the
  run-level `error` summary as the verdict and wrote that `'highest'` and the
  prior claim were the blockers. The per-claim verdicts say otherwise: the
  aggregate ranking producer works, `'highest'` is grounded where it names the
  leader, and `18` and `2024` are grounded -- coincidentally. Both corrections
  are in the file above rather than edited away.
* **CORRECTED, my own counterfactual fixture.** Without the product's ranking
  evidence item, `p7_length` reported `highest` blocked in every arm, which
  would have libelled a producer that works. The arm is kept as the fixture's
  control.
* **DECLARED AND DISCARDED: two runs taken off a dirty tree.**
  `K-120b-truckle-c1` and `K-120b-bavin-k1`, before I noticed another seat
  editing `agent_loop.py` mid-matrix. The first is quoted once as ORIENTATION
  and is in no count. The second died on
  `AttributeError: 'AgentLoop' object has no attribute '_measured_step_cost'`
  -- a half-applied edit, not a product defect.
* **COULD NOT DETERMINE FROM THE PERSISTED RECORD: whether `history` appends
  survive the window.** The futility redirect, the deadlock note and the
  product's own last-step notice all go to `history`, which is not persisted.
  I measured it the only way that is sound -- by grepping the prompts the
  process actually sent, saved beside each result -- and on the runs where none
  of those branches fired the measurement is simply zero, not a demonstration
  that the window drops them. **TERMINATE's seat measured the redirect
  directly (17 delivered, 12 re-sent the same tool) and that is the stronger
  number; it is theirs, not mine, and I did not re-derive it.**
* **REFUSED to propose a fix.** Nothing under `app/` or `frontend/` was written
  by this seat. `agent_loop.py`, `prompt_compiler.py`, `antihallucination.py`,
  `recovery.py`, `llm/client.py` and `store.py` were READ. The counterfactual
  arms change a LEDGER inside a probe process; they do not touch the product,
  and the one that certifies is reported as a bound on the size of the lever,
  not as the name to use for it.
* **REFUSED to score `answerReadable` by marker list.** `p1_limit`'s
  `noHarnessTextLeak` passes on a 4,363-character raw `profile_dataset` dump
  (`previewRows[10]{...}`, `basis: measured_from_rows`); the check looks for
  four names and this is a different dialect of the same thing. Declared in
  the section that quotes it.

---

# THE CONFOUNDS, STATED

* **CONCURRENT LOAD, NOT CONTROLLED.** `ps -W` showed three other
  `backend/.venv` python processes. Every wall-clock figure is an upper bound,
  and that matters because wall-clock is one of the two axes the user named.
  The per-step figures are affected equally across models, which is what makes
  the comparison between them usable even though the absolutes are not.
* **THE PRE-FIX RUNS ARE PRE-FIX.** The six-run table from the prior round was
  taken at 20:08-20:14 and `8132f3a` landed at 20:19:24. Everything derived
  from them is labelled "pre-fix" and nothing in the headline rests on them.
* **ONE PROVIDER, ONE DAY.** All figures are OpenRouter, within a few hours.
  Model identity was verified per process by a `PONG-<nonce>` echo, never by
  `describe_active_model()`'s flag -- which in this round reported
  `is_mock=True` correctly on fourteen runs in a worktree with no `.env`, and
  has previously reported `is_mock=false` while mocked.

---
