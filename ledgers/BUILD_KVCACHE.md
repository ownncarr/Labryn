# BUILD_KVCACHE — the prefix cache, and the measurement that sized it

BUILDER-X3, Wave 4 Track B. Base commit **`1175773`** ("Wave 4 track B: an
external KV cache as acceleration, never as memory"), branch `main`.

**Standing Order 4 — every number below names the code it ran.** All
measurement was done in a **detached worktree** (`git worktree add --detach
1175773`, removed at the end), driven by
`backend/.venv/Scripts/python.exe`. **No `git stash`, `git checkout --` or
`git restore` was run at any point, and nothing was junctioned, symlinked or
hardlinked into `backend/.venv`** — the worktree ran against the shared venv
by absolute interpreter path, which works because site-packages is absolute.

Files added, both mine:

* `backend/app/engines/llm/kvcache.py`
* `backend/tests/test_the_cache_is_never_a_place_a_claim_can_cite.py`
* six lines of exports in `backend/app/engines/llm/__init__.py`

`agent_loop.py`, `objective.py`, `conclude.py`, `partial_report.py`,
`antihallucination.py`, `run_graph.py`, `capabilities.py`, `recovery.py`,
`api/*`, `frontend/*` and `scripts/*` were **not touched**. The four lines the
loop would need are written out verbatim in PART 7 for BUILDER-X2.

---

# PART 0 — GATE 3, AND AN HONEST NOTE ABOUT WHEN IT WAS WRITTEN

**The gate says these three answers go in writing BEFORE the code. They did
not.** The brief's first instruction was that the first deliverable is a
measurement rather than an interface, and I ran the measurement first and then
wrote the module; these answers were written after `kvcache.py` existed. That
ordering is stated rather than backdated, because a ledger that claims an
ordering `git log` would not support is exactly the drift this project keeps
paying for. The answers below are the ones the code actually embodies — every
claim in them is checkable against the module — but the gate was satisfied
late, and a reviewer should read it that way.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Two reports, neither containing a benchmark noun.

**The person billed for the same eight thousand tokens fourteen times.** She
points Labrynn at a folder and asks one question. The run takes fourteen turns.
Measured below: **8,926 tokens of every one of those prompts are byte-for-byte
identical to the turn before** — the rules, the tool specifications and the wire
schema. She is billed for all fourteen copies at full input price. She files
against the invoice: *"it asked the same question fourteen times and paid to
re-explain itself each time."*

**The operator who bought a machine to run the model on.** He has a llama.cpp
server on a box under his desk, precisely so that nothing leaves the building.
The server can reuse a KV prefix across requests and will do it if asked. Nobody
asks it: grep of the whole `app/` tree at `1175773` returns **zero** occurrences
of `cache_control`, `cache_prompt`, `ephemeral` or `prompt_cache`. He files:
*"every turn re-runs prefill on eight thousand tokens it processed ninety
seconds ago."*

Neither sentence needs a benchmark. Both are the same fact: **the harness
already computes a perfect prefix boundary and has never told anyone where it
is.**

## Question 2 — what does this still REFUSE?

This is an ADDITION, not a relaxation, so the question is what the new thing
refuses. It refuses a great deal, on purpose:

* **It refuses to answer.** `PrefixCache.complete()` has exactly one exit and
  that exit is `llm.complete(...)`. There is no branch that returns a stored
  response. A prefix cache that answered would be a memo table keyed on a
  prompt, which is memory — the one thing the user's boundary forbids. Proven
  by execution: ten identical calls on one handle produce ten provider calls
  (`test_a_hit_still_calls_the_model_every_single_time`), and a mutant that
  returns `self._last` on a hit fails it.
* **It refuses to hold text.** Blocks are hashed on arrival and dropped. The
  handle has no field that can hold one, the table has no column that can, and
  the one caller-supplied string (`Section.label`) is cut to 32 characters of
  `[A-Za-z0-9_.:-]`. Proven by grepping the database FILE, including its WAL,
  for a sentence that was in the prefix
  (`test_the_store_holds_no_byte_of_what_it_describes`); a mutant that stashes
  200 characters of each block "for debugging" fails it.
* **It refuses to rebuild a prompt.** It holds no blocks, so `complete()` takes
  the plan the CALLER built and can only agree or disagree with it. A
  disagreement is a miss, never a repair. A mutant that treats a changed prefix
  as a hit fails `test_the_cache_cannot_rebuild_a_prompt_it_can_only_disagree`.
* **It refuses to report a saving it did not measure.** `tokens_saved` is the
  provider's own `cache_read_tokens` and nothing else. A 4,000-token prefix
  sent ten times with a provider that reports no cache usage yields
  `tokens_saved=0`, `hit_rate=0.0`, `measured=False`. A mutant that falls back
  to `prefix_tokens * hits` fails
  `test_a_provider_that_reports_no_cache_yields_no_saving`. **This is also the
  mock tripwire**: `get_llm()` does not raise when no key is configured, it
  logs `USING MOCK LLM` and answers with canned text — and a mock reports no
  usage, so it cannot produce a non-zero saving here. A number from this module
  is a number a provider sent.
* **It refuses to send a hint on a miss.** The hint means "you have seen this
  prefix"; on a miss that is false.
* **It refuses to send a hint for a prefix below the provider's own minimum**,
  and it asks `capabilities.min_cacheable_prefix_tokens` rather than keeping a
  second table of who caches what.
* **It refuses to cost the run anything when it breaks.** Every store call is
  wrapped; a cache that cannot write its bookkeeping logs and carries on, and
  `complete()` reaches the model either way.
* **It refuses to exist by default.** `LABRYNN_KV_CACHE` is unset, so
  `prefix_cache()` returns `NullPrefixCache`.
* **It refuses to claim window.** See PART 4.

## Question 3 — would this exist if the model were better?

Yes, and it has nothing to do with the model. What is in the request is decided
entirely by the harness before the model sees a byte, and the bill is paid at
the provider whatever the model then does. A perfect model cannot decline to be
charged for a prefix it has already been sent.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`,
7 passed, run at `1175773` with these files in the tree.

**Gate 2** — see PART 6.

---

# PART 1 — THE MEASUREMENT, WHICH IS THE FIRST DELIVERABLE

## 1.1 How it was taken, because "a real run" had to be earned

There is **no provider key on this machine of any kind.** The brief said
`OPENROUTER_API_KEY` was configured; it is not. Read through `app.config` at
`1175773`:

```
OPENROUTER_API_KEY EMPTY     LLM_API_KEY EMPTY     ANTHROPIC_API_KEY EMPTY
OPENAI_API_KEY     EMPTY     GEMINI_API_KEY EMPTY  DEFAULT_MODEL     EMPTY
```

and `llm_factory.describe_active_model()` during every run below returned
`{"provider": "mock", "model": "mock-labrynn-reasoner", "is_mock": true,
"reason": "no API key configured"}`. So a fresh live run was not available.

What IS available is **thirteen real runs recorded as artifacts** —
`backend/scripts/benchmarks/dabstep_*_run.json`, each holding the run's
question and every step's `thought`, `tool`, `args` and `observation` — and the
staged corpus they were taken on, `backend/_dab` (payments.csv, fees.json,
merchant_data.json, the two code tables, the manual).

So the measurement is a **replay**: the real `AgentLoop` is constructed on a
freshly staged workspace, `loop.llm` is replaced with a stand-in that returns
the recorded decision for each turn, and **the tools execute for real**. The
workspace evolves exactly as it did, so affordances and therefore
`reachable_tools` evolve exactly as they did, and what is recorded is
`plan.stable_text()` and the prepared wire schema **off the `PromptPlan` the
harness actually handed to `complete()`** — not a model of one.

Probe: `probe_replay.py` in the session scratchpad, run from the detached
worktree at `1175773`. **Corpus: the 13 `dabstep_*_run.json` artifacts, 142
agent-loop turns.** (`scripts/blade/*_run.json` were NOT replayed: their
datasets are not staged on this machine and replaying them against
`payments.csv` would measure nothing.)

## 1.2 The result

| | |
|---|---|
| runs replayed | **13** (142 agent-loop turns) |
| distinct stable prefixes **per run** | **2 — in every single run, with no exception** |
| byte-identical preamble on turns 2..N | **8,926 tokens** (5,038 rules + 3,888 wire schema) |
| invariant across **every** turn including turn 1 | mean **3,337** tokens |
| mean volatile tokens per turn | 4,557 (median 4,653) |

**The prefix is far MORE stable than the brief feared, and the instability is
one turn wide.** The roadmap's three reachability scenarios —
7,837 / 9,044 / 11,251 preamble tokens for empty / dataset / everything — are a
real spread, but they are a spread ACROSS WORKSPACES. Within one run, measured
on 142 turns, the preamble takes exactly two values.

## 1.3 Where turn 1 differs, named exactly

Probe `probe_delta.py`, run on `dabstep_2697`. Turn 1 and turn 2 both have 90
stable blocks. **Exactly two of them differ**, and both are tool
specifications:

* `finish` — a one-line headline on turn 1, its full specification afterwards.
* `test_precedence` — the reverse.

Cause: the ground gate. Before the run has observed anything,
`_next_action` does `reachable -= {"finish"}`, which compresses `finish` to a
headline; `read_document` and `map_relationships` also move as the workspace's
affordances change after the first `profile_dataset`. Net effect on the wire:

```
turn 1   rules 5,094 tok   wire schema 3,907 tok   total 9,001
turn 2+  rules 5,038 tok   wire schema 3,888 tok   total 8,926   (identical thereafter)
```

**A 75-token difference makes the other 8,926 a different cache entry.** On a
14-turn run that costs one extra full-price preamble out of thirteen possible
reads (~7%); on a 2-turn run (`dabstep_1`) it means the prefix is written twice
and read never. Worth naming and **NOT worth fixing from here**: closing it
means changing when the ground gate fires, which is `agent_loop.py`, which is
BUILDER-X2's file, and the gate exists for a measured reason (four runs quit at
step 1-2 with "Not Applicable" off a single document). Recorded as a fact, not
proposed as a patch.

## 1.4 What the number implies — the layer earns its complexity, but less than it looks

Against `dabstep_1433`'s own recorded usage (636,972 input tokens over 22
calls = 28,953 input tokens per call), the byte-identical preamble is
**8,926 / 28,953 ≈ 31% of input tokens.** That is the CEILING on what any
prefix cache can return on this workload, before any provider's own hit rate is
applied. The other ~69% is volatile by construction — objective, workspace
state, evidence ledger, affordances, HISTORY — and no prefix cache touches it.

**And 44% of that ceiling is not in the prompt at all.** Of the 8,926 identical
tokens, **3,888 are the wire schema**, which the client attaches as a native
structured-output field. `prepare_prefix(context_blocks)` on its own therefore
describes a prefix 44% smaller than the one the provider actually sees. That is
the single most important harness-specific fact in this whole item, and it is
why `schema` is a parameter of `prepare_prefix` and a component of the key.

---

# PART 2 — WHAT ALREADY EXISTED, AND WAS PROMOTED RATHER THAN REBUILT

The brief said five of the last eight builders found their premise already
satisfied. **Most of this one was.** What was found at `1175773`:

| the item's ask | already there | where |
|---|---|---|
| a stable/volatile prompt split | **YES, and it is already the prefix boundary** | `client.PromptPlan(stable=..., volatile=...)`; `stable_text()` renders first, `messages()` emits it as one `SystemMessage` |
| a prefix hash | **YES** | `PromptPlan.stable_fingerprint()` |
| a guard against volatile content in the prefix | **YES** | `PromptPlan.warnings()` already flags timestamps/uuids/run ids sitting in `stable` |
| the boundary is deliberate, not accidental | **YES** | `agent_loop.py:10542` — *"the stable prefix is still stable across most turns of a run and still caches… a prefix that changes every turn would miss the prompt cache on every turn"* |
| per-model "does this provider cache" | **YES** | `capabilities.supports_prompt_caching` + `min_cacheable_prefix_tokens`, with a recorded re-measurement where the flag flipped |
| cache tokens counted | **YES** | `budget.TokenUsage.cache_read_tokens` / `cache_write_tokens`, filled from the provider's own usage |
| cache hit rate reported to the user | **YES** | `api/usage.py` already emits `cacheHitRate`; `context_usage` already prints a CACHE line |
| an escape hatch to put a key on the request | **YES, and it is already safe** | `provider_extra`, merged last into call kwargs — and `client._record_unsupported` already refuses to demote a capability when a rejection names a `provider_extra` key |

**So `stats(handle) -> tokens_saved, hit_rate, cost_saved` is almost entirely a
promotion.** `tokens_saved` reads `TokenUsage.cache_read_tokens`, `cost_saved`
reads `openrouter_catalogue.pricing`. Neither number is computed twice. That was
the rule, not a convenience: this codebase's hand-typed copy of a fact beside
the thing it describes has drifted at least four times.

**What did NOT exist, and it is the finding.** Grep of `backend/app/` at
`1175773`:

```
cache_control   0 occurrences
cache_prompt    0 occurrences
ephemeral       0 occurrences
prompt_cache    0 occurrences
```

**Labrynn reads cache usage from every response and has never once asked any
provider for caching.** It is shaped perfectly for implicit prefix caching —
stable first, one SystemMessage, a byte-identical 8,926-token preamble — and
for the providers that need to be ASKED it says nothing. Consistent with the
recorded artifacts: `dabstep_1433` reports `cache_read_tokens: 0,
cache_write_tokens: 0` across 636,972 input tokens and 22 calls.

---

# PART 3 — THE INTERFACE, AND HOW "NEVER EVIDENCE" IS STRUCTURAL

`app/engines/llm/kvcache.py`. The user's four methods, on Labrynn's own types:

```python
class KVCacheProvider(Protocol):
    def prepare_prefix(self, context_blocks, *, provider, model,
                       schema=None, tokenizer="") -> PrefixHandle: ...
    def complete(self, handle, llm, new_prompt, *, schema=None,
                 budget=None, provider_extra=None): ...
    def invalidate(self, handle) -> None: ...
    def stats(self, handle=None) -> CacheStats: ...
```

Two implementations: `PrefixCache` and `NullPrefixCache`. Nothing else.

## 3.1 The cache key

`model · tokenizer · provider · system prompt version · TOOL SCHEMA VERSION ·
context block hashes`, as the user specified.

* **system prompt version** is carried by the block hashes. The system prompt IS
  one of the stable blocks, so hashing the blocks versions it. A separate field
  would be the same fact twice.
* **tokenizer** defaults to `provider/model`, because a tokenizer is a function
  of those two and this codebase has no registry of them. A caller serving one
  model through two tokenizers passes its own string and the key separates
  them. Inventing a constant that never varies would be a config for a value
  that never changes.
* **tool schema version** is its own component and it is load-bearing here for
  the reason PART 1.4 measured: **it is not in the prompt text at all.** In
  `agent_loop` the rules and the schema both derive from `reachable`, so they
  move together and cannot diverge; they diverge for any of the other eight
  `PromptPlan` call sites, which pass a fixed system prompt with whatever
  schema the task needs. Honest limit: **I found no live pair in this repo
  today that shares a prompt and differs in schema** — `acquire`'s two call
  sites share both, `converse` sends no schema. The component is in the key
  because the schema is 44% of the billed prefix, not because a collision has
  been observed.

## 3.2 Invalidation is a consequence

The key is content hashes, so a changed evidence block, paper or dataset
produces a **different key** and the stale prefix is never named again. Nothing
has to remember to invalidate. `invalidate()` exists for the other reason — an
operator clearing what a project accumulated —
and `test_a_changed_evidence_block_is_a_new_key_without_anyone_invalidating`
calls nothing.

## 3.3 "Never evidence", enforced by shape

Three properties, each with a test, and **each verified by a mutant that breaks
it**. Mutants applied in the detached worktree, module restored after each:

| mutation | test that caught it |
|---|---|
| M2 return `self._last` on a hit | `test_a_hit_still_calls_the_model_every_single_time` |
| M3 store 200 chars of each block "for debugging" | `test_the_store_holds_no_byte_of_what_it_describes` |
| M4 `tokens_saved = prefix_tokens * hits` | `test_a_provider_that_reports_no_cache_yields_no_saving` |
| M5 trust `Section.label` instead of sanitising it | `test_a_label_carrying_prose_is_sanitised_not_stored` |
| M6 send the hint on a miss too | `test_a_local_server_is_told_to_reuse_the_prefix` |
| M7 treat a changed prefix as a hit | `test_the_cache_cannot_rebuild_a_prompt_it_can_only_disagree` |
| M1 drop the schema version from the key | `test_the_tool_schema_version_is_part_of_the_key` (both domains) |

**Seven mutants, seven caught.** The strongest of them is M3, because the test
does not assert a property of the code — it opens `prefixes.db` and its WAL as
bytes and searches for a sentence that was in the prefix. Nothing a future edit
can say makes that pass.

The fourth property has no mutant because it is an absence: **the module
imports nothing from the evidence, grounding or run-graph side**, and nothing
there imports it. A cache that holds no text, cannot answer and cannot rebuild
a prompt is not a source a claim can cite, and the reason is not that a rule
says so.

---

# PART 4 — IT RETURNS NO WINDOW, AND THE TEST SAYS SO IN NUMBERS

`demote_finished_reads` returns **window** (BUILD_BUDGET: 2,246 tokens/turn
mean at a 32k window, 18,724 at 200k). This returns **cost and latency and zero
window**. The context ceiling is physical: a cached prefix still occupies every
byte of the window it occupied before.

`test_a_cached_prefix_still_occupies_the_whole_window` asserts it as an
identity: the prompt sent on a hit and the prompt sent on a miss are the same
plan and the same length. **A future argument that the demotion can be relaxed
"because the prefix is cached now" fails this test, which is why it exists.**
The two are complementary and the 31% ceiling in PART 1.4 is a COST ceiling,
not a window one.

---

# PART 5 — WHAT COULD NOT BE MEASURED, STATED RATHER THAN PROJECTED

**No end-to-end saving was demonstrated and none is claimed.** There is no
provider key on this machine — not even the OpenRouter one the brief expected —
so:

* **Unmeasured: whether any provider actually caches this preamble.** The 8,926
  byte-identical tokens are measured; the provider's hit on them is not.
* **Unmeasured: `_REQUEST_HINTS`.** `{"cache_prompt": True}` for the `custom`
  provider is read from llama.cpp's documented request field. It has **not**
  been confirmed against a live server, and the comment in the module says so.
  vLLM's automatic prefix caching is server-side and ignores the field; that is
  also unconfirmed here.
* **Unmeasured, and it is the one real gap in the design: Anthropic.** Anthropic
  needs a `cache_control: {"type": "ephemeral"}` marker INSIDE a content block.
  `provider_extra` is merged into call kwargs and cannot reach inside a message,
  so **this module cannot enable Anthropic prompt caching and does not pretend
  to** — `request_hint("anthropic")` returns `{}` and
  `test_nothing_is_added_to_a_request_for_a_provider_that_caches_implicitly`
  pins it. Closing that means changing how `PromptPlan.messages()` renders the
  stable block, in `client.py`, and **doing that blind against an unreachable
  provider is how this project ships regressions.** Left open, named here.
* **Unmeasured: latency.** A prefill saving is wall-clock, and there is no
  server to time.
* **Unmeasured: the blade corpus.** Its datasets are not staged here.

What IS measured: the prefix's invariance over 142 real turns, the thread
boundary, the absence behaviour, and every structural property in PART 3.

---

# PART 6 — GATE 2, TWO DOMAINS SHARING NO VOCABULARY

`tests/test_the_cache_is_never_a_place_a_claim_can_cite.py`, parametrised:

* **A tram depot overhead-wire inspection log** — pantograph, contact wire,
  substation, carbon strip.
* **A seed bank accession register** — accession, germination, vault, thaw.

No shared noun. Neither is any benchmark's, and neither is on the excluded list
(not water-pressure/photometry, bicycle/vineyard, cold-chain/library,
orchard/kiln, grain-elevator/dental, cormorant/obsidian, glacier/switchboard,
tannery/snowpack, ferry/mushroom, launderette/choir, locksmith/bakery,
cheese-cave/luthier, aviary/foundry, saltworks/puppet-theatre,
saltpan/radiosonde, harbour-dredging/millinery).

**Every structural property is asserted in both** — nine parametrised tests,
eighteen cases: no text stored, every value a hash or a count, a hit still calls
the model, the cache can only disagree, the schema version is in the key, a
changed block is a new key, the handle crosses a thread, the call is identical
without a cache, a provider reporting nothing saves nothing, and the window is
unchanged. **34 tests, all green**; the concurrency case was re-run eight times
after the fix in PART 8.

---

# PART 7 — THE WIRING, VERBATIM, FOR BUILDER-X2

**Nothing is wired.** The module is inert at `main`: `prefix_cache()` returns
`NullPrefixCache` unless `LABRYNN_KV_CACHE` is set, and nothing calls it.
Proven rather than asserted — the same recorded run replayed twice through the
real loop, once with the cache off and once with `LABRYNN_KV_CACHE=1` and
`LABRYNN_KV_CACHE_DIR` pointed at a temp directory:

```
cache OFF   prefix fingerprints ['f3bc60f0','d27cfbe7' x7]  schemas ['23eed69a','70ae6b35' x7]
cache ON    prefix fingerprints ['f3bc60f0','d27cfbe7' x7]  schemas ['23eed69a','70ae6b35' x7]
```

Identical turn for turn, including token counts and turn count.

If X2 wants it live, this is the whole change in `_next_action`, at the
`res = self.llm.complete(...)` line (`agent_loop.py:10664` at `1175773`):

```python
        # THE PREFIX CACHE. Optional, off unless LABRYNN_KV_CACHE is set, and
        # never evidence: it changes what is SENT and never what comes back.
        # The handle is a plain value, deliberately -- it is prepared here and
        # read inside the thread `client._call_with_result_timeout` spawns.
        handle = self._prefix_cache.prepare_prefix(
            prompt.stable, provider=self.llm.provider_name,
            model=self.llm.model_name, schema=schema)
        res = self._prefix_cache.complete(
            handle, self.llm, prompt, schema=schema, budget=self.budget)
```

with, in `AgentLoop.__init__` beside `self.llm = LabrynnLLM(...)`:

```python
        from app.engines.llm.kvcache import prefix_cache

        self._prefix_cache = prefix_cache()
```

Two caveats X2 should price before taking it:

1. `self.llm.provider_name` / `model_name` do not exist on `LabrynnLLM` at
   `1175773`. The resolved provider and model are on the RESULT
   (`res.provider`, `res.model`), which is after the fact. Either read
   `llm_factory.describe_active_model()` before the call, or pass `""` and
   accept that the key does not separate providers until a model is resolved.
   **I did not add an accessor to `client.py`** — it is a shared file two other
   builders are in, and the handle is correct without it, just coarser.
2. `handle` is prepared every turn. That is one sha256 over ~20 KB, measured
   below a millisecond, and it is what makes the key correct when reachability
   changes at turn 2.

---

# PART 8 — THE THREAD BOUNDARY, AND THE BUG IT FOUND

The brief warned that `_RUN_QUARANTINE` was a `ContextVar` and every provider
call runs in a `threading.Thread`, which starts in a FRESH context — so the
per-run quarantine never saw a single write. **Verified by execution rather than
by reading**, at `1175773`, in the worktree:

```
handle read from a ContextVar inside the worker thread : NoneType
handle PASSED as a value into the worker thread        : PrefixHandle f72cdb941c0c
```

So nothing in this module is ambient. Grep of `kvcache.py`: `ContextVar` — 2
occurrences, **both in the docstring explaining why there are none**;
`threading.local` — 0; `thread_local` — 0; `global ` — 0. A `PrefixHandle` is a
frozen dataclass the caller passes, so it crosses the boundary the way an
integer does, and
`test_a_handle_survives_the_thread_the_provider_call_runs_in` prepares on the
main thread and calls `complete` inside a worker, in both domains.

**AND THE TEST THAT CROSSES THE BOUNDARY FOUND A REAL BUG ON ITS FIRST RUN.**
`PrefixStore` originally held one `sqlite3.connect(..., check_same_thread=False)`
for its lifetime. Two threads writing it raised:

```
sqlite3.InterfaceError: bad parameter or other API misuse
```

`check_same_thread=False` permits cross-thread USE; it does not make one
connection safe for SIMULTANEOUS use. Every provider call in this codebase runs
in its own thread, so **that connection would have failed in production and
nowhere else.** Fixed by opening a connection per operation under WAL — it costs
microseconds a few times a turn and needs no lock held across a commit. Re-run
eight times clean, then the test was widened from 2 threads × 5 rounds to
4 × 25.

This is the lesson BUILD_PROVIDER recorded, arriving again from the other side:
a capability whose tests never cross the boundary its production caller crosses
has no coverage at all. Here the test crossed it and the bug surfaced in three
seconds instead of in a user's run.

---

# PART 9 — WHAT MUST NEVER BE CACHED

Asked for explicitly, and the answer is shorter than it looks because the
architecture already refuses most of it:

1. **A RESPONSE.** Not the model's answer, not a tool result, not a verdict, not
   a conclusion. A prefix cache caches an INPUT PREFIX. The moment it returns a
   reply it is memory, and `complete()` has one exit so that it cannot.
2. **ANY BLOCK'S TEXT.** Not evidence, not a document body, not a finding, not
   a figure, not the reading ledger, not HISTORY. Only hashes. If a claim could
   be resolved out of this store, the store would be a second place a fact
   lives, which is this project's most expensive defect.
3. **ANYTHING IN `PromptPlan.volatile`** — objective, workspace state, evidence
   ledger, affordances, handoff, HISTORY, the per-turn instruction. Measured
   above at a 4,557-token mean per turn. It changes every turn by construction,
   so caching it would be a cache that never hits, and `PromptPlan.warnings()`
   already flags volatile-looking content that drifts into the stable half.
4. **ACROSS PROJECTS OR PERMISSION SCOPES.** The key carries content hashes, so
   two projects share an entry only when their prefix bytes are identical — a
   shared SYSTEM_RULES prefix, never a shared evidence block. That is
   per-project and permission-scoped by construction rather than by a check
   someone has to remember, and the cache dir is per-user and local-first
   anyway.
5. **ANYTHING THE RUN GRAPH IS THE AUTHORITY FOR.** Steps, nodes, edges,
   conclusions, provenance. The canonical memory stays in SQLite and the run
   graph; this module is a performance index over bytes that were going to be
   sent regardless, and if it is deleted the only thing lost is money.

---

# PART 10 — TEST STATE AT HANDOFF

* `tests/test_the_cache_is_never_a_place_a_claim_can_cite.py` — **34 passed**,
  run three times.
* `tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed**
  (Gate 1).
* `pytest tests/ -k "llm or prompt or provider or budget or window or schema or
  cache"` — **580 passed, 1 xfailed, 2 failed.** One failure was mine
  (the sqlite concurrency bug, PART 8, now fixed). The other is **pre-existing
  and not mine**:

  ```
  FAILED tests/test_prompt_compression.py::test_every_schema_property_survives_compression
  KeyError: 'type'  (tests/test_prompt_compression.py:490)
  ```

  Reproduced at `1175773` in a clean detached worktree with `kvcache.py` and my
  test file **removed from the tree entirely**, so it is red at HEAD
  independently of this work. Flagging it rather than fixing it — it is in
  schema/compression territory and another builder may already be in it.

Re-run after the other builders' commits landed, at `4c9af11`: **41 passed**
(34 cache + 7 Gate 1). The detached worktree was removed; `git worktree list`
no longer shows it.

---

# PART 11 — I CONTAMINATED THE RUN CORPUS AND PUT IT BACK

Reported because the corpus is evidence and a silent +18 would have been
somebody's wrong measurement next week.

The replays drive the REAL `AgentLoop`, which persists to the REAL store. The
worktree's workspace was its own directory, but `state_root()` resolves to the
user state directory regardless, so **fifteen mock-driven replay projects and
eighteen runs were written into the shared corpus** the brief describes as
87 runs / 1,304 nodes. They were not real runs — every decision was replayed
from an artifact and the model was the mock — so leaving them would have put
eighteen fabricated runs into the pool any later measurement samples.

Backed up first (`%LOCALAPPDATA%\Labrynn\state\labrynn.db.bak-kvcache-1789887906`,
4.5 MB, kept), then deleted by the only pattern that names them —
`project_id LIKE 'kvprobe-%' OR 'kvdelta-%'` across `run_edges`, `run_nodes`,
`runs` and `projects`:

```
before   runs 105   nodes 1855   projects 92
after    runs  87   nodes 1304   projects 78
```

**87 / 1,304 — exactly the figures the brief stated.** That is the proof the
deletion took my rows and nothing else: had the pattern been too broad the
counts would have undershot, and had it been too narrow they would have
overshot.

**The lesson for the next builder who replays a run:** a replay is a real run as
far as the store is concerned. Point `WORKSPACE_ROOT` at a temp directory before
replaying (`state_root()` then gives you a sibling `.labrynn` of your own and
the corpus is never touched), or budget for the cleanup. I did the cleanup;
repointing would have been cheaper and is the right habit.
