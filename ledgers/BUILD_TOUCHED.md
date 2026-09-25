# BUILD_TOUCHED — touched is not measured

AGENT 2 (harness architect). File owned: `app/engines/agent_loop.py`.
Item: FIELD_02 **C1** / BUILD_GATE2 **§1**, refused there because
`agent_loop.py` was not that agent's file. It is mine.

**GATE 3 IS COMMITTED FIRST, BEFORE ANY CODE**, per `LOOP.md`. It is written
here rather than appended to `ARCH.md` because `ARCH.md` is shared and two
other builders are live in this tree right now.

---

## THE DEFECT, RESTATED FROM THE TRACE

`AgentLoop._run_terms` builds the term bag `objective.check` decides coverage
on. It has three sources: step arguments, tool names, and
`ledger.known_columns()`. The third one makes a dataset PROFILE count as USE:
the harness enumerates every column of every file it profiles, so a run that
measured one column clears the coverage slot for all of them.

Measured on the recorded corpus (re-derived below, not inherited): a run whose
contract said *sum one column by another for one month* and whose steps
t-tested a third column against a fourth over every row came back with its
subject, its filter and its grouping all **satisfied**, and the gate certified
the answer at confidence 1.0.

---

## GATE 3 — THE THREE QUESTIONS

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**Yes, and it is the one complaint the coverage half exists to answer.**

An analyst asks for hours by project for last month, over half a day only. The
product profiles the timesheet, then runs a correlation between two other
columns, and reports it. The objective checker says the run touched "project",
touched "hours" and touched the filter field — because the profile listed all
three — so the only finding raised is cosmetic, and the answer gate, which
owns grounding and not relevance, certifies every figure because every figure
really was measured. **The user gets a confident, cited, verified answer to a
question they did not ask, and no field on the report distinguishes it from a
correct one.**

The mechanism has no benchmark in it: *a survey of a file is not a use of its
columns* is true of every dataset any user will ever attach.

### Q2 — What does this still REFUSE, and what does it newly refuse?

It still refuses everything it refuses today: a contract field the run never
named in any argument is still VIOLATED, a run with no terms at all still
degrades to UNCHECKED rather than to false alarms, and a subject the ANSWER
names is still satisfied through the answer pool — which is the protection
that keeps a correct report from being accused.

What it newly refuses is exactly one thing: **a coverage slot whose only
evidence was that some file this run opened happens to have a column by that
name.**

### Q3 — Would this exist if the model were better?

**No.** A better model picks better tools; it does not change what the harness
counts as evidence that a tool was used. The term bag is assembled by the
harness after the run, from the harness's own record. This is the harness
grading its own homework with the answer key face up.

---

## WHAT COULD GO WRONG, NAMED BEFORE IT IS MEASURED

This trades a false SATISFIED for a possible false VIOLATED, and in this
codebase a false positive is worse than a miss — the standing bars are zero
false positives over 230–268 runs. The failure shape to hunt is:

> **a run that correctly measures a column it names in no step argument.**

If that shape exists on healthy runs, deleting the source cries wolf on a
correct answer and must not ship. The measurement is pre-registered here:

1. every recorded run-unit that filed a **parsed** objective contract;
2. the run's real `known_columns()`, taken from the persisted ledger where one
   exists for that run id and reconstructed from the run's own observations
   otherwise, with the reconstruction **validated against the persisted ledger
   on every unit where both exist**;
3. `objective.check` run twice per unit, contract and answer held fixed, only
   the term bag varying;
4. every moving slot named, and split by whether the run **finished and
   answered** or stopped early.

**The ship condition, fixed before the numbers are seen: zero
satisfied→VIOLATED on a run that finished and answered, other than a run whose
answer is off-target.** An UNCHECKED is a miss and is allowed.

## THE SECOND QUESTION, ALSO PRE-REGISTERED

"Delete the source" may be too blunt. The alternative is to keep the columns
recorded by a tool that OPERATED on data and drop only the ones recorded by a
tool that CATALOGUED a file. That is decidable by execution: split every
column the ledger would hold by the recording site, and ask of each whether
the run also named it in a step argument. **If the operating sites contribute
nothing the arguments do not already carry, the narrower rule is a no-op and
the deletion is the honest fix.** Either answer ships; the execution picks.

## GATE 2 — THE TWO DOMAINS

`herbarium` and `bookbindery`. Neither token appears anywhere in `ledgers/` or
`backend/tests/` at this commit, and they share no vocabulary with each other:
pressed specimens on sheets against folded signatures in gatherings.

---
---

# THE BUILD

Written after, against the tree it ran on. Gate 3 above was committed first,
at `d18220d`. The change at `3509bc9`; the docstring corrected
to the pinned corpus at `547d87c`.

    app/engines/agent_loop.py                                +42  -6
    tests/test_profiling_a_file_is_not_using_its_columns.py   16 tests, new
    tests/test_a_wired_engine_runs_and_still_refuses.py       1 assertion inverted

**NO MODEL RAN, AND THAT IS THE RESULT RATHER THAN A GAP.** Every number below
is a pure function of recorded artifacts, so there is nothing for a mock to
have silently answered; `backend/.env` was never read because nothing asked a
question. The one MOCK LLM warning in the log comes from the pre-existing
`test_a_wired_engine_runs_and_still_refuses` fixture, whose assertions are on
the term bag and not on anything the model said.

---

## 1. THE CORPUS MOVED UNDER THE MEASUREMENT, AND THAT IS THE FIRST FINDING

`backend/.gitignore:44` ignores `scripts/benchmarks/dabstep_*_run.json`, and
`workspace/*/evidence.labrynn` is rewritten per project by whichever run went
last. AGENT 1 re-ran one task at **11:17:39** while the first pass was reading
its artifact; that run went from `partial/budget_partial` to
`complete/finished`, one flip disappeared and the healthy population went
20 -> 21. Nothing else changed.

Everything below is therefore **pinned to a snapshot taken 2026-09-25 11:21**:
51 benchmark artifacts and 285 persisted evidence ledgers, copied out of the
tree, with the measurement harness repointed at the copy. Store counts, read
only, before and after the round: **runs 127 -> 133, run_nodes 2821 -> 3148,
projects 104 -> 108, steps 170 -> 218**, none of it written by this work.

## 2. THE RECONSTRUCTION IS VALIDATED, NOT ASSUMED

A run's `known_columns()` is rebuilt from the run's own observations, mirroring
the three recording sites. Checked against the PERSISTED ledger on every unit
where both exist: **exact agreement on 17 of 20**. The three that differ are
the same shape -- the persisted ledger carries MORE, off a file read by a
route the reconstruction does not parse. So the reconstruction is a lower
bound and the UNION of the two was used, which is the direction that
OVERSTATES how much the deletion removes.

## 3. DELETE THE SOURCE, OR NARROW IT? THE EXECUTION THAT CHOSE

Split every column the ledger would hold by the site that recorded it, over 53
run-units, and ask of each whether the run ALSO named it in a step argument:

    site              in step args   ONLY in the catalogue
    transform_data          20                 0
    profile_dataset         96               405
    inspect_rows            10                 9

**`transform_data` is the only site that means "this run OPERATED on the
column", and it contributed nothing the arguments did not already carry -- 20
of 20.** The other two are catalogues of a whole file BY DESIGN:
`inspect_rows` takes `fileColumns` over `columns` with a comment saying why --
registering the narrowed list taught the universe only what the call asked
for.

So there is no measurement source in `known_columns()` to keep, and the
narrower rule -- drop the catalogue sites, keep the operating ones -- is a
measured **no-op**: run as a third variant it moved 8 of the same 9 slots the
deletion moved on the unpinned pass, differing only on one unit whose ledger
was carried in from a delegated run. A filter that costs code and buys nothing
is not the lazier fix, it is the same fix with a place for a bug to live.

**414 catalogue-only column entries; the ANSWER names 86 of them**, and those
keep their subject slots through `_check_coverage`'s answer pool.

## 4. THE HEALTHY-RUN MEASUREMENT, WHICH IS WHAT DECIDED IT

40 run-units filed a parsed contract; 314 slots. Contract, answer, cited
observations and source profiles held fixed, only the term bag varying:

    satisfied -> VIOLATED     5
    satisfied -> unchecked    3
    unchanged               306

Split by whether the run FINISHED AND ANSWERED (21) or stopped early (19):

    HEALTHY (21 units)   3 slots move
      field_f02-curl-r2-t2  subject:<col>   satisfied -> VIOLATED
      field_f02-curl-r2-t2  filter:<col>    satisfied -> unchecked
      field_t5              subject:<col>   satisfied -> unchecked
    NOT HEALTHY (19)     5 slots move, 4 of them to VIOLATED
      dabstep_2697  subject + filter + grouping  (3 VIOLATED, 1 unchecked)
      dabstep_5     grouping                     -> VIOLATED

**The single new VIOLATED on a finished-and-answered run is the run FIELD_02
C1 is about** -- a correct contract, an answer about two other columns over
every row, certified at confidence 1.0. It is the true positive, not the false
one. **Zero correct answers were newly accused**, which is the condition
pre-registered in Gate 3, fixed before the numbers were seen.

`field_t5` is the honest cost, named rather than minimised: it recorded zero
steps (its ledger was carried in from a delegated run), so its term bag is now
empty and every coverage slot degrades to UNCHECKED. That is the documented
safe degradation and not an accusation -- but it is a slot that used to be
examined and is not any more.

### WHY THE FALSE-POSITIVE MODE IS STRUCTURALLY RARE, not merely absent here

Two protections, both measured rather than argued. A `subject` slot consults
the ANSWER as well as the terms, so a run that measured a column and reported
it is satisfied by having reported it -- 86 of the 414 catalogue-only entries
are named in their run's own answer. And a run cannot filter or group by a
column without naming it: every tool that computes a figure about a named
column takes that column as an argument, which is exactly why
`transform_data` contributed no surplus at all.

The remaining exposure is `rank_signals`, which measures an association for
every feature against one named target; a contract whose subject is a ranked
feature the ANSWER does not name would now report VIOLATED. That shape does
not occur in this corpus and it is the one to watch.

## 5. NOTHING BLOCKS, AND IT IS ASSERTED RATHER THAN CLAIMED

`_run_terms` has exactly ONE call site and reaches only `objective.check`'s
`run_terms`; the result reaches only `result.objective`. `agent_loop.py` says
it in prose at that call -- *"`answer`, `gate`, `stopped_reason`,
`run_status` and `completed` are all settled above this line"* -- and
`test_the_term_bag_reaches_the_objective_check_and_nothing_else` now PARSES
the module and pins it, because a substring scan passes on a docstring.

`antihallucination.py` and `objective.py` are **byte-identical to HEAD**
(newline-normalised md5), so zero gate movement was required rather than hoped
for.

**Double judge, with the CONTRACT as the variable and the module held fixed:**
40 run-units, 314 slots, **942 field-level comparisons, 17 fields differing, 8
verdict-level differences -- every one named above.**

**Preamble: 9,244 against a ceiling of 9,280, headroom 36 -- EQUALITY asserted
through the real `tests/test_prompt_compression.alpha_reachable` fixture,
imported rather than rebuilt.** Cost of this round: 0, as predicted;
`_run_terms` is post-run bookkeeping and is not in the preamble.

## 6. THE SYNTHETIC REGRESSION AND ITS DISTRACTOR

`tests/test_profiling_a_file_is_not_using_its_columns.py`, 16 tests, two
domains sharing no vocabulary (a herbarium sheet register, a bookbindery
gathering log; every token grepped to zero first, and two earlier picks were
dropped for collisions rather than kept and excused).

**10 of the 16 fail at base** in a detached worktree at `d18220d`. The 6 that
pass on both sides are deliberate -- they are the protections, and one of them
is the distractor:

> **the column the run operated on IS ALSO IN THE PROFILE.** Every run profiles
> its file before it touches it, so the blunter fix -- subtract every profiled
> column from the terms -- passes every other assertion in the file and fails
> `test_a_column_the_run_operated_on_is_still_satisfied`. The rule is about the
> SOURCE a term came from, not about whether a profile happens to list a name.

The second is `test_a_subject_the_answer_reports_is_still_satisfied`, which
pins the answer pool the deletion leans on and asserts that the subject is in
no step argument, so the test cannot pass for the wrong reason.

The ledger tripwire RECORDS rather than raises, and that is the design: the
deleted block sat inside `try/except Exception`, so a fake that raised would
have had its complaint swallowed by the very code it watches.

## 7. WHAT A SATISFIED COVERAGE SLOT STILL CANNOT PROVE

It says the run's arguments, its tool names or its answer carried that word.
It does not say the column was READ, that it was read from the file the
question meant, that the operation applied to it was the one the contract
named, or that the figure reported came from it. A run that passes a column to
a tool and then answers off a different table satisfies every coverage slot in
its contract.

**Coverage is an ABSENCE detector** -- strong evidence that a run ignored a
field, weak evidence that it honoured one -- and this round only removes a way
of faking the absence. The slot that would settle the other half is
`slotVerified`, and `_declared_bindings` already records that it is always
`None` and why.

## 8. RISK, NAMED

* A run whose only record of a column is a survey tool that measures every
  column at once (`rank_signals`) now reports VIOLATED on a subject the answer
  does not name. Zero occurrences here; it is the shape to watch.
* A run with no steps loses its coverage examination entirely rather than
  partially -- `field_t5`, measured, one unit.
* The corpus is 40 contract-bearing run-units. That is above this system's
  noise floor for a MECHANISM and below it for a RATE, and no rate is claimed.

## 9. ACCEPTANCE

* the named slots move and nothing else does -- **met**, 8 of 314, all named;
* zero satisfied->VIOLATED on a correct finished run -- **met**, the one flip
  is the off-target run C1 reported;
* the filed tuple unmoved -- **met**, structurally and by module identity;
* preamble equality at zero cost -- **met**, 9,244;
* known reds exactly `test_integration_wiring` (2) and
  `test_promoted_tools_replay` (4) -- **met**, re-run and unchanged.

One unrelated red was found and is NOT mine:
`test_clarify_replaces_the_prose_question::test_the_chat_route_returns_the_choice`
fails against the working tree's uncommitted `app/api/projects.py` and passes
at `d18220d`. Reported, not touched.
