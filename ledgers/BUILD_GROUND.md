# BUILD_GROUND — AGENT 2, HARNESS ARCHITECT. Round 2, charter GROUND.

Files owned: `app/engines/agent_loop.py`, `app/engines/antihallucination.py`,
the tests I create, `ledgers/BUILD_GROUND.md`. Start commit `5bbed31`
(HEAD moved from `03804bc` between my brief and my first read).

## GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY CODE

**Q1. Can the harness establish "the input this question names is not here"
without reading the model's prose and without making a directory listing
citable?** FIELD_06 forbids both of the obvious moves — `list_files` into
`GROUNDING_KINDS` (fails open for every numeric claim) and a "file not found"
string match on the answer (an expected-answer patch on model prose). If the
answer is no, Job 1 is label surgery only and the absence stays unestablished.

**Q2. Does filing such a run as `unanswerable` agree with `run_health.assess`
WITHOUT editing `run_health.py`, which I do not own?** `assess` already carries
a counterweight — `door == "unanswerable"` is healthy only when
`evidence_count > 0`, "concluding no counts only if you looked". Either that
becomes satisfiable HONESTLY (the harness's own look is recorded) or the whole
change is a handover patch rather than a build. A `run_status` of `complete`
beside a `run_health` of `False` is two definitions of "did this run work"
disagreeing, which is this repository's dominant defect class.

**Q3. What does persisting a refused turn actually cost?** The charter prices
one refusal observation at 28.6 KB and says to establish by EXECUTION that
persisting a step is not the same as re-sending it to the model. So: is the
prompt byte-identical with and without the row, and what do the rows cost on
disk against the 426-row corpus?

Reported against the build at the end of this ledger.

## GATE 2 — THE TWO DOMAINS

`SCRIMSHAW` (columns `engraver`, `tusk_id`, `scribe_lines`, `ink_wash`) and
`TIDEMILL` (columns `weirgate`, `pond_head`, `grind_hours`, `neap_run`).
`grep -riw` over `ledgers/` AND `backend/tests/` returns 0 for every one of
those ten words at `5bbed31`.
