# BUILD_COMPOSE — Agent B, harness architect, charter COMPOSE

Seat files: `app/engines/agent_loop.py`, `app/engines/conclude.py`, tests I
create, `ledgers/BUILD_COMPOSE.md`. Start commit `6930b4b` (main was at
`d767ce9`; the only delta is `ledgers/ROADMAP.md`, no code).

## GATE 3 — three questions, and my prediction for each, BEFORE any code

**Q1. After this build, how many of the finish door's refusal bodies survive a
verbatim echo into `result.answer`?**
Prediction: **0 of 16.** Today the strip is a deny-list of 4 marker strings
(`_HARNESS_TO_MODEL`) and I expect to measure ~12 of 16 bodies carrying none of
them, so each is strippable only by luck. The build has to key on what the
harness ACTUALLY wrote this run, not on a curated list, or the next refusal
added ships unstripped the way `redact_step`'s missing field did
(`api/workflows.py:54`).

**Q2. Does the build keep the real result when harness text is interleaved
line-by-line inside a content paragraph?**
Prediction: **yes, and today it does not.** I predict today's paragraph-level
strip turns a ~450-character measured result into ~20 characters when the model
puts a bounce headline on its own line mid-paragraph, and that the new one
leaves the result intact. I also predict today's `return out or answer`
fallback hands the bounce back VERBATIM for a single-paragraph answer — the one
case where the deny-list fires and then undoes itself.

**Q3. Is the composition half (the "turn facts into a deliverable" complaint)
buildable inside my two files without a route change?**
Prediction: **no, and I will refuse it.** `partial_report.build` already
composes a harness-authored, model-free write-up on every door and
`_partial_answer` already composes `result.answer` at the partial doors. I
predict the composer is reached and serialised and dies at the frontend, which
is not my file — so a new composer would be this project's ninth unread one.

Scored at the end of this ledger.

## GATE 2 — two domains sharing no vocabulary, grepped three ways

| | domain A | domain B |
|---|---|---|
| word | `LIGHTVESSEL` | `SAWPIT` |
| columns | `station`, `lamp_hours`, `fog_signal_count`, `watch_shift` | `pit_id`, `plank_count`, `kerf_mm`, `sawyer_pair` |

`grep -riw` over `ledgers/`, `backend/tests/` and `backend/scripts/`: **0 hits
for every one of the eight tokens.** No token is shared between the two.

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, and no domain
word of mine in production code or in its comments.
