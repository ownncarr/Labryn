# BUILD_CONTRACT2.md — AGENT 2, HARNESS ARCHITECT

Charter: extend the objective contract to carry **requested action, artifact
type, chart type, fields, filters, time range, success condition**.

**This section is committed BEFORE any code. Everything below §1 is written
after, and §1 is not edited afterwards — the ordering is in `git log`, not
asserted here.**

Baseline commit: `5d4419c`.

---

## 1. GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE THE CODE

**1. Does the slot's verdict now depend on the ANSWER, or does it still depend
only on the run?**

The corpus number that started this: over the 54 recorded objective-check
records in the live store, the `grouping` slot is **SATISFIED 21 times out of
21** — a 100% pass rate, because it asks whether the RUN touched the field and
never whether the ANSWER carried one result per group. A check that cannot fail
carries no information. **15 of those same 21 answers were VIOLATED on
`output_format` in the same record.** If after this build `grouping`'s verdict
is still 21/21 whatever the answer says, the build is decoration and must be
deleted.

**2. When the question singles out ONE row, does the build stay silent?**

All 6 corpus contracts with `select` in (`min`, `max`) filed a non-empty
`grouping` AND `output_format: value_only` — *"which X has the lowest mean Y"*.
There the grouping names the INTERMEDIATE the summary was computed over, not a
breakdown the answer owes. A check that demanded two results from those six
would fire on six correct answers, and this project's own note says a check
that cries wolf on correct answers is deleted by the next person it annoys.
**Six silences are the acceptance criterion, not a nice-to-have.**

**3. Does it cost the model a single token?**

The headroom is 36. A new `ACTION_SCHEMA` property costs +644 to +1,225 and a
new `OBJECTIVE_SCHEMA` property costs a call the run makes anyway. The build
must add **no schema property, no enum member, no prompt line**: every fact it
carries must be derived from slots the model already fills. The test is an
EQUALITY at 9,244 on the alpha preamble and a byte-identical
`OBJECTIVE_SCHEMA["properties"]` key set.

---

## 2. GATE 2 — THE TWO DOMAINS

**Bobbin lace** (`lace_piece.csv`: `shuttle_id`, `lacemaker`, `bobbin_count`,
`tatting_grade`) and **oyster bed cultivation** (`oyster_bed.csv`: `rake_id`,
`cultch_grade`, `spat_count`, `dredged_on`).

Grepped `ledgers/`, `backend/tests/` and `backend/scripts/` case-insensitively
for every one of `lacemaker`, `bobbin_count`, `shuttle_id`, `tatting`,
`lace_piece`, `cultch_grade`, `spat_count`, `rake_id`, `dredged_on`,
`oyster_bed`: **0 files each, in all three trees.** The two share no word.
