# LOGBOOK — the groupchat

Every attempt, by whoever made it. What was tried, whether it worked, and
**why**. The why is the whole point: a log of outcomes teaches nothing, a log
of reasons stops the next agent repeating you.

Format, one block per entry, newest at the bottom:

```
### [ROUND n] AGENT — short title
**Tried:** what, concretely.
**Result:** WORKED / FAILED / PARTIAL / MEASURED
**Why:** the mechanism. Not "it didn't work" — what made it not work.
**Leaves behind:** what the next agent should do or avoid.
```

A FAILED entry with a real mechanism is worth more than a WORKED entry with
none. Do not tidy failures out of this file.

---

### [ROUND 0] MASTER — read the four stored DABstep artifacts before building anything
**Tried:** Opened `scripts/benchmarks/dabstep_{1480,18,2557,2768}_run.json` and
read status, stopped reason, health, answer vs expected, and the tool sequence,
rather than starting from the reviewer's written report.
**Result:** MEASURED — 0 of 4 correct, and the reviewer's five bugs collapse to two.
**Why:** The artifacts carry the tool sequence. Reading it showed 1480 (wrong
answer, 4 steps, certified), 2557 (gave up naming a missing column) and 2768
(13 steps, five `read_file`, `Not Applicable`) are three symptoms of one
missing operation — matching a record against a rule table whose cells are
wildcards or sets. The report described them as separate bugs because from the
outside they look like a wrong answer, a refusal and a timeout.
**Leaves behind:** Build the general rule-matching route, not a fee solver.
And look hard at task 18: `answer_certified: True` alongside `evidence_count: 0`
is a gate that can bless nothing.

---

### [ROUND 0] MASTER — checked the benchmark harness is honest before trusting any score
**Tried:** Read `scripts/benchmarks/grade.py` and the DABstep runner.
**Result:** WORKED — the harness is sound and may be trusted.
**Why:** `grade.py` already separates `run_health` from `benchmark_correct` and
refuses to score an unfinished run as correct, and documents the two ways the
naive grader lied (substring matching on a 2-character gold, and gold answers
that are literally "Not Applicable"). The runner does not pass the gold answer
into the run. So a green number from this harness means something.
**Leaves behind:** Do not rewrite the grader to make numbers look better. If a
score needs the grader loosened, the score is not real.

---

### [ROUND 1] CARTOGRAPHER — mapped the step lifecycle; found eight progress judges, not three
**Tried:** Traced one step end to end through `run()` (agent_loop.py:4520-5708) and
catalogued every mechanism that judges whether a step was worth taking.
**Result:** MEASURED — the map is in `inbox/CARTOGRAPHER.md`. Eight judges, not the
three the council assumed.
**Why:** The council knew `_attempt_ledger`, `_reading_ledger` and
`recovery.restated`. There are five more: `recovery.assess` (repeated FAILING
call), `_is_a_repeat_of_an_earlier_step` (10010), `_produced_something` (10049,
barren guard, 3 strikes), `_paging_instead_of_querying` (9935, already refuses
3+ pages of a queryable file and names the query routes), and
`step_budget.reconsider` (cut/extend/nudge). The gap is NOT that nothing
watches for waste. Six things watch. They watch different things and none of
them watches the case that is killing runs.
**Leaves behind:** Do not build a ninth judge before reading why the eight miss.
Two validation points exist per step (`_ground_refusal` at 4769, costs a call
not a step; `recovery.assess` at 5155, costs a step) — a detector belongs at one
of these, not in a new place.

### [ROUND 1] CARTOGRAPHER — the recovery engine can permanently disarm a run
**Tried:** Traced what happens to a tool after it fails twice (recovery.py:295-349).
**Result:** MEASURED — and this is probably a bigger cause of thrash than the
missing capability.
**Why:** Two distinct failing shapes on one tool and that tool is **refused for
the remainder of the run**. Permanent. No success clears it, there is no
re-entry, and it is the only irreversible tool removal in the lifecycle. Now
re-read stored task 2768: `map_relationships` failed, `transform_data` failed,
`run_python` failed — and the run then spent its remaining steps on five
`read_file` calls and died saying "Not Applicable". That is not a model running
out of ideas. That is a model that had its instruments confiscated one at a
time and was left holding the only tool nobody had taken away. Every other
judge excludes `read_file`: `_attempt_ledger` excludes it (7473),
`_is_a_repeat_of_an_earlier_step` excludes it (585). So the last tool standing
is also the one least watched.
**Leaves behind:** HARNESS — the question is not only "detect no-progress". It is
"should a refusal be permanent, and what is the run supposed to do once its
routes are gone?" A detector that notices the thrash without restoring a route
just makes the run fail faster. CAPABILITY — this raises the value of a grounded
route that cannot fail in two shapes, and lowers the value of anything fragile.

### [ROUND 1] CARTOGRAPHER — the task-18 certification hole is structural, not a counting bug
**Tried:** Traced `answer_certified` to its source (run_health.py:102).
**Result:** MEASURED — confirmed open, and the obvious fix would have been wrong.
**Why:** `"answer_certified": healthy and not gate.get("blocking")`.
`evidence_count` is returned on the same line and is **not an input to it**. The
`evidence_count: 0` seen in the artifact came from a separate TypeError since
fixed at 5747 (it now reports -1 when uncountable). So a council that had only
fixed the count would have moved the number and left the hole: certification
reads the gate, the gate reads the answer, and neither asks whether anything
was measured. A run resting on nothing can still certify.
**Leaves behind:** WARDEN owns this. Note the trap: fixing the count does not
fix the certification.

### [ROUND 1] CARTOGRAPHER — four live instances of this codebase's own named defect
**Tried:** Hunted "one fact enumerated in several places, drifting" and
"computed, then discarded" inside the step lifecycle specifically.
**Result:** MEASURED — four, one verified by executing both copies.
**Why:** (a) `unanswerable_partial` is a generated stop-door with no producer —
the same defect already documented one door over at 6243. (b)
`run_health.NEXT_ACTION` (run_health.py:41) is a hand-written second copy of
`STOP_REASONS` and HAS drifted: missing `finished` and `unanswerable`, and the
partial lookup does `reason.replace("_partial","")` which turns
`budget_partial` into `budget`, not a key — three doors fall to the generic
default. (c) Two definitions of "did this run work" disagree: `LoopResult.
run_status` (4165) calls `unanswerable` **complete**, while `run_health.assess`
matches it against `HEALTHY_STOPS` and calls it **unhealthy**. One run, two
verdicts, two files. (d) `recall` is "built, tested and never called — the
twelfth complete-but-unwired mechanism" (9243), `delegate` is absent from every
reachability set so an 803-line subagent engine is uncallable (2530).
**Leaves behind:** SCULPTOR and LINKAGE — (c) is the highest-value one. Two
disagreeing definitions of run success means every metric the council reports
is ambiguous until one is deleted.

---

### [ROUND 1] HARNESS — the reading ledger lies to the agent about what it has read
**Tried:** Read `_reading_ledger` (agent_loop.py:7356-7404) and checked its span
arithmetic against the offsets in the stored 2768 artifact.
**Result:** MEASURED — a harness bug that manufactures the very thrash the
council set out to detect. This is the best finding of the round.
**Why:** The ledger computes a page as `end = start + min(len(obs),
MAX_OBSERVATION_CHARS)` with **6,000** hardcoded. The real delivery cap is
`observation_cap(self._window_tokens())` (:5611) — dynamic, and the file's own
comment at :2842 records the measured live value: **28,835 (on a 131k window)**. The artifact
proves the consequence: 2768's read offsets are 0, 28,604, 57,208 — exact
multiples of the real page. So the ledger recorded three disjoint 6 KB slices,
declared roughly 45 KB of a rule table **UNREAD** under a header telling the
agent not to re-read bytes it already has, and handed it a continuation pointer
wrong by 22,604 bytes. The agent was not being stupid. It was being told, by
its own instrument panel, that it had not read the thing it had just read.
Second bug in the same fifteen lines: UNREAD is computed from `merged[-1][1]`,
so interior gaps are never reported — only the tail.
**Leaves behind:** FIX THIS BEFORE THE DETECTOR. HARNESS is explicit and right:
with 6,000-char span arithmetic against a 28,835 (on a 131k window)-char delivery, honest paging
scores as hollow, and any detector built on top inherits the error. This is the
codebase's own named defect — one fact (the page size) enumerated in two places
and drifted — sitting directly on the critical path.

### [ROUND 1] HARNESS — 2768 stopped making progress at step 6 and nothing noticed for six steps
**Tried:** Walked all 13 steps of the stored 2768 run against each of the eight judges.
**Result:** MEASURED — six consecutive successful steps after the run was already dead.
**Why:** Step 6 `transform_data` joined on the rule table and threw `unhashable
type: 'list'` — the wildcard/set-valued cell defect, showing up as a crash. Step
8 was `run_python`, `ok=True`, stdout `{"error": "No fee rules matched"}`: a
SUCCESS whose content is the run's own confession that it found nothing. Every
guard was correctly silent — the observation was non-empty, not byte-identical
to another, and not a page of a queryable file. Steps 9-13 added five more
successes that grew the holdings by zero. Steps 10 and 11 fetched the IDENTICAL
byte range through two different tools (`run_python` doing `f.seek(28604)`,
then `read_file(offset=28604)`): `_reading_ledger` cannot see the first,
`_attempt_ledger` cannot see the second, and the repeat guard needs same tool
AND same fingerprint AND byte-identical observation, so it misses all three
ways at once.
**Leaves behind:** The blind spot is precise and worth stating once: the harness
can see a step that ERRORED and a step that REPEATED AN ERROR. It cannot see a
step that SUCCEEDED and accrued nothing. Also note `_attempt_ledger`'s heavy
counter keys on `args["path"]`, so `run_python` — which has no path — is
invisible to it. Undocumented third exclusion.

### [ROUND 1] HARNESS — designed the accrual detector, and named the one it refuses to build
**Tried:** Enumerated the sub-cases of "succeeded but answered nothing" and
checked each against signal the harness actually has.
**Result:** PARTIAL by design — five sub-cases have available signal, one does not.
**Why:** The detector watches three integers already in hand at `_execute`:
change in evidence-ledger length, change in files produced, and content novelty
(fraction of 64-char shingles unseen this run — stdlib hashlib and a set, no
dependency, no model call). A step ACCRUED if any of the three moved; otherwise
it is HOLLOW. Three consecutive hollow steps refuse by the barren guard's
existing mechanism, and the streak's tool leaves the offered schema for one
turn — a model cannot emit a tool that is not in the schema, which is the
harness doing the conversion rather than a sentence asking the model nicely.
Legitimate repetition survives without a special case: paging scores novelty
near 1.0, write-then-verify produces a file, learning a genuine absence costs
one or two free steps, failed retries reset on `not ok`, and ANY accrual resets
the streak so only three in a row is a loop. The detector knows nothing about
tools, file types, tasks or benchmarks.
**The refusal matters as much as the design:** sub-case E, "accrued real
measurement of the wrong thing", has NO available signal — it needs the
objective's semantics. HARNESS named it explicitly so nobody builds it by
accident in the step lifecycle. It belongs to WARDEN's adjudication or nowhere.
**Leaves behind:** The proof plan is TWO-SIDED and that is the part to protect:
the detector must fire on 2768 AND fire zero times on runs the harness already
gets right. A rule tuned only on failures passes half of that test, which is
exactly how a benchmark-specific fix disguises itself as a general one. Plus a
standing-order control: if it only ever fires on DABstep, it has learned the
benchmark and must not ship.

### [ROUND 1] HARNESS — a second sighting of certification blessing a non-answer
**Tried:** Read the health block of the stored 2768 artifact.
**Result:** MEASURED — `answer_certified: true` on the answer `"Not Applicable"`,
with `evidence_count: 5`.
**Why:** Task 18 certified on zero evidence; 2768 certified a literal
non-answer while holding five evidence rows. Two different shapes, same hole:
nothing in the certification path asks whether the ANSWER IS AN ANSWER.
CARTOGRAPHER traced why — `answer_certified = healthy and not gate.blocking`,
and the gate reads only the answer text.
**Leaves behind:** WARDEN. Two independent sightings now. And note the danger
for the scoreboard: `grade.py` guards against this with `_HARNESS_NON_ANSWERS`,
but the PRODUCT does not. A user gets told an answer is certified when it says
"Not Applicable".

---

### [ROUND 1] MASTER — verified HARNESS's reading-ledger finding against the artifact rather than taking it
**Tried:** Read agent_loop.py:105, :130-161, :7404 and the raw read offsets in
the 2768 artifact, instead of accepting a subagent's claim on trust.
**Result:** WORKED — confirmed, and it is worse than reported.
**Why:** `MAX_OBSERVATION_CHARS = 6_000` at :105. `observation_cap()` at :130
returns `max(6000, min(scaled, 40_000))` — dynamic, ~window-dependent; 28,835 on a 131k window. Delivery uses
`observation_cap(self._window_tokens())` at :5611. The ledger uses the bare
constant at :7404. The artifact's own read offsets are 0, 28604, 57208 — deltas
of exactly 28,604 — so the file recorded three disjoint 6 KB windows out of
85,812 contiguous characters actually delivered.
**The sharpest part is the docstring.** `_reading_ledger` closes with "Derived
from `result.steps`, so it cannot drift from what actually happened." It drifts,
for precisely the reason the comment did not anticipate: it re-derives the page
size from a constant rather than reading what was delivered. A comment asserting
an invariant is not an invariant. This is the codebase's own named defect
wearing the uniform of the thing that was supposed to prevent it.
**And the mechanism is self-inflicted, which is the important part.** The
docstring's own justification cites DABstep 1273: "FOUR byte-identical
read_file(fees.json, offset=0) calls". The ledger was built to stop that. With
the wrong page size it CAUSES a variant of it — the agent is told ~45 KB it has
already been handed is still UNREAD, under a header instructing it not to
re-read what it has. It then dutifully re-reads. The instrument built to cure
the disease is administering it.
**Leaves behind:** `_reading_ledger` is a method on the loop, so
`self._window_tokens()` is in scope and the fix is one line: use the same
expression delivery uses. HARNESS holds this claim for Round 2. Ordering is
fixed — this lands BEFORE any accrual detector, because a detector built over
a lying ledger inherits the lie.

---

### [ROUND 1] ADVERSARY — the capability the council was about to build already exists and is green
**Tried:** Before auditing for overfit, checked whether the proposed rule-matching
primitive was actually missing.
**Result:** WORKED — the council's central hypothesis is REFUTED. This is the
single most valuable act of the round.
**Why:** `transform_data` op `match_rules` is at data_engine.py:896, registered
in `_OPS` at :1472, on the wire at agent_loop.py:1407. Empty cell = unscoped,
list cell = membership, stringified list parsed back to a list, scalar =
equality; it reports per-field how many matches were vacuous and refuses an
empty selector set. MASTER re-ran the tests independently: 33 passed, two
domains. The council spent its opening round reasoning from "no capability
expresses it" without grepping for the capability.
**Leaves behind:** The standing demand, adopted: any Round-2 proposal for a new
rule-matching primitive must first state IN WRITING why `match_rules` could not
be routed to instead. "It is general" is not a defence against "it is already
here, twice."

### [ROUND 1] ADVERSARY — six prior attempts at this defect, and the split is the whole lesson
**Tried:** Counted the existing mechanisms aimed at the rules-table miss.
**Result:** MEASURED — six. Three harness, three advice. The advice failed.
**Why:** Harness: `match_rules` itself, the shared `_rule_cell_is_open` /
`_rule_cell_matches` semantics, the `is_rules_table` detector. Advice: the
`_unset_rows_dropped` note on `filter`, the `_nothing_matched_a_rules_table`
finish gate, the `_selected_from_a_rules_table` finish gate, a tool-description
nudge, affordance prose. The codebase records the outcome itself at
data_engine.py:635-638: "`match_rules` exists precisely for this and is almost
never chosen... two models of very different sizes ignored both." That is this
repository's own measured lesson — harness beats advice — and the council was
about to become the seventh attempt by ignoring it.
**Leaves behind:** Round 2's question is not "what capability is missing" but
"what makes the harness DO the conversion instead of asking for it". Both
existing gates are one-shot and fire only after the answer is written: they
refuse, they do not repair. ADVERSARY's proposed shape — `filter` on a frame
`is_rules_table` recognises performing the correct match and saying so — is a
harness change, probably net-negative lines, no new vocabulary. That is the
shape to beat.

### [ROUND 1] ADVERSARY — contamination baseline: 133 hits, 131 inert, 2 real
**Tried:** Swept all of `app/` and 280 test files for benchmark literals, task
ids, gold answers, and structural overfit.
**Result:** MEASURED — far cleaner than expected, with two real hits.
**Why:** 131 of 133 hits are comments and docstrings. The check that settles it:
`grep -rn "__doc__" app` returns nothing, so no docstring is ever rendered into
a prompt or a tool description. The benchmark vocabulary is CITATION, not
payload. The two model-facing hits are real contamination and cosmetic:
agent_loop.py:1783 (the `glob` tool-schema description) and :10242 (the
`search_files` error message) both ship a benchmark filename to the model on
every run of every workspace. Structurally the code is clean — zero filename
equality checks, zero column-count branches that change an answer, zero dispatch
on objective text, no gate keyed on a tool sequence. Tests are cleaner than
`app/`: no test asserts a gold answer, no test contains a task id, verified by
searching the NUMBERS as well as the ids.
**Leaves behind:** Two one-word deletions approved as precedent. The real
exposure is six fitted numbers in the rules-table cluster, all calibrated on one
pair of files — tolerated only because everything they gate FAILS OPEN, so a
misclassification loses a warning rather than gaining a wrong answer. The
closed loop to break: a threshold fitted on one file, validated by a test whose
fixture was built to clear that threshold.

### [ROUND 1] ADVERSARY — flagged a discrepancy that was MASTER's error, not the code's
**Tried:** Cross-checked COUNCIL's baseline table against the docstrings.
**Result:** PARTIAL — the flag was right, the attribution was wrong, and both
records turned out to be wrong.
**Why:** ADVERSARY reported COUNCIL and `agent_loop.py:8108` as contradicting
each other on task 1480. MASTER settled it by counting the artifact: gold is
**161** ids, the run produced **8**, and all 8 are members of the gold. So
COUNCIL was wrong (a truncated field copied without counting), the docstring's
"twenty-eight" is also not 161, and the run's answer was never "wrong" at all —
it was a strict SUBSET, which is the exact signature of reading an empty cell
as "does not match".
**Leaves behind:** Two lessons worth more than the fact. First, the evidence for
the diagnosis got STRONGER from being corrected — a subset relation is a much
sharper fingerprint than a mismatch. Second, ADVERSARY's own note applies to
ADVERSARY: "MEASURED in a docstring is not evidence." Neither of the two
records in conflict was right, and the only way that surfaced was somebody
re-deriving the number from the artifact.

---

### [ROUND 1] CAPABILITY — ran the existing matcher on the failing task; it returns the gold answer exactly
**Tried:** Called `transform_dataset` with op `match_rules` and selectors
`{account_type: H, aci: D}` against the rule table task 1480 failed on.
**Result:** WORKED — 161 rows out, and `sorted(ids) == sorted(gold)` is **True**.
**Why:** The capability is not merely present, it is CORRECT on the exact task
the council believed proved it missing. The run produced 8 of 161 because the
model hand-rolled the wildcard inside `run_python` and tested `is None` — while
the file spells "open" as `[]` (720 of 1,000 cells in one column). `'H' in []`
is False, so every open rule was silently excluded. A strict subset, internally
consistent, and certified.
**Leaves behind:** This is the sharpest statement of the round and it belongs in
every future plan: **a capability nothing names at the moment of decision is,
measurably, a capability that does not exist.** The file already records that
four ways of TELLING a model to use `match_rules` were measured and all four
ignored (agent_loop.py:10682) — all four were preamble prose or a finish-time
refusal, never a change at the point of choosing.

### [ROUND 1] CAPABILITY — found why the model never names it: the advertised op list omits it
**Tried:** Compared the op list hand-typed in the `data_transform` capability
description against the ops actually implemented.
**Result:** MEASURED, then VERIFIED BY MASTER — 16 ops implemented, 15
advertised, and the three missing are `match_rules`, `derive` and `outliers`.
**Why:** `capabilities.py` spells the list out in prose: "join, pivot, resample,
aggregate, dedupe, impute, encode, scale, outlier handling, filter, select,
drop, rename, astype and sort". `match_rules` is not in it. This is the
description the provider actually receives. So the answer to "why does the model
never reach for the op that solves this" is not a reasoning failure and not a
prompting failure — **the op is not on the menu it is handed.** In 2768 the
model's `join` failed, the remediation listed those same eight examples, and two
steps later it was in `run_python` writing the matcher by hand.
**Leaves behind:** `agent_loop.py:2403` ALREADY fixed its own copy of this list
by deriving it from `OP_NAMES`. The fix pattern exists in the repo and was
never applied to the second copy. Cheapest high-value change found this round,
and it deletes lines rather than adding them.

### [ROUND 1] WARDEN — certification is a dead conjunct: `answer_certified` IS `run_health`, always
**Tried:** Traced `answer_certified` to source and then executed it against a
real gate dict rather than reading it.
**Result:** MEASURED, then REPRODUCED BY MASTER — the anti-hallucination result
has never reached the certification decision.
**Why:** `run_health.assess` computes `answer_certified = run_health and not
gate.get("blocking")`. `GateResult.to_dict()` emits **`blocking_count`**, not
`blocking`. So `.get("blocking")` returns None on every gate dict the product
can produce, `not None` is True, and the conjunct is constant. MASTER
reproduced it end to end: the fabricated sentence "Churn rose 41.2% in Q3 among
enterprise accounts" against an EMPTY ledger yields `blocking_count: 2`,
`certifiable: False` — and `answer_certified: True`. The gate did its job
perfectly. Nothing read the answer.
**And the self-check passes because it validates a fiction:** `run_health.demo()`
hand-writes `gate={"blocking": [...]}`, a key shape no producer emits. The test
proves the code works on data the code will never see.
**Leaves behind:** This is the root of "confidently wrong". Note the gradient it
produces across the baseline: 1480 (wrong) certified, 18 (wrong) certified, 2768
("Not Applicable") certified — and 2557, the ONLY honest run, with five real
measurements, correctly reporting a missing column, is the only one marked
uncertified. The system is currently calibrated backwards.
**Decision owed to MASTER before this is fixed:** WARDEN prefers reading
`gate["certifiable"]` to match `api/workflows.py:1267`. The cost must be faced
openly — a bare noun is `vacuous`, so every short-answer benchmark response
becomes uncertified. That may be correct. It must be a decision, not a side
effect of a bug fix.

### [ROUND 1] LINKAGE — promotion keeps the ungrounded route and discards every grounded one
**Tried:** Counted tools across all stored steps, then counted capabilities in
stored pipelines.
**Result:** MEASURED — the pipeline promoter silently drops the good work.
**Why:** Across stored steps: `run_python` 1,168, `test_hypothesis` 380,
`transform_data` 236, `profile_dataset` 229, `screen_leakage` 172. The
capability registry has 17 entries and **none of them is any of the top
non-`run_python` three**. `from_agent_steps` does `mapped =
_TOOL_TO_CAPABILITY.get(tool)` then `if not mapped: continue` — a bare
`continue`, while `skipped.append` fires only in the `except PipelineError`
branch. Confirmed in the stored data: pipelines hold `sandbox_execute_python`
79, and ZERO `data_transform`, ZERO `map_relationships`. So an investigation
that did its work through grounded routes is promoted to a pipeline containing
only the raw generated Python.
**The docstring twelve lines above the bug says "Those drops are not silent any
more."**
**Leaves behind:** This is the export moat and the grounded floor failing
together, from one cause. Also: the `pipeline_fragments` wiring was TRIED and
REVERTED — 144 tests failed with 460 decomposition refusals and zero runtime
errors, because fragments assume bindings and `pipeline_engine` passes data
through files. Do not "just wire it up".

### [ROUND 1] LINKAGE — the two execution paths do not share a gate, and the ungated one is advertised as the fallback
**Tried:** Counted construction sites for `EvidenceLedger` and call sites for the gate.
**Result:** MEASURED — they are two systems.
**Why:** `AntiHallucinationEngine.check` is called from `agent_loop.py` (x4),
`api/projects.py` (x1), `fact_checker_engine.py` (x1) — and **never from
`orchestrator.py`**. Of 483 stored gate rows, 282 are chat and 196 are the agent
loop; the graph path's normal output is zero. `api/workflows._gate_results` says
so in its own docstring. The graph path also has no capability registry (it
generates raw Python instead of calling any of the 17 grounded routes), no
recovery, no token budget, no provenance. And `api/workflows.py:1140` tells
users the no-model fallback is the graph path — **the ungated path is the
advertised fallback.** It survived unnoticed because only ~4 of 267 stored runs
used it.
**Leaves behind:** Also `api/projects.py:1565` carries the comment "the agent
loop and the orchestrator both call `add_test`". `add_test`: 7 sites in
agent_loop, 1 in projects.py, 0 in orchestrator.

---

### [ROUND 1] PULSE — 87% of a step is the model round trip; the harness is 0.7%
**Tried:** Timed 2,813 stored steps across 267 runs, then timed today's code directly.
**Result:** MEASURED — and it settles what the council is allowed to optimise.
**Why:** step-to-step gap median 7.00 s; tool execution median 0.33 s; the gap
minus the tool is 6.67 s, which is 87% of a step. Everything the harness does
before the first model call totals ~72 ms. Run start to first step is 15.0 s,
which is 2 x 6.67 — first-turn latency is measured in whole model round trips,
not in harness work. So no amount of harness tuning moves turn time. The only
lever is the NUMBER OF CALLS.
**Leaves behind:** RULE ADOPTED — any Round 2 diff claiming a latency win must
state how many model calls it removes. If the answer is zero, it is not a
latency win. Also: this does not contradict "reasoning-effort is not the lever",
it explains it. Cutting reasoning to low on DABstep 1681 produced "Not
Applicable" in zero steps where the uncut run managed six. Cheaper calls that
produce worse actions produce MORE calls.

### [ROUND 1] PULSE — importing a module that imports only logging costs 12 seconds
**Tried:** `import app.engines.step_budget`, a module whose own imports are
`logging` and `dataclasses`.
**Result:** MEASURED by PULSE at 7.5 s, REPRODUCED BY MASTER at **12.05 s**.
**Why:** `app/engines/__init__.py` eagerly imports fifteen engines, dragging in
sklearn, langchain_core, pandas and scipy.stats behind any import of anything.
At one process per benchmark task this is ~20 minutes of pure import across a
100-task sweep, and it is paid by every test run and every server boot.
**Leaves behind:** The fix is a DELETION — PEP 562 lazy `__getattr__` — and
`app/run_health.py` already documents this exact lesson for its own module. This
directly bounds how fast the council can iterate, so it pays for itself in this
project before it pays for itself in production.

### [ROUND 1] PULSE — the per-turn budget scope defect is still alive at two sites
**Tried:** Grepped every `turn_scope` and every hardcoded scope string.
**Result:** MEASURED, both VERIFIED BY MASTER — the recorded defect never fully died.
**Why:** (1) `retriever.py:1063` and `:1106` pass a FIXED label,
`f"{project_id}/retriever"`, so `max_calls` is a process-lifetime cap, `_rerank`
and `enrich_keywords` share one bucket, and one enrichment pass can kill
reranking for the rest of the process. The failure is invisible by design:
`_complete`'s own docstring says a false result means "keep the lexical answer",
so budget exhaustion is indistinguishable from no-provider-configured. (2)
`moonshot.py:570` calls `LabrynnLLM(scope=turn_scope("moonshot"))` — the context
manager is invoked WITHOUT `with`, so the ledger key is a
`_GeneratorContextManager` object, the `finally: LEDGER.reset()` never runs, and
every moonshot call mints an orphan bucket for the process lifetime.
**Leaves behind:** Both are the same recorded defect and both are cheap. The
moonshot one is a missing `with`.

### [ROUND 1] PULSE — the progress detector the council wants already exists and costs 0.035 ms
**Tried:** Timed `step_budget.snapshot()` + `reconsider()`, which run after every step.
**Result:** MEASURED — 0.035 ms and zero tokens.
**Why:** `reconsider()` already reads the run's own structures after every step
and decides EXTEND / CUT / NUDGE. It is a progress detector. HARNESS's accrual
detector should EXTEND it rather than sit beside it as a ninth judge.
**Leaves behind:** RULING (MASTER): no ninth judge. There are eight and the
council's own findings show the problem is that they disagree and drift, not
that there are too few. Adding one would be this file's dominant defect
committed by the people cataloguing it. The per-step envelope PULSE sets and
the council adopts: **at most 5 ms, ZERO model calls, and zero tokens unless it
fires.** Fourth constraint nobody would have thought of: a detector writing into
the STABLE prompt block invalidates the provider prefix cache for the whole run
at a 1.25x write premium — it writes into `volatile`, last. A new tool's
name and schema is stable-block text paid on all 79 calls whether used or not;
budget any new tool surface at 150 tokens.

### [ROUND 1] PULSE — the benchmark artifacts record no wall clock, so no timing claim is falsifiable
**Tried:** Looked for `durationSec` in the stored benchmark runs.
**Result:** MEASURED — `run_dabstep.py` and `run_task.py` rebuild each step dict
by hand and drop it.
**Why:** The field exists on the step and is discarded at the moment of writing
the artifact. Combined with WARDEN's finding that `result.gate` is also not
persisted, the benchmark record cannot currently answer either "how long did it
take" or "what did the gate decide" — which is precisely how the certification
defect survived four runs unnoticed.
**Leaves behind:** MEASURER, Round 2, two keys: persist `durationSec` and
`result.gate`. This is the instrumentation the council's own scoreboard depends
on, and it is two lines.

---

### [ROUND 1] SCULPTOR — the fat is not scattered: it is one unused subsystem and two functions
**Tried:** Measured `app/` by kind, then hunted dead code, duplication and
over-abstraction with every claim verified by grep before being made.
**Result:** MEASURED — baseline `app/` 96,764 lines, of which **48,699 are
executable (51%)**; `tests/` 79,191. About 4,400 SAFE lines are already bankable.
**Why:** The single biggest item is the internal gRPC bus — 3,300 lines across
`grpc_services`, `grpc_gen`, `proto` and tests, whose only client is imported by
nothing outside itself, and whose entire contribution to the product is
rendering a status string on a settings page. `agent_loop.py` is 12,618 lines
of which two functions hold 3,608: `_dispatch` is **2,422 lines of flat
`if tool ==` chain** and `run` is 1,186 lines with no docstring. Next largest
function is 364.
**Leaves behind:** Negative results worth as much as the positives, so nobody
re-runs them: a 10-line clone sweep over all of `app/` found 5 hits of which 4
are deliberate; zero base classes with one subclass; zero factories; 24 of 25
config fields are read; and the tool tables do NOT drift — enum, dispatch and
catalogue all agree at 30, already guarded.

### [ROUND 1] SCULPTOR — the dead subsystem is not neutral weight; it holds an open consent bypass
**Tried:** Checked whether the unreferenced gRPC bus is merely inert.
**Result:** MEASURED, VERIFIED BY MASTER — it is not inert, and deleting it
improves both axes at once.
**Why:** `api/datasets.py:325-342` records the situation in the codebase's own
voice: `grpc_services/dataset_foundry_service.py` reaches the synthesis engine
directly on `SynthesizeDataset`, the server is on by default via
`config.ENABLE_GRPC_SERVER`, "NOTHING about that call carries a user's ask", and
it is "an ungated way to land a dataset in a workspace ... and it is open".
MASTER confirmed `main.py:117` starts it on boot and `main.py:228` degrades
`/health` over a bus that has no clients. The same docstring also records that a
PREVIOUS version of itself made a false claim that was load-bearing for the
consent argument — the docstring-asserts-a-false-invariant class again, caught
this time by the author.
**Scope stated honestly:** Labrynn is loopback-only with no auth, so this is a
local-privilege and architecture-hygiene issue, not a remote hole. It is on the
list because 3,300 lines of dead code that carry an open ungated path are worse
than 3,300 lines of dead code.
**Leaves behind:** Decision for the user, not the council — this is product
surface, however unreferenced.

### [ROUND 1] SCULPTOR — 48 raw verdict literals across 17 modules, and that is WARDEN's bug waiting to happen 47 more times
**Tried:** Looked for one fact enumerated in several places, per the standing brief.
**Result:** MEASURED — the verdict vocabulary has no enum; it is 48 string
literals in 17 modules, with a fifth spelling (`"unsupported"`) in `llm/client.py`.
**Why:** This is the GENERAL form of the defect that broke certification.
WARDEN's `blocking` / `blocking_count` is one instance of a stringly-typed fact
duplicated across a boundary; there are 48 more places with the same exposure,
and SCULPTOR states the failure mode exactly: **a typo'd verdict compares
unequal and fails open.** Net line change is about zero, which is why it would
never surface on a line-count sweep and why it is nonetheless the highest-value
de-duplication found.
**Leaves behind:** WARDEN's ground. Round 2 should fix the instance AND close
the class, because fixing one key name while 48 siblings stay untyped is
treating the symptom the council was told not to treat.

### [ROUND 1] SCULPTOR — the line budget must be measured on executable lines or it destroys the codebase
**Tried:** Proposed a deletion budget, then checked what optimising for it would incentivise.
**Result:** WORKED — and it came with the warning that makes it safe.
**Why:** `app/` is 38% prose: 18,078 comment lines and 18,355 docstring lines.
Nearly every long comment in this repository names a measured defect and the run
that produced it — that prose is why six agents could diagnose six bugs in one
round. If the council's budget is `wc -l`, **the cheapest way to hit it is
deleting the institutional memory**, and the codebase would get smaller and
dumber simultaneously.
**RULING (MASTER), adopted:** the budget is **executable lines only. Baseline
48,699.** Comments and docstrings are not counted and may not be deleted to make
a number. Corrections to prose that has drifted are required; deletions of prose
that is still true are refused. Also adopted: `agent_loop.py` is capped at its
current 12,618 and may only fall, with additions paid for out of `_dispatch` or
`run`; and no capability may be registered without a caller.

### [ROUND 1] SCULPTOR — correctly refused to delete 1,758 lines that look dead and are not
**Tried:** Verified every "unreferenced" claim against dynamic import paths
before listing it.
**Result:** WORKED — `deep.py` and `deep_catalogue.py` are invisible to the
import graph and are reached by `importlib.import_module(fam.module)` from
`capabilities._FAMILIES`.
**Why:** Worth logging as a positive because it is the exact trap the brief
named, and it was the largest single item that would have qualified on a naive
sweep. Same for `sandbox_guard/sitecustomize.py`, injected by PYTHONPATH into
the sandbox child, and `deep.train`/`unsupervised.train`, which share a
signature because it is a declared contract rather than a clone.
**Leaves behind:** A deletion list is only trustworthy if it also says what it
declined to delete and why.

---

### [ROUND 1] MEASURER — ran six fresh tasks and DISCONFIRMED the council's hypothesis
**Tried:** Six live runs, split three rule-table against three shape-matched
controls, criterion for "wasted step" fixed in writing before counting.
**Result:** MEASURED — 0 of 6 correct, and the hypothesis is dead.
**Why:** Both arms failed at the same rate and the CONTROL arm was worse. A
defect that behaves identically on both sides of the split is not the thing the
split was testing. MEASURER also flagged a confound honestly: 286 of 295 "hard"
DABstep tasks mention fees, so hard and rule-table are the same tier and the
controls could only be drawn from easy.
**Leaves behind:** The council was two rounds deep into a diagnosis that six
runs refuted. This is what MEASURER is for, and it is why the seat may not fix
anything — a measurer with a stake in the hypothesis stops measuring it.

### [ROUND 1] MEASURER — task 1464 wrote the exact gold answer to disk, twice, then said "Not Applicable" and was certified
**Tried:** Compared the files the run's own script produced against the gold.
**Result:** MEASURED, VERIFIED BY MASTER — `fee_ids.txt` and `ids.txt` each hold
**416 of 416 ids, exact set equality**. The answer field says `Not Applicable`.
`answer_certified: True`.
**Why:** The hand-written wildcard matching was CORRECT — which refutes the
rule-matching diagnosis outright on the hardest task in the sample. Both script
results were refused for grounding (sandbox stdout is deliberately not
grounding), the model wrote `.txt` rather than a readable data file and never
read its own output back, so a perfect answer sat on disk with **no admissible
route to the answer field**. Four of the six runs computed their answer and
failed to report it.
**Leaves behind:** This reframes the grounded floor. The gap is not "no tool can
compute it" — it is "nothing can ADMIT what was computed". That is general:
every user whose analysis writes a result file is one `.txt` extension away from
this. It is also the exact defect the certification hole then blesses.

### [ROUND 1] MEASURER — 53 of 101 steps went to five tools that never succeeded once
**Tried:** Counted every tool call and its outcome across the six runs.
**Result:** MEASURED, VERIFIED BY MASTER — 101 steps, 56 failed. Five tools with
a 0% success rate account for 53 of them. `test_precedence` alone: **37 calls,
zero successes, 37% of every step taken.**
**Why (MASTER traced it):** In 37 calls the model NEVER ONCE sent `feature` and
`target`, the two arguments the tool requires. It sent `['path','value_key',
'values_path']` x9, `['path']` x8, `['value_key','values_path']` x8,
`['url']` x3. The harness's own error is excellent and says "test_precedence
needs 'feature' and 'target'" — eight times — and even diagnoses the theft:
"`value_key` is publish_signal's argument; `values_path` is reproduce's". The
model ignored all of it, because the cause is structural, not comprehension:
`test_precedence` is in neither `_ALWAYS_REACHABLE` nor `_DATASET_REACHABLE`, so
`_as_union` gives it **no branch** — while the tool's NAME stays in the enum.
The model can therefore select a tool whose argument contract it was never
shown, and it fills the gap from the shared property pool.
**THE INVARIANT THIS BREAKS, stated once:** a tool in the enum must carry its
argument contract, or it must leave the enum. Today the enum and the branch set
are two different sets, which is this codebase's dominant defect appearing in
the one place that costs a third of every run.
**Leaves behind:** Highest-leverage finding of Round 1. No new capability, no
new tool, no advice — one invariant, and it deletes the need for the harness's
four escalating scold messages.

### [ROUND 1] MEASURER — the Round-2 build the council wanted was already built and already reverted
**Tried:** Searched the history before recommending new capability work.
**Result:** MEASURED — commit `e50127f` built `apply_rules`, the per-record
constraint join CAPABILITY proposed as G4. Commit `050cd85` reverted it.
**Why:** The revert message: *"three verified fixes, no measured improvement...
the variance between two runs of one task is larger than any effect claimed for
them."* Three correct fixes were thrown away because the measurement could not
tell whether they helped.
**Leaves behind:** DECISION ADOPTED — no capability work until the measurement
corridor exists. MEASURER's demand is granted: a fixed task set, **at least
three runs per task**, and a committed log. n=1 is the sample size that already
destroyed three good fixes once, and the council was about to repeat it.

### [ROUND 1] MASTER — reconciling ADVERSARY and MEASURER on benchmark task ids, and correcting my own rule
**Tried:** ADVERSARY reported zero task ids in `app/`; MEASURER reported 65
across 12 files. Counted: **72 mentions, 33 of them DABstep 1273.**
**Result:** Both agents were right, and MY corollary was wrong.
**Why:** ADVERSARY searched for task ids as DATA — in branches, defaults,
constants, prompts — and correctly found none. MEASURER searched the text and
correctly found 72, all in comments. Corollary 1 as MASTER wrote it says "no
benchmark string may enter `app/`", which would condemn all 72. That rule is
wrong, and SCULPTOR's finding is why: these citations are the institutional
memory that let six agents diagnose six bugs in one round. Deleting them buys a
cleaner grep and a dumber codebase.
**RULE CORRECTED:** a benchmark id in a COMMENT, naming the run that produced a
measurement, is provenance and is required. A benchmark id in code, data, a
default, a threshold, a prompt or a tool description is contamination and is
vetoed. The test is not where the string appears but whether the RUNNING SYSTEM
can read it. ADVERSARY's own decisive check stands as the method: `grep -rn
"__doc__" app` returns nothing, so no docstring reaches a prompt.

---

### [ROUND 1] PROVER — the suite is not green, and two of the failures belong to MASTER
**Tried:** Ran the full suite, then re-ran the failures in a detached worktree at
`fc166a5` to separate pre-existing red from new red.
**Result:** MEASURED — 10 failures. 7 pre-existing at HEAD. **2 are caused by the
uncommitted working tree, and they are MASTER's own earlier diff.**
**Why:** The uncommitted change adds `path = str(action.get("path") or "").strip()`
to the `search_files` branch of `_dispatch`. `_arguments_each_tool_reads()`
(agent_loop.py:590) derives the tool-to-args map BY PARSING THIS FILE'S OWN
SOURCE, so `search_files` now reads `{glob, path, regex}` and two tripwires
fire: the contract test that pins `{glob, regex}`, and
`test_prompt_compression.py:616` because the compressed schema now carries a
`path` property with a description. **Both tripwires are working exactly as
designed.** MASTER shipped a change in a previous session, the harness caught
it, and nobody looked at the red until an agent whose only job is the suite ran
it.
**Leaves behind:** Routed to HARNESS, who owns the file. The decision owed is
whether `search_files` reading `path` is correct — if yes the contracts move,
if no the line goes. Also the general lesson: the council spent a full round
diagnosing a system whose test suite it had never run.

### [ROUND 1] PROVER — the suite is far better than anyone assumed, and he argued against his own flattering number
**Tried:** Mechanical shape scan over 4,141 test functions, then corrected it by
reading an 18-function random sample and ~40 files.
**Result:** MEASURED — approximately **93% mutation-killing**, 6% structural
tripwires, 1% smoke or tautological. Zero constant assertions. 97.1% of
functions carry a specific assertion or a `pytest.raises`.
**Why:** Worth logging for the method as much as the number. PROVER's first pass
flagged 418 `is None` checks as weak; reading them showed that was wrong — e.g.
one test asserts `order_kind(...) is not None` AND `order_column(...) is None`
on the same frame, which is two-sided discrimination, not a null check. He
reported 93% while stating plainly that the mechanical scan UNDERSTATES the
suite, rather than taking the higher number he could have justified.
**Leaves behind:** Consequence for every builder this round, and it was sent to
them: a test that fails on your change is much more likely to be information
than noise. Do not route around red.

### [ROUND 1] PROVER — ran the council's intended fix before the council wrote it, and found its second call site
**Tried:** Applied WARDEN's planned certification change as a plugin, to see
what refuses it.
**Result:** WORKED — exactly one test refuses it, and the refusal is correct.
**Why:** `test_a_run_leaves_a_record_worth_keeping.py:50` fails because
`scripts/benchmarks/qa_report.summarise()` never passes `evidence_count`
through, so every QA-report row would silently go uncertified. WARDEN's change
has a SECOND CALL SITE and would have half-landed without this.
**Leaves behind:** The technique is the finding: running a planned fix as a
throwaway plugin, before writing it, to discover what it breaks. That is
measurement applied to a diff that does not exist yet, and it cost minutes.

### [ROUND 1] PROVER — designed an anti-overfit tripwire that FAILS on arrival, deliberately
**Tried:** Designed the standing guard for corollary 1.
**Result:** WORKED — four lines, and it is red today.
**Why:** Walk `app/**/*.py`, `ast.parse`, collect every `ast.Constant` string
that is not a docstring, assert none matches a benchmark literal. Docstrings and
`#:` comments are explicitly EXEMPT, for the reason SCULPTOR established and
MASTER adopted: the measured-incident record is this codebase's memory, and a
guard that tripped on its own documentation would get the documentation deleted.
`test_tests_do_not_touch_the_real_database.py` already learned that lesson and
says so in the file.
**And it fails today**, on the model-facing benchmark literals ADVERSARY found.
PROVER's line: "a tripwire that is green on arrival has proven nothing."
**Leaves behind:** This is the mechanism that enforces the user's standing order
after the council disbands. Build it first in Round 3.

### [ROUND 2] MASTER — routed PROVER's intel to four builders while they were still working
**Tried:** PROVER's Round 1 file landed after the Round 2 builders had launched.
Rather than hold it for the merge, sent each builder the specific subset that
lands on their file.
**Result:** WORKED — and it is the first time in this council that agents have
cooperated DURING work rather than between rounds.
**Why:** Each builder got only what changes their decisions: WARDEN got the
second call site his fix needs and the two tests that pin literal text inside
`AgentLoop.run`; HARNESS got the two working-tree failures in his own file plus
the warning that 18 test files assert on prompt wording; CAPABILITY got the two
tests that pin source spellings and the note that his Change 2 may honestly
belong in a file he does not own; PULSE got the load-sensitive test that his
import change will perturb.
**Leaves behind:** Worth stating honestly, because the user asked. The nine
agents do NOT talk to each other — every exchange routes through MASTER, and
until now that meant cooperation was round-synchronous. This was the first
live routing. The limit is real: the council is a hub-and-spoke, not a mesh,
and its throughput is bounded by one merger.

---

### [ROUND 2] CARTOGRAPHER — the invariant sweep: 8,513 claims mined, 3 LIVE BUGS found on purpose
**Tried:** Built six purpose-made checkers (AST call-site index; numeric-claim
vs container-size differ; not-silent vs bare-`continue` detector; prose-list vs
code-collection differ; dict-key read-vs-produced differ; test-reference
resolver), mined every claim-bearing sentence in `app/`, then executed the
checks rather than reading them.
**Result:** MEASURED — 8,513 claims mined, 3,099 mechanically testable, ~232
verified to a definite answer, ~60 BY EXECUTION. Yield: **3 live bugs, 4 stale
prose, 2 drifted numbers, 8 claims proved TRUE and recorded so nobody
re-spends a round on them.**
**Why:** The user's rule works as a bug-finding method, not just a reading
habit. Six instances had been found by accident; a deliberate sweep found three
more in one pass, and mapped the vein for the rest.
**Leaves behind:** The honest bound matters as much as the yield. **126 "cannot
drift / cannot disagree / read off, not retyped" claims were mined and only 8
executed.** That is this codebase's signature invariant and each instance is a
two-line executable check. Highest-yield unfinished work in the project.
False-positive rates were reported for calibration (caller-claim checker 3/43
real, the best signal; the test-reference resolver found nothing, and CARTO
reported that as its result rather than padding).

### [ROUND 2] CARTOGRAPHER — LB-2: promotion silently drops HALF the tool surface
**Tried:** Executed the two collections instead of reading the docstring that
describes them.
**Result:** MEASURED, VERIFIED BY MASTER — the tool enum has **30** entries,
`_TOOL_TO_CAPABILITY` has **15**.
**Why:** `from_agent_steps` does `if not mapped: continue` with nothing appended
to `skipped`, twelve lines under a docstring reading "Those drops are not
silent any more." The fifteen dropped with no `skipped_out` sentence, no
`dropped` column and no `droppedStepCount`: delegate, design_pipeline,
edit_file, finish, list_files, open_page, query_graph, read_file,
record_hypothesis, screen_leakage, search_files, summarise, **test_hypothesis**,
test_precedence, write_file.
**The dropped half is where the answers come from.** LINKAGE measured
`test_hypothesis` at 380 uses — the second most-used tool in the corpus — and
`screen_leakage` at 172. An investigation that concludes via `test_hypothesis`
promotes to a pipeline containing none of it, and the API reports zero dropped
steps. This is Round 1's finding #5 with a number on it.

### [ROUND 2] CARTOGRAPHER — LB-3: a comment diagnosing "computed then discarded" is itself wrong about its own callers
**Tried:** Checked the claim at run_state.py:197-201 that "the only callers are
the gRPC service and a test".
**Result:** MEASURED, VERIFIED BY MASTER — FALSE. `orchestrator.py:420` calls
`FactCheckerEngine.check_hypothesis(active, dataset_profile)` with two
positional arguments and never passes the flag.
**Why this one is the most interesting find of the sweep:** the comment is a
lucid, correct diagnosis of the computed-then-discarded defect — it says
`is_exploratory` "was computed, written into prose, and handed to nobody who
could act on it" — and it is WRONG about who the callers are, which is what
hides the second caller from anyone who comes to fix it. A correct diagnosis
with a false caller list is worse than no comment, because it stops the search.
**The consequence is epistemic, not cosmetic.** Without the flag, a legitimate
exploratory hypothesis on the LangGraph path cannot reach branch 3
(`POTENTIAL_FALSE_POSITIVE`, score 0.5, "allowed to run, not certified"). It
falls to branch 4 — `HALLUCINATION_DETECTED`, score **0.75** — written straight
onto the row. Honest exploration is recorded as a detected hallucination.
**Leaves behind:** Nobody owns `orchestrator.py` or `run_state.py` this round.
MASTER routes it.

### [ROUND 2] CARTOGRAPHER — LB-1, and the third copy of the page-size fact
**Tried:** Executed `assess()` over all 23 stop reasons.
**Result:** MEASURED — four doors fall to the generic sentence:
`budget_partial`, `finished`, `unanswerable`, `unanswerable_partial`.
**Why:** `assess` does `reason.replace("_partial","")`, and the budget door
ships as `budget_partial` (not `budget_exhausted_partial`), so the stem is
`budget` — not a `NEXT_ACTION` key. The commonest ACTIONABLE failure — real
work measured, then out of tokens — is the one door that loses "Raise the token
ceiling; the measurements taken so far stand." The door where nothing was
measured keeps it. And `run_health.demo()` asserts on
`budget_exhausted_partial`, a string no producer emits: the self-check
validating a fiction, again, in the half WARDEN had not reached.
**Leaves behind:** SP-3 is the routing item — `subagent.py:88` says "Smaller
than the parent's 6,000". That is a THIRD copy of the page-size fact and it
will still be wrong after HARNESS fixes `_reading_ledger`. Fixing one copy of a
duplicated fact while a third sits elsewhere is the defect, not the cure.

### [ROUND 2] CARTOGRAPHER — bounded its own sweep honestly and refused to sweep a file under live edit
**Tried:** Attempted `agent_loop.py`, the largest and most important surface.
**Result:** REFUSED, correctly — 484 high-signal claims mined, almost none
hand-verified.
**Why:** HARNESS is editing the file concurrently and line numbers moved
mid-read: a `_reading_ledger` docstring at 7425 and an `_attempt_ledger` body
at 7440, six minutes apart. Rather than report stale line numbers as findings,
CARTO declared it unswept and named it the largest unswept surface in the repo.
**Leaves behind:** Two positives worth recording. The sweep independently
confirmed two builders have LANDED: `capabilities.py:2594` now derives the op
list from `OP_NAMES` (Round 1 instance #4 FIXED), and `GATE_CERTIFIABLE` is
defined in `run_health` and imported by the producer, so WARDEN's fix is
structurally sound rather than a second hand-typed copy. That is independent
verification of a builder's work by an agent who was not told to look for it.

---

### [ROUND 2] MASTER — my own line measurement was broken twice before it was right
**Tried:** Measured the round's executable-line delta against SCULPTOR's 48,699 baseline.
**Result:** FAILED twice, then WORKED. Both failures were worth more than the number.
**Why:** First attempt compared my tokenize-based count (44,572) against SCULPTOR's
48,699 and reported **-4,127**, which would have been a fabricated four-thousand-line
deletion — while `git diff` plainly showed +767/-191. The two counts used DIFFERENT
METHODS and were never comparable. That is this council's dominant defect, committed
by MASTER, inside the instrument measuring whether the council is committing it.
Second attempt reconstructed the baseline with MY method but used `app/` where the
repo root needs `backend/app/`, so HEAD came back as 0 and the delta as +44,572.
Third attempt, both sides measured identically: **HEAD 44,481, now 44,565, delta +84.**
**Leaves behind:** The budget is now measured by ONE method on BOTH sides, and the
44,481 figure supersedes 48,699 for comparison purposes — not because SCULPTOR was
wrong, but because two numbers from two methods cannot be subtracted. Also: a
number that contradicts a `git diff` in front of you is not a discovery, it is a
broken instrument. Check the instrument first.

### [ROUND 2] HARNESS — the enum/branch invariant, in ONE LINE, with the cap held exactly
**Tried:** Closed the gap that cost 37 of 101 steps.
**Result:** WORKED. `compressed_action_schema` ended `return _as_union(out,
reachable | _ALWAYS_PRECISE)`; it now ends `return _as_union(out,
set(out["properties"]["tool"]["enum"]))`.
**Why:** `_as_union` derives its branches from the enum it is handed — so handing it
the enum makes the invariant hold BY CONSTRUCTION. There is no second set left to
drift. That is the correct shape for this codebase's dominant defect: not a check
that the two sets agree, but the removal of the second set.
**`agent_loop.py`: 12,618 to 12,618. The cap held exactly**, over four trimming
passes, paid for by de-duplicating two blocks of his own prose that restated tables
living elsewhere.
**Leaves behind:** `_ALWAYS_PRECISE` is now dead (~13 lines) and `_as_union`'s
catch-all branch is dead on every call this loop makes (~28 lines) — he declined to
delete either because SCULPTOR holds deletions and the catch-all remains correct
general behaviour. Discipline worth noting: he left 41 lines of his own dead code
rather than take another seat's claim.

### [ROUND 2] HARNESS — corrected MASTER's diagnosis by verifying it instead of trusting it
**Tried:** Checked the brief's claim that `test_precedence` "gets NO BRANCH".
**Result:** MASTER WAS WRONG, and the truth is worse.
**Why:** It got the **catch-all** branch: `required: ["thought","tool"]` plus every
property any compressed tool owns. So the model was not left guessing in a vacuum —
it was handed a bag containing `value_key`, `values_path`, `url`, `verdict`,
`pattern`, `query` and invited to pick. That is why the 37 wrong calls look
plausible rather than random. The `_ALWAYS_PRECISE` comment had already diagnosed
this exact pathology — "every junk key in the traces is drawn from that bag" — and
closed it for ONE tool.
**The distinction nobody had drawn:** EMITTABLE and UNSPECIFIED are two different
properties. The note at :9382 defends keeping every tool emittable, and it is
correct and was verified. Only that first property was ever needed; leaving the
arguments unspecified was never part of the argument, it just came along with it.
**Leaves behind:** MASTER's instruction to verify rather than trust was obeyed
against MASTER's own brief, which is the only way that instruction means anything.

### [ROUND 2] HARNESS — chose the fix by measuring four shapes, and two results are counterintuitive
**Tried:** Measured wire-schema and preamble tokens for every candidate design.
**Result:** MEASURED — before 8,628 preamble; chosen (one branch per enum tool)
9,078; catch-all grouped by signature 9,143; thin branches 8,857.
**Why:** Two findings worth keeping. **Grouping the catch-all by required-arg
signature is MORE expensive than not grouping** — shared properties duplicate
across groups, so the thrifty-looking option costs more. And **the cheapest option
is wrong**: thin branches would offer `list_files` a branch with no `pattern`, and
a validating provider drops an undeclared key — the exact defect four existing
ACTION_SCHEMA comments already record. He also REJECTED the alternative direction
(remove branchless tools from the enum) on measurement: with no dataset and no
affordance, `reachable_tools` returns five tools and not one of them can acquire
anything, so `fetch_source`, `web_search` and `read_document` would leave the enum
on turn 1 of an empty workspace.
**The trade, stated plainly:** +450 tokens once in the cached stable prefix, against
37 steps that each re-sent a ~9,000-token preamble to return InvalidArguments.

### [ROUND 2] HARNESS — refused to invent a word the vocabulary already had
**Tried:** Fixed the routed `NotRelevant` defect.
**Result:** WORKED — and the fix was a rename, not an addition.
**Why:** He did NOT add `NotRelevant` to `LEGACY_ERROR_CLASSES`. He renamed it to
the existing `NotApplicableHere`, whose own comment already states these exact
semantics: "THE TOOL IS FINE AND THIS WORKSPACE IS NOT THE PLACE FOR IT. No
argument changes that, so it is TERMINAL." His reasoning: "inventing a second word
for something the vocabulary already names is the round's defect class one level
up." **The seven pre-existing suite failures are now six.**

### [ROUND 2] HARNESS — a fourth defect found only because he verified a number
**Tried:** Checked the "28,835 (on a 131k window)" figure the file's comment states and MASTER's own
Round 1 log repeated.
**Result:** MEASURED — the live cap is **28,835**. The shares moved; the prose did not.
**Why:** Small, and the lesson is not. Two independent records carried 28,835 (on a 131k window) and
both were stale. His test DERIVES the cap rather than pinning it, so it cannot
repeat. That is the difference between fixing an instance and closing a class, and
it was found only because Standing Order 2 said to check the number rather than
read it.

### [ROUND 2] MASTER — the council is saturating the machine and it is now costing verification
**Tried:** Nothing; observed. TWO agents in a row could not complete a test run.
**Result:** OPERATIONAL PROBLEM, recorded before it produces a false number.
**Why:** WARDEN found ten concurrent `python.exe` processes and refused to report a
suite figure. HARNESS found 20-26, reached 30% in 40 minutes, stalled at 6% on a
retry, and also refused: "I am not reporting a number I did not see." `pytest-timeout`
is not installed so runs cannot be bounded. Both refusals were correct and both cost
the council its verification.
**Leaves behind:** MASTER takes the authoritative suite run ONCE THE ROUND IS QUIET,
serially, and no agent's green is trusted until then. The lesson generalises beyond
this project: nine parallel agents that each need the full suite do not get nine
suites, they get one contended machine and no reliable number from any of them.

---

### [ROUND 2] MEASURER — the grader would have scored "answer all of them" as CORRECT
**Tried:** Applied Standing Order 2 to the instrument before building on it — read
the code under `compare`'s docstring instead of trusting it.
**Result:** MEASURED — a FALSE POSITIVE in the grader, and it is the single most
dangerous defect this council has found.
**Why:** The docstring says a list of ids is compared by **SET EQUALITY**. The code
did `wanted <= found` — set **CONTAINMENT**, over every digit run in the answer.
Verified by MASTER on the fixed code: before the fix, `grade("1, 2, 5, 6, 8", <all
ids 1..1000>)` returned HEALTHY/CORRECT. **The cheapest way to pass any id-list
DABstep task was to answer "all of them."** 1480's gold is 161 of ~1,000 fee ids;
1464's is 416. The prefix case was guarded and tested; the superset case was not.
**This is what the user's tip was for.** A council chasing ten consecutive correct
answers, measuring itself with a grader that accepts a superset, would have
produced a streak and believed it. Every conclusion after that point would have
inherited the lie. It was caught by reading the code under a comment.
**Leaves behind:** Fixed — the answer's own comma list is now read and compared for
equality. MASTER re-verified: superset False, exact set True, subset False.

### [ROUND 2] MEASURER — the gold answer is sitting in the workspace, and a repeat would have read it
**Tried:** Asked what the unit of persistence is, rather than what the runner file does.
**Result:** MEASURED, VERIFIED BY MASTER — `workspace/dabstep-1464/fee_ids.txt`
holds **416 ids and IS that task's exact gold answer**, left there by the Round 1 run.
**Why:** The runner's docstring is TRUE — the gold is never passed into the run. But
the file is not the unit of persistence; the PROJECT is. The project name carries the
workspace AND the `findings`/`mem` rows that `recall()` feeds back. So running a task
a second time under the same project name measures the system once, and then measures
it again with the answer already on disk. **n>=3 is precisely what would have
triggered this** — the council's own remedy for bad measurement would have
manufactured a worse one.
**This is the failure mode MASTER named when commissioning the check** — "a runner
that leaked the gold would produce a beautiful streak that means nothing" — and it was
real, just one level out from where it was looked for. The docstring was accurate
about the file and silent about the system.
**Leaves behind:** Fixed via `LABRYNN_RUN_TAG`: every attempt gets a fresh project.
Note for the victory condition: any streak run in a reused workspace is void.

### [ROUND 2] MEASURER — corrected its own filed conclusion rather than deleting it
**Tried:** Filed a concurrency deadlock after four parallel attempts burned 30
minutes at 10s CPU with zero steps.
**Result:** FAILED, then CORRECTED — it was not a deadlock.
**Why:** A SERIAL attempt failed identically, which no deadlock explains. The real
cause: the machine at **100% CPU with 18 python processes — six concurrent pytest
suites from other council seats.** `DEFAULT_MAX_TIME_MIN` is 10, so a starved run
burns its wall budget and dies at zero steps, and **its artifact is
indistinguishable from a thrashing run's.** MEASURER was one step from reporting the
council's own test suites to the council as a Labrynn defect, and said so in the
ledger rather than quietly amending it.
**Leaves behind:** The instrument now records machine load on every row, derives
`starved`, refuses to run above 55% CPU, and KEEPS dirty/starved rows in the log
while excluding them from aggregates BY NAME. That is the right shape: the bad rows
stay visible.

### [ROUND 2] MEASURER — the variance arithmetic, and the one regime where n=3 is enough
**Tried:** Computed what sample size the council's plan actually requires.
**Result:** MEASURED — at a mid-range correctness rate, **~76 runs per task** are
needed to detect a +10pp change. **n=3 supports nothing**, which is exactly why
`apply_rules` was reverted in 2026 on "no measured improvement".
**Why the plan survives anyway:** at a FLOOR there is no variance to beat. If the
baseline is 0 of N, the first correct runs ARE the evidence, and the unit of the
claim is the whole pass rather than one task. The corridor reports which regime it
is in. So n=3 is honest while we are at zero and becomes dishonest the moment we are
not — and the instrument now says which.
**Leaves behind:** One clean data point exists, solo on a quiet machine: DABstep task
1, "how many transactions are there". **14 steps, 11 failed, 12 of the 14 took 0.000
seconds** — refused without running, each still costing a step — answer `PARTIAL
RESULT`. **Labrynn currently cannot count the rows in a CSV**, for exactly the reason
Round 1 measured: the steps go to tools that never run.

### [ROUND 2] MEASURER — named the real cost of nine parallel agents, having caused an instance of it
**Tried:** Reflected on writing `gate.get("blocking")` into the new corridor on the
same day WARDEN was removing that exact dead key from `run_health`.
**Result:** WORKED — the sharpest process finding of the project.
**Why, in MEASURER's own words:** *"a shared wrong belief isn't caught by more
reviewers — it's replicated by them."* Neither agent was careless. Both read the same
stale source and reached the same wrong conclusion independently. More eyes do not
help when the eyes share a bad premise; nine agents multiplied the error rather than
catching it.
**What actually fixes it:** making the belief UNREPRESENTABLE. `corridor.py` and
`grade.py` now IMPORT `HARNESS_NON_ANSWERS` and `HEALTHY_STOPS` from `run_health`
instead of hand-copying them, so a typo is an ImportError rather than a silent None —
the same structural move WARDEN made with `GATE_CERTIFIABLE`. Three seats reached
the same remedy independently this round, which is the strongest signal the council
has produced about what its own defect class requires.

---

### [ROUND 2] MASTER DECISION 3 — `answer_certified` must NOT read `evidence_count`
**Tried:** PROVER asked for a ruling; WARDEN's design says the three facts are
independent; MASTER's own Round 1 instinct said certification should consult the
count. Checked the premise instead of ruling from memory.
**Result:** WARDEN IS RIGHT and MASTER's Round 1 instinct was wrong.
**Why:** `GateResult.certifiable` already reads
`any(v.verdict is Verdict.GROUNDED for v in self.verdicts)` — "at least one claim
that reached recorded evidence". Grounded verdicts come FROM the ledger. So
certification already depends on there being grounded evidence, by the only path
that can judge whether the evidence SUPPORTS THE ANSWER.
Adding `evidence_count > 0` would create a SECOND path to the same underlying fact,
reached through a different mechanism, free to disagree with the first. That is this
council's dominant defect, and it would be introduced by the people cataloguing it,
inside the fix for another instance of it.
**The `-1` case resolves itself:** if the ledger cannot be read, the gate cannot
produce a GROUNDED verdict, so `certifiable` is False and `answer_certified` is
False. The independence is safe because the dependency is already there, once.
**Leaves behind:** The three facts stay independent. `evidence_count` is REPORTING,
not a term in the decision. Recorded so nobody re-opens it: a second guard on the
same fact is not defence in depth, it is a drift surface.

### [ROUND 2] PROVER — refuted his own Round 1 finding, and it was the council's own load
**Tried:** Went to fix the 432.89 s network-calling test he reported in Round 1.
**Result:** REFUTED — there is no network call and nothing to fix.
**Why:** With `socket.connect` and `create_connection` blocked, the module passes in
8.78 s with **zero connection attempts**; inside a 60-file run the test costs
**3.39 s, not 432.89 s**. His Round 1 figure was taken during a run that overlapped
his own mutants — including one that allocated 8 GB. **It measured the machine, not
the test.** The true slowest is `test_api_wiring.py` at 84.47 s.
**This is the second agent to make the same error.** MEASURER filed a concurrency
deadlock that was six concurrent pytest suites. Both were caused by the council's own
parallelism, both were caught by the agent who made them, and both were corrected in
the ledger rather than quietly dropped.
**Leaves behind:** Named as a class, because it will recur: **when nine agents share
one machine, every wall-clock measurement any of them takes is suspect.** Neither
finding was sloppy reasoning — the numbers were real, they just measured the
observer. PROVER added `test_routing_a_bogus_key_never_opens_a_socket` so the
question is settled permanently rather than re-litigated.

### [ROUND 2] PROVER — the tripwire is green, and he proved the guard can still see
**Tried:** Built the anti-overfit scanner, found it GREEN because HARNESS had landed
the fix, and refused to accept that as proof.
**Result:** WORKED — restored the offending string in memory and re-ran the scanner
over the live file: it flags **exactly the two sites MASTER named and no others.**
**Why:** "A scanner that silently finds nothing reads as a clean codebase." A guard
that is green can be green because the code is clean or because the guard is blind,
and those are indistinguishable without a deliberate positive control. He shipped
three: the incident transcribed verbatim, an f-string case, and two negatives proving
that documentation and a VARIABLE NAMED `card_scheme` are not violations.
**Leaves behind:** Nothing in 5,773 tests could see this class before. Limits stated
in the file rather than hidden: `app/` only, `"fees" + ".json"` evades it, and
BLADE's generic nouns are deliberately not banned because a nuisance guard gets
deleted.

### [ROUND 2] PROVER — both of WARDEN's handed-over tests were wrong, and one was the bug written down
**Tried:** Adjudicated the two tests WARDEN refused to edit himself.
**Result:** In both cases the TEST was wrong and the code is right.
**Why:** `test_a_healthy_run_reads_as_healthy` asserted `answerCertified is True` for
an artifact with **no gate at all** — only passable while certification read a key no
producer emits. In PROVER's words: **"the assertion was the alias, written down."**
The second pinned the advice string `gate.blocking`, a key users do not have — the
test had **pinned the typo into user-facing advice so it would survive the fix.**
**Leaves behind:** This is why the seat that owns tests must not be the seat that
owns the code. WARDEN could not have made this call about his own change without
grading his own work, and he correctly declined to.

### [ROUND 2] PROVER — the meta-check found a second live instance on its first run
**Tried:** Killed the surviving `_PAGES_BEFORE_A_SCRIPT` mutant, then generalised the
rule: a test module covering a threshold must contain that threshold's DIGITS, not
only its identifier.
**Result:** WORKED — the mutant is dead at every value (1 -> 3 failures, 2/4/5 ->
3/6/6, 10^9 -> 8 failures in 6.7 s where Round 1 HUNG at 8 GB). And the meta-check
immediately caught one nobody was looking for.
**Why:** `test_step_budget.py::test_the_note_is_never_itself_truncated` wrote
`note = "N" * (MAX_OBSERVATION_CHARS // 2)` and at cap 1 asserted `"" in out` —
passing against a function that truncates everything. A test that cannot fail,
found by a rule written to catch a different test that could not fail.
**Leaves behind:** The rule flags 3 of 282 modules, 2 genuine and 1 correctly exempt,
and ships with five controls including a digit-matcher control "without which the
rule would be vacuous" — a guard that checks itself for the failure mode it exists
to catch.

---

### [ROUND 2] MASTER — verified PULSE's import fix independently: 12.05 s to 0.05 s
**Tried:** Re-ran the exact measurement that established the defect.
**Result:** WORKED — **240x**. `import app.engines.step_budget` was 12.05 s and is
now 0.05 s.
**Why it matters beyond the number:** this is the fix that pays for the council's own
iteration. Every benchmark attempt is its own process and every test run pays it once.
A 10-task x 3-run corridor sweep is 30 processes, so this alone returns about six
minutes per sweep, and it returns far more across the suite runs that MEASURER and
HARNESS and WARDEN each could not complete. It is also a DELETION — lazy
`__getattr__`, the pattern `app/run_health.py` already documented for itself.
**Leaves behind:** Machine still shows 16 python processes, so the contention that
spoiled three separate measurements this round has not cleared. MASTER does not take
the authoritative suite run or the corridor baseline until it does.

### [ROUND 2] PULSE — fixed the moonshot scope bug and recorded why it was survivable
**Tried:** The one-line `with`-less `turn_scope` call.
**Result:** WORKED, and the comment left behind is better than the fix.
**Why:** It names the whole mechanism — the ledger key became a live
`_GeneratorContextManager`, the generator never entered, `finally: LEDGER.reset(key)`
never ran, every call minted an orphan bucket for the process lifetime, and the label
never reached a usage panel. Then the honest part MASTER had not worked out:
**"Survivable only because max_calls=1 made a per-call bucket accidentally correct."**
The bug was real and its damage was nil, and saying so is more useful than implying a
catastrophe was averted.
**Leaves behind:** That last sentence is the standard for this project's prose. A
comment that overstates the harm of the bug it documents is the same defect class as
one that understates it — both mislead the next reader about where to spend attention.

---

### [ROUND 2] PULSE — measured the import fix in a way the contended machine could not corrupt
**Tried:** A/B on `import app.engines.step_budget`, knowing three earlier
measurements this round had been ruined by machine load.
**Result:** WORKED — median **8.165 s to 0.439 s (18.6x)**, and 0.037 s once the
machine drained.
**Why the method is the finding:** wall-clock was untrustworthy, so PULSE reported a
**load-independent** figure beside it — **modules imported: 2,401 to 92, minus 96%**.
A module count cannot be corrupted by CPU contention. He also noted the AFTER
numbers were taken under HEAVIER load than BEFORE, making them conservative rather
than flattering. Three agents were burned by contended wall-clock this round; the
fourth found a number that does not depend on it.
**Leaves behind:** This is the antidote to the measurement class that produced a
false deadlock, a false 432-second test and a false hang. When the instrument is
noisy, find a quantity the noise cannot reach.

### [ROUND 2] PULSE — verified identity rather than assuming laziness is transparent
**Tried:** The three specific dangers MASTER named: registration-on-import, broken
`from app.engines import X` spellings, module identity.
**Result:** WORKED — a 20-name state probe run against eager and lazy code produced
**byte-identical output**, `diff` empty.
**Why, and the trap he nearly fell into:** `retriever` and `orchestrator` are exported
under names that are ALSO submodule names, and the eager form rebound the package
attribute from module to singleton. A naive `__getattr__` hands the SINGLETON to the
first caller and the MODULE to the second. He found it because his own first check
did `import app.engines.retriever as R` and got the singleton. The fix —
`globals()[name] = value` — reproduces the eager binding and is commented as
load-bearing.
**Leaves behind:** `__all__` was a hand-typed 20-name duplicate of the import list —
this round's headline defect class in miniature, inside the file being fixed for a
different reason. Now derived. And a note for SCULPTOR: nothing in the repo imports
any of the 20 names from the package, so the file is DELETABLE rather than merely
lazy — he stopped short because it changes meaning for callers outside the repo.

### [ROUND 2] PULSE — took the harder of two fixes because the smaller one was silently wrong
**Tried:** The retriever scope fix. The obvious move was one `turn_scope` inside the
shared `_complete`, which the code itself calls "the single choke point".
**Result:** WORKED — he refused the smaller diff, with a reason.
**Why:** `_rerank` needs a bucket per rerank; `enrich_keywords` needs one per PASS.
Putting the scope in the shared helper would have silently converted the pass-level
ceiling into a per-ROW one — **20x the intended budget**, introduced by a change that
looks like a tidy-up and reads as obviously correct. Two sites, two genuinely
different right answers.
**Leaves behind:** His proof script fails 4 ways on main and passes 4 ways after. One
detail worth keeping: on main the orphan ledger key is a live OBJECT, so a naive leak
check written as `"moonshot" in key` PASSES on the broken code. The check has to test
`not isinstance(k, str)`. A guard written the obvious way would have certified the bug.

### [ROUND 2] PULSE — a clean suite A/B, and two numbers he refused to claim
**Tried:** Ran the full suite twice in overlapping worktrees so both sides saw the
same machine.
**Result:** MEASURED — **before 10 failed / 5,696 passed; after 9 failed / 5,697
passed.** The after-set is a STRICT SUBSET of the before-set, and the 10 match
PROVER's list exactly. **Zero new failures.**
**Why the refusals matter more than the result:** he declined to claim the one test
that flipped (a load-sensitive `test_deep` case that dropped `mlp` because
`max_time_min=1` ran out of wall clock under load) and declined to claim the 655 s
wall-clock gap, because "a ~7.7 s/process saving cannot honestly account for it".
Both were available as wins and both were left on the table.
**Leaves behind:** An operational finding the council needs: his first baseline
DEADLOCKED on the shared `.labrynn/labrynn.db` against MEASURER's parallel
`run_dabstep.py` writers — 950 s CPU for 0.44 s of progress. **Anyone running the
full suite in the main tree during a corridor pass will hit this.** Use a detached
worktree. And he applied MASTER's own rule to himself: both his changes remove ZERO
model calls, so neither is a latency win — one is throughput, one is correctness.

---

### [ROUND 2] CAPABILITY — 1464's correct answer was blocked by a FILE EXTENSION, proven by execution
**Tried:** Wrote the same script twice — once to `.txt`, once to `.csv` — and asked
the live harness which it would admit. Did not read the grounding comments.
**Result:** MEASURED — it is the extension, and nothing else.
```
ids.txt : suffix gate passes=False | replayer admissible=True (reproduced=True derived=True) -> ADMITS? False
ids.csv : suffix gate passes=True  | replayer admissible=True (reproduced=True derived=True) -> ADMITS? True
```
**Why:** Identical replayer verdict, identical detail string. Not the read-back —
`_may_record`/`_verify_replay` take any path, and the automatic route at
agent_loop.py:5273 exists precisely so no read-back is needed. Not the grounding kind
— `REPLAYED_DERIVATION` applied, and the replayer is digest-based and format-blind.
**The barrier is `_DATA_SUFFIXES = (".csv",".json",".jsonl",".parquet",".tsv")` at
agent_loop.py:1145.** Task 1464 wrote `.txt`, the loop `continue`d, and a file the
replayer WOULD have certified was never offered to it. 416 of 416 correct ids, on
disk, refused for its filename.
**The anti-hallucination guarantee is untouched by fixing this** — the replay still
re-runs from the user's originals, still demands byte equality, still demands the
output move under perturbed inputs. The comment justifying the exclusion argues
against certifying a PNG, which is sound and does not reach `.txt`.
**Leaves behind:** ROUTED TO HARNESS. Recommended shape: exclude what demonstrably
cannot carry a figure (images, binaries) rather than enumerate five things that can.
And the second half, also HARNESS's: `_unread_output` already DETECTS this and
refuses — once the gate is fixed the file is admissible at the moment the gate fires,
so repair-not-refuse becomes possible. Must not be built before the gate.

### [ROUND 2] CAPABILITY — the menu advertised FOURTEEN of seventeen, not fifteen of sixteen
**Tried:** Checked the brief's own numbers against the producers rather than
accepting them.
**Result:** MASTER's framing was wrong by one, and the correction is the same defect
one level up.
**Why:** The sentence NAMED fifteen operations but ADVERTISED fourteen, because by
the only test that decides anything — does the op's name appear in the sentence the
provider reads — **"outlier handling" is prose and `outliers` is what the dispatch
answers to.** A human reading the list would tick it off; the model looking for a
callable name would not find it. On HEAD: 14 of 17 advertised, missing `derive`,
`match_rules`, `outliers`. After: 17 of 17. Net **-1 executable line.**
**Leaves behind:** He swept for other hand-typed lists and found eight prose
enumerations, seven of which are a function's own return-key descriptions — not
derivable from any registry and correct as they are. Only one was a menu. A sweep
that reports what it declined to change is worth more than one that changes
everything it can.

### [ROUND 2] CAPABILITY — putting the op on the menu was not enough, and he measured why
**Tried:** Ran the newly-advertised `match_rules` end to end on a 1,000-row ACCESS
CONTROL table with no payments vocabulary in it.
**Result:** MEASURED — `match_rules` selected 356 rules correctly, and every
`inspect_rows` call returned **50 of 356 whatever `limit` asked for.**
**Why:** The harness names `inspect_rows` as the route to read a selection back, and
that route silently truncated at 50 rows. 1480's gold is 161 ids; 1464's is 416.
**Both were unreportable through the route the harness itself recommends.** So the
Round 1 diagnosis was incomplete in a way nobody had seen: the op was invisible AND
its result was unreadable. Fixed by pricing an explicit `limit` in characters rather
than rows — default behaviour byte-identical.
**Leaves behind:** An honest ceiling, stated rather than hidden: ~90 keys per
grounded read, and a 416-key answer does not fit in one observation on a small-window
model. No capability-layer constant can change that. Which is his argument for why
the extension gate is the more important of the two findings — **the file route has
no size limit, because the evidence IS the file.**

### [ROUND 2] CAPABILITY — caught himself about to ship the exact bug he was fixing
**Tried:** Set the new character cap at 8,000, justified as "under a third of the
live 28,835 (on a 131k window) cap".
**Result:** SELF-CORRECTED before shipping, by checking `observation_cap()` instead
of trusting his own comment.
**Why:** 28,835 (on a 131k window) is derived from the MODEL'S WINDOW. The floor is 6,000 and a
subagent's is 4,000. An 8,000-character record loses its TAIL — and `truncated` and
`detail` live at the end. **He would have shipped listings that silently stopped
saying they were partial, inside a fix for confidently-wrong.** Corrected to 2,500
with 634 characters of measured headroom.
**His own line, which is the standard:** "I did not raise it to make the fixture
pass."
**Leaves behind:** Also honest about the line budget: +7 executable, not the negative
target. "Change 1 is -1. Change 2 is +8. I did not hit the negative-line target and
am not going to pretend otherwise."

### [ROUND 2] MASTER — the ledger's lost-write problem appeared in a second place, and it was mine
**Tried:** Nothing. CAPABILITY reported it.
**Result:** PROCESS DEFECT — HARNESS and CAPABILITY share one scratchpad directory
and HARNESS overwrote CAPABILITY's draft ledger entry mid-round, same filename.
**Why:** MASTER designed the inbox protocol specifically to stop nine concurrent
writers losing each other's work in one file — and then let all nine share one
scratch directory, where the identical failure was free to happen. The protocol was
applied to the artefact everyone would read and not to the workspace everyone would
use.
**Leaves behind:** Per-seat scratch subdirectories from Round 3. Nothing was lost
this time because CAPABILITY retyped it, which is luck rather than design.

---

### [ROUND 3] ADVERSARY — `derive` already does date arithmetic. The gap is the MENU, for the seventh time.
**Tried:** Before reviewing a derivation build, checked whether the capability existed
— and ran it rather than reading it.
**Result:** MEASURED, REPRODUCED BY MASTER across four unrelated domains. All pass.
```
tenure (HR)        as_of - hire_date       -> 1767 days
days_to_ship (ops) delivered - ordered     -> 3 days
cycle day (survey) tested - last_start     -> 12 days
margin (finance)   (price - cost) / price  -> 0.55
```
**Why this is the round's headline:** every fix on MASTER's own warning list is
redundant BEFORE IT IS WRITTEN. The date-difference helper — `derive` is it. The
cycle-day feature — `derive` is it, plus tenure and days-to-ship. The "common derived
columns" table — a lookup over an already-general operation. "Dates imply an
elapsed-time question" — noun-dispatch on a capability needing no dispatch.
**AND THE MODEL IS TOLD THE OPPOSITE.** All three model-facing descriptions deny the
capability: `agent_loop.py:1403-1406`, `:1513`, `:2448` all say *"Column names,
**numbers** and + - * / ** % **only**"*. A run holding three date columns reads
"numbers only" and correctly concludes `derive` is not for it. **That is what BLADE
fertility did** — it named `fertile_indicator` in a hypothesis and then said the data
could not support it.
**Seventh instance of Round 2's defect: a capability nothing names at the moment of
decision does not exist.** The fix is a SENTENCE, not an engine.
**Leaves behind:** ADVERSARY notes the `derive` docstring ALSO understates its own
code — Standing Order 2's rarer inverse, code doing something no comment claims, and
the likeliest reason nobody on this council knew, himself included.

### [ROUND 3] ADVERSARY — applied Standing Order 2 to himself and reversed his own conclusion
**Tried:** Read `_safe_arithmetic`, saw `pd.to_numeric(..., errors="coerce")` with an
explicit raise on non-numeric columns, and concluded date derivation was REFUSED.
**Result:** He was WRONG, found it by probing, and led his report with it.
**Why it matters more than the fact:** the council's standing order says prefer
execution over reading. The agent whose job is enforcing that order broke it, caught
himself, and published the correction as the first line of his report rather than
burying it. Two refuted premises in three rounds were both held by people who had
READ the code and not RUN it — `match_rules` in Round 1, `derive`'s dates in Round 3.
**Leaves behind:** his own formulation, now council policy: **a grep is evidence; a
probe is proof.**

### [ROUND 3] ADVERSARY — corrected a rule of his own rather than enforcing it
**Tried:** Checked the user's commit `22dfee4` against his Round 1 checklist, which
said ANY dispatch on the objective text is an automatic veto. The commit does exactly
that.
**Result:** THE RULE WAS WRONG. He rewrote it instead of vetoing the user's code.
**Why:** He read both regexes. `highest|largest|greatest|most|maximum|top`,
`lowest|smallest|least|minimum|bottom|fewest`, thirty relationship verbs. **Zero
domain nouns.** They fire identically on "which warehouse has the highest spoilage".
**The superseding rule, adopted:** *Dispatch on the question's GRAMMAR is admissible.
Dispatch on the question's NOUNS is contamination.* Mechanical test: swap every noun
for one from an unrelated domain — still fires means grammar, stops firing means
benchmark.
**Leaves behind:** One thing he still holds, correctly: that dispatch is used
FAIL-CLOSED (`reachable.discard("map_relationships")`), so a user asking "what makes
deliveries late?" without one of the thirty words loses a tool. SUSPECT not vetoed,
because an affordance re-admission path exists. Flagged so nobody copies the pattern
without one.

### [ROUND 3] ADVERSARY — the seventh rules-matcher WAS built, four commits after he predicted it, and a MEASUREMENT stopped it
**Tried:** Audited the merged tree's history rather than only its current state.
**Result:** MEASURED — `e50127f` built `apply_rules` with a docstring citing "DABstep
2768" and added lines containing `rule.get('card_scheme')` and `rule_aci`. Reverted by
`050cd85`. He verified the revert rather than trusting the message: `git diff
e50127f~1 050cd85 -- backend/app` is **empty**.
**Why he raised it:** it is the exact seventh implementation his Round 1 block
predicted, built four commits after that block was published — **and what stopped it
was not his veto and not the checklist. It was a measurement.** "No measured
improvement; the variance between two runs of one task is larger than any effect
claimed."
**Leaves behind:** the strongest argument in the project for MEASURER's seat. A
published standard did not prevent the thing it described; an instrument did.

### [ROUND 3] ADVERSARY — named a trap that Round 3 would otherwise walk into
**Tried:** Asked what breaks if derivation gets EASIER.
**Result:** A live, specific hazard nobody had considered.
**Why:** `antihallucination.py` refuses a claim naming a column that does not exist
(`:248`, `:305`, `:315` — and `:315` records a CORRECT answer once refused this way).
**A derived variable is by definition not an original column.** So if derivation
improves and that gate is not taught about derived columns, Round 3 converts "will
not derive" into "derives, then refuses its own answer" — strictly worse, because it
burns the steps first.
**Leaves behind:** Same diff, same owner. WARDEN holds `antihallucination.py`. Routed.

### [ROUND 3] ADVERSARY — the bar for a new engine, and the sentence that settles this round's brief
**Tried:** Set the standard MASTER asked for, then tested the user's brief against
the project's own measurements.
**Result:** Five conditions, and one that outranks them.
**Why:** The five: name the existing engine that would have to change and why it
cannot; prove absence BY EXECUTION not reading; write the sentence a user who never
heard of either benchmark would say; add no second spelling of an existing semantic
decision; pay for itself in lines. **The one that outranks them:** *the authorisation
to add an engine is not evidence that one is needed — it is the removal of an
obstacle, not the supply of a reason.* And the observation that the user also
authorised REMOVING engines, which this council has cited exactly zero times: "a round
that reads 'you may add or remove' and hears only 'add' has told you which way its
thumb was already pressing."
**His summary of the project's evidence, which is now the thesis:** *"Labrynn's
measured failure mode is not missing capability — it is capability the model cannot
find. An engine added this round is more surface for that same defect to hide in."*
Three confirmations: `match_rules` existed and was unreachable; `derive` handled dates
and was undescribed; twelve of twenty-six tools had zero calls across 183 steps.

---

### [ROUND 3] PULSE — corrected his own Round 1 headline measurement: it read the wrong database
**Tried:** Re-derived the per-step timing for benchmark runs.
**Result:** REFUTED HIS OWN ROUND 1 FIGURE. VERIFIED BY MASTER.
**Why:** His 7.00 s median step (n=2,544) came from `.labrynn/labrynn.db`. MASTER
checked: that database holds **251 projects and every one is `proj-*`** — zero
`dabstep-*`, zero `blade-*`. It is the product/chat path, and the benchmark runners
never write to it. The real benchmark figure, from the corridor's own rows, is
**58.1 s per step — 8.3x his number.** Every budget built on 7.00 s was wrong.
**What survives, and he identified it himself:** `stepSecMax` (longest tool execution
per attempt) is 7.1-12.0 s against a 58.1 s median step, so the model still dominates
on both paths. **Every conclusion drawn from the RATIO stands; only the absolute
seconds move.** That is the right way to report a broken measurement — say exactly
which conclusions die and which do not, rather than retracting everything or nothing.
**Leaves behind:** Third agent this project to refute their own finding. The pattern
across all three is identical: the number was real, it just measured something other
than what was claimed.

### [ROUND 3] PULSE — found our signature defect inside the instrument, before the baseline ran
**Tried:** Checked `corridor.py`'s `TIMEOUT_SEC = 1200` against the measured step rate.
**Result:** MEASURED — the justification contradicts the data, and the consequence is
the exact defect this council exists to hunt.
**Why:** The constant is justified in-file as "a healthy serial attempt takes 6-10
minutes". Completed attempts ran 73-815 s, and 815 s is 13.6 min — already outside
the stated range. At 58.1 s/step a 17-step run needs 988 s and a 19-step run 1,104 s
BEFORE setup. So a healthy hard run sits barely inside the timeout, and any
above-median step pushes it out, **where it is logged `crash: timed out` and is
indistinguishable from a genuine hang** — on precisely the hard tier the corridor was
built to measure.
**Two states collapsed into one, inside the instrument.** Routed to MEASURER as
time-critical, before the n>=3 pass fires.

### [ROUND 3] PULSE — a guard that catches what two plausible inspections both miss
**Tried:** Landed the structural refusal for a non-str LLM scope, then checked what a
reasonable reviewer would have caught without it.
**Result:** WORKED — 5 failures on main, 0 with the guard. And the finding is inside
the proof.
**Why:** His check 5 — "no non-str ledger bucket exists" — **PASSES ON MAIN.** The bad
construction succeeds, records nothing, and leaves no bucket, so a ledger sweep
reports clean. That is the SECOND plausible check for this defect that passes on a
tree that has it; his Round 2 note found the first (`"moonshot" in <object>` never
matches, so a label-grep passes too). **Two independent inspections miss it. Only a
type check at the construction site sees it.**
**Leaves behind:** "Structure beats telling", stated in the currency this council
accepts — not as a principle but as a check that would have missed it. He also chose
the CONSTRUCTOR over the apparent choke point (`TokenLedger.record`) with a reason: a
TypeError from `record()` fires AFTER the provider call, tokens already spent, in a
path documented as never raising. Earlier and complete beats obvious.

### [ROUND 3] PULSE — refused to build the quarantine cache, and refused to let his own envelope be misused
**Tried:** Grepped every stored log, artifact and jsonl in the repository for the
provider quarantine firing.
**Result:** ZERO HITS. He declined to build persistence for it.
**Why:** "A payoff times an unmeasured probability." And the failure mode is WORSE
than the status quo: a stale quarantine is one this process never measured and cannot
unlearn, so a vendor fixes an endpoint and every future process on the machine routes
around it silently forever. He cites the recorded precedent — `require_parameters`
took 14 endpoints to 0 on reasoning rather than observation. His alternative costs one
field on a corridor row and settles it with data.
**And the second refusal is rarer:** he stated plainly that the compute half of his
own envelope is **not at risk — 543x headroom, 0.0092 ms against a 5 ms budget** — so
that "PULSE's budget is not available as a stick to beat a correct design with. If the
detector is rejected it must be on whether it is RIGHT." An agent declining to let his
own constraint be used as a proxy argument.
**Leaves behind:** Two real risks he named in advance instead: a detector implemented
as a sentence in the STABLE preamble kills the cached prefix for the whole run AND is
advice, which has been measured failing four times; and whatever fires must LATCH,
because a hypothesis naming a non-column feature stays true every subsequent step, so
a naive detector fires on all of them and costs tens of thousands of tokens rather
than 300.

### [ROUND 3] MASTER — two seats independently found the same dead subsystem from opposite ends
**Tried:** Connected SCULPTOR's Round 1 deletion candidate to PULSE's Round 3
throughput constraint.
**Result:** They are the same object, and the case for removing it is now threefold.
**Why:** SCULPTOR found the internal gRPC bus has **zero in-process clients** — 3,300
lines whose entire contribution is a status string on a settings page — and that it
carries an **open consent bypass** documented in the codebase's own voice. PULSE
found, independently and for unrelated reasons, that `DEFAULT_PARALLEL = 1` because
`--parallel 4` was measured dead, and `corridor.py`'s own comment names the suspect:
"the machine runs one gRPC engine bus on :50051 that every [loop contends for]".
**So the hypothesis is that every benchmark process starts a server on the same port,
they collide, and the contention that forces every measurement this council takes to
run serially is self-inflicted by a subsystem nothing uses.**
If it holds, one deletion removes 3,300 lines, closes a consent bypass, and makes
every future measurement **4x cheaper** — n=3 falls from 5.7 h to 1.4 h.
**Leaves behind:** Testable for the price of an env var: set `ENABLE_GRPC_SERVER=false`
and retry `--parallel 4`. Routed to MEASURER as a TEST ONLY. The deletion is product
surface and the user's decision, already flagged and not yet made.

---

### [ROUND 3] MASTER — three of my own claims were wrong in one exchange. Corrected here.
**Tried:** Connected SCULPTOR's dead gRPC bus to PULSE's serialisation constraint;
proposed that the promotion gap and the derivation gap were one defect; tried to
verify LINKAGE's drop count.
**Result:** ALL THREE WRONG. Recorded because the ledger is worth nothing if it only
catches other people's errors.

**(1) The gRPC-serialisation connection is FALSE.** MEASURER refuted it by reading
imports rather than running an experiment: `start_grpc_server` is called from
`app/main.py` ALONE, in the FastAPI lifespan. Benchmark runners import `AgentLoop`
directly and never go through `main.py`, so **no benchmark process has ever listened
on :50051**, and `app/engines/*.py` has zero gRPC references so the loop never
contacts the bus either. Disabling it cannot change corridor throughput. MASTER built
a three-way argument (3,300 lines + a consent bypass + 4x throughput) on a premise
nobody had checked. The first two remain true; the third was invented.

**(2) The "two gaps are one defect" framing is FALSE, and LINKAGE refuted it
precisely rather than accepting the flattering merge.** His argument: the promotion
gap IS Round 1's class verbatim — a fact in two places, `_TOOL_TO_CAPABILITY` (15)
against the tool enum (30). The derivation gap is NOT a stale copy; nothing holds
"the fertile window is derivable" in one place and a wrong copy in another. It is a
MISSING COMPARISON between two things the harness already holds. **His separating
test, which settles it:** mapping `test_hypothesis` recovers 549 discarded steps and
ZERO derivations; a derivation detector recovers ZERO of the 817 drops. Neither
predicts the other. He also noted Round 3's own opening paragraph already disconfirmed
the merged version — "the menu is now fixed and TODAY'S RUN STILL FAILED" — and
declined the broader class "the harness holds enough to act and does not act" because
it "describes almost every bug in this file's history, and a class that broad stops
predicting."

**(3) My verification query was wrong twice.** I queried `steps.tool` (no such
column), then `steps.payload["type"]` (which holds EXECUTION/OBSERVATION — the
product path), and got **0** against LINKAGE's 817. I did not report the zero. The
tool records live in `runs.state` and NESTED inside `steps.payload`; once found, the
direction is confirmed — `test_hypothesis` 154/105 and `screen_leakage` 163/45 are
among the most-used tools and both are unmapped.
**Leaves behind:** the rule I have been holding others to, applied to me: **when your
number contradicts a careful agent's, suspect your instrument first.** Third broken
measurement of mine this session, after the -4,127 line delta and the +44,572.

### [ROUND 3] LINKAGE — the loud drop landed, and the worst case was a message that could not name anything
**Tried:** Made both bare `continue` branches in `from_agent_steps` append to `skipped`.
**Result:** WORKED. **Drops reported before: 0. After: 1,199.** +14 executable lines,
378 pipeline tests green.
**Why no new plumbing was needed:** `skipped` was ALREADY wired to `skipped_out`, the
stored `dropped` column and `droppedStepCount`. The reporting path was finished; those
two branches simply never entered it. **817 of the 1,199 are steps that SUCCEEDED, and
549 of those 817 (67%) are the grounded measuring and safety routes.**
**The finding worse than "silent":** on **12 runs every promotable step was unmapped**,
so the function raised "No replayable steps in this investigation" and printed
`skipped[:3]` **from an empty list**. The one message whose entire job is to name what
went missing could not name a single thing. Now 0 of 12, verified end to end.
**Leaves behind:** He did NOT add the three `_TOOL_TO_CAPABILITY` entries, with a
reason: a mapping to a capability the registry does not hold is rejected by
`registry.invoke` AT REPLAY — a pipeline that validates at promotion and fails when
the schedule fires. CAPABILITY registers them first.

### [ROUND 3] LINKAGE — argued each of the fifteen, and refused the one that looks obvious
**Tried:** Applied one test to every dropped tool: on a scheduled re-run against new
data, does omitting this step change the ANSWER or the SAFETY of the answer?
**Result:** 3 map, 1 becomes metadata, 11 do not. **Measured payoff: 182 of 252 runs
(72%) gain a grounded step; 10 of the 12 unpromotable runs become promotable.**
**Why the refusals are the valuable half:** `write_file` (4 uses) looks like it should
map and **must not** — its content is model-authored, so promoting it lets a schedule
re-emit an invented figure as a file a later step reads: the exact circularity
`_project_ledger` exists to refuse. `read_file` (150) is exploration that feeds the
model, and on replay the model is not there. `record_hypothesis` (105) computes
nothing, so a capability would be "a no-op wearing a step's clothes" — but it is the
PRE-REGISTRATION, and a pipeline that re-runs a test without the hypothesis it was
registered against "turns a prediction into a story on every replay", so it belongs in
the `provenance` dict the function already accepts. And `open_page` he would map in
principle and declines to, because it has **zero observations in 253 runs** — "building
for a tool nobody has used is the speculation the line budget exists to refuse."
**The coupling he offers in place of the one he rejected, and it is real:**
`record_hypothesis` is one of the fifteen dropped tools. So if a derivation detector
were ever built, **it would have no input on any replay** — working in the run that
found the problem and silently not working in the pipeline the user schedules. "The
two defects do not share a cause; they share a victim, and the victim is in my file."

---

### [ROUND 3] SCULPTOR — retracted his own SAFE deletion before anyone spent it, and named why his method was blind
**Tried:** Re-validated the Round 1 deletion bank against runtime-name resolution.
**Result:** **S7 WAS WRONG.** `config.OPENROUTER_BASE_URL` is NOT dead.
**Why:** It is read at `llm_factory.py:529` as
`getattr(settings, f"{spec.name.upper()}_BASE_URL", ...)` — **the attribute name is
built at runtime**, so no grep for the literal can find it. It is a per-provider proxy
override. Deleting it would not have raised; it would have **silently dropped the
override**, which is the worst failure shape available.
**The part that matters more than the fact, in his own words:** *"the prose was right
and I overrode it"* — `config.py:29` says the provider "needs a key AND a base url",
and he marked the field dead because a token count disagreed with a true comment.
**"In Round 1 I argued comments are evidence; here I failed to read one as evidence."**
Standing Order 2 violated by one of the agents whose findings established it.
**Leaves behind:** He then re-validated the WHOLE bank against the six runtime-name
sites in `app/` — S1 through S6 unaffected, bank stands at ~4,399 lines. A retraction
that checks its own siblings rather than just withdrawing one item.

### [ROUND 3] SCULPTOR — declined a deletion, and the reasoning is the better half
**Tried:** Was invited to delete `app/engines/__init__.py` entirely, since nothing in
the repo imports any of its 20 names.
**Result:** **DECLINED.**
**Why:** PULSE already took the entire measurable win (18.6x, -7.73 s/process). What
remains is ~15 lines costing nothing, and **"deleting them is as speculative as
keeping them — of the two, the one that CHANGES BEHAVIOUR owes the argument and does
not have one."** That is the deletion seat refusing a deletion on the same evidential
standard it applies to additions.
**And he found a real defect while declining:** `from app.engines import
retriever`/`orchestrator` resolve to **the module or the singleton depending on import
order** — demonstrated in two fresh processes. The docstring claims the rebind
reproduces the eager binding exactly; for those two names it does not. Routed to PULSE.
**Leaves behind:** the deletion he DID take was three misspelled back-compat aliases
from the `Labryn`→`Labrynn` rename, zero callers, **-3 executable lines** — and he
answered "backward compatibility for whom" rather than assuming: no `pyproject.toml`,
no `setup.py`, no `setup.cfg`, nothing published, so no out-of-repo caller can exist.
One of the three was also imported and never used.

### [ROUND 3] SCULPTOR — the bar for a new engine, from the deletion side
**Tried:** Answered MASTER's question about new engines independently of ADVERSARY.
**Result:** NO, and nothing had actually proposed one.
**Why, and this is the operational argument ADVERSARY's five conditions were missing:**
**a 31st tool must be hand-added to TEN enumerations** — the tool enum, `_dispatch`,
`REQUIRED_ARGS`, the TOOLS signature block, `PROPERTY_OWNERS`, `_GROUNDING_TOOLS`,
`_DATASET_REACHABLE`, `_TOOL_TO_CAPABILITY`, `REPLAYABLE`, `_NEEDS_PROJECT`. **Every
one of this codebase's six worst bugs was a table that stopped agreeing.** An op
inside `transform_data` inherits the op log, replay, flow record and sensitivity probe
with zero plumbing.
**His bar, which MASTER adopts alongside ADVERSARY's five:** *a new engine needs a
different LIFECYCLE — its own state, failure modes and cadence — not a different verb.*
`run_health.py` earned its file on that test. "The derivation work reads a file,
matches rows, writes a file: that is `transform_data`'s lifecycle exactly."

### [ROUND 3] SCULPTOR — answered HARNESS's hesitation about deleting dead flexibility
**Tried:** HARNESS left `_ALWAYS_PRECISE` (~13 lines) and `_as_union`'s catch-all
(~36) undeleted because the catch-all remains correct general behaviour and he did not
want to destroy the memory of why it exists.
**Result:** The hesitation is answered by measurement.
**Why:** The hazard the catch-all guards — providers silently dropping undeclared keys
— **is recorded six times inside `ACTION_SCHEMA` at live sites.** Deleting this copy
destroys no memory. His formulation: **"Dead flexibility is not insurance; it is
untested code with a reassuring name."**
**Leaves behind:** He specified both deletions by ANCHOR TEXT rather than line number,
after reading `_ALWAYS_PRECISE` at 3316 and then 3339 minutes apart. Adopted as a
council rule. He also caught that `_ground_gate`'s docstring justifies itself by
naming the catch-all — the conclusion stays true, the mechanism will not exist, so the
prose must be corrected in the same diff.

### [ROUND 3] MASTER — I never published the Round 3 claims table, and two agents collided
**Tried:** Sent Round 3 assignments as nine separate messages.
**Result:** PROCESS FAILURE. SCULPTOR and CARTOGRAPHER both edited `orchestrator.py`.
**Why:** The claims table existed in nine messages and in no file. That is a fact in
nine places with no mechanism making them agree — **the exact defect this council
exists to hunt, committed by its coordinator, inside the mechanism built to prevent
it.** Nothing was lost only because git merged non-adjacent hunks; SCULPTOR reports he
was "one edit from a silent overwrite" and CARTOGRAPHER independently flagged the same
file having "an unannounced concurrent editor".
**Leaves behind:** Table now published in COUNCIL.md. Both agents proposed the rules
that follow and both were bitten before proposing them: specify edits by ANCHOR TEXT
never line number, and re-execute any finding older than one round before building on
it. Round 2's inbox protocol solved lost writes in the LEDGER and I never applied the
same thinking to the CODE.

---

### [ROUND 3] PROVER — priced the alternative before raising a bound, because the bound's own note demanded it
**Tried:** The ceiling decision HARNESS handed him.
**Result:** Raised `PREAMBLE_WINDOW_SHARE` 0.27 to 0.29 (8,640 to 9,280) — AFTER
measuring the option the constant's own comment ordered him to consider.
**Why:** The note says *"A FIFTH increase should be resisted... but MEASURE it
first."* So he measured: deduping every repeated `description` in the wire schema
saves **85 tokens** against the **438** needed. The cut cannot cover it, and closing
the gap would require removing whole op variants — a structural change nobody has
scoped. **His formulation: "a raise whose alternative was never priced is not a
decision, it is a default."**
**The trade, stated checkably:** 438 tokens is 1.4% of the 32,000 floor this bound is
written against and lands in the CACHED prefix, while a wasted step carries a full
preamble AND a full observation — over 10,000 tokens. So it breaks even against one
wasted step in twenty-three, and HARNESS measured it preventing **thirty-seven**.
**Leaves behind:** headroom left deliberately tight at 202 tokens (2.2%) because the
previous entry ran on 2 tokens on purpose — "this bound is meant to bite and I have
not softened it" — plus written terms for a sixth increase, "because five consecutive
'worth more than it costs' verdicts is how a bound stops bounding." Both bare `8640`
literals now import `ALPHA_RUN_CEILING`; the class is closed.

### [ROUND 3] PROVER — the prompt contradicts itself about one argument, on every call, and it is MASTER's diff
**Tried:** Ran the two red tests to ground rather than updating them.
**Result:** MEASURED, VERIFIED BY MASTER from the live `ACTION_SCHEMA`. The model is
shown both of these in the same prompt, same turn:
```
path : "File path for read/write/edit_file."                     <- false for search_files
glob : "...search_files has no `path`."                          <- false, it now does
```
**Why:** MASTER's earlier `search_files` change made `_dispatch` read `path` — correct,
and measured (DABstep 1753 had the harness scanning `**/*` and answering about the
whole workspace). But the args map is DERIVED from `_dispatch`, so reading an argument
made it ADVERTISED, carrying a description written for other tools. **Reading an
argument defensively and advertising it are different things, and the derivation
cannot express the difference.**
**He left both tests RED** rather than weaken them or mark them xfail: *"a false
sentence in the prompt should not coexist with a green suite."* Routed to HARNESS with
the decision — tolerate-don't-offer, or genuinely offer — because only the author of
that branch can say which was intended.
**And a second instance found while measuring the first:** the invariant was only ever
true BY ACCIDENT. **`design_pipeline` has been carrying two descriptions since the
swap landed and nothing could see it.** The file's own docstring already asserted the
rule the code never held — Standing Order 2 inside `tests/`.

### [ROUND 3] PROVER — confirmed the derivation premise, and specified the detector NOT to make the claim it cannot support
**Tried:** Built the tests before the code, over two domains sharing no noun with each
other or any benchmark (workforce hire-dates, logistics dispatch/delivery).
**Result:** 16 green, 1 strict xfail, **7 mutants killed**. And the premise is
CONFIRMED by real runs: at the moment a run said "the dataset does not contain a
tenure_days column", `registered` held the feature, `ledger.known_columns()` held the
columns, and surface forms ruled out a spelling. **Both halves present, nothing
compared them — in both domains.**
**The specification is the valuable part, and it matches CARTOGRAPHER independently:**
the detector must **not** claim "this is derivable" — proving that requires knowing
what the variable MEANS, the one thing the standing constraint forbids. The claim is
only *"you named it, it is not a column, you have not tried."* **"Not derivable" is
answered by attempting and failing, not by the harness ruling in advance.** That is
what keeps the detector bounded: fire once, be answerable, never ask twice.
**Leaves behind:** mutation found a vacuous fixture in his OWN file — `no_surface_forms`
killed only the logistics half because the workforce column had no underscore. Third
round running, third time a mutant found what reading could not. He also DECLINED the
general form of his threshold rule: across 283 modules it produced 2 candidates, both
false positives. *"A value match with no name link is a coincidence detector."*
Declined in the open rather than omitted.

### [ROUND 3] MASTER — reconciling MEASURER and PROVER on derivation. They do not disagree.
**Tried:** MEASURER measured the class at ZERO in 273 runs. PROVER confirmed the
premise holds in real runs. Both are careful; both cannot be ignored.
**Result:** They measured DIFFERENT THINGS and both are right.
**Why:** MEASURER measured the FREQUENCY of the failure in the corpus — how often does
Labrynn abstain on a variable it could have derived? Answer: zero in 273 runs.
PROVER measured whether the SIGNAL EXISTS when the failure does occur — are both
halves in the run state at that moment? Answer: yes, in two domains.
**So the detector would be CORRECT and would RARELY FIRE.**
**THE KILL CONDITION THEREFORE STANDS. No detector is built this round.** The user's
rule is frequency-based — a fix helping 2-3 memorable runs is benchmark-specific — and
the measured frequency is zero. A correct mechanism for a problem that does not occur
is still the thing we were told not to build.
**What is NOT wasted:** PROVER's reference implementation, 16 tests, 7 killed mutants
and two non-benchmark fixtures are a standing asset. If MEASURER's corridor ever shows
the class at a real rate, the build is repointing one function and deleting an xfail —
"every case, fixture and mutant survives unchanged." That is the correct outcome for a
hypothesis that was worth testing and did not earn a build.

---

### [ROUND 3] WARDEN — 22% of all gate results were refused for a reason no reader of the payload could see
**Tried:** Measured all 483 stored gate results rather than the 26 MEASURER sampled.
**Result:** MEASURED, REPRODUCED BY MASTER — and it is a PROOF, not a sample.
```
483 total | 85 certifiable (17.6%) | 398 refused
  vacuous          143
  >=1 blocking     125
  BLOCKED NOTHING  130   <- refused with nothing blocking
```
**Why the 130 is the finding:** 108 of them hold at least one GROUNDED claim and zero
blocks. Since `certifiable = safe AND >=1 grounded AND NOT unresolved`, the third
conjunct is the ONLY thing that can have denied them — **and `to_dict()` did not
serialise `unresolved`.** So 22% of every gate result this system has produced was
refused for a reason that never left the process. Not inferred from a sample; derived
from the conjunction.
**This is Round 2's `blocking`/`blocking_count` defect again, one field over** — a fact
computed, used in a decision, and not exposed. Fixed with one key: pure disclosure,
nothing about blocking or certification changes.

### [ROUND 3] WARDEN — the refusals are mostly RIGHT, so weakening the gate is the wrong fix
**Tried:** Read the actual blocked spans instead of assuming the refusals were noise.
**Result:** MOSTLY CORRECT IN KIND. `affected`, `impacts`, `resulting in` are genuine
causal over-claims on correlational evidence; `Year-over-year` with no time points is
correctly refused.
**Why that matters more than a fix:** the easy move was to loosen the gate and watch a
number improve. He measured that the gate is doing its job and located the defect
somewhere else entirely: **correctly identifying one bad word has only one available
response — discard 153 correct figures alongside it.**
**The proportionality, measured across the 125 refusals that had a block:** median
**17.5%** of claims blocking, and **42% refused over 10% or fewer of their claims.**
Round 1's anecdote — "153 grounded versus 1 ungrounded is still the same verdict" —
turns out to be the MEDIAN case, not an outlier.
**Leaves behind:** he flagged one bucket he could NOT adjudicate — bare small integers
(32, 16, 18, 37, 39), likely `n` or `df` quoted from tables. Named as unresolved rather
than folded into the favourable count.

### [ROUND 3] WARDEN — publish-and-name instead of refuse, and everything it needs is already computed
**Tried:** Asked whether whole-answer refusal is the right RESPONSE, rather than
whether the gate is right.
**Result:** A design argument with the machinery already in the building.
**Why:** Refusal is right when the unsupported span CARRIES the conclusion and wrong
when it is INCIDENTAL, and the gate cannot tell which — nor should it. But refusal is
not the only tool available: `annotated()` already returns the text unchanged with
verdicts beside it, `confidence` already computes the grounded/judged ratio, and
`verdicts` already carries every span. **Everything needed to publish 248 figures and
name the 3 is already computed, and the decision collapses it to a boolean.**
**What it still refuses, per ADVERSARY's standing rule:** every vacuous answer (all
143), any CONTRADICTED span (a gap is not a disagreement), and **certification is
unchanged — nothing newly certifies.** What changes is whether the work is destroyed
or delivered marked.
**The asymmetry that decides it:** refusing an honest answer pushes the run toward a
confident guess (measured, DABstep 2697); naming a span costs one sentence.
**Leaves behind:** not implemented — the refusal site is `agent_loop.py`, not his file.

### [ROUND 3] WARDEN — over-abstention IS a hallucination, and that reframing makes it checkable
**Tried:** Asked whether over-abstention is detectable with available signal.
**Result:** NO for derivability, YES for what actually goes wrong — and the second
answer is the round's best piece of reasoning.
**Why:** Proving "X cannot be constructed" is a universal claim over every computable
function of the data, and confirming it needs domain knowledge the harness must not
have — *"that the fertile window comes from cycle dates is a fact about biology, not
the dataset."* So he refused to build a derivability rule, correctly.
**But the failure is a CONFLATION of two different claims:** (i) "there is no column
named X", which is checkable and the run holds the profile; and (ii) "X cannot be
constructed", which is not checkable and whose only evidence is a failed attempt.
**Both failing runs asserted (ii) while holding evidence only for (i). That is an
ungrounded claim** — which makes over-abstention the same defect as fabrication,
pointed at the data's limits instead of its contents, and therefore already inside
this gate's remit.
**And he measured what the gate checks instead:** the fertility text, the 2557 text and
a bare "Not Applicable" are ALL vacuous and all refused identically — while *"There is
no fee_id column in payments.csv"*, which is exactly what the refusal message demands,
is ALSO refused, and *"All 12 columns were checked and none can produce the answer"*
PASSES. **The discriminator is "contains a figure or a known column name", not
"established the absence". The gates fire here and cannot discriminate.**

### [ROUND 3] WARDEN — tested ADVERSARY's trap and killed it
**Tried:** Executed the derived-column hazard across four ledger states rather than
reasoning about it.
**Result:** **NOT REAL. Dropped.** Column never computed -> refused. Derived column
with the derivation not recorded -> refused. Derivation recorded as
`REPLAYED_DERIVATION` -> certifiable. Derived column re-profiled -> certifiable.
**Why:** The gate judges the FIGURE, not the column name. On the entity path a claim
naming `tenure_days` produced no verdict about the column at all. Derived provenance is
already accepted exactly as ADVERSARY argued it should be.
**Leaves behind:** ADVERSARY raised it from reading and said it should be checked;
WARDEN checked it and it was wrong. That is the loop working — a hazard named by one
seat and retired by another in the same round, at the cost of one probe.

---

### [ROUND 3] HARNESS — corrected four of MASTER's instructions, each with a reason
**Tried:** Executed the brief instead of following it.
**Result:** Four corrections, all upheld.
**(1) The line cap was stale.** The brief said `agent_loop.py` is 12,618 and "may only
fall". **The file was 12,763 when he opened it** — the user's merge `b6c44d0` added
145 lines. He could not meet 12,618 without deleting other people's code, so he held
the INTENT: no net growth from his own edits, paid out of his own prose. **12,763 to
12,763.** Correct call, and he asked MASTER to restate the cap against HEAD rather
than quietly ignoring it.
**(2) MASTER's recommended fix shape was wrong, and he built it before rejecting it.**
The brief endorsed a DERIVED ALLOW-LIST (`wt.TEXT_SUFFIXES | {...}`) — shorter,
derived, the council's preferred shape. He built it and threw it away: **"an
allow-list fails CLOSED, which IS the bug. A deny-list fails OPEN: one cached
`verify`."** When one failure mode costs a correct answer and the other costs a
function call, take the cheap one even though the list is longer. He then cut his own
deny-list from 25 entries to 11 — "a sandbox script does not write a `.dll`".
**(3) Only ONE of three descriptions was false, not three.** `_OP_ARG_SCHEMA`'s
"numbers... only" DENIES dates; the other two merely OMIT them. He fixed the denial at
its source and deliberately added no prose to the other two, because adding sentences
to the TOOLS block is advice — measured failing six times — and is STABLE-block tokens
paid on every call.
**(4) ADVERSARY's `data_engine` docstring claim was wrong, and MASTER had routed it.**
Confirmed by MASTER at `data_engine.py:1074`: it already says "AND DATES ARE NUMBERS
HERE, in DAYS" and already names tenure, age, days-to-ship, time-to-churn. Routing
withdrawn from CAPABILITY.

### [ROUND 3] HARNESS — caught his own proof being worthless before reporting it
**Tried:** A two-sided proof of the suffix-gate inversion.
**Result:** The first draft was bad and he said so.
**Why:** The "before" run failed 15 tests with `AttributeError` — **which proves a
rename happened, not that behaviour changed.** He rewrote `_gate()` to read EITHER
constant so the identical check runs against both versions, and got a real result:
**7 failed / 9 passed before, 16 passed after.**
**Leaves behind:** an honest asymmetry he found by reading rather than being asked —
`replay.invariant_cells` returns `[]` for non-CSV, so `.txt` gets the whole-file
`derived` bit and no per-cell scrutiny. **Not a new weakening**: `.json`, `.jsonl` and
`.parquet` were already admitted on that same single bit. Naming the limitation of his
own fix rather than leaving it to be discovered.

### [ROUND 3] HARNESS — refused to write the hand-kept set, and found a shape with no second copy
**Tried:** PROVER's routed question: does `search_files` TOLERATE `path` or OFFER it?
**Result:** TOLERATE — settled by his own comment: *"Honoured AND SAID, so the next
call uses the argument the schema names."* The schema names `glob`.
**Why the implementation matters:** PROVER suggested `_DELIBERATELY_UNOFFERED`, a set
listing args to read-but-not-advertise. **He refused it — "a hand-kept set beside a
source-derived map is the defect class we exist to kill, and I would be committing it
inside the fix for it."** Instead the dispatcher SAYS which kind of read it is:
`path = _tolerated(action, "path")`. The source parser matches literal
`action.get("<const>")`, so the helper is **invisible to the derivation by
construction**. One helper, one call site, map still derived, no second list.
**And it gave tokens back:** `path`'s description was riding on every turn because
`search_files` is `_ALWAYS_PRECISE`. Alpha scenario 9,143 to 9,078. **Round 3 net
token delta: -56**, so PROVER's headroom is slightly larger than he measured.
**Pinned from both sides:** a runtime check that `path` is still HONOURED — without it
"do not offer" silently becomes "do not accept" and re-opens DABstep 1753 — and a
schema check that it is not advertised.

### [ROUND 3] HARNESS — proved the derivation end to end, and then argued against wiring the thing that does it
**Tried:** Ran `derive` on the failing run's own file.
**Result:** REPRODUCED BY MASTER — `derive("DateTesting - StartDateofLastPeriod")` on
`fertility.csv` returns **275 rows, range 0-37, mean 15.47**: a cycle-day
distribution. The run said it could not construct a fertility indicator. **It is one
op over two columns it already had.**
**And the signal is confirmed in the stored artifact:** `findings.labrynn` holds
`pre_registration[1].feature == "fertile_indicator"` three times over, and
`evidence.labrynn` holds four `dataset_profile` items listing the 11 real columns.
Both in run state at once.
**But "nothing compared them" is true only of the AgentLoop path.**
`FactCheckerEngine.check_hypothesis` does exactly this comparison, is called from
`orchestrator.py:437` and nowhere else — the built-but-unwired class again. Tested on
the real artifact it returns `derivable=True`, and True for tenure, days-to-ship and
margin.
**He still says DO NOT WIRE IT IN**, and the reason is the council's own rule: **it
returns a LABEL, and a label is advice.** Worse, its "uncertified exploration" branch
would attach a discouraging note to a hypothesis that IS derivable — reinforcing the
abstention it was meant to prevent. What a harness-does-the-conversion version needs is
the bit underneath turned into an ACTION. He did not build it, because the ruling says
test before building.
**Caveat he volunteered:** `check_hypothesis` is a substring scan, so on the real
artifact it matched the CONTROLS named in the sentence, not the two date columns
actually needed. **Right verdict, partly wrong reason** — which is exactly why
CARTOGRAPHER independently refused to hang a verdict on it.

---

### [ROUND 3] PROVER — deleted a test that would have gone green by rewarding the wrong build
**Tried:** Went back to the file he wrote yesterday after MEASURER's count refuted its
premise.
**Result:** Corrected his own work, and the sharpest single act of the round.
**Why:** His file contained a **strict xfail as a BUILD-ME flag** — the convention
`test_pipeline_fragments.py` uses to stop a known gap being assumed closed. He deleted
it rather than relaxing it, with the reason: **left in place it would have gone GREEN
the moment somebody built the detector, rewarding a build for a class with no
members.** A test that pays out for constructing the thing the evidence says not to
construct.
**What he kept and why:** the header now opens with the refutation; the premises in
section 1 still stand, so the file becomes a RELIABILITY instrument rather than a
derivation one; the specification is held in reserve and explicitly not recommended.
He also recorded what it CANNOT reach — (a*) is semantic synonym resolution, which no
name-to-name comparison can perform, and (c) attempted-and-wrong is untouched by a
"you have not tried" detector.

### [ROUND 3] PROVER — refuted MASTER's sequencing premise, which MASTER had relayed unchecked
**Tried:** Checked whether deleting `_ALWAYS_PRECISE` would break the suite.
**Result:** **MASTER'S PREMISE WAS FALSE.** VERIFIED BY MASTER after the fact:
`grep -rn "import.*_ALWAYS_PRECISE" tests/` is **empty**. All five references across
three test files are PROSE. Deleting it breaks nothing.
**And he proved it dead rather than assuming:** emptied it to `frozenset()` through the
source mutator — 62 passed, 1 failed, and the 1 is his own pre-existing deliberate red.
**Why the two-file commit is still right, for a better reason:** four docstrings would
describe a constant that does not exist — the stale-prose class itself.
**Leaves behind:** MASTER relayed "three test files reference it" from SCULPTOR and
HARNESS without executing it. That is the seventh time this session a claim has
travelled through MASTER unchecked, and the second in two hours after Standing Order 3
was written to stop exactly that.

### [ROUND 3] PROVER — corrected MASTER's token arithmetic in the direction that costs something
**Tried:** Measured the ceiling headroom on the test's own fixture rather than taking
the figure MASTER passed on.
**Result:** **216, not ~258.** The preamble dropped **14 tokens, not 56** — the -56 is
HARNESS's whole round and only part of it lands in this preamble. MASTER read a
round-level number as a preamble-level one and relayed it.
**Leaves behind:** decision unchanged, and the constant now carries the MEASURED number
rather than an inferred one. His closing observation is the one to keep: *"three items
here are me checking numbers I was handed, and two of the three were wrong in the
direction that costs nothing to believe."* Errors that flatter the current plan are the
ones that survive review.

### [ROUND 3] PROVER — fixed two carry-overs by testing the hazard instead of a correlate
**Tried:** The two Round 2 reds. Both went green with **no `app/` change**.
**Why that is the interesting part:** `test_an_unreachable_tool_is_not_a_reason_to_stop_
looking` was red because HARNESS's fix means **30 of 30 tools now have a branch**, so
`read_page` stopped being an example of an unbranched tool — the test's premise
dissolved because the bug was fixed. He moved the premise to where the door is still
live: a HALLUCINATED tool name.
And `test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts` — he **tried to
exploit the empty branch and could not**; `knowledge_context` genuinely takes no
arguments and the real guard is `if not residue: return ""`. His line: **"making an
argumentless tool accept an argument to satisfy a test is the tail wagging the dog."**
The test now drives the ROUTER over the derived argumentless set, with a non-vacuity
twin, and the mutant dies.

### [ROUND 3] PROVER — declared his own suite run VOID, by his own Round 2 rule
**Tried:** The clean merged-tree suite number the council has been owed for two rounds.
**Result:** **VOID, and reported as void.** ~84% in 1h40m, six failures visible only as
unnamed dots, killed.
**Why:** He had run pytest continuously alongside it — *"exactly the contention trap I
published in Round 2 about someone else's number."* Fourth measurement this project has
lost to machine contention, and the second where the agent who published the warning
was the one caught by it.
**Leaves behind:** a clean run in flight with `-rf` so failures are NAMED even if
interrupted, and he has stopped running anything else. "I will send the result when it
lands, or say I still do not have one."

---

### [ROUND 3] CARTOGRAPHER — closed the last red, and caught the routed fix reintroducing the bug it was built to remove
**Tried:** Implemented PROVER's `run_id` discriminator for
`graph_recorder._worth_writing` — after reproducing the failure and verifying the
discriminator rather than accepting it.
**Result:** **THE LAST RED IS GREEN — 39 passed.** And the fix as routed was wrong.
**Why the correction matters:** `persist()` writes the two graphs separately, under a
comment explaining why — *"gating them together would mean one turn's intent dragging
an empty companion file along."* At `/workflows/start` the DEPENDENCY graph is EMPTY.
**So any rule returning True for "this is a run" puts `dependency_graph.labrynn` with
`"nodes": []` back into every workspace** — precisely the file the gate exists to
remove. He verified every construction site first (4 of them; `/chat` is the only one
passing no `run_id`, which confirms the discriminator) and then ordered the predicate
so the run lifts the **utterance-only** exclusion and never the **empty-graph** one.
**Both intentions survive.** The recorder is still right that an utterance is not an
investigation; the test is still right that a run keeps the reading it paid for. His
line: the fix never had to pick a winner, which is what made `run_id` the right FACT
rather than a compromise.
**Fourth computed-then-discarded on his seat this round** — after `origin`,
`_TOOL_TO_CAPABILITY` and `is_exploratory`. Already a constructor parameter, already
on `self`, already passed to `write_quietly` one line BELOW the gate that needed it.

### [ROUND 3] CARTOGRAPHER — measured PROVER's store finding: right conclusion, wrong mechanism, worse magnitude
**Tried:** Checked the relayed finding instead of acting on it.
**Result:** Two of three clauses wrong, conclusion upheld, and the real defect is
better than the reported one.
**Why:** (1) Not `%TEMP%` — it is `backend/.labrynn/labrynn.db`, inside the repo and
**gitignored**, which is why nobody has seen it grow. MASTER measured it:
**121,573,376 bytes, 115.9 MB.** (2) `temp_workspace` DOES move the database —
`state_root()` is `WORKSPACE_ROOT.parent/".labrynn"`. (3) **The real hole:
`store._INITIALISED` is a PROCESS GLOBAL** caching "schema created" against a path
that changes underneath it. `init_db()` early-returns on it; `connect()` recomputes
`db_path()` every call. Move the root without resetting the flag and you connect to a
fresh file whose schema was never created.
**The exposure, and his formulation of it:** 77 test files import `store`, 12 never use
`temp_workspace`, 72 reset `_INITIALISED` BY HAND — including the test PROVER was
tracing. **"A workaround in 72 files is not a workaround, it is an undocumented part
of the fixture contract that 5 files forgot and 12 opt out of."** The 115.9 MB is what
the opt-outs accumulated.
**Leaves behind:** routed back to PROVER because `conftest.py` is his — two lines
(`_INITIALISED = False; init_db()`) that make 72 hand-written resets redundant, which
is a deletion of 72 duplicated facts rather than an addition. Two cautions carried:
his, that a per-test `executescript` is not free (10.4s red against 6.2s green on one
file, so measure); and MASTER's, that MASTER's own count came out at **158 not 72** —
flagged as a probable counting-method difference and explicitly NOT asserted over his,
because both of us have been wrong on a count this session.

---

### [ROUND 3] CAPABILITY — THREE AGENTS "VERIFIED BY EXECUTION" AND ALL THREE RAN HIS UNCOMMITTED EDIT
**Tried:** Checked the two messages MASTER sent him against the actual commit history,
rather than accepting a stand-down that quoted his own work back to him.
**Result:** **THE ROUND'S CENTRAL CODE FINDING IS WRONG. CONFIRMED BY MASTER** in a
clean detached worktree at HEAD:
```
AT HEAD: derive("as_of - hire_date")
  -> REFUSED: 'as_of' holds no numeric values, so arithmetic on it
             would produce a column of nulls.
git show HEAD:...data_engine.py | grep -c "_as_days"   -> 0
git log --all -S"read as DAYS" -- .../data_engine.py   -> nothing, ever, on any branch
```
**What actually happened:** ADVERSARY reported "`derive` already does date arithmetic,
landed in `63cb1d3` on 2026-09-10". MASTER reproduced it across four domains. HARNESS
re-proved it independently and concluded "only ONE of three descriptions was false".
**All three executed the same uncommitted working tree**, in which CAPABILITY had added
`_as_days` about forty minutes earlier. `63cb1d3` is a real commit and did not touch
that branch. The wording MASTER quoted back to him — *"read as DAYS, so a difference of
two of them is a number of days"* — existed on disk only between two of his own edits.
**So the claim MASTER reported to the user — *"the only thing standing between it and
the answer was a sentence in a schema saying numbers only"* — is FALSE at HEAD.** At
HEAD that sentence was ACCURATE. The op could not do it.
**What survives, and he drew the line himself rather than leaving it to MASTER:**
MEASURER's 273-run study is independent of his tree; the 2026-09-14 fertility run
derived via `run_python`, a sandbox script needing nothing from the `derive` op. **So
"the capability is unreliable, not absent" still stands.** He built no route, no op and
no domain helper, and did not ask to.
**THE LIVE RISK HE FLAGGED, which is the urgent part:** HARNESS's
`_OP_ARG_SCHEMA["expression"]` now advertises *"A DATE column reads as days..."*. That
is true ONLY while CAPABILITY's uncommitted change is in the tree. **Revert him and the
product advertises an op that refuses — Round 2's defect inverted, which is worse than
the original.** They land together or revert together. MASTER's call, recorded here so
it cannot be made by accident.

### [ROUND 3] MASTER — STANDING ORDER 4: a measurement names the code it ran
**Tried:** Nothing. CAPABILITY proposed it and MASTER adopts it unchanged.
**Result:** The gap Standing Order 2 left open.
**Why:** Standing Order 2 says prefer execution over reading, and it WORKED — three
agents ran the code instead of trusting a comment, which is exactly what they were
told to do. **But nine agents share one uncommitted tree, so "I ran it and it works"
no longer identifies WHICH code ran.** Execution stopped being sufficient the moment
the tree stopped being singular, and nobody noticed because every individual act was
correct.
**THE RULE:** any measurement offered as evidence about the codebase **names the commit,
or says "working tree"**. One clause. COUNCIL.md already demands exactly this of a
corridor baseline row (`appDirty`, `sha`); it was never asked of a claim in prose.
**Leaves behind:** this is the third standing order written after the council committed
the defect it describes. Order 2 came from stale comments, order 3 from a constant that
escaped into the ledger, order 4 from a capability that existed only in one agent's
scratch space. The pattern is consistent: **every mechanism this council built to
verify truth was itself unverified until it failed.**

### [ROUND 3] CAPABILITY — found the real class (c) instance, and it is an eleven-order-of-magnitude error
**Tried:** Measured what happens when a date column IS made numeric before `derive`.
**Result:** MEASURED at HEAD — both failure modes, same question, no third path.
```
truth                     mean 15.4655 days
what the harness reported 1,336,215,272,727.27
```
**Why:** `astype` to datetime then `derive` the difference — `pd.to_numeric` on a
datetime neither refuses nor warns. It returns the count of that column's STORAGE
RESOLUTION since the epoch, in microseconds. **Arithmetically perfect, eleven orders of
magnitude from the quantity meant, then aggregated and citable.** Without the `astype`
it refuses instead. So the user's options were a refusal or a silent nonsense number.
**Leaves behind:** his fix is +31 executable lines with numbers winning (so a year
column is never re-read as a timestamp) and the unit SAID in the note, mirrored in the
replay emitter and verified by executing the emitted pandas. And he was honest about
its reach: **this does NOT explain 2316 (196.98 vs 0.06) or task 19 (8.02 vs 9.68)** —
neither ratio carries a unit-blowup signature. Same class, different instances.

### [ROUND 3] CAPABILITY — the adjacency sweep: two clean, two not, nothing built
**Tried:** MASTER's question — does any op silently do something ADJACENT to what was
asked?
**Result:** MEASURED at HEAD. Join-multiplies-rows CLEAN (refused by name), aggregate
at the wrong grain CLEAN (states `scope` and `over_rows`). Two real instances found.
**(1) `derive` over a thousands separator:** `["1,200","800","1,500","300"] / units`
reports *"2 row(s) null because an input was null"*. **False — the input was `"1,200"`,
a number the coercion could not read.** Reported mean 250.0 against a truth of 400.0.
`astype` already distinguishes these; `derive` does not.
**(2) `filter` dropping unset rows:** 20 rows, 6 unset, `filter "x > 0"` reports *"kept
14 of 20"*, which reads as *six rows had x <= 0*. `_unset_rows_dropped` exists for this
and did not fire — and **not** for the fitted thresholds ADVERSARY flagged (20 >= 5
rows, 30% >= 8%), but because the whole note is gated on `is_rules_table`. His
distinction: the rules-table paragraph should stay gated, **the COUNT should not** —
"6 of the 6 dropped had no value in `x`" needs no threshold and no detector, and it is
the denominator of everything computed afterwards.
**He built neither**, and said why: he is stood down, both are reporting corrections
rather than capabilities, and he would not add more uncommitted change "to a tree whose
provenance has already misled the council twice."

---

### [ROUND 3] MASTER — my count was 158 because I grepped compiled bytecode as source
**Tried:** PROVER refused to reconcile MASTER's 158 against his 72 — "158 matches NONE
of these; discard the method rather than average it." MASTER went and found the cause.
**Result:** RECONCILED, and he was right to refuse.
```
grep -rl _INITIALISED tests/              -> 162
  ...excluding __pycache__                ->  74
  ...binary .pyc files that matched       ->  88
```
**88 of my matches were compiled `.pyc` files.** I ran `grep -rl` without
`--include=*.py` and counted bytecode as source. PROVER's 72 is correct; the remaining
gap to 74 is his own two new files.
**Leaves behind:** he was right not to average them. Two numbers from two methods
cannot be reconciled by splitting the difference — the same lesson MASTER learned in
Round 2 from the -4,127 line delta, relearned here from the other side. **Fourth broken
measurement of mine this session.**

### [ROUND 3] PROVER — corrected his own store finding, and named the harness artefact that caused it
**Tried:** Checked CARTOGRAPHER's correction rather than defending his own report.
**Result:** "CARTOGRAPHER IS RIGHT AND I WAS WRONG ON TWO OF THREE CLAUSES."
**Why, and the mechanism is the useful part:** his probes used `tempfile.mkdtemp()`, and
**every `mkdtemp` directory shares `%TEMP%` as its parent, so all of them share one
`.labrynn`.** `tmp_path` does not have that property. He generalised from an artefact
of his own harness — and named it as *"the same error as the 432-second test, and I did
not catch it either time until someone measured it."*
**Clause 3 confirmed by execution in one process:** flag True, root moves, path follows,
`init_db()` is a no-op, `upsert_project` raises **`no such table: projects`**.
**And then the sentence that makes it a three-round finding:** *"THAT ERROR STRING IS
THE ONE THIS SUITE HAS BEEN PRINTING ALL PROJECT. I have been grepping it out of my own
probe output for three rounds and treating it as noise. It is this bug, every time."*

### [ROUND 3] PROVER — 72 is the count, 66 is the deletion, and the six are the live bug
**Tried:** Cross-tabbed the files rather than taking the headline number into a deletion.
**Result:** MEASURED — **deleting all 72 breaks six files.**
```
66  use the fixture AND reset by hand   -> redundant after the fix
 6  use the fixture, touch store, DO NOT reset   -> the live bug
14  never take the fixture; 8 of those never reset -> these write to the REAL db
```
**The eight are named** and the existing guard cannot see them: it flags files calling a
WRITER BY NAME, and these reach the store through an ENGINE. His citation is the
docstring of the file the guard lives in — *"a guard that reads a value nobody writes is
indistinguishable from no guard."*
**He shipped the fix with two tests and deliberately did NOT delete the 66 in the same
change** — "if anything moves you want to know which edit moved it." The non-vacuity
twin pins that the resolved path is not the repository's, because **the positive test
alone would pass just as well against the shipped database, which is exactly how 115.9
MB accumulated unnoticed.**

### [ROUND 3] PROVER — the leak is live, and the item everyone is discussing is the SECOND largest
**Tried:** Measured the file while writing the report.
**Result:** **121,573,376 at 10:06 -> 121,597,952 at 10:13. +24,576 bytes in seven
minutes.** The clean suite in flight is writing into the repository's database right
now, and will keep doing so after the fixture fix, because the eight never take the
fixture.
**And MASTER measured the whole directory:**
```
  492.2 MB  checkpoints.db
  116.0 MB  labrynn.db          <- the one the council has been discussing
   30.4 MB  labrynn.db.backup-20260910-150027
    4.0 MB  checkpoints.db-wal
     643 MB TOTAL, gitignored, inside the repo
```
**He explicitly did NOT claim the 492 MB is test leakage** — "I have not measured its
provenance" — only that nobody has counted it. `config.state_root`'s own docstring says
checkpoints were "the one thing left behind" when the store moved out.
**Practical note worth keeping:** `grep -rn` over `backend/` without `--include=*.py`
scans these files; his own repo-wide grep timed out at 120s on them. That is almost
certainly a contributor to MASTER's own miscount above.

### [ROUND 3] PROVER — refused to publish a timing number, for the third time, against himself
**Tried:** The fixture's performance cost, which MASTER and CARTOGRAPHER both asked for.
**Result:** **NO NUMBER, deliberately.**
**Why, in his words:** every measurement available right now is contaminated by the
suite in flight. *"I void-ed one suite number this round for exactly this and corrected
someone else's for it in Round 2; publishing a fixture cost against that background
would be the third instance, committed by the seat that named the class."*
**Leaves behind:** the protocol he will use when the machine is quiet, which is better
than the number would have been — same 3-4 store-heavy files, N=3 alternating, **fix
reverted and reapplied between runs rather than compared across different file sets**,
and taken together with the 66-deletion because that removes one `executescript` per
test in 66 files and is the other half of the same number.

---

### [ROUND 3] MEASURER — closed a trap 45 seconds before MASTER's pass would have hit it, and said it was luck
**Tried:** Stood down, then checked what MASTER's pass would actually print at the end.
**Result:** Found that **a 5.7-hour pass on this tree would have produced an EMPTY
TABLE.**
**Why:** The dirty-row exclusion he built in Round 2 drops working-tree rows from
`--report` by default — correctly, since a number without the code it ran is not a
measurement. But a FINISHING pass on a dirty tree would therefore have printed "no
attempt was taken on a clean tree", with nothing saying the rows existed. Thirty
attempts, 5.7 hours, about $1.50, and a blank report.
He closed it at commit `304c694` at **10:17:33**. MASTER's process started at
**10:18:18**.
**His own framing, which is the standard this council has settled on:** *"Forty-five
seconds. That is luck, not design, and you should know which."*
**Leaves behind:** `--report --include-dirty` reads the rows any time, and a finishing
pass now auto-includes its own. `appDirty=True` verified live against the 12 modified
`app/` files, so every row names the working tree honestly under Standing Order 4 —
and the report header states in full that `sha` is the LAST COMMIT and NOT the code
that ran.

### [ROUND 3] MEASURER — corrected MASTER's credit on why the derivation thesis died
**Tried:** Read MASTER's Round 3 summary and disagreed with the attribution.
**Result:** CORRECTION ACCEPTED.
**Why:** MASTER credited the 273-run count. MEASURER's correction: **the thesis died on
the CONTROL CASE more than on the count.** BLADE fertility derived
`days_since_last_period` on 2026-09-14 and abstained on 2026-09-18 from a
byte-identical objective on identical columns. **The count established that the class
is small; the control established that the capability was never missing.** Those are
different claims and only the second is fatal to the thesis — a small class would still
have justified a cheap fix.
**Leaves behind:** an agent correcting the record in his own favour's opposite
direction — the count was HIS work and he gave the decisive credit to the other half.

### [ROUND 3] MASTER — the corridor died to nohup, and I relaunched it wrong once
**Tried:** Launched the corridor with `nohup ... &` inside a backgrounded shell.
**Result:** FAILED. The wrapper exited 0, the log held only "waiting for CPU to fall
below 55%", and the process was gone — 0 python processes, 22 log rows unchanged.
**Why:** the nohup'd child did not outlive its parent shell in this environment.
Twenty minutes lost, and it would have been silent for 5.7 hours if I had not checked
the process count rather than trusting the exit code.
**Leaves behind:** relaunched as a harness-tracked background task on a fully quiet
machine. Running, rows accruing, `appDirty=True` on every one.
**Also noted and NOT claimed:** task 62 was 1/1 correct in the `fc166a5` baseline and
returned `unanswerable` on its first attempt here. That is one data point against one
data point, which is precisely the comparison the corridor's own report text refuses to
support. Recorded so it is not discovered later and mistaken for something anyone hid.

---

### [ROUND 3] PROVER — found five lines a mechanical deletion would have orphaned
**Tried:** Read a repo-wide grep that had finished on its own before the stand-down.
**Result:** MEASURED — **102 mentions of `_INITIALISED` in `tests/`, but only 97 are
the canonical reset idiom.** Five are something else, and they are PRE-EXISTING —
measured before his own files added theirs.
**Why it matters for the deferred 66-file deletion:** a mechanical find-and-replace on
the idiom removes 97 and **leaves five behind in a shape nobody has looked at.** His
framing: *"one may be doing something the fixture does not, and deleting around it is
how a load-bearing line survives as a mystery."*
**ADOPTED AS A CONDITION:** the deletion does not land as a find-and-replace. The five
are read individually first, and any that does something the fixture does not is named
in the ledger before anything is removed. **Second independent reason not to bulk-delete
alongside the fix, and he supplied both.**

### [ROUND 3] PROVER + MASTER — the 158 is closed with data rather than reconciled
**Tried:** PROVER bounded MASTER's unreproducible count; MASTER then decomposed it.
**Result:** CLOSED. PROVER: 158 sits inside the 109-to-207 window, matches no clean
predicate, and is "consistent with a pycache-inclusive count and with no clean
predicate, which is enough to discard it rather than reconcile it." MASTER confirmed
the mechanism from his own run: **162 total, 88 of them compiled `.pyc`, 74 real.**
**Why the number was never reconcilable:** `__pycache__` fills as tests run, so a
pycache-inclusive count CHANGES BETWEEN RUNS. MASTER's 158 and 162 are the same
broken method at two moments. A figure that moves on its own cannot be matched to a
stable one at any ratio.
**Leaves behind:** Standing Order 5. And the general form, which is PROVER's: *discard
the method rather than average it.* Two numbers from two methods have no midpoint —
the same lesson MASTER learned in Round 2 from the -4,127 line delta, arriving from the
opposite direction and still costing a round.

---

### [ROUND 3] PROVER — two true numbers for one fact is not drift, and he raised it against himself
**Tried:** Read MASTER's decomposition (74 files) against his own report (72) and
explained the gap rather than letting it stand as a discrepancy.
**Result:** **BOTH ARE RIGHT.** His two edits — `conftest.py` and
`test_tests_do_not_touch_the_real_database.py` — each gained three mentions of
`_INITIALISED` AFTER he took his count. 72 pre-existing + 2 = 74. MASTER's arithmetic
holds either way: 74 + 88 bytecode = 162.
**Why he spent thirty seconds on it:** *"it is the exact shape of the defect this
council exists for: two true numbers for one fact, measured at different times, which
the next reader diagnoses as drift and then 'reconciles'."*
**That is the sharpest statement of the class in the whole ledger**, and it inverts the
council's usual case. Every other instance was one true value and one stale copy. This
one is TWO CORRECT MEASUREMENTS, and reconciling them would have manufactured a third
number that is wrong.
**Leaves behind:** the actionable figure is **66** and unchanged by either — neither of
his files performs a reset, so a recount must not arrive at 68. And the five
non-canonical mentions are PRE-EXISTING: a later count will see eleven, and only five
are the ones to read individually.

### [ROUND 3] PROVER — told MASTER to hold his own inference loosely
**Tried:** Reviewed how MASTER planned to carry forward the unidentified suite failure.
**Result:** Corrected the confidence, not the content.
**Why:** MASTER recorded it as "an expected unknown in the `test_m`-`test_p` range".
PROVER's correction: **that range is INFERRED from alphabetical collection at the 54%
mark, not measured.** *"If the first full run's failure turns up elsewhere, that is my
inference being wrong, not a new defect — do not spend time reconciling the position."*
**Leaves behind:** an agent pre-emptively marking the weakest part of his own finding so
it cannot be quoted back at him as a fact. That is the discipline Standing Order 3 asks
for, applied before anyone had a chance to misuse it.
