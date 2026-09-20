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
  mismatches this round measures, names, and **does not fix** — §3.3.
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
