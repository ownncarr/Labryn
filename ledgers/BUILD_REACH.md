# BUILD_REACH.md — the doorway

BUILDER-R2. Base commit **`b19bea2`**. Shared worktree; baselines taken in a
detached worktree created with `git worktree add --detach`. **No `git stash`,
`git checkout --` or `git restore` was run at any point.**

The layer this entry builds is the one the user named as the diagnosis:
**engine-pass, product-unreachable.** Two field tasks failed that way and both
failures were the same missing thing — a doorway.

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written before `agent_loop.py` was opened for editing, and not edited after.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Two reports, neither containing a benchmark noun, and **the first one is already
a measurement rather than a hypothesis.**

**The analyst who changed her mind.** She asks for a summary, asks for a
different summary over the same file, then asks for the first one back. FIELD.md
records what happened: the run answered her, and it answered her by having
written *its own backup copy* in a script at step 0 — pre-emptively, because the
objective said an overwrite was coming. Labrynn had both versions the whole
time, content-addressed, byte-exact, with lineage. **She was served by the
model's foresight, not by the product**, and on the run where the model does not
think to copy the file first, the answer is "it is gone" over a registry holding
the bytes. The bug she files is *"you told me you keep every version and then
told me you could not give one back."*

**The reviewer four months later.** She opens a derived table and asks the only
question anyone ever asks of one: where did this come from, and is it still the
version the conclusion was written against. `describe()` answers that exactly.
`describe()` is a Python function. She is not in a run and there is no screen.
BUILD_ARTIFACTS.md filed this itself, as Part VII gap 3 — *"a user still cannot
ask it anything"* — and it has been gap 10 for two builders.

**The third report is weaker and I am recording that it is weaker**, because the
frequency rule outranks the gate. *"What can this system actually do"* was asked
once, in one field task, and answered with the prompt read back. One task is
below this project's measured noise floor. What is NOT below the noise floor is
the structural fact underneath it: **the registry holds 21 capability ids and
nothing in any dispatch or any route has ever read one.** That is a property of
the code, not of a sample, and it is what I am fixing — the count of users who
noticed is not the argument.

## Question 2 — what does this still REFUSE?

* **It refuses to restore over content it cannot get back.** An in-place restore
  is offered, because "restore the earlier version" means *at that path*. It is
  refused when the bytes currently sitting there are `modified` or `untracked` —
  a tracked path holding content no run produced, or a file nobody watched. Undo
  that is itself destructive is not undo. The refusal names `output_path` as the
  way through, so it redirects rather than blocks.
* **It refuses to launder authorship through a recovery.** If the version being
  restored was written by a model-authoring tool, the restored file is added to
  the run's `model_written` set at its new path. Restoring a script's own output
  under a fresh name must not turn model-authored bytes into admissible ones,
  and without this line it would have — `_record_authorship` knows nothing about
  a tool in neither the authoring nor the acquiring set.
* **It refuses to ground anything.** `evidence` stays empty. A sha256 and a
  lineage chain are provenance, not a measurement, and there is no
  `EvidenceKind` for a registry attestation. Minting one means editing
  `antihallucination.py`, which is another builder's file this round, so the
  honest state is: the record is reachable and a figure read off it is still
  ungrounded. Named in Part VII, not hidden.
* **It refuses to guess which version you meant.** A `version` prefix matching
  two recorded contents is refused with both named, rather than resolved to the
  newer one.
* **It refuses to become a pipeline step by existing.** `artifact` is entered in
  `capabilities.UNPROMOTABLE_TOOLS` with the argument, so the audit's promotion
  count does not shrink by forgetting, and the condition that would reverse the
  refusal is written down beside it.
* **It refuses to answer "is this path known".** Every verdict it reports is
  `attest()`'s, which re-hashes the bytes on the disk at the moment of the call.
  That refusal is inherited from BUILDER-5 and is not relaxed here.

## Question 3 — would this exist if the model were better?

Yes, entirely, and this is the clearest case of it in the session. **A perfect
model cannot call a tool that is absent from the enum, and cannot reach an HTTP
route that does not exist.** The engines under both doorways are finished,
tested and correct — the field report's own words are "the engine is excellent
and nothing can ask it". Nothing here makes a model smarter; it makes two
finished engines addressable. The only prompt text added is one tool's
specification, and Part II prices it.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: green
before and after. No benchmark id, dataset name, expected answer or column name
is introduced; the two Gate-2 domains are invented here and share no noun with
each other or with any earlier pair.

**Gate 2** — `tests/test_a_recovered_artifact_reaches_the_user.py`, parametrised
over two domains that share no vocabulary, exercising **the agent's dispatch and
the HTTP route**, not the engine. Part IV.

**Longer prompt with no smarter harness?** One tool's specification is added and
priced; six capabilities' worth of registry query is added at **zero** prompt
cost, as a route. **Depends on one LLM behaving nicely?** The HTTP half calls no
model at all. The tool half is a route the planner may decline — and Part VII
says plainly that whether it is *chosen* is a property of runs that this work
does not and cannot claim.

---

# PART I — WHAT WAS EXPOSED, AS WHAT, AND WHY THE SPLIT FALLS THERE

Seven operations were asked for. They shipped as **one agent tool and six HTTP
operations**, and the split is not a compromise — it is two different users.

| asked for | shipped as | why |
|---|---|---|
| `versions_of(path)` | `artifact(path)` — tool — **and** `GET /api/artifacts` | the listing is where a restore's version ids come from, so it sits beside the restore on both sides |
| `describe_artifact(...)` | the same call | `describe` already returns every version WITH its whole record; `versions_of` is a strict subset of it |
| `attest_artifact(...)` | the same call's `current`, and `?sha=` on the route | the attestation is re-hashed at the moment of the call; a second endpoint answering it is the copy that drifts |
| `restore_artifact(...)` | `artifact(path, version)` — tool — **and** `POST /api/artifacts/restore` | the one operation that writes |
| `list_capabilities` | `GET /api/capabilities` | — |
| `describe_capability` | `GET /api/capabilities/describe?id=` | — |
| `select_capability_for_goal` | `GET /api/capabilities?goal=` | `registry.search`, deterministic, no model |

Plus three read functions that had no doorway either and cost nothing to give
one: `GET /api/artifacts/lineage` (`why` / `trace_answer`) and
`GET /api/artifacts/cost` (`cost_by_model`).

## ONE TOOL, AND THE ARGUMENTS ARE THE MODE

Four artifact operations are one tool with **no mode enum at all**. `describe`
already subsumes `versions_of` and `attest`, so the only real branch is *did
you also name a version*. A `mode` argument would have been a fifth thing to
keep in agreement and ~150 tokens on every call, and it would have bought a
distinction the arguments already draw.

## WHY THE CAPABILITY QUERY IS A ROUTE AND NOT A TOOL

Priced, not assumed:

* **What an agent tool would add over the prompt, the prompt mostly already
  has.** The model is handed the tool catalogue on every call. A registry
  lookup adds structured `use_when` / `avoid_when` / `grounds` — and two
  capabilities (`model_score`, `investigation_parse_result_block`) that **no
  agent tool can invoke at all.** Advertising routes the caller cannot take is
  worth something for "which paths are NOT available to me" and it is not worth
  ~150 tokens on ~82 calls.
* **The measurement says more surface is not more capability.** Only ~17 of 30
  tools were used across 61 runs. A meta-tool about tools is the likeliest
  thirty-second to join the thirteen.
* **The question belongs to a person, not to a turn.** *"What can this system
  do"* is a screen. A screen costs the run nothing, and the route calls no
  model at all.

**What this does NOT fix, said plainly:** the in-run capability inventory still
answers from the prompt. Field task 5's shape is closed as a *product* question
and left open as a *run* question, and Part VII says so rather than implying
otherwise.

---

# PART II — THE PROMPT-TOKEN COST, MEASURED

Measured with `agent_loop.preamble_tokens` — the WIRE form of the schema plus
the compressed rules, which is what a call actually pays — on the same alpha
fixture `test_prompt_compression` pins its ceiling against. Detached worktrees,
`b19bea2` pristine versus `b19bea2` + this builder's eight files.

```
                                b19bea2      + this      delta
alpha run (dataset + affordances)  9,039       9,244      +205
empty workspace                    7,751       7,837       +86
every tool reachable              11,046      11,251      +205
tools in the enum                     30          31        +1
```

**+205 tokens on a dataset turn, +86 on a turn with no rows in the workspace.**
Against the ~150/tool budget: the tool's own specification is ~119 of the 205;
the other 86 are the enum member, the `version` property in the wire schema and
the two-owner `output_path` description, and those are paid on every turn
whether the tool is reachable or not.

**The six registry operations cost 0 prompt tokens.** That is the split paying
for itself: one tool priced rather than seven.

## WHAT THIS PURCHASE CONSUMED, NAMED BECAUSE THE NEXT PERSON WILL HIT IT

`ALPHA_RUN_CEILING` is 9,280. The alpha preamble was **9,039 before, 9,244
after** — the headroom under the ceiling went from **241 tokens to 36.** Every
word of prose anyone adds to `SYSTEM_RULES` or to an `ACTION_SCHEMA`
description from here is inside that 36. The ceiling was NOT raised: its own
comment says a raise whose alternative was never priced is a default rather
than a decision, and the alternative here was priced and taken — the registry
half went to HTTP.

The specification was trimmed once for exactly this reason, and the trim is a
measurement rather than a style pass: argument semantics the wire schema
already carries on the same call came out, WHEN-to-use and the anti-pattern
stayed. That bought back 28 tokens.

---

# PART III — THE AUDIT, BEFORE AND AFTER

`tests/test_engine_discovery.py`, run at both trees.

```
                                    b19bea2    + this builder
tests in the audit                       19               22
capability matrix                14 of 21 clean   14 of 21 clean
engine read functions with no doorway     8                2
  ... of those, READS STILL OWED          6                0
schema tools with no capability           9               10
  ... of those, STILL OWED                0                0
tools in no reachable set                 4                4
```

**The capability matrix does not move, and that is the honest result.** No
capability was registered, so no row changed. Registering one would have made
the headline WORSE rather than better — a capability with `evidence=""` and
`replayable=False` reads as `does not survive`, and the score would be 14 of 22.
A number that gets worse when a real gap closes is a number to explain, not to
chase.

**The scoreboard for this work is the question the audit could not ask.** The
four questions are asked *per capability*, and an engine with no capability has
no row — so the audit was **green over the exact hole the field run fell into.**
`test_every_read_side_of_a_run_written_engine_has_a_doorway` is that missing
question, asked of the code:

```
b19bea2      classify - why - trace_answer - versions_of - attest -
             describe - restore - cost_by_model            8 with no doorway
             of those, nobody had ruled on                 6 STILL OWED  -> RED

+ this       classify - versions_of                        2 with no doorway
             both are declared exemptions with an argument 0 STILL OWED  -> green
```

It is RED at `b19bea2` with my test file copied in and nothing else — verified
in a detached worktree, not asserted. An audit that is green the day it is
written has proven only that it agrees with what is in front of it.

**The first draft of that scan was a grep and was wrong in the dangerous
direction.** `\bdescribe\s*\(` matched `credentials.describe(`, `cfg.describe(`
and four others, so the run graph's `describe` came back *reachable* at a commit
where nothing could reach it. It resolves the module's import aliases per file
now and counts only calls through one of them. A guard that under-reports a gap
is worse than no guard: it is a green light over the hole.

Two more assertions ride along, both mirrors of ones the audit already had for
tools. A read exemption must name a function that still exists **and is still
unreachable**, so an exemption cannot outlive the gap and keep claiming credit
for a refusal; and it must carry at least 20 words of argument.

---

# PART IV — GATE 2: A USER RECOVERS AN OVERWRITTEN ARTIFACT, THROUGH THE PRODUCT

`backend/tests/test_a_recovered_artifact_reaches_the_user.py`.
**17 tests, 9 of them parametrised over two domains that share no vocabulary —
26 cases, all green. No model is called anywhere in the file.**

* **foundry** — melt logs. `data/melt_logs.csv` -> `derived/alloy_by_furnace.csv`.
* **telescope** — pointing errors. `data/pointing_errors.csv` ->
  `derived/arcsec_by_dish.csv`.

Furnaces, heats, dishes and arcseconds reach nothing; the harness sees a path, a
hash and a destination. Neither shares a noun with the other, or with the
apiary/transit, bakery/seismic or orchard/uplink pairs the earlier builds used.
Both invented here; neither is any benchmark's.

**NOT ONE ASSERTION CALLS THE ENGINE.** Every one goes through `_dispatch` or
through the HTTP router as an outside client sees it. BUILDER-5's suite already
proves `restore` returns the right bytes, and it stayed green on the day the
field run could not reach a line of it — a test that imports `run_graph` would
have passed then too.

## The measured failure, answered

`test_the_agent_can_recover_an_overwritten_version_without_copying_it_first`,
both domains:

```
runs that wrote the path ................ 3
files on disk at that path .............. 1   holding v3 -- unchanged
the agent's calls ....................... artifact(path)                (list)
                                          artifact(path, version=<sha>) (restore)
backups the agent had to write first .... 0   <- the field run wrote one at step 0
file on disk after ...................... v1, byte-exact, from a version that
                                              existed nowhere on the filesystem
```

## And through the other door

`test_the_http_route_recovers_the_same_bytes_the_tool_does` asserts that the
screen and the agent hold the same opinion about the same file — every version
the route reports is a version the tool printed — and then recovers v1 over
HTTP. That is the reviewer four months later, who is not in a run.

## What the rest of the file refuses

| test | what would be broken without it |
|---|---|
| `..._in_place_restore_over_unrecorded_bytes_is_refused_and_names_the_way_out` | undo that destroys a hand-edited file nothing can give back |
| `..._restore_does_not_launder_model_authored_bytes` | a script's output coming back under a new name and no longer being the model's |
| `..._ambiguous_version_is_refused_rather_than_resolved` | a short hash resolving to the wrong bytes, written over a file |
| `..._path_no_run_recorded_is_an_answer_and_not_a_failure` | an empty history read as a broken tool, teaching the run to stop asking |
| `..._citing_a_version_that_is_no_longer_current_comes_back_superseded` | a four-month-old citation reported as current |
| `..._restore_cannot_be_aimed_outside_the_workspace` | the one route that writes, aimed anywhere |
| `..._version_history_cannot_be_asked_for_a_file_outside_the_workspace` | a content-hash oracle for the whole disk — see Part VIII |
| `..._both_doorways_refuse_the_same_destructive_restore` | the same click safe on one doorway and destructive on the other |
| `..._listing_says_where_each_version_came_from` | a hash with no lineage, which answers half the question |
| `..._capability_list_holds_ids_no_prompt_could_have_recited` | a registry answer indistinguishable from a recited one |
| `..._capability_answer_is_declarations_and_not_prose` | a second description in the API layer, which is the copy that goes stale |
| `..._selecting_for_a_goal_is_deterministic_and_needs_no_model` | a shortlist that is the whole list, or one that changes between two identical asks |
| `..._unknown_capability_is_a_404_that_does_not_echo_the_input` | a reflection lane on the id parameter |
| `..._tool_is_offered_where_a_project_has_files_and_costs_nothing_before` | the `read_page` state: in the enum, a headline on every turn forever |

The ambiguity test writes **twenty** length-preserving versions rather than
three, deliberately: two of sixteen hex digits colliding on the first character
is 18% likely across three versions and essentially certain across twenty, so
the refusal is exercised on every machine instead of on some of them. The first
draft skipped when the digests happened not to collide, which is a test that
reports success for not having run.

---

# PART V — THE COST OF ADDING A TOOL, RECOUNTED

The brief priced it at ten hand-maintained tables. **Six were touched, and four
of the ten derived themselves** — which is BUILDER-3's registry work paying out:

| table | what it cost |
|---|---|
| the action-schema tool enum | one entry |
| `_dispatch` | the branch, 135 lines, most of them the refusals |
| `REQUIRED_ARGS` | one entry |
| the TOOLS block | one element, and the element boundary is the trap |
| `_DATASET_REACHABLE` | one entry |
| `UNPROMOTABLE_TOOLS` | one refusal, argued |
| `PROPERTY_OWNERS` | **derived** from the TOOLS signature |
| `_TOOL_TO_CAPABILITY` / `REPLAYABLE` / `_NEEDS_PROJECT` | **derived** from the registry |

Plus two `ACTION_SCHEMA` properties: `version` (new, artifact-only) and a second
owner for `output_path` — shared with `transform_data` rather than minting
`dest`, because a new property is a new description in the wire schema and a
second owner is free.

**And one table in another file, which is the cost the ten-table count does not
show.** `tests/test_prompt_compression.py` holds a declared list of tools that
`_DATASET_REACHABLE` decides alone, cross-checked against an AST scan of
`affordances`. It went red immediately and correctly — that guard is doing its
job — and the entry is one line with the reason. That is the honest eleventh
table, and it is a *good* one: it fails loudly rather than drifting.

---

# PART VI — REGRESSION EVIDENCE

**Standing Order 4: a measurement names the code it ran.** Two other builders
hold uncommitted changes in the shared tree (`adjudicate.py`, `affordances.py`,
`multivariate.py`, `conftest.py` and three test files), so a run there
attributes nothing to anybody. Everything below was taken in **detached
worktrees created with `git worktree add --detach`** — one pristine at
`b19bea2`, one at `b19bea2` holding **only this builder's eight files**,
confirmed by `git status` in that worktree showing exactly:

```
 M backend/app/api/router.py
 M backend/app/engines/agent_loop.py
 M backend/app/engines/capabilities.py
 M backend/tests/test_engine_discovery.py
 M backend/tests/test_prompt_compression.py
?? backend/app/api/artifacts.py
?? backend/app/api/capabilities.py
?? backend/tests/test_a_recovered_artifact_reaches_the_user.py
```

**No `git stash`, `git checkout --` or `git restore` was run on the shared tree
at any point.**

## Gates and the affected area

Run in the ISOLATED worktree — `b19bea2` plus this builder's eight files and
nothing else — so every number below names code that is attributable:

```
test_no_benchmark_vocabulary_reaches_the_model (Gate 1) ....  7 passed
test_a_recovered_artifact_reaches_the_user     (Gate 2) ... 26 cases passed
test_engine_discovery                (the audit, +3 tests) . 22 passed
test_every_operation_is_guarded ........................... 24 passed
test_prompt_compression ............ 19 passed, 1 PRE-EXISTING failure
                                              ------------------------
                                              98 passed, 1 pre-existing
test_reachability / test_vocabularies_are_derived /
  test_required_args / test_affordances /
  test_agent_loop_wiring + both run-graph suites
  (shared tree) ........................................... 204 passed
```

**HEAD moved out from under the baseline while this was in flight** — the other
two builders committed `043fccb`, `126b1b3`, `2e80ddb` and `4dd11bc`. None of
them touches any of this builder's eight files (`git diff --name-only
b19bea2..4dd11bc` names `adjudicate.py`, `affordances.py`,
`antihallucination.py`, `multivariate.py` and their tests). Re-run on the
shared tree at `4dd11bc` with this work uncommitted on top: **98 passed and the
one pre-existing failure** across the gates, the audit and both guards; **204
passed** across the tool-table suites and both run-graph suites.

**A whole-suite baseline-versus-isolated comparison was started and NOT
finished, and that is stated rather than implied.** It was still running after
~30 minutes against fifteen live `python.exe` processes belonging to the other
builders, and BUILD_ARTIFACTS records a machine-level `ERROR_OUTOFMEMORY` from
exactly that contention, so it was stopped rather than left competing. What is
reported above is what was actually run to completion. The affected surface is
covered: the two gates, the audit, the router-tree guard, the compression
ceiling, and the five suites that read the tool tables.

`test_prompt_compression::test_every_schema_property_survives_compression`
fails at `b19bea2` pristine with the same `KeyError: 'type'` at the same line.
**Pre-existing, verified at the baseline, not mine, not chased** — BUILD.md
records the same failure two commits earlier.

## Line delta

```
backend/app/engines/agent_loop.py       +214  -1   enum, 2 schema props,
                                                   catalogue entry, reach set,
                                                   REQUIRED_ARGS, dispatch
backend/app/engines/capabilities.py      +14        one argued refusal
backend/app/api/router.py                +16        two mounts
backend/app/api/artifacts.py            +194        new -- 4 operations
backend/app/api/capabilities.py         +207        new -- 3 operations
backend/tests/test_engine_discovery.py  +203        the question it could not ask
backend/tests/test_prompt_compression.py  +7        the eleventh table
backend/tests/test_a_recovered_...py    +605        new -- Gate 2
---------------------------------------------------------------------------
                                       +1460  -1
```

**No new engine, no new table, no migration, no dependency, no new capability.**
`antihallucination.py` and `affordances.py` were not opened — they belong to
BUILDER-R1 and BUILDER-R3 this round — and neither was `run_graph.py`, whose
seven functions are called exactly as they were written.

## What this work does NOT claim

Per LOOP.md a re-run is a smoke test and never evidence that a fix helped. The
claim is the invariant, established by construction and by the suite: **every
recorded version of a file can be produced through the product, by the agent
mid-run and by a client outside it, and the product will say which of them is
on the disk right now.** No claim is made that a run will *choose* to call it.

---

# PART VII — WHAT IS STILL UNREACHABLE

Stated so nobody trusts this further than it goes. The first three matter.

1. **Whether the planner CHOOSES the route is untested and untestable here.**
   BUILD.md's quadrant 1, unchanged: this file proves a route is offered, and
   only a field run says it was taken. The field report could not test it
   because *"there is no tool to decline"* — there is one now, and that makes
   the question askable for the first time, not answered.

2. **A restored version still grounds nothing.** `artifact` is deliberately out
   of `_GROUNDING_TOOLS`, because there is no `EvidenceKind` for content the
   registry attests and minting one means editing `antihallucination.py`, which
   is BUILDER-R1's this round. So the field objective's second half — *"tell me
   its content hash"* — comes back with the hash and the gate has nothing to
   check it against. **The hand-off, precisely:** an `EvidenceKind` for a
   registry attestation, after which `artifact` joins `_GROUNDING_TOOLS`, the
   restore half of the `UNPROMOTABLE_TOOLS` entry should be promoted, and the
   capability's `grounds` can carry the hash. The refusal is written down at
   `capabilities.UNPROMOTABLE_TOOLS["artifact"]` with that condition named.

3. **The in-run capability inventory still comes from the prompt.** Nothing in
   any dispatch queries the registry, by choice, and Part I prices the choice.
   Field task 5's symptom therefore recurs verbatim inside a run. What changed
   is that the answer now exists somewhere a person can get it, and that
   `test_the_capability_list_holds_ids_no_prompt_could_have_recited` can tell
   the two sources apart mechanically.

4. **The deterministic selector is weak and I did not tune it.** Asked *"which
   column is most associated with the outcome"* the top five come back
   `map_relationships, model_train, sandbox_execute_python, web_search,
   data_transform` — and `investigation_rank_signals`, which is the answer, is
   not among them. `registry.search` is token overlap and its own comment says
   to move to BM25 above ~50 capabilities. Tuning it against one query is the
   overfit the gate forbids; it needs a set of goals and a measurement, which
   is its own pass.

5. **Attestation is path-scoped, so a recovery under a new name is
   `untracked`.** `attest` asks whether these bytes are a version recorded *for
   this path*, so restoring v1 to `derived/from_http_x.csv` reports `untracked`
   even though its bytes are provably a version a run produced. That is the
   honest answer and it is pinned by a test, and it is the reason the agent
   tool defaults to restoring in place. A caller who wants "these bytes are
   recorded content, wherever they sit" needs a content-keyed attest, which
   does not exist.

6. **`versions_of` and `classify` still have no doorway of their own**, by
   declared exemption. `describe` subsumes the first and the second answers
   about a filename rather than about a record. Both arguments are in
   `UNEXPOSED_READS` and both are printed in the audit rather than subtracted
   from it.

7. **The doorway scan sees one module.** `ENGINE_READ_APIS` has one entry
   because `run_graph` is the only store every run writes. Nothing in the audit
   discovers the next such engine; adding one is a line, and noticing that one
   exists is still a person's job.

8. **`artifact` cannot enter a saved pipeline.** Refused with the condition
   named (see 2). A scheduled job therefore cannot attest that its input is
   still the bytes it was built against, which is a genuinely good pipeline
   step that does not exist yet.

9. **Nothing consults `attest()` as a check on a citation.** BUILD_ARTIFACTS
   Part VII gap 2, unchanged and not mine: `modified` is now *askable* from two
   doorways and still does not gate anything.

10. **No screen exists.** Both routers are JSON with no client. The reviewer
    who opens a derived table four months later can now be answered; she still
    needs something to open.


---

# PART VIII — ONE THING FOUND WHILE BUILDING, AND IT IS THE REASON THIS ROUND EXISTS

**Exposing an engine moves its trust boundary, and nothing in the engine knows
that happened.**

`run_graph._resolve` takes an absolute path as given and joins a relative one
without checking containment. That is **correct** for the caller it was written
for: `record_agent_step` passes paths the harness itself produced. The moment
the same function is behind `GET /api/artifacts?path=`, the string comes from
outside, and `path=../../../<anything>` comes back `untracked` with the file's
**sha256 and its byte count** — a content-hash oracle for the whole disk,
served by a router whose entire purpose is provenance.

It was found by reading the engine against its new caller, not by a test, and
not by any of the four audit questions: reachability has nothing to say about
what a route may be asked for. The engine is **unchanged** — its assumption is
right for its own callers, and weakening it would push a boundary check into a
place that cannot see the boundary. Both doorways constrain the input instead,
through `wt.resolve_in_project`, which is the one definition of where a project
ends. Pinned by
`test_a_version_history_cannot_be_asked_for_a_file_outside_the_workspace`,
which asserts on both doorways and that neither refusal echoes the name back.

**The generalisable form, for the next engine somebody promotes:** every
assumption an internal function is allowed to make about its arguments becomes
a claim about untrusted input on the day it gets a doorway, and the audit that
measures *whether* a route exists cannot see *what the route now admits*. The
promotion is where the check belongs; the engine is where it does not.
