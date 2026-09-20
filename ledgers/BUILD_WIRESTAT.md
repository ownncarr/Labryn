# BUILD_WIRESTAT — the statistic-name check goes live, and evidence learns where its rows came from

BUILDER-J2. HEAD at start `7f9f5f6`, clean tree. **HEAD moved to `039222c`
mid-round — five commits from other builders — and every measurement in §3 was
re-taken against the new one; §6.5 records what that cost.**

Two items handed over verbatim by builders who could not reach this file:
H5's wiring (`BUILD_STATNAME.md` §4) and H4's instrumentation parity
(`BUILD_COHORT.md` §4).

---

## 0. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written before any edit. Answered once per item, because the two items are
different capabilities wearing one round.

### ITEM 1 — wiring `statname`

**Q1. Delete both benchmarks from the world. Would a real user have filed this
bug?** Yes, and the user is the reader of the answer, not the analyst who ran
it. An analyst asks Labrynn "does the treatment raise yield", the harness fits
both the crude and the adjusted model because `_adjusted_note` offers controls
the analyst never asked for, and the write-up says *"the mean difference is
3.91"*. It is not a mean difference; the mean difference is 2.86. The reader
who acts on that sentence is acting on a per-protocol contrast believing it is
an intent-to-treat one. The workflow is "the harness computed two readings and
the prose named the wrong one", which is a workflow the harness CREATED by
offering the second reading — so it owes the check.

**Q2. What does this still REFUSE?** Everything. It is a strict addition of a
findings field and refuses nothing it did not refuse before; the relaxation
question is inverted here, so the honest form is *what does it still fail to
accuse*, and §6 of `BUILD_STATNAME.md` lists five classes. Two more that the
wiring — as distinct from the module — is responsible for, in §5 below.

**Q3. Would this exist if the model were better?** A perfect model would name
its own figures correctly, so the ACCUSATION would not be needed. But the
comparison it makes — this number is the adjusted estimate, that number is the
crude one — is a fact the harness already computed and filed, and a better
model does not remove the reader's need to see which is which. Harness.

### ITEM 2 — evidence instrumentation parity

**Q1. Delete both benchmarks from the world. Would a real user have filed this
bug?** Not as a bug report — a user does not read `evidence.labrynn`. It is
filed by the next person who tries to check something and finds the artifact
cannot answer it. That already happened twice, in writing, before this round:
H4 could not build a population check because a `statistical_test` item does
not say which file it read, and a ROADMAP entry claimed "every `transform_data`
records its ops" which is true of the store and false of the artifact. **The
user is a future checker, and the failure mode is a measured zero that is a
zero of instrumentation.** That is a real class and this codebase has now
produced two instances of it.

**Q2. What does this still REFUSE?** Three things, deliberately.
 1. **The query string.** `ops` carries op KINDS from a fixed vocabulary and
    never the filter expression. A filter query is the user's own column values
    and domain nouns, and an evidence item is on a path that can reach a model.
 2. **A row-set identity.** §4 measures whether anything could read one and the
    answer is no, so it is refused with the measurement written down.
 3. **A joint measurement it did not make.** Nothing here widens
    `measured_columns`, `known_columns` or the grounding text; the new keys are
    bookkeeping about WHERE, and the gate's opinion about WHAT is untouched.

**Q3. Would this exist if the model were better?** Yes, unchanged. This is the
harness recording what it itself did. A model cannot make an artifact say which
file a test read.

### THE RULE THAT OUTRANKS ALL THREE — frequency, measured

Item 1: 1 fire in 234 recorded runs. That is below this system's noise floor and
H5 says so; the argument for shipping is not the rate, it is that the cost is
**zero prompt tokens, zero model calls, zero run behaviour** — re-derived in §3.
A findings field at zero cost is not a capability bet.

Item 2 is not a capability at all. It records a fact the harness already holds
and files nothing new; its frequency is 100% of the tools it touches.

---

## 1. ITEM 1 — THE WIRING, AND THE LINE THE HANDOVER PATCH DID NOT CONTAIN

H5's §4 names three things: the import, the dataclass field and the call at the
one return. **Executed, that ships a field no reader can see.**

`LoopResult.to_dict()` is what `app/api/workflows.py` and `app/api/projects.py`
answer by spreading, and the comment two fields above `objective` in that dict
says so in as many words — it is the note left behind when `partial` was found
to have been built on every door for its whole life and serialised by nothing.
H5's patch lands `statistic_names` on the dataclass and stops. The call site
compiles, the field populates, and **the defect is one level out**: a findings
block computed on every run and handed to nobody, which is exactly the class
`partial` and `conclude` were both caught in.

So the change is FOUR things, not three:

| | where | what |
|---|---|---|
| 1 | beside the other engine imports | `from app.engines import statname as _statname` |
| 2 | `LoopResult`, beside `objective` | `statistic_names: list[dict[str, Any]]` |
| 3 | the ONE return, after `result.objective = {...}` | the try/except findings call, verbatim |
| 4 | **`LoopResult.to_dict()`, beside `"objective"`** | `"statisticNames": self.statistic_names` |

Item 4 is mine, it is named in the code comment as H5's omission, and it is the
second time today a handed-over verbatim patch would have shipped a defect that
only execution finds (BUILDER-H1's `by_ref` was the first).

### 1.1 THE END-TO-END PROOF ON field-t3h — AND IT LEAVES BY THE CEILING

Not `statname.findings(...)` called by hand. A real `AgentLoop.run()` driven to
its one return, carrying t3h's own recorded ledger (7 items, rebuilt through
`Evidence`/`EvidenceLedger`) and t3h's own recorded answer.

```
stopped_reason  : max_steps
run_status      : failed
completed       : False
gate.safe       : False        gate_refusals: 2
evidence_count  : 7
step_count      : 0
STATISTIC_NAMES : 1
  ref    : step-4:test_hypothesis:adjusted
  label  : "mean difference"  | statistic 3.9121491228794674 | crude 2.8613333334102418
  detail : the answer calls 3.91215 a "mean difference", and it is not one: it is
           the coefficient with withdrew held fixed. The mean difference this run
           measured is 2.86133. Say "coefficient adjusting for withdrew", or quote
           2.86133.
in to_dict()    : True, 1 entry
```

**THIS RUN DID NOT FINISH.** The gate refused the answer twice and the run spent
its ceiling; `_refused_finish` restored the blocked answer at the one return.
Had the three lines gone into the finish branch, **this run would have filed
nothing** — and it is the exact population a validity rate needs the other half
of. H5's "every door" argument is not a principle here, it is what happened on
the first run I pointed at it.

**Both controls, same code path:**

```
answer says "coefficient" instead of "mean difference"   0 findings
the same answer with no evidence seeded                  0 findings
```

Every figure above was re-derived by execution in this session; none was taken
from H5's ledger. `crude = 2.86133` and `statistic = 3.91215` were read out of
`workspace/field-t3h/evidence.labrynn` item 5 (`step-4:test_hypothesis:adjusted`).

### 1.2 THE REACHABILITY ENTRY IS GONE

`tests/test_reachability.py`: the 20-line `statname` entry in
`UNIMPORTED_ENGINES` is deleted, as its own text instructs. **`21/21 PASS` run
alone**, including `test_the_allowed_list_does_not_outlive_its_entries`, which
is the test that would have caught the entry rotting.

---

## 2. ITEM 2 — WHAT SHIPPED, WHAT DID NOT, AND WHY

| gap | H4's minimum | shipped | note |
|---|---|---|---|
| 1 — a test records no input path | `source_path=path` on all four exits | **YES**, all four | not as an `add_test` kwarg; see §2.1 |
| 2 — a transform records no ops / rows | `rowCount` / `rowsIn` / `ops` | **YES**, as `rowsIn`/`rowsOut`/`ops` | see §2.2 for the rename, which is load-bearing |
| 3 — nothing records a row-set identity | (open design question) | **REFUSED** | §4, with the measurement |

### 2.1 GAP 1 — AND THE THING H4'S PATCH ASSUMED

H4 writes `ledger.add_test(..., source_path=path)`. **`add_test` has no such
parameter**, and it lives in `antihallucination.py`, which BUILDER-J1 holds this
round. A one-word signature change inside another builder's in-flight edit is
the collision this project keeps paying for.

So the path is stamped onto the meta dict of the item `add_test` just filed, by
`AgentLoop._stamp_source_path(ref_id, path)`. That is not a new mechanism:
`EvidenceLedger.disclose_provenance` stamps the same rows one call later, for
the same reason. **The ref is checked rather than assumed** — `add_test` returns
early on a falsy result, and a blind `items[-1]` would then attribute one step's
input file to another step's observation. Proved load-bearing by the temporal
route, which files a `step-N:order` DATASET_PROFILE between two test items:

```
temporal exit, one dispatch, three items filed
  step-4:test_hypothesis:adjusted   source_path = data/flush.csv
  step-4:order  (dataset_profile)   source_path = None      <- correctly skipped
  step-4:test_hypothesis            source_path = data/flush.csv
```

**All four exits, by execution:**

```
bivariate  ->  TEST: anova        step-4:test_hypothesis            stamped
               (and the adjusted reading it offers unasked:
                step-4:test_hypothesis:adjusted                     stamped)
adjusted   ->  TEST: multivariate step-4:test_hypothesis            stamped
temporal   ->  TEST: timeseries   step-4:test_hypothesis            stamped
```

**When `antihallucination.py` is free this becomes the kwarg and the method is
deleted.** The test pins the FACT — "a statistical_test item says which file it
read" — and not the route, so the move costs nothing.

### 2.2 GAP 2 — AND THE PATCH THAT WAS WRITTEN AGAINST A TREE THAT MOVED

H4's snippet computes `int(len(frame))`, `int(rows_in)` and
`[o.get("op") for o in ops]`. **`data_engine.transform_dataset` already returns
`rowsIn`, `rowsOut` and `operations`**, and the dispatcher already holds that
dict as `out`. Nothing had to be computed.

Three deviations, each measured:

1. **`ops` is read off `out["operations"]`, not `action["ops"]`.** H4's `ops` is
   the model's REQUEST; `operations` is the log of what RAN. They differ whenever
   an op is dropped or rewritten, and an instrument that records the request is
   measuring the model rather than the harness.
2. **`rowsIn`/`rowsOut`, not `rowCount`.** Two reasons and the second is a
   correctness one. `rowCount` is a second name for a fact whose producer
   already has one — this project's dominant defect class. And **`rowCount` is
   the ONE meta key `_measured_scalars` admits to the derivation-operand pool
   off a `DATASET_PROFILE`**, so spelling it that way would have put a
   transform's cardinality into the pool the numeric verdict searches, in a
   round whose whole contract is that the gate does not move. `rowsIn`/`rowsOut`
   are invisible to it; §3.3 measures that differentially rather than asserting it.
3. **A filter and a derive are now different artifact rows**, which is the whole
   point of the gap:

```
filter  {columns: [...], derivedFrom: data/flushes.csv, rowsIn: 160, rowsOut: 96,  ops: ["filter"]}
derive  {columns: [...], derivedFrom: data/flushes.csv, rowsIn: 160, rowsOut: 160, ops: ["derive"]}
```

**The ROADMAP claim, checked before anything was written, as instructed.**
"Every `transform_data` records its ops" is **TRUE of the store and FALSE of the
evidence file.** Verified by reading the writer: `agent_loop` line ~7014 persists
`meta` whole into `evidence.labrynn`, and the meta it was handed was
`{columns, derivedFrom}`. The claim was about `run_nodes.attrs`.

### 2.3 GATE 1 — OP KINDS ONLY, RUN AND MEANT

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` **PASSES**. That is the
static half and it cannot see a runtime value, so the constraint has an
executable form too — `test_no_query_string_reaches_an_evidence_item`, in both
domains:

```
ops:  [{"op": "filter", "query": "contaminated == 0 and flush_yield_g > 41.5"}]
      [{"op": "filter", "query": "channel_dropped == 0 and tremor_amplitude_nm > 41.5"}]

the query string in any evidence meta   : False
the literal 41.5 in any evidence meta   : False
the op KIND "filter" in evidence meta   : True
```

`OP_NAMES` is a closed vocabulary of verbs the harness owns. `detail`
(`"query contaminated == 0 kept 133 of 160 row(s)"`) and the raw `args` sit
beside `op` in the same log entry and are **not taken**.

`source_path` is a file path and therefore user data — but it is the same path
already carried in the observation, in `run_nodes.attrs.inputs.path` and in
`derivedFrom` on the sibling transform item. It is not a new exposure class.

---

## 3. NOTHING BLOCKS, NOTHING MOVES — FOUR MEASUREMENTS

### 3.1 THE FILED TUPLE, REPLAYED IN A DETACHED WORKTREE

`git worktree add --detach` at `7f9f5f6`. The same script run against both trees
with the same seeded data, the same scripted LLM and the same hand-driven
actions, so **the recorded route is replayed rather than re-rolled** — the 47%
route spread never enters.

Six routes (three tool shapes, with and without a clock column, so all four
`test_hypothesis` exits and the transform are covered):

```
                                 stopped              status   completed  ev  steps  blocking  conf   claims
adjusted/stratified|clock=False  max_steps_partial    partial  False      2   1      1         0.0    21
adjusted/stratified|clock=True   max_steps_partial    partial  False      3   1      1         0.0    17
bivariate+adjusted|clock=False   max_steps_partial    partial  False      3   1      1         0.0    36
bivariate+adjusted|clock=True    max_steps_partial    partial  False      4   1      1         0.0    23
transform|clock=False            max_steps_partial    partial  False      2   1      0         0.8    20
transform|clock=True             max_steps_partial    partial  False      2   1      0         0.8    20

every field of the filed tuple equal on every route : True
```

`answer`, `stopped_reason`, `stopped_detail`, `run_status`, `completed`, `gate`
(whole dict, every verdict), `evidence_count`, `step_count`. **Byte-identical**
after normalising one thing and only one thing: the random tempdir name, which
the partial report echoes inside absolute paths. Re-run after the two xfail
fixes in §6 and still identical.

### 3.2 THE DOUBLE-JUDGE — 6,882 PAIRED JUDGEMENTS, AND A CONTROL THAT EARNED ITS KEEP

The gate module is **byte-identical to HEAD** (`git diff 7f9f5f6 --
antihallucination.py` is empty), which is what makes one gate the right
instrument: item 2 changes what the evidence CARRIES, not who judges it.

**CALIBRATED FIRST, because otherwise this measures my reconstruction.** A real
patched `_dispatch` was run on both tools and its meta compared to the
double-judge's hand-built enrichment:

```
real  new keys and types : {'source_path': str, 'ops': list, 'rowsIn': int, 'rowsOut': int}
recon new keys and types : {'source_path': str, 'ops': list, 'rowsIn': int, 'rowsOut': int}
RECONSTRUCTION REPRODUCES THE REAL DISPATCH : True
```

```
CONTROL, identical input judged twice    0 runs move
ledgers judged                         216   (of 268 recorded; 52 have an
                                              empty answer or no items and
                                              cannot be judged at all)
ledgers the change touches             145
PAIRED CLAIM JUDGEMENTS              6,882
verdicts moved                           0
runs with any moved verdict              0
gate FIELDS moved                       {}
runs whose blocking_count moved          0
```

**THE CONTROL IS NOT DECORATION AND IT CAUGHT A FALSE RESULT.** The first run of
this harness reported `summary` moving on **216 of 216** ledgers — including
every ledger the change does not touch. `GateResult.summary` is a METHOD, so
`gate.summary` is a bound-method object and two calls are never equal. The
harness was measuring itself. A control that judges the same input twice now
runs on every ledger and reports 0; without it I would have reported a
216-of-216 "move" as a finding.

Previous bars: 1,260 / 2,083 / 3,306 / 4,482 / 6,855. This is 6,882.

### 3.3 THE GROUNDING POOLS, DIFFERENTIALLY

Asserting that a NUMBER is absent from `measured_numbers()` proves nothing —
`rowsIn` is 160 and so is the test's `n`, and the first version of my own test
passed that coincidence off as the invariant and had to be rewritten. So the
pools are computed twice over the SAME recorded items, once as the loop filed
them and once with this round's four keys stripped:

```
measured_numbers()       equal
numbers()                equal
grounding_text()         equal
known_columns()          equal
measured_column_sets()   equal
```

Pinned in both domains by
`test_the_new_meta_keys_contribute_nothing_to_the_grounding_pools`.

### 3.4 THE PINNED SUITES

```
tests/test_gate_numbers_and_blocks.py                          PASS
tests/test_result_block_protocol.py                            PASS
tests/test_no_benchmark_vocabulary_reaches_the_model.py        PASS   (Gate 1)
tests/test_the_preamble_did_not_move.py                        PASS
tests/test_statistic_name_consistency.py                       PASS
tests/test_reachability.py                              21/21  PASS   (run alone)
tests/test_recovery.py + the recovery map               55/55  PASS
```

Ten affected suites in one run: **257 passed, 8 failed, and the 8 are the
pre-existing reds BY IDENTITY** — `test_integration_wiring` (2),
`test_promoted_tools_replay` (4),
`test_prompt_compression::test_every_schema_property_survives_compression` (1),
`test_source_nodes` (1). No new red. The full suite is 3+ hours and was not run;
the affected suites were, and that is what is claimed.

### 3.5 THE PREAMBLE — EQUALITY, THROUGH THE REAL FIXTURE

```
ALPHA_RUN_CEILING = 9280   measured = 9244   headroom = 36
assert ALPHA_RUN_CEILING == 9280   PASSED
assert measured == 9244            PASSED
```

Through `tests.test_prompt_compression.alpha_reachable` and
`agent_loop.preamble_tokens`, on the working tree. Equality, not `<= 9280`: with
36 spare a ceiling assertion passes on a +35 regression. Neither item declares a
schema property, a tool, a prompt string or an affordance, and the probe was
deleted.

### 3.6 OBSERVATION SIZE — VERIFIED, NOT ASSUMED, AND ONE INHERITED NUMBER IS IN THE WRONG UNIT

**Evidence `meta` does not reach an observation or a prompt, and this is now
measured rather than argued.** `grounding_text()` and `numbers()` are built from
`content` only; the complete set of files in `app/` that read an evidence item's
`meta` is **two** — `antihallucination.py` (27 sites) and `agent_loop.py` (10) —
and `prompt_compiler` is not among them.

```
'source_path' appears in either observation : False
test_hypothesis observation, HEAD vs here   : byte-identical (1,322 chars)
transform_data  observation, HEAD vs here   : byte-identical (1,191 chars)
```

`rowsIn`/`rowsOut` DO appear in the transform observation — they were already
there before this round, from `data_engine`'s own result dict. **Zero
observation bytes were added.**

**AND THE NUMBER I WAS HANDED IS IN THE WRONG UNIT.** Re-derived:

```
observation_cap(32_000)  = 7,040 CHARACTERS   (~1,760 tokens at chars/4)
observation_cap(131_072) = 28,835 CHARACTERS  (~7,209 tokens)
```

The brief states these as tokens. `observation_cap`'s own first line is *"How
many characters of one observation the model is handed"* and its body does
`scaled = int(budget_tokens * 4)`. 7,040 is the char figure. It changes nothing
here — nothing I landed touches an observation — but a 4x unit error is exactly
the kind of inherited number Standing Order 4 exists for.

---

## 4. GAP 3 — ROW-SET IDENTITY. REFUSED, WITH THE MEASUREMENT

**The question is not "would it be useful", it is "could anything read it".**
H4's own conclusion was that the population check that would consume it should
not be built; adding a field no consumer has is the defect class this codebase
keeps finding, and it is the third "promote before you add" handed over this
week.

**THE CONSUMERS, ENUMERATED MECHANICALLY.** Every meta key any code in `app/`
reads off an evidence item:

```
columns   controls   crude   design   effect_measure   full_population
measured_columns   ranked_bottom   ranked_candidates   ranked_features
ranked_top   ranking   ref   ref_id   rowCount   statistic   statistic_name
time_points   values
```

Nineteen keys, two files, and **not one of them is an identity.** Every judge
asks WHAT was measured or HOW MANY; none asks WHICH. A hash added today would be
the twentieth key and the only one nothing reads.

**AND ONE HALF OF IT IS ALREADY FREE, WHICH MAKES THE REFUSAL SHARPER RATHER
THAN SOFTER.** `data_engine.transform_dataset` already returns `outputSha256`
for every transform — a content digest of the output file, which is a STRONGER
identity than a row-index hash (same bytes means the same rows in the same
order). It is already in the observation and already in the store. Putting it in
the evidence meta is **one line and costs nothing**, and I am still not doing
it, because the argument for adding a field is a reader and there is no reader.
When one exists, that line is the transform half of gap 3 and it is free.

The `statistical_test` half is NOT free: it would need a hash of the row index
set computed inside the fit, on every test, for a consumer that does not exist.

**What is recorded instead, which is the part that can be acted on:** gaps 1 and
2 make the class VISIBLE where it was invisible. A checker can now see that step
5 filtered 160 rows to 96 and that step 6's test read `data/kept.csv` while step
4's read `data/flushes.csv`. Two tests over two different files are no longer
the same artifact row, and a filter is no longer the same artifact row as a
derive. **Re-measure the class after those have been recording for a while.** If
the undisclosed count is still 0 on instrumentation that can see it, the answer
is still no — and that will be the first time that zero means anything.

---

## 5. GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

`mycology` (substrate lot -> flush yield, covariate `contaminated`) and
`seismology` (sensor array -> tremor amplitude, covariate `channel_dropped`).

**Neither noun appears anywhere in `ledgers/` or `backend/tests/`** — checked by
grep against the ~55 spent pairs, alongside twenty other candidates, most of
which were already taken (`hydroponic` 3 hits, `snowpack` 10, `avalanche` 4,
`chandler` 6, `ropewalk` 6, `origami` 3). `mycolog` and `seismolog` returned 0.

Every test in `tests/test_an_evidence_file_says_where_its_rows_came_from.py` is
parametrized over both — **20 tests, 10 per domain, all passing in both.** The
only structural thing the two share is that each has one covariate, which is the
point: same operation, different nouns. Tool names are shared because the tools
are the thing under test.

---

## 6. THE ADDENDUM — FOUR STRICT XFAILS

Reported separately, per the instruction. **Two fixed and their markers deleted;
one proved to be the same item as another and neither can land alone; frequency
measured for the one not reached.** `tests/test_reread_is_not_progress.py`:
`17 passed, 2 xfailed`; `tests/test_recovery.py` + the recovery map `55/55`.

Two of the four are in `app/engines/recovery.py`, not `agent_loop.py`. It is not
on the do-not-touch list and no builder claims it, but the addendum describes
all four as "agent_loop.py territory" and two of them are not.

### 6.1 `:287` — FIXED, MARKER DELETED. `[-0:]` IS THE WHOLE LIST

`recovery.restated`'s visible-window guard was
`list(steps or [])[-max(0, window - 1):]`. The `max(0, ...)` exists for
`window == 1` — the prompt carries only the turn being judged — and at that
value it produces `[-0:]`, which Python reads as "from the start". **The guard
handed back EVERY prior step at exactly the moment none was visible**, and the
note then said step 1 was "still in the HISTORY above" about a prompt carrying
no prior turn. Fixed by computing `keep` and returning `[]` at zero. XPASS
strict, marker deleted.

### 6.2 `:355` — FIXED, MARKER DELETED. THE CHECK COULD NOT FIRE FOR `run_python`

The loop hashed `measured` — the raw observation captured at the top of the step
— against `result.steps[:-1]`'s `.observation`. Sixty lines below the capture,
for `run_python` only, `step.observation` becomes
`step.observation[:room] + note`, and `_ground_sandbox_result` returns a
non-empty note on **every** path. So the current step's key was built from the
body and every prior step's from body-plus-note. **The two could never hash
equal, and for `run_python` the restatement check ran on every step and was
structurally unable to fire** — computed and discarded, in the function whose
job is to catch a repeated step. The read_file case passed throughout, which is
what hid it.

Fixed by moving the CALL below the grounding block and handing it
`step.observation` — the same string a prior step carries — so the two sides are
comparable for every tool rather than for the tools that happen to add nothing.
The reasoning stays at the original site as a comment. XPASS strict, marker
deleted. Verified that the grounding notes do not embed the step index, so two
identical scripts really do produce identical observations.

### 6.3 `:304` IS NOT A SEPARATE ITEM FROM `:161` — PROVED, NOT ARGUED

`:304` wants a `run_python` observation sliced to exactly `cap` treated as
possibly-cut. I made that change — `<= cap` to `< cap` — and it XPASSed. **It
also turned `test_reaching_past_a_cut_is_not_a_repeat` red, which was green and
is not xfailed.** That test passes `cap=len(long)` to mean "a cap that FITS these
bytes" and requires the note to FIRE; `:304` passes a body sliced to `cap` and
requires SILENCE. **Same two numbers, opposite required answers.**

So a length-only fix does not exist, and I reverted it rather than weakening the
green test — the addendum's point 4. **A length is not the signal; the
truncation FACT is**, and it is never recorded: the cut happens in `_dispatch`
and the inference happens in `recovery`, two places, which is the same
two-places class as `:355` and as the `measured_columns` hole. The argument is
left in `recovery.py` beside the comparison so the next person does not retry
the operator. **`:304` closes when `:161` closes, and not before.**

### 6.4 `:161` — NOT REACHED, AND THE MEASUREMENT IT WAS MISSING

**FREQUENCY, MEASURED FIRST, over 410 recorded observations in 70 benchmark run
files:**

```
exactly 6,000 chars -- a HANDLER cut, SILENT     28   (6.8%)   ALL of them profile_dataset
over  6,000 chars -- `delivered` cuts, announced 46  (11.2%)   read_file 40, list_files 6
median 1,236 | max 200,043
```

(The live store holds only 54 step records and none reaches 6,000 — max 3,761,
median 1,206 — so the benchmark corpus is the one with the signal.)

**28 of `profile_dataset`'s 48 calls — 58% — were cut silently.** That is the
tool whose output tells the model which columns exist, so a silent cut means the
model never learns about the columns past it and is never told they are there.
It is 2697's shape in a different tool, at a rate far above this system's noise
floor. **The frequency case is strong and concentrated in ONE tool.**

**WHAT THE TESTS FORCE THE DESIGN TO BE, which is worth more than an opinion.**
`:161` asserts `"[CUT:" in delivered(obs, "run_python")` where `obs` is the
handler's already-cut string and `delivered` gets nothing else. The neighbouring
green test asserts `"[CUT:" not in delivered("x" * MAX_OBSERVATION_CHARS, ...)`.
**Inferring the cut from the length is therefore excluded by the suite**, exactly
as it is for `:304`. The only design both tests admit is the coordinator's: **the
handler's own cut routes through the announcer**, i.e. the ~20
`[:MAX_OBSERVATION_CHARS]` sites in `_dispatch` call `delivered` (or a helper
that records the full length), and `delivered` at the loop is then idempotent
because the body already fits.

**WHY I STOPPED THERE.** It is ~20 heterogeneous sites — several are
`X[:CAP] + note` compositions where a marker in the middle is wrong — and it
changes what the model is handed on 6.8% of all steps, which is a prompt change
needing its own measurement round. Deleting the slices instead (so `delivered`
does the only cut) is a smaller diff and is defensible — `read_file` already
returns 200,043 characters uncut, so an unbounded `step.observation` is already
this system's reality for its biggest producer — but it grows every persisted
step and the 3-hour suite cannot be run to find out what that breaks. Handing it
over with the frequency, the forced design and the `:304` coupling is worth more
than a 20-site refactor nobody can regression-test this round.

### 6.5 THE TREE MOVED UNDER THIS ROUND, AND ONE COMMIT TOOK A FIX WITH IT

`git commit -a` (or an `add -A`) in commit **`70b8c6d` "Persistence mode:
failure enumerates options instead of stopping"** swept up my UNCOMMITTED
`recovery.py` edit — the `keep = max(0, window - 1)` fix and both of my comments,
verbatim, including the one explaining the reverted `<= cap` attempt. That
builder's message does not mention them. Nothing was lost and the state that
landed is the correct final one, but the fix is now attributed to a commit about
persistence modes.

**AND IT LEFT A RED ON MAIN.** The fix went in; the strict xfail marker did not
come out, because the marker deletion is in `tests/`, which that commit did not
take. Proved by execution in a clean detached checkout of `039222c`:

```
tests/test_reread_is_not_progress.py
FAILED test_no_prior_turn_is_visible_when_the_window_holds_only_this_one
[XPASS(strict)]
1 failed, 15 passed, 3 xfailed
```

**That is a live failing test on committed main right now**, and this round's
uncommitted `tests/` change is what closes it. It is not on the pre-existing-red
list because it did not exist when that list was written.

**Everything in §3 was re-measured against `039222c`, not against `7f9f5f6`:**

```
filed tuple, 039222c vs working tree, six routes  IDENTICAL
antihallucination.py vs 039222c                   byte-identical (gate untouched)
statname.py vs 039222c                            byte-identical (H5's module untouched)
tests/test_reachability.py                 21/21  PASS (run alone)
```

The lesson for the next round is the mechanical one: **an uncommitted change in
a shared tree is not protected by ownership of a file**, and a builder who
stages by directory takes whatever is sitting there.

---

## 7. WHAT A CHECKER STILL CANNOT LEARN FROM AN EVIDENCE FILE

Named so it is not discovered later as a surprise.

1. **WHICH ROWS.** §4. `n` is a cardinality. Two tests over the same file with
   different filters applied upstream are still one shape in the artifact; only
   the transform chain's `rowsIn`/`rowsOut` hints at it, and nothing links a
   test to the transform that produced its input.
2. **WHICH FILE a `run_python` figure came from.** The 59 `run_python` calls H4
   counted have no `source_path`, no `ops` and no row counts, because the
   harness did not do the work. The same hole in a different shape, and the one
   that grows as models get better at writing scripts.
3. **THE ORDER of the ops relative to the test.** `ops` is a list of kinds on
   the transform item and the test item names a path; nothing in the artifact
   says the test's path IS that transform's output. `derivedFrom` and
   `source_path` can be joined by a reader today, which is one more than
   yesterday, but no code does it.
4. **The estimand.** `BUILD_STATNAME.md` §6.4, unchanged by this round: an
   answer reading "coefficient adjusting for withdrew, 3.91215" clears the
   statistic-name check completely and is still quoting a per-protocol effect
   for a trial whose default read is intent-to-treat. The check catches the
   WORDS.
5. **Whether an observation was CUT.** §6.3/§6.4. Not recorded anywhere, in the
   evidence file or the store, which is why two of the four xfails are one item.
6. **WHY a column is in `measured_columns` but not in the answer.** Unchanged,
   and out of scope.

---

## 8. THE ONE SENTENCE

A verifier nothing imports has a measured record of what it WOULD have found,
and an instrument that records less than the store produces zeroes that are
zeros of instrumentation — so this round promoted the one and widened the other,
at **zero prompt tokens, zero model calls, zero observation bytes, 6,882 paired
judgements with no verdict moved and a filed tuple byte-identical to HEAD on
every route** — and refused the third gap for the reason the first two existed:
**a field with no reader is not instrumentation, it is the defect.**
