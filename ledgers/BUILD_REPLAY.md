# BUILD_REPLAY.md — milestone 4, the conclusion diff

BUILDER-4. Base commit **`e3feaa3`**, clean tree at start (`git status`
verified). Every number below names the code that produced it: either a commit
or "working tree".

The gap, as FIELD.md Part III measured it and as this file closes it:

> The replay is excellent — 80 ms, no model, dataset hashed, correct new
> figures. But the answer was the *superlative*, and the superlative is not in
> the pipeline.

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written first. Committed to this file before `pipeline_engine.py` or
`replay.py` were touched. Not edited afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and I can write the report three times without a benchmark noun in it.

**The person who asked for re-runnability in the objective.** She has a
quarterly export. She says, in the task itself, *"I run this every quarter
against a new export, so save it in a form I can re-run."* She re-runs it. She
gets three numbers in exactly last quarter's shape and a green `complete`. The
finding she acted on last quarter — *this channel is the expensive one* —
reversed, and nothing in the record says so. She files: **"the re-run told me
the numbers. It did not tell me the answer changed."** That bug report is the
one thing this product's whole pitch promises and does not deliver: the pitch
is *design it once, run it every time new data arrives*, and what arrives is a
table, not a finding.

**The person who does not re-read the output.** This is the same bug at its
worst. A scheduled refresh exists so that nobody has to look. A replay that
reports `complete` and prints a table has trained its reader to stop reading
the table. The inversion is then not merely unreported — it is *actively
hidden by the success of the mechanism that was supposed to surface it*.

**The person who rebuilt it in a spreadsheet.** He does not trust the tool,
because last time the tool said `complete` and the number underneath had
reversed sign and he found out from a customer. His complaint is not about
accuracy. Every figure was right both times. It is that **the artifact carried
the procedure and dropped the conclusion**, so the only thing a human could
diff was the arithmetic.

Not one of those three sentences needs a benchmark, a dataset name, or a
column name to exist.

## Question 2 — what does this still REFUSE?

This is additive, so the refusals have to be stated as what the new object
declines to say. Every one of them is a case where a confident answer was
available and is not given:

* **It refuses to call a moved number an inverted conclusion.** Revenue going
  630,900 → 120,500 is data changing, and data changing is the normal case, not
  a defect. A diff that shouted on every figure would be deleted within a
  month by the first person it woke up. Magnitude change is reported as
  `moved` and explicitly does not touch the verdict.
* **It refuses to guess when there is nothing ordinal to compare.** A step
  whose output has no ranking, no sign and no boolean — a written file, a free
  text blob, a table too wide to carry its rows inline — yields **no ordinal
  facts**, and the verdict is `unknown` with the reason named. It is not
  `moved`, and it is certainly not `unchanged`. Numbers may still be listed as
  moved underneath; the *conclusion* line still says unknown.
* **It refuses to turn a string into a finding.** Paths, hashes, ids and
  timestamps change on every single run. Admitting arbitrary strings as
  ordinal facts would fire `inverted` on every replay in the system by the
  second week, and a guard that cries wolf is deleted by the next person it
  annoys (LOOP.md, Gate 1). Only rankings, argmax/argmin identities, signs and
  booleans are ordinal. **The cost of this refusal is named in Part 5** — a
  verdict word like `REFUTED` is a string, and this diff will not see it.
* **It refuses to compare across pipeline versions.** Two versions are two
  procedures. Diffing their outputs would attribute an edit to the data. The
  comparison is against the most recent earlier run **of the same version**,
  and when there is none the verdict is `unknown` with that reason, not
  `unchanged`.
* **It refuses to change the cost of a replay.** Zero LLM calls before, zero
  after. If a conclusion diff needed a model to read it, the wedge — 80 ms, no
  model, deterministic — would have been traded away to close the gap the
  wedge exists to expose.
* **It refuses to fail a run.** The diff is commentary on a run, never a gate
  on it. A crash inside the differ is caught and recorded as `unknown`; it
  cannot take an analysis down with it.

## Question 3 — would this exist if the model were better?

**Yes, and a better model makes it more necessary, not less.**

The premise of the artifact is that the model is *not in the loop*. A replay
runs with zero model calls; that is the product. So no improvement in any model
can put a conclusion into a record the model will never see again. The better
the model gets at producing a correct pipeline on the first pass, the more
often the pipeline is trusted unattended, and the more expensive a silently
inverted finding becomes.

This is harness. The one thing that would make it unnecessary is the thing
this codebase has now shipped four times as a defect: **a producer that had
the value and dropped it.** `outputValue` is `None` and `config` is `null` for
exactly that reason, and Part 1 establishes which of the two it was before
anything was built.

## GATE 2 — declared before the code

Two domains, no shared vocabulary, same operation, **opposite verdicts**:

| | domain | nouns | expected |
|---|---|---|---|
| A | freight spend per carrier | `carrier`, `freight_cost_usd` | **inverted** — the argmax carrier changes |
| B | mean exam score per classroom | `classroom`, `mean_score` | **moved** — every score changes, the ranking holds |

Pass on A and fail on B (or the reverse) means the differ learned a domain, not
an operation. Both tests live in `tests/test_conclusion_diff.py` with synthetic
rows written by hand.

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`, run before and after.


---

# PART 1 — WHY THE SLOT IS EMPTY. It is not the defect we expected.

The brief said: *an empty field usually means the producer had the value and
dropped it, which is this codebase's dominant defect and has been the true
cause four times today.* **It is not that here, and reading the code was not
enough to tell — I ran it.**

Probe at `e3feaa3`, my own synthetic three-group aggregate, promoted through
`from_agent_steps` and run twice:

```
SUMMARY KEYS: ['datasetPath','datasetRowCount','datasetSha256','durationSec',
               'failedAtStep','finishedAt','inputs','mode','persisted',
               'pipelineId','projectId','results','runId','startedAt',
               'status','stepsRun','stepsTotal','version']
outputValue present: False        stored config: null
run 1 -> alpha 900.0 · beta 100.0 · gamma  50.0     status complete
run 2 -> alpha  50.0 · beta 100.0 · gamma 900.0     status complete
keys naming the change: []
```

**`outputValue` is not `None`. The key is ABSENT.** It is written only inside
`if output_spec is not None`, and the one caller in the entire codebase that
passes `output_spec` is `signals.py:933`, the standing-signal refresh. The
HTTP replay route (`api/pipelines.py:274`) does not pass it, and
`from_agent_steps` has no parameter for it. So:

1. **`output_spec` is not the pipeline's property. It is a SIGNAL's** — a
   column on the `signals` table, created only when a human registers one by
   hand through `POST /signals` with `{"step": n, "key": "..."}`. A promoted
   pipeline has no signal, so it has no spec, so the branch never runs.
2. **`config: null` is a red herring.** `config` is the pipeline's execution
   MODE (`_effective_config` → stateless, `register_models`). It has nothing to
   do with the answer. Two empty-looking fields next to each other invited one
   explanation and they have two different ones.
3. **And this is the finding that mattered: even fully wired, the slot is the
   wrong SHAPE.** `_extract_output` is, by its own docstring, *"deliberately a
   dict lookup and nothing more"* — it pulls one key out of one step. Wired to
   the growth-analyst pipeline it would have stored `8890.38`. The sentence
   that inverted was **"paid_search is the largest"**, and there is no key in
   any step's output holding that sentence, because it is not a value in the
   data — it is a RELATION between values.

**So the gap is not a dropped value. It is a missing KIND of value**, and
filling `outputValue` harder would not have closed it. I did not touch
`outputValue`: `signals.refresh` reads `ok: False` from it as "the refresh
failed, keep serving the last good value", and repurposing the field would
have put a second meaning into a contract another engine depends on.

---

# PART 2 — HOW A CONCLUSION IS CAPTURED

A pipeline does not record the question. It cannot: the question was in a chat
that is over, and the whole point of the artifact is that the model is not
coming back. So the conclusion has to be recovered **from the step's own
output**, deterministically, with no idea what was asked.

## The one idea

A conclusion is not a number. It is an **ORDINAL STATEMENT about numbers** — a
superlative, a ranking, a direction, a yes/no. Those are the only shapes a
finding takes that can be *wrong next quarter while every figure is right*.

So each successful step records a flat **fact sheet**, and the kind of a fact
is carried by its Python type:

| type | kind | a change means |
|---|---|---|
| `str` | **ordinal** — an argmax, a ranking, a sign, a boolean | the conclusion **inverted** |
| `float` | **magnitude** — a measured quantity | the data **moved** |

That is the entire type system, and it is what makes the verdict decidable
without knowing the question. `replay.findings(output)` derives it:

```
{"result":[{"grp":"alpha","amt":900.0},{"grp":"beta","amt":100.0},
           {"grp":"gamma","amt":50.0}]}
  ->  rowCount      3.0                      (magnitude)
      max:amt       "alpha"                  (ordinal)
      min:amt       "gamma"                  (ordinal)
      negative:amt  ""                       (ordinal — which groups went below zero)
      order:amt     "alpha|beta|gamma"       (ordinal)
      amt@alpha     900.0                    (magnitude)
      amt@beta      100.0
      amt@gamma      50.0
```

Sources, all of them conventions this codebase already had rather than new
ones: a table under `result`/`rows`/`records`/`data`/`preview` or the output
itself being a list of dicts; top-level numerics and booleans; and the
`<<<LABRYNN_RESULT>>>{json}<<<END>>>` block, which is the same named-output
convention `_extract_output` reads.

Three details that are load-bearing rather than decorative:

* **The label column is the first all-string, all-distinct column.** A repeated
  value cannot name a row and a number is a measurement, so both are refused
  rather than guessed at. No label column → no table facts → `unknown`.
* **A tie at the top is reported as a tie.** `max:cases = "ansell|belfry"`, not
  whichever row came first. Otherwise the conclusion is a function of the row
  order and re-sorting the input inverts it.
* **Computed from the RAW output, before `_summarise`.** That function clips a
  step record at 2000 chars and a result table is the first thing over the
  line — a conclusion read back off the stored record would go missing exactly
  when the output is big enough to matter.

## Where it is stored

`results[i]["findings"]` on the existing run summary, written by the existing
`store.save_pipeline_run`. **No new table, no new column, no migration.** The
comparison baseline is the pipeline's own previous run, which was already being
persisted and never read.


---

# PART 3 — HOW MOVED-VS-INVERTED IS DECIDED, WITHOUT A MODEL

`replay.diff_findings(before, after)` walks the union of fact names. Four
outcomes, and the decision is three lines of Python:

```
fact on one side only        -> unknown     (named, never silently dropped)
fact changed type            -> unknown
ordinal fact differs         -> INVERTED
magnitude fact differs       -> moved
```

then:

```
any inverted                 -> "inverted"
no ordinal fact compared     -> "unknown"     <- the third answer, and it is a REAL one
some magnitude moved         -> "moved"
otherwise                    -> "unchanged"
```

**Zero LLM calls. Zero regexes over English. No configuration.** The only
domain knowledge in the whole procedure is "a string is an identity and a
number is a quantity", which is true of every domain by construction.

## The two refinements that decide whether it survives contact with real data

**1. A ranking is compared only over the labels present in BOTH runs.**
Next quarter's export has a new group in it; that is not a reordering of last
quarter's groups. Without this, `order:` fires `inverted` on every dataset that
grows, which is most of them. The membership change is still reported — as an
`unknown` entry naming the group — so it is neither a false alarm nor a
silence.

**2. A bare string is never an ordinal fact.** Paths, hashes, ids and
timestamps change on literally every run. Admitting them would fire `inverted`
on every replay in the system inside a week, and LOOP.md already wrote the
epitaph: *a guard that cries wolf is deleted by the next person it annoys.*
Ordinal facts are argmax/argmin/ranking/negative-set/sign/boolean and nothing
else. The price of this is in Part 5 and it is real.

## Why `unknown` is not a cop-out

A step that produced a written file, a free-text page, or a table too wide to
carry its rows inline states no ordinal fact. The diff then says, in the
`note` a human reads:

```
CANNOT SAY whether the conclusion held, compared with run plrun-…:
  <the specific reason>. 3 value(s) moved.
```

It is not `unchanged`, which would be a lie, and it is not `moved`, which
answers a different question. A first run of a pipeline version gets the same
treatment: *"First run of this version of the pipeline, so there is nothing to
compare it with."* Collapsing "I have no baseline" into "nothing changed" is
how a replay comes to look reassuring by default.

## Where it plugs in

`PipelineEngine.run` gains eight lines: `findings` per successful step, and one
`summary["conclusion"] = _conclusion(pipeline_id, summary)` before the run is
filed. The baseline is *the most recent earlier run of the SAME VERSION* —
diffing two versions would report an edit to the pipeline as a change in the
data, which is the exact confusion this object exists to prevent.

Both helpers are wrapped so they cannot raise. A conclusion diff is commentary
on a run, never a gate on one, and this file has already paid once for code
that crashed while recording a failure and replaced the failure with its own
traceback.

## The replay level the user asked for that this does give, and the one it does not

The ask was *"one tool step · one pipeline stage · entire run · replay with new
data"* with an output diff. Facts are recorded **per step**, so the diff is
per-stage for free: `conclusion.stages` carries an `inverted`/`moved`/
`unchanged`/`unknown` verdict for every stage, and `answerStep` names the one
the verdict was taken from. **What is NOT built is executing a single step in
isolation** — re-running stage 3 alone. That is a different capability
(isolated inputs, a partial dataflow) and it is not the measured gap; the
measured gap was that a whole-run replay said nothing about the finding.


---

# PART 4 — GATE 2: THE TWO-DOMAIN PROOF

**Code under test: the working tree**, `e3feaa3` + my edits to
`app/engines/replay.py` and `app/engines/pipeline_engine.py`. Nothing here was
read off another agent's number; every line below is printed output.

Two domains sharing no word. **Same operation** — group, total, and the answer
is which group is at the end of the ranking. **Opposite verdicts**, which is
the point: a differ that gets both right cannot have learned either domain.

Both go through the whole engine: `from_agent_steps` promotion, then
`PipelineEngine.run` twice.

## Domain A — freight spend per carrier. The conclusion INVERTS.

```
run 1  complete 1/1  dur=0.147s
  findings  max:freight_cost_usd          "northbridge"
            min:freight_cost_usd          "tollgate"
            order:freight_cost_usd        "northbridge|silverline|tollgate"
            freight_cost_usd@northbridge  900.0   @silverline 260.0  @tollgate 140.0
  verdict   unknown
  note      First run of this version of the pipeline, so there is nothing to
            compare it with. The next run will say whether the conclusion held.

run 2  complete 1/1  dur=0.053s        <- SAME pipeline, next period's file
  findings  max:freight_cost_usd          "tollgate"
            min:freight_cost_usd          "northbridge"
            order:freight_cost_usd        "tollgate|silverline|northbridge"
            freight_cost_usd@northbridge  150.0   @silverline 275.0  @tollgate 910.0
  verdict   INVERTED
  inverted  max:freight_cost_usd   'northbridge' -> 'tollgate'
            min:freight_cost_usd   'tollgate'    -> 'northbridge'
            order:freight_cost_usd 'northbridge|silverline|tollgate'
                                -> 'tollgate|silverline|northbridge'
  moved     @northbridge -750.0   @silverline +15.0   @tollgate +770.0
  note      THE CONCLUSION CHANGED since run plrun-73928fe93d. At step 'total
            freight_cost_usd per carrier', max:freight_cost_usd went from
            'northbridge' to 'tollgate' (and 2 more). Re-read the answer
            before reusing it.
```

This is the growth-analyst failure, in other nouns, caught.

## Domain B — mean exam score per classroom. The conclusion HOLDS.

Every figure falls by 17 to 27 points — a bigger absolute move, proportionally,
than domain A's silverline. **Nothing about the finding changed.**

```
run 2  complete 1/1  dur=0.069s
  findings  max:mean_score   "willow"     (unchanged)
            min:mean_score   "cedar"      (unchanged)
            order:mean_score "willow|juniper|cedar"   (unchanged)
            mean_score@cedar 37.0  @juniper 49.0  @willow 61.0
  verdict   MOVED
  inverted  []
  moved     @cedar -17.0   @juniper -22.0   @willow -27.0
  note      The figures moved and the conclusion held: 3 value(s) changed at
            step 'total mean_score per classroom', and every ranking, argmax
            and sign is the same as run plrun-4cb0974d7d.
```

**A differ that learned "big numeric change = alarm" passes A and fails B.**
Proved rather than asserted — see the mutation table below, where exactly that
mutation produces exactly that split.

## The wedge is intact

| | before | after |
|---|---|---|
| LLM calls in a replay | 0 | **0** |
| step duration, these runs | 0.05 – 0.15 s | **0.05 – 0.15 s** |
| `findings` on a 20-row table | – | **119 µs** |
| `diff_findings` | – | **65 µs** |
| `conclusion_diff` whole run | – | **78 µs** |
| stored bytes per step | – | **+575 B** |
| new tables / columns / migrations | – | **0** |

Sub-millisecond on a run that takes 50 ms. The 0.08 s replay is still an
0.08 s replay.

## MUTATION TABLE — the tests bite, and they bite where they are aimed

Six deliberate breakages of the shipped logic, each reverted immediately.
A test suite that survives its own mutation is decoration.

| # | mutation | result |
|---|---|---|
| 1 | every change is an inversion (the naive differ) | **6 failed** — incl. domain B |
| 2 | admit bare strings (paths, hashes) as ordinal facts | **6 failed** — incl. domain B, **domain A still passes** |
| 3 | drop the "no ordinal fact → unknown" rule | **3 failed** |
| 4 | compare rankings without intersecting the members | **1 failed** — the growing-dataset case |
| 5 | let an unchanged sign certify that a finding held | **1 failed** |
| 6 | admit the capability envelope as measurement | **2 failed** |

Mutation 2 is Gate 2 firing exactly as LOOP.md describes it: **passes on domain
A, fails on domain B.** A build that had only shipped the inverting domain
would have called that mutation correct.

## THE NEAR-MISS, recorded because it is the interesting part

Mutations 5 and 6 are not hypothetical. **The first working version had that
bug and my own two-domain output is what exposed it.** The first run printed:

```
findings: ... "rowsIn": 3.0, "sign:rowsIn": "+", "rowsOut": 3.0,
              "sign:rowsOut": "+", "columnsIn": 2.0, "sign:columnsIn": "+", ...
```

Every capability wraps its result in accounting, and **every counter's sign is
`+` forever**. Those unchanged `sign:` facts counted as ordinal evidence. So a
step that stated no conclusion at all — a fetch, a write, a profile — would
have come back:

> *"The figures moved and the conclusion held."*

which is the precise false reassurance this whole object was built to remove,
reintroduced by the object itself. Two fixes, both structural:

* the **envelope** (`rowsIn`, `persisted`, `success`, `exitCode`, `…Sec`,
  `…At`) states no facts at all. It is Labrynn's own vocabulary and checkable
  against the capabilities that emit it, not a guess about anyone's data.
* an **unchanged sign never certifies.** A sign still raises an inversion when
  it flips — a direction reversing is a finding reversing — but a quantity
  being positive, as quantities usually are, is not evidence a conclusion
  survived. A ranking holding is; a sign holding is not.

## Gate 1 and regression

```
12 pipeline + replay suites, BEFORE the sign/envelope fix     406 passed (201s, exit 0)
the same 12 + Gate 1 + test_conclusion_diff, AFTER it         427 passed (228s, exit 0)
```

427 = 406 existing + 14 new + 7 Gate 1. Nothing that passed before fails now,
and the `conclusion` key rides out through the existing API responses without
an API change, because both routes already return the run summary.

No benchmark id, dataset name, expected answer or task constant appears in any
line I wrote. Every row in every test is hand-written synthetic data.


---

# PART 5 — WHAT A DIFF STILL CANNOT DETECT

Written at the same length as the claims, because a capability that lists only
what it catches teaches its reader to trust it past its edge. Every item here
is a case where the run says `unchanged` or `moved` and a human would say the
finding changed.

**1. A threshold crossing. The largest hole, and it is structural.**
`p = 0.03 → 0.07`. Same sign, same rank, same shape, and *"significant"*
became *"not significant"*. The threshold lives in the QUESTION and the
question is not in the pipeline. The diff reports `unknown` here rather than
`moved`, which is the best available answer and is not the right one. **The
fix is not in this object**: it is a pre-registered falsifier travelling with
the promoted pipeline — FIELD.md already records the `{statistic, comparator,
threshold}` schema, and BUILD_PROMOTE records that the registration does not
survive promotion. Once it does, the falsifier's verdict is a boolean, and a
boolean flipping is already an inversion here. **This object is ready for that
fix and does not substitute for it.**

**2. A verdict spelled as a word.** `"REFUTED"` → `"CONFIRMED"` is a bare
string, and bare strings are refused as ordinal facts so that paths and hashes
cannot fire a false inversion. Accepting a curated vocabulary of verdict words
would be a name list that rots. Accepting all strings would make every replay
in the system read `inverted` within a week. **Capabilities that state a
verdict should state it as a boolean**; that is a one-line change at each
producer and the right side of the boundary to fix it on.

**3. A magnitude that matters more than a rank.** *Cost rose 4% last quarter*
and *cost rose 340% this quarter* have the same ordinal facts. The diff says
`moved` both times. No threshold-free rule distinguishes them, and inventing
one — "flag changes over X%" — is a fitted constant in a harness that has no
business holding one.

**4. A conclusion that lives outside the pipeline.** The measured case is
`write_file`: the growth analyst asked for re-runnability and the agent wrote
a Python script, which no capability can replay, so it is not in the pipeline
at all. Nothing in this object reaches a step that was never promoted. That
gap belongs to `from_agent_steps` and is BUILD_PROMOTE's.

**5. A table too wide to state its rows.** Over `RESULT_PREVIEW_ROWS = 20`,
`_result_preview` returns a `resultNote` instead of the rows, and there is
nothing to derive facts from. **The run then says `unknown`, correctly, and
that is a silent-looking success in exactly the case where the data is big.**
The honest fix is to read the step's output FILE, which this does not do; the
lazy half-fix would be to raise the preview ceiling, which trades payload for
coverage and should be decided by someone who knows the payload budget.
*(Beyond `MAX_LABELS = 20` this object still keeps argmax, argmin and the
negative set — a 60-row table loses its ranking and keeps its superlative,
which is verified. The hole is the 20-row PREVIEW ceiling upstream of it, not
this one.)*

**6. The same ranking for a different reason.** Composition of the underlying
rows can change completely while the totals rank identically. `moved` is
returned and it is arguably right, but nobody should read it as "the same
thing is happening".

**7. It cannot say the pipeline is the RIGHT pipeline.** Inherited verbatim
from the replay engine's own docstring and worth restating: a diff establishes
that the finding did or did not survive *this procedure*. Whether the procedure
was the correct one is an analytic judgement and nothing here touches it.

**8. It compares two runs, not a run and a claim.** The baseline is the
pipeline's previous run. If the FIRST run's conclusion was wrong, this object
will faithfully report that the wrong conclusion is holding.

---

# PART 6 — WHAT LANDED

| file | + | − | executable |
|---|---|---|---|
| `app/engines/replay.py` | 332 | 0 | ~180 |
| `app/engines/pipeline_engine.py` | 74 | 0 | ~33 |
| `tests/test_conclusion_diff.py` (new) | 269 | 0 | 14 tests |

**+406 lines of app code, none deleted, ~213 of it executable** — the rest is
comment and docstring at this codebase's usual ratio. No new module, no new
engine, **no new table, no new column, no migration**: the baseline is the
pipeline's own previous run, which `store.save_pipeline_run` was already
writing and nothing was reading.

Surface:

```
PipelineEngine.run(...)["conclusion"] = {
    "verdict":     "inverted" | "moved" | "unchanged" | "unknown",
    "note":        one templated English sentence,
    "comparedTo":  the earlier run's id,
    "answerStep":  {index, label, capability},
    "inverted":    [{fact, before, after}],
    "moved":       [{fact, before, after, delta}],
    "unknown":     [reason strings],
    "stages":      [{index, label, verdict}]      <- per pipeline stage
}
```

It rides out through `POST /pipelines/{id}/run` and `GET
/pipelines/{id}/runs` with no API change, because both return the summary.

`replay.findings` / `replay.diff_findings` / `replay.conclusion_diff` are pure
functions over dicts and are usable by anything that holds two outputs.

**Untouched on purpose:** `outputValue`, `output_spec`, `signals`, `store.py`,
`run_graph.py`, `reproduce.py`, `acquire.py`, `conftest.py`, `agent_loop.py`,
`antihallucination.py`, `capabilities.py`.

## For MASTER — the two calls I did not make

1. **`RESULT_PREVIEW_ROWS = 20` is now load-bearing for conclusions, not just
   for readability.** Above it a step states no facts and the verdict is
   `unknown`. Raising it buys coverage with payload; reading the output FILE
   buys it with I/O. Neither is mine to decide.
2. **Capabilities that state a verdict should state it as a boolean.** That
   closes hole 2 above at the producer, where it is one line each, rather than
   by admitting strings here, where it would cost the whole false-alarm
   guarantee.

---

# APPENDIX — hole 5, verified rather than reasoned

Standing Order 2 says the comment is the specification and the specification
must be executed. So, working tree, a 25-row aggregate straight through
`transform_dataset`:

```
resultNote : "25 result rows - more than the 20 this record carries inline;
              read them back with inspect_rows..."
has result rows : False
findings        : {}
verdict         : unknown
```

Confirmed: past the preview ceiling a step states nothing and the run says
`unknown`. That is the correct answer and it is also the coverage cliff, and
it is 21 rows away from the default.
