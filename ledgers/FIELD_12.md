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
