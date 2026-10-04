# BUILD_RELEVANCE — the objective contract reaches a reader

Wave 4 items 2, 3 and 16, in the only form they can take before anything can
VERIFY relevance: **the findings the harness already computes are published.**
BUILDER-A2. Measured against HEAD `dd704da`, working tree.

`BUILD_WIRED.md` §7.3 named this item in its own words:

> *"Nothing CONSUMES `result.objective` yet. It is computed on every door and
> serialised ... **This is the defect this round closed one level out** — an
> engine reaching no importer — arriving again one level further out."*

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

Written into this file, and committed, before a line of the build existed.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence needs no benchmark noun.** A site supervisor asks what
the night shift drew on the east feeder last quarter. Labrynn answers with a
figure, cites the step that measured it, and the gate certifies it. Four months
later somebody opens that run to decide whether to reuse the number.

The harness **already knows** — on that run, in that process — that no step the
run took ever touched the shift column, and that the model's own claim that this
figure answers that slot was never confirmed by anything. It computed both
findings at the one return, filed them on `LoopResult`, and **the reader opening
the run cannot see either.** The person who was not watching the run is exactly
the person the record exists for.

The workflow is review: *is this number the answer to my question?* The bug is
filed the first time a reviewer checks an answer by hand and discovers the
system had already written down the doubt.

### 2. What does this still REFUSE?

This is a read path, so the question is what it refuses to SHOW.

* **It refuses to render a declaration as a verification.** `slotVerified` is
  always `None` today. The panel does not omit that tier, and does not shade it
  green next to `slotDeclared`; it names it as absent, **derived from the data**
  — the moment any row carries a non-`None` `slotVerified`, the absence note
  stops being emitted with no edit. That is `_unwritten_kinds`'s pattern, which
  exists because a hardcoded *"no writer exists yet"* went stale within a day.
* **It refuses to turn a VIOLATED slot into a verdict.** A violation renders as
  a FINDING with the engine's own `detail` and a note naming the measurement
  that limits it — the covering floor, **read from `objective` at serve time**
  rather than copied into a sentence, because BUILDER-A1 is measuring that floor
  right now and a copied number is the next thing to go stale. `slotInContract:
  false` on the real 2697 artifact is a known FALSE NEGATIVE; a screen that
  printed it as "this answer is wrong" would be repeating `F:8666.42`'s mistake
  with the sign flipped.
* **It refuses to compute anything.** No `objective.check` call at read time, no
  re-derivation from a second table. What is served is what the loop filed,
  under the names it filed them. One fact with two sources is how they start to
  disagree — `runs.py`'s own house rule, and `evidenceNote` is the standing
  example.
* **It refuses to guess when nothing was filed.** A run that filed no check says
  the check could not be taken; a run whose contract nobody could parse says
  that instead, with `parsed: false` and its one UNCHECKED row. Neither is
  rendered as a pass.
* **It refuses to block.** Two GETs, no new write operation, no veto anywhere
  on the path. `check()` returns findings and BUILDER-Z3 pinned that nothing
  blocks; a read path cannot be where that changes.

### 3. Would this exist if the model were better?

**Yes, and a better model makes it matter more, not less.** A stronger model
fills the contract more accurately and declares better bindings — and a
declaration is still the model asserting about its own work. The reason this
exists is that **nothing can verify it**, which is a property of the harness and
not of the model; the value is that a reader who was not in the run can see the
three tiers apart instead of one badge that collapses them. `F:8666.42` was
produced by no malfunction at all.


---

# 1. WHAT WAS ALREADY REACHABLE, AND WHAT I EXPOSED

**Promote before you add** is the most repeated lesson here, so this is the
first table. No new route, no new parameter, no new write: **88 published
operations before, 88 after**, and `/api/runs/inspect` grew one section.

| items 2 / 3 / 16 need a reader for | reachable at `dd704da` | what I did |
|---|---|---|
| the objective contract | **no, and worse than no** — see §2 | one key at the write side, one section at the read side |
| the per-slot findings | **no** — same blob, same collision | `relevance.checks`, as the engine filed them |
| the violated slots | **no** | `relevance.violations` |
| the declared bindings + three tiers | **half** — `bindings` survives into `runs.state`, and `GET /api/workflows/{id}/state` serves that blob for ONE run per project (`store.latest_run`) | `relevance.bindings`, per run, through the route that already opens any run |
| a screen for any of it | **no** — `grep -rn "objective\|bindings" frontend/` found a project title and a pipeline's arg bindings, nothing else | one panel on the inspector that already exists |
| the absent third tier | **no** | `relevance.unverifiedTiers`, derived from the rows |
| the limit on the coverage check | **no** | `relevance.checkNote`, with the floor read from `objective` at serve time |

**What I did NOT add.**

* **No parallel route.** `GET /api/runs/inspect` is extended; `frontend/app/inspect/page.tsx` is its client and stays its client.
* **No node kind.** BUILDER-X1 argued `objective` / `answer_target` / `candidate_claim` down — `REQUEST` exists and the contract is an attribute of the request. `run_graph` is untouched: **12 node kinds and 7 edge kinds, unchanged.**
* **No second check.** `objective.check` is not called at read time. Every row served is the row the loop filed, under the name it filed it.
* **Nothing in `partial_report.py`,** although it is in my files and item 19 wants unresolved slots in it. `build(project_id, run_id, *, conclusions, ledger)` is called from `agent_loop.py:6623`, which is **read-only to this round** — an `objective=` parameter nothing can pass is dead code, and the lazy version of item 19 is not mine to half-build.

---

# 2. THE CONTRACT WAS NOT REACHING `runs.state` EITHER — MEASURED

BUILD_WIRED §4.6 made `objective` part of `LoopResult.to_dict()` precisely so it
would not die on the loop. It then died one line further on.

`app/api/workflows.py`, the **only** call that persists a finished agent run:

```python
store.save_run_state(run_id, {
    **result.to_dict(), "project_id": project_id, "objective": objective,
    "planId": plan_id,
})
```

`to_dict()["objective"]` is the CONTRACT. `objective` in that scope is the
question STRING (the parameter at `run_agent_execution`'s own signature). Later
key wins:

```
to_dict objective   -> dict
persisted objective -> 'the question string'
persisted bindings  -> {...}          # no collision, survived
```

And over the shared corpus, asked of the data rather than of the diff:

```sql
select count(*) from runs where state like '%"objective": {%'   ->  0   of 87
```

**Zero runs in the store have ever carried a contract.** `bindings` did. So the
finding this round was sent to publish was, at the start of the round, being
destroyed at the one place it was written down — the same defect, once more, one
level further out.

**The fix is one key, not a rename.** `state["objective"]` stays the prose
string, because `/api/workflows/{id}/state` and `projects.py` both read it as
prose and a rename would blank them. The contract travels as
`state["objectiveContract"]`.

---

# 3. THE TRUST MODEL, AND THE PROOF A DECLARATION NEVER RENDERS AS A VERIFICATION

```
grounded       the value is in the cited evidence     -> a HARNESS finding
slot_declared  the MODEL says this answers this slot  -> an assertion
slot_verified  a stronger matcher confirms it         -> NOT BUILT
```

**On the wire.** `relevance.bindings.cites[]` carries the three as three keys,
never one badge, and `test_a_declaration_is_never_served_as_a_verification`
asserts the 2697 shape in both domains: `grounded is True`, `slotDeclared is
True`, `slotVerified is None`.

**On the screen, and this is asserted against HTML, not against the source.**
`tests/relevance_render_probe.js` transpiles and server-renders
`frontend/components/inspect/relevance.tsx` — the components the page imports —
over rows built by the real `AgentLoop._declared_bindings`, and the test reads
the rendered tags:

```
grounded                     -> class="tag tag-measured"    ("a run produced this")
answers slot: declared       -> class="tag tag-projected"   ("not measured")
answers slot: not verified   -> class="tag tag-projected"
```

The product's tag vocabulary is fixed and six words long; `.tag-measured` is its
word for a measurement and **no `answers slot:` tag may wear it**. That is the
assertion, in both domains:

```python
assert not any(l.startswith("answers slot") and "tag-measured" in c
               for l, c in tags.items())
```

***Mutant, executed.*** Change one character of the declared tier's class —
`'tag tag-projected'` → `'tag tag-measured'` — and it dies in both domains:

```
FAILED test_a_declaration_does_not_render_like_a_measurement[lighthouse]
FAILED test_a_declaration_does_not_render_like_a_measurement[fleece]
2 failed, 29 passed
```

**The absent tier is PUBLISHED, and derived.** `unverifiedTiers.slotVerified`
carries the reason a reader meets on hover. It is computed from the rows — *"no
binding this run filed carries a slotVerified value"* — and not from a sentence
about the codebase, because the literal *"no writer exists yet"* in this very
module went stale within a day of a writer landing.
`test_the_absence_stops_being_reported_once_anything_writes_one` files a row
with `slotVerified: True` and asserts the note disappears, with no edit here.

**A VIOLATED slot is a finding, never a verdict.** It renders caution
(`.tag-withheld`), never measurement, always with the engine's own `detail`, and
`checkNote` sits beside the rows carrying the limit:

> *"…matches on words of at least **4** characters, so a field named in fewer
> reads as untouched on a run that used it at every step — measured on a
> recorded artifact, where a three-character column name produced exactly that
> false negative."*

**That 4 is read from `objective._DISTINCTIVE_CHARS` at serve time, not copied
into a string.** BUILDER-A1 is measuring that floor right now; when it moves,
the sentence moves. `UNCHECKED` renders on the neutral tag and
`test_an_unchecked_slot_never_renders_as_a_pass` asserts it can never be green.

---

# 4. NOTHING BLOCKS — AND A READ PATH IS WHERE THAT WOULD BE EASY TO LOSE

BUILDER-Z3 pinned the loop side (same run twice, full filed tuple identical).
The claim owed HERE is that the read path changed nothing, so it is measured the
same way: **the same run filed twice, once under a contract whose restriction the
run never touched and once under a contract that fixes nothing, and every other
section of the inspection compared.**

```python
assert with_violation["relevance"]["violations"]      # non-empty: not vacuous
assert without["relevance"]["violations"] == []
drop = lambda b: {k: v for k, v in b.items() if k != "relevance"}
assert drop(with_violation) == drop(without)          # both domains
```

Structurally, too: two GETs, **88 operations before and after, 0 writes added**,
and `test_the_inspector_adds_no_write_operation` and
`test_every_operation_is_guarded` both still pass. `test_nothing_this_route_serves_calls_the_answer_wrong`
walks every KEY of the section and refuses `verdict`, `correct`, `safe`,
`certifiable`, `relevant`, `answersQuestion` — the gate's verdict stays in
`claims`, where it was.

---

# 5. THE TRUST-BOUNDARY AUDIT OF MY OWN SECTION

BUILDER-R2: *"exposing an engine moves its trust boundary, and the audit that
measures whether a route exists cannot see what the route now admits."*
BUILDER-W5 found `attrs["inputs"]` carrying a program. **The objective contract
carries the user's question verbatim.** Every field, audited:

| field | what it is | finding |
|---|---|---|
| `contract.question` | the user's question, VERBATIM | **already served by this route** as `run["objective"]`, before this section existed. Asserted rather than argued: `test_the_contract_carries_the_question_that_was_already_served`, and on the real run `run.objective == contract.question` → `True` |
| `contract.constraints[].value` | a value extracted FROM that question (`"middle"`) | bounded by a string already served, now in a structured form. New shape, not new substance |
| `contract.notes` | the harness's own demotion reasons | harness prose |
| `checks[].detail` | the engine's own sentence, quoting field names from the contract | harness prose |
| `bindings.cites[].value` | a figure the model declared, which is in the answer | the answer is already served |
| `bindings.cites[].ref` | `step-{i}:{tool}` | step ids and tool names are already in `steps` |
| the state blob | **still not served** — two keys are lifted out of it by name | `test_the_state_blob_is_still_not_served` |
| ownership | `_run_of` unchanged | `test_a_contract_cannot_be_read_under_another_project`: 404, and the refusal echoes neither the question nor the run id |

**The one that could have been real, and it is closed by the choke point rather
than by a second scrubber.** A question CAN be a program — *"run this and give me
the total"* with fifty lines pasted under it — and this section now serves that
text twice. `NoSourceRoute` is this codebase's single choke point and it covers
this router because the router is MOUNTED. I added no redactor; I added the
assertion. `test_a_question_that_is_a_program_is_still_stripped` files a run
whose question is `import pandas as pd / for i in range(3): ...`, and neither
string survives to the client. And on the real live-provider run below, the
choke point fired on this route again, unprompted:

```
WARNING labrynn.projects: Stripped generated source from a /api/runs/inspect response before sending it.
```

**Two things I am naming rather than implying I closed.**

1. **`save_run_state` also feeds `GET /api/workflows/{id}/state`**, which serves
   the blob whole for whichever run `store.latest_run` resolves to. My one added
   key therefore also appears there. It is the same contract for the same run to
   the same caller, under the same (absent) authentication — but it is a second
   carrier I did not choose, and it is the reason the contract is served through
   the ownership-checked route rather than left to that one.
2. **The API still has no authentication**, and `_run_of` is the only access
   control there is. Not widened, not improved. A question a user typed is now
   readable by anyone who can reach the API — which was already true of
   `run.objective`, and is the product's standing posture rather than something
   this section introduced.

**One client-side note, in the safe direction.** `lib/api.ts` runs every fetched
string through `cleanDeep`, so a question that READS as code renders as withheld
in the panel. A false positive costs the reader one line; the other direction is
the rule this product does not break.

---

# 6. AGAINST A REAL RUN CARRYING A REAL CONTRACT

Not a fixture. `WORKSPACE_ROOT` repointed at a tmpdir first (`store.db_path()`
follows it), a five-row CSV written into it, and the run started through the
product's own endpoint — `POST /api/workflows/{project}/agent` — then read back
through `GET /api/runs/inspect`.

**The provider, asked AFTER a real call**, because cold it reports mock in every
tree:

```
{"provider": "openrouter", "model": "openai/gpt-oss-120b", "is_mock": false, "reason": "ok"}
```

**The contract the model extracted, served:**

```json
"contract": {
  "question": "how many minutes did the north lamp sound the fog signal during the middle keeper_watch",
  "answerType": "number", "subjects": ["north lamp", "fog signal"],
  "aggregation": "sum", "unit": "minutes", "outputFormat": "value_only",
  "constraints": [{"field": "keeper_watch", "op": "eq", "value": "middle", "kind": "timeframe"}],
  "parsed": true, "notes": []
}
```

**The findings, served:**

```
satisfied  answer_type              a quantity was asked for; the answer carries a figure
satisfied  unit                     the answer states 'minutes'
VIOLATED   output_format            the value alone was asked for; the answer is 17 tokens
satisfied  subject:north lamp       named by the run or the answer
satisfied  subject:fog signal       named by the run or the answer
satisfied  timeframe:keeper_watch   the run touched 'keeper_watch'
unchecked  aggregation              recorded as 'sum'; not decidable from the answer text
```

and the run's answer was **`120.5` — which is the correct one** (north lamp,
middle watch). **So the panel's only violation sits on a CORRECT answer**, and
that is the strongest possible demonstration of the discipline the ask named: a
`VIOLATED` slot here means *the answer is longer than the form the question
asked for*, and the screen says exactly that and nothing more. Had this been
wired to a veto, this round's own proof run would have been refused.

`state keys: ['bindings', 'objective', 'objectiveContract']`, and
`state.objective type: str` — the collision reproduced live, and the contract
surviving beside it.

**Store before and after: 87 runs / 1,304 nodes / 1,775 edges, unchanged**
(measured with the same query at both ends; the two real runs live in the
tmpdir).

---

# 7. GATE 1 AND GATE 2

**Gate 1.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` —
**7 passed.**

**Gate 2 — two domains sharing no vocabulary:**

* a **lighthouse fog-signal register** — `lamp`, `keeper_watch`, `signal_minutes`
* a **llama fleece shearing bench** — `shearer`, `staple_length`, `crimp_count`, `herd`

Neither is any of the twenty-six excluded pairs, neither shares a noun with the
other, and a grep for every noun of both across `app/api/runs.py`,
`app/api/workflows.py`, `frontend/components/inspect/relevance.tsx`,
`frontend/app/inspect/page.tsx` and `frontend/lib/api.ts` returns **nothing**.

**33 tests, every structural claim asserted in both domains**, including both
render-probe claims. The pair that matters is
`test_a_violation_changes_nothing_else_the_reader_is_shown`: both runs are
identical and only the contract differs, so a read path that started to affect
the rest of the inspection dies twice.

**Frontend:** `tsc --noEmit` clean, `eslint` clean on all three changed/added
files, `test_frontend_gate_contract` **green**, and
`test_the_ts_interfaces_mirror_the_live_payload` extended to the five new
interfaces key-for-key against the live response.

**Suites run** (scoped, because a whole-repo count in this tree measures whoever
else is mid-edit):

```
test_the_objective_reaches_a_reader.py .................. 33 passed   (new)
test_a_finished_run_can_be_inspected.py + gate contract .. 49 passed
+ binding / objective / vocabulary / discovery / guarded . 181 passed
-k "run_state or agent_run or workflow or persist or
    inspector or partial" ................................ 179 passed
```

**Code this ran on:** working tree at `8d626da`, and the tree is SHARED —
`app/engines/objective.py` carries another builder's uncommitted edits (+94
lines, and a new `test_the_aggregation_slot_stays_unchecked.py`). Its
`aggregation` detail string changed between my first and second real run, which
is visible in the two payloads. `_DISTINCTIVE_CHARS` was **4** throughout, and
nothing I built copies it.

---

# 8. WHAT A READER STILL CANNOT SEE

1. **The three tiers, on a real run.** `bindings` is `null` on **both** live
   runs. `finish_with_claims` is env-gated OFF at 9,244 — and with
   `LABRYNN_FINISH_WITH_CLAIMS=1` the model still chose plain `finish`. So the
   tier rendering is proven against the real producer
   (`AgentLoop._declared_bindings`) and the real components, and **has never been
   populated by a live declaration.** The panel says so where a reader meets it:
   *"this run bound no claim to a slot, so there is nothing to show the three
   tiers of."* Nobody should quote a validity rate until that changes.
2. **`slotVerified`.** Still nothing computes one. That is the item, not a gap
   in this one.
3. **`aggregation`.** `UNCHECKED`, always, by design — the drift detector
   (item 18) is its consumer and does not exist. The real run above recorded
   `sum` and checked nothing.
4. **The 87 runs already in the corpus.** They carry no contract and they never
   will; the panel reports *"this run recorded no objective check at all"*
   rather than a pass. Nothing is back-filled.
5. **Pipeline runs.** `parse` is called in `AgentLoop.run`, so a deterministic
   pipeline files no contract. The same honest empty state covers it, and no
   reason specific to pipelines is given because none is known.
6. **Anywhere but the inspector.** The chat path (`projects.py:1631`) returns
   `result.to_dict()` with `objective` and `bindings` in it and no client reads
   them; the run LIST drops the state blob by design. One screen, one route.
7. **Item 19.** Unresolved objective slots are not in `partial_report`, for the
   reason in §1: the call site is read-only this round.
8. **A rate.** Nothing here says how often a violated slot means a wrong answer.
   The first real run is evidence in the other direction — one violation, correct
   answer — and one run is a third of this project's noise floor.

---

**THE CODE THIS RAN ON.** Everything above was measured in the working tree
and is committed as `3d435e6`, on top of `9f1ed9b` (another builder's
`objective.py` round, which landed mid-write). The full suite list in §7 was
re-run after that commit, against the merged tree: **89 passed** over
`test_the_objective_reaches_a_reader` + `test_a_finished_run_can_be_inspected` +
`test_frontend_gate_contract` + Gate 1, with the store still reading
**87 runs / 1,304 nodes / 1,775 edges**.

---
---

# ROUND 3 — RELEVANCE REACHES THE CONVERSATION, OR IS REFUSED WITH A NUMBER

AGENT B, HARNESS ARCHITECT, charter RELEVANCE. Start commit **`3a664f3`**.
Files owned: `app/engines/objective.py`, `app/api/projects.py`, tests I create,
this file. Everything else READ.

The half of `FIELD_07`'s FAILURE 1 this seat was sent for: **"does this answer
the question that was asked" has an engine and it never reaches the
conversation.** `objective.check` is served to `/api/runs/inspect` (§1-§8
above, the agent route). `objective.parse` is called from
`agent_loop.py:5735` and nowhere else, so the CHAT route files no contract --
FIELD_05 measured 0 of 291.

## R0. GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY CODE

Committed at this commit, scored at the bottom of this section. Two
measurements were taken BEFORE these questions were written, because the
charter's standing order is MEASURE FIRST and a question written after the
affordability number would be theatre. Those two are stated as measurements
below, not as predictions. The three questions are the ones still open with
those numbers in hand.

**Q1. Does the fix change the verdict on any turn where the restriction WAS
applied?**
The disclosure's whole value is that it is quiet when the measurement did the
work. A fix that starts talking on a correctly-filtered turn is the cry-wolf
failure this module's own comments exist to prevent.
*Prediction: no change -- 0 of the control asks gain a note, in both domains,
and the applied-filter figures stay byte-identical.*

**Q2. How much of the silent case is the suppression, and how much is
`_YEARISH` never matching at all?**
`consumable` suppresses the disclosure only when some column name matches
`_YEARISH`; on every other dataset it is empty and the existing note already
fires. So the suppression's reach is bounded by that predicate's own hit rate.
*Prediction: the suppression is NARROW -- under 10% of real profiled projects
-- and the larger silent population is datasets whose time column `_YEARISH`
cannot see, where the behaviour is already honest. I expect to report a small
number and to REFUSE widening `_YEARISH`, because widening it converts a
disclosed limitation into an applied filter and that is a capability change on
97% of projects, not a relevance fix.*

**Q3. Does the note reach the USER, or only the writer's context?**
In `deliver="chart"` the route appends notes to the reply it returns. In
`deliver="measure"` nothing is filed and the note travels inside
`_measured_block` into the prompt of the model that writes the answer -- which
is advice, and this project has measured six times that advice is not a
mechanism.
*Prediction: measure mode reaches the writer only, the writer does NOT reliably
repeat it, and I will have to state that as a limit rather than fix it -- the
composer is not my file.*

## R1. THE TWO MEASUREMENTS TAKEN BEFORE THE QUESTIONS

**1. A per-turn `objective.parse` IS NOT AFFORDABLE, and the number is wall
clock, not tokens.** Live, serial, one process, isolated store under `%TEMP%`,
real model established by a real call returning `PONG-R3` BEFORE
`describe_active_model()` was read: `{"provider": "openrouter", "model":
"openai/gpt-oss-20b", "is_mock": false}`.

    chat turn today        13.98 s (2 llm calls)   272.92 s (4 llm calls)
    objective.parse alone   8.38 s                  52.09 s

`parse` adds **+8.4 s to a 14.0 s turn (+60%) and 52.1 s on the second ask**.
It costs the ALPHA PREAMBLE nothing -- it is a separate constrained call with
its own stable prefix, priced here at **1,130 tokens** (SYSTEM 193 + wire
schema 937) -- so the 36-token headroom is NOT the binding constraint and
saying it was would be the wrong refusal. The binding constraint is latency on
a route where a blocking call has already taken a turn from 11 s to 90 s.
n=2 and the variance is the provider's; 8.4 s is a LOWER BOUND on the cost and
it is already more than half the fast turn.

**2. The shape checks would CRY WOLF on real chat prose.** Over the 278 agent
chat answers in the live store (`mode=ro`), measured with the engine's own
regexes:

    tokens per answer      p10 7   median 18   p90 80   max 584
    <= 6 tokens, which `output_format: value_only` requires   22 of 278 (7.9%)
    carry any figure at all                                   43 of 278 (15%)
    match `_TABLE_SHAPE`                                       3 of 278 (1%)
    match `_LIST_SHAPE`                                      256 of 278 (92%)

A `value_only` contract would be VIOLATED on 92% of real chat answers and a
`list` contract SATISFIED on 92% -- one slot that always complains and one
that never does. `output_format` is already the largest single source of
violations in the agent corpus (23 of 50, `BUILD_CONTRACT2` §4) and the first
live run to carry it violated it on a CORRECT answer (§6 above). Surfacing
that per chat turn buys a badge that is wrong nine times in ten.

## R2. GATE 2 — TWO FRESH DOMAINS, GREPPED THREE WAYS

**BRICKFIELD** (a brick clamp's firings) and **GLASSPOT** (a glasshouse's
crucible benches). Every identifier grepped `-riw` against `ledgers/`,
`backend/tests/` AND `backend/scripts/` separately BEFORE any fixture existed
-- 0 hits in all three trees for all 22:

    bricks.csv brick_id clamp_yard pug_batch brick_mass_kg fired_on
    Tarrant Pilsdon Hemyock Gault Brickearth
    pots.csv pot_id crucible_bench frit_batch gather_grams blown_on
    Wrenbury Cossington Bredicot Soda Potash

REJECTED as already spent (non-zero in those trees): `saltern` (13),
`ropewalk` (14), `Bexwell` (11), `withy` (11), `hides.csv` (25),
`green_bricks` (41), `glasshouse` (13), `osier` (4), `fulling` (4),
`Marl` (7), `Shalbourne` (4), `cidery` (4), `tanyard` (2), `pan_id` (2),
`Quarrendon` (1). The first two were a whole domain pair, discarded after the
grep and before a line of fixture existed.
