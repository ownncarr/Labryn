# BUILD_DISTILL — the context distiller, and the store that was already there

BUILDER-Y3, Wave 5 Track D. Base commit **`797b293`** ("Wave 5 track D: a typed
context distiller, and the 8k reason that does not hold"), branch `main`.

**Standing Order 4 — every number below names the code it ran.** The working
tree at dispatch carries BUILDER-Y1's uncommitted edits to `agent_loop.py` and
`prompt_compiler.py`, so no measurement was taken in it. All measurement ran in
a **detached worktree at `797b293`** driven by `backend/.venv/Scripts/python.exe`
by absolute path. **Nothing was junctioned, symlinked or hardlinked into
`backend/.venv`.** No `git stash`, `git checkout --` or `git restore` was run.

Files added, both mine:

* `backend/app/engines/distill.py`
* `backend/tests/test_a_distilled_block_is_an_index_not_a_source.py`

`prompt_compiler.py`, `agent_loop.py`, `app/engines/llm/*`, `objective.py`,
`conclude.py`, `partial_report.py`, `antihallucination.py`, `run_graph.py`,
`capabilities.py`, `recovery.py`, `api/*`, `frontend/*` and `scripts/*` were
**not touched**. The wiring is written out verbatim in PART 8.

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

This section was written and saved to disk **before `distill.py` existed**, and
`git log --diff-filter=A` for the two source files will show them after this
file. Stated because BUILD_KVCACHE had to admit the reverse.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and the sentence has no benchmark noun in it:

> *"I asked it about our maintenance log. On step 4 it profiled the log — forty
> columns, min, max, mean, null counts. On step 11 it profiled the same file
> again, because by then the first profile had scrolled out of its window, and
> the second profile sampled different rows so the two disagree about the same
> column. I paid for that twice and now I have two answers."*

The workflow is any session long enough that the window turns over: a document
review, a log investigation, a multi-file reconciliation. The failure has two
halves and both are real — money (the same observation re-derived) and
correctness (a tool whose second answer is not its first).

**The bytes were never lost.** `store.append_step` wrote the whole observation
to SQLite on the way past. Nothing put them back.

## Question 2 — what does this still REFUSE?

Six refusals, each with its case:

1. **An observation it cannot resolve out of the step store AT EMIT TIME.** Not
   a check deferred to the reader — `distill()` calls the resolver before it
   constructs anything, and a ref with no row behind it yields `None` and the
   turn keeps its full text. `_reading_ledger` telling a run that 45 KB it was
   HOLDING was UNREAD is the measured proof that a block which misrepresents
   what the agent has is worse than the bytes it replaced.
2. **A resolved row that is not the same observation.** The stored observation
   must START WITH the delivered body's opening — `delivered()` truncates from
   the front, so the delivered body is a prefix of what was stored. A ref that
   points at the right step of the wrong run fails this.
3. **`read_file`.** `demote_finished_reads` owns it and its handle is STRICTLY
   STRONGER: `read_file(path, offset)` is a call the MODEL can emit today, and a
   stored-step ref is a call only the harness can make. Downgrading `read_file`
   to my weaker handle to claim a subsumption would lose the run a capability.
4. **A step that FAILED.** Failed tool calls and recovery facts are on the
   preserve list. They are also short, and the attempt ledger already carries
   them. Distilling them buys nothing and risks the one class the ask names.
5. **A figure it did not find VERBATIM in the source.** Nothing in the emitting
   path calls `float()` or formats a number. `conclude.Figure.written` is *the
   string as the engine wrote it* because formatting a float mints a figure
   nobody observed; the same rule binds here, and it binds harder because this
   block is prose the model reads.
6. **A block that is not smaller than what it replaces.** Checked on the
   rendered bytes, not estimated. A "compression" that grows the prompt on a
   dense numeric observation is a regression at exactly the window where it
   hurts most.

## Question 3 — would this exist if the model were better?

**Yes — it is harness, and the strongest available form of harness.** The
window is physical: a perfect model with a 32,000-token window still cannot hold
ninety observations, and `_HISTORY_WINDOW_SHARE` gives history 33% of it. The
conversion is done by code before the model sees a byte — the model is not asked
to be economical, not asked to reference an ID, and cannot opt in or out. This
project has six measured failures of the other approach on its record.

The half that WOULD go away with a better model is the fetch: a model that
reliably re-derives what it needs would not need the ref. It is carried anyway,
because a reference is what makes the block an index rather than a summary.

---

# PART 1 — THE CENSUS, AND THE BLOCKER THAT WAS ALREADY CLEARED

Five of the last nine builders found their brief's premise already met
somewhere. This one found the **blocker** already cleared.

## 1.1 What compresses what, today

| engine | input | what it does | doctrine |
|---|---|---|---|
| `agent_loop.demote_finished_reads` | loop HISTORY (`list[str]`) | `read_file` bodies -> head 400 + tail 200 + every figure + the exact re-read call | verbatim excerpt, no model |
| `agent_loop.history_window` | loop HISTORY | drops whole older turns against a share of the window | a budget, not a count |
| `agent_loop.delivered` | one observation | caps it at `observation_cap(window)` with the cut announced | truncate loudly |
| `agent_loop.compressed_rules` / `compressed_action_schema` | rules + wire schema | narrows to reachable tools | not evidence at all |
| `context_engine.compact_history` | a CHAT transcript (`list[dict]`) | first-sentence collapse **plus a model-written narrative** | paraphrase, model in the loop |
| `context_engine.render_run_digest` | run state | a rendered digest of a run | a report, not a prompt block |
| `extract.summarise_for_context` | a `Document` | document summary | model-side |
| `run_graph._record_step` | one step | nine fields, args truncated at 400, **no observation** | provenance, not context |

**Nothing in that table compresses a non-`read_file` observation.** That is the
hole, and it is the whole hole: `demote` takes the largest single class and
refuses the rest by name.

## 1.2 The blocker BUILD_BUDGET named, and why it is no longer one

`BUILD_BUDGET.md` PART VI, item 1, verbatim:

> *"Closing it needs an addressable store of past observations — the run graph
> already records the steps, and a `read_step(run, index)` capability over it is
> the route. **That is a build, not a tightening.**"*

**The store exists and always has.** `store.append_step` writes the whole step
record into the `steps` table keyed by `(run_id, seq)`, and `_loop_step_record`
puts the observation in it TWICE — once as `stdout`, once inside `agentAction`
(`Step.to_dict` carries `observation` in full; only `args` VALUES are cut at
400). Measured on the live corpus at `797b293`:

```
steps rows                                        16   (from 4 distinct runs)
rows carrying their observation                   16   of 16
rows from which step-{seq}:{tool} is derivable    16   of 16
rows at or over the 1,600-char floor               1   of 16
```

The first probe read a top-level `observation` key and found **0 of 16**, which
is how this ledger nearly recorded "the store is empty". The key is `stdout` /
`agentAction.observation`, and `_observation_of` asks all three rather than
guessing which execution path wrote a row.

**So the route BUILD_BUDGET priced as a build was a RESOLVER, not a store**, and
this module is one file rather than a persistence layer.

## 1.3 What the run graph is NOT

`run_graph._record_step` writes `inputs` (argument values truncated at 400),
`filesRead`, `filesWritten`, `evidence`, cost and status. **It does not write the
observation.** A ref into the run graph would resolve to a step's METADATA, not
its bytes — a link a reader follows and finds nothing at, which is
`BUILD_RESOLVER`'s entire subject. The `steps` table is the right address and
the run graph is not. **No node or edge kind was added**: the 12 and the 7 are
unchanged, and this build needed neither.

## 1.4 What the ask asked for that already exists, and is therefore not rebuilt

The sample output's `metric/value/unit/filters/role/status`, `open_slots` and
`caveats` are **not one new type**:

| slot | where it already lives | does distillation threaten it? |
|---|---|---|
| objective contract, answer-target slots | `objective.ObjectiveContract` | **No** — its own block, rebuilt each turn, bounded |
| filters, exclusions, timeframe | `objective.Constraint` (one type, three views) | **No** — same block |
| units, grouping, output format | `ObjectiveContract.unit/grouping/output_format` | **No** — same block |
| `status` SATISFIED / VIOLATED / **UNCHECKED** | `objective.check` -> `SlotCheck` | **No**, and never re-derived here |
| evidence IDs | `Evidence.ref_id` = `step-{i}:{tool}` | **No** — this module reuses that id space rather than minting one |
| claim/evidence/provenance links | the certification gate, `measured`/`reported`/`reproduced` | **No** |
| failed tool calls, recovery facts | the attempt ledger block + `recovery.py` | **No** — and failed steps are refused outright |
| file paths and hashes | workspace state, reading ledger, `run_graph` digests | **No** — rebuilt each turn |
| **numeric values as written** | **the observation, inside HISTORY** | **YES. This is the one.** |
| `role: "candidate_answer"` | **nowhere — Wave 4 item 7 is NOT BUILT** | reported as `None` |

**Read down that column.** Every preserve-list item except one lives in a block
that is rebuilt from the store every turn and is already bounded. HISTORY is the
only block that ACCUMULATES, because a turn appends one observation and every
later turn re-sends it. So distillation of history can destroy exactly one thing
on the list — the figures — and that is what `figures_in` exists for and what
PART 4 measures.

**Therefore no second typed view was built.** Assembling `ObjectiveContract`,
`SlotCheck`, `Evidence.ref_id` and `conclude.Figure` into a parallel structure
would be a second copy of facts that already have one home — this project's most
expensive and most repeated defect. The ask's structure is served by
`Distilled.to_dict()` carrying `source_ref`, the figures and an absent `role`,
and by the existing types carrying the rest under their own names.

---

# PART 2 — "INDEX, NOT TRUTH", ENFORCED BY SHAPE

**Ten mutants, ten killed.** Every mutation was applied to `distill.py` in the
detached worktree and reverted after each run; the sweep re-ran the suite
afterwards and got the baseline back (33 passed).

| # | mutation | verdict | killed by |
|---|---|---|---|
| M1 | give the block a `middle` field to keep the body "for debugging" | **killed** | `test_no_field_of_the_block_holds_the_withheld_middle` + 2 |
| M2 | add a `content` property so it duck-types `Evidence` | **killed** | `test_the_block_does_not_answer_what_evidence_answers` |
| M3 | `from app.engines.antihallucination import Evidence` | **killed** | `test_this_module_imports_nothing_from_the_grounding_side` |
| M4 | emit the block first, check the store afterwards | **killed** | `test_a_ref_with_nothing_behind_it_is_never_emitted` |
| M5 | trust whatever row the ref landed on | **killed** | `test_a_ref_that_resolves_to_a_different_observation_is_refused` |
| M6 | format each figure through `float()` | **killed** | `test_every_figure_is_a_substring_of_the_source` + 2 |
| M7 | drop the never-bigger check | **killed** | `test_a_body_the_block_would_grow_is_refused` |
| M8 | take `read_file` to claim a subsumption | **killed** | `test_read_file_belongs_to_the_other_compressor`, `test_the_two_compressors_never_touch_the_same_turn` |
| M9 | distil failed steps too | **killed** | `test_a_failed_step_keeps_every_byte` |
| M10 | fill the `role` slot because it is there | **killed** | `test_the_role_slot_is_absent_rather_than_invented` |

## 2.1 TWO OF THOSE TESTS DID NOT WORK, AND THE SWEEP IS WHY I KNOW

Reported because a mutant sweep whose only output is "all killed" has told you
nothing about the sweep.

**M7 SURVIVED the first run.** The never-bigger check had no test at all: every
fixture was comfortably compressible, so nothing exercised the branch. A short,
figure-dense observation is the case — head 400 + tail 200 + the resolver
sentence + up to 1,500 characters of figures exceeds a body only a little over
the 1,600 floor. Without `test_a_body_the_block_would_grow_is_refused`, this
build would have shipped a "compression" that ADDS tokens to a dense numeric
observation — a change that helps at 200k and hurts at 8k, which is a regression
however good the headline is.

**M1 was killed, but not by the test written for it.** That test serialised the
block with `json.dumps` and asked whether the middle was a substring.
`json.dumps` escapes newlines, so a field holding the middle VERBATIM is not a
substring of the dump and the assertion passed on the mutant. It now compares
each field value as its own string, against a probe sentence that occurs exactly
once and in the middle. The two tests beside it caught M1 anyway — which is the
part worth noticing: **without the sweep, a test that proves nothing looks
exactly like a test that proves something.**

## 2.2 The five properties

1. **The block cannot hold what it withheld.** `withheld` is an `int`. There is
   no field of any type that can carry the middle, so a distilled block cannot
   become the place an observation lives. Raw evidence stays in the `steps`
   table, the run graph and the artifacts.
2. **The block does not answer the questions evidence answers.** No `content`,
   `kind`, `can_ground`, `text`, `body`, `middle`, `observation` or `meta`.
   Anything that duck-types `antihallucination.Evidence` gets nothing.
3. **The module cannot name `Evidence`.** It imports `app.store` and the stdlib,
   and an AST scan forbids `antihallucination`, `conclude`, `run_graph`,
   `agent_loop`, `partial_report` and `objective`. X3's fourth property had no
   mutant because it was an absence; this one has M3, because **an absence that
   is never tested is a convention.**
4. **Every figure is a substring of the source.** Nothing in the emitting path
   calls `float()`. `1,204` stays `1,204`, `0.050` stays `0.050`, `-3` keeps its
   sign. That is `conclude.Figure.written`'s rule — the string as the engine
   wrote it — and it binds harder here, because the gate admits a figure into
   prose only if `ledger.numbers()` carries it, and a reformatted figure is one
   the ledger cannot carry.
5. **Nothing emitted here widens what an answer may claim.** The gate reads
   `EvidenceLedger`, not HISTORY. Every character a block keeps was already in
   the window verbatim before this module existed; what changed is which
   characters survive. **The grounding pool is not grown, it is thinned.**

## 2.3 And a sixth, which is an absence with no mutant

`distill.py` contains no string literal equal to any member of
`objective.STATUSES`, asserted against the real tuple so the list cannot drift
(`test_the_module_computes_no_notion_of_relevance`). A block therefore cannot
carry a verdict of its own. **Relevance is `objective.check`'s, and UNCHECKED is
first-class there; a second notion of "does this answer the question" is the
defect the objective contract was built to end.**

---

# PART 3 — EVERY `source_ref` RESOLVES, AND IT RESOLVES BEFORE THE BLOCK EXISTS

The refusal is at CONSTRUCTION, not at read time: `distil()` calls the resolver
and returns `None` before anything is built, so an unresolvable ref cannot exist
inside a returned object even briefly.

Two checks, not one:

* **the ref has a row** — `resolve(run_id, ref)` is not `None`;
* **the row is THIS observation** — the stored text STARTS WITH the delivered
  body's opening. `delivered()` truncates from the front and appends a marker,
  so the delivered body is a prefix of what was stored. A ref that names the
  right seq of the wrong run fails here. Equality would refuse every capped
  observation, which is most of them.

**Measured over the 13 artifacts at all four windows** (`verify_distill.py`, in
the detached worktree at `797b293` + this builder's two files):

```
blocks emitted            73
refs that resolved        73   (ALL)
answer figures checked   444
answer figures LOST        0
tools distilled   profile_dataset 39 · transform_data 16 · rank_signals 7
                  · inspect_rows 7 · test_hypothesis 4      (read_file: 0)
```

Each block's own promise was additionally asserted against the store it names:
`stored.startswith(block.head)` held for all 73.

**The figure check is BUILD_BUDGET PART IV's replay, re-run for this
compressor**: take each artifact's OWN final answer, pull out every figure, and
require that a figure reachable in the uncompressed history is still reachable
after `demote_finished_reads` AND `distil_history` have both run. 444 figures, 0
lost, at 8k, 32k, 131k and 200k.

And the id space is not new. `step-{seq}:{tool}` is exactly what the loop stamps
on the evidence it admits (`ref_id=f"step-{i}:{tool}"`), so a block and the
evidence beside it name a step the same way. **A second address for the same
step is how a citation comes to point at nothing.**

---

# PART 4 — THE MEASURED RETURN, BOTH SIDES IDENTICAL

**HOW.** One script (`measure_distill.py`), three passes over the SAME 13
artifacts with the SAME real functions — `delivered`, `observation_cap`,
`history_window`, `demote_finished_reads`, `estimate_tokens` — differing only by
which compressors run:

```
none     history -> history_window(w)
demote   history -> history_window(w) -> demote_finished_reads
both     history -> history_window(w) -> demote_finished_reads -> distil_history
```

**WINDOW FIRST, THEN COMPACT, on every side.** BUILD_BUDGET PART I.2 measured
the other order at turn 10 of an 8,000-token run as **1,400 tokens WORSE**,
because freed room refilled with turns the budget walk would have dropped. The
turn set here is byte-for-byte the one the run would have had anyway.

`distil_history`'s resolver is the artifact's own full observations — which is
precisely what `append_step` writes — so no row is invented and a step whose
observation was not recorded resolves to `None` and is refused.

Mean prompt-history tokens per turn, turns 2..N of every artifact with 3+ steps
(**88 turns**, 12 of the 13 artifacts; `dabstep_1` has one step and
`dabstep_72` two, so neither has a compressible turn):

```
window      cap    turns    raw    +demote    +both   demote saves  DISTIL SAVES  worst turn     %
  8,000   6,000       88  2,308      1,973    1,631            336           342           0  17.3%
 32,000   7,040       88  4,999      3,762    2,381          1,236         1,381       1,169  36.7%
131,000  28,820       88 10,726      5,667    4,285          5,059         1,381       1,169  24.4%
200,000  40,000       88 12,631      6,439    5,057          6,193         1,381       1,169  21.5%
```

By the LAST turn of each run, where accumulated history is largest:

```
window        8,000    32,000   131,000   200,000
distil          223     1,683     1,683     1,683   tokens returned
demote          340     2,007     8,454    10,720
```

**"worst turn" is the SMALLEST saving over the 88 turns, and it is never
negative at any window.** 342 tokens better at 8k and 1,381 at 200k, never worse
anywhere — the `observation_cap` regression test the brief sets.

## 4.1 The saving PLATEAUS above 32k, and that is the honest shape of it

`demote`'s saving scales with the cap (336 -> 6,193) because `read_file`
observations are enormous: **118,938 characters mean** across the 23 reads in
this corpus, so a bigger cap hands it more to take. **The distiller's does not
scale** (1,381 at 32k, 131k and 200k, identically), because the observations it
takes are already under the cap at 7,040:

```
tool               steps   obs chars    mean
read_file             23   2,735,578  118,938   <- demote's, not mine
profile_dataset       15      89,204    5,946
transform_data        23      25,866    1,124
run_python            17      22,989    1,352
inspect_rows           9      12,748    1,416
search_files           8       7,805      975
rank_signals           2       4,930    2,465
test_hypothesis        2       3,539    1,769
record_hypothesis      3       1,621      540
screen_leakage        11       3,568      324
```

Raising the cap gives the distiller nothing more to withhold, so its return is
**cap-independent above 32k and a pure function of how many older turns the
window keeps**. At 8k the window keeps only three turns (the
`_HISTORY_MIN_TURNS` floor), so exactly one turn is ever distillable and the
saving is 342 rather than 1,381 — the same shape BUILD_BUDGET reported for
demote, for the same reason, and the governor again helps least where the window
is tightest.

## 4.2 THE 8k CLAIM IS NOT MADE

The brief's own correction is confirmed and repeated here: **this does not make
an 8k model able to run Labrynn.** Fixed overhead is 11,837 tokens with only the
five always-reachable tools and the evidence remainder is already 0 at every
reachability set. The 342 tokens/turn above are returned to a budget that is
already zero. They are real and they are not a rescue; the 8k rescue is Wave 5
items 2 and 6, and BUILD_LEDGER has since measured item 6's trigger frequency at
**zero** because the FLOOR set misses by the same 3,837.

## 4.3 What the 87-run corpus could and could not contribute

Stated rather than quietly folded into the headline. The corpus is **87 runs /
1,304 nodes**, but its `steps` table holds **16 rows from 4 runs**, of which
**one** is at or over the 1,600-character floor. The agent path's `on_step`
callback — the thing that calls `append_step` — fires only through the API, so
most of the 87 runs are recorded in the run graph and not in `steps`.

So the corpus validated the RESOLVER (16 of 16 rows yield a ref and an
observation through `_ref_of` / `_observation_of`, against production rows
neither function was written against) and contributed **nothing** to the token
figures, all of which come from the 13 artifacts. The corpus was read only, and
reads **87 / 1,304 / 78** unchanged at the end of this work.

---

# PART 5 — COMPOSITION WITH `demote_finished_reads`, WITHOUT DOUBLE-COUNTING

## 5.1 It does not subsume it, and the reason is a capability, not caution

`demote_finished_reads` hands `read_file` a handle **the MODEL can emit**:
`read_file(path=..., offset=N)`, with `_reading_ledger` reprinting that span on
every turn. This module can hand back only a store address, and **there is no
`read_step(run, seq)` capability today** — `capabilities.py` is not mine and the
wiring for it is in PART 8.

Taking `read_file` here to claim one engine would replace the stronger handle
with the weaker one. That is a downgrade wearing a merge's clothes, and M8 is the
mutant that catches anyone doing it later.

## 5.2 So they are DISJOINT BY CONSTRUCTION, which is what makes the numbers add

`NOT_OURS = frozenset({"read_file"})`. One line, and
`test_the_two_compressors_never_touch_the_same_turn` runs the real
`demote_finished_reads` and the real `distil_history` over one six-turn history
and asserts:

* the set of turns each CHANGED is disjoint;
* the blocks emitted are exactly `{profile_dataset, run_python}`;
* **composing them in either order produces identical bytes**, so the loop may
  call them on one line and the order is not a hidden decision.

That last one is why PART 4 can subtract: the `both` pass is `demote` then
`distil`, so `both - demote` is the distiller alone and demote's saving is never
counted twice. The columns are printed side by side for exactly that reason.

## 5.3 WHICH CASES EACH TAKES

| | `demote_finished_reads` | `distil_history` |
|---|---|---|
| tools | `read_file` only | everything else that grounds or observes |
| measured in this corpus | 23 steps, 2.7 M chars | 73 blocks over 5 tools |
| the handle | a call the MODEL can emit | a row the HARNESS can read |
| why the handle is valid | `offset` addresses identical bytes | the bytes were written down |
| refuses | any tool whose re-issue is not byte-deterministic | any ref with no row, or a row that is not this observation |
| refuses | a file a LATER step wrote | a FAILED step |

## 5.4 The duplicate that is real, named rather than hidden

The head/tail/figures rendering now exists twice: `agent_loop._withheld_figures`
+ `demote_finished_reads`, and `distill.figures_in` + `Distilled.render`. Two
engines compressing the same history differently is the defect this project has
found at least nine times in two days, and I am not going to pretend a disjoint
tool set makes it not one.

**It lives here so that it can be ONE.** The constants are deliberately the same
numbers (400 / 200 / 1,600 / 1,500), `figures_in` returns `(kept, dropped)` so a
caller can render its own sentence, and PART 8 writes out the four-line
replacement that reduces `_withheld_figures` to a call into this module. That
edit belongs to whoever owns `agent_loop.py`; it was not made here because
`agent_loop.py` is BUILDER-Y1's this wave and a merge conflict in the loop is
worse than a named duplicate.

---

# PART 6 — GATE 2, TWO DOMAINS SHARING NO VOCABULARY

* a **wind-turbine gearbox** vibration log — nacelle, bearing, rpm, torque, sweep
* a **tattoo studio's pigment batch** register — pigment, needle, ink, lot, batch

Neither appears in the twenty pairs the brief excludes, and they share no noun.
Same operation, different words: **13 of the 33 tests run in both**, including
every structural claim — no field holds the middle, no evidence attribute, an
unresolvable ref is refused, a wrong row is refused, the figures are the strings
the source wrote, the block is smaller, a failed step keeps every byte,
`read_file` is not ours, `role` is absent.

The figures are the same three shapes in both fixtures, because they are shapes
rather than values: **`1,204`** (grouped thousands — `1204` fails),
**`0.050`** (trailing zero — `0.05` fails), **`-3`** (sign kept). A reformatter
destroys all three in both domains, which is what M6 demonstrated.

**And Gate 2 on the measurement, not only on the assertions:** PART 4's 88 turns
span five tools over 13 unrelated questions, and the per-turn return is
identical to the token (1,381 / 1,169) at 32k, 131k and 200k. The saving is a
property of the operation, not of the nouns.

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed** (Gate 1).

---

# PART 7 — WHAT MUST NEVER BE DISTILLED

Asked for explicitly. Six, and the first three are enforced by the code:

1. **THE NEWEST TWO TURNS.** The newest is what the next decision reacts to and
   the one before it is what gave the model the idea. A selector that touches
   them is not a budget governor, it is amnesia — and amnesia costs a step,
   which `observation_cap`'s own docstring prices as the expensive unit here.
2. **A FAILED STEP.** Failed tool calls and recovery facts are on the preserve
   list; they are short; the attempt ledger already carries them; and the one
   class the ask warns about is misrepresenting what the agent knows about its
   own failures. Refused outright (M9).
3. **ANY OBSERVATION WHOSE REF DOES NOT RESOLVE, OR RESOLVES TO SOMETHING
   ELSE.** No row, no block (M4). Wrong row, no block (M5). `_reading_ledger`
   telling a run that 45 KB it was HOLDING was UNREAD is what this refusal is
   paying for.
4. **THE BLOCKS THAT DO NOT ACCUMULATE.** The objective contract, the
   answer-target slots, the attempt ledger, the reading ledger, `MEASURED SO
   FAR`, the workspace state, the affordances, the handoff. Every one is rebuilt
   from the store each turn and is already bounded; compressing a bounded block
   spends complexity to save nothing, and it is where eight of the ten
   preserve-list items live. **This module is pointed at HISTORY and nothing
   else.**
5. **ANYTHING A CLAIM CITES.** `EvidenceLedger` is the pool the gate reads and
   this module cannot reach it, cannot name `Evidence`, and adds no number to
   the world that was not already a substring of an observation. A distilled
   block is never the thing a citation resolves to.
6. **THE STORE ITSELF.** `observations()` builds its dict inside one
   `distil_history` call and drops it. There is no cache, no second table, no
   copy of the bytes anywhere in this module's process state. Raw evidence
   remains in SQLite, the run graph and the artifacts, exactly as the boundary
   says, and if `distill.py` is deleted the only thing lost is window.

**And one thing that is NOT on this list although it looks like it should be:**
`profile_dataset`. It is 39 of the 73 blocks — the single largest class — and
distilling it is safe for the same reason `read_file` was: the profile's own
figures are the thing worth keeping, `figures_in` keeps all of them, and the
full profile is a row away. It is not refused merely because it grounds.

---

# PART 8 — THE WIRING, VERBATIM

## 8.1 For BUILDER-Y1, who holds `agent_loop.py` and `prompt_compiler.py`

**ONE LINE**, in `_next_action`, immediately after the existing demote call
(`agent_loop.py:10486-10488` at `797b293`). Window first, then demote, then
this — the order is the measurement, not a preference:

```python
        _kept_turns, handing_off = history_window(history, self._window_tokens())
        _kept_turns, _demoted_reads = demote_finished_reads(
            _kept_turns, self._steps_so_far, self._delivered_bodies)
        # EVERY OTHER TOOL'S OLDER OBSERVATIONS, as an index into the step store.
        # `read_file` is already gone above and `distill.NOT_OURS` keeps this off
        # it, so the two never touch the same turn. Nothing is added to the
        # rules, the schema or the wire format. `_distilled` carries the
        # `source_ref`s for anything that wants the structured form; the prompt
        # itself only ever sees `_kept_turns`.
        _kept_turns, _distilled = distill.distil_history(
            _kept_turns, self._steps_so_far, self._delivered_bodies, self.run_id)
```

plus `from app.engines import distill` at the top. **Do not import
`agent_loop` from `distill`** — the dependency runs one way, which is why
`figures_in` lives in `distill` and not the reverse.

**"The compiler pulls distilled blocks, not the raw transcript" is then already
true** and needs no change in `prompt_compiler.py`: the HISTORY `Section`
`_next_action` hands to `compile_prompt` is built from `_kept_turns`, which is
now the distilled list. A separate compiler-side pull would be a second place
the decision lives.

**The fail-closed case, stated so it is not a surprise.** `distil_history`
resolves against `store.run_steps(self.run_id)`, which is populated by
`workflows.py::on_step` -> `store.append_step`. An `AgentLoop` driven WITHOUT
that callback has no rows, every ref refuses, and the history comes back
byte-identical to today. That is a refusal, not a corruption — but if you want
the saving on a loop driven directly, pass the in-memory resolver:

```python
            resolver={f"step-{s.index}:{s.tool}": s.observation
                      for s in self._steps_so_far}.get
```

which resolves at emit time exactly as the store does, and is correct but not
durable — a later partial report or a resumed run cannot follow those refs.
Prefer the store.

## 8.2 The de-duplication, for whoever owns `agent_loop.py` after this wave

`_withheld_figures` and `distill.figures_in` are the same function. Replace the
body of the former:

```python
def _withheld_figures(middle: str, shown: str) -> str:
    figures, over = distill.figures_in(middle, shown)
    return distill._figure_sentence(figures, over)
```

and delete `_FIGURE` and `_DIGEST_FIGURES_CHARS` from `agent_loop.py`.
**Verify by sha256 of the rendered prompt over five turn shapes before and
after**, as the compiler hoist was verified — the constants are identical, so
the bytes should be too, and if they are not, the difference is the finding.

## 8.3 For whoever owns `capabilities.py` — `read_step`, NOT BUILT HERE

The one thing that would make a distilled ref fetchable BY THE MODEL:

```python
# read_step(run_id, seq) -> the observation that step produced, verbatim.
# `distill.resolve(run_id, f"step-{seq}:{tool}")` is the whole implementation;
# the store call is already there and already scoped by run.
```

**It was not built, and the reason is frequency, not scope.** Nothing measures
how often a run would benefit from re-reading an old observation, and LOOP's
rule outranks the other three gates: a capability justified by intuition is a
benchmark-specific fix. The block is designed so the common case needs no fetch
at all — the excerpt plus every figure — exactly as `demote`'s is. Build it when
something counts the re-reads.

---

# PART 9 — TEST STATE AT HANDOFF

* `tests/test_a_distilled_block_is_an_index_not_a_source.py` — **33 passed**,
  run four times (main tree and worktree).
* `tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed**
  (Gate 1).
* `pytest tests/ -k "budget or window or history or compress or prompt or
  distill or compact"` — **428 passed, 1 failed, 1 xfailed** in 192 s.

  The one failure is **pre-existing and not mine**, and is the one the brief
  named:

  ```
  FAILED tests/test_prompt_compression.py::test_every_schema_property_survives_compression
  KeyError: 'type'  (tests/test_prompt_compression.py:490)
  ```

* Run corpus at the end of this work: **87 runs / 1,304 nodes / 78 projects**,
  unchanged. Nothing was replayed and nothing was generated; `WORKSPACE_ROOT`
  was repointed at a temp directory for every worktree invocation, and the
  suite's own session fixture covers the main tree.
* **No model was called.** `distill.py` calls no provider and has no code path
  that could — which is the ask's own "not an LLM summary blob" made structural,
  and it is also why the mock-LLM trap could not touch these numbers. Token
  counts come from `estimate_tokens` over real prompt text; test results come
  from pytest. Neither can be faked by a mock, and they are the only two kinds
  of measurement in this file.

---

# PART 10 — WHAT THIS STILL CANNOT DO

1. **The model cannot follow a `source_ref`.** There is no `read_step`
   capability (PART 8.3). The ref is true, resolvable and durable, and today
   only the harness can act on it. `demote`'s `read_file` handle is the one the
   model can use, which is why it was not taken.
2. **It compresses HISTORY and nothing else.** Old turns, long tool
   observations, dataset profiles: yes. Document chunks, evidence-graph
   neighbourhoods, open obligations, prior hypotheses and verdicts: **no** —
   they are in blocks that do not accumulate (PART 7.4), and compressing a
   bounded block is complexity for nothing. Six of the ask's nine inputs are
   covered; the other three were measured to be the wrong target.
3. **Figures only, and capped at 1,500 characters.** A demoted observation whose
   load-bearing content is a COLUMN NAME or a term of art in the middle keeps it
   only if it falls in the first 400 or last 200 characters. Inherited verbatim
   from `demote`, measured the same way, and not improved.
4. **The saving does not scale with the window** (PART 4.1). Above 32k it is
   flat at 1,381 tokens/turn on this corpus. A corpus with larger non-`read_file`
   observations would see more; this one does not, and projecting from it would
   be the kind of claim this project has been wrong about seven times.
5. **13 artifacts and 88 turns is not a population.** Three tasks is this
   system's measured noise floor for CORRECTNESS. These are deterministic byte
   counts over fixed inputs, so the noise floor does not apply to them — but the
   MIX of tools in those 13 runs does determine the headline, and a different
   mix moves it.
6. **The duplicate rendering is still two copies** (PART 5.4). It is one edit
   away from being one, and the edit is written out.
