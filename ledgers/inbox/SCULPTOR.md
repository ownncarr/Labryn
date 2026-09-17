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
