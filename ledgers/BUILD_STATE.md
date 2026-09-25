# BUILD_STATE — AGENT 2, HARNESS ARCHITECT (2026-09-25). The STATE charter.

Files owned: `app/engines/run_ledger.py`, `app/engines/partial_report.py`,
`app/engines/recovery.py`, `ledgers/BUILD_STATE.md`, the tests I create.

HEAD at start **`d73dfd0`**. This section — PART 0 — is committed **before a
line of `app/` is edited**, as Gate 3 requires.

---

# PART 0 — GATE 3, WRITTEN BEFORE THE CODE

Three questions the build must answer, and the ship condition, pre-registered.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Yes, and neither report contains a benchmark noun.

**The analyst whose run was stopped.** Her run called one tool four times, the
harness refused the fourth as futile, and the run ended. The reply says the run
stopped because "rerunning the same tool call will not add evidence" and the
report's NEXT ACTION says the harness has none. **At that same instant the
harness had enumerated, from its own capability registry, one to three other
routes** — including a different tool named by the refused tool's OWN
registration — and printed them into a step observation that died with the run.
The bug she files is *"it told me to give up on a question it had just worked
out how to answer."*

**The user who asks the next chat turn what happened.** `render_run_status` is
composed into every non-small-talk chat turn (`api/projects.py:3290`). It prints
status, step counts, plan counts, hypothesis counts and the run's error. It does
not print that the run was stopped with routes still open, so the next turn
proposes the same dead tool.

Both reports are about a property of the code — a computed fact with no reader —
not about a sample, so the frequency rule does not have to carry them. The
frequency is reported anyway, in Part II.

## Question 2 — what does this still REFUSE?

* **It refuses the seventh vocabulary.** The charter's six states are a
  HYPOTHESIS. Part I maps them onto what is already recorded; the finding
  decides whether an enum is written at all, and the pre-registered answer is
  that a state carrier with no brancher is this codebase's dominant defect
  wearing a new hat.
* **It refuses to re-derive an option set.** Anything this build reports about
  routes is QUOTED from the one enumeration `recovery.next_options` already
  made and `agent_loop` already filed. A second computation would be a second
  opinion, and the two would disagree first on the run that mattered.
* **It refuses to widen the tool surface.** No new tool, no new
  `ACTION_SCHEMA` property, no prompt token in the alpha preamble. A test
  asserts the preamble still measures EXACTLY 9,244.
* **It refuses to ship an inert engine.** Anything that would need a caller in
  a file I do not own is written out verbatim AND carries an
  `xfail(strict=True)` test that fails the day the other half lands.
* **It refuses to widen the `what_is_actually_there` root guard.** A relative
  path with no root once walked the process CWD and listed `.env`; a wider
  guard broke 8 real tests. Neither widened nor narrowed.

## Question 3 — would this exist if the model were better?

Yes. A perfect model cannot read a tuple the harness computed and discarded.
Every route in `Recovery.options` comes from the capability registry, the input
schemas and the workspace listing; none was proposed by a model, and the reader
that was missing is a harness reader. Nothing in this build calls a model, and
nothing in it asks the model to report its own state — which is also the budget
answer, because the headroom is 36 tokens.

## THE SHIP CONDITION, PRE-REGISTERED

The build ships only if all three hold:

1. the routes it discloses are read from a field the harness already writes
   (`Step.options` -> `steps.payload.agentAction.options`), with **zero**
   re-derivation in my files;
2. the disclosure reaches a reader that is wired TODAY, named with its file and
   line, not a route insertion written into this ledger;
3. it is symmetric over two invented domains sharing no vocabulary, and the
   full suite's red set is byte-identical to the baseline I derive myself at
   `d73dfd0`.

If (1) cannot be met — if the fact is not on the record anywhere my files can
read — the build is REFUSED and the measurement is the deliverable.
