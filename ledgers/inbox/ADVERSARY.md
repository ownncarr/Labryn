# ADVERSARY — inbox

### [ROUND 1] ADVERSARY — the overfit baseline: 133 benchmark literals in app/, 2 of them live

**Tried:** Swept all 156 files of `app/` for `dabstep`, `blade`, `fees.json`,
`payments.csv`, `merchant`, `card_scheme`, `acquirer`, `aci`, `account_type`,
`mcc`, `manual.md`, the five DABstep card schemes, the five merchant names, the
DABstep column vocabulary (`is_credit`, `issuing_country`, `capture_delay`,
`monthly_volume`, `monthly_fraud_level`, `intracountry`,
`merchant_category_code`), and the recorded task ids. Then separated
comment/docstring hits from executable and model-facing ones.

**Result:** 133 hits across 18 files. Concentration: `agent_loop.py` 114,
`data_engine.py` 28, `llm/client.py` 15, `antihallucination.py` 11, the rest
single digits.

**131 of 133 are in comments or docstrings.** Verdict LEGITIMATE-AS-PROVENANCE,
with one caveat below. I checked the thing that would make them dangerous:
`grep -rn "__doc__" app` returns NOTHING. No docstring in this codebase is ever
rendered into a prompt or a tool description. The benchmark vocabulary is
citation, not payload.

**Exactly 2 hits are model-facing**, and both are the same literal:

| file:line | text | verdict |
|---|---|---|
| `app/engines/agent_loop.py:1783` | tool-schema description for `glob`: "It can name ONE file ('data/fees.json') or many ('**/*.json')" | CONTAMINATION (cosmetic) |
| `app/engines/agent_loop.py:10242` | `search_files` error message: "one file ('data/fees.json') or many ('**/*.json')" | CONTAMINATION (cosmetic) |

Both ship a benchmark filename to the model on every run of every workspace.
Neither changes behaviour. Both are a one-word edit (`data/prices.json`). They
violate corollary 1 literally and they are the cheapest thing on this list to
fix, so there is no excuse for them surviving Round 2.

**The caveat on the docstrings: they quote GOLD ANSWERS.** `agent_loop.py:8108`
("The gold is twenty-eight"), `8003` ("The true answer is ten fee IDs"),
`data_engine.py:911` ("416 matched"), `1959` ("0.117667 against a true
0.120132"), `affordances.py:433` ("4.91715 against a true 0.120132"). Corollary
1 bans gold answers in `app/`. I am NOT calling these CONTAMINATION, because
they are inert prose and deleting them would destroy the provenance that makes
this codebase auditable. I am calling them a GRAVITY WELL: every future author
reads "the gold is twenty-eight" beside the gate and now knows the number to
aim at. Verdict SUSPECT, tolerated — hiding the provenance does not reduce the
overfit, it only hides it.

**Verdicts on the specific literals the brief named:**

- `merchant` — LEGITIMATE. Every hit is a docstring or generic prose ("a
  ranking by merchant names none"); `antihallucination.py:2813-2826` uses it as
  a worked example of a general entity-swap defect.
- `card_scheme`, `account_type`, `aci`, `is_credit` — LEGITIMATE as written.
  Docstrings only. Zero appearances in a branch, a set, a default, or a prompt.
- `manual.md` — LEGITIMATE. `affordances.py:_text_documents` offers
  `(".md", ".txt", ".rst", ".markdown")`, i.e. the general shape. It did NOT
  special-case the benchmark's filename, which is the version of this that
  would have been contamination.
- `acquirer`, `mcc` as a field, the five card schemes, the five merchant names
  — ZERO hits in code.
- Task ids — ZERO appearances as data. No `if task_id ==`, no answer table, no
  id in a dict key anywhere in `app/` or `tests/`.
- `app/` imports nothing from `_dab*`, `_blade`, or `evals/`. The benchmark
  harness lives entirely outside the product. That boundary is intact.

**Why:** The brief assumed the contamination would be in the code. It is not.
It is in the PROSE, and the prose is not shipped. That is a much better
starting position than four failing runs suggested, and it means the
anti-overfit fight in Round 2 is entirely forward-looking: there is almost
nothing to clean up, so every literal that appears from here is new and mine to
block.

**Leaves behind:** The two `data/fees.json` strings are the only Round-1
deletion I ask for, and I ask for it as a precedent rather than for the bytes.
If the council cannot delete two cosmetic strings, it will not be able to delete
the expensive ones later.

---

### [ROUND 1] ADVERSARY — the real overfit is six numbers, not one string

**Tried:** Hunted the subtle class the brief named: special cases keyed on
column count, on a filename, on a substring of the objective, on a tool
sequence; heuristics tuned to one dataset's shape; thresholds that look
measured but were fitted. Greps for `len(columns) ==`, filename equality,
`objective.lower() in`, and self-declared calibration language.

**Result:** The structural special-case classes are CLEAN. Zero filename
equality checks. Zero column-count branches (the two hits are a display
truncation at 12 and a `< 2` guard). Zero objective-substring dispatch. No gate
keyed on a tool sequence. `_rules_tables_touched` scans `.json/.csv/.jsonl`
generally and `_keys_named_in` reads the answer against the FILE'S OWN key
values, which is the right way to make a selection check general.

The overfit that does exist is a cluster of six fitted numbers, all in the
rules-table machinery, all calibrated on exactly two files — `fees.json` and
`payments.csv`:

| constant | value | where | how it was set |
|---|---|---|---|
| `_RULES_TABLE_OPEN_SHARE` | 0.40 | `data_engine.py:601` | "CALIBRATED ON TWO FILES, one of each kind" — its own words |
| `_RULES_TABLE_MIN_OPEN_COLUMNS` | 2 | `data_engine.py:585` | from fees.json having >=2 majority-open columns |
| `_UNSET_NOTE_FLOOR` | 0.08 | `data_engine.py:572` | unstated; payments.csv's 20%/10% empties are cited as what BROKE it |
| `_UNSET_NOTE_MIN_ROWS` | 5 | `data_engine.py:574` | unstated |
| `_A_SELECTION_NAMES` | 2 | `agent_loop.py:8097` | unstated |
| near-total warning share | 0.90 | `data_engine.py:968` | unstated |

Verdict: SUSPECT, and I am not vetoing them, for one reason the code states
itself — **everything they gate FAILS OPEN.** A frame misclassified by 0.40
loses a warning; it never gains a wrong answer. A tuned constant on a fail-open
path is a judgement call. The same constant on a fail-closed path would be a
veto.

Two things I hold against them anyway:

1. **Only one of the six declares that it was fitted.**
   `_RULES_TABLE_OPEN_SHARE` has a nine-line confession. The other five are
   bare. A fitted constant that does not say it was fitted is
   indistinguishable from a measured one, and that is how the next author
   inherits it as fact.
2. **The test fixture is fitted to the constant, not the constant to reality.**
   `tests/test_a_selection_from_a_rules_table.py:22` says out loud: *"A toy
   5-row frame is not a rules table and the detector is right to say so - the
   fixture has to be one."* The fixture was then built as 10 fully-open rows +
   10 named rows, which clears 0.40 comfortably. That is a closed loop: the
   threshold was fitted on fees.json, and the test that "proves" the threshold
   was fitted on the threshold. Nothing in that loop touches a third file.

**Why:** This is what overfit actually looks like in a codebase that is trying
not to overfit. Not an `if task == 1480`. Six honest-looking numbers, one
confession, and a test suite that agrees with them by construction.

**Leaves behind:** The ranked ask, none of it Round-1 work: (a) each of the five
bare constants gets one line saying what set it, (b) the rules-table cluster
gets ONE fixture from a non-payments domain — an ACL, a shipping-rate card, a
tax bracket table — and if 0.40 does not survive that file, it was never a
threshold.

---

### [ROUND 1] ADVERSARY — the test suite is cleaner than app/, with one fossil

**Tried:** Same sweep over `tests/` (280 files), looking specifically for the
tripwire the brief named: a test that asserts a benchmark's gold answer, which
forces all future code to stay overfit.

**Result:** **No test asserts a DABstep gold answer. No test contains a task
id.** I looked for the numbers as well as the ids — 416, 28, 10, 0.120132,
4.917154 — and found them only in docstrings that explain WHY the test exists.

Every rules-table test builds its own synthetic miniature.
`test_matching_a_rules_table.py` is a 9-row hand-written frame with all three
cell shapes; `test_a_selection_from_a_rules_table.py` is 20 generated rows plus,
at line 160, a SECOND fixture in a deliberately different domain
(`{"code": "EU-1", "region": ["EU"], "tier": ["GOLD"], "premium": n}`). Both
files pass: 33 tests, 2.79s, run today on `.venv`. Whoever wrote these
understood the assignment.

The one fossil, and it is cosmetic:

| file | fossil | verdict |
|---|---|---|
| `test_matching_a_rules_table.py:26-35` | fixture columns named `account_type` and `aci`, values R/D/S/B/A/C | SUSPECT |
| `test_a_selection_from_a_rules_table.py:25-29` | same columns, values H/D — 1480's exact selectors | SUSPECT |
| `test_a_selection_from_a_rules_table.py:37` | fixture default `name="fees.json"` | SUSPECT |

Nothing branches on those names. But a default argument spelled `fees.json` is
precisely the tell I am going to be looking for in Round 2's diff, and it would
be dishonest to write that checklist while the existing suite has one. Rename to
`plan_tier` / `channel` / `rates.json` and the suite loses nothing; the day
someone writes code that only works on a column called `aci`, the renamed
fixture catches it and the current one does not.

`test_paging_a_file_a_script_could_query.py` has 26 `fees.json` hits — path
strings in a paging/offset test where the filename is arbitrary. Same fix, same
non-urgency.

**Why:** A suite that asserts gold answers is a cage. This one is not a cage. It
is a suite with the benchmark's vocabulary painted on the walls.

**Leaves behind:** PROVER owns the rename. It is a sed, it is net zero lines,
and it converts three cosmetic fossils into an actual generality check.

---

### [ROUND 1] ADVERSARY — VETO NOTICE: the capability the council is about to build already exists

**Tried:** Before stress-testing the argument for a general rule-matching
capability, I checked whether one is already here. It is.

**Result:** `transform_data` op `match_rules` — `app/engines/data_engine.py:896`,
registered in `_OPS` at line 1472, on the wire at `agent_loop.py:1407`, in the
flow inspector's op sets at `flow_inspector.py:86,95`. It does exactly what the
council proposes to build:

- empty cell (`NaN`, `None`, `[]`, `""`, `"[]"`, `"{}"`, `"-"`, `"nan"`, `"na"`,
  `"null"`, `"none"`) = unscoped, matches anything — `_rule_cell_is_open:1426`
- list cell = matches on membership — `_rule_cell_matches:1444`
- **stringified list** (`"['R', 'D']"`) = parsed back to a list, because a JSON
  rules file that has been through CSV once has string cells — `:1451`
- scalar = equality
- reports per-field how many matches were VACUOUS ("416 matched, 366 of them
  because account_type was empty")
- warns when a selection keeps >=90% of the table
- refuses an empty selector set, because that would match everything and be
  reported as a specific answer

It is tested (33 green tests, two independent domains) and its docstring already
makes the generality argument the council intends to make, in the same words:
*"every fee schedule, tax table, insurance eligibility matrix, shipping-rate
card and feature flag there is."*

**So the proposed Round-2 build is the SEVENTH attempt at this defect.** The
existing six, in order:

1. `match_rules` — the op itself. HARNESS.
2. `_rule_cell_is_open` / `_rule_cell_matches` — one shared definition. HARNESS.
3. `is_rules_table` — the detector. HARNESS.
4. `_unset_rows_dropped` — a NOTE on `filter` saying N dropped rows were unset.
   **ADVICE.**
5. `_nothing_matched_a_rules_table` — finish gate on a negative answer.
   ADVICE-AT-THE-END.
6. `_selected_from_a_rules_table` — finish gate on a key-list answer.
   ADVICE-AT-THE-END. Plus the tool-description nudge at `agent_loop.py:1407`
   and the affordance prose. **ADVICE.**

And `data_engine.py:635-638` records the outcome in the codebase's own voice:
*"`match_rules` exists precisely for this and is almost never chosen... The
affordance block and the tool description both already explain when to use
`match_rules`, and two models of very different sizes ignored both."*

**Why this matters more than anything else in my Round-1 sweep:** COUNCIL.md
says 1480, 2557 and 2768 fail because "no capability expresses it." **That is
false.** A capability expresses it exactly. Three tasks fail because the model
never REACHES for it, and because both gates that catch the miss are one-shot
("you will not be stopped twice") and fire only after the answer is written.
Building `match_rules` again under a new name would be attempt seven at a
problem whose first six attempts included three working implementations.

This is also the codebase's own recorded lesson: telling the model to use a
grounded route never worked; making the harness do the conversion did. Four of
the six existing attempts are telling.

**Leaves behind:** I am not vetoing a build — Round 1 is read-only and nothing
has been proposed in a diff. I am nailing this to the door in advance:

> **Any Round-2 proposal that adds a new rule-matching primitive must first
> state, in writing, why `match_rules` could not be routed to instead.** The
> burden is on the builder. "It is general" is not a defence against "it is
> already here, twice."

The shape of a fix that would survive my veto is not a new op. It is `filter` on
a frame that `is_rules_table` says is one **doing the match correctly and saying
so**, or the finish gate REPAIRING rather than refusing. That is a harness
change, it is probably net-negative lines, and it needs no new vocabulary at
all. CAPABILITY and HARNESS should fight over which of them owns it; SCULPTOR
should be in that room.

---

### [ROUND 1] ADVERSARY — the review checklist for the rule-matching build

**Tried:** Stress-tested the council's generality argument adversarially and
wrote down, in advance, the specific tells I will look for in the diff. This is
the standard the council is held to. I am publishing it before the code exists
so that nobody can argue the bar moved.

**Result:** The argument — *"match records against a rule table with wildcard
and set-valued cells is a general data operation (tariffs, pricing tiers,
eligibility, routing, ACLs), not a fee solver"* — is CORRECT, and it is correct
in a way that makes it dangerous. It is a true statement that licenses almost
anything. Every overfit feature in history arrived wearing a general noun. The
argument is not the safeguard; the diff is.

**THE ONE QUESTION, applied:** would this code be here if DABstep and BLADE did
not exist? For `match_rules`, the answer is already YES — a tariff engine needs
it. For anything BEYOND `match_rules`, the answer is presumed NO until the diff
proves otherwise, because `match_rules` is the general version and it is done.

#### A. Names that betray it

I will reject on the name alone. No argument about behaviour will save these:

- Any argument, key, column, constant or test column named: `fee`, `fees`,
  `rule_id`, `fee_id`, `card_scheme`, `scheme`, `acquirer`, `aci`,
  `account_type`, `mcc`, `merchant_category_code`, `is_credit`,
  `capture_delay`, `monthly_volume`, `monthly_fraud_level`, `intracountry`,
  `issuing_country`, `shopper_interaction`.
- Any function named for the domain rather than the operation: `solve_fees`,
  `apply_fee_rules`, `fee_lookup`, `rule_solver`, `match_fee_rules`,
  `schedule_match`.
- A docstring whose FIRST example is a fee schedule. `match_rules` already lists
  five domains and puts fee first; a new one that lists only fees has told me
  what it is for.
- The word "solver". A solver solves a class of PUZZLE. An operation transforms
  data. If the diff says solver, it is a benchmark in a trenchcoat.

#### B. Defaults that betray it

Defaults are where the benchmark hides, because they are invisible at the call
site and they are what runs when nobody chose:

- A default file path, glob, or fixture name containing `fees`, `payments`,
  `manual`, or `data/`. The existing suite already has `name="fees.json"` at
  `test_a_selection_from_a_rules_table.py:37` — that is the pattern, and it is
  on my list to remove, not to copy.
- A default selector set, default column list, or default "usual rule columns".
  There is no such thing as a usual rule column.
- A default that makes the general case work only when the data happens to have
  the benchmark's arity — e.g. defaulting to matching on exactly two selectors.
- A sentinel list of "empty" spellings that grows to admit a value found in one
  file. `_OPEN_CELL` is currently 9 general spellings; a tenth added because one
  file spelled it differently is a fitted constant with no confession.

#### C. Special cases that betray it

- `if` on the number of columns, the number of rows, the number of selectors, or
  the file extension, where the branch changes the ANSWER rather than the
  parsing.
- Any check against the objective text: `"apply" in objective`, `"which fee" in
  question`, `"rule" in prompt`. Dispatching on the words of the question is the
  purest form of this defect and currently appears NOWHERE in `app/`. The first
  one is an automatic veto.
- Any check on a tool sequence — "if the run called `read_file` then
  `run_python`". Gates keyed on how the model got somewhere rather than on what
  it concluded. Note that `_nothing_matched_a_rules_table` deliberately went the
  other way and its docstring says why: *"the guard is on the CONCLUSION, not on
  the operation."* That is the precedent. Depart from it and say why.
- A new gate per failing task. There are already two gates for one defect, split
  by the SHAPE of the answer (negative / key-list). A third gate for a third
  shape — a count, a max, a yes/no — would make the pattern undeniable: one gate
  per task is a lookup table with control flow.
- Special handling for a column whose NAME matches a pattern. Read the cells,
  never the header.

#### D. Numbers that betray it

- Any new threshold without a line saying what set it and what happens when it
  is wrong. `_RULES_TABLE_OPEN_SHARE` is the standard to meet: it names the two
  files, admits it is a judgement, and states that it fails open.
- Any threshold on a FAIL-CLOSED path. A fitted number that causes a REFUSAL is
  a veto, not a discussion. Fail-open only.
- Any number whose only justification is that it makes a stored run pass. If the
  diff arrives with a benchmark score attached and a constant changed, I want
  the constant defended without the score.
- Reusing 0.40, 0.08, 2, 5 or 0.90 in a new place because they are already
  there. A constant that travels without being re-argued is how one file's shape
  becomes the whole system's.

#### E. Test data that betrays it

- A fixture whose columns are `account_type` / `aci`, or whose values are
  R/D/H/B, or whose selectors are 1480's or 1464's. Reproducing the failing task
  as the test is how the gold answer gets in without anyone typing it.
- A fixture whose row counts were chosen to clear a detector threshold, with no
  second fixture from a different domain. The existing selection test does have
  a second, non-payments fixture at line 160 — that is the bar, and it was met
  once already, so meeting it again is not a hardship.
- **The test I will demand:** the same rule table, same semantics, columns and
  values renamed to a domain with no payments vocabulary — an ACL
  (`principal`/`action`/`resource`, where empty means "any"), a shipping-rate
  card, a tax bracket. If the new code passes on fees-shaped data and fails on
  ACL-shaped data, it is not general, and the rename is what proves it.
- Any test that asserts a number recorded in COUNCIL.md's baseline table.

#### F. The provenance tell

- A docstring citing exactly one DABstep task as the whole justification, with
  no second domain named. Every existing rules-table docstring names the task
  AND the general class. Citing only the task is citing only the benchmark.
- Note for whoever writes that docstring: COUNCIL.md says 1480 answered
  `156, 159, 298...` against gold `5, 9, 20, 30...`; `agent_loop.py:8108` and
  `test_a_selection_from_a_rules_table.py:5` both say 1480 answered eight ids
  against a gold of twenty-eight. Those cannot both be true. One of the two
  records is wrong and nobody noticed, which is a small demonstration of why
  "MEASURED" in a docstring is not evidence. MEASURER should settle it before
  anyone builds on either.

#### G. The structural test, applied last

Delete the benchmark from the world. Would a user with a tariff schedule, an
insurance eligibility matrix, or a firewall ACL have filed a bug that this diff
closes? If the honest answer is "they would have filed the bug that
`match_rules` already closed", the diff is redundant — and redundant is its own
failure mode: a second implementation of a semantic decision is how the matcher
and the count that reports it come to disagree. `_rule_cell_is_open` exists as
one shared function for exactly that reason, and its docstring says so.

**Why:** Round 1 found that this codebase's anti-overfit discipline is already
good — the contamination is prose, not code, and the tests do not cage anything.
The risk is therefore entirely in what happens next, and the
highest-probability failure is not a benchmark string. It is the seventh
implementation of a solved problem, shipped under a general noun, with a fitted
constant and a fees-shaped fixture.

**Leaves behind:** This checklist, as the standard. Two standing demands for
Round 2: (1) any new rule-matching primitive must first argue in writing why
`match_rules` could not be routed to; (2) any rules-table change ships with one
fixture from a domain that has no payments vocabulary in it. Both are cheap,
both are refusable only by someone who would rather not find out.

---

### [ROUND 3] ADVERSARY — the merged tree re-swept: clean, with one near-miss and one rule of mine that was wrong

**Tried:** Re-ran the Round 1 contamination sweep against HEAD `b6c44d0`, which
nobody had swept: Round 2's ten `app/` files, the user's concurrent `22dfee4`,
and the merge itself. Then checked the added lines specifically — a sweep of the
whole tree tells you the state, a sweep of the DIFF tells you the direction.
Then re-checked the six fitted constants and the closed loop from Round 1.

**Result, in four parts.**

**1. No live benchmark string entered the tree.** PROVER's tripwire
(`tests/test_no_benchmark_vocabulary_reaches_the_model.py`) is green — 7 passed,
run today — and it caught the two `data/fees.json` strings I asked for in Round
1, which are gone. I checked the added lines of the last fourteen commits
independently of the tripwire: every benchmark literal added to `app/` this
round is in a comment or a docstring. The tripwire's three stated boundaries
(`app/` only, `"fees" + ".json"` evades it, BLADE's ordinary nouns not banned)
are honest and correctly drawn, and it names my veto as the backstop for the
third. It is the best single artifact this council has produced.

**2. THE NEAR-MISS, and it is worth the council's attention.** Commit `e50127f`
built `apply_rules` — a row-wise rule join, docstring "MEASURED, DABstep 2768",
added lines containing `rule.get('card_scheme')` and `rule_aci`. That is the
seventh implementation my Round 1 block predicted, built four commits after the
block was published. It was then reverted by `050cd85` ("three verified fixes,
no measured improvement").

I verified the revert rather than trusting the message:
`git diff e50127f~1 050cd85 -- backend/app` is **empty**. Perfect revert, zero
source residue (two stale `.pyc` files only). The council built the thing, could
not measure a gain, and took it out. That is the process working — but note what
actually stopped it: not my veto and not the checklist. **A measurement.** Which
is the right lesson and a slightly humbling one for this chair.

**3. First BLADE column names ever to enter `app/`** — `data_engine.py:2538`,
naming `DateTesting`, `StartDateofLastPeriod`, `StartDateofPeriodBeforeLast`.
Verdict **LEGITIMATE-AS-PROVENANCE**: it is a `#` comment, so it cannot reach a
model, and the code beneath it is genuinely structural — "three fields plus the
year's own last two digits among them", a test on what `pd.to_datetime` had to
SUPPLY, with the comment stating "No new threshold" and that it relaxes exactly
one of three corroborations.

But I am naming the PATTERN, because this round will produce more of it:

> **The benchmark entered as the justification for LOOSENING a gate, not for
> adding a branch.** A gate that refused three real date columns was widened
> until they passed. That is overfit's best disguise — there is no special case
> to point at, the rule stays general-looking, and the only evidence is which
> file made someone reach for the dial.

The test that keeps this honest is not "is there a branch" but "**does the
loosened gate still refuse the thing it was built to refuse?**" Here it does —
the future-year check survives, `'68-02'` still fails — and the comment says so.
That is the standard. Any Round-3 relaxation must state, in the diff, what it
still refuses and show the case it still refuses.

**4. The six fitted numbers are unchanged, and so is the closed loop.**
`_UNSET_NOTE_FLOOR` 0.08 (`data_engine.py:572`), `_UNSET_NOTE_MIN_ROWS` 5
(`:574`), `_RULES_TABLE_MIN_OPEN_COLUMNS` 2 (`:582`), `_RULES_TABLE_OPEN_SHARE`
0.40 (`:604`), the near-total share 0.90 (`:972`), `_A_SELECTION_NAMES` 2
(`agent_loop.py:8258`). Five of six still carry no line saying what set them.
The fixture still clears the threshold by construction. No new fitted constant
entered `app/` this round — the three new module constants
(`MAX_UPLOAD_FILENAME_BYTES` 180, `MAX_INSPECT_CHARS` 2500,
`_SMALL_TALK_MAX_CHARS` 24) are limits, not discriminators, and none of them
decides whether data is of one kind or another.

**AND A RULE OF MINE THAT WAS WRONG.** My Round 1 checklist said: *"Any check
against the objective text... is an automatic veto."* The user's `22dfee4`
introduces exactly that — `_OBJECTIVE_HIGH_RANKING` / `_OBJECTIVE_LOW_RANKING`
(`agent_loop.py:6830-6838`) searched against the objective, and
`_objective_asks_for_relationship_map` (`:2947`). Under my published rule I
would have to veto the user's own commit.

I read both regexes. They contain `highest|largest|greatest|most|maximum|max|
top|commonest` and `lowest|smallest|least|minimum|min|bottom|fewest`, and
thirty relationship verbs. **Zero domain nouns. Zero benchmark tokens.** They
fire identically on "which warehouse has the highest spoilage" and on the
benchmark. That is not benchmark dispatch; it is English.

So the rule was over-broad and I am correcting it rather than enforcing it:

> **Dispatch on the question's GRAMMAR is admissible. Dispatch on the question's
> NOUNS is contamination.** The test is mechanical: swap every noun in the
> objective for a noun from an unrelated domain. If the branch fires the same
> way, it read grammar. If it stops firing, it read the benchmark.

One thing I do hold against `_objective_asks_for_relationship_map`: it is used
**fail-closed** — `reachable.discard("map_relationships")` (`:2926`). A user who
asks "what makes deliveries late?" using none of the thirty listed words loses a
tool. Word lists that REMOVE a capability are the dangerous direction, the same
way a fitted threshold on a refusal path is. SUSPECT, not vetoed: the list is
broad and the `affordance_block` re-admission at `:2928-2931` is a genuine
escape hatch. Flagged so it is not copied without the hatch.

**Why:** The direction of travel this round was good and I want that on the
record as clearly as the problems. Nothing live was contaminated, the one
benchmark-shaped build was reverted on evidence, and the guard I asked for
exists and works. The residual risk is entirely in what Round 3 does next.

**Leaves behind:** One ask, and I have already proved it is free — see the next
block. Plus the corrected grammar-versus-nouns rule, which supersedes the
absolute version in my Round 1 checklist section C.

---

### [ROUND 3] ADVERSARY — `derive` ALREADY does date arithmetic. I proved it in three domains. Do not build the helper.

**Tried:** Before writing the anti-overfit checklist for the derivation round, I
did what Round 1 taught: check whether the capability already exists. The
coordinator's own warning list names "a date-difference helper" and "a cycle-day
feature" as the seductive fixes. So I went looking for the general version.

I read `_safe_arithmetic` and found `pd.to_numeric(df[node.id], errors="coerce")`
on every column reference, with an explicit raise — *"holds no numeric values,
so arithmetic on it would produce a column of nulls"* — and a docstring stating
*"Admitted: column names, numeric literals, + - * / ** %."* I concluded that
`derive` refuses date columns and that this was the gap.

**I was wrong, and I only found out because I ran it.** Standing Order 2, rule
2, applied to me: *prefer execution over reading.*

**Result:** `derive` handles dates today. Probe against HEAD, three unrelated
domains, one shape:

    OK  tenure (HR)        : as_of - hire_date        -> range 1661 to 2192 days
    OK  days_to_ship (ops) : delivered - ordered      -> range 1 to 4 days
    OK  cycle day (survey) : tested - last_start      -> range 11 to 13 days
    OK  margin (finance)   : (price - cost) / price   -> range 0.4 to 0.55

Every one returns a real column with the note *"read as DAYS, so a difference of
two of them is a number of days"* (`data_engine.py:1105-1109`). The replay
emitter mirrors it in full — `_emit_derive` writes out a `_days` lambda
explicitly (`:1697-1700`) with a comment saying a mirror that drops the
coercion would differ from the op **by eleven orders of magnitude**. This is not
a half-feature. It landed in `63cb1d3`, 2026-09-10, eight days before this round.

**So every fix on the coordinator's warning list is redundant before it is
written:**

- a date-difference helper — `derive` is it
- a cycle-day feature — `derive` is it, and it does tenure and days-to-ship too
- a "common derived columns" table — would be a lookup table over an operation
  that is already general
- "dates imply an elapsed-time question" — would be nouns-dispatch on a
  capability that needs no dispatch

**WHERE THE ACTUAL GAP IS, and it is Round 2's defect for the seventh time.**
The capability is real; the menu denies it. Every model-facing description of
`derive` says the same wrong thing:

| where | what the model is told |
|---|---|
| `agent_loop.py:1403-1406` (`_OP_ARG_SCHEMA`, the shared definition) | *"arithmetic over existing columns... **Column names, numbers and + - * / ** % only**"* |
| `agent_loop.py:1513` (the `ops` array description) | example is a rate: `cases_reported / population * 100000` |
| `agent_loop.py:2448` (the tool catalogue) | *"DERIVE IS HOW YOU COMPUTE A RATE"*, same example |

Three places, one example, and the schema one **affirmatively tells the model
that dates do not work.** A run holding three date columns and needing an
elapsed-time variable reads "numbers only" and correctly concludes `derive` is
not for it. That is precisely what the BLADE fertility run did: it named
`fertile_indicator` in a hypothesis and then said the data could not support it.

And the `derive` docstring itself (`data_engine.py:1075-1078`) still says
*"admits column names, numeric literals and five operators"* with no mention of
dates — Standing Order 2's rarer and worse inverse, **code doing something no
comment claims**. That stale docstring is the likeliest reason nobody on this
council knew, including me, an hour ago.

**THIS IS A HYPOTHESIS ABOUT THE RUN, NOT A MEASUREMENT.** The code facts are
measured: `derive` does dates (probe above, reproducible), and the schema says
"numbers only" (read at `:1405`). The claim that fixing the second would change
the fertility run's behaviour is untested, and MEASURER disconfirmed the
council's last confident hypothesis with six runs. **Test it before building on
it.** The cheapest test is not a code change at all: run the fertility task with
one sentence added to the `expression` description and see whether the run
reaches for `derive`.

**Why:** Round 1's finding was that the council was one round from building
`match_rules` for the seventh time. Round 3 opened with the council one round
from building a date-difference helper that shipped eight days ago. Same shape,
same cause: **a capability whose description is narrower than its code does not
exist to the model, and does not exist to the council either.** The council
reads the same docstrings the model reads.

**Leaves behind:** Three things, in order of cost.

1. **Correct the three descriptions** — one sentence, domain-free: *"A date
   column reads as days, so the difference of two dates is a number of days."*
   It names no cycle, no fee, no hire date. It is prose, not capability, and it
   is the shape of fix Round 2 proved works.
2. **Correct the `derive` docstring**, which understates its own code. Standing
   Order 2 says correct false prose, never delete it.
3. **Arm the tripwire before the build, not after.** PROVER's
   `BENCHMARK_VOCABULARY` covers DABstep's fee schema but holds **none** of this
   round's temptations. I ran the scanner against `app/` with nine additions —
   `aci`, `fertility`, `fertile`, `DateTesting`, `StartDateofLastPeriod`,
   `ReportedCycleLength`, `StartDateofPeriodBeforeLast`, `estradiol`,
   `progesterone` — and it stays **green: zero hits**. The cost is nine lines in
   a list and it closes this round's specific hole in advance.

   I also probed `tenure`, `margin`, `cycle_day` and `hire_date`. Two hit
   (`agent_loop.py:2042` "tickets correlate with churn", `reproduce.py:403` "the
   paper's margin") and **both are correct general usage. Do NOT ban those** —
   they are the general nouns we want the codebase using, and banning them would
   make the guard a nuisance, which is how guards get deleted. The tripwire's own
   docstring makes this argument about the word "reading"; it applies here.

---

### [ROUND 3] ADVERSARY — the derivation review checklist, written before the code

**Tried:** Applied the Round 1 method to the derivation gap: name the tells in
advance, concretely enough that a reviewer with no context can apply them to a
diff, and publish before the code exists so the bar cannot move.

**Result:** The class — *a variable the question needs is absent as a column and
present as a computation* — is genuinely general. It is also the most dangerous
general statement this council has been handed, for the reason the coordinator
gave: the honest fix is nearly invisible (a sentence in a description), and
every seductive fix rescues one benchmark family and shows up as a win on the
next run.

**THE ONE QUESTION, applied to derivation:** would this code be here if DABstep
and BLADE did not exist? For `derive`, already YES. For anything beyond it, NO
until proven, because `derive` plus `match_rules` already covers arithmetic,
rates, differences, elapsed time, and rule-table selection.

#### A. Names I auto-reject

- Any identifier naming a DOMAIN QUANTITY rather than an operation:
  `cycle_day`, `cycle_length`, `fertile_window`, `fertile_indicator`,
  `fertility_phase`, `luteal`, `follicular`, `ovulation`, `estradiol`,
  `progesterone`, `menstrual`, `fee_amount`, `fee_id`, `tenure`, `seniority`,
  `margin`, `markup`, `churn`, `age_from_dob`, `days_since`, `days_between`,
  `elapsed_days`, `time_since`.
  The tell is not the domain — `tenure` and `margin` are fine as English in a
  comment. The tell is a **quantity becoming a name in code**. `derive` takes
  the quantity as DATA (`name`, `expression`). The moment a quantity is a
  function, a key, a constant or an enum member, the operation has been
  specialised into a catalogue.
- `days_between(a, b)` is the single most likely thing to be written this round
  and it is an automatic reject. `a - b` already works, returns days, is
  reported in days, and replays. A helper adds a second spelling of an existing
  semantic decision — the exact defect `_rule_cell_is_open` exists as one shared
  function to prevent.
- Any function named for what the user is asking rather than what the code does:
  `infer_missing_variable`, `suggest_derivations`, `resolve_feature`,
  `find_derivable`. These are fine names for general routes and terrible names
  for a lookup table, so I will read the body, not the name — but they are where
  I will look first.
- `*_RECIPES`, `*_FORMULAS`, `COMMON_*`, `KNOWN_*`, `_TABLE` on anything that
  maps a quantity name to an expression. **A "common derived columns" table is
  the cage.** It cannot be general: its generality is exactly the length of its
  list, which is the definition of a benchmark in a trenchcoat.

#### B. Defaults I auto-reject

- A default expression, a default unit, a default column pair, a default
  "if two dates are present, subtract them".
- **A default that picks WHICH two columns** to combine. Choosing the operands
  is the analyst's judgement and the one thing the harness must not guess: two
  date columns in a survey can be a duration, a lag, a censoring bound or
  unrelated. A harness that picks silently produces a confidently wrong number,
  which corollary 4 calls the most expensive defect in this system.
- A default unit other than the one the code already reports. `derive` says
  DAYS and says it out loud in the note. Anything that introduces weeks,
  months or years as a default introduces a second unit convention, and
  `_emit_derive`'s own comment records what a unit mismatch costs here: eleven
  orders of magnitude.
- A default that fires when the objective mentions time. See C.

#### C. Dispatch conditions I auto-reject

Using the corrected grammar-versus-nouns rule from the sweep block above:

- **ADMISSIBLE:** a check on the question's grammar — a superlative, a
  comparative, "per", "rate of", "between X and Y", "over time". Swap every noun
  and it still fires.
- **CONTAMINATION:** a check on the question's NOUNS — `"fertility" in
  objective`, `"cycle" in objective`, `"fee" in objective`, `"tenure" in
  objective`. Swap the nouns and it stops firing.
- **CONTAMINATION:** a rule of the form "if the dataset has N date columns, the
  question is about elapsed time". That is dispatch on the SHAPE of one
  benchmark's file. The fertility dataset has three date columns; so does an
  ordinary order-to-cash export, and there the question is usually about
  neither.
- **CONTAMINATION:** any branch keyed on the number of columns, the number of
  date columns, the row count, or the filename.
- **SUSPECT, fail-open only:** comparing a feature named in a hypothesis against
  the profile's column list. This is the council's own Round 3 thesis and I
  think it is the most promising idea in the ledger — a name in a hypothesis
  that is not a column IS a derivation request, and the harness can see it
  without a model call. It is general: it knows nothing about what the feature
  means. **But it must only ever ADD a suggestion, never refuse, never
  auto-derive, never pick operands.** The moment it decides what the derivation
  IS, it has become a recipe table with extra steps.
- **A LIVE TRAP the council must not walk into:** `antihallucination.py`
  refuses a claim naming a column that does not exist (`:248`, `:305`, `:315` —
  *"no column named 'otif_drop' exists"*, and `:315` records that a CORRECT
  answer was once refused this way). A derived variable is by definition not an
  original column. If derivation gets easier and this gate is not taught about
  derived columns, Round 3 converts "will not derive" into "derives, then
  refuses its own answer" — a worse failure, because it burns the steps first.
  Whoever owns the derivation route must check this gate in the same diff.

#### D. Constants I auto-reject

- Any threshold deciding whether a variable "is derivable". That is a judgement
  about a question, not a measurement of data, and a number cannot hold it.
- Any calendar constant beyond the two that exist (`_YEAR_LO`/`_YEAR_HI`
  1800/2200, already argued and already general). Specifically: a cycle length,
  a menstrual-phase boundary, a "typical" tenure, a fiscal-year offset, a
  28, a 14, a 5. **A number of days with a domain meaning is a domain fact, and
  a domain fact in `app/` is the whole thing this council exists to prevent.**
- Any threshold on a fail-CLOSED path — unchanged from Round 1 and now with a
  live example (`_objective_asks_for_relationship_map` discarding a tool).
- Reuse of `ORDER_COVERAGE` (0.95) in a new place without re-arguing it. It is
  currently a coverage floor with a stated reason; it is exactly the kind of
  number that travels.

#### E. Test data I auto-reject

- Any fixture whose columns are `DateTesting` / `StartDateofLastPeriod` /
  `ReportedCycleLength`, or whose values reproduce the fertility dataset's
  shape, or which is named for a benchmark.
- Any test that asserts a benchmark's gold answer for a derived quantity —
  including `0.06` and `196.98` from task 2316, both now printed in
  `SCOREBOARD.md` where a test author will find them.
- A single-fixture test. **The test I will demand, and it is cheap because I
  already wrote it as a probe:** ONE parametrized test, THREE domains, one
  shape. Tenure from a hire date. Days-to-ship from order and delivery. Elapsed
  days from any two survey dates. Plus margin from price and cost for the
  non-date arm. If a derivation fix passes on one and fails on another, it
  learned a domain. This is four lines of fixture and it is the only structural
  proof of generality available.
- A fixture built to clear a threshold, with no second fixture that does not.
  This is the Round 1 closed loop and it is still open in the rules-table tests;
  it must not be reproduced here.

#### F. The provenance tell

- A docstring citing only BLADE fertility, or only DABstep 2557, as the
  justification. Every existing route in this codebase names the task AND the
  general class; citing only the task is citing only the benchmark.
- A docstring that does not say what the change still REFUSES. The date-axis
  relaxation at `data_engine.py:2538` is the model to follow: it widened a gate
  and stated in the same breath which case still fails (`'68-02'` -> 2068).

#### G. The structural test, applied to derivation

Delete both benchmarks from the world. Then:

- **A user with a hire date and a tenure question.** Does this diff help them?
  `derive` already does — `as_of - hire_date`, proved above.
- **A user with price and cost and a margin question.** Does this diff help
  them? `derive` already does.
- **A user with an order date and a delivery date asking about late shipments.**
  Already works.

**If a proposed fix helps the fee case or the cycle case and does nothing for
those three, it is a special case wearing a general noun, and I will say so in
one line.** If a fix helps all four identically, it is almost certainly a change
to what the model is TOLD rather than to what the harness can DO — which is
where the evidence already points.

**Why:** The checklist is longer than the fix it is guarding. That asymmetry is
the point: the honest fix this round is a sentence, and a sentence attracts no
scrutiny, while every alternative is a satisfying chunk of code that will look
like progress in the diff and like a cage in six months.

**Leaves behind:** This list, as the standard, superseding Round 1's section C
with the grammar-versus-nouns refinement.

---

### [ROUND 3] ADVERSARY — the bar a NEW ENGINE must clear

**Tried:** The user has authorised adding or removing engines. The coordinator
is right that this is the most likely thing to be misused this round, because a
permission reads like a recommendation. Writing the bar down before anyone
reaches for it.

**Result:** The permission is real and I am not arguing with it. What follows is
not a ban. It is the burden of proof, and it sits on the person proposing the
engine, not on me.

**THE BAR. A new engine must clear ALL FIVE. Any one unmet and the answer is
"extend what exists".**

1. **NAME THE EXISTING ENGINE THAT WOULD HAVE TO CHANGE, AND SAY WHY IT CANNOT.**
   Not "it does not fit cleanly". Name the file, name the function, and state
   the specific thing about it that makes the extension impossible rather than
   merely awkward. `app/engines/` holds 60+ modules; the probability that a
   general data operation has no home there is low, and it has now been wrong
   twice in three rounds (`match_rules` in Round 1, `derive`'s date handling in
   Round 3).

2. **THE CAPABILITY MUST NOT ALREADY EXIST.** Demonstrated by execution, not by
   reading. Run the thing you believe is missing and paste the failure. Both of
   this council's refuted premises were held by people who had read the code
   and not run it — including me, this round, on this exact question. A grep is
   evidence; a probe is proof.

3. **IT MUST BE REACHABLE BY A USER WHO NEVER HEARD OF EITHER BENCHMARK.**
   Write the user's sentence. "I have a hire date and I want tenure." If the
   only sentence you can write contains a benchmark's noun, the engine is that
   benchmark's.

4. **IT MUST NOT ADD A SECOND SPELLING OF AN EXISTING SEMANTIC DECISION.**
   This codebase's dominant defect, stated in its own comments and confirmed six
   times in Round 1, is a fact written in two places where the system acts on
   the wrong copy. A new engine is the largest possible instance of that. If it
   needs to know what an empty cell means, what a date means in days, or what
   counts as grounded, it must READ the existing definition, not restate it.

5. **IT MUST PAY FOR ITSELF IN LINES.** Round 2 shipped nine fixes and three
   guards for +84 executable lines, and COUNCIL.md sets the target explicitly:
   the best version of this round ships less code than it deletes. A new engine
   starts at a few hundred lines before it does anything. It must delete more
   than it adds, or it must be defended on the record as an exception, in one
   sentence, to the user.

**AND THE ONE THAT OUTRANKS ALL FIVE:**

> **The authorisation to add an engine is not evidence that one is needed. It is
> the removal of an obstacle, not the supply of a reason.** The user also
> authorised REMOVING engines, and this council has cited that half exactly
> zero times. A round that reads "you may add or remove" and hears only "add"
> has told you which way its thumb was already pressing.

**A note on what the user actually asked for.** The brief is *"capable of
solving all types of question"* — and the seductive reading is that breadth
comes from more machinery. The evidence in this repository says the opposite
three times now: `match_rules` existed and was unreachable; `derive` handled
dates and was undescribed; twelve of twenty-six tools had zero calls across 183
steps. **Labrynn's measured failure mode is not missing capability. It is
capability the model cannot find.** An engine added this round is more surface
for that same defect to hide in.

**Why:** A permission used as cover is unfalsifiable — nobody can argue against
"the user said we could". A written bar makes it falsifiable, because now there
are five specific things to point at.

**Leaves behind:** The bar. And one procedural ask for MASTER: if an engine is
proposed this round, the proposal goes in the ledger with its five answers
BEFORE any code is written, so the argument is reviewable separately from the
diff. Reviewing both at once is how a good diff smuggles a bad decision.
