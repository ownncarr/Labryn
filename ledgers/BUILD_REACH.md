# BUILD_REACH.md — an engine that cannot be reached is not shipped

AGENT 2 — HARNESS ARCHITECT, charter **REACH**, round 2, 2026-09-30.
Start commit: `a8e8885`.

The charter: seven of the ten audited critique items are one defect — an engine
is built, is correct, and **nothing in production calls it**. A human found
every one by reading code. The ask is a GUARD, not a fix.

---

## GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY CODE

*(Written and committed before the measurement script existed. It is first in
the file because it was first in time.)*

### 1. Does a transitive definition put the seven named inert engines in the set — and does the existing guard miss them?

`tests/test_reachability.py::test_the_engines_carry_no_unreferenced_public_function`
already exists and is GREEN. Its definition of reached is
`corpus.count(name) <= 1` over `app/` **plus `tests/`** — a substring count. So
it can only catch a symbol named literally nowhere. Every one of the seven
(`recovery.exhausted`, `objective.parse(context=)`, `clarify.resume`,
`run_graph.obligations`, `open_questions`, typed `parts`, `partial_report`)
is named in its own test suite, so all seven pass it.

The charter's crude scan (no `name(` call, no `.name`, anywhere in `app/`)
returns **138**, which is a different and stricter reading.

**The question:** under a definition I would defend — transitive reachability
from real production entry points, computed structurally, not by substring —
how many public engine symbols survive, and **do the named seven land in that
set?** If they do not, my definition is not measuring the defect the audit
measured, and the number is worthless however small it is. This is the
falsification test and it comes first.

### 2. Is the surviving number small enough to ratchet, or is a ratchet noise?

The existing test's own docstring records the failure mode as a measured
quantity: tightening to exclude test-only callers "would make this fail on 115
symbols the day it was written", and "a check that fires on hundreds of healthy
symbols is a check somebody switches off". `LOOP.md` says the same: **a guard
that cries wolf is deleted by the next person it annoys.**

**The question:** what is the honest count, and is the allowlist it would
require a RECORD of understood backlog or a fig leaf so large that a new
offender is invisible inside it? If the honest set is so large that the
allowlist is longer than the engines directory, the answer is to REFUSE and
report the number. If it is so small that nothing real is at stake, the answer
is also to refuse. I do not know which of the three outcomes this is.

### 3. On a new offender, does the guard NAME it, and on the untouched tree does it go green with zero edits?

Mutation test, per Standing Order 6: add a deliberately-unreached public
function to a scratch copy of an engine and prove the guard fails naming
`file::symbol` — a count alone says something broke, a name says what. Then
delete it and verify the tree is byte-identical.

The second half matters as much: the guard must be green on `a8e8885` with an
allowlist I did not tune until it went green. **An allowlist edited until the
test passes is the most dangerous edit in this repository** (Standing Order 6).
So the allowlist is generated ONCE from the measurement, committed with its
count, and every subsequent change to it has to be argued.

---

*(Everything below this line was written after the measurement.)*
