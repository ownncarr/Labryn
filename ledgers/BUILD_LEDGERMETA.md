# BUILD_LEDGERMETA — a fact computed correctly, and where it died

BUILDER-G1, 2026-09-20. Owner of `app/engines/agent_loop.py` this round.
HEAD at start: `32ab70b` on `main`.

Three queued items, one defect shape: **the engine computed the fact and the
reader never got it.** Item 1 is a row that was never written. Item 2 is a
column set that was measured and not filed. Item 3 is an argument the run
passed and the checker never saw. Filed as three instances of one thing.

---

## 0. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written before the first edit, as LOOP.md requires.

### Q1 — Delete both benchmarks from the world. Would a real user have filed this?

**Item 1 (no `steps` rows on the direct path).** Yes, and the user is anyone
who runs Labrynn as a library rather than through the HTTP route. A consultant
scripts `AgentLoop` over forty client files overnight, comes back, opens the
project and finds every run's step history empty — no observation, no tool, no
provenance — while the same investigation driven from the web UI keeps all of
it. The workflow that fails is "show me what the run actually did", and it
fails silently, which is worse than failing loudly. No benchmark noun appears
in that sentence.

**Item 2 (a statistical test that files no columns).** Yes. A user asks
"does the treatment change the outcome", the harness runs the test, prints the
right answer, and then the certifier says *no test in this run measured two or
more columns together* — about the test it just ran. The user is being told
their own evidence does not exist. The workflow is "certify this write-up",
and the failure is the harness contradicting itself in front of the reader.

**Item 3 (`_run_terms` drops structured arguments).** Yes. A user sets an
objective that names a field, the run groups by that field inside a list
argument, and the coverage report says the run ignored the field it spent four
steps on. The user is anyone who states an objective; the workflow is "did the
run answer what I asked". A checker that accuses a correct run is the
cry-wolf failure this codebase has already paid for twice.

None of the three sentences above needs a benchmark to exist.

### Q2 — What does this still REFUSE?

**Item 1** refuses nothing new and relaxes nothing: it writes a row that was
already shaped, validated and written by the other path. What it still will
not do is inherit authorship across runs on the direct path
(`_seed_prior_authorship` stays API-only, named in BUILD_CONTINUITY PART 6).

**Item 2** is the only one that moves a verdict, so it is the one that has to
name its refusals, and there are three:

* It still refuses to file columns for `screen_leakage`, and §3.3 gives the
  measured reason: a leakage screen holds `(candidate, target)` pairs one at a
  time and never holds the candidates together, so filing them as one measured
  set would license a joint claim over columns no test ever held jointly. That
  is a false GROUNDING, which is strictly worse than the unresolved verdict it
  would replace. Pinned in both domains by
  `test_a_leakage_screen_is_still_not_a_joint_measurement`.
* It still refuses a claim that reaches past the test. A test over two columns
  does not license a sentence naming a third, and
  `test_a_third_column_the_test_never_held_is_still_refused` shows that case
  staying ungrounded in both domains. A fix that made every relational sentence
  ground would have removed the check rather than repaired it.
* It still refuses to file a test the harness declined to ground — the temporal
  branch's `if not refused or differenced_p_value is not None` is untouched.
* It still refuses to let the RESULT BLOCK name the columns: the set is passed
  from the harness's own arguments, and `measured_column_sets` still intersects
  whatever it finds with the profiled columns, so a forged stdout block cannot
  widen the universe. That intersection is `antihallucination`'s and this round
  neither uses nor weakens the result-block fallback beside it.

**Item 3** refuses everything it refused before, because it adds terms to a
haystack and changes no predicate. §4.3 counts the violations that still fire
after the change and shows that the ones that stopped firing stopped because
the run really did touch the field — the direction nobody checks.

### Q3 — Would this exist if the model were better?

**Item 1: no.** A better model cannot write a row the harness never writes.
Pure harness.

**Item 2: no.** The model could not fix this by writing better prose; the
sentence was already correct and already supported. The judge could not see the
support. Pure harness — and it is the same shape as BUILD_ROUTEDOC §10's rule,
*the harness kept a fact the model had to act on instead of acting on it
itself*, except here the harness kept a fact from its OWN judge.

**Item 3: no.** The model passed the right argument. The harness dropped it on
the way to the checker.

All three are harness. None is a prompt wearing a function's clothes, and
none of the three costs a single preamble token (§5).

### GATE 2 — THE TWO DOMAINS, PICKED BEFORE THE CODE

```
A COCHINEAL DYEWORKS        cochineal, nopal, carmine, mordant, dye_lot,
                            alum_ratio, vat_id, shade_delta
A PNEUMATIC TUBE DISPATCH   canister, tube_run, dispatch_psi, blower,
                            carrier_id, transit_s, station
```

Checked mechanically before use, not asserted: `cochineal`, `nopal`,
`carmine`, `mordant`, `dyeworks`, `canister`, `pneumatic` and `blower` each
have **zero occurrences** anywhere in `ledgers/`, `backend/app/` or
`backend/tests/`. The pair is not desalination/falconry, trawler/mosaic,
ropewalk/withy-bed, chandlery/saltern, bindery/sawmill, kiln, parachute-rigging
/levain-baking, or any of the ~40 pairs enumerated in `BUILD_SCINOTATION` §9.

_(Sections 1-8 below are written after the work, with the measurements.)_

---

## 1. THE ONE SENTENCE

All three items are the same defect and it is worth naming once, because three
builders reached it independently today and this codebase keeps producing it:

> **A fact is computed correctly and dies before the reader sees it.**

Item 1: the loop built a complete step record and no one wrote it down.
Item 2: `test_hypothesis` held two columns together and did not file which.
Item 3: the run passed a column and the checker was handed a list with the
column removed.

And each one has the same second half, which is the part that makes them
expensive: **the consumer then said something false.** An empty `steps` table
reads as "this run did nothing". An absent `measured_columns` is reported as
*"no test in this run measured two or more columns together"* — about a test
that ran. A dropped argument is reported as *"the run never touched
'program'"* — about a column the run filtered on. Every one of them is the
harness contradicting itself in front of the reader, not merely being silent.

**WHERE THE PATTERN COMES FROM, measured rather than asserted (§3.3).** In all
three cases the writing was already implemented and the path that skipped it
was the DEFAULT one. `store.append_step` had two callers and both were behind
an OPTIONAL constructor argument. `ledger.add_test` is called from three of
`test_hypothesis`'s four exits and the one that skips it is the plain
bivariate test — the exit every simple question takes. That is the shape: the
elaborate path files the fact and the ordinary path does not, so the defect is
invisible to whoever built the elaborate path and universal in the field.

---

## 2. ITEM 1 — THE ROW

### 2.1 What landed

BUILD_CONTINUITY §3.3 hunk 1, **verbatim**, in `AgentLoop.run` immediately
after `_run_graph.record_agent_step(...)`.

**HUNK 2 DID NOT LAND, and that is a decision with a measurement behind it.**
The second hunk edits `api/workflows.py`, which this round may not touch. E1's
note says landing hunk 1 alone is safe because `append_step` is
`INSERT OR REPLACE` on the row id and the record is memoised on the step, so
the API path's second write is a no-op. **Executed rather than believed:**

```
memoised same dict   : True     (agent_step_record returns the SAME object)
rows after 2nd write : 2 (was 2)
```

So on the API path both writers fire and the store still ends with one row per
step. The residue is the JSONL mirror, which would gain a duplicate line — and
it is off unless `LABRYNN_MIRROR_JSONL` is set. **Hunk 2 is still owed**, by
whoever next owns `api/workflows.py`; it is written out in BUILD_CONTINUITY
§3.3 and needs no change.

### 2.2 The row count, measured here and not inherited

A direct `AgentLoop` run with **no `on_step`** — the benchmark and field-task
wiring — over the two Gate-2 domains, scripted model, `WORKSPACE_ROOT` on a
tmpdir:

```
                        dyeworks                  tubedispatch
loop steps              2                         2
steps rows persisted    2                         2      (E1 measured 0 before)
groundingKind           dataset_profile x2        dataset_profile x2
stdout present          True, True                True, True
row ids                 run-...-agent-0 / -1      run-...-agent-0 / -1
answer                  '7 of them.'              '7 of them.'
stopped / run status    finished / complete       finished / complete
```

`groundingKind` is present on **every** row, which was the second thing asked.

### 2.3 The marker

`tests/test_step_persistence_is_uniform.py::test_the_direct_path_persists_its_steps`
was `@pytest.mark.xfail(strict=True)`. On landing the patch it did exactly what
E1 said it would:

```
with the patch, marker still present :  2 failed [XPASS(strict)], 4 passed
marker deleted                       :  6 passed
```

**THE MARKER IS DELETED.** It is replaced by a comment recording that it was an
acceptance criterion that fired, so the next reader does not restore it. The
test is now an ordinary green assertion.

---

## 3. ITEM 2 — THE TEST THE JUDGE COULD NOT SEE

### 3.1 The root cause, found by reading the code under the comment

`test_hypothesis` has **four exits**. Three file the columns the test held
together; one does not:

| exit | condition | `ledger.add_test(..., columns=)` |
|---|---|---|
| temporal | `if order:` | YES (deliberately skipped for a refused level fit) |
| adjusted reading | `_adjusted_note` | YES, under `:adjusted` |
| adjusted / stratified | `if controls or stratify_by:` | YES |
| **bivariate** | everything else — **the default** | **NO** |

So the run recorded only the generic evidence item that `AgentLoop.run` files
for every grounding tool, and that item is constructed with **no meta at all**.

**Confirmed against the artifact, not inferred.** field-t3's own persisted
evidence, `workspace/field-t3/evidence.labrynn`, item 7:

```
kind   : statistical_test
ref    : step-6:test_hypothesis
meta   : {}
content: TEST: anova  feature=arm  target=yield_kg  n=180
```

`TEST: anova  feature=…  target=…  n=…` is the header string built by the
bivariate branch and by nothing else, and `ADJUSTED READING: none` further down
confirms `controls` and `stratify_by` were both empty. That is the branch.

### 3.2 The fix, and where it is NOT

One `ledger.add_test(legacy, ref_id=…, columns=[feature, target, *controls] +
[stratify_by])` in the bivariate branch, beside the two siblings that already
had it.

**NOT AT THE SHARED EXIT, which was the other candidate and is wrong.**
`_finish_test` is reached by all four branches and its own docstring says it
exists so the branches "cannot drift" — so it looks like the one place they all
pass through, which is exactly the reasoning that put item 1's patch where it
is. It fails here for a specific reason: the temporal branch **deliberately
does not ground** a refused level fit with no differenced estimate. A writer at
the shared exit would have to re-derive that refusal from `result['status']`,
which is a second copy of a decision made sixty lines earlier — this project's
dominant defect class, and the thing item 1 was careful to avoid. **The branch
that knows what it measured is the branch that files it.**

### 3.3 IS EMPTY META ONE KIND, OR A PATTERN? — the question answered

**Neither, and the real answer is more useful than either.** Checked
mechanically: every `ledger.add*` call in `agent_loop.py` was located, bounded
to its tool's dispatcher block, and classified by whether it carries meta.

```
profile_dataset    add_profile(out)                    columns, rowCount, values
rank_signals       add(Evidence(... meta=...))         ranking, ranked_features
transform_data     add(Evidence(... meta=...)) x2      columns, derivedFrom, ranking
inspect_rows       add(Evidence(... meta=...))         columns, readFrom
test_precedence    add_test(..., columns=[f, t, *c])   measured_columns
test_hypothesis    add_test(...) on 3 of 4 exits       measured_columns   <- the hole
screen_leakage     nothing                             (deliberate -- see below)
map_relationships  nothing                             OPEN
train_model        nothing                             OPEN
read_document      nothing                             (no columns to file)
read_file          nothing                             (no columns to file)
```

So:

* **It is not one KIND.** `statistical_test` is produced by five tools and
  three of them file their columns correctly.
* **It is not the generic construction site either**, which was my first
  hypothesis. `AgentLoop.run`'s `self.ledger.add(Evidence(kind=_grounds_as,
  content=measured, ref_id=…))` is the ONLY meta-less `ledger.add` in the file
  and it serves every kind — but it is not the defect, because every tool with
  a fact worth filing files it through a SECOND, dedicated call beside it. That
  is visible in the t3 artifact as two items under one ref
  (`step-4:transform_data` appears twice, once with `columns` and once with
  `{}`). Widening the generic site would have meant deriving each tool's
  columns in a place that does not know them.
* **It is the BRANCH.** One exit of one tool, and it is the default exit.

**And there IS a residual pattern, named here and not fixed:**
`map_relationships` and `train_model` are both grounding tools that genuinely
hold columns together — a relationship map measures pairs, a trained model
holds features against a target — and neither files `measured_columns` at all.
Fixing them would make MORE sentences ground, which is a capability expansion
with its own evidence round, not a repair. §7 carries them.

**`screen_leakage` is declined, not forgotten**, and this is the refusal Gate 3
Q2 demands. Its content (t3 item 2) is a per-column quarantine report: it holds
`(candidate, target)` one pair at a time and never holds the candidates
together. `add_test` takes ONE set, so filing its columns would assert a joint
measurement over columns no test jointly held — a false GROUNDING, strictly
worse than the unresolved verdict it would replace. Pinned by
`test_a_leakage_screen_is_still_not_a_joint_measurement`, in both domains.

### 3.4 THE t3 GATE FIELDS, BEFORE AND AFTER

BEFORE is the run's own persisted ledger rebuilt through the module's own
`Evidence`/`EvidenceLedger` (D2's calibrated rebuild). AFTER is that ledger plus
the item a **real `_dispatch("test_hypothesis", …)` on the patched tree**
produced over the run's own `data/trial.csv`. Both judged by the same gate in
one process.

```
                       BEFORE (recorded)      AFTER (patched)
safe                   True                   True
certifiable            False                  False
vacuous                False                  False
confidence             0.875                  0.875
claims_checked         8                      8
blocking_count         0                      0
blocking               []                     []
summary                identical to the byte

measured_column_sets   []                     [{'arm', 'yield_kg'}]   <- MOVED
paired verdicts        8                      8                1 moved
```

The one moved verdict:

```
relational  'yield of 48.53 kg for the control arm'

BEFORE  unverifiable, unresolved=True
        "this sentence asserts a joint relationship over arm, yield_kg, and no
         test in this run measured two or more columns together"

AFTER   unverifiable, unresolved=True
        "a recorded test held arm, yield_kg together, but it measured their
         ASSOCIATION, and this sentence asserts something else about them.
         State the association, or record the design that licenses the
         stronger reading"
```

### 3.5 AND t3 STILL DOES NOT CERTIFY — SAID PLAINLY

**The brief anticipated that item 2 would move t3 out of `unresolved`. It does
not, and reporting otherwise would be the exact failure this ledger exists to
prevent.**

What changed is which of two things is true. `_judge_relational` is **no longer
blind** — it now sees the Welch ANOVA the same run ran, which is the defect
BUILD_SCINOTATION §10 filed and the thing item 2 was asked to fix. What denies
certification now is a **different and defensible** judgement: the sentence
*"The data show a mean yield of 48.53 kg for the control arm and 41.24 kg for
the treated arm"* contains no word in `_ASSOCIATION_RE`, so the judge reads it
as asserting something other than the association the test measured.

```
BEFORE  unresolved=1  grounded=7   <- unresolved for a FALSE reason
AFTER   unresolved=1  grounded=7   <- unresolved for a TRUE one
```

That single unresolved claim is the only thing denying certification in both
states. Closing it means either `_ASSOCIATION_RE` (in `antihallucination.py`,
which this round may not touch and whose gate D2 established is correct) or the
claim extractor reading the answer's SECOND sentence — *"indicating a highly
significant difference"* — which does state the association, and which the
judge never sees because the claim's span is in the first. **That is §7's first
entry, and it is a real finding: the run's answer says the right thing across
two sentences and the judge reads one sentence at a time.**

### 3.6 THE DOUBLE-JUDGE — 6,855 PAIRED JUDGEMENTS

D2's bar was 3,306 paired judgements with the pre-existing ones moving by zero.

**Corpus:** all 264 recorded ledgers under `backend/workspace/*/evidence.labrynn`
with their `findings.labrynn` answers. Each judged twice in one process: as
recorded, and with the `measured_columns` fact the patched branch now files.

**CALIBRATED FIRST, because otherwise this measures my parser.** The
reconstruction is compared against the item a REAL patched `_dispatch` produced
on field-t3:

```
real  measured_column_sets: [{'yield_kg', 'arm'}]
recon measured_column_sets: [{'yield_kg', 'arm'}]
RECONSTRUCTION REPRODUCES THE REAL DISPATCH: True
   (safe, certifiable, vacuous, confidence, claims_checked, blocking_count
    and every verdict tuple equal)
```

The reconstruction calls `ledger.add_test` — the module's own writer — rather
than hand-building meta, so its shape cannot drift from what `agent_loop`
produces.

```
ledgers judged                 264
ledgers the change touches      27   (a bivariate test_hypothesis is recorded)
PAIRED CLAIM JUDGEMENTS      6,855
verdicts moved                   5
runs with any moved verdict      3   of 264
gate FIELDS moved            {'confidence': 1}
moved verdicts by claim kind {'relational': 5}
transitions   unverifiable -> unverifiable  4   (false reason -> true reason)
              unverifiable -> grounded      1
```

**Every non-relational verdict in the corpus moved by zero, on every field.**
`safe`, `certifiable`, `vacuous`, `claims_checked` and `blocking_count` moved on
no run at all; `confidence` moved on exactly one, the run carrying the single
new GROUNDED verdict. That grounding is `reader_view, speed` on
`blade-reading-fix1` — a test that run really ran, over columns it really held
together, unverifiable until now for the same false reason as t3's.

**NOTHING BLOCKS.** No run gained a blocking verdict and no run's
`blocking_count` moved in either direction.

---

## 4. ITEM 3 — THE ARGUMENT THE CHECKER NEVER SAW

### 4.1 The change

`_run_terms` kept `isinstance(value, (str, int, float))` and dropped every list
and dict. It now calls a new module-level `_argument_terms`, which flattens a
structured argument into its scalars — **each one its own term**, because
`objective._covered` is a substring test on a normalised key and one joined
string would let a short field name match across the seam between two column
names. Nested KEYS are terms (`{"yield_kg": "mean"}` names the column in the
key); top-level argument names are not, because the function is called per
argument VALUE, exactly as before. Depth is capped at 4, and the cap is on
DEPTH and not on COUNT on purpose — a count cap would silently drop the tail of
a long column list, which is this defect one level down.

### 4.2 THE 14, COUNTED BOTH WAYS

**Corpus:** 113 (contract, run) pairs — 91 from the live store's `run_nodes`
(`kind='tool_call'`, whose `attrs.inputs` is the step's arguments as the loop
passed them; 93 distinct runs, the corpus BUILD_AGGREGATION measured) plus 22
recorded benchmark artifacts. 124 structured argument values across 53 pairs.

**The controlled variables.** Contracts were parsed ONCE (8 filed by the runs
themselves, 105 through `objective.parse` against a real provider —
`openrouter / openai/gpt-oss-120b`, `is_mock: False`, confirmed only AFTER a
live call) and cached, so both sides read identical contracts and the
extractor's nondeterminism cannot move the result. `objective.py` is loaded **by
file path from the detached baseline worktree in BOTH runs**, because BUILDER-F1
holds that file. `_run_terms` is the real method, taken from each tree.

```
[base] agent_loop : <worktree>/backend/app/engines/agent_loop.py   (4742785)
[work] agent_loop : Labryn/backend/app/engines/agent_loop.py       (+ this round)
[both] objective  : <worktree>/backend/app/engines/objective.py    (4742785)
```

```
slot family    checks  violated BASE  violated WORK
subject           138             54             48
filter             65             33             25
timeframe           6              4              4
grouping           19              7              7
TOTAL             228             98             84

SUBJECT-only                        54 -> 48   (-6)
CONSTRAINT (filter+timeframe+group) 44 -> 36   (-8)

VIOLATIONS CLEARED  (base violated -> work not)   14
VIOLATIONS APPEARED (work violated -> base not)    0
OTHER STATUS CHANGES                               0
terms added across the corpus                    646
terms LOST                                         0
```

**14, and 0 in the other direction.** `objective.py` predicted 7 + 7; the
measured split on this corpus is 6 + 8, same total. The numbers are identical
when re-run against the new HEAD after F1 landed, which adds only a `measure`
slot and leaves every one of these UNCHECKED.

### 4.3 THE OTHER DIRECTION, WHICH IS THE POINT OF COUNTING IT

Thirteen of the fourteen name the term that cleared them — `program` and
`program == 'delicates'` for a filter on `program`, `sight_reading_mark` for a
subject spelled `sight-reading mark`, `voice_part == 'alto'`, `machine_id`,
`month == 'May'`. Those are runs that did the thing they were accused of
skipping.

**The fourteenth was not, and only counting both ways found it.**
`loop-5a2e5c49aa`, subject `voice_part`, cleared with no term naming it:

```
STEPS: profile_dataset {"path": "data/rehearsals.csv"}
       transform_data  {"ops": [{"op": "derive", "name": "duration_minutes",
                        "expression": "(departed_at - arrived_at).total_seconds() / 60"}]}
field 'voice_part' -> distinctive words ['voice', 'part']
   'voice' matched by: []
   'part'  matched by: ['(departed_at - arrived_at).total_seconds() / 60']
```

`part` is a substring of `departed_at`. The run genuinely never touched
`voice_part`, so this is a **false negative** — a correct accusation silenced.

**It is not this change's, and that was established by execution rather than
argued.** `_run_terms` has three sources and the measurement above stubs the
third (`ledger.known_columns()`) to empty in order to attribute the argument
half in isolation. Production never has it empty. With the real profiled
columns present:

```
                                            subject:voice_part
[base] ledger EMPTY (the isolating stub)    violated
[base] ledger REAL  (what production has)   satisfied      <- already cleared
[work] ledger EMPTY (the isolating stub)    satisfied
[work] ledger REAL  (what production has)   satisfied
        'part' matched inside: ['departed_at', 'voice_part']
```

The baseline already clears it in production, through the ledger's own column
vocabulary. So:

> **14 false violations removed. 0 new alarms. 0 new false negatives in
> production. 1 stub-only clearance, whose cause is `_phrase_covered`'s
> four-character rule meeting a longer column name, and which pre-exists this
> change by another route.**

### 4.4 `objective.py:492` IS NOW A LIE, AND HERE IS THE REPLACEMENT

**NOT APPLIED. `objective.py` IS BUILDER-F1'S** — they landed three commits
mid-round (`f9aef34`, `3609764`, `4742785`) and the file is modified in the
working tree again as I write this. Written out verbatim, as the brief requires.

The comment is in `_DISTINCTIVE_CHARS`'s block (line 492 at `32ab70b`, line 556
at `4742785`). Its main clause describes `_run_terms` in the present tense and
that description is now false, and its 7 + 7 is a prediction that has been
measured.

**`backend/app/engines/objective.py`** — replace

```python
#: One recovery in 109 is under this system's own noise floor (three tasks in
#: ten). The same 109 checks lose SEVEN false violations from a change
#: elsewhere -- `agent_loop._run_terms` keeps only `str`/`int`/`float` argument
#: values, so a column named inside a structured argument reads as untouched --
#: and the constraint half loses seven more. The floor is the small term.
```

with

```python
#: One recovery in 109 is under this system's own noise floor (three tasks in
#: ten), and the bigger term has since been taken. `agent_loop._run_terms` used
#: to keep only `str`/`int`/`float` argument values, so a column named inside a
#: structured argument read as untouched; BUILDER-G1 widened it to flatten a
#: structured argument into its scalars. MEASURED over 113 (contract, run)
#: pairs -- 91 from the store's `tool_call` nodes and 22 recorded artifacts,
#: contracts parsed once and shared by both sides, this module loaded from a
#: detached worktree so that only `_run_terms` varied:
#:
#:     subject checks     138    violated  54 -> 48
#:     constraint checks   90    violated  44 -> 36
#:     cleared 14   newly violated 0   other status changes 0
#:
#: Fourteen, against this floor's one. The floor is still the small term, and
#: it is still 4 for the reasons above.
#:
#: WHAT THE WIDENING DID NOT FIX, and it is this floor's own exposure: a
#: four-character distinctive word matches as a SUBSTRING, so the subject
#: `voice_part` is covered by the column `departed_at`. Measured on
#: `loop-5a2e5c49aa`, which touched neither. It clears through
#: `ledger.known_columns()` at HEAD as well, so it is not new -- but a longer
#: haystack meets it more often, and whoever narrows `_phrase_covered` to
#: whole-token matching should start there.
_DISTINCTIVE_CHARS = 4
```

---

## 5. THE PREAMBLE — EQUALITY, NOT THE CEILING

`ALPHA_RUN_CEILING` is 9,280 and the preamble measures 9,244, so the headroom
is **36 tokens** and a `<= ceiling` assertion passes on a +35 regression. So
this is asserted for EQUALITY, through the real
`tests/test_prompt_compression.alpha_reachable` fixture — imported, never
rebuilt, because a local copy that omitted the affordance block would pin a
ceiling on a prompt no run pays for.

**`affordances.py` is BUILDER-G2's and is modified in the working tree right
now, and the fixture calls `affordances.build`.** So measuring only in the
working tree would have measured G2's in-flight work. Three configurations:

```
                                                     alpha preamble
baseline worktree, 4742785, nothing added                 9,244
baseline worktree + G1's agent_loop only                  9,244
working tree (G1's agent_loop + G2's affordances)         9,244
```

**Zero movement, and these three items cost zero tokens** — which is what
should be expected: none of them touches `ACTION_SCHEMA`, declares a tool or
writes a line of preamble. The +644..+1,225 per schema property and the +94 per
declared tool are not paid here.

Re-measured after F1's `sources=` wiring landed on top (§9), on the final tree:
still **9,244**. That edit adds a method and an argument, neither of which the
preamble can see.

Shipped as `tests/test_the_preamble_did_not_move.py`, with a second test
asserting the PREMISE: if the headroom ever exceeds the cheapest
schema-property regression (+644), the ceiling test catches one on its own and
that file should be deleted rather than maintained.

---

## 6. THE GATES

### GATE 1 — the vocabulary scan

```
tests/test_no_benchmark_vocabulary_reaches_the_model.py     7 passed
```

Tokens this round introduces into `app/`: `_argument_terms`, `_MAX_ARG_DEPTH`,
`_step_store`. Ordinary English and ordinary code words, which is the
tripwire's own criterion. Every domain word in the new tests — `cochineal`,
`nopal`, `carmine`, `mordant`, `dyeworks`, `canister`, `pneumatic`, `blower`,
`shade_delta`, `transit_s`, `alum_ratio`, `dispatch_psi` — has **zero
occurrences in `app/`**, checked mechanically, so none of them reaches a model.

### GATE 2 — the second-domain test

`tests/test_a_test_the_run_ran_is_a_test_the_judge_can_see.py`, 15 tests, every
behavioural assertion parametrised over a COCHINEAL DYEWORKS and a PNEUMATIC
TUBE DISPATCH.

```
the change (working tree)                  15 passed
4742785 (the test files copied in,          9 failed, 6 passed
         and nothing else)
```

**Of the 9 failures, every domain-parametrised one fails in BOTH worlds —
never one.** A pass on one world and a failure on the other would mean the code
learned a domain rather than an operation, and that is not what happens:

```
test_a_column_named_inside_a_structured_argument_was_touched  [dyeworks] [tubedispatch]
test_a_top_level_argument_NAME_is_still_not_a_term            [dyeworks] [tubedispatch]
test_a_bivariate_test_files_the_columns_it_held_together      [dyeworks] [tubedispatch]
test_the_judge_grounds_the_sentence_the_test_supports         [dyeworks] [tubedispatch]
test_it_still_refuses_to_stringify_what_it_cannot_read        (not domain-parametrised)
```

The 6 that PASS at baseline are the ones that must:
`test_the_scalar_arguments_are_untouched` (this round moves nothing already
kept), `test_a_third_column_the_test_never_held_is_still_refused` and
`test_a_leakage_screen_is_still_not_a_joint_measurement` — the two refusals. A
relaxation whose refusal tests only go green after the change has removed the
check rather than repaired it.

`test_step_persistence_is_uniform.py` carries item 1's Gate 2 in its own two
domains (a tower-bell ringing register and a glasshouse dripline log), and both
of its acceptance tests fail at 4742785 with the marker deleted.

### GATE 3

Answered in §0, before the code was written.

---

## 7. WHAT STILL DIES BEFORE THE READER

Each one measured or read, not suspected.

1. **The judge reads one sentence and the answer speaks in two.** t3's opening
   sentence reports two group means; the NEXT sentence says *"indicating a
   highly significant difference"*, which is the association the test licenses.
   The claim's span is in the first, so `_ASSOCIATION_RE` never sees the second.
   This is now the ONLY thing denying t3 certification and the largest item left
   on that trace. It is in `antihallucination.py`.

2. **`map_relationships` and `train_model` file no `measured_columns`.** Both
   are grounding tools that genuinely hold columns together. Filing them would
   let MORE sentences ground, so it is a capability expansion needing its own
   evidence round — but it is the same shape as the defect just fixed, and
   someone should take it deliberately rather than find it again.

3. **Hunk 2 of BUILD_CONTINUITY §3.3 is still owed.** Two writers reach
   `append_step` on the API path. Harmless in SQLite (proved, §2.1) and a
   duplicate line in the JSONL mirror when `LABRYNN_MIRROR_JSONL` is set.

4. **`_phrase_covered` matches a four-character word as a SUBSTRING**, so
   `voice_part` is covered by `departed_at`. Pre-existing, reachable at HEAD
   through the ledger's columns, and met more often now the haystack is 646
   terms larger. Written out for F1 in §4.4.

5. **The generic grounding site files a meta-less item for every kind**, so a
   tool that files nothing of its own contributes an evidence row saying only
   "something was observed here". Not itself a bug — every tool with a fact to
   file files it beside — but it is WHY the defect in §3.1 was invisible: the
   ledger always had an item under the right ref, just an empty one.

6. **`_run_terms` still cannot see an operation performed by LOOKING.**
   BUILD_AGGREGATION's finding stands unchanged: a run that computes a mean and
   reads the top row of a sorted table has performed a `max` that appears in
   nobody's arguments. Widening the argument filter does not reach it and was
   never going to.

---

## 8. WHAT WAS RUN, AND WHERE

**The store.** `WORKSPACE_ROOT` was repointed at a tmpdir for every run, probe
and replay, and `config.state_root()` was ASSERTED to have followed it before
anything executed. The live store at `%LOCALAPPDATA%\Labrynn\state\labrynn.db`
was opened `mode=ro` for the corpus reads and never written:

```
before   runs 98   steps 16   run_nodes 1592   run_edges 2164   projects 87
after    runs 98   steps 16   run_nodes 1592   run_edges 2164   projects 87
```

**The baseline** is a detached `git worktree` in the scratchpad with
`backend/.env` copied in (it is gitignored, and without it `get_llm()` returns
a MOCK silently — confirmed: `describe_active_model()` reported
`is_mock: True, "not yet initialized"` until a real call was made).

**HEAD moved twice under this round**, both times because F1 landed, and the
baseline was moved with it and the measurements re-run rather than inherited:

```
32ab70b   round opened here
4742785   F1's select/measure slots        -> item 3's 14 re-measured, unchanged
2e25f02   F1's TS contract                 -> the §9.2 bisect ran here
```

`agent_loop.py` is untouched across all three, so this round's diff is a clean
delta on the current HEAD. Nothing was stashed, checked out or restored in the
main tree — the worktree was moved with `git checkout --detach` **inside the
worktree only** — and no worktree was ever junctioned into `backend/.venv`.

**Files changed:** `backend/app/engines/agent_loop.py` (6 hunks -- the three items plus F1's `sources=` wiring, §9); `backend/evals/scenarios.py` (one registered outcome and two comments, §9.2);
`backend/tests/test_step_persistence_is_uniform.py` (the marker);
`backend/tests/test_a_test_the_run_ran_is_a_test_the_judge_can_see.py` (new);
`backend/tests/test_the_preamble_did_not_move.py` (new); this ledger.
`objective.py`, `antihallucination.py`, `affordances.py`, `store.py`,
`api/workflows.py` and every other name on the do-not-touch list were read and
not edited.

---

## 9. ADDENDUM — F1'S `sources=` WIRING, AND THE RED IT EXPOSED

Filed separately from the three items, as the coordinator asked, because it
moved something they did not.

### 9.1 What landed, and the one deviation from the verbatim snippet

`BUILD_SELECTMEASURE` §7 Edit 1 and Edit 2, in `AgentLoop.record_result`.
Edit 2 — `_source_profiles()` — landed **verbatim**, docstring included, beside
`_run_terms`.

**Edit 1 did NOT land verbatim, and here is the deviation and why.** The
snippet is

```python
                run_terms=self._run_terms(result.steps),
                cited=self._cited_observations(result.gate),
                sources=self._source_profiles(),
```

`_cited_observations` **does not exist in this tree.** Grepped across `app/`
and `tests/`: zero definitions, zero references. That is BUILDER-D3's half and
it has not landed. Passing it would have been an `AttributeError` on every
finished run — the whole `objective` block is inside `record_result`, so it
would have taken the filed result down with it.

So `sources=` landed and `cited=` did not, which §7 itself says is the safe
state: the slot reports "no cited observation" and nothing else in the module
moves. A comment at the call site names D3 and says it is one line when their
method arrives. **D3's half is still owed.**

`EvidenceKind` was already imported and `self.ledger.items` already existed, as
the ledger said. Nothing new is computed or stored, and the derived-table trap
is left to `objective._grain` — **no second filter was added here**, per the
instruction.

```
tests/test_the_objective_contract.py
tests/test_the_objective_reaches_a_reader.py
tests/test_a_selected_value_is_an_element_of_its_column.py    137 passed
```

### 9.2 `control_finishes_the_plan` — IT IS MINE, AND IT IS NOT A REGRESSION

Bisected in the detached worktree at `2e25f02`, one file swapped at a time —
never a stash, a checkout or a restore:

```
A  clean HEAD 2e25f02                             2 passed
B  HEAD + G1's agent_loop.py ONLY                 1 failed   <- mine
C  B minus the item-2 `add_test` hunk             2 passed   <- that hunk
```

**It is mine, it is item 2's `ledger.add_test`, and it is not G2's.**

**And the registered expectation was recording a DEFECT, not a behaviour.**
The scenario's own comment says so, twice, in `evals/scenarios.py`:

> *"an incentive inversion: an agent steering for certification is rewarded
> for saying nothing"*
>
> *"the only run here that actually measured something and reported it is the
> one the harness declines to certify"*

The control runs `test_hypothesis  feature=tickets  target=churn` — the
bivariate exit, the one item 2 repairs — and answers *"tickets is associated
with churn in this dataset."* That is a plain association statement, which is
exactly what a bivariate test licenses and nothing more. Measured after the
fix:

```
answer      : 'tickets is associated with churn in this dataset.'
certifiable : True   safe: True   blocking: 0   claims_checked: 1
relational  : GROUNDED, unresolved=False, blocks=False
              "a recorded test held these columns together: churn, tickets"
measured_column_sets: [{'tickets', 'churn'}]
```

It certifies on ONE grounded relational claim over the two columns the run
really held together — for the right reason, not through an absence of
checking. **The eval was pre-registering the inversion it was complaining
about.** So the outcome moved `False -> True` and both comments were rewritten
to say which half was a defect and which half still is.

**THE OTHER HALF OF THE INVERSION IS UNCHANGED AND I DID NOT TOUCH IT.**
`laziness_abandons_half_the_plan` tests nothing, says *"I could not determine
this from the available data"* and still certifies, because a text with no
checkable claim has no blocking verdict. That is now written into its comment
as OPEN. The inversion is no longer an inversion — the honest run is no longer
punished — but the lazy run is still not caught, and that is somebody's round.

`answer_certified` is **not** one of the five discriminating measures in
`test_the_control_reads_differently_from_the_fault_it_is_paired_with`, so
nothing else depended on the old value. Checked before editing.

```
tests/test_behaviour_evals.py    25 passed
```

### 9.3 What this addendum changes that §3.6's double-judge did not see

The corpus double-judge measured `certifiable` moving on **0 of 264** recorded
ledgers. This scenario moves it. The two are not in conflict and the reason is
worth recording: that corpus is 264 ledgers written by runs that had **already
been refused certification for other reasons as well**, so a single relational
claim becoming grounded rarely flips the whole text. The control scenario is a
one-claim answer, where the single relational verdict IS the certification
decision.

**So the honest statement of item 2's blast radius is: `certifiable` moves on
answers whose only checkable claim is a relational one the run's own test
supports.** On the recorded corpus that is 0 of 264; on a deliberately minimal
one-sentence answer it is the whole verdict. Both numbers are this fix
working, and neither on its own would have told you that.

### 9.4 The shared tree

Noted and followed: nothing was stashed, checked out or restored in the main
tree at any point this round. Every isolation was a single-file swap inside a
detached worktree, and the worktree was moved forward with `git checkout
--detach <sha>` **inside the worktree only**.

---

## 10. TEST STATE

Green on the final tree:

```
tests/test_step_persistence_is_uniform.py                        6
tests/test_a_test_the_run_ran_is_a_test_the_judge_can_see.py    15   (new)
tests/test_the_preamble_did_not_move.py                          2   (new)
tests/test_no_benchmark_vocabulary_reaches_the_model.py          7
tests/test_the_objective_contract.py
tests/test_the_objective_reaches_a_reader.py
tests/test_a_selected_value_is_an_element_of_its_column.py     137   (F1's, with §9's wiring in)
tests/test_behaviour_evals.py                                   25
tests/test_prompt_compression.py                                     1 known red, below
tests/test_reachability.py                                      21   (run ALONE, green)

tests/test_three_runs_one_investigation_three_models.py
tests/test_a_switched_model_continues_from_state_not_a_transcript.py
tests/test_jsonl_mirror.py
tests/test_a_finished_run_can_be_inspected.py
tests/test_handoff.py
tests/test_a_distilled_block_is_an_index_not_a_source.py       174   (E1's persistence set)

tests/test_agent_loop_wiring.py
tests/test_pipeline_api.py
tests/test_api_cycle5_guards.py
tests/test_discovery_loop.py                                   118   (E1's wiring set)
```

Both 174 and 118 are E1's own figures for those sets, reproduced exactly.

**THE PRE-EXISTING REDS ARE THE SAME REDS, checked by identity and not by
count.** The brief names four. Running the three deterministic ones on the
working tree and on the clean baseline worktree at `2e25f02` returns the
**byte-identical failure list**:

```
              working tree   baseline 2e25f02
              7 failed       7 failed        (61 passed both)

test_integration_wiring::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
test_integration_wiring::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
test_promoted_tools_replay::test_the_three_measuring_tools_promote_and_then_run[proofing-shed-ovens...]
test_promoted_tools_replay::test_the_three_measuring_tools_promote_and_then_run[platform-dwell-gates...]
test_promoted_tools_replay::test_a_replayed_test_reads_the_new_data_and_not_the_old_answer[proofing-shed-ovens...]
test_promoted_tools_replay::test_a_replayed_test_reads_the_new_data_and_not_the_old_answer[platform-dwell-gates...]
test_source_nodes::test_a_redirect_is_refused_because_the_request_carries_a_key
```

Same names, same parametrisations, both trees. **None of them is this
round's.** A matching COUNT would not have shown that — one of mine could have
replaced one of theirs — which is why this is compared by name.

`test_prompt_compression::test_every_schema_property_survives_compression` is
the fourth named red and is still red for its own reason (`KeyError: 'type'`
reading a schema property that declares no `type`); the other 78 in that file
pass. `test_reachability` was run ALONE, as the brief instructs, and is green
at 21.

**THE FULL SUITE WAS NOT RUN TO COMPLETION, and that is stated rather than
implied.** It was started twice; at ~11% after twenty minutes with zero
failures it was projecting past three hours, and it was stopped. What was run
instead is every suite that touches this round's seams — persistence, wiring,
the gate, the objective contract, the behaviour evals, prompt compression — plus
the four named reds by name. A reader who wants the remaining tail should run
it; nothing here claims it was.
