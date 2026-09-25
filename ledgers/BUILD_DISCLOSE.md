# BUILD_DISCLOSE — the fact dies at the verdict boundary

AGENT 2 (harness architect), charter DISCLOSE, 2026-09-25.
Files owned: `app/api/projects.py`, `app/engines/converse.py`,
`app/engines/antihallucination.py`, my own tests, this ledger.
Base HEAD **`671defa`**.

**§G3 is GATE 3 and it is committed BEFORE any code**, per the shared brief.
Everything below the `THE BUILD` rule was written after.

---

## G3.0 — THE THREE QUESTIONS, COMMITTED BEFORE THE CODE

**Q1. Are the two refusals the same BYTES today — or is one of them simply
ABSENT?** The charter's hypothesis says *"I can't verify this" is
indistinguishable from "I can't do this"*. That is a claim about two composed
strings. If the "could not certify" sentence already exists and already differs,
this build is refused with the bytes as the refusal. If it exists and is
identical, the build is a wording change. **If it does not exist at all, the
build is to create the missing half — and the answer must be stated as bytes,
not as a description.**

**Q2. Does anything read the typed channel?** The chat route already returns
`parts: [{kind, text}]` *"so a client can render a refusal as a refusal instead
of parsing it out of a paragraph"*. If no client reads it, adding a part kind
ships an inert channel — the eight-times failure. So: what makes the new fact
reachable, given that the only possible renderer is in `frontend/`, which this
seat does not own?

**Q3. Does the disclosure fire on the 94.8% population, and stay SILENT where
the reader is already told?** The measured blind spot is that 94.8% of runs
resolve no evidence ref and a bare categorical answer produces ZERO claims — so
a disclosure keyed on claims existing would almost never fire. The inverse
failure is equally real and my own previous ledger names it: *"a note that
always fires is noise."* Both have to be measured, on the same corpus.

## G3.1 — Delete both benchmarks from the world. Would a real user file this?

Yes, and the sentence carries no benchmark noun:

> *"It answered my question about my spreadsheet with a number. There was no
> badge, no warning, nothing. Later I found out it had never opened the file —
> the number was invented. It looks exactly the same as the answers it gets
> right."*

The workflow is any product that answers a question about an attached file and
also verifies its own answers. A reader who is shown nothing concludes nothing
was wrong. Silence is the most expensive verdict this product can emit, because
it is the same verdict as success.

## G3.2 — What does this still REFUSE?

* It refuses to **change any verdict.** No `certifiable`, `safe`, `vacuous`,
  `blocking`, `confidence`, `summary` or `ClaimVerdict` moves. The diff to
  `antihallucination.py` must be checkable as zero lines.
* It refuses to **ask the model to classify its own failure.** Headroom is 36
  tokens and a prompt-only fix is forbidden where deterministic logic exists.
* It refuses to **add a fourth carrier.** `parts`, `gate` and `understanding`
  already hold every input; what is missing is a stated precedence and one
  reader of it.
* It refuses to **wire a renderer.** `frontend/` is not this seat's.
* It refuses to **fire on a turn that is already disclosed** (Q3's second half).

## G3.3 — Would this exist if the model were better?

**No.** A better model writes a better answer; whether the harness could check
that answer against a recorded measurement is a property of the HARNESS's
record, not of the answer. The three states this build separates —
the harness never got there / the harness answered and nothing could check it /
the harness answered and a measurement traced — are three facts about what the
run RECORDED. No model has access to them, and asking one to report them is
asking it to certify itself.

## G3.4 — GATE 2: two domains, invented here, grepped before the code

Neither noun set occurs in `ledgers/`, `backend/app/` or `backend/tests/`.
Counts taken at `671defa`, before this file existed:

    blank_id 0 · bitting_code 0 · pin_stack 0 · shear_line_um 0 ·
    ward_clearance_um 0 · keybench 0
    stake_id 0 · permafrost_zone 0 · thaw_depth_cm 0 · frost_heave_mm 0 ·
    augering_minutes 0 · thawsite 0

**REJECTED AS SPENT, having grepped non-zero in `ledgers/`:** `puppet`(14),
`funicular`(7), `saltpan`(7), `locksmith`(8), `borehole`(3), `marionette`(2),
`haul_rope`(2), `string_tension`(1), `probe_id`(1 ledger / 3 app).

**KEYBENCH** — a key-cutting bench register:
`blank_id, bitting_code, pin_stack, shear_line_um, ward_clearance_um`.
**THAWSITE** — a permafrost sounding register:
`stake_id, permafrost_zone, thaw_depth_cm, frost_heave_mm, augering_minutes`.

No word is shared between them, and neither shares one with grain elevator /
dental practice, NEONWORK / PAPERVAT, or any pair in `ledgers/`. The two carry
different shapes: KEYBENCH's measure is sub-unit (micrometres, values under 1),
THAWSITE's is tens-to-hundreds — so a rule that keyed on magnitude fails one.

**The assertions are on what the HARNESS does with the model's report**, never
on model prose: every test stubs `converse.reply` with a fixed string and
asserts on `parts[].kind`, on the composed `reply` bytes, and on `gate`.
A test of the model would be a test of the model.

---

# THE BUILD

## 1 — WHAT THE TWO REFUSALS ARE TODAY, IN BYTES

Measured by driving `POST /api/projects/{id}/chat` through `TestClient` with
`understanding.understand` and `converse.reply` stubbed, at `671defa`, in an
isolated `temp_workspace`. Five terminal states, and these are the composed
bytes of each:

```
A. NOT ATTEMPTED — no model read the turn
   reply   "I couldn't read that turn — my language model didn't answer — so
            I'm not writing anything up until I can.\n\nThat matters here for one
            reason: the analysis method doesn't leave this harness, and I can't
            tell whether you just asked me for it. Rather than guess in the
            direction that hands it over, I'll say nothing and you can send it
            again.\n\nI couldn't reach my language model for this turn
            (connection refused)."
   parts   [refusal, status]
   gate    None
   u       method=unavailable readable=False

B. ANSWERED, NOTHING IN THE WORKSPACE COULD CHECK IT
   reply   "The average is 41.7 across the rows."
   parts   [prose]
   gate    None                      <-- the same null as A
   u       method=model readable=True

C. ANSWERED, GATE RAN, NOTHING CHECKABLE WAS SAID
   reply   "The association is robust."
   parts   [prose]
   gate    safe=True certifiable=False vacuous=True claims_checked=0
           summary="no checkable claims found in this text"

D. ANSWERED, GATE RAN, A CLAIM WAS REFUTED
   reply   "The mean glaze_hours is 87.4 hours."
   parts   [prose]
   gate    safe=False certifiable=False claims_checked=1 blocking_count=1
           verdicts=[numeric '87.4' ungrounded]

E. ANSWERED, GATE RAN, A FIGURE TRACED
   reply   "There are 3 rows and 2 columns in d.csv."
   parts   [prose]
   gate    safe=True certifiable=True claims_checked=2 confidence=1.0
```

**ANSWER TO Q1, AND IT IS NOT THE ANSWER THE CHARTER PREDICTED.** The two
refusals are not the same sentence. **One of them does not exist.**
`grep -rn "could not verify|cannot verify|unable to verify|can't verify" app/`
returns **three hits, none of them a user-facing sentence** — two comments and a
guarantee string in `verification_engine.py:111`. There is no composed byte
anywhere in `app/` that tells a reader the harness measured something and could
not certify it. States **B and C carry no disclosure at all.**

**So the collapse is not two sentences that read alike. It is one sentence and
a silence** — and a silence is indistinguishable from success, which is strictly
worse than being indistinguishable from a refusal.

### 1a. THE SECOND COLLAPSE, AND IT IS IN A FIELD, NOT IN PROSE

`gate: null` is the composed value for **A and B alike**, and the DTO's own
docstring (`projects.py`, the `gate` key) says *"None is never a pass — the UI
must show no badge."* So a client that obeys the contract renders A and B
identically. `null` today carries THREE different facts:

* the turn was never read, so nothing was composed (A);
* an answer was composed and **nothing in this workspace could check it** (B);
* the gate was called and **threw** (`_gate_reply`'s `except` returns `None`).

`_has_measured_evidence(project_id, profile)` — 20 lines above the call site, in
this seat's own file — already distinguishes the second from the third, and its
value was discarded.

### 1b. WHAT THE ONLY RENDERER DOES WITH IT — ANSWER TO Q2, HALF ONE

`frontend/components/workspace/ChatPanel.tsx:928` gates the "not verified" chip
on **`gate && !gate.certifiable && gate.claims_checked > 0`**. So:

    A  gate null           -> no chip
    B  gate null           -> no chip
    C  claims_checked = 0  -> NO CHIP        <-- the 94.8% population
    D  blocking            -> "N unsupported claims - answer withheld"
    E  certifiable         -> green chip

**B and C render exactly like an ordinary answer**, and the charter's own
measurement says B+C is where nearly all traffic lives: 94.8% of runs resolve no
evidence ref, and a bare categorical answer produces zero claims. The badge
logic is correct — `claims_checked: 0` must not wear a "not verified" chip that
implies claims were examined — and the fact still dies, because nothing else
says anything.

### 1c. `parts` IS TYPED AND UNREAD — ANSWER TO Q2, HALF TWO

`frontend/lib/api.ts:1421` declares `parts?: { kind: string; text: string }[]`.
Grepped across `frontend/components`, `frontend/lib` and `frontend/app`:
**zero components read it.** The only `.parts` hits are
`ReproductionPanel.tsx:239` (`claim.parts`, a different object) and
`verdict.ts:98` (a local array).

**So the typed channel exists, is declared, and has no reader.** Adding a fourth
top-level key would be that defect a second time.

**WHAT MAKES THE NEW FACT REACHABLE ANYWAY**, and this is the whole reason the
build takes the shape it does: **a `Part`'s text is concatenated into `reply`**
(`reply = "\n\n".join(p.text for p in parts if p.text.strip())`), and `reply` is
what every client renders, what `store.append_message` persists, and what a
reload reads back. So one `Part` carries **both** halves at once — the typed
shape in `kind`, for the client that will one day read `parts`, and the sentence
in `text`, which is reachable today with no frontend change at all. This is the
same conclusion BUILD_DELIVERY §G3.5 reached by measurement and for the same
reason: *the reachable channel is the sentence.*

## 2 — THE PRECEDENCE, STATED ONCE

Three carriers already hold every input. This build adds none. It states which
one wins:

```
1. `parts`          did this turn compose anything at all?
                    NOTHING COMPOSED beats everything below it.
2. `gate`           where it RAN, it is the authority on whether the answer
                    was certified. `certifiable`, never `safe`.
3. `_has_measured_evidence`  where the gate did NOT run, this says whether it
                    COULD have — nothing recorded to check against, or a gate
                    that threw. It is the fact `gate: null` was throwing away.
4. `understanding`  only refines WHY nothing was composed (turn unread vs.
                    composer returned nothing). It never decides the state.
```

**One reader**, `_conclusion()` in `app/api/projects.py`, and it is the only
place these four are combined.

## 3 — THE DETERMINISTIC RULE

Computed from exactly the four things the charter names — whether a step ran,
whether an observation was produced, whether a claim was raised, whether the
gate reached a verdict — and from nothing else. No model is asked anything.

```
                                              state            sentence
no prose part composed                        NOT_ATTEMPTED    ""   (A already
                                                                     says it)
prose, gate ran, certifiable                  MEASURED         ""   (the green
                                                                     chip says it)
prose, gate ran, claims_checked > 0           UNVERIFIED       ""   (the chip
                                                                     says it)
prose, gate ran, claims_checked == 0          UNVERIFIED       NEW SENTENCE
prose, no gate, no recorded evidence          UNVERIFIED       NEW SENTENCE
prose, no gate, evidence exists (gate threw)  UNVERIFIED       NEW SENTENCE
```

The state is always emitted, as `Part.kind`. The sentence is emitted **only
where the reader is told nothing today** — which is the answer to Q3 in both
directions: it fires on the whole 94.8% population (zero claims, or no evidence
at all), and it is silent on D and E, which already render a chip.


## 4 — WHAT THE TWO REFUSALS LOOK LIKE AFTER

Same probe, same stubs, at `f486a72`. Only the states that were SILENT change;
the two that already render a chip are byte-identical.

```
A. NOT ATTEMPTED  — reply bytes UNCHANGED, and now TYPED
   parts   [refusal, status, {"kind": "not_attempted", "text": ""}]
   gate    None
   The sentence is empty ON PURPOSE. The refusal and status parts already carry
   "I can't do this" in full; a second copy would be the two-carriers defect.
   What was missing was the TYPE.

B. NOTHING RECORDED — the sentence that did not exist
   reply   "The average is 41.7 across the rows.\n\nNothing has been measured in
            this workspace yet, so there was nothing to check this answer
            against. Treat it as unverified rather than as a finding."
   parts   [prose, {"kind": "unverified", "text": "Nothing has been measured…"}]
   gate    None

C. NOTHING CHECKABLE — the 94.8% population, and a DIFFERENT sentence from B
   reply   "The association is robust.\n\nI compared this answer against what
            this workspace has measured and found nothing in it that a
            measurement could settle either way. That is not the same as
            checking it and finding it sound."
   parts   [prose, {"kind": "unverified", "text": "I compared this answer…"}]
   gate    certifiable false, vacuous true, claims_checked 0   (UNMOVED)

D. A CLAIM REFUTED — reply bytes UNCHANGED
   parts   [prose, {"kind": "unverified", "text": ""}]
   `ChatPanel` already renders "N unsupported claims — answer withheld".

E. CERTIFIED — reply bytes UNCHANGED, asserted as an EQUALITY in the suite
   reply   "There are 3 rows and 2 columns in d.csv."
   parts   [prose, {"kind": "measured", "text": ""}]

F. A CHART MEASURED OFF DISK — the fourth `gate: null`, now named
   parts   [status, {"kind": "measured", "text": ""}]
```

**B and C are two sentences, not one**, and the difference is a fact about the
harness's record: in B nothing has ever been measured here, so there was nothing
to check against; in C there IS a record and the answer offered it nothing to
bite on. Only one of those is the user's to fix by attaching data. The gate's own
exception path gets a third:

```
"The check that compares an answer against this workspace's measurements did not
 complete on this one, so it carries no verdict either way."
```

## 5 — THE CODE, AND WHY IT IS A READER AND NOT A CARRIER

Two files changed. `app/engines/converse.py` holds the rule and the three
sentences — it is where `unknown_turn_mode()` already lives, which is the same
shape: a deterministic, hand-written sentence about a harness decision.
`app/api/projects.py` holds the four facts and has the only call site.
`app/engines/antihallucination.py` was **not edited** (§7a).

```python
conclusion(gate, *, composed, checkable, about_the_work) -> (kind, sentence)

  composed        did anything get written this turn.  NOTHING WRITTEN BEATS
                  EVERYTHING BELOW IT — a gate verdict cannot certify a silence,
                  and `test_nothing_composed_beats_every_other_carrier` asserts
                  it with a `certifiable: True` gate beside `composed=False`.
  gate            GateResult.to_dict() where it ran. `certifiable`, never
                  `safe` — the gate's own docstring says why.
  checkable       `_has_measured_evidence(project_id, profile)`. THE FACT
                  `gate: null` WAS THROWING AWAY. It already existed twenty
                  lines below the call site and its value was discarded.
  about_the_work  `not small_talk`. Withholds the SENTENCE, never the state.
```

The state is always emitted as a `Part.kind`; the DTO keeps a conclusion part
even when its text is empty, because every other part IS its text and a
conclusion IS its kind. `reply` still skips empty parts, which is why D and E
are unchanged to the byte.

**WHY THIS IS NOT A FOURTH CARRIER.** `parts`, `gate` and `understanding`
already held every input. What did not exist was a stated precedence and one
reader of it. There is exactly one call site and exactly one implementation of
the rule; nothing re-derives it.

**WHY THE DISCLOSURE IS APPENDED AFTER THE GATE.** A sentence about the absence
of evidence is not a claim about the data. Put through the judge it would have
the gate refuse the harness's own admission that it could not judge — which is
BUILD_CONCLUDE §3a's finding (`sensitivity.report()` blocking on its own
vocabulary) pointed at a refusal instead of at a conclusion.
`test_the_disclosure_is_not_itself_judged_by_the_gate` pins it.

## 6 — THE SYNTHETIC REGRESSION

`tests/test_a_turn_says_whether_it_could_be_verified.py` — **29 passed, 1
xfailed**, twelve of them parametrised over both domains.

Every assertion is on what the HARNESS did with the model's report:
`converse.reply` is stubbed with a fixed string in every route test, so no
assertion can pass or fail on model prose. The domains carry different SHAPES —
KEYBENCH measures in micrometres (values under 1), THAWSITE in centimetres and
minutes (tens to hundreds) — so a rule keyed on the magnitude of a figure
passes one and fails the other.

The controls matter as much as the disclosures:

* `test_a_traced_answer_concludes_measured_and_changes_no_byte` — `reply ==` the
  composed prose, exactly. A certified turn is untouched.
* `test_a_refuted_claim_is_not_disclosed_twice` — the state is typed, the
  sentence withheld, because the chip already says it.
* `test_small_talk_gets_the_state_and_not_the_sentence` — a note that fires on
  every greeting is noise, and noise is how a disclosure gets ignored.
* `test_every_turn_carries_exactly_one_conclusion` — two conclusions would be
  the defect this build exists to close.

**TWO NEEDLE FAULTS OF MINE, FOUND BY EXECUTING THE TESTS AND NOT BY READING
THEM.** Both are the standing "check needles match prose" rule:

1. `assert "measured" not in str(ACTION_SCHEMA)` FAILED — the bare word occurs
   inside `reproduce`'s own tool description (*"the value you measured"*). The
   needle matched the comment, not the vocabulary. Narrowed to the two words
   that exist nowhere else.
2. The frontend xfail **XPASSED on its first run**, which under `strict=True` is
   a failure — `not_attempted` is already an object key in
   `ReproductionPanel.tsx` (a reproduction verdict, a different fact) and
   `unverified` matched `unverifiedTiers` in `api.ts`. The needle is now both
   literals QUOTED in one `.tsx`: 0 files at `671defa`, 1 the moment the patch in
   the marker's reason is applied.

## 7 — WHAT I REFUSED

### 7a. Editing `antihallucination.py`. ZERO-LINE DIFF, and it is asserted.

`git diff 671defa -- backend/app/engines/antihallucination.py` is empty, and
`test_the_gate_engine_is_unchanged_by_this_build` runs that command. **No
`certifiable`, `safe`, `vacuous`, `blocking`, `confidence`, `summary` or
`ClaimVerdict` can have moved, because no code the gate runs was touched.**

It was in my charter and I declined it for a measured reason: every state this
build distinguishes is computable from what the gate ALREADY returns, plus one
fact the route already had and discarded. A verdict change is its own evidence
round — BUILD_CONCLUDE §7b/§7c declined the same file from the other side, and
the double-judge round before it needed 64,982 field comparisons to price one
verdict change.

### 7b. A green badge rendered from `certifiable` alone. STILL OPEN, and not mine.

The ROADMAP's standing item. `ChatPanel.tsx:922` renders the green chip on
`gate.certifiable`, and `Brief.tsx` reads it too. Both are `frontend/`. This
build does not fix it; what it does is make the fact available to whoever does,
in a channel that also reaches today's reader.

### 7c. A fourth top-level DTO key. Refused on a measurement.

`parts` has been typed on the wire since it was added and `frontend/lib/api.ts`
declares it, and **zero components read it**. Adding a `conclusion` key beside it
would be that defect a second time — and BUILD_DELIVERY §G3.5 measured the
identical thing about `formRequested` two rounds ago and refused it for the same
reason. The reachable channel is the sentence.

### 7d. Asking the model which kind of failure it had. Refused on principle.

Headroom is 36 tokens and a prompt-only fix is forbidden where logic will do.
The stronger reason: the model cannot know any of the four facts. Whether a step
ran, whether anything was recorded, whether the gate reached a verdict — these
are properties of the RUN, held only by the harness. A model asked to report
them is being asked to certify itself, which is the circularity the gate exists
to prevent.

### 7e. Narrowing `small_talk` into a real "is this turn about the data" test.

`about_the_work` is `not small_talk` — one flag the route already computes, with
a documented reason for why it is not the intent kinds (they are contaminated by
the presence of a dataset). **The ceiling, named:** a capability question ("what
can you do here?") is not small talk, so it gets the sentence. That is a second
flag at this call site if it proves noisy in the field, not a new rule, and it is
marked `ponytail:` in the source. A deliverable lexicon would be the third
lexicon this repo has deleted on frequency.

## 8 — DID THE THREE QUESTIONS PREDICT THE BUILD?

**Q1 — two identical sentences, or one absent? PREDICTED THE BUILD, AND
CORRECTED THE CHARTER.** The hypothesis was that the two refusals read alike.
They do not: one of them has no bytes at all. That turned the build from a
wording change into writing the missing half, and it makes the defect *worse*
than stated — an absent refusal is indistinguishable from SUCCESS, not from
another refusal. Without this question I would have rewritten a sentence that
was not there.

**Q2 — does anything read the typed channel? PREDICTED THE SHAPE.** It does not,
and that single measurement decided the conclusion had to travel in a `Part` —
whose text joins into `reply` — rather than in a new key. It is also what made
the xfail necessary and what its reason contains.

**Q3 — does it fire on the 94.8% and stay silent where the reader is already
told? PREDICTED THE CONTROLS.** It is the reason `NOTHING_CHECKABLE` exists at
all — state C raises zero claims, so any rule keyed on claims existing would
have missed the dominant population — and the reason four of the twelve
parametrised tests are silence controls rather than disclosure tests.

## 9 — WHAT IS STILL OWED

1. **The renderer.** `frontend/` is not this seat's. The patch is written
   verbatim in the `xfail(strict=True)` marker on
   `test_a_client_reads_the_conclusion_from_parts`, and the xpass is the signal
   to delete the marker.
2. **A green badge from `certifiable` alone** (§7b) — still open, still the
   ROADMAP's item.
3. **The agent-loop side.** `agent_loop`, `partial_report` and `run_ledger` are
   other seats' this round; a run's `stopped_reason` is the same three-way and
   this build does not touch it. If it adopts `converse.CONCLUSION_*` the
   vocabulary is already there; if it spells its own, that is the dominant defect
   class arriving again, and this ledger predicted it.
4. **A capability question gets the sentence** (§7e). Named, not measured.
5. **The sentence is one turn's.** A workspace that has never measured anything
   says so on every substantive turn. Whether that is honesty or wallpaper is a
   frequency question and nothing recorded gives it a rate — chat turns are
   persisted now, but those rows are agents' probe traffic, which is the same
   limit BUILD_DELIVERY §G3.6 named and did not clear.

## 10 — THE RED BASELINE I DERIVED MYSELF, AND WHAT MY BUILD BROKE

**I took no red list from anyone.** Detached worktree at `671defa`, my own
`LABRYNN_STATE_DIR` and `WORKSPACE_ROOT`, over the blast radius chosen
mechanically: every test module whose source mentions `antihallucination`,
`engines.converse`, `api.projects` or the `/chat` route — **99 files**.

```
BEFORE  671defa, detached worktree   4 failed · 2,316 passed · 11 skipped · 1,310 s
```

By name and parametrisation:

    tests/test_a_run_reports_its_own_health.py::
        test_a_count_that_could_not_be_taken_is_not_reported_as_zero
    tests/test_behaviour_evals.py::
        test_each_scenario_still_produces_the_outcome_it_registered[laziness_abandons_half_the_plan]
    tests/test_integration_wiring.py::
        test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
    tests/test_integration_wiring.py::
        test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second

The two `test_integration_wiring` failures are the pair BUILD_HYGIENE §4 and
BUILD_PROVENANCE §5 both attributed to the pre-registered-controls guard in
`agent_loop.py`. **This is a WORKTREE count**, so per the protocol note it means
*4 of the tests a worktree can see*: a detached worktree has no
`frontend/node_modules`, so `test_modes`' node render probes skip there — but
`test_modes` is not in this blast radius at all, so the blind spot does not
apply to this number either way.

### MY FIRST RUN BROKE SIX TESTS, AND THEY WERE RIGHT TO BREAK

```
AFTER, first attempt  f486a72   11 failed · 2,308 passed · 11 skipped · 1 error
```

Six were mine, all the same assertion shape:

    test_chat_composition::test_a_refused_turn_with_nothing_else_asked_is_only_the_refusal
    test_chat_composition::test_a_refused_turn_cannot_ship_code_in_the_other_half
    test_chat_composition::test_with_no_model_the_turn_reports_that_and_invents_nothing
    test_chat_composition::test_a_turn_never_ends_in_silence
    test_refusal_suppresses_delivery::test_a_second_intent_does_not_buy_the_pipeline
    test_refusal_suppresses_delivery::test_an_allocative_refusal_also_suppresses_the_paragraph

    assert [p["kind"] for p in body["parts"]] == ["refusal"]
    E  AssertionError: assert ['refusal', 'not_attempted'] == ['refusal']

**They are the guard against a refusal being softened by something delivered
beside it, and they were written as an exact list.** The right fix is not to
stop emitting the conclusion on a refused turn — a refused turn IS "not
attempted", and that is exactly the fact with no carrier. It is to keep the
exact list over what DELIVERS and assert the stop kind as well, which is
strictly stronger than what they asserted before. `6e247e6`.

### TWO MORE FAILURES WERE MINE TO EXPLAIN AND NONE OF THEM WAS THE CODE

`test_deep::test_two_architectures_scored_on_different_metrics_are_not_ranked`
and `ERROR test_signals_api::test_a_retraction_needs_a_reason —
sqlite3.OperationalError` appeared in the after run only. **Both are a
measurement fault of mine, and it is the one BUILD_DELIVERY already wrote down:**
`config.resolve_state_root()` puts the database at `WORKSPACE_ROOT.parent /
".labrynn"`, so `…/scratchpad/ws-red` and `…/scratchpad/ws-after` SHARE ONE
STORE. I ran the two suites concurrently in that configuration. Re-run alone,
with the workspace one level down, **both files are green (59 passed)** at
`6e247e6`.

### THE MATCHED RESULT

```
AFTER  6e247e6, detached worktree, run alone, workspace nested
       4 failed · 2,316 passed · 11 skipped · 659 s

**THE SAME FOUR NAMES, THE SAME COUNTS, BOTH SIDES.** The two runs cover the
IDENTICAL 99 files — the blast list was computed before this build's own test
file existed, so the comparison is like for like and my suite is counted
separately:

    tests/test_a_turn_says_whether_it_could_be_verified.py   29 passed, 1 xfailed

`python -m app.run_health`: **ok**.
```

