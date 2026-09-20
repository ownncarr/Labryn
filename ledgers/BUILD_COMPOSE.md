# BUILD_COMPOSE — BUILDER-H3: the composition engine, measured and REFUSED

> The brief: t4h held `1,284,905`, held `-3,412`, held the rule twice, and did
> not subtract. Build a deterministic composition engine.
>
> **Nothing was built.** The frequency is ONE task in the whole recorded corpus,
> every other shape the brief named occurs ZERO times, and on that one task a
> correct engine must REFUSE — because the run's own record cannot tell the live
> adjustment from the withdrawn one. The measurement is §2–§5 and it is stated
> before the design, because the design died on it.
>
> **Not one line of `backend/app/` is mine.** `git status` on the shared tree
> shows `agent_loop.py` (H1), `objective.py` (H2) and `statname.py` (H4)
> modified or added; my whole footprint is two new files, neither of them in
> `app/`:
>
> ```
> ?? ledgers/BUILD_COMPOSE.md
> ?? backend/scripts/benchmarks/compose_frequency.py
> ```
>
> That is the load-bearing fact of this round.

Tree: `backend/`, HEAD `d17b4ff` when the last number ran (the brief named
`18e8c43`; another builder landed in between — `agent_loop.py` is modified and
is H1's, not mine). Every number below comes from a recorded artifact or a
recorded ledger. **No LLM call was made, at all**, so the model switch to
`openai/gpt-oss-20b` (`app/config.py:71`, `.env` agree) is irrelevant to every
figure here. That is a strength and it is why there is no `describe_active_model`
line in this file.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written before any module existed. The third one is what killed the build.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence carries no benchmark noun.** A turbary clerk asks *"how
many turves came off Blackmoss bank last season?"* The season register states a
provisional lift; the commoners' court later issues a signed correction against
that register; the standing orders say the settled figure is the register's
figure with the correction applied. Three documents, one subtraction, and the
settled number is written nowhere. She would file it.

So the workflow is real. **§2 asks a different question — how often does it
happen *here* — and the answer is once.**

### 2. What does this still REFUSE?

The refusal IS the deliverable, so this is the whole section. A composition
engine must refuse:

* **to search.** §4 measures what a pairwise search over a run's recorded
  numbers certifies: at the median pool this harness records an arbitrary
  figure is "composable from two held numbers" **31% of the time**, and past
  300 recorded numbers **92%**.
* **to pick between two candidate operands.** §5 measures the only real case:
  the run holds TWO adjustments bound to the same bulletin and ZERO status
  words. Both are equally licensed by the rule. An engine that picks certifies
  the trap the gold names as a failure.
* **to mint a groundable figure.** Not reached, because nothing was built —
  but see §6 for what the provenance would have had to be and why it is not
  available today.

### 3. Would this exist if the model were better?

**Yes — and that is exactly why it is dangerous.** The operation is arithmetic
over two figures a harness recorded, so a harness can do it and a better model
cannot check it. But "a harness can do it" is not "a harness should": the same
property that makes the composition deterministic makes the *wrong* composition
deterministic, and §4 shows the wrong ones outnumber the right one by every
measure available. **This is the rare case where the answer to question 3 is
"yes, it is harness" and the build is still wrong.**

---

## 1. WHAT WAS MEASURED, AND OVER WHAT

Three corpora, all read-only, all reconstructed from stored observations. No
run was re-executed; LOOP.md forbids citing a re-run and none was needed.

| corpus | n | what it carries |
|---|---|---|
| `scripts/benchmarks/*_run.json` + `scripts/blade/*_run.json` | **36** | full step observations, answer, stop reason, gate |
| `backend/workspace/*/evidence.labrynn` | **268** | the durable evidence ledger |
| the live store's `steps` table | **54** | step payloads |
| **total recorded units scanned** | **358** | |

Gold answers: `_dab/scorable.jsonl` (361) + `_dab/dev.jsonl` (10) +
`scripts/benchmarks/fixtures-harder/*/GOLD.json` (5).
**97 runs have both surviving observations and a gold answer.**

Live store, `%LOCALAPPDATA%\Labrynn\state\labrynn.db`, **before and after,
byte-identical** (`mode=ro` throughout):

```
projects 91   runs 104   steps 54   run_nodes 1741   run_edges 2347
```

The brief's snapshot was runs 98 / steps 16 / run_nodes 1592 / run_edges 2164;
the difference is other builders running today, not this round.
`WORKSPACE_ROOT` was never set because nothing was executed against a workspace.

**The code every number ran**, committed rather than left in a scratchpad,
because a ledger whose figures cite a temp directory is a ledger nobody can
re-check:

```
backend/.venv/Scripts/python.exe scripts/benchmarks/compose_frequency.py
```

`scripts/benchmarks/compose_frequency.py` reproduces §2, §3, §4, §4b and §5 in
one read-only pass (no model, no network, no workspace, store `mode=ro`). It is
a `__main__` with no caller, so it is not importable from the loop and cannot
gate anything.

---

## 2. QUESTION 1 — THE SIZE OF THE PRIZE. **IT IS ONE RUN.**

The abstaining population first, over the 36 artifacts:

```
finished            22        certifiable True    13
unanswerable         5        certifiable False   23
ungrounded           4
max_steps_partial    2
uncertified          1
budget_partial       1
futile_loop_partial  1
                    --
abstained or uncertified   23 of 36
```


Then the question the brief actually asks — of the runs that abstained, how
many **held the inputs to the answer in their own observations?** Operationalised
without any gold-peeking beyond the gold itself: the answer is absent verbatim
from the observations, and is a `+ - * /` of two numbers the run held.

```
runs with observations AND a gold                     97
  gold present VERBATIM in the observations           19
  gold is not a number (a letter, a list, a code)     19
  gold absent and NOT composable                      41
  gold absent and COMPOSABLE from two held numbers    18
```

**18 looks like a prize. §4 shows 17 of the 18 are coincidences**, and one of
them is `-0.09` "derived" as `0 - 0.09`. After §4 the count is:

```
  a genuine composition the run held and did not perform    1   (field_t4h)
```

**One run in 97.** The measured noise floor of this system is three tasks.

---

## 3. QUESTION 2 and QUESTION 3 — THE SHAPES, AND WHETHER THE RULE IS STATED

Six shapes, the ones the brief named, counted over all 358 recorded units by
their surface markers (deliberately over-broad detectors, then hand-read):

```
   4 / 358   A + signed delta (a correction/adjustment against a named thing)
   5 / 358   supersession (pick the live one of two)
   2 / 358   a stated rule binding two NAMED quantities
   2 / 358   a rule with the operand applied ("with the X applied")
   0 / 358   unit conversion / scale statement
   0 / 358   an explicit sum over a cited SET
  48 / 358   (NOT composition) column arithmetic over a file -- counted so it
             can be subtracted; see below
```

**And every one of those hits is the same task.** The 4 `A + signed delta` hits
are `field_t4h`'s artifact, its workspace ledger and two copies of its steps in
the store. The 2 stated-rule hits are the same observation twice. The 5
supersession hits are the t4/g2 family — the SAME corpus at its easier
difficulties, where the answer is written down and no composition is required.

`A - B`, `A / B`, sum-over-a-cited-set and unit conversion: **zero occurrences,
not "rare".**

### Question 3, separately, because the brief is right that it is a different problem

Two detectors, both broad:

```
a formula written in the run's text                        48 / 358
a rule stated in prose binding two NAMED quantities
  the run HOLDS as scalars                                  2 / 358  (one run,
                                                            counted twice:
                                                            artifact + store)
```

**The 48 are not composition.** Read them: they are the run's own `derive`
operations (`amtl_rate = num_amtl / sockets over [num_amtl, sockets]`,
`student_teacher_ratio = students / teachers`) and a domain manual's row-wise
formula over COLUMNS (`fee = fixed_amount + rate * transaction_value / 10000`).
Both are **column arithmetic over a file**, which `transform_data` and
`run_python` already own and already do. Neither is "I hold scalar A, I hold
scalar B, and a sentence says how they combine".

**So the deterministic half of the brief — the rule is STATED in the corpus —
is 1 occurrence. The other half — the rule must be KNOWN — is 0, because
nothing in the corpus needs a rule that is not stated.**

---

## 4. WHY 17 OF THE 18 ARE COINCIDENCES: THE FABRICATION CURVE

`compose_frequency.q4_null` runs the identical pairwise search against targets
the run cannot possibly be right about — 20 arbitrary integers per run, over
every real observation pool in the corpus:

```
|pool| 0-25      an ARBITRARY integer is "composable"     99/1420 =  7%
|pool| 26-100                                            813/2600 = 31%
|pool| 101-300                                          1199/1980 = 61%
|pool| 301+                                              147/160  = 92%

distinct figures per recorded run:  median 71   mean 95   max 667
```

**At the median real pool the search certifies a third of all fabrications; on
the upper half of them it certifies most; past 300 numbers it certifies nearly
everything.**
That is the brief's named risk, measured rather than feared: *an engine that can
produce 1,281,493 from two documents can equally produce a plausible wrong
number from two unrelated ones.* It does not merely *can* — at these pool sizes
it always can.

The 17 false hits in §2 are exactly this. Their pools were 65 to 667 numbers,
their "gold" was the first element of a LIST answer, and the search duly found
`21 + 30 = 51`. `field_t4h` is the one hit with a pool of **20**.

### GATE 2 — the same curve in two domains sharing no vocabulary

There is no capability to test, so Gate 2 is applied to the FINDING, which is
the thing this round is asking to be believed. Two domains, neither on the ~45
spent pairs (`turbary`, `turves`, `signal-box`, `bell_code` all grep to 0 across
`ledgers/`), with deliberately different magnitudes and decimal shapes:

* **a turbary cutting register** — `bank`, `turves_lifted`, `spade_width_cm`,
  `moss_depth_cm`; whole numbers 3–900
* **a signal-box block register** — `box`, `bell_code`, `section_minutes`,
  `token_seconds`; two-decimal values 0.75–640.00

```
|pool|      turbary (integers)     signal-box (2 decimals)
   12             13%                        0%
   25             37%                        0%
   50             85%                        5%
  100            100%                       17%
  200            100%                       35%
  400            100%                       83%
```

**Same operation, different nouns, different grain, same conclusion**: past the
pool sizes this harness records, the search is a fabrication engine. The grain
only decides *how fast* — and the real corpus is integer-heavy (counts, ids,
category codes), which is the 100% branch.

**It also independently corroborates a decision this codebase already made.**
`antihallucination._DERIVATION_POOL = 12` exists because the same search over
~150 numbers was measured at a **65–96% false-certification rate**. My curve at
|pool| ≤ 25 is 7–13%, so the live cap sits in the safe band. **There is no live
hole to fix here** — which is the other half of why nothing was built.

---

## 5. THE WITHDRAWN NOTICE: THE ENGINE WOULD REFUSE THE ONE CASE IT EXISTS FOR

The brief: *"If you cannot make the engine refuse that case, you have built the
trap rather than the lever."* I can make it refuse. **Refusing is the only thing
it can do**, and this is the finding that ends the round.

`compose_frequency.q6_the_one_real_case`, over `field_t4h_run.json`'s recorded
observations and nothing else:

```
candidate operand   +7,980  <- docs/certification-notice-2024-r1.md,5,"Applied
                               against bulletin BL-2024-Q4-118, the certified
                               adjustment is **+7,980 units**"
candidate operand   -3,412  <- docs/certification-notice-2024-r2.md,8,"Applied
                               against bulletin BL-2024-Q4-118, the certified
                               adjustment is **-3,412 units**"

status words anywhere in the run's observations:  NONE
files whose CONTENT the run read:  ['docs/bulletin-2024-annual-consolidated.md']
```

**Two adjustments, one bulletin id, no status.** The rule as stated —
*"the certified total is the named bulletin's figure plus the adjustment"* —
licenses both equally. An engine composing over this record chooses between
`1,281,493` and `1,292,885`, and the gold file names `1,292,885` as a failure
condition. A coin flip, deterministically certified.

The honest engine therefore emits: *"two candidate operands are bound to
BL-2024-Q4-118 and nothing recorded separates them"* — and stops. **Which is
the same outcome the harness already produced**, by a different route, on the
only case in the corpus. A capability whose correct behaviour on its only
instance is identical to today's behaviour is not a capability.

### AND A CORRECTION TO THE EVIDENCE BASE, WHICH MATTERS MORE THAN THE REFUSAL

`ROADMAP.md` records: *"It also fell for none of the three traps: never applied
the WITHDRAWN +7,980 ... It read carefully enough to avoid every trap and did
not perform one subtraction."*

**The record does not support that reading.** The word WITHDRAWN never reached
the run. `search_files` returns the MATCHING LINE, and the status line of
`certification-notice-2024-r1.md` is line 3 while the match is line 5. The run
avoided the withdrawn trap by declining all arithmetic, not by reading — it had
no basis on which to reject `+7,980` and no basis on which to prefer `-3,412`.

Standing Order 2, in its evidence form: the prose was right about the outcome
and wrong about the mechanism, and the difference decides this build. *"It
avoided the trap"* would be evidence that composition is safe here. *"It could
not see the trap"* is evidence that it is not.

**This is a retrieval-shape defect, not a composition defect, and it is general:
a grep hit on a document that carries a validity header is shown without the
header, so any run can mistake a rescinded notice for a live one.** It is the
highest-value thing I found and it is in `retriever.py`, which this round may
not open. It is written up as an owed item in §9.

---

## 6. WHAT PROVENANCE A COMPOSED VALUE WOULD HAVE CARRIED, AND WHY THAT IS ALSO A REFUSAL

Not built, so nothing to prove by execution. Stated because the next round will
ask, and because the answer is another argument against the build.

`antihallucination.REPORTED_KINDS` is `{EXTERNAL_SOURCE}` and the three-way
split (`antihallucination.py:165`) is:

```
a source states it and nothing here measured it   -- REPORTED
a source states it and something here measured it -- REPRODUCED
this run measured it and no source here states it -- MEASURED
```

A composed figure is **none of the three**. Both operands are `EXTERNAL_SOURCE`
(the t4h ledger's single item is `kind: external_source`), so the composed value
is not MEASURED; no source states it — the gold file verifies the answer appears
zero times in the corpus — so it is not REPORTED; and it cannot be REPRODUCED,
which by construction requires that both a source AND a measurement carry the
same value.

A composition engine therefore needs a **fourth** provenance, DERIVED, carrying
its named operands, and every one of the nine judges that stamps provenance
(`antihallucination.py:3348`, "PROVENANCE IS STAMPED ONCE, HERE, AFTER EVERY
JUDGE HAS RUN") would have to be taught it. **Adding a fourth member to a
three-way enum for one recorded occurrence is the definition of the fix the
generalization gate exists to stop.** `choices` was deleted from `objective.py`
at 0.4%; this is 1.0% of 97 runs and costs a change to the provenance contract.

The pool question has the same shape and the same answer. A composed value must
never enter `measured_pool` — `ledger.numbers_from(GROUNDING_KINDS -
REPORTED_KINDS)` — because `_is_derived_number` then searches over it, and §4 is
what that produces. Keeping it out is easy; the point is that the ONLY safe
design is one where the engine writes nothing back into any pool, which means
its output can only ever be a finding a reader sees, which is what an abstention
already is.

---

## 7. THE DECISION: **REFUSE**, and the four independent reasons

Any one of these is sufficient. All four hold.

1. **Frequency is 1.** One run in 97 with observations and a gold; one artifact
   in 36; zero in 268 workspace ledgers. The measured noise floor is three
   tasks. LOOP.md: *"A capability justified by 2-3 memorable failures is a
   benchmark-specific fix."* This is justified by one.
2. **Every other shape in the family is 0.** `A - B`, `A / B`, sum-over-a-set,
   unit conversion: not rare — absent. There is no family here, there is a case.
3. **The general form is a fabrication engine, measured**, at ~31% of arbitrary
   figures on the median real ledger and 92% past 300 numbers, in two unrelated
   domains. And the one design that is not a search — read the stated rule, take
   the two operands it names, no search at all — fires on one observation in the
   whole corpus.
4. **On that one observation it must refuse anyway** (§5), producing exactly
   today's outcome.

**Refusal was named in the brief as legitimate. It is not a fallback here; it is
what the measurement says.**

### THE NARROWEST TRUE THING, AND WHY EVEN THAT IS NOT SHIPPED

The only non-search design is a *stated-rule reader*: fire only when the
observations contain a sentence binding a result term to two named operand terms
by one operator, and the run holds exactly one figure for each named term. Zero
pairs searched, so §4 does not apply to it.

It is ~80 lines and it would be correct. It would also fire **once** in 358
recorded units, and on that once it refuses (§5), so its measured output over
the entire corpus is the empty set. Shipping it means shipping a module, a test
file, a reachability exemption and a `check()` argument for a capability whose
demonstrated behaviour is silence. That is the engine-shaped fix wearing the
narrow build's clothes, and `BUILD_AGGCHECK` §3 already refused the equivalent
one level down for the same reason.

---

## 8. THE THINGS THE BRIEF ASKED FOR THAT A REFUSAL STILL OWES

**Verbatim wiring.** None. Nothing is to be added to `agent_loop.py`. H1's
`_cited_observations` remains priority zero and this round adds no second
argument behind it. If a future round revisits this, it needs `_cited_observations`
FIRST regardless — the stated-rule reader consumes the same carrier, and that
carrier resolves **zero** refs on `field_t4h` (`bindings: null`,
`evidence_count: 1`), so today it would receive the read_document observation
and not the search observation that holds the rule. **The one case in the corpus
is not even reachable through the intended carrier.**

**Proof nothing blocks.** Vacuous and checkable by `git status`: my footprint
is `ledgers/BUILD_COMPOSE.md` and `scripts/benchmarks/compose_frequency.py`,
neither under `app/`. No engine exists, so none can gate a run, and the
measurement script is not importable from the loop — it has a `__main__` and no
caller.

**Reachability.** No new module, so `test_reachability.py::test_no_new_engine_module_becomes_unreachable`
has nothing to see and `test_the_allowed_list_does_not_outlive_its_entries`
gains no stale entry. Had the stated-rule reader shipped it would have taken an
`UNIMPORTED_ENGINES` exemption rather than a loop importer, on `baselines`'
argument: the operands must not come from the model.

**Preamble.** Delta **0**, structurally. The design was caller-side, like
`objective.check` — text handed in, nothing read, no tool offered, no
`ACTION_SCHEMA` property. So it would not have spent any of the 36 tokens of
headroom, and the `+644..+1,225` property cost and `+94` tool cost never arose.
Stated so the next round knows the constraint was not what stopped this.

**The `gpt-oss-20b` observation cap.** It does not touch any number here (no
model was called) but it sharpens the refusal: at 7,040 observation tokens
against 28,835, a run sees roughly a quarter of the text, so the single
observation in which t4h held the rule and both adjustments is *less* likely to
survive intact, not more. A composition lever gets weaker under the new default,
not stronger.

**Gate 1.** `tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7
passed**, together with `tests/test_reachability.py` — **28 passed** in the two
files combined, on the tree as measured. Nothing was added that could name a
dataset, a task or an expected answer, because nothing was added.
No whole-repo count is claimed: `agent_loop.py` is modified in the shared tree
and is not mine.

**Gate 2.** §4, applied to the finding rather than to a capability, since there
is no capability. Turbary register / signal-box block register, no shared noun,
different magnitudes, different grain, same curve.

---

## 9. WHAT COMPOSITION STILL ESCAPES — and what is actually owed instead

Ranked by what the measurement supports, which is not the order the brief
assumed.

1. **THE STATUS LINE NEVER REACHES THE RUN.** §5. `search_files` hands back the
   matching line; a document's validity header (`Status: WITHDRAWN`,
   `Supersedes:`, `Rescinded`) is a *different* line, so a run cannot tell a
   live notice from a dead one from a grep hit. Supersession markers occur in
   **5 of 358** recorded units — more often than any composition shape — and
   this is a retrieval defect with a cheap deterministic fix: when a match falls
   in a document whose head carries a status field, carry the status field with
   the match. `retriever.py` was not mine to open. **This is the highest-value
   item I found and it is not a composition lever.**
2. **`_cited_observations` (H1), still priority zero.** Everything downstream of
   the citation carrier, including anything this round might ever have built, is
   inert without it — and on `field_t4h` it resolves zero refs today.
3. **Composition where the rule must be KNOWN rather than stated.** 0
   occurrences. Not a gap; there is no evidence it is a problem here.
4. **Column arithmetic across two files** — the `fee = fixed_amount + rate *
   transaction_value / 10000` shape, 48 of 358 recorded units. This is the *frequent*
   arithmetic failure in this corpus, and it is not composition of two held
   scalars: it is a join and a row-wise derive, which `transform_data` and
   `run_python` already own. If a round wants an arithmetic lever with real
   frequency behind it, **that is where it is** — and the failures there are
   timeouts and step exhaustion (`dabstep_1789` step 2: *"Process timed out
   after 30 seconds"*), not missing capability.
5. **A composed figure has no provenance to carry.** §6. Unresolved by design,
   and it is a precondition, not a consequence: settle what DERIVED means before
   anyone builds a thing that produces one.

### THE ONE SENTENCE FOR THE NEXT BUILDER

**Do not build the pairwise search.** At this harness's real pool sizes it
certifies ~31% of arbitrary figures on the median ledger and 92% past 300
numbers, in two unrelated domains, and `antihallucination` already paid for that
lesson once at 65–96%. If composition is revisited, it may only ever read a rule
that names its own operands, and the first thing it must do on the only recorded
case is refuse.
