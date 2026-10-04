# FIELD_08 — AGENT A, FIELD AUDITOR (2026-10-04). Round 3.

Traces only. No fix is proposed and nothing under `app/` or `frontend/` was
written by this seat. I own `backend/scripts/benchmarks/field08/**` and this
file. `agent_loop.py`, `antihallucination.py`, `llm_factory.py`,
`llm/client.py`, `llm/capabilities.py`, `retriever.py` and `api/projects.py`
were READ, never edited.

Re-aimed mid-session at the user's bounded milestone, **Trustworthy Run V1**
(`ledgers/MILESTONE_TRUSTWORTHY_RUN_V1.md`). My verdicts are at the top.

## GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY MEASUREMENT

Scored at the bottom of this file. Each carries the prediction I am making now.

**Q1. Does harness-authored text reach `result.answer` on the surface the
product serves, and at what rate?**
`_without_harness_feedback` exists, `parts` is typed, and a character-offset
defacement was reverted. The question is whether the filters cover the
COMPOSERS.
*My prediction: the chat route is clean and the agent route leaks at a low
single-digit rate, because `_HARNESS_TO_MODEL` is a deny-list and a deny-list
only covers what someone remembered.*

**Q2. On a real task, is the gap between consecutive user-visible events
bounded by anything, and does EVERY tool/model step produce one?**
*My prediction: the gaps are bounded in practice (tens of seconds, not the
195s ceiling) and the "every step" bar FAILS, because the finish door is a
different branch from the tool-execution branch and the stream is wired to the
latter.*

**Q3. Of the three criteria claimed DONE (missing-file recovery, persistence
after restart, clarification resume), how many survive being driven?**
*My prediction: 2 of 3. Persistence after restart will hold because it is a
SQLite row, and one of the other two will turn out to be verified only at the
unit level.*

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**TANYARD** (`tanpits.csv`, a tanner's soaking pits) and **BELLCOTE**
(`bellcotes.csv`, a bell-founder's casting pits). Every identifier was
`grep -riw`'d against all of `ledgers/`, `backend/tests/` and
`backend/scripts/` BEFORE `p2_adjudication_leak.py` existed — 0 hits each:

    tanpits.csv tanpit_id tanyard_bay hide_batch liquor_degrees soak_days
    tanned_on Wrayholt Shalbourne Linthwaite  ·  bellcotes.csv bellcote_id
    founder_pit alloy_tin_pct bell_mass_kg cooling_hours cast_on Dovergate
    Harnhill Peckmoor

REJECTED as already spent in those trees (non-zero): `saltern` (13),
`ropewalk` (14), `withy` (11), `osier` (4), `cresset` (2), `Netherfold` (1).

## THE LIVE CORPUS BEFORE

`scripts/benchmarks/field05/corpus.py`, through a `mode=ro` URI:

    projects 274   runs 291   steps 426   messages 557
    run_nodes 4004   run_edges 6014   plans 34   findings 4   gate_results 134
    run status: complete 218 / partial 38 / failed 35

Identical to FIELD_06's and FIELD_07's figures. Every live run this seat made
went to `%TEMP%\labrynn-field06-field08-*`; field06's `assert_isolated()` is
REUSED by path rather than retyped and refuses to start a probe whose store is
not one of those. The "after" count is at the bottom.
