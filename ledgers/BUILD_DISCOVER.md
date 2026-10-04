# BUILD_DISCOVER — AGENT B, HARNESS ARCHITECT, charter DISCOVER (2026-10-04)

Milestone items owned: **1** (ask one useful clarification), **2** (recover from
wrong/missing names), **3** (inspect the available files before deciding).
Brief: `ledgers/FIELD_09.md`, with `ledgers/FIELD_08.md` for the first instance
of the clarify defect.

Files this seat owns and may write: `app/engines/clarify.py`,
`app/engines/understanding.py`, the file-listing path
(`app/engines/workspace_tools.py` — `list_files:400`, `workspace_tree:869`,
`_fields_of:803`), `tests/**` it creates, and this ledger. `agent_loop.py`,
`api/**`, `frontend/**`, `antihallucination.py`, `partial_report.py`,
`conclude.py`, `run_ledger.py` belong to other live seats; where a fix lands in
one of those, the patch is written into this ledger verbatim and not applied.

Start commit `5bcb0b3`.

---

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**NITREBED** (`nitrebeds.csv`) and **FELLMONGER** (`fellmongers.csv`). Every
identifier `grep -riw`'d three ways — against `ledgers/`, `backend/tests/` and
`backend/scripts/` — and then a fourth time repo-wide, BEFORE any probe or test
existed. **0 hits each:**

    nitrebeds.csv    nitrebed_id crust_bed nitrate_pct lixiviate_mass_kg
                     leach_hours raked_on   Quarmby Fenwold Durnholt
    fellmongers.csv  fellmonger_id scud_shed grease_pct pelt_mass_kg
                     lime_hours pulled_on   Brackmoor Cadgwith Oxhey

REJECTED as already spent (non-zero, repo-wide `-riw`): `fleece` (6 —
BUILD_FORMALIZER, BUILD_RELEVANCE ×2, BUILD_SCINOTATION,
`test_the_objective_reaches_a_reader.py` ×4), `staithe` (3 — BUILD_PERSIST2,
`test_a_file_the_harness_wrote_is_not_filed_as_raw_input.py` ×2), `marlpit`
(field06 `p_d_deliberation.json`, dozens), `drying_days` (8 — uptake runs +
`pugmill_output.csv`), `burn_hours` (3), `fired_on` (1 — BUILD_RELEVANCE).
`pulling` occurs 3× as ordinary English prose (`store.py`,
`relationships.py`, `inbox/WARDEN.md`) and never as an identifier; the column
was renamed `scud_shed` anyway so the `-iw` grep for it is clean at 0.

The two domains share no word with each other, and nothing here is a word the
brief lists as spent this week (SKEP, CULLET, COPPERSMITH, WITHE, BRINE_PAN,
SHEARHULK, DIPPING_RACK, FYKE).

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` must be green
INCLUDING COMMENTS after every commit of this seat. No domain word above may
appear anywhere under `app/`.

---

## GATE 3 — THREE QUESTIONS, PREDICTIONS COMMITTED BEFORE ANY CODE

Committed in this commit. No probe, no test and no source edit exists yet.
Scored at the bottom of this file.

**Q1. Does the harness actually fail to look at the workspace — claim A — or
does it look and fail to discriminate?**

PREDICTION: **claim A is HALF REFUTED.** `list_files` was indeed never called
as a STEP, which is what FIELD_09 measured, but the workspace listing reaches
the model anyway on every single turn: `agent_loop.py:12232` computes
`tree = wt.workspace_tree(self.project_id)` into the compiled prompt, and
`affordances.build` calls `wt.list_files(project_id)` in-process as well
(`affordances.py:1083`). So `data/field_notes.txt` was NAMED in front of the
model on all three runs and was never opened. I therefore predict the defect is
not "the harness never enumerates" but **"the enumeration carries no fact that
separates the candidates"**: I expect the tree for that four-file workspace to
show, per file, a path, a byte count, and — only for `.csv`/`.json` —
field names; **0 row counts, and nothing at all for the `.txt` note**, whose
annotation comes back `""` because `_fields_of` handles only tabular suffixes.
If that holds, the lazy fix is in the listing's CONTENT, not in forcing a tool
call, and "make the agent read every file" is refused on both cost and
measurement grounds.

**Q2. Of the clarify rules that can discard a whole question, which actually
fire, and how many are repairable without inventing anything?**

PREDICTION: **≥ 80% of discarded questions are repairable by form alone.**
`Question.validate` holds nine rules. I predict the two that fire in the field
are the two FIELD_08 and FIELD_09 each caught — the blank `because`
(`clarify.py:123`) and the authored "Other" label (`clarify.py:141`) — and that
both are FORM objections to a question whose text and remaining options are
intact and usable. I predict the fabrication guard (an option naming a column
the data does not have) fires on **0** of the live corpus, which would make the
one rule that is genuinely a safety rule the one rule that never fires, while
the two that cost whole questions are cosmetic. I also predict the corpus
cannot answer this directly — `Understanding` is not persisted; only the
`clarify_pending` journal (`store.save_socratic`, kind `clarify_pending`) is,
and by construction it holds only the questions that PASSED — so the honest
frequency is low-n and I expect **fewer than 10 recoverable refusal records in
the whole store.** If so I will say the number is low-n rather than dress it up.

**Q3. Validator, caller, or both — and is a refusal to ask ever better than
asking imperfectly?**

PREDICTION: **both, with the validator carrying the overwhelming majority of
the value, and the answer to the second question is NO for form and YES for
fabrication.** A repaired question is CLICKABLE, and clickable is what
`clarify.resume` binds on — its four refusals mean a prose question cannot
resume a task, so the caller-side degrade recovers item 1 and leaves item 11
still failing. The validator repair recovers items 1 and 11 together. So I
predict the measured difference is: prose degrade = question visible, 0 of the
resume path restored; validator repair = question visible AND the resume path
restored. I predict I will therefore ship the repair as primary and the prose
degrade as the floor for what repair refuses, and that the floor is worth
roughly one corpus question, i.e. nearly nothing, and is shipped for the
unmeasurable tail rather than for a number.

---
