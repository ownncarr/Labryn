# Queued — not started, deliberately

Two pieces of work that are designed and **not implemented**. Both are here so
the design does not have to be re-derived when they are picked up, and both are
sequenced after the context round that shipped on 2026-09-11.

---

## 1. SQLite → JSONL

Full plan: <https://claude.ai/code/artifact/eb0acaeb-a08f-4bac-b21b-42ad9a05d870>

Status: **queued.** Nothing in `app/store.py` has moved.

The short version of why: a workspace's record should be readable, diffable and
deletable with the workspace, and a single `labrynn.db` outside the workspace
root is none of those. The rule "if a workspace is deleted, all the generated
pipeline and model should be deleted too" is currently enforced by code that
remembers to; under per-workspace JSONL it is enforced by `rm -r`.

Sequenced AFTER item 2, because the context work changed what is read on every
turn (`workspace_state.build` now does 5 store reads per call) and the access
pattern should settle before the storage layer is rewritten around it.

---

## 2. What Claude Code and Codex CLI actually do

Researched 2026-09-11 against the current public write-ups. This section is the
**gap list**: only the things Labrynn does differently, with a judgement on each.
Where Labrynn is already equivalent or deliberately different, it says so rather
than filing work.

### 2.1 Compaction thresholds — ADOPT, small

Codex computes its trigger rather than declaring it:

```
effective_window = model_context_window - min(max_output_tokens, 20_000)
threshold        = effective_window - 13_000
```

— about 167,000 on a 200K window, and clamped to 90% of the window since
v0.100.0. Claude Code ships three tiers: microcompaction (early tool-result
offloading), auto-compaction on threshold, and manual `/compact` with
instructions. Experienced users are advised to compact at **60%**, not 95%.

Labrynn now reserves a compaction buffer (`context_usage.compaction_buffer`,
3% of the window, floored at 2,000 and capped at 40,000) but has **no trigger
that spends it**. `_HISTORY_KEEP = 8` drops turns by count, and the handoff
re-derives from the store when it does. That is closer to Codex's session-memory
tier than to summarisation, and it is the right default — but the threshold
should be derived the way Codex derives it rather than being a turn count.

Work: replace the `len(history) > _HISTORY_KEEP` trigger with a token threshold
read off `ContextUsage`, keeping the handoff as the mechanism.

### 2.2 Post-compaction re-read — ADOPT the idea, not the implementation

Codex re-reads up to 5 recently edited files after compacting, budget 50,000
tokens (5,000 per file). Labrynn's equivalent already exists and is better
suited to it: the handoff re-derives from the store, which is authoritative,
where a file re-read is a guess about what mattered. What Labrynn lacks is the
budget discipline — the handoff is not currently bounded by a number.

Note the cautionary tale: Codex v0.118 made this re-read cycle trigger
compaction roughly twice as often as v0.116. A re-read that costs enough to
trigger the next compaction is a loop.

### 2.3 Prompt caching — MEASURE FIRST, then act

The rules, from the current write-up:

- exact **byte-for-byte prefix** matching, 128-token granularity
- **1,024-token minimum** before anything caches
- cache read is **50% off** input price; cache write is free
- retention 5–10 min idle, **1 hour max**
- measured **~42% cost reduction at an 85% hit rate**

What breaks it: dynamic timestamps, randomised tool ordering, mid-session MCP
changes, compaction itself, and third-party proxies that drop
`prompt_cache_key`.

Labrynn already has the shape right — `PromptPlan` separates `stable` from
`volatile` and `stable_fingerprint()` exists so a test can prove two turns
serialise identically, and `PromptPlan.warnings()` flags a timestamp or run id
that has leaked into the prefix. **But the measured hit rate is currently zero:**
every probe this session returned `cache_read_tokens: 0`. Before any tuning,
find out whether `langchain_google_genai` passes an implicit-cache key at all.

One ordering note worth taking: Codex puts tool definitions at position 2, right
after system instructions, and Labrynn appends the wire schema to the stable
prefix — same place. Good.

### 2.4 Per-category usage accounting — DONE, 2026-09-11

`app/engines/context_usage.py`. Categories are derived from `Section` labels on
the blocks themselves rather than declared beside the assembler, which is the
one property that stops the panel and the prompt drifting apart.

Two clocks are reported separately and must stay separate: the per-call window,
and the run's cumulative spend against its budget.

### 2.5 AGENTS.md / CLAUDE.md — DOES NOT APPLY, and should not be copied

Codex walks from the Git root to the cwd collecting `AGENTS.md` /
`AGENTS.override.md`, 32 KiB cap, re-read every turn, surviving compaction.
Claude Code's advice is the same: persistent rules belong in `CLAUDE.md`,
because "compaction summaries are lossy by design".

Labrynn's users are data scientists working in a workspace, not developers in a
repo, and the equivalent durable layer already exists and is better: the
**store**. `workspace_state.build` re-reads it every turn and it survives
everything, because it is not a summary at all. Adding a file-based convention
on top would be a second source of truth for the same facts.

The transferable lesson is only this: **the durable layer must be re-read every
turn, not summarised into the transcript.** Labrynn now does that.

### 2.6 Context health telemetry — WORTH DOING, not yet scoped

Codex tracks compaction frequency and degradation over long sessions. Labrynn
has the raw material (`ContextUsage` per step, emitted over SSE) and no history
of it. Two questions it would answer that nothing answers today: does answer
quality fall as the window fills, and which category grows fastest per step.

---

## Not queued, decided against

- **Encrypted opaque compaction blobs** (Codex's `POST /v1/responses/compact`).
  Labrynn's whole posture is that a user can audit what the harness did. An
  AES blob the user cannot read is the opposite, and it binds compaction to one
  vendor's endpoint — which the universal LLM layer exists to avoid.
- **Model-driven compaction** (OpenCode exposes a `Compress` tool and lets the
  agent choose). Labrynn's agent is already told to be lazy with steps; giving
  it a tool whose only effect is on its own context invites spending research
  steps on bookkeeping.

---

## 3. The export moat has a hole, and the module that closes it is not wired

Status: **queued.** `pipeline_fragments.py` is 352 lines, has 23 passing tests,
and **zero importers outside the README**.

The product rule is that a pipeline cannot run outside Labrynn. `pipeline_engine`
stores a pipeline as a sequence of capability invocations rather than a file,
which holds that line — except for one capability. `sandbox_execute_python`
carries a `code` argument, and what the agent writes into it is an ordinary
self-sufficient program:

```
import pandas as pd
df = pd.read_csv(DATASET_PATH)
r = df['tickets'].corr(df['churn'])
```

Read that out of a database row, substitute a filename, and it runs anywhere.
So the biggest step of a promoted pipeline is protected by the doors around it
rather than by anything about its own shape.

`pipeline_fragments.decompose` closes that: it splits a script into single
statements, hoists the imports out into a `needs` list, and DROPS the statement
that loads the dataset so the stored fragment has no way to get data. After
decomposition nothing in the stored pipeline knows how to read a file.

### Why it is not a one-line wiring job

**There is no executor.** `decompose` produces fragments; nothing in `sandbox`
or `capabilities` can run them. Wiring it means building the other half:

- bind the dataset to the runtime's own name (`df` by default)
- supply the module objects named in `needs`, from the runtime, not from the
  fragment
- execute the statements in order in one namespace
- return stdout the way `sandbox_execute_python` does today

That is a change to the pipeline REPLAY path, so every promoted pipeline that
already exists has to keep running — the stored-`code` form cannot stop working
on the day the fragment form starts.

`tests/test_pipeline_fragments.py::test_it_is_not_wired_into_promotion_yet`
pins the gap deliberately and says what to do when it closes. It fails the day
`pipeline_engine` imports the module, which is the correct trigger.

Sequenced after the alpha work: it changes how a pipeline is stored, and the
current round is still finding defects in how a run is conducted.

---

## SQLite → JSONL: where it actually got to (2026-09-12)

Phases 1–4 complete. **Phase 5 is partial, and that is the honest status** —
"Phase 5 done" was claimed after flipping three readers without checking how
many there were.

### Readers flipped (5 of 17)

`run_steps`, `socratic_journal`, `latest_socratic`, `project_steps`,
`project_hypotheses` — each with a parity test asserting SQLite and JSONL
return the identical value.

### Readers still on SQLite (12)

| reader | why it is not trivial |
|---|---|
| `project_findings` | filters retracted findings; the rule lives in the read and is the only place it can be enforced |
| `project_gate_results` | returns `createdAt` from a SQLite column; the envelope carries ISO-8601 `at`. **The datetimes do not match** |
| `project_messages` | JOINs `gate_results` onto messages |
| `get_plan`, `pipeline_runs` | keyed by plan/pipeline id, not project — need a lookup to find the transcript |
| `latest_plan`, `project_plans` | straightforward once plans are addressable |
| `steps_for_projects`, `findings_for_projects` | **cross-project.** Where JSONL gets expensive, and where the welcome-screen incident would recur |
| `steps_that_wrote_data` | filters on tool and result keys inside the payload |
| `messages_awaiting_index` | anti-join against `mem`, which is NOT moving — the seam between the two stores |
| `append_message` | reads back the row it just wrote |

### Two decisions to make before Phase 6

1. **Datetime canonicalisation.** SQLite writes `datetime('now')`; the envelope
   writes ISO-8601 with a timezone. Any reader returning a timestamp cannot
   reach parity until one is authoritative. This is the encoding problem
   Phase 3 existed to surface, and it surfaced.

2. **Cross-project reads.** `steps_for_projects` and `findings_for_projects`
   are the shape the plan warned about: a directory scan across every project
   is the 7.7s welcome-screen incident with a new cause. They may simply stay
   on SQLite — the Cursor arrangement the plan predicted all along.

### Facts worth not re-deriving

- The migration's scope is **not** "who touches SQLite" but "who touches a
  table that MOVES". That cut it from 9 modules to 2 call sites.
- The **idempotency key is part of the contract.** Backfill dedupes on the
  envelope's `source`; an earlier version matched on a body `id`, and records
  written under the old key became invisible — 78 steps where SQLite had 39.
  `backfill` now refuses rather than duplicating.
- Record bodies must not carry provenance. `{"id": row_id, **payload}` is
  overwritten by a payload with its own `id`, which `program.py`'s socratic
  entries have. `source` lives in the envelope for that reason.

**Phase 6 must not start until every reader of a table has flipped.** Dropping
a table whose readers still query it is the one irreversible step in the plan.
