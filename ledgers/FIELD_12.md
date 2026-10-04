# FIELD_12 — AGENT A, FIELD AUDITOR, charter GENERALISE (2026-10-04)

The user's mandate, verbatim:

> "run the old 2 agent workflow so that development moves in the right
> direction and nothing is hardcoded and labrynn generalises well"

The question this seat answers: **where has Labrynn been fitted to the tasks we
happened to measure, rather than built to generalise?**

Owned and writable: `backend/scripts/benchmarks/field12/**` and this file.
`app/**` and `frontend/**` are FORBIDDEN to this seat — TERMINATE holds
`agent_loop.py` and `prompt_compiler.py`, FIELD_11 holds
`backend/scripts/benchmarks/field10/**`. Every fix below is written here as a
verbatim patch and **applied nowhere**.

Start commit `8132f3a`. Read first: `ledgers/MILESTONE_DEFENSIBLE_DELIVERABLE_V1.md`,
`ledgers/BUILD_DISCOVER.md` (claim E), `backend/scripts/benchmarks/field10/p1_limit.py`.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**TENTERGROUND** (cloth-drying tenter frames) and **TUNDISH** (steel teeming
floor). Every identifier `grep -riw`'d FOUR ways — `ledgers/`,
`backend/tests/`, `backend/scripts/`, `backend/app/` — before any probe file
existed. **0 hits each, all four:**

    tenterground.csv  tenter_id hooking_frame stretch_pct cloth_mass_kg
                      tenter_hours racked_on   Wrayburn Stidcombe Helmsby
    tundish.csv       tundish_id teeming_shop dross_pct pour_mass_kg
                      teem_hours poured_on    Calderstone Nethergate Oxbarrow

Avoided deliberately: `melt`/`bay` (field09 `p2_acceptance.py:129` uses "melt
bay"), `drying_floor`, `brine_grade`, `rake_pass`, `crust_depth` (field10
`p1_limit.py`), and the 23 domains the brief lists as burned this week.

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY PROBE CODE

No file exists under `backend/scripts/benchmarks/field12/` at the moment this
section is committed. `git show --stat` on this commit is the proof.

### Q1. Is there still a code path that INVENTS a subject the data never named?

The planner's worked example is fixed (`BUILD_DISCOVER` claim E). The brief
names a survivor: `orchestrator.py:641`,
`target = dataset_profile.get("targetCandidate", "churn")`.

**PREDICTION.** The default fires. On a profile whose `targetCandidate` is
absent or null the node proceeds with the literal string `churn` as its target
column, and because no such column exists in a real user's file the node either
(a) raises and the graph reports a failure naming a column the user never
supplied, or (b) worse, silently analyses nothing and reports a clean verdict.
I predict (a) — an error naming `churn` — and I predict the error text reaches
the user. I further predict `DataEngine.TARGET_KEYWORDS` leads with `churn`, so
on a file that HAS a column matching a later keyword the pick is still
keyword-ordered rather than data-derived. Confidence: high on the default
firing, medium on which of (a)/(b).

### Q2. How many legitimate filenames does the stale-token test falsely flag?

`agent_loop.py:182`,
`stale = any(tok in lower for tok in ("old","stale","backup","archive","prior","last season","last_campaign"))`
— a SUBSTRING test against the whole lowercased relative path.

**PREDICTION.** `"old"` is the killer: it is a substring of `gold`, `sold`,
`household`, `threshold`, `holding`, `fold`, `folder`, `mould`, `cold`, `bold`,
`told`, `scaffold`, `manifold`. I predict **at least 8 of 16** plausible
real-world data filenames are flagged `STALE/DISTRACTOR`, and that at least one
of them is flagged by a DIRECTORY component rather than the file's own name
(`gold_prices/2026.csv`). I predict `"prior"` falsely flags `priority_*` and the
medical `prior_authorization_*`. I predict `"last season"` (with a space) and
`"last_campaign"` fire on **nothing** in any fixture in the repo — speculative
bytes. Direction of harm: the note tells the model in prose to "treat it as a
distractor", so a false flag on the only good file is a CONFIDENT WRONG ANSWER,
not a silence. Confidence: high.

### Q3. How much of its own question shape do the lead recogniser and the lead composer actually cover?

`_ASKS_A_LEAD` (`agent_loop.py:10859`) gates both the `_missing_lead_margin`
gate and the `_measured_lead_summary` composer. `_measured_lead_summary`
(`agent_loop.py:8385`) parses rows with `^\s{2}([^,\n]+),(-?\d+(?:\.\d+)?)\s*$`.

**PREDICTION.** (a) `_ASKS_A_LEAD` MISSES the single most natural phrasing of
the question it exists for — "which shed leads, and by how much?" — because
alternative 1 (`(?:by|how) much .*lead`) requires "how much" to appear BEFORE
"lead", and real English puts it after. I predict **under 60%** of 20 reasonable
phrasings match, and I predict the ones that DO match are disproportionately the
phrasings used in `field09/p2_acceptance.py` and `field10/p1_limit.py` — i.e.
the recogniser was shaped around the fixtures. The adjective list
`top|highest|lowest|richest|purest` is the tell: `purest` and `richest` are
verbatim from `p2_acceptance.py:89` and `:129`.
(b) The composer's regex handles a 2-column aggregate and returns `""` on a
3-column one, a non-numeric second column, or a 1-space indent — silent, a lost
deliverable. (c) THE DANGEROUS ONE: I predict the regex is not anchored to the
aggregate at all, so any two-space-indented `name,number` line anywhere in a
`transform_data` observation is eligible, and I predict I can produce a REAL
observation in which it composes `Answer: X leads with N` off a non-aggregate
block. Confidence: high on (a) and (b), **medium on (c)** — this is the one I
most expect to be refuted.

---

# GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` — **7 passed**, taken
twice: once on a cleared `__pycache__` before any probe existed, once after all
six probe files were written. Nothing this seat added reaches the model; the
probes import live predicates and never write to `app/`.

# A NOTE ON LINE NUMBERS

`backend/app/engines/agent_loop.py` is MODIFIED in the shared working tree
while this seat measures — TERMINATE's 146-line insertion. Every line number
below is the WORKING-TREE number at measurement time and is ~137 lines higher
than the brief's. `git diff` confirms none of TERMINATE's hunks touches any
predicate measured here, so the measurements stand; the anchors are given as
bytes as well as lines so they survive the drift.

---

# THE WORST INSTANCE OF FITTING

**It is not a prompt string. `DataEngine._detect_target_candidate` ends in
`return columns[-1]`, so Labrynn names an outcome column on EVERY file,
including the ten of ten in my sample that have none — and `investigation.py`
pre-registers the run's hypotheses against it without disclosing that it was a
positional guess.**

    backend/app/engines/data_engine.py:306
        return columns[-1] if columns else None

    backend/app/engines/investigation.py:280,284
        target = dataset_profile.get("targetCandidate")
        signals = cls.rank_candidate_signals(path, target)

**The user input that breaks it** (`q1d_hypotheses_on_a_guess.py`, Gate-2
domain TUNDISH, no provider call):

    tundish.csv
      tundish_id, teeming_shop, dross_pct, pour_mass_kg, teem_hours, reheat_minutes
    ask: "Which teeming shop has the highest dross, and by how much?"

No column carries an outcome keyword, so rule 3 fires and `reheat_minutes` —
the last column, a process setting — becomes `targetCandidate`. It is numeric,
so the associations compute, so the run does not refuse. It pre-registers
**four** hypotheses, with effect sizes, about a variable the question never
names:

    'dross_pct' is associated with 'reheat_minutes' (observed |pearson r| = 0.713 on 140 rows).
    'reheat_minutes' differs across levels of 'teeming_shop' (observed group-mean spread = 3.907 ...).
    'pour_mass_kg' is associated with 'reheat_minutes' (observed |pearson r| = 0.019 on 140 rows).
    'teem_hours' is associated with 'reheat_minutes' (observed |pearson r| = 0.008 on 140 rows).

`discloses_that_the_target_is_a_guess: false` on all four. The plan is then the
run's spine, which is the same mechanism BUILD_DISCOVER measured for
`planner.py:153` — except this one carries r = 0.713 and reads as a finding.

The same pick on a file whose last column is NOT numeric produces the other
failure, which is milestone item 10's "sounds broken":

    'No data-driven hypothesis could be formed: no feature showed a computable
     association with 'racked_on'.'

— a dead-end report citing a date column the user never nominated. Ten files,
ten named targets, **zero refusals** (`q1b_result.json`):

    tenterground   LAST COLUMN (positional)   -> racked_on
    tundish        LAST COLUMN (positional)   -> poured_on
    sales_export   LAST COLUMN (positional)   -> notes
    sensor_log     LAST COLUMN (positional)   -> recorded_at
    payroll        LAST COLUMN (positional)   -> net_pay
    freight        substring-keyword          -> conversion_factor
    qc_bench       substring-keyword          -> target_mass_kg
    warehouse      substring-keyword          -> label_printer_id
    support_desk   substring-keyword          -> status_code
    lending        substring-keyword          -> default_rate_pct

Rule 2 (`any(k in normalized ...)`, substring over the 11 keywords) is the
second half of the same defect: `conversion_factor` matches `conversion`,
`target_mass_kg` matches `target`, `label_printer_id` matches `label`. Five of
ten are rule-2 false positives on ordinary industrial column names.

**The fix is to GATE it, not to delete it.** The last column genuinely IS the
label in most supervised datasets, so deleting the convention loses a real
affordance. What is missing is that the pick's PROVENANCE exists in exactly one
place and is re-derived rather than carried: `dataset_nature.target_candidate`
(`dataset_nature.py:333`) already says it perfectly —

    "'reheat_minutes' - NO column name matched any outcome keyword, so this is
     the profiler's positional fallback (the last column) and is a guess, not a
     finding"

— and `investigation.py` cannot see it. Verbatim patch in §PATCHES.

---

# THE RANKED INVENTORY

Ranked by direction of harm first (a confident wrong answer outranks a gate
that stops firing), then by how plausible the breaking input is.

| # | file:line | class | harm |
|---|-----------|-------|------|
| 1 | `data_engine.py:306` + `investigation.py:280` | (a) literal | **WRONG** — pre-registers 4 hypotheses with effect sizes about a column the harness chose positionally, undisclosed |
| 2 | `agent_loop.py:182` stale tokens | (b) recogniser | **WRONG** — marks the only good file `STALE/DISTRACTOR` and points the model at the draft |
| 3 | `agent_loop.py:8529` `row_re` | (b) recogniser | **WRONG** — composes `Answer: <x> leads with <n>` off a null-count or row-count table |
| 4 | `agent_loop.py:10929` `wants_artifact` | (b) recogniser | **WRONG direction** — refuses a correct finish on 6 of 17 asks, incl. "figure out what is going on" |
| 5 | `agent_loop.py:10996` `_ASKS_A_LEAD` | (b) recogniser | silent — 35% coverage; both the composer and the margin gate stop applying |
| 6 | `agent_loop.py:10974` `file_only` | (b) recogniser | silent — fires only on the harness's own default filenames |
| 7 | `orchestrator.py:641` `"churn"` default | (a) literal | mostly DEAD; the live value is the string `'None'` |
| 8 | `agent_loop.py:2155` ACTION_SCHEMA `'churned'` | (c) example | silent/low — one of three example vocabularies |
| 9 | `agent_loop.py:180` `"/." in rel` | (a) literal | silent, platform-fitted — dead on Windows |

## 1. `columns[-1]` as the outcome — (a) a literal that should be derived

Covered above. `data_engine.py:306`, 40 bytes. Fix: **gate** (carry the
provenance; refuse to pre-register against a guess).

## 2. The stale-token substring test — (b) a recogniser far too narrow

    backend/app/engines/agent_loop.py:182   (124 bytes)
        stale = any(tok in lower for tok in ("old", "stale", "backup",
                    "archive", "prior", "last season", "last_campaign"))

`lower` is the whole lowercased relative path, so this is a substring test over
directory components too. The note then renders ` STALE/DISTRACTOR` against the
file and instructs the model in prose to "choose the main non-stale table".

**The user input that breaks it** — the LIVE function, called directly
(`q2b_live_note.py`, output in `q2b_note.txt`). A workspace whose only table is
legitimately named `gold_prices.csv`:

    WORKSPACE TRIAGE - deterministic pre-read before choosing a tool.
    ... then choose the main non-stale table that answers it.
    Files:
      - data\gold_prices.csv [table, 182 bytes] STALE/DISTRACTOR
      - note.txt [note, 85 bytes]

`gold` contains `old`. The only table in the workspace is marked a distractor
and the model is told to pick a non-stale one. There is none.

The second block is worse, because the flag is **exactly inverted**:

    Files:
      - data\gold_prices.csv       [table, 182 bytes] STALE/DISTRACTOR
      - data\tenterground_v1.csv   [table, 182 bytes]
    Note excerpt from note.txt: Ignore tenterground_v1.csv, it was the draft.

The good file is flagged; the file the user's own note calls the draft is clean.

Over 28 plausible paths (`q2_result.json`): **15 false positives, 8 false
negatives, 5 correct.** Firings per token:

    old 13 (13 of them false)   stale 1   backup 1   archive 1   prior 3 (2 false)
    "last season" 0             "last_campaign" 0

`old` false-flags `gold_prices`, `sold_units`, `household_survey`,
`threshold_table`, `holdings`, `cold_chain_breaches`, `manifold_pressure`,
`scaffold_inspections`, `bolder_estimates`, `Oldham_branch_sales`,
`data/folder_map.csv`, and `gold/2026_q1.csv` (flagged by its DIRECTORY).
`prior` false-flags `priority_queue.csv` and `prior_authorizations.csv` — the
second is current clinical data. Missed entirely: `_v1`, `_2024`,
`_superseded`, `_deprecated`, `_DRAFT`, `copy of `, `(1)`, `~$`.

**`last season` and `last_campaign` are speculative bytes.** `grep -rn` finds
`last_campaign` in exactly one place in the repo — this tuple — and `last
season` contains a space, so it can only fire on a path with a space in it. 0
firings on anything.

Fix: **delete the token list and gate on the note.** The note excerpt is
already in the same function and is the only authority that knows which file is
superseded; the function reads it twenty lines later. A filename cannot know.

## 3. The lead composer's row regex — (b) a recogniser with no anchor

    backend/app/engines/agent_loop.py:8529   (49 bytes)
        row_re = re.compile(r"^\s{2}([^,\n]+),(-?\d+(?:\.\d+)?)\s*$")

The parsing generalises further than the brief feared: it reads the real `_obs`
TOON encoding, tolerates deeper indent (the extra spaces fall into group 1 and
are stripped), and handles negatives and decimals. 2-column aggregates parse
correctly (`q3_result.json`, `two_col_aggregate` ->
`Answer: Stidcombe leads with 5.100 ... the measured lead is 1.100`, correct).

What does not generalise is that **it is not anchored to the aggregate**. It
takes the last `transform_data` step and the first two-column numeric block in
it, with no check that the table's measure is the one the question asked about.
Two real observations, both of which compose a confident wrong answer:

    aggregate of NULLS PER COLUMN  ->  "Answer: stretch_pct leads with 14.000;
                                        the next highest is cloth_mass_kg at
                                        3.000, so the measured lead is 11.000."
    aggregate of ROWS PER GROUP    ->  "Answer: Wrayburn leads with 41.000; ...
                                        the measured lead is 2.000."

The first names a COLUMN as the leading group and a NULL COUNT as the measure.
Both are printed under the word "Answer:" at the partial door — the one line a
stopped run's reader trusts. Note also `:.3f` on an integer count, which prints
`41.000` and reads as a precision nothing measured.

Silent failures, by contrast: a 3-column aggregate (`group, value, n` — the
shape any run that reports an n produces) parses 0 rows and composes nothing; a
non-numeric second column likewise.

Fix: **gate it on the aggregate's own identity, not on line shape.** The step's
`args["ops"]` names the aggregate's `by` column and its function; the composer
should read the measure from there and refuse when it is a count or a
diagnostic, rather than pattern-matching the rendered text.

## 4. `wants_artifact` — (b) a word list used as a contract

    backend/app/engines/agent_loop.py:10929-10938   (198 bytes)
        r"chart|graph|plot|visuali[sz](?:e|ation)?|heatmap|map|"
        r"table|csv|file|report|dashboard|figure|image|diagram|"
        r"write|export|save|download|artifact"

17 asks (`q4_result.json`): **6 false positives, 7 false negatives, 4 correct.**
The false positives are the dangerous half, because this gate REFUSES THE
FINISH — the run cannot complete until a file exists, so the model either
thrashes or manufactures an artifact nobody asked for:

    "Figure out what is going on with our stretch numbers."   matched: Figure
    "Map out which variables drive dross."                    matched: Map
    "Write up what you found in a couple of sentences."       matched: Write
    "Would switching shops save us anything?"                 matched: save
    "Tell me what the table is actually saying."              matched: table
    "Is this file even usable?"                               matched: file

`figure`, `map`, `write`, `save`, `table` and `file` are all ordinary English
verbs and nouns before they are deliverable names. The milestone's own
acceptance ask opens "Figure out what's useful".

The false negatives are every file format the list forgot: `spreadsheet`,
`xlsx`, `one-pager`, `deck`, `slide`, `PDF`, `sheet`, and "something I can
forward" — the milestone's own word for the deliverable.

Fix: **generalise the ask side and delete the verbs.** Formats and
format-nouns, plus an explicit "give me / send me / export" frame; drop
`write|save|map|figure|file|table` as bare words.

## 5. `_ASKS_A_LEAD` — (b) a recogniser fitted to two fixtures

    backend/app/engines/agent_loop.py:10996-10999   (151 bytes)
        r"\b((?:by|how) much .*lead|lead(?:s|ing)? .*next|margin|gap|"
        r"difference between (?:the )?(?:top|highest|lowest|richest|purest))\b"

20 phrasings of one request (`q3_result.json`): **7 recognised, 13 missed —
35%.** The misses include the single most natural phrasing of the question the
recogniser exists for:

    MISS  "Which hooking frame leads, and by how much?"
    MISS  "Which teeming shop has the highest dross, and by how much?"
    MISS  "Who is in front, and by how far?"
    MISS  "How much better is the best frame than the runner-up?"
    MISS  "Which frame comes out on top and how big is the lead?"
    MISS  "I need the winner and the delta to number two."
    MISS  "Rank the teeming shops and tell me how far ahead the winner is."
    HIT   "Which site is best and by what margin?"              [margin]

Alternative 1 is `(?:by|how) much .*lead` — it requires "how much" to appear
BEFORE "lead", and English puts it after. Every hit in the set is carried by the
bare nouns `margin` or `gap`; the two lead-shaped alternatives contribute almost
nothing.

**And `richest|purest` are fitted AND inert.** They are verbatim from
`scripts/benchmarks/field09/p2_acceptance.py:89` ("which row of skeps draws the
purest wax, and by how much") and `:129` ("which melt bay runs the richest
silica"). But they sit inside `difference between (?:the )?(...)`, so they only
fire after the literal phrase "difference between the purest" — which appears in
no fixture and no plausible ask. Measured: **the field09 phrasing those two
adjectives were taken from does not match.**

    MISS  "which row of skeps draws the purest wax, and by how much"
    HIT   "how much does it lead the next one? We need the margin ..."  [field10]

So the recogniser matches the field10 protocol note's wording and misses the
field09 ask's wording, and carries two benchmark adjectives that can never
fire. That is fitting that did not even buy its own fixtures.

Direction of harm: **silent.** A miss means the composer does not write an
answer it could have written and `_missing_lead_margin` does not refuse a finish
it should refuse. A smaller loss than #3 — but #3's gate IS this recogniser, so
widening #5 without fixing #3 widens the blast radius of the confident wrong
answer. **Fix #3 first.**

## 6. `file_only` — (b) a recogniser fitted to the harness's own filenames

    backend/app/engines/agent_loop.py:10974-10977   (118 bytes)
        r"(?is).{0,120}\b(?:report|file|chart|graph|table|csv|artifact)"
        r"\.(?:md|txt|csv|png|svg|html|json)\b.{0,120}"

The stem must literally be one of seven words, so the gate sees `report.md` and
`chart.png` — the names the harness itself writes — and nothing a model would
actually name a file. 9 answers: **6 false negatives, 0 false positives**
(`q4_result.json`):

    PASSES AS AN ANSWER  "See tenterground_summary.csv"
    PASSES AS AN ANSWER  "Results are in data/dross_by_shop.csv."
    PASSES AS AN ANSWER  "Written to outputs/stretch_means.xlsx."
    PASSES AS AN ANSWER  "Done: data/t__transformed.csv"
    PASSES AS AN ANSWER  "The chart is attached."

`data/t__transformed.csv` is the name `transform_data` itself generates
(`readBackAs`), so the gate cannot catch a pointer at the harness's own most
common output. Direction: silent. Fix: generalise — any `<stem>.<ext>` plus the
same length ceiling, which is what the docstring already claims.

## 7. `orchestrator.py:641` — (a) a literal, and the brief's claim is REFUTED

    backend/app/engines/orchestrator.py:641
        target = dataset_profile.get("targetCandidate", "churn")

**The `"churn"` default is very nearly dead, and the live bug is different.**
Measured (`q1_result.json`), the expression on four real states:

    profile as the profiler produces it   -> "racked_on"   (the key is always set)
    profile with the key set to None      -> None          (NOT "churn")
    profile with the key absent           -> "churn"
    empty profile {}                      -> "churn"

`DatasetProfile` always carries `targetCandidate`, so `.get(k, default)` returns
the key's value — including `None`. The default fires only on a state whose
profile dict was never populated. What then reaches the model and the user is
not `churn` but the string `'None'`:

    instruction to the model:  Test whether 'hooking_frame' is associated with 'None' ...
    step title shown to user:  Test: hooking_frame vs None

It is still worth deleting — it is the ONLY one of thirteen readers of this key
that supplies a fabricated default; every other spells it
`.get("targetCandidate")` or `... or ""`. But the ranked harm is #7, not #1,
and the fix must handle `None` or it fixes nothing.

## 8. The eight remaining `churn` strings in `agent_loop.py` — (c), and the brief's framing is REFUTED

The brief's test for `planner.py:153` was the right one: it was **the only
concrete subject in front of the model at plan time**, on a request that names
no outcome. That fix is applied and verified — `planner.SYSTEM` is now 1,080
chars with **0** `churn` hits and **0** snake_case identifiers at all.

Applying the same test to `agent_loop.SYSTEM_RULES` (`q1c_result.json`):

    SYSTEM_RULES              26,309 chars, 89 lines
    churn family                   7 occurrences across 5 lines
    tickets / tenure / customers   4 / 1 / 1
    non-tool example columns  cases_per_100k (x2), cases_reported,
                              support_tickets, tenure_band, pearson_r, p_value
    ACTION_SCHEMA             17,450 chars, 1 churn hit, 8 worked examples of
                              which 3 name columns: 'target'/'churned',
                              'cases', 'cases_reported / population * 100000'

So `churn` in the agent preamble is **one of at least three example-subject
vocabularies**, and every occurrence is bolted to a reasoning MOVE — competing
explanations (2591), curiosity beyond the question (2619), persist-only-when-
asked (2656), the reporting sentence's shape (2666), the figure block's schema
(2756). A worked example that has rivals and teaches a move is a shape.
Deleting these buys no generality and costs the lesson.

The nearest thing to an exception is `agent_loop.py:2155`, the ACTION_SCHEMA
`args` description, which supplies a column name AND a value (`column 'target'
value 'churned'`) and is the only `churn` in 17,450 chars of schema — but it
sits beside two epidemiology examples, so even that is a vocabulary rather than
a default. Recommended for the cheapest possible change (`column 'target' value
'<a level of that column>'`) and **not** ranked as a defect.

What the eight strings DO cost is Gate 1's own premise: benchmark-adjacent
vocabulary in a live preamble is a standing invitation for exactly the planner
defect to recur. Worth a note in the preamble's own comments, not a patch.

## 9. `"/." in rel` — (a) a platform-fitted literal

    backend/app/engines/agent_loop.py:180
        if rel.startswith(".") or "/." in rel:

`rel` is `str(path.relative_to(root))`, which on Windows uses `\`. Proof is in
`q2b_note.txt`: the rendered lines read `data\gold_prices.csv`. So the second
clause is dead on the platform this repo develops on, and a nested
`data/.ipynb_checkpoints/x.csv` reaches the model's triage note. Silent, small,
one-line fix (`pathlib.PurePath(rel).parts`).

---

# PATCHES, VERBATIM AND APPLIED NOWHERE

None of these files belongs to this seat. Nothing below has been written to
`app/`. Line numbers are working-tree numbers at measurement time; anchor on
the bytes.

## P1 — the positional target carries its own provenance (`data_engine.py`)

The honest fix is NOT to delete the convention: the last column IS the label in
most supervised files, and `model_engine.py:1570` already defends itself
correctly against the guess ("an id column became a 50,000-class
classification"). What is missing is that the provenance exists only inside
`dataset_nature`, which re-derives it, so the eleven other readers cannot see
it. Set it where the pick is made.

`data_engine.py:297`, add the docstring the rule never had:

    def _detect_target_candidate(cls, columns: list[str]) -> Optional[str]:
    +   """The pick. `_target_rule` beside it says WHICH rule produced it.
    +
    +   Rule 3 is a CONVENTION, not a measurement: most supervised files put
    +   the label last, and most exports do not. Measured over ten ordinary
    +   column sets with no outcome column at all, this named a target on ten
    +   of ten and refused on none -- `notes`, `recorded_at`, `racked_on`,
    +   `label_printer_id`, `net_pay`. The convention is worth keeping; the
    +   silence about which rule produced it is not, because the one caller
    +   that pre-registers hypotheses off it cannot tell a keyword hit from a
    +   coin flip. See ledgers/FIELD_12.md.
    +   """
        for col in columns:

and a sibling beside it:

    +@classmethod
    +def _target_rule(cls, columns: list[str]) -> str:
    +    """Which of the three rules produced `_detect_target_candidate`.
    +
    +    Reads the SAME keyword list, deliberately: `dataset_nature` already
    +    re-derives this and a third derivation is how two answers to one
    +    question appear. This is the producer's own answer.
    +    """
    +    for col in columns:
    +        if col.lower().strip().replace(" ", "_").replace("-", "_") \
    +                in cls.TARGET_KEYWORDS:
    +            return "keyword"
    +    for col in columns:
    +        if any(k in col.lower() for k in cls.TARGET_KEYWORDS):
    +            return "keyword_substring"
    +    return "positional_guess" if columns else "none"

`data_engine.py:206` (and the matching line in `_assemble_streamed`):

         targetCandidate=target_cand,
    +    targetCandidateRule=cls._target_rule(df.columns.tolist()),

with `targetCandidateRule: str = "none"` on `DatasetProfile`. The field is a
closed vocabulary of four strings, so it is safe in front of a model (Gate 1).

## P2 — do not pre-register against a guess (`investigation.py`)

This is the floor, and it is the patch that kills the measured harm. Four
hypotheses with r = 0.713 about `reheat_minutes` is a research programme the
user did not commission.

`investigation.py:280`:

     target = dataset_profile.get("targetCandidate")
    +# NOT A TARGET THE DATA NAMED. `DataEngine._detect_target_candidate`
    +# falls back to `columns[-1]` when no column carries an outcome keyword,
    +# and that pick is a convention, not a measurement -- measured over ten
    +# ordinary files it named one on ten and refused on none. Hypotheses
    +# pre-registered against it arrive with effect sizes and no disclosure:
    +# "'dross_pct' is associated with 'reheat_minutes' (|pearson r| = 0.713
    +# on 140 rows)", about a column the ask never mentioned. `None` is
    +# already handled one layer down -- `rank_candidate_signals(path, None)`
    +# returns [] and the engine reports "no target column could be
    +# identified" (measured) -- so this degrades to the honest message
    +# rather than to an error. See ledgers/FIELD_12.md.
    +if dataset_profile.get("targetCandidateRule") == "positional_guess":
    +    target = None
     columns = [c.get("name") for c in dataset_profile.get("columns", [])]

Verified before proposing: with `targetCandidate` forced to `None`,
`generate_initial_hypotheses` returns exactly one row — `"No data-driven
hypothesis could be formed: no target column could be identified."`, status
`not_formed` — which is honest and does not sound broken (milestone item 10).

If `targetCandidateRule` is judged too large a change, the one-import version
reads the provenance from the engine that already has it:

    +from app.engines import dataset_nature as _dn
    +_t, _why = _dn.target_candidate(dataset_profile)
    +if "positional fallback" in _why:
    +    target = None

## P3 — the stale flag comes from the note, not the filename (`agent_loop.py:182`)

    -stale = any(tok in lower for tok in ("old", "stale", "backup", "archive", "prior", "last season", "last_campaign"))
    +# NOT FROM THE FILENAME. Measured over 28 plausible paths: 15 false
    +# positives, 8 false negatives, 5 correct. `old` is a substring of gold,
    +# sold, household, threshold, holdings, cold, manifold, scaffold, bolder
    +# and Oldham, and `lower` is the whole relative path, so a directory
    +# named `gold/` flagged every file under it. On a workspace whose only
    +# table was `gold_prices.csv` the note read
    +# "data/gold_prices.csv [table] STALE/DISTRACTOR" three lines above
    +# "choose the main non-stale table"; beside a real `tenterground_v1.csv`
    +# the flag was exactly INVERTED. `prior` false-flagged current clinical
    +# `prior_authorizations.csv`; `last season` and `last_campaign` fired on
    +# nothing in any fixture in the repo. Meanwhile `_v1`, `_2024`,
    +# `_superseded`, `_deprecated`, `_DRAFT`, `copy of ` and `~$` were all
    +# missed, so it was not even a conservative list.
    +#
    +# THE NOTE IS THE ONLY AUTHORITY, and this function reads it twenty lines
    +# down. A filename cannot know which of two files is current; the user's
    +# own note can, and with no note the honest answer is that nothing here
    +# is marked. See ledgers/FIELD_12.md.
    +stale = False

then, after `rows` is built and before the per-file lines are rendered:

    +# WHICH FILES THE USER'S OWN NOTE RULES OUT. Matched on the basename the
    +# note actually spells, within a window of a superseding word, so this
    +# asserts nothing a note did not say.
    +_note_text = " ".join(
    +    r["path"].read_text(encoding="utf-8", errors="replace")
    +    for r in rows if r["kind"] == "note"
    +).lower()
    +_SUPERSEDED = (r"ignore|do not use|don't use|superseded|stale|outdated|"
    +               r"old|previous|draft|replaced")
    +for row in rows:
    +    base = re.escape(pathlib.PurePath(row["rel"]).name.lower())
    +    row["stale"] = bool(_note_text) and bool(
    +        re.search(rf"(?:{_SUPERSEDED})[^.]{{0,80}}{base}", _note_text)
    +        or re.search(rf"{base}[^.]{{0,80}}(?:{_SUPERSEDED})", _note_text))

and the prose line, because the current wording promises a `*_old` convention
the flag would no longer implement:

    -"If a note says a *_old/stale/prior file should not be used, treat it as a distractor unless the user explicitly asks for history.",
    +"A file marked STALE/DISTRACTOR is one a note in this workspace says not to use. Nothing is marked from its name alone: two files can be called anything, and only the note knows which is current.",

Same function, the hidden-path filter at `:180`:

    -if rel.startswith(".") or "/." in rel:
    +# `PurePath.parts`, not "/": `rel` comes from `relative_to` and is
    +# backslash-separated on Windows, so the second clause was dead on the
    +# platform this repo develops on and `data\.ipynb_checkpoints\x.csv`
    +# reached the model's triage note.
    +if any(part.startswith(".") for part in pathlib.PurePath(rel).parts):

## P4 — the composed answer names the measure it composed from (`agent_loop.py:8522`)

The floor: refuse to compose from a table whose measure is a count or a
diagnostic, because those are the two shapes that produced a confident wrong
answer. The step's own `args` carry the aggregate's `by` and its function, so
this reads the REQUEST rather than the rendering.

    @staticmethod
    def _measured_lead_summary(steps: list[Step]) -> str:
        """Compose a top-vs-runner-up margin from a measured aggregate table.
        ...
    +   NOT ANCHORED TO THE AGGREGATE, and that was the defect. The regex took
    +   the first two-column numeric block in the last `transform_data`
    +   observation with no check on WHAT was aggregated. Measured: a
    +   nulls-per-column table composed "Answer: stretch_pct leads with
    +   14.000 ... the measured lead is 11.000" -- a column name as the group
    +   and a null count as the measure -- and a rows-per-group table composed
    +   a margin of 2 runs for a question about stretch. Both under the word
    +   "Answer:" at the partial door. A 3-column aggregate (`group, value,
    +   n`) composes nothing, which is the cheap half of the same miss. See
    +   ledgers/FIELD_12.md.
        """
        row_re = re.compile(r"^\s{2}([^,\n]+),(-?\d+(?:\.\d+)?)\s*$")
    +   # COUNTS AND DIAGNOSTICS ARE NOT A LEAD. count/size/nunique answer
    +   # "how many", never "by how much", and a nulls table is not a ranking
    +   # over groups at all.
    +   _not_a_lead = ("count", "size", "nunique", "null", "nulls",
    +                  "missing", "nan")
        for step in reversed(steps):
            if step.tool != "transform_data" or not step.ok:
                continue
    +       _ops = json.dumps(getattr(step, "args", None) or {}, default=str).lower()
    +       if any(w in _ops for w in _not_a_lead):
    +           continue

and the sentence should name its own measure, which it currently does not — a
reader cannot tell `stretch_pct` from `runs` from the text:

    -       return (
    -           f"Answer: {leader[0]} leads with {leader[1]:.3f}; the next "
    +       return (
    +           f"Answer: {leader[0]} leads on "
    +           f"{_measure_name or 'the measured value'} with {leader[1]:.3f}; the next "
                f"highest is {runner[0]} at {runner[1]:.3f}, so the measured "
                f"lead is {margin:.3f}."
            )

`_measure_name` read off the step's `ops` aggregate entry. The principled
version carries the aggregate's `(by, measure)` on the Step instead of
re-parsing it — this codebase's own rule about a second spelling of one fact —
and the floor above is the smaller diff.

## P5 — `_ASKS_A_LEAD`, position-free and superlative-aware (`agent_loop.py:10996`)

**Fix #4 BEFORE this.** Widening this recogniser widens the composer's blast
radius, and the composer is the one that can be confidently wrong.

    -_ASKS_A_LEAD = re.compile(
    -    r"\b((?:by|how) much .*lead|lead(?:s|ing)? .*next|margin|gap|"
    -    r"difference between (?:the )?(?:top|highest|lowest|richest|purest))\b",
    -    re.I,
    -)
    +#: MEASURED 7/20 on phrasings of one request. Alternative 1 required
    +#: "how much" to come BEFORE "lead", and English puts it after, so
    +#: "which shed leads, and by how much?" -- the plainest form of the
    +#: question this exists for -- missed. `richest|purest` were verbatim
    +#: from `field09/p2_acceptance.py:89,129` and were INERT: they sit
    +#: behind "difference between the", so the field09 ask they were taken
    +#: from did not match either. No domain adjective of any kind now: a
    +#: superlative is a SHAPE, and highest|lowest|most|best|top covers it.
    +#: Bounded `.{0,60}` rather than `.*` so a long objective cannot pair a
    +#: leader word at one end with a comparison word at the other.
    +#: See ledgers/FIELD_12.md.
    +_ASKS_A_LEAD = re.compile(
    +    r"(margin|\bgap\b|\bdelta\b|\bspread\b|how (?:much|far|big)|"
    +    r"by what (?:margin|distance)|difference between|"
    +    r"\b(?:ahead|in front|on top|leads?|leading|wins?|winner|best|"
    +    r"highest|lowest|most|top)\b.{0,60}\b(?:by|over|than|ahead|next|"
    +    r"second|runner)\b|"
    +    r"\b(?:by|over|than|ahead of)\b.{0,40}\b(?:next|second|runner)\b)",
    +    re.I,
    +)

This widening MUST be measured for false positives before it ships. A
recogniser at 35% gating a composer that can answer wrongly is a safer place
to stand than one at 90% that does; `q3_lead_shapes.py` is the harness for it
and wants a set of asks that are NOT lead questions added to `PHRASINGS`.

## P6 — `wants_artifact`, formats not verbs (`agent_loop.py:10929`)

    -wants_artifact = re.search(
    -    r"\b("
    -    r"chart|graph|plot|visuali[sz](?:e|ation)?|heatmap|map|"
    -    r"table|csv|file|report|dashboard|figure|image|diagram|"
    -    r"write|export|save|download|artifact"
    -    r")\b",
    -    text,
    -    re.I,
    -)
    +# MEASURED over 17 asks: 6 false positives, 7 false negatives, 4 correct.
    +# The false positives matter most because this gate REFUSES THE FINISH:
    +# `figure` caught "figure out what is going on", `map` caught "map out
    +# which variables drive dross", `write` caught "write up what you found",
    +# `save` caught "would this save us anything", `table` caught "tell me
    +# what the table is saying", `file` caught "is this file even usable".
    +# Each is an ordinary English word before it is a deliverable name, and
    +# the milestone's own acceptance ask opens "Figure out what's useful".
    +# Missed, meanwhile: spreadsheet, xlsx, one-pager, deck, slide, PDF,
    +# sheet, and "something I can forward" -- the milestone's own word for
    +# the deliverable. See ledgers/FIELD_12.md.
    +wants_artifact = re.search(
    +    r"(\.(?:csv|tsv|xlsx|xls|pdf|png|svg|md|docx|pptx|json)\b|"
    +    r"\b(?:spreadsheet|workbook|deck|slide|slides|one.?pager|dashboard|"
    +    r"heatmap|chart|graph|plot|diagram|visuali[sz](?:e|ation)?)\b|"
    +    r"\b(?:give|send|hand|get|make|build|drop|put|export|download)\b"
    +    r".{0,40}\b(?:file|report|table|csv|sheet|chart|copy|artifact)\b)",
    +    text,
    +    re.I,
    +)

## P7 — `file_only`, any stem (`agent_loop.py:10974`)

    -file_only = re.fullmatch(
    -    r"(?is).{0,120}\b(?:report|file|chart|graph|table|csv|artifact)"
    -    r"\.(?:md|txt|csv|png|svg|html|json)\b.{0,120}",
    -    text,
    -)
    +# THE STEM WAS A WORD LIST, so this fired on `report.md` and `chart.png`
    +# -- the names the harness itself writes -- and on nothing a model would
    +# choose. Measured: 6 of 9 bare pointers passed as answers, including
    +# `data/t__transformed.csv`, which is the name `transform_data`
    +# generates. Any stem, same length ceiling, which is what this
    +# docstring already claimed. See ledgers/FIELD_12.md.
    +file_only = re.fullmatch(
    +    r"(?is).{0,120}\b[\w./\\-]+"
    +    r"\.(?:md|txt|csv|tsv|xlsx|png|svg|html|json|pdf)\b.{0,120}",
    +    text,
    +)

## P8 — `orchestrator.py:641`

    -    target = dataset_profile.get("targetCandidate", "churn")
    +    # NO DEFAULT, and `or ""` rather than a second argument: the profile
    +    # always CARRIES this key and its value is often None, so the old
    +    # default was nearly unreachable and what actually reached the model
    +    # and the step title was the string 'None' -- "Test: hooking_frame vs
    +    # None". This was the only one of thirteen readers of this key that
    +    # invented a value; every other spells it `.get("targetCandidate")`
    +    # or `... or ""`. See ledgers/FIELD_12.md.
    +    target = dataset_profile.get("targetCandidate") or ""

with the two consumers below made to refuse rather than analyse an unnamed
column: the `ContextEngine` instruction at `:647` and the step title at `:683`
both interpolate `target` directly, so an empty string must take the "No
hypothesis is active" branch rather than render `vs `.

---

# WHAT I CHECKED AND FOUND GENUINELY GENERAL

Recorded because an audit that only reports faults cannot be calibrated.

* **`planner.SYSTEM` is clean and the fix held.** 1,080 chars, 0 `churn`, 0
  snake_case identifiers of any kind. The replacement phrase ("the outcome
  column this data actually has") teaches the shape without the subject, which
  is exactly the distinction the brief asked for.
* **`dataset_nature.target_candidate` (`dataset_nature.py:323-336`) is the
  model of how to do this.** It names the rule that produced the pick and says,
  in the text a model reads, "this is the profiler's positional fallback (the
  last column) and is a guess, not a finding". It also refuses to re-derive the
  pick. The whole of P1/P2 is "let the other eleven readers see what this one
  already says".
* **`context_engine.py:794` prefers that honest reason** over the raw profile
  blob when the nature was read, with a comment explaining why. So on the agent
  route the MODEL is told the target is a guess — the fabrication survives in
  the hypothesis engine, not in the prompt. Well-placed work, and it narrows
  finding #1's blast radius.
* **`model_engine.py:1570` already defends against the positional guess**, with
  a comment naming the exact failures ("an id column became a 50,000-class
  classification and a timestamp became a regression on the clock") and a
  `None` that routes to unsupervised. Two of three downstream consumers are
  safe; `investigation` is the one that is not.
* **`_measured_lead_summary`'s PARSING is more general than the brief feared.**
  It reads the real `_obs` TOON encoding, tolerates deeper indent (extra
  whitespace falls into group 1 and is stripped), handles negatives, decimals
  and four-figure values, and produced the correct leader and the correct
  margin on a genuine 2-column aggregate. The defect is the missing anchor, not
  the regex's tolerance.
* **`_obs`/`encode_if_smaller` behaved identically across all six observation
  shapes I built** — TOON in every case, so the composer is not silently
  format-dependent in the way I thought it might be.
* **`rank_candidate_signals(path, None)` returns `[]` and the engine reports
  "no target column could be identified"** — the no-target route exists and
  reads honestly. P2 is cheap precisely because someone already built the floor
  it lands on.
* **`_missing_lead_margin`'s own body is sound.** Given a recognised contract
  it requires a margin word AND a number, which is the right pair. Its problem
  is entirely upstream in `_ASKS_A_LEAD`.
* **Gate 1 is real and it passes, comments included**, on a cleared
  `__pycache__`, before and after six probe files. None of the fitting found
  here is the kind Gate 1 catches — worth knowing: Gate 1 guards the PROMPT,
  and six of nine findings are in PREDICATES, where no gate watches.

---

# WHAT I COULD NOT REPRODUCE, AND WHAT IS REFUTED

* **The brief's suspect 1, as framed — REFUTED.** "At least eight more live
  prompt strings in `agent_loop.py` still carry it" is factually true and is
  not the same defect. `planner.py:153` was condemned for being the ONLY
  concrete subject at plan time; `SYSTEM_RULES` offers at least three example
  vocabularies across 26,309 chars, and each `churn` occurrence is attached to
  a reasoning move. By the brief's own test these are shapes, not subjects. I
  recommend no patch to seven of the eight.
* **The brief's `orchestrator.py:641` claim — REFUTED in its mechanism.**
  `"churn"` is not reached on any state the profiler produces, because
  `.get(key, default)` returns the key's `None`. The literal is near-dead; the
  live output is `'None'`. Worth fixing, ranked #7 not #1.
* **`richest|purest` — fitted, and ALSO INERT.** My own prediction was that
  they were fixture-fitted bytes doing fixture-shaped work. Measured, they
  cannot fire on the fixture they came from: they sit behind "difference
  between the", and `field09/p2_acceptance.py:89`'s own ask does not match the
  recogniser at all. Worse than predicted, in an interesting direction.
* **My Q1 prediction (a) — half wrong.** I predicted the `churn` default fires
  and its error reaches the user. It does not fire on a real profile. The
  escalation from there (`columns[-1]`) was not in my prediction either; it
  came out of the probe, which is the argument for running one.
* **My Q1d first pass found a dead end, not a wrong answer**, and I nearly
  stopped there: on a file whose last column is a DATE the hypothesis engine
  honestly reports "no computable association". The confident-wrong case only
  appears when the last column is NUMERIC. A probe over one file shape would
  have under-reported finding #1 by a wide margin.
* **My Q3 prediction (c) — CONFIRMED, and it was the one I expected to lose.**
  The composer does compose off a non-aggregate table.
* **NOT MEASURED, AND NOT CLAIMED: any live run.** Every figure in this ledger
  is offline — live predicates imported from the working tree, pure functions
  over inputs I constructed. No provider call was made and no `PONG-<nonce>`
  was taken, because two other seats are on the provider and nothing here
  needed one. What is therefore NOT established is how a model BEHAVES when
  handed the inverted STALE flag or the composed wrong answer. The
  counter-examples prove the harness PRODUCES those texts, not that a model is
  fooled by them. Whoever runs the next live pass should put `gold_prices.csv`
  in a workspace on its own and watch what the first step does.

---

# PROBE FILES

All under `backend/scripts/benchmarks/field12/`, all offline, all importing
live predicates rather than copying them except where noted.

    q1_invented_subject.py        -> q1_result.json     the orchestrator default, four states
    q1b_target_is_positional.py   -> q1b_result.json    10 column sets, 10 named targets
    q1c_preamble_census.py        -> q1c_result.json    the preamble's subject vocabulary
    q1d_hypotheses_on_a_guess.py  -> q1d_result.json,   what the run pre-registers
                                     q1d_numeric_result.json
    q2_stale_tokens.py            -> q2_result.json     28 paths against the stale tuple
    q2b_live_note.py              -> q2b_note.txt       the LIVE triage note, two workspaces
    q3_lead_shapes.py             -> q3_result.json     20 phrasings + 6 observation shapes
    q4_english_recognisers.py     -> q4_result.json     the other two recognisers

`q4` reproduces its two regexes verbatim from the source rather than importing
them, because both are bound inside instance methods that need a live run; the
regex text is copied byte for byte and the line numbers are given.
