# BUILD_HANDOFF.md — BUILDER-W4: Wave 3 items 2 and 9, the Deterministic Partial Report

**Code under test: `f381078`. HEAD moved to `51dd629` while this was in flight
and the measurements were NOT re-taken against it; nothing here is claimed of
`51dd629`. Plus the working tree where a measurement says so.
Every measurement in this file was taken in a detached worktree (`git worktree
add --detach`, both removed after). No `git stash` / `checkout --` / `restore`
at any point. `agent_loop.py`, `conclude.py`, `antihallucination.py` and
`app/engines/llm/*` were READ and never edited.**

**FILES. Two new, one edited line-block:**

```
app/engines/partial_report.py                                   +606  new
tests/test_a_partial_report_needs_no_model_and_survives_the_gate.py  +662  new
app/engines/run_graph.py                                  +15 / -1  ONE root-cause fix (§7)
```

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Written before `partial_report.py` existed. Not edited afterwards.)*

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence contains no benchmark noun:

> *"It ran for nineteen minutes, read my file, profiled it, ran the test I
> asked for — and then the provider went down while it was writing the summary.
> Your tool handed me back 'the run is incomplete'. It knows what it measured.
> Why am I the one who has to go and find out?"*

The workflow is any long-running agent whose final synthesis depends on the
same provider as the work. The provider is the least reliable component in the
system and it is on the critical path **twice** — once for the research, once
for the write-up — so its failure destroys work that was already finished. The
user is not asking for a better model. They are asking why a fact the harness
holds needs a model to be spoken.

**2. What does this still REFUSE?**

Four refusals, each with a live path and a test:

* **It refuses to put a figure in prose the ledger does not carry.** Inherited
  wholesale from BUILDER-W3, not re-implemented: every line that reaches the
  narrative is passed through `AntiHallucinationEngine.check` and dropped if
  anything in it blocks. Dropped, not reworded, and **the drop is announced** —
  the structured payload still carries the line.
* **It refuses to recommend a next action derived from prose.** BUILDER-S2
  measured answer-scanning for tool names at precision 1 in 18, with the false
  positives landing on the run's *correct* refusals. Every candidate here comes
  from state: a plan step's `action` field. No answer, observation or `thought`
  is read.
* **It refuses to say a run that was cut off skipped its plan.** Only
  `_abandonment_reason`'s `unexplained` — offered, never called, nothing failed
  — can become a next action. `unreachable` is a workspace limitation and
  `attempted` already has a cause on the record; both are still *reported*, and
  neither is ever *recommended*.
* **It refuses to compute "what remains open" as "not settled".** Every open
  item names the producer that said it was open. `settled` contributes one
  clearly-labelled source among six and can never be the whole list — proved by
  a test in which a `settled=True` conclusion yields an open item and an
  all-settled run still reports open work.

**3. Would this exist if the model were better?**

Yes — this is the one item on the Wave 3 list where a better model makes no
difference at all, because **the premise is that there is no model.** A perfect
model that has returned a 503 summarises nothing. Everything here is harness:
a read of rows the harness wrote, quoted through producers the harness owns.
The only thing a model could add is phrasing, and phrasing is the half this
module deliberately does not do.

---

## 2. FREQUENCY, MEASURED, BEFORE CAPABILITY — AND THE CORPUS THAT IS GONE

**The ~255-run corpus does not exist.** I did not attempt to read it. Recorded
in `ROADMAP.md`, confirmed by BUILD_CONCLUDE §2; `backend/.labrynn/labrynn.db`
holds 0 runs and 0 steps and nothing below is derived from it.

**The corpus below is `backend/scripts/benchmarks/qa_log.jsonl`, committed. It
holds 63 rows, not 52.** BUILD_CONCLUDE cites 52 for the same file; `toolSeq`
is present on exactly 52 of the 63, which is the likely denominator there. I am
reporting 63 because `stoppedReason` is present on all 63. **Nothing here should
be quoted against 52 or against 255.**

```
stoppedReason over 63 runs
  finished              38
  crashed               10      <- the CORRIDOR's word, not a loop door
  unanswerable           7
  max_steps_partial      4
  unsummarisable         3      <- the CORRIDOR's word, not a loop door
  ungrounded             1

runs that did NOT answer under their own power   18 of 63   (29%)
   ... carrying evidence in the ledger            4         (3, 3, 4, 54 items)
   their doors                    max_steps_partial x4
```

**Read that honestly, because it cuts both ways.** 29% of runs end without the
agent having concluded, which is the population this item serves. But only 4 of
those 18 carry evidence, and 13 of the 18 died because the *driving process*
died (`crashed` / `unsummarisable`) — a partial report cannot be built inside a
process that is no longer running. **The capability is justified by the 29%, not
by the 4**, and the difference between those two numbers is itself the finding
in §8 item 4: a report built at the loop's own exit covers 4 of 18 runs, and a
report built by a reader OUT OF THE PERSISTED GRAPH covers all 18. This module
is the second kind; the wiring in §6 is the first. They are not alternatives.

**A measurement that directly changes the design.** `crashed`, `timeout` and
`unsummarisable` — 13 of 63 rows — are stop words `agent_loop.STOP_REASONS` has
never held. A report that assumed every stop reason has a sentence would render
those as a *refusal*. §4 handles it, and that branch exists because of this
count and not because I imagined it.

Note also that the corridor's word for the exact failure item 2 names — the
model timing out — is `timeout`, while the LOOP's door for it is
`model_unavailable` (`_KIND_STOP["timeout"]`). Two vocabularies for one event,
in the same repository. Not mine to merge, and worth someone's round.

---

## 3. WHAT ALREADY EXISTED, BECAUSE MOST OF IT DID

`agent_loop._partial_answer` is this codebase's existing deterministic partial
report and it is good work: it names the door rather than blaming the budget,
it refuses to quote a script the model wrote, it truncates on whole lines so
half of `-5.804` never reaches the gate, and it strips quote delimiters. **None
of that was re-derived here.** What it is, measured against the ask:

| item 2 / 9 asks for | `_partial_answer` |
|---|---|
| synthesised **from the run graph** | reads `self.steps`, `self.registered`, `self.ledger` — the graph is not consulted |
| **not a measurement dump** | quotes up to `_PARTIAL_STEPS_KEPT` raw step observations verbatim |
| what was established | the observations, uninterpreted |
| what remains open | YES — untested registered hypotheses |
| why stopped | YES — `STOP_REASONS[partial_reason(door)]` |
| next action | no |
| evidence links | no |
| works **for any task** | grounding-tool steps only; returns `None` when there are none |
| callable without an `AgentLoop` | no |

So the deliverable is not a replacement. It is the same five facts assembled
from the DURABLE record instead of from loop internals, with the two fields
that were missing, for a reader who is not the loop. `_partial_answer` still
owns `result.answer` and §6 does not touch it.

**Two other candidates were read and rejected as homes.** `app/engines/handoff.py`
already exists and has the name: it is the MODEL-facing artifact a fresh context
window carries (objective, plan, constraints, ruled-out), sourced from `runs` /
`findings` / `hypotheses`. Different reader, different source, different failure
mode — merging them is the mixed-concern engine `LOOP.md` says to split.
`run_ledger` is the other near-miss, and it reads `project_steps`, which
BUILD_RUNGRAPH Part IX.3 records is EMPTY on a script-driven agent run. **A
partial report is for the run that went wrong, so it reads the source that is
populated when things go wrong**, which is the graph. Hence
`app/engines/partial_report.py` rather than the obvious filename.

---

## 4. THE CONTRACT

```python
PartialReport(project_id, run_id, established, open, stop, next_action, links, narrative)

  established   tuple[Item]     what the harness MEASURED
  open          tuple[Item]     what some producer POSITIVELY recorded as unfinished
  stop          Stop            (reason, explanation, source) — both QUOTED
  next_action   Item | None     None is a real answer and is the common one
  links         tuple[str]      run graph node ids, resolvable by run_graph.why
  narrative     str             prose, every line of which the gate accepted

Item(text, source, refs)        `source` is a dotted address of the CODE
Stop(reason, explanation, source)

  .to_dict()                    eight keys, stable
  .survives(ledger) -> GateResult   the same judge the model faces

build(project_id, run_id, *, conclusions=(), ledger=None) -> PartialReport
admits(text, ledger) -> bool    would the gate let this line stand
```

`conclusions` is a sequence of W3's `conclude.Conclusion` and is OPTIONAL.
`ledger` is OPTIONAL and **its absence is safe rather than lossy**: with an
empty ledger nothing is carried, so any line with a figure in it is withheld
from the prose and stays in the payload. A missing ledger makes the report
quieter, never less true.

### THE FIVE FIELDS AND THE PRODUCER EACH ONE CITES

Nothing below is re-classified. These are the addresses printed by the run in
§5, verbatim from `Item.source`.

| field | producer cited | what is quoted |
|---|---|---|
| **established** | `run_graph:step.attrs.evidence` | the grounding KIND the `EvidenceLedger` admitted the step's output as, written by `run_graph._record_step` |
| | `run_graph:step.attrs.filesWritten` | the path, at a content hash — this is the artifact-recovery case, which has no statistics at all |
| | `conclude.from_<kind>` | `Conclusion.statement` if the producer's figures survived, else the `verdict` WORD, which W3 quotes from the engine that computed it |
| **open** | `agent_loop._abandonment_reason via run_graph.obligations` | `detail`, with the loop's own `unreachable` / `attempted` / `unexplained` |
| | `antihallucination.ClaimVerdict via run_graph.record_result` | the gate's own refusal `reason` for each blocking verdict |
| | `run_graph.attest via run_graph.record_result` | the attestation verdict for a file whose bytes moved under the run |
| | `run_graph:step.attrs.errorClass` | the error class the step node already carries |
| | `conclude.from_<kind>: caveats` | quoted from the producing engine |
| | `conclude._UNSETTLED (the verdict WORD…)` | last, weakest, labelled — see below |
| **stop** | `agent_loop.STOP_REASONS[<door>] via run_graph:output.attrs.stoppedReason` | the word `classify_stop` produced IN THE LOOP, and the sentence the loop's own table keeps for that door |
| **next action** | `run_graph.obligations: the filed plan's own action field, where agent_loop._abandonment_reason returned unexplained` | a capability name off the FILED PLAN |
| **links** | the run graph | `step:<run>:<n>`, `file:<path>@<sha12>`, `output:<run>` |

`classify_stop` is **not called here.** It already ran, inside the loop, with
`CompletionResult.kind` in hand — the one place that value exists. Its output is
the word on the output node, and this quotes it. Same for `_abandonment_reason`,
which needs `_ever_reachable` and the step list, neither of which survives into
the graph: its rows are read, never re-derived.

### THREE BRANCHES THAT EXIST BECAUSE OF A MEASUREMENT

**A stop reason with no sentence is REPORTED, not withheld.** §2: 13 of 63 runs
carry `crashed` / `timeout` / `unsummarisable`, which `STOP_REASONS` has never
held. An empty explanation must not fall through to the withheld notice — the
gate refused nothing, nobody wrote anything. The word is reported and the
source says there is no entry for it.

**A stop reason that is ABSENT names no door.** A run nobody closed out gets
"this run's record carries no stop reason", not a guess. `classify_stop`'s own
last branch refuses to infer a door from text it does not recognise, and
inventing one here would manufacture a remedy for a failure nobody classified.

**The stop door's remedy is NOT a second candidate for the next action, and in
the first draft it was.** `STOP_REASONS` holds ONE sentence per door and that
sentence is both the explanation and the remedy — so the rendered report printed
it VERBATIM under two headings. A fact written in two places is this codebase's
standing defect, and a report that repeats itself under a new heading is the
"measurement dump" item 9 was written against. The remedy is said once, under
WHY IT STOPPED, and NEXT ACTION points there when it has nothing of its own.
`test_the_next_action_is_never_the_stop_sentence_printed_a_second_time`.

### `settled` IS ONE SOURCE OF SIX AND IT IS LABELLED

W3's warning for item 7 applies here and is obeyed mechanically. "What remains
open" is drawn from FIVE records of things that HAPPENED — an abandoned plan
step, a refused claim, a file that moved, a step that failed, a caveat the
engine emitted — and only then from the verdict word. Two tests hold the line
in both directions: a `settled=True` conclusion carrying a caveat appears under
BOTH headings (impossible if open is `not settled`), and a run whose every
conclusion settled still reports open work.

---

## 5. THE PROOF IT NEEDS NO MODEL

Generated outside pytest, in the detached worktree, with every provider key
cleared on `settings` and a tripwire on `llm_factory.get_llm` **and** on
`LabrynnLLM.__init__` so even the mock cannot be reached:

```
provider keys configured : False
get_llm() returns        : MockLabrynnChatModel
```

**That second line is the measurement that corrected my first draft.** The test
originally asserted `get_llm()` raises `NoModelAvailableError` with no key. It
does not — it logs `USING MOCK LLM (no API key configured)` and hands back
canned text. So "no provider configured" in this product does not mean "no
model object"; it means **a model that will answer with fiction**, which is a
worse failure than an exception and is exactly the state this report has to be
useful in. Standing Order 2: the comment is the specification, verify by
execution.

The report, one of the two domains, verbatim:

```
PARTIAL REPORT (written by the harness from this run's graph, with no model) - the run stopped at model_unavailable.

Everything below was MEASURED or RECORDED while the run executed, and each line names the part of the harness that produced it. None of it is the agent's interpretation: the agent never wrote one.

WHAT WAS ESTABLISHED
  - profile_dataset ran and the harness admitted its output as dataset_profile evidence.
  - This run wrote derived/delay_by_berth.csv.

WHAT REMAINS OPEN
  - Planned step 3 (screen_leakage) was never executed. The conclusions therefore rest on less than the plan proposed.
  - map_relationships was called and did not complete (ValueError).

WHY IT STOPPED
  - The model layer stopped answering partway through the run. The steps already executed are real; the run is incomplete.

NEXT ACTION
  - A planned step selected screen_leakage and nothing in this run called it. Re-run and take that step.

EVIDENCE
  - Every line above is addressed in the structured report, which carries the run graph node ids they were read from.
```

```
links   : step:run-1:0  step:run-1:1  file:derived/delay_by_berth.csv@51737d8201ae
          step:run-1:2  step:run-1:3  output:run-1
gate    : claims 0  blocking 0  safe True  vacuous True
NO MODEL WAS CALLED (the tripwires never fired).
```

The first line is written to be a TITLE, and it carries the DOOR, because
`workflows._finding_title` takes the answer's first non-markup line and
cross-run memory carries that title — a fixed boilerplate first line would make
every stopped run in the store remember itself as the same run.
`_partial_answer`'s own docstring records that defect; this inherits the rule.

### THE PROSE SURVIVES THE GATE, AND ONE MEASUREMENT SAYS WHY THAT IS NOT FREE

```
                                            claims  blocking
the report, both domains, no conclusions        0       0     safe, VACUOUS
the report, with a grounded conclusion          3       0     CERTIFIABLE
```

`safe` alone is worthless here — `GateResult`'s own docstring says to branch on
`certifiable`, and a report with no figures in it is trivially safe. So
`test_a_grounded_figure_reaches_the_prose_and_the_report_certifies` puts a real
`conclude.from_statistical_test` conclusion through, built by W3's adapter from
a ledger that carries its figures, and asserts the report comes back
**certifiable**: something was traced, not merely looked at. The filter is not
passing by emptiness.

**The line that was refused, and it is this codebase's own.** MEASURED at
`f381078` against a ledger holding a row count:

```
"the step ceiling of 25 was reached before the agent wrote a conclusion"
    -> 1 claim, 1 BLOCKING (NUMERIC '25')
```

That is `_settle_at_ceiling`'s live `stopped_detail` line. `stopped_detail` is
not gated today, so nothing is currently wrong — but it is the shape a partial
report would ship if it quoted producers blindly.

**And the one I got wrong by reading instead of running.** The first draft
recited the evidence addresses into the prose. A file node id is
`file:<path>@<sha256[:12]>`, and the gate extracts digit RUNS out of that hex as
NUMERIC claims:

```
ONE domain      1 BLOCKING claim on the "figure" 51737   (from ...@51737d8201ae)
THE OTHER       0 claims                                 (from ...@ada7f6368804)
```

**Same code, refused in one domain and green in the other, decided by which hex
digits a file happened to hash to.** That is the hash behaviour BUILD_CONCLUDE
§3 records, arriving as a domain-dependent flake, and Gate 2 is the only reason
I saw it — a single-domain suite would have shipped it green. W3's answer to the
same problem was to keep the hash out of the prose and put it in `figures`; the
same answer applies. `links` is a first-class field of the report and of
`to_dict()`, and the narrative points at it rather than reciting it. An address
is not a claim, but the judge cannot know that, and a report whose certification
depends on a hash is not certified by anything.

---

## 6. THE WIRING, VERBATIM, FOR WHOEVER HOLDS `agent_loop.py`

I did not edit `agent_loop.py`. Two edits, in that file, and they are additive:
nothing existing changes value.

**EDIT 1 — one field on `LoopResult`** (beside `gate_refusals`, ~line 4245):

```python
    #: The harness's own account of the run, built from the run graph with no
    #: model call. `None` means it could not be built at all, which is not the
    #: same as an empty one.
    partial: Optional[dict[str, Any]] = None
```

**EDIT 2 — four statements at the single return of `AgentLoop.run`**, which is
line 6119-6120 at `f381078`, immediately AFTER `record_result` and before
`return result`:

```python
        _run_graph.record_result(self.run_id, self.project_id, result, objective)
        # WHAT THE HARNESS MEASURED, WRITTEN UP WITHOUT THE MODEL. AFTER
        # `record_result`, because it reads the graph that call just wrote: the
        # stop reason, the obligations, the unattested files and the gate's
        # refusals are all on the output node and nowhere else.
        #
        # EVERY DOOR, not only the partial ones. A finished run's report is its
        # audit trail, and a run that answered can still have an obligation
        # worth naming. It never raises -- `build` swallows its own failures --
        # and it calls no model, which is the whole point of it.
        try:
            from app.engines.partial_report import build as _build_partial

            result.partial = _build_partial(
                self.project_id, self.run_id, ledger=self.ledger).to_dict()
        except Exception:  # pragma: no cover - a report must never fail a run
            logger.debug("could not build the partial report", exc_info=True)
        return result
```

**EDIT 3 (optional, `app/api/workflows.py` ~line 1175), one line**, beside the
`"stoppedReason"` it already serialises:

```python
            "partial": result.partial,
```

**WHAT I AM NOT ASKING FOR, AND WHY.** The tempting fourth edit is to make
`_finish_partial` render this report instead of `_partial_answer`. **Do not take
it in the same round.** `_partial_answer`'s output becomes `result.answer`,
which is gated (`result.gate = AntiHallucinationEngine.check(answer, …)`),
titled by `workflows._finding_title`, and carried into cross-run memory as
`prior_findings`. Swapping it moves gate verdicts, run titles and what the
planner reads back on the next run — a verdict-moving change that needs its own
evidence round, on a corpus that no longer exists. The additive wiring above
moves nothing: `answer`, `gate`, `stopped_reason` and `run_status` are all
untouched, and the report arrives beside them.

If someone does take it later, the two are already compatible: `_partial_answer`
returns `None` when nothing grounded, and `build` returns a report that says so.

---

## 7. THE DEFECT THIS ROUND FOUND IN `run_graph.py`, WHICH IS MY FILE

```python
# before
blocked = list(gate.get("blocking") or [])[:20] if isinstance(gate, Mapping) else []
```

**`GateResult.to_dict()` emits `safe`, `certifiable`, `vacuous`, `confidence`,
`summary`, `claims_checked`, `blocking_count` and `verdicts`. There has never
been a `blocking` key.** So `dict.get` returned `None`, and **every output node
this module has ever written carries `blockedBy: []`** — a withheld answer
recorded no reason for being withheld.

`app/api/runs.py:190` serialises that list to the product under
`failures.blockedBy`, so the empty list is not internal. **NAMED PRECISELY,
because Standing Order 4 cuts here:** at the time I read it, `app/api/runs.py`
was an UNTRACKED file in the shared tree — another builder's in-flight Run
Inspector, not committed code. The defect and the fix are in `run_graph.py`
either way; the claim that a product surface reads the empty list rests on work
that is not yet in any commit, and that builder gets a populated list out of
this fix rather than the empty one they were about to ship against.

`run_health`'s own docstring records this exact defect at this exact key in a
different module ("this module read `gate['blocking']`, a key `to_dict()` has
never emitted"). It was reintroduced here, in a module written after that note.
Fixed by filtering `verdicts` on the per-verdict `blocks` flag —
`GateResult.blocking` is computed from the same flag, so this is the producer's
own rule and not a second copy. Pinned by
`test_a_claim_the_gate_refused_reaches_the_report`, whose fixture is a REAL
`GateResult.to_dict()` and which asserts `"blocking" not in gate` so the test
cannot quietly stop measuring anything.

**15 lines, 14 of them comment. It is the only edit outside my two new files.**

---

## 8. THE TESTS, THE MUTANTS AND THE GATES

### GATE 1 — the vocabulary scan

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed**, in the
worktree with all three files present.

### GATE 2 — two domains sharing no vocabulary

A **ferry service** (`berth_id · gangway · slipway · deckhand · tide_window ·
sailing_delay_min`) and a **mushroom farm** (`flush_id · sawdust_batch ·
spawn_run_days · fruiting · mycelium`). Checked mechanically: **all 11 nouns
have 0 occurrences anywhere in `app/` or `tests/` outside my own test file**,
and the words "ferry" and "mushroom" appear nowhere in `app/` at all. Neither
shares a word with the other, nor with water-pressure/photometry,
bicycle/vineyard, cold-chain/library, orchard/kiln, grain-elevator/dental or
cormorant/obsidian.

**The two runs are deliberately not the same run with different nouns.** They
stop at DIFFERENT doors (`model_unavailable` vs `provider_unreachable`), fail at
DIFFERENT tools, abandon DIFFERENT planned capabilities, and carry a negative
statistic against a positive one and a four-digit sample against a three-digit
one. A rule keyed on any particular door word or value fails one of them — and
§5 records the case where the two genuinely disagreed and the disagreement was
the bug.

### GATE 3 — the three questions

§1, written before the code.

### THE SUITE

`tests/test_a_partial_report_needs_no_model_and_survives_the_gate.py`:
**48 collected tests from 24 functions, 22 of them parametrised over both
domains, all pass in both.**

### THE MUTANTS — all ten killed, applied byte-exact and restored

Applied in the detached worktree, `filecmp`-equivalent restore asserted after
each. No `git stash` / `checkout --` / `restore` at any point.

| # | mutant | result |
|---|---|---|
| 1 | `admits()` never refuses — the gate filter is removed | **killed** |
| 2 | the plan's abandoned steps never reach "open" | **killed, 10** |
| 3 | the next action falls back to the stop sentence | **killed** |
| 4 | the next action takes ANY abandoned step, not only `unexplained` | **killed, 4** |
| 5 | the evidence addresses are recited into the prose | **killed, 7** |
| 6 | a refused line is dropped SILENTLY (no withheld notice) | **killed, 4** |
| 7 | a step that grounded nothing counts as established work | **killed** |
| 8 | the stop sentence is written here instead of quoted | **killed** |
| 9 | `gate["blocking"]` restored in `run_graph` (§7 reverted) | **killed** |
| 10 | a failed step is not something left open | **killed, 4** |

**Mutant 5 is the one worth having**, and it is the defect I actually shipped in
the first draft (§5). **Mutant 7 is the subtle one**: `_drive` runs a
`run_python` step that returns ok and grounds nothing, and without the guard
that step is reported as established work — the same line `_partial_answer`
draws, for the same reason, and I had to add the step to the fixture to have a
mutant to kill.

### REGRESSION — attributed, in two detached worktrees at `f381078`

A 69-file subset covering the run graph, the store, the gate, the grounding
suite, replay, the pipeline and the API wiring. Run sequentially, same machine,
same interpreter:

```
pristine f381078 .....................  8 failed, 1,561 passed, 3 skipped  (310 s)
f381078 + my three files .............  8 failed, 1,609 passed, 3 skipped  (263 s)
```

**The failure SETS are identical, name for name** — 2x `test_api_surface_counts`
(a README router count), 2x `test_integration_wiring` (the pre-registered-
controls pair BUILD_HYGIENE §4 and BUILD_CONCLUDE §6 both record as
pre-existing) and 4x `test_promoted_tools_replay`. **+48 passing, which is
exactly my new file. Zero failures attributable to this work.**

`python -m app.run_health`: **ok**.

**Confirmation at the moved HEAD.** `51dd629` landed while this was in flight
(a prompt-window change from another builder). A third detached worktree at
`51dd629` carrying my three files:

```
test_a_partial_report_needs_no_model_and_survives_the_gate
test_no_benchmark_vocabulary_reaches_the_model   (Gate 1)
test_a_run_is_a_graph_not_a_transcript           (the graph this reads)
test_a_conclusion_survives_the_gate...           (W3's, which this builds on)
test_agent_loop_wiring                           (the file I do not own)
                                                 ------------------
                                                 180 passed
```

The attributed pristine/mine pair in the table above is still at `f381078`, and
that is what it names.

**Collection-order note**, because BUILD_HYGIENE §2 predicts it. My test file
sorts between `test_a_moonshot_reaches_the_queue.py` and
`test_a_plain_text_document_reaches_the_document_route.py` — after
`test_a_grounded_claim_names_the_observation_that_grounds_it.py`, so it is NOT
the process's first caller of `_harness_vocabulary()`. The 69-file run above is the check, and the
identical failure set is the answer.

### WHY THE FULL SUITE IS NOT HERE

Two full-suite runs were started in parallel worktrees and reached 11% in
roughly fifteen minutes each — a projected two hours apiece, competing for the
same machine. I stopped both and ran the attributed subset above sequentially
instead. **Said plainly rather than left as an implication: the 5,900-test
number in earlier ledgers is not re-measured in this one.**

---

## 9. WHAT A PARTIAL REPORT STILL CANNOT SAY

Seven, and the first four are the ones a reader could be misled by.

**1. It cannot say the run was RIGHT.** Every line is "the harness recorded
this". `step.attrs.evidence` says the ledger ADMITTED the step's output, not
that the output is true; `filesWritten` says a file was written, not that its
contents answer the question. BUILD_RUNGRAPH Part IX.2 is the same limit one
layer down — a run that measured one thing and reported another traces
perfectly, and it would produce a clean partial report too.

**2. It cannot rank what was established.** The order is the order the steps
ran, and `_MAX_PER_SECTION` keeps the LAST twelve — `_partial_answer`'s own
rule, because a run cut off at step 30 has its most informative work at the end.
Nothing here knows that the regression mattered and the row count did not. The
one ordering judgement made is that conclusions are never the thing truncated
(§4), and that is a rule about cost-to-rediscover, not about importance.

**3. It cannot say a next action for most runs, and the common answer is
nothing.** There is exactly one state-derived candidate — an `unexplained`
abandoned plan step. A run with no filed plan, or one whose plan was fully
executed, gets `next_action is None` and a sentence pointing at WHY IT STOPPED.
**That is the honest extent of it, and the temptation to widen it is precisely
what item 8 (the Failure-to-Recovery Map) is for.** I did not build a recovery
table here; a second one beside item 8's would be the defect this project keeps
paying for.

**4. It cannot report on a process that has died.** §2: 13 of 63 recorded runs
ended `crashed` or `unsummarisable` — the driving process gone. `build()` reads
the persisted graph, so a reader CAN produce a report for those runs after the
fact; the WIRED report in §6 cannot, because it runs inside the process that
died. **The `crashed` population is served only by the out-of-process read**,
and nobody has built a caller for it. That is the largest gap left, and it is a
reachability gap, not a capability one — `build(project_id, run_id)` already
works.

**5. `caveats` are QUOTED, so their quality is the producing engine's.**
Inherited verbatim from BUILD_CONCLUDE §8.6 and restated because this module is
where a reader meets them. An engine that emitted no failure conditions produces
a report with no caveats, and that is not the same as there being none.

**6. An empty section is reported as empty, and empty is not the same as
unread.** The report says "nothing under this heading was recorded for this
run". It cannot distinguish "this run had no abandoned plan steps" from "this
run filed no plan", because `divergence_report` returns `[]` for both.
`handoff.py`'s `files_written is None` vs `[]` distinction is the pattern that
would fix it, and it belongs to the loop, not here.

**7. It cannot be read by a user.** `build()` is a Python function with no HTTP
route, no CLI and no tool binding. §6 edit 3 puts it on the API payload; nothing
renders it. BUILD_RUNGRAPH Part IX.10 said the same about `why()` and
`trace_answer()` a day ago and it is still true of them — **there is now a
third deterministic reader of the graph with no product surface, and that
accumulating debt is items 11 and 14.**
