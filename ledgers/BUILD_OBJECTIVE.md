# BUILD_OBJECTIVE — the Typed Objective Contract

Wave 4 item 1. BUILDER-X1. Measured against HEAD `1175773`; another builder advanced main to `954473f`
mid-round, so every number below names the commit its control ran on.
`app/engines/objective.py` new.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

Written into this file before `objective.py` existed; the commit that adds the
module adds the rest of this ledger.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence contains no benchmark noun.** A logistics analyst asks
*"what did we spend on expedited shipping for the Nordic depots last March?"*
Labrynn measures a figure, records it, cites the step that produced it, and the
gate certifies it — and the figure is total shipping spend for the year across
every depot. Every word of that certification is true. The number is real, it is
measured, it is traceable, and **it is a different quantity from the one asked
for**, and the user cannot tell, because a plausible number with a citation looks
exactly like a correct one.

The workflow is not exotic: it is **any question carrying a filter, a timeframe
or a grouping**, which is most questions a working analyst asks. The bug is filed
the first time the user checks one answer by hand.

### 2. What does this still REFUSE?

This is a new capability, so the question is what it refuses to CLAIM.

* **It refuses to call a slot checked that it did not check.** `UNCHECKED` is a
  first-class status, never folded into `satisfied`. A contract whose nine names
  all came back green because six of them were unexaminable is exactly the
  decoration this item was warned against.
* **It refuses to guess without a provider.** `parse()` with no model returns
  `parsed=False`, `answer_type="account"` and empty slots. There is no regex
  path. `understanding.py` already paid for that lesson ("a router that is wrong
  is not more useful than an honest 'no model configured'") and a regex over the
  question is named in the brief as the thing that fails.
* **It refuses an internally inconsistent extraction.** `relationship` with
  fewer than two subjects, `agreement` with none, `choices` that are not
  distinct — each is DEMOTED to `account` with the reason recorded in `notes`,
  so a malformed contract cannot start refusing correct answers. The harness
  checks the model's form; it does not take it on trust.
* **It refuses to judge the metric.** `aggregation` is recorded and never
  checked here. Deciding that `8666.42` is a total where a difference was asked
  for is the drift detector's job (item 18) and it needs this slot to exist
  before it can do it.
* **It refuses to BLOCK.** `check()` returns findings. Nothing here vetoes a
  finish. Nine slots wired to a veto would be nine new ways to kill a correct
  run, and the certification path is item 2's, under item 2's double-judge
  discipline.

### 3. Would this exist if the model were better?

**Yes — this is harness, and the test is auditability, not competence.** A
better model would fill the contract more accurately; it would not make the
contract unnecessary, because the value is that the requirements of the question
are written down in a typed form **before any evidence exists**, so the answer
can be compared to them afterwards by code. That is the same argument
`planner.py` makes for filing a plan: *"stating 'I will test tickets against
churn' before looking is a prediction; the same sentence written afterwards is a
story, and only the harness can tell them apart."* A perfect model still cannot
be audited by a user who was not watching.

---

## 1. CENSUS — WHAT ALREADY EXISTED, BEFORE WRITING ANYTHING

Five of the last eight builders found their brief already satisfied somewhere.
This one was not, and the census says precisely where the near-misses are so
nobody re-finds them.

| candidate | what it holds | why it is not this |
|---|---|---|
| `planner.Plan` | `objective` and `success_criteria`, both free PROSE | A plan is HOW the run will proceed. Its objective is a restatement — a second copy of the question, which is what `check()` cannot use. `success_criteria` is one string a human reads. |
| `analysis_spec.AnalysisSpec` | `Variable(role, column)` — IV/DV/control/moderator, `transform_code`, `model_code` | **Retrospective by construction.** Its own docstring: *"NOTHING HERE DECIDES ANYTHING. Every field is read off a step the run took."* It states what the run DID, from the arguments of the `test_hypothesis` it finished on. It cannot exist before tools run, which is the whole requirement. |
| `understanding.UNDERSTANDING_SCHEMA` | `intents[].kind` + `ask`, `needs_dataset`, `needs_time_dimension`, `topics` | The closest thing in the repo, and it answers *which machinery does this turn need*. It has no field for what the ANSWER must be. It is also **where the split into one-ask-per-contract comes from** — `parse` is called per `intent.ask`, not per turn. |
| `clarify.Question` | options the user picks from, guarded so an option cannot name a column the data lacks | A question put TO the user when blocked. `MAX_PER_TURN = 1` and it fires only on a real blocker. It resolves ambiguity; it does not record requirements. |
| `dataset_spec` | `_PER` — "per / by / for each / grouped by" as a regex | A regex over an English metric NAME, used to build a dataset. It is the mechanism this build was told not to use, and it lives one layer down from the question. |
| `conclude.Conclusion` / `Sufficiency` | `statable`, `answerable`, `unresolved` | A **VETO** and it stays one. `BUILD_SUFFICIENCY` §8.1 names this exact gap from the inside: *"`answerable` means a claim exists that the certifier will accept. It does not mean it is about what was asked."* Preserved untouched. |
| `run_graph` | 12 node kinds including `REQUEST`, 7 edge kinds | **Argued and declined.** Item 17 wants `objective` / `answer_target` / `candidate_claim` nodes; `REQUEST` already exists and the contract is an attribute of the request, not a new kind. Nothing added. |
| `antihallucination.ClaimKind` | 9 kinds, `Provenance`, `Verdict` | Judges whether a span traces to evidence. Orthogonal, and it certified the wrong answer without malfunctioning. |

Grepped `app/` for the ask's own vocabulary: `answer_type`, `answerType`,
`output_format`, `answer_format`, `expected_answer` — **zero hits outside
`llm/client.py`**, where `output_format` is the superseded name of a provider
parameter. The gap is real and nothing is being duplicated.

---

## 2. THE TYPE, AND HOW EACH SLOT IS CHECKED

`ObjectiveContract` is frozen, round-trips through `to_dict`/`from_dict`, and
holds **seven fields for the ask's nine names**. Nine fields would have been a
second description of one objective, which is the defect class this project has
paid for at least six times.

| the ask | field | how it is CHECKED, deterministically |
|---|---|---|
| `answer_type` | `answer_type` — 8-member enum | **shape**, one branch per member, over the answer text. `number`: a numeral is present. `boolean`: a polarity resolves. `agreement`: a figure AND a polarity. `artifact`: a path separator, a file extension or a ≥7-char hex id. `set`: a delimiter. `relationship`: a direction word. `category` and `account`: **UNCHECKED, and they say so in their own branch.** |
| target entity + metric | `subjects: tuple[str, ...]` | **coverage**: each subject must appear in the run's terms or in the answer, compared on a letters-and-digits key so `haul_rope_tension` / `Haul Rope Tension` / `haulRopeTension` are one name. |
| filters | `Constraint(kind="filter")` | **coverage on the FIELD**: the run must have touched it. This module cannot see rows, so it cannot verify `month == "March"` was applied — it can verify the run never touched `month`, and a run that never touched the field it was restricted to has not answered the question whatever figure it produced. |
| exclusion rules | `Constraint(kind="exclusion")` | same check |
| timeframe | `Constraint(kind="timeframe")` | same check |
| grouping | `grouping: tuple[str, ...]` | same coverage check, per name |
| units | `unit: str` | **shape**: the unit token must appear in the answer. Empty unit ⇒ UNCHECKED, so a question that fixed no unit never fires it. |
| output format | `output_format` — 5-member enum | **shape**, and deliberately narrowed by measurement — see §5. `list` / `table` check delimiters. `value_only` checks a ≤6-token answer **only when the answer type is itself value-shaped**. `prose` has no structural test and reports UNCHECKED. |
| (none — recorded for item 18) | `aggregation` — 11-member enum | **UNCHECKED, always, and the check says so by name.** Whether `8666.42` is a total where a difference was asked for is not decidable from the answer text. This slot exists so the drift detector has an input; today nothing anywhere in the codebase holds the word "difference" about a question. |

**`fields`** is a derived property — subjects + constraint fields + grouping,
de-duplicated in reading order. It lives on the type so three consumers do not
assemble it three ways.

### THE THREE STATUSES, AND WHY THE THIRD IS THE LOAD-BEARING ONE

`SATISFIED` / `VIOLATED` / **`UNCHECKED`**. The third is never folded into the
first. With no `run_terms` supplied, every coverage slot reports `UNCHECKED` and
`violations()` is empty — not a pass and not a failure. A contract reporting
seven greens on three real checks would look better and say less, and it is the
single most likely way this module could have become decoration.

The direction of every doubt is the same: **an unexaminable slot is reported as
unexamined, never as wrong.** A polarity the (English, small, named in the
source) lexicon does not recognise is `UNCHECKED`. A check that fires on correct
work is deleted by the next person it annoys, which is Gate 1's own lesson about
nuisance guards.

### WHAT THE MODULE REACHES INTO: NOTHING

`check(contract, answer, run_terms=...)` is a pure function. `run_terms` is
supplied by the caller — step arguments, column names, evidence labels, file
paths. The module imports no engine and reads no state, so it cannot be broken
by a change to the loop and cannot be accused of a second, divergent reading of
the run's history.

---

## 3. THE EXTRACTION MECHANISM, AND WHY IT IS NOT ADVICE

`OBJECTIVE_SCHEMA` + one `LabrynnLLM.complete(...)` at `temperature=0` inside
`turn_scope("objective")`, budget `max_total_tokens=8_000, max_calls=2`. It is
`planner.plan`'s shape, line for line, because BUILDER-S2 identified that shape
— `"enum": list(PLANNABLE)` filled in a separate constrained call — as the only
sound structural signal in the codebase.

**Four reasons it is not "telling the model what to do":**

1. **The values are constrained at decode time, not requested in prose.** Every
   enum in the schema is `list(...)` of this module's own tuple, and
   `test_the_schema_offers_exactly_the_values_the_module_accepts` fails if
   anybody types a second copy. A model cannot decline an enum. The one thing a
   prompt cannot do is restrict the output alphabet; this does.
2. **The harness computes every check.** Nothing in `check()` consults a model.
   The extraction produces DATA; the judgement is code.
3. **The output is validated, not trusted.** `_validated` demotes a
   `relationship` with fewer than two subjects and an `agreement` with no
   subject to `account`, recording the reason in `notes`. Each demotion exists
   because the contract would otherwise CHECK something it cannot, and a bad
   extraction that starts issuing violations is how a contract does real damage.
   Unknown field names are NOTED and **kept**: a silently deleted constraint is
   a requirement that stops being checked without anybody being told, which is
   the same shape as the failure this module exists to catch.
4. **There is no regex path.** With no provider, `parse` returns
   `unparsed(question, reason)` — `parsed=False`, and `check()` returns exactly
   one `UNCHECKED`. `understanding.py` deleted precisely such a regex router and
   the reason transfers: *"a router that is wrong is not more useful than an
   honest 'no model configured'"*, and it silently misread every non-English
   user. A guessed contract would refuse correct answers for reasons nobody can
   trace.

---

## 4. THE PROMPT COST: ZERO, MEASURED IN TWO TREES

Measured by `agent_loop.preamble_tokens` over the identical reachable set, run
from the same interpreter against two checkouts:

```
working tree (objective.py present)   tools_in_enum 31  reachable 16  preamble_tokens 9044
detached worktree @ 1175773           tools_in_enum 31  reachable 16  preamble_tokens 9044
```

**Delta 0.** That is not an argument, it is the same number twice, and it is
zero for a structural reason: `agent_loop` does not import this module, so the
tool union it builds is byte-identical.
`test_the_contract_reaches_the_run_prompt_nowhere` holds the invariant going
forward, and it is deliberately the RIGHT one: it does not forbid the loop
importing this module -- checking an answer against the contract is exactly what
a wiring round should do -- it forbids a contract slot becoming a property of
the per-turn WIRE SCHEMA, and it forbids any of the extraction schema's
descriptions appearing in it.

*(This 9,044 is not the alpha-fixture figure quoted as leaving 36 tokens of
headroom — that fixture builds a real affordance block over a real CSV and
measures a different reachable set. The claim here is the DELTA, and it is the
same measurement on both sides.)*

---

## 5. SLOT-FILL RATES, MEASURED OVER REAL QUESTIONS — AND THE SLOT THEY DELETED

**Frequency, measured, before capability** is the rule that outranks the three
gates. A slot no real question fills is debt, so the slots were measured before
this ledger was finished, and **one of them did not survive.**

### THE CODE THAT RAN, AND THE PROVIDER THAT ANSWERED

`app/engines/objective.parse`, in the **shared tree** (`backend/`, its own
`.venv`), with the module in the state described below. Immediately after a
real `parse()` call in the same interpreter,
`llm_factory.describe_active_model()` reports
`is_mock: False, provider: openrouter, model: openai/gpt-oss-120b`.

**That check is not a formality and the trap is live.** `backend/.env` is
gitignored, so a detached worktree has no provider key, and `get_llm()` does not
raise — it logs `USING MOCK LLM` and returns canned text. **Every completion
below ran in the shared tree.** The worktree was used for the token counts in §4
and for confirming pre-existing test failures, neither of which a mock can fake.
Also note: `describe_active_model()` returns `is_mock: True, reason: "not yet
initialized"` in **both** trees before the first call, so reading that field
cold would have reported "mock" on a perfectly live provider.

Store before and after: **87 runs / 1,304 nodes, unchanged.** `parse()` makes a
constrained call and creates no run, so no `WORKSPACE_ROOT` repoint was needed —
checked rather than assumed.

### THE CORPORA, KEPT SEPARATE BECAUSE THEIR SHAPES DIFFER

| | n | what it is |
|---|---|---|
| **A** | 40 | sampled (seed 11) from the 450-row tabular-analytics corpus |
| **B** | 4 | the study questions from the relationship corpus |
| **C** | 8 | the workspace tasks in `scripts/benchmarks/harness_eval.py` |
| **D** | 6 | **author-written, and therefore NOT a corpus.** Reported apart and excluded from any headline rate. They exist to show the non-tabular shapes are expressible, not to measure how often they occur |

**No `guidelines` string was passed to `parse` for any corpus.** The benchmark
supplies one stating the answer FORMAT; a real user does not, and the contract
must not depend on it. It is used once, below, to score the extractor OFFLINE.

### THE RATES (n=58; A+B+C = 52 real questions)

| slot | A (40) | B (4) | C (8) | D (6) |
|---|---|---|---|---|
| `subjects` | **100%** | **100%** | **100%** | 100% |
| `constraints` (any) | **87.5%** | 0% | 50% | 33% |
| — of which `filter` | 87.5% | 0% | 50% | 33% |
| — of which `timeframe` | 30% | 0% | 0% | 0% |
| — of which `exclusion` | **0%** | **0%** | **0%** | 17% |
| `aggregation` ≠ none | 52.5% | 0% | 87.5% | 17% |
| `output_format` ≠ prose | 100% | 50% | 100% | 67% |
| `unit` | 40% | 0% | 12.5% | 17% |
| `grouping` | 7.5% | 0% | 12.5% | 0% |
| `choices` | **0%** | **0%** | **0%** | 0% |
| parsed | 40/40 | 4/4 | 8/8 | 6/6 |

`answer_type` distribution: A — `number` 20, `set` 13, `category` 6, `boolean` 1.
B — `relationship` 2, `boolean` 2. C — `number` 4, `category` 2, `set` 2.
D — one of each of six.

### WHAT THE MEASUREMENT DELETED

**`choices` is gone.** It was in the type and in the schema when the corpus ran,
and it came back **0 of 58**. Counting directly instead of sampling: a question
that enumerates its own options (`A. … B. …`) is **2 of the 450 rows, 0.4%**, and
**0 of the 18** questions from every other source. That is a benchmark's framing
device, and the standing instruction is explicit — *"if it is helpful for only
2-3 tasks then it is a benchmark specific fix and should be removed."* Removing
it cost `category` its only named check; `category` now reports `UNCHECKED` in
its own branch and is checked by subject coverage, which is the honest state.
`test_the_schema_offers_exactly_the_values_the_module_accepts` asserts the
property is absent, with the measurement in the message so nobody re-adds it.

**`exclusion` stays, at 0% across the real corpora, and this is the exception
that proves the rule.** It is not a slot: it is one value of `Constraint.kind`,
on a field that is 87.5% filled, checked by the same function. Deleting it saves
nothing and loses a name the ask asked for. The rule is *a slot no real question
fills is debt* — an enum member on a well-filled field is not a slot.

**`grouping` stays at 7.5%/12.5%** — low, but it is a `tuple[str, ...]` checked
by the function that already exists for constraints. Marginal cost, real fill.

### WHAT THE MEASUREMENT NARROWED

The extractor chose `output_format = value_only` **38 of 58 times**: 34 on a
`number`, a `category` or an `artifact`, and **4 on a yes/no — two of which were
the study questions**, whose honest answer is several sentences of prose. A
brevity check applied to those would have reported **two correct research
answers as violations**, which is the cry-wolf failure that gets a guard
deleted. So `value_only` is now checked **only where the answer type is itself
value-shaped**: *a yes/no or a relationship that explains itself is not
malformed; a scalar buried in an essay is.*
`test_brevity_is_only_required_where_the_answer_really_is_a_value` holds it.

A second narrowing came out of the worked example below: subjects arrive as the
question's **phrase** (`"courier spend"`, `"nut-cracking efficiency of western
chimpanzees"`) while run terms carry the **data's** words. Whole-phrase matching
reported a correct run as ignoring its own subject against terms reading `sum of
spend`, and could never have matched the second at all. Subjects now match on
any word of four characters or more; constraint FIELDS keep the strict rule,
because a field name is a name.

### OFFLINE VALIDATION AGAINST THE FORMAT STRING THE CONTRACT DOES NOT USE

Corpus A only, scoring after the fact: of the 30 questions whose supplied
guideline demanded a bare value, the extractor said `value_only` 26 times and
`table`/`list` 4. **Of the 10 whose guideline did NOT demand one, it said
`value_only` zero times** — it said `list` 10 times out of 10. Zero false
`value_only` in 40, against a label the extractor never saw.

### STABILITY, STATED BEFORE ANYBODY QUOTES A RATE

The extraction was re-run after `choices` was removed. It was stopped partway,
and over the **24 questions that completed in both runs**: `answer_type` agreed
**23/24**, `aggregation` **21/24**. The two runs differ by one schema property,
so that is an upper bound on instability rather than a pure repeat — but it is
not zero, and three of the four disagreements moved from `none` to a specific
aggregation (`none -> mean`, `none -> sum`), which means **the 52.5%
`aggregation` fill above is probably an under-estimate.** Treat every rate in
this section as a fill rate with a few points of noise on it, and re-measure
rather than quote it. This system's noise floor is three tasks in ten.

### THE WORKED EXAMPLE, END TO END, IN A DOMAIN WITH NO BENCHMARK NOUN

The field failure's shape — a question asking what CHANGES, answered with a
level:

```
question: How much would we save on courier spend if we moved the overnight
          parcels to ground, excluding the refrigerated ones?

contract: answer: number | about courier spend | as a difference
          | filter: delivery_mode eq overnight | exclusion: type eq refrigerated

answer:   "You would save 41,200."
run_terms: ['read couriers.csv', 'sum of spend']

  answer_type      satisfied  -- a quantity was asked for; the answer carries a figure
  unit             unchecked  -- no unit was asked for
  output_format    satisfied  -- the value alone was asked for; the answer is 4 tokens
  filter:delivery_mode  VIOLATED -- the question restricts to delivery_mode eq
                                    overnight and the run never touched it
  exclusion:type        VIOLATED -- the question restricts to type eq refrigerated
                                    and the run never touched it
  aggregation      unchecked  -- recorded as 'difference'; whether the answer IS
                                 that aggregation is not decidable from the text
```

**The shape check passes.** The answer really is a number, it would ground, it
would certify, and it is not the answer. The two violations come from the
coverage half, and nothing in them required understanding what a parcel is.

`aggregation: 'difference'` is the other half of the same failure and it is
recorded rather than checked: **nothing anywhere in this codebase held that word
about a question before today**, which is why item 18 could not have been built
first.

---

## 6. GATE 2 — THE SECOND-DOMAIN PROOF

`tests/test_the_objective_contract.py`, 36 tests, every behaviour asserted
twice over **an aerial ropeway** (`cabin_id`, `pylon`, `haul_rope_tension`,
`ride_minutes`, `season`) and **a cuneiform tablet archive** (`tablet_id`,
`scribe`, `excavation_layer`, `sign_count`, `dynasty`). No word is shared
between them and neither domain's nouns appear in `app/engines/objective.py`.

The pair that matters is `test_a_real_measured_figure_that_ignored_the_restriction_is_a_violation`:
**both runs emit the same answer text and the same real figure**, and the only
difference is whether the run's terms ever mention the restricted field. The
shape check passes in both — the answer really is a number — which is exactly
why a shape check alone could never have caught the field failure. One
violation in each domain, from the coverage half.

Gate 1 (`test_no_benchmark_vocabulary_reaches_the_model.py`): **7 passed.**

Two suites fail in the working tree and **both fail identically at HEAD
`1175773` in a detached worktree**, so neither is this build's:
`test_prompt_compression::test_every_schema_property_survives_compression`
(`KeyError: 'type'` on a compressed property) and
`test_engine_discovery::test_every_read_side_of_a_run_written_engine_has_a_doorway`
(`run_graph.unchanged_since` has no doorway).

---

## 7. WHAT AN OBJECTIVE CANNOT BE PARSED INTO

Six, and the first three are the ones a consumer could be misled by.

**1. Two asks.** One typed form cannot hold two answer types. *"find me the
quarterly report and also explain what that test measures"* is two contracts,
and `parse` takes ONE ask. `understanding.understand` already splits a turn into
`intents`, each carrying its own `ask` — that is the boundary, and a caller that
hands `parse` a whole two-part turn gets a contract for whichever half the model
picked.

**2. Whether the metric asked for is the RIGHT metric.** The contract records
what the question committed to. It has no opinion about whether the user should
have asked for a mean.

**3. An answer shape that only the data can settle.** *"Is there a trend?"* is a
`boolean` or a `relationship` depending on what is found. The contract fixes one
before looking, and pre-registration is the point — but it means a run that
honestly discovers the question was the other kind will carry a slot that does
not fit. The demotion path handles the malformed case; it does not handle this
one, and `notes` is where a consumer would record it.

**4. A question with no answer shape at all.** *"Have a look at this and tell me
anything interesting."* That parses to `account` with empty slots and every
check `UNCHECKED`, and **that is the correct result, not a failure.**

**5. Whether a constraint was applied CORRECTLY.** Coverage sees that the run
touched `month`. It cannot see that it filtered to March rather than May. That
needs the rows, and this module deliberately reads nothing.

**6. Ordering.** `ranking` is absent from the enum on purpose — see the note in
the source. An ordered answer files as a `set` and its order is not checked,
because the only honest test for "states an order" fires as a violation on
`NL, BE, ES`, which is a perfectly good top three.

---

## 8. THE WIRING, WRITTEN OUT VERBATIM FOR BUILDER-X2 AND LATER ROUNDS

`agent_loop.py` is X2's and was not opened to write. **Two seams, and the
direction matters more than the code.**

### Seam 1 — BEFORE tools run, once per ask

```python
from app.engines.objective import parse

# Where the run's objective is settled and the plan is filed -- the SAME place,
# because the contract is the plan's pre-registration of the ANSWER and filing
# them apart is how they drift. `known_fields` are the profiled column names if
# a dataset is attached; they annotate, they do not constrain.
contract = parse(objective, known_fields=profiled_columns)
# Store it with the run the way the plan is stored. `to_dict` / `from_dict`
# round-trip exactly; re-extracting on the way back would produce a DIFFERENT
# contract under the same run and void the pre-registration.
```

Cost: one constrained call per run, outside the per-turn loop. **Not per turn.**

### Seam 2 — AFTER the answer exists, beside the certification gate

```python
from app.engines.objective import check, violations

findings = check(contract, answer_text, run_terms=terms)
```

**`run_terms` is the one thing a caller must get right.** It is every string the
run actually touched. The cheapest honest source is the steps themselves:

```python
terms = [str(v) for s in self.steps for v in s.args.values()
         if isinstance(v, (str, int, float))] + [s.tool for s in self.steps]
```

Column names from the profile and evidence labels belong in it too. **An empty
`run_terms` is safe** — every coverage slot reports `UNCHECKED` and
`violations()` is empty — so a caller that cannot assemble them degrades to the
shape checks rather than to false alarms.

### THE DIRECTION, WHICH IS THE PART TO GET RIGHT

**`check()` returns findings and nothing here blocks.** A `VIOLATED` slot is
evidence for the relevance gate (item 2) and a badge input (item 16); it is not
a veto, and it must not become one in the same round it is first computed. That
is the same discipline `BUILD_SUFFICIENCY` §9 set for `answerable`: a signal
published in the direction that cannot be wrong, with the other direction left
to whoever can measure it.

The consumers named in the sequencing block and what each takes:

* **item 2 (relevance gate)** — `violations(check(...))`, alongside the
  certification verdict. Grounded and answers-the-question become two reads.
* **item 3 (claim-to-objective binding)** — `contract.subjects` and
  `contract.fields` are the slots a claim can satisfy; a measured fact matching
  none of them is *related evidence*.
* **item 7 (measurement role labels)** — a figure whose step touched a
  `contract.fields` name is a `candidate_answer`; one that did not is
  `supporting_context`.
* **item 8 (final answer assembler)** — `answer_type` + `output_format` say what
  shape to assemble; the model phrases it.
* **item 16 (two badges)** — `Answers Request` is `not violations(...)`.
* **item 17 (evidence target graph)** — `contract.fields` are the
  `answer_target` nodes. **`run_graph` needs no new node kind**: `REQUEST`
  already exists and the contract is an attribute of the request.
* **item 18 (objective drift)** — `contract.aggregation` is its input, and this
  module is the only place that word is recorded.

---

## 9. WHAT IS LEFT, RANKED, AND WHAT NOBODY SHOULD DO

**1. Nothing consumes this yet.** The contract is built and checked and no
caller files one. That is deliberate — wiring is X2's and the seams are §8 — but
until seam 1 runs, this ledger's claim is about a capability and not about a
run. The first wiring round should report the `run_terms` it assembles, because
that list is the whole strength of the coverage half.

**2. `aggregation` is recorded and checked by nobody.** It is item 18's input.
Until item 18 exists, the field result that opened Wave 4 is *expressible* and
not *detected*: the contract says `difference` and the run reporting a total
produces no violation from that slot. The coverage half catches the filter
half of the same failure today; the aggregation half waits.

**3. Do not turn a violation into a veto in the round that first computes it.**
`check()` publishes in the direction that cannot be wrong. Item 2 touches the
gate and inherits the double-judge discipline: 1,190 paired judgements, zero
differences, before anything starts refusing.

**4. Do not add a slot without measuring it first.** `choices` was in the type,
in the schema and in two tests before the corpus said 0 of 58 and 2 of 450. The
measurement took one script and it removed a field, a check, two tests and a
demotion rule. Every future slot gets the same treatment.

**5. Re-measure the rates.** §5's numbers are one pass over 58 questions with a
few points of noise, and the partial re-run already disagreed on 3 of 24
aggregations. They are good enough to delete a slot that scored zero everywhere
and not good enough to defend a difference of ten points.
