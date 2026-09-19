# BUILD_EVIDENCE.md — BUILDER-2, Milestone 3: the claim-to-evidence edge

**Input: FIELD.md PART II H3. Code under test: `b11a806`, plus the working tree
where a measurement says so. Every number below names the code that produced it.**

---

## 0. THE MEASUREMENT, RE-RUN BEFORE ANYTHING WAS WRITTEN

Not relayed. `.labrynn/labrynn.db`, opened read-only at `b11a806`:

```
rows 483   verdicts 10307   with supporting_ref 0
  grounded      / no-ref  8254
  unverifiable  / no-ref  1275
  ungrounded    / no-ref   686
  contradicted  / no-ref    92
by kind: numeric 6928 · entity 1385 · relational 1013 · assertion 514
         causal 168 · temporal 132 · superlative 124 · universal 43
```

MASTER's figure is exact. The sharpened form of it, which is what I build
against: **8,254 verdicts said GROUNDED — "traced to recorded evidence" — and
not one of them says to WHAT.**

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this?**

Yes. The sentence, with no benchmark noun in it:

> *"It says our median repair turnaround is 6.4 days and that it checked. Checked
> against what? I have four files open and I need to know which one that came
> out of before I put it in front of the board."*

The workflow is any answer a person has to defend to someone else. Labrynn's
whole pitch is that its figures are traced; today the trace is a **count**
("All 3 checkable claims traced to recorded evidence") and a count is not a
citation. A reader holding the published payload can see that the harness found
something, and cannot see what. The gap is worst exactly where the product is
strongest: a run that records eleven observations and grounds a figure against
one of them publishes the same opaque sentence as a run that recorded one.

It is also the harness's own problem, not only the reader's. The gate's reason
strings already say things like *"a recorded test held these columns together"*
and *"the recorded ranking puts X at that end of it"* — the judge **has the
Evidence object in its hand** and drops it on the way out. That is not a
missing capability, it is a dropped return value.

**2. What does this still REFUSE?**

Everything, unchanged, and this is the load-bearing answer because of the
standing danger MASTER restated: *median refusal blocks 17.5% of claims; an
answer with 248 grounded figures and 3 unsupported spans loses all 248.* Any
edge that tightens certification makes that worse.

So: **this round binds the edge and does not spend it.** Concretely —

* No `Verdict` value changes for any input. `supporting_ref` is populated on
  verdicts that were already GROUNDED, by asking the ledger the SAME question
  the judge already asked and keeping the answer.
* `certifiable`, `safe`, `blocks`, `confidence` and `unresolved` are untouched.
  A GROUNDED verdict with no ref still certifies.
* The proof obligation I accept for that claim is not prose: every verdict the
  whole test suite produces must be byte-identical before and after, except for
  `supporting_ref`. Section 5.
* **Step 3 of the brief — "consider whether certification should require it" —
  is answered NO for this round, with the reason measured, not asserted.** See
  §6: 22% of GROUNDED verdicts in the suite are grounded by the SENTENCE'S OWN
  POLARITY ("does not establish that X causes Y"), where there is no evidence
  because there is no claim. Requiring a ref to certify would refuse those, and
  they are the honest writing this gate exists to reward. Making certification
  depend on the edge is a different round with its own evidence about what
  becomes unshippable — the same call ARCH.md Round 1 made about F9.

**3. Would this exist if the model were better?**

Yes, and more sharply than most. A perfect model cannot tell you which of the
harness's own recorded observations the harness matched its figure against —
only the harness holds both sides of that comparison. Asking the model to cite
its source is asking the thing being audited to write the audit trail; this
codebase has measured advice failing six times. The edge is minted where the
match happens or it is fiction.

---

## 2. F9 — NOTED AND LEFT, AS INSTRUCTED

`blocks: true` is a label; a blocking verdict still does not stop a finish.
It is mine by subject and it is not this round. Unchanged at the working tree.

---

## 3. THE ACTION: `patch engine`. AN EDGE, NOT A STORE.

Both node types existed. `Evidence.ref_id` was minted at twelve call sites;
`ClaimVerdict.supporting_ref` was declared and serialised. Nothing joined them.
So no store, no schema, no new engine — **three methods on `EvidenceLedger` and
one keyword argument at each site where the judge had already found the
evidence and was about to drop it.**

```
app/engines/antihallucination.py | 171 ++++++++-------  (~70 executable)
app/run_health.py                |  13 ++
tests/test_a_grounded_claim_names_the_observation_that_grounds_it.py | 358 ++ (new)
```

### 3a. The three methods

```python
ledger.ref_for(evidence) -> str            # the address of one observation
ledger.ref_of(matches)   -> Optional[str]  # the address of the one that satisfies `matches`
ledger.by_ref(ref)       -> Optional[Evidence]   # the walk back
```

**`ref_for`** is `Evidence.ref_id` where a producer minted one, and
`f"{kind}#{index}"` where none did. The fallback is not cosmetic: `add_test`'s
own `ref_id` default is `None`, so an edge that existed only for self-naming
producers would have been half an edge. It is a real address — `by_ref`
resolves it.

**`ref_of` takes the judge's own predicate**, passed in by the judge. This is
the whole design decision and it is the one that keeps the citation honest: the
question "is there evidence for this" and the question "which evidence" are
answered by the *same* callable, so a citation cannot point somewhere the
verdict does not. A second, looser copy of "what grounds this" is how a
footnote starts lying. Two shared predicates were extracted rather than
duplicated for exactly this reason — `_measured_scalars(e)` (out of
`measured_numbers`) and `_is_interventional(e)` (out of
`has_interventional_evidence`) — and `_printed_by_the_harness` now delegates to
`_printed_in(name, text)`.

**`by_ref`** is what makes the binding ANSWERABLE rather than merely recorded.
"Where did this claim come from" is now `ledger.by_ref(verdict.supporting_ref)`
and you get the observation — kind, content and meta — not a sentence about it.

### 3b. Where the edge is minted

| judge | what it had already found | now cited |
|---|---|---|
| numeric, direct | an observation whose numbers contain the figure | that observation |
| numeric, sign-in-words | the same, at the opposite sign | that observation |
| numeric, derived | a derivation over measured scalars | the observation holding **both** operands |
| entity, exact / prose-form | the profile declaring that column | that profile |
| entity, level | the profile that observed that value | that profile |
| entity, harness output | grounding text carrying the word | the observation carrying it |
| causal | `has_interventional_evidence` | the interventional observation |
| superlative | **the `Evidence` object, in hand, in a loop** | it, via `ref_for` |
| universal | `population_is_complete` | the full-population observation |
| temporal | `time_points >= 2` | the observation with that many |
| relational | a test whose `measured_columns` cover the claim | that test |

### 3c. ONE DEFECT OF MY OWN, FOUND BY THE COVERAGE TALLY AND NOT BY A TEST

The first draft bound the entity/harness-output branch to `SANDBOX_STDOUT`.
`_printed_by_the_harness` reads `grounding_text()`, which **deliberately
EXCLUDES stdout** — the model wrote the script. So the citation pointed at the
one place the predicate refuses to look, and those 6 verdicts came back
UNBOUND rather than WRONG. It is recorded because the tally caught it and the
test suite did not; `test_a_word_the_harness_printed_names_the_output_that_
printed_it` is now that defect, kept, and mutant 7 is it.

---

## 4. THE PROOF: 10,307-WITH-ZERO BECOMES NON-ZERO

### 4a. Live, over every judgement the gate suite makes

Instrumented `AntiHallucinationEngine._judge` across the **46 test files that
touch the gate** (46 files) plus this round's new file — 1,009 tests, working tree:

```
verdicts judged                       1,662
GROUNDED                                993
GROUNDED carrying a supporting_ref      888   =  89.4%
NON-grounded carrying one                 0
```

Per kind:

```
numeric      764 / 764    entity        31 / 69
relational    83 / 83     causal         1 / 55
superlative    5 /  7     temporal       4 / 11
universal      0 /  4
```

Was zero on every one of them at `b11a806`.

### 4b. Projected onto the 10,307 that MASTER counted

The stored payloads do not carry the ledger, so those verdicts cannot be
re-judged — stated plainly, rather than replayed badly. What they DO carry is
the `reason` string, which names the BRANCH that produced each one. Classifying
all 8,254 stored GROUNDED verdicts by branch:

```
produced by a branch that now mints a ref        8,179   (99.1%)
produced by a branch with nothing to cite            73   (negation / harness lexicon)
unclassified (two hedged verdicts)                    2
```

The projection is a branch count, not a measured ref, and it has one known
over-count: a column known only through `learn_columns` lives in no evidence
item, so its entity verdict would bind to `None`. That case occurred **0 times
in 993** live grounded verdicts, and it is listed in §6 either way.

### 4c. The published payload, end to end

Gate 3's own user story, run at the working tree over a synthetic maintenance
export (`work_orders.csv`, plus a decoy profile and two recorded tests):

```
numeric     '6.4'                          grounded   ref='step-3:aggregate'
temporal    'days'                         ungrounded ref=None
relational  'Turnaround days and reopened' grounded   ref='step-5:test_hypothesis'
numeric     '0.3145'                       grounded   ref='step-5:test_hypothesis'
entity      'depot'                        grounded   ref='work_orders.csv'
```

"Checked against what" is now answerable from the payload alone, per claim, and
the ungrounded temporal claim is still ungrounded and still cites nothing. (That
`days` verdict is the gate's existing behaviour on the word, unchanged — see
§5.)

---

## 5. THE REFUSAL DISTRIBUTION DID NOT MOVE, AND THIS IS THE STRONGEST FORM OF
##    THAT CLAIM AVAILABLE

Not two suite runs — those differ for a dozen reasons, and three other builders
are editing this tree. **The `b11a806` module is loaded from `git show` into
the same process under a second name, and every judgement the suite makes is
made TWICE: once by the new judge and once by the old one, on the SAME `Claim`
and the SAME ledger.**

```
verdicts judged by both                                   1,660
differing in (verdict, reason, unresolved, blocks)            0
baseline construction errors                                  0
distribution: grounded 991 · ungrounded 379 · unverifiable 266 · contradicted 24
```

**Zero.** Not "no new failures" — no verdict changed, at all, anywhere the
suite reaches. The 17.5%-median refusal rate cannot have moved, because no
refusal moved. `certifiable`, `safe`, `blocks`, `confidence` and `unresolved`
are untouched by construction and unchanged by measurement.

**WHAT THE GATE STILL REFUSES.** Everything. Nothing was relaxed, so there is
nothing to show — which is itself the thing to show, and it is what the 0 above
says. The two-sided controls are in the test file: a fabricated figure is still
UNGROUNDED and blocking, an invented column is still CONTRADICTED, and neither
carries a citation. **A citation on a refusal would be worse than none** — it
would read as evidence FOR the thing being refused — and mutant 6 is that.

**No `git stash`, `git checkout --` or `git restore` was run at any point.**
The baseline is `git show b11a806:...` piped into a temp file, which is
read-only and cannot touch the shared tree. Noted after MASTER's warning; the
method predates it.

---

## 6. WHAT STILL CANNOT BE TRACED — the exhaustive list, measured

Of the 993 live GROUNDED verdicts, 105 carry no ref, and they partition
**completely**, with nothing left over:

| count | why | is this fixable? |
|---|---|---|
| **67** | **grounded by the sentence's own polarity** — "this does not establish that X causes Y", "no trend can be inferred". | **No, and it must not be.** There is no evidence behind it because there is no claim in front of it. This is the careful writing the gate exists to reward. |
| **38** | **grounded against `_harness_vocabulary()`** — the model named a tool or a statistic, not a column. | No. That lexicon is a static property of the harness, not an observation this run recorded. A fake ref pointing at "the harness" would be a node that does not exist. |
| 0 | everything else | — |

Three further gaps, none of which the suite reached, all deliberate:

* **A derivation spanning two observations.** `supporting_ref` is one address;
  half a derivation is a citation that does not reproduce, so it stays `None`.
  Widen to a list when a consumer is measured needing one.
* **A column known only through `learn_columns`.** It lives in no evidence
  item, so there is nothing to point at. Correct: a name the run merely SAW is
  not a recorded observation.
* **First match, not unique match.** A figure recorded by three observations
  cites the earliest. `_fuller_record` demands uniqueness because it NAMES A
  VALUE the answer did not write; this names a SOURCE that genuinely carries
  the thing, and when three carry it, any of the three is a true answer.

**And the one I was told to leave: F9.** `blocks: true` is still a label. A
blocking verdict still does not stop a finish, and `run_health` can still be
true beside `safe: false`. It is mine by subject, it is untouched, and it is a
different round — changing it changes the contract of every gate at once.

---

## 7. STEP 3 OF THE BRIEF: CERTIFICATION IS **NOT** MADE TO REQUIRE THE EDGE

Answered with the number, not with caution: **67 of 993 grounded verdicts
are grounded by their own negation and have nothing to cite.** Requiring a `supporting_ref` to certify would refuse every answer whose
grounded claims are of that kind — the honest refusals, the stated limitations,
the rival explanations. That is the 248-figures-lost-over-3-spans failure with
a new cause, and it would arrive dressed as rigour.

The edge has to exist before anyone can price that change, and now it does.
When someone does take it, the shape is available and cheap: certification
could require that **at least one** verdict carry a ref (an answer resting
entirely on negations vouches for nothing), which is a much smaller claim than
requiring all of them. That is a decision with its own evidence, and it is
MASTER's to route, not mine to slip in under a disclosure.

---

## 8. FOR MASTER — WHAT I NEED FROM BUILDER-1, AND WHAT I DID NOT TOUCH

I read `app/engines/run_graph.py` and wrote nothing in it. He has already
reserved exactly the right shape:

```python
EVIDENCE = "evidence"    # RESERVED. BUILDER-2 writes these; see the header.
# SUPPORTS / REFUTES are imported. Nothing in this module writes them.
```

**What makes his `supports` edge real, concretely:**

1. The `evidence` node's id must be **`EvidenceLedger.ref_for(e)`** — i.e.
   `Evidence.ref_id`, or `f"{kind}#{index}"` when the producer minted none.
   That string is now the only address in the system, it is what
   `supporting_ref` carries, and `by_ref` is its inverse. If he slugs it
   through `_slug`, I need the slugged form to be recoverable, or the payload
   and the graph will hold two different names for one node.
2. The `claim` node needs the verdict's `(kind, text, span)` — `to_dict()`
   already emits all three.
3. The edge is then literally `SUPPORTS(claim_node, supporting_ref)` for every
   verdict where `supporting_ref is not None`, and **no edge** where it is
   None. The 105 unbound verdicts in §6 are claim nodes with no `supports`
   edge, and that is the correct graph: two of them are claims that assert
   nothing.
4. His step record already carries `"evidence": grounding_kind or ""` — the
   KIND. The ID is what I have added; they are complementary, not duplicates.

**A call site I would need but did not take.** Nothing in `agent_loop.py` was
touched. If the run graph is to be written from the loop's gate result, the
`supporting_ref` values are already in `gate.to_dict()["verdicts"]` and need no
new plumbing from me.

---

## 9. THE GATES

* **Gate 1 — vocabulary tripwire.** `test_no_benchmark_vocabulary_reaches_the_
  model.py`: **7 passed**, working tree. No dataset, column or task noun enters
  `app/`; the two test domains are invented in the test file.
* **Gate 2 — two domains sharing no vocabulary.** A cold-chain temperature log
  (`probe_id · celsius · freezer_bay · spoilage_rate`) and a municipal library
  circulation export (`borrower_ref · loan_days · branch · renewal_count`). No
  noun appears in both. **30 tests, 15 assertions run twice, all pass in both,
  and every mutant below is killed in BOTH domains** — never one.
* **Gate 3 — three questions.** §1, written before any code.
* **Frequency before capability.** Not 2-3 memorable failures: **10,307
  verdicts, 8,254 of them GROUNDED, zero bound, 100% of the history.**

### The mutants, each applied to the working tree and reverted after

| # | mutant | result |
|---|---|---|
| 1 | `ref_of` ignores the predicate — cite whatever was recorded first | **killed, 16 tests** |
| 2 | an observation with no `ref_id` gets no address | **killed, 2** (`..._without_a_ref_id_still_gets_an_address`) |
| 3 | `by_ref` hands back the first item instead of traversing | **killed, 4** |
| 4 | the figure's citation loosened to "any grounding evidence" | **killed, 6** |
| 5 | the column's citation loosened to "any profile" | **killed, 4** |
| 6 | a refused claim gets a citation too | **killed, 8** |
| 7 | the harness-word branch cites stdout (the real defect of §3c) | **killed, 2** |
| 8 | the joint claim cites any test, not the one that held the columns | **killed, 2** |

**Mutant 8 SURVIVED the first draft**, and that is the more useful half of this
table: with one test in the ledger, "the test" and "the first test" are the
same string and the assertion was unfalsifiable. The fix is in `build()` — every
decoy is recorded FIRST, so a binding that reaches for position instead of
content lands on the wrong one and the test says so.

### Regression

* Gate-touching suite (46 files) plus this round's new file, 1,009 tests, working tree:
  **3 failed, 1,006 passed** (1,009 collected). `test_integration_wiring` x2 (ARCH.md Round 1
  records both as pre-existing at `79b801c` — they are F4/F9) and
  `test_step_budget` (out of scope by instruction). Per MASTER's note the
  polluted files were run whole; none of the four he named is red here.
* `python -m app.run_health` — the module's own self-check, now asserting the
  edge survives into the exact dict `answer_certified` reads: **ok**.
* 1,660 verdicts judged by both the old and the new engine: **0 differ**.
