# BUILD_RECOVERY — Wave 3 item 8, the Failure-to-Recovery Map

BUILDER-W7. Files changed: `app/engines/recovery.py`, `app/engines/capabilities.py`,
`tests/test_the_recovery_map_hands_over_the_fact.py`, this ledger.

> The ask: *provider error → reroute · invalid expression → rewrite transform op ·
> missing artifact → inspect registry · non-binary target → derive binary target ·
> not identified → report confounding, not no-effect.* **Table-driven, not ad hoc
> prompt advice.**

---

# GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written before `recovery.py` was opened for edit.

**1. Delete both benchmarks from the world. Would a real user have filed this bug?**

Yes, twice, and neither sentence needs a benchmark noun.

*The user who mistypes a filename.* They attach `callouts.csv`, ask about it by
last quarter's name, and the run spends its entire step budget on the filename.
The harness knows what is in that directory — it resolved the path against the
project root two frames earlier — and tells the model only what is absent. The
bug report is "it said the file wasn't there and never said what was".

*The user computing a duration.* Two timestamp columns, a question in minutes.
`derive` reads date columns as **float days** (`data_engine._as_days`, built to
close an eleven-orders-of-magnitude error on a real 275-row study file) and this
is stated nowhere the model can see at the moment it guesses. So it writes
`(resolved_at - dispatched_at).total_seconds() / 60`, gets
*"Attribute is not allowed in an expression"*, and has no way to learn that the
subtraction it already wrote was correct and needed `* 1440`. The bug report is
"it told me what I can't write and not what I should".

**2. What does this still REFUSE?**

Everything it refused before, and one thing more that is worth naming.

- **It still refuses the call.** `capability_unavailable` is still raised, the
  step still fails, `recovery.assess`'s futility guard still refuses the repeat.
  Only the message gains a fact. A run asking for a file in a genuinely empty
  directory gets the same refusal with nothing appended.
- **It still refuses to guess.** The harness names what IS in the directory; it
  never substitutes a file for the one that was asked for. `recovery.py`'s own
  header states the reason — *"a recovery engine that silently fixed calls would
  hide the model's confusion instead of correcting it, and the next turn would be
  planned on a false picture of what the tools accept"* — and that argument does
  not stop applying because the fix is mine.
- **It still refuses to execute the rewrite.** The rewritten expression is
  printed, not run. Same reason.
- **New refusal:** the rewriter emits nothing unless the rewritten expression
  parses AND contains no node outside `derive`'s own allow-list. A rewrite it
  cannot show to be inside the grammar is not offered, and the error is left
  exactly as it is today. Case: `(a - b).rolling(3).mean()` gets no suggestion.

**3. Would this exist if the model were better?**

Yes for the second half, no-and-that-is-the-point for the first.

A better model would list the directory itself — which is precisely why this is
harness and not prompt. BUILD_EVAL measured the strongest model of three quitting
in one honest step and the weakest repeating one byte-identical call until the
futility engine stopped it, and **neither reached the file that was there**. A fix
that only names a fact lifts both, and removes an LLM dependency rather than
adding one.

The day-vs-second unit of a date subtraction is not something a better model
could know: it is this repository's own private convention, chosen in `_as_days`
for a measured reason. Stating it is the harness telling the caller what the
harness did — the same sentence `agent_loop.py:5645-5670` already wrote for the
`run_python` lane: *"the side that wrote the file is the only one that knows
where it went, so telling the caller is its job, not the model's to infer."*

# GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

`tests/test_the_recovery_map_hands_over_the_fact.py` is parameterised over two
domains that share no noun, no column name and no unit, and neither is on the
used-domain list:

| | domain A | domain B |
|---|---|---|
| subject | a locksmith's callouts | a bakery's dough proofs |
| file present | `callouts.csv` | `proofs.csv` |
| file asked for | `callouts_q3.csv` | `proofs_archive.csv` |
| entity | `technician` | `baker` |
| grouping | `lock_type` | `dough_style` |
| the two timestamps | `dispatched_at` / `resolved_at` | `mixed_at` / `baked_at` |
| the quantity | `hardware_cost` | `flour_grams` |

**A row that passes in one and fails in the other has learned a domain, not an
operation.**

---

# STEP 1 — THE CENSUS. WHAT ERROR CLASSES ALREADY EXIST, AND WHO PRODUCES THEM

The first deliverable, before any enum. **Nothing below was written by me; all of
it already existed.** Six producers, none of them a peer of another:

| classification | values | where it is COMPUTED | who reads it |
|---|---|---|---|
| `ErrorClass` | 4: `retryable_transient`, `retryable_modified`, `terminal_permanent`, `capability_unavailable` | `capabilities.py:53`, set per `CapabilityError` subclass | `recovery.assess`, `agent_loop._execute`, `run_graph` |
| `CompletionResult.kind` | 12: `budget`, `no_provider`, `auth`, `capability`, `context`, `rate_limit`, `transport`, `unreachable`, `refusal`, `truncated`, `local`, `timeout` | `llm/client.py:234-267`, from `_CallError.kind` | `agent_loop.classify_stop` via `_KIND_STOP` |
| loop-local error strings | 9, e.g. `WrongArgument`, `NotApplicableHere`, `RefusedAsFutile`, `ProducedNothing`, `PagingInsteadOfQuerying` | `agent_loop._execute`'s return tuples | mapped to `ErrorClass` by `recovery.LEGACY_ERROR_CLASSES`, which `tests/test_recovery.py` parses `agent_loop`'s source to keep honest |
| `STOP_REASONS` | 20 doors incl. their `_partial` twins | `agent_loop.py:3904`, `:4049` | `LoopResult.explain`, `run_health.assess` |
| `errorClass` on a `tool_call` node | whichever of the two vocabularies above the step carried | `run_graph.py`, written from the step | the corpus; this build's frequencies |
| `reversal["verdict"]` | `stable`, `confounded`, `not_identified`, `inconclusive` | `multivariate.check_sign_reversal`, from a standard-error comparison | `adjudicate.observed_from_result`, `relationships.UNDETERMINED` |

**There is no gap that a sixth taxonomy would fill.** Every row of the map below
keys on a value from this table, named with its producer. The composite keys
(`capability_unavailable/dataset`) join two existing fields — the `ErrorClass`
and the `unmet_requirement` already in `EnvironmentUnavailable.details` — and
invent neither.

`tests/...::test_every_trigger_names_a_classification_something_else_already_
computes` enforces this mechanically: it reads `CompletionResult`'s own kind list
out of its docstring rather than copying it, and fails on a trigger that is not
in `ErrorClass` ∪ those kinds.

## THE FREQUENCIES, AND THE CORPUS THEY CAME FROM

`backend/.labrynn/labrynn.db`, `run_nodes` where `kind='tool_call'` and
`project_id LIKE 'harness-%'` — the run-graph corpus BUILDER-W6's sweep rebuilt.
**85 runs, 287 tool calls, 102 failures.** (The `steps` table is empty on this
path by design; the old ~255-run corpus is gone.)

```
RefusedAsFutile           48   derivative -- recovery.assess refusing a repeat
retryable_modified        20   of which 13 are a derive expression
ExecutionFailed           13
capability_unavailable    10   ALL TEN a dataset path that does not exist
NotApplicableHere          5
InvalidArguments           3
ProducedNothing            3
```

# STEP 2 — THE TABLE

`app/engines/recovery.py`, `RECOVERY_MAP`. **It went into the module that already
owns recovery rather than into a new one beside it** — `recovery.py` existed, is
the futility engine, and a second recovery module would be the "list beside the
thing it describes" defect this codebase has paid for four times.

| # | trigger (existing value) | producer | action | **tier** | **occurrences** |
|---|---|---|---|---|---|
| 1 | `transport` | `CompletionResult.kind` ← `_CallError.kind` | reroute, retry once, report the FIRST failure | **harness-recovers** | n/a on tool_call nodes — it is an `llm_call` property |
| 2 | `retryable_modified` / `data_transform` | `capabilities.data_transform` ← `data_engine._safe_arithmetic` | rewrite the transform op | **harness-names-the-fact** | **13** |
| 3 | `capability_unavailable` / `dataset` | `Environment.unmet('dataset')` ← `probe_environment` | inspect what the workspace holds | **harness-names-the-fact** | **10** |
| 4 | `not_binary` | **none — a bare string, `agent_loop.py:10006`** | derive a binary target | **prose** | **0** |
| 5 | `not_identified` | `multivariate.check_sign_reversal` | report confounding, not no-effect | **harness-recovers** | **0** |

**Two rows have code. Three are pointers**, and
`test_the_two_rows_with_code_are_the_two_the_corpus_justifies` fails if a row
ever gains a handler without a measured occurrence.

## ROW 1 — ALREADY BUILT, AND THE TABLE ONLY RECORDS IT

BUILDER-W1's `llm/client.py:695`: on `kind == "transport"`, reroute and retry
once; on a second failure the **first** result is reported, because the first
diagnoses the outage and the second is a symptom downstream of it. Endpoint
quarantine at `:1022`. False-positive rate 0/12. **Not rebuilt.** The row carries
`handler=None` and `performed_by` naming the file and line.

It is worth recording rather than dropping for one reason: BUILD_EVAL Finding 3
observed a run still dying at `model_unavailable_partial` *with the reroute in
place*, so the row is the place that says where the recovery is when someone next
asks why it did not fire.

## ROW 2 — THE INVALID EXPRESSION. 13 OCCURRENCES.

The corpus's failing expressions, verbatim:

```
(finished_at - started_at).total_seconds() / 60
(departed_at - arrived_at).astype('timedelta64[m]')
(pd.to_datetime(departed_at) - pd.to_datetime(arrived_at)).total_seconds() / 60
to_timestamp(finished_at) - to_timestamp(started_at)
(voice_part=='alto').astype(int)
```

**The subtraction in every one of them is already correct.** `_as_days` reads a
date column as **float days since an epoch** — a convention chosen inside
`data_engine` for a measured reason: a real 275-row file reported a 15.47-day
mean as 1,336,215,272,727.27 before it existed. So the only thing wrong is the
unit, and **the unit is a fact about this harness that no model can infer from
the tool schema.** That is the line the ask draws between supplying a fact and
advising a strategy, and this row sits on the fact side of it.

`recovery.rewrite_derive_expression` walks the AST, maps `.total_seconds()` →
`* 86400.0`, `.astype('timedelta64[m]')` → `* 1440.0`, `.dt.days` → nothing,
`pd.to_datetime(c)` → `c`, `.astype(int)` on a comparison → nothing — then
**re-parses the result and walks it against `derive`'s own allow-list**,
importing `_ARITH_OPS` and `_COMPARE_OPS` from `data_engine` rather than
restating them. Anything outside that grammar produces nothing at all.

**It prints the rewrite. It does not run it.** `recovery.py`'s header already
argues why, about its own refusals, and the argument does not stop applying
because the fix is mine.

## ROW 3 — THE MISSING PATH. 10 OCCURRENCES, AND ALL TEN ARE W6's SHAPE.

`capability_unavailable` occurs ten times in the corpus and **every single one is
a dataset path that does not exist** — `data/cycles_2024.csv` (4) and
`data/rehearsals_spring.csv` (6). Not one of the runs containing them recorded a
single successful tool call.

`capabilities.py:1038` named the file that is absent and never the files that are
present. It now appends a **listing the harness took at the moment of failure**,
closest-by-name first (`difflib`, so the display cap cannot hide the file that was
meant), plus the exact path to re-send — built by swapping the basename of the
path **as the caller passed it**, so an absolute argument gets an absolute
candidate and `workspace_tools.resolve_in_project` accepts it.

An empty directory gets `NOTHING IS THERE`. A wrong directory falls back to its
nearest existing ancestor and says so.

## ROW 4 — REFUSED A HANDLER. ZERO OCCURRENCES, AND NO PRODUCER AT ALL.

`agent_loop.py:10006` emits *"`x` is not binary in this file. Derive a 0/1 target
first"* as a **bare string with no classified error behind it**. There is nothing
for a table to key on, and there is nothing to fix: `derive` already accepts
`int(col > x)` and `col == 'value'`, so the correction the message names is
already available.

Measured occurrences: **0 of 102 failures.** `LOOP.md`'s rule that outranks the
three gates — *frequency, measured, before capability* — says do not build it.
The row records the pointer and stays tier `prose`.

## ROW 5 — NOT REFUSED, BUT IT IS ALREADY BUILT AND IT IS NOT WIRED

The ask invited a refusal here, on the grounds that *"not identified → report
confounding"* is a claim about causality the gate cannot check. **I did not
refuse it, and the reason is that the harness is not the one making the claim.**

`multivariate.check_sign_reversal` computes `not_identified` from a comparison
between standard errors this codebase already performs.
`multivariate.identification_note` renders that verdict, names what it does and
does not licence, and — when the answer asserts absence about the same pair —
**quotes the sentence back and contradicts it.** All of it is deterministic, and
`test_the_identification_note_cannot_be_told_an_answer` asserts there is no
parameter through which a model could supply the verdict.

**So the map does not get a handler for this row**, because a second opinion
assembled in `recovery.py` would be a harness asserting confounding without
having measured it — the precise error the verdict exists to prevent, run
backwards. `test_the_row_for_the_verdict_this_harness_cannot_assert_itself_has_
no_handler` locks that.

**What I found instead is worse than the row being unbuilt.**
`identification_note` has **zero callers anywhere in `app/`**. It is built,
tested, and unreachable — the promotion problem this project has now hit at least
three times.

### THE GATE QUESTION, ANSWERED BY RUNNING IT

The ask required every sentence I emit to go through the gate, because
`walkforward.moat_sentence` blocked at our own gate 13 of 13 times.

```
AntiHallucinationEngine().check(<the listing sentence>,  EvidenceLedger())
  -> certifiable False, blocking_count 0, claims_checked 0,
     "no checkable claims found in this text"
AntiHallucinationEngine().check(<the FLOAT DAYS sentence>, EvidenceLedger())
  -> same
```

**Zero blocking claims and zero checkable claims.** My sentences are instructions
inside a step OBSERVATION, not claims inside an ANSWER; they cannot block, and
they cannot certify. The `walkforward` failure mode is structurally unavailable
to this build.

# STEP 3 — THE MEASUREMENT

Pinned commit **`ab92fde`**, against its parent **`453fb7c`**. Taken in two
detached worktrees under the scratch directory, driven by the shared
`backend/.venv` interpreter with `PYTHONPATH` set — **no junction, symlink or
hardlink into `.venv`**, per the standing rule. Both worktrees removed; the venv
was 274 packages before and after.

The script replays the **real failing calls from the run-graph corpus** against a
workspace reconstructed to hold the file each run was actually attached to, and
asks one question of each: *does the observation the model would have seen name
the file that IS there?*

```
                                        453fb7c   ab92fde
missing-path calls replayed                  10        10
observations naming the file present     0 / 10    10 / 10
derive expressions in failed calls           18        18
expressions the harness can rewrite      0 / 18    13 / 18
rewrites that then EXECUTE                0 / 0    13 / 13
```

The last line is the one that matters for row 2: the rewrites are not merely
printable, they were run through `data_transform` against a real frame and
**every one of the thirteen executed.** A suggestion that does not execute costs
a step and teaches the caller the harness is unreliable.

One observation, verbatim, at `ab92fde`:

```
dataset_profile requires dataset, which is not available: dataset path does not
exist: ...\data\cycles_2024.csv
remediation: Attach a dataset file to the run and pass its path.
WHAT IS ACTUALLY THERE (the harness looked; this is a listing, not a guess):
...\data holds 2 file(s): cycles.csv, rehearsals.csv.
Re-send the same call with one of those names in place of 'cycles_2024.csv'.
The path to send, exactly as written:
    ...\data\cycles.csv
Nothing was opened on your behalf.
```

## WHAT THIS NUMBER IS, AND WHAT IT IS NOT

**It is not "recovery is now 10/18".** W6's `0 of 18` is a count of runs in which
a MODEL recovered. What is measured here is that the fact now reaches the
observation in 10 of 10 replays of the calls that failed, and that the rewrite is
available and correct in 13 of 18.

Whether a model then uses it is unmeasured, and deliberately so: `LOOP.md` puts
the noise floor at 3-of-10 tasks flipping on identical code, and W6's own
instrument measured 7/24 cells unstable at n=3. A live re-run would cost ~$0.54
and 86 minutes to produce a ±2.2-task band, and the correctness column cannot see
a change smaller than that. **The admissible evidence for this fix is the
invariant it establishes, not a re-run.** W6 named the columns that CAN move at
that sample — `validToolCalls`, `invalidToolCalls`, the recovery rate — and they
are means over steps; somebody re-running the suite at `453fb7c` and `ab92fde`
should read those three and nothing else.

## GATES

- **Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: green.
- **Gate 2** — 27 tests over locksmith/bakery, both domains identical in outcome.
- **Gate 3** — answered above, before the code.
- Regression, in the clean worktree at `ab92fde`: `330 passed, 2 skipped,
  1 xfailed, 1 failed` on the `capab|transform|data_engine|recovery|vocabulary|
  identification` selection. **The one failure is not mine** — see below.

# WHAT I FOUND AND DID NOT FIX

1. **A strict `xfail` is now XPASSing and failing the suite, at the parent commit
   as well as mine.**
   `tests/test_the_identification_verdict_reaches_the_reader.py::test_the_run_
   records_the_identification_verdict_it_computed` is marked
   `xfail(strict=True)` and now passes, so it reports as a FAILURE. Verified at
   `453fb7c`, before my commit. Somebody landed half that promotion and left the
   marker. Whoever owns `agent_loop` should remove it.

2. **`multivariate.identification_note` has zero callers in `app/`** and its
   companion xfail — `test_the_harness_appends_the_identification_block_to_the_
   answer` — is still RED at `ab92fde`. The seam is written out verbatim in that
   test's own docstring (line 354) and in `ledgers/BUILD_ROUTING.md`. **That is
   row 5's wiring, and it is not mine to land.**

3. **`RefusedAsFutile` is 48 of 102 failures** — nearly half — and every one is
   derivative of an earlier failure. The two rows built here address 23 primary
   failures; how many of the 48 they also prevent is not measurable without a
   live re-run, and I am not claiming it.

# WHAT CANNOT BE RECOVERED FROM

Stated so nobody builds a row for it later and finds out the hard way.

1. **A workspace that genuinely does not hold the file.** The listing is a fact,
   and when the fact is "nothing is here" the honest output is a refusal with an
   empty hand. No amount of table makes a missing file present.
2. **A wrong COLUMN name.** `data_engine` already names the columns that exist
   and offers a case-insensitive near-match — that recovery predates this build
   and is better placed where it is, inside the frame, because only that side has
   the columns.
3. **An expression whose INTENT is outside `derive`'s grammar.** `.rolling(3)`,
   `.groupby(...)`, `.shift(1)` are not unit errors; they are asking for an
   operation `derive` does not have. The rewriter emits nothing and the refusal
   stands. The right recovery there is a different tool, and choosing it is not a
   table's job.
4. **`ExecutionFailed` (13 occurrences).** A script that raised may raise for a
   reason the next attempt fixes or may be deterministic; the taxonomy already
   reads it as transient, which buys `MAX_TRANSIENT_ATTEMPTS` before refusing.
   There is no fact the harness holds that would decide it.
5. **`NotApplicableHere` (5).** "The tool is fine and this workspace is not the
   place for it" is already terminal and already says so. Nothing is recoverable
   because nothing is wrong with the call.
6. **A model that will not read the observation.** Every row here is tier 2 at
   best for a reason: the harness can hand over a fact and cannot make anyone use
   it. Tier 1 — the harness performing the recovery — was available for both
   built rows and was **declined on both**, because substituting a file or
   executing a rewritten expression would leave the next turn planned on a false
   picture of what the tools accept. That is `recovery.py`'s own standing
   argument and it is the ceiling on this whole item.

# FILES

- `app/engines/recovery.py` — `RECOVERY_MAP`, `note()`, `what_is_actually_there`,
  `rewrite_derive_expression`, `transform_rewrite_note`. Appended; nothing
  existing was changed.
- `app/engines/capabilities.py` — two call sites, both consulting the table by an
  existing classification. `+18` lines net, no contract change.
- `tests/test_the_recovery_map_hands_over_the_fact.py` — 27 tests, two domains.
- **Not touched:** `agent_loop.py`, `conclude.py`, `partial_report.py`,
  `antihallucination.py`, `llm/*`, `api/*`, `frontend/*`, `scripts/*`.

**No `agent_loop` wiring is owed for rows 2 and 3.** `_execute`'s
`except CapabilityError` handler already renders `e.message` and `e.remediation`
into the observation, so a fact added in `capabilities.py` arrives in front of the
model with no change to any file another builder holds. That seam is asserted by
`test_the_fact_reaches_the_model_because_the_loop_renders_remediation`, which
fails if it stops being true.

