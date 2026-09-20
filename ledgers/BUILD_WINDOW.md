# BUILD_WINDOW — writing down the refusal Labrynn was already reading

BUILDER-Z1, foundation-chain **step 2: observed window learning.** Base commit
**`HEAD` on `main`** at start; every number below names the code it ran
(Standing Order 4). Driven by `backend\.venv\Scripts\python.exe`.

---

# PART 0 — GATE 3, WRITTEN BEFORE THE CODE

These three answers were written into this file **before** `capabilities.py` or
`client.py` were edited. Stated because BUILD_KVCACHE had to record the opposite
and a ledger that claims an ordering `git log` would not support is the drift
this project keeps paying for.

## 1. Delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and the sentence contains no benchmark noun.

**The user:** an operator who points Labrynn at their own inference server —
`LLM_BASE_URL=http://10.0.0.4:8000/v1`, a vLLM process started with
`--max-model-len 16384`, serving a model id the vendored registry has never
heard of.

**The workflow that fails:** `capabilities_for` misses, so `max_input_tokens` is
None, so `active_window_tokens()` returns None, so `detect_window` falls to its
conservative **32,000**. Every sub-budget is a fraction of that, so the harness
assembles a ~25,500-token transcript and sends it to a 16,384-token endpoint.
The provider refuses. `_is_context_error` recognises the refusal, `kind="context"`
is set, `complete()` correctly declines to reroute it ("every endpoint refuses
it") — **and then the fact is thrown away.** `AgentLoop._next_action` returns
None on the first non-ok result, so the run ends at step 0. The next run starts
from the same 32,000 and dies the same way. Forever, silently, with no probe
that could have been cheaper than the refusal that already happened.

The second user is the same story inverted: a `gpt-oss-20b` with 131,072 tokens
budgeted at 32,000 — 24% of its own context — which is the defect
`_board_fills` was written for and which returns the moment an id is served from
an endpoint the board does not cover.

## 2. What does this still REFUSE?

Six things, each with its case:

1. **It still refuses to ask the model.** Nothing in this build reads model
   *output*. The only inputs are (a) the token count of a prompt the harness
   itself assembled and (b) whether the provider's transport accepted or
   rejected it. A window is a property of the endpoint, not of the weights.
2. **It still refuses to name-sniff.** No `if "gemini" in model`. The key is the
   resolved `(provider, model, endpoint)` triple; an id it has never seen simply
   has no record.
3. **It still refuses to outrank the operator.** `settings.CONTEXT_WINDOW_TOKENS`
   and a live `llm.<attr>` both beat an observed bound, *including an observed
   refusal*. An operator running a 128k deployment of a 1M-window id must be
   able to say so. What is added is that the contradiction is **logged loudly**
   rather than silently swallowed.
4. **It still refuses to grow on weak evidence.** A success at N licenses N and
   nothing above N. There is no multiplier, no extrapolation, no "it took 40k so
   try 48k". See PART 3.
5. **It still refuses to let an acceptance beat a refusal.** Whatever the order
   they arrived in, the ceiling is applied last. An inverted bracket
   (accepted >= rejected, which means the two were measured under conditions
   that differ in something we are not keying on) resolves to the refusal.
6. **It still refuses to spend money.** Not one call is made that the product
   was not already making. Active probing is not implemented at all — it is not
   a flag that defaults off, it is absent.

## 3. Would this exist if the model were better?

**Yes — this is harness, not a prompt wearing a function's clothes.** A smarter
model cannot change what `--max-model-len` its server was started with, and
cannot report it: the same checkpoint served at 32k and at 131k answers that
question identically and one of those answers is wrong. Only the provider's
transport knows, and the only way it ever says so is by refusing.

---

# PART 1 — THE CENSUS

## What already resolved a window

| # | Layer | Where | What it actually did |
|---|---|---|---|
| 1 | the llm object | `context_engine._WINDOW_ATTRS` | Reads `max_input_tokens` / `context_window` / `max_context_tokens` / `n_ctx`. **None of the LangChain chat classes sets any of them**, which is why this function could once only ever return layer 4. |
| 2 | the operator | `settings.CONTEXT_WINDOW_TOKENS` | Default `0`, i.e. off. |
| 3 | the catalogue | `capabilities.active_window_tokens` -> `capabilities_for` | An **11-row** vendored `_REGISTRY` keyed on the exact `(provider, model)` pair, plus `_board_fills`, which asks OpenRouter's live board for the 445 ids no table can hold. |
| 4 | the fallback | `context_engine.DEFAULT_WINDOW_TOKENS` | **32,000.** |

`ModelCapabilities.max_input_tokens` is documented INFORMATIONAL and is never
used to refuse a call: a stale row must not reject valid work. `ContextBudget`
turns whatever comes out into `input_ceiling` and `available`, and every
sub-budget is a fraction of it — which is why the docstring's own history line
matters: before layers 2 and 3 existed, *"every window in the product was 32,000
regardless of what was running -- and since the sub-budgets are fractions of
this, every one of them was sized for 3% of a 1M window."*

## What already learned from a provider rejection

| Mechanism | Learns | Persists |
|---|---|---|
| `capabilities.record_unsupported` (via `client._demote`) | a FEATURE is unsupported | yes, `llm_observed_capabilities.json` |
| `capabilities.record_supported` | an UNKNOWN feature worked | yes, and it refuses to re-promote what a rejection demoted |
| `client._quarantine_from` | a named upstream ENDPOINT is bad | per-run |
| `client._breaker_record` | a provider is unreachable | in-process |

## And the gap, which is one line wide

`client.py:457` (`_CONTEXT_ERRORS`) carries **eleven substrings covering six
provider wordings**, each annotated with where it was read. `_is_context_error`
turns them into `kind="context"`. `_complete` even computes and LOGS the size:

    Prompt exceeded the context window for %s/%s (%s tokens estimated)

`_demote` then deliberately declines to demote anything on a context error —
that guard is the fix for "ONE long prompt stripped three capabilities off a
model for the life of the workspace". So the refusal was read, classified,
sized, logged, protected from being misfiled as a capability loss, put in the
result's `kind` — **and then dropped on the floor.** Every later run started
from the number that produced it.

This is the prefix cache's shape exactly: the provider's cache usage was read on
every single response and caching was never once requested. Reading the signal
and not learning from it is now a recognised pattern here, not an incident.

---

# PART 2 — WHERE `observed` SITS, AND THE ARGUMENT FOR IT

`detect_window` now resolves:

    1. the llm OBJECT's own attribute
    2. settings.CONTEXT_WINDOW_TOKENS
    3. the catalogue (registry row / OpenRouter board)
    4. the conservative default, 32,000
    then: the OBSERVED bound CLAMPS whatever 3 or 4 produced.

**Observed beats the catalogue** because the catalogue is a vendored snapshot of
what a model id USUALLY means, and an observation is what this endpoint actually
did with a real prompt. Strictly better evidence wins. **Observed beats the
default** for the same reason, only more so: 32,000 is not evidence at all, it
is the number chosen for when there is none.

**Observed loses to the override.** An operator running a 128k deployment of a
1M-window model id has to be able to say so and be obeyed; a harness that
silently overrode a configured value is a harness that cannot be configured, and
the next person debugging it reads a number in `.env` that the product is
ignoring. **Observed loses to the llm object** on the same argument one level
closer to the wire: a caller holding a configured client is the authority on
that client.

That leaves the uncomfortable case, and it is handled rather than hidden:
**when the override is contradicted by a refusal, the override still wins and
`_warn_if_contradicted` logs both numbers at WARNING**, naming the configured
value and the prompt size that was actually refused. Silently swallowing the
only piece of ground truth in the system would be worse than either outcome.
`test_the_operators_explicit_override_outranks_an_observed_refusal` asserts the
value AND the warning.

**The clamp is floor-then-ceiling, and the order is load-bearing.** An inverted
bracket — `accepted >= rejected`, which means the two were measured under
conditions differing in something not in the key — must resolve to the REFUSAL,
because the refusal is the hard evidence. Applying the ceiling last is what
guarantees that, and
`test_a_refusal_beats_an_acceptance_whatever_order_they_arrive_in` asserts it in
both arrival orders.

---

# PART 3 — THE ASYMMETRY

**A refusal at N proves the limit is below N, for every prompt, forever.** It is
a property of the endpoint, it applies immediately, in full, and to every later
call. `smallest_rejected_prompt_tokens` only ever comes DOWN: a larger refusal
never raises a smaller one back up, because two endpoints behind one name (or a
provider counting differently from us) must not be able to undo a shrink.

**A success at N proves that N fits. It proves nothing whatever about N+1.** So
a success raises the planning window to EXACTLY N. No multiplier, no
extrapolation, no "it took 40k so try 48k". Growing on a multiplier is how one
lucky call becomes a run that dies at step 0, and the harness already leaves 15%
utilisation headroom below whatever `detect_window` returns.

Stated as shapes rather than as a policy: **the shrink is a CEILING and the grow
is a FLOOR.** They are not symmetric operations on one number, and nothing in
the code treats them as such:

* the ceiling is `min(candidate, rejected - 1)` and applies to everything;
* the floor is `max(candidate, accepted)` and **never lowers a candidate** — a
  40,000-token success against a 128,000 catalogue row moves nothing, because
  "40,000 fitted" is not evidence that 128,000 would not
  (`test_the_floor_only_ever_goes_up_and_never_lowers_a_candidate`).

Where the floor earns its keep is the unregistered id: no catalogue row, so the
candidate is 32,000, and one real 40,000-token success proves 32,000 is wrong.
`test_a_grow_is_earned_and_stops_exactly_where_the_evidence_stops` walks it:
32,000 -> 40,000 on a 40,000 success, then 41,000 on a 41,000 success. One step,
each step paid for.

**Two further conservatisms, both deliberate, both in the safe direction.**

1. **The size is our own estimate of the prompt as the caller passed it**, which
   omits the JSON-schema envelope `_complete` appends. It UNDER-counts.
   Under-counting a refusal lowers the ceiling; under-counting a success lowers
   the floor. There is no version of this estimate being wrong that invents room
   the endpoint does not have.
2. **A refusal is a refusal of INPUT+OUTPUT, and we store it as an INPUT bound.**
   OpenRouter's live 400 says so in as many words: *"you requested about 279036
   tokens (213500 of text input, 65536 in the output)"*. Treating that as a
   WINDOW bound is conservative, because `ContextBudget.input_ceiling` then
   subtracts the output reserve from it again.

On a success the provider's own `usage.input_tokens` is more exact and is used —
but only through `min()`, because `usage` is SUMMED across repairs,
continuations and the rerouted retry, and a three-attempt success reported
straight would claim a prompt three times the size of the one that actually fit,
and raise the window ABOVE the truth
(`test_a_multi_attempt_success_does_not_inflate_the_lower_bound`).

---

# PART 4 — THE KEY, AND THE PROFILE SLOT

Key: **`provider/model@endpoint`**.

`endpoint` is not decoration. `settings.LLM_BASE_URL` redirects an existing
provider name at a proxy, a gateway or a local vLLM, and `{PROVIDER}_BASE_URL`
does it per provider, so `openai/gpt-4o` can mean api.openai.com at 128k and a
self-hosted gateway at 16k inside one deployment. A store keyed only on
`(provider, model)` would learn the small endpoint's refusal and apply it to the
large one (`test_two_endpoints_serving_one_model_id_do_not_share_a_bound`).
`_endpoint_id` asks `llm_factory._endpoint_for`, which is the ONE place that
knows the precedence; re-deriving it here is how the two-places-know-it defect
gets written, and this module's own docstring is about exactly that. The live
refusal in PART 7 landed under
`openrouter/openai/gpt-oss-120b@https://openrouter.ai/api/v1`.

**`profile` is a nullable FIELD, not a key component, and that is an argument
rather than a convenience.** Foundation-chain step 1 is not built:
`prompt_compiler.PROFILES` is keyed by MODEL ID and resolved inside
`_next_action`, so there is no per-turn profile to record, and inventing one
here would be a second mechanism BUILDER-Y1 would then have to delete. The slot
is present and null so step 1 fills it with no migration.

And on the merits: **a refusal is a refusal of a TOKEN COUNT.** An endpoint that
refused 40,000 tokens of one profile's prompt refuses 40,000 tokens of any
other's. Keying on profile would partition evidence valid across all of them and
make every profile re-learn the same bound by paying for its own failed run.
What the profile is genuinely good for is forensics — which prompt shape was in
flight when the bound moved — and that is what the field carries.

---

# PART 5 — THE THREAD BOUNDARY, VERIFIED BY EXECUTION

`_RUN_QUARANTINE` was a `ContextVar` in this same file; every provider call runs
inside a `threading.Thread`, a thread starts in a FRESH context, and so the
per-run quarantine recorded nothing for its entire life while every run reported
that it had routed around nothing. `PrefixStore` held one
`sqlite3.connect(check_same_thread=False)` and two threads writing raised
`InterfaceError`, because that flag permits cross-thread USE, not SIMULTANEOUS
use.

**Nothing here is a `ContextVar`, a thread-local or a held connection.** The
store is a file read and written per operation, and what is passed around is
integers. Verified by running it, not by reading it:

* `test_a_bound_recorded_inside_a_thread_is_visible_outside_it` — a bound
  written inside a worker thread is read back from the main thread.
* `test_concurrent_writers_do_not_lose_the_shrink` — eight threads released
  together on a `Barrier`, each recording a different refusal; the smallest must
  survive.
* `test_concurrent_acceptances_and_refusals_keep_both_bounds` — mixed writers,
  both bounds intact.
* the three end-to-end tests go through `LabrynnLLM.complete()`, which runs
  `_complete` inside `_call_with_result_timeout`, i.e. a real thread.
* and the live call in PART 7 crossed the same boundary against a real provider.

**AND A LATENT BUG FOUND WHILE DOING IT, IN THE PRIOR ART RATHER THAN IN MY OWN
CODE.** Every writer in `capabilities.py` is read-modify-write over a JSON file.
The atomic `os.replace` guarantees the file is never half-written; it does NOT
guarantee an update is not lost, and two threads that both load, both mutate
their own copy and both replace produce a silent last-writer-wins drop. That is
survivable for `record_unsupported` (re-learned on the next rejection, at the
cost of one call) and NOT survivable for a window shrink, which is paid for with
a failed run. `_WRITE_LOCK` now covers all four writers, `record_unsupported`
and `record_supported` included — one guard in the shared module rather than one
per caller. What it does not cover is two Labrynn PROCESSES against one
workspace; that needs a lock file or SQLite, and nothing measured justifies
either yet. Said in the code, not only here.

---

# PART 6 — BUDGETING WHEN THE STORE IS EMPTY, MISSING OR BROKEN

The existing code wraps the capability lookup for exactly this reason, and the
new layer keeps the property. **Every path returns the caller's candidate
unchanged rather than raising**, and every one is asserted:

* **no store at all** — `test_budgeting_works_with_no_store_at_all`: the
  catalogue's 128,000 comes through untouched.
* **no provider at all** — `test_budgeting_works_with_no_provider_at_all`: the
  conservative 32,000, with its usual reason string.
* **a broken store**, nine parametrised shapes: unparseable text, `[]`,
  `"a string"`, an entry that is not an object, and bounds that are negative,
  zero, `true` (a bool IS an int in Python and would read as a 1-token window),
  a string, or null. Every one resolves **exactly as an absent store does**, and
  `ContextBudget(window=...).available > 0` is asserted on each, so the answer
  is a usable budget rather than a sentinel.
* **an unwritable store** — `_save_json` monkeypatched to raise `OSError`:
  `record_prompt_rejected` must not raise and budgeting must not move.

`clamp_to_observed` and `_warn_if_contradicted` each carry their own
`try/except` and log at DEBUG. A capability lookup failing is a lost
optimisation; a run failing because of one is a product defect.

---

# PART 7 — WHAT WAS DRIVEN SYNTHETICALLY, AND THE TWO REAL CALLS

**The evidence base is synthetic, and that is not a compromise.** `backend/.env`
is gitignored, so a detached worktree has no key, `get_llm()` does not raise —
it logs `USING MOCK LLM` and returns canned text — and **a mock cannot refuse a
prompt for length.** An observed-bound test that appeared to pass against one
would be measuring nothing at all. So all 68 tests drive the recording path with
synthetic `CompletionResult`s and a scripted `BaseChatModel` that raises real
provider 400 wordings.

**Two real calls were then made, for confirmation, against the live
`openrouter/openai/gpt-oss-120b`, with `WORKSPACE_ROOT` repointed at a tmpdir.**

**1. A deliberate overflow. Cost: nothing.**

    Prompt exceeded the context window for openrouter/openai/gpt-oss-120b
    (213499 tokens estimated): Error code: 400 - "This endpoint's maximum
    context length is 131072 tokens. However, you requested about 279036
    tokens (213500 of text input, 65536 in the output)."

    usage: {'input_tokens': 0, 'output_tokens': 0, 'calls': 0, 'measured': False}

The 400 is returned before the request is routed, so the ledger recorded zero
tokens and zero calls: **an over-length refusal is not billed.** That is what
the call buys — proof that the live wording still matches `_CONTEXT_ERRORS`,
that `kind="context"` survives the thread, and that the store learns from a
genuinely live refusal — at no cost. What was written:

    openrouter/openai/gpt-oss-120b@https://openrouter.ai/api/v1
      smallest_rejected_prompt_tokens : 213499
      safe_input_budget               : 213498
      profile                         : null

**And `detect_window` stayed at 131,072.** Correct, and worth stating: 213,499
is above the catalogue's 131,072, so this refusal CONFIRMS the catalogue and
tells us nothing new. A refusal that confirms is not a refusal that shrinks.

**2. A nine-token success. Cost: 130 tokens, measured.**

    usage: {'input_tokens': 75, 'output_tokens': 55, 'cache_read_tokens': 64,
            'calls': 1, 'measured': True}
    largest_accepted_prompt_tokens: 9      safe_input_budget: 9
    detect_window: (131072, 'openrouter-catalogue row for ...')

`9` rather than `75` because `min(estimate, measured)` took our under-count —
the provider counts a chat envelope we do not. The conservative direction, by
design. And the window did not move, which is the floor rule working: a tiny
success must not drag a 131,072 window down to what happened to be sent.

Total spend for this ledger: **one unbilled 400 and one 130-token completion.**

---

# PART 8 — GATE 2, TWO DOMAINS SHARING NO VOCABULARY

`tests/test_a_refused_prompt_is_a_measurement_not_an_accident.py`, parametrised
over two prompt corpora with no noun in common:

* **a tea-estate plucking roster** — bush, flush, withering, roller, tippy.
* **a numismatic auction ledger** — obverse, mintmark, patina, die-crack, slab.

Neither is any benchmark's, and neither is on the excluded list (not
water-pressure/photometry, bicycle/vineyard, cold-chain/library, orchard/kiln,
grain-elevator/dental, cormorant/obsidian, glacier/switchboard, tannery/snowpack,
ferry/mushroom, launderette/choir, locksmith/bakery, cheese-cave/luthier,
aviary/foundry, saltworks/puppet-theatre, saltpan/radiosonde,
harbour-dredging/millinery, tram-depot/seed-bank, ropeway/cuneiform-archive,
pyrotechnics/subtitling, peat-bog/orbital-debris, bindery/seismograph).

**For this capability the second domain proves something specific:** the learner
is CONTENT-BLIND. The only property of a prompt it is allowed to read is its
size, so two corpora sharing no word must produce the same bounds at the same
length — `test_the_bounds_do_not_depend_on_the_vocabulary` asserts that
directly. A result that differed between them would mean the window learner had
learned a vocabulary, which is not a thing a window has.

**68 tests, all green.** Gate 1
(`test_no_benchmark_vocabulary_reaches_the_model.py`) is **7 passed**.

---

# PART 9 — WHAT AN OBSERVED BOUND CAN NEVER TELL YOU

Written down because this store's failure mode is being trusted past its
evidence.

1. **It cannot tell you the window.** It brackets it. `[largest_accepted,
   smallest_rejected)` is all there is, and both ends are reached by ordinary
   traffic, so the bracket can stay wide forever. Closing it is exactly what an
   active probe would buy, and an active probe costs real money — which is why
   it is absent rather than defaulted off.
2. **It cannot tell you why a prompt was refused.** The provider says "too
   long"; whether that is the model's window, an endpoint's `--max-model-len`,
   a gateway's body limit or a per-key policy is indistinguishable from here.
   All four are handled identically anyway: send less.
3. **It cannot separate input from output.** The live 400 counted 65,536 of
   reserved output against the same limit. What was refused is a TOTAL; we store
   it as an input bound, which is conservative and is not the same fact.
4. **It cannot tell you a smaller prompt would have worked.** A refusal at
   213,499 does not mean 213,498 fits.
5. **It cannot survive a silent endpoint change.** If a provider re-routes the
   same id to a bigger host tomorrow, yesterday's ceiling is now wrong and
   nothing in the traffic will ever raise it — the ceiling only comes down. The
   remedy is to delete the row, and that is a real limitation rather than a
   quibble. `ponytail: no TTL; add one if an endpoint is ever measured to grow.`
6. **It cannot tell you anything the model said.** By construction. Nothing in
   this path reads `result.text` or `result.data`
   (`test_the_model_is_never_asked_what_its_window_is` feeds it a completion
   claiming a 2,000,000-token window and asserts that number never reaches the
   store).

---

# PART 10 — FILES, AND WHAT IS NOT BUILT

Changed, all mine:

* `backend/app/engines/llm/capabilities.py` — the store, the two recorders,
  `observed_window`, `clamp_to_observed`, `_WRITE_LOCK` (which also closes the
  pre-existing race in the two capability writers), `_save_json` extracted.
* `backend/app/engines/llm/client.py` — `_record_window_observation`, called
  once from `complete()` beside `record_turn`, for the reason that method's own
  docstring already gives: "a per-return recording is one refactor away from
  missing the path that matters."
* `backend/app/engines/context_engine.py` — layer 5 of `detect_window` and
  `_warn_if_contradicted`.
* `backend/app/engines/llm/__init__.py` — exports.
* `backend/tests/test_a_refused_prompt_is_a_measurement_not_an_accident.py` — new.

**Not touched:** `agent_loop.py`, `prompt_compiler.py` (BUILDER-Y1 holds both
and has uncommitted work in them in this same tree), `distill.py`,
`objective.py`, `conclude.py`, `partial_report.py`, `antihallucination.py`,
`run_graph.py`, the ENGINE `capabilities.py`, `api/*`, `frontend/*`,
`scripts/*`.

**Deliberately not built:**

* **An active probe.** Absent, not defaulted off. The bracket converges on
  traffic the product already generates.
* **Parsing the stated limit out of the provider's prose.** Four of the six
  wordings state it, and reading it would converge in one step instead of two —
  at the cost of a SECOND per-provider wording table to keep correct beside
  `_CONTEXT_ERRORS`, which this file has already paid for twice. Marked
  `ponytail:` in `_record_window_observation` with that upgrade path.
* **A `ModelSessionState` / switch event.** Chain steps 3 and 4, which depend on
  typed distillation (BUILDER-Y3). `safe_input_budget` is the field it will
  read; it is stored, returned and asserted, and nothing else consumes it yet.
* **Cross-process locking.** Named in `_WRITE_LOCK`'s comment as what it does
  not cover.

**Corpus verified untouched at the end: 87 runs / 1,304 nodes** in
`%LOCALAPPDATA%\Labrynn\state\labrynn.db`. Both real calls ran with
`WORKSPACE_ROOT` repointed at a scratch directory.

**Pre-existing reds, not mine, confirmed at clean HEAD `f3318ad` in a detached
worktree driven by the shared venv:**
`test_integration_wiring.py::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch`
and `::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second`
both fail there with my changes absent — plus the one the brief already named,
`test_prompt_compression::test_every_schema_property_survives_compression`.

---

# PART 11 — WHAT THE MEASUREMENTS RAN AGAINST (Standing Order 4)

Every number in this ledger was produced by `backend\.venv\Scripts\python.exe`
against the **working tree** at `main` / `f3318ad`, not against a commit — and
that tree is shared. **BUILDER-Y1 has uncommitted edits to `agent_loop.py`
(+205) and `prompt_compiler.py` (+280) in it while I write this.** So:

* the 68 tests in my own file, Gate 1 (7 passed), and the neighbouring
  `test_a_long_prompt_is_not_a_model_limitation` /
  `test_a_provider_outage_is_not_a_research_failure` /
  `test_the_cache_is_never_a_place_a_claim_can_cite` (90 passed) exercise my
  files and are attributable to them;
* a whole-suite result from this tree is NOT attributable to either builder
  alone, which is why the two `test_integration_wiring` reds were re-run in a
  **detached worktree at clean `f3318ad`** before being called pre-existing.

The measured cost of the new layer: `detect_window` median **0.798 ms**, max
31.3 ms over 200 calls with a populated store (two small JSON reads and two
`describe_active_model()` calls). It is called at most a few times per turn,
against provider calls measured in seconds.

## CORRECTION, written after the fact rather than backdated

PART 11 above was written while BUILDER-Y1 still had `agent_loop.py` and
`prompt_compiler.py` uncommitted in this tree. **Y1 committed mid-session** (now
`e43a019`, and HEAD has since moved on again), so the final regression run holds
ONLY my four modified files plus my new test, and IS attributable:

```
pytest <61 test files importing context_engine / llm.capabilities /
       llm client / detect_window / ContextBudget / context_usage>
  -> 1325 passed, 5 xfailed, 2 failed in 297.63s
```

Both failures were then re-run in a **detached worktree at clean `e43a019`**,
with my changes absent, and **both fail there too**:

* `test_prompt_compression::test_every_schema_property_survives_compression`
  (`KeyError: type`) — the red the brief already named;
* `test_reachability::test_no_new_engine_module_becomes_unreachable` —
  *"engine module(s) nothing imports: [distill, objective]"*. My diff mentions
  neither module (`git diff | grep -E "distill|objective"` is empty); it is
  fallout from another track landing an engine nothing is wired to yet.

The earlier whole-suite run was abandoned rather than reported: it began before
those commits and finished after them, so its result describes a tree that no
longer existed at either end. **Corpus re-verified after everything: 87 runs /
1,304 nodes.**
