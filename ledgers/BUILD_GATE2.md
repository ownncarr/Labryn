# BUILD_GATE2 — the gate certified the claim the writer withdrew

AGENT 2 (harness architect), 2026-09-25. Base `c2231db` on `main`.
File owned: `app/engines/antihallucination.py`.

**GATE 3 IS COMMITTED FIRST, BEFORE ANY CODE**, per LOOP.md. It is written here
rather than appended to `ARCH.md` because `ARCH.md` is a shared file and another
builder is live in this tree; nothing else about the gate changes.

---

## ONE OR THREE — SETTLED BY EXECUTION, BEFORE THE QUESTIONS

Reproduced first, deterministically, no model, on the live tree at `c2231db`:

**F2.** `check("I could not determine the totals from the available data.", ledger)`
-> `safe=True certifiable=True vacuous=False confidence=1.0`, one verdict:

    causal 'determine'  GROUNDED  "causal wording is negated by 'not', so it
                                   asserts no causal finding"   supporting_ref=None

**F3.** `check(<dabstep-5's filed PARTIAL RESULT>, <dabstep-5's own ledger>)`
-> `safe=False certifiable=False confidence=0.0`, 49 claims, 2 blocking, and the
three non-grounded verdicts FIELD_01 quotes, verbatim, including
`numeric '0,1,2023,2023,2023'`.

**F1b.** `grep -n "contract" app/engines/antihallucination.py` -> **one hit, in a
comment about something else.** The answer gate has never been shown the
objective contract and cannot read one. `objective.violations` lives in
`objective.py`, called from `agent_loop.py:6903` — two files this round is
forbidden to touch.

### They are THREE, and the proof is that the two fixes do not touch each other

* the F2 fix only ever REMOVES a certification. Every partial report in the
  corpus is already `certifiable=False` with blocking verdicts, so it cannot
  reach F3.
* the F3 fix only ever removes a NUMERIC claim. F2's sentence contains no digit,
  so it cannot reach F2.
* F1b is neither: the certifications in FIELD_01's F1 trace rest on claims that
  DID reach recorded evidence. They are grounded and IRRELEVANT, and relevance
  is a question about the contract, which this file does not hold.

Executed both ways after the build; both invariances asserted in the suite.

**One SHAPE, three organs: a verdict whose value is fixed before the evidence is
consulted.** F2 certifies without looking; F3's unreadable numeric blocks without
looking. Same disease, opposite sign, different organ, disjoint fixes.

---

## GATE 3 — THE THREE QUESTIONS

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**F2 — yes, and it is the worst bug a verifier can have.** An analyst asks for
hours by project for last month. The product computes the table, then replies
"I could not determine the totals from the available data" — and stamps the
reply *fully verified, confidence 1.0*. The user has no way to tell that badge
from the one on a correct answer. The six recorded runs this changes are named
below and not one of them is a benchmark artefact of the kind Gate 1 bans;
`field-c2-refuse` is an invented sales-rep workspace and `field-paper-local` is
a paper reproduction.

**F3 — yes.** An analyst's long job times out. The product shows the table it
managed to measure and stamps its own honest fallback "2 unsupported claims —
not safe". The specific defect fixed here is author-independent: 26 runs in the
corpus carry it and `blade-boxes`, `blade-mortgage` and `kilnless-yard` are
MODEL-written answers that pasted a table, not harness reports.

**F1b — a user would file it, and not against this file.** "It answered a
different question and called it verified" is a real complaint; the gate's
answer to it is that nothing in the text was unsupported, which is true. The
missing check is objective-vs-answer, and it needs the contract.

### Q2 — What does this still REFUSE?

**F2.** Everything it refuses today, unchanged — a negated causal verb still does
not BLOCK, so a correct limitation ("nothing here establishes that tickets cause
churn") is still not an error, and an answer that also traces a real figure still
certifies with the negation beside it. 11 of the 17 corpus runs that carry a
negation-grounded verdict AND certify keep certifying. What it newly refuses is
exactly one thing: **a text whose only traced claim is one the writer withdrew.**
`field_t4h`, the correct unanswerable, certifies on two NUMERIC claims that
matched a recorded observation — verified by execution, unchanged.

**F3.** Every figure the module can read is still extracted, still judged, still
blocks. What is no longer filed as a numeric claim is a token `_normalize_number`
returns `None` for — which `_is_grounded_number` can never match, so its verdict
was UNGROUNDED before the evidence was looked at. Measured: **87 such claims in
the corpus, 87 of them blocking, 0 of them ever grounded.**

### Q3 — Would this exist if the model were better?

**F2 — no.** A better model writes better refusals; the gate would certify those
the same way, on the same withdrawn verb. This is the gate reading its own
verdict wrong.

**F3 — no.** A perfect model still quotes a table, and a comma-joined record row
is not a number in any model's English.

---

## WHAT IS REFUSED

**F1b — REFUSED, and the reason is that the gate cannot see the thing.** Named
here so it is not silently dropped, and the shape of the fix is recorded for
whoever owns `objective.py`.

---
---

# THE BUILD (written after, against the tree it ran on)

Base `4226164`. Shipped at `5197455` (F2), `5d23ec5` (F3, partial) and
`2c65419` (the suite). **No model ran, and that is the result rather than a
gap**: every number here is a pure function of recorded artifacts, so there is
nothing for a mock to have silently answered. `backend/.env` was never read
because nothing asked it a question.

    app/engines/antihallucination.py     +116  -5
    tests/..._is_not_a_traced_one.py     21 tests, two domains, both green

---

## 1. F1b — REFUSED, AND THE BRIEF'S PREMISE WAS FALSE

**Invariant:** *An answer may be fully grounded and still answer a different
question. Nothing in the evidence can detect that, so certification cannot.*

**Engine boundary:** `antihallucination` owns **grounding** — did this text
assert something the recorded evidence does not support. It owns nothing about
**relevance**. Relevance is `objective`'s, and its coverage verdicts are built
in `agent_loop._run_terms`.

**Settled by execution, twice.**

1. `grep -n "contract" app/engines/antihallucination.py` -> **one hit, in a
   comment about something else.** The gate has never been shown a contract.
2. AGENT 1's mutual check then removed emptiness as the trigger, so the brief's
   own framing was tested on the case that disproves it. `field_f02-curl-r2-t2`:
   the contract is **correct and full** — `sum`, `grouping:[sheet]`, the carried
   `ends_played >= 6`, February 2026, `parsed: true` — and the run t-tests
   `pebble_temp_c` by `league` over all 215 rows. Re-judged here:

        gate: safe=True certifiable=True confidence=1.0, 10 claims, 0 blocking
        every numeric verdict carries a REAL supporting_ref:
          -0.251  -> step-4:test_hypothesis:adjusted (recorded -0.25123626...)
          -0.626  -> step-4   0.124 -> step-4   0.204 -> step-4   215 -> step-4
          0.51    -> step-7   0.05  -> step-4
          relational 'league ... lower mean pebble_temp_c' -> step-4

   **Every one of them is right.** The gate is correct on its own contract; the
   answer is wrong about something the gate cannot see. A rule here would have
   to refuse certification to a text whose every claim traced — which is the
   false-positive direction this file's own bars forbid.

**WHERE THE DEFECT ACTUALLY IS, located by execution.** `ends_played` appears in
**zero step arguments** of that run. It appears only inside the OBSERVATIONS of
`profile_dataset` (which lists all seven columns) and `rank_signals` (which
ranks all of them). `agent_loop._run_terms` feeds `ledger.known_columns()` into
`run_terms`, and its own comment says why: *"A run can touch a column without
ever naming it in an argument (a profile enumerates them), and without this the
coverage check would call that an absence."*

**So PROFILING A FILE SATISFIES EVERY COVERAGE SLOT OVER EVERY COLUMN IN IT.**
Executed, same contract, same answer, `objective.check` called twice:

    run_terms = args + tools + known_columns()   (what the loop passes)
      subject:ends_played  SATISFIED  "named by the run or the answer"
      filter:ends_played   SATISFIED  "the run touched 'ends_played'"
      grouping:sheet       SATISFIED
    run_terms = args + tools only
      subject:ends_played  VIOLATED   "nothing in the run or the answer mentions it"
      filter:ends_played   unchecked
      grouping:sheet       SATISFIED

**THE CHANGE, WRITTEN OUT VERBATIM, because `agent_loop.py` is not mine.** In
`AgentLoop._run_terms` (`app/engines/agent_loop.py:12816`), delete the third
source:

```python
        try:
            terms.extend(sorted(self.ledger.known_columns()))
        except Exception:  # pragma: no cover - never worth the run
            logger.debug("could not read the ledger's column vocabulary", exc_info=True)
```

and rewrite the third bullet of its docstring to say what is left:

```
          * NOT `ledger.known_columns()`. It was added so a profile would not
            read as an absence, and it made a profile read as a PRESENCE: the
            harness enumerates every column of every file it profiles, so a run
            that measured one column cleared the coverage slot for all of them.
            MEASURED (`field_f02-curl-r2-t2`): `ends_played` is in no step
            argument of that run, and `subject:ends_played` came back SATISFIED
            while the run t-tested a different column entirely. A false ABSENCE
            costs a VIOLATED on a correct run; a false PRESENCE certifies a run
            that answered a different question, and this project prices those
            the other way round.
```

**Measured cost of that deletion**, over the 22 recorded run-units whose
artifacts carry both a contract and a profiled column list — 59 coverage slots:

    satisfied -> VIOLATED    6    (dabstep_1871, dabstep_2697 x3, dabstep_5,
                                   field_f02-curl-r2-t2)
    satisfied -> unchecked   2
    unchanged               51

All six are runs that stopped early or answered off-target, so on this sample
they are true positives — but **six slots over twenty-two run-units is a small
sample and I am not claiming a rate.** Whoever takes it should re-measure on a
corpus that includes healthy runs, because the failure mode being traded INTO is
a VIOLATED on a correct answer.

**Why this helps real users:** "it answered a different question and called it
verified" is the complaint, and this is the only surface that could ever have
caught it. **Why not benchmark-specific:** the mechanism is "profiling counts as
using", which is true of every dataset. **Synthetic regression:** none written —
nothing was built. **Risk:** the risk of the refusal is that F1b stays open, and
it does. **Acceptance:** the owner of `agent_loop.py` takes the patch above, or
records why not.

---

## 2. F2 — A CLAIM THE WRITER WITHDREW IS NOT A CLAIM THAT REACHED EVIDENCE

**Invariant:** *Certification requires a claim that PREDICATES something and
REACHED recorded evidence. A claim the text negates does neither — it is
correctly not an error, and it is not a finding.*

**Engine boundary:** entirely inside `GateResult.certifiable` and the four
judges that produce the verdict. No caller changes, no new parameter, no wire
change. Nothing blocks, no verdict moves, `confidence` is untouched.

**General fix:** `ClaimVerdict.withdrawn`, set by the four negation branches
(`_judge_causal`, `_judge_superlative`, `_judge_universal`, `_judge_temporal`),
and `certifiable` now needs a grounded claim that is neither an `ENTITY` nor
withdrawn. An AST tripwire pins all four, because a fifth judge will be written.

**WHY THE EXISTING RULE DID NOT REACH IT** — asked by execution, as briefed.
`certifiable` already says *"at least one claim that reached recorded
evidence"*, but it is IMPLEMENTED as `kind is not ENTITY`, which is a proxy for
"predicates something" and says nothing about reaching. The negation branch
returns GROUNDED **without consulting the ledger at all** (`supporting_ref=None`,
no lookup on the path), so the docstring's sentence was true of the intent and
false of the code. `_judge_absence` already holds the correct rule in prose, for
this very sentence: a GROUNDED verdict there *"would let an answer manufacture
certification for any refusal it cared to write. That is the exact defect being
fixed — 'cannot be answered' was the one claim this engine accepted with no
evidence behind it."* The negation branches reach the same place through the
certification door instead of the verdict door. **This is the FOURTH costume the
`certifiable` docstring predicted** (`Not Applicable` -> narration -> mentions ->
withdrawal), and it is closed the way the third was: on the claim's STATUS.

**Why this helps real users:** "Total the hours by project for last month,
ignoring anything under half a day." The product computes the table, replies
*"I could not determine the totals from the available data"*, and stamps the
reply fully verified at confidence 1.0. In `field-c2-refuse` the badge rests on
the withdrawn `because` while the one claim the gate COULD check — the absence
of `sales_rep` — abstained.

**Why not benchmark-specific:** no phrase list, no stop reason, no lexicon. The
three other spellings FIELD_01 measured produce ZERO claims and were already
refused through `vacuous`, so rewording moves nothing. `field_t4h`, the correct
unanswerable, certifies on two NUMERIC claims matching recorded observations —
verified by execution, unchanged.

**Synthetic regression:** 11 of the 21 tests, both domains, with the distractor
that is the cheat: a limitation stated beside a real traced figure still
certifies (that test is written to pass AT BASE too).

**Risk:** an honest refusal that traces nothing else loses its badge. Two of the
six affected runs are well-written refusals. That is the intended outcome — they
established nothing, and `stopped_reason` already carries "unanswerable", which
is the field that says a refusal is legitimate. The badge is for findings.

**Acceptance criteria:** the six named runs flip and nothing else does; zero
verdict-level differences; `confidence`, `blocking` and the wire shape unmoved;
the reason is declared in `summary()`. All met below.

---

## 3. F3 — PARTIAL. ONE VERDICT CLOSED, THE FINDING NOT

**Invariant:** *A numeric claim is a claim about a number. A token the module's
own normaliser cannot read as one is a RECORD, and its verdict was fixed before
the evidence was consulted.*

**Engine boundary:** one line in `extract_claims`'s numeric loop. No authorship
parameter, no banner string, no stop-reason suppression, no `sampleValues` case.

**General fix:** `if _normalize_number(token) is None: continue`.
`_is_grounded_number` compares floats and `_to_float` IS `_normalize_number`, so
such a token can never match any pool for any evidence — its verdict was
UNGROUNDED, and BLOCKING, whatever the run recorded.

    MEASURED, 245 recorded (answer, ledger) pairs:
      48 distinct such tokens, 87 claims, 26 runs
      87 of 87 BLOCKING           0 of 87 ever GROUNDED
      every one a comma-joined record row:
        0,1,2023,2023,2023 (21 runs)   138236,1277,21   2380,2380,14

**Why this helps real users:** three of those 26 runs (`blade-boxes`,
`blade-mortgage`, `kilnless-yard`) are MODEL-written answers that pasted a
profile table, not harness reports. An analyst who pastes a table into an answer
gets it stamped unsafe.

**Why not benchmark-specific:** it is the rule `_NUM_RE`'s own comment already
states for `-006,` and `07` — *"a number that was never a number"* — written
once, where the module decides what a number is, instead of as a fifth
lookbehind.

**Synthetic regression:** 8 of the 21 tests. The distractor is a European
decimal `0,2957` in the SAME text as the pasted row: it is readable, it is
extracted, and it still BLOCKS. A fix that dropped "anything with a comma"
passes without it.

**Risk, named rather than minimised:** an Indian-lakh figure (`1,23,456`) also
normalises to `None` and is now dropped instead of blocked. Today it blocks
whether it is honest or fabricated — a check that cannot tell the two apart and
refuses both is precision 0 on the honest half, and this file's standing rule is
that a false positive is worse than a miss.

**WHAT THIS DOES NOT CLOSE, and F3 SHOULD NOT BE READ AS SHIPPED.** The gate
still adjudicates the harness's own report. Over the 43 partial-report run-units
in the corpus: **37 carried blocking claims before, 35 after.** The commonest
survivor is `temporal '2023'` in 15 of them — a bare year in a profile row,
turned into a claim of change over time by the structural temporal net, because
the line names the column `year` and `_SENTENCE_RE` splits on newlines so a
table row IS a sentence. `absence 'conclusion'` also survives.

**And I refused the general version of F3 on purpose.** Every safe-looking
detector for "this block is a machine-rendered record" is a line-shape
heuristic, and *"The three top merchants are A, B, C"* has the same shape. That
is a MISS in the extractor, which is the one direction this file may not trade
into, and the brief forbids the three routes that would work without a
heuristic (banner strings, `*_partial` suppression, an author parameter — the
last of which is also a change to `agent_loop.py`). A pinned test
(`..._this_is_not_a_partial_suppression`) asserts the harness report is STILL
judged, so nobody reads the commit as the finding.

---

## 4. HOW MANY RECORDED RUNS CHANGE, AND WHICH

Corpus: every `workspace/*/{evidence,findings}.labrynn` pair carrying an answer.
**It moved under me during the round** — 244 at first read, 245 twenty minutes
later, because AGENT 1 is running the mutual check in this tree. Everything
below is pinned to a snapshot of 245 taken before the build.

### CERTIFIABLE: 6 runs, all True -> False, all named. None gains certification.

    blade-hurricane      unanswerable  "I could not determine whether hurricanes ..."
    dab-batch-1464       finished      "I could not determine the fee IDs ..."
    field-c2-refuse      unanswerable  "Cannot identify underperforming sales reps because ..."
    field-paper-local    unanswerable  "The paper's reported numeric results cannot be reproduced ..."
    field-unanswerable   unanswerable  "Cannot identify an underperforming sales rep because ..."
    proj-4341f933        finished      "...is not applicable because...  ANSWER: Not Applicable"

Every one is an abandonment or a refusal, and in every one the sole certifying
verdict was a negated `determine` or `because`. `proj-4341f933` is literally the
`Not Applicable` case the `certifiable` docstring names as the FIRST costume.
Certifiable runs in the corpus: **74 -> 68.** 81 runs carry a withdrawn claim and
17 of those certify; **11 of the 17 keep certifying**, on figures.

### SAFE: 2 runs, both False -> True, both partial reports

    blade-teachingratings  max_steps_partial  blocking 7 -> 0   confidence 0.0 -> 0.955
    dab-batch-2697         budget_partial     blocking 2 -> 0   confidence 0.0 -> 0.58

Both were unsafe solely on unreadable record tokens.

### CLAIMS: 87 dropped, 2 ADDED — and the two are named because they are a cost

    blade-mortgage         assertion '0,drop,2380,2380,11,dropped [denied_PMI]'
    blade-teachingratings  assertion 'rownames,numeric,1|2|3|4|5,[],0,463,1,463,232'

A line that loses its numeric claim can become an UNCHECKED ASSERTION instead.
Both are UNVERIFIABLE and non-blocking where they were UNGROUNDED and blocking,
and both runs were uncertifiable before and after — so the trade is "I could not
check this line" replacing "this line is wrong", on text nobody wrote as prose.

---

## 5. THE DOUBLE JUDGE

Live module and the BASE module loaded **by path** from a detached worktree at
`4226164`, in ONE process, with `base is not live` and
`base.__file__ != live.__file__` asserted. The baseline file's md5 is
`f145f7cb76a5019b6fe672c6c6caab61`, byte-identical to `c2231db`'s copy, so
nobody else has been in this file.

    runs compared                                      245
    gate judgements                                    490
    FIELD-LEVEL COMPARISONS                         55,118
    VERDICT-LEVEL DIFFERENCES ON PRE-EXISTING CLAIMS     0
    claims dropped / added                           87 / 2
    confidence moved                                     2
    summary string moved                                39
    safe flips                                           2
    certifiable flips                                    6

Compared on `safe`, `certifiable`, `vacuous`, `confidence`, claim count,
blocking count, and every verdict's `(kind, text, verdict, reason, unresolved,
supporting_ref, provenance)`. **Zero is required here rather than hoped for on
the shared claims**: neither change can alter a verdict object, only whether a
claim exists and whether a result certifies.

---

## 6. NOTHING BLOCKS, AND NOTHING WAS TOUCHED

* **The filed tuple is unchanged.** Answer, stop reason, stop detail, run
  status, completed, evidence count, step count: this round writes to none of
  them. The gate's own verdict changes on 6 runs and that is the point.
* **The wire shape is unchanged.** `GateResult.to_dict()` and every verdict dict
  carry exactly the keys they carried; `test_frontend_gate_contract` is green
  for that reason and not by luck — it went RED when `withdrawn` was serialised,
  which is how the decision was made.
* **Preamble: EQUALITY asserted at 9,244** through the real
  `tests/test_prompt_compression.alpha_reachable` fixture, imported not rebuilt.
  `ALPHA_RUN_CEILING == 9,280`, headroom 36. This round spends 0 tokens: the
  gate is not in any prompt.
* **Gate 1** `test_no_benchmark_vocabulary_reaches_the_model` green.
* **Gate 2** WINDMILL (a grist log: sails, stone pairs, grist) and LAMPROOM (a
  pit-lamp charging book: tags, burn minutes, lumens). Grepped before use:
  `windmill`, `lamproom`, `grist`, `luff`, `stone_pair`, `lumen` are **0 hits**
  in `ledgers/*.md`, `app/` and `tests/`. Neither shares a noun with the other,
  and neither is curling, kayak, dovecote, philately, scriptorium, observatory
  or farriery.
* **Suites run** (the full suite is 3+ hours, so these are the affected ones,
  said plainly): `test_no_benchmark_vocabulary_reaches_the_model`,
  `test_the_preamble_did_not_move`, `test_antihallucination`,
  `test_certification_conjunction`, `test_gate_grounding_guards`,
  `test_gate_laundering`, `test_gate_numbers_and_blocks`,
  `test_gate_paragraph_licence`, `test_gate_refusal_is_actionable`,
  `test_gate_scope`, `test_an_abstention_is_a_claim_about_the_data`,
  `test_a_conclusion_survives_the_gate_that_judges_the_model`,
  `test_a_partial_report_needs_no_model_and_survives_the_gate`,
  `test_a_grounded_claim_names_the_observation_that_grounds_it`,
  `test_entity_claims_derived`, `test_finish_gate`,
  `test_frontend_gate_contract`, `test_the_objective_contract`,
  `test_naming_your_own_tool_is_not_a_column_claim`, and the new suite —
  **505 passed, 0 failed.** Neither pre-existing red (`test_integration_wiring`,
  `test_promoted_tools_replay`) is in range.
* **The store was not written.** Nothing here calls a route that writes: no
  `AgentLoop.run`, no model, no `save_*`. Read `mode=ro`:
  `runs 127 / run_nodes 2821 / run_edges 4074 / projects 104 / steps 170`,
  higher than the brief's `121/2702/101/147` because AGENT 1 is running in this
  tree, and identical before and after my own work.
* **No `git stash`, no `checkout --`, no `restore`** in the main tree. One
  detached worktree, read-only, outside the repo.

---

## 7. WHAT A CERTIFIED ANSWER CAN STILL HIDE

1. **That it answers a different question.** F1b, unfixed and not mine — every
   figure traced, every ref real, and the question was never shown to the gate.
2. **That the run measured the right thing by accident.** A coverage slot is
   cleared by PROFILING the column. Patch written out above; not applied.
3. **That the answer is one of several readings.** Grounding is per-claim; the
   gate cannot say a figure answers the question it was asked.
4. **That a harness report is being judged as model prose.** 35 of 43 partial
   reports still carry blocking claims, most often a bare year out of a table.
5. **That a refusal is correct.** The badge now says only "this established
   something"; whether the refusal was RIGHT is `stopped_reason`'s to say, and
   nothing checks it.
6. **That the evidence itself is wrong.** The gate checks text against the
   record. A wrong measurement, recorded, grounds perfectly.

---

## 8. ONE SHAPE, THREE ORGANS — THE ANSWER TO THE QUESTION ASKED

**Three, not one, and the two fixes were executed against each other to prove
it.** After the F2 fix, `dabstep-5`'s partial report is byte-identical (it was
already `certifiable=False` with blocking verdicts, so there is no certification
to remove). After the F3 fix, F2's sentence is byte-identical (it contains no
digit). F1b is neither: its certifications rest on claims that DID reach
recorded evidence, so no rule about reaching can touch it.

What they share is a SHAPE, and it is worth naming because a fifth will arrive:
**a verdict whose value is fixed before the evidence is consulted.** F2
certifies without looking; F3's unreadable numeric blocks without looking; F1b's
coverage slot is satisfied by the harness having SEEN a column rather than the
run having USED it. Three organs, three fixes, and only two of them are in this
file.

---

## PROVENANCE OF THIS FILE, since it matters for the record

The Gate 3 half landed at `4226164` under its own message. The build half was
staged and then **swept into AGENT 1's commit `effd3d5`** — a shared-tree
collision: another agent committed while my file was sitting in the index. The
content is intact and unaltered; only the commit message over it is someone
else's. Recorded rather than rebased, because rewriting history in a tree two
other agents are working in costs more than a wrong commit subject does.

**The lesson for the next round, which is cheap and was not being followed:**
in a shared tree, stage and commit in ONE command. `git add` and a later
`git commit` are two moments, and the gap belongs to whoever commits first.
