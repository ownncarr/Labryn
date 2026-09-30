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

---

## THE MEASUREMENT

### What "reachable" means here, and why the obvious definitions are wrong

**The loose one, already in the tree.** `test_reachability.py::test_the_engines_carry_no_unreferenced_public_function`
asks `corpus.count(name) <= 1` over `app/` **plus `tests/`**. It is green at
`a8e8885`, and it is green on **every one of the 41 symbols this build finds**.
It cannot be otherwise: a symbol passes the moment its own unit test mentions
it, and the seven inert engines the audit named were all test-covered. That
check answers "is this named anywhere"; the defect is "does anything RUN it".

**The crude strict one, from the charter.** No `name(` call and no `.name`
anywhere in `app/` returns **138**. It over-counts: it cannot see a function
reached only through its own module, a lazy re-export, or a registry.

**The one I would defend.** A **transitive name closure over `app/` alone**,
seeded where control really enters, with references resolved **through each
file's imports** rather than by bare name:

* seeds: every module-level statement in `app/`; every DECORATED def (a route
  handler's caller is not in this repository); every method of a class that has
  BASES (`visit_Name` is dispatched by the stdlib's visitor from a table no
  scan here can read);
* an edge from a reached symbol to every symbol its body names;
* **tests are not in the corpus.** That is the entire difference from the
  existing check, and it is the point: a test is evidence that a symbol is
  deliberately public, never evidence that anything reaches it.

### Import resolution is not a refinement - it is the measurement

The first version of this scan matched names, not modules. It reported **32**
unreached symbols and **`recovery::exhausted` was not among them** - the exact
function the ROADMAP audit names as having zero production callers.

    app/engines/discover.py:581   def exhausted(hypotheses, proposals)   <- called
                                    every run from orchestrator.py:443, :1075
    app/engines/recovery.py:1530  def exhausted(ledger)                  <- called
                                    by nothing

Two public functions, one name. A name-level scan says both are alive. A ratchet
built on it would have been a permanent green light over its own headline case.
Resolving `discovery.exhausted` through `from app.engines import discover as
discovery` tells them apart; nothing cheaper does.

One more thing had to change for the same reason. String literals were counted
as references, to catch `capabilities.py` dispatching with
`module="app.engines.deep"`. The literal `"exhausted"` appears in `discover.py`
as a *report field value* - data, not a call - and that alone resurrected
`recovery::exhausted`. String literals now count only when they name a module,
**except inside an `__init__.py`**, which is where lazy re-export tables live:
`app/engines/__init__.py` maps seventeen public names to their modules in
strings and PEP 562 resolves them on attribute access. That one exception is
what keeps `VerificationEngine` and the whole re-export set off the list,
correctly.

### The honest number

| definition | unreached | why not this one |
|---|---|---|
| named anywhere in `app/` + `tests/` (the existing guard) | **0** | a unit test is not a caller |
| charter's crude AST scan | **138** | blind to same-module, re-export, registry |
| name-level closure, production only | 32 | cannot tell two `exhausted()` apart |
| + import resolution, strings only for modules | 55 | re-export tables read as dead |
| + `__init__.py` strings, minus modules already exempt whole | **41** | **this one** |

**1,127 public engine symbols in scope, 41 unreached - 3.6%.**

(Counted with the committed scanner itself, not with the throwaway that
produced the 138. The first draft of this line said 1,270 / 3.2%, carried over
from a scan whose scope included methods of based classes and the seven
exempted modules -- the precise defect `test_api_surface_counts.py` exists to
catch, committed here for about ten minutes.)

Minus the seven modules `test_reachability.UNIMPORTED_ENGINES` already exempts
whole with argued reasons (`baselines`, `families`, `environment`, `formalize`,
`pipeline_fragments`, `fragment_runtime`, `migrate_jsonl`) - that set is
**imported**, not duplicated, so those reasons stay in one place.

### Is the 41 real?

Ten sampled by hand against the tree at `a8e8885`; **ten had no call site.**
`graph::Graph.subgraph` is called - from inside `graph::Graph.reaches`, which
is itself on the list, so the pair is one dead cluster and the closure was
right to report both. A single grep of `scripts/`, `evals/` and the four
`_dab*` runners for all 41 leaf names returned **one hit, and it was a local
function of `grade.py` with the same name** - so "the caller is a human door",
the reason that legitimately exempts `baselines` and `families`, is available
to none of these 41.

Direction of error is deliberate. An attribute the scan cannot resolve
(`obj.fetch()`, an inherited `self.fetch()`) marks **every** `fetch` in the
tree reached. So the scan **under**-reports. Everything it names is a finding;
what it misses is the price of not crying wolf.

### The four the audit named that are NOT on the list, and that is the point

`objective.parse`, `clarify.resume`, `clarify.pending` and
`run_graph.obligations` were all inert when the audit measured them and are all
**wired now** (`b303f24`, `api/projects.py:3001` and `:3471`, and the finish
door in `a8e8885`). The scan agrees with the repository's own history without
being told about it, which is the closest thing to a calibration this has.
`open_questions`, `parts` and `partial_report` are payload FIELDS, not
functions; a function-level guard is silent about them and says so rather than
pretending coverage.

---

## THE BACK-TEST: would it have caught them?

Asserting a guard would have caught a past defect is free. This was run. The
committed scanner was copied into detached worktrees at two historical commits
and pointed at the `app/` of that day.

    7aecb9b^  ("The clarify engine is reachable from a real turn" MINUS ONE)
              43 unreached, and two of them are
              **clarify::resume**  and  clarify::format_answer

`clarify.resume` is one of the seven the audit names -- *"complete and inert;
0 rows in the store"*. On the day before it was wired, this guard names it. The
next commit's title is the fix. Nobody had to read the file.

    b303f24^  ("The model that writes the answer is told what the answer has
              to be" MINUS ONE)
              41 unreached, of which **recovery::exhausted**

Same 41 as today: `recovery::exhausted` has been on this list across at least
that span, and is still on it.

### And the five it would NOT have caught, which matters more

At `b303f24^`, **`objective.parse` had a production caller**
(`agent_loop.py:5598`) and `clarify.pending` had one (`api/projects.py:3466`).
Both were in the audit's seven. A caller graph says they are reached, and a
caller graph is right: the defect was never *"nothing calls it"*, it was
**"the CHAT route does not call it"** -- 0 contracts filed from one of two
doors while the other door filed them all run.

So the honest scorecard of this guard against its own charter is **two of
seven**:

| the audit's finding | shape | this guard |
|---|---|---|
| `recovery.exhausted` -- zero production callers | nothing calls it | **names it** |
| `clarify.resume` / `pending` -- complete and inert | nothing calls it | **named it at `7aecb9b^`** |
| `objective.parse` -- 0 of 291 from the chat route | one route of two | blind |
| `run_graph.obligations` -- read by 3 surfaces, not the finish door | one reader missing | blind |
| `open_questions` -- rendered to chat, invisible to the loop | a FIELD, not a symbol | blind |
| typed `parts` / `partial_report` | FIELDS | blind |

Saying this out loud is the deliverable's honesty condition. A guard advertised
as closing "the root cause behind seven items" would be believed, would be
green, and the next route-coverage gap would ship under it. **It closes the
`nothing calls it` half.** The `one route of two calls it` half needs a
different instrument -- per-route coverage against the live corpus, which is a
measurement of runs and not of source, and is not this build.

---

## WHAT WAS BUILT

`backend/tests/test_an_engine_that_cannot_be_reached_is_not_shipped.py`, seven
tests, ~15s. One file; the backlog lives in it as a dict because a second file
would be a second place to look.

**The ratchet** - `test_no_new_engine_symbol_is_shipped_with_nothing_to_reach_it`
compares the scan against `BACKLOG` and fails **naming `module::symbol`**. Names,
not a count: a count says something broke and is satisfied by deleting one dead
function while adding another; a name says what, and the message says what the
three ways out are.

**The non-vacuity half** - `test_the_backlog_does_not_outlive_what_it_records`
fails when an entry is no longer unreached. Without it the list rots into a fig
leaf, and the bigger it gets the better it hides the next real one. Clearing a
symbol forces its line out.

**The anti-vacuity half** - `test_the_scan_is_not_vacuous` fails on an empty
result (a broken scan is indistinguishable from a healthy tree) and on >200 (a
scan that has lost resolution reports the tree, not the defect).

### The design decisions, with the reasons

**Test-only callers do NOT count as reachable.** This is the whole build. The
existing guard counts them and therefore catches nothing. The cost is that
deliberately-public API lands on the list (`retriever`'s four methods), and the
`BACKLOG` is where that cost is paid - once, visibly, with a tag.

**Who may add a line, and on what.** Each entry carries `AUDITED` (named in the
ROADMAP audit as built-and-inert), `VERIFIED` (hand-grepped, no call site
anywhere including the human doors) or `SIBLING` (its only caller is another
entry). The rule written into the file: **"it has a test" is not a route** -
that is exactly the excuse that let seven inert engines ship. An engine whose
wiring belongs to a file you do not own takes the handover the brief already
prescribes: the branch verbatim in your ledger plus a strict xfail.

**Cry-wolf budget.** `LOOP.md`: a guard that cries wolf is deleted by the next
person it annoys. The existing test's own docstring puts a number on it -
tightening to exclude test-only callers "would make this fail on 115 symbols".
It fires on 41, every one hand-checkable, and it under-reports by construction.
A new engine that is legitimately unwired costs its author one line and one
tag, which is less than the ledger entry they are already writing.

---

## GATE 3 - DID THE QUESTIONS PREDICT THE BUILD?

**Q1 - does the definition catch the named seven?** It predicted the right risk
and caught the build's one near-fatal error. The first definition I wrote
**missed `recovery::exhausted`**, which would have shipped a ratchet that was
green over its own reason for existing. The question is why that was found in
an hour rather than after it was committed. Four of the seven turned out to be
wired already and the scan agreed without being told - unplanned, and the best
evidence here that the definition tracks the thing.

**Q2 - ratchet or noise?** It predicted a three-way outcome (too many / too few
/ usable) and the answer was the middle one, 41. What it did not predict is
that the most valuable single number would be **0** - the count the existing
guard reports on the same 41 symbols. The case for building at all is that gap,
not the 41.

**Q3 - names it, and green with no tuning?** Yes to both, and the discipline it
imposed mattered: `BACKLOG` was generated once from the scan and never edited
to get green. The mutation test grew past what the question asked, to both
directions - an unreached probe is named, and **the same probe with one real
call site goes green**, which is the half that proves the guard is not simply
allergic to new code.

---

## MUTATION TEST

Detached worktree at `a8e8885` under `%TEMP%` (Standing Order 3/4 - nothing
stashed, nothing restored in the main tree).

    guard on the untouched tree                      7 passed
    + dead `purfling_unreached_probe` in modes.py    1 failed, 6 passed:
        "public engine symbol(s) no production path reaches:
         ['modes::purfling_unreached_probe']"
    + the same probe WITH a real call site           7 passed
    both reverted -> `git status --short` clean, `git diff HEAD` empty

The two synthetic-tree tests make the mutation permanent, on **two domains
sharing no vocabulary** (Gate 2): a tidepool package (`anemone`, `barnacle`,
`tidepool`) and a luthier package (`soundpost`, `fretboard`, `purfling`). Both
vocabularies grepped against `ledgers/` and `backend/tests/` at `a8e8885` -
**zero files each**. The second pair reproduces the two-`exhausted()` collision
in miniature: a twin of the same public name in another module must land on the
list while the called one does not, which a name-level scan cannot do at all.
A guard proved only against the tree it was tuned on is a guard tuned until it
went green.

## WHAT I REFUSED

**A ratchet on the charter's 138.** That number is not a property of the tree,
it is a property of a scan that cannot see same-module calls or re-exports.
Committing it as backlog would have written ~97 false findings into the
repository as though they were understood.

**Counting instead of naming**, and **a second allowlist file.** The seven
module-level exemptions are imported from `test_reachability.py` rather than
copied; a copied reason is the duplicate-fact defect this codebase keeps paying
for.

**Wiring anything.** `app/` is read-only to this charter and the whole point is
that the guard finds these, not that I do. The 41 are recorded, tagged and now
un-ignorable, which is the deliverable. Whether `recovery::exhausted` should be
called by the futile door is a SOURCE decision and belongs to that seat.
