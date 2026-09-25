# BUILD_CONTRACT2.md — AGENT 2, HARNESS ARCHITECT

Charter: extend the objective contract to carry **requested action, artifact
type, chart type, fields, filters, time range, success condition**.

**This section is committed BEFORE any code. Everything below §1 is written
after, and §1 is not edited afterwards — the ordering is in `git log`, not
asserted here.**

Baseline commit: `5d4419c`.

---

## 1. GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE THE CODE

**1. Does the slot's verdict now depend on the ANSWER, or does it still depend
only on the run?**

The corpus number that started this: over the 54 recorded objective-check
records in the live store, the `grouping` slot is **SATISFIED 21 times out of
21** — a 100% pass rate, because it asks whether the RUN touched the field and
never whether the ANSWER carried one result per group. A check that cannot fail
carries no information. **15 of those same 21 answers were VIOLATED on
`output_format` in the same record.** If after this build `grouping`'s verdict
is still 21/21 whatever the answer says, the build is decoration and must be
deleted.

**2. When the question singles out ONE row, does the build stay silent?**

All 6 corpus contracts with `select` in (`min`, `max`) filed a non-empty
`grouping` AND `output_format: value_only` — *"which X has the lowest mean Y"*.
There the grouping names the INTERMEDIATE the summary was computed over, not a
breakdown the answer owes. A check that demanded two results from those six
would fire on six correct answers, and this project's own note says a check
that cries wolf on correct answers is deleted by the next person it annoys.
**Six silences are the acceptance criterion, not a nice-to-have.**

**3. Does it cost the model a single token?**

The headroom is 36. A new `ACTION_SCHEMA` property costs +644 to +1,225 and a
new `OBJECTIVE_SCHEMA` property costs a call the run makes anyway. The build
must add **no schema property, no enum member, no prompt line**: every fact it
carries must be derived from slots the model already fills. The test is an
EQUALITY at 9,244 on the alpha preamble and a byte-identical
`OBJECTIVE_SCHEMA["properties"]` key set.

---

## 2. GATE 2 — THE TWO DOMAINS

**Bobbin lace** (`lace_piece.csv`: `shuttle_id`, `lacemaker`, `bobbin_count`,
`tatting_grade`) and **oyster bed cultivation** (`oyster_bed.csv`: `rake_id`,
`cultch_grade`, `spat_count`, `dredged_on`).

Grepped `ledgers/`, `backend/tests/` and `backend/scripts/` case-insensitively
for every one of `lacemaker`, `bobbin_count`, `shuttle_id`, `tatting`,
`lace_piece`, `cultch_grade`, `spat_count`, `rake_id`, `dredged_on`,
`oyster_bed`: **0 files each, in all three trees.** The two share no word.

---

## 3. THE MEASUREMENT — THE SEVEN FACTS, SIX OF WHICH ALREADY EXIST

Charter: carry **requested action · artifact type · chart type · fields ·
filters · time range · success condition**. Measured against `5d4419c` before
a line was written, and against the live store read `mode=ro` (274 projects /
291 runs / 426 steps / 557 messages / 4,004 run_nodes / 6,014 run_edges —
unmoved after; every query below is a `select`).

| # | asked for | already carried by | where | verdict |
|---|---|---|---|---|
| 1 | requested action | `understanding.Intent.kind` over `RESPONSE_KINDS` (converse/advise/inspect/analyse/operate/clarify), plus `understanding.asks_to_create`, plus `objective.select` / `measure` / `aggregation` | `understanding.py:68`, `objective.py:214-250` | **EXISTS — REFUSED** |
| 2 | artifact type | `objective.output_format` over `OUTPUT_FORMATS`, plus `answer_type == ARTIFACT`, plus `understanding.asks_to_create` drawn from `resources.KINDS` | `objective.py:262-267`, `resources.py:44` | **EXISTS — REFUSED** |
| 3 | chart type | `visualization.KNOWN_FORMS` with `named_form()` / `resolve_form()` — deterministic, regex, zero tokens | `visualization.py:65,133,204` | **EXISTS, ONE OWNER — REFUSED** |
| 4 | fields | `ObjectiveContract.fields` — subjects + constraint fields + grouping, de-duplicated in one place so three consumers cannot compute it three ways | `objective.py:365` | **EXISTS — REFUSED** |
| 5 | filters | `Constraint(kind=FILTER)` and the `.filters` view | `objective.py:353` | **EXISTS — REFUSED** |
| 6 | time range | `Constraint(kind=TIMEFRAME)` and the `.timeframe` view | `objective.py:361` | **EXISTS — REFUSED** |
| 7 | success condition | For OPTIMISATION asks only: `formalize` to `baselines.Goal(sense, metric, target)`. For every other ask: **nothing.** | `formalize.py` | **PARTLY BUILT — see §5** |

**And they are not theoretical slots.** Across the 54 recorded
objective-check records: `filter` 38, `timeframe` 14, `exclusion` 1,
`grouping` non-empty 21, `unit` non-empty 6, `outputFormat` in
{value_only 18, prose 15, table 13, list 8}. Every fact in rows 4 to 6 is
being filled by the live extractor today.

### Why each refusal, and not "add it anyway"

**Row 3, chart type, is the one that would have been most expensive.**
`visualization.py` holds `KNOWN_FORMS = {grouped-bar, line, scatter, heatmap,
geo-map, histogram}`, an `ALIASES` map, `DEFAULT_FORM`, `named_form(text)`,
`hinted_form(text)`, `unsupported_form(text)` and `resolve_form(current,
prior)` returning a form AND a provenance with three states. It is read by
`api/projects.py:2049,2159,2211` and `engines/artifacts.py:400`, on the CHAT
route. A `chart_type` slot on `ObjectiveContract` would be a second spelling
on a route that draws no charts, with no reader — this codebase's dominant
defect class in its purest form: *a fact written in two places; one is the
truth, the other is what the system acts on.*

**Rows 1 and 2** belong to `understanding`. Wiring either into the contract
needs `agent_loop.py`, and the only honest reader is there too.

### `formalize.py`: 639 lines, ZERO production callers — and that is correct

Grepped every `.py` in the repo for `engines.formalize` / `import formalize`:
the only non-test hits are its own `__main__` door and a comment in a
benchmark fixture. `tests/test_reachability.py:291` records that CLI door as a
DECISION, not an oversight.

Its own docstring justifies that with a number — *"across the store's whole
distinct-objective history (n=24), zero are optimisation asks"* — and Standing
Order 1 says a docstring is a claim to be tested. **Re-measured today at n=87
distinct objectives: still 0.** A tool branch would cost the preamble on every
turn of every run to serve traffic measured at nought, 3.6x the population
later. `formalize.py` was not touched.

---

## 4. THE DEFECT THAT WAS ACTUALLY THERE

Not a missing slot. A slot whose **verdict could not depend on the answer.**

Over the 54 recorded objective-check records (`run_nodes.attrs.objective`):

```
slot            n     satisfied  violated  unchecked
subject         85       82          3         0
answer_type     50       29          6        15
unit            50        0          6        44
output_format   50       13         23        14
aggregation     50        0          0        50
measure         41        2          0        39
filter          38       26          7         5
grouping        21       21          0         0     <-- 21 for 21
timeframe       14       11          2         1
```

**`grouping` is SATISFIED 21 times out of 21.** It asks whether the RUN
touched the grouping field; nothing asks whether the ANSWER carried one result
per group. A check that has never failed carries no information.

**In those same 21 records, 15 answers were VIOLATED on `output_format`.** The
run went to the right column and the per-group result died before the reader
saw it — the disclosure boundary — and the slot built to notice it reported
green every time. Three of the 21 answers, verbatim from the store:

* `"I could not determine the totals from the available data."`
* `"The data is insufficient to answer the question."`
* `"Here are the requested statistics:"` — a sentence announcing a table that
  is not there.

All three passed `grouping`.

**And `output_format` is the largest single source of violations in the whole
corpus: 23 of 47 (49%), at a 46% violation rate over its own 50 checks.** 11
of the 23 asked for a `table` and got prose, on questions that say *"for
each"* and *"by"* in the user's own words.

### The precedence, because two slots carried one fact

`grouping` and `output_format` both answer *how many results the answer
holds*, and they **contradicted each other in 9 of the 21 grouped contracts** —
`grouping: ['loft'], output_format: value_only` on *"which loft has the lowest
mean return_min?"*. That is not the extractor being wrong. It is one question
with an intermediate grouping and a single answer.

The separator was already filed and nothing read it. Over the 21:

* **`select` in (`min`, `max`) — 6 records. All 6** filed a non-empty grouping
  AND `output_format: value_only`. The grouping is the INTERMEDIATE.
* **`select` == `none` — 15 records.** 12 `table`, 2 `prose`, 1 `value_only`.
  The grouping IS the answer's shape.

So the precedence, stated once on `ObjectiveContract.select` and read by every
reader in the module:

> `grouping` commits the ANSWER to one result per group only when the question
> singles out no row. When `select` is `min` or `max` the grouping is the
> intermediate a summary was computed over, and the answer owes one result.
> `UNRECORDED` is neither, and is reported as unrecorded rather than guessed.

---

## 5. WHAT WAS BUILT — commit `a572b49`

**`objective._check_breakdown`**, appended to `check()`'s return. The success
condition for the `fields` the contract already carries, derived from the
`requested action` the contract already carries, checked against the answer.

**No new slot. No `OBJECTIVE_SCHEMA` property. No enum member. No prompt line.
No token.** This is the `read_step` shape the brief names: not a new tool, but
an existing return carrying a new kind of row. Every consumer of
`objective.check()` already iterates rows and renders by status, so the verdict
reaches `result.objective["checks"]` and `["violations"]`, the relevance gate,
the certification badge, `api/runs.py`, the durable `run_nodes` record and the
frontend panel **with no wiring in any file this seat does not own.**

`ObjectiveContract.__str__` reads the same precedence: `per X` when the
grouping is the answer's shape, `summarised per X` when it is the
intermediate. One spelling, two readers.

### The reader that behaves differently

`objective.check()` at `agent_loop.py:7021`, whose return becomes
`result.objective` and flows to the relevance gate, the certification badge,
`run_graph`, `api/runs.py` and the frontend panel. That chain was already live
before this round; what changed is that a run which promised a breakdown and
delivered one number is now VIOLATED on it instead of SATISFIED.

### Replayed over the corpus, before it was written

`_results_in` plus the precedence, applied to the 21 recorded
(contract, answer) pairs:

```
UNCHECKED (singles out one row)   6     <- Gate 3 question 2: 6 of 6 silent
UNCHECKED (no answer text)        2
SATISFIED                        10
VIOLATED                          3
```

**Three fires, zero false alarms.** All three are the verbatim answers quoted
in §4. The old verdict on all 21 was SATISFIED.

### Why the reading is deliberately generous

`_results_in` takes the WIDEST of two readings — the tallest table `_tables`
finds, or every figure `_FIGURE` matches. A year in a sentence counts as a
figure and will silence this check on a one-result answer that mentions one.
That is a MISS. The alternative error is reporting a correct answer as wrong,
and `objective.py` already carries the note that a check which cries wolf on
correct answers is deleted by the next person it annoys. A miss is affordable;
a false alarm is not.

The bar is two, not "the number of groups", because the contract does not know
how many levels the column holds and inventing a count would fail a correct
answer about a column with one.

### Gate 3, answered

1. **Does the verdict now depend on the answer?** Yes. 21/21 becomes 10
   satisfied / 3 violated / 8 unchecked on the same records, and
   `test_the_old_grouping_check_could_not_fail_on_these` pins the two apart:
   two answers with identical `run_terms` must get different `breakdown`
   verdicts. The question predicted the build exactly.
2. **Does it stay silent where the grouping is an intermediate?** 6 of 6, both
   live and in `test_a_question_that_singles_out_one_row_owes_no_breakdown` on
   both domains. This question is the reason the build has a PRECEDENCE rather
   than a rule, and it is the one that changed the design.
3. **Does it cost a token?** No. `test_the_schema_gained_no_property` pins the
   property set, the required list and `to_dict`'s keys; the alpha preamble is
   asserted at **EQUALITY, 9,244**, never against the ceiling.

   *A note for the next seat: the first draft of that test measured
   `preamble_tokens(agent_loop._ALWAYS_REACHABLE)` and got **7,837**. The
   9,244 figure is over `tests/test_prompt_compression.alpha_reachable`, the
   affordance-built set the LOOP passes. The bare constant measures a
   different prompt from the one a run actually pays for.*

### Gate 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, and
`test_no_domain_word_reaches_the_module` greps `objective.py` for all ten
words of both invented domains at word boundaries. (`lace` is inside
`replace`; the first draft of that assertion cried wolf on `str.replace` —
this build's own failure, in miniature.)

---

## 6. WHAT IS OWED — THE VERBATIM PATCH, AND ITS STRICT XFAIL

**The contract is parsed at `agent_loop.py:5598`, before the first tool call,
and is never shown to the model that writes the answer.** It is CHECKED at
`agent_loop.py:7021`, after `answer`, `gate`, `stopped_reason`, `run_status`
and `completed` are all settled. That is why `output_format` is violated 23
times in 50: the harness computed the requirement and told nobody who could
act on it.

This cannot be built inside `objective.py` or `formalize.py`. Per the shared
brief's Ownership rule 2 the patch is written out here verbatim and shipped
with `xfail(strict=True)` tests —
`test_the_contract_reaches_the_prompt_that_writes_the_answer`, both domains —
that XPASS the day it lands. **That XPASS is a suite failure, and it is the
signal to delete the marker.**

**It costs the ALPHA PREAMBLE nothing.** This is a VOLATILE block under the
existing `CAT_OBJECTIVE` category, beside the line that already renders
`OBJECTIVE:`. `preamble_tokens(alpha_reachable)` is untouched at 9,244 and the
36-token headroom is not spent. The per-step cost is the contract sentence,
roughly 20 to 30 tokens of volatile text, inside a window budget the governor
already walks.

### Patch 1 of 2 — `app/engines/prompt_compiler.py`

Find, at line 543:

```python
@dataclass
class PromptState:
    objective: str = ""
    dataset_path: str = ""
```

Replace with:

```python
@dataclass
class PromptState:
    objective: str = ""
    dataset_path: str = ""

    #: `str(objective.ObjectiveContract)` for the contract this run filed, or
    #: "" when none was parsed. WHAT THE ANSWER HAS TO BE, told to the model
    #: that writes it -- until this existed the harness extracted the
    #: requirement before the first tool call and disclosed it only in the
    #: post-run check. `output_format` is VIOLATED 23 times in 50 across the
    #: recorded corpus, the largest single source of violations in it, and 11
    #: of those asked for a table and got prose.
    objective_contract: str = ""
```

Find, at line 647 in `_volatile_blocks`:

```python
    add(OBJECTIVE, CAT_OBJECTIVE, f"OBJECTIVE: {state.objective}", "objective")
    if state.dataset_path:
```

Replace with:

```python
    add(OBJECTIVE, CAT_OBJECTIVE, f"OBJECTIVE: {state.objective}", "objective")
    if state.objective_contract:
        add(OBJECTIVE, CAT_OBJECTIVE,
            f"THE ANSWER HAS TO BE: {state.objective_contract}", "contract")
    if state.dataset_path:
```

### Patch 2 of 2 — `app/engines/agent_loop.py`

Find, at line 11781:

```python
            prompt_compiler.PromptState(
                objective=objective,
                dataset_path=dataset_path or "",
```

Replace with:

```python
            prompt_compiler.PromptState(
                objective=objective,
                dataset_path=dataset_path or "",
                # THE CONTRACT THIS RUN ALREADY FILED, at line 5598, before the
                # first tool call. Rendered, never re-extracted: re-parsing here
                # would produce a DIFFERENT contract under the same run and void
                # the pre-registration, which is the warning
                # `ObjectiveContract.from_dict` carries word for word.
                objective_contract=(
                    str(self._objective_contract)
                    if self._objective_contract is not None
                    and getattr(self._objective_contract, "parsed", False)
                    else ""),
```

**The guard on `parsed` is load-bearing.** `ObjectiveContract.__str__` returns
`"objective NOT PARSED: ..."` for an unparsed contract, and putting that in a
prompt would tell the model the harness is broken instead of telling it
nothing.

### Still owed beyond that

* **`known_fields` is empty at parse time and nobody has measured how often.**
  `_profiled_columns()` reads `store.get_project(...)["datasetProfile"]`, and
  `parse` runs before the first tool call. `_check_coverage` already carries
  the MITIGATION (`BUILD_ALIAS`: a field name the question never said is
  demoted from evidence — 17 of 59 violations were that), so the damage is
  contained, but the RATE at which the annotation is empty in production is
  recorded nowhere. That is a measurement, not a build, and this seat did not
  take it.
* **`aggregation` is UNCHECKED 50 times out of 50** in the corpus and
  `measure` 39 of 41. The `cited=` / `sources=` wiring that feeds them landed
  recently enough that the corpus may simply predate it; whether it does is a
  dated measurement nobody has taken.

---

## 7. THE RED BASELINE

Derived here, not accepted from anyone. `git worktree add --detach` at
**`5d4419c`** (HEAD when this seat started; the `6ae0b53` in the round brief
had already been overtaken by another seat), its own `LABRYNN_STATE_DIR` and
`WORKSPACE_ROOT` under the scratchpad, the main tree's
`backend/.venv/Scripts/python.exe` as the interpreter. No `git stash`, no
`checkout --`, no `restore`, and no junction, symlink or hardlink near
`backend/.venv` at any point.

A detached worktree has no `frontend/node_modules`, so every test that shells
out to node SKIPS there. **The count below is "N of the tests a worktree can
see", not of the main tree.**

### The scope, and why it is scoped

**The host disk ran out of space mid-round** (0.39 GB free on C:, four
worktrees from four seats plus their state dirs). A full-suite run at
`5d4419c` was started, ran for fifty minutes and was killed: the runs that did
get far enough came back with `OSError: [Errno 28] No space left on device`
and `sqlite3.OperationalError: disk I/O error` on tests that have nothing to
do with this change. **A red list taken under disk exhaustion is noise, so I
did not report one.** The `base` worktree was removed to give the space back.

What is reported instead is a MATCHED PAIR over the 12 test files that can
possibly be affected by this change — everything importing `app.engines.
objective`, everything asserting on `result.objective`, Gate 1, and
`formalize`'s own suite — run in ONE worktree, same interpreter, same state
dir, same process conditions, with only `app/engines/objective.py` and the new
test file swapped between them (`git checkout <sha> --` inside the detached
worktree, never in the main tree).

```
BEFORE  (objective.py at 5d4419c, new test file absent)
        383 passed, 5 skipped, 0 failed          82.01s

AFTER   (objective.py at a572b49, new test file present)
        411 passed, 5 skipped, 2 xfailed, 1 failed   89.78s
```

**Reds before: none.** **Reds after, by name: one.**

* `tests/test_the_objective_reaches_a_reader.py::test_the_contract_carries_the_question_that_was_already_served[lighthouse]`
  — `sqlite3.OperationalError: disk I/O error` raised from
  `store.get_project` at `app/store.py:630`, through `api/runs.py:287`. It is
  the full disk, and it is **NOT** this change: the same test, both
  parametrisations, passes in the main tree at this commit (`2 passed in
  13.70s`). Its sibling failure earlier in the round was
  `test_two_producers_one_sentence.py::test_a_multibyte_file_over_the_budget_is_still_refused[kelp_beds.csv-_kelp_rows]`
  with `OSError: [Errno 28] No space left on device`, in a tree with no change
  of mine in it at all.

The arithmetic ties out exactly: 383 before + 29 new passes = 412, less the
one disk failure = 411, plus the 2 strict xfails from §6. **No pre-existing
test changed its verdict.**

### What was NOT measured, and should be by whoever has the disk

A full-suite red baseline at `5d4419c` and at `a572b49`. The 12-file scope
above covers every module that reads `objective`, but "no test outside that
scope reads `check()`'s row list positionally" is an argument, not a
measurement, and this build adds a row to that list.

