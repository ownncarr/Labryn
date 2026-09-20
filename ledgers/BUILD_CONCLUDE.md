# BUILD_CONCLUDE.md — BUILDER-W3: Wave 3 item 3, the Capability-to-Conclusion Bridge

**Code under test: `6d3672c`, plus the working tree where a measurement says so.
Every measurement in this file was taken in a detached worktree
(`git worktree add --detach`, removed after). No `git stash` / `checkout --` /
`restore` at any point. `agent_loop.py` and `app/llm/*` were READ and never
edited.**

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence contains no benchmark noun:

> *"Your report told me the model 'beat the hardest baseline out-of-sample
> across 6 expanding windows, differential -0.16'. Then your own verification
> panel flagged every figure in that sentence as unsupported. Which of your two
> halves am I supposed to believe?"*

The workflow is any product that both GENERATES a conclusion and VERIFIES its
own prose. The harness writes a sentence; the gate then judges that sentence by
the same rule it judges the model's. When the two disagree, the reader has no
way to tell a harness fact from a model invention — and the verification panel
is the only reason they trusted the report in the first place. Measured in §3:
this is not hypothetical, it is happening in four of the six conclusion
sentences this codebase already writes.

**2. What does this still REFUSE?**

Everything. **The gate's diff is ZERO LINES** — §5. No verdict, no `blocks`, no
`unresolved`, no `certifiable`, no `confidence` and no `summary` moves, because
no code the gate runs was touched. The 248-grounded-figures answer cannot lose
one of them to this round.

What the BUILDERS refuse is the part worth writing down, and there are three
refusals:

* **A figure the ledger does not carry never enters a statement.** Tested with
  `_is_grounded_number`, the judge's own predicate, over `ledger.numbers()`, the
  same pool the judge uses. A delta, a tolerance, a re-computation count and a
  rounded percentage are all figures the producing engine derived FOR
  PRESENTATION; they survive in the structured payload where a renderer can show
  them in a labelled cell, and they are refused entry to the prose.
* **A relation is refused unless the caller NAMES the quantity.** `Relation`
  pairs a reported figure with a measured one; it never guesses which figures
  pair. BUILD_PROVENANCE §4c refused same-sentence / nearest-value / shared-word
  pairing, and this round does not reintroduce it one layer out.
* **A verdict word is QUOTED from the engine that computed it, never
  re-derived.** `Conclusion.verdict` is a string copied out of the producer's own
  result dict. There is no second implementation of STABLE, NOT_REPRODUCED,
  REFUTED or MODIFIED in this file.

**3. Would this exist if the model were better?**

Yes, and this is the clearest case of the three so far. A better model writes
BETTER prose, and better prose about a reproduction contains MORE figures — the
source's and the run's, side by side, which is what a careful comparison looks
like. Every one of those figures is a claim the gate will check. The question
"which figures may this sentence contain" is not a fact any model has access
to: it is a property of the ledger, which only the harness holds. A model asked
to self-censor its figures against evidence it cannot see is the circularity the
gate exists to prevent.

## 2. FREQUENCY, MEASURED, BEFORE CAPABILITY — AND THE CORPUS IS GONE

**The corpus the brief names does not exist any more.** `config.state_root()`
resolves to `backend/.labrynn`, and at `6d3672c`:

```
.labrynn/labrynn.db        282,624 bytes, 69 pages, freelist 0
runs 0 · steps 0 · findings 0 · gate_results 0 · hypotheses 0 · run_nodes 0
raw byte scan for  EXECUTION · OBSERVATION · groundingKind · test_hypothesis    0 hits each
```

Not deleted rows — a vacuumed or recreated file with schema and no data. The
`Labryn-baseline` copy (Sep 17) holds 8 projects and 0 runs on an older schema
with no `run_nodes` table. `checkpoints.db` (492 MB) is gone too. **The 255
runs / 2,813 steps BUILDER-S1 measured this morning, and the 643 MB the standing
orders scope every grep around, were both wiped between 01:03 and 01:08 today.**
I did not do it and I cannot recover it. Standing Order 4 cuts both ways: a
measurement names the code it ran, and this one has to name the evidence that is
no longer there.

**The surviving corpus is `backend/scripts/benchmarks/qa_log.jsonl` — 52 runs**,
and its `toolMix` gives the frequency this round needed:

```
                     steps   runs of 52
transform_data          73       27
read_file               62       30   <- 58% OF RUNS READ A DOCUMENT
profile_dataset         43       41
screen_leakage          37       36
run_python              26       17
record_hypothesis       18       17   <- 33%
test_hypothesis         16       13   <- 25%
inspect_rows            13       11
map_relationships        8        8
rank_signals             6        6
list_files               4        4
web_search               2        1

reproduce                0        0
artifact / restore       0        0
any sensitivity tool     0        0
```

**So: two of five types occur often, one is latent and large, two are zero.**
`reproduce` at 0 of 52 is NOT the same zero as `artifact` at 0 of 52 — 30 of 52
runs (58%) read a document with `read_file`, which is the population a
reproduction comparison serves and which routing sends to the wrong tool. That
is BUILD_PROVENANCE §7 item 5's finding, re-measured on a different corpus.

Gate stats over the same 52 runs, for the refusal-distribution baseline the
brief asks me not to move: **249 claims checked, 11 blocking**, median per-run
refusal fraction **0.0**, `gateCertifiable` True on 14 of 42.

---

## 3. THE CENSUS — AND FOR FIVE OF FIVE, THE BRIEF'S PREMISE IS WRONG

The brief said to find out whether each engine already computes the conclusion
and merely fails to publish it. **It does. All five. There is nothing to
invent.**

| type | conclusion computed? | where | reaches a caller? |
|---|---|---|---|
| statistical test | YES | `multivariate.analyse` `:1389-1446`, `verification_engine` diagnostics | yes, into the model's observation (`agent_loop._finish_test`) |
| robustness report | YES — `STABLE/FRAGILE/INCONCLUSIVE` | `sensitivity.judge` `:150-264`, rolled up `:611-619` | **NO. `sensitivity.report()` has ZERO production callers** |
| reproduction comparison | YES — `REPRODUCED/NOT_REPRODUCED/...` | `reproduce.adjudicate` `:297-342` | yes, three doorways — but the engine is invoked 0 times |
| artifact attestation | YES — `REGISTERED/MODIFIED/SUPERSEDED/UNTRACKED/MISSING` | `run_graph.attest` `:1034-1088` | yes, tool + REST — but **inadmissible as evidence** |
| hypothesis adjudication | YES — 7 verdicts | `adjudicate.adjudicate` `:695+` | yes, observation + answer + `preRegistration[].verdict` |

Four of the five also already write PROSE: `adjudicate`'s `reason`,
`magnitude.sentence()`, `sensitivity.report()`, `walkforward.moat_sentence()`,
`reproduce.adjudicate().detail`. **Writing a sixth would have been this
project's standing defect** — a fact written in two places, one the truth and
one what the system acts on.

### 3a. SO WHAT IS ACTUALLY BROKEN: THE CONCLUSIONS DO NOT SURVIVE THE GATE

Measured at `6d3672c`, in a detached worktree, against a ledger holding every
figure the analysis recorded. Each sentence was produced by CALLING the engine,
never transcribed:

```
                                    claims  blocking   what blocked
adjudicate reason (SUPPORTED)          4        0      -                 CERTIFIABLE
Adjudication.headline()                1        0      -
magnitude.sentence()                   0        0      -                 (vacuous)
sensitivity.report()                   6        2      'PRIMARY', '12'
walkforward.moat_sentence()           13       13      EVERY FIGURE IN IT
reproduce.adjudicate().detail          4      2-4      the delta, the tolerance
attestation sentence with a hash       0        0      nothing is extractable
```

**`moat_sentence` is LIVE** — `model_engine._robustness_gate` copies it and
`schemas/model.py:242` serialises it to the product. **`reproduce.report()` is
appended to `result.answer`** by the agent loop. So Labrynn already ships
harness-authored sentences that its own verification panel marks unsupported,
and that panel is the only reason a reader trusts the report at all.

**The cause is uniform, and it is not carelessness.** Every blocking figure is
one the producing engine DERIVED FOR PRESENTATION: a delta (`off by 0.0329`), a
registered tolerance (`0.005 was registered`), a re-computation count (`12`), a
fold count, a share rounded to two places. None is an observation, so no pool
carries it, so the gate refuses it — **correctly**. The figures are real and
useful. What is wrong is that they are in a SENTENCE, where they are claims,
instead of in a labelled CELL, where they are data.

Two smaller findings from the same run, both worth keeping:

* **The harness's own vocabulary trips its own judge.** `sensitivity.report()`
  blocks on the word `PRIMARY` and `moat_sentence` on `hardest` and `most` —
  all three are in the gate's superlative lexicon. I hit this myself on the
  first draft of `from_robustness` and only found it by running the gate.
  Standing Order 2, exactly as advertised.
* **A hash passes the gate BY BEING INVISIBLE.** BUILDER-S1's 0-claims result
  reproduces, and it is 0 whether the hash is bare or quoted in backticks
  (`_IDENT_RE` caps an identifier at 48 characters; a sha256 is 64). The
  sentence comes back `safe=True, claims_checked=0` — a reader sees no refusal
  and concludes the hash was checked. That is worse than a refusal.

---

## 4. THE ACTION: ONE ADAPTER, ONE RULE. `app/engines/conclude.py`.

Nothing re-derives a verdict. `Conclusion.verdict` is a string QUOTED out of the
producing engine's own result dict, and each adapter reads the dict that engine
ALREADY returns (`Attempt.to_dict()`, `attest()`, `Adjudication.to_dict()`,
`sensitivity.robustness()`, `multivariate.analyse`).

**THE ONE RULE: a figure may enter `statement` only if `ledger.numbers()`
carries it**, tested with `_is_grounded_number` — the judge's own predicate over
the judge's own pool, which is verbatim what `_judge_numeric` does. This is
`ref_of`'s rule restated: a second, looser copy of *what carries this* is how a
builder starts disagreeing with the verdict its own output will earn.

Everything else the engine computed still travels, in `figures`, carrying a
`role` of `measured` / `reported` / `derived`. **A derived figure can never buy
a clause, even when the pool happens to carry its value** — role, not luck.

### THE OUTPUT CONTRACT — what items 2, 9 and 7 build on

```python
Conclusion(kind, verdict, statement, figures, relation, settled, caveats, refs)

  kind       one of five        statistical_test robustness reproduction
                                attestation adjudication
  verdict    str                QUOTED from the producing engine, never re-derived
  statement  str                prose the gate does not refuse. may be ""
  figures    tuple[Figure]      (label, written, role)  <- THE SKELETON
  relation   Relation | None    (quantity, reported, measured, agrees, basis)
  settled    bool               did this settle the question it was gathered for
  caveats    tuple[str]         what the ENGINE says is open, quoted
  refs       tuple[str]         evidence addresses

  .to_dict()          eight keys, identical for every kind
  .survives(ledger)   -> GateResult, from the same judge the model faces
```

`Figure.written` is a **string**, and it is the value as the engine wrote it.
Formatting a float here mints a figure nobody observed: `f"{0.12335:.3f}"` is
`0.123`, a different number from the one in the ledger, and it is precisely how
`magnitude.sentence` and `moat_sentence` come to block.

`settled` is the one judgement in the file, and it exists because **it is the
query the Evidence Sufficiency Gate (item 7) makes and nothing else computes
it.** `Adjudication.blocks` cannot stand in: a REFUTED hypothesis blocks the
finish AND settles the question completely. The unsettled words are quoted from
each producer's own enum, in one table.

---

## 5. THE REPRODUCTION RELATION — CLOSED, AND HERE IS EXACTLY HOW FAR

BUILD_PROVENANCE §7 item 1: *failed to reproduce* is *a source states this and
no measurement here carries it*, never *your 1.02 should have been 0.9017*; and
§4c refused same-sentence / nearest-value / shared-column-word pairing.
**Refusing them was right.** What closes the gap is not a better heuristic:

**THE PAIRING IS GIVEN.** A `reproduce.Claim` names its quantity and the figure
a source states; the recomputation is the measurement OF THAT SAME QUANTITY. The
relation is then arithmetic, not inference. `Relation.quantity` is required and
is never inferred, so the relation is constructible exactly where a caller can
name the quantity and nowhere else.

`agrees` is decided at **the precision the SOURCE WROTE**, via
`reproduce.tolerance_of_written` — the existing implementation, not a second
copy. `selfcontradiction`'s docstring records why *close* and *consistent* are
not decidable without knowing the source's claimed precision, and refuses to
judge them. It is reading a table and the precision is not in it. Here the
precision is a property of how the figure was written, and it is in hand.

Measured, both directions, and the mismatch is SAYABLE for the first time:

```
A source this run read states dockage as 0.42. This run computed 0.3871.
They are not the same figure at the precision the source wrote.
     -> safe=True  certifiable=True  claims=2  blocking=0
        0.42   grounded  provenance = REPORTED
        0.3871 grounded  provenance = MEASURED

A source this run read states test weight as 74.3. This run computed 74.3021.
They are the same figure at the precision the source wrote.
     -> agrees=True, and the gate independently labels the figure REPRODUCED
```

**NOTE WHAT IS ABSENT: no delta, no tolerance, no "off by".** Those are the two
figures `reproduce.adjudicate`'s own detail line blocks on, and they are in
`figures`, where they are data.

---

## 6. PROOF THE CONCLUSIONS SURVIVE THE GATE THAT JUDGES THE MODEL

`tests/test_a_conclusion_survives_the_gate_that_judges_the_model.py`, **36
tests, 18 assertions each run in both domains, all pass in both.** Every
conclusion's own `statement` is put through `AntiHallucinationEngine.check`:

```
statistical_test   3 claims   0 blocking   CERTIFIABLE
robustness         2 claims   0 blocking   CERTIFIABLE
reproduction       2 claims   0 blocking   CERTIFIABLE   (both directions)
adjudication       4 claims   0 blocking   CERTIFIABLE
attestation        0 claims   0 blocking   VACUOUS, and the test asserts it is
```

The attestation is the honest exception and its silence is **declared, not
hidden**: `test_the_attestation_states_no_hash_and_the_gate_says_so_out_loud`
asserts `vacuous is True`, `certifiable is False`, and that the summary reads
*no checkable claims found*. Silence is not endorsement, and a reader is told
which it is.

### THE GATE'S DIFF IS ZERO LINES

```
git diff --stat HEAD -- app/engines/antihallucination.py   ->   (empty)
```

**No verdict, no `blocks`, no `unresolved`, no `certifiable`, no `confidence`
and no `summary` can move, because no code the gate runs was touched.** The
248-grounded-figures answer cannot lose one of its 248 to this round. That is a
stronger statement than "I measured no change", and it is available only
because the census found the gate already right about every one of those
refusals.

`app/engines/antihallucination.py` was in my brief as an editable file. **I
declined to edit it.** The hash extractor is the one thing that would have gone
there, and §7b says why it must not go there alone.

### THE MUTANTS — all ten killed, every one in BOTH domains

Applied in a detached worktree, byte-exact read/write, restore verified
`filecmp.cmp(shallow=False) -> True`. No `git stash` / `checkout --` /
`restore` at any point.

| # | mutant | result | killed in |
|---|---|---|---|
| 1 | `_say` ignores whether the ledger carries the figure | **killed, 4** | both |
| 2 | `_say` ignores ROLE; a derived figure may enter the prose | **killed, 2** | both |
| 3 | `carried()` is looser than the judge | **killed, 4** | both |
| 4 | a relation is invented from a missing figure | **killed, 2** | both |
| 5 | agreement is exact equality, not the source's written precision | **killed, 2** | both |
| 6 | everything settles | **killed, 4** | both |
| 7 | the attestation states the hash | **killed, 2** | both |
| 8 | the robustness verdict is re-derived here instead of quoted | **killed, 6** | both |
| 9 | `_w` reformats a float | **killed, 9** | both |
| 10 | the unsettled table is empty | **killed, 2** | both |

**Mutant 2 SURVIVED the first pass, and that is the one worth having.** No
clause the five adapters build happens to reference a derived figure today, so
the role guard had no live path and deleting it changed nothing — a guard with
no test, which is the shape this repository keeps paying for. The test that
kills it exercises `_say` directly and was written because of that, which is
what the mutant table is for. **Mutant 5 is the subtle one:** with `agrees`
written as float equality, an honest reproduction of a figure the source
rounded is reported as a failure — and the fixture that catches it had to be
added too, because my first agreeing pair agreed exactly.

### THE GATES

**Gate 1 — the vocabulary scan.**
`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed** with
both new files in the working tree.

**Gate 2 — two domains sharing no vocabulary.** A **grain elevator**
(`silo_id · dockage_pct · auger_hours · test_weight · winnow`) and a **dental
practice** (`operatory_id · no_show_rate · prophy minutes · hygienist ·
recall_interval`). Checked mechanically: **all 10 nouns have 0 occurrences
anywhere in `app/` or `tests/` outside my own test file.** Neither shares a word
with the other, nor with BUILDER-S1's water-pressure/photometry pair,
BUILDER-R1's bicycle/vineyard, BUILDER-2's cold-chain/library, or
orchard/kiln. The two carry DIFFERENT figures — a negative statistic against a
positive one, a four-digit sample against a three-digit one, a source figure
larger than the measurement in one and smaller in the other — so a rule that
keyed on any particular value fails one of them.

**Gate 3 — the three questions.** §1, written before the code.

**Frequency before capability.** §2.

### REGRESSION

* **49 gate-touching test files, detached worktree at `6d3672c` with both new
  files present: 2 failed, 1,100 passed, 3 skipped (188 s).**
* Both failures are `tests/test_integration_wiring.py`
  (`..._is_a_test_mismatch`, `..._refuses_the_first_finish...`). **Attributed,
  not assumed:** the same worktree with my two files REMOVED and `__pycache__`
  cleared gives **2 failed, 20 passed** on that file — the identical pair. They
  are the two BUILD_HYGIENE §4 traces to the pre-registered-controls guard in
  `agent_loop.py`, which BUILD_PROVENANCE §5 also found pre-existing.
* `python -m app.run_health`: **ok**.
* `tests/test_a_conclusion_survives_the_gate_that_judges_the_model.py`:
  **36 passed.**

**Alphabetical-order note, because BUILD_HYGIENE §2 predicts it.** My test file
sorts BEFORE `test_a_grounded_claim_names_the_observation_that_grounds_it.py`,
so it becomes the process's first caller of `_harness_vocabulary()`
(`lru_cache(maxsize=1)`). That is the loaded gun BUILD_HYGIENE described and
removed with the autouse reset; the 49-file run above is the check that it is
still removed, and it is.

**FILES. Two, both new:** `app/engines/conclude.py` and
`tests/test_a_conclusion_survives_the_gate_that_judges_the_model.py`.
`agent_loop.py` and `app/llm/*` were READ and never written — `agent_loop.py`
shows modified in `git status` and that is BUILDER-W2's edit, not mine.
`antihallucination.py` is unchanged (zero-line diff, above).

---

## 7. WHAT I DID NOT BUILD, AND THE MEASUREMENT THAT DECIDED IT

### 7a. The wiring. It lands in `agent_loop.py`, which is not mine.

`sensitivity.report()` has zero production callers and `magnitude.sentence()`
has zero readers; the patch that fixes both is already specified, in
`tests/test_robustness_reaches_the_answer.py:33-63`, with an
`@pytest.mark.xfail(strict=True)` test waiting for it. **Both edits are in
`agent_loop.py`** (`_finish_test` and the finish seam), which BUILDER-W2 holds.
I did not edit it and I am not asking for an exception. The two edits are one
line each and they are safe to make NOW, because `from_robustness` and
`from_statistical_test` give them a statement that does not block, which
`sensitivity.report()` on its own does not.

**This is the whole reason the contract matters more than the coverage.** My
half is the skeleton; the publishing half is item 2/9's, in W2's file.

### 7b. The hash extractor. Declined, and NOT only on frequency.

BUILDER-S1's order was *a hash extractor (`ENTITY` shape, not `NUMERIC`) first,
then the conclusion*. Frequency has not moved — `artifact`/`restore` is 0 of 255
runs there and 0 of 52 here — but that is the weaker half of the reason.

**An extractor WITHOUT an `EvidenceKind` for what the registry attests makes
this worse, not better.** A hash pulled out as a claim has no pool that can
carry it, so it becomes UNGROUNDED and BLOCKING, and an attestation conclusion
would start refusing the very answers it exists to support — turning a silent
0-claim into an active refusal. `capabilities.py:666-669` already names the
missing evidence kind, and minting one is a verdict-moving change with its own
evidence round. **The two have to land together, and in that order.**

What I did instead costs nothing and closes the dangerous half: the hash is kept
OUT of the prose, so the attestation's statement makes no unheld claim, and the
gate's `vacuous` is asserted rather than mistaken for a pass.

### 7c. A second `EvidenceKind` for harness arithmetic. Declined.

The obvious way to let a delta into a sentence is to record the harness's own
arithmetic as an observation. It is arguable — the harness computing
`0.42 - 0.3871` is no more the model's word than `transform_data` is. It is also
`measured_numbers`' 65-96% false-certification problem approached from the other
side, and it changes verdicts. Not under a publishing change.

---

## 8. WHAT CANNOT BE CONCLUDED DETERMINISTICALLY

Seven. The first three are the ones a reader could be misled by.

**1. A relation needs the pairing GIVEN, and only one producer gives it.**
`reproduce.Claim` names its quantity, so reproduction comparisons carry a
`Relation`. Nothing else does. Free prose that quotes a source's figure beside a
measurement still comes back as BUILD_PROVENANCE's count — *N claims come from a
source this run read* — with no pairing, and **this round does not change that
and must not be read as having changed it.** The gap is closed where the pairing
exists and is open everywhere else, which is the honest extent of it.

**2. `agrees` is about VALUES at a PRECISION, not about quantities.** It says
the two figures are equal at the precision the source wrote. It does not know
they measure the same thing — the caller asserted that by registering the claim.
Same epistemic footing as `supporting_ref` and as `Provenance.REPRODUCED`,
stated so nobody reads more into it.

**3. An attestation concludes nothing the gate can check.** By design (§7b), and
the gate says so out loud. A reader who wants the hash verified has to read the
`figures` payload; no verdict in this system rests on it.

**4. `settled` is a property of the VERDICT WORD, not of the evidence.** A
`SUPPORTED` adjudication on 12 rows settles, by this table, exactly as a
`SUPPORTED` on 12,000 does. Power lives in `adjudicate`'s own power clause and
in `caveats`; it does not reach `settled`. Item 7 must not read `settled` as
"enough evidence" — it means "the producing engine reached a terminal verdict".

**5. A statement can be EMPTY, and an empty statement is an outcome.** When no
clause survives — every figure derived, or a ledger that carries none of them —
the builder says nothing rather than something unsupported. A renderer must
handle `statement == ""` and show the `figures` table; treating empty as "no
conclusion" would hide a conclusion that exists.

**6. `caveats` are QUOTED, so their quality is the producing engine's.** Nothing
here checks that a caveat is true or complete, or that the engine emitted the
ones it should have. An engine reporting no failure conditions produces a
conclusion with no caveats, and that is not the same as there being none.

**7. The corpus this was supposed to be measured against is gone (§2).** The
frequency table rests on 52 runs, not 255. Everything in §2 is honest about its
denominator, and none of it should be quoted against the larger one.
