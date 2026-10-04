# MILESTONE: TRUSTWORTHY RUN V1

The user's acceptance list, verbatim, with a verdict and the evidence for each.
**Building stops when this is green**; the user then runs five tasks of their own
(messy data, visualization, paper reproduction, persistence/reload audit, chatty
UX) and names the next fixes.

Verdicts are **MET** (evidence quoted), **MET-WITH-LIMIT** (met, and the limit
stated), **GAP** (measured, not met, owner named) or **IN FLIGHT** (a seat is
measuring it now). A criterion nobody has verified END TO END is not MET, however
confident the commit message was — that distinction is the whole point of this
file.

All corpus figures are read-only against the live store (274 projects / 291 runs
/ 426 steps / 557 messages / 4,004 run_nodes) and name the query that produced
them.

---

## 1. Wrong/missing file recovery works — **IN FLIGHT**

Landed: `3428746` files an absent named input as `unanswerable` rather than
`failed`, after FIELD_06 measured that **13 of 20 `ungrounded` runs answered the
question correctly** (a named file or column genuinely absent) and **all 20 were
filed `failed`** with advice to "check the dataset is attached and readable".
The user's own `_normalise_action_args` repairs near-miss argument shapes.

NOT YET VERIFIED END TO END: nobody has driven a task naming a non-existent file
and a task naming a near-miss path and said what the user holds. Assigned to the
Field Auditor.

## 2. Every run persists steps after restart — **MET**

    agent runs started after 2026-09-20 11:54 : 45
    ...of those with NO rows in `steps`        :  0

The historical hole is real and closed: 94 of 143 agent runs have no steps, and
**every one of them predates the writer landing**. The single boundary case,
`loop-962bc24aad`, started at `11:53:56` — inside the minute of the fix itself —
and is `failed`/`ungrounded`.

A refusal now also leaves a row (`e09795e`), which closed the narrower hole where
the loop's only `append_step` sat inside the executed-tool branch: **0 of 426
step rows carried `RefusedBeforeExecution`** before that.

LIMIT: "after restart" is asserted here as "the row is in SQLite", which is what
survives a restart. A true cross-process reload audit is the user's own fourth
task and is the better test.

## 3. Every grounded result has evidence ref — **GAP**

    runs with >=1 GROUNDED step (`groundingKind` set) : 193
    runs with >=1 `evidence` node in the run graph     :  42
    grounded runs with NO evidence node                : 158

Consistent with the standing measurement that **94.8% of runs resolve no evidence
ref at all**, and with a bare categorical answer producing ZERO claims — so the
slots are blindest on the family they were built for.

Owner: the RELEVANCE seat. Measure the denominator first: "grounded result" may
be a much smaller set than 193 runs suggests, and if so the honest deliverable is
the number plus a narrow fix rather than a sweep.

## 4. Every chart/result block becomes a durable artifact **or explicit artifact refusal** — **GAP, and the gap is the second half**

    runs with a REAL parseable result block, and whether `from_steps` yields:
        chat route    148 of 148  yield an artifact
        agent route     0 of  13  yield an artifact

    those agent runs' block-carrying steps, 33 of 33, all `run_python`:
        `groundingKind` ABSENT (legacy)        0
        `groundingKind` present and NULL      33

The first half is **MET and the apparent gap is refuted**: `groundingKind`
present-and-null is, in `store.is_admissible_step`'s own words, *"the guard doing
its job on a refused measurement"*. `_ground_sandbox_result` could not re-derive
those figures from the raw file. Nothing lost a stamp, and `from_steps` must keep
returning `[]` — rendering them re-creates the defect its docstring records
fixing once, *"a refused measurement arrived in the user's chat reply as a table
stamped `measured: true`"*.

The second half is the real gap: **a refused figure is SILENTLY absent.** Those
runs executed code, printed numbers, had the figures correctly refused, and the
panel is empty with no sentence. The count is derivable from steps that already
carry `groundingKind: null`, so it needs no new carrier. Owner: RELEVANCE.

MY OWN MEASUREMENT FAULT, recorded because it changed the number by 38%: the
first pass counted `stdout.count("<<<LABRYNN_RESULT>>>")` and reported 21 runs /
200 blocks. That marker appears in the harness's own INSTRUCTIONAL PROSE, so it
was a mention test. Parsing `RESULT_START…RESULT_END` spans that actually
`json.loads` gives 13 runs / 33 blocks.

## 5. Final answer contains no internal gate/adjudication text — **IN FLIGHT**

Machinery exists (`_gate_reply`, typed `parts`, and a reverted character-offset
defacement recorded in a comment). One named new risk: a refusal now persists a
step row, and `retriever._step_doc` sets `source = "measured" if stdout else
"llm"` — a refusal HAS stdout — so it can return through `recall` labelled
`[measured output]`. That is a leak into the MODEL's context, which is a
different and arguably worse thing than a leak to the user.

Owner: COMPOSE (builds), Field Auditor (independent trace). A deny-list scrubber
is the wrong shape and is forbidden: `api/workflows.py:54` records that a
deny-list is exactly how the previous leak happened.

## 6. Final answer is human-readable: answer → evidence → caveat → next step — **IN FLIGHT**

Newly SPECIFIED by the user as an ordered shape, which makes it testable without
judging prose. Note before anything is built: `partial_report` already composes a
four-section harness-authored document from the graph — WHAT WAS ESTABLISHED /
WHAT REMAINS OPEN / WHY IT STOPPED / NEXT ACTION, 2,388–7,104 characters on real
runs — and **no screen renders it**. The build may be a READER plus the missing
slot, not a new composer.

Owner: COMPOSE.

## 7. Long runs emit visible progress every tool/model step — **IN FLIGHT**

`_progress` exists on the chat route and there is an SSE stream. The bar is now
*every* tool/model step. Prior measurement: a 195-second model-decision wall
fired on `agent_loop` runs (29%, then 71%) and **0 of 60** times on the chat
route. Owner: Field Auditor.

## 8. Clarification answers resume the original task automatically — **MET**

    tests/test_the_route_reaches_the_clarify_engine.py
    tests/test_clarify_resumes_the_task_it_asked_about.py
    -> 29 passed

Landed `7aecb9b`: `ChatDto.answersClarify`, `clarify.resume` before
`understand()` and after the direct-chart early return (so a turn that never
reaches understanding cannot consume the pending record), `clarify.pending`
journalled after the reply. Before it, **0 rows anywhere in the store recorded
that a question had ever been asked.**

LIMIT: verified by the route-level regression, not by a human driving the UI. The
user's fifth task ("chatty UX") is the better test.

## 9. Pipeline CTA appears only after user success/satisfaction — **IN FLIGHT**

`isPipelineWorthy` gates on `gate.safe && gate.certifiable &&
blocking_count === 0 && claims_checked > 0 && stepCount >= 2`.

    gate rows passing that gate half: 8 of 134
    agent run outcomes: complete 70 / partial 38 / failed 35

THE RISK, and it is the criterion's real content: the CTA rests on
`certifiable`, and FIELD_07 established that flag is a ledger-consistency check
with **P(correct | certified) = 0.500** — it does not mean the user succeeded. A
run that measured the wrong subset certifies. "User success/satisfaction" is
`runs.status` / `stopped_reason` / whether the turn was refused, not the gate.
Owner: LADDER.

## 10. One end-to-end field task completes with persisted steps, artifact, readable answer, and clean gate state — **NOT STARTED**

The integration proof, and the one criterion no unit test can stand in for.
Owner: Field Auditor. It must be ONE real task, driven live, with all four facts
checked and quoted.

---

## SCORE AS OF THIS COMMIT

    MET            3   (2, 8, and the first half of 4)
    GAP            2   (3, and the second half of 4)
    IN FLIGHT      4   (1, 5, 6, 7, 9)
    NOT STARTED    1   (10)

**We are not allowed to stop yet.** Three criteria have evidence; the rest are
either measured gaps with owners or unverified. A criterion is not MET because a
commit message said so.
