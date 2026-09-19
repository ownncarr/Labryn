### [SUITE HYGIENE] BUILDER-7 — there is NO cross-file pollution; every failure in the full run also fails alone, and what four agents were triaging was the working tree moving underneath them

**Tried:** Refused to measure the shared working tree. Took six detached
worktrees (`git worktree add --detach`, all removed): a clean BEFORE at
`e3feaa3`, an instrumented one that snapshots every module global in `app.*`
after every test, an AFTER, a FINAL, a per-test `checkpoints.db` size watcher,
and a verification at today's HEAD. **Five full-suite runs.** Nothing under
`app/` was modified, no test was deleted, no assertion was weakened.

**HEAD moved while I worked** — `e3feaa3` → `b19bea2`, three commits from other
builders. The controlled pair is at `e3feaa3`; there is a confirmation run at
`b19bea2` in §6.

---

## 1. THE HEADLINE, AND IT IS NOT THE ONE I WAS SENT TO CONFIRM

**At `e3feaa3`, in a clean worktree, the suite has FIVE failures and ALL FIVE
FAIL ALONE.**

```
full suite, clean worktree @ e3feaa3    5 failed, 5911 passed, 33 skipped, 5 xfailed
the same 3 files, run alone             5 failed
                                        ---------
cross-file pollution                    0
```

The full run's failure set is exactly the union of the isolated failure sets.
There is no pollution set to fix.

**So what were four agents triaging?** The working tree. `git status` when I
started:

```
 M backend/app/engines/acquire.py         M backend/app/store.py
 M backend/app/engines/pipeline_engine.py ?? backend/app/engines/environment.py
 M backend/app/engines/replay.py          ?? backend/app/engines/sensitivity.py
 M backend/app/engines/reproduce.py       ?? three new test files
 M backend/app/engines/run_graph.py
```

I reproduced the shape myself, by accident, and it is worth recording because it
is the trap:

* In the WORKING TREE, `test_a_run_is_a_graph_not_a_transcript.py::
  test_rewriting_a_path_versions_the_file_instead_of_losing_it[bakery]` failed
  inside a 45-file run and passed alone — a textbook pollution signature.
* I bisected it. Files 2–25 (everything preceding it alphabetically): **passed**.
  Files 26–46 (everything following it): **passed**. Neither half reproduced it.
* At `e3feaa3` in a clean worktree the same file passes alone AND under full
  suite collection. That failure belongs to `app/engines/run_graph.py` +
  `app/store.py` as another builder had them at that minute.
* Minutes later the working tree could not even collect: `ImportError ...
  tests/test_b4_print.py` — a file written and removed while I worked.

**"Passes alone, fails in the full run" and "passes now, failed ten minutes ago"
produce identical evidence, and only one of them is pollution.** The list kept
growing because the thing being measured kept changing. This is Standing Order 4
— *a measurement names the code it ran* — with the half that was missing:
**in a shared worktree, "working tree" is not a name.** The remedy takes four
seconds and I used it for every number here.

### AND `-p no:randomly` HAS NEVER DONE ANYTHING

`pytest-randomly` is **not installed** in `backend/.venv`:

```
pytest 9.1.1 · pytest-asyncio 1.4.0 · anyio 4.15.1      <- the entire plugin list
```

`pytest -p no:randomly` silently accepts the name of a plugin that is not there.
Two builders were running full suites with that flag while I measured.
Collection order is, and always was, **alphabetical and deterministic** — which
is the good news, because it makes a real order-dependence reproducible rather
than a lottery. Nobody was working around anything.

---

## 2. THE MECHANISM — measured, and `_INITIALISED` is only the member of the
## class that fails LOUDLY

I did not take `_INITIALISED` as the answer. I snapshotted **every module global
in every loaded `app.*` module after every test** across the first 45 files
(803 tests) and diffed. Ranked by how often each changed:

```
   app.engines.data_engine._profile_cached()        lru_cache(maxsize=64)
   app.engines.data_engine._refused()               lru_cache(maxsize=512)
13 app.api.projects._PREFIX_CACHE                   dict  0 -> 3
13 app.api.projects._REDACT_CACHE                   dict  0 -> 11
10 app.api.workflows.active_workflows               dict  0 -> 10   NEVER EMPTIED
10 app.api.models.active_workflows                  (the same object, re-exported)
 7 app.api.workflows.active_event_queues            dict  0 -> 7    NEVER EMPTIED
 7 app.engines.llm_factory._QUARANTINED             set   0 -> 3
 7 app.store._INITIALISED                           bool
 1 app.engines.llm.client._BREAKER                  dict  0 -> 1
 1 app.engines.antihallucination._harness_vocabulary()   lru_cache(maxsize=1)
 1 app.engines.antihallucination._marker_re()       lru_cache 0 -> 49
 1 app.engines.pipeline_engine._scan_code()         lru_cache
 1 app.engines.dataset_nature._nature_cached()      lru_cache
 1 app.engines.retriever._READY                     dict
 1 app.engines.browser._robots_cache / _last_hit / playwright_status()
```

**`_INITIALISED` is one row of sixteen, and it is the only one that crashes.** A
stale `no such table: findings` is an exception with a stack on it. A warm
`_harness_vocabulary` is a WRONG ANSWER and nothing prints — and that one is
`lru_cache(maxsize=1)` over `ACTION_SCHEMA["properties"]["tool"]["enum"]` plus
the capability registry, so **the first caller in the process fixes the tool
vocabulary for every caller after it.** Two test files already know that and call
`cache_clear()` by hand; the other 288 do not.

### WHY A NEW FILE CAN BREAK AN EARLIER TEST

pytest imports **every** test module during collection, before it runs the first
test. A module added anywhere — even one that sorts *after* the test it breaks —
changes which `app` modules are imported and in what order, and therefore which
caller warms a `maxsize=1` cache first.

That is the mechanism behind "`test_a_grounded_claim_names_the_observation_
that_grounds_it.py` now pollutes two files that never polluted before", and it is
on the record rather than a theory. With the diagnostic switched on:

```
app.engines.antihallucination._harness_vocabulary()   first dirtied by
  tests/test_a_grounded_claim_names_the_observation_that_grounds_it.py::
  test_a_word_the_harness_printed_names_the_output_that_printed_it[cold-chain]
```

It is the first file alphabetically that imports the gate and runs it, so it is
now the process's first caller. At `e3feaa3` that breaks nothing. The loaded gun
is real, and it is what I removed.

### THE SECOND MECHANISM, AND IT IS THE ONE THAT WAS COSTING

`store.connect()` calls `init_db()` **on its first line.** Measured, not read:

```
move WORKSPACE_ROOT · set _INITIALISED = False · call upsert_project
  with NO init_db() anywhere                       -> the row reads back
```

So the eager `store.init_db()` that `temp_workspace` was carrying was **one
`executescript` per test in the 108 files that take the fixture, paid whether or
not the test ever opened a database, and it bought nothing.** Worse, it created
the REAL five-column schema at the isolated path — which is what broke two tests
that build their own two-column stand-in (§4).

---

## 3. WHAT I FIXED, AND WHERE — two files, both in `tests/`

### 3a. `conftest.py` — `_no_app_state_survives_a_test` (new, autouse)

Every `lru_cache` **owned by** an `app.*` module, and every module-level
container that was empty at import, is reset after every test.

**Not from a list of names.** This codebase has paid four times for a hand-typed
list beside the thing it describes — `OP_NAMES`, `OP_ARGUMENT_NAMES`,
`_GROUNDING_TOOLS`, and `conftest.PROVIDER_KEYS`'s own comment records the fourth
(a provider key arrived, `no_llm` had never heard of it, and every "no provider
configured" test started making live billed calls). A list of globals to reset
drifts the day someone adds a global, and it drifts silently.

**The discriminator is emptiness at import, not a name.** A module-level
container that is EMPTY when its module finishes importing is runtime state; one
POPULATED at import is a constant table. `active_workflows = {}` and
`_ADF_CRIT = {...}` are told apart by that and by nothing else. The snapshot is
taken at `pytest_collection_finish` — the one moment when every test module, and
so almost every `app` module, has been imported and no test has run. Checked
against the sixteen rows above: it catches all of them and touches none of the
constant tables (`_DEAD`, `_CHECKPOINTS`, `_state`, `_ADF_CRIT`,
`_INTERCHANGEABLE` are non-empty at import and excluded).

Two corrections to my own first version, both caught by running it:

* **OWNED by `app`, not merely REACHABLE from it.** A module doing `from
  urllib.parse import urlsplit` re-exports somebody else's `lru_cache`; version
  one cleared `urllib.parse.urlsplit` on every test.
* **Deduped by identity.** `active_workflows` is reachable as both
  `app.api.workflows.active_workflows` and `app.api.models.active_workflows` —
  one object, two names, cleared twice.

**Ceiling, stated:** a module imported lazily *inside* a test body is first seen
one test late, so an accumulator already populated the first time we look is
classified as a constant table and never cleared. `orchestrator._CHECKPOINTS` is
the live example — it holds four keys at import, so `clear()` would be wrong
anyway and restoring it needs a snapshot-and-diff that costs more than it buys.
It is named by the diagnostic, not silent.

### 3b. `conftest.py` — `_the_workspace_is_never_the_repository` (new, session autouse)

`WORKSPACE_ROOT` moves off the repository for the whole session, in the settings
object and in the environment. This is the eight files nobody could see:

```
test_a_moonshot_reaches_the_queue    test_grouped_aggregate_channel
test_chart_artifacts                 test_health_says_what_is_degraded
test_consent                         test_multi_series_chart_grounding
test_fragment_runtime                test_step_provenance_gate
```

They reach the store through an engine, so
`test_every_file_that_writes_projects_isolates_the_workspace` — which reads
source for a call to `upsert_project` — has nothing to flag.

**SESSION scope, and per-test would have been WRONG.** An opt-out file shares one
database across its tests today, exactly as it shares the real one. Moving the
root per test hands each of its tests an empty database and breaks files that are
not broken. This changes WHERE they write and nothing else.

**MEASURED, full suite into a clean worktree, with and without:**

```
                                   WITHOUT              WITH
backend/.labrynn/labrynn.db        331,776 bytes        NOT CREATED
backend/workspace/                 2 project dirs       0
backend/.labrynn/checkpoints.db    544,768 bytes        544,768 bytes   <- UNCHANGED
```

**Two of three stop. The third does not, and §3f says why and whose it is.**

### 3c. `conftest.py::temp_workspace` — the eager `init_db()` is GONE

One line. `connect()` does it (§2).
`test_the_isolating_fixture_leaves_a_usable_database` is the behavioural check
that the claim still holds — write a row, read it back — and its *Mutant:* note
is rewritten, because the comment is the specification.

### 3d. `test_tests_do_not_touch_the_real_database.py` — one new test

`test_a_test_that_took_no_fixture_at_all_is_still_off_the_real_database`. It takes
no fixture, calls nothing, isolates nothing — the weakest possible caller, so if
it passes no arrangement of fixtures can be worse off. *Mutant:* delete the
session fixture and it fails on `backend/.labrynn/labrynn.db`.

### 3e. The self-reporting half

`LABRYNN_LEAKWATCH=1 pytest ...` prints, in the terminal summary, every `app.*`
global and cache a test left dirty and **the first test that dirtied it** (the
table in §2 is its output).

**It reports at the terminal summary and not from the teardown, and that is not a
style choice.** pytest captures stdout per test and shows it only for a FAILING
one, so a diagnostic printed from a teardown is invisible in exactly the case it
exists for — a test that passes and leaves something behind. I wrote it the other
way first and read "no leaks" off a run that was hiding them. Same defect class as
a guard reading a value nobody writes; caught by running it, which is the only
reason it is not in the shipped file.

### 3f. THE 492 MB ITEM — FOUND, AND IT IS NOT REACHABLE FROM A FIXTURE

I ran a per-test size watcher over the whole suite. Exactly one test grows the
repository's `checkpoints.db`:

```
tests/test_agent_loop_wiring.py::test_deterministic_graph_still_runs_with_no_model_configured
    backend/.labrynn/checkpoints.db   0 -> 4,096     (544,768 after the WAL
                                                      checkpoints at process exit)
```

The cause is **`app/engines/orchestrator.py:1090`**:

```python
orchestrator = LabrynnOrchestrator()      # module level
```

Its constructor calls `_build_checkpointer()`, which opens
`state_root()/"checkpoints.db"` **at import** — during collection, before any
fixture can exist — and holds that connection open for the session. Confirmed
directly: `python -c "import app.engines.orchestrator"` in a clean worktree
produces `.labrynn/checkpoints.db`. Every graph run then goes down that
already-bound connection, to the operator's real path, regardless of what any
fixture does to `WORKSPACE_ROOT` afterwards.

**No test-side change can fix this.** An import-time singleton that opens a
database is `app/`'s to fix — lazily construct the orchestrator, or resolve the
checkpointer per call as `store.db_path()` already does (`config.state_root`'s own
comment says exactly this: *"RESOLVED ON EVERY CALL, not frozen at import"* — the
store learned it and the checkpointer did not). Owner:
`app/engines/orchestrator.py`.

---

## 4. THE FAILURES, EACH ATTRIBUTED TO A FILE IN `app/`

All five reproduce alone at `e3feaa3`. None is pollution.

### (1) and (2) — `app/engines/agent_loop.py:9574` — STILL RED

```
tests/test_integration_wiring.py::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
tests/test_integration_wiring.py::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
```

Reproduced outside pytest. `_execute("test_hypothesis", ...)` returns `ok=False`:

> `test_hypothesis does not match the pre-registered controls: it registered
> ['tier'], but this call holds fixed []. Run the registered adjusted test, or
> record a new hypothesis before testing a different adjustment set.`

The guard at `agent_loop.py:9574` **refuses the mismatched call**, which pre-empts
the entire path both tests are about: no test runs, so `app/engines/adjudicate.py`
never returns `test_mismatch`, so `blocking_adjudications()` is empty and
`VERDICT: TEST_MISMATCH` never reaches the observation. Either the refusal should
let the registered test run and let `adjudicate` say `test_mismatch`, or the
product moved and these two tests describe the old contract. **A product call,
not a hygiene call.** Owner: whoever landed the pre-registered-controls guard.

### (3) — `app/engines/agent_loop.py`, `_STRUCTURED_FALSIFIER_PROPERTY` (line 3567) — STILL RED

```
tests/test_prompt_compression.py::test_every_schema_property_survives_compression   KeyError: 'type'
```

Measured, both schemas in one process:

```
ACTION_SCHEMA["properties"]["falsifier"]     {"type": "string", ...}
compressed_action_schema(...)["falsifier"]   {"anyOf": [{"type": "string"},
                                                        {"type": "object", ...}]}
```

The `KeyError` is the test's reader meeting an `anyOf` it cannot parse, and by the
test's own doctrine ("widening is not removing") the compressed form is fine.
**But the asymmetry underneath it is not.** The compressed schema admits the
structured object falsifier and **the flat `ACTION_SCHEMA` does not**, so a model
on the non-compressing path that emits the structured form has it dropped by a
validating provider — verbatim the defect this test's own docstring was written
to prevent ("empty while the model believed it had sent them"). Fix only the
reader and the asymmetry survives; fix only the flat schema and the `KeyError`
survives. **Both need doing, and neither is in `tests/` alone.** Owner:
`app/engines/agent_loop.py`.

### (4) and (5) — INTRODUCED BY THE PREVIOUS ROUND'S CONFTEST FIX — NOW GREEN

```
tests/test_sandbox_denies_secrets_and_ledger.py::test_the_ledger_database_cannot_be_read
    sqlite3.OperationalError: table findings has 5 columns but 2 values were supplied
tests/test_sandbox_denies_secrets_and_ledger.py::test_the_ledger_database_cannot_be_written
    sqlite3.OperationalError: table gate_results has 5 columns but 2 values were supplied
```

The test builds its own stand-in ledger:

```python
conn.execute("CREATE TABLE IF NOT EXISTS findings (id TEXT, payload TEXT)")
conn.execute("INSERT INTO findings VALUES ('f1', 'a real measured finding')")
```

`IF NOT EXISTS` is a no-op once `init_db()` has created the real five-column
`findings` at that path — exactly what `temp_workspace` started doing last round.
**These two were neither pre-existing nor pollution: they were the cost of the
eager `init_db()`, and removing it (§3c) removes them.**

I leave a note rather than only banking the win, because the test is still
order-fragile: it passes only while nothing has initialised the real schema
first. The durable form builds the real schema and inserts named columns
(`findings` needs `run_id` and `project_id`, both `NOT NULL`). A strengthening,
not a weakening, and the follow-up I would take next.

### AT TODAY'S HEAD, FIVE MORE — AND THEY ARE NOT MINE

The `b19bea2` run (§6) shows 8 failures: the three above plus

```
tests/test_promoted_tools_replay.py::test_the_three_measuring_tools_promote_and_then_run[...]   x2
tests/test_promoted_tools_replay.py::test_a_replayed_test_reads_the_new_data_and_not_the_old_answer[...]   x2
tests/test_source_nodes.py::test_a_redirect_is_refused_because_the_request_carries_a_key
```

**Verified on a CLEAN `b19bea2` worktree with none of my changes: all five fail,
alone, 5 failed / 41 passed.** They arrived with the three commits that landed
while I worked — `test_source_nodes::test_a_redirect_is_refused_because_the_
request_carries_a_key` is `b19bea2`'s own test. Owners: those commits.

---

## 5. THE 70 REDUNDANT HAND-RESETS — RE-MEASURED, AND DELIBERATELY NOT DONE

The brief carried 72 / 66 / 6 / 8 from the previous round. **Those numbers have
moved and I report mine rather than averaging them with anyone's.** Re-measured
over the 290 test modules at `e3feaa3`:

```
                                          previous round     e3feaa3
reset `_INITIALISED` by hand                    72              76
call `init_db()` by hand                         —              71
fixture AND hand reset  (now redundant)         66              70
fixture, touches store, NO reset (the bug)       6               7
touches store, never takes the fixture          16              19
  ...and never resets either                    10              13
```

The thirteen that take neither — the eight named in §3b plus `test_adjudicate`,
`test_affordances`, `test_context_engine`, `test_gate_scope`,
`test_subagent_parity` — are covered by the session fixture now.

**The "five that are not the canonical idiom", read individually as instructed.**
Nothing load-bearing hides among them:

```
test_pipeline_provenance.py:26                  setattr(store, "_INITIALISED", False, raising=False)
test_the_prompt_carries_what_was_built.py:33    ... raising=False
test_workspace_state.py:19                      ... raising=False
test_research_routes_are_gated.py:51            setattr(store, '_INITIALISED', False)   <- single quotes
test_credentials_die_with_workspace.py:18       prose, in a docstring
test_the_flow_record_spans_a_run.py:113         prose, in a docstring
```

Three `raising=False`, one single-quoted, two sentences. **A `grep -v` on the
canonical spelling would have missed four real resets and deleted two
docstrings** — which is the warning I was given, and it was right.

**I did not do the deletion, and the reason is a measurement rather than
caution.** After §3c the fixture no longer calls `init_db()`, so the 71
hand-written `init_db()` calls are now the *only* eager `executescript` left —
that is the whole remaining payoff, and it is real. But it is a 70-file diff on a
worktree three builders are editing, and the previous round's own rule applies
with more force than when it was written: **if anything moves, you want to know
which edit moved it.** The fixture change had to be proven first. The deletion is
mechanical, it is now provably safe (nothing anywhere READS `_INITIALISED`;
`connect()` initialises), and it should be its own commit on a quiet tree.

---

## 6. BEFORE AND AFTER — and the honest note on contention

All runs: full suite, `-q -rf --tb=line -p no:cacheprovider`, same venv, same
machine, in **detached worktrees** — never the shared working tree.

```
BEFORE   e3feaa3, unmodified
         5 failed, 5911 passed, 33 skipped, 5 xfailed        3,052 s
AFTER    e3feaa3 + §3 (first form)
         3 failed, 5914 passed, 33 skipped, 5 xfailed        1,126 s
FINAL    e3feaa3 + §3 as shipped
         3 failed, 5914 passed, 33 skipped, 5 xfailed        1,051 s
HEAD     b19bea2 + §3 as shipped
         8 failed, 6062 passed, 33 skipped, 7 xfailed        2,291 s
           - 3 are the FINAL three, unchanged
           - 5 arrived with today's three commits and fail alone on a CLEAN
             b19bea2 worktree with none of my changes (verified separately)
```

**The +3 passes at `e3feaa3` are accounted for exactly**, which matters more than
the totals: 5,911 + 2 (the sandbox pair, §4) + 1 (the new guard, §3d) = 5,914.
**No test that passed before fails now**, across 5,952 tests and three fixture
changes, one of which moves the workspace root for every test in the suite.

**CONTENTION, stated rather than buried.** During the BEFORE run, `wmic` showed
**two other builders running full suites** (`pytest tests/ -q` and `pytest tests/
-q -p no:randomly`) plus targeted runs, CPU pegged at 100%; the run sat at 56%
for twenty minutes. **The 3,052 s is NOT a timing measurement and must not be
quoted as one** — it is the wall clock of a contended run, recorded only so the
failure counts beside it have a provenance. The AFTER and FINAL runs had a
quieter machine; the HEAD run shared the box with my own watcher run. **The
failure counts are comparable across all four; the seconds are not, in either
direction, and I am not going to present a 3× that belongs mostly to other
people's processes as a result of my change.**

The one timing pair I half-trust, because both halves ran under similar load:

```
45 files / 803 tests, clean worktree      803 passed in ~177 s
45 files / 803 tests, with the fix        803 passed in ~180 s, 0 leaks reported
```

i.e. **no measurable cost.** The reset disappears into the noise; the `init_db()`
saving is real but smaller than this machine can resolve with anyone else on it.

**Gate 1:** `test_no_benchmark_vocabulary_reaches_the_model.py` **green** against
the final files at `b19bea2`, together with `test_code_lines_helper`,
`test_api_surface_counts` and the database guards — 33 passed.

---

## 7. WHAT I COULD NOT VERIFY

1. **I could not reproduce the pollution set I was sent to fix**, and I report
   that as the finding rather than hunting until something broke. What I removed
   is a measured leak with a loaded gun in it (§2), not a reproduced failure. If
   somebody has a pollution case that survives in a CLEAN worktree at a NAMED
   COMMIT, it is a different mechanism from the sixteen globals above and I have
   not seen it.
2. **`checkpoints.db` is found but not fixed.** §3f names the line. My fixture
   does not stop it and no fixture can; I did not change `app/`.
3. **No trustworthy timing for the fixture change.** §6. The measurement to take
   on a quiet machine: the same 3–4 store-heavy files, N=3 alternating, the fix
   reverted and reapplied between runs rather than compared across different file
   sets — and taken together with the 70-file deletion, since that is the other
   half of the same `executescript` count.
4. **I did not measure the provenance of the existing 643 MB** and deleted none
   of it. I measured what the suite adds.
5. **The environment half of §3b is unmeasured.** Exporting `WORKSPACE_ROOT` so a
   child process inherits the isolation is correct on its own terms — a child
   does not inherit an attribute — but it changed nothing I could measure, since
   the case I added it for turned out to be the in-process singleton in §3f. It
   is in the file with that said plainly beside it, not dressed up as a fix.
6. **`test_every_file_that_writes_projects_isolates_the_workspace` now guards a
   condition that cannot occur.** I left it — it documents the intent and still
   fails usefully if the pattern returns somewhere the session fixture does not
   cover. Naming it rather than deleting it, per the standing rule.

**Why:** the expensive thing was never the red tests. It was that "probably
pollution" had become a sayable sentence, and it is the same sentence that let
`no such table: findings` live for three rounds. The fix for that is not a
greener suite. It is that the suite now runs in a tree whose name can be written
down, that nothing survives a test that the next test can see, and that when
something does survive, `LABRYNN_LEAKWATCH=1` prints its name instead of costing
somebody a round.

**Leaves behind:**
- **Zero cross-file pollution.** All five failures at `e3feaa3` reproduce alone;
  the growing list was three builders in one worktree.
- The mechanism, measured: **sixteen process globals and lru_caches**, of which
  `_INITIALISED` is the only one that crashes rather than lying — plus the
  collection-time import order that lets a NEW file break an EARLIER test.
- **5 → 3 failures, 5911 → 5914 passes at `e3feaa3`; nothing newly red**, across
  four full-suite runs in detached worktrees.
- Two files changed, both in `tests/`. **Nothing under `app/` touched.**
- The suite stops writing `backend/.labrynn/labrynn.db` (331,776 B → 0) and
  `backend/workspace/` (2 dirs → 0).
- **The 492 MB `checkpoints.db` traced to one line** —
  `app/engines/orchestrator.py:1090`, a module-level singleton that opens a
  database at import — and to the one test that drives it. Not fixable from
  `tests/`.
- Three `app/` failures attributed at `e3feaa3` (two to `agent_loop.py:9574`, one
  to the flat-vs-compressed `falsifier` asymmetry), two closed here, and five more
  at `b19bea2` shown to belong to today's commits.
- `-p no:randomly` is a **no-op**; `pytest-randomly` is not installed and order
  was always deterministic.
- The 70-file deletion re-measured (70, not 66), the odd spellings read one by
  one, proven safe, deliberately NOT done in this change.
