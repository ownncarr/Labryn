# BUILD_STATEDIR — operational state leaves the room the agent is standing in

BUILDER-B1. Base commit **`95f2121` on `main`**, clean tree at start
(`git status --porcelain` empty). Every number below names the code it ran
(Standing Order 4). Driven by `backend\.venv\Scripts\python.exe`.

Two defects, both located by the user's QA:

1. `llm_observed_capabilities.json` and `llm_observed_windows.json` are written
   **inside `WORKSPACE_ROOT`** — the directory the agent lists, reads, writes
   and runs sandboxed scripts inside.
2. `config._user_state_dir()` can be un-creatable, and `state_root()` then
   **raises** instead of degrading.

---

# PART 0 — GATE 3, WRITTEN BEFORE THE CODE

Written into this file before `config.py` or `capabilities.py` were edited.
`git log`/mtime support the ordering: this file exists as a Gate-3-only stub
first and the code edits follow it.

## 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Yes, twice, and neither sentence contains a benchmark noun.

**User A — the analyst whose own script ate the harness's memory.** She points
Labrynn at a project directory and asks it to clean and chart a CSV. Labrynn
writes `clean.py` into the workspace and runs it in the sandbox. That script is
model-authored, its cwd is `WORKSPACE_ROOT`, and the two JSON stores are
siblings of her project folder. A glob as ordinary as `for p in
Path(".").glob("*.json"): json.load(p)` reads them; a "tidy up the outputs"
step she asked for herself — `for p in Path(".").glob("*.json"): p.unlink()` —
deletes them; a script that writes `{"": {}}` over one corrupts it. The
capability store losing a row costs one wasted call. The **window** store is
different: `smallest_rejected_prompt_tokens` only ever comes DOWN, so a
script that writes `4096` there has permanently and silently downgraded every
future run on that endpoint, and nothing in the product will ever raise it
again (BUILD_WINDOW PART 9.5 — the ceiling has no TTL). She would file that as
"it got slower and dumber after Tuesday and I can't tell why".

**User B — the operator on a locked-down host.** Runs the service under a
system account with no `HOME` it may write, or in a container where
`/root/.local` is read-only, with `LOCALAPPDATA` and `XDG_STATE_HOME` unset.
`_user_state_dir()` returns `~/.local/state/labrynn`, `mkdir` raises
`PermissionError`, and `state_root()` propagates it out of `store.connect()` —
so the product does not start, over a directory it only wanted for a cache of
its own. He would file "Labrynn crashes on boot with PermissionError on a path
I never configured".

Neither user has heard of a benchmark. Defect 2 is MASTER's own: the relocation
that fixed the corpus loss introduced a hard dependency on a directory it never
checked it could create.

## 2. What does this still REFUSE?

This build RELAXES one thing — a hard failure becomes a fallback — so naming
what still refuses is the whole of Gate 3 question 2.

1. **It still refuses to put state in the workspace when the per-user directory
   works.** The fallback is reached only after a real `mkdir` attempt raised.
   There is no flag, no preference and no env var that selects the workspace
   while the per-user directory is writable.
2. **It still refuses to fall back SILENTLY.** The degraded path logs at
   WARNING, naming the directory it could not create, the exception, and the
   directory it used instead; and `resolve_state_root()` returns that reason as
   a value, the way `detect_window` returns `(window, why)`. A silent fallback
   would put the corpus back in the repo without saying so, which is the exact
   set-up for the incident this directory move exists to prevent.
3. **It still refuses to relocate a REPOINTED workspace.** Only the untouched
   default moves to the per-user directory. A test that points `WORKSPACE_ROOT`
   at a tmpdir still gets its own sibling `.labrynn`, because that coupling is
   how every test in this suite gets its own database.
4. **It still refuses to leave two copies of a store.** The JSON migration
   MOVES; it does not copy. Two copies means one becomes the truth and the
   other rots into a plausible-looking lie.
5. **It still refuses to overwrite state that is already at the destination.**
   If both the legacy and the new path exist, the NEW one wins and the legacy
   file is left exactly where it is, untouched, for a human to look at. A
   migration that deletes what it did not understand is how the corpus incident
   happened.
6. **It still refuses to let a store failure break a run.** Every new path is
   inside the existing never-raises envelope: an unmovable file, an unwritable
   state root and an unreadable store all degrade to "resolve from the
   catalogue", which is what a machine with no store does anyway.

## 3. Would this exist if the model were better?

**Yes. This is harness, and defect 1 is the case where a BETTER model makes it
WORSE.** A more capable model writes more ambitious scripts, globs wider, tidies
up after itself more thoroughly, and is therefore more likely — not less — to
reach a JSON file sitting next to the project it was asked to work on. The
protection cannot be a prompt ("do not touch my files"): the sandbox executes
arbitrary code the model wrote, so the only thing that holds is the file not
being in reach. Defect 2 is not about the model at all; a filesystem permission
is not something a model can be smart about.

## THE FREQUENCY RULE, applied honestly

`LOOP.md` outranks all three gates with *"frequency, measured, before
capability"*. I did not measure how often a generated script has touched these
two files, and the corpus that could have answered it was destroyed on
2026-09-20.

**The rule does not apply here, and saying why matters more than the exemption.**
Frequency gates NEW CAPABILITY — do not build an engine for a class that never
occurs. This builds no capability: it is one expression changed in two path
helpers, and the product has strictly less surface afterwards. The relevant
prior is not a frequency, it is that this project has already lost a 255-run
corpus to exactly one command run in exactly the directory in question, and a
sandboxed script is a less careful operator than the agent who ran that `rm -rf`.

---

# PART 1 — DEFECT 1: THE TWO STORES LEAVE THE WORKSPACE

## What the workspace actually is, verified rather than assumed

`app/engines/sandbox.py:167` — `self.workspace_path = workspace_path or
settings.WORKSPACE_ROOT`; `:325` — `cwd=str(self.workspace_path)`.
`orchestrator.py:688` and `grpc_services/sandbox_service.py:19` both construct
`ExecutionSandbox()` with NO argument. So generated code runs as a child
process whose **cwd is `WORKSPACE_ROOT` itself**, and both stores were direct
children of that directory. `Path(".").glob("*.json")` in a script the model
wrote is all it took.

## The change

    _observed_path() : settings.WORKSPACE_ROOT / "llm_observed_capabilities.json"
                    -> state_path("llm_observed_capabilities.json")
    _windows_path()  : settings.WORKSPACE_ROOT / "llm_observed_windows.json"
                    -> state_path("llm_observed_windows.json")

`config.state_path(name)` is `state_root()/name`, and it MOVES an existing
`WORKSPACE_ROOT/name` into place the first time it is asked. One helper rather
than two copies of the same three lines, for the reason this codebase keeps
paying for: the enumerations that stop agreeing are the worst bugs in it.

**Why `shutil.move` and not `os.replace`:** `LABRYNN_STATE_DIR` exists so an
operator can put state on another disk, and `os.replace` across filesystems
raises. **Why move and not copy:** two copies means one silently becomes the
truth and the other rots into a plausible-looking lie. **Why it never
overwrites:** if something is already at the destination it WINS and the legacy
file is left exactly where it is — a migration that deletes what it did not
understand is the shape of the corpus incident.

`from app.config import settings` became `import state_path`: `settings` had no
other use left in the module, and leaving it imported is how the old expression
gets written again by the next person.

## The store this was really about

A capability row is re-learned on the next provider rejection, at the cost of
one call. `smallest_rejected_prompt_tokens` is not: it only ever comes DOWN, it
has no TTL (BUILD_WINDOW PART 9.5 says so in as many words), and it is paid for
with a FAILED RUN. A generated script that writes `4096` into that file — or a
tidy-up that deletes it while a real bound is only half-learned — is a silent,
permanent downgrade of every later run against that endpoint, with no signal
anywhere that it happened.

# PART 2 — DEFECT 2: THE DEFAULT STATE DIR DEGRADES INSTEAD OF CRASHING

`resolve_state_root() -> (Path, str)`, and `state_root()` is now
`resolve_state_root()[0]`. The shape is `detect_window`'s, deliberately: a
resolver that picks between layers returns the layer it picked, because a
caller that sees only the answer cannot tell a configured value from a
fallback.

The per-user `mkdir` is now inside a `try`. It doubles as the writability
probe, which is why the happy path costs nothing extra. On `OSError`:

* the root becomes the sibling `.labrynn` beside the workspace — the behaviour
  before the move, still outside `WORKSPACE_ROOT`;
* `why` names the directory it could not create, the exception type and the
  message, and says it degraded;
* the same sentence is logged at **WARNING**, once per distinct reason
  (`_WARNED_STATE_REASONS`), because `state_root()` is called on every
  `connect()` and a per-call warning is a warning people filter out.

Measured, driven by `backend\.venv\Scripts\python.exe`:

    WARNING labrynn.config: Labrynn state: per-user state directory
    ...\blocker\state could not be created (FileExistsError: [WinError 183]
    Cannot create a file when that file already exists: ...\blocker);
    degraded to the workspace sibling -- state is now at ...\.labrynn

**Why it may not be silent.** With the DEFAULT workspace the sibling is
`backend/.labrynn` — the directory an `rm -rf` destroyed a 255-run corpus in. A
fallback that arrived there quietly would rebuild the exact conditions of the
incident this relocation exists to prevent.

`ponytail: creatability is the probe. An EXISTING but read-only directory still
passes and fails later at the database. Probe with a real write if that is ever
measured.`

---

# PART 3 — THE PROOFS, EACH ONE RUN

`backend/tests/test_operational_state_is_out_of_the_agents_reach.py`, **18
tests, all green**, driven by `backend\.venv\Scripts\python.exe`.

| Claim | Test |
|---|---|
| both stores resolve outside the workspace | `test_the_store_does_not_resolve_inside_the_workspace[capabilities/windows]` |
| an existing file MIGRATES, is not recreated, one copy remains | `test_an_existing_store_moves_rather_than_starting_fresh` (4 cases: 2 stores x 2 domains) |
| a file already at the destination wins; the legacy is left for a human | `test_a_store_already_at_the_destination_wins_and_the_legacy_is_left_alone` |
| a sandboxed relative path reaches neither | `test_a_generated_script_cannot_read_or_delete_the_stores` |
| a learned bound survives the sweep that used to delete it | `test_the_bounds_a_store_holds_are_unreachable_by_the_same_relative_paths` |
| test isolation survives the move | `test_two_repointed_workspaces_get_two_different_stores` |
| a writable per-user dir is still chosen, and named | `test_a_writable_per_user_directory_is_chosen_and_named` |
| an un-creatable one degrades, says which and why, and still works | `test_an_uncreatable_per_user_directory_degrades_to_the_sibling_and_says_so`, `test_the_degraded_start_still_records_a_window_bound` |
| the move is content-blind | `test_the_relocation_does_not_depend_on_what_the_file_contains`, `test_the_migration_never_looks_at_the_bytes_it_moves` |
| the old expression cannot come back | `test_no_writer_in_the_module_still_points_at_the_workspace` |

**THE SANDBOX PROOF RUNS THE SCRIPT; IT DOES NOT READ THE PATH.** A real
subprocess with `cwd=WORKSPACE_ROOT` executes the two shapes a generated script
actually produces — glob every JSON below the current directory, read each one,
delete each one — and the test asserts (a) the only file it reached was the
project's own `results.json`, and (b) both stores are still there with their
contents unchanged. The companion test drives the REAL recorder: record a
40,000-token refusal, run the sweep, read the bound back. Before the move the
sweep took the file and the endpoint's learned ceiling with it.

**THE ISOLATION PROOF IS EXECUTION, NOT THE DOCSTRING'S WORD.** Two repointed
workspaces each record a refusal; the test asserts the two paths differ, that
each is inside its own tmpdir, that neither is the shared store, and that
neither file contains the other's model id. (First draft used model ids "a" and
"b" and passed for the wrong reason — both substrings match `observed_at` and
`provider`. Fixed to `corm-alpha` / `fathom-beta`.)

**THE UNWRITABLE-DIRECTORY PROOF DOES NOT WEAKEN THE INVARIANT IT SITS BESIDE.**
`test_the_default_workspace_keeps_its_state_outside_the_repository` is
untouched and still passes: with the default workspace and a writable per-user
directory, state is outside the repository. The fallback is a SEPARATE
parametrised pair on a workspace the resolver is made to treat as the default
(`monkeypatch` on `config._DEFAULT_WORKSPACE`) — because a test that genuinely
left the workspace at the default would, on the degraded path, create
`backend/.labrynn` in the repository: writing into the tree this suite forbids,
and into the exact directory whose deletion destroyed the corpus.

## And one migration that was not synthetic

The first real run of `_observed_path()` in the shared tree moved the
accumulated live stores out of `backend/workspace/`:

    C:\Users\Admin\AppData\Local\Labrynn\state\llm_observed_capabilities.json  (500 B)
    C:\Users\Admin\AppData\Local\Labrynn\state\llm_observed_windows.json       (407 B)

Contents intact and recognisably the ones BUILD_WINDOW PART 7 recorded —
`openrouter/openai/gpt-oss-120b@https://openrouter.ai/api/v1`,
`largest_accepted_prompt_tokens: 19435` — with their original mtimes (10:31 and
15:02), which is what a MOVE leaves and a recreation does not.
`backend/workspace/` now holds no `llm_observed_*.json`.

# PART 4 — GATE 2, TWO DOMAINS SHARING NO VOCABULARY

* **a saffron drying-shed ledger** — corm, stigma, coupe, mancha, threads.
* **a submarine-cable splice log** — armour, splice kit, repair ship, grapnel,
  fathoms.

Neither is any benchmark's and the pair is on none of the 28 excluded pairs.

**What the second domain proves HERE, specifically.** This is a RELOCATION, so
the property that must hold is that it is **content-blind**: `state_path` is a
path change and a file move, and a move that parsed its payload could refuse
one file and carry another.
`test_the_relocation_does_not_depend_on_what_the_file_contains` asserts the two
corpora produce identical outcome tuples (destination, legacy-gone,
contents-preserved), and `test_the_migration_never_looks_at_the_bytes_it_moves`
carries a payload no reader in the product would accept — "-- not json at all --"
— proving the move never looked, while the loader's existing guard still turns
it into "no store" rather than a crash.

# PART 5 — WHAT IS STILL REACHABLE FROM INSIDE THE SANDBOX

Stated because the honest answer is "less, not nothing".

1. **Everything under `WORKSPACE_ROOT/<project>/`** — `data/`, `reports/`,
   `runs/` (`run_log.py:90`), `plots/`, `state/` (the sandbox's own
   `save_state`/`load_state` checkpoints). **This is correct.** It is the
   user's data and the agent's own scratch; the agent is supposed to reach it.
2. **`WORKSPACE_ROOT/models`** (`app/engines/capabilities.py:1957`) — a model
   cache, not mine, and arguably fine where it is.
3. **Both JSON stores by ABSOLUTE path.** The move puts them beyond a RELATIVE
   reach, which is exactly the claim `.gitignore` makes and no more.
   `sandbox.deny_paths()` is an explicit three-entry deny list — `.env`,
   `.env.example`, `store.db_path()` — so the audit-hook guard does not cover
   the two JSONs, `checkpoints.db`, the prefix/KV cache or the artifact store
   either. **Recommended and NOT done here** (`sandbox.py` is not my file, and
   another builder holds that tree today): make `deny_paths()` return
   `state_root()` itself rather than enumerating three files under it — a
   one-line generalisation that closes all of them at once and cannot fall
   behind the next store somebody adds.
4. **`backend/.env` is already denied by name**, and stays denied.

# PART 6 — FILES, AND WHAT THE MEASUREMENTS RAN AGAINST (Standing Order 4)

Changed, all mine:

* `backend/app/config.py` — `resolve_state_root()`, `state_path()`,
  `_WARNED_STATE_REASONS`, `state_root()` reduced to the tuple's first element.
* `backend/app/engines/llm/capabilities.py` — the two path helpers, and the
  `settings` import replaced by `state_path`.
* `backend/app/engines/llm/README.md` — one line; the resolution order named
  the old location, and in this codebase the prose is the specification.
* `backend/tests/test_llm_hardening.py` — `_write` now asks the module where
  its own file is instead of rebuilding the path from the temp workspace.
* `backend/tests/test_operational_state_is_out_of_the_agents_reach.py` — new.

`client.py` did not need to move with the store: it reaches both stores only
through `capabilities.record_*`, never by path.

**NOT TOUCHED:** `run_graph.py`, `agent_loop.py`, `scripts/*` (BUILDER-B2 holds
those and has uncommitted work in them in this same tree), `objective.py`,
`antihallucination.py`, `conclude.py`, `partial_report.py`, `distill.py`,
`prompt_compiler.py`, `api/*`, `frontend/*`, `sandbox.py`, the ENGINE
`capabilities.py`.

**NOT "FIXED", ON INSTRUCTION AND ON THE EVIDENCE:**
`langgraph.checkpoint.sqlite`. It imports here — `SqliteSaver` — so a service
reporting `ModuleNotFoundError` for it is running under a python that is not
`backend/.venv`. The existing fallback already logs a warning naming the
interpreter. Left exactly as it is.

**Base commit `95f2121`; everything measured against the working tree, then
committed as `feb8a9b` (six files: `config.py`, `llm/capabilities.py`,
`llm/README.md`, `test_llm_hardening.py`, the new test, this ledger). The tree
is SHARED.** BUILDER-B2 has
uncommitted edits to `run_graph.py` and `scripts/benchmarks/run_artifact.py` in
it, and HEAD moved to `7c41f00` while I worked. So the scoped regression below
exercises MY files and is attributable; a whole-suite number from this tree
would not be.

**Corpus: 89 runs / 1,444 `run_nodes`, and I added none of them.** The brief
expected 87 / 1,304. The most recent row in `runs` finished at **09:34:19** and
my first execution in this tree was at **15:07**, so the two extra runs and the
140 nodes predate this build. Every test here repoints `WORKSPACE_ROOT` at a
tmpdir, no run was executed, and no provider call was made — which also means
**nothing in this ledger is a claim about model behaviour**, so
`describe_active_model()` is not quoted: there was no completion to make its
`is_mock` field meaningful.

# PART 7 — `_WRITE_LOCK` STILL COVERS ALL FOUR WRITERS

BUILDER-Z1's finding stands and nothing in this build weakens it: every writer
is read-modify-write over a JSON file, `os.replace` prevents a half-written
file but not a LOST UPDATE, and that is survivable for a capability demotion
and not for a window shrink.

Checked by parsing the module rather than by reading it — every function whose
body contains a `_save_json` / `_save_observed` call, and whether it holds the
lock:

    record_unsupported       writes; holds lock: True
    record_supported         writes; holds lock: True
    _record_bound            writes; holds lock: True   (both bounds route here:
                                                         record_prompt_accepted,
                                                         record_prompt_rejected)

The lock wraps the load-mutate-save triple, and `_windows_path()` /
`_observed_path()` are called INSIDE it on the save, so the migration cannot
interleave with a write of the same file.

**One new race, named rather than hidden, and it is a lost read not a lost
update.** A READER (`observed_window` -> `_load_windows`) resolves the path
outside the lock. If it resolves at the exact moment a writer is performing the
one-time `shutil.move`, it can see neither file and fall back to "no store" —
which is the documented behaviour for an absent store, returns the caller's
candidate window unchanged, and is correct on the next call. It costs one
skipped clamp during a single migration, once per installation. A lock around
the move would buy nothing a retry does not, so there is not one.

# PART 8 — THE COST

`_observed_path()` + `_windows_path()`, 200 iterations, populated store,
`backend\.venv\Scripts\python.exe`:

    both paths together, ms:  median 0.747   max 2.005

They used to be a `Path` join, i.e. free. The cost is `state_root()`'s
`mkdir(exist_ok=True)` + marker `exists()` and `state_path`'s two stats,
resolved per call ON PURPOSE — the alternative is caching, and caching this
expression is precisely what broke workspace repointing the last time somebody
tried it (the cascade-delete test that expected one plan and found three
hundred and twenty). Against provider calls measured in seconds, and a handful
of resolutions per turn, this is not worth a cache that has already failed
once.

# PART 9 — THE REGRESSION, AND THE RUN THAT WAS ABANDONED

Everything below was driven by `backend\.venv\Scripts\python.exe` against the
**working tree**, base commit `95f2121`.

**Attributable — every consumer of the two stores and of `state_root()`:**

```
tests/test_operational_state_is_out_of_the_agents_reach.py   18 passed  (new, mine)

test_no_benchmark_vocabulary_reaches_the_model               7 passed   (GATE 1)

+ test_state_is_not_opened_at_import, test_llm_hardening,
  test_a_refused_prompt_is_a_measurement_not_an_accident,
  test_a_long_prompt_is_not_a_model_limitation,
  test_auth_error_is_not_a_schema_failure,
  test_a_rejected_tool_name_is_not_a_missing_capability,
  test_health_says_what_is_degraded,
  test_the_cache_is_never_a_place_a_claim_can_cite          206 passed

+ the 16 files touching state_root / checkpoints / db_path / the sandbox:
  agent_loop_wiring, an_artifact_is_registered_not_just_written,
  jsonl_mirror, memory_context_honesty, orchestrator_wiring,
  program_claim_key, reread_is_not_progress, resources, retriever,
  sandbox_containment, sandbox_denies_secrets_and_ledger, storage_seam,
  store_links, stream_contract, tests_do_not_touch_the_real_database,
  training_progress
                                        295 passed, 4 xfailed, 1 FAILED in 201s
```

**The one red is not mine, and it is not one of the three the brief named
either.** `test_resources.py::test_every_write_tool_the_loop_has_is_classified`
does `inspect.getsource(agent_loop.AgentLoop._dispatch)` and scrapes
`if tool == "..."` branches out of it. It found none. `agent_loop.py` is
**+226 lines modified in this shared tree by another builder** while the run
was in flight; my diff does not contain the string `agent_loop` or `_dispatch`
anywhere (`git diff <my four files> | grep -ci "agent_loop|_dispatch"` -> 0),
and I did not open that file.

**A whole-suite run was started and then ABANDONED rather than reported.** It
began over 167 files at 15:09 with only my edits and BUILDER-B2's in the tree.
Before it finished, `handoff.py` (+404), `agent_loop.py` (+226),
`model_session.py`, `novelty.py` and `baselines.py` all landed in the same
working copy. Its result would describe a tree that existed at neither end —
which is the exact reason BUILD_WINDOW's own correction gives for abandoning
one, and the reason ROADMAP records a phantom "cross-file pollution" that four
agents once triaged and that did not exist. The targeted runs above are scoped
to files that import what I changed, so they are attributable; that one would
not have been.

It was stopped at 50% (5 `F`s among ~3,600 dots, no names — `-q` prints them
only in the final summary, which a killed run never reaches). **Those five are
not identified and are not claimed as anyone's**, including as pre-existing.
The brief named three known reds (`test_prompt_compression::
test_every_schema_property_survives_compression` and two in
`test_integration_wiring.py`); nothing here confirms or refutes that count, and
the sixteen-file run above is the number to read instead.
