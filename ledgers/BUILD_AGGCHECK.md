# BUILD_AGGCHECK — BUILDER-D3: arithmetic over the cited observation

> The brief: BUILDER-A1 measured that checking `contract.aggregation` against the
> RUN'S OPERATIONS fails structurally (10 firings, 0 true, over 93 pairs), and
> named where a decidable version lives — **arithmetic over the CITED
> OBSERVATION**. This round built that, measured it on real runs, and found the
> frontier is one level further up than either of us thought.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written into this file and committed before `objective.py` was opened to
edit. The builder is also the reviewer, so the order is the point.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence carries no benchmark noun.** A studio manager asks *"which
prop gave us the shortest reverb on the night takes?"*. The run reads the session
log, groups by prop, **averages** the reverb per prop, picks the lowest row and
answers with a prop name. The figure behind it is real, it was measured, it cites
the step that produced it. It is the prop with the lowest MEAN reverb; the
manager asked which prop produced the single shortest reverb, and those are
different props whenever one prop is erratic. The answer is grounded, cited,
certified and wrong, and the wrongness is arithmetic — so a harness that can do
arithmetic ought to be able to see it.

That is a workflow, not a benchmark: *lowest, highest, shortest, cheapest* is in
most questions a working analyst asks, and the first time one is checked by hand
the bug gets filed.

### 2. What does this still REFUSE?

This is a relaxation — a slot moving from "UNCHECKED, always" to "sometimes
checkable" — so it must name what it still declines.

* **It refuses to read the answer's prose.** `8666.42` does not say whether it is
  a minimum or a total. The check compares NUMBERS, never words.
* **It refuses to go near the source data.** It computes only over observation
  text it is HANDED. `objective.py` reads nothing, on purpose, and this round
  does not change that.
* **It refuses to fire on an unresolvable citation.** No cited observation, no
  parseable table, no numeric column, no single figure in the answer, or an
  aggregation that is not a function of one column (`share`, `rate`,
  `difference`, `trend`) — every one of those is **UNCHECKED**, and both of A1's
  two UNCHECKED kinds survive intact.
* **It refuses to fire on a rounding gap.** `8666.42` against a recorded
  `8666.4183` is the SAME figure stated to fewer digits; the tolerance is keyed
  to the answer's own printed precision, not to a constant.
* **It refuses to guess the target column.** If the contracted aggregation of ANY
  numeric column in the cited table reproduces the answer, the slot is
  SATISFIED. Firing requires that NO column's contracted aggregation reproduces
  it and some OTHER aggregation of one column does.
* **It refuses to BLOCK.** `check()` returns findings. A new status is a finding,
  never a veto, and that is re-executed below rather than quoted.

### 3. Would this exist if the model were better?

**Yes.** The comparison is between a typed contract filed before any tool ran and
a table the harness recorded. Neither is prose, so neither can be asserted past,
and the arithmetic is the same arithmetic whatever model ran. A better model
picks the right column more often; it cannot check its own pick, because the
check is *is the number you reported the function of that column you committed
to before you looked* — and only a harness that wrote both down can ask it.

---

## 1. IS `supporting_ref` ENOUGH? MEASURED: NO, AND NOT CLOSE

The brief's lead was that the gate already produces `supporting_ref` on every
grounded numeric claim, so a (value, observation) pair may already exist without
`finish_with_claims`. **It does not.** Counted over every run in the store that
carries both a recorded gate and an evidence ledger — 212 runs, working tree:

```
grounded numeric verdicts                                   4,992
  carrying a NON-EMPTY supporting_ref                         132   2.6%
runs with at least one grounded numeric claim                 156
  with at least one resolvable ref on such a claim             11   7.1%
the newest 60 runs (2026-09-16 -> 2026-09-20)
  with a grounded numeric claim                                38
  with a resolvable ref on one                                 11  28.9%
```

So the field is real and recent — nothing older than five days has one at all —
and it is still **null on 71% of grounded numeric claims on the newest runs**.
A check keyed to it alone would be checking three runs in ten of the population
it is meant to serve, on the runs that happen to be newest.

And the field case is worse than the average, for a structural reason: **the
answer is a CATEGORY.** `field_t5_run.json` files `claims_checked: 0`,
`vacuous: true`, `bindings: null`. A one-letter answer carries no numeric claim,
so the gate produces no verdict, so there is no `supporting_ref` to resolve.
**The very answer shape the frontier is about is the shape that carries no ref.**

**The conclusion built on:** the check takes the observation TEXT, the caller
resolves the ref, and the caller is told to use BOTH carriers — a declared
binding first, the gate's `supporting_ref` second — and **no third**. The
verbatim wiring is in §6. With neither, the slot is UNCHECKED and says the
observation was missing; it never guesses a table, because a table the answer
does not rest on is exactly how a check starts reporting correct answers wrong.

---

## 2. THE CHECK: WHAT IT COMPUTES, AND WHAT IT DOES WHEN IT CANNOT

`app/engines/objective.py`. `check()` gains one keyword-only argument,
`cited: Iterable[str]` — the text of the observations the answer rests on. It
defaults to `()`, and with the default **every status this module produced
before is byte-identical** (§5).

**The arithmetic.** `_tables()` reads a column-per-name table out of observation
text — three written shapes normalised to one: a tool's `name[n]{a,b}:` block, a
markdown pipe table, and a bare comma-separated block whose first line is its
header. For every column whose cells ALL parse as finite floats, `_aggregates()`
computes `min`, `max`, `sum`, `mean`, `median`, `count`. `share`, `rate`,
`difference` and `trend` are absent because none of them is a function of one
column — each needs a denominator, a second column or an order the table does
not carry — and asking for one is UNCHECKED rather than something adjacent.

**Two routes, because an answer is a figure or a name.**

* **The figure route.** The answer states exactly one distinct number. If the
  contracted aggregation of ANY column reproduces it → SATISFIED. If none does
  and some OTHER aggregation of one column does → **VIOLATED**, naming both:
  *"the answer reports 700, which is the sum of 'reverb_ms'; the question asked
  for the min, which is 60."* Otherwise UNCHECKED.
* **The label route**, for `min`/`max` only — the two aggregations whose result
  is an ELEMENT of the column, so the only two a name can be checked against. If
  the cited table has exactly one numeric column and exactly one other column
  carrying the answered label, the answer must name the extreme row.

**The tolerance is the answer's own printed precision**, not a constant: an
answer that writes `8666.42` against a recorded `8666.4183` has stated the same
figure to fewer digits, and a fixed epsilon would fire on every correctly
rounded answer in the corpus. This is the same reading the gate's own grounding
judgement takes, in the same words.

**WHEN THE COLUMN CANNOT BE FOUND — every one of these is UNCHECKED, second
kind, and each says WHICH thing was missing, because they are different fixes:**

| situation | what the row says |
|---|---|
| no cited observation supplied | "no cited observation was supplied, so there is no column to take it over" |
| observation carries no readable numeric table | "the cited observation carries no readable table with a numeric column" |
| the answer states several distinct figures | falls to the label route, then "does not carry this label in exactly one ranked table" |
| the figure is no aggregation of any column | "the answer's figure is no aggregation of any column in the cited observation, so this compares nothing" |
| `share` / `rate` / `difference` / `trend` | "not a function of one column -- it needs a denominator, a second column or an order the table does not carry" |
| a label over a table with TWO numeric columns | "does not carry this label in exactly one ranked table" |

That last row is the deliberate one. A precomputed summary with a total column,
an average column and a minimum column is the commonest real table there is, and
**which column a label ranks on is undetermined**. Guessing is how a check
starts refusing correct answers, so it declines. It costs a miss.

---

## 3. THE THREE REAL CASES — AND THE ONE THAT CANNOT BE CAUGHT, PROVED

Run at the working tree against the recorded artifacts and their workspaces.
`faithful` is what the wiring in §6 would hand in; `ceiling` is every
observation the run recorded, the most generous input there is.

```
t1c   faithful/ceiling  agg=none  UNCHECKED  the question fixed no aggregation
t3    faithful/ceiling  agg=none  UNCHECKED  the question fixed no aggregation
t5    faithful          agg=min   UNCHECKED  no cited observation was supplied
t5    ceiling           agg=min   SATISFIED  the answer names 'E', which is the
                                             min row of the cited observation
```

**2 and 3 are silent, and silent by construction rather than by luck**: both
contract to `aggregation: none`, so no arithmetic is attempted at all. `t1a`,
`t1b`, `t4` and `t4d1` are the same. **1 does not fire, and this section is the
proof that nothing in this repository could make it fire without refusing
correct work.**

### WHY t5 IS SATISFIED, AND WHY THAT IS THE ARITHMETIC BEING RIGHT

The run's cited observation is the table it built:

```
result[5]{aci,fee}:  A,9.0275  B,6.545  C,26.0301666667  D,6.0991666667  E,5.1315
```

**`E` IS the minimum row of that table.** The contract asked for a minimum, the
answer names the minimum, and arithmetic over the cited observation says so
correctly. The run's error is one level up: `fee` in that table is a **mean per
group**, and the question asked about the fee itself. The table that would
falsify `E` — a minimum per group — is in `summaries.md`, which the run never
read, and in `data/fees.csv`, which this module does not open. **The information
that makes `E` wrong is not in the run's record at any resolution.**

`dabstep_2697` — the artifact that opened this whole wave — is the identical
shape, and it is worth recording because three ledgers called it an aggregation
mismatch. Its cited observation is `rows[6]{aci,total_fee}` sorted descending,
and `F,8666.4183` is its **minimum**. Read against a `min` contract the check
says SATISFIED; the answer really is the minimum of the column it cites. The
column is a per-group TOTAL where the question asked about a per-transaction
delta. **Same failure, one level up, twice.**

### THE TWIN, AND WHY NO FUNCTION OF (CONTRACT, RECORD) SEPARATES THEM

Take the t5 question and add one word — *"which ACI option has the lowest
**average** fee in May?"*. For that question, **the t5 run is correct**: group by
option, mean the fee, select the lowest, answer `E`. Same steps, same
observations, same answer. So the only thing that can separate the wrong run
from the right one is the contract. Extracted three times each against the live
provider, `openai/gpt-oss-120b`, `is_mock: False`:

```
as asked ("lowest fee")          agg=min   min   min
the twin ("lowest average fee")  agg=none  none  min      <- one in three
```

**On one extraction in three the two questions produce the SAME contract**, and
the field run's own record is the correct record for one of them. Measured wider
— 10 paired questions across two unrelated domains (§8) — **6 of 10 pairs
contracted identically with and without the qualifier**, and the 4 that differed
only dropped to `none`. Nothing dropped to `mean`.

**So `aggregation: min` on a CATEGORY answer means "a superlative was asked". It
does not and cannot mean "the minimum of the raw column".** A rule that read it
the second way would fire on the twin, which is the correct answer to a real
question, and A1 already measured that exact population at 10 in 93. This is the
same 10.

### THE CONTRAST, MEASURED: WHERE THE SLOT *IS* TRUSTWORTHY

The same probe with the answer as a FIGURE rather than a label — 8 triples of
*"what is the lowest / total / average X"*, same two domains:

```
all three phrasings contract to THREE DISTINCT aggregations   8 of 8
  'total ...' -> sum                                          8 of 8
  'average ...' -> mean                                       8 of 8
  superlative direction (min vs max) correct                  9 of 9
```

**On a number answer the slot names the aggregation of the answer's own value,
and there the arithmetic settles it outright.** That is the half of the space
this check owns; the label half it verifies only as far as the contract can
speak — the answer must name the extreme ROW of the table it cites.

### WHAT WOULD ACTUALLY CATCH t5, NAMED SO THE NEXT ROUND DOES NOT RE-DERIVE IT

A second slot: **the per-group MEASURE, distinct from the selection criterion**
— "lowest fee" is `select=min, measure=none`, "lowest average fee" is
`select=min, measure=mean`. With `measure=none` recorded, the check becomes
decidable again: a minimum is an ELEMENT of its column, so an answer resting on
a value the source column cannot contain is a synthesised figure where a
selected one was asked for. This is A1 §7 item 2 (*"the selection criterion has
no slot"*) arriving from the other direction, and it is now the top item.

**It is not built this round, deliberately.** It is a new slot, the rule that
outranks the three gates says frequency is measured before capability, and the
frequency that matters is not "how often does a question ask for a superlative"
(often) but **"how often does the extractor fill a two-slot form correctly"** —
which, given that it fills the one-slot form inconsistently on exactly these
questions, is the number somebody has to hold first.

---

## 4. THE FALSE-POSITIVE RATE, OVER EVERY REAL RUN IN THE STORE

Corpus: every project in the store carrying an evidence ledger, a findings
record and a user-intent record — **212 (contract, answer, observations)
triples over 151 distinct questions**, larger than and a superset in kind of
A1's 93. Contracts extracted by `app/engines/objective.parse` against the live
provider (`openrouter`, `openai/gpt-oss-120b`, `is_mock: False`, confirmed after
a real call), one per distinct question, 151/151 parsed. Working tree.

```
pairs with a contract                                  212
  contract carries an aggregation                       82   39%
  of those, one that is a function of ONE column        61
runs whose answer cites a resolvable ref                 11    5%

FAITHFUL  (only the observations the ANSWER cites)
  satisfied   0      violated   0      unchecked  212
  FALSE POSITIVES  0 / 212

CEILING   (every observation the run recorded, handed in)
  satisfied   4      violated   1      unchecked  207
  FALSE POSITIVES  1 / 212   = 1 of 1 firings
```

**The faithful number is zero because the check is inert today**, and that is
the honest reading: only 11 runs carry a resolvable ref, none of those 11 has
both an aggregation and a readable table, so the wiring hands it nothing. The
check starts producing verdicts when `finish_with_claims` is switched on or when
`supporting_ref` coverage rises above its current 29% of recent grounded
numeric claims. **It cannot produce a false positive before then, either.**

**The ceiling's one firing is false, and its cause is worth the ink.** On a run
answering *"how many total transactions are there in the dataset?"* with
`138236` — which is the confirmed gold, `confirmed_by: 8` — the check matched
`138236` against the `max` of a column called `distinctCount`. That column is
not data; it is a **profile's metadata table**, one row per column of the file,
and it was in the bag only because the ceiling hands in everything. **The
answer's own table was never consulted.** That is the entire argument for the
no-fallback rule in §6, measured rather than asserted: hand this check a table
the answer does not rest on and it will eventually find a coincidence.

The four SATISFIED at the ceiling are all real: two runs naming the maximum row
of the table they cite, one counting rows, and `field-t5`.

---

## 5. PROOF NOTHING BLOCKS, AND THAT BOTH UNCHECKED KINDS SURVIVE

Three proofs, executed this round rather than quoted.

**a. Double-judge over the real corpus.** `objective.py` at `2922f51` (HEAD
when the comparison ran; `git diff 2922f51 29f835e -- app/engines/objective.py`
is empty, so it is also today's HEAD for this file),
extracted with `git show` into a detached file and loaded by
`importlib.spec_from_file_location` into the same process, judged beside the
working tree on the same 212 pairs, **with the default call — no `cited`**,
which is exactly what a caller that has not been rewired does:

```
pairs judged by both                        212
paired slot judgements                    1,352
differences in  slot                          0
differences in  status                        0
differences in  violations()                  0
differences in  detail                       82   <- every one an aggregation row
slots whose DETAIL moved             ['aggregation']
```

82 is the number of pairs whose contract carries an aggregation, so the moved
details are exactly the second-kind UNCHECKED sentence, which now says what was
missing instead of why the route was abandoned. **No status anywhere changed and
`violations()` is byte-identical on all 212.**

**b. The filed tuple, unchanged.** `tests/test_the_objective_reaches_a_reader.py`
— including `test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`,
which drives the same scripted run twice and compares answer · stopped_reason ·
stopped_detail · run_status · completed · gate · evidence_count · step count —
passes unchanged, together with `test_reachability`, `test_agent_loop_wiring`
and `test_finish_gate`: **128 passed**.

**c. In the new suite, exhaustively.** `test_no_aggregation_in_the_enum_can_raise`
drives all 11 members of `AGGREGATIONS` x 5 answer shapes x 4 cited shapes in
both domains and asserts every result is a member of `STATUSES`;
`test_citing_an_observation_changes_only_the_aggregation_row` asserts that
adding `cited` leaves every OTHER slot's `SlotCheck` byte-identical, so the new
argument cannot steer a shape or coverage verdict;
`test_a_violated_aggregation_is_a_finding_and_not_a_refusal` asserts the
violated row is returned as a finding and that the contract still round-trips
through `to_dict`/`from_dict` unchanged — a finding writes nothing back.

Structurally: `OBJECTIVE_SCHEMA` is untouched, `SYSTEM` is untouched,
`AGGREGATIONS` is untouched, `_DISTINCTIVE_CHARS` is **4 -> 4** (A1 measured
0.9% recovery; it was not reopened). No property reaches the loop's per-turn
wire schema, so **the preamble delta is 0** for the same reason it was 0 when
the module landed.

### BOTH UNCHECKED KINDS, STILL DISTINGUISHABLE

A1 split UNCHECKED into two because a rate needs a denominator, and folding them
would halve every rate computed off the slot. Both survive and the second is now
finer-grained rather than coarser:

```
kind 1  "the question fixed no aggregation, so there is nothing to check"
kind 2  "recorded as 'min' and NOT checked: <what was missing>"
          . no cited observation was supplied
          . the cited observation carries no readable table with a numeric column
          . <agg> is not a function of one column
          . the answer's figure is no aggregation of any column
          . does not carry this label in exactly one ranked table
```

`test_no_aggregation_asked_for_is_the_first_kind_of_unchecked` and
`test_an_unverifiable_aggregation_is_the_second_kind_of_unchecked` assert the
separation in both domains, and the second asserts the first kind's sentence is
ABSENT — so a future edit cannot collapse them by accident. A1's own suite,
`test_the_aggregation_slot_stays_unchecked.py`, **passes unchanged (14 tests)**:
every one of its cases calls `check` without a cited observation, which is still
UNCHECKED, always, and still never reaches `violations()`. Its docstring gained
one paragraph saying so, because the comment is the specification and its title
would otherwise read as absolute.

---

## 6. THE WIRING, VERBATIM, FOR WHOEVER OWNS `agent_loop.py`

`objective.py` reads nothing and this round did not change that: the CALLER
resolves the ref and hands over text. Two edits, both in
`AgentLoop.record_result`'s one return, beside the existing `objective` block.

**Edit 1** — at the existing `_objective.check(...)` call (around line 6618),
add one argument:

```python
            checks = _objective.check(
                self._objective_contract or _objective.unparsed(objective),
                result.answer or "",
                run_terms=self._run_terms(result.steps),
                cited=self._cited_observations(result.gate),
            )
```

**Edit 2** — a new method beside `_run_terms`:

```python
    def _cited_observations(self, gate: Optional[dict[str, Any]]) -> list[str]:
        """The observation TEXT behind every ref the ANSWER points at.

        For `objective.check`'s arithmetic half: it computes min/max/sum/mean
        over the table the answer rests on, so the only question this method
        answers is WHICH observation that is.

        TWO CARRIERS, IN PRIORITY ORDER, AND NO THIRD. A declared binding
        (`finish_with_claims`) names the ref the model says a figure answers;
        the gate's `supporting_ref` names the observation the harness matched a
        grounded numeric claim against. Both are refs the answer points at.

        THERE IS DELIBERATELY NO "just use the last observation" FALLBACK, and
        that is measured, not cautious. Handed every observation a run recorded
        instead of the cited one, the check fired once over 212 real runs and
        the firing was FALSE: it matched a correct answer against the `max` of
        a column called `distinctCount` inside a dataset PROFILE -- metadata,
        one row per column of the file, which the answer never rested on. No
        ref, no arithmetic: `objective.check` then reports UNCHECKED and says
        the observation was missing, which is the honest status and cannot cry
        wolf.

        COVERAGE TODAY, so nobody reads a zero as a bug: `supporting_ref` is
        non-empty on 132 of 4,992 grounded numeric verdicts in the store (29%
        of the newest runs, 0% of anything older than five days), and a
        CATEGORY answer produces no numeric claim at all, so it produces no
        ref. This returns an empty list on most runs and that is correct.
        """
        refs: list[str] = []
        for raw in self._cites:
            ref = str((raw or {}).get("ref") or "").strip()
            if ref and ref not in refs:
                refs.append(ref)
        for verdict in ((gate or {}).get("verdicts") or []):
            ref = str((verdict or {}).get("supporting_ref") or "").strip()
            if ref and ref not in refs:
                refs.append(ref)
        out: list[str] = []
        for ref in refs:
            try:
                evidence = self.ledger.by_ref(ref)
            except Exception:  # pragma: no cover - never worth the run
                logger.debug("could not resolve %r for the objective check", ref,
                             exc_info=True)
                continue
            content = str(getattr(evidence, "content", "") or "")
            if content:
                out.append(content)
        return out
```

`result.gate` is already a dict at that point, `self._cites` already holds the
declared bindings `_declared_bindings` reads, and `self.ledger.by_ref` is the
existing `EvidenceLedger` edge. **Nothing new is computed and nothing new is
stored.** With the argument omitted the slot behaves exactly as it does at HEAD,
proved in §5a, so the wiring can land whenever `agent_loop.py` is free.

---

## 7. WHAT THIS STILL CANNOT CATCH, RANKED

1. **The group-then-select failure — the one the field reproduced.** The run
   aggregates each group with the wrong function and then correctly selects the
   extreme of what it built. Arithmetic over the cited observation says
   SATISFIED, correctly. Needs the `measure` slot (§3), and that needs a
   frequency measurement first.
2. **Whether the cited TABLE is the right table.** The check verifies the
   answer against the column it cites; it cannot ask whether the run should
   have cited a different one. `summaries.md` sat unread in the t5 workspace
   with the answer in it, and no slot here notices.
3. **A derived quantity.** A ratio, a delta or a per-unit figure is not an
   aggregation of any single column in the cited table, so it is UNCHECKED.
   That is the honest status and also a real blind spot: `share`, `rate`,
   `difference` and `trend` are 21 of the 82 aggregations in the corpus, a
   quarter of the traffic this slot carries, and none of them is decidable from
   one column.
4. **Anything with no ref.** 95% of runs in the store, today. The check's reach
   is bounded by `finish_with_claims` and by `supporting_ref` coverage, and
   nothing in this module can widen it.
5. **Synonyms and abbreviations** — still the largest term, still the coverage
   half over-reporting, still the reason nothing here may be wired to a veto.
   Unchanged from A1 §7.3.
6. **`agent_loop._run_terms` discards structured arguments** — A1's item 4, one
   line, 14 false violations across 109 + 58 checks. Still open, still in a file
   this round could not open.

---

## 8. THE GATES

**Gate 1 — the vocabulary scan.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py`
— **7 passed.** Nothing added to `objective.py` names a dataset, a task, a
column or an expected answer. The two recorded artifacts discussed above are
referred to in the comment by their SHAPE ("a run groups rows, aggregates each
group with the wrong function, then correctly selects the extreme of what it
built"), never by their ids or their columns.

**Gate 2 — two domains sharing no vocabulary**, neither in the thirty-one
excluded pairs:

* **a paragliding flight log** — `wing`, `sink_rate`, `launch_site`, `airtime`,
  rows named Kestrel / Marlin / Osprey / Petrel
* **a foley studio session log** — `prop`, `reverb_ms`, `booth`, `take`, rows
  named Gravel_tray / Door_slab / Chain_coil / Sand_box

No shared noun, no shared column name, no shared row label. **All 17 behaviours
run in both, 68 tests, green.** The two domains carry different magnitudes and
different decimal shapes on purpose (1.10–2.55 against 60–340), so a check that
had absorbed a scale from the first would fail the second. The same two domains
carried the two live extraction probes in §3.

**Gate 3** — §0, written and committed before `objective.py` was opened.

### TEST STATE

Per-suite, in the working tree, at the commit this ledger describes:

```
tests/test_the_aggregation_is_arithmetic_over_the_cited_observation.py   68 passed  (new)
tests/test_the_aggregation_slot_stays_unchecked.py                       14 passed  (A1's, unchanged)
tests/test_the_objective_contract.py                                     36 passed
tests/test_no_benchmark_vocabulary_reaches_the_model.py                   7 passed
tests/test_a_declared_binding_is_not_a_verified_one.py                   28 passed
test_the_objective_reaches_a_reader + test_reachability +
  test_agent_loop_wiring + test_finish_gate                             128 passed
```

The known pre-existing reds reproduce exactly and none is this round's:
`test_prompt_compression::test_every_schema_property_survives_compression`
(`OBJECTIVE_SCHEMA` is untouched, verified by diff) and
`test_source_nodes::test_a_redirect_is_refused_because_the_request_carries_a_key`
(a network redirect) — **2 failed, 57 passed** across those two files, the same
two named in the brief.

**No whole-repo count is claimed**: the shared tree holds three other builders'
edits (`agent_loop.py`, `antihallucination.py`, `retriever.py` are all modified
and none of them is mine) and a repo-wide number would be measuring them.

### WHAT SHIPPED

`app/engines/objective.py`
1. `check(..., cited=...)` — one keyword-only argument, defaulting to `()`, with
   which every status is byte-identical to HEAD over 212 real pairs.
2. `_tables`, `_aggregates`, `_states`, `_as_float`, `_COLUMN_FUNCTIONS` — the
   arithmetic. No model, no lexicon, no file read.
3. `_check_aggregation` rewritten around it, plus `_check_selection` for the
   label route; both UNCHECKED kinds preserved and the second one made specific.
4. The `AGGREGATIONS` comment updated with what is now decidable, what is not,
   and the two live measurements that draw the line between them. *The comment
   is the specification.*

`tests/test_the_aggregation_is_arithmetic_over_the_cited_observation.py` — 68
tests, 17 behaviours, each asserted in both domains.

`tests/test_the_aggregation_slot_stays_unchecked.py` — one docstring paragraph,
saying which invariant it still holds now that the slot is sometimes checked.

### WHAT WAS DELIBERATELY NOT BUILT

* **No `measure` slot.** §3. It is the right next thing and it is a new slot;
  frequency before capability.
* **No "use the last observation" fallback.** One false positive in 212 at the
  ceiling, and it is the whole FP population.
* **No metadata-table heuristic** to kill that one FP. The wiring never hands in
  a profile, so the guard would protect a caller that does not exist.
* **No lowering of `_DISTINCTIVE_CHARS`.** 0.9%, measured by A1, not reopened.
* **No veto.** The relevance gate still gets findings.
