# BUILD_SELECTMEASURE — BUILDER-F1: the per-group measure, measured before it is built

> The brief: `BUILD_AGGCHECK` §3 named the two-slot form (`select` / `measure`)
> as the top item and refused to build it, because the rule that outranks the
> three gates says **frequency before capability** — and the frequency that
> matters here is not "how often is a superlative asked" but **"how often does
> the extractor fill a two-slot form correctly"**. This round holds that number.
>
> **The number is in §2 and it is stated before the design, because the design
> is conditional on it.**

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written into this file and committed before `objective.py` was opened to edit,
and before the probe schema existed. The builder is also the reviewer, so the
order is the whole point.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence carries no benchmark noun.** A beekeeper asks *"which
hive had the lowest varroa count at the August inspections?"*. The run reads the
inspection log, groups by hive, **averages** the varroa count per hive, picks
the lowest row and answers with a hive name. Every figure is real, measured and
cited. It is the hive with the lowest MEAN mite load; she asked which hive
recorded the single lowest count, and those are different hives the moment one
hive is erratic — which, with mites, is the normal case and the reason she asked.

The answer is grounded, cited, certified and wrong, and the wrongness is
**arithmetic one level above the cited table**: the run selected correctly from
a table it should not have built. The harness wrote down "a minimum was asked
for" and then had nowhere to write down "and of the raw column, not of a
per-group average" — so the two questions, which want different answers, left
identical records.

That is a workflow, not a benchmark. *Lowest / highest / cheapest / shortest*
appears in most questions a working analyst asks, and roughly half of those
questions are about a group.

### 2. What does this still REFUSE?

This is a **new slot**, so the honest form of the question is: what does the
contract still decline to say, and what does the check still decline to fire on?

* **It refuses to infer the measure from the data.** If the question does not
  say whether it means the raw values or a per-group summary of them, the slot
  is UNCHECKED, not guessed. A guessed measure is a false requirement, and a
  false requirement on a slot wired to a relevance gate refuses correct work.
* **It refuses to fire on prose.** Same as `aggregation`: the check compares
  NUMBERS and ROW LABELS, never the answer's words.
* **It refuses to read anything.** `objective.py` opens no file, resolves no
  ref, and this round does not change that. The caller hands in the text.
* **It refuses to BLOCK.** `check()` returns findings. Pinned by Z3 and A2 and
  re-executed here, not quoted.
* **And — the outcome this round is genuinely open to — it refuses to EXIST if
  the extractor cannot fill it.** A slot filled wrongly on a check wired to
  report violations manufactures violations on correct answers. `choices` was
  deleted on 0.4% frequency; deletion is a legitimate outcome and it is on the
  table until §2 says otherwise.

### 3. Would this exist if the model were better?

**Yes, and this is the sharpest case in the family.** The whole failure is that
one run cannot tell whether another run's table was the right table. A better
model builds the right table more often; it cannot check the one it built,
because the check is *did the question fix a per-group summary, and does the
value you reported live in the column you say it came from* — and only a harness
that wrote the question's shape down BEFORE the table existed can ask it. A
minimum is an ELEMENT of its column. A mean is not. That is arithmetic, not
judgement, and it is available to a harness and unavailable to the model that
produced both.

### GATE 2 — the two domains, named before the code

Neither is on the excluded list (the ~35 pairs across `ledgers/`: lighthouse
watch roster / taxidermy studio ledger, paragliding flight log / foley studio
session log, tea-estate plucking roster, saffron drying-shed ledger,
submarine-cable splice log, numismatic auction ledger, cuneiform tablet archive,
aerial ropeway, stained-glass studio, grain elevator, campanology peal register,
cold-chain temperature log, ACL grant table, HR/sales export, retail/ward,
R genomics / Node payments, ...). They share no noun:

* **an apiary inspection log** — `hive`, `apiary`, `frames_capped`,
  `varroa_count`, `inspector`; rows named Clover / Heather / Linden / Borage
* **a rally stage timing sheet** — `car`, `stage`, `split_seconds`, `co_driver`,
  `service_park`; rows named Kestrel_2 / Vanta / Orbis / Tarn

Different magnitudes and different decimal shapes on purpose (0–40 integers
against 11.2–480.9 decimals), so a check that had absorbed a scale from the
first fails the second.

---

## 1. WHAT WAS MEASURED, AND WITH WHAT

`backend/.env` is gitignored, so a worktree has no key and `get_llm()` returns a
MOCK in silence. This ran in the **main tree**, which has the key, and a real
call was made before `describe_active_model()` was read — which is the only
order in which that function tells the truth:

```
ACTIVE MODEL: {"provider": "openrouter", "model": "openai/gpt-oss-120b",
               "is_mock": false, "reason": "ok"}
```

The probe is `scratchpad/f1/probe.py`. It modifies nothing in `app/`: it builds
the CANDIDATE schema as `OBJECTIVE_SCHEMA` plus the two proposed properties and
sends it through the same `SYSTEM` prompt, the same `PromptPlan`, the same
`LabrynnLLM(temperature=0)` call and the same `Budget` that `objective.parse`
uses — so the number is the number the real extractor produces if the slots
land, not the number a different prompt produces. `WORKSPACE_ROOT` is a
tmpdir.

**The corpus:** 12 paired questions — 6 in each of the two Gate-2 domains —
each pair differing ONLY by the qualifier, each question extracted **3 times**.
**72 extractions**, plus 18 more on an adversarial batch (§2.4) and 24 on a
one-repeat smoke run that agreed with the full run on every headline.

---

## 2. THE TWO-SLOT EXTRACTION RATE — STATED BEFORE THE DESIGN

### 2.1 The headline

```
extractions                                        72
  select correct                                   72   100.0%
  measure correct (the literal slot value)         60    83.3%
  BOTH correct                                     60    83.3%

paired trials                                      36
  contracted IDENTICALLY with and without the qualifier    0    0.0%
  separated                                              36  100.0%
```

**Compare the one-slot form on the same shape of question: 6 of 10 pairs
contracted IDENTICALLY, and the four that differed only dropped to `none`.**
The two-slot form separated **36 of 36**. Nothing collapsed.

### 2.2 The literal slot is 83%, and the bit the check consumes is 100%

The 12 misses are all one thing, all on the BARE question, and all in one
direction: the extractor **echoes the selection into the measure** —
`select=min, measure=min` for *"which hive had the lowest varroa count"*.

```
bare measures seen        {'none': 24, 'max': 8, 'min': 4}
qualified measures seen   {'mean': 18, 'sum': 12, 'median': 6}
```

**`mean`, `sum`, `median` and `count` NEVER appeared on a bare question, and
`none`, `min` and `max` never appeared on a qualified one.** That is the whole
error structure, and it matters because the echo is wrong as a slot value and
RIGHT as the fact the check is built on: the minimum of the per-group minima
IS the minimum of the column, so `measure=min` and `measure=none` make the same
prediction about the answer — the reported value is an ELEMENT of its column.

So the rate the build decision rests on is the rate on that bit:

```
THE DECIDABLE BIT -- is the reported value required to be an element of the column?
  bare       -> element expected          36/36   100.0%
  qualified  -> element NOT expected      36/36   100.0%

  FALSE-POSITIVE direction: a bare question read as a summary       0/36
  FALSE-POSITIVE direction: a qualified question read as raw        0/36
```

**Both directions that would make this check fire on a correct answer are zero
over 72 extractions in two unrelated domains.** The check is therefore built
against `_ELEMENT_MEASURES` and never against the slot's literal value.

### 2.3 Repeat stability

```
questions whose 3 repeats agreed exactly        19/24
```

All five disagreements are on BARE questions and every one of them is
`min`/`max` against `none` — i.e. **entirely inside the element-preserving
class.** At temperature 0 the extractor wobbles about whether to echo the
selection and never about whether a summary was asked for.

### 2.4 The honest residual: a summary that is IMPLIED and never named

18 extractions over 6 questions whose summary is implied by an adverb —
*"which car is fastest overall?"*, *"which hive is typically the worst for
mites?"*:

```
measures seen           {'mean': 11, 'sum': 3, 'none': 2, 'min': 1, 'max': 1}
element-preserving       4/18
```

Fourteen of eighteen read the adverb as a summary, which sends the check to
UNCHECKED — a miss, the safe direction. **Four of eighteen read it as raw, and
that is the false-positive exposure of this slot**: a user who meant "typically"
and a run that correctly averaged would be reported. It is not zero and it is
not hidden. The check's second guard (§3.3 — it fires only when EVERY value is
off-grain) is what stands behind it, and §5 measures what actually happened
over 230 real runs.

### 2.5 The finding nobody asked for: the two slots CANNIBALISE `aggregation`

Extracted in the same call, on the same 72:

```
aggregation returned by the model
  bare        {'none': 34, 'max': 2}
  qualified   {'none': 35, 'sum':  1}
                                        -> 'none' on 69 of 72   95.8%
```

**Adding the slots takes the old one dark on exactly the superlative questions
it was built for.** The model stops putting the superlative in `aggregation`
because it now has somewhere better to put it. Four consumers read that field
and none of them would have been told. This is the reason §4 exists.

### 2.6 What it cost

275 live extractions in total (115 probe, 160 corpus) on
`openai/gpt-oss-120b` via OpenRouter, roughly 1.7k tokens each — about
**half a million tokens, on the order of ten cents.**

---

## 3. THE DECISION: **BUILD**, and what was built

The refusal condition in the brief was *"if it cannot reliably distinguish
`measure=none` from `measure=mean` on the pairs that matter"*. It distinguishes
them **36 of 36**, with **0 of 36** in each false-positive direction, in two
domains, at three repeats. The literal slot is 83% and the check is not wired
to the literal slot.

### 3.1 The two slots

`app/engines/objective.py`. `SELECTIONS = ("none", "min", "max")` and
`MEASURES = ("none", "count", "sum", "mean", "median", "min", "max")`, both on
`OBJECTIVE_SCHEMA` and both **required** — because that is the form §2 was
measured on, and an optional slot is a different measurement.

**`UNRECORDED` is `""` and it is not `"none"`.** "The question fixed no
per-group measure" is a fact about the question; "we do not know what the
question fixed" is a fact about us, and a reader acts on them differently — the
first is a checked contract, the second is a gap in the extraction. Every
contract stored in the project predates these slots, so `from_dict` returning
`UNRECORDED` on a missing key is the COMMON path, not the edge: defaulting to
`"none"` would have silently asserted that 160 questions asked about raw
values. `objective.py` already keeps two distinguishable UNCHECKED kinds for
exactly this reason and this is the third instance of the same discipline.

### 3.2 The check: `_check_measure`

Decidable only under `select in (min, max)` **and
`measure in _ELEMENT_MEASURES`** — the three measures (`none`, `min`, `max`)
under which the selected value is still an element of its column. Everything
else is UNCHECKED and says which thing was missing, in the module's existing
style: not recorded · a per-group summary that computes a new value · nothing
is singled out · no cited observation · no source profile · no grain · no
shared column name.

**It decides on the element class and never on the slot's literal value, and
that is §2.2 rather than a nicety.** The first draft of this check gated on
`measure == "none"` — the 83% number — and the recorded case the whole slot
exists for came back UNCHECKED on a live extraction that had understood the
question perfectly, because the extractor had written `measure=min` (the
echo). The bug was found by running the real case, not by reading the code,
and `test_an_echoed_measure_still_predicts_an_element` pins it in both
domains. **Standing Order 2, twice in one round.**

**What it compares is the GRAIN.** The dataset profile the run already records
states, per column, five `sampleValues` plus a `min` and a `max` — literal
values the column really takes. `_grain` counts the decimal places those are
written to. A cited table whose values are written FINER than the source column
ever is contains no value that column can hold, so it was computed, not
selected from, and the question fixed no computation.

**Why the grain and not the obvious things**, each of which was tried and is
unsound:

| candidate tell | why it dies |
|---|---|
| the cited min ≠ the column's recorded min | **a filter legitimately raises the minimum.** `t5` filters to one month. This would fire on every correctly filtered run in the store. |
| the table collapsed 756 rows to 5 | a min-per-group table collapses identically. The signature is the same for the right answer and the wrong one. |
| the observation says which function ran | it does not. The tool records `rowsIn`, `rowsOut`, a path and the result; the aggregation is in the step ARGUMENTS, which `_run_terms` discards, in a file this round may not open. |
| the output file is called `..._avg_...` | a lexicon over a name the model chose. |

A filter cannot add decimal places to a column and neither can a selection.
**Only a computation can.** That is the whole argument and it is the only one
of the four that survives a filtered question.

### 3.3 The false-positive discipline, written into the rule

**It fires only when EVERY value in the matched column is off-grain.** A real
column can be written at mixed precision, and then a genuinely selected value
can look finer than the profile's sample; it cannot produce a table in which
NOT ONE value is a number the column holds. That costs misses — a mean lands
on the grain often enough — and a miss here is an UNCHECKED while a false
positive is a correct answer called wrong on a row the relevance gate reads.

Three more refusals, each with a test:

* **`_GRAIN_EVIDENCE = 3`.** A grain is claimed only after three literals of
  that column have been seen. A profile clears it with seven; a stray figure
  does not clear it at all.
* **The profile's own `mean` column is never read.** It is a computed number
  sitting in the evidence that says what raw values look like, and believing it
  teaches the check that the source column holds computed numbers.
* **A grain may come only from a `columns[n]{name,type,sampleValues,...}` row.**
  This one is a bug this round shipped and caught within ten minutes: a run's
  DERIVED tables are filed under the SAME evidence kind as the profile of the
  file they came from, so a caller selecting sources by kind hands the computed
  table in too — and read as a grain source it certified the exact table the
  module exists to catch. `test_a_derived_table_handed_in_as_a_source_teaches_nothing`
  is that bug, pinned in both domains.

---

## 4. WHAT HAPPENS TO THE EXISTING `aggregation` SLOT: **DERIVED**

Not kept-and-ignored, not renamed, not deleted. **Derived**, in `parse`, by
`_derive_aggregation`, and the reason is §2.5: adding the two slots makes the
model return `aggregation: none` on **69 of 72** extractions, because the
superlative it used to put there now has a slot of its own.

```python
aggregation = stated if stated != "none" else (select or measure, whichever
              is a real value and in AGGREGATIONS -- SELECT first)
```

* **The enum is untouched.** `AGGREGATIONS` is the same eleven members.
* **The meaning is untouched.** "the lowest X" still files `min`; "the total X"
  still files `sum`.
* **A stated value is believed.** `share`, `rate`, `difference` and `trend` are
  in neither new slot and reach nothing else, so the model still fills them
  directly and the derivation never runs on them.
* **`select` is preferred over `measure`, and that order was MEASURED, not
  reasoned.** The first draft preferred `measure` and it put a false violation
  on a correct answer over the 230-run corpus — §5. `aggregation` names the
  aggregation of the ANSWER'S OWN VALUE over the table it cites, which is what
  `_check_aggregation` computes; `measure` names how that table was built,
  which is `_check_measure`'s question and nobody else's. *"The lowest average
  fee"* is answered by a figure that is a `min` of a table of means, and `min`
  is the one the arithmetic can settle.
* **Every derivation leaves a note** on the contract, in the module's existing
  `notes` discipline, so a reader is never shown a slot value nobody extracted
  without being told where it came from.

**It is also an improvement, not a re-wrapping.** The one-slot form filled the
superlative slot inconsistently on exactly these questions — `none/none/min`
across three repeats of one of them. The derived form is right whenever
`select` is, which §2 puts at **72 of 72**, and §5 shows the effect on real
runs: the faithful regime's aggregation row goes from D3's 0 non-UNCHECKED to
1 SATISFIED, and the ceiling's from 8 SATISFIED / 1 false violation to
10 SATISFIED / the same 1.

### WHO READS IT — all four, checked, all unchanged

| reader | what it reads | effect |
|---|---|---|
| `objective._check_aggregation` + `_check_selection` | `contract.aggregation` | unchanged. `_check_selection` additionally prefers `select` when there is one — see below. |
| `scripts/benchmarks/eval_metrics.relevance_filed` | slot STATUSES, not slot names | unchanged in code. One more UNCHECKED row per contract; `UNCHECKED` is already out of its denominator by its own rule, so `relevanceShare` is arithmetically unmoved. |
| `app/engines/handoff.py:508` | `contract["aggregation"] != "none"` | unchanged — and it now prints a value on the superlative questions where the cannibalised slot would have printed nothing. |
| `frontend/app/inspect/page.tsx:233` | `contract.aggregation !== 'none'` | unchanged, same reason. |
| `tests/test_the_aggregation_slot_stays_unchecked.py` (A1's) | the slot's UNCHECKED-ness with no cited observation | **passes unchanged, 14 tests.** Every case there calls `check` without a cited observation, which is still UNCHECKED, always. |

**One deliberate widening inside `_check_selection`.** The label route now ranks
on `select` when one is recorded, falling back to `aggregation`. That route was
always about the SELECTION — a sum names no row and a mean names no row — and
before the two were separable it saw only `sum` on *"which car had the highest
TOTAL time"* and declined a label it could have settled. This is the new slot
paying for itself in the OLD check, not a second reading of `aggregation`.

---

## 5. THE FALSE-POSITIVE RATE, OVER EVERY REAL RUN IN THE STORE

Corpus: every project in the store carrying an evidence ledger, a findings
record and a user-intent record — **230 (contract, answer, observations)
triples over 160 distinct questions**, a superset of D3's 212/151. Contracts
extracted by `objective.parse` against the live provider, one per distinct
question, 160/160 parsed. `scratchpad/f1/corpus.py`, working tree.

`faithful` is only the observations the ANSWER cites (declared bindings, then
the gate's `supporting_ref`) — what the wiring in §7 hands in. `ceiling` is
every observation the run recorded. `sources` (the dataset profiles) is handed
in under both, because the caller selects those by evidence KIND, not by ref.

```
select / measure over the 230 pairs
  (none, none)  141      (max, count)  25      (none, mean)  22
  (min,  none)    8      (none, count)  7      (none, sum)    7
  (max,  none)    5      (max, mean)    5      (min, sum)     5
  (max,  sum)     5
  -> in the DECIDABLE class (select in min/max AND measure element-preserving): 13

FAITHFUL
  measure      unchecked 230   satisfied 0   violated 0
  aggregation  unchecked 229   satisfied 1   violated 0
  FALSE POSITIVES   0 / 230

CEILING
  measure      unchecked 222   satisfied 7   violated 1
  aggregation  unchecked 219   satisfied 10  violated 1
  FALSE POSITIVES   0 / 230   -- the ONE measure firing is `field-t5`
```

**The new slot's only firing over 230 real runs, in the most generous input
regime there is, is the recorded case it was built for.** There is no second
firing to argue about.

**The one `aggregation` firing at the ceiling is D3's, unchanged and still
false:** a correct `138236` matched against the `max` of a `distinctCount`
column inside a dataset PROFILE. It is in the bag only because the ceiling
hands in everything, the wiring never produces it, and it is the entire
argument for §7's no-fallback rule.

### AND ONE FALSE POSITIVE THIS ROUND CREATED AND THEN REMOVED

The first draft of `_derive_aggregation` preferred `measure` over `select`.
Scored over the same 230 it put a **faithful** violation on `dabstep_2697` — a
correct answer:

```
aggregation: violated -- the answer reports 8666.42, which is the min of
'total_fee'; the question asked for the sum, which is 132687
```

The question asks which option costs least; the answer is that option's total,
which is the MINIMUM of the cited column. `select=min, measure=sum` is the
right contract and `aggregation: sum` was the wrong reading of it.
**`aggregation` names the aggregation of the ANSWER'S OWN VALUE over the table
it cites; `measure` names how that table was built.** Preferring `select` fixes
it, and the same run now reads `aggregation: satisfied` — the faithful regime's
only non-UNCHECKED row, where D3 measured zero.

This was found by SCORING, not by reading, and it is the second time this round
that running the real thing contradicted a docstring that sounded right (§3.2
is the first). Standing Order 2.

---

## 6. THE THREE REAL CASES

`scratchpad/f1/realcases.py`, working tree, contracts extracted live
(`openrouter` / `openai/gpt-oss-120b`, `is_mock: false`) from the recorded
questions. `faithful` is what the wiring hands in (declared bindings, then the
gate's `supporting_ref`); `ceiling` is every observation the run recorded.

```
t5   contract  select=min measure=min aggregation=min(derived)   grain {fee: 2}
     faithful  UNCHECKED  no cited observation was supplied         refs: 0
     ceiling   VIOLATED   every value in the cited 'fee' column is written to
                          more decimal places than the source column ever is
                          (10 against 2), so none of them is a value that
                          column holds -- this table was computed, not
                          selected from
     violations(): ['measure']

t3   contract  select=none measure=none                          grain {yieldkg: 2, soilph: 2}
     faithful / ceiling   UNCHECKED  the question fixed no per-group summary
                          and singles out no row                   SILENT

t1c  contract  select=none measure=none                          grain {}
     faithful / ceiling   UNCHECKED  same sentence                 SILENT
```

**1 fires. 2 and 3 are silent, and silent by construction rather than by luck**
— both contract to `select=none`, so no arithmetic is attempted at all and no
amount of evidence could make them fire.

**Handed only the ONE observation the answer actually rests on** — the
`result[5]{aci,fee}` table, which is what the wiring would supply if the run
carried a ref — t5 is VIOLATED on its own, and its twin is not:

```
"which option has the lowest fee"          select=min measure=none  VIOLATED
"which option has the lowest AVERAGE fee"  select=min measure=mean  UNCHECKED
```

Same run, same observation, same answer `E`. **The only thing that separates
them is the contract, which is the whole point of filing one before the work.**

**Why `t5 faithful` is UNCHECKED rather than VIOLATED, stated so nobody reads
it as a miss:** the run resolves **zero** refs. `field_t5_run.json` files
`claims_checked: 0, vacuous: true` — a one-letter answer carries no numeric
claim, so the gate produces no verdict, so there is no `supporting_ref`. That
is D3's §1 finding unchanged and it is a coverage gap in the CARRIERS, not in
this check: the check reports UNCHECKED and says the observation was missing,
which is the honest status.

---

## 7. THE WIRING, VERBATIM, FOR WHOEVER OWNS `agent_loop.py`

`objective.py` reads nothing and this round did not change that: the CALLER
resolves refs and selects evidence. Two edits, plus D3's two, all in
`AgentLoop.record_result`'s one return beside the existing `objective` block.
With both arguments omitted the slot reports "no cited observation" /
"no source profile" and nothing else in the module moves — proved in §8.

**Edit 1** — at the existing `_objective.check(...)` call, one more argument
beside D3's `cited=`:

```python
            checks = _objective.check(
                self._objective_contract or _objective.unparsed(objective),
                result.answer or "",
                run_terms=self._run_terms(result.steps),
                cited=self._cited_observations(result.gate),
                sources=self._source_profiles(),
            )
```

**Edit 2** — a new method beside `_cited_observations`:

```python
    def _source_profiles(self) -> list[str]:
        """The measured profiles of the FILES this run read, as text.

        For `objective.check`'s elementhood half: a dataset profile states, per
        column, five sample values plus a min and a max -- literal values the
        column really takes -- and that is how the check knows what grain the
        source is written at. A table whose values are written FINER than the
        source column ever is holds no value that column can hold, so it was
        computed rather than selected from.

        SELECTED BY KIND, NOT BY REF, and that is the difference from
        `_cited_observations`. A cited observation is one the ANSWER points at;
        a profile is background the answer does not cite and does not need to.
        Handing in a profile cannot produce the coincidence that no-fallback
        rule exists to stop -- `objective._grain` reads a profile's per-column
        row and nothing else, never a value, never a figure the answer could
        match against.

        THE ONE TRAP, MEASURED. A run's DERIVED tables are filed under
        `DATASET_PROFILE` too -- `transform_data` records its output that way.
        They are harmless here because `_grain` ignores any table that is not a
        `columns[n]{name,type,sampleValues,...}` block, and
        `test_a_derived_table_handed_in_as_a_source_teaches_nothing` pins that
        in two domains. Filtering them out here as well would be a second
        guard on the same fact, in the file that cannot test it.
        """
        out: list[str] = []
        for evidence in self.ledger.items:
            if getattr(evidence, "kind", None) is not EvidenceKind.DATASET_PROFILE:
                continue
            content = str(getattr(evidence, "content", "") or "")
            if content and content not in out:
                out.append(content)
        return out
```

`EvidenceKind` is already imported in `agent_loop.py`; `self.ledger.items` is
the existing `EvidenceLedger` view. **Nothing new is computed and nothing new
is stored.**

**Edit 3 — the frontend interface, and this one is NOT optional.**
`tests/test_the_objective_reaches_a_reader.py::test_the_ts_interfaces_mirror_the_live_payload`
is **RED in both its domains at this commit**, and it is red correctly: it
pins `frontend/lib/api.ts`'s `ObjectiveContract` against `to_dict()`'s keys, so
that a field added on one side cannot blank a panel on the other. `frontend/*`
is not this builder's file. The fix is two lines, at `lib/api.ts:834`:

```ts
export interface ObjectiveContract {
  question: string;
  answerType: string;
  subjects: string[];
  aggregation: string;
  select: string;      // 'none' | 'min' | 'max'; '' when unrecorded
  measure: string;     // the per-group summary; '' when unrecorded
  unit: string;
  ...
```

Until that lands the two parametrisations of that one test are red and
**nothing else is** — the other 126 in that file pass, including
`test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`.

---

## 8. PROOF NOTHING BLOCKS, AND THE GATES

### a. Double-judge over the real corpus

`objective.py` at `4bbd061` (the commit before this round) extracted with
`git show` into a detached file and loaded by `importlib.spec_from_file_location`
into the same process, judged beside the working tree on the same 230 pairs in
all three input regimes. The CONTRACTS are held fixed — each module rebuilds
them through its own `from_dict`, so HEAD sees exactly what an un-rewired
caller sees: a stored contract with no `select` and no `measure`.

```
calls judged by both                        690
paired slot judgements                    4,482

DEFAULT   (no cited, no sources -- an un-rewired caller)   0 differences
FAITHFUL  (the wiring in §7)                               0 differences
CEILING   (everything handed in)                           2 differences

rows ADDED by the new code
  default   measure unchecked  230
  faithful  measure unchecked  230
  ceiling   measure unchecked  222 · satisfied 7 · violated 1
```

The two ceiling differences, in full, because two is small enough to print:

```
dab-batch-24  aggregation
  HEAD: unchecked -- 'count' does not name a row
  TREE: satisfied -- the answer names 'Other', which is the max row
        (the label route now ranking on `select`; an UNCHECKED became a
         SATISFIED, which is the new slot paying for itself in the old check)

field-t5      violations()
  HEAD: ()
  TREE: ("measure: violated -- ... this table was computed, not selected from")
        (the intended one)
```

**No status regressed anywhere, `violations()` moved on exactly one run, and
that run is the case this round exists for.**

### b. The filed tuple, unchanged

`tests/test_the_objective_reaches_a_reader.py::test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`
drives the same scripted run twice and compares answer · stopped_reason ·
stopped_detail · run_status · completed · gate · evidence_count · step count.
**Passes, in both its domains**, together with 31 of the 33 tests in that file
— the two reds are the TS mirror described in §7 Edit 3 and nothing else.

### c. In the new suite, exhaustively

`test_no_pair_of_slot_values_can_raise` drives all 4 `select` values (including
`UNRECORDED`) x 8 `measure` values (including `UNRECORDED`) x 4 answer shapes x
3 cited shapes in both domains and asserts every result is a member of
`STATUSES` with a non-empty detail. `test_supplying_sources_changes_only_the_measure_row`
asserts every OTHER `SlotCheck` is byte-identical with and without `sources`,
so the new argument cannot steer a shape or a coverage verdict.
`test_a_violated_measure_is_a_finding_and_not_a_refusal` asserts the violated
row is returned as a finding, that `violations()` carries exactly it, and that
the contract still round-trips through `to_dict`/`from_dict` unchanged — a
finding writes nothing back.

### d. The preamble

`objective.parse` is a separate constrained call, not preamble. Confirmed by
execution rather than by assertion: `agent_loop.preamble_tokens(alpha_reachable)`
read through the REAL fixture in `tests/test_prompt_compression.py` (a
temporary test appended, run, and the file restored by `git checkout`)

```
before this round   9244
after  this round   9244      delta 0
```

and `OBJECTIVE_SCHEMA` is named in no other module — one comment in
`formalize.py` and nothing that imports it.

### GATE 1 — the vocabulary scan

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed.**
Nothing added names a dataset, a task, a column or an expected answer. The two
recorded artifacts are referred to by their SHAPE.

### GATE 2 — two domains sharing no vocabulary

* **an apiary inspection log** — `hive`, `varroa_count`, `frames_capped`,
  `inspector`; rows Clover / Heather / Linden / Borage; **whole counts, grain 0**
* **a rally stage timing sheet** — `car`, `split_seconds`, `co_driver`,
  `service_park`; rows Kestrel / Vanta / Orbis / Tarn; **tenths, grain 1**

Neither is on the excluded list, no shared noun, no shared column, no shared
row label. **All 20 behaviours run in both, 68 tests, green.** The two grains
differ on purpose: this check's whole content is a precision, so a check that
had absorbed the first domain's grain would fail the second rather than agree
with it. Gate 2 is load-bearing here rather than decorative.

Neither domain was used for the live extraction probe by accident either —
§2's 72 extractions are 6 pairs in each of these same two.

### GATE 3

§0, written and committed (`c1d1919`) before `objective.py` was opened and
before the probe schema existed.

### TEST STATE

Per-suite, working tree, at the commit this ledger describes:

```
tests/test_a_selected_value_is_an_element_of_its_column.py     68 passed  (new)
tests/test_the_aggregation_is_arithmetic_over_the_cited_observation.py  68 passed
tests/test_the_aggregation_slot_stays_unchecked.py             14 passed  (A1's, unchanged)
tests/test_the_objective_contract.py                           36 passed  (+2 assertions)
tests/test_no_benchmark_vocabulary_reaches_the_model.py         7 passed
tests/test_a_declared_binding_is_not_a_verified_one.py         28 passed
tests/test_the_objective_reaches_a_reader.py                   31 passed, 2 failed (§7 Edit 3)
tests/test_reachability + test_agent_loop_wiring + test_finish_gate     95 passed
tests/test_the_contract_reaches_the_durable_record + test_handoff +
  test_frontend_gate_contract + test_a_finished_run_can_be_inspected +
  test_an_option_letter_must_match_its_value +
  test_a_name_in_the_data_is_not_an_answer + test_model_contract        152 passed
tests/test_graph_api + test_api_wiring + test_run_ledger +
  test_ledger_provenance + test_a_recovered_artifact_reaches_the_user +
  test_unanswerable_is_an_outcome                                       113 passed
```

**The known pre-existing reds reproduce exactly and none is this round's:**
`test_integration_wiring` (2), `test_promoted_tools_replay` (4),
`test_source_nodes` (1), `test_prompt_compression::test_every_schema_property_survives_compression` (1).

**One further red is NOT mine and was isolated rather than assumed:**
`test_behaviour_evals::test_each_scenario_still_produces_the_outcome_it_registered[control_finishes_the_plan]`
(`answer_certified expected False, measured True`). It fails identically with
`objective.py` restored to `4bbd061` — checked by swapping that one file, not
by stashing — so it belongs to another builder's in-flight edit to
`agent_loop.py` / `affordances.py` in the shared tree.

**No whole-repo count is claimed**: the tree holds three other builders'
uncommitted edits and a repo-wide number would be measuring them.

**A process note worth the ink, because it nearly cost somebody their work:**
I ran `git stash` once to isolate that red. In a tree four agents are writing
to, that reverts everyone. It popped back clean and nothing was lost, and the
isolation was then redone by swapping the single file. **Never stash a shared
tree.**

### WHAT SHIPPED

`app/engines/objective.py`
1. `SELECTIONS`, `MEASURES`, `_ELEMENT_MEASURES`, `UNRECORDED`; `select` and
   `measure` on `ObjectiveContract`, `to_dict`, `from_dict`, `__str__`,
   `_validated` and `OBJECTIVE_SCHEMA`.
2. `_derive_aggregation` — the old slot kept working, select-first.
3. `_decimals`, `_grain`, `_GRAIN_EVIDENCE` — the arithmetic. No model, no
   lexicon, no file read.
4. `_check_measure`, and `check(..., sources=...)`.
5. `_check_selection` ranks on `select` when there is one.
6. The `AGGREGATIONS` comment updated to say what replaced it and why.
   *The comment is the specification.*

`tests/test_a_selected_value_is_an_element_of_its_column.py` — 68 tests,
20 behaviours, every one asserted in both domains.

`tests/test_the_objective_contract.py` — two enum assertions and the `required`
pin, updated with the reason.

---

## 9. WHAT GROUP-THEN-SELECT STILL ESCAPES, RANKED

The slot makes the failure DECIDABLE. It does not make it always DECIDED, and
the gap is mostly the grain doing honest work at its own limit.

1. **A synthesised value that lands on the grain — and on an INTEGER column
   that is every sum and half the means.** `sum` over a whole-count column is
   always a whole count, so a run that totalled where the question asked for a
   value is invisible to this check, permanently, by construction. A mean of
   `8.46` and `8.48` is `8.47` and is invisible for the same reason. The rule
   fires only when NOT ONE value in the column could have come from it, and
   that is the price of §3.3. **This is the largest remaining term.**
2. **No profile, or no name in common.** `t1c` above records zero profiles —
   a run that read a document rather than a file has nothing to state a grain
   from — and a derived column the run renamed shares no name with a profiled
   one. Both are UNCHECKED and say which.
3. **No ref at all.** `t5` itself, faithfully wired: a CATEGORY answer produces
   no numeric claim, so the gate produces no `supporting_ref`, so the caller
   hands in nothing. This is D3's §1 finding unchanged and it bounds the reach
   of both arithmetic slots, not just this one. **The two carriers are the
   fix, and neither is in a file this round could open.**
4. **The implied summary.** §2.4: *"which car is fastest overall?"* extracts as
   a summary 14 times in 18 (a miss) and as raw 4 times in 18 (**the
   false-positive exposure**). An adverb is not a contract and the extractor
   is guessing, correctly more often than not, in the safe direction more
   often than not. Nothing here can improve that; a clarifying question could.
5. **Whether the cited table is the RIGHT table.** Unchanged from D3 §7.2.
   `summaries.md` sat unread in the `t5` workspace with the answer in it, and
   no slot here notices that a better source existed.
6. **A row label containing a digit.** `_FIGURE` reads one figure out of a
   label like `Kestrel_2`, so the answer looks like a figure and the label
   route is never reached. Pre-existing in the arithmetic slot, met while
   building the Gate-2 fixtures, renamed around rather than papered over. One
   line if anybody wants it: require the figure to be the whole answer.
7. **`share`, `rate`, `difference`, `trend`.** A quarter of the aggregations in
   the corpus, none a function of one column, all UNCHECKED. Unchanged.
8. **A cited table with two numeric columns.** Which one a label ranks on is
   undetermined and the label route declines. Unchanged, and still right.

**And the honest reading of a SATISFIED here:** it says the cited column *could*
hold selected values, not that it *does*. This slot refuses computed tables; it
cannot certify a selected one.

---

## 10. WHAT WAS DELIBERATELY NOT BUILT

* **No elementhood test on the ANSWER'S OWN FIGURE.** It is the obvious next
  reach and it would bypass the ref-coverage problem entirely — *"what is the
  lowest fee in May"* answered `5.1315` against a two-decimal column is
  off-grain with no cited table at all. It is not built because it needs the
  contract's SUBJECT matched to a profiled COLUMN by name, and synonym /
  abbreviation matching is the largest error term named in every ledger in
  this family and the reason nothing here may be wired to a veto. **A second
  firing route on the weakest matcher, unmeasured, on the last lap, is how a
  false positive ships.** Measure the subject-to-column match rate first.
* **No third slot for the GROUPING function.** `grouping` already exists and
  says what the breakdown is BY; nothing measured says a second one is needed.
* **No lexicon for the implied summary** (§2.4). "typically", "overall",
  "generally" are adverbs, not contracts, and a word list here is the thing
  every gate in this project has been built to avoid.
* **No metadata-table heuristic, no `_DISTINCTIVE_CHARS` change, no veto.**
  Unchanged from D3, for D3's reasons.
* **No deletion of `aggregation`.** Four readers, an enum with four members the
  new slots cannot express, and a one-line derivation that keeps all of them
  working. Deleting it would have been a bigger diff than keeping it.
