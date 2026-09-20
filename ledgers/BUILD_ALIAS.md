# BUILD_ALIAS — BUILDER-H2: the coverage check's name-matching, measured before it is widened

> Build-order item 5. The brief: field `t5h` put **two VIOLATED rows on a run
> that did exactly the right thing** — `subject:ACI option` against a run that
> grouped by `aci`, and `timeframe:date` against a run that filtered
> `month == 'May'`.
>
> The bar in this file is F1's: **0 false positives, and both directions
> counted.** Widening a matcher until `aci` matches is trivial. Widening it
> without inventing a false NEGATIVE — an accusation that should fire and now
> does not — is the job, and §2 is written before §3 because §3 is conditional
> on it.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

*(Written and committed before `objective.py` was opened to edit. The builder
is also the reviewer, so the order is the whole point.)*

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, twice, and neither sentence carries a benchmark noun.**

* A dive-school owner asks *"which SAC band burns the most gas below 30 m?"*.
  The log's column is `sac`. The run reads the log, groups by `sac`, answers
  correctly — and the report tells her *"the question is about SAC band and
  nothing in the run or the answer mentions it."* She is being told her
  correct answer ignored her question, by a check that could not see a
  three-letter column name. **Abbreviated column names are not exotic**; `sac`,
  `swe`, `roi`, `bmi`, `rpm`, `vin`, `sku`, `ph` are what working data is
  spelled with, and this module's own `_DISTINCTIVE_CHARS` comment already
  names the class — *"an abbreviation is a SYNONYM problem"* — and defers it.

* An avalanche forecaster asks *"how many control shots were fired in week
  6?"*. The contract is filed **before any file is read**, so the extractor has
  to invent a field name for "week 6" and writes `date`. The station's column
  is `control_week`. The run filters it correctly and the report says *"the
  question restricts to date eq 6 and the run never touched 'date'."*
  **Nobody ever said the word `date`.** The harness invented a name and then
  held the run to it.

Both are a reader being shown a red row on correct work, which is the one
failure mode a check wired to a relevance gate must not have.

### 2. What does this still REFUSE?

Both changes are relaxations, so this is the load-bearing question.

* **It still refuses a subject no word of which the run touched.** The new
  route for short words is **whole-term EQUALITY**, not a shorter substring: a
  subject word is admitted only when a run term *is* that word. `the`, `for`,
  `and`, `are` cannot be carried by a term merely containing them — which is
  precisely the 74-of-93 hazard that put the floor at 4 and is why the floor
  **does not move**.
* **It still refuses a constraint whose field the QUESTION NAMED.** *"ran the
  'delicates' program"* names `program`; a run that never went near `program`
  is still VIOLATED, and §4.3 shows those still firing. Only a field name the
  question never contains is downgraded, because a word nobody said is the
  extractor's guess and a run cannot be held to a guess.
* **It refuses to invent a synonym.** No lexicon ships. `store_name` against
  the column `merchant`, and `payment_method` against `card_scheme`, are real
  mismatches this round measures, names, and **does not fix** — §2.3.
* **It refuses to read anything.** `objective.py` opens no file, resolves no
  ref, calls no model, and takes no new argument. The question text it now
  consults is already on the contract.
* **It refuses to BLOCK.** `check()` returns findings; §6.

### 3. Would this exist if the model were better?

**Half of it, no; half of it, yes — and the half that is harness is the bigger
half.**

The subject half is arguably a better model's job: a better extractor might
write `aci` instead of `ACI option`. But the constraint half is structural and
no model fixes it: **`objective.parse` is called before `profile_dataset` has
run**, so `AgentLoop._profiled_columns()` is empty and the extractor is asked
to name a field while being shown no fields. A perfect model, told only *"in
May"*, still cannot know whether the column is `month`, `date`,
`control_week` or `day_of_year`. The information exists only later, in the
run — so only the harness, holding both the contract and the run, can reconcile
them. That is a harness invariant, not a prompt.

### GATE 2 — the two domains, named before the code

Neither is on the ~45 spent pairs (grepped across `ledgers/`: apiary/rally,
lighthouse/taxidermy, desalination/falconry, trawler/mosaic, ropewalk/withy-bed,
chandlery/saltern, bindery/sawmill, kiln, cartography/creamery,
cochineal/pneumatic-tube, campanology, cuneiform, submarine-cable, tea-estate,
saffron, grain-elevator, stained-glass, cold-chain, numismatic, foley,
paragliding, puppet-theatre, bell-foundry, borehole, glacier, seismic, …).
They share no noun, no column and no row label:

* **a scuba dive logbook** — `diver`, `sac`, `depth_m`, `dive_week`, `gas_mix`;
  rows Halcyon / Meridian / Pelagic / Corsair
* **an avalanche control station log** — `route`, `swe`, `shot_count`,
  `control_day`, `forecaster`; rows Corrie_Rise / Larchfield / Sgurr_Bank /
  Glenshee_Neck

Each carries a genuine three-letter domain abbreviation (`sac` — surface air
consumption; `swe` — snow water equivalent) and a time column whose name is
neither `date` nor `time`, because those are the two shapes under test.

---

## 1. WHAT WAS MEASURED, AND WITH WHAT

**The corpus is RECORDED and the replay is model-independent.** 127
(contract, run) pairs over **40 distinct questions**:

* **96 from the live store** — `run_nodes` where `kind='tool_call'`, whose
  `attrs.inputs` is the step arguments exactly as the loop passed them, with
  `runs.objective` as the question;
* **31 recorded artifacts** — `scripts/benchmarks/*_run.json`.

**Run terms are the real `_run_terms`,** all three sources in order: tool
names, every scalar inside every step argument through the working tree's own
`agent_loop._argument_terms` (G1's widening — the other half of every check
here), and the ledger's column vocabulary.

**The column vocabulary is reconstructed rather than stubbed, and that matters.**
G1 stubbed `ledger.known_columns()` EMPTY and said so; an empty stub
over-counts violations because production always has it. Here it comes from
`workspace/<project>/evidence.labrynn` (15 pairs) or, where the run's
workspace was a tmpdir that no longer exists, from the header of the file the
step read, found by basename across every `data/` directory and from
`harness_eval.TASKS`'s declared fixture headers (81 pairs). **31 pairs have no
column vocabulary at all** and are counted separately below, because two of
their fields are unreachable by any route — that is this replay's gap, not the
checker's.

**Contracts: one live extraction per distinct question, cached.** Both sides
of every paired run read byte-identical contracts, so the extractor's
nondeterminism cannot move a result. `known_fields` is passed EMPTY, because
that is what production does — `parse` is called at run start, before
`profile_dataset`, so `AgentLoop._profiled_columns()` reads a project with no
`datasetProfile` yet.

**The model, named beside the rate (Standing Order 4).** The default changed
under this round to `openai/gpt-oss-20b`, so:

```
ACTIVE MODEL: {"provider": "openrouter", "model": "openai/gpt-oss-20b",
               "is_mock": false, "reason": "ok"}
```

read only AFTER a real call, because `describe_active_model()` reports
`is_mock: true, "not yet initialized"` in every tree until one has been made.
**41 extractions** (40 questions + 1 probe), on the order of **a cent**.
F1's 120B numbers are not pooled with anything here and nothing in this round
depends on them.

`WORKSPACE_ROOT` was a tmpdir throughout and the store was opened `mode=ro`.
**Counts before and after are identical: projects 91 · runs 104 · steps 54 ·
run_nodes 1741.** (They differ from the brief's 98/16/1592 because other
builders wrote to the store while this ran; nothing here did.)

---

## 2. THE FREQUENCY AND THE CLASSIFICATION — STATED BEFORE THE DESIGN

### 2.1 The size of the prize

```
127 (contract, run) pairs      261 coverage checks      59 VIOLATED   (22.6%)
   subject   165 checks   29 violated
   filter     59 checks   26 violated
   grouping   32 checks    1 violated
   timeframe   5 checks    3 violated
```

### 2.2 The KINDS, adjudicated one row at a time

Every one of the 59 is classified; the script asserts nothing is left over.

| kind | n | what it is |
|---|---:|---|
| **UNSAID** | **17** | a field name **the question never contains**, against a differently named column the run DID touch — `date`/`month`, `date`/`day_of_year`, `month`/`day_of_year`, `transaction_date`, `entity`, `store_name`, `payment_method`, `merchant_name` |
| TRUE | 15 | **the check is right.** Two refusal tasks whose column genuinely does not exist, and two runs that listed files and stopped |
| CORPUS | 12 | this replay could not recover the run's columns (two tmpdir fixtures, no generator). **Not the checker's, and excluded from the prize** |
| **SHORT** | **7** | the `_DISTINCTIVE_CHARS` floor drops the word that IS the column — `aci` (3 chars) against the column `aci`; `fee`/`ids` against `fee_id` |
| NOTACOL | 7 | the SUBJECT is not a column and never could be: an abstract quantity (`effect`), a verdict (`reproduction status`), the unit of observation (`transactions`), an entity value (`Rafa_AI pay`) |
| STEM | 1 | `cultural context` against the column `culture` — a morphological variant |

**The addressable prize is UNSAID + SHORT = 24 of 59 violations (41%), which
is 9.2% of all 261 coverage checks.** Against the refusal precedent in this
file — `choices` deleted at 0.4%, `_DISTINCTIVE_CHARS` left alone at 0.9% —
that is an order of magnitude over the line, and it is not close.

### 2.3 Two kinds, and they do NOT deserve the same mechanism

The brief predicted this and the classification confirms it.

* **SHORT is not a synonym problem at all.** `aci` is not a synonym of `aci`.
  The word is in the subject, the word is the column, and the matcher throws
  it away before searching because it is three characters long. The fix is one
  extra *route*, not a vocabulary.
* **UNSAID is not a synonym problem either**, and this is the finding that
  changed the design. `date` is not the extractor's word for `month` — **it is
  the extractor's word for nothing.** The question says "in May"; it names no
  field; the contract is filed BEFORE `profile_dataset` runs, so
  `_profiled_columns()` is empty and the model is asked to name a field while
  being shown no fields. `date` is a placeholder that then became a
  requirement.
* **A genuine synonym is the SMALL class.** `store_name`→`merchant` and
  `payment_method`→`card_scheme` are 2 of 59 as *vocabulary* problems, and
  both happen to fall inside UNSAID for a reason that has nothing to do with
  their meaning. **BUILD-OR-REFUSE: refused.** A lexicon at 3.4% would be a
  word list tuned to these rows and it is exactly what the standing
  instruction forbids.
* **STEM (1) and NOTACOL (7): refused.** One is under the noise floor.
  NOTACOL is a different defect — the subject slot holding abstractions —
  and no alias mechanism reaches it; §7.

---

## 3. WHICH LAYER `date`/`month` WAS FIXED IN, AND WHY

**Neither the synonym matcher nor the extraction. It is fixed at the check,
and the extraction was ruled out by execution rather than by preference.**

`objective.parse` is called at `agent_loop.py:5414`, and
`_record_workspace_state` and the first tool call both come after it. At that
moment `AgentLoop._profiled_columns()` reads a project whose `datasetProfile`
does not exist, so the extractor is handed an empty `known_fields` list. The
t5h contract carries no *"not found among the known fields, kept anyway"* note
precisely because there were no known fields to check against.

So the extraction layer **cannot** be fixed: at the only moment it runs, the
information does not exist anywhere in the system. Told "in May", no model —
however good — can know whether the column is `month`, `date`, `control_week`
or `day_of_year`. The columns arrive later, in the run. **Only the check holds
both the question and the run, so only the check can reconcile them.** That is
Gate 3's question 3 answered by the call graph.

And the rule that follows is not about time words at all:

> **A field name the question never contains is the extractor's, not the
> questioner's, and a run cannot be held to a name nobody said.**
> The constraint falls back to its VALUE — the part the questioner really did
> supply. SATISFIED if the run touched the value, UNCHECKED if not, **never
> VIOLATED**. A field the question DID name is untouched and still fires.

No lexicon, no time words, no English. It compares the contract's words to the
question's words, which is why it also cleared `entity`, `store_name`,
`payment_method` and `transaction_type` — none of them a date.

---

## 4. WHAT SHIPPED, AND BOTH DIRECTIONS COUNTED

### 4.1 The two changes, in `app/engines/objective.py`

1. **`_phrase_covered` gains a whole-term route.** A word of any length is
   admitted when `_key(word) == _key(term)` — equal to a run term, never
   inside one. The substring route and `_DISTINCTIVE_CHARS = 4` are unchanged.
2. **`_check_coverage`'s constraint arm** consults `contract.question`.
   Field covered → SATISFIED (unchanged). Field not covered and the question
   names it → VIOLATED (unchanged). Field not covered and the question never
   says it → the value route above. Plus `_words_of` and `_spelled_out_in`.

No new argument, no schema change, **no change to `to_dict()`** — so
`test_the_objective_reaches_a_reader::test_the_ts_interfaces_mirror_the_live_payload`
is GREEN and `frontend/*` needs nothing. §8.

### 4.2 Why the floor can stay at 4, measured on the same bags

The whole argument for `_DISTINCTIVE_CHARS = 4` is substring promiscuity. The
new route is equality, and equality is not promiscuous — on the 127 recorded
run-term bags:

```
word     INSIDE a term        EQUALS a term
a            126   99%              0    0%
in           104   82%              0    0%
of            94   74%              0    0%
set           92   72%              0    0%
is            72   57%              0    0%
for           61   48%              0    0%
are           39   31%              0    0%
the           16   13%              0    0%
aci           19   15%             19   15%
```

`set` is inside 72% of bags and equals a term in **none** of them. `aci` is
the same number both ways, because an abbreviation only ever appears as
itself. The floor keeps guarding the route that can be carried by an accident
of spelling; the other route cannot be.

### 4.3 The double judge — both directions

Baseline `objective.py` extracted from **`18e8c43`** into a detached file and
loaded by `importlib.spec_from_file_location` beside the working tree **in one
process**, on the same cached contracts and the same term bags.
`agent_loop._argument_terms` is the working tree's on both sides: it is not
this round's file and both sides must see the same bag.

```
896 paired slot judgements over 127 pairs

WITH the ledger's columns
  VIOLATIONS CLEARED      22      violated -> satisfied 16 · violated -> unchecked 6
  VIOLATIONS APPEARED      0
  OTHER STATUS CHANGES     0
WITHOUT them (G1's isolating stub)
  VIOLATIONS CLEARED      20
  VIOLATIONS APPEARED      0
  OTHER STATUS CHANGES     0

NON-COVERAGE slots that moved   0
```

**22 cleared, 0 appeared, 0 other status changes, and no slot outside the
coverage family moved at all.**

By kind: **all 17 UNSAID cleared, 5 of 7 SHORT cleared, and nothing else
moved** — every TRUE, CORPUS, NOTACOL and STEM row is still exactly where it
was. The two SHORT rows left are named in §7.

### 4.4 NEWLY MISSED REAL VIOLATIONS — the direction that flatters nobody

`0 appeared` says no new alarms. It does **not** say the clearances are
honest: a matcher that cleared everything would also score 0. So every cleared
row was re-judged against a **mutated** run with its supporting evidence
deleted — the equal term removed for a subject, every term carrying the
value's words removed for a constraint.

```
cleared to satisfied -> after mutation unchecked   11
cleared to satisfied -> after mutation violated     5
cleared to unchecked -> after mutation unchecked    6
STILL SATISFIED WITH THE EVIDENCE GONE               0
```

**All 16 SATISFIED clearances collapse when the evidence they claim to read is
taken away. None survives.** A clearance that survived its own mutation was
never reading that evidence.

And the synthetic half, which is where a NEW miss would show: §5's suite drives
a run that did none of the work in both domains and asserts the row is still
VIOLATED (field named in the question) or UNCHECKED (field not named) —
**never SATISFIED**. 10 of its 36 tests are RED against the baseline module and
26 are green, so the file pins five new behaviours and eighteen unchanged ones.

**Newly missed real violations on the corpus: 0 measured, over 22 clearances,
by mutation and by synthetic adversary.**

But "0 on this corpus" is not "0 in general", and the class that CAN be missed
is exactly sizeable. The relaxation costs accuracy in one shape only: a
constraint whose FIELD the question never says can no longer reach VIOLATED by
any route.

```
64 constraint checks over the corpus
  35  field covered                            -> unchanged
  12  field SAID by the question, not covered  -> can still be VIOLATED
  17  field NOT said                           -> can no longer be VIOLATED
        11  ...the VALUE is a route            -> SATISFIED  (all 11 correct,
                                                   and all 11 collapse under
                                                   mutation)
         6  ...the value is absent too         -> UNCHECKED  <- THE MISS
```

**6 of 64 constraint checks (9.4%) lost their only route to VIOLATED.** All
six, in full, because six is small enough to print — five are dates the
extractor normalised to ISO and one is a merchant:

```
timeframe:date              = '2023-03'
timeframe:date              = '2023-04-01 to 2023-04-30'
timeframe:transaction_date  = '2023-01-01 to 2023-01-31'
filter:date                 = '2023-01-10'
filter:date                 = '2023-04-10'
filter:merchant_name        = 'Belles_cookbook_store'
```

Every one of the six was a FALSE violation before, so on this corpus the six
misses cost nothing. **A run that genuinely skipped one of those restrictions
would now be silent, and that is the price.** It is paid against 24 false
accusations withdrawn, and the exchange rate is 24 corrections for 6 rows
that go quiet — but the 6 are real and they are residual §7 item 7.

### 4.4b THE MISS A TEST WAS ALREADY PINNING, and what it turned out to be

`test_a_wired_engine_runs_and_still_refuses::test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`
went red in **both** its domains, on its own non-vacuity guard —
*"the fixture produced no violation, so this test proves nothing"*. Isolated
against a detached worktree at `6ed30a9` by the coordinator: **2 passed there,
2 failed in the working tree, and the only difference was this file.** That
test's job is to prove a violated slot does not change how a run is FILED, and
this change had made its fixture stop violating. **The guard fired on exactly
the failure mode it exists to prevent, and it is real evidence for the column
above, not an inconvenience.**

It was then diagnosed by execution rather than by argument:

```
question       "which hive lost the most weight over the forage season?"
constraint     queen_age eq 'new'
  question says 'queen_age'?  False
  question says 'new'?        False
```

**Neither half of the constraint appears anywhere in its own question.** No
questioner is behind that restriction — the fixture is a hand-built contract
asserting a requirement its question does not express, and it is not a shape
`parse` can produce, because `parse` copies the VALUE out of the question even
when it has to invent the field name (that is the whole `date`/"in May"
finding). So the fixture sat in the one corner the relaxation empties.

**The fixture was not loosened and the test was not special-cased.** Its
question now states the restriction —
`"… Restrict to queen_age = new."` — which is what a real question restricting
on `queen_age` looks like. The run still never touches the field, so the
violation is the same violation for a reason that survives, and the
non-vacuity guard passes on substance. **20 passed.** The test's own docstring
carried a claim about `_phrase_covered` that this round made false, and it was
rewritten rather than left — *the comment is the specification.*

**What it implies for the count: 1 shape, already inside the 6 above.** A
constraint with neither field nor value said is the extreme of the
"value absent too" row, and the corpus puts that at 6 of 64.

### 4.5 The over-reach this round shipped, and how it was caught

The first draft downgraded a constraint whenever the field was not spelled out
in the question — **including when there was no question to read.** A contract
filed with a placeholder question has no words, no field is spelled out in
nothing, and every constraint check in the module went silent.

It was caught by `test_the_objective_contract`'s existing two-domain test going
red, not by reading the code. **An absent question is not evidence that the
questioner did not say the word; it is no evidence at all**, so the relaxation
now requires a question it can actually read and the strict rule stands
otherwise. Pinned by `test_an_absent_question_does_not_silence_the_constraint`
over four empty spellings in both domains. **Standing Order 2.**

---

## 5. THE t5h RESULT

The contract is the one the RUN filed (`field_t5h_run.json`'s
`objective.contract`), not a re-extraction, so the extractor cannot move it.
Run terms are the real ones; columns from that project's own evidence ledger.

```
--- BASE 18e8c43 ---
  [VIOLATED ] subject:ACI option
      the question is about this and nothing in the run or the answer mentions it
  [VIOLATED ] timeframe:date
      the question restricts to date eq May and the run never touched 'date'
  violations(): ['subject:ACI option', 'timeframe:date']

--- WORKING TREE ---
  [SATISFIED] subject:ACI option
      named by the run or the answer
  [SATISFIED] timeframe:date
      the question never says 'date' -- the extractor supplied that name -- and
      the run touched 'May', which is what the question did restrict to
  violations(): []
```

**Both false violations gone, `violations()` empty, on a run that did exactly
the right thing.** The answer, the stop reason, the gate and every other slot
are byte-identical — §6.

---

## 6. PROOF NOTHING BLOCKS

* **`check()` returns findings.** `test_a_violated_row_is_a_finding_and_writes_nothing_back`
  asserts in both domains that a violated row comes back in `violations()`,
  that `to_dict()` is unchanged by the call, and that the contract still
  round-trips — a finding writes nothing back.
* **The filed tuple.** `test_the_objective_reaches_a_reader::test_a_violated_slot_changes_nothing_about_how_the_run_is_filed`
  drives the same scripted run twice and compares answer · stopped_reason ·
  stopped_detail · run_status · completed · gate · evidence_count · step count.
  **Passes in both its domains, with all 33 tests in that file green** —
  including the TS mirror, which needs nothing from `frontend/*` this round.
* **Exhaustively.** `test_nothing_here_can_raise_and_every_row_is_a_finding`
  drives 4 question shapes × 5 field spellings (including `""` and `"a b c"`)
  × 5 term bags (including empty, blank and a 4,000-character term) in both
  domains, and asserts every result is a member of `STATUSES` with a non-empty
  detail.
* **Nothing outside coverage moved**: 0 non-coverage slot differences over 896
  paired judgements (§4.3).

### The preamble — EQUALITY, not the ceiling

`objective.parse` is a separate constrained call, not preamble, and this round
adds no schema property and declares no tool. Confirmed through G1's
`tests/test_the_preamble_did_not_move.py`, which reads the **real**
`tests/test_prompt_compression.alpha_reachable` fixture and asserts
`measured == 9_244` — equality, against a ceiling of 9,280 and 36 tokens of
headroom. **2 passed.** Re-run at the end on the final tree: still green.

---

## 7. WHAT A READER COULD STILL BE TOLD IS MISSING WHEN IT IS NOT

Ranked, all measured, none hidden.

1. **The subject that is not a column and never could be — 7 of 59, the
   largest thing left.** `effect`, `reproduction status`, `figure measured
   here`, `transactions`, `Rafa_AI pay`. The run computes the effect; there is
   no column called `effect`, and there never will be. This is not an alias
   problem and no widening of a name matcher reaches it — the subject slot is
   holding a quantity, a verdict or an entity VALUE and the coverage check
   assumes it holds a field. Refused deliberately; it wants its own round.
2. **`Fee IDs` against the term `fee_id` — the whole-term route's own limit.**
   `fee` equals no term; `fee_id` merely contains it. Equality is the property
   that makes the short-word route safe, and it is also what stops it here.
   A stem or prefix route would reach it and would reintroduce exactly the
   promiscuity §4.2 measures away. 1 of 59.
3. **`grouping` was not widened.** A spelled-out grouping name whose
   abbreviation is the column is still VIOLATED — `grouping` keeps the strict
   whole-key rule. 1 of 59, under the noise floor, measured and left. Pinned
   by `test_the_grouping_slot_was_not_widened` so the next reader is not
   surprised by it.
4. **A genuine synonym is still a violation.** `store_name`/`merchant`,
   `payment_method`/`card_scheme`. They clear here only because the *question*
   did not say those words; a question that DID say "payment method" over data
   spelling it `card_scheme` is still reported. Refused: the fix is a lexicon.
5. **`cultural` against the column `culture`.** A morphological variant. 1 of
   59. A stemmer is the same class of object as a lexicon.
6. **The value route reads any run term, including a code COMMENT.** One
   clearance (`filter:month`, value `January`) is carried by the string
   `# Filter Belles_cookbook_store, January, fraudulent` inside a `run_python`
   argument. The run genuinely did apply that restriction — it filtered
   `day_of_year <= 31` on the next line — so the verdict is right and the
   evidence is a comment. A run that commented a filter and did not write it
   would be SATISFIED. **This is the value route's one real false-negative
   shape and it is inherited, not introduced**: `_run_terms` has always handed
   the whole argument string in.
7. **THE PRICE, exactly: 6 of 64 constraint checks (9.4%) can no longer reach
   VIOLATED by any route** — the field is not in the question and the value is
   not in the run. Five are dates the extractor normalised to ISO (`2023-03`,
   `2023-04-10`) that the run never spells that way; one is a merchant name.
   All six were FALSE violations before, so nothing is lost on this corpus —
   but a run that genuinely skipped one of those restrictions is now silent
   rather than reported. This is the class
   `test_a_wired_engine_runs_and_still_refuses`'s fixture landed in (§4.4b),
   and it is the one place a reader is told less than before. **The fix is not
   in this file:** a value route that matched `2023-03` against
   `year == 2023 and day_of_year >= 60` would need date arithmetic, which is
   reading the data.
8. **The narrowing this round did not take.** `_phrase_covered('voice_part',
   ['departed_at'])` is still True — executed at this commit, not assumed.
   8 of 141 subject SATISFIEDs rest on the substring route alone (5.7%) and
   would flip under whole-token matching; an unknown fraction of those are
   correct. 24 measured in the widening direction against 8 unadjudicated in
   the narrowing direction is why this round widened. The comment on
   `_DISTINCTIVE_CHARS` now says so and names the 8 rows as the next
   measurement.
9. **The replay's own gap, stated so nobody reads 22 as 24.** 31 of 127 pairs
   have no recoverable column vocabulary, and 12 violations live there
   (`filter:program`, `filter:voice_part`). In production `known_columns()`
   would hold those names and both would be SATISFIED before any of this
   round's code runs. They are counted as CORPUS, not as a prize.

---

## 8. THE GATES AND THE TEST STATE

### GATE 1 — the vocabulary scan

```
tests/test_no_benchmark_vocabulary_reaches_the_model.py     7 passed
```

Nothing added names a dataset, a task, a column or an expected answer. No word
list of any kind ships: the two new helpers compare the contract's own words to
the question's own words and to the run's own terms.

### GATE 2 — two domains sharing no vocabulary

* **a scuba dive logbook** — `diver`, `sac`, `depth_m`, `dive_week`, `gas_mix`;
  rows Halcyon / Meridian / Pelagic / Corsair
* **an avalanche control station log** — `route`, `swe`, `shot_count`,
  `control_day`, `forecaster`; rows Corrie_Rise / Larchfield / Sgurr_Bank /
  Glenshee_Neck

Neither is on the ~45 spent pairs (grepped across `ledgers/`). No shared noun,
column or row label. Each carries a real three-letter domain abbreviation and a
time column named neither `date` nor `time` — Gate 2 is load-bearing here
rather than decorative, because the whole content of this round is *which
spelling of a name counts as the same name*, and a matcher that had learnt
`aci` would fail on `swe`. **All 18 behaviours run in both domains, 36 tests.**

### GATE 3

§0, written and committed (`14fa4dc`) before `objective.py` was opened to edit
and before any code existed.

### TEST STATE, per suite, at the commit this ledger describes

```
tests/test_a_name_the_question_never_said_is_not_a_requirement.py   36 passed  (new)
tests/test_the_objective_contract.py                                 ok
tests/test_the_objective_reaches_a_reader.py                         ok  (incl. the TS mirror)
tests/test_a_selected_value_is_an_element_of_its_column.py           ok
tests/test_the_aggregation_is_arithmetic_over_the_cited_observation  ok
tests/test_the_aggregation_slot_stays_unchecked.py                   ok
tests/test_a_declared_binding_is_not_a_verified_one.py               ok
tests/test_a_distilled_block_is_an_index_not_a_source.py             ok
tests/test_no_benchmark_vocabulary_reaches_the_model.py              ok
                                                       -> 315 passed together

tests/test_a_wired_engine_runs_and_still_refuses.py                20 passed  (§4.4b)

tests/test_agent_loop_wiring + test_finish_gate + test_reachability +
  test_the_contract_reaches_the_durable_record + test_handoff +
  test_frontend_gate_contract + test_a_finished_run_can_be_inspected +
  test_an_option_letter_must_match_its_value +
  test_a_name_in_the_data_is_not_an_answer + test_model_contract +
  test_prompt_compression + test_the_preamble_did_not_move
                                                       -> 268 passed, 1 failed
```

The one red is the known pre-existing
`test_prompt_compression::test_every_schema_property_survives_compression`
(`KeyError: 'type'`), reproduced by identity and unrelated to this file.
**`test_reachability` is green here**, which it is not always — it is
transiently red while other builders hold uncommitted modules.

**No whole-repo count is claimed**: the tree holds other builders' uncommitted
work and a repo-wide number would be measuring them.

### WHAT SHIPPED

`app/engines/objective.py`
1. `_words_of`, `_spelled_out_in` — two helpers, no vocabulary, no data.
2. `_phrase_covered` — a whole-term route beside the substring route.
3. `_check_coverage`'s constraint arm — the field/value rule, with the
   empty-question guard.
4. `_DISTINCTIVE_CHARS`'s comment — G1's open item answered with both
   directions measured. *The comment is the specification.*

`tests/test_a_name_the_question_never_said_is_not_a_requirement.py` — 36 tests,
18 behaviours, every one asserted in both domains.

`tests/test_a_wired_engine_runs_and_still_refuses.py` — **not this round's
file**, one fixture and two comments. `_violating_contract`'s question now
states the restriction it constrains on, because its non-vacuity guard caught
that it did not (§4.4b); and the test's docstring carried a claim about
`_phrase_covered` that this round made false.

### A NOTE FOR H5, NOT A TASK

`statname.py` §9 item 3 records that "slope"/"beta" as two names for one
recorded statistic are silent today "by luck, not design; needs H2's synonym
work." **Nothing here reaches it.** This round shipped no synonym mechanism —
it shipped an extra MATCH ROUTE (whole-term equality) and a PROVENANCE rule
(a name the question never said is not a requirement), and §2.3 refuses the
synonym class explicitly at 3.4% because the only fix for it is a lexicon.
`slope`/`beta` is that class: two different words for one thing, resolvable
only by knowing statistics. Neither of this round's two rules touches it and
H5 should not read them as having.
