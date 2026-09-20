# BUILD_PROVIDER — Wave 3 item 1, Provider Reliability Layer

BUILDER-W1. Base `6d3672c`. Gate 3 committed first at `08eb4b4` (in `ARCH.md`,
so the ordering is in `git log` rather than asserted here); the code is
`d7b573f`, with the README at `f2cf5f6`. Files touched:
`app/engines/llm/client.py`, `app/engines/llm/README.md`, and one new test
module.
`agent_loop.py`, `conclude.py` and `antihallucination.py` are other builders'
and were not touched — the three lines `agent_loop.py` would need are written
out verbatim in PART 7.

**Standing Order 4.** Every number below names the code it ran. All measurements
are taken in **detached worktrees** (`git worktree add --detach`, both removed),
never in the shared tree: `6d3672c` is the BEFORE, `d7b573f` is the AFTER.

---

# PART 1 — THE CENSUS, AND THE BRIEF'S PREMISE WAS HALF RIGHT

The brief said to expect that most of this already exists. It does. It also
said to expect that the real defect is that it never fires. **That is not what
it was either.** Both mechanisms fire. Neither could ever fire *in time*.

| the ask | verdict | what is actually there |
|---|---|---|
| health state before/after every failed call | **EXISTS** | `_BREAKER: dict[(provider, model) -> {failures, open_until}]`, written on every transport outcome including success (`_breaker_record(..., failed=False)` clears it), read before the call (`_breaker_is_open` degrades, does not raise) |
| quarantine provider-specific errors immediately | **EXISTS, HALF-REACHABLE** | `llm_factory.quarantine_endpoint` + `_QUARANTINED` + `_RUN_QUARANTINE` + `_routing()`'s `ignore`, all real. Reached from **one** call site: `_demote`'s `_NOT_ABOUT_THE_MODEL` branch |
| retry with an alternate route/model before killing a run at step 0 | **ABSENT** | zero occurrences of `fallback_model`, `alternate`, `next_model`, `try_model`, `MODEL_FALLBACKS`, `retry_with` in `llm/client.py` + `llm_factory.py` at `6d3672c` |
| provider failure is infrastructure, not research failure | **EXISTS as a TAXONOMY, not as a BEHAVIOUR** | `CompletionResult.kind` distinguishes twelve causes and `agent_loop._KIND_STOP` maps each to a door. The taxonomy is excellent. The run still dies. |

## 1.1 The error classification is already very good, and I reused it rather than writing a second one

`client.py` carries `_AUTH_ERRORS`, `_AUTH_ERRORS_BROAD` + `_FEATURE_PHRASES`,
`_CONTEXT_ERRORS`, `_RATE_LIMIT_ERRORS`, `_CAPABILITY_ERRORS`,
`_NOT_ABOUT_THE_MODEL`, `_REFUSAL_MARKERS`, and `_CallError.kind` with six
values. Each one has a measured incident in its comment and each is ordered
against the others on purpose (auth before capability, context and rate-limit
ruled out inside `_is_capability_error` rather than at one call site).

**So the provider-vs-request discrimination this item asks for is already
computed, once, in the right place.** Writing a second classifier in the retry
path would be this codebase's most-repeated defect — the hand-typed list beside
the thing it describes, which has drifted four times (`OP_NAMES`,
`OP_ARGUMENT_NAMES`, `_GROUNDING_TOOLS`, `conftest.PROVIDER_KEYS`). The reroute
reads `kind`. That is the whole discriminator.

## 1.2 THE THREE DEFECTS, each verified by execution

### (a) `_RUN_QUARANTINE` is invisible from the only path that uses it

`_call_with_result_timeout` and `_call_with_thread_timeout` both run the
provider call in a `threading.Thread`. **A thread starts in a fresh context, not
a copy of its parent's**, so every `ContextVar` reads its default inside the
worker — and the whole provider path (`_resolve` → `get_llm` → `_routing`, and
`quarantine_endpoint` on the way back) runs inside it.

Measured at `6d3672c`, in a clean detached worktree:

```
main thread     _RUN_QUARANTINE.get() is set
worker thread   _RUN_QUARANTINE.get() is NoneType
the run's set after the worker quarantined an endpoint    []
the process-wide set                                      ['Saltmarsh']
```

`_RUN_QUARANTINE` was added, in its own words, because *"two concurrent
investigations shared its routing decisions in both directions — A's quarantine
narrowed B's funnel, and B starting up CLEARED A's mid-flight."* **Every
quarantine ever taken fell through to the process-wide set instead, which is
precisely the cross-run bleed it exists to prevent.** The comment was the
specification and the code had drifted. Standing Order 2, again.

**AND THE READER WAS ALREADY BUILT AND ALWAYS SAW NOTHING.** `agent_loop.py:4727`
calls `begin_run_quarantine()` at the start of a run and `agent_loop.py:6004`
reads `quarantined_endpoints()` into `RunState.quarantined_endpoints`
(`run_state.py:221`) — the run's own "what I routed around" field. Because
`quarantined_endpoints()` returns `_QUARANTINED if own is None else own`, and
`own` is the run's set the moment `begin_run_quarantine` has run, the main
thread read **the empty run set** while every actual quarantine sat in the
process set the worker had written to. Measured, same probe at both commits:

```
                                                   6d3672c        d7b573f
what the run panel reads, quarantined_endpoints()   ()            ('Saltmarsh',)
what actually got quarantined (process set)         ['Saltmarsh'] ['Saltmarsh']
```

**Every run in this product has reported "I routed around nothing" while the
harness was routing around endpoints.** That is Wave 3's stated theme exactly —
the engine was right and the fact died before the reader saw it — and here it
died at a thread boundary.

**And there is a 200-line test file for this, entirely green.**
`tests/test_a_bad_endpoint_is_left_out_of_the_funnel.py` holds 14 tests
including `test_a_run_gets_its_own_quarantine_not_the_processs` and
`test_a_run_in_flight_is_not_narrowed_or_wiped_by_another`. **Not one of them
calls `LabrynnLLM.complete()`** — every one drives `quarantine_endpoint` or
`_demote` directly, from the main thread, where the ContextVar works perfectly.
The unit was tested; the path was not, and the thread boundary sits exactly
between them. Worth recording as a test-design lesson rather than a blame:
a capability whose tests never cross the boundary its production caller
crosses is a capability with no coverage at all.

### (b) A transport failure quarantined nothing

`_quarantine_from` had exactly one caller. An aggregator returning
`Upstream error from <X>: Internal Server Error (500)` names a sick endpoint
exactly as precisely as one returning a tool-protocol rejection, and it
classifies `transport` — a branch that recorded a breaker failure and returned.
The next call was routed straight back at the same endpoint.

### (c) Both mechanisms are "help the NEXT call", in a path with no next call

```
_routing() is rebuilt inside _resolve() -> get_llm();  _complete resolves ONCE
   => a quarantine learned during a completion reaches the NEXT completion
_BREAKER_THRESHOLD = 3
   => measured at 6d3672c: complete() #1 failures=1, #2 failures=2, #3 OPEN
AgentLoop._next_action returns None on the FIRST non-ok result -> the run breaks
   => a run that dies at step 0 makes exactly ONE completion
```

**So at step 0 neither the quarantine nor the breaker can act on what the call
just learned.** The capability existed twice over and was unreachable at the one
moment it was built for. That is the shape the brief predicted, with the
mechanism one layer further in than expected.

---

# PART 2 — THE STORED-CORPUS BASELINE, AND THE CORPUS IS GONE

**Reported first because it invalidates the brief's evidence plan.**

```
config.state_root()                 C:\...\Labryn\backend\.labrynn
labrynn.db                          282,624 bytes, page_count 69, freelist 0
runs                                0          steps      0
findings / gate_results / run_nodes 0          every table 0
every other *.db under the repo     none
```

At `6d3672c` the state database holds **schema and nothing else**. The ~255
runs / 2,813 steps the brief points at do not exist at that path and no other
SQLite file under the repository holds them. **The "how many stored runs died at
step 0 from a provider-side error" query cannot be run.** I am not going to
manufacture a number for it.

## 2.1 What CAN be cited, attributed to its producer

Standing Order 3 — cite the producer, not the peer. These are prior rounds'
measurements, named as theirs:

| producer | measurement | class |
|---|---|---|
| `client.py` `_NOT_ABOUT_THE_MODEL`, from the round that wrote it | **12 of the first 15 runs of a 62-run sample** died on `Upstream error from Groq: Tool choice is required, but model did not call a tool` | provider-specific, **step 0/1** |
| `client.py` `_CAPABILITY_ERRORS`, same round | BLADE `reading`, `attempted to call tool 'read_file' which was not in request.tools`, **twice in a row, at step 0 and step 1**; *"the run died with nothing measured, having spent one call"* | provider-specific, **step 0** |
| MEASURER, `ledgers/inbox/MEASURER.md:153` | **2 of 6** runs logged `Upstream error from Groq: attempted to call tool 'transform_data' which was not in request.tools` | provider-specific |
| PULSE, round 3, `LOGBOOK.md:1466` | grepped every stored log, artifact and jsonl for the provider quarantine firing — **ZERO HITS** — and declined to build persistence for it on that basis | the quarantine's own frequency |

**Read together they say something specific, and it is not "build more".** The
dominant measured class of step-0 provider death is the **tool-protocol
rejection**, and the quarantine built for it already handles it: at `6d3672c`
all three of those wordings classify, step the ladder down, refuse to demote the
model, and quarantine the named endpoint. *That work is done.* PULSE's zero
hits are consistent with it — he grepped for the quarantine firing in **stored**
evidence, and nothing persists it.

**So the honest proportionality call is: this is not a large frequency, and the
build is small.** What remains uncovered is the class nobody has measured
because nothing stores it — the 5xx / dropped-connection / hung-call family,
which at `6d3672c` quarantines nothing and retries nothing. Three lines of
behaviour, not an engine.

---

# PART 3 — WHAT WAS BUILT

Three changes, all in `app/engines/llm/client.py`. Nothing new was added that
already existed; two of the three are promotions of code that was already there.

1. **`_in_a_thread(fn, name)`** — the two wall-clock guards now build their
   worker with `contextvars.copy_context().run`. Reads see the run's quarantine
   set; writes reach it too, because the value is a mutable set that
   `quarantine_endpoint` mutates in place. *(Stated in the docstring: a
   `ContextVar.set` from inside a worker still does not propagate back.)*
   *Blast radius of `copy_context`, checked rather than assumed:* there are five
   `ContextVar`s in `app/` (`_THREAD_PROJECT`, `_RUN_FLOW`, `_RUN_QUARANTINE`,
   `PROGRESS_SINK`, `_RETRACTING`). The callable these workers run is
   `LabrynnLLM._complete`, which reaches only `app.engines.llm.*` and
   `llm_factory`; grepped, none of the other four appears anywhere under that
   path. So exactly one ContextVar changes behaviour, and it is the one this is
   for.

2. **The transport branch calls `_quarantine_from(error.detail)`** — the same
   function, on the same evidence, from the second place that has it. A note is
   added to the result naming the endpoint that left the funnel.
3. **`complete()` reroutes and retries ONCE, for `kind == "transport"` only.**
   The second `_complete` re-resolves, so it is served a routing block that now
   excludes the endpoint the first attempt named. `usage` and `attempts` carry
   both halves. **If the retry does not answer, the FIRST result is returned**
   (PART 5).

**What was deliberately NOT built: an alternate MODEL.** An alternate route is
free — same model, different upstream, already supported by `_routing()`. A
fallback model list is new configuration, a silently weaker answer, and a second
thing to keep in sync, and no measurement on record shows a run dying where a
different model would have helped and a different route would not. Declared in
`ARCH.md` under Gate 3 before the code, not rationalised after.

**Also NOT built: persistence for the health state.** PULSE refused it with a
reason that is still correct — *"a stale quarantine is one this process never
measured and cannot unlearn, so a vendor fixes an endpoint and every future
process on the machine routes around it silently forever"* — and the process
cache already gives the next run in this process the benefit.

---

# PART 4 — THE DISCRIMINATION, AND ITS FALSE-POSITIVE RATE ON REAL ERRORS

The brief asked for the line to be drawn and for the false-positive rate on
**real stored errors, not invented ones**. The stored corpus is gone (PART 2),
so the corpus is **21 provider error strings recorded as MEASURED in this
repository** — `client.py`'s own comments (each written beside the incident it
caused), `ledgers/inbox/MEASURER.md`, and `tests/test_llm_hardening.py`. Six are
marked SYNTH in the probe: standard 5xx / connection / read-timeout shapes for
which this repository holds no verbatim example, because nothing stored one.

Every row below is the **shipped code's own decision**, executed — not a reading
of it. Probe: `census.py`, run in a detached worktree at each commit.

```
                                                      6d3672c            d7b573f
truth     kind         error (abbreviated)          quar?  att       quar?  att
provider  capability   Upstream ... not in request.tools   YES   4       YES   4
provider  capability   Upstream ... tool call validation   YES   4       YES   4
provider  capability   Upstream ... did not call a tool    YES   4       YES   4
provider  transport    Upstream ... Internal Server Error   no   1       YES   2
provider  transport    Upstream ... 503 service unavail.    no   1       YES   2
provider  transport    APIConnectionError: Connection err   no   1        no   2
provider  transport    ReadTimeout: read operation timed    no   1        no   2
provider  transport    provider call exceeded 180s limit    no   1        no   2
provider  transport    error code: 502 - Bad Gateway        no   1        no   2
request   context      maximum context length is 8192       no   1        no   1
request   context      prompt is too long: 205331 > 200000  no   1        no   1
request   context      input token count exceeds maximum    no   1        no   1
request   context      Too many tokens in prompt            no   1        no   1
request   rate_limit   error code: 429 rate limit reached   no   1        no   1
request   rate_limit   RESOURCE_EXHAUSTED: quota exceeded   no   1        no   1
request   auth         error code: 401 invalid_api_key      no   1        no   1
request   auth         Incorrect API key provided           no   1        no   1
request   capability   got an unexpected keyword 'provider' no   4        no   4
request   capability   Unrecognized request argument        no   1        no   1
request   capability   response_format is not supported     no   1        no   1
request   capability   403 Unauthorized: does not support   no   1        no   1
```

## 4.1 The confusion matrix, on the ONE action that removes capacity

```
                                            6d3672c      d7b573f
provider error, endpoint quarantined            3            5
provider error, NOT quarantined                 6            4
REQUEST error, endpoint quarantined  <- FP      0            0
request error, not quarantined                 12           12
```

**FALSE-POSITIVE RATE: 0 of 12 (0%), unchanged.** No request-side error removes
an endpoint, before or after.

**And the four remaining "false negatives" are not false.** All four are
transport failures that **name no upstream** (`Connection error`, `ReadTimeout`,
a wall-clock kill, a bare 502). `_quarantine_from` deliberately returns `""` for
an unattributed failure, and that is the guard that makes this safe: guessing
which endpoint served a call and removing it on that guess takes working
capacity out of the funnel for nothing. `_routing`'s own history is what an
emptied funnel cost — 14 endpoints to 0, *"every run died with a 404 before its
first step"*. Those four are correctly not quarantined **and are now retried**,
which is the right remedy for a dropped connection.

## 4.2 The reroute's own false-positive rate

```
request-side errors that trigger a reroute            0 of 12
provider-side errors that trigger a reroute           9 of  9   (of which 3
   already had the ladder + quarantine; 6 had nothing before)
```

The refusals are enumerated in `ARCH.md` Gate 3 and **asserted by execution**,
not by comment: `capability`, `local`, `context`, `rate_limit`, `auth`,
`refusal`, `budget`, `no_provider`, `timeout`, `unreachable`. The two that
matter most for the hazard class the brief named:

* **`refusal` — the MODEL declined.** That is research content. Rerouting it is
  shopping for a provider that will say yes.
* **`local` — our own argument binding failed, nothing was contacted.** This is
  the named incident that cost this project a day: a routing kwarg raised
  `got an unexpected keyword argument`, was filed against the vendor, and
  removed a strategy from that model for every later run. A harness bug must
  not cost an endpoint its place either.

`test_only_an_infrastructure_fault_is_rerouted` and
`test_our_own_binding_bug_never_costs_a_provider_its_place` are those two
sentences as executable assertions, in both domains.

---

# PART 5 — THE ONE THING THE SUITE CAUGHT THAT I HAD WRONG

My first version let the retry's result win unconditionally. That turned
`test_provider_call_has_a_labrynn_wall_clock_timeout` (green at `6d3672c`) red:

```
before  reason = "provider call exceeded 1s wall-clock limit"
after   reason = "structured output failed on every available strategy
                  (native_schema, forced_tool, json_mode, prompt_extract): ..."
```

The first attempt hit a hanging upstream; the second met what the degraded
endpoint did next. **And `classify_stop` renders "structured output failed" to
the operator as *try a different model*** — the wrong instruction for a provider
that was hanging, and the exact mis-report this file already paid for once over
a 401 (`_AUTH_ERRORS`' own comment: *"Two different facts needing two different
user actions, and the wrong one was reported."*).

So: **the retry wins only when it answers.** On a second failure the first
result is returned, with a note saying a reroute was tried and what it met. That
also keeps this change's blast radius at zero for every existing failure
contract — a transport failure still reports as `transport`, with the reason it
always had.

Worth recording plainly: **the "pre-existing failure" note on that test in
`PROVER.md` and `PULSE.md` is stale.** It passes at a clean `6d3672c`. I only
found that out by running the BEFORE worktree instead of believing the ledger,
which is Standing Order 3 earning its place again.

---

# PART 6 — THE PROOF

`tests/test_a_provider_outage_is_not_a_research_failure.py` — **22 tests, all
parameterised over two domains.**

## 6.1 GATE 2 — two domains sharing no vocabulary

The domain here is the **provider ecosystem**, because that is where this fix
could overfit: a rule keyed to one vendor's wording, one endpoint's name or one
model's id has learned a vendor rather than an operation.

```
ecosystem A   provider `cormorant`  model `tidewater-8b`  endpoint Saltmarsh
              "Upstream error from Saltmarsh: Internal Server Error (500)"
ecosystem B   provider `obsidian`   model `quarry-30b`    endpoint Granite
              "Upstream error from Granite: error code: 503 - upstream service unavailable"
```

No token in common across provider name, model id, endpoint name, error
phrasing or answer content. Every behaviour passes in both. Neither is
`water-pressure`/`photometry`, `bicycle`/`vineyard`, `cold-chain`/`library` or
`orchard`/`kiln`.

## 6.2 GATE 1 — the vocabulary scan

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed** at
`d7b573f`, and at `6d3672c` before the work started.

## 6.3 MUTATION — every decision is defended by a failing test

Each mutant applied to `client.py` alone, suite re-run, then reverted (no
`git stash`, no `restore`):

```
M1  the reroute never fires (kind == "__never__")             8 failed, 67 passed
M2  the transport branch quarantines nothing                  4 failed, 71 passed
M3  the worker is a bare threading.Thread again               4 failed, 71 passed
M4  the second result always wins                             5 failed, 70 passed
M5  EVERY failure kind is rerouted (if not result.ok)         8 failed, 67 passed
    unmutated                                                 0 failed, 75 passed
```

**M5 is the one that matters** — it is the hazard the brief named. A reroute
that fires on everything quarantines a working endpoint over a bad prompt, a
wrong key or the model's own refusal, and eight assertions stop it.

## 6.4 THE SUITE — 11 failures, all eleven pre-existing, none mine

Full suite, `-q --tb=line -p no:cacheprovider`, same venv, same machine, in a
**detached worktree** — never the shared tree, which two other builders are
editing.

```
AFTER   d7b573f, full suite
        11 failed, 6289 passed, 33 skipped, 10 xfailed      1,578 s

BEFORE  6d3672c, clean worktree, EXACTLY the six files those 11 live in
        11 failed, 109 passed                                  19 s
        -> the SAME ELEVEN, by node id, with none of my changes present
```

```
test_api_surface_counts   test_the_router_count_is_the_one_the_readme_states
test_api_surface_counts   test_the_operation_counts_are_the_ones_the_readme_states
test_integration_wiring   test_an_adjusted_odds_ratio_claim_tested_bivariately_...
test_integration_wiring   test_a_blocking_verdict_refuses_the_first_finish_and_...
test_labels               test_the_router_docstring_count_matches_the_routers_...
test_promoted_tools_replay  test_the_three_measuring_tools_promote_and_then_run [x2]
test_promoted_tools_replay  test_a_replayed_test_reads_the_new_data_and_not_... [x2]
test_prompt_compression   test_every_schema_property_survives_compression
test_source_nodes         test_a_redirect_is_refused_because_the_request_carries_a_key
```

**No test that passed before fails now**, across 6,343 tests. Two of the eleven
(`test_integration_wiring`) and one (`test_prompt_compression`) are the three
BUILDER-7 attributed to `agent_loop.py` at `e3feaa3`; the rest arrived with
later commits. None is in `app/engines/llm/`.

**The 1,578 s is NOT a timing measurement** and must not be quoted as one: four
Python processes were on this machine for most of it, two of them other
builders' suites. It is recorded only so the failure count beside it has a
provenance. I started a parallel BEFORE full run, measured it doubling the
contention, killed it, and ran the failing files alone instead — which is
BUILDER-7's own method and costs 19 s rather than half an hour.

## 6.5 Targeted, and this is the pair that actually exercises my change

Run at `d7b573f` in the AFTER worktree:

```
test_a_provider_outage_is_not_a_research_failure.py            22 passed
  + test_llm_layer.py                                          75 passed
test_no_benchmark_vocabulary_reaches_the_model.py (GATE 1)       7 passed
the six llm/loop files together, shared tree                   179 passed
```

---

# PART 7 — WHAT STILL KILLS A RUN AT STEP 0

Named rather than fixed, with an owner.

1. **`AgentLoop._next_action` returns `None` on the FIRST non-ok completion, and
   the loop breaks.** My retry is inside `complete()`, so every caller gets it —
   but the loop's *policy* is still "one failure ends the run". A second
   completion at the same step, for an infrastructure kind, is a strictly larger
   win than anything in this change and it is **BUILDER-W2's file**. The three
   lines, verbatim, if W2 wants them:

   ```python
   # in AgentLoop._next_action, replacing `return None` on the failure path:
   if getattr(res, "kind", "") in ("transport", "unreachable") and not self._rerouted:
       self._rerouted = True            # once per RUN, not per step
       return self._next_action(objective, dataset_path, history)
   ```

   I did not write it and I did not test it.

2. **A persistent outage still ends the run**, now after two attempts instead of
   one. There is no third. That is the bound, on purpose.

3. **`context` at step 0** — the first prompt is already too long. Nothing here
   touches it; that is item 10 (Prompt Budget Governor), which the roadmap
   already puts first.

4. **`rate_limit`, `auth`, `budget`, `no_provider`** — all end the run at step 0
   and all four should. Retrying a 429 is the one thing the provider said not to
   do; a rejected key is rejected everywhere.

5. **A `capability` failure that exhausts the ladder** still ends the run as
   `schema_failure`. It is not infrastructure and this change does not claim it.

6. **The breaker now reaches its threshold in two completions instead of three**,
   because one decision can record two failed calls. The count is of provider
   calls that failed and two of them did, so it is honest — but a run meeting two
   flaky decisions now sees an open breaker where it previously saw three. Stated
   as a ceiling, not hidden.

7. **Nothing persists the health state.** `_BREAKER` and `_QUARANTINED` die with
   the process, so an outage is re-learned by every process. PULSE's refusal
   (PART 3) still holds and I did not overturn it — but it means PART 2's
   baseline stays unmeasurable until something writes a provider-failure row.
   **The smallest thing that would fix the evidence gap: one `kind` column on
   whatever eventually stores a step.** That is item 6's territory, not mine.

8. **The state database is empty.** Whatever wiped it also removed this
   project's ability to answer "how often does X kill a run", for every X. That
   is worth someone's attention independent of this item.
