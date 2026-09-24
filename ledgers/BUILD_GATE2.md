# BUILD_GATE2 — the gate certified the claim the writer withdrew

AGENT 2 (harness architect), 2026-09-25. Base `c2231db` on `main`.
File owned: `app/engines/antihallucination.py`.

**GATE 3 IS COMMITTED FIRST, BEFORE ANY CODE**, per LOOP.md. It is written here
rather than appended to `ARCH.md` because `ARCH.md` is a shared file and another
builder is live in this tree; nothing else about the gate changes.

---

## ONE OR THREE — SETTLED BY EXECUTION, BEFORE THE QUESTIONS

Reproduced first, deterministically, no model, on the live tree at `c2231db`:

**F2.** `check("I could not determine the totals from the available data.", ledger)`
-> `safe=True certifiable=True vacuous=False confidence=1.0`, one verdict:

    causal 'determine'  GROUNDED  "causal wording is negated by 'not', so it
                                   asserts no causal finding"   supporting_ref=None

**F3.** `check(<dabstep-5's filed PARTIAL RESULT>, <dabstep-5's own ledger>)`
-> `safe=False certifiable=False confidence=0.0`, 49 claims, 2 blocking, and the
three non-grounded verdicts FIELD_01 quotes, verbatim, including
`numeric '0,1,2023,2023,2023'`.

**F1b.** `grep -n "contract" app/engines/antihallucination.py` -> **one hit, in a
comment about something else.** The answer gate has never been shown the
objective contract and cannot read one. `objective.violations` lives in
`objective.py`, called from `agent_loop.py:6903` — two files this round is
forbidden to touch.

### They are THREE, and the proof is that the two fixes do not touch each other

* the F2 fix only ever REMOVES a certification. Every partial report in the
  corpus is already `certifiable=False` with blocking verdicts, so it cannot
  reach F3.
* the F3 fix only ever removes a NUMERIC claim. F2's sentence contains no digit,
  so it cannot reach F2.
* F1b is neither: the certifications in FIELD_01's F1 trace rest on claims that
  DID reach recorded evidence. They are grounded and IRRELEVANT, and relevance
  is a question about the contract, which this file does not hold.

Executed both ways after the build; both invariances asserted in the suite.

**One SHAPE, three organs: a verdict whose value is fixed before the evidence is
consulted.** F2 certifies without looking; F3's unreadable numeric blocks without
looking. Same disease, opposite sign, different organ, disjoint fixes.

---

## GATE 3 — THE THREE QUESTIONS

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**F2 — yes, and it is the worst bug a verifier can have.** An analyst asks for
hours by project for last month. The product computes the table, then replies
"I could not determine the totals from the available data" — and stamps the
reply *fully verified, confidence 1.0*. The user has no way to tell that badge
from the one on a correct answer. The six recorded runs this changes are named
below and not one of them is a benchmark artefact of the kind Gate 1 bans;
`field-c2-refuse` is an invented sales-rep workspace and `field-paper-local` is
a paper reproduction.

**F3 — yes.** An analyst's long job times out. The product shows the table it
managed to measure and stamps its own honest fallback "2 unsupported claims —
not safe". The specific defect fixed here is author-independent: 26 runs in the
corpus carry it and `blade-boxes`, `blade-mortgage` and `kilnless-yard` are
MODEL-written answers that pasted a table, not harness reports.

**F1b — a user would file it, and not against this file.** "It answered a
different question and called it verified" is a real complaint; the gate's
answer to it is that nothing in the text was unsupported, which is true. The
missing check is objective-vs-answer, and it needs the contract.

### Q2 — What does this still REFUSE?

**F2.** Everything it refuses today, unchanged — a negated causal verb still does
not BLOCK, so a correct limitation ("nothing here establishes that tickets cause
churn") is still not an error, and an answer that also traces a real figure still
certifies with the negation beside it. 11 of the 17 corpus runs that carry a
negation-grounded verdict AND certify keep certifying. What it newly refuses is
exactly one thing: **a text whose only traced claim is one the writer withdrew.**
`field_t4h`, the correct unanswerable, certifies on two NUMERIC claims that
matched a recorded observation — verified by execution, unchanged.

**F3.** Every figure the module can read is still extracted, still judged, still
blocks. What is no longer filed as a numeric claim is a token `_normalize_number`
returns `None` for — which `_is_grounded_number` can never match, so its verdict
was UNGROUNDED before the evidence was looked at. Measured: **87 such claims in
the corpus, 87 of them blocking, 0 of them ever grounded.**

### Q3 — Would this exist if the model were better?

**F2 — no.** A better model writes better refusals; the gate would certify those
the same way, on the same withdrawn verb. This is the gate reading its own
verdict wrong.

**F3 — no.** A perfect model still quotes a table, and a comma-joined record row
is not a number in any model's English.

---

## WHAT IS REFUSED

**F1b — REFUSED, and the reason is that the gate cannot see the thing.** Named
here so it is not silently dropped, and the shape of the fix is recorded for
whoever owns `objective.py`.
