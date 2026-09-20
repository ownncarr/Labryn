# BUILD_COMPILER — Wave 4 Track C, the prompt compiler

BUILDER-X4. Code measured: **`6b0da8f`** (`main`), in a detached worktree at
`scratchpad/wt-x4`, with `app/engines/prompt_compiler.py` and
`tests/test_the_prompt_is_compiled_not_written.py` copied in. Three other
builders were editing the shared tree throughout; nothing here was measured
against their uncommitted work.

**NO MEASUREMENT IN THIS LEDGER INVOLVED A COMPLETION.** Prompt assembly does
not call a model: the recorder returns `CompletionResult(ok=False)` before any
provider is reached, and `preamble_tokens` / `compressed_rules` /
`compressed_action_schema` / `estimate_tokens` are pure text. So the missing
`.env` in a worktree — which voids anything a model answered — cannot fake a
number here. `describe_active_model()` is not quoted because nothing in this
ledger depends on whether a model was live.

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?** Yes, and the filing is already in the ledgers as a number rather than a
complaint: at `f381078` the same harness got **4%** of tasks right on
`llama-3.1-8b` and **58%** on `gpt-oss-120b` — a 13.0-task spread against a
±2.2-task noise band. A user running Labrynn against a local model they can
afford, or against whatever their employer's gateway offers, gets the 4% column.
The bug they file is *"this works for you and not for me and neither of us can
say which part of the prompt is the reason"*, and the reason it cannot be said
today is that the prompt has no seams: it is one function that appends strings.

**2. What does this still REFUSE?** Three things, and each one is a refusal this
track was specifically invited to relax:
  * It refuses to **narrow the offered tool set** for any profile.
    `max_tools_per_turn` is `unmeasured(...)` on every profile including the
    three measured ones, and `test_the_compiler_never_narrows_the_offered_set`
    asserts the emitted wire schema equals `compressed_action_schema(reachable)`
    for every profile. The measured reason: the router, the nearest thing this
    codebase has to that constraint, is right 42.9% of the time and would have
    overruled the run on 57.1% of the turns it fired.
  * It refuses to **ship a placement policy as if it were known**.
    `AS_SPECIFIED` exists, is named, is off by default and is labelled
    UNMEASURED in `PLACEMENTS`.
  * It refuses to **set a profile field without a source**. `ModelProfile.__post_init__`
    rejects a bare value; `unmeasured()` carries a reason string where a number
    would go, so an unmeasured field cannot be misread as a finding.

**3. Would this exist if the model were better?** No — it would exist *more*.
A stronger model makes the prompt's shape matter less, not more; the compiler
exists because model capability VARIES and the harness currently has one prompt
shape for all of them. It is harness, not a prompt wearing a function's clothes:
nothing it emits is advice to the model, and the default profile emits exactly
what shipped yesterday.

---

## 1. THE CENSUS — what already assembles the prompt

Read off `_next_action` at `6b0da8f:app/engines/agent_loop.py:10306`. **Thirteen
volatile block sites and one stable one.** Every row says whether the compiler
ABSORBED it (took ownership of the template) or CALLS it (takes the rendered
text from the owner).

| # | block site | owner today | compiler |
|---|---|---|---|
| S | `compressed_rules(reachable)` → `PromptPlan.stable` | `agent_loop:3286` | **CALLS** — and reads the CAT_SYSTEM/CAT_TOOLS split off the `Section` labels it already sets, rather than re-deriving it |
| 1 | `OBJECTIVE: …` | inline, no owner | **ABSORBS** |
| 2 | `DATASET: …` | inline, no owner | **ABSORBS** |
| 3 | workspace state | `workspace_state.build` | CALLS |
| 4 | handoff | `handoff.build` | CALLS |
| 5 | `PLAN (pre-registered…)` | inline, no owner | **ABSORBS** (template); calls `plan_progress()` for the body |
| 6 | `PRE-REGISTERED AND NOT YET TESTED:` | inline, no owner | **ABSORBS** |
| 7 | recall | `recall.recall(...).render()` | CALLS |
| 8 | `FILES:` + reading ledger + attempt ledger | the join is inline; the three parts have owners | **ABSORBS the join**, CALLS the three parts |
| 9 | citable facts | `_citable_facts` | CALLS |
| 10 | affordances | `affordances.build` | CALLS |
| 11 | multiplicity standing | `_multiplicity_standing` | CALLS |
| 12 | `HISTORY…:` header + join | inline; turns come from `history_window` + `demote_finished_reads` | **ABSORBS the header**, CALLS the windowing |
| 13 | `Emit the next single action as JSON.` | inline, no owner | **ABSORBS** |
| W | wire schema | `compressed_action_schema` | CALLS |

**Six templates had no owner at all.** That is the finding in the census: the
things a compiler most obviously should own were the six written inline in the
middle of a 400-line function, and everything that already had an owner was
already fine. "Promote before you add" resolves here to *absorb the orphans,
call the rest* — and the ratio is 6 absorbed, 8 called.

**Two mechanisms are absorbed by POSITION rather than by code.**
`reachable_tools` and the grounding gate decide the set before the compiler is
called, and `demote_finished_reads` / `history_window` decide the turn set before
it is called. The compiler consumes both results and overrules neither. It takes
`reachable` as the post-gate set (`_reachable_this_turn`), not the candidate set,
because the prompt and the wire schema are both built from the narrowed one.

---

## 2. THE ACCEPTANCE GATE — byte-identical reproduction, PROVED

`tests/test_the_prompt_is_compiled_not_written.py`, 17 tests, **all green** at
`6b0da8f`.

**How it is driven.** The real `AgentLoop._next_action` runs. Every engine it
calls is WRAPPED, not replaced — the wrapper calls the real function, records the
return, hands the real answer straight back — so the compiler is fed the exact
values the loop itself used on that turn. Nothing is recomputed, which is what
makes a pass mean *"given the same pieces, the same bytes"* rather than *"both
halves arrived at something similar"*. A stub LLM captures the `PromptPlan` and
the schema at the `self.llm.complete(...)` call site.

**What is compared:** `PromptPlan.parts()` element by element (zone, label,
text), then `stable_text()`, `volatile_text()`, `full_text()`,
`stable_fingerprint()`, and `json.dumps(schema, sort_keys=True)`.

**Five turn shapes, chosen because they change WHICH blocks exist:** turn 1 of an
empty workspace · a turn with a dataset and history · a handing-off turn (the
only place a block is suppressed by *another* block) · a turn with untested
pre-registrations · and **a covering turn with every one of the thirteen sites
switched on at once**.

The covering turn is the one that matters and it was added because the others
were not enough: an empty workspace has no state block, no citable facts, no
reading ledger and no attempt ledger, so six sites went untested and a compiler
could have got all six wrong and still passed.

### The gate BITES — 15 mutations, 15 caught

Not asserted, run. Each mutation was applied to the compiler alone, the suite
re-run, the file restored (`scratchpad/mutate.py`).

```
CAUGHT  plan footer: one extra full stop
CAUGHT  plan header: three words removed
CAUGHT  "falsified if:" -> "falsified when:"
CAUGHT  "OBJECTIVE:" -> "Objective:"
CAUGHT  "DATASET:"   -> "Dataset:"
CAUGHT  FILES separator "\n" -> "\n\n"
CAUGHT  attempt-ledger join "\n\n" -> "\n"
CAUGHT  "HISTORY{older}:" -> "HISTORY {older}:"
CAUGHT  history join "\n\n" -> "\n"
CAUGHT  closing instruction reworded
CAUGHT  block order: citable moved ahead of recall
CAUGHT  category label CAT_HISTORY -> CAT_STATE on one block
CAUGHT  suppression removed: plan survives a handoff
CAUGHT  stable zone -> volatile (the Track B boundary)
CAUGHT  the standing block silently dropped
-----------------------------------------------------------
15 / 15
```

**One of those fifteen was MISSED on the first run and that is the honest part
of this section.** "Plan survives a handoff" passed, because no driven turn had
both a plan installed and a handoff firing — the suppression branch was half
covered. The handing-off test now installs a plan and asserts both suppressed
blocks are armed *and* absent from the captured prompt. A mutation battery that
only confirms what you already believe is a formality; this one found a hole.

### It is permanent, not a one-off

Until the wiring lands, the block arrangement genuinely exists in two places —
which is the defect this track exists to prevent, temporarily and knowingly. The
suite is the mechanical guard: add a block to `_next_action` and it fails on the
next run. That is the only acceptable form of the two-place state.

---

## 3. BLOCK TYPES — the seven, mapped

`Block(kind, category, text, anchor, zone, recover_with)`. `kind` is what a
profile policy orders; `category` stays `CAT_*` so `ContextUsage` keeps working
with no second enumeration of what a prompt contains.

| kind | sites | absorbed / called |
|---|---|---|
| `ObjectiveBlock` | OBJECTIVE, DATASET | absorbed |
| `ToolContractBlock` | the TOOLS half of `compressed_rules`, affordances | called |
| `EvidenceSummaryBlock` | workspace state, handoff, recall, FILES, citable, history | join absorbed, parts called |
| `OpenObligationBlock` | plan, pre-registered | absorbed |
| `RecoveryFactBlock` | *(nothing, today — see §7)* | — |
| `OutputSchemaBlock` | closing instruction, wire schema | instruction absorbed, schema called |
| `SafetyBoundaryBlock` | the SYSTEM half of `compressed_rules`, multiplicity standing | called |

---

## 4. THE PROFILES — every field with its measurement, or marked UNMEASURED

`ModelProfile` refuses a bare value. Numbers are from `BUILD_EVAL.md`'s table
(3 models × 8 tasks × 3 attempts, 72 runs, at `f381078`) and `BUILD_READPATH.md`'s
by-model repeat table. **Noise band ±2.2 tasks**, exported as
`NOISE_BAND_TASKS` beside the profiles rather than left somewhere else, because a
profile read without it invites exactly the over-reading these ledgers keep
retracting.

| field | 8b | 20b | 120b | source |
|---|---|---|---|---|
| `tool_call_reliability` | 0.683 | 0.708 | 0.864 | BUILD_EVAL `valid/(valid+invalid)` |
| `json_reliability` | 1.0 | 1.0 | 1.0 | BUILD_EVAL `schemaF` = 0% for all three |
| `reasoning_depth` | 0.042 | 0.29 | 0.583 | BUILD_EVAL `corr` |
| `repeat_execution_rate` | 0.397 | 0.016 | 0.000 | BUILD_READPATH by-model table |
| `cost_per_run_usd` | 0.0123 | 0.0027 | 0.0076 | BUILD_EVAL `usd/run` |
| `latency` | — | — | — | **UNMEASURED**: BUILD_EVAL reports sweep wall time (86 min at parallelism 4), never per-model latency. Dividing it would be inventing a number. |
| `prompt_style` | — | — | — | **UNMEASURED**: no experiment in this project has varied prompt style |
| `needs_examples` | — | — | — | **UNMEASURED**: no few-shot arm has been run |
| `max_tools_per_turn` | — | — | — | **REFUSED**, not merely unmeasured: BUILD_ROUTER 42.9% / 57.1% |

`context_window` is deliberately NOT a profile field. `llm.detect_window` already
reads it from the provider catalogue at runtime, and a constant here would go
stale the first time a provider raises a limit.

**`json_reliability` has zero spread and is in the schema anyway**, labelled with
that fact, so the next builder does not spend a sweep re-measuring it hoping
otherwise. It is the one field the roadmap asked for that measurement says
discriminates nothing.

**`DEFAULT_PROFILE` is every field UNMEASURED** and is what the byte-identity
gate is proved against. `profile_for()` matches exactly and never by prefix: a
prefix match would hand `llama-3.1-70b` the 8B model's 4%-correct numbers, and a
profile that is wrong is worse than one that says it does not know.

**End-to-end exercise of a profile is NOT claimed.** Only `OPENROUTER_API_KEY` is
configured, nothing here made a completion, and the instrument that could tell
whether a profile helped needs ~400 runs per task to see +10pp. What is shipped
is the mechanism and the seeded numbers; what a profile *does* to correctness is
unmeasured and is labelled unmeasured.

---

## 5. PREAMBLE COST, MEASURED BOTH SIDES, AT EVERY WINDOW

`scratchpad/measure_budget.py`, worktree at `6b0da8f`. Loop side is
`agent_loop.preamble_tokens`; compiler side is
`window_budget().system_reserve + .schema_reserve`.

```
reachable set                      n    loop  compiler  delta
empty workspace                    5    7837      7837      0
alpha (dataset + affordances)     16    9044      9044      0
every tool reachable              31   11251     11251      0
```

**Delta 0 at every set**, and the rendered rule text is asserted equal
character-for-character, not just equal in token count. The compiler cannot raise
the preamble because it does not build one: it calls `compressed_rules` and
`compressed_action_schema` unchanged.

**TWO CORRECTIONS TO NUMBERS THIS TRACK WAS HANDED.** Both are in the direction
of more headroom, and both are cited from this tree rather than from a ledger:

* The alpha preamble is **9,044**, not the 9,244 in ROADMAP and BUILD_BUDGET.
  Headroom under `ALPHA_RUN_CEILING` (9,280) is therefore **236 tokens, not 36**.
  BUILDER-X1 independently measured 9,044 in both trees today. The 9,244 figure
  has moved and every restatement of "36 tokens of headroom" is now stale.
* `preamble_tokens` measures the **wire** form of the schema via
  `client._prepare_schema`. Measuring the raw dict — which is the obvious thing
  to do and what this compiler's budget did first — reports **128 tokens light at
  every reachability set**. That 128 was found because the two sides disagreed,
  which is the point of measuring both sides.

### The window budget, every slice, every window

Each slice is computed by calling the code that already owns it:
`DEFAULT_OUTPUT_RESERVE` · `_prepare_schema` + `estimate_tokens` ·
`compressed_rules` · `compaction_buffer` · `observation_cap`. **No second
reservation scheme.** `system + schema` sums back to `preamble_tokens` exactly,
asserted at every window × every set.

```
-- alpha (16 tools reachable)
   window   output   schema   system  compact    recov  obs_cap evidence
     8000     2000     3888     5156     2000        0     6000        0
    32000     2000     3888     5156     2000        0     7040    18956
   131000     2000     3888     5156     3930        0    28820   116026
   200000     2000     3888     5156     6000        0    40000   182956
  1000000     2000     3888     5156    30000        0    40000   958956
```

**`recovery_reserve` is 0 and that is a report, not an oversight.** Nothing in
this harness reserves room for recovery or failure notes today — reroute notices
and the attempt ledger are paid out of the evidence remainder like any other
block. Naming it as zero is the honest answer; inventing a reserve would be the
second scheme this track was told not to build.

### THE FINDING THAT CAME OUT OF MEASURING AT EVERY WINDOW

**At an 8,000-token window the evidence remainder is 0 for EVERY reachability
set, including the smallest.** Output reserve + wire schema + rules + compaction
buffer = **11,837** tokens with only the five always-reachable tools, **13,044**
on the alpha set and **15,251** with every tool reachable — the fixed overhead
exceeds the entire 8,000-token window before one byte of research is added. An 8k
model cannot run this harness at all, and the smallest possible configuration
misses by 3,837 tokens rather than by a little.

That is the user's own rule arriving from the other end: *"context window size
controls capacity, but attention policy controls quality"* — and below ~12k there
is no capacity for a policy to govern. It is pinned as
`test_an_8k_window_has_no_room_left_for_evidence_at_all`, which fails if someone
shrinks the preamble enough to make 8k viable. That is the right direction for a
test to break in.

---

## 6. THE STABLE BOUNDARY — for Track B, reported, not negotiated

**STABLE is `PromptPlan.stable`, and `PromptPlan.stable` is exactly
`compressed_rules(reachable)` — nothing else.** Asserted, not described, by
`test_the_stable_prefix_is_exactly_compressed_rules`, which compares the
compiler's stable list to a fresh `compressed_rules(reachable)` call and also
asserts `PromptPlan.warnings()` is empty (no timestamp, uuid or run id has leaked
into the cacheable prefix). The "stable zone → volatile" mutation is caught by 7
tests, so this boundary cannot move quietly.

Every per-turn fact is volatile, including the objective. **The compiler does not
move anything into STABLE and does not propose to.** X3's measurement — 2 distinct
prefixes per run over 142 turns of 13 replayed runs, invariant from turn 2 — is
the evidence that this boundary is already the right one, and it needs no help
from a profile.

**The one thing Track B must not read off the prompt text.** The wire schema is
44% of the invariant prefix (3,888 tokens) and is **not in `PromptPlan.stable` at
all** — the client attaches it as a native structured-output field. A cache that
keys on `stable_text()` is keying on 56% of what it is caching. This compiler's
budget keeps `schema_reserve` as its own named slice for exactly that reason, and
its 3,888 agrees with X3's figure to the token on the alpha set. (Our *rules*
figures differ — 5,156 here vs X3's 5,038 — because the reachable sets differ;
X3's is from replayed runs, this one from the synthetic alpha set. Neither
contradicts the other and neither should be quoted as the other.)

**`AS_SPECIFIED` does not touch the boundary.** It is a stable partition of the
VOLATILE list only. Measured: identical token count at every window, identical
multiset of blocks, closing instruction still last — and it does move something,
which is asserted too, or the equality would prove nothing.

---

## 7. WHAT CANNOT BE COMPILED FROM TYPED STATE

Six, in descending order of how much they would cost to fix.

1. **Recovery facts are fused into an evidence block.** The attempt ledger is
   concatenated into the FILES `Section` with the tree and the reading ledger. So
   `RecoveryFactBlock` maps to nothing today, and no placement policy can put
   recovery facts "near the end" without splitting that Section — which is a byte
   change and therefore outside Phase 1. The block kind on that site is
   `EvidenceSummaryBlock`, honestly, rather than a label claiming a separation
   the bytes do not have. **This is the single change that would unlock the
   addendum's placement request, and it belongs to whoever owns `_next_action`.**
2. **`ObjectiveBlock` is a string.** BUILDER-X1's objective contract did not exist
   when this was built (`app/engines/objective.py` was untracked in the shared
   tree and absent from `6b0da8f`). `PromptState.objective` is therefore typed as
   `str` against the minimal interface `_next_action` already uses, and the
   compiler invents **no** second notion of an objective — no slots, no
   answer-target, no drift field. When X1's contract lands, `ObjectiveBlock`
   renders from it and this note is deleted. Until then the block is honestly
   thin.
3. **Verbosity cannot be varied for the eight called blocks.** `affordances.build`,
   `workspace_state.build` and `recall.recall` each take `llm=` and reduce
   themselves against their own share of the window. A profile asking for
   "terser affordances" would need a second reduction ladder beside the one that
   module already has — the exact duplication this track exists to prevent. So
   verbosity today means *include or omit*, and omission goes in the manifest.
4. **`SYSTEM_RULES` has no internal structure.** The SafetyBoundary/ToolContract
   split is read off the `Section` labels `compressed_rules` already sets, and
   below that level there is none: HOW TO THINK, the hard constraints and the
   reporting rules are adjacent string literals in one list and cannot be
   separated without parsing prose.
5. **History turns are the model's own prose.** `demote_finished_reads` can shrink
   them (and already does the anchor discipline properly — it demotes only
   `read_file`, because that tool addresses its bytes by offset so the exact
   re-reading call can be named, and refuses tools whose re-issue is not
   byte-deterministic). The compiler cannot restructure what it cannot parse.
6. **Placement of the wire schema is not ours.** The provider decides where a
   structured-output field sits in what the model sees. "Final lines = exact
   output schema" is satisfiable only for the *instruction*, which the compiler
   does keep last.

### The omitted-context manifest

`Compiled.manifest` is empty under the default profile and `manifest_text()`
returns `""` — the absence of a block already carries the fact, and printing
"nothing was omitted" every turn would be a per-turn cost for nothing. When a
profile drops a block, the `Omission` carries `anchor`, `kind`, `why`,
`recover_with` and `tokens_saved`, and `recover_with` is non-empty or the block
is not eligible to be dropped: a block the agent cannot get back is not a
summary, it is a loss. `test_every_anchor_resolves_and_every_omission_can_be_
recovered` asserts anchors are unique, non-empty, present in the prompt, and
never simultaneously omitted.

---

## 8. GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

**Peat-bog drainage** and **orbital-debris tracking**. No shared noun, no shared
verb, no shared unit; neither is on the exclusion list.

Same structural state, disjoint words. Asserted: identical block shape
`(zone, kind, category, anchor)` for every block, identical wire schema,
identical manifest — under BOTH placement policies — and identical
`stable_text()` while `volatile_text()` differs. The stronger half is
`test_no_domain_noun_reaches_a_structural_decision`: the *only* difference
between the two compiled prompts is the text the callers handed in. Pass on one
and fail on the other would mean the compiler learned a domain rather than an
operation; it does neither, because every decision it makes is a function of
which fields are populated and none of the words in them.

## GATE 1 — THE VOCABULARY SCAN

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed** with the
compiler present. A compiler is an easy place to leak benchmark shape; it did
not, because it holds no domain vocabulary at all — the six templates it owns are
`OBJECTIVE:`, `DATASET:`, `PLAN (…)`, `PRE-REGISTERED AND NOT YET TESTED:`,
`FILES:` and `Emit the next single action as JSON.`

---

## 9. TEST STATE AT `6b0da8f`

```
tests/test_the_prompt_is_compiled_not_written.py                 17 passed
tests/test_no_benchmark_vocabulary_reaches_the_model.py           7 passed
+ test_context_usage, test_handoff_reaches_the_prompt,
  test_affordances, test_a_run_that_observed_nothing…            112 passed, 1 failed
```

**The one failure is PRE-EXISTING and not mine.**
`test_prompt_compression.py::test_every_schema_property_survives_compression`
fails with `KeyError: 'type'` at `tests/test_prompt_compression.py:490`. Verified
by deleting both of my files from the worktree and re-running: still red. It is
reported here rather than fixed because `test_prompt_compression.py` is not
mine to edit this round and a builder quietly fixing a red test in someone
else's file is how a failure stops being visible.

---

## 10. THE WIRING, VERBATIM, FOR X2

`agent_loop.py` is BUILDER-X2's. The replacement is written out in full at the
bottom of `app/engines/prompt_compiler.py` under `WIRING_FOR_X2`. In summary:
everything from `volatile: list[Section] = [...]` down to `prompt = PromptPlan(...)`
/ `schema = compressed_action_schema(reachable)` becomes one `compile_prompt`
call fed from the locals already there. Nothing is recomputed and no engine call
moves — `affordances` must still be computed before `reachable`.

**One hoist is required and it is the only behavioural care point.**
`build_handoff(...).render()` is currently inline inside the `if handing_off:`
append. It must be computed into a local defaulting to `""` and passed as
`handoff=`, with `handing_off=` kept as the separate guard. Collapsing the two
into "is the handoff text non-empty" would change behaviour in the one case where
`render()` comes back empty: today the plan and pre-registration blocks are
suppressed anyway, and a collapsed version would emit them.

After the wiring, `test_the_prompt_is_compiled_not_written.py` keeps passing
unchanged — it compares the compiler against whatever `_next_action` produces, so
it works identically before and after and is the check that the wiring was
faithful.

---

## 11. WHAT THIS DOES NOT CLAIM

It does not claim to have narrowed the 13.0-task spread. **Nothing measured here
touches correctness at all.** Phase 1 is byte-identical by construction and
therefore cannot change a single run's outcome; Phase 2's only shipped policy is
a reorder that is explicitly labelled unmeasured. The spread is still 13.0 tasks
against a ±2.2 band, and the honest statement of what this track delivered is:
*the prompt now has seams, the seams are typed, and the profiles are seeded with
real numbers — so the experiment that could move that spread is now possible to
run.* It has not been run.
