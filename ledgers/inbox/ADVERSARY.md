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
