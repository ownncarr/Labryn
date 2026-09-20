# BUILD_LEDGER — Wave 5 items 1, 2, 5, 6 (and the wiring that had to come first)

BUILDER-Y1. Code measured: the **shared working tree** at `C:\Users\Admin\Desktop\
Onkar\Labryn\backend`, branch `main`, base commit `f60370d`. Not a worktree —
deliberately, see ENVIRONMENT below. Interpreter `backend\.venv\Scripts\python.exe`.

**NO MEASUREMENT IN THIS LEDGER INVOLVED A COMPLETION.** Every number here is
token counting or a test run. The recorder in X4's suite returns
`CompletionResult(ok=False)` before any provider is reached, and
`preamble_tokens` / `compressed_rules` / `compressed_action_schema` /
`estimate_tokens` are pure text. `describe_active_model()` is not quoted because
nothing here depends on whether a model was live. The mock-LLM trap cannot fake
a token count and did not touch one.

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written before `agent_loop.py` was opened for editing, and not edited afterwards.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Two filings, neither containing a benchmark noun.

**The person whose run died at turn 1 with no reason.** He runs Labrynn against
the model his laptop can hold — an 8k local instruct model. The harness builds a
prompt whose fixed overhead is **11,837 tokens before one byte of his research**,
the provider truncates or errors, and what he gets back is a generic failure. He
files: *"it does not work with my model and nothing told me why."* The harness
knew the answer before it sent anything: it can count its own overhead against
the window it detected. It simply never did the subtraction. A contract that says
**"this model is short by 3,837 tokens"** turns a mysterious mid-run death into a
one-line refusal at the start, and it needs no benchmark to exist.

**The person whose agent repeated the failing call for the third time.** Her run
tries an import that is not installed, the attempt ledger records it, and two
turns later the same call goes out again because the ledger was concatenated into
the middle of a block about files and paid for out of whatever the evidence
remainder happened to leave. She files: *"it keeps doing the thing that already
failed."* Recovery facts have no name, no reserve and no placement of their own —
they are bytes inside a block about something else. Naming them is the
precondition for ever treating them differently from a file listing.

Neither sentence needs a benchmark. Both are the same defect from opposite ends:
**the harness has no accounting for its own prompt**, so it can neither refuse in
advance nor protect the one block whose whole job is to stop a repeat.

### 2. What does this still REFUSE?

Four refusals, and the first is the one this round was invited to relax.

* **It still refuses to narrow the offered tool set.** Item 6 was reframed to
  "slim on the budget, never on the router", and I computed the budget trigger
  and then **did not ship the slimming** — because the trigger is measurably
  empty. Shown in §5: at 8k the smallest possible set still misses by 3,837, so
  slimming does not rescue 8k; at 32k and above every set has room, so slimming
  buys nothing. The band where slimming is the only way to run is
  **11,838–15,251 tokens of window**, and no window in `_WINDOWS` lands in it.
  The refusal is pinned by a test, so if someone shrinks the preamble enough to
  populate the band, the test fails and this paragraph gets corrected.
* **It refuses to invent a recovery reserve out of a share constant.**
  `recovery_reserve` is now non-zero, and it is non-zero because it is
  `estimate_tokens` of the recovery block the compiler is actually holding — not
  a fraction of the window picked to look prudent. With no block in hand it is
  still 0, and says so.
* **It refuses to change one byte the model receives.** The recovery split moves
  a `Section` boundary; the rendered prompt is identical, proved by sha256 over
  five turn shapes before and after (§2).
* **It refuses to enable the attention policy.** `AS_SPECIFIED` is still off and
  still labelled UNMEASURED, exactly as X4 shipped it, even though the recovery
  split is the change that finally gives it something to move.

### 3. Would this exist if the model were better?

No — it would exist *unchanged*. A budget ledger is arithmetic over the harness's
own bytes; a better model does not change how many tokens the rules and the wire
schema occupy, and it does not make an 8k window bigger. The minimum contract is
the same subtraction whoever is on the other end. Nothing shipped here is advice
to the model: the only text that reaches it is the text that reached it before,
byte for byte. It is harness.

### The rule that outranks all three — frequency, measured, before capability

Applied, and it killed a deliverable. Item 6's measured frequency at the windows
this project actually tests is **zero**: `SLIM_ONLY` is the empty set at 8k, 32k,
131k, 200k and 1M. A capability whose trigger fires on nothing is a capability
justified by a sentence, and this project has retracted several of those. The
arithmetic that would have fired it is shipped; the mechanism is not.

---

*(Sections 1-8 below were written after the code.)*

---

## 1. THE COMPILER IS WIRED IN

`_next_action` no longer assembles a prompt. Every `volatile.append(...)` is
gone; the engine calls keep their positions and their order (`affordances` still
computed before `reachable`, `history_window` still called once at the top), and
their answers are handed to `prompt_compiler.compile_prompt` as a `PromptState`.
`prompt, schema = compiled.plan, compiled.schema`.

**The one behavioural care point, done as specified.** `build_handoff(...).render()`
was inline inside `if handing_off:`. It is now `handoff_text`, a local
defaulting to `""`, passed as `handoff=`, with `handing_off=bool(handing_off)`
kept as a **separate** guard. The collapse was not made: `handing_off` is what
suppresses the PLAN and PRE-REGISTERED blocks, and "is the handoff text
non-empty" would emit both in the one case where `render()` returns empty.
Asserted mechanically, not just described — `test_the_loop_assembles_no_prompt_
blocks_of_its_own` greps the method for the hoist and for the separate guard.

### X4's suite passes UNCHANGED — before and after

```
before the wiring   tests/test_the_prompt_is_compiled_not_written.py   17 passed
after  the wiring   tests/test_the_prompt_is_compiled_not_written.py   17 passed
```

**No assertion in it was edited.** One docstring was corrected (§3) and nothing
else in that file moved. It is worth saying what the suite now proves, because
it is not what it proved yesterday: it builds the compiler's input from the
**engines' own returns**, not from the loop's locals, so after the wiring it is
the check that each computed value was handed to the right field. Pass
`read_ledger` where `attempt_ledger` belongs and it fails. That is a real guard,
not a tautology.

### Bytes, before and after, over five turn shapes

Not "the tests still pass". The captured `PromptPlan` from the real
`_next_action` was serialised at the base commit and again after the wiring and
the recovery split, and diffed.

```
shape             parts before/after   full_text()
empty                   95 / 95        IDENTICAL
dataset_history         96 / 96        IDENTICAL
handoff                 97 / 97        IDENTICAL
untested                97 / 97        IDENTICAL
covering               101 / 102       IDENTICAL
```

The only textual difference the diff found, in any shape, was
`DATASET: …\pytest-5380\…` against `…\pytest-5383\…` — pytest's own per-run
temp directory, an artifact of taking two captures rather than of the change.
Every other line is character-identical.

### And a mechanical guard so the second path cannot come back

`test_the_loop_assembles_no_prompt_blocks_of_its_own` scans the source of
`_next_action` for `volatile.append` and `PromptPlan(`. It is a source scan
deliberately: a block appended *beside* the compiled ones would still produce a
valid prompt, so nothing behavioural catches it. This is the defect class the
project has shipped at least nine times in two days, and it now costs a test
failure instead of a wave.

---

## 2. ITEM 5 — THE RECOVERY SPLIT, AND WHY NO BYTES MOVED

The named blocker: the attempt ledger was concatenated into the FILES `Section`,
so `RecoveryFactBlock` mapped to nothing, no placement policy could move
recovery facts, and no budget could reserve for them.

**It was expected to be a byte change. It is not, and that is a finding rather
than a dodge.** The concatenation used `"\n\n"`, which is exactly the separator
`PromptPlan.volatile_text()` joins Sections with. So promoting the ledger to its
own `Section` moves a boundary and no bytes:

```
was:  Section(CAT_STATE, "FILES:\n<tree>\n\n<read ledger>\n\n<attempt ledger>")
now:  Section(CAT_STATE, "FILES:\n<tree>\n\n<read ledger>")
      Section(CAT_STATE, "<attempt ledger>")      <- kind RecoveryFactBlock
```

`stable_text()`, `volatile_text()` and `full_text()` are identical; the category
stays `CAT_STATE`, so `ContextUsage`'s per-category totals are identical too.
**The covering turn's parts list went 101 -> 102 and its sha256 did not change.**

So X4's byte-identity suite did **not** go red, and no assertion was deleted to
keep it green — the change genuinely does not move a byte. The invariant is
pinned from the other side by
`test_the_recovery_split_moved_a_boundary_and_not_a_byte`, which asserts the
fused string still appears verbatim in the rendered prompt AND that the ledger
is a separate block with kind `RecoveryFactBlock`. Changing the join to `"\n"`
fails the first half; folding the ledger back fails the second.

What it unlocked: `RecoveryFactBlock` maps to something, `AS_SPECIFIED`'s
`_LATE_KINDS` can now move recovery facts (still off, still UNMEASURED), and
`recovery_reserve` can be computed at all — a reserve cannot be priced for a
thing with no boundary.

---

## 3. THE CANONICAL NUMBERS, AND THE CORRECTION THAT WAS ITSELF WRONG

Re-measured here through `test_prompt_compression.alpha_reachable`, the fixture
`ALPHA_RUN_CEILING` is pinned against:

```
alpha reachable tools : 17
alpha preamble        : 9244
ALPHA_RUN_CEILING     : 9280
HEADROOM              : 36
```

**MASTER's figures reproduce exactly. X4's 9,044 / 236 does not stand, and X1's
independent agreement with it does not rescue it.** The cause is located rather
than asserted: X4's `_sets()["alpha"]` is a hand-written `reachable_tools(...)`
call whose affordance block is the string `"profile_dataset test_hypothesis
fit_model"`, which reaches **16** tools. The fixture builds the block through
`affordances.build` on a real workspace holding a real CSV and reaches **17**.
One tool's specification is 200 tokens. Both measured, side by side:

```
FIXTURE alpha : 17 tools, 9244 tokens
X4 HELPER     : 16 tools, 9044 tokens
```

Independent agreement is not independence when both parties use the same
non-canonical helper. Pinned by
`test_the_canonical_alpha_preamble_is_measured_through_the_ceilings_own_fixture`,
which asserts the headroom is small *and* asserts the helper reaches a strictly
smaller set — so the substitution cannot be made again silently.

**X4's OTHER correction is real and this build relies on it.** `preamble_tokens`
measures the **wire** schema via `client._prepare_schema`; measuring the raw
dict is 128 tokens light at every reachability set. `window_budget` measures the
wire form, and `system + schema == preamble_tokens` is asserted at every window
and every set.

**One docstring edited in X4's file, no assertions touched.**
`test_the_compiler_does_not_raise_the_preamble_at_any_window` carried "the
ledgers say 9,244 …; this tree measures 9,044" in its prose. That sentence is
false and it is the kind of false that propagates, so it was corrected in place
and the cause named. Nothing that file asserts changed; it still passes 17/17.

---

## 4. ITEM 1 — THE BUDGET LEDGER: EVERY SLICE AND WHO COMPUTES IT

| slice | computed by | not a constant here |
|---|---|---|
| `output_reserve` | `context_engine.DEFAULT_OUTPUT_RESERVE` | asserted equal |
| `schema_reserve` | `llm.client._prepare_schema` + `estimate_tokens` | the WIRE form |
| `system_reserve` | `agent_loop.compressed_rules` + `estimate_tokens` | rules only |
| `compaction_reserve` | `context_usage.compaction_buffer(window)` | asserted equal |
| `recovery_reserve` | `estimate_tokens` of this prompt's `RecoveryFactBlock`s | **new, §5** |
| `observation_cap` | `agent_loop.observation_cap(window)` | asserted equal |
| `evidence` | the remainder, after all of the above | — |

`test_every_slice_is_computed_by_the_code_that_already_owns_it` re-derives each
one from its owner at every window. Replace any of them with a literal and the
two disagree. **No second reservation scheme was added beside
`ALPHA_RUN_CEILING` / `PREAMBLE_WINDOW_SHARE`** — nothing here sets a share.

Measured, at the canonical fixture set and the two bracketing sets:

```
set                 window    out  schema  system  compact  recov  obs_cap  evidence   verdict
floor (5 tools)       8000   2000    3590    4247     2000      0     6000         0   CANNOT_RUN  short 3,837
floor (5 tools)      32000   2000    3590    4247     2000      0     7040     20163   RUNS
floor (5 tools)     131000   2000    3590    4247     3930      0    28820    117233   RUNS
floor (5 tools)     200000   2000    3590    4247     6000      0    40000    184163   RUNS
alpha (17 tools)      8000   2000    3945    5299     2000      0     6000         0   CANNOT_RUN  short 3,837
alpha (17 tools)     32000   2000    3945    5299     2000      0     7040     18756   RUNS
alpha (17 tools)    131000   2000    3945    5299     3930      0    28820    115826   RUNS
alpha (17 tools)    200000   2000    3945    5299     6000      0    40000    182756   RUNS
every (31 tools)      8000   2000    4630    6621     2000      0     6000         0   CANNOT_RUN  short 3,837
every (31 tools)     32000   2000    4630    6621     2000      0     7040     16749   RUNS
every (31 tools)    131000   2000    4630    6621     3930      0    28820    113819   RUNS
every (31 tools)    200000   2000    4630    6621     6000      0    40000    180749   RUNS
```

`recov` is 0 in this table because it is a property of a TURN, not of a window —
these rows ask what a window costs before any prompt exists. §5 has it non-zero.

---

## 5. ITEM 5 — THE RESERVE ITSELF: MEASURED, AND TAKEN OFF THE TOP

The roadmap asked to *"reserve tokens for recovery facts BEFORE evidence and
history."* `recovery_reserve` is no longer 0, and it is **not a share**:

```python
recovery_tokens = estimate_tokens("\n\n".join(
    b.text for b in blocks if b.kind == RECOVERY_FACT))
evidence = window - output - schema - system - compaction - recovery
```

It is the size of the recovery block this prompt is actually holding, measured
with the same `estimate_tokens` every other slice uses, and subtracted **before**
the evidence remainder rather than competing inside it. A fraction of the window
would have been a number with nothing behind it and the second reservation
scheme this track was told not to build.

Asserted by `test_recovery_is_reserved_before_evidence_and_not_out_of_it`: the
reserve equals `estimate_tokens(attempt_ledger)` exactly, the evidence remainder
is smaller by exactly that, and every other slice is untouched. With no attempts
yet, the reserve is 0 and no block is emitted — an empty `TRIED:` header every
turn would be a per-turn cost for no fact.

**WHAT THIS RESERVE DOES NOT YET DO, stated plainly.** It is accounting, not
enforcement. `history_window` still trims by `_HISTORY_WINDOW_SHARE` of the
whole window, not of the evidence remainder, so nothing consumes `evidence`
yet. The honest statement is that recovery facts were *already* never trimmed —
the attempt ledger is rebuilt every turn and no budget walk touches it — so the
reserve records a protection that exists rather than creating one. Making
`evidence` the input to the history walk is a behaviour change to
`history_window` with a measurable effect on turn sets, and it is not in this
round's scope. It is the next thing anyone picking up item 5 should do.

---

## 6. ITEM 2 — THE MINIMUM CONTRACT, AND ITS VERDICT PER WINDOW

`minimum_contract(window, reachable)` -> `RUNS` | `SLIM_ONLY` | `CANNOT_RUN`,
computed once per run on the first turn that builds a prompt, logged as a
warning when it is not `RUNS`. Reported, never raised: the provider is the
authority on its own limit, and refusing a run on our own estimate would reject
work that would have succeeded.

| window | verdict | shortfall | evidence left |
|---|---|---|---|
| **8,000** | **CANNOT_RUN** | **3,837 tokens** | 0 at every reachability set |
| 32,000 | RUNS | 0 | 18,756 (alpha) |
| 131,000 | RUNS | 0 | 115,826 (alpha) |
| 200,000 | RUNS | 0 | 182,756 (alpha) |
| 1,000,000 | RUNS | 0 | 958,756 (alpha) |

What an 8k model is now told, verbatim from `MinimumContract.report()`:

> 8,000-token window: CANNOT RUN LABRYNN AT ALL. Fixed overhead is 11,837 tokens
> with only the always-reachable tools (output reserve, wire schema, rules and
> compaction buffer), so the window is short by 3,837 tokens before one byte of
> research. No tool-set change closes this; the model needs a larger context
> window.

The shortfall is measured against the **floor** — the five always-reachable
tools — so it is the shortfall no configuration change can close, and the
sentence says so. That is the difference between this and a generic "context
length exceeded".

ASCII only, deliberately: this string is a `logger.warning` argument, and an
em-dash on a cp1252 Windows console raises `UnicodeEncodeError` — which would
turn the one refusal nobody would otherwise see into a traceback.

---

## 7. ITEM 6 — NOT SHIPPED, AND THE MEASUREMENT IS THE REASON

**The slimming is not shipped. The trigger that would justify it IS, and it
fires on nothing.**

The reframe was right: slim on the budget, never on the router. So the budget
was asked. `SLIM_ONLY` is the one verdict where narrowing is defensible — the
offered set does not fit and the floor does — and `slim_band(reachable)` solves
for the window sizes where that holds, by bisection, because `compaction_buffer`
moves with the window:

```
floor (5 tools)    slim band: (11838, 11837)   <- EMPTY: you cannot slim below the floor
alpha (17 tools)   slim band: (11838, 13244)
every (31 tools)   slim band: (11838, 15251)
```

**No window this project ships or tests lands in that band.** 8k is below it —
and below it slimming does not help, because the floor set still misses by
3,837. 32k and everything above is over it, and there slimming is the router's
57.1% reintroduced as an *unrecoverable in-turn* failure in exchange for zero
tokens of benefit: with structured output the model cannot emit a call for a
tool absent from the schema, so a wrong slim cannot be recovered from inside the
turn where a wrong ranking costs nothing.

Pinned by `test_slimming_is_never_the_only_way_to_run_at_any_window_we_ship`,
which asserts `SLIM_ONLY` at none of the five windows **and** asserts that a
window inside the band really does get that verdict — otherwise the first half
would be asserting against a verdict that cannot occur.

### The escape hatch: what it would have to be, and why that settles it

A slimmed turn needs the model to be able to say *"I need a tool you did not
offer"*, with the harness widening and retrying. There are exactly two shapes
available here and both fail:

1. **A tool in the enum meaning "show me the rest".** Honest and recoverable,
   and it costs a new branch in `ACTION_SCHEMA`'s `anyOf` on **every turn at
   every window** — BUILD_ROUTER already priced a top-level property added
   across 31 branches at +644 to +1,225 preamble tokens. Paying that at 200k to
   rescue a band nothing lands in is the trade backwards.
2. **A convention in the `thought` field** — "write `NEED_TOOL: x`". Free, and
   it is a prompt nudge whose success depends on the model complying. LOOP:
   *"Depends on one LLM behaving nicely = REJECT."* This codebase has measured
   that class as not working roughly seven times.

So the answer is the one the brief permitted: **the ledger and the contract
ship; the slimming does not.** And the governing rule is the one that outranks
the three gates — *frequency, measured, before capability*. Measured frequency
of the trigger: zero.

---

## 8. GATES, TEST STATE, AND WHAT THIS LEDGER CANNOT ACCOUNT FOR

### GATE 1 — the vocabulary scan
`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed.**

### GATE 2 — two domains sharing no vocabulary
**Rice-paddy irrigation** and **numismatic die-wear**. Bunds, transplanting,
standing water in centimetres against dies, planchets, strikes and relief loss
in microns — no shared noun, verb or unit; neither is on the exclusion list.

`test_the_budget_and_the_contract_are_the_same_in_two_unrelated_domains`
asserts, at every window: identical block shape `(kind, category, zone,
anchor)`, identical `MinimumContract`, and identical budget slices — **except
`recovery_reserve` and the remainder it moves.** That exception is the gate
working rather than an exemption from it: `recovery_reserve` is the one slice
that measures text the *caller* handed in, and the two callers handed in file
names of different lengths. Forcing it equal would have meant picking two
domains whose nouns happen to tokenise identically, which is a rigged gate. What
is asserted instead is that the **rule** is identical in both
(`reserve == estimate_tokens(attempt_ledger)`, `evidence` moves by exactly that
and nothing else), and that the two rendered prompts genuinely differ — or every
equality above would be an equality of nothing.

### GATE 3
Answered before the code, at the top of this file.

### Test state

```
tests/test_the_prompt_has_a_budget_and_a_minimum.py     15 passed   (new)
tests/test_the_prompt_is_compiled_not_written.py        17 passed   (X4's, unchanged)
tests/test_no_benchmark_vocabulary_reaches_the_model.py   7 passed
the prompt-adjacent suites (context_usage, handoff_reaches_the_prompt,
  affordances, an_empty_string, a_conclusion_reaches_a_reader,
  a_selected_capability)                               131 passed, 2 pre-existing
```

### The whole repository

```
tests/  (6,811 collected)        12 failed, 6799 passed, 7 xfailed   27m09s
```

**ONE of the twelve was mine, and it is the most useful thing in this section.**
`test_the_answer_sees_what_the_gate_checks::test_the_block_is_rebuilt_on_every_turn`
asserted the citable-facts block rides in the volatile sections **by looking for
a `volatile.append` within 400 characters of `_citable_facts`**. The wiring
deleted every `volatile.append`, so the scan failed on a prompt that is still
correct — the invariant held, the mechanism it inferred the invariant from had
moved.

**Retargeted, not deleted.** It now asserts the two things that actually matter
and does so more strongly than before: that `citable` is computed on this turn
and handed to the compiler (`citable=citable`), and that the block it becomes
has `zone == "volatile"` — asserted against the compiled block itself rather
than inferred from a neighbouring line. A stable block would be paid once and
cached, which is precisely the scrolling-out failure that test exists to catch,
and that is now what it checks.

This is the cost of ending a second prompt path that nobody had warned the
source-scanning tests about, and it was one test. The suite was swept for the
same shape — `getsource(AgentLoop._next_action)` and `volatile.append` across
`tests/` — and no other occurrence asserts on the removed idiom.

**The other eleven are not mine, and were verified rather than assumed.** Seven
were re-run in a **detached worktree at `HEAD` with none of this work present**
and fail there identically:

```
test_promoted_tools_replay.py    4   (test_hypothesis promotion/replay)
test_source_nodes.py             1   (redirect refused because request carries a key)
test_reachability.py             1   (a new engine module is unreachable — `distill.py`
                                      landed untracked in the shared tree mid-round)
test_labels.py                   1   ("Seventeen routers" in a docstring vs the map)
```

`test_integration_wiring.py`'s two were verified the same way earlier.
`test_prompt_compression.py`'s one is the known pre-existing `KeyError: 'type'`.
`test_mock_state_is_not_the_policy::test_complete_records_every_path_out`
**passes in isolation in BOTH trees** — it is order- or pollution-dependent, and
with four builders committing to `main` through this run it is not attributable
here; it is reported rather than explained.

None of the eleven touches prompt assembly.

### The three named reds, in detail

```
tests/test_prompt_compression.py                       1 failed, 19 passed
  test_every_schema_property_survives_compression      KeyError: 'type'
tests/test_integration_wiring.py                       2 failed, 20 passed
  test_an_adjusted_odds_ratio_claim_..._test_mismatch  assert ok
  test_a_blocking_verdict_refuses_the_first_finish...  assert []
```

The two in `test_integration_wiring.py` were verified by running that file in a
**detached worktree at `HEAD` with none of this work present** — both fail there
identically. Neither touches prompt assembly (`_execute`, not `_next_action`).
Nothing here was reported as fixed and none of the three was touched: a builder
quietly fixing a red test in someone else's file is how a failure stops being
visible.

`test_prompt_compression.py`'s other **19 pass**, including every assertion on
the preamble ceiling — which is independent confirmation, from a file this work
does not own, that the wiring did not raise the preamble.

### A NOTE ON MEASURING IN A TREE FOUR BUILDERS ARE WRITING TO

Two whole-repo runs 25 minutes apart gave **18 failures and then 12**, on a tree
whose `HEAD` moved from `f60370d` to `99ce26d` while they ran. Six failures
resolved themselves with no action from me. So: a whole-repo count taken here is
a measurement of the tree AND of whoever else was mid-edit, and the only
attribution that holds is the per-test worktree check at `HEAD`. Every claim in
this section rests on that, not on the count.

### WHAT THIS LEDGER CANNOT ACCOUNT FOR

Six, and the first two matter most.

1. **The reserve does not yet bite.** §5: `evidence` is computed and nothing
   consumes it. `history_window` still trims against a share of the whole
   window. Recovery facts are safe today because nothing trims them, not
   because this reserve protects them.
2. **Nothing here was measured against a model.** No completion was made. The
   contract's verdict is arithmetic over token counts; whether an 8k model
   *would* have failed in the way the contract predicts is untested, and the
   instrument that could test it needs ~400 runs per task to see +10pp. What is
   claimed is that the harness can now state its own overhead, not that stating
   it changes an outcome.
3. **`estimate_tokens` is an estimator.** Every figure in §4 and §6 inherits
   its error. The provider's tokeniser is the authority and disagrees by some
   unmeasured margin; the 3,837 shortfall is large enough that this does not
   change the verdict, and a shortfall near zero would be inside the noise.
4. **The 11,838–15,251 band is arithmetic, not a survey.** No check was made of
   which models actually have windows in it. The claim is only that none of the
   five windows this project tests does.
5. **`window_tokens` is not passed from the loop.** `_next_action` compiles
   without a budget (the contract computes its own), so `Compiled.budget` is
   `None` in production and populated only when a caller asks. Computing it
   every turn would cost an `estimate_tokens` pass for a number nothing reads.
6. **The shared tree moved under this work.** `git HEAD` advanced from `f60370d`
   to `c333e7d` (another builder's item-20 commits) while these edits were in
   the working tree. The before/after byte capture was taken from the working
   tree at both ends, so it brackets *this* change correctly, but nothing here
   was measured against a clean checkout of `c333e7d`.

---

# ADDENDUM — MASTER's north star, and the one measurement that settles it

> *"10M-token Labrynn memory, 1k-token model packets."*

MASTER put two arguments to me that pull opposite ways: **(1)** on a 2-3B model a
wrong slim costs a sub-cent retry, so 57.1% wrong is affordable there and the
economics of slimming invert at the small end; **(2)** a 1k packet is a different
prompt SHAPE, not this prompt with tighter evidence.

**They cannot both bear on item 6, and measurement says (2) wins. Decisively.**
The question nobody had asked is what the preamble costs at the *absolute*
minimum tool set — not the five always-reachable, but ONE:

```
reachable set             n   rules  schema  preamble  +out+compact   8k evidence
finish only               1    3745    3544      7289        11289        0
1 tool + finish           2    3747    3544      7291        11291        0
always reachable          5    4247    3590      7837        11837        0
every tool               31    6621    4630     11251        15251        0
```

**Slim from 31 tools to ONE and the overhead is still 11,289 against an 8k
window — it misses by 3,289.** The whole of slimming, taken to its limit, buys
**3,962 tokens**. That is ~12% of a 32k window, and it does not close an 8k gap
it was supposed to be the only remedy for.

**And the wire schema barely moves: 4,630 at 31 tools, 3,544 at one.** Narrowing
the SET saves 1,086 tokens of schema — 23% — because the schema's bulk is the
`anyOf` ENVELOPE, not per-tool specification (BUILD_ROUTER already found
`_as_union` repeating top-level properties across every branch). **The tool
count was never where the tokens are.** That is a new finding and it is the
strongest form of the refusal: item 6's mechanism does not merely fire on
nothing, it would not be worth firing if it did.

So the argument in (1) is sound and lands on a **different mechanism**. If a
2-3B model is to be used as a narrow operator, the thing that has to shrink is
the **rules block (3,745 tokens at one tool) and the schema envelope (3,544)** —
roadmap item 3's `single_tool` / `local_small_model` profiles, which are a
different prompt shape and are not mine this round. A 1k packet is **11x** below
the single-tool floor. Nothing about choosing fewer tools gets there.

**Verdict unchanged, reason strengthened: slimming not shipped.**

## MASTER'S POINT 3 — TAKEN, BECAUSE IT WAS CHEAP INSIDE THE WIRING

BUILDER-Y2 could not run the profile comparison because `PROFILES` is keyed by
model id and the profile was derived inside `_next_action`, so an eval could not
hold the model fixed and vary the packet. Done, three lines and a field:

* `AgentLoop(..., prompt_profile="<name>")` overrides the model-derived profile.
  `None` keeps today's behaviour byte for byte.
* **An unknown name raises where it was typed**, rather than falling back. A
  fallback for an unmeasured MODEL is honest and still happens; a fallback for a
  misspelled ARM silently runs the control twice and reports one as the
  treatment, which is worse than a crash because the numbers look fine.
* `LoopResult.prompt_profile` / `to_dict()["promptProfile"]` records the arm that
  actually compiled. `""` before any prompt is built — a different fact from
  "the default ran", and reported as one.

Two tests: the selector holds the model fixed, and the name survives a real
`_next_action` into the artifact dict.

**What this does NOT yet make measurable, stated so the experiment is not
oversold.** Every profile's `placement` is `IDENTITY`, so today **selecting a
different profile changes nothing that reaches the model.** The selector is the
precondition Y2 named, not the experiment. The first profile that actually
differs is item 3's, and against Y2's own prediction — 45.9% byte-identical
repeats, 5.4 steps after the last route offered, `duplicateThrashShare` floor
**0.207** — a packet that only shortens the prompt should not be expected to
move it. Those runs are not dying of context length.

The last inch is not mine: the benchmark writer in `scripts/` (Y2's) has to
carry `promptProfile` into the qa_log row. The field is on the result dict
waiting for it.
