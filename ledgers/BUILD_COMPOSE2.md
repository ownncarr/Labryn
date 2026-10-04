# BUILD_COMPOSE2 — Agent B, harness architect, charter COMPOSE2

Seat files: `app/engines/partial_report.py`, `app/engines/conclude.py`,
`app/engines/run_ledger.py`, tests I create, `ledgers/BUILD_COMPOSE2.md`.
Start commit `f8be049`.

Predecessor: `ledgers/BUILD_COMPOSE.md`. It REFUSED a new composer with numbers
and that refusal stands here. It left two verbatim handovers; **this ledger
refutes half of the first one** (see Q1) and leaves the second alone.

## GATE 3 — three questions, my prediction for each, BEFORE any code

**Q1. Does the ANSWER slot need the foreign call-site change HANDOVER 1
specifies — a new `answer=` keyword on `build` plus a line in
`agent_loop.py`?**
Prediction: **NO — zero foreign lines.** `agent_loop.py:7453` calls
`run_graph.record_result` and `:7491` calls `partial_report.build`
*afterwards*, by its own comment, "because it reads the graph that call just
wrote". `record_result` writes `output:<run>` with `attrs["answer"]` in full
(`run_graph.py:1013-1016`), and `build` already loads that node into `out` via
`_output_attrs`. So slot one is already inside this module's own declared
source — the run graph — and HANDOVER 1's two-file shape collapses to one
file. I predict the handover's `agent_loop` half is unnecessary and its
`build(answer=...)` keyword is a second carrier for a fact already in hand.

**Q2. Does filling slot one by quoting that answer nest one harness document
inside another?**
Prediction: **YES, on exactly the partial doors.** `_finish_partial` sets
`result.answer` to `_partial_answer`'s own write-up, so on those runs the
output node's answer IS a harness document — FIELD_08 measured 38 of 133
answers in that shape. I predict a blind quote roughly doubles the narrative
on those runs and repeats its own measurement section verbatim, and that the
rule has to come from the RECORD (the stop reason the door filed), never from
matching the document's first line, because a first-line match is the
deny-list shape `api/workflows.py:54` already records costing a leak.

**Q3. What fraction of what a reader would hold from this module is machine
record rather than prose — an absolute filesystem path, a float carrying more
significant digits than any measurement has, or an internal engine name?**
Prediction: **all three present, the path on the majority.** `_established`
quotes graph node attrs, and FIELD_08's quote of the rival composer carries the
user's home directory twice, `effect_size: 3.1282314429180724`, and the module
name `data_engine` twice. I predict this module shares the first and third and
I will measure before writing a rule for any of them. **If a count is 0 I say
so and build nothing for it.**

Scored at the end of this ledger.

## GATE 2 — two fresh domains, no shared vocabulary

| | A | B |
|---|---|---|
| word | `OSIERBED` | `PACKHORSE` |
| columns | `bed_code`, `rod_length_mm`, `cutback_season`, `osier_variety` | `stage_id`, `load_weight_kg`, `drover_name`, `toll_paid` |

`grep -riw` over `ledgers/`, `backend/tests/` and `backend/scripts/`: **0 hits
for all ten tokens.** No token is shared between the two. (`SALTERN` 15 files,
`ROPEWALK` 17, `LIMEKILN` 9, `TURBARY` 9, `DOVECOTE` 10, `FULLING` 6,
`SALTMARSH` 4, `BOATHOUSE` 3 and `rod_length_cm` 1 were rejected on the same
grep; `rod_length_mm` replaced the last.)

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, and no domain
word of mine in production code **or in its comments**.

## BUDGET

Asserted at EQUALITY: `agent_loop.preamble_tokens(alpha_reachable) == 9_244`.
Nothing here touches a prompt, a schema property or a declared tool.
