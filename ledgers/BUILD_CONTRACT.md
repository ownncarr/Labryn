# BUILD_CONTRACT.md — BUILDER-W10: Wave 3 item 5, Engine Output Contracts

**Code under test: `af057ec` (HEAD at the start of this round). Every test
measurement was taken in a detached worktree (`git worktree add --detach`,
removed after). No `git stash` / `checkout --` / `restore`, and no junction,
symlink or hardlink anywhere near `backend/.venv`, at any point.
`agent_loop.py`, `run_graph.py`, `antihallucination.py`, `capabilities.py`,
`recovery.py`, `app/llm/*`, `app/api/*`, `frontend/*` and `scripts/*` were READ
and never written.**

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Committed on its own, before `Declaration` existed, so the ordering is in
`git log` rather than asserted here. Not edited afterwards.)*

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence contains no benchmark noun:

> *"Your report shows me a verdict and a sentence. My reviewer asked two
> questions about it — what kind of evidence is that resting on, and which of my
> claims does it license — and the only way I could answer either was to open
> your source code and find out which engine wrote it."*

The workflow is any product whose outputs are assembled by a SECOND reader: a
report builder, a sufficiency gate, a run inspector, a router. A consumer that
has to know WHICH ENGINE produced an output in order to interpret it is not
composable — every new consumer grows the same per-engine switch, and the
switches drift. This codebase has already paid that bill twice in one file:
`run_health` and `run_graph` both read `gate["blocking"]`, a key the producer
has never emitted, in modules written a day apart.

**2. What does this still REFUSE?**

Five refusals, and the last two are the ones that matter most:

* **It refuses to DECLARE a claim kind the judge did not actually ground.** The
  declaration is MEASURED from `Conclusion.survives(ledger)` — the same
  `AntiHallucinationEngine.check` the model's own answer faces — and lists the
  kinds of the verdicts that came back GROUNDED. It is never an author's
  assertion of what an engine "should" support. An output whose statement is
  empty declares NO claim types, which is the honest answer and not a bug.
* **It refuses to declare an evidence type from a table keyed on its own name.**
  The kind comes from `ledger.by_ref(verdict.supporting_ref).kind` — the edge,
  traversed. A `ConclusionKind.STATISTICAL_TEST` whose statement was in fact
  grounded on a dataset profile declares `dataset_profile`, because that is what
  the judge cited.
* **It refuses to mint a single figure or a single sentence.** `Declaration`
  computes no prose. It reports `verdict` (already quoted from the producing
  engine) and `caveats` (already quoted) and adds nothing to either.
* **It refuses to carry a next recommended capability as a VALUE.** Two
  producers for that already exist at run level and a third would be the
  second-opinion defect this project keeps paying for. The field carries the
  ADDRESS of the producer that owns it, together with the accuracy that producer
  was measured at — a pointer a composer can follow, never an instruction it can
  obey.
* **It refuses to re-expose `answerable` per output.** `Sufficiency.answerable`
  stays where BUILDER-W9 put it: run level, and a VETO. `if not answerable:
  refuse` is supported; `if answerable: finish` is not, and republishing it as a
  positive per-output signal is exactly how that refusal would be undone. The
  field carries the address and the direction, not the bool.

**3. Would this exist if the model were better?**

Yes. Which claim kinds an output licenses is a joint property of the LEDGER and
the JUDGE, both of which the harness owns and neither of which the model can
see; a model asked to declare it would be grading its own homework against
evidence it only ever meets through its own summary of it. A better model writes
better prose and still cannot tell a reader whether the sentence it just wrote
rests on a dataset profile or on a statistical test. Both halves are harness,
and both REMOVE an LLM dependence rather than adding one.

---

## 2. THE CENSUS — FIVE OF SIX ALREADY EXISTED, AND THE SIXTH IS TWO FIELDS

The brief predicted four of six. **It was five of six, counting producers rather
than fields**, and the one genuinely missing item was two fields, not one. Every
row below names the type the field lives on and the builder who put it there.

| # | the field the item asks for | exists? | on what type | produced by |
|---|---|---|---|---|
| 1 | **evidence type** | **YES, twice, at two levels** | `Step.grounding_kind` -> graph `step.attrs.evidence` (an `EvidenceKind`, per TOOL, from `_GROUNDING_TOOLS`, `agent_loop.py:1017`); and `ConclusionKind` (per conclusion, five values) | the loop / BUILDER-W3 |
| 2 | **claim types supported** | **PARTLY — the map exists, keyed the other way** | `_CLAIM_ROUTES: dict[ClaimKind, str]`, `agent_loop.py:1263`: for each claim kind, the capability that would ground it. Nothing declares the inverse per output, and the map is PROSE, so it cannot be inverted mechanically | the loop |
| 3 | **primary result** | **YES** | `Conclusion.verdict`, a string QUOTED out of the producing engine's own result dict, plus `statement` for the prose form | BUILDER-W3 |
| 4 | **caveats** | **YES** | `Conclusion.caveats`, quoted from the producing engine | BUILDER-W3 |
| 5 | **next recommended capability** | **YES, twice, and both at RUN level** | `AgentLoop._route` (live, inside the turn, from the filed plan); `partial_report.next_action` (post-mortem, out of the graph) | BUILDER-W8 / BUILDER-W4 |
| 6 | **whether enough exists to answer** | **YES, at RUN level, as a VETO** | `conclude.sufficiency(...) -> Sufficiency(answerable, statable, unresolved)` | BUILDER-W9 |

`Conclusion` also already carries `figures` (label/written/role), `relation`,
`settled` and `refs`, with `.to_dict()` (eight keys, identical per kind) and
`.survives(ledger)`. **The brief's instruction not to create a parallel contract
is the correct one and this round obeys it: `to_dict()` still emits exactly its
eight keys, and the test that asserts so is BUILDER-W3's, unchanged.**

### 2a. WHAT WAS ACTUALLY MISSING, AND IT IS TWO FIELDS ON ONE TYPE

Rows 1 and 2 are the only two a *composer* cannot get. Both are stated
per-TOOL, in tables that live in `agent_loop.py`, and neither is attached to
the thing a composer actually holds — an output. A consumer with five outputs
from five engines has no way to ask "what does this rest on" or "what may I say
on the strength of it" without a `kind ==` switch and an import of the
producing engine. That switch is this codebase's most expensive recurring
defect: `run_health` and `run_graph`, written a day apart, both read
`gate["blocking"]` — a key the producer has never emitted.

Rows 5 and 6 are NOT missing and must not be moved. Both are measured
positions, taken by other builders, and re-deriving either per output would be
the second-opinion defect. §5 states what this round does with them instead.

---

## 3. FREQUENCY, MEASURED, BEFORE CAPABILITY — WHICH ENGINES ACTUALLY RUN

Both surviving corpora, both denominators named. The ~255-run corpus is gone
(`ROADMAP.md`); nothing below is derived from it.

**CORPUS A — the run graph at `backend/.labrynn/labrynn.db`,** W6's rebuild:
85 runs, 1,204 nodes, 303 tool calls.

```
tool                    calls   ok  runs        tool               calls  ok  runs
transform_data             77   49    37        map_relationships     17   0     7
profile_dataset            76   51    61        list_files             9   9     6
run_python                 41   31    16        fetch_source           2   0     2
rank_signals               31   16    11        read_file              2   1     2
inspect_rows               30   24    12        search_files           1   1     1
screen_leakage             17   15    16
```

**CORPUS B — `scripts/benchmarks/qa_log.jsonl`, the 52 pre-existing rows**
(`benchmark != "harness"`; the file is 130 lines):

```
transform_data 73 steps / 27 runs   read_file 62/30   profile_dataset 43/41
screen_leakage 37/36                run_python 26/17  record_hypothesis 18/17
test_hypothesis 16/13               inspect_rows 13/11  search_files 12/7
map_relationships 8/8               rank_signals 6/6  list_files 4/4  web_search 2/1
```

**NOT ONE of the five engines the conclusion contract adapts appears in corpus
A.** `reproduce` 0, `attest`/`restore` 0, any sensitivity tool 0, `train_model`
(and therefore `walkforward`) 0, `test_hypothesis` 0 — and `test_hypothesis` is
16 steps in 13 of the 52 runs of corpus B, so it is a real capability that
simply did not fire in the rebuilt sweep.

**So the engines that run are EVIDENCE producers, not VERDICT producers**, and
"primary result" is not a field they have. That is the measurement that decides
§6.

### 3a. THE FIRST FIELD IS DECLARED FOR TEN TOOLS AND ARRIVES EMPTY

```
step nodes in corpus A carrying an evidence kind ....... 0 of 303
```

`_GROUNDING_TOOLS` declares an `EvidenceKind` for ten of the eleven tools above,
and **every one of the 303 recorded steps carries `evidence: ""`.** The cause is
on the record and is not mine: `save_run_graph` writes a node's `attrs` once, by
the first observation, and `record_agent_step` was called ~200 lines before
`step.grounding_kind` was assigned. **It was fixed at HEAD, in `af057ec`, AFTER
this corpus was built (corpus timestamps 2026-09-20 04:55-05:27; the fix is the
same day's router commit).** So the 0 of 303 is a true measurement of a defect
that is now closed, there is no post-fix corpus to confirm the field populates,
and **anyone quoting "0 of 303" must quote the fix with it.**

This matters for item 5 more than it looks: the first of the six fields was
declared, for every live engine, in a table, and it died before the reader — the
finding three Wave 3 builders reached independently, arriving again.

### 3b. WHO ACTUALLY CALLS THE CONTRACT TODAY

Measured over every `.py` in `app/` at HEAD, comment lines excluded:

```
conclude.from_robustness .............. 1 call site   agent_loop.py:6199
conclude.from_statistical_test ........ 0
conclude.from_reproduction ............ 0
conclude.from_attestation ............. 0
conclude.from_adjudication ............ 0   (the four `from_adjudication` hits in
                                             app/ are `program.from_adjudication`,
                                             a different function in a different
                                             module)
conclude.sufficiency() ................ 0
partial_report.build(conclusions=...) . 0   -- it IS called, at agent_loop.py:6250,
                                             with project_id and run_id only
```

**And the one live call site takes `.statement` and discards the rest.** So in
production today the contract's other seven fields reach no reader at all, and
the run-level composers that exist to read them — `partial_report.build` and
`conclude.sufficiency` — are called with nothing and never called respectively.

**This is the real state of item 5, and it is not a missing contract.** It is a
complete contract with one live producer, no live consumer, and every missing
call in `agent_loop.py` — the file three builders in a row have been told not to
touch. §7 writes those calls out verbatim, as W3, W4 and W9 each did before me.

---

## 4. WHAT WAS BUILT: TWO FIELDS, BOTH MEASURED FROM THE JUDGE

`app/engines/conclude.py`, **+168 / -0. Purely additive: zero lines deleted.**

```python
Conclusion.declares(ledger) -> Declaration          # and declaration_of(c, ledger)

Declaration(evidence, supports, result, caveats, next_capability, answerable)

  evidence         MEASURED  the EvidenceKinds the judge CITED when it grounded
                             this output's own sentence, reached through
                             ledger.by_ref(verdict.supporting_ref)
  supports         MEASURED  the ClaimKinds the judge returned GROUNDED for it
  result           QUOTED    Conclusion.verdict, unchanged
  caveats          QUOTED    Conclusion.caveats, unchanged and unfiltered
  next_capability  ADDRESS   agent_loop.AgentLoop._route, + its 42.9% accuracy
  answerable       ADDRESS   conclude.sufficiency(...).answerable, + its direction

  .to_dict()       six keys, identical for every kind
```

**A ledger is REQUIRED, and that is the contract rather than an inconvenience.**
The two new fields are not properties of the conclusion alone: they are what the
judge said when it read this conclusion's sentence against this run's evidence.
`to_dict()` has no ledger, so it *cannot* carry them — which is the architectural
reason the payload stays at eight keys rather than a workaround for a test.

**Why MEASURED and not DECLARED.** The obvious implementation is a table from
`ConclusionKind` to an `EvidenceKind` and a set of `ClaimKind`s. It would be
wrong in the direction that flatters the producer: a `statistical_test`
conclusion whose sentence the gate actually grounded on a dataset profile would
declare `statistical_test`. `test_the_evidence_declared_is_traversed_and_not_
read_off_the_output_s_own_kind` is the pin — two conclusions of DIFFERENT kinds
grounded on the SAME observation must declare the SAME evidence, and the table
implementation gives two answers.

It is also the rule this module already lives by, one layer out: `carried()`
uses *the judge's own predicate over the judge's own pool*, and a second, looser
copy of a judgement is where the disagreement starts.

**Degradation is PER ITEM.** An address the ledger cannot resolve costs that one
evidence kind and nothing else; the claim kinds the judge did ground still
travel. Both fields only ever UNDER-report, and they under-report independently.
Mutant 9 is that line.

### 4a. WHAT THE DECLARATIONS ACTUALLY SAY, MEASURED IN BOTH DOMAINS

```
                   gate on the statement          declaration
kind              claims block cert     evidence                             supports
statistical_test      3    0   True     dataset_profile, statistical_test     numeric
robustness            2    0   True     statistical_test                      numeric
reproduction          2    0   True     external_source, result_block         numeric
attestation           0    0   False    (none)                                (none)
adjudication          4    0   True     statistical_test                      numeric
```

Identical in the saltworks and the puppet theatre, and it is worth reading what
it admits: **`supports` is `numeric` and nothing else, for four of the five
kinds.** Every clause the five adapters build is a figure clause, so a numeric
claim is the only kind any of them licenses today. A composer hoping to find an
output that licenses a relational or temporal claim finds none, and that is TRUE
rather than a hole in the declaration — §8 item 2.

The attestation declares nothing, and that is the honest empty case: its
statement keeps the hash out of the prose on purpose, so the judge extracts no
claim, so there is nothing to declare. Silence declared as silence.

---

## 5. THE TWO HARD FIELDS: AN ADDRESS EACH, AND THE VETO IS INTACT

### 5a. "Next recommended capability" — 42.9%, and therefore a pointer

BUILDER-W8 measured the route over 85 runs / 301 turns of corpus A: it was the
tool the run called next on **91 of 212 turns = 42.9%**, and a constraint built
on it would have overruled the run on the other **57.1%**. The brief's
instruction is to route to `agent_loop._route` rather than compute a second
opinion, and **a conclusion cannot call it**: `_route` reads the filed plan and
the set of capabilities reachable THIS TURN, and an engine output holds neither.
A function computed without them would not be a worse router, it would be a
different function wearing the router's name.

So the field carries the producer's address **and the accuracy, in the same
string**, because the number is the reason the field is a pointer. Pinned:
`test_the_next_capability_is_an_address_with_its_accuracy_never_a_capability_
name` asserts `42.9%` and `_route` are both in it and that it is not a bare
dispatchable token. Mutant 6 — the field becomes `"profile_dataset"` — is killed.

### 5b. "Whether enough exists to answer" — the veto, preserved, and proved

`Sufficiency.answerable` is published as necessary for finishing and never
sufficient, on two measurements (36 steps against a budget of 8; the strong
model's one correct step being an honest refusal). **This round does not move
it.** Four proofs, in ascending order of strength:

1. **The diff.** `app/engines/conclude.py` is **+168 / -0**. Zero lines deleted,
   so `sufficiency()`, `Sufficiency` and `Note` are byte-identical.
   `antihallucination.py` and `partial_report.py` have a **zero-line diff**.
2. **No bool exists to branch on.** `Declaration.answerable` is a string
   carrying the direction in the imperative — `if not answerable: refuse` is
   supported, `if answerable: finish` is NOT — and
   `test_whether_enough_exists_to_answer_is_never_a_bool_on_an_engine_output`
   asserts that no value anywhere in `Declaration.to_dict()` is a bool.
3. **The behaviour is re-measured, not assumed.**
   `test_the_sufficiency_veto_still_computes_exactly_what_it_computed_before`
   drives the real function: a certifiable statement gives `answerable True`, a
   conclusion that states nothing gives `False`, no conclusions gives `False`
   with a non-empty `unresolved`.
4. **Mutant 5** turns the field into `True` and is killed in both domains.

---

## 6. THE SIXTH ADAPTER I DID NOT WRITE, AND THE MEASUREMENT THAT DECIDED IT

The brief's rule — *adopting the N engines that do not implement it is the work*
— was applied to the measured list in §3, and the intersection is empty. Stated
per engine rather than in the aggregate, because the aggregate hides the one
close call:

| engine | runs (A) | has a terminal word to QUOTE? | verdict |
|---|---|---|---|
| `profile_dataset` | 61 | no — a profile is evidence, not a conclusion | no adapter |
| `transform_data` | 37 | no — a table | no adapter |
| `run_python` | 16 | no | no adapter |
| `inspect_rows` | 12 | no | no adapter |
| `rank_signals` | 11 | no — an ordering, and `SUPERLATIVE`'s judge already owns what may be said off one | no adapter |
| `map_relationships` | 7 | no — and 0 of 17 calls succeeded | no adapter |
| **`screen_leakage`** | **16 (A) / 36 of 52 (B)** | **almost** — see below | **DECLINED, with the reason** |
| `reproduce` / `attest` / sensitivity / `walkforward` | **0** | yes | already adapted |

**`screen_leakage` is the close call and it is worth the paragraph.** It is the
highest-frequency engine in this codebase whose output is a judgement rather
than a measurement — 36 of the 52 runs in corpus B — and a wrong leakage
conclusion is the most expensive output this product can emit, in its own
docstring's words: *"a real, reproducible, spectacular, worthless number"*. Its
result carries `flags[].severity`, an enum of the engine's own
(`quarantine` / `advisory`), which is quotable.

**It was declined because the case a reader most needs stated is the one the
engine has no word for.** A screen that flags nothing is exactly the result that
licenses going on to model the data, and `screen_leakage` returns no term for
it — `flags: []` and nothing else. An adapter would therefore have to MINT the
clean verdict, and it would be loudest precisely where the engine is silent.
Minting a verdict is the one thing `conclude.py` exists not to do, and its own
header says why: a fact written in two places, one the truth and one what the
system acts on.

**What would have to land first, in order:** a terminal word in
`screen_leakage`'s own return, beside `flags`. That is a change to a producing
engine's contract, it changes what the model is shown, and it therefore needs
its own evidence round — the same shape and the same order as the hash extractor
and the missing `EvidenceKind` that BUILDER-S1 and BUILDER-W3 both declined.

---

## 7. THE WIRING, VERBATIM, FOR WHOEVER HOLDS `agent_loop.py`

I did not open `agent_loop.py` to write. §3b is the measurement that these two
edits are the whole of item 5's remaining distance, and they are additive:
nothing existing changes value.

**EDIT 1 — collect the conclusions instead of only their sentences.** At
`agent_loop.py:6196-6206`, where `from_robustness(...).statement` is already
called, keep the `Conclusion` objects as well:

```python
            conclusions = [_conclude.from_robustness(t["robustness"], self.ledger)
                           for t in self.tests_run if t.get("robustness")]
            conclusions += [_conclude.from_statistical_test(t, self.ledger)
                            for t in self.tests_run if t.get("status")]
            robustness_blocks = [c.statement for c in conclusions if c.statement]
```

That one line is also BUILD_CONCLUDE §7a's outstanding patch: it is what makes
`test_robustness_reaches_the_answer.py`'s `xfail(strict=True)` pass, and it
gives `from_statistical_test` its first caller.

**EDIT 2 — hand them to the two composers that already exist.** At the single
return, where `partial_report.build` is already called (`agent_loop.py:6250`):

```python
            report = _build_partial(self.project_id, self.run_id,
                                    conclusions=conclusions)
            result.partial = report.to_dict()
            suf = _conclude.sufficiency(conclusions, self.ledger,
                                        open_items=report.open)
            # A VETO. `if not suf.answerable: refuse the finish` is the supported
            # use and `if suf.answerable: finish` is not -- BUILD_SUFFICIENCY §7.
            # `report.open` is passed straight in: `sufficiency` accepts
            # `partial_report.Item` as-is and no conversion is needed.
```

**And what a consumer does with a declaration**, which is the only new thing
this round offers a caller:

```python
            for c in conclusions:
                d = c.declares(self.ledger)   # evidence / supports / result /
                                              # caveats / two producer addresses
```

**WHAT I AM NOT ASKING FOR.** Not the `ledger=` argument on `build` — the loop
already deviates from W4's verbatim wiring there deliberately, and
`test_a_count_that_could_not_be_taken_is_not_reported_as_zero` is why. Not a
change to `_partial_answer`, `result.answer` or any gate input.

---

## 8. WHAT CANNOT BE DECLARED

Six, and the first three are the ones a reader could be misled by.

**1. Which capability to take next.** Not at output level, at any accuracy. The
field is an address because the two things `_route` reads — the filed plan and
this turn's reachable set — are not in an engine output, and because the
producer that does hold them is right 42.9% of the time. A composer that wants a
route must ask the loop, in the turn, and must treat the answer as a
recommendation.

**2. That an output supports a claim kind its sentence never grounded.**
`supports` is `numeric` and only `numeric` for four of the five kinds today
(§4a), because every clause the adapters build is a figure clause. This is an
honest report of a real limit and NOT a hole in the declaration: the way to make
an output license a relational or temporal claim is for its producing engine to
record what `_judge_relational` and `_judge_temporal` read, which is the
`_CLAIM_ROUTES` discipline — *an entry there is a claim about the ENGINE, kept
true by making the producer exist.*

**3. Whether the evidence is ENOUGH.** `declares` reports what was cited. It
does not count, weigh or rank it, and `sufficiency()`'s own limit still stands
above it: nothing in this system can decide whether a statable claim is the
claim the objective asked for.

**4. That a declaration is complete.** It under-reports by construction —
per-item on an unresolvable address, and entirely if the judge cannot run. A
short `evidence` list means "this is what could be traced", never "this is all
there was". The failure is quiet and the direction is safe, and those are two
different properties.

**5. `caveats` are QUOTED, so their quality is the producing engine's.**
Inherited from BUILD_CONCLUDE §8.6 and restated because a `Declaration` is where
a composer meets them. An engine that emitted no failure conditions produces an
output declaring no caveats, and that is not the same as there being none.

**6. Nothing about the engines that actually run.** §3 is the uncomfortable half
of this round: the contract adapts five engines, and none of the five fired in
85 recorded runs, while the eleven tools that did fire produce evidence rather
than verdicts. **A declaration can only be as common as a conclusion**, and
until §7's wiring lands, the number of conclusions in a production run is the
number of robustness reports, which was zero in every run of corpus A.

---

## 9. THE GATES, THE TESTS AND THE MUTANTS

### GATE 1 — the vocabulary scan

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed**, in the
worktree with both files present.

### GATE 2 — two domains sharing no vocabulary

A **saltworks** (`pan_id · brine_density · rake_hours · pan_yield · fleur`) and
a **puppet theatre** (`marionette_id · string_tension · rehearsal_minutes ·
matinee_seats · gantry`). Checked mechanically: **all eleven tokens have 0
occurrences anywhere in `app/` or `tests/` outside my own test file.** Neither
shares a word with the other, nor with grain-elevator/dental,
cheese-cave/luthier, ferry/mushroom, launderette/choir,
water-pressure/photometry, bicycle/vineyard, cold-chain/library, orchard/kiln,
cormorant/obsidian, glacier/switchboard, tannery/snowpack, locksmith/bakery or
aviary/foundry. *(`harvest_kg` was the first draft of the saltworks measure and
was discarded: `grep` found it already in another builder's test, which is what
the mechanical check is for.)* The two carry DIFFERENT figures — a positive
statistic against a negative one, a four-digit sample against a three-digit one,
and a source figure ABOVE the measurement in one and BELOW it in the other — so
a rule keyed on any particular value fails one of them.

`Domain` is IMPORTED from BUILDER-W3's test module rather than copied. It is the
fixture for the same five adapters, and a second copy of it would be the exact
defect this round argues against.

### GATE 3 — the three questions

§1, committed at `f60cc1f` before `Declaration` existed.

### FREQUENCY BEFORE CAPABILITY

§3, on both surviving corpora, with both denominators named.

### THE PROSE THE CONTRACT CONTAINS, RUN THROUGH THE GATE

The brief's rule: anything that produces prose is measured by the gate and the
numbers are reported. `Declaration` writes no sentence — but it carries two
constant strings, and they were measured rather than assumed:

```
                                saltworks              puppet_theatre
NEXT_CAPABILITY_PRODUCER    3 claims, 3 BLOCKING    3 claims, 3 BLOCKING
                            blocked on: 85, 301, 42.9%   (identical)
ANSWERABLE_PRODUCER         1 claim,  0 blocking    1 claim, 0 blocking, certifiable
```

**`NEXT_CAPABILITY_PRODUCER` is `moat_sentence`'s shape exactly** — every figure
in it blocks, because 85, 301 and 42.9% are the router's measurement and no
run's ledger carries them. **That is the reason it is a FIELD and never a
sentence**, and the reason a renderer must print it in a labelled cell like
every other figure this module holds.
`test_no_producer_address_ever_reaches_a_statement` pins it in both domains: no
conclusion's `statement` contains either constant or the string `42.9`.

**No conclusion's own statement moved.** All five gate payloads are as
BUILDER-W3 measured them (§4a), and `test_declaring_changes_no_verdict_and_no_
sentence` asserts the `GateResult` payload is identical before and after a
declaration is taken.

### THE SUITE

`tests/test_an_engine_output_declares_what_the_judge_grounded.py`: **30 tests,
14 functions, 13 of them parametrised over both domains, all pass in both.**

### THE MUTANTS — ALL TEN KILLED, EVERY ONE IN BOTH DOMAINS

Applied in a detached worktree, each restore verified with
`filecmp.cmp(shallow=False) -> True`. No `git stash` / `checkout --` /
`restore`, and no link into `backend/.venv`, at any point.

| # | mutant | result | failures |
|---|---|---|---|
| 1 | every verdict counts, not only the grounded ones | **killed** | 4 |
| 2 | evidence is read off the output's own KIND instead of traversed | **killed** | 5 |
| 3 | the primary result is re-derived here instead of quoted | **killed** | 7 |
| 4 | caveats are filtered to the ones this module can check | **killed** | 2 |
| 5 | `answerable` becomes a bool a caller can branch on | **killed** | 2 |
| 6 | `next_capability` becomes a bare capability name | **killed** | 2 |
| 7 | the declaration grows the eight-key conclusion payload | **killed** | 2 |
| 8 | a statement that grounded nothing declares its kind anyway | **killed** | 7 |
| 9 | one unresolvable ref truncates the whole declaration | **killed** | 1 |
| 10 | the declaration is unsorted, so two cannot be compared | **killed** | 2 |

**Mutants 9 and 10 are the two the table exists for, and both survived a first
pass.** Mutant 9 (`break` instead of `continue`) is invisible unless the
unresolvable address is the one cited FIRST — my first fixture put it last, so
`break` and `continue` gave the same answer and the guard had no live path.
Mutant 10 (dropping `sorted`) is invisible unless a declaration carries two
evidence kinds whose set-iteration order can differ from alphabetical; set order
is hash-randomised per process, so the version of this defect that reaches a
user is two readings of the SAME output that do not compare equal. Both fixtures
had to be written before either mutant could be killed, which is what a mutant
table is for.

### REGRESSION — ATTRIBUTED, IN TWO DETACHED WORKTREES AT `f60cc1f`

Same machine, same interpreter, run sequentially.

```
BATCH 1 -- 29 files with mine / 28 pristine: conclude, partial report,
           certification, grounding, the gate, run_health, rigor, factchecker
  pristine f60cc1f ................  676 passed, 3 skipped   (35 s)
  f60cc1f + my two files ..........  706 passed, 3 skipped   (34 s)

BATCH 2 -- 24 files, the same list in both: agent loop, wiring, the run graph, replay, promotion,
           the API surface, routing
  pristine f60cc1f ................  6 failed, 396 passed    (153 s)
  f60cc1f + my two files ..........  6 failed, 396 passed    (130 s)
```

**+30 passing, which is exactly my new file, and the batch-2 failure SETS are
identical name for name** — 2x `test_integration_wiring` (the pre-registered-
controls pair that BUILD_HYGIENE §4, BUILD_PROVENANCE §5, BUILD_CONCLUDE §6 and
BUILD_SUFFICIENCY §5 all record as pre-existing) and 4x
`test_promoted_tools_replay`. **Zero failures attributable to this work.**

`python -m app.run_health`: **ok**.

**Collection-order note**, because BUILD_HYGIENE predicts it. My file sorts as
`test_an_...`, AFTER every `test_a_*` file including
`test_a_grounded_claim_names_the_observation_that_grounds_it.py`, so it is not
the process's first caller of `_harness_vocabulary()` (`lru_cache(maxsize=1)`).
Batch 1 is the check and its failure count is zero.

### FILES

```
app/engines/conclude.py                                            +168 / -0
tests/test_an_engine_output_declares_what_the_judge_grounded.py     new, 30 tests
ledgers/BUILD_CONTRACT.md                                           new
```

**Zero-line diff on `app/engines/antihallucination.py` and
`app/engines/partial_report.py`** — so no verdict, no `blocks`, no `certifiable`
and no partial report can move because of this round. `agent_loop.py`,
`run_graph.py`, `capabilities.py`, `recovery.py`, `app/llm/*`, `app/api/*`,
`frontend/*` and `scripts/*` were READ and never written; several of them show
modified in `git status` in the shared tree and **none of that is mine** — I
watched another builder's `run_graph.py` patch land in the shared scratchpad
while this round ran, which is exactly why every measurement above was taken in
a detached worktree at `f60cc1f`.

**A NOTE ON HEAD.** Every measurement above names `f60cc1f`. HEAD moved to
`bd7886d` while this round was in flight -- BUILDER-W12's engine-lifecycle round,
which reached §3b's finding independently and from the other side ("the engines
are not blurry or dead, they are wired one call wide"). `git diff f60cc1f
bd7886d` touches only `ledgers/BUILD_LIFECYCLE.md` and
`tests/test_every_conclusion_kind_has_a_producer.py`: **no file under `app/`
changed**, so the baseline is valid at both, and that is stated rather than
assumed. Confirmed in a fourth detached worktree at `22ac8cb`, with W12's file
present:

```
test_an_engine_output_declares_what_the_judge_grounded      (mine)
test_every_conclusion_kind_has_a_producer                   (W12's)
test_a_conclusion_survives_the_gate_that_judges_the_model   (W3's)
test_a_name_in_the_data_is_not_an_answer                    (W9's)
test_a_partial_report_needs_no_model_and_survives_the_gate  (W4's)
test_no_benchmark_vocabulary_reaches_the_model              (Gate 1)
                                                            ------------
                                                            150 passed
```

