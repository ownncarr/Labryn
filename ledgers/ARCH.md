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


---
---

# ROUND 2 — the work succeeded and the delivery failed

**Input: FIELD.md PART III. Code under test: `ab597c7` / working tree. Every
measurement below names the code it ran.**

## 0. WHAT I MEASURED BEFORE DECIDING ANYTHING

The coordinator's brief said the bare string `Not Applicable` is "an
unconditional exit from every check" and that my §6 prediction about
`_finish_with_no_answer` was refuted. Both halves needed checking against the
code rather than relayed, so I drove the shape through the real loop
(`run_python` writes a file, the model then finishes `Not Applicable` /
`unanswerable`, synthetic 4-row CSV, working tree):

```
step 0 run_python ok=True produced=['shops.txt'] grounding=None
ledger.has_grounding        : False
_unread_output              : [(0, ['shops.txt'])]
_finish_with_no_answer(...) : ''          <- stands down, has_grounding is False
_abstained_on_a_measurement : 'REFUSED. You computed something and then reported
                               no answer. This run is holding its own result:
                               - step 0 (run_python) wrote shops.txt and nothing
                                 has read it back ...'
-> _abstention_bounced: True
-> final answer: 'Not Applicable'   stopped: ungrounded   status: failed
```

**So the gate is not missing and it is not blind. It fires, correctly, naming
the file.** The coordinator's premise is half right: `_finish_with_no_answer`
does stand down (its `has_grounding` guard — a script's stdout is not
grounding, by design), but its sibling catches exactly this shape and says so.

**What actually happens is worse than a blind gate.** The harness diagnosed the
failure precisely, spent its one bounce asking the model to fix it, the model
did not, and the run shipped `Not Applicable` — with `shops.txt` containing the
answer still sitting in the workspace, unread, unmentioned, and unreachable by
anyone reading the result.

That reframes all four instances the coordinator listed. It is not that nothing
noticed. **It is that the harness's only lever is asking the model again**, and
when the ask fails — or when the run ends for a reason that is not the model's
choice at all, like the step ceiling that ended the cross-file join — the result
the run computed is discarded in silence.

## 1. THE INVARIANT

> **A result the run produced belongs to the user, not to the model's
> willingness to mention it. A run that ends without reporting an answer while
> holding output it wrote and never read back must deliver that output itself.
> The run may fail; it may not silently discard what it computed.**

## 2. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this?**

Yes, and here is the sentence, containing no benchmark noun:

> *"I asked which of our sensors are drifting. It worked for four minutes, wrote
> `drifting_sensors.txt` into my project folder, and then told me it couldn't
> answer the question. The file has the answer in it."*

The workflow is any task whose answer is a LIST or a LOOKUP rather than a
statistic — which is most of what people actually ask a data tool. The list goes
to a file because that is what a script does with a list, and the file is where
it stays. A's own synthetic cross-file join is the second instance and touches
no benchmark either: `enterprise, $44,853.83` was computed three times, written
to `segment_totals.csv`, and delivered zero times when the run hit its ceiling.

**2. What does this still REFUSE?**

Everything it refused before, unchanged — because this is not a gate. It cannot
block, cannot certify, cannot change a stop reason, cannot turn an abstention
into a claim. It appends a harness-written, clearly-labelled block after the
model's words, through the `"\n\n---\n"` seam `run_health._model_part` already
knows to ignore, which is how the adjudication and measure-clash blocks already
travel. Concretely:

* A true "I cannot" that produced nothing is **byte-identical**. That is the
  honest-refusal control, in both test domains.
* A true "I cannot" that wrote a scratch file gets an appendix that says an
  artifact went unreported. It is still `unanswerable`, still uncertified, still
  not `finished`. Nothing was relaxed.
* A run that ANSWERED never triggers it at all — which is what keeps this away
  from the "a file was written and not read" rule the coordinator warned about.
  Logs, plots and scratch files are attached only on a run that already failed
  to report anything, where an extra paragraph is not a cost worth protecting.

**3. Would this exist if the model were better?**

Yes. Two of the four instances end for reasons the model does not control: the
cross-file join died at the **step ceiling** holding the figure, and the
circuit breaker had already locked the tool the harness was pointing it at.
A perfect model cannot deliver an artifact from a run that has ended. Delivering
what the run created is the harness's job in the same way `LoopResult.usage` is;
it is not a wording the model could have got right.

## 3. THE FREQUENCY CHECK — stated before building, because it outranks the gates

Three instances of the shape I am fixing (a fourth, the pipeline superlative, is
a different defect — §6). Three tasks, two benchmarks plus one synthetic user
task, three different exit doors. **That is above the noise floor for a SHAPE
and nowhere near enough for a RATE, and I am not claiming one.**

So the action is scoped to be **safe at any frequency**: it never blocks, never
certifies, never changes a door, never touches a run that reported an answer. If
the shape turns out rarer than it looks, the entire cost is an unread paragraph
on runs that had already failed. That asymmetry is the reason this is buildable
on three observations when a capability would not be.

## 4. THE ACTION, AND WHAT WAS REJECTED

**CHOSEN — `move logic from prompt to harness`.** `AgentLoop.run()` delivers the
run's unreported produced output itself, on the way out, in the one place every
exit door routes through.

* `run_health.reported_an_answer(answer)` — the single definition of "came back
  with something, as opposed to a way of saying no". It composes the three
  ingredients that module already owns (`_model_part`, `_is_abstention`,
  `HARNESS_NON_ANSWERS`); a second copy of them in `agent_loop` is how this pair
  drifts.
* `AgentLoop._quote_artifact(path)` — one produced file rendered for a reader.
  Text is quoted, non-text is reported by size and not pasted, long files are
  cut at a byte ceiling, and a file that has vanished returns a sentence rather
  than raising out of a run's last step.
* `AgentLoop._unreported_output(result)` — nothing when the run reported an
  answer, nothing when it holds no unread output, otherwise a labelled block.
* The hook, after the gate and before the return, wrapped so it can never be the
  thing that breaks a run.

**Rejected alternatives:**

| Option | Why not |
|---|---|
| **Make `Not Applicable` blocking** | The coordinator's trap 1, and it is a real trap: a true "I cannot" is a legitimate conclusion, and this project has a standing measurement of what happens when the harness argues a model out of one. This action blocks nothing. |
| **Put the file's CONTENTS into `_abstained_on_a_measurement`'s refusal** | The obvious move, and it is still advice — a better-worded ask, routed through a model with one bounce left. Measured: the existing ask already names the file and the run still shipped the non-answer. It also cannot fire at all on a ceiling exit, which is two of the three instances. |
| **A general "a file was written and never read" rule** | The coordinator's trap 2 — it fires on every log, plot and scratch file. Scoping it to *runs that ended without reporting* removes the whole class: a successful run is never touched. |
| **An allow-list of file types worth surfacing** | The last round's suffix gate, which refused a correct answer for being a `.txt`. Decided by content and size instead. The second domain proves this is not decoration: the suffix mutant is invisible to the retail domain's `.txt` and killed by the ward domain's `.md`. |
| **Make `run_health` False for a run that discarded its own output** | Correct, and not mine to take quietly: `assess` documents its health rules as decisions with prerequisites and an inbox. It also becomes partly moot — the answer is no longer a bare non-answer. Left alone, and named in §6. |
| **Carry the conclusion into the saved pipeline (the wedge)** | A different defect in a different record; see §6. |

## 5. THE TWO-DOMAIN PROOF

`backend/tests/test_a_result_the_run_produced_is_not_the_models_to_withhold.py`
— 12 tests. **Gate 2: every behavioural test runs twice over vocabularies that
share no nouns.**

| | domain A | domain B |
|---|---|---|
| subject | a retail takings export | a hospital equipment register |
| columns | `shop`, `takings` | `device`, `hours_since_service` |
| operation | the distinct entries | the entries appearing more than once |
| artifact | `shop_list.txt` | `repeat_devices.md` |

Mutation results (`pytest -q -p no:randomly`, 12 tests), each applied to
`app/engines/agent_loop.py` at the working tree and reverted after:

| Mutant | Result |
|---|---|
| 1. attach on every run holding an unread file | **killed, both domains** — `test_a_run_that_answered_is_never_appended_to` |
| 2. attach only when the model chose to abstain | **killed, 3 tests** — the ceiling exit, where no model was asked |
| 3. attaching promotes the run to `finished` | **killed, 4 tests, both domains** — `test_the_attachment_does_not_promote_the_run` |
| 4. decide what to quote from the file's suffix | **killed, 3 tests** — and see below |
| 5. the attachment replaces the model's words instead of following them | **killed, both domains** |

**Mutant 4 is the one that justifies the whole second-domain rule.** An
allow-list of `.txt` and `.csv` passes every retail test in the file. It is
killed by the ward domain, whose artifact is a `.md`, and by the content test's
extensionless file. **Pass on one domain and fail on the other is exactly the
signature the gate exists to catch, and it appeared on the first mutant that
could produce it.**

The controls are the other half and they run in both domains too: a run that
ANSWERED is never appended to, and an honest refusal from a run that computed
nothing comes back byte-identical with its stop reason intact.

## 6. WHAT I DID NOT FIX

- **The pipeline superlative (the coordinator's instance 3) is a different
  defect and I did not touch it.** That run *answered*, correctly. What failed
  is the saved record: the pipeline carries the transform and not the
  conclusion, so a replay six months later returns three numbers in the shape of
  last quarter's and no statement that the finding inverted. It needs the
  pipeline to carry an answer and the replay to compare one — a contract change
  in a different engine, with its own two-sidedness to get right (a recomputed
  figure that MOVED is not the same as a conclusion that INVERTED). Bundling it
  here would have been two shallow actions instead of one.
- **`run_health` still reports `True` for some runs that discarded their own
  output.** `assess` treats its health rules as decisions with prerequisites,
  recorded in an inbox rather than taken in passing, and I am not taking one in
  passing. What changed is that such a run's answer now carries the artifact, so
  the reader is no longer told nothing.
- **F9 still stands** — `blocks: true` is still a label at the finish gate.
  Untouched for the second round running, and still the largest verification
  defect on FIELD.md's list.
- **The circuit breaker that blocked the correct call** (join trace, step 7)
  is real and is not this defect. It is a recovery-policy finding.
- **A refusal written as a SENTENCE is treated as a report, and gets no
  attachment.** `reported_an_answer` reads the model's own words: a bare
  `Not Applicable`, an empty answer or one of the harness's own non-answers is
  "said nothing"; *"the data cannot answer this because ..."* is a finding and
  is left alone. So a run that computed something, wrote it to a file, and then
  wrote a prose refusal over the top is NOT reached. That is deliberate rather
  than overlooked: the line is **the run said nothing**, not **the run said
  something I disagree with**, and crossing it is how a harness argues a model
  out of an honest refusal — the failure this project has already measured the
  cost of. Verified, 11 phrasings, `run_health.reported_an_answer` at the
  working tree: 0 mismatches against the classification written before running it.
- **Nothing here improves a wrong answer into a right one.** The attachment is
  labelled as unchecked output and is deliberately not gated, not certified and
  not counted as evidence: it is the run's own artifact, shown to a user the
  harness would otherwise have sent away empty-handed.

## 7. THE DIFF, AND WHAT IT RUNS

```
 app/engines/agent_loop.py  |  94 ++++++++++   (one constant, two methods, one hook)
 app/run_health.py          |  22 ++++++      (one predicate, beside the two it composes)
 tests/test_a_result_...py  | 312 +++++++++   (new, 13 tests, two domains)
```
**116 added lines in `app/`, of which 52 are executable.** Nothing deleted, no
existing behaviour rewritten, no existing gate touched.

What a user now receives from the run that used to send them away empty-handed,
in both domains (real loop, working tree):

```
stopped: ungrounded   status: failed   certifiable: False
Not Applicable

---
THIS RUN PRODUCED OUTPUT IT NEVER REPORTED. The harness is showing it because
the run ended without an answer; it has not been checked and nothing here is a
finding.
  shop_list.txt:
    bright side, kettle lane, pier six
```

```
stopped: unanswerable   status: complete   certifiable: False
Not Applicable

---
THIS RUN PRODUCED OUTPUT IT NEVER REPORTED. ...
  repeat_devices.md:
    pump 4
```

The second one also shows what §6 admits: `status: complete` on a run that
answered nothing is the pre-existing health contract, and it is still wrong. It
is now wrong beside the answer rather than instead of it.

## 8. REGRESSION

`pytest -q -p no:randomly` at the final working tree, over **every test file
that touches `AgentLoop`, `run_health` or `LoopResult`** — 1 278 tests, found by
grep, not by hand:

```
1,265 passed, 3 failed, 5 xfailed in 5m25s
```

The three failures are the **same pre-existing ones round 1 verified by
`git stash`** at `79b801c`:
`test_integration_wiring::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch`,
`test_integration_wiring::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second`
(both of which ARE F9 standing in the suite) and
`test_prompt_compression::test_every_schema_property_survives_compression`.
**Zero new failures.** `run_health.demo()` — that module's own runnable
self-check, every case of which is one its contract previously got wrong —
passes. The benchmark-vocabulary tripwire passes.

## 8b. CORRECTION TO §8 — the whole suite, and a measurement I got wrong

§8 reported a 1 278-test subset and inferred "zero new failures" from it. The
whole suite has now been run to completion on a **quiet tree with nothing being
edited underneath it**, at `c6ea62c`:

```
5,859 passed, 6 failed, 5 xfailed in 14m54s
```

Six, not five. The extra one is
`test_step_budget::test_the_ceiling_really_moves_inside_a_real_run`, asserting
`stopped_reason == "max_steps_partial"` and getting `futile_loop_partial`.

**It is not mine, and I proved that rather than arguing it.** `git stash` could
not settle it — by then this work was already committed, so stashing was a
no-op and the "clean tree" it produced still contained the change under
suspicion. **A stash proves nothing once your own work is in HEAD.** So I built
a detached worktree at `d461543` ("Stop futile recovery loops and accept derived
target aliases", merged in from origin after this work), confirmed it holds
none of this change (`grep -c _unreported_output` → 0), and ran the test there:

```
d461543  my code present? 0
FAILED tests/test_step_budget.py::test_the_ceiling_really_moves_inside_a_real_run
```

The other five are the pre-existing set round 1 verified at `79b801c`.
**Zero new failures stands, on the whole suite, by measurement.**

### THE MEASUREMENT I GOT WRONG, recorded because it cost real credibility

An earlier whole-suite run reported **15 failed / 5,846 passed** — ten beyond the
known set. Every one of the ten was a source-scanning or cross-table drift test
(`test_every_write_tool_the_loop_has_is_classified`,
`test_the_runtime_guards_and_the_table_cannot_drift`,
`test_the_block_is_rebuilt_on_every_turn`, …) — tests that read
`agent_loop.py` **from disk**. I edited that file twice while the suite was
measuring it. Re-running all eleven affected files on a settled tree gave
`5 failed, 151 passed`: the ten were my own artefact.

Standing Order 4 says a measurement names the code it ran. This is its corollary
and it is not implied by the original: **the code a measurement runs must not
change while the measurement is running.** A 22-minute suite is 22 minutes of
frozen tree, and treating it as background work I could edit around produced a
ten-failure phantom that looked exactly like a real regression.

---

# BUILDER-R3 — GATE 3, ANSWERED BEFORE THE CODE

Two items: the **identification verdict** (item 6) and **reproduction routing**
(item 4). Committed ahead of any change to `multivariate.py`, `adjudicate.py`
or `affordances.py` so the ordering is in `git log` rather than asserted.

## ITEM 6 — THE IDENTIFICATION VERDICT

### 1. Delete both benchmarks from the world. Would a real user have filed this?

Yes, and it is the worst bug in the list, because the answer is wrong in the
direction of confidence.

**The user:** anyone who holds two measurements that move together and asks a
tool which of them the outcome follows. **The workflow:** they add the obvious
control, the effect stops being significant, and they are told the control
explains it. When the feature and the control carry nearly the same information
in those rows, that conclusion is not available from that comparison: the
standard error exploded, and a wide interval around zero is not a measurement
of zero. The harness already knows the difference and computes it. The user is
handed the other reading.

The sentence needs no benchmark noun: *"it told me my spend has no effect once
I control for size, and the two are collinear, so it cannot possibly know
that."* The two claims are opposites — "we cannot separate these" versus "this
one does nothing" — and the second one closes a budget line.

### 2. What does this still REFUSE?

- It still refuses to say `not_identified` off anything but numbers the harness
  re-computed: the verdict is `check_sign_reversal`'s, unchanged, and it fires
  only when the crude effect was significant, every conditioned estimate covers
  the null, AND the variance inflation crosses the threshold. A merely
  non-significant adjusted estimate is still `confounded`, which still says the
  control explains it.
- The new adjudication verdict still refuses to be a confirmation OR a
  refutation: `ASSUMPTION_VIOLATED` blocks, and blocking is durable. A re-run
  on a filtered subset cannot clear it.
- The answer-scan still refuses to fire on a sentence that does not name the
  feature or the target. A general "no effect" anywhere in the answer — the
  phrase appears in the harness's own adjudication boilerplate — is not enough;
  the sentence must be about this pair.
- **It does not refuse the answer.** It appends. A run may still report a null
  and be finished; what it may no longer do is report one without the harness's
  contradiction printed beside it.

### 3. Would this exist if the model were better?

**Yes — harness.** A better model asked "does the control explain it?" would
still have to compare the standard errors to know that the question has no
answer in these rows, and that comparison is arithmetic. The failing shape is
already measured six times as "ask the model to word it better", and the
charter's reject condition names it: depends on one LLM behaving nicely. The
conversion from a computed verdict to the words a reader sees must be done by
the harness or it is not done.

## ITEM 4 — REPRODUCTION ROUTING

### 1. Delete both benchmarks from the world. Would a real user have filed this?

Yes. **The user:** someone who drops a short report and its data into a
workspace and says *"check these numbers against the data."* **The workflow:**
the tool reads the report, recomputes, and writes a prose comparison — which is
an adjudication performed by the model, in sentences, with no verdict, no
tolerance and nothing a reader can re-run. The protocol that does it properly
exists and is never offered, because the affordance that names it requires the
report to be a PDF. A report in plain text is a report.

No benchmark noun is needed: *"I gave it a write-up and a CSV and it eyeballed
the comparison instead of checking it."*

### 2. What does this still REFUSE?

- It refuses to name the protocol in a workspace that holds only ordinary
  prose. **Measured, and it changed the design:** `candidate_report` returns
  figures for **4 of 4** README files tested, so "the document has numbers in
  it" is not a trigger — it is the cry-wolf shape the vocabulary gate's own
  charter warns about. The content trigger is a figure sitting under a **Table
  or Figure label**: 423 markdown documents on this disk, **4** have one, and
  three of those are this project's own ledgers.
- It refuses the user's literal token list. **Measured over 273 recorded
  objectives:** `table` alone fires on 6, and 5 of the 6 are ordinary analysis
  ("profile the attached table", "our customer table", "build me the regional
  rate table"). `reproduc*` as a stem fires on "so the work is reproducible and
  auditable", which is a logging request. Routing on those nouns is a guard
  that cries wolf, and a guard that cries wolf gets deleted.
- It removes nothing. The rule is **fail-open**: it adds `reproduce` to the
  reachable set, never subtracts. A user whose phrasing misses the pattern
  keeps every tool they had — which is the defect `_objective_asks_for_
  relationship_map` was flagged SUSPECT for.

### 3. Would this exist if the model were better?

**Yes — harness.** A better model cannot call a tool whose specification was
compressed out of its schema because nothing established it was reachable. The
route is decided before the model is asked anything.

---

# BUILDER-S3 — GATE 3, ANSWERED BEFORE THE CODE

**The defect.** `affordances._text_documents` names `.md`/`.txt`/`.rst` files
to the agent and tells it to open them with `read_file`. `read_file` is not in
`_GROUNDING_TOOLS` — deliberately, and it must stay out. `read_document` is,
and it **refuses** those suffixes. So the harness points at the one document
that says what a column MEANS and routes it to the one reader whose output is
certified as not-evidence. Measured at `547a92f` over the real workspace:
**386 `.md` documents in 205 of 680 projects; `read_document` opens 0 of them;
0 of those 205 projects' affordance blocks name a grounding tool.**

### 1. Delete both benchmarks from the world. Would a real user have filed it?

Yes, and the sentence needs no benchmark noun. An analyst drops
`methodology.md` beside `receipts.csv` and asks for the figures to be checked.
Labrynn's own preamble tells them the definition is in `methodology.md`, the
agent reads it with `read_file`, quotes the rate the note states — and the
grounding gate blocks the answer, because nothing in the ledger holds that
number. **"It read my methodology note and then said it had no source for the
number written in my methodology note."** The README, the codebook, the data
dictionary and the manual are plain text far more often than they are PDFs;
the comment at `affordances.py:415` has said so, correctly, since the offer
was written.

### 2. What does this still REFUSE?

- **`read_file` grounds nothing, for any suffix, unchanged.** Same file, two
  tools, two verdicts. `write_file("n.md","r = 0.94"); read_file("n.md")` is
  still not evidence, and that is the whole reason the fix is a ROUTE and not
  a widening of `_GROUNDING_TOOLS`.
- **`read_document` still refuses `.py`, `.json`, `.csv`, `.yaml`, `.log`,
  `.html`, `.ipynb` and no-extension files.** Plain text is not the criterion;
  being a DOCUMENT is. Admitting `.py` would let a run certify a figure it
  read out of its own script — the write→read hole with a new key.
- **A plain-text read never claims to have read what is not there.** A 0-byte
  file is still `ok=False`; a whitespace-only file is `blank`, not text; a
  mis-named binary is refused rather than transcribed as mojibake at 0.99.
- **`_invented_formula` still refuses** a finish resting on a self-authored
  `derive` while the documents sit unopened.

### 3. Would this exist if the model were better?

**No — harness.** A perfect model calling `read_file("manual.md")` still
produces an ungrounded read, because the label belongs to the TOOL and is
attached by the harness, not by the model's intent. And the better model is
doing exactly what the preamble told it to do. No prompt reaches a route that
does not exist.

---

# GATE 3 — BUILDER-W1, Wave 3 item 1 (Provider Reliability Layer)

Written before the code, at `6d3672c`. Census executed first; the answers below
rest on it, not on the brief.

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence contains no benchmark noun.** An analyst opens a
dataset, types a question, and the run comes back *"provider call failed:
Upstream error from <endpoint>: Internal Server Error"* having measured
nothing. They retype the same question and it works. The aggregator picked a
sick upstream; the harness had already learned how to route around exactly that
— `quarantine_endpoint` exists and `_routing()` honours it — and did not,
because the routing lesson is only ever applied to the NEXT provider call and
this run made no next call.

The user-visible defect is not "the model failed". It is **"the product blamed
the research for an outage in a machine it already knew how to avoid."**

### 2. What does this still REFUSE?

The discrimination is the feature, so the refusals are the deliverable. After
this change a completion is rerouted and retried **only** for `kind ==
"transport"`. It is still refused for:

- **`capability`** — the provider rejected a FEATURE. The strategy ladder is
  the remedy; a reroute would pay a second full ladder to learn the same thing.
- **`local`** — our own argument binding failed. Nothing was contacted. A
  reroute would blame a vendor for a harness bug, which is the documented
  incident that cost this project a day.
- **`context`** — the prompt was too long. Every endpoint refuses it.
- **`rate_limit`** — the provider asked for a WAIT. An immediate retry is the
  one thing it said not to do.
- **`auth`** — the key is wrong everywhere.
- **`refusal`** — the MODEL declined. That is research content, not
  infrastructure, and rerouting it is shopping for a provider that will say yes.
- **`budget` / `no_provider`** — nothing was attempted.
- **`timeout`** — the turn's wall clock is already spent; a retry cannot fit.
- **`unreachable`** — the breaker is open; the retry would hit the same open
  breaker, bill nothing and learn nothing.

And the quarantine still refuses **an unattributed failure**. `_quarantine_from`
takes a name only from `Upstream error from <X>:`; a transport error that names
no endpoint quarantines NOTHING, because guessing which endpoint served a call
removes working capacity on a guess. `_MAX_QUARANTINED = 3` still stands: past
a few entries a preference between endpoints becomes an outage, and `_routing`'s
own history is what an emptied funnel cost (14 endpoints to 0).

**The case that shows the refusal is real:** a model's own safety refusal, an
oversized prompt and our own `TypeError` all arrive at the same seam as a 502
and none of them reroutes. Measured in the false-positive table.

### 3. Would this exist if the model were better?

**No — harness, twice over.** A perfect model cannot answer a call that never
reached it, and cannot choose its own upstream: the endpoint is picked by the
aggregator and is visible only in the error text. Nothing in a prompt reaches
`_routing()`. This is infrastructure the model has no access to.

### The rule that outranks all three — frequency, measured

Declared honestly: **the stored corpus this was to be measured against no longer
exists.** `config.state_root()/labrynn.db` at `6d3672c` holds 0 runs and 0 steps
(69 pages, freelist 0 — schema only), and it is the only `.db` under the repo.
The baseline is therefore prior producers' measurements, cited to them, plus my
own execution of the shipped classifier. See `BUILD_PROVIDER.md` PART 2.

**What that frequency does NOT justify, and is therefore not built:** a fallback
MODEL list. An alternate route is free — same model, different upstream, already
supported by `_routing()`. An alternate MODEL is new configuration, a silently
weaker answer, and a second thing to keep in sync, and no measurement on record
shows a run dying where a different model would have helped and a different
route would not.

---

# BUILDER-D1 — GATE 3, ANSWERED BEFORE THE CODE

Round: **citable text reads are routed to the uncitable door.** Written before
`agent_loop.py` was opened for editing.

## 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**The consultant with a folder of policy memos.** She points Labrynn at a
shared drive of `.md` and `.txt` notes — no CSV anywhere — and asks which
memo carries the approved figure. The run greps, finds the one memo, opens it
with `read_file`, has the number on screen, and files the run as *"I could not
determine it."* She sees the right file named in the transcript and the right
sentence in the observation, and an answer that says nothing. Her bug report is
one line: **"it read the file and then told me it couldn't read the file."**

**The researcher with a paper and no dataset.** Same shape: `paper.md` in the
workspace, the run reads it, quotes nothing, because a figure quoted from
`read_file` is not evidence and the run knows it. Her workspace has no rows at
all, so `_LOCAL_GROUNDING` is empty, the ground gate declines to even fire, and
the only door that could have made her document citable was never taken.

Neither sentence contains a benchmark noun. Both are the same defect: **the
harness owns a route that turns a document into evidence, and nothing in the
harness puts the document on it.** Advice does — and advice is what failed.

## 2. What does this still REFUSE?

* **`read_file` is still not a grounding tool.** `_GROUNDING_TOOLS` is not
  edited. A `.py`, a `.csv`, a `.json`, a `.yaml`, an extensionless file, a
  `.log` read through `read_file` grounds exactly nothing, exactly as today.
  The promotion is keyed on `extract.TEXT_SUFFIXES` — the four suffixes whose
  content IS the file and which `read_document` already opens — and on nothing
  else.
* **It refuses a document the run wrote itself.** `write_file("n.md",
  "r = 0.94")` then `read_file("n.md")` promotes NOTHING: `_tainted_source` is
  already computed on every step from `_source_of(action)`, and the promotion
  declines when it is true. The laundering hole this module's docstring records
  is exactly as shut as it was this morning, and a run re-reading its own
  worklog gets the same silent, unannotated read it gets today — no new
  refusal text, no new evidence row.
* **It refuses to make the figure MEASURED.** The kind is
  `EvidenceKind.EXTERNAL_SOURCE`, which `antihallucination.REPORTED_KINDS`
  contains and `_provenance_of` reads. A document the run read is REPORTED.
  Nothing here can put a document's number in the measured pool, and the gate
  keeps telling the reader which pool a claim came from.
* **It refuses a failed read.** `ok` is false, nothing is recorded — an error
  message is not a document.
* **It refuses to spend a preamble token.** No new tool, no new enum member, no
  new sentence in `SYSTEM_RULES`, no change to the wire schema. The model is
  not asked to prefer a door. The alpha preamble must still measure 9,244.
* **It refuses to widen what `read_document` opens.** `extract.py` and
  `affordances.py` are not touched; `TEXT_SUFFIXES` is consumed, never
  redefined, and no fourth copy of that list is created.

## 3. Would this exist if the model were better?

**Yes — this is harness, and this project has the receipt.** A better model
would still be choosing between two doors that read the same bytes off the same
disk, where one is certified and one is not, and it cannot inspect
`_GROUNDING_TOOLS` to find out which. The offer already TELLS it, in 140
characters that `BUILD_TEXTDOC` added for this exact purpose, and the field run
an hour ago read that sentence and picked `read_file` anyway. Telling has now
failed here seven times. What a harness can do and a prompt cannot is decide
what the bytes are WORTH after they have arrived, which needs no cooperation
from the model at all.

## The rule that outranks all three — frequency, measured

`BUILD_PROVENANCE` §0 measured **54 of 255 runs (21%) reading a `.md` through
`read_file`**. `BUILD_TEXTDOC` §4 measured the population those runs read and
still on disk: **386 `.md` documents across 205 of 680 project directories**.
This is not a 2-3 failure capability; it is a fifth of all recorded runs.

---

# GATE 3 — BUILDER-E1, Wave 7 A-3 / A-4 (continuity: what crosses a run
# boundary, and what fails to). Written BEFORE the code.

**A-3** — one sentence of the previous model's prose travels across a model
switch, via `steps.description` -> the memory index -> `recall`'s
`matched: "..."` line. **A-4** — `store.append_step` is called from
`api/workflows.py` only, so a run driven straight through `AgentLoop` (every
benchmark, every field task) persists no `steps` rows at all.

## 1. Delete both benchmarks from the world. Would a real user have filed this?

**Yes, and the sentence needs no benchmark noun.** An analyst runs a project on
Monday on a capable model. On Friday the credits run out and a cheaper model
picks the same project up. Friday's prompt opens with

```
WHAT THIS WORKSPACE ALREADY ESTABLISHED THAT BEARS ON THIS TURN
  - [measured output] profile_dataset
      verdict: EXECUTION | id: <run>-agent-0
      matched: "I think the guarding is the interesting part here -- ..."
```

Monday's model's HUNCH, under a heading that says established, with a label
that says measured, with no attribution to say whose sentence it is. The user's
complaint is "why is it treating last week's guess as a finding" — a product
bug about provenance, which is the same class as a blocked finding rendered as
a plain sentence (`recall._GATED_KINDS`) and the same class as a `read_file`
number laundered into the measured pool.

For A-4 the user is the same person one workflow over: they ran the project
from a script, or an eval harness did, and the run that continues it gets
`evidence_refs: []` — every citation refuses, because the row the ref addresses
was never written. Measured elsewhere already: 16 `steps` rows across 4 runs of
96 in the live store; 0 of 89 runs held an observation anywhere durable.

## 2. What does this still REFUSE?

The target is not "stop recalling". Recall is useful and it keeps everything it
observed:

* **It still carries a step's measured stdout**, which is the reason steps are
  indexed at all (`"pearson r = -0.2376"` is the answer to a question someone
  asks again). It still carries the step's TITLE — the tool name, a harness
  fact — and its type.
* **It still carries findings with the gate's verdict verbatim**, hypotheses
  labelled NOT YET TESTED, and user messages. None of that changes.
* **It still refuses** everything it refused this morning: level-5 substring
  matches, hits that touch no subject token, hits under the score floor, and a
  label claiming measurement for a row whose `source` says nothing measured it.
* **What is NEWLY refused, and it is a narrowing, not a removal:** the index no
  longer reads the model's own narration off a step. A step with no stdout now
  has an empty body and can only be matched on its tool name — so a planned
  step can still be recalled as "we already tried this tool", and can no longer
  be recalled as a sentence.
* **It refuses to change the persisted row.** `steps.description` still holds
  the thought, because `ChatPanel.AgentMessage` renders `step.description` and
  a row is the product's own record of what happened. The route into a PROMPT
  is closed; the record is not deleted.
* **It refuses to spend a preamble token.** No tool, no enum member, no
  `SYSTEM_RULES` sentence. The alpha preamble must still measure 9,244.

## 3. Would this exist if the model were better?

**A-3: yes, harness.** A better model reading `matched: "I think the guarding
is the interesting part"` under `[measured output]` has no way to learn that
the sentence is its predecessor's hunch rather than this workspace's
measurement — the string carries no author and the label contradicts the truth.
Attribution is a fact the harness holds and the reader cannot recover.

**A-4: yes, and it is not even a model question.** Whether a row reaches SQLite
is decided by which callback the caller passed. No model behaviour changes it.

## The rule that outranks all three — frequency, measured

A-3 is not a 2-3 failure capability: EVERY agent step of EVERY run has its
`thought` filed as the indexed body of its step document. Measured on the live
store before the change: 15 of 17 `mem` rows are steps, and every one of them
opens with the model's sentence. A-4 is measured at 100% of non-API runs — the
population every field measurement and every benchmark in this project is drawn
from.

---

# BUILDER-G2 — GATE 3, WRITTEN BEFORE THE CODE

`app/engines/affordances.py`. The block is the model's only map of the
workspace, and on a workspace holding 133 readable documents it currently
opens with `THERE IS NO DATASET HERE. Nothing can be measured, profiled,
tested or modelled`, names no document, and closes with a sentence
(`a figure quoted from read_file is not evidence and the gate refuses it`)
that `3977a8a` made false four hours ago.

## 1. Delete both benchmarks from the world. Would a real user have filed this?

**Yes, and the sentence needs no benchmark noun.** The user is anyone whose
project is *documents first, rows later* — a lawyer with a folder of
determinations, a policy analyst with a year of circulars, a researcher with a
directory of papers, an engineer with a specification set. They upload the
folder, ask a question the folder answers, and the harness tells the agent the
workspace is empty and the only move is to go and download something. The
agent then says there is no supported method to answer, while holding the
folder.

That workflow is not rare in kind; it is rare only in this project's own
measurement because this project's corpus is rows-first. BUILD_TEXTDOC counted
205 of 680 workspaces holding a `.md`, of which 1 had a document and no
dataset. The field corpus is the 2nd. **The population is small and the
failure inside it is total** — 100% of documents-and-no-rows workspaces are
described to the model as empty, and that is the frequency that matters, not
the population's share.

## 2. What does this still REFUSE?

* **It still refuses to say a document is rows.** Nothing here makes a `.md`
  profileable, measurable, or a dataset. `profile_dataset` on a documents-only
  workspace still has nothing to run on, and the block still does not offer it.
* **It still refuses to name a file `read_document` cannot open.** The gate
  keys on `extract.SUPPORTED_SUFFIXES`, the set `extract` owns. A workspace
  holding only `.py`, `.zip` or `.pkl` still gets the acquisition block,
  unchanged and still saying acquisition is the only move — because there it
  is.
* **It still refuses to promise grounding.** The false sentence is DELETED,
  not replaced with a true one. The block will no longer claim `read_file`
  cannot be cited, and it will not claim it can either: after `3977a8a` the
  two doors return the same bytes at the same price, so there is nothing left
  for the model to get right and nothing worth spending a line on.
* **It still refuses to grow with the corpus.** Five names and a count, the
  cap `_text_documents` already had; 133 documents cost the same as 6.
* **It refuses to spend a preamble token.** No enum member, no `SYSTEM_RULES`
  sentence, no new tool name in the alpha workspace's block. The alpha
  preamble must still measure **9,244**, asserted as equality.

## 3. Would this exist if the model were better?

**Yes — harness, in all three of its parts.**

A better model cannot infer that a workspace it was told is empty holds 133
documents; the block is the only place that fact is computed, and the file
listing above it is a tree, not a claim about what can be done with it.

A better model cannot know that `read_document`'s advertised format list was
typed by hand in 2026 and has been wrong by four suffixes since
`extract.TEXT_SUFFIXES` landed. Deriving it is the harness holding its own
list once.

And the false grounding sentence is the clearest case: telling the model which
door to use has now failed eight times, and `3977a8a` fixed it by pricing both
doors the same. The sentence survives only as a lie about a rule that no
longer exists. Deleting it is not advice tuning; it is removing the last copy
of a fact the harness has stopped needing the model to hold.

---

# GATE 3 - VISUALIZATION (AGENT 2, 2026-09-24). Committed BEFORE the code.

The brief: *"visualization needs a real engine; current fixes are still too
route-level."* Target: a `visualization_engine` owning chart intent, schema,
data validation, chart selection, artifact persistence and a render contract
over nine forms. The invariant offered for test, not assumption:
*current explicit > prior explicit > inferred default.*

## THE THREE QUESTIONS THE BRIEF ASKED FOR FIRST, ANSWERED BY EXECUTION

### Q1 - how much of the route is chart INTELLIGENCE?
47 `chart` references, 548 chart-owned lines in `app/api/projects.py`.

    intelligence + artifact persistence   37 refs   471 lines   79% / 86%
    HTTP plumbing + response shaping      10 refs    77 lines   21% / 14%
    auth                                   0 refs      0 lines

The 10 plumbing references are the call site (2), the form-to-English label map
and reply string (3), the synthetic `understanding` dict (4), and handing
`artifacts` to the response (1). **Nothing here is auth and almost nothing is
plumbing.** So the brief's premise survives: the route holds the intelligence.

### Q2 - what is the follow-up state today?
**Transcript guessing, and the guess is 7 lines.** `_visual_context`
(`projects.py:1910`) concatenates the last FOUR user messages with the current
one into one string, and `_direct_chart_step` then sets
`intent_text = context_text or message` - so **every downstream decision reads
one flat blob in which the current turn is indistinguishable from the last
four.** There is no typed conversation state, no per-slot provenance, nothing
recording which turn a constraint came from.

### Q3 - which of the nine forms already exist?
**Seven. Two do not.**

    bar        yes  (grouped-bar; route + artifacts + renderer)
    line       yes
    scatter    yes  (own block builder, own artifacts builder, own renderer branch)
    histogram  yes  (binned in the route, then EMITTED AS grouped-bar)
    heatmap    yes
    map        yes  (geo-map)
    table      yes  (kind=table, a different artefact kind entirely)
    network    NO
    timeline   NO

So *"build a visualization engine"* is mostly **move and name**, not write -
and the brief's own warning applies to its own target.

## THE INVARIANT DID NOT SURVIVE EXECUTION. It holds in one of three places.

Driven through the real functions, and end to end through the live route.

    FORM,   current turn names a form         current explicit WINS    correct
    FORM,   current turn says "chart" only    INFERRED DEFAULT WINS    WRONG
    COLUMN, current turn names a column       PRIOR EXPLICIT WINS      WRONG

Live route, two turns, WORKSPACE_ROOT in a tmpdir, columns
region / revenue / headcount:

    turn 1  "bar chart of revenue by region"
    turn 2  "now headcount"
    reply   "Done - I measured `revenue` by `region` ... as a bar chart."

Every number in that chart is real. The chart is grounded, rendered, labelled
`revenue`, and **answers a question nobody asked.** That is the
grounded-but-wrong shape at the product surface.

Both defects have one mechanism each, and neither is a chart bug:

  * `_mentioned_column` returns `candidates[0]` in **profile column order**, so
    when the blob holds two candidate columns the one that sorts earlier in the
    dataset wins regardless of which turn said it. Executed:
    `_mentioned_column("headcount and revenue")` and
    `_mentioned_column("revenue and headcount")` **both return `revenue`.**
    Text order - and therefore recency - is discarded before precedence can be
    applied to it.
  * form reads `message if _CHART_WORDS.search(message) else intent_text` - an
    all-or-nothing switch on whether the current turn contains ANY chart word,
    not on whether it names a FORM. So *"now show me a chart of headcount"*
    after *"show me a line graph"* returns `grouped-bar`: the prior explicit
    style is discarded in favour of the inferred default. The third probe
    (*"and headcount"*, no chart word at all) keeps `line` **by accident** -
    it falls through to the whole blob.

And one level down, inside a single turn, the same rule is violated by a fixed
regex cascade:

    "show me a bar chart of revenue by region where sales happened" -> geo-map
    "give me a line graph of the distribution of revenue"           -> histogram

`where` and `distribution` are HINTS; `bar chart` and `line graph` are the user
naming the form. The cascade has no notion of that difference, so an incidental
word beats an explicit instruction.

## THE FOURTH DEFECT, WHICH IS THE RENDER CONTRACT AND IS THE GENERAL ONE

`artifacts._chart` ends with a two-way collapse to line-or-bar. Executed
against the real function:

    line            -> line          network         -> grouped-bar
    heatmap         -> heatmap       timeline        -> grouped-bar
    grouped-bar     -> grouped-bar   totally-made-up -> grouped-bar

**An unsupported form is silently drawn as a bar chart.** Nothing refuses it,
nothing records it, and the reader is told nothing. The frontend agrees:
`BarChart.tsx` branches on scatter / heatmap / geo-map / line and falls to bars
for everything else.

The consequence for the brief's own nine-form target: adding `network` means
editing **four places that nothing keeps in sync** - the intent lexicon and the
block builder in the route, the form collapse in `artifacts.py`, and the
renderer switch - and **forgetting any one of them fails SILENTLY as a bar
chart.** That, not the missing branches, is why this needs an engine.

## 1. DELETE BOTH BENCHMARKS FROM THE WORLD. WOULD A REAL USER FILE THIS?
Yes, and the transcript above is the bug report. An analyst attaches a sales
table, asks for a bar chart of revenue by region, then types *"now headcount"* -
the shortest form of a follow-up there is - and is handed the previous chart
with a sentence asserting it is what they asked for. No benchmark noun is
needed to state it; the reproduction contains three ordinary column names.

Frequency is not 1: this fires on **every follow-up turn whose requested column
sorts later in the dataset than the previous turn's**, which is a property of
column order, not of any task.

## 2. WHAT DOES THIS STILL REFUSE?
  * It still refuses to invent a form. An unknown form still renders as bars -
    the change is that the downgrade is **recorded and disclosed**, never
    silent. A form the harness cannot draw is not drawn as something else
    without saying so.
  * It still refuses to carry a prior turn's COLUMN when the current turn names
    one. Prior turns remain available only for slots the current turn left
    empty - which is what makes the timeframe case keep working.
  * It refuses a prompt token. No enum member, no ACTION_SCHEMA property, no
    SYSTEM_RULES sentence, no declared tool. Alpha preamble stays **9,244**,
    asserted as EQUALITY.
  * It refuses to move `_direct_chart_step`. See below.

## 3. WOULD THIS EXIST IF THE MODEL WERE BETTER?
**Harness.** The whole chart path exists specifically to run BEFORE the model -
its own docstring says it decides *"the obvious deterministic thing before the
LLM can derail it."* A better model never sees these inputs. And the render
contract is arithmetic over a registry: no model is consulted, so no model can
be better at it.

## WHAT I AM NOT BUILDING, AND WHY
Not the 326-line extraction of `_direct_chart_step`, not in this pass. It is a
live chat route, Agent 1 is running against this tree, and a mechanical move
needs a byte-identical proof on the recorded asks that is a step of its own.
Not `network` and not `timeline`: no measurement says anyone asked for them,
and the registry is what makes adding one cheap and loud when someone does.

---

# GATE 3 — FOLLOW-UP CONTINUITY (round 2), ANSWERED BEFORE THE CODE

AGENT 2, 2026-09-24, against `05a03ae`. Model `openai/gpt-oss-20b` via
openrouter, `is_mock: False`, verified by a real call (`PONG`, 4.40 s) before
any measurement below.

## THE MEASUREMENT THAT DECIDES THE SHAPE, RE-DERIVED BY EXECUTION

`objective.parse(question, *, known_fields=(), context="")` renders `context`
at `objective.py:1699`. `agent_loop.py:5452` is the only production call and
does not pass it. Two designs, measured on the same six replicates, one
process, real model:

    DESIGN M -- parse each turn alone, then MERGE the typed contracts
                (fill any slot the current turn left at its default,
                 union the constraints)
      6 replicates, 2 domains:  1 CORRECT, 5 WRONG
      and the 1 correct is the empty-subjects replicate, which is the exact
      trigger this round is forbidden to special-case. The other five keep a
      subject the current turn named that no turn asked about, because the
      slot is NOT empty -- it is filled with the wrong thing. Every merged
      contract also carries TWO timeframes, the revoked one and the new one,
      because "the same slot" is not expressible in a tuple of constraints.

    DESIGN S -- ONE parse, handed the earlier asks as `context`
      6 replicates, 2 domains:  6 CORRECT, 0 WRONG
      including the revocation case: the earlier turn's `max` is NOT
      inherited when the current turn says the opposite, 3 of 3.

**A merge cannot express revocation and a sentence does not have to**, because
the model resolves the reference BEFORE the slots are filled, and the harness
contributes no slot value at all. That is the whole argument, and it is the
reason this is not "pass the transcript": nothing downstream reads the joined
string, and the one call that reads it emits one typed contract.

## 1. DELETE BOTH BENCHMARKS FROM THE WORLD. WOULD A REAL USER FILE THIS?

Yes, and it is the second sentence of every analyst session. "Same again for
Q2." "Now excluding the trial accounts." "Do that per region instead." Today
each of those starts a different investigation, with the contract empty, so
the answer gate has nothing to check against and certifies the result at
confidence 1.0. The user cannot detect it by reading the answer.

Frequency is not 1 and is not a lexicon: it is **every ask after the first in
a project**, because `context` has zero callers. The condition is structural.

## 2. WHAT DOES THIS STILL REFUSE?

  * **It refuses to carry a slot.** There is no merge anywhere. The filed
    contract is exactly what this turn's `parse` returned; the harness supplies
    only the earlier asks' TEXT. A revoked operation therefore cannot be
    inherited by construction, not by a rule that has to be right.
  * **It refuses the transcript.** 3 asks, 400 characters each, oldest first.
    Turn 20 costs what turn 4 costs.
  * **It refuses to judge whether a turn is a follow-up.** No phrase list, no
    empty-slot trigger, no model asked to decide. Every ask after the first
    gets the same bytes, because two doors that return the same bytes may not
    be priced differently.
  * **It refuses the prior ANSWER.** Only asks. An answer is model-written
    prose and is not a requirement anybody stated.
  * **It refuses to splice.** The `question` argument stays byte-identical to
    the ask the user typed.
  * **It refuses a preamble token.** `parse` is a separate schema-constrained
    call with its own `SYSTEM` and `Budget(max_total_tokens=8_000)`; the alpha
    preamble stays **9,244**, asserted as EQUALITY.
  * **It refuses to fire on a fresh project.** No earlier ask, no context, and
    the call is byte-identical to today's.

## 3. WOULD THIS EXIST IF THE MODEL WERE BETTER?

**Harness, and this one is not arguable.** The earlier turn is not in the
prompt. No model, however good, can resolve a reference to a sentence it was
never shown. The defect is what the call is GIVEN, not how well it reasons —
which is why seven measured attempts to fix continuity with a prompt sentence
failed, and why `context=""` on the only call site is the whole bug.

## WHAT I AM NOT BUILDING

Not a typed `ConversationState` object. Measured above: a per-slot merge is
wrong on 5 of 6 replicates and cannot express revocation at all. Not a
carry-forward of the prior CONTRACT. Not the prior answer. Not a second call.
Not a follow-up detector.

---

# GATE 3 — F4 · F5 · F6 · F7 · F8, ANSWERED BEFORE THE CODE (2026-09-25)

Written at `c2231db`, before any edit to `app/`. Five findings from FIELD_01.
Two of F8's three defects are REFUSED below, with the measurement.

## THE SHARED DEFECT, NAMED FIRST

F4 and F5 are the same organ and **not the same invariant**. Both are a
producer and a checker disagreeing, which is this codebase's stated dominant
class — *a fact is written in two places; one is the truth, the other is what
the system acts on* — but they disagree about different things:

  * **F4 is a NUMBER disagreement.** 23 handlers cut at `MAX_OBSERVATION_CHARS`;
    the announcer tests against `observation_cap(window)`. Same unit
    (characters), two values. Invariant: *the announcer tests the limit the
    PRODUCER applied.*
  * **F5 is a UNIT disagreement.** The guard counts PAGES; what it protects is
    the characters each page puts in history and re-sends every later turn.
    Same fact, two units. Invariant: *a guard's threshold is expressed in the
    unit of the thing it protects.*

One invariant covering both would have to say "producer and checker agree",
which is true of every bug in this file and therefore tests nothing. They ship
as two.

## Q1 — DELETE BOTH BENCHMARKS. WOULD A REAL USER HAVE FILED THIS?

**F5.** "Here is our 40 MB order export, what is the total by region?" The agent
reads the first 28 KB of the CSV, reads the next 28 KB, carries both through
every remaining turn and returns a partial report. The user names no benchmark:
they name an export. A file that cannot be finished inside the most pages this
harness will ever pay for is a route that cannot complete, and the harness knows
that before it takes the first page.

**F7.** "Why did this run take 14 steps? Three of them are not in the log." A
support engineer reading the artifact of a customer's run. `len(steps)` is the
step count on the face of the record and it is short.

**F4.** "The script printed 40 KB of diagnostics and the agent kept reasoning
about output it never saw." Anyone who has run a verbose script through a tool
call. Already recorded once in this project as the `manual.md` incident, and
still live for every tool that is not `read_file`.

**F6.** A long session; an early measurement scrolls out of the window. The
harness tells the model the observation is "recorded unchanged as
`step-8:inspect_rows`" and never tells it that anything can fetch that. The user
pays a step for a re-read, or loses the figure.

**F8 (shipped half).** "The tool failed twice, and the third message quotes the
second message quoting the first." A user reading a refusal that is three
refusals deep. The tool was NOT RUN on steps 6 and 7 — the observation says so
in its first two words — and the harness counted them as attempts anyway.

## Q2 — WHAT DOES THIS STILL REFUSE?

**F5.** Still refuses the 4th page of any queryable file (unchanged). Now also
refuses the FIRST page of a queryable file that cannot be finished inside
`_PAGES_BEFORE_A_SCRIPT` pages — and refuses to refuse anything else: a document
suffix is untouched, a queryable file that fits in one page is untouched, a
queryable file needing two or three pages is untouched, and the refusal still
declines to fire when no grounded or scripted route is reachable, because naming
a route the run cannot take is a trap. **The measured win of the raised cap — a
22 KB document arriving whole in one call — is not a queryable suffix and cannot
reach this branch at all.**

**F4.** Still refuses to announce a cut that did not happen: a body shorter than
either limit returns unchanged. It now announces the self-capped case honestly
and **refuses to claim the rest is still there**, which is what the existing
marker says and what is false for a handler that discarded it.

**F6.** Refuses nothing new. It is a sentence in a block that already exists,
and the block is only built when the ref has already resolved against the store.

**F7.** Refuses nothing. It records what was already happening.

**F8.** Still refuses a futile retry, on the same threshold, from the same
counter. What it stops doing is counting its own refusal as a failed attempt:
`NOT RUN` is not a run.

## Q3 — WOULD THIS EXIST IF THE MODEL WERE BETTER?

**F5 — no.** A better model still cannot read a 23 MB file through a 28 KB
window. This is arithmetic.

**F4 — no.** The model cannot see what it was not sent.

**F7 — no.** The record is written by the harness.

**F6 — partly, and that is why it is one sentence and not a tool.** A better
model might guess that a ref is a path. The harness naming the exact call is
free and the guess is not, which is the `read_step` shape.

**F8 — no.** The nesting is the harness quoting itself.

## WHAT IS REFUSED, AND WHY

**F8 defect 1 — "the loop does not TAKE an option".** Refused on frequency.
ONE opportunity is recorded (`f01-dove-r1` turn 2, 1 of 1). This project's own
measured noise floor is three tasks, and its standing rule is *frequency,
measured, before capability*. Worse, the round that closed F1 measured the exact
design this would need: **a merge has to decide what to inherit, and the harness
has no grounds to make that choice** — 1 of 6 against 6 of 6. Choosing one of
three enumerated routes for the model is that same decision. What would be built
if the frequency were there is named below.

**F8 defect 2 — "the stop does not read the option set".** Refused as briefed,
and the refusal is the measurement rather than the principle: the contract is
right, and **every correct implementation of it changes a filed stop reason.**
Gating the stop on `recovery.exhausted` makes it unreachable whenever the
registry names any adjacent tool — which is nearly always, and `dabstep_19`'s
four consecutive refusals are the case the gate exists for. The version that
works is to **withdraw the tool from `reachable` instead of ending the run**, at
`agent_loop.py:11611`, where the grounding gate already narrows the offered set
— the model then cannot re-send it, which is this project's measured lesson that
a harness beats advice. That is ~15 lines and it converts `futile_loop_partial`
into some other ending on every run that reaches it. **One recorded opportunity
is not enough to authorise changing how every futile run ends.** It needs a
frequency first, and the frequency is one.

---

# AGENT 2 / HARNESS ARCHITECT — PERSISTENCE ROUND (BUILD_PERSIST2)

Gate 3, written before any line of `app/` was edited. The user's ask is five
Persistence items; the brief's own instruction is that item 1 is an AUDIT and
that refusing the rest with numbers is a respected outcome. So these three
questions are answered ONCE, about the only thing I intend to build.

**What I intend to build: one keyword argument in `run_graph._record_step`.**
Everything else in the ask is either already persisted (measured) or is one
call site in a file three other Architects hold, and is written out verbatim.

## THE DEFECT, STATED BEFORE THE FIX

`run_graph._record_step` writes, four lines apart, two statements about the
same file that contradict each other:

    node  = _file_node(..., derived=bool(input_nodes))   -> type raw_data,
                                                           typeBasis "assumed"
    edge  = Edge(source=node, target=step, kind=PRODUCED_BY)

`classify`'s own docstring defines `assumed` as *"a data file with NO RECORDED
PRODUCER ... called raw on the ASSUMPTION that nothing derived it"*. The edge
drawn on the next line IS a recorded producer. The precondition of the basis is
violated by the same function call that writes it.

Measured on the live corpus, `mode=ro`: **4 of the 13 file nodes the graph says
a step produced are filed `raw_data` / `assumed`** — `consignments_clean.csv`,
`sheet_totals.csv`, `loft_means_long.csv`, `analysis_results.json`. All four
were written by `run_python`, whose args carry code and no path, so
`_input_paths` resolves nothing and `derived` comes out False.

## Q1 — DELETE BOTH BENCHMARKS FROM THE WORLD. WOULD A REAL USER HAVE FILED IT?

Yes, and `classify`'s docstring names the user before I do: *"the distinction a
reviewer actually needs -- 'is this the thing I gave it or the thing it made'"*.
The user is a reviewer opening a finished workspace to see which files are
inputs and which are results. Four files the harness wrote are presented to them
as data somebody handed the run, on a basis whose stated meaning is "no producer
was recorded" — while the producer is recorded, one join away. A reviewer who
filters for provenance-backed raw data (the exact consumer the `assumed` basis
was invented for) gets a computed result back in the answer set. No benchmark
noun appears in that sentence; `run_python` writing a CSV is the most ordinary
thing this product does.

## Q2 — WHAT DOES THIS STILL REFUSE?

Everything it refused before, minus nothing, and the relaxation is named:

* It still refuses to read a file's type from a TOOL NAME. The rule stays
  structural: it keys on whether the step is recorded as having WRITTEN the
  file, which is the harness's own observation.
* It still refuses `structural` for a file with no recorded producer. A file
  the registry only ever saw as an input stays `raw_data` / `assumed`,
  unchanged, and that is the larger population (57 of 167 nodes).
* It still refuses to guess a non-data type from anything but the extension;
  `typeBasis: "extension"` and `"none"` are untouched.
* **The relaxation, stated so it can be held against me:** `derived` stops
  meaning "the registry saw this file's inputs" and starts meaning "the
  registry watched this step write it". A tool that WRITES a file it did not
  compute — an acquire/download step — is therefore newly called
  `cleaned_data`. That class is measured at **0 of 167 file nodes**: the one
  `fetch_source` node that wrote a file also read one, so it is already
  `derived=True` today and this change does not move it. It is a real class and
  I am not hiding it; it is priced at zero on the corpus that exists.

## Q3 — WOULD THIS EXIST IF THE MODEL WERE BETTER?

No. This is the harness recording what the harness itself did. A model cannot
make a graph stop contradicting an edge it drew four lines earlier.

## THE RULE THAT OUTRANKS ALL THREE — frequency, measured

The denominator is not runs. The field describes files, and the population the
field exists to split is *files a step produced*: **4 of 13 are wrong, 31%.**
The change costs zero new nodes, zero new attributes, zero prompt tokens and
zero bytes per run — the same node is written with a different value in two
existing keys. A wrong recorded fact at zero cost is not a capability bet.

**It does NOT fix the four rows already in the store.** `store.save_run_graph`
writes node attrs once, by the first observation, so the corpus keeps its wrong
values and the query that finds them is in `BUILD_PERSIST2.md`. A migration
that rewrote them would rewrite the evidence base of this loop, which is
forbidden and would be wrong anyway.
