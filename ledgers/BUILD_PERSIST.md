# BUILD_PERSIST — persistence mode and the recovery option search

BUILDER-K1, 2026-09-20. Owner of `backend/app/engines/recovery.py`.
Working tree at `7f9f5f6` on `main`; every number below was executed against
that tree with `backend/.venv/Scripts/python.exe`, read-only, nothing re-run,
no model called (this module needs none — see §7).

Store counts before and after all work, `mode=ro` throughout:
`projects 91 / runs 104 / steps 54 / run_nodes 1741 / run_edges 2347`.

---

## 0. THE CORPUS THAT SET THE CONSTANT NO LONGER EXISTS, AND THAT IS THE FIRST FINDING

`CIRCLING_SHAPES_BEFORE_REFUSAL`'s comment says it was measured "by replaying
the 65 recorded steps of the BLADE corpus", and cites `crofoot` (15 of 21 steps)
and `caschools` (8 of 13).

**There is no 65-step BLADE corpus in this tree.** What exists:

    scripts/blade/blade_*_run.json        5 artifacts, 56 steps
      amtl 7 · boxes 10 · caschools 8 · panda_nuts 25 · reading 6

`crofoot` and `teachingratings` survive only as `workspace/blade-*/…labrynn`
files, which record **evidence items — successful steps — with no `args` and no
error class**, so their failure history is unrecoverable. The store holds two
BLADE projects (`blade-boxes`, `blade-panda_nuts`), not eight. `caschools` has 8
recorded steps here, not 13. The constant was introduced at `035be6d`, which
tracks no BLADE artifact at all — the corpus was untracked state.

So the comment's corpus cannot be re-run. What follows is re-derived on the
corpus that is here, and it is named every time it is quoted.

---

## 1. GATE 3, QUESTION 1 — RE-DERIVING THE BLADE REPLAY

Method: walk every recorded run's steps in order; before each step call the
working tree's own `recovery.assess` with `attempts_from_steps` over the prior
steps; record the verdict. The artifacts spell the field `errorClass` and
`attempts_from_steps` reads `error_class`, so the replay maps it — a replay that
did not would score every step unclassified and refuse nothing.

Corpus: **37 run artifacts, 261 steps** (5 BLADE + 32 `scripts/benchmarks/*_run.json`).

    threshold      REFUSE   destroyed a step that ACTUALLY SUCCEEDED
    2 (shipped)      19                    0
    3                18                    0
    off (99)         11                    0

    the circling branch's UNIQUE contribution at 2:  8 steps
                                             at 3:  7 steps

    refused at 2 but not at 3:  exactly ONE step — dabstep_19 step 5, transform_data
    refused at 3 but not at 2:  none

BLADE alone, 56 steps: 8 refusals at 2 (3 circling + 5 identical-call), 8 at 3
(1 circling + 7 identical-call) — **the same eight steps, refused by a different
branch.**

### What reproduces and what does not

  - **"destroys ZERO successes" REPRODUCES, exactly and everywhere.** 0 of 261,
    at every threshold from 1 to 99, on both corpora. This half of the comment
    is true and is the half that matters.
  - **"refuses 13 doomed tool executions" does not reproduce.** On BLADE the
    circling branch refuses 3 at threshold 2; across all 37 artifacts it
    uniquely refuses 8. 19 is the total refusal count, and 11 of those 19 come
    from the identical-call guard, which is threshold-independent.
  - **"At 3 it refuses nothing" is FALSE on this corpus.** At 3 the circling
    branch still uniquely refuses 7 of its 8. Moving 2→3 buys **one step in
    261**.

### The correction the brief needs, and it points the same way

The brief reasoned: "at 3 it refuses nothing, so raising the threshold does
nothing at 3 and everything at 2; therefore persistence mode has to change the
RESPONSE, not the count." The premise is wrong and **the conclusion survives
for a stronger reason**: the threshold is nearly inert in *both* directions — one
step of 261 separates 2 from 3. Retuning it is not a lever at all, in either
direction. Changing the response is the only thing left.

**The existing default is not over-eager on any corpus that exists**: zero
successes destroyed, 261 steps, two independent corpora. Persistence mode is
for a different regime, not a correction of this one.

### The transient exemption, measured, because the brief asked

`RETRYABLE_TRANSIENT` shapes are excluded from the circling count.
`ExecutionFailed` — what `run_python` reports — maps to it. Across the 37
artifacts, **1 of 19 recorded refusals involved `run_python`** (`field_t1hb`
step 7), and it was refused by the transient-attempt cap (3 identical attempts),
not by the circling guard. Iterating on a failing script is already untouched:
the circling branch has never once fired on `run_python` in this corpus. So the
"blocks futile retries too early" complaint is **already fully exempt for the
script lane** and the residue is the tool lane.

---

## 2. GATE 3, QUESTION 2 — HOW OFTEN A RUN ACTUALLY REFUSES

    37 recorded run artifacts, 261 steps
      steps recorded RefusedAsFutile           19 / 261    7.3%
      runs with >= 1 refusal                    5 /  37   13.5%
      runs stopped with reason `futile_loop`    1 /  37    2.7%   (blade_boxes)

    268 workspace evidence.labrynn triples
      containing a refusal                      0          STRUCTURAL ZERO:
      evidence files record successful items only. Not a rate.

    live store, mode=ro
      tool_call nodes                         399
      errorClass = RefusedAsFutile             57 / 399   14.3%
      projects carrying >= 1 refusal           19
      runs in store                           104

**It is not rare.** 7.3% of recorded steps and 14.3% of stored tool calls. But
the distribution matters more than the rate: of the 19 refusing projects in the
store, **16 are `harness-*` eval sweep runs** on `llama-3.1-8b` and
`gpt-oss-20b`, and in the artifact corpus **18 of 19 refusals sit in 4 runs**
(`dabstep_19` alone holds 8). This is a small-model, one-tool-in-a-loop shape,
not a broad one.

**Only ONE run in 37 was actually STOPPED by it.** So persistence mode does not
rescue a large observed population of killed runs; it changes what a refused
step hands back, which is a capability for the long-run regime the user names
and which the recorded corpus does not contain. Said plainly, as the brief
required: **no recorded run would have finished differently because a run that
refuses today mostly keeps going today.** The one that did stop is `blade_boxes`.

---

## 3. GATE 3, QUESTION 3 — DID THE REFUSING MOMENTS HAVE A COMPUTABLE ALTERNATIVE?

Measured at each of the 19 recorded refusal moments, against the registry and
the workspace as they are:

    with >= 1 adjacent tool declared in the registry        19 / 19   100%
    with >= 1 adjacent tool NOT YET TRIED in that run       17 / 19    89%
    with a file-path variant (path named is NOT on disk)    10 / 19
    with a schema rewrite this module already builds         0 / 19
    with >= 1 file the run itself had produced               8 / 19
    ------------------------------------------------------------------
    WITH AT LEAST ONE COMPUTABLE, UNTRIED OPTION            19 / 19   100%

The "one file and one route" nightmare the brief named did not happen: every
single refusal moment had at least one alternative the harness can name without
a model. The weakest column is the honest one — the derive-expression rewrite
this module already ships fires on **none** of them, because the failing
`transform_data` ops in `dabstep_19` are not date-arithmetic.

The path column is measured with an existence guard. Without it the number is
18/19, and that is wrong: `what_is_actually_there` lists neighbours whenever the
*parent directory* exists and never checks the file, so scoring it bare would
count every call that carries any path.

**So the planner has something to enumerate.** That is what settles the build.

---

## 4. WHICH OF THE SIX ALTERNATIVE KINDS ARE ACTUALLY COMPUTABLE

The rule the brief cites — *a "next alternatives" list the model writes is
advice, and advice has failed every time it has been measured here* — decides
this. Each kind below is either derived from something the harness already
holds, or it is named as not computable and not shipped.

### SHIPPED — four, all harness-computed

1. **ADJACENT TOOLS.** `capabilities.Capability.avoid_when` is audited to
   contain a registered capability id or the word "never"
   (`Capability` field (7), enforced by `tests/test_engine_discovery.py`), and
   `Capability.replay.tool` maps a capability back to the loop tool name the
   model must actually send. **19 of 21 capabilities carry a `replay.tool`; 18
   of those 19 name at least one alternative that itself has a tool name.**
   This is a declared, audited adjacency graph that already exists. Nothing new
   was invented for it and no second table was written.

2. **SCHEMA REWRITES.** Two routes, both already in this module or in the
   registry: `transform_rewrite_note` (the derive-expression rewriter, which
   re-parses against `data_engine`'s own allow-list and fails closed), and the
   capability's own `input_schema` — required properties the call omitted, and
   properties the call sent that the schema does not declare. Both are facts,
   not strategies.

3. **FILE-PATH VARIANTS.** `what_is_actually_there`, already in this module,
   gated on the named path being absent. It lists what is on disk, closest
   spelling first, and prints the exact path to send.

4. **DERIVED-DATA ROUTE.** The files this run itself wrote. The loop records
   `produced` on every step; when the failing call carries a path argument and
   the run has produced files it did not name, those filenames are a fact the
   harness holds. Scoped exactly that narrowly — 8 of 19 moments have one.

### NOT SHIPPED — two, and why

5. **FALLBACK ENGINE. Not separately computable.** There is no registry field
   that names a fallback engine. `avoid_when` is the only declared
   alternative-naming field in the system, and enumerating from it produces
   kind 1. Shipping a "fallback engine" list would be kind 1 under a second
   name — the duplicate-table defect this codebase has paid for at least four
   times. Declined.

6. **ASK-USER. Not an option, a terminal state.** It is what is left when 1–4
   are empty, and the exhaustion ledger is the thing that establishes that.
   Enumerating it as an "option" would make the option set never empty, which
   would make the give-up gate unreachable — the opposite of what the user
   asked for.

**Four real, two named as unavailable.**

---

## 5. THE EXHAUSTION LEDGER — `moonshot.Exhaustion`, REUSED WHOLE

Reused directly. `recovery.exhaustion()` returns a `moonshot.Exhaustion`,
built from `moonshot.DeadEnd`. No second vocabulary:

    the user asked for        moonshot already has
    ------------------------  --------------------------------------------
    attempted tools           DeadEnd(what=<the call>, why=<its error class>)
    skipped tools + reasons   DeadEnd(why=…) — and `informative` already
                              counts a dead end with no `why` separately
    remaining options         Exhaustion.untried
    why none apply            Exhaustion.because, plus `unreadable`

`moonshot.py` imports nothing from `app.engines` at module level, so there is no
cycle. `moonshot.py` is not modified.

**THE ONE PROPERTY NOT REUSED, AND THE REASON.** `Exhaustion.engaged` requires
`informative` — `MIN_DEAD_ENDS = 3` closed avenues each with a stated reason.
That number is a floor on *creative* informativeness, measured for the question
"is this failure record rich enough to reason unconventionally from". Reading it
as the give-up gate would forbid stopping a run that has **no options left and
only two dead ends** — which reinstates exactly the budget burn `Response.REFUSE`
was measured to prevent. So the gate is `untried` being empty, and `unreadable`
being empty:

    exhausted(ex)  ==  not ex.untried and not ex.unreadable

`untried` vetoes first and alone in moonshot's own `engaged` for the same
reason, so this uses the field in the sense its own docstring gives it.

---

## 6. WHAT PERSISTENCE MODE IS, AND WHAT IT IS NOT

  - **The refusal of the failed shape is KEPT IN BOTH MODES.** `Response.REFUSE`
    is still returned, the step is still not spent. A doomed retry is still a
    loop.
  - **What changes is what accompanies it**: in `persistence_mode`, the
    `Recovery` carries an enumerated, harness-computed option set and the note
    names the exact next calls.
  - **Stopping requires the option set to be empty**, itemised. The stop itself
    lives in `agent_loop.py:6536` and is not mine — the wiring is written out
    verbatim in §9.
  - **Nothing about the default mode moves.** Proof in §8.

### Gate 3's own three questions

1. *Delete both benchmarks from the world — would a real user file this?* Yes.
   An analyst leaves Labrynn on a hard question for an afternoon. One tool
   cannot answer it; the harness proves that in two steps and then stops the
   run, at 2.7% of runs today. The user comes back to a partial report naming a
   dead end rather than to a run that tried the other three routes the registry
   already declares. Named workflow, no benchmark noun in it.
2. *What does this still REFUSE?* The same thing it refused before: **that tool
   with that argument shape, byte for byte and shape for shape.** In persistence
   mode a third shape of a tool that has failed two distinct ways is still NOT
   RUN. And a new refusal appears that did not exist before: **a run may not be
   given up while the harness can name an option it never tried** — the
   exhaustion ledger refuses the stop.
3. *Would this exist if the model were better?* No. A better model would pick
   the adjacent tool itself. The harness enumerating it is a harness fact; the
   *give-up gate* is not — it is a contract about when a run is allowed to end,
   which no model quality removes.

---

## 7. NO MODEL, AND THAT IS DELIBERATE

`recovery.py` makes no LLM call, before or after this change, and neither does
anything it imports at module level (`capabilities`, `moonshot`, `data_engine`'s
two operator tables). So the `backend/.env` trap — gitignored, read relative to
process cwd, `get_llm()` returning a MOCK silently in a worktree — cannot reach
any measurement here. No call was made and no `describe_active_model()` was
read, because there was nothing to read it for.

---

---

## 8. THE DEFAULT MODE IS BYTE-IDENTICAL, PROVED BY EXECUTION

`assess` is now a four-line wrapper; `_assess` is the old body, unedited. With
the flag absent or False the wrapper returns `_assess`'s value untouched.

Proof, both modules in ONE process, the baseline loaded **by path** from the
committed `7f9f5f6:backend/app/engines/recovery.py` and asserted not to carry
`next_options`:

    steps replayed through BOTH modules:        261   (37 run artifacts)
    refusals under the baseline:                 19
    differences in (response, note, identical, similar, kind, blockedSteps):  0
    differences in the filed `to_dict()`:        0
    ---------------------------------------------------------------------
    BYTE-IDENTICAL

`Recovery.options` defaults to `()` and `to_dict()` **omits the key when it is
empty**, so the record a default run writes is unchanged too — a dict that grew
`"options": []` on all 261 steps would be a change to what a benchmark run
files, which is precisely what "keep this for bounded benchmark runs" forbids.

Suites run (the full suite is 3+ hours; these are the affected ones and this is
said rather than implied):

    tests/test_recovery.py                              )
    tests/test_the_recovery_map_hands_over_the_fact.py  )
    tests/test_a_recovered_artifact_reaches_the_user.py )  122 passed
    tests/test_the_preamble_did_not_move.py             )
    tests/test_no_benchmark_vocabulary_reaches_the_model.py (GATE 1)  )
    tests/test_persistence_mode.py  (new, 32 tests)     )

    tests/test_engine_discovery.py + tests/test_moonshot.py
      + tests/test_prompt_compression.py                66 passed, 1 failed

The one red is `test_prompt_compression::test_every_schema_property_survives_
compression`, which is a **pre-existing red by identity** named in the brief.
It fails on `KeyError: 'type'` inside the compression schema walk, nothing in
this module's call graph.

---

## 9. THE PREAMBLE, AND THE OBSERVATION COST ON A LONG RUN

### Preamble: zero, and it is structural

    tests/test_the_preamble_did_not_move.py   2 passed
    ALPHA_PREAMBLE_TOKENS == agent_loop.preamble_tokens(alpha_reachable) == 9,244
    ALPHA_RUN_CEILING 9,280 — headroom still 36

Nothing here declares a tool, adds a schema property or writes preamble text,
and `tests/test_persistence_mode.py::test_persistence_mode_declares_no_tool_
and_no_schema_property` pins the premise by walking this module's imports:
`recovery.py` does not reach `agent_loop`, so it cannot be seen by
`preamble_tokens` at all. The equality assertion above is through the real
`test_prompt_compression.alpha_reachable` fixture, not a stand-in.

### Observation: real, bounded, and paid only on a refused step

`agent_loop.observation_cap(32_000)` returns **7,040 CHARACTERS**, which is
~1,760 tokens. (Recorded here because `BUILD_VALIDITY`/the roadmap call it
"7,040 tokens"; the conclusions there are unaffected — 32,418 B still exceeds a
7,040-byte cap — but the unit label is wrong and the next builder should not
inherit it.)

Measured on every run in the corpus that refuses, longest first:

    run                    steps  refusals  added bytes  worst step  % of 7,040
    dabstep_19                14         8         5062         704      10.00%
    blade_panda_nuts          25         6         2352         392       5.57%
    dabstep_13                10         2         1218         609       8.65%
    blade_boxes               10         2          792         396       5.62%
    field_t1hb                15         1          540         540       7.67%
    -------------------------------------------------------------------------
    whole 37-run corpus                            9964 bytes added in total

**The worst single observation grows by 704 bytes — 176 tokens, 10.0% of the
32k-window cap and 2.4% of the 131k one.** It is paid on refused steps only, in
persistence mode only, and `MAX_OPTIONS_IN_NOTE = 4` and `MAX_OPTION_CHARS =
320` are what hold it there: `dabstep_19` is the long run and the growth per
step does not grow with the run, because the note truncates while the ledger
does not.

**On a work-for-hours run this is the trade being made**: 176 tokens of
displaced observation on a step that was NOT GOING TO EXECUTE ANYWAY, against a
run that would otherwise stop. If that trade is ever unacceptable, the knob is
`MAX_OPTIONS_IN_NOTE`, not the option set, which must stay complete for the
give-up gate.

---

## 10. THE WIRING, VERBATIM. NOT APPLIED — `agent_loop.py` IS BUILDER-J2's.

Three edits. Quoted by anchor text rather than line number because J2 is in the
file; the line numbers are those at `7f9f5f6`.

### (a) The flag. `AgentLoop.__init__`, beside `save_pipeline` (~line 5057)

```python
        # DEFAULT OFF, AND THAT IS THE WHOLE CONTRACT WITH THE BENCHMARK LANE.
        # `recovery.assess` refuses a tool after two distinct non-transient
        # shapes of it have failed, and replaying the 261 recorded steps of
        # this tree's 37 run artifacts says that destroys ZERO successes. It is
        # right for a bounded run. It is wrong for a run left working for
        # hours, where the refusal of one route should hand over the others
        # rather than end the search. True does NOT un-refuse anything: the
        # failed shape stays refused in both modes, and what changes is that
        # the refusal arrives with `recovery.next_options` and that the
        # futile-loop stop below has to clear `recovery.exhausted` first.
        persistence_mode: bool = False,
```

and, in the body of `__init__` beside the other flag assignments:

```python
        self.persistence_mode = bool(persistence_mode)
```

### (b) The option search. `agent_loop.py:6017`

```python
            recovery = _recovery.assess(
                tool, action, _recovery.attempts_from_steps(recovery_steps))
```

becomes

```python
            recovery = _recovery.assess(
                tool, action, _recovery.attempts_from_steps(recovery_steps),
                persistence_mode=self.persistence_mode,
                # The RAW steps, not the attempts: `attempts_from_steps` keeps
                # failures only, and the derived-data route reads `produced`
                # off the steps that SUCCEEDED.
                steps=recovery_steps,
                # Paths in an action are workspace-relative, and the path
                # route checks the file on disk. Resolved here because this
                # module owns the project root and `recovery` must not import
                # the loop that imports it.
                root=str(wt.project_root(self.project_id, create=False)))
```

### (c) The stop. `agent_loop.py:6527`

```python
                if len(futile_same_tool) >= 2:
                    detail = (
                        f"{tool} was refused as futile {len(futile_same_tool)} times after "
                        "the harness had already shown why that route could not work. "
                        "The run was stopped before spending the remaining steps on the "
                        "same dead end."
                    )
```

becomes

```python
                # THE STOP IS THE THING "work for hours" ACTUALLY HITS.
                # `recovery.assess` refuses a STEP; this ends the RUN, and on
                # the recorded corpus it is the only place a refusal was ever
                # fatal (1 of 37 runs, `blade_boxes`). In persistence mode a
                # run may not be given up while the harness can still name a
                # route it never tried -- that is the exhaustion ledger, and it
                # is `moonshot.Exhaustion`, reused rather than restated.
                _ledger = _recovery.exhaustion(
                    tool, action, _recovery.attempts_from_steps(result.steps),
                    steps=result.steps,
                    root=str(wt.project_root(self.project_id, create=False)))
                if len(futile_same_tool) >= 2 and (
                        not self.persistence_mode or _recovery.exhausted(_ledger)):
                    detail = (
                        f"{tool} was refused as futile {len(futile_same_tool)} times after "
                        "the harness had already shown why that route could not work. "
                        "The run was stopped before spending the remaining steps on the "
                        "same dead end."
                    )
                    if self.persistence_mode:
                        # ITEMISED, NEVER A BARE "nothing left". `moonshot`'s
                        # own argument: "not yet" is useless where "there are
                        # two pre-registered steps you never ran" is a next
                        # move. Same for a stop -- a reader has to be able to
                        # tell an exhausted search from an unlucky one.
                        detail = (
                            f"{detail}\nEXHAUSTION LEDGER — {_ledger.because}\n"
                            + "\n".join(f"  tried: {d.what} — {d.why}"
                                        for d in _ledger.dead_ends[:8])
                        )
```

**Note for whoever lands (c):** the `futile_same_tool` selector matches on the
string `"DIFFERENT ways this run"` inside a recorded observation. Persistence
mode APPENDS to that note and never rewrites it, so the selector keeps matching
and this gate is the only thing that changes the stop. That coupling is
pre-existing and was deliberately not disturbed.

**Nothing else is owed.** No schema property, no tool declaration, no store
column, no API field. A caller that never passes `persistence_mode=True` runs
the code that was there this morning.

---

## 11. WHAT AN EXHAUSTION LEDGER STILL CANNOT PROVE WAS EXHAUSTED

The honest half, and it is longer than the capability.

1. **It proves the DECLARED options were tried, not that the question was
   answerable another way.** Every entry comes from `avoid_when`, a schema, a
   directory listing or a `produced` field. A route nobody declared is
   invisible, and the ledger will call that exhaustion.

2. **`avoid_when` is one sentence per capability, written by whoever registered
   it.** The audit enforces that it NAMES a registered id; nothing enforces
   that it names the RIGHT one, or all of them. `web_search` names none at all
   — 1 of 21 — and for that tool the adjacency route is empty by construction,
   not by exhaustion. The ledger cannot tell those two apart.

3. **A tool that already failed is skipped as spent, and it may have failed for
   a reason that has since gone away** — a file that has since been written, a
   network that has come back. The skip is keyed on the error class, not on
   whether the world changed. This is deliberate (offering it back is how the
   option search becomes the loop) and it is a real blind spot.

4. **Nothing here re-reads the workspace between steps except the path route.**
   The derived-data route reads `produced` as the run recorded it; a file
   written by something outside the run is not seen.

5. **"Empty" is not "impossible".** An empty option set means the harness has
   nothing more to NAME. The correct next move then is to ask the user, and
   §4 kind 6 is exactly that — but the ledger cannot distinguish "this question
   has no answer" from "this harness has no route to it", and it does not
   claim to.

6. **The option set is not ranked by likelihood and deliberately is not.**
   Ranking would need a judgement about which route answers the question, which
   is the model's job; ordering here is by kind, fixed, so the same failure
   always produces the same list. Determinism was worth more than order.

7. **No recorded run proves this helps.** §2's answer stands: 1 of 37 runs was
   ever stopped by a refusal, and LOOP.md's own noise floor is three tasks. The
   claim made here is that the option set is computable and correct at 19 of 19
   recorded refusal moments — **not** that any run would have scored better.

