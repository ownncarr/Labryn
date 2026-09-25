# BUILD_TOUCHED — touched is not measured

AGENT 2 (harness architect). File owned: `app/engines/agent_loop.py`.
Item: FIELD_02 **C1** / BUILD_GATE2 **§1**, refused there because
`agent_loop.py` was not that agent's file. It is mine.

**GATE 3 IS COMMITTED FIRST, BEFORE ANY CODE**, per `LOOP.md`. It is written
here rather than appended to `ARCH.md` because `ARCH.md` is shared and two
other builders are live in this tree right now.

---

## THE DEFECT, RESTATED FROM THE TRACE

`AgentLoop._run_terms` builds the term bag `objective.check` decides coverage
on. It has three sources: step arguments, tool names, and
`ledger.known_columns()`. The third one makes a dataset PROFILE count as USE:
the harness enumerates every column of every file it profiles, so a run that
measured one column clears the coverage slot for all of them.

Measured on the recorded corpus (re-derived below, not inherited): a run whose
contract said *sum one column by another for one month* and whose steps
t-tested a third column against a fourth over every row came back with its
subject, its filter and its grouping all **satisfied**, and the gate certified
the answer at confidence 1.0.

---

## GATE 3 — THE THREE QUESTIONS

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**Yes, and it is the one complaint the coverage half exists to answer.**

An analyst asks for hours by project for last month, over half a day only. The
product profiles the timesheet, then runs a correlation between two other
columns, and reports it. The objective checker says the run touched "project",
touched "hours" and touched the filter field — because the profile listed all
three — so the only finding raised is cosmetic, and the answer gate, which
owns grounding and not relevance, certifies every figure because every figure
really was measured. **The user gets a confident, cited, verified answer to a
question they did not ask, and no field on the report distinguishes it from a
correct one.**

The mechanism has no benchmark in it: *a survey of a file is not a use of its
columns* is true of every dataset any user will ever attach.

### Q2 — What does this still REFUSE, and what does it newly refuse?

It still refuses everything it refuses today: a contract field the run never
named in any argument is still VIOLATED, a run with no terms at all still
degrades to UNCHECKED rather than to false alarms, and a subject the ANSWER
names is still satisfied through the answer pool — which is the protection
that keeps a correct report from being accused.

What it newly refuses is exactly one thing: **a coverage slot whose only
evidence was that some file this run opened happens to have a column by that
name.**

### Q3 — Would this exist if the model were better?

**No.** A better model picks better tools; it does not change what the harness
counts as evidence that a tool was used. The term bag is assembled by the
harness after the run, from the harness's own record. This is the harness
grading its own homework with the answer key face up.

---

## WHAT COULD GO WRONG, NAMED BEFORE IT IS MEASURED

This trades a false SATISFIED for a possible false VIOLATED, and in this
codebase a false positive is worse than a miss — the standing bars are zero
false positives over 230–268 runs. The failure shape to hunt is:

> **a run that correctly measures a column it names in no step argument.**

If that shape exists on healthy runs, deleting the source cries wolf on a
correct answer and must not ship. The measurement is pre-registered here:

1. every recorded run-unit that filed a **parsed** objective contract;
2. the run's real `known_columns()`, taken from the persisted ledger where one
   exists for that run id and reconstructed from the run's own observations
   otherwise, with the reconstruction **validated against the persisted ledger
   on every unit where both exist**;
3. `objective.check` run twice per unit, contract and answer held fixed, only
   the term bag varying;
4. every moving slot named, and split by whether the run **finished and
   answered** or stopped early.

**The ship condition, fixed before the numbers are seen: zero
satisfied→VIOLATED on a run that finished and answered, other than a run whose
answer is off-target.** An UNCHECKED is a miss and is allowed.

## THE SECOND QUESTION, ALSO PRE-REGISTERED

"Delete the source" may be too blunt. The alternative is to keep the columns
recorded by a tool that OPERATED on data and drop only the ones recorded by a
tool that CATALOGUED a file. That is decidable by execution: split every
column the ledger would hold by the recording site, and ask of each whether
the run also named it in a step argument. **If the operating sites contribute
nothing the arguments do not already carry, the narrower rule is a no-op and
the deletion is the honest fix.** Either answer ships; the execution picks.

## GATE 2 — THE TWO DOMAINS

`herbarium` and `bookbindery`. Neither token appears anywhere in `ledgers/` or
`backend/tests/` at this commit, and they share no vocabulary with each other:
pressed specimens on sheets against folded signatures in gatherings.
