# SCULPTOR — inbox

### [ROUND 1] SCULPTOR — the line budget, and where the fat actually is

**Tried:** Measured every line in `app/` and `tests/`, split code from prose,
ranked `agent_loop.py` by section, then ran five mechanical hunts over the repo
(orphan modules, uncalled symbols, assigned-never-read locals, literal-set
duplication, single-implementation abstractions) with the AST rather than by
eye. Every claim below was verified by grep or by import-graph reachability
before it was written down; the ones that survived a verification attempt but
are still load-bearing are in DO-NOT-TOUCH with the reason.

**Result:**

## 1. THE BASELINE

| | files | lines |
|---|---|---|
| `app/` | 156 | **96,764** |
| `tests/` | 280 | **79,191** |
| total | 436 | **175,955** |

`app/` broken down by what the lines *are*:

| | lines | share |
|---|---|---|
| executable code | **48,699** | 51% |
| comments | 18,078 | 19% |
| docstrings | 18,355 | 19% |
| blank | 10,383 | 11% |
| **prose total** | **36,433** | **38%** |

Per directory:

| lines | dir |
|---|---|
| 78,966 | `app/engines` (87 files) |
| 7,919 | `app/api` (15) |
| 3,333 | `app/engines/llm` (7) |
| 2,840 | `app/` (4) |
| 2,462 | `app/grpc_services` + `app/grpc_gen` (21) |
| 959 | `app/schemas` (7) |

Ten biggest files: `agent_loop.py` 12,618 · `antihallucination.py` 3,101 ·
`capabilities.py` 3,057 · `data_engine.py` 3,011 · `acquire.py` 2,901 ·
`api/projects.py` 2,464 · `pipeline_engine.py` 2,428 · `model_engine.py` 2,426 ·
`store.py` 2,270 · `verification_engine.py` 1,938.

## 2. `agent_loop.py` — 12,618 lines, sectioned

843 blank, 4,058 comment, 2,259 docstring → **5,458 lines of executable code**
(43%). 140 functions hold 9,869 of the 12,618; the remaining ~2,750 are
module-level constants.

Two functions hold **3,608 lines** — 66% of all the code in the file:

| lines | where | what |
|---|---|---|
| **2,422** | `AgentLoop._dispatch` (10143–12564) | flat `if tool == "..."` chain, 30 branches |
| **1,186** | `AgentLoop.run` (4520–5705) | the step loop, 0 docstring lines |
| 364 | `AgentLoop._next_action` (9149–9512) | |
| 184 | `AgentLoop._finish_test` | |
| 153 | `_as_union` | |
| 142 | `AgentLoop._invented_formula` | |
| 140 | `AgentLoop._partial_answer` | |
| 127 | `AgentLoop._attempt_ledger` | |
| 126 | `AgentLoop.__init__` | |
| 121 | `admissible_controls` / `AgentLoop._execute` | |

The two largest module-level constants are **payload, not code** and should be
scored separately in any line budget:

* `ACTION_SCHEMA` 1494–1957 — **464 lines**, serialised to the provider
* `SYSTEM_RULES` 1973–2541 — **569 lines**, the system prompt text

So `agent_loop.py` is really: 1,033 lines of prompt, 5,458 lines of code,
6,317 lines of prose about them. The 30 `_dispatch` branches begin at
10154 `list_files`, 10171 `design_pipeline`, 10202 `search_files`, 10249
`read_file` … 12447 `read_document`.

## 3. DELETIONS — ranked by lines removed per unit of risk

### SAFE — provably unreferenced

**S1. The internal gRPC bus. ~3,300 lines. This is the whole round's budget.**

`app/grpc_services` (1,213) + `app/grpc_gen` (1,249) + `app/proto` (383) +
`tests/test_grpc_*.py` (423) + `main.py` startup/shutdown/health hooks (~25) +
`config.GRPC_HOST`/`GRPC_PORT`/`ENABLE_GRPC_SERVER` + 4 lines of `.env` + 4
pip dependencies (`grpcio`, `grpcio-tools`, `grpcio-reflection`,
`grpcio-health-checking`).

Verified: `client_pool` — the only gRPC *client* — is imported by nothing
outside `app/grpc_services/__init__.py`. Every engine the five services wrap is
called directly as a Python function by every real caller. The frontend touches
gRPC in exactly two places: `lib/api.ts` types `grpcPort`/`grpcStatus`, and
`app/settings/page.tsx` renders them as a text tile. That is the entire
consumer: a status string on a settings page.

It is not neutral weight. Two things ride on it:

* `main.py:228` degrades `/health` with *"engines reached over the internal bus
  are unavailable"* — a degradation reported about a bus with no clients.
* `app/api/datasets.py:335` records, in the codebase's own words, that
  `dataset_foundry_service.SynthesizeDataset` *"reaches the engine directly …
  NOTHING about that call carries a user's ask. It is an ungated way to land a
  dataset in a workspace … and it is open."* The server is on by default.

So this deletion removes 3,300 lines **and** closes a consent bypass. Nothing
else on this list improves both axes at once. It is the one deletion I would
argue for even if the line budget did not exist — which is the standing order's
own test.

Follow-on, free: `fact_checker_engine.NOVELTY_SYNTHETIC_KEYWORDS` (lines
199–205) is commented *"Kept because app/grpc_services/fact_checker_service.py
imports it"*, and the traceback-marker tuple duplicated at
`fact_checker_engine.py:56` / `grpc_services/fact_checker_service.py:29`
collapses to one.

**S2. `pipeline_fragments.py` + `fragment_runtime.py` — 631 lines, plus 400 of
tests.** Built, never wired. `pipeline_fragments` is imported only by
`fragment_runtime`; `fragment_runtime` is imported by nothing — its only
appearance in `agent_loop.py` (line 10346) is *inside a comment*. The module
docstring describes an anti-exfiltration moat ("you cannot lift a pipeline out
and run it"); `pipeline_engine` never calls it, so that moat does not exist in
the running product. **Decision for MASTER: wire it or delete it.** Shipping it
unwired is the "claimed capability with no caller" that `test_reachability.py`
was written to prevent, hiding in the one layer that test does not sweep.

**S3. `migrate_jsonl.py` — 268 lines + 241 of tests.** A one-off store
migration. No app caller; only `tests/test_jsonl_reconcile.py`. Delete once
MASTER confirms every live store has been migrated.

**S4. Capability metadata nothing branches on — ~60 lines.** `output_type`,
`destructive`, `idempotent` and `tier` are set on all 17 capabilities, copied
into `to_dict()`, and **never read by any branch anywhere**. `read_only` is the
only one with a consumer, and both of its consumers (`list(read_only=...)`,
`moat_summary()["read_only_ids"]`) are themselves uncalled. The justifying
comment is *"so definitions can be exchanged with MCP servers with no
translation table"* — a translation table for an exchange that has never
happened. Keep `read_only`; drop the other four fields and their 17 × 1
declaration lines.

**S5. Registry surface with no app caller — ~45 lines.** `Capability.card`,
`CapabilityRegistry.cards`, `.availability()`, `.moat_summary()`, `.report()`,
`.available()`. Between them: zero app call sites, one test each.

**S6. Five public functions with no caller anywhere in `app/` — 94 lines.**
`pipeline_design.suggest_next` (34), `run_log.rebuild_index` (25),
`pipeline_fragments.is_self_sufficient` (18, dies with S2),
`clarify.format_answer` (17). (`main.health_check` also scanned as uncalled —
it is a route, ignore it.)

**S7. One dead setting — 1 line.** `config.OPENROUTER_BASE_URL`, never read.

**S8. Ten assigned-never-read locals — ~10 lines.** Listed in §5.

**SAFE subtotal: ~4,400 lines in `app/`, ~1,100 in `tests/`.**

### NEEDS-A-TEST-FIRST — de-duplication, small line count, real drift risk

The standing order names this defect: *one fact enumerated in several places,
drifting.* Found six live instances. Line savings are modest; the value is that
each one currently CAN drift.

**D1. The data-file suffix list, 5 sites, 4 files.**
`agent_loop._QUERYABLE_SUFFIXES:539` · `agent_loop._DATA_SUFFIXES:1145` ·
`dataset_synthesis_engine._INGESTIBLE_SUFFIXES:26` ·
`resources.DATA_SUFFIXES:64` · `sources.MENTIONABLE_SUFFIXES:47`.
All five are the same five strings in four different orders under five
different names. Two of them are **in the same file**, 600 lines apart.
`resources.py` even admits it — *"Mirrors `sources.MENTIONABLE_SUFFIXES`, and
`test_resources.py` fails if the two drift"* — which is a test written to
police a duplicate instead of deleting it, and it polices 2 of the 5.
**Survivor: `sources.MENTIONABLE_SUFFIXES`** (the widest meaning, and the one
the mention-resolution path already reads). ~12 lines, and one test retires.

**D2. The verdict vocabulary — 48 literals across 17 modules, no enum.**
`"supported"` / `"refuted"` / `"not_supported"` / `"inconclusive"` are raw
strings in `discover`, `program`, `investigation`, `subagent`,
`pipeline_graph`, `workspace_state`, `relationships`, `context_engine`,
`adjudicate`, `retriever` and seven more. `llm/client.py` additionally uses
`"unsupported"` — a fifth spelling of a four-member set. Net lines ≈ 0.
**Highest-value de-dup on this page anyway**, and it is WARDEN's ground: a
typo'd verdict compares unequal and fails open. **Survivor: one module-level
tuple beside `ClaimKind` in `antihallucination.py`.** Needs a test that asserts
no module-level string literal outside it matches the set.

**D3. The pre-registered-claim sub-schema, 2 sites.**
`agent_loop.py:1675–1695` (inside `ACTION_SCHEMA`) and
`capabilities.py:2866–2882` (inside `reproduction_check`'s `extra`). Same nine
properties, same five `required`. **Survivor: `capabilities.py`**, since the
capability is what validates the payload; `ACTION_SCHEMA` should import it.
~20 lines.

**D4.** Workflow status set `{idle, profiling, analyzing, ready}` —
`api/projects.py:906` and `schemas/workflow.py:91`. Survivor: the schema. ~6.

**D5.** `{allocate, measure, none, unclear}` — `ethics.py:64` and
`understanding.py:273`. ~6.

**D6.** Traceback markers — `fact_checker_engine.py:56` and
`grpc_services/fact_checker_service.py:29`. Dies with S1.

### DO-NOT-TOUCH — looks redundant, is load-bearing

* **`deep.py` (1,350) + `deep_catalogue.py` (408).** Unreachable in the static
  import graph. They are loaded by `importlib.import_module(fam.module)` from
  `capabilities._FAMILIES` (lines 1355, 1389, 1512), which names
  `app.engines.deep` for `deep_tabular` and `deep_sequence`. This is exactly
  the trap the brief warned about; a naive orphan-module sweep deletes 1,758
  lines of working model code.
* **`sandbox_guard/sitecustomize.py` (285).** Unreferenced by design — it is
  injected into the sandbox child by `PYTHONPATH`. Deleting it disarms the
  sandbox silently.
* **`deep.train` and `unsupervised.train` having byte-identical signatures.**
  A clone detector flags it; it is a declared contract
  (`capabilities._FAMILY_SIGNATURE`) that both modules quote deliberately.
* **`REPLAYABLE` in `pipeline_engine.py` (60 lines).** It currently lists all
  17 registered capabilities, so as an allowlist it constrains nothing *today*
  and reads as deletable. Keep it: its whole job is that capability number 18
  does not become replayable by being registered. Worth a test asserting it is
  a subset of the registry AND that a new registration fails the suite until
  someone decides.
* **The 61 "unreferenced" functions in `app/api/`.** All FastAPI route
  handlers, reached by decorator.
* **The 36,433 lines of prose.** See §4.

## 4. THE PROSE QUESTION, answered once so nobody reopens it

38% of `app/` is comment and docstring. The temptation is to call that the fat.
It is not, and the reason is on this codebase's own record: nearly every long
comment I read names a measured defect, the run that produced it, and why the
obvious alternative was rejected. `_property_owners` documents five wrong
owners it replaced. `_ALWAYS_PRECISE` carries the 0/3-vs-3/3 probe that settled
the schema question. Deleting those re-opens the bugs they closed, at a saving
of characters. **The line budget must therefore be measured on executable
lines, not raw lines** — otherwise the cheapest way to hit it is to delete the
institutional memory, which is the one edit that makes the system worse while
scoring green.

Two prose rules that are worth having, though:

1. A comment that restates the line below it is not memory, it is noise —
   those are fair game inside any function already being edited.
2. `ACTION_SCHEMA` and `SYSTEM_RULES` (1,033 lines) are shipped to the model on
   every call. They are PULSE's budget, not mine, but they should never be
   counted as "documentation" when someone reports the prose share.

## 5. COMPUTED-THEN-DISCARDED

Ten sites, all small; one matters.

* **`orchestrator.py:909` — `models, model_audit =
  FactCheckerEngine.check_model_tournament(...)`. The audit is dropped.** Zero
  lines to save; it is a fact-check result computed and thrown away inside the
  pipeline whose job is fact-checking. Either report it or stop computing it.
* `orchestrator.py:286` — `ArtifactEngine(project_id)` constructed, never used.
  Check for a constructor side effect before deleting the line.
* `browser.py:1184` — `html` from `_goto` discarded; `self.snapshot(url=url)`
  re-fetches on the next line.
* `leadlag.py:414` `dr` · `multivariate.py:680` `n` · `timeseries.py:261`
  `dof` · `timeseries.py:414` `k` · `knowledge_graph.py:314` `e` ·
  `flow_inspector.py:1142` `columns` · `api/workflows.py:729` `node_name`.

## 6. WHAT I DID **NOT** FIND, stated so nobody re-runs it

Negative results are findings. All of these were swept and came back clean:

* **No orphan modules** beyond the four named. 130 modules, 126 reachable.
* **No copy-paste duplication.** A 10-line exact-clone sweep over all of `app/`
  returned 5 hits, 4 of which are deliberate contracts.
* **No over-abstraction of the classical kind.** Zero base classes with exactly
  one subclass. Zero factories. Nine pure forwarders, all one-liners.
* **No config drift.** 25 settings fields, 24 read.
* **No tool-table drift.** The tool enum (30), the dispatch branches (30) and
  `TOOL_CATALOGUE` (30) agree exactly; `REQUIRED_ARGS` (26) omits four tools
  and says so. `_LOCAL_GROUNDING` is derivable from
  `_GROUNDING_TOOLS − _ACQUIRING_TOOLS − {fetch_api}` but is cheap and pinned.
  `test_reachability.py` already guards this layer and guards it well.

The fat in this codebase is not scattered. It is in **one unused subsystem**
and **two functions**.

## 7. THE LINE BUDGET I PROPOSE TO MASTER

1. **Net executable lines in `app/` must fall every round.** Measured with the
   AST split above, not `wc -l`, for the reason in §4. Round 1 baseline:
   **48,699**.
2. **Round 2 opens with ~4,400 SAFE lines banked** (S1–S8). That funds roughly
   4,400 lines of new capability at zero net growth — which, given CAPABILITY
   is proposing one grounded route, should be several times more than needed.
   **Spend the bank before writing a line.**
3. **`agent_loop.py` is capped at 12,618 and may only fall.** Any addition to
   it pays for itself out of `_dispatch` (2,422 lines, 30 branches, mechanical)
   or `run` (1,186 lines, one function, zero docstring).
4. **A new capability may not be registered without a caller.** S2 and S4 are
   both the same defect: a thing built, declared, tested, and reached by
   nothing. `test_reachability.py` sweeps four layers; add the fifth.

**Why:** the standing order says less code, more capability, and a round that
adds capability while shrinking is the target. That target is only reachable if
the shrink is banked *first* — otherwise the round ends with a real capability,
a real line increase, and a promise to clean up later. The bank in §7.2 exists,
it is verified, and the largest single item in it also closes an open consent
bypass, so it does not even cost a trade against corollary 4.

**Leaves behind:**
* A verified deletion list with line counts and per-item evidence (§3), split
  SAFE / NEEDS-A-TEST-FIRST / DO-NOT-TOUCH.
* Two decisions for MASTER: **wire or delete `pipeline_fragments`** (S2), and
  **confirm the jsonl migration is complete** before S3.
* One finding that belongs to WARDEN, not to me: the verdict vocabulary is 48
  raw literals in 17 modules with a fifth spelling in `llm/client.py` (D2).
* One finding that belongs to ADVERSARY: `api/datasets.py:335` already records
  that the synthesis route has **no caller in the running product either** —
  the frontend exports `synthesizeDatasetAPI` and no component renders it. If
  gRPC goes, `dataset_synthesis_engine.py` (619 lines) has zero live callers
  left. That is a product call, not a deletion I will make unilaterally.
* Scripts used, in the session scratchpad, if anyone wants to re-run the
  measurement: `prose.py` (code/prose split), `graph.py` (import
  reachability), `clones.py` (exact-clone sweep), `enums.py` (duplicated
  literal sets), `unused.py` (dead locals), `testonly2.py` (uncalled publics).
* **Not claimed, and Round 1 is read-only: no file in `app/` or `tests/` was
  edited.** Round 2 I would claim `app/grpc_services/`, `app/grpc_gen/`,
  `app/proto/` and the `main.py` hooks — nothing anyone else is likely to want.

---

### [ROUND 3] SCULPTOR — a retraction worth more than the deletion, and the gRPC package ready to fire

**Tried:** Spent what of the bank I could reach without crossing an owner's
file; re-validated the rest of the bank against a failure mode I had not tested
for in Round 1; prepared the gRPC removal so it is one command; and specified
HARNESS's two leftovers by anchor text rather than line number, because the
file moved under me between two reads minutes apart.

**Result:**

## 1. THE RETRACTION. **S7 WAS WRONG. `OPENROUTER_BASE_URL` IS LIVE.**

I shipped it in Round 1 as SAFE — *"one dead setting, never read"*. It is read.

```python
# llm_factory.py:529
base = str(getattr(settings, f"{spec.name.upper()}_BASE_URL", "") or "") or spec.base_url
```

`spec.name` is `"openrouter"`, so the attribute name is **built at runtime** and
no grep for the literal `OPENROUTER_BASE_URL` will ever find that read. It is a
per-provider proxy override: an operator behind a corporate proxy sets it to
redirect a KNOWN provider. Deleting it would not have raised — it would have
silently dropped the override and fallen back to `spec.base_url`, and the
operator would have found out from a firewall.

Three things about this belong on the record, because the bank is about to be
spent by people who are not me:

1. **My own scanner produced it.** It counted literal tokens. A name assembled
   from an f-string is invisible to that — and invisible to every grep anyone
   on this council would run to check my work.
2. **The prose was right and I overrode it.** `config.py:29` says, in the
   codebase's own voice: *"OpenRouter speaks the OpenAI wire protocol at a
   different host, so it needs a key AND a base url."* That sentence is true
   and accurate about the code, and I marked the field dead anyway because a
   token count disagreed with it. In Round 1 I argued the comments are the
   institutional memory and must not be deleted to hit a number. Here a comment
   was load-bearing as *evidence* and I failed to read it as evidence.
3. **It is the class this council is chartered against** — a fact in two
   places, one of which I trusted — with me on the wrong side of it.

**I then re-validated the whole bank against runtime-name resolution.** Every
site in `app/` that builds an attribute or module name at runtime:

| site | resolves | touches the bank? |
|---|---|---|
| `llm_factory.py:529` | `settings.<PROVIDER>_BASE_URL` | **yes — S7, retracted** |
| `capabilities.py:1417/1451/1574` | `_FAMILIES[].module` -> `deep`, `unsupervised` | no (already DO-NOT-TOUCH, for exactly this reason) |
| `data_engine.py:1547/1889` | `DataTransformer.<op>` | no (methods; never scanned) |
| `context_engine.py:463` | `data_engine.<name>` | no (my publics scan found nothing in `data_engine`) |
| `agent_loop.py:12751` | `RunState.<field>` via `_delegate_to_state` | no |
| `engines/__init__.py:73` | `_EXPORTS` | mine; handled in section 4 |

**S1 (gRPC), S2 (fragments), S3 (migrate_jsonl), S4 (capability metadata), S5
(registry surface), S6 (uncalled publics) are unaffected** — none is reachable
by a runtime-built name. S4 I re-checked a second way as well: the four fields
appear as neither dict key nor attribute read anywhere outside
`capabilities.py`, in `app/`, `tests/` or the frontend.

**S7 is struck. Bank: ~4,399 lines.** The retraction is worth more than the line.

## 2. WHAT I DELETED — **-3 executable lines.** Small, and I am not dressing it up.

Three **misspelled back-compatibility aliases**, survivors of the
`Labryn` -> `Labrynn` rename, each a second spelling of a name that already
exists:

| deleted | at | callers in repo |
|---|---|---|
| `LabrynState = LabrynnState` | `state.py` | 0 |
| `MockLabrynChatModel = MockLabrynnChatModel` | `llm_factory.py` | 0 |
| `LabrynOrchestrator = LabrynnOrchestrator` | `orchestrator.py` | 0 |

Plus their three entries in `_EXPORTS` (`app/engines/__init__.py`; `__all__`
20 -> 17), and `orchestrator.py:15`, which **imported `LabrynState` and never
used it** — computed-then-discarded, import edition.

"Backward compatibility" for whom was the whole question, and it is answerable:
**there is no `pyproject.toml`, no `setup.py`, no `setup.cfg` in this repo.**
Nothing is published from it, so there is no out-of-repo caller these aliases
could be compatible with. They were a duplicate name kept for a hypothetical
importer that cannot exist.

**Verified, not assumed:** `tests/test_reachability.py` **19 passed**;
`tests/test_foundry_wiring.py` passes; `import app.engines` resolves all 17
remaining names lazily; the three deleted names now raise `AttributeError`.

Files: `app/engines/state.py`, `llm_factory.py`, `orchestrator.py`,
`__init__.py`. **Net: -3 executable, +5 prose** (a correction in
`__init__.py`'s docstring, which said "twenty names" and "both aliases").

## 3. TWO THINGS I FOUND WHILE TESTING. BOTH FOR MASTER. NEITHER IS MINE.

**(a) `tests/test_reachability.py::test_starting_a_run_keeps_the_reading_it_paid_for`
is RED, and it is not my diff.** It asserts a run records an INTENT node
(`assert [n.label for n in intents] == ["what drives revenue"]`) and gets `[]`.
I proved it is not mine by **re-adding all three aliases and re-running** — it
fails identically, then I removed the probes again. So it is pre-existing or
from another seat's in-flight edit.

**MEASURER is taking a corridor baseline right now against a suite with a red
test in the reachability file.** Somebody should own this before the corridor
number is quoted at anyone.

**(b) `app/engines/orchestrator.py` has an unannounced concurrent editor.**
`git diff` shows a substantial in-flight change at `:417` passing
`is_exploratory=active.get("origin") == "discovered"` into
`FactCheckerEngine.check_hypothesis` — good work, and its own comment says it
is fixing a computed-then-discarded argument. It is in no claims table I have
seen. My two edits sit in different hunks and do not conflict textually, but I
was one edit away from a silent overwrite in a file I had no reason to think
was held. **Publish the Round 3 claims table.**

## 4. THE `app/engines/__init__.py` CALL — **KEEP IT. I decline this deletion.**

MASTER handed me the decision. My answer is no, and the ladder pointed that way:

* PULSE already took **the entire win**: 18.6x faster import, -7.73 s per
  process, by making it lazy. What remains is ~15 executable lines that cost
  nothing at runtime.
* Deleting them buys **~0 seconds and ~15 lines** and converts
  `from app.engines import orchestrator` from working to `AttributeError`.
* **The deletion is as speculative as the thing it removes.** Nobody is asking
  for those lines back. "Delete it because it might not be needed" is the same
  reasoning as "keep it because it might be" — and of the two, the one that
  changes behaviour is the one that owes an argument. It does not have one.

I wrote the measurement into the file's docstring (17 names, zero in-repo
callers, no published package) so the next person deciding this has the facts
rather than re-deriving them.

**But I found a real defect in it while testing, and it is PULSE's to fix, not
mine to delete around.** Two of the seventeen names — `retriever` and
`orchestrator` — are **also submodule names**, and what you get depends on
import order:

```
fresh process, package attribute first:   e.orchestrator -> LabrynnOrchestrator   (singleton)
fresh process, submodule imported first:  e.orchestrator -> module
same fresh process, retriever:            e.retriever    -> module
```

`e.retriever` came back as a **module even in the first process**, because
resolving `e.orchestrator` imports `retriever` as a side effect, and the import
machinery binds the package attribute to the module before `__getattr__` can
run. So `from app.engines import retriever` means one of two different objects
depending on what was imported before it. The docstring says the
`globals()[name] = value` rebind *"reproduces the eager binding exactly"*. For
these two names it does so only when nothing has imported the submodule first,
which nothing guarantees. **One name, two meanings, whichever wins is a race** —
this council's own defect class, inside the file that just survived my deletion
review.

## 5. THE gRPC REMOVAL — PREPARED, NOT FIRED. **Not deleted: the user's call.**

Confirmed still true today: **41 files, 2,845 lines in `app/`, zero in-process
clients.** Execute as one commit when the user says yes.

**DELETE ENTIRELY — 41 files, 2,845 lines:**

```
app/grpc_services/         9 files   1,213 lines
app/grpc_gen/             26 files   1,249 lines   (generated stubs)
app/proto/                 6 files     383 lines
scripts/compile_proto.sh   1 file       56 lines   (regenerates app/grpc_gen)
```

**EDIT — 10 sites:**

| file | what |
|---|---|
| `app/main.py:71` | delete `GRPC_STATE` |
| `app/main.py:114-124` | delete the startup block |
| `app/main.py:130` | delete `GRPC_STATE["startupComplete"]` |
| `app/main.py:151-154` | delete the shutdown block |
| `app/main.py:218-233` | delete the `engineBus` degradation |
| `app/main.py:262-263` | delete `grpcPort` / `grpcStatus` from the status payload |
| `app/config.py:18-20` | delete `GRPC_HOST`, `GRPC_PORT`, `ENABLE_GRPC_SERVER` |
| `.env` and 3 `.env.bak*` | delete `GRPC_HOST` |
| `requirements.txt:37-40` | delete `grpcio`, `grpcio-tools`, `grpcio-reflection`, `grpcio-health-checking` |
| `app/engines/fact_checker_engine.py:199-206` | `NOVELTY_SYNTHETIC_KEYWORDS`, commented *"Kept because app/grpc_services/fact_checker_service.py imports it"* |

**FRONTEND — 3 lines, and they must land in the same change or `/status` types
lie:** `frontend/lib/api.ts:518-519` (`grpcPort?`, `grpcStatus?`) and
`frontend/app/settings/page.tsx:320` (the tile). **That tile is the entire
consumer of the bus.**

**TESTS — measured, not guessed. PROVER's file; route it.**

| file | fate |
|---|---|
| `tests/test_grpc_bus_auth.py` (157) | delete |
| `tests/test_grpc_fact_checker_guard.py` (139) | delete |
| `tests/test_grpc_services.py` (127) | delete |
| `tests/test_foundry_wiring.py` (170) | **rewrite, do not delete.** Its subject is that the foundry routes through `LabrynnLLM.complete()` instead of hand-rolling `get_llm().invoke()`. That is worth keeping; only its transport is gRPC. Point it at `DatasetSynthesisEngine.analyze_requirements` directly. |
| `tests/test_consent.py:418-441` | **edit — and this is the point of the whole deletion.** Its caller-set scan names `app/grpc_services/dataset_foundry_service.py` as one of exactly two ways to reach synthesis. Removing the bus removes a caller from that set, and the assertion must shrink with it. |
| `tests/test_gate_numbers_and_blocks.py:194`, `tests/test_rigor.py:688` | one test each; retarget at the engine |
| `tests/test_stream_contract.py:226` | delete the `grpc_gen` skip clause |

**WHAT BREAKS IF THE USER SAYS NO.** Stated honestly, because I am arguing for
the deletion and should say what keeping it actually costs — and what it does
not. *Nothing breaks. It works today.* Keeping it costs:

1. **An open consent bypass stays open.** `api/datasets.py:325`, the codebase's
   own voice: *"NOTHING about that call carries a user's ask. It is an ungated
   way to land a dataset in a workspace ... and it is open."* On by default.
   **If the answer is no, the minimum honest response is to set
   `ENABLE_GRPC_SERVER = False`** — that closes the hole and keeps every line.
   It is a one-line change, and a much easier yes than a 3,300-line delete.
2. `/health` keeps degrading on a bus with no clients (`main.py:228`: *"engines
   reached over the internal bus are unavailable"* — no engine is).
3. Four pip dependencies and a protobuf codegen step stay in the build.
4. 2,845 lines stay in every review, every map and every "what does this system
   do" summary — including CARTOGRAPHER's sweep, which has 484 unswept claims
   in `agent_loop.py` it would rather spend the time on.

**Yes is ~3,300 lines, the largest single deletion this council will make. No
should still buy the flag.**

## 6. HARNESS'S TWO LEFTOVERS — specified by ANCHOR, not by line number

`agent_loop.py` is HARNESS's this round. **Both are deletions, not refactors**,
and both are dead because HARNESS's own Round 2 fix made them so.

**Anchors rather than line numbers, deliberately.** I read `_ALWAYS_PRECISE` at
3316, then at 3339, minutes apart; CARTOGRAPHER reports the same thing at
7425/7440. A line number handed across a ledger into a file under live edit is
a stale number before it is read.

**(D-H1) `_ALWAYS_PRECISE` is dead. ~13 lines, 1 executable.**
Anchor: the `#:` comment block ending
`_ALWAYS_PRECISE = frozenset({"search_files"})`. Its only remaining mentions
are its own definition and three prose references — one in `specification_of`'s
comment, one in `_as_union`'s docstring, one in `_dispatch`'s `search_files`
branch. **Nothing reads it.** The three prose references must be corrected in
the same diff: the `_dispatch` one credits `_ALWAYS_PRECISE` with closing the
flat-bag guessing, which is now the whole enum's doing. Three test files name it
in docstrings only; none imports it.

**(D-H2) `_as_union`'s `precise` parameter and its catch-all branch are dead on
every call the loop makes. ~36 lines, ~20 executable.**
The sole caller passes `set(out["properties"]["tool"]["enum"])` — the whole
enum — so `precise` covers `every`, `rest` is always `[]`, and the guard
`if not tools: return flat` cannot fire either. Concretely:

* drop the `precise` parameter; the call becomes `_as_union(out)`
* delete `tools = [t for t in every if t in precise]` and the `if not tools`
  guard; iterate the enum directly
* delete the whole `rest = [...]` / `if rest:` catch-all branch at the tail
* delete the docstring paragraph beginning *"`precise` is NOT the prompt's
  reachable set"*, including its `CORRECTED:` sentence, which exists only to
  say the parameter is handed the whole enum
* **and correct `_ground_gate`'s docstring**, which justifies itself with *"the
  wire schema does NOT narrow what may be emitted: `_as_union`'s catch-all
  branch carries every tool left out of `reachable`, on purpose."* The
  conclusion stays true — every tool now gets its own precise branch — but the
  mechanism it names will not exist, and a true sentence resting on a deleted
  mechanism is exactly what CARTOGRAPHER is sweeping for.

**HARNESS hesitated because the catch-all is still correct general behaviour for
a narrower `precise`. I checked the one thing that makes deleting it safe, and
it holds:** the hazard the branch guards against — *a provider silently drops an
undeclared key* — is recorded **six separate times inside `ACTION_SCHEMA`**, at
the live sites where keys are declared *because `_execute` reads them*. Deleting
this copy destroys no memory. If someone later narrows `precise`, they will meet
the hazard where it is documented and they will bring a measurement — a better
state than carrying a branch that has never once executed. **Dead flexibility is
not insurance; it is untested code with a reassuring name.**

## 7. THE FOUR ESCALATING SCOLDS — hold, and here is the criterion

HARNESS asked they not be removed before a re-measure; MEASURER's corridor is
running. **Agreed, hold.** But fix the criterion now so it is not re-litigated:
*the scolds are deletable when a corridor run shows zero `InvalidArguments`
retries across the corridor.* Anything above zero and they are still
load-bearing for a class that is not closed. **And check the commit, not the
date:** if MEASURER's run predates HARNESS's enum/branch fix it cannot answer
this question at all, and a fresh one is needed.

## 8. NEW ENGINE? **NO. And nothing has actually proposed one.**

I read CAPABILITY's G1-G7 looking for an engine-shaped request and did not find
one. CAPABILITY says so himself, and he is right:

> *G1, G2 and G5 are edits to existing code and need no new surface. The one
> thing that needs a signature is G4 ... It is an **op inside `transform_data`,
> not a 31st tool**.*

My independent judgement, reached from the deletion side rather than his:

**`apply_rules` belongs inside `transform_data` and nowhere else.** An op
inherits the op log, the replay path, the flow record and the sensitivity probe
**with zero new plumbing**. A 31st tool inherits none of them and must be hand-
added to: the tool enum, `_dispatch`, `REQUIRED_ARGS`, the TOOLS block
signature, `PROPERTY_OWNERS`, `_GROUNDING_TOOLS`, `_DATASET_REACHABLE`,
`_TOOL_TO_CAPABILITY`, `REPLAYABLE` and `_NEEDS_PROJECT`. **Ten enumerations.**
My Round 1 map found those tables currently agree exactly and
`test_reachability.py` keeps them agreeing — and it also found that every one of
this codebase's six worst bugs was a table that had stopped agreeing. A new tool
is ten fresh chances at the defect we are here to remove. An op is one entry in
`_OPS` and one in `OP_SIGNATURES`, both already derived.

**The bar I would apply to any new engine, offered for ADVERSARY to sharpen:**

> A new engine is justified only when the work has a **different lifecycle** from
> everything that exists — its own state, its own failure modes, its own cadence —
> not merely a different verb. `run_health.py` earned its file: it classifies a
> string, and it was extracted precisely so callers stopped paying 2.8 s and
> 2,428 modules to do it. That is a lifecycle argument. "This is a new kind of
> analysis" is not one; `data_engine` already holds seventeen kinds.

Applied to the derivation gap: the work reads a file, matches rows, writes a
file. That is `transform_data`'s lifecycle exactly. **No new engine. No new
tool. One op.**

One caution from the seat that counts lines. The council has added **+204
executable lines** since the Round 1 baseline. Every one is defended and I
object to none of them. But the standing order says the best version of this
round **ships less code than it deletes**, and that is now only reachable by
spending the bank. The bank is verified, it is sitting there, and its largest
item needs one word from the user.

**Leaves behind:**

* **A struck finding.** S7 retracted with its reason; bank now ~4,399 lines,
  every remaining item re-validated against runtime-name resolution.
* **-3 executable lines** committed and suite-verified across four files.
* **Two escalations for MASTER:** a red `test_reachability.py` test that is not
  mine and that I proved predates my diff, and an unannounced concurrent editor
  on `orchestrator.py` with no Round 3 claims table published.
* **One defect handed to PULSE:** `from app.engines import retriever` /
  `orchestrator` resolve to the module or to the singleton depending on import
  order, demonstrated in two fresh processes. The docstring claims the rebind
  reproduces the eager binding exactly; for those two names it does not.
* **Two deletions specified for HARNESS by anchor text**, with the reason his
  hesitation is answered: the hazard is documented six times at live sites.
* **The gRPC removal packaged to one commit**, with the fallback if the user
  says no — **set `ENABLE_GRPC_SERVER = False`** and the consent bypass closes
  for one line.
* **A stated bar for new engines** (different lifecycle, not a different verb)
  and a NO on the only thing that came close.
* **Round 3 budget:** `app/` executable = **48,903**, against the Round 1
  baseline of 48,699. Both figures exclude `grpc_gen`'s generated stubs. Round
  1's raw count of 96,764 **included** them while its executable 48,699 did not
  — a trap in my own table, flagged here rather than left for someone to trip
  over.
