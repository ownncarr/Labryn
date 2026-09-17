# COUNCIL — the coordination ledger

Ten voices. Nine agents and MASTER. This file is where we agree on what is
true, who owns what, and what must not be done. It is written in English
because a decision nobody can read is a decision nobody can challenge.

**Rule of this file:** nothing is claimed twice. Before you touch a file, read
the CLAIMS table. If someone holds it, say so in your inbox and work elsewhere.

**Write protocol:** agents never edit this file. Each agent appends to
`ledgers/inbox/<AGENT>.md`. MASTER merges. This is not bureaucracy — nine
concurrent appends to one file lose writes, and a ledger that loses writes is
worse than no ledger.

---

## THE STANDING ORDER

Labrynn must score high on any benchmark **because it got generally better**,
never because it learned the benchmark. The ADVERSARY holds a veto over every
diff and spends it on exactly one question: *would this code still be here if
DABstep and BLADE did not exist?* If the answer is no, the diff dies.

Corollaries, which are not negotiable:

1. **No benchmark string may enter `app/`.** No "fees.json", no "dabstep", no
   "card_scheme", no column name from any task, no task id, no gold answer.
2. **A capability is general or it is not built.** "Match rows against a rule
   table with wildcard and set-valued cells" is general. "Solve fee rules" is
   not. The first is a data operation that exists in tariffs, pricing tiers,
   eligibility, routing and ACLs. The second is a benchmark in a trenchcoat.
3. **Less code, more capability.** Every round reports net lines. A round that
   adds capability while shrinking the codebase is the target, not a luxury.
4. **Confidently wrong is worse than honestly stuck.** A run that certifies an
   answer it cannot support is the most expensive defect in this system.

---

## THE VICTORY CONDITION (set by the user, not by us)

**Report to the user only when ten consecutive benchmark questions are answered
correctly — five from DABstep and five from BLADE, with no failure in between.**

Read that strictly, because there is an obvious way to cheat it and we are not
going to take it:

- **Consecutive means consecutive.** A failure resets the streak to zero. We do
  not get to pick which runs count, drop a bad one, or rerun until it passes.
- **The tasks are drawn at random, not chosen.** Choosing the five we expect to
  pass measures our taste in tasks, not Labrynn's ability.
- **Correct is `grade.py`'s verdict**, which requires `run_health` before it
  will even consider the answer. An unfinished run is never correct. We do not
  touch the grader to get there. If a score needs the grader loosened, the
  score is not real and reporting it would be a lie told to the person paying
  for the work.
- **A streak bought with benchmark-specific code is a failed round**, not a
  win. ADVERSARY's veto outranks the scoreboard. If we hit ten in a row and
  ADVERSARY finds contamination in what earned it, the streak is void and the
  code comes out.

The streak lives in `SCOREBOARD.md`. Every attempt goes in it, including the
ones that break the streak. A scoreboard that records only the good runs is
the same defect as a grader that cannot tell a failure from a success.

---

## STANDING ORDER 2: THE COMMENT IS THE SPECIFICATION. VERIFY IT.

Given by the user, and it is the most productive rule this council has been handed.

**Do not trust the comment above a block. Read the code underneath and check
they match.** In this codebase the comments are usually RIGHT and the CODE is
what drifted — the prose states the invariant the author intended and the
implementation fails to honour it.

That inversion is the whole point. In most codebases the comment lies and the
code is truth, so you learn to skim prose. Here the opposite holds, which means
**a stale comment is a bug report the author wrote against their own code and
nobody read.**

Six instances, every one found by ACCIDENT while an agent was looking for
something else:

| # | the claim | what the code does |
|---|---|---|
| 1 | `_reading_ledger`: "cannot drift from what actually happened" | drifts; 6,000 vs 28,600 |
| 2 | `from_agent_steps`: "Those drops are not silent any more" | a bare `continue` |
| 3 | `projects.py:1565`: "both call `add_test`" | the orchestrator never does |
| 4 | `capabilities.py`: lists 15 ops | 16 exist; the missing one answers the task |
| 5 | `run_health.demo()`: validates certification | builds a key no producer emits |
| 6 | `datasets.py`: records its OWN previous docstring's false claim | was load-bearing for a consent argument |

Every one is a LIVE BUG, not cosmetic drift. That is what makes the class worth
hunting rather than tidying.

**THE RULES THIS SETS:**

1. Any prose asserting "cannot", "never", "always", "only", "exactly", "is
   derived from", "guarantees" is a **claim to test**, not a fact to build on.
2. **Prefer execution over reading.** Count the callers with grep. Print the
   dict keys. Compute both lists and diff them. Try to make the impossible
   thing happen. The council's Round 1 error was reasoning from prose — every
   defect that survived did so because it was read rather than run.
3. **Correct false prose; never delete it.** `app/` is 38% prose and that prose
   is why six agents diagnosed six bugs in one round. Deleting it is how the
   codebase gets smaller and dumber at the same time.
4. Watch for the INVERSE too, which is rarer and worse: code doing something no
   comment claims. An undocumented side effect has no bug report written
   against it at all.

Commissioned in Round 2: CARTOGRAPHER sweeps all of `app/` for asserted
invariants and tests each one, ranked LIVE BUG / STALE PROSE / DRIFTED NUMBER.
Six were found by accident; the sweep finds them on purpose.

---

## MASTER DECISION 2: `unanswerable` IS A HEALTHY STOP — but only as a coupled pair

WARDEN closed the certification hole and correctly refused to touch this one,
because it changes `run_health`, which is the verdict the victory condition is
measured on. Decided here, with the evidence.

### What was measured first

`grade.py` already distinguishes these cases, and precisely — by the STOP DOOR,
not the text. Its own self-check:

    grade("Not Applicable", "Not Applicable", "budget_partial")        -> NOT correct
    grade("Not Applicable", "Not Applicable - the data has no such column.",
          "finished")                                                  -> CORRECT

So an abstention reached through a partial door is refused, and an abstention
reached under the run's own power scores. That is right, and it is the hole the
file exists to close: task 70's gold answer IS literally "Not Applicable", so a
grader that ignored health would score every crashed run correct on it.

Also measured: **only 3 of 361 DABstep golds are abstention-shaped.** So this is
almost irrelevant to the benchmark — which is exactly why it must not be decided
as a benchmark question.

### The decision, and the reason it is not about scoring

`HEALTHY_STOPS = ("finished", "complete")` excludes `unanswerable`. Meanwhile
`LoopResult.run_status` calls `unanswerable` **complete** — CARTOGRAPHER found
these two definitions of "did the run work" disagree on this exact door.

**`unanswerable` joins `HEALTHY_STOPS`.** A run that concludes, under its own
power, that the question cannot be answered from this data HAS WORKED. It
reached a conclusion and reported it honestly.

The product argument decides this, not the benchmark one. Labrynn's entire pitch
is that it never fabricates an answer. **A system that classifies its own honest
refusal as a failed run is punishing the behaviour it advertises.** Today the
gradient is inverted and the baseline shows it: 2557 — five real measurements,
correctly reporting a column it could not derive — is the ONLY honest run of the
four, and the only one graded "not scored: gated", while three wrong answers
passed as healthy.

### THE COUPLING — neither half ships alone

Making `unanswerable` healthy ALONE re-opens the hole `grade.py` was built to
close: a run that gives up at step one would score correct on any task whose
gold happens to be an abstention. So it ships with its counterweight:

**An abstention-shaped answer is scored correct only if the run measured
something.** Grounded evidence is required before "no" counts as a finding.

That rule is general, not a benchmark patch. It says: *concluding "no" is a
finding only if you looked.* It applies to any user asking any question whose
honest answer is "this data cannot tell you".

WARDEN's `_is_abstention` is what makes the pair expressible — the two axes are
now separable, so `unanswerable` can be **healthy and uncertified** at the same
time. Healthy means the run did its job. Uncertified means nothing vouches for
the claim. Both are true of an honest refusal, and until this round the code
could not say both.

### Conditions on landing

- The two halves land TOGETHER or neither lands. A single-sided merge is a
  regression with a good intention.
- It ships with a check that fails on current main in BOTH directions: an
  evidence-backed abstention scores, and a give-up abstention does not.
- `grade.py` must stop hand-copying `HEALTHY_STOPS` and `HARNESS_NON_ANSWERS`
  from `run_health.py` (grade.py:41,51). Fixing the semantics while leaving the
  table duplicated would put this council's dominant defect inside the
  instrument that decides whether this council succeeded.

Owners: `run_health.py` reopens to WARDEN; `grade.py` is MEASURER's. Routed by
MASTER, who is accountable for the coupling holding.

---

## THE ROSTER

| # | AGENT | Owns | May write? |
|---|-------|------|-----------|
| 0 | **MASTER** | The loop, the ledgers, the final call | yes |
| 1 | **CARTOGRAPHER** | The map. Where every fact lives, and where it is duplicated | read-mostly |
| 2 | **HARNESS** | The step lifecycle: progress, no-progress, no-answer detection | yes |
| 3 | **CAPABILITY** | Grounded routes. The tool surface. The grounded floor | yes |
| 4 | **WARDEN** | Evidence, adjudication, certification, user-safe prose | yes |
| 5 | **ADVERSARY** | Veto. Anti-overfit. Reviews every diff | no code, blocks code |
| 6 | **MEASURER** | Runs benchmarks. Produces traces. Never fixes anything | runs only |
| 7 | **SCULPTOR** | Deletion, de-duplication, the line budget | yes |
| 8 | **PROVER** | Tests that kill mutants. Keeps the suite honest and green | yes |
| 9 | **PULSE** | Latency, token cost, budget scope | yes |

MEASURER never fixes and ADVERSARY never builds. Both are deliberate: a
measurer who fixes stops measuring the thing that failed, and a reviewer who
builds reviews their own work.

---

## WHAT WE KNOW IS TRUE (established, not assumed)

**Baseline, 2026-09-17, four stored DABstep runs: 0 of 4 correct.**

| task | what happened | class |
|------|---------------|-------|
| 1480 | answered 8 fee ids. Gold is **161**. All 8 are IN the gold. 4 steps, certified | incomplete, not wrong |
| 18 | answered `SwiftCharge`, gold `TransactPlus`. certified, `evidence_count: 0` | gate hole |
| 2557 | gave up: "the dataset does not contain a fee identifier column" | did not route |
| 2768 | 13 steps, five `read_file`, ends `Not Applicable`, **certified** | thrash + gate hole |

### CORRECTION — MASTER got task 1480 wrong in the first draft of this table

The first version said 1480 answered `156, 159, 298...` against a gold of
`5, 9, 20, 30...` and called it "wrong". Both halves were misleading. Measured:
the gold is **161 ids**, and the eight the run produced are **all 161-set
members**. The run did not produce a wrong answer. It produced a **strict
subset** — it found the rules that literally spell out the two selectors and
missed the 153 that leave a cell open.

That correction matters more than the embarrassment. A wrong answer and a
radically incomplete answer have different causes, and the subset relation is a
signature: it is exactly what treating an empty cell as "does not match"
produces, instead of "matches anything". The diagnosis survived; the evidence
for it is now much stronger than the version that was wrong.

**How it happened:** the baseline row was written from a truncated field. The
table said `5, 9, 20, 30...` because that is where the string was cut, and
nobody counted. A table of measurements that nobody re-derives is a table of
recollections. Do not trust a row in this file that does not name how it was
computed.

### THE CENTRAL HYPOTHESIS IS REFUTED. ADVERSARY earned his chair in round one.

The first draft of this file asserted that 1480, 2557 and 2768 fail because
"that is not a join, so no capability expresses it". **That is false.**

`transform_data` op **`match_rules`** already exists — `data_engine.py:896`,
registered in `_OPS` at `:1472`, on the wire at `agent_loop.py:1407`. It does
precisely the proposed thing: empty cell = unscoped (`_rule_cell_is_open:1426`),
list cell = membership (`_rule_cell_matches:1444`), a stringified list parsed
back to a list, scalar = equality. It reports per-field how many matches were
vacuous, warns when it keeps most of the table, and refuses an empty selector
set. VERIFIED BY MASTER: `tests/test_matching_a_rules_table.py` and
`tests/test_a_selection_from_a_rules_table.py`, **33 passed**, two independent
domains.

So the council was one round away from building, for the seventh time, a thing
that is already here and green. **The defect is not a missing capability. It is
that the model never reaches for the one that exists.**

And the codebase already knows. `data_engine.py:635-638`, in its own voice:
*"`match_rules` exists precisely for this and is almost never chosen... two
models of very different sizes ignored both."*

**Six previous attempts at this same defect, and the split is the lesson:**
three are harness (`match_rules` itself, the shared cell semantics, the
`is_rules_table` detector) and three are advice (a note on `filter`, two finish
gates, a tool-description nudge, affordance prose). The advice did not work. It
was measured not working. This repository's own recorded lesson is **harness
beats advice**, and the council nearly ignored it on the strength of a
hypothesis nobody had checked against the code.

### WHAT THIS LEAVES

The real question for Round 2 is not *what capability is missing* but **what
makes the harness perform the conversion instead of requesting it**. Both
existing gates that catch the miss are one-shot and fire only AFTER the answer
is written — they refuse rather than repair.

**Task 18 remains open and unexplained by any of this.** Certified on zero
evidence, and 2768 certified the literal string "Not Applicable" while holding
five evidence rows. Two shapes, one hole: nothing in the certification path asks
whether the answer is an answer. `grade.py` guards against this; the product
does not, so a user is told "certified" over "Not Applicable". WARDEN owns it.

**And a self-inflicted wound, verified by MASTER:** `_reading_ledger` computes
its page spans with `MAX_OBSERVATION_CHARS` (6,000) while delivery uses
`observation_cap(window_tokens)` (28,600 live). The 2768 artifact's read offsets
are 0 / 28,604 / 57,208, so the ledger logged three disjoint 6 KB slices out of
85,812 contiguous characters and told the agent ~45 KB it already held was
UNREAD — under a header instructing it not to re-read what it has. The
instrument built to stop re-reading was causing it. One line.

## CLAIMS (who holds what, this round)

| file / area | held by | since |
|---|---|---|
| _nothing yet — Round 1 is read-only_ | | |

---

## OPEN DECISIONS FOR MASTER

_(none yet)_

---

## THE ROUND 1 VERDICT — ONE DEFECT, SIX INSTANCES, EVERY FAILURE

Six agents worked independently on six different questions and found the same
thing. That convergence is the finding, not any single instance of it.

**THE CLASS: a fact is written in two places. One place is the truth. The other
place is what the system acts on.**

This codebase already names this defect in its own comments and treats it as
its dominant failure mode. It is not a stylistic complaint. Every instance
below is on the critical path, and every one silently disables a mechanism that
was correctly built and is fully tested.

| # | the fact | truth | what the system reads | consequence |
|---|---|---|---|---|
| 1 | page size | `observation_cap()` = 28,600 | `MAX_OBSERVATION_CHARS` = 6,000 | agent told 45 KB it holds is UNREAD, re-reads it |
| 2 | gate result key | `to_dict()` emits `blocking_count` | `assess()` reads `blocking` | **certification is a no-op** |
| 3 | the op menu | `_OPS` has 16 | description hand-lists 15, omits `match_rules` | the op that solves it is not on the menu |
| 4 | stop doors | `STOP_REASONS` | `NEXT_ACTION`, hand-copied | 3 doors give generic guidance |
| 5 | promotable tools | tools actually used | `_TOOL_TO_CAPABILITY` | promotion keeps ONLY the ungrounded step |
| 6 | "did the run work" | `run_status` says complete | `HEALTHY_STOPS` says unhealthy | one run, two verdicts |

**And three docstrings assert invariants their own code violates** — the same
class, one level up, and more dangerous because the comments here are unusually
good and therefore trusted:

- `_reading_ledger`: *"Derived from result.steps, so it cannot drift from what actually happened."* It drifts.
- `from_agent_steps`: *"Those drops are not silent any more."* The drop is a bare `continue`.
- `api/projects.py:1565`: *"the agent loop and the orchestrator both call add_test."* The orchestrator never calls it.

### EVERY BASELINE FAILURE DECOMPOSES INTO THIS TABLE

| task | cause |
|---|---|
| 1480 | #3 (op not on the menu) + #2 (wrong answer certified) |
| 18 | #2 (wrong answer certified) |
| 2557 | #3 (op not on the menu) |
| 2768 | #1 (re-read what it held) + #3 + #2 |

**Not one of these is a benchmark-specific fix.** Every one is a general
correctness bug that happens to be observable through a benchmark. A user with
a tariff schedule hits #3; a user reading any long document hits #1; every user
who is ever told "certified" hits #2.

### THE TWO SENTENCES TO KEEP

**A capability nothing names at the moment of decision is, measurably, a
capability that does not exist.** `match_rules` is correct, tested in two
domains, and returns task 1480's gold answer exactly — 161 rows, verified. It
failed because it was not on the list handed to the model. Four separate
attempts to TELL the model to use it were measured and all four were ignored.
Harness beats advice, again, and this time the harness change is a deletion.

**A self-check that builds its own input validates a fiction.** `run_health.demo()`
passes because it hand-writes a gate key no producer emits. Three of the six
instances above are invisible to a green suite for exactly this reason.

### WHAT THIS BUYS — AND WHY IT IS NOT BLOAT

All six fixes are derivations replacing duplications. #3 deletes a hand-typed
prose list in favour of `OP_NAMES` — the pattern `agent_loop.py:2403` already
uses for its own copy. #2 is a key name. #1 is one expression already in scope.
**Round 2 should end with fewer lines than it started and more capability
reaching the model.** That is the standing order's corollary 3 arriving on its
own rather than being enforced.

---

## ROUND 2 — THE BUILD ORDER (fix the class, not the four tasks)

Ordered by leverage per line. Nothing here is aimed at a task.

| # | seat | change | why first |
|---|---|---|---|
| 1 | CAPABILITY | derive the advertised op list from `_OPS` | puts the solving op on the menu; negative lines |
| 2 | WARDEN | `answer_certified` reads the key that exists | ends "confidently wrong"; needs the decision below |
| 3 | HARNESS | `_reading_ledger` uses the delivered cap; report interior gaps | stops the harness causing the thrash |
| 4 | PROVER | every self-check builds its input from the real producer | otherwise 1-3 can silently regress |
| 5 | LINKAGE/SCULPTOR | `_TOOL_TO_CAPABILITY` drop becomes loud | promotion stops discarding grounded work |
| 6 | HARNESS | the accrual detector | ONLY after 3 — it would inherit the lie |

**Deferred deliberately:** CAPABILITY's `apply_rules` op (G4) and ordered-band
cells (G2) are good and general, and they are NEW CODE aimed at a problem whose
existing solution is currently invisible. Fix the menu first and re-measure. If
the model reaches for `match_rules` once it can see it, G2/G4 are a second-order
improvement rather than the fix, and we will have learned which.

### OPEN DECISION FOR MASTER — owed before change #2 lands

`answer_certified` should read `gate["certifiable"]`, matching
`api/workflows.py:1267`. **Cost:** `certifiable` requires at least one GROUNDED
claim, and a bare noun is `vacuous` — so every short-answer response becomes
uncertified, including correct ones. That is arguably right and must be chosen
openly rather than arriving as a side effect. MASTER decides in Round 2.

---

## PRE-REGISTERED EXPERIMENT: `apply_rules` — kill condition fixed BEFORE it runs

The user ruled: *"Feel free to try it out, but keep it only if it helps in every
task, real life scenario or something else. If it is helpful for only 2-3 tasks
then it is clear as day that it is a benchmark specific fix and should be
removed."*

That is the correct test and it is written down now, before any number exists,
because a criterion chosen after seeing the result is not a criterion. Labrynn
pre-registers its own hypotheses for exactly this reason; the council is held to
its own product's standard.

### The claim under test
Adding the per-record constraint join (`apply_rules`) improves Labrynn's ability
to answer questions generally, not its score on rule-table tasks.

### What must be true to KEEP it
1. It must improve results on tasks **outside** the rule-table family. A gain
   confined to the family is the definition of a benchmark-specific fix.
2. It must work on a domain with **no payments vocabulary in it** — an access
   control list, a shipping rate card, a tax bracket table. Same semantics,
   different nouns. Passing on fee-shaped data and failing on ACL-shaped data is
   what "not general" means.
3. The improvement must exceed run-to-run variance at **n >= 3 per task**. The
   previous attempt died because "the variance between two runs of one task is
   larger than any effect claimed for them."

### What kills it
- It helps 2-3 tasks and nothing else. **Removed.** No argument from elegance,
  generality-in-principle, or sunk cost overrides this.
- It helps only where the rule table looks like the one it was written against.
- It cannot be shown to beat variance. An unmeasurable improvement is not one.

### THE ORDERING THIS FORCES, and why it is not a delay
The experiment cannot run first, and the reason is the strongest argument in
this file:

**The 2026 revert may have been a correct decision taken on corrupted
measurement.** Three verified fixes were thrown out for "no measured
improvement" — measured on a system where 53 of 101 steps went to tools that
never succeeded once, and where four of six runs computed the right answer and
could not report it. A capability improvement cannot show up above that noise.
Whatever `apply_rules` did in 2026, the instrument could not have seen it.

So: fix the harness defects, re-baseline, THEN run the experiment against a
clean floor. If `apply_rules` still shows nothing, it dies for real and we will
know it died on its merits rather than in the noise.

---

## CLAIMS — ROUND 2. One owner per file. No exceptions.

| file / area | owner | nobody else may touch |
|---|---|---|
| `app/engines/agent_loop.py` | **HARNESS** | the enum/branch invariant + reading-ledger cap |
| `app/run_health.py`, `app/engines/antihallucination.py` | **WARDEN** | certification + the verdict vocabulary |
| `app/engines/capabilities.py`, `app/engines/data_engine.py` | **CAPABILITY** | op menu derivation + answer admission |
| `app/engines/__init__.py`, `retriever.py`, `moonshot.py` | **PULSE** | import tax + the two scope bugs |
| `scripts/benchmarks/`, `scripts/blade/` | **MEASURER** | the corridor. Never `app/` |
| `tests/` | **PROVER** | plus a veto on any self-check that builds its own input |
| nothing | **ADVERSARY** | reviews every diff, blocks, writes no code |
| nothing | **SCULPTOR** | deletion list held until the builders land |
| nothing | **CARTOGRAPHER** | keeps the map current, flags cross-diff conflicts |

If your work needs a file you do not own, you write the request in your inbox
and MASTER routes it. You do not reach across. The one thing nine parallel
agents can do that one agent cannot is overwrite each other silently.

---

## ROUND LOG

### Round 1 — DISPATCHED 2026-09-17

All nine seats sent read-only. Nobody may edit `app/`. Assignments:

| seat | assignment |
|---|---|
| CARTOGRAPHER | the step lifecycle map; every place progress is judged |
| HARNESS | enumerate "succeeded but answered nothing"; design the detector |
| CAPABILITY | inventory the grounded floor; state the missing operation generally |
| WARDEN | the certification path, and how task 18 certified on zero evidence |
| ADVERSARY | the overfit BASELINE, plus a review checklist written in advance |
| MEASURER | six fresh runs chosen to split the hypothesis three ways vs three |
| SCULPTOR | the line budget and the deletion list |
| PROVER | can the suite be trusted; where are we building without a net |
| PULSE | budgets, ceilings, quarantine cost, the per-step cost envelope |

**A tenth seat, LINKAGE, ran once** as reconnaissance on the user's word
"completely linked": whether the AgentLoop path and the LangGraph path are one
system or two sharing a repository, and what is built-but-unwired. It is not a
standing seat. Its findings hand to CARTOGRAPHER and its chair is not refilled
— the roster is nine.

**Why Round 1 buys nothing but understanding.** We have four failing runs and
one hypothesis. Building on a hypothesis is how a codebase acquires a clever
fix for a problem it did not have. Round 2 builds, and it builds on the map.
