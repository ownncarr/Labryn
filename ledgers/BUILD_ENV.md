# BUILD_ENV — the Environment + Dependency Engine

BUILDER-9. Baseline `e3feaa3`. All measurements below were produced by
**executing** the code named, on this host, at that commit, working tree as
found. Nothing here is read off a docstring.

Owns: `app/engines/environment.py` (new),
`tests/test_a_failed_reproduction_names_its_cause.py` (new).
Touches `app/engines/sandbox.py`: **not at all.**

---

## PART 0 — WHAT THE SANDBOX ALREADY DOES, MEASURED

Harness: `ExecutionSandbox(workspace_path=<temp>)`, eleven probes, each a real
`execute_python` call. Verbatim results.

| probe | result |
|---|---|
| baseline `print` | success, 1.1 s, 52 MB |
| wall-clock ceiling (`sleep(30)`, cap 3 s) | **enforced** — killed at 3.0 s, `Process timed out after 3 seconds` |
| RAM ceiling (400 MB alloc, cap 128 MB) | **enforced** — killed, but `peak_ram_mb=192.4` against a 128 MB cap: the 20 ms sampler *notices*, it does not *cap*. The module says so itself. |
| deny list (`.env`, `.env.example`, `labrynn.db`) | **enforced**, all three `PermissionError`, and all three surfaced in `ExecutionResult.security_events` |
| spawn a non-guarded interpreter | **refused** — `denied-spawn: not the guarded interpreter: …\_b9venv\Scripts\python.exe` |

Those are real and they hold. Now the four measurements that decide this build:

| probe | result |
|---|---|
| **which interpreter runs the child** | `…\backend\.venv\Scripts\python.exe` — `in_venv: True`, and it is **the backend's own venv**, not a per-run one |
| **is that venv's `site-packages` writable from inside the sandbox** | `writable: True`, and the probe **actually wrote** `…\.venv\Lib\site-packages\_b9_probe.txt` and read it back |
| **filesystem outside the workspace** | fully open. Listed `~`, confirmed `~/.ssh` exists, **wrote and deleted a file in the home directory** |
| **network** | fully open. `DNS pypi.org -> 151.101.0.223`, `TCP 1.1.1.1:443 OK` |

And one fact that changes the shape of the whole task:

```
python -m pip --version   ->   No module named pip
```

**There is no pip in the interpreter the sandbox runs.** `uv` is on the
operator's PATH (`/c/Users/Admin/.local/bin/uv`); Node and npm are present;
`Rscript` and `julia` are **absent** on this host.

### What already exists in the repo, checked before designing

- `app/engines/dependency_graph.py` — a name collision only. It is about
  *columns in a dataset*, not software dependencies.
- `app/engines/recovery.py::classify` — real, and on a **different axis**: it
  answers *"may this tool call be retried?"* over four `ErrorClass` values. It
  never looks at a traceback. It is not a cause taxonomy, and I reuse it rather
  than restate it (see the mapping in Part 3).
- `app/api/workflows.py::_strip_source` — already reduces a traceback to its
  exception line for display. Different purpose; no overlap.
- No manifest parsing of any kind exists (`requirements.txt`, `package.json`,
  `DESCRIPTION`, `Project.toml`: zero hits outside comments).

So: nothing here has been built before. The `recovery.classify` near-miss is the
one that had to be ruled out by reading its axis, and it is ruled out.

---

## PART 1 — THE ISOLATION BOUNDARY, TODAY AND UNDER INSTALLATION

**Today, measured.** The boundary is: a wall clock, a sampled RAM/disk/handle
ceiling, a socket count, a per-project cwd, secrets stripped from the child's
environment, an audit hook that denies exactly three paths and refuses any
process that is not this same guarded interpreter. Everything else — the whole
filesystem including `~/.ssh`, the whole network, and the backend's own
`site-packages` — is **writable by model-authored code**. The module's own
docstring says this plainly, and every line of it measured true.

**Under `pip install`, the boundary does not merely widen — it stops existing.**
Two mechanisms, both measured, neither speculative:

1. **A package's install step is arbitrary code, and `site-packages` is
   writable.** A `setup.py` runs as the backend user with the open network and
   the open filesystem the probes above demonstrated.
2. **This is the one that settles it: an installed package escapes the guard by
   waiting.** The audit hook lives in the *child*. A file dropped into
   `…\.venv\Lib\site-packages\` is imported by the **parent** — the Labrynn
   backend — on its next start, where there is no hook, no deny list and no
   secret stripping. The `.env` the guard refuses today is a plain `open()` away
   tomorrow. Installing into the interpreter that enforces the boundary means
   the boundary can be edited by the thing it contains.

**And building a genuinely isolated env does not rescue it, because the guard
forbids using one.** Measured: the sandbox created a venv successfully, and then
refused to run it —

```
denied-spawn: not the guarded interpreter: …\_b9venv\Scripts\python.exe
```

That refusal is correct and I am not asking for it to be relaxed. But it means
**"isolated environment" and "guarded execution" are mutually exclusive under
this architecture.** You may have a second interpreter or you may have the
guard; today you cannot have both. The only spelling of "isolated env" the
sandbox permits is *the backend's own venv* — which is the opposite of isolated.

---

## PART 2 — THE DECISION

**I am not building the installer. I am building the detector, the classifier
and the attempt log.**

The user's own architecture is local-first and user-owned. Installing arbitrary
third-party code from a paper's repository into the interpreter that runs the
product is not a widening of the sandbox; it is a route by which the sandbox
stops being one, and the route is a single file write that the probes above
performed successfully. Milestone 5 does not need me to take it. M5 needs the
instrument, and a taxonomy over attempts Labrynn **declines** to make is still
that instrument — a run that stops at *"this needs `torch==1.9`, which is not
installed, and I will not install it"* is a **classified** failure with a named
next action, which is exactly what *"it didn't reproduce"* is not.

**What is deliberately not built, and when to add it:**

- **The installer.** Add it when there is a real OS boundary — a container, or a
  second OS user that owns `.env` and `.labrynn/` — *and* a per-run interpreter
  the guard is taught to accept. Both are prerequisites; neither is close.
- **Env caching.** There is no env to cache without an installer. This is not a
  simplification, it is an absence of subject matter.
- **A tool registration in `capabilities.py`.** Reachability is not mine and
  that file is off-limits. The engine is a pure module with no import-time
  effects; wiring it is one registration when MASTER wants it.

What *is* logged in place of installation attempts: **every declined install,
with the dependency, the manifest line that declared it, and the boundary that
refused it.** `Verdict.declined` is the bit that splits *"we could not"* from
*"we would not"*, so an M5 histogram can report both without conflating them.

---

## PART 3 — THE SEVEN CLASSES

Every verdict carries the **rule that fired** and the **exact evidence
substring** that decided it, so a classification can be argued with rather than
believed. Rules are applied in a fixed, published order; the order *is* part of
the specification, because three of the distinctions are ordering facts.

| # | class | the signal that distinguishes it | next action |
|---|---|---|---|
| 1 | `missing_dependency` | A name is **absent entirely**. `ModuleNotFoundError: No module named 'X'` **and** an `importlib.util.find_spec('X')` probe agrees it is absent; or R `there is no package called 'x'`; or Node `Cannot find module 'x'`; or Julia `Package x not found`; or a shell `command not found` / `is not recognized as an internal or external command`. | Name the dependency and the manifest line that declares it. **Do not install** — report it to the operator as a prerequisite, with the ecosystem so they know which tool installs it. |
| 2 | `version_conflict` | The name **resolves and the shape is wrong**. `ImportError: cannot import name 'S' from 'M'` or `AttributeError: module 'M' has no attribute 'S'` where a probe finds `M` **present**, with `importlib.metadata.version(M)` attached as evidence; or a resolver refusal (`ResolutionImpossible`, `conflicting dependencies`, `requires X, but you have X`); or an ABI break (`numpy.dtype size changed`, `undefined symbol:`). | Report **both** numbers — the version the manifest requires and the version actually installed — and ask the operator to pin. Never retry unchanged. |
| 3 | `os_incompatible` | Nothing installable would help. A missing module that is **POSIX-only stdlib** (`fcntl`, `pwd`, `grp`, `termios`, `resource`, `syslog`, `posix`) — checked *before* rule 1, which is what keeps these two apart; or `WinError 193`, `not supported on this platform`, `Exec format error`, a `.so` load failure on Windows. | Name the platform the method requires. Stop — this host cannot run it; it needs a different machine or a container, not a package. |
| 4 | `data_missing` | The absent thing is a **path, not a name**. `FileNotFoundError` / `No such file or directory` where the subject contains a path separator or a data extension (`.csv .tsv .parquet .h5 .json .nc .rds .xlsx .zip .gz`), `IsADirectoryError`, `EmptyDataError`, HTTP 404 on a fetch. Ordered **after** rule 1, because a missing binary also raises `FileNotFoundError`. | Name the exact path and what expects it, and route to acquisition. **This is F2b's failure**, and giving it a class of its own is the point: run 10 filed it as "cannot be reproduced". |
| 5 | `command_unclear` | **The process never reached the target's logic.** `SyntaxError` / `IndentationError` / `TabError` (raised at compile time, before line 1 runs); argparse `usage:` + `the following arguments are required` / `unrecognized arguments`; or the sandbox refused the attempt (`security_events` non-empty → also sets `declined=True`). | Ask for the exact command or entry point. This is a **harness or specification** gap, not a defect in the paper's code — do not debug the code. |
| 6 | `runtime_failure` | **The code ran and broke.** An exception that matched none of the above, or a resource ceiling (`Process timed out after`, `Peak RAM`, `Disk writes`, `open handles`) — the sandbox's own kill messages, which are attempt failures and not code defects. | For a ceiling: raise the named ceiling or reduce the work — the action names *which* ceiling. Otherwise: read the deepest frame; the environment is not the problem. |
| 7 | `result_mismatch` | **It succeeded and the number is wrong.** Exit 0, and an adjudication verdict reports the registered claim unmatched. The only class needing an input beyond the execution result. | Hand to `reproduce.adjudicate` — the failure is a *claim*, not an execution. Do not touch the environment. |

**Reused, not restated:** each class maps to an existing
`capabilities.ErrorClass` so the loop's existing refusal machinery
(`recovery.py`) keeps working instead of acquiring a second, disagreeing retry
policy — `missing_dependency`/`os_incompatible` → `CAPABILITY_UNAVAILABLE`,
`version_conflict`/`command_unclear`/`data_missing` → `RETRYABLE_MODIFIED`,
`runtime_failure` → `RETRYABLE_TRANSIENT`, `result_mismatch` →
`TERMINAL_PERMANENT`.

### The three distinctions the brief named, made checkable

- **missing dependency vs version conflict** is decided by a **probe**, not by
  the wording of the message: is the top-level name resolvable in this
  interpreter? Absent → missing. Present but the symbol or version is wrong →
  conflict. The probe is injectable, so the tests decide it without installing
  anything.
- **command unclear vs runtime failure** is the compile/run line. A
  `SyntaxError` is raised before the first statement executes; a `usage:` exit
  happens before `main()`. Both mean the harness did not produce a runnable
  invocation. Anything that got past that and raised is the code failing.
- **missing dependency vs data missing** is name-vs-path, and it is an
  **ordering** rule: a missing executable raises the same `FileNotFoundError` as
  a missing CSV, so the binary rule is consulted first.

---

## PART 4 — THE GATES

### Gate 1 — vocabulary tripwire
`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed** at
baseline, **7 passed** after this build. This engine contains no benchmark id,
no dataset name, no expected answer and no task constant; its only literals are
interpreter and package-manager error strings, which are properties of CPython,
npm, R and pip, not of any benchmark.

### Gate 2 — the second-domain test, sharing no vocabulary
The operation is *"read a project's declared dependencies, and name the cause of
a failed attempt."* Two domains were chosen to share **no noun**:

- **Domain A — a genomics pipeline in R**: `DESCRIPTION` + `renv.lock`;
  failure `there is no package called 'Biostrings'`.
- **Domain B — a payments service in Node**: `package.json`;
  failure `Cannot find module 'stripe'`.

Both are detected, both classify to `missing_dependency` with the right
ecosystem and the right subject, from the same code path and the same rule
table. A third pair covers the sharp distinction in two unrelated domains: a
climate model (`cannot import name 'interp' from 'scipy'`, scipy present →
`version_conflict`) and a ledger tool (`No module named 'ofxparse'`, absent →
`missing_dependency`).

### Gate 3 — the three questions, answered before the code was written

1. **Delete both benchmarks from the world. Would a real user have filed this
   bug?** Yes, and the ledger already contains them filing it. F2b: a user put a
   paper in the workspace, Labrynn read it, could not obtain the data, and
   reported *"the reported numeric results cannot be reproduced"* — a sentence
   that tells the user nothing they can act on. The named user is a technical
   analyst handed a colleague's repo who wants to know whether the thing needs
   `pandas>=2`, needs a file nobody sent, or is simply broken. Those are three
   different afternoons. No benchmark noun appears in that sentence.
2. **What does this still refuse?** It refuses to install anything, and the
   refusal is now recorded rather than implicit — `declined=True` with the
   boundary that caused it. It refuses to classify an exit-0 run as a failure
   when no claim was registered (`classify` returns `None`): a success with
   nothing to check is a success, not an unclassifiable. And it refuses to guess
   between missing and conflicting when the probe cannot answer — for R, Julia
   and Node it says `unknown`, because the toolchain is absent on this host and
   *"I cannot tell"* is a different fact from *"it is missing"*.
3. **Would this exist if the model were better?** Yes. A better model still
   cannot tell, from a traceback alone, whether `scipy` is absent or merely old
   — that requires probing this interpreter, which is a harness act. This is
   harness, not a prompt wearing a function's clothes.

### The rule that outranks all three — frequency, measured
Not built on 2–3 memorable failures. **Stage 2 of paper reproduction has no
engine at all** (FIELD H9: *"nothing derives 'this needs dataset X / library Y'
from the paper"*), and stage 3 is broken. This is a missing stage of the stated
north-star workflow, not a fix for observed flakiness. The frequency argument is
structural: every CORE task has an environment, and today **zero** of them have
an owner.

---

## PART 4b — VERIFICATION, BY EXECUTION

`tests/test_a_failed_reproduction_names_its_cause.py` — **29 passed**. No
network, nothing installed; the missing/conflict probe is injected.

And because a passing fixture proves less than a real run, the seven classes
were driven **end to end through the real `ExecutionSandbox` with the real
probe** — actual subprocesses, actual tracebacks, no synthetic strings:

| code executed | class | rule |
|---|---|---|
| `import definitely_not_installed_pkg_xyz` | `missing_dependency` | `python-module-absent` |
| `from json import this_symbol_does_not_exist` | `version_conflict` | `symbol-absent-from-installed-version` |
| `open('inputs/measurements.csv')` | `data_missing` | `path-absent` |
| `def f(:` | `command_unclear` | `does-not-compile` |
| `raise ValueError(...)` | `runtime_failure` | `unmatched-exception` |
| `time.sleep(20)` under a 4 s cap | `runtime_failure` | `resource-ceiling` |
| `print('fine')` | *None* — a success is not a failure | — |

`result_mismatch` is the one class no sandbox run can produce, by definition:
it needs an adjudicated claim. It is covered by fixture.

### A defect this build found in itself, by running on a real project

`detect()` was pointed at **this backend** — a project nobody wrote a fixture
for. It found 31 declared dependencies and reported **8 of them absent**:
`grpcio`, `grpcio-tools`, `Pillow`, `protobuf`, `scikit-learn`,
`langgraph-checkpoint-sqlite` and two more. All eight are installed.

The probe was comparing a **distribution** name from a manifest
(`scikit-learn`) against an **import** name (`sklearn`). Left alone it would
have told an operator to install what they already have — and
`orchestrator.py` already carries a comment about exactly this confusion
costing someone a debugging session over `langgraph-checkpoint-sqlite`.

Fixed with `importlib.metadata.distribution` as a second lookup, **not** with a
hand-kept alias table: a map of "distribution → import name" is a list of the
packages somebody happened to hit, and the stdlib holds the real mapping.
After the fix: **31 present, 0 absent.** The regression test finds a
mismatched distribution by searching the installed set rather than naming one,
so it does not become a fixture itself.

This is the argument for the brief's own instruction. The bug was invisible in
the fixtures and in the code; it appeared on the first contact with a real
project.

---

## PART 5 — WHAT THE ENGINE CANNOT CLASSIFY

Stated so the M5 numbers are read with the right error bars.

1. **A silent wrong answer.** Exit 0, no registered claim, wrong number. It
   returns `None` — correctly, because it has nothing to compare against. This
   is the largest blind spot and it is `reproduce.py`'s to close, not this
   engine's.
2. **Non-determinism.** A seed-dependent mismatch is indistinguishable from a
   real `result_mismatch`. Re-running is the only discriminator and one run
   cannot do it.
3. **Hardware.** A CUDA/driver mismatch surfaces as an ordinary exception and
   lands in `runtime_failure`. It is arguably `os_incompatible`; nothing in the
   text says so.
4. **System libraries inside a wheel.** A missing `libgomp` reaches us as a DLL
   load failure. We can call it `missing_dependency` but we cannot name the OS
   package that provides it.
5. **Network-blocked vs genuinely absent data.** Both end as
   `FileNotFoundError` downstream of a failed fetch. Only the fetch layer knows,
   and it does not tell us.
6. **Non-Python missing-vs-conflict.** The probe that makes that distinction
   sharp is `find_spec`. There is no equivalent for R, Julia or Node here, so
   for those ecosystems the split degrades to **pattern-matching only** and the
   engine says so in `rule` rather than pretending to the same confidence.
7. **`setup.py`-declared dependencies.** Reading them means executing the file,
   which is the precise thing Part 2 refuses. A `setup.py` with no static
   manifest beside it is reported as *undeclared*, not as *no dependencies* —
   under-claiming, which is the safe direction.
8. **Transitive dependencies.** Only what a manifest declares. A dependency of a
   dependency is invisible until it fails, at which point rule 1 catches it —
   late, but classified.

---

## PART 6 — REACHABILITY, AND ONE THING FOR MASTER THAT IS NOT MINE

`tests/test_reachability.py` fires on any engine module nothing imports. Run
against the working tree it failed **twice**; at the baseline worktree
(`git worktree add --detach /tmp/b9-base e3feaa3`) it is **21 passed, green**.
So both failures are the working tree's, and they have different owners.

**Mine:** `engine module(s) nothing imports: ['environment']`. Resolved the way
the test itself prescribes — an `UNIMPORTED_ENGINES` entry carrying the reason,
guarded by the existing non-vacuity test so it cannot rot into a stale
exemption. It is unwired deliberately: registering it means editing
`capabilities.py` and the agent loop, and **which tool surface the taxonomy
belongs on is not the decision of the builder who wrote the engine**. The
natural caller is `reproduce.py`, which is being rewritten right now.

After the fix: `test_no_new_engine_module_becomes_unreachable` **passes**.

**Not mine, and MASTER should route it.** `test_the_engines_carry_no_unreferenced_public_function`
still fails, and its contents **changed between two runs twenty minutes apart**,
which is itself the finding — BUILDER-6 is editing these files right now:

```
run 1:  acquire.py::dropped_note
        reproduce.py::reported_values
        reproduce.py::requirements_from_text
run 2:  reproduce.py::candidate_report
```

No symbol of mine appears in either list. Two notes, neither of which I acted
on:

1. **B6's work is currently red on `test_reachability.py`.** It was green at
   `e3feaa3`, and it is red for a moving reason. Worth telling them before it
   is read as my breakage.
2. **`reproduce.py::requirements_from_text` is on my wedge.** Deriving
   requirements from a paper's text is H9 stage 2 — the same stage this engine
   detects requirements for, approached from the document rather than from the
   manifests. That is complementary and probably the right pairing: B6 reads
   what the *paper* says it needs, `environment.detect` reads what the *repo*
   declares, and a disagreement between the two is itself a finding. But it is
   also exactly the shape of the duplicate-capability defect this project has
   committed twice, so **MASTER should confirm it is a pairing and not a second
   implementation** before either is wired.

I did not touch either file.

---

## SUMMARY

| | |
|---|---|
| installer | **not built**, by decision, with the measurement behind it |
| classifier | built — 7 classes, 17 ordered rules, each verdict carrying its rule and evidence |
| detector | built — 5 ecosystems, 8 manifest formats, parse-only, never executes a manifest |
| attempt log | built — append-only JSONL, records declined installs at the same weight as failures |
| env cache | **not built** — no env to cache without an installer |
| Gate 1 | 7 passed, unchanged |
| Gate 2 | R genomics vs Node payments, plus a second pair for the sharp distinction |
| Gate 3 | answered in Part 4 before the code was written |
| tests | 30 passed, no network, nothing installed |
| files touched | `environment.py` (new), one test file (new), one allowlist entry, this ledger. **`sandbox.py`: not at all.** |
