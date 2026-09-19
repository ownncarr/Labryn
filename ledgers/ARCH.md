# ARCH.md — Agent B, architecture log

**Round 1. Input: FIELD.md F1 (layer `verification`). Code under test: `79b801c`,
working tree clean at the start; every measurement below names the code it ran.**

---

## 1. THE INVARIANT

> **When an answer tells the user their data does not carry something, that is a
> claim about the user's files, and it is checked against the files — not against
> the sentence it is written in. A profile can REFUTE an absence; it can never
> ESTABLISH one, because the name being denied is the writer's own choice.**

No benchmark appears in that sentence, and it is the whole of the change. A user
with a sales export and a question about a column they believe they have is
exactly the case: if the system says "your export has no order date", that
statement must be true of their export or be withdrawn, and if nobody opened the
file it must not be stamped with the system's highest confidence.

---

## 2. THE FIVE CHARTER QUESTIONS, ANSWERED BEFORE ANY CODE

**(a) What real user workflow fails the same way?**
Every analysis over a dataset whose schema the user knows better than the agent
does — which is every analysis, because it is the user's own export. The failure
is one-directional and terminal: a wrong number gets argued with, a false
"your data cannot answer this" ends the conversation and the user concludes
their data is inadequate. It is also the cheapest wrong answer for a model to
produce, because it needs no computation, and the harness paid it the highest
confidence available (`certifiable: true, confidence: 1.0`).

**(b) Is it deterministic enough to leave the prompt?**
Yes, in the half that matters. "Is this name in the profile this run recorded"
is a string comparison over the user's own data, with the spelling half already
solved in `column_surface_forms`. It needs no model, no threshold, and no
network. The half that is NOT deterministic — whether a missing name could have
been *derived* from the names present — is excluded on purpose; see §6.

**(c) Existing engine, new engine, or no engine?**
Existing. `antihallucination.py` already owns "judge this text against the
ledger", already parses claims by kind, and already has both halves this needed
(`column_surface_forms` for spelling, `_qualified_before`'s precedent for
polarity). It had every claim kind except the one the refusal is made of. A new
engine would have been a second copy of the entity vocabulary.

**(d) Does this improve Labrynn if the benchmark disappears?**
It improves it *more*. The benchmark asks single questions of fixed files;
a real user brings files nobody has profiled, and the "you never looked" branch
— an absence asserted about a file this run holds no profile of — has no
benchmark instance at all. It exists because the claim is unverifiable, not
because a task scored wrong.

**(e) Does it reduce LLM dependence?**
Yes, and measurably in kind: the load-bearing clause of an abstention moves from
unjudged prose to a judged claim, and the refusal handed back carries **the
profile row itself**, not an instruction to go and check. No prompt got longer
in the general case; a refusal appears only when the run's own record
contradicts its own answer.

---

## 3. THE ACTION, AND WHAT WAS REJECTED

**CHOSEN — `patch engine`: give the verification layer the claim kind it was
missing.** `ClaimKind.ABSENCE` — a negative existence claim — extracted from
abstention prose and judged against the run's recorded profiles, per file, with
the blocking half wired into the abstention bounce `agent_loop` already budgets.

**Rejected alternatives:**

| Option | Why not |
|---|---|
| **Add a deterministic derivation engine** (refute "no month column" from `year` + `day_of_year`) | This is the shape F1's own example needs, and it is the one thing I may not build. `test_a_variable_that_is_not_a_column_is_not_absent.py` measured the class over 273 stored runs and found it at **zero**, held the specification in reserve, and recorded that building it would be "the seventh reinvention this council has nearly committed". Two new instances do not overturn a 273-run measurement. |
| **Extend `_judge_entity` with a polarity flag** | Smaller diff, wrong shape. A negated presence claim is not a presence claim with a sign bit: it has a different evidence requirement (the profile of the file it names), a different failure when unchecked (over-abstention, not fabrication), and a verdict that can never be GROUNDED. Folding them would have made the entity judge mean two things. The polarity bug is still fixed — the absence clause now *owns its span* and the entity extractor skips it. |
| **Make `blocks: true` actually block at finish (F9)** | Correct, and larger than this round. It changes the contract of every gate at once and needs its own evidence about what then becomes unshippable. This round wires *one* verdict to *one* existing consequence, and F9 stands unfixed. |
| **Fix the falsifier inversion (F4) or the leakage/gate collision (F8)** | Both real, both `verification`, both a different engine (`adjudicate`, `screen_leakage`). The charter says ONE action; three would have been three shallow ones. |
| **Tell the model to check the profile before abstaining** | Advice. Measured failing six times in this codebase. Explicitly rejected by the charter. |

---

## 4. THE TEST, WRITTEN FIRST, AND THE MUTANTS IT KILLS

`backend/tests/test_an_absence_is_checked_against_the_profile.py` — 18 tests,
**synthetic data built in the file**: a five-column shipment log
(`order_ref, ship_date, carrier_code, region, cost_usd`) chosen for its shapes,
not its content — one column a person would write with a space, one plain name,
one field that is genuinely not there, and one file the run never opens.

It is **two-sided by construction**, which is the requirement: the same detector
has to fire on a false "I cannot" and stay silent on a true one.

Mutation results, each applied to `app/engines/antihallucination.py` at the
working tree and reverted after (`pytest -q -p no:randomly`, 18 tests):

| Mutant | Result |
|---|---|
| 1. a name the profile cannot see counts as GROUNDED evidence of absence | **killed** — `test_a_true_absence_is_not_evidence_that_it_is_absent` |
| 2. compare names literally (drop `column_surface_forms`) | **killed** — `test_a_prose_spelling_of_a_present_column_is_still_present` |
| 3. ignore which file the claim is about | **killed** — `test_an_absence_about_a_file_this_run_never_profiled_is_unverifiable` |
| 4. fire on the wording rather than the data (always CONTRADICTED) | **killed, 5 tests** — including both honest-refusal controls and the end-to-end one. This is the bug restated, and it does not survive. |
| 5. let the entity judge keep reading an absence as a presence | **killed** — `test_the_entity_judge_does_not_read_an_absence_as_a_presence` |
| 6. drop the containment rule and read names from anywhere in the clause | **killed, 2 tests** — `test_a_denied_RELATIONSHIP_is_not_a_denied_COLUMN` |

Mutants 1, 2, 3, 5 and 6 were re-run against the final tree after the
containment rule landed; each is killed by the test named beside it, and by no
other. Mutant 4 was run against the first draft.

**TWO DEFECTS OF MY OWN THAT THE TESTS FOUND, both recorded because they are
the reason the test came first:**

1. *An off-by-one in the filename lookup.* The sentence the judge reads the
   filename from started at index 1 when the answer had no preceding sentence,
   so the file-scope branch was matching `hipment_log.csv` — and therefore
   firing the "you never profiled that file" branch on a file that WAS
   profiled. It surfaced because mutant 1 was **not** killed: the test that was
   supposed to fail passed, which meant the code was reaching the wrong branch.

2. *The detector blocked a correct sentence.* Measured on the working tree:
   `"There is no relationship between region and the cost_usd column"` produced
   `absence 'cost_usd' -> CONTRADICTED` and made the answer unsafe. A negation
   followed anywhere later by the word "column" was being read as a denial of
   every column name in between — so a correct null result was refused with the
   user's own schema. The fix is the **containment rule**: candidates are read
   only from the stretch between the negation and the field noun it governs,
   and that stretch must be a determiner followed by a clean run of at most
   four names. One stray prose word and the clause is not about a field.
   `test_a_denied_RELATIONSHIP_is_not_a_denied_COLUMN` is that defect, kept.

---

## 4b. THE USER STORY, RUN

The invariant's own example — a sales export and a question about a column the
user believes they have. `AntiHallucinationEngine.check` at the working tree,
against a profile of `sales.csv (order_id, order_date, sku, net_amount)`:

```
BLOCKED | absence 'order_date'  contradicted | "The export does not contain an order_date column, so monthly totals cannot be produced."
passed  | absence 'ship_date'   unverifiable | "The export does not contain a ship_date column, so delivery time cannot be computed."
BLOCKED | absence 'net amount'  contradicted | "sales.csv has no net amount column."
BLOCKED | absence 'order_date'  contradicted | "No order_date field is present in sales.csv."
BLOCKED | absence 'order_date'  contradicted | "The dataset does not include a column named order_date."
passed  | (no absence claim)                 | "There is no relationship between sku and net_amount."
```

Four phrasings of the same false "I cannot", all caught, including the one
written in prose without the underscore. The true "I cannot" and the true null
result both walk through.

---

## 5. THE DIFF

```
 app/engines/agent_loop.py        |  43 +++++++
 app/engines/antihallucination.py | 286 +++++++++++++++++++++++++++++++
 tests/test_an_absence_...py      | 353 +++++++++++++++++++++++++++++++ (new)
```
329 added lines in `app/`, of which **~176 are executable** (the rest is the
recorded reasoning this codebase keeps in prose) and roughly half of those are
the two word lists. Nothing was deleted; no existing behaviour was rewritten.

* `ClaimKind.ABSENCE` — the missing kind, with the note on why ENTITY is not it.
* `EvidenceLedger.columns_by_file()` / `profiled_files()` — the merged column
  universe is the right shape for "does this exist anywhere" and the wrong shape
  for "does THIS FILE have it". An absence claim is always about a named file.
* `_ABSENCE_TRIGGER_RE` + `_FIELD_NOUN_RE` + `_absence_clause` /
  `_absence_candidates` — read the prose forms of "this is not here" and pull
  out the field the clause is about. **The containment rule is the whole
  design**: candidates come only from the stretch between the negation and the
  field noun it governs, and that stretch must be a determiner followed by a
  clean run of at most four names (coordination aside). One prose word in it
  and the clause is not about a field — which is why "there is no evidence that
  region drives cost" and "there is no relationship between region and the cost
  column" produce no claim at all. It is also what makes a bare `no` safe as a
  trigger, so "no order_date field is present" is caught alongside "does not
  contain an order_date column".
* `extract_claims` — absence is extracted **first** and owns its span; the
  identifier extractor skips what it covers. That is the polarity fix.
* `_judge_absence` — three outcomes, none of them GROUNDED:
  CONTRADICTED (blocking) when the profile lists it; UNVERIFIABLE **and
  unresolved** when the claim names a file no profile was taken of, or the run
  profiled nothing (an absence nobody looked for may not certify); UNVERIFIABLE
  otherwise, which neither blocks nor denies certification — the honest refusal
  pays nothing.
* `AgentLoop._abstained_against_the_profile` — the third gate on a non-answer,
  seated in the existing `abstention` list so it shares the one budgeted bounce
  and cannot loop. It fires only on CONTRADICTED, and the refusal it hands back
  is the profile row.

**REGRESSION.** `pytest -q -p no:randomly` over **the whole of `tests/`** at the
final working tree, split into two runs only so the halves could be scheduled
(58 files that touch the gate / ledger / certification / abstention, found by
grep; and the 228 that do not):

```
gate-touching : 1,280 passed,  2 failed            in 2m28s
the remainder : 4,564 passed,  3 failed, 5 xfailed in 13m36s
              -------------------------------------
total         : 5,844 passed,  5 failed, 5 xfailed
```

**All five pre-exist at `79b801c`** — verified by `git stash`, running those
three files on the clean tree, and getting the same five:

```
test_integration_wiring.py::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
test_integration_wiring.py::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
test_prompt_compression.py::test_every_schema_property_survives_compression
test_sandbox_denies_secrets_and_ledger.py::test_the_ledger_database_cannot_be_{read,written}
```

The first two are FIELD.md's F4/F9 standing in the test suite — a blocking
adjudication that no longer blocks. None of the five is mine to claim or to fix
in this round. **Zero new failures.** A single whole-suite run on an earlier
draft of this change gave the same five against `5,841 passed`; the `+3` here
is the three tests added when the containment rule landed.

The benchmark-vocabulary tripwire
(`test_no_benchmark_vocabulary_reaches_the_model.py`) passes on the final tree.

**WHAT THE GATE STILL REFUSES.** Nothing was relaxed; one thing was added. The
entity judge still contradicts an invented column named in a *positive* claim —
that path is untouched except that it no longer fires inside a negation, where
it was agreeing with the sentence while calling it a contradiction. Verified by
`tests/test_antihallucination.py` (105 passing alongside the neighbours) and by
`test_the_entity_judge_does_not_read_an_absence_as_a_presence`, which asserts
the suppression is scoped to the absence clause and nowhere else.

---

## 6. WHAT I DID NOT FIX — stated plainly

**This does not catch FIELD.md's run 3 (the one MASTER pointed at), and I am not
going to pretend otherwise.** That answer denied a `transaction_date` or `month`
column over a profile holding `year` and `day_of_year`. Neither denied name is
present under any spelling: the claim is false *semantically* — a date in
decomposed form — and no comparison of names to names can reach it. Refuting it
needs the derivation detector this repository measured at zero instances and put
in reserve, and I will not build it on two new instances.

What run 3 gains is narrower, and I measured it rather than asserting it —
`AntiHallucinationEngine.check` at the working tree, against a synthetic
five-column profile of that shape (`ref, merchant, year, day_of_year, amount`,
with the year recorded so the numeric claim grounds exactly as it did live):

```
before (FIELD.md, 79b801c) : certifiable True   confidence 1.0
                             verdicts: causal "because" grounded, numeric "2023" grounded
after  (working tree)      : certifiable True   confidence 0.5
                             verdicts: causal "because" grounded, numeric "2023" grounded,
                                       absence "transaction_date" unverifiable,
                                       absence "month"            unverifiable
```

The load-bearing clause is now two judged claims instead of invisible prose, and
"All 2 checkable claims traced to recorded evidence" becomes 2 of 4. **It still
certifies, and that is the honest outcome**: on names alone the claim is true,
and this engine judges names. Confidence 1.0 on that answer is no longer
reachable; a verdict of false is not, and would require the semantics above.

**It catches run 4 for the right reason.** That claim was about a rules file the
run never profiled; the old gate checked it against the *attached* dataset
instead and reached the right verdict from the wrong evidence. Measured on the
same probe, with the filename changed to a neutral one:

```
after : certifiable False   confidence 0.0
        absence "relative_fee" unverifiable, UNRESOLVED —
        "this answer reports that rules.json does not carry 'relative_fee',
         and this run recorded no profile of rules.json"
```

Also deliberately untouched:

* **F9 — `blocks: true` still does not block at finish, and `run_health` can
  still be true beside `safe: false`.** This round gives one verdict one
  consequence, through machinery that already existed. The general fix is a
  contract change across every gate and is its own round.
* **F4, F8** — the other two `verification` findings. Different engines.
* **Observed LEVELS are not consulted for an absence.** A value of a column is
  not a column, so "there is no <level> column" stays true and unrefuted. That
  is a deliberate false-negative, bought to avoid a false positive on a correct
  sentence.
* **A sub-token alias is not the same name.** `tier` is not accepted as
  `plan_tier` here, though `column_surface_forms` would offer it. Blocking is
  the expensive direction, so only a full rendering of the name refutes.
* **Absence claims are read from the answer's prose, not from a structured
  field.** A model that phrases a refusal without any of the trigger forms, or
  without naming a field at all, produces no absence claim — and is then caught
  by `_finish_with_no_answer`, which already refuses an abstention that names
  nothing checkable.

**No claim is made that anything got better on a benchmark.** Per the loop's own
standing measurement — 3/10 tasks flip between runs on identical code — a re-run
can show this crashed, never that it helped. The admissible evidence is the
invariant and the two-sided mutation table above.
