# BUILD_FORMALIZER.md — the typed bridge from an ask to a `baselines.Goal`

Written by BUILDER-F2, 2026-09-20. Priority 5. Assignment: the **formalizer** —
a natural-language ask to a `Goal` plus the shape of an `Instance`, and nothing
else.

**Code under test: the working tree on `main` at `0aa7198`**, with
`backend/app/engines/formalize.py`,
`backend/tests/test_a_model_may_propose_a_goal_but_not_the_bar.py` and
`backend/tests/formalize_probe.py` untracked, plus a 58-line addition to
`backend/tests/test_reachability.py`. **This build edited exactly those four
files.** `baselines.py`, `moonshot.py`, `novelty.py` and
`scripts/moonshot_run.py` were not touched by me — `baselines.py` and
`scripts/moonshot_run.py` DID change during this round, by BUILDER-F3 (the
`regimes_wiped` split check and the `Check.passed`/`DeadEnd.why` print fixes),
and every test below was last run against that working tree. Standing Order 4: every number below names the file and
the command that produced it. Standing Order 2: the numbers come from
execution; where this file makes a claim about `baselines`, the claim was run.

The sentence that governs the whole build, verbatim from the user:

> **"Moonshot baselines must come from deterministic sources. The model may
> propose CANDIDATES, but not define the evaluation bar."**

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Written to this file and read back before `formalize.py` existed. It is first
in the file because it was first in time.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this?

Yes, and the sentence holds no benchmark noun. The user is **anyone who has
already written down a measurable goal and several runnable ways of hitting it,
and cannot reach the thing that would compare them.** The bug they file is:

> *"I told it what I wanted made smaller. It went off and did something. I never
> got told what it was comparing against, and I could not tell afterwards which
> part of that was my instruction and which part it made up."*

Two defects, both harness:

- **unreachable** — `baselines.search()` exists, refuses well, and has exactly
  one door: a hand-written Python file. An ask cannot open it.
- **untraceable** — when something DOES turn an ask into a `Goal`, nothing
  records, per field, whether the value was in the ask or supplied by the model.
  A `target` the model invented and a `target` the user stated are the same
  float.

### 2. What does this still REFUSE?

| refusal | test |
|---|---|
| an ask that names nothing measurable → no `Goal`, and it names what is missing | `test_an_ask_with_no_metric_is_not_a_goal` |
| `formalizable: true` with a blank metric — an inconsistent form | `test_a_metric_the_model_claims_but_leaves_blank_is_not_a_metric` |
| `target` the model asserts but cannot quote from the ask → **dropped** | `test_an_unquotable_target_is_dropped_not_carried` |
| `time_budget_s` it asserts but cannot quote → **dropped** | `test_an_unquotable_budget_is_dropped_not_carried` |
| a `time_budget_s` of zero, which fails every run silently | `test_a_zero_time_budget_is_not_a_time_budget` |
| a quote of the WHOLE ask counting as grounding | `test_quoting_the_whole_ask_is_not_grounding` |
| authoring `APPROACHES` — no property in the schema, no field in the type | `test_the_formalizer_has_no_way_to_name_a_baseline` |
| `grounded` for anything the harness did not re-locate in the ask | `test_a_declaration_is_never_recorded_as_grounded` |
| any verdict with no provider — unparsed, never a guess | `test_no_provider_is_not_a_formalization` |

One refusal deliberately **absent**: the formalizer does not refuse an ask for
being unambitious, vague-but-measurable, or already solved. That is
`baselines`' job and it does it on measurements. A formalizer that pre-screened
asks would be a second, worse copy of the promotion gate, reading prose.

### 3. Would this exist if the model were better?

**The provenance record: yes, every line.** A perfect model cannot mark its own
output as *asserted* rather than *read* — from the inside those feel identical,
which is the whole failure `slot_declared` exists to name. Quote-verification
is a fact about the ASK, decided by string comparison.

**The extraction itself: no.** Reading "cut the fuel burnt per tonne landed" as
`sense=min` is language understanding. That is why it is one constrained call
with a narrow schema and **no regex fallback** — `understanding.py` deleted one
for silently misreading every non-English user.

---

## MEASUREMENT 1 — PER-FIELD EXTRACTION RATES, STATED BEFORE THE DESIGN

`backend/tests/formalize_probe.py`. Live provider — `openrouter` /
`openai/gpt-oss-120b`, `is_mock: False`, confirmed by making a real call
**before** reading `describe_active_model()`. `temperature=0`. 18 asks: six
semantic shapes across two domains sharing no vocabulary, one non-English, one
deliberately ambiguous, four that are not optimization asks at all.

    backend> .venv/Scripts/python.exe tests/formalize_probe.py --repeats 3

**Run one — 54 calls, 0 failed.** Schema as first drafted (with `regimes`):

| field | rate | notes |
|---|---|---|
| `sense` | **39/39 = 100%** | includes the Spanish ask, 3/3 |
| `target` | **39/39 = 100%** | exact equality INCLUDING absence |
| `time_budget_s` | **39/39 = 100%** | includes "2 minutes" → `120.0` |
| formalizable / not | **54/54 = 100%** | |
| quoted spans that re-locate in the ask | **72/72 = 100%** | |
| **target invented on an ask that stated none** | **0** | the number that matters |
| **budget invented on an ask that stated none** | **0** | |
| target or budget missed when the ask stated one | **0** | |

**Run two — 36 calls, 0 failed, on the SHIPPED schema** (`regimes` removed),
because measuring one extraction and shipping another measures nothing:

    sense 26/26   target 26/26   budget 26/26   quotes 47/47
    formalizable  34/36 — both misses the same ask, discussed below

**These rates are small-n and I am not going to dress them up.** Zero errors in
39 field-decisions puts the 95% upper bound on the per-field error rate at
about **3/39 ≈ 7.7%** by the rule of three. What the run can support is: the
extraction is not the bottleneck, and **it does not invent numbers**, which is
the only failure mode that would have decided the build.

### THE THREE THINGS THE PROBE FOUND THAT CHANGED THE DESIGN

**(a) `regimes` was deleted on its own measurement.** It came back empty
**54/54**. `objective.py` deleted `choices` at 0.4% for the same reason. A
property nothing fills is prompt weight and one more thing a reader must rule
out. So the `Instance` shape this module carries is `instance_noun` alone.

**(b) the model's `missing` list is not a refusal.** On **4 of 12** refusal
extractions it returned `formalizable: false` with `missing: []`. A refusal
whose reason depends on the model remembering to give one sometimes says
nothing, so `_missing_from` **derives** the list from which fields came back
empty and appends the model's phrasing as extra detail
(`test_the_missing_list_does_not_depend_on_the_model_supplying_one`).

**(c) a quote of the entire ask always re-locates.** On *"Balance the workload
across the two presses"* the model returned that whole sentence as
`sense_quote`. It re-located trivially, so it would have printed **`grounded`**
— the tier reserved for a harness finding — for a direction nothing selected.
`locates()` now requires a PROPER substring, with the measurement in the
comment.

### THE INSTABILITY, REPORTED RATHER THAN AVERAGED AWAY

One ask was written to be genuinely ambiguous, and it is the only one whose
ground truth I could not state, so it was excluded from every rate above and
reported here instead:

> *"Balance the workload across the two presses."*

    run one (3 identical calls, temperature 0):  formalizable, sense = min, min, MAX
    run two (2 identical calls, temperature 0):  NOT formalizable, twice,
                                                 missing: "workload per press"

**Same ask, same schema, temperature 0, opposite verdicts across two sessions —
and within run one the direction itself flipped 2:1.** The model's run-two
refusal is arguably better than my ground truth: "balance" fixes no direction.
That is the honest ceiling of this module and it lands exactly on `sense`,
which is the field that is in the promotion bar.

---

## MEASUREMENT 2 — HOW MANY REALISTIC ASKS ARE FORMALIZABLE? **ZERO.**

Against **the store's own history**, not an invented population:

    select distinct objective from runs where objective is not null
    -> C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db, n = 24

Two are fixture placeholders (`objective for run-older/newer`). Of the
remaining **22**, counting by hand and listing them all in the probe's output:

| what the ask is | n |
|---|---|
| a count (`how many rows…`) | 4 |
| a lookup or argmax over a fixed table (`which X has the highest Y`) | 6 |
| a relationship (`how does A influence B`) | 3 |
| a summary / profile | 3 |
| a paper reproduction, in three stages | 4 |
| a counterfactual delta over an enumerated option set | 2 |
| **an optimization ask — a quantity to be made better by a method not yet chosen** | **0** |

The two counterfactual-delta asks are the closest, and they still cannot reach
`baselines`: their "approaches" are rows in a table, not runnable methods, so
there is nothing to map and nothing to beat.

**What this number does and does not license.** It does NOT say users never
ask for optimization — the store is the benchmark corridor's traffic, and
inferring user demand from a benchmark harness's task list is the exact
inversion `LOOP.md` forbids. What it DOES say, and this is decisive for one
decision: **a tool branch for this would cost the preamble on every turn of
every run to serve traffic measured at nought.** See *THE REACHABILITY CHOICE*.

---

## THE BUILD-OR-REFUSE DECISION: **BUILD, SMALL, UNWIRED**

A refusal to build was a legitimate outcome and it is not the right one here,
for a reason the two measurements separate cleanly:

- **The extraction can fill the fields** — 100% per field, zero invented
  numbers. The condition the brief set for shipping the refusal path only
  ("if the extraction cannot fill the fields") was not met.
- **The frequency rule bites on capabilities that cost the loop something.**
  `formalize` costs the loop **zero tokens and zero calls**: it is not a tool,
  not a schema property, has no import-time side effects, imports `baselines`
  lazily, and nothing in `app/` calls it. The alpha preamble is unchanged —
  measured below at 9,244.
- What it buys is that `baselines`, a finished engine whose refusals are the
  product, goes from *"one hand-written Python file"* to *"one hand-written
  Python file, with the Goal half typed, quote-verified and auditable."*

So: built, 45 tests, and **the frequency number is in the reachability
exemption in `test_reachability.py`** rather than in this ledger only, so the
next person to consider wiring it meets it there.

---

## MODEL-PROPOSES-`sense` AND MODEL-PROPOSES-`target`: WHERE I LANDED, AND WHY

The brief guessed these might not have the same answer. They do not — **and
the asymmetry runs the opposite way to the intuition.** This was settled by
reading `baselines.promote()` and `Evaluation.weaknesses()` and then executing
them, not by reading the `Goal` docstring.

### `target` — the model may propose it, but only as a QUOTATION

`promote()` **never reads `target`.** Five checks, ANDed; not one of them
touches it. `target` is read in exactly one place, `weaknesses()`:

```python
elif self.goal.target is not None and not self.goal.better(mine, self.goal.target):
    dead.append(moonshot.DeadEnd(what=approach.name, why="evaluated and short of the bar: …"))
```

So an invented `target` **cannot promote anything**. What it can do is
manufacture dead ends, and dead ends are what `exhaustion()` feeds
`moonshot.consider()`, where `MIN_DEAD_ENDS = 3` is the floor. A target set
impossibly low closes every mapped approach and **opens a hypothesis generator
that should have stayed shut** — buying past `baselines`' own *"nothing needs
inventing when something already works."*

That is a real harm and it is cheap to close, because **a target is quotable**.
The policy: the model returns the span it read the number from, the harness
re-locates that span in the ask, and if it does not locate **the value is
dropped**. Demonstrated against the engine rather than described —
`test_a_target_that_would_be_dropped_never_reaches_the_dead_ends` runs
`baselines.evaluate()` twice on identical approaches and instances, differing
only in the goal, and asserts the dropped target manufactures no dead end.

### `sense` — the model may propose it, and it is the MORE dangerous field

`sense` **is** in the promotion bar. `promote()` computes the margin with
`ev.goal.gain(...)` and picks the incumbent with `ev.best(...)`, and both
branch on it. Flip it and the worst mapped approach becomes the thing to beat,
so a candidate worse than everything posts a positive held-out margin.
Executed, not asserted — `test_a_flipped_direction_really_does_invert_the_
incumbent` builds two approaches scoring 1.0 and 99.0 and runs the real
`Evaluation.best()` under each sense.

**And it is the one field that cannot be dropped**, because dropping it leaves
no `Goal` at all. The alternatives were weighed and rejected:

| option | why not |
|---|---|
| a verb lexicon (`minimise`/`cut`/`reduce` → MIN) | the regex `understanding.py` deleted; it misreads every non-English user. Measured against it: the Spanish ask extracted correctly 3/3 |
| require a quote or refuse | would refuse most real asks; and the direction is usually implied by a verb the model paraphrases |
| a human confirmation gate | this module is forbidden to block, and rightly |

So: **`sense` is carried, marked `grounded` when its span re-locates and
`slot_declared` when it does not, and a `slot_declared` sense raises a WARNING
that names the consequence in `baselines`' own terms.** The warning is derived
from the fields, never a fixed sentence — `BUILD_RELEVANCE.md` records a
literal "no writer exists yet" going stale within a day.

**The honest summary: `sense` is the hole.** It is the field the model most
influences, the field the promotion bar reads, the field that cannot be
refused, and the field the ambiguity measurement showed flipping on identical
input. Everything this module does about it is *record and warn*. The next
builder who wants a real check has one available and it is not here: after
`evaluate()`, a flipped sense shows up as the known-worst approach ranking
first. That check belongs to whoever runs the search.

---

## THE PROVENANCE RECORD'S SHAPE

Four values, and **no third vocabulary** — the two trust tiers from
`ROADMAP.md` and the two UNCHECKED kinds from `objective.py`:

```
grounded        the harness RE-LOCATED this value's quoted span in the ask
slot_declared   the MODEL asserts it; nothing here confirmed it
unstated        the ask fixed none                        <- UNCHECKED kind one
unquotable      one was asserted and could not be checked <- UNCHECKED kind two
```

The two absence kinds stay apart for `objective.py`'s reason: anybody measuring
how often a field is verifiable needs the second population without the first.
`test_the_two_absence_kinds_stay_apart` pins it in both domains.

One `Field` per carried thing — `name`, `value`, `provenance`, `quote`,
`detail` — and **the failed quote is kept**, because it is the evidence for
`unquotable` and deleting it leaves a reader unable to see what was claimed.

**One verification rule, two policies.** The rule: normalise whitespace,
case-fold, require a PROPER substring of the ask. The policy on failure:

    target, time_budget_s        DROPPED  (a number not in the ask is invented)
    sense, metric, instance_noun KEPT as slot_declared

`metric` and `instance_noun` are free text the model rewrites in its own words,
so they are graded with no quote and land as `slot_declared` **by
construction**. Passing the ask as their own quote would manufacture `grounded`
for a value nobody checked — the `F:8666.42` shape.

### How it reaches the evidence package, with `baselines.py` untouched

`Formalization.package()` → `{"formalizationSha256": …, "formalization": {…}}`.
The keys do not collide with `Discovery.package()`'s, so one merge at the call
site gives a reader one object holding both
(`test_the_package_merges_beside_a_discovery_without_colliding`).

**Why it is NOT folded into `Discovery.package()`'s digest, which would have
meant editing `baselines.py`:** a formalization is an *input* to a search, not
a result of it. Hashing it into the result would give one identical search two
different hashes depending on whether its goal was hand-written or extracted,
and the discovery hash's job is to identify what the search did.

---

## THE REACHABILITY CHOICE: **a documented `UNIMPORTED_ENGINES` exemption**

Chosen over wiring an importer, and the argument is written out in
`tests/test_reachability.py` the way `baselines`' was. Two reasons, and the
second is the measurement:

1. Wiring it is a **tool-surface decision**, which belongs to whoever owns
   `agent_loop.py` — that is priority 7, and it comes after the instance
   generator.
2. It would serve traffic measured at **zero** (Measurement 2), at a cost of
   **+94 preamble tokens on every turn of every run even when the tool is not
   offered**, against **36 tokens of headroom**.

The existing `"baselines"` entry was **kept, not deleted**, with a dated note
that `formalize` now imports it for its TYPES. The old entry's argument is
about a *call site in the loop*, which still does not exist and still should
not; deleting the entry would delete the reason.

    tests/test_reachability.py   21 passed in 137.78s

---

## GATE 2 — TWO DOMAINS SHARING NO VOCABULARY, NEITHER PAIR USED BEFORE

Grepped `ledgers/` and `tests/` for the pairs already spent — workshop/lexicon,
clinic/freight, kiln/apiary, gearbox/pigment, lighthouse/taxidermy,
lighthouse/fleece, loft/crock, tea-estate/numismatic, tram-depot/seed-bank,
capabilities/windows, launderette/choir, locksmith/bakery,
bindery/seismograph, retail-takings/hospital-register — and took two fresh ones:

| | domain one | domain two |
|---|---|---|
| nouns | trawler, haul, tow, net, fuel, tonne landed | mosaic, panel, sheet, tessera, grout, offcut |
| where | at sea | on a bench |
| metric | litres of fuel per tonne landed | grams of offcut per panel |

They share no noun. **13 of the 22 test functions are parametrised across the
two domains and 2 more across a pair of refusal asks — 45 test cases, all
green** — including every provenance, drop, warning and refusal check. The
seven that are not parametrised are domain-free by nature: the schema scan,
the `Goal` shape, the locator's own table, the three provider-failure shapes
and the flipped-sense execution against `baselines`.

    tests/test_a_model_may_propose_a_goal_but_not_the_bar.py   45 passed in 14.05s

**No model is called by any test.** Every extraction is a recorded dict — the
exact shape a live call returned during the probe, including the failures it
exposed — fed through the shipping grading code. A suite that needed a provider
would go silently green as a mock in a worktree with no `.env`.

**Live, on both domains, through the shipped door** (`python -m
app.engines.formalize "<ask>"`), three real calls:

```
ask          : Get each tow's fuel below 30 litres per tonne landed, under 15 seconds of planning per tow.
formalizable : True
  metric: 'fuel litres per tonne landed' [slot_declared] asserted; no span of the ask was offered
  sense: 'min'      [grounded] read from the ask at 'below 30 litres per tonne landed'
  target: 30.0      [grounded] read from the ask at '30 litres per tonne landed'
  time_budget_s: 15.0 [grounded] read from the ask at 'under 15 seconds of planning per tow'
  instance_noun: 'tow' [slot_declared] asserted; no span of the ask was offered

ask          : Get each panel's offcut below 30 grams, under 15 seconds of planning per panel.
formalizable : True
  metric: 'offcut'  [slot_declared] …
  sense: 'min'      [grounded] read from the ask at 'below 30 grams'
  target: 30.0      [grounded] read from the ask at 'below 30 grams'
  time_budget_s: 15.0 [grounded] read from the ask at 'under 15 seconds of planning per panel'
  instance_noun: 'panel' [slot_declared] …

ask          : Make the loading bay better.
formalizable : False
missing      : a metric: the quantity that should end up higher or lower;
               also named by the extraction: specific metric
  (all five fields: unstated — "the ask named nothing to optimise")
```

Both successes also print, unprompted:

```
  + APPROACHES: … Not extractable from an ask and deliberately not extracted —
    a model that supplies its own baselines supplies its own bar.
  + INSTANCES: … A formalizer can name what one case IS (tow); it cannot produce one.
```

### MUTANTS, EXECUTED

| mutant | result |
|---|---|
| `locates()` returns `True` unconditionally | **15 failed, 27 passed** — both domains, every tier check |
| add an `approaches` property to `FORMALIZE_SCHEMA` | **1 failed, 41 passed** — `assert not ['approaches']` |

Both restored; the suite is green at 45.

---

## GATE 1 AND THE PREAMBLE

    tests/test_no_benchmark_vocabulary_reaches_the_model.py     7 passed

**The alpha preamble is unchanged, measured through the real fixture** rather
than a hand-built helper — a throwaway test importing
`tests.test_prompt_compression.alpha_reachable` and calling
`agent_loop.preamble_tokens` on it (the file was deleted after the run):

    ALPHA PREAMBLE = 9244   ceiling = 9280   headroom = 36

By construction: this build adds no tool, no enum member and no property to
`ACTION_SCHEMA`. `FORMALIZE_SCHEMA` is its own constrained call, the mechanism
`objective.OBJECTIVE_SCHEMA` uses.

---

## PROOF NOTHING BLOCKS

- Every path through `formalize()` returns a `Formalization`. No provider, a
  refused call, a non-dict payload, an exception inside the client, an empty
  dict, a nonsense dict — all four shapes are exercised by
  `test_no_provider_is_not_a_formalization` and `test_nothing_here_gates_anything`.
- `goal` is `None` when there is no goal. `None` is a result, not an error.
- Mechanically: no public name in the module contains `block`, `veto`, `gate`,
  `reject` or `abort`, and that is asserted.
- Nothing in `app/` imports it, so there is no path by which it can gate a run
  even by accident.

---

## THE LOOP WIRING, VERBATIM, FOR WHOEVER OWNS `agent_loop.py` (PRIORITY 7)

**Not wired. Do not wire it without reading the four warnings.**

```python
# agent_loop.py, wherever the loop dispatches a tool.
if tool == "formalize_goal":
    from app.engines import formalize as _formalize

    formalized = _formalize.formalize(args["ask"])
    observation = formalized.package()
```

1. **It cannot be a declared tool at today's preamble.** +94 tokens on every
   turn even unoffered, against 36 of headroom. Something has to come out
   first, and Measurement 2 says nothing currently justifies that trade.
2. **`formalizable: false` is a RESULT, not an error.** A loop that retries on
   it burns calls to be told the same true thing.
3. **The branch must not continue into `baselines.search()`.** A `Goal` is not
   a search. `APPROACHES` and `INSTANCES` come from the caller or the
   workspace, never from the model, and `still_needed()` is in the observation
   so the model is told so too.
4. **`slot_declared` must not render like a measurement.** `BUILD_RELEVANCE.md`
   pins that for `cites`; the same applies here —
   `.tag-measured` belongs to `grounded` alone.

### AND THE WIRING THAT IS ACTUALLY WANTED FIRST — for BUILDER-F3

`scripts/moonshot_run.py` is F3's this round, so it was not touched. This is
the whole of it, as an OPTIONAL flag that leaves the hand-written door exactly
as it is:

```python
ap.add_argument("--from-ask", default="",
                help="formalize this ask into GOAL; APPROACHES and INSTANCES "
                     "still come from the problem file")
...
goal, formalized = mod.GOAL, None
if args.from_ask:
    from app.engines import formalize
    formalized = formalize.formalize(args.from_ask)
    print(formalized.render())          # the per-field provenance table
    if formalized.goal is None:
        raise SystemExit("that ask names nothing to optimise: "
                         + "; ".join(formalized.missing))
    goal = formalized.goal

found = baselines.search(goal, mod.APPROACHES, mod.INSTANCES, repeats=args.repeats)
...
if args.json:
    evidence = found.package()
    if formalized is not None:
        evidence = {**evidence, **formalized.package()}   # keys do not collide
    args.json.write_text(json.dumps(evidence, indent=2, default=str), encoding="utf-8")
```

One note for F3: `_load()` requires `GOAL` unconditionally. With `--from-ask`
that requirement could be relaxed to `APPROACHES` and `INSTANCES` only. That is
F3's call on F3's file; the refusal message there
(*"the bar cannot be inferred"*) is the one this module copied.

---

## WHAT AN ASK CAN STILL CARRY THAT THIS CANNOT FORMALIZE

Named rather than discovered later.

1. **`APPROACHES`, and this is the point, not a limitation.** An ask that says
   *"try it against the usual greedy heuristic"* names a method this module
   refuses to record, because a name is not a runnable implementation and the
   engine's bar is only worth something if the caller supplies it.
2. **`INSTANCES`.** An ask can say *"on these jobs"*; it cannot BE the jobs.
   `instance_noun` names what one case is and stops there. The generator is
   priority 6.
3. **`regime` tags.** Deleted on 54/54 empty. `baselines` uses `regime` to turn
   *"it scored badly on case 7"* into a dead end with a reason, and that
   vocabulary will have to come from the instances, not from the ask.
4. **Multi-objective asks.** *"Cheaper AND faster"* has two metrics and
   `Goal` has one `sense`. The extraction picks one and there is nothing in the
   record that says it chose. **This is the largest untested gap in the
   build** — it was not in the probe corpus and I am not going to claim a rate
   for it.
5. **A constraint that is not a time budget.** *"Without adding staff"*,
   *"using only the existing presses"* — real, common, and there is no field
   for them. `Goal` has no feasibility slot; the domain's `Outcome.valid` flag
   is where that lives, and it belongs to the approaches.
6. **A relative target.** *"Ten percent better than last quarter"* needs a
   baseline figure to resolve against, which is exactly the thing the model may
   not supply. Today the span re-locates and a bare `10` would be carried as an
   absolute target. **Untested and a plausible wrong answer** — the next probe
   should include one.
7. **An ambiguous direction.** Measured, above: *"balance the workload"* gave
   opposite verdicts across two sessions at temperature 0. The record says
   `slot_declared` and warns; it does not resolve it.

---

## COST

**94 live model calls**, all `openai/gpt-oss-120b` via OpenRouter: 54 (probe
run one) + 36 (probe run two, shipped schema) + 1 (the provider smoke that
had to precede `describe_active_model()`) + 3 (the live CLI demonstrations in
this file). Prompts ~400–600 tokens in, ~120 out; **roughly 60k tokens total,
which is about one US cent at that model's rate.**

**The store was not written to.** No `WORKSPACE_ROOT` repoint was needed
because nothing in this build creates a run; the only store access is one
read-only `select distinct objective from runs`.

### Test runs, named

    tests/test_a_model_may_propose_a_goal_but_not_the_bar.py    45 passed   14.05s
    tests/test_no_benchmark_vocabulary_reaches_the_model.py      7 passed    8.88s   GATE 1
    tests/test_reachability.py                                  21 passed  137.78s
    tests/discovery_demo.py                                     unchanged, still refuses everything
    alpha preamble via tests.test_prompt_compression fixture    9244 / 9280
