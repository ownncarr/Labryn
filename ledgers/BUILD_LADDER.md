# BUILD_LADDER — five vocabularies, three axes, and no ladder

AGENT B (harness architect), charter LADDER, 2026-10-04. Base HEAD **`d767ce9`**.
Files owned: `app/engines/converse.py`, `app/run_health.py`,
`frontend/lib/verdict.ts`, `frontend/components/workspace/ChatPanel.tsx`, my own
tests and the existing tests for those modules, this ledger.

**§G3 is GATE 3 and it is committed BEFORE any code.** Everything below the
`THE BUILD` rule was written after.

---

## G3.0 — THE THREE QUESTIONS, COMMITTED BEFORE THE CODE

**Q1. Do the five vocabularies form ONE ordered ladder, or several independent
axes — and how many?** The charter's own reading is three: did the run finish,
can the figures be traced, does the answer address the ask. The decisive
evidence is a PAIR of real states where a "higher" rung on one axis coexists
with a "lower" rung on another on the same run — if such a pair exists, no total
order over the five vocabularies is sound and a single ladder is the wrong
product semantics. If instead every state orders consistently, the ladder is
right and I build it.
*My prediction: THREE axes, and the pair exists in both directions — a
`complete` run whose answer is `certifiable: False`, and a `partial` run whose
answer IS `certifiable: True`. I further predict each axis is ALREADY computed
somewhere in the repo and the defect is not a missing rank but that no surface
states WHICH AXIS it is speaking on.*

**Q2. In the one renderer that exists, do two DIFFERENT states share the same
words — and does any state the backend computes render NOTHING?** `6930b4b`
settled the certified badge and the trap in my charter says to read the rendered
words before concluding the words are wrong. So read all five branches, not the
one that was just fixed.
*My prediction: yes to both. "not verified" is rendered for two different facts
— a gate examined claims and some did not hold, versus no gate ran at all —
which is axis-2-NEGATIVE and axis-2-ABSENT wearing one phrase. And I predict the
state `converse.conclusion` computes for FIELD_07's dominant population (a gate
that ran and raised zero claims) renders no badge at all, because the branch that
would carry it is gated on `!gate`.*

**Q3. Is the byte-freeze guard's premise EXPIRED or VIOLATED?**
`test_the_gate_engine_is_unchanged_by_this_build` asserts
`git diff 671defa -- antihallucination.py` is empty, and `6930b4b` changed that
file with its own evidence. The guard is in a test file for `converse`, which is
mine this round, so the call is mine.
*My prediction: EXPIRED. What it was protecting is that the conclusion states are
READ off the gate's existing public result and that `converse` computes no
verdict of its own. I predict `conclusion()` touches exactly `certifiable` and
`claims_checked` and nothing else, so a guard asserting the reader-reads
invariant is strictly stronger than a byte-freeze and passes at HEAD. If
`conclusion` re-derives any part of a verdict, the freeze earns its keep and I
keep it and say so.*

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

Yes, and twice over:

> *"One answer said 'not verified'. A different answer also said 'not verified'.
> It turned out the first one had eight figures checked and two of them failed,
> and the second one had never been checked by anything at all. I was given the
> same four words for both."*

> *"The run finished. The badge was grey. I could not tell whether that meant it
> had answered me and nothing could check it, or that it had answered a different
> question than the one I asked."*

## G3.2 — What does this still REFUSE?

* It refuses to **rank the axes against each other.** A precedence of DISCLOSURE
  (which fact to speak first when one line of screen exists) is not a ranking of
  TRUST, and conflating the two is the collapse that made the badge meaningless.
* It refuses to **ask the model to rate its own confidence.** Every state is
  computed from what the RUN recorded.
* It refuses to **wire axis 3.** `objective.check` and `app/api/runs.py` are
  other seats'; a renderer for a fact no route ships is the route-with-no-caller
  failure named eight times.
* It refuses to **add a carrier.** `parts`, `gate`, `understanding`,
  `runs.status`, `stopped_reason` and `run_health.assess` already hold every
  input.

## G3.3 — Would this exist if the model were better?

**No.** Which axis a fact belongs to is a property of the HARNESS's record, not
of the answer's quality. A better model would still produce runs that finish
without tracing, and trace without answering the ask.

## G3.4 — GATE 2: two domains, invented here, grepped before the code

Grepped `-riw` against `ledgers/`, `backend/tests/`, `backend/scripts/`,
`backend/app/`, `frontend/lib/`, `frontend/components/` and `frontend/app/` at
`d767ce9`, before any code in this build existed. **0 hits each:**

    fletchery 0 · shaft_id 0 · nock_depth_mm 0 · fletch_vane 0 ·
    spine_deflection 0 · pile_grams 0 · bowyer_bench 0 ·
    Ashcombe 0 · Netherfold 0 · Quarrendon 0
    spongefleet 0 · dive_id 0 · lugger_berth 0 · sponge_mass_kg 0 ·
    dive_minutes 0 · depth_fathoms 0 · Sanderling 0 · Tregarth 0 · Polwheal 0

**REJECTED AS SPENT:** `tidemill` (12 hits).

**FLETCHERY** — an arrow-maker's bench register:
`shaft_id, bowyer_bench, nock_depth_mm, fletch_vane, spine_deflection, pile_grams`.
**SPONGEFLEET** — a sponge-diving fleet's haul register:
`dive_id, lugger_berth, sponge_mass_kg, dive_minutes, depth_fathoms`.

No word is shared between them, and neither shares one with KEYBENCH/THAWSITE,
INKHOUSE/BLOOMERY, or any pair in `ledgers/`. The SHAPES differ:
FLETCHERY's measures are sub-unit to tens (`spine_deflection` 0.4–0.6,
`nock_depth_mm` ~3), SPONGEFLEET's are tens to hundreds — so a rule keyed on
magnitude passes one and fails the other.

**Every behavioural assertion is on what the HARNESS did with a fixed report.**
No assertion reads model prose.

---

# THE BUILD

## 1 — THE MAPPING. FIVE VOCABULARIES, THREE AXES, NO LADDER

| vocabulary | values | AXIS | the question it answers | where it is computed | where a user sees it |
|---|---|---|---|---|---|
| `runs.status` | complete \| partial \| failed | **1 DELIVERY** | did the run reach an answer under its own power | `agent_loop.LoopResult.run_status` | the one stop sentence `store.tsx` pushes, then dropped |
| `stopped_reason` | 25 doors (`finished`, `max_steps`, `ungrounded`, `uncertified`, `unanswerable`, `budget_partial`, …) | **1 DELIVERY** (cause) | *why* it stopped | `agent_loop.STOP_REASONS` | `/inspect`, and the same stop sentence |
| `run_health.assess` | `run_health` / `answer_certified` / `evidence_count` | **1 + 2, kept apart by design** | three facts, not one grade | `app/run_health.py` | nowhere — three callers, all offline reporting |
| `GateResult` | `safe` · `certifiable` · `vacuous` · `claims_checked` · `blocking_count` · `confidence` | **2 TRACEABILITY** | is every figure one we recorded | `antihallucination.Gate.check(text, ledger)` | the chat line, `Brief.tsx` |
| `ClaimVerdict` | grounded \| ungrounded \| withdrawn \| unresolved | **2** (per claim) | which figure traced, and to what | same | `gateWording`, `ReproductionPanel` |
| conclusion `Part.kind` | measured \| unverified \| not_attempted | **1 AND 2, COLLAPSED** | rollup of one chat turn | `converse.conclusion` | the chat line |
| `objective.check` | per-slot coverage | **3 RELEVANCE** | does the answer address the ask | `engines/objective.py` | **`/api/runs/inspect` only** |

**THREE AXES, and the count is the deliverable.** Axis 3 exists, is computed,
and reaches no surface that words a verdict. One of the seven rows — the
conclusion kind — collapses axis 1 into axis 2, and a reader needs `gate`
beside it to un-collapse; `trustLine` is that reader.

### 1a. THE DECISIVE PAIR, WHICH IS WHY A LADDER IS WRONG AND NOT MERELY CRUDE

Deterministic, `Gate.check` being a pure function of two arguments, reproduced
on FLETCHERY and SPONGEFLEET, run through the real `LoopResult.run_status`
rather than a retyped copy of the rule:

```
                                        runs.status   gate.certifiable
finished, and no figure traced            complete         False
  (axis 1 HIGHEST)                                      (axis 2 LOWEST)
max_steps_partial, every figure traced     partial         True
  (axis 1 LOWER)                                       (axis 2 HIGHEST)
```

A total order over the five has to rank those two states against each other.
Whichever way round it puts them it asserts something neither vocabulary
measured. **So the ladder is refused, with the mapping, and what is built in its
place is the precedence.** `run_health.assess` had already said this in prose
since Round 2 — *"The first three are INDEPENDENT on purpose"* — and nothing had
tested it or acted on it.

And the axis a ladder would naturally put on top is the one that must not be:
`certifiable` is a ledger-consistency check with P(correct | certified) = 0.500
pooled over ledger states (FIELD_07, deterministic n=216). A rung above
`complete` for `certified` ranks a coin flip above a fact.

### 1b. WHERE THE AXES ARE GENUINELY FUSED, NAMED AND NOT UNPICKED

`uncertified` and `ungrounded` are AXIS 2 outcomes and they are doors in
`stopped_reason`, so `run_status` files them **`failed`** — axis 1's worst value
for an axis 2 result. That is one real fusion in the persisted record, it is in
`agent_loop.py` which is another seat's, and unpicking it changes what every
historical row means. Asserted as current behaviour in
`test_an_axis_two_failure_is_recorded_as_an_axis_one_failure` so the next seat
sees the fusion stated rather than inferring it.

## 2 — THE TWO RENDERED DEFECTS, MEASURED AT `d767ce9`

**THE TRAP IN MY CHARTER HELD.** `gateWording` is honest, the tick was the
overclaimer, and `6930b4b` had already fixed the tick. So I read all five
branches before touching a word, and two of them were wrong — again not in the
engine, but in what a reader was allowed to conclude.

1. **`'not verified'` was the phrase for TWO different facts.**
   `gate && !certifiable && claims_checked > 0` (a gate EXAMINED claims and some
   did not hold) and `!gate && conclusion === 'unverified'` (no gate at all)
   both rendered the bare words "not verified". That is axis-2-NEGATIVE and
   axis-2-ABSENT wearing one phrase — the same collapse that made the tick
   meaningless, one row up.
2. **The dominant population rendered NOTHING.** `converse.conclusion` returns
   `unverified` + `NOTHING_CHECKABLE` when a gate ran and raised zero claims
   (94.8% of runs resolve no evidence ref). In the panel: branch 1 needed
   `!gate` — false; branch 3 needed `claims_checked > 0` — false; branch 4
   needed `certifiable` — false. **No line.** The panel's own comment says an
   empty row is indistinguishable from a verified one.

## 3 — WHAT WAS BUILT

**`frontend/lib/verdict.ts` — `trustLine(gate, conclusion)`.** The axis map,
the precedence, and five states with five distinct phrases, each naming its
axis. Not a fifth branch: four render branches became one function and the panel
is a reader that picks an icon and a tone.

```
conclusion            gate                       axis           words
not_attempted         anything, incl. certified  delivery       not attempted
measured              certifiable                traceability   figures traced — …
unverified            claims_checked > 0         traceability   figures not traced — …
unverified            ran, 0 claims              traceability   nothing here could be checked
unverified            none                       traceability   not checked — nothing measured here yet
measured / absent     none                       —              null (no fact)
```

The `not_attempted` row is the precedence made testable: a `certifiable: true`
gate sits beside it in `verdict.check.ts` and must NOT certify, because a
verdict cannot certify a silence. Every axis-2 title carries the scope sentence,
which states in words that the check does not test whether the answer addresses
the question — the one thing axis 3 would say and no surface can.

**`frontend/components/workspace/ChatPanel.tsx`** — the reader, and the CTA
comment (§5).

**`app/engines/converse.py`** — the axis map on the existing `conclusion`,
PROMOTED not added. Zero behaviour change: the frontend already received
`conclusion` and `gate`, which is every input, so a backend change would have
been a second carrier. What the comment adds is the warning that these three are
not a RANK, because a seat reading them as one is the dominant defect class here
arriving again.

**`app/run_health.py`** — the axis map in the module that already owned the
independence claim, plus a measured defect of its own (§4).

## 4 — A DEAD KEY IN MY OWN FILE, MEASURED

`assess` strips a `_partial` suffix to get the door. `budget_partial` — the door
`agent_loop:4525` returns for a run that runs out of room mid-argument, and the
door 28 alpha runs died at — therefore resolves to **`budget`**, and the only
budget advice in `NEXT_ACTION` was keyed `budget_exhausted`. `dict.get` returned
the generic "read `stopped_detail`" and nothing raised. **Exactly the fail-quiet
shape this module's own header records about `blocking` vs `blocking_count`.**

And the advice was on the wrong door besides.
`STOP_REASONS["budget_exhausted"]` says the budget was refused **before the
first step**, so *"the measurements taken so far stand"* was false of every run
that reached it. That sentence is true of the PARTIAL door and is now on it;
`budget_exhausted` says nothing was measured; `futile_loop`, also uncovered, got
its own.

The guard is general, not a patch for two keys:
`test_every_stop_door_carries_advice_or_is_a_healthy_one` asserts every door in
`STOP_REASONS` either carries advice or is a `HEALTHY_STOP` (where "read the
answer" IS the advice), **and** that no key is spelled for a door no producer
emits. Both directions, 0 and 0 today.

## 5 — THE PIPELINE CTA: REFUTED AS A LIVE DEFECT, HANDED OVER AS A LATENT ONE

The milestone criterion: *"Pipeline CTA appears only after user
success/satisfaction, not after failures."*

**MEASURED ON THE LIVE CORPUS, read `mode=ro`, 291 runs / 274 projects / 156
projects holding an agent message:**

```
   project-level, (status of its run, would the CTA show)
     complete  False  64        the CTA would show on 2 projects
     complete  True    2        and BOTH ran to `complete`
     no-run    False  90        0 of the 73 failed/partial runs would show it
```

Two independent facts fell out of the same scan and both belong here:

* **0 of 291 runs has a step carrying a gate in its persisted payload.**
  `isPipelineWorthy` reads `step.gate`; the gate the panel actually sees comes
  from the MESSAGE (`gate_results` joined on the message id), not from `steps`.
* **0 of 557 messages carries a `conclusion`** — the column and its writer exist
  (`projects.py:3620`, `append_message(..., conclusion=_kind)`) and every stored
  row predates them. So `trustLine`'s conclusion input populates on the next
  turn; it is not an inert channel, but no historical row exercises it, and that
  is a limit on every corpus figure above.

**So the criterion is NOT violated today — and it holds by coincidence of this
corpus, not by construction.** Every condition in `isPipelineWorthy` is AXIS 2,
`certifiable` carries zero correctness information, and `max_steps_partial`
beside `certifiable: true` is proved reachable in §1a. The predicate cannot ask
whether the run DELIVERED because `RunOutcome.runStatus` arrives on
`workflow_completed`, `store.tsx` reads it for one sentence and **discards it**.

**HANDED OVER, NOT SHIPPED INERT.** Adding a third parameter for a field nothing
supplies is this round's most-named failure. The two-file patch is written
verbatim in the `xfail(strict=True)` reason on
`test_the_pipeline_cta_waits_for_a_run_that_delivered`, which asserts BOTH
halves — the store must retain the outcome and the predicate must read it — and
is **mutation-proved in both directions**: the panel half alone keeps it
xfailed; both halves make it XPASS and fail under `strict`. Deleting the marker
is the signal.

## 6 — THE EXPIRED FREEZE, RE-AIMED AND NOT DELETED

`test_the_gate_engine_is_unchanged_by_this_build` asserted
`git diff 671defa -- antihallucination.py` was EMPTY. `6930b4b` edited that file
with its own evidence and the guard fired. **Its premise expired; it was not
violated** — its docstring scoped it to one build that chose not to edit the
gate, and it encoded that as a permanent ban on every FUTURE gate fix.

I tested the coordinator's reading rather than trusting it, and it holds: what
the freeze was standing in for is that the conclusion is a **READER**. Asserted
now by AST over the real function body, which is strictly stronger than a
byte-freeze against one commit:

* it reads exactly `{"certifiable", "claims_checked"}` off the gate dict;
* it makes no other call, imports nothing, does no arithmetic;
* its ONE comparison is `is`/`is not` against `None` — "did the gate run". A
  threshold against a confidence or a count would be this module issuing a
  verdict, and the mutant that adds one goes red.

The half of the freeze that still earns its keep is kept as its own test:
`converse` imports nothing from `antihallucination`, so no change to the gate's
internals can reach a conclusion except through those two published keys.

## 7 — THE SYNTHETIC REGRESSIONS

* `backend/tests/test_the_trust_vocabularies_are_three_axes.py` — **13 passed,
  1 xfailed.** The decisive pair parametrised over both domains; the collapse in
  the conclusion kind; the fused axis-2-as-axis-1 door; axis 3's unreachability;
  the stop-door coverage in both directions; the five-distinct-phrases guard;
  the reader-derives-nothing guard; the determinism guard; the CTA handover.
* `frontend/lib/verdict.check.ts` — `trustLine`'s BEHAVIOUR, run by
  `test_frontend_checks_run` (auto-discovered, 6 passed in the main tree). Five
  states, five phrases, the precedence case with a certified gate beside
  `not_attempted`, and three silence cases.
* `test_the_certified_badge_states_its_own_scope.py` — re-aimed to follow the
  words into `verdict.ts`, with `${SCOPE}` **resolved** rather than located
  (§8b).

## 8 — MUTATION TESTS, 8 FOR 8

Every mutant restored from an in-memory copy and verified **md5-identical**
afterwards. No `git stash`, no `checkout --`: other seats are in this tree.

```
RED  1 two negative states share one phrase again        2 guards
RED  2 the 94.8% branch is deleted again                 verdict.check.ts
RED  3 axis 2 is ranked above axis 1                     verdict.check.ts
RED  4 the certified line drops its scope sentence       badge guard
RED  5 the budget advice goes back on the dead key       stop-door guard
RED  6 the conclusion judges a confidence threshold      the re-aimed AST guard
RED  7 the panel branches on the kind itself again       reader guard
RED  8 the handover's two halves                         xfail, both directions
```

### 8b. ONE OF MY GUARDS PASSED ITS OWN MUTANT AND HAD TO BE REWRITTEN

Mutant 4 **survived the first re-aim of the badge guard**, twice over. The
helper took a fixed 900-character window from `gate && gate.certifiable` and
prepended the `SCOPE` constant: the window reached into the NEXT branch, which
also interpolates `SCOPE`, and the prepended constant satisfied the wording
assertion all by itself. A guard that reads a needle it supplied is not a guard.
Bounded to its own branch and resolving `${SCOPE}` the way the browser resolves
it, the mutant goes red. **Found by running the mutation suite, not by reading
the test.**

## 9 — GATE 3, SCORED

**Q1 — one ladder or several axes, and how many? PREDICTED THREE AXES AND THE
PAIR IN BOTH DIRECTIONS. RIGHT, and the pair is deterministic rather than
anecdotal.** `finished` + untraced is complete/False; `max_steps_partial` +
traced is partial/True, on both domains, through the real `run_status`. I also
predicted each axis was already computed and the defect was that no surface
said which axis it spoke on — right, and sharper than predicted: `run_health`
had stated the independence in prose since Round 2 and nothing tested it, while
axis 3 reaches no verdict-wording surface at all.

**Q2 — do two different states share words, and does any computed state render
nothing? PREDICTED BOTH. RIGHT ON BOTH, and the second was worse than
predicted.** "not verified" covered axis-2-negative and axis-2-absent, and the
gate-ran-zero-claims state rendered NO line — the exact population the
conclusion part was built to reach. The reader existed and the branch that
should have carried it was gated on the wrong field.

**Q3 — is the freeze EXPIRED or VIOLATED? PREDICTED EXPIRED, and predicted the
exact shape of the replacement.** `conclusion` reads `certifiable` and
`claims_checked` and nothing else, so the reader-reads invariant is assertable
and strictly stronger. I did not predict that the function's one `is not None`
would break my first attempt at that assertion, which banned every `Compare`.

**WHAT MY QUESTIONS DID NOT ASK, and it cost me nothing only because the
coordinator supplied it.** Nothing in Gate 3 asked *who reads the vocabularies
for an AFFORDANCE rather than for a sentence.* The pipeline CTA does, it rests
entirely on the axis that carries no correctness information, and I would not
have looked.

## 10 — WHAT I REFUSED

### 10a. THE LADDER ITSELF. Refused on the measurement in §1a.

A single ordered scale over complete/certified/uncertified/partial/unanswerable
would have to rank two states that answer different questions. Offering one
would repeat exactly the collapse that made the badge meaningless, with more
surface area.

### 10b. Any build whose only content is naming. Dropped on instruction.

`trustLine` survives the scope reduction because it closes a RENDER hole — a
state the server computes that no surface showed — not because it renames
anything. The §4 fix is a dead key. The §6 fix is an expired guard. Nothing
shipped here is a rename.

### 10c. A fourth carrier, and a backend change. Refused on a measurement.

`parts`, `gate`, `understanding`, `runs.status`, `stopped_reason` and
`run_health.assess` already hold every input, and the panel already receives
`conclusion` and `gate`. `converse.py`'s diff is comment-only and deliberately
so.

### 10d. Wiring axis 3. Refused as out of scope and unreachable.

`objective.check` and `app/api/runs.py` are other seats'. What this build does
instead is make axis 3's absence **stated**: every axis-2 title says the check
does not test whether the answer addresses the question, and
`test_axis_three_reaches_no_surface_that_words_a_verdict` pins it.

### 10e. Folding `isPipelineWorthy`'s gate reading into `trustLine`.

It re-reads the whole certified predicate, so it IS a second reading of axis 2
in my file. It is an AFFORDANCE gate rather than a sentence about trust, the two
want different answers (§5), and merging them would couple the CTA's future
axis-1 check to a wording helper. Named in
`test_the_reader_renders_one_line_and_derives_nothing` so it is not discovered a
third time.

### 10f. Asking the model to rate its own confidence. Refused on principle.

No model can know which axis a run landed on; those are facts about what the RUN
recorded. The alpha preamble is asserted at EQUALITY **9,244** and moved by zero
tokens.

## 11 — WHAT IS STILL OWED

1. **`store.tsx` must stop discarding `RunOutcome`** (§5). Patch verbatim in the
   xfail; the xpass is the signal.
2. **Axis 3 reaches no verdict surface.** `objective.check` is the only thing
   that asks whether an answer addresses the ask, and FIELD_07 measured what its
   absence costs: a run that measured the wrong subset certifies 18 of 18 and
   refuses the right one 18 of 18.
3. **`uncertified`/`ungrounded` are axis-2 doors filed as axis-1 `failed`**
   (§1b). `agent_loop.py`'s, and it changes what historical rows mean.
4. **No stored row exercises the conclusion** (0 of 557). Every corpus figure in
   §5 is bounded by that; the first real turn after this lands is the first
   datapoint.
5. **`Brief.tsx` still reads `certifiable` directly** and is not this seat's, so
   the scope sentence does not reach it.

## 12 — THE RED BASELINE I DERIVED MYSELF

**I took no red list from anyone**, including the coordinator's. Detached
worktree at my start commit `d767ce9`, `__pycache__` cleared first, blast radius
chosen mechanically — every test module whose source names `engines.converse`,
`run_health`, `lib/verdict`, `verdict.check` or `ChatPanel`: **23 files**.
`WORKSPACE_ROOT` and `LABRYNN_STATE_DIR` under `%TEMP%`, one level down, per
BUILD_DISCLOSE's shared-store fault.

```
BEFORE  d767ce9, detached worktree   2 failed · 448 passed · 11 skipped · 289 s

  tests/test_a_turn_says_whether_it_could_be_verified.py::
      test_the_gate_engine_is_unchanged_by_this_build
  tests/test_agent_loop_wiring.py::
      test_agent_run_persists_steps_and_gates_its_answer
```

The first is the expired freeze (§6) — mine to re-aim, not mine to have caused;
my own measurement confirms the coordinator's attribution to `6930b4b`. The
second is `agent_loop`'s: `assert 3 == 2 + 3` on
`MAX_GROUND_REFUSALS + MAX_GATE_REFUSALS`, no file of mine in its path.

**A WORKTREE ATTRIBUTES A RED; IT CANNOT COUNT ONE.** There is no
`frontend/node_modules` there, so `test_frontend_checks_run` SKIPS — and it is
the file that runs my `verdict.check.ts`. Run in the MAIN tree at the build
commit: **6 passed**, and `node lib/verdict.check.ts` prints OK directly.

```
AFTER   0ad3761, detached worktree   2 failed · 449 passed · 11 skipped · 382 s

  tests/test_a_run_reports_its_own_health.py::
      test_each_door_says_what_to_do_about_it[budget_exhausted-ceiling]   <- MINE
  tests/test_agent_loop_wiring.py::
      test_agent_run_persists_steps_and_gates_its_answer                  <- same red
```

**THE EXPIRED FREEZE IS GONE, AND MY OWN RUN CAUGHT ME BREAKING ONE.** Correcting
`budget_exhausted`'s advice (§4) dropped the word `ceiling`, which that door's
existing parametrised guard matches. **The guard was right.** The INSTRUCTION was
never wrong — raise the ceiling — only the promise that measurements survive a
door defined as refused before the first step. So the ceiling is back, the false
promise is not, and the door table now also covers the two doors this fix
reached: `budget_partial` (the door the loop actually leaves by) and
`futile_loop` (no advice at all before). `fd6af70`.

```
MATCHED  fd6af70, fresh detached worktree, the four files this build touches
         92 passed · 1 xfailed · 58 s
```

**THE SAME SINGLE RED ON BOTH SIDES**, and it is not mine:
`test_agent_loop_wiring::test_agent_run_persists_steps_and_gates_its_answer`
fails `assert 3 == 2 + 3` on `MAX_GROUND_REFUSALS + MAX_GATE_REFUSALS`, in
`agent_loop.py`, with no file of mine in its path — before and after, same
assertion, same numbers.

**A CAVEAT ON THE COMPARISON, stated rather than buried.** The after run is at
`0ad3761`, which sits on top of two other seats' commits (`18fee25`, `ba83ff0`)
that the `d767ce9` baseline did not contain, so the two runs do not cover
byte-identical source outside my files. The passed count moved by +1, which is
my own new module's net (13 passed + 1 xfailed, less the one I broke and have
since fixed), and the only name that appeared is the one I caused and closed.


`python -m app.run_health`: **ok**. `tsc --noEmit`: clean. `eslint` on the three
changed frontend files: **0 errors** (one pre-existing `exhaustive-deps`
warning, untouched).

**THE LIVE CORPUS DID NOT MOVE**, before and after, through a `mode=ro` URI:

```
projects 274 · runs 291 · steps 426 · messages 557 · run_nodes 4,004 ·
run_edges 6,014 · plans 34 · pipelines 0 · findings 4 · gate_results 134
complete 218 · failed 35 · partial 38
```

Identical both sides. Every scan in §5 was read-only through that URI; nothing
in this build ran a model, and no provider key was used.
