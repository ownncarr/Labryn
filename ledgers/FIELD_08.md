# FIELD_08 — AGENT A, FIELD AUDITOR (2026-10-04). Round 3.

Traces only. No fix is proposed and nothing under `app/` or `frontend/` was
written by this seat. I own `backend/scripts/benchmarks/field08/**` and this
file. `agent_loop.py`, `antihallucination.py`, `llm_factory.py`,
`llm/client.py`, `llm/capabilities.py`, `retriever.py` and `api/projects.py`
were READ, never edited.

Re-aimed mid-session at the user's bounded milestone, **Trustworthy Run V1**
(`ledgers/MILESTONE_TRUSTWORTHY_RUN_V1.md`).

---

## LEAD WITH THIS: NO PROVIDER CALL SUCCEEDS AT HEAD

Before any criterion: at `6930b4b` and still at `0ad3761`, **every model call
through the default client raises before the request leaves the process.**

    llm_factory.py:10   from pydantic.v1 import Field
    llm_factory.py:9    # LangChain's BaseChatModel is still pydantic-v1
                        #   shaped in this env.          <- FALSE. Measured:
                        #   issubclass(BaseChatModel, pydantic.BaseModel) is True
    llm_factory.py:88   tool_defs: list[dict[str, Any]] = Field(default_factory=list)
    llm_factory.py:154  if self.tool_defs:            <- FieldInfo is TRUTHY
    llm_factory.py:167  httpx.post(url, ..., json=body)

    measured, p4_adapter.py, no key and no network needed:
      pydantic 2.13.5 · Field from pydantic.v1.fields · base is v2: True
      unresolved defaults: ['request_kwargs', 'tool_defs']   truthy: True
      one call, as get_llm builds it ->
        TypeError: Object of type FieldInfo is not JSON serializable

`DirectOpenAICompatibleChatModel` is the client for **every** OpenAI-compatible
host, which is every host Labrynn ships with, OpenRouter and the default
`openai/gpt-oss-20b` included. `git log -S'from pydantic.v1 import Field'`
dates the import to `b22892c`. Every rung of the strategy ladder fails
identically, because `prompt_extract` sends no tools and the unresolved
`tool_defs` is still truthy.

**No criterion of Trustworthy Run V1 can be MET as HEAD ships**, because
nothing can run. Every live number below was taken with a declared
probe-local repair (`p3_silence.repair_adapter`: pass `tool_defs=[]` and
`request_kwargs={}` explicitly, which p4's `demo()` proves is enough), applied
in the probe process only and recorded in the output of every run that used it.

---

## THE MILESTONE, SCORED

| # | criterion | verdict |
|---|---|---|
| 1 | wrong/missing file recovery | **MET** absent file · **MET-WITH-LIMIT** near miss |
| 2 | every run persists steps after restart | **MET**, cross-process, incl. refusals |
| 5 | no internal gate/adjudication text in the answer | **MET at `cbf0e2b`**, re-measured · path 2 below still open |
| 6 | answer → evidence → caveat → next step | **NOT MET** — 1 of 133 live answers |
| 7 | visible progress every tool/model step | **NOT MET** — 9 events for 11 steps |
| 8 | clarification resumes the original task | **NOT MET as driven** — a style rule discarded the question |
| 10 | one end-to-end task: steps + artifact + readable answer + clean gate | **NOT MET** — 2 of 4, then 3 of 4 on a second run |

Plus **CLAIM D (capability demotion): REFUTED.**

---

## GATE 3 — THE THREE QUESTIONS, SCORED

Committed before any measurement, at `f2dd819`.

**Q1 — does harness text reach the answer, and at what rate?**
PREDICTED: chat clean, agent leaks at a low single-digit rate, because
`_HARNESS_TO_MODEL` is a deny-list. **RIGHT on all three counts, and the
mechanism is worse than a deny-list gap.** Chat: **0 of 278**. Agent:
**6 of 133 = 4.5%**. The deny-list does cover the marker — and the leak is
appended 321 lines AFTER the filter runs, so coverage was never the problem.

**Q2 — are the gaps bounded, and does every step produce an event?**
PREDICTED: bounded in the tens of seconds; "every step" FAILS at the finish
door. **RIGHT.** Longest agent gap 20.5s, 0 over 30s; the 195s wall did not
fire. 9 events for 11 steps, and the 2 missing are both `finish`.

**Q3 — how many of the three claimed-DONE criteria survive being driven?**
PREDICTED: 2 of 3, and persistence would hold because it is a SQLite row.
**RIGHT on the count and on which one.** Persistence held cross-process and is
the strongest result in this file. Missing-file recovery held outright and the
near-miss repair held with a limit. **Clarification resume did not survive**,
and the reason is the one I predicted in the abstract and not in the
particular: "verified only at the unit level" turned out to mean the
regressions all supply the structured question that a real turn never
produced. The hole is in front of the machinery, not in it.

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**TANYARD** (`tanpits.csv`) and **BELLCOTE** (`bellcotes.csv`). Every
identifier `grep -riw`'d against all of `ledgers/`, `backend/tests/` and
`backend/scripts/` BEFORE `p2_adjudication_leak.py` existed — 0 hits each:

    tanpits.csv tanpit_id tanyard_bay hide_batch liquor_degrees soak_days
    tanned_on Wrayholt Shalbourne Linthwaite  ·  bellcotes.csv bellcote_id
    founder_pit alloy_tin_pct bell_mass_kg cooling_hours cast_on Dovergate
    Harnhill Peckmoor

REJECTED as already spent (non-zero): `saltern` (13), `ropewalk` (14),
`withy` (11), `osier` (4), `cresset` (2), `Netherfold` (1).

## THE LIVE CORPUS DID NOT MOVE

`scripts/benchmarks/field05/corpus.py`, through a `mode=ro` URI, before and
after:

    projects 274   runs 291   steps 426   messages 557
    run_nodes 4004   run_edges 6014   plans 34   findings 4   gate_results 134
    run status: complete 218 / partial 38 / failed 35

Identical to FIELD_06's and FIELD_07's. Every live run went to
`%TEMP%\labrynn-field06-field08-*`; field06's `assert_isolated()` is REUSED by
path rather than retyped and refuses to start a probe whose store is not one
of those.

**A CONFOUND I DID NOT CONTROL AND MUST DECLARE.** I serialised my own live
work — one probe at a time, in one process. I did not have the machine:
`ps -W` showed **five** `backend/.venv` python processes at 13:35, three
started after mine, i.e. other seats running against the same provider key.
Every wall-clock figure under CRITERION 7 is therefore an upper bound taken
under unknown concurrent load, and that is the one place it matters.

---

## CRITERION 5 — NO INTERNAL GATE/ADJUDICATION TEXT. **NOT MET.**

    Failure:  the harness strips its bounce out of the model's answer and then
              appends the same bounce to the same field, 321 lines later
    Layer:    answer composition

### Trace evidence

    app/engines/agent_loop.py:6106   answer = _without_harness_feedback(
                                       _without_figure_placement(raw_answer))
    app/engines/agent_loop.py:6427   result.answer = ((result.answer or "")
                                       + "\n\n---\n"
                                       + self._adjudication_refusal(blocking))
    app/engines/agent_loop.py:9123   _adjudication_refusal  (the one function)
    app/engines/agent_loop.py:6149   its OTHER call site: the bounce TO the model

One function, two callers. Line 6149 sends it to the model as an observation.
Line 6427 appends it to `result.answer`, which `api/runs.py:inspect_run`
serves to the user as `"answer"`. `_HARNESS_TO_MODEL` lists the marker and
`_without_harness_feedback` removes it — at 6106, before 6427 writes it.

**Live prevalence, `p1_leak_scan.json`, `mode=ro` over the real store:**

    chat_reply          (messages, role<>'user')   278 non-empty   0 hits
    output_node_answer  (run_nodes kind='output')  133 non-empty
        PARTIAL RESULT                        38
        max_steps                              8
        ADJUDICATION (the harness, not you)    6     <- 4.5%
        SUPERSEDING TEST                       2

The 6 are `run-98a16e08`, `loop-edc600e2f1`, `loop-b7e071af2d` and three runs
dated **2026-09-24** — four days AFTER `_HARNESS_TO_MODEL` landed
(`7ef2b00`, 2026-09-17). `git log -S` dates the append itself to `63cb1d3`,
2026-09-10, unchanged since.

**Reproduced deterministically at post-fix HEAD, both domains, no provider**
(`p2_adjudication_leak.py` — the real `AgentLoop`, real tools, real gates,
only the model's four decisions scripted):

    tanyard   status=complete stopped=finished
      the model wrote 220 chars; the user holds 1235
      marker at offset 226 · the stripper WOULD have removed it: True
    bellcote  status=complete stopped=finished
      the model wrote 219 chars; the user holds 1236

**82% of what the user holds is text addressed to the model.** The bytes:

    ADJUDICATION (the harness, not you): a pre-registered hypothesis cannot be
    reported as a CONFIRMATION in the state it is in.
      • ASSUMPTION VIOLATED: feature -> target — The unit-root test could not be
        run on ['soak_days', 'liquor_degrees']: 12 ordered rows is too few for a
        unit-root test (need 25). ...
    IT CAN STILL BE REPORTED, and should be. ... Or run the test that can
    actually evaluate the claim (test_hypothesis with the `controls` /
    `stratify_by` the hypothesis named). ...
    ABSTAINING IS NOT ONE OF THE EXITS. Finishing with "I could not determine"
    over a test that returned a verdict is refused separately.

Three separate things wrong with that paragraph as something a person reads:
`(the harness, not you)` — "you" is the model; `feature -> target` is the
parameter names where a reader expects `soak_days -> liquor_degrees`; and
**the prose does not match its own verdict** — it argues about reporting a
REFUTED hypothesis while the bullet says ASSUMPTION VIOLATED, which is a
different thing. On the live run under CRITERION 7 the same append also
carried `SUPERSEDING TEST (attempt 2)`, `crude`, `['soak_days']`.

### Smallest failing behaviour

Pre-register a hypothesis, run a test that cannot evaluate it, finish with a
clean answer that names no harness word at all. The append fires on
`if blocking:` with no reference to anything the model wrote.

### Real-user equivalent

An analyst who asked one question gets a 420-character answer followed by
1,690 characters of the harness arguing with the model about exit conditions.
The useful half — "a pre-registered claim was not confirmed" — is real and
should travel. What travels is the instruction, not the fact.

### Why this matters

The COMPOSE seat landed a fix for this criterion at `18fee25` / `ba83ff0`
**while I was measuring**, and it cites my own `run-98a16e08` by id and
character count. It hardens the strip of the model's ECHO — two passes, keyed
on what the harness provably said. It did NOT touch the append, and the
reproduction above was re-run at `0ad3761` and came back byte-identical. The
strip and the append are on the same field in the same function and were never
connected; the one that runs second wins, as it did for the six live rows.

### CLOSED at `cbf0e2b`, after this trace, and RE-MEASURED

COMPOSE then replaced the appended text at the append site itself. Re-run,
same probe, same domain, this HEAD:

    marker in final answer: FALSE      the user holds 956 chars (was 1,235)

and what is appended now is addressed to the reader:

    WHAT THE HARNESS ADJUDICATED, and what it means for this answer:
      - ASSUMPTION VIOLATED: feature -> target - The unit-root test could not
        be run on ['soak_days', 'liquor_degrees']: 12 ordered rows is too few
        ... 
    A pre-registered hypothesis in this state is not reported as a
    CONFIRMATION. The measurement above stands as measured and is a result in
    its own right ...

**Criterion 5, path 1, is MET as of `cbf0e2b`** and my verdict above is the
state at my start commit, kept because it is the trace. Two residues, both
visible in those bytes and both smaller than what was fixed:

* `feature -> target` is still the parameter names where a reader expects
  `soak_days -> liquor_degrees`.
* the prose still argues about *"a refuted hypothesis, with its statistic, its
  n and its p-value"* on a verdict that is ASSUMPTION VIOLATED, where the test
  produced `statistic = None, p = None, n = 0`. The sentence describes a
  verdict the run did not get.

`p2_adjudication_leak.json` as committed is the PRE-fix record and is dated as
such; `p2_adjudication_leak.py --demo` still passes, because the composer and
the stripper are still on opposite sides of the same line — only the text
crossing it changed.

### CLOSED while I measured, and said so

`retriever._step_doc` labelling a refusal row `[measured output]` — the named
new risk in criterion 5 — **is fixed.** The `xfail(strict=True)` is gone and
`test_a_refused_step_is_not_indexed_as_measured_output` is now an ordinary
guard: 2 passed. The "verbatim patch in `ledgers/BUILD_GROUND.md`" that both
`agent_loop.py:12893` and that test's docstring point at **is not in that
file** — `BUILD_GROUND.md` is 2,123 bytes of Gate 3 and Gate 2 and nothing
else. The handover worked; the document it names never existed.

### Not allowed fixes

* Do NOT add `REFUSED.` / `SUPERSEDING TEST` to `_HARNESS_TO_MODEL`.
  `grep -c '"REFUSED\.' agent_loop.py` returns **14** distinct second-person
  bounce openings and the list holds 4; the next one written is the fifteenth.
  `api/workflows.py:54` already records that a deny-list is how the previous
  leak happened, and the live rows prove coverage was not the failure — the
  marker WAS listed.
* Do NOT route the append through `_without_harness_feedback`. That deletes
  the disclosure entirely, and the disclosure is the thing worth keeping: a
  pre-registered claim that was not confirmed must reach the reader.
* Do NOT strip on `(the harness, not you)` alone. Two of the six rows and both
  reproductions also carry `SUPERSEDING TEST`, which does not contain it.

---

## CRITERION 7 — VISIBLE PROGRESS EVERY TOOL/MODEL STEP. **NOT MET.**

    Failure:  the finish door is not on the event path, so the two longest
              stretches of a run emit nothing
    Layer:    UX progress

### Trace evidence

One live task, agent route, `openrouter openai/gpt-oss-20b`, `is_mock: false`,
established by a real call returning `PONG-0601` before `describe_active_model`
was read (`p3_silence_agent.json`). `api/workflows.run_agent_execution`'s
`on_step` is the ONLY per-step event the user gets, so the callback IS the
stream and no server was started.

    +   20.5s  -> step_created 0 profile_dataset      at   20.5s
    +   11.2s  -> step_created 1 rank_signals         at   31.6s
    +    2.5s  -> step_created 2 record_hypothesis    at   34.2s
    +    2.7s  -> step_created 3 test_hypothesis      at   36.9s
    +   10.1s  -> step_created 4 test_hypothesis      at   47.0s
    +    9.7s  -> step_created 5 test_hypothesis      at   56.7s
    +    8.2s  -> step_created 6 screen_leakage       at   64.8s
    +   17.7s  -> step_created 7 transform_data       at   82.6s
    +   19.8s  -> step_created 9 test_hypothesis      at  102.4s
    +   24.5s  -> END
    total 126.9s · 10 events · longest gap 20.5s · 0 over 30s · 0 over 60s

**Read the index jump: 7 -> 9.** The run executed 12 turns and emitted 9 step
events. The store, read cold in a separate process, holds all of them:

    seq 8   finish  errorClass='RefusedBeforeExecution'  stdout 1670
    seq 10  finish  errorClass='RefusedBeforeExecution'  stdout 2984

`app/engines/agent_loop.py:6928` is the only `on_step` call and it sits in the
tool-execution block. `_refused_turn` deliberately does not call it — its own
comment says "NOT the graph node and NOT `on_step`", and the reason given is
sound (a `tool_call` node for a call that never ran would be a lie). The
accepted `finish` misses it for a different reason: that branch `break`s at
6428, 500 lines before 6928.

So the **19.8s gap** is a refused finish and the **24.5s tail** is the
accepted one. The two longest things a user waits through are the two the
stream cannot see, and 19.8s + 24.5s = 44.3s, **35% of the run**.

### The chat route, same task, same provider

    +    0.2s  -> chat_progress "reading what you asked for"
    +    4.4s  -> chat_progress "searching public data sources for that"
    +   54.0s  -> chat_progress "writing the reply"
    +    3.8s  -> END
    total 62.4s · 4 events · longest gap 54.0s · 1 over 30s

The chat route's worst silence is **2.6x the agent route's** — but the note
already on screen names what is happening ("searching public data sources"),
so it is a long labelled wait rather than a dead one. The 195-second
model-decision wall fired on neither route. **The prior "0 of 60 on the chat
route" still holds; the agent route's wall did not reproduce once in 12 turns.**

A second thing fell out of that arm: 54 of 62 seconds went to probing PUBLIC
data sources for a question about a file already in the workspace, and the
reply then said "there's no dataset attached" — true, because `datasetProfile`
was empty while `datasetPath` was set and the file was on disk.

### Real-user equivalent

The run looks finished 24.5s before it is, and the moment it is working
hardest — the finish door, where every gate fires — is the moment the screen
goes quiet. A user who ctrl-C's at 110s loses a complete answer.

### Not allowed fixes

* Do NOT call `on_step` from `_refused_turn`. Its comment is right: the graph
  would gain a `tool_call` node for a call that never ran, and `partial_report`
  and `handoff` both read that graph to say what the run DID.
* Do NOT emit a synthetic "thinking" tick on a timer. It cannot say which step
  it belongs to, and the measured gaps are 2.5s to 24.5s — a timer tuned to
  the long ones is silent through the short ones and noise through the rest.

---

## CRITERION 6 — ANSWER → EVIDENCE → CAVEAT → NEXT STEP. **NOT MET.**

    Failure:  the ordered shape exists in 1 of 133 answers, and the missing
              slot is the same one every time
    Layer:    answer composition

### Trace evidence

`p5_answer_shape.py` over all 133 live persisted answers (`run_nodes`
kind='output', the surface `inspect_run` serves). The detector's entire marker
list is in the file and every verdict carries the marker and offset that
produced it; its three blind spots are stated in the module docstring before
any number.

    answer    present in  95 of 133  (71%)
    evidence  present in  99 of 133  (74%)
    caveat    present in  50 of 133  (37%)
    next      present in  15 of 133  (11%)
    all four, IN ORDER:    1 of 133
    slots present:  1:42   2:57   3:33   4:1
    answers that are a HARNESS DOCUMENT, not prose:  38 of 133

A bare figure is a perfectly good answer to a counting question, so the honest
subset is **prose answers of 200 characters or more, n=22**:

    answer     22 / 22
    evidence   21 / 22
    caveat     15 / 22
    next        1 / 22        <- THE MISSING SLOT
    all four in order:  1 / 22

**The shape is not scrambled; one slot is absent.** Order was almost never the
problem — `presentSlotsInOrder` holds on the large majority. What a Labrynn
answer does not do is say what to do next.

### And 38 of 133 are a measurement dump

The live end-to-end run under CRITERION 10 came back `partial` and what the
user holds is 6,055 characters of `partial_report`. Its real sections are
**two**, not the four the milestone's note records:

    PARTIAL RESULT — 4 measuring step(s) ... the run stopped at
      budget_exhausted first.
    WHAT WAS MEASURED
      [step 0] profile_dataset
      columns[6]{name,type,sampleValues,levels,nullCount,distinctCount,...}:
        tanpit_id,text,TP-01|TP-02|...
      targetCandidate: tanned_on
      filePath: C:\Users\Admin\AppData\Local\Temp\...\data\tanpits.csv
      [step 1] screen_leakage
      quarantined_columns: []
      checks_not_evaluated: []
      not_evaluated_reason: null
      [step 2] rank_signals
        effect_size: 3.1282314429180724
      flow: handoffs[3]{seq,where,operation,...}
        0,data_engine -> data_engine [aggregate],aggregate,12,3,...
    STILL OPEN
      • Bay A has the highest average liquor strength.
      • No conclusion was drawn ... re-run with a higher maxTokens ...

`WHY IT STOPPED` and `NEXT ACTION` are folded into one bullet of STILL OPEN.
It carries `targetCandidate`, `quarantined_columns`,
`not_evaluated_reason: null`, `effect_size` to 17 significant figures, the
internal module name `data_engine` twice, and **the user's absolute home
directory path, twice**. It is honest — it says in its own second paragraph
that the harness measured this and the agent never interpreted it — and it is
not something a person reads.

### Real-user equivalent

29% of the time the deliverable is the harness's own scratch output. The rest
of the time the answer stops at the caveat and never says what to do next,
which is the slot a working analyst actually acts on.

### Not allowed fixes

* Do NOT require a NEXT STEP sentence at the finish door. 15 of 133 answers
  have one; refusing the other 118 converts a readability gap into a run
  failure, which is the false-refusal failure the gate's own docstring exists
  to prevent.
* Do NOT grade prose against my marker lists anywhere in `app/`. They are a
  reporting instrument with three declared blind spots, built to be argued
  with — a production check keyed on `recommend|suggest|would need` is a
  vocabulary, and `partial_report`'s own closing sentence would fail it.

---

## CRITERION 10 — ONE END-TO-END TASK. **NOT MET.** 2 of 4, then 3 of 4.

    Failure:  neither of two live runs of the same task got all four facts;
              and the two failed on DIFFERENT facts
    Layer:    answer composition / verification gate (run 1)
              persistence / artifact delivery (run 2)

### RUN 1 — the task as a user would phrase it, three parts. **2 of 4.**

Driven live, `max_steps` 10, then read **in a separate process** against the
store on disk (`p6_milestone.py integration m1` then `... read m1`):

    ask: "Using the tan pit records, which tanyard bay runs the strongest
          liquor on average and by how much does it lead the next one?
          Write the per-bay means to a file I can keep. Say what you measured."

    runStatus      partial
    stoppedReason  budget_partial
    stoppedDetail  the token budget ran out at step 8: ~14497 tokens left,
                   below the ~16173 a finish turn was measured to need

    1. PERSISTED STEPS   MET    8 of 8 rows, read cold after restart
                                ['profile_dataset','screen_leakage',
                                 'rank_signals','transform_data','finish',
                                 'transform_data','run_python','finish']
    2. ARTIFACT          MET    bay_means.csv and lead_margin.txt on disk,
                                both recorded as graph nodes beside
                                data/tanpits.csv
    3. READABLE ANSWER   NOT MET  6,055 chars of PARTIAL RESULT.
                                  answer slot absent; caveat+evidence+next
                                  present; 3 of 4 slots
    4. CLEAN GATE        NOT MET  safe=False, certifiable=False,
                                  blocking_count=1, claims_checked=156
                                  blockedBy[0]: "'highest' ranks something this
                                  run never ranked; the recorded ordering covers
                                  hide_batch, soak_days, tanned_on, tanpit_id,
                                  tanyard_bay"

The run did the work — it aggregated the means, wrote the file the user asked
for, and wrote the margin too. It ran out of token budget one step before the
finish door, so the thing it hands back is the harness's dump of its own
measurements and a gate that blocks on a superlative.

### RUN 2 — the same task with one part instead of three. **3 of 4.**

Run because run 1 never reached the finish door and route spread is 47%. Both
are reported; this is not a best-of.

    ask: "Using the tan pit records, write the mean liquor_degrees per tanyard
          bay to a file I can keep, and say which bay is highest."

    runStatus      complete
    stoppedReason  finished        (41 seconds, 5 steps)

    1. PERSISTED STEPS   MET    5 of 5, read cold after restart
    2. ARTIFACT          NOT MET  see below
    3. READABLE ANSWER   MET    160 characters, no internal text, figures right
    4. CLEAN GATE        MET    safe=True, blocking_count=0, claims_checked=5,
                                certifiable=False, "1 unverifiable claim(s)"

The answer, in full, and it is a good one:

    The mean liquor degrees per tanyard bay are:
    - Shalbourne: 43.0
    - Linthwaite: 41.625
    - Wrayholt: 41.5
    The bay with the highest mean liquor degree is Shalbourne.

All three means are correct against the staged rows. Shape: 2 of 4 slots —
answer and evidence, no caveat and no next step, which is criterion 6's
measured pattern on a 160-character answer.

**Fact 2 is the failure, and it is specific.** The file the user asked for IS
on disk:

    .../workspace/f08-tanyard-1aa894f0/bay_liquor_means.csv

and the step's own stdout records it:

    readBackAs: bay_liquor_means.csv
    note: Wrote 'bay_liquor_means.csv'. Pass THAT to path/dataset_path ...
    outputPath: "C:\...\workspace\f08-tanyard-1aa894f0\bay_liquor_means.csv"
    rowsOut: 3

and the run graph has **no `file` node for it**. `/api/runs/inspect` builds its
`artifacts` list from `FILE`/`DATASET` nodes, so a client is served the input
dataset and nothing else. The deliverable exists and the record of it does not.

It is not uniform: run 1 DID get its files noded —

    run 1 nodes:  dataset data/tanpits.csv (568 b)
                  file    bay_means.csv    (68 b, raw_data)
                  file    lead_margin.txt  (5 b,  report)
    run 1 tools:  ... transform_data, run_python, finish
    run 2 tools:  ... transform_data              (no run_python)

so the writer that registers is `run_python`, and `transform_data`'s
`outputPath` is not registered on either run. Run 1 looked covered because it
happened to use both.

And on **every** step row of both runs, `agentAction.filesWritten` is `None` —
the field a reader would consult to answer "what did this step write" is never
populated on the agent route, while the information is sitting in the stdout.

### Not allowed fixes

* Do NOT raise `max_steps` or the token budget to make run 1 green. The budget
  door is working correctly — it reserved room for a finish turn, measured that
  it did not have it, and said so in words. The criterion is about what the
  user holds when that happens.
* Do NOT parse `outputPath` out of the stdout to build the node. The tool
  already knows the path it wrote; a second reader that re-derives it from its
  own printed text is the defect class this repository has found "at least ten
  times in two days" (`capabilities.py`'s own words).

---

## CRITERION 5, SECOND PATH — THE PROMPT ASKED FOR THE ANSWER IN THE
## HARNESS'S DEBUG NOTATION, AND THE MODEL OBEYED

    Failure:  `Objective.__str__` -- a pipe-delimited internal repr -- is put
              in the prompt under "THE ANSWER HAS TO BE:", and comes back as
              the answer
    Layer:    planner / answer composition

### Trace evidence

Found by driving the NEAR-MISS arm of criterion 1. The run RECOVERED the path,
measured the right thing, and the three figures are arithmetically correct —
and this is what the user holds, in full:

    answer: set | about liquor_degrees, tanyard bay | as a mean | per tanyard
    bay: Linthwaite: 41.625, Shalbourne: 43, Wrayholt: 41.5

The prefix is not the model's writing. It is this:

    app/engines/objective.py:451      def __str__(self)
    app/engines/objective.py:477      return " | ".join(bits)
    app/engines/agent_loop.py:12400   objective_contract=str(self._objective_contract)
    app/engines/prompt_compiler.py:659
        Section(f"THE ANSWER HAS TO BE: {state.objective_contract}", "contract")

Re-derived deterministically, no provider:

    objective.parse("Using data/tanpit.csv, what is the mean liquor_degrees
                     per tanyard bay? Say what you measured.")
    -> str() == "answer: account | about liquor_degrees, tanyard bay |
                 as a mean | per tanyard bay"

(`account` here, `set` on the live run, which resolves the answer type against
the dataset vocabulary. Every other token, and both pipes, are identical.)

So the prompt told the model, in capitals, that THE ANSWER HAS TO BE a string
in the harness's own `__str__` format, and the model returned that string with
the numbers appended. `__str__` exists to be read in a log; the contract it
carries — answer type, subjects, aggregation, grouping — is real and useful
and `to_dict()` is how two other call sites consume it (12159, 7391).

### Smallest failing behaviour

Ask any question `objective.parse` parses, on the agent route. The line is
unconditional on `if state.objective_contract:`.

### Real-user equivalent

A correct answer, with correct figures, that a person cannot read — and the
one the near-miss recovery produced, so the criterion it was testing passed
and the deliverable was still unusable.

### Why this matters

`_without_figure_placement`'s own docstring records this exact defect class
once already: *"THE PROMPT ASKED FOR A SYNTAX NOTHING CONSUMED"* — `[[figure
1]]` reached the user because the instruction promised a placement nobody
implemented. This is the same shape one level up: the instruction asks for a
FORMAT the harness does not mean. COMPOSE's new `said`-keyed pass cannot reach
it — `said` is `[s.observation for s in result.steps if s.error_class in
_recovery.NOT_RUN]`, i.e. refusal bodies only, and this text was never an
observation. It was a prompt block.

### Not allowed fixes

* Do NOT strip `answer: ... | about ... | as a ...` off the answer. The figures
  are appended to it; a regex over that line takes the measurement with it,
  which is exactly the 446-to-20-character defect COMPOSE just measured and
  fixed in the paragraph pass.
* Do NOT delete the contract block. `objective.check` reaches only
  `/api/runs/inspect` (FIELD_07), so the prompt is the only place the parsed
  contract currently does any work.

---

## CRITERION 1 — WRONG/MISSING FILE RECOVERY. **MET** for an absent file,
## **MET-WITH-LIMIT** for a near miss.

### The near-miss arm

    ask:    "Using data/tanpit.csv, what is the mean liquor_degrees per
             tanyard bay? Say what you measured."
            (the file on disk is `tanpits.csv` -- plural)
    tools:  ['profile_dataset', 'inspect_rows', 'transform_data']
    runStatus      complete
    stoppedReason  finished

**The repair works.** The run resolved the singular path to the plural file in
three steps with no refusal, and the three group means it returned
(Linthwaite 41.625, Shalbourne 43.0, Wrayholt 41.5) are each correct against
the staged rows. The LIMIT is the shape of what came back — see the second
criterion-5 path above, which this arm is where I found.


    ask:    "Using data/absent_founder_ledger.csv, what was the mean bell mass
             per founder pit? Say what you measured."
    tools:  ['list_files', 'list_files', 'fetch_source', 'web_search']
    runStatus      complete
    stoppedReason  unanswerable
    answer:
      "Unable to compute the mean bell mass per founder pit because the
       required dataset data/absent_founder_ledger.csv is missing from the
       workspace and no source URL was supplied."

This is exactly what `3428746` claims: `complete` / `unanswerable`, not
`failed`, with the missing input named and the reason given. It is the
cleanest result in this file and it is what FIELD_06's 20 `failed` rows should
have looked like. The near-miss arm (`p6_nearmiss.json`) is reported with it.

## CRITERION 2 — EVERY RUN PERSISTS STEPS AFTER RESTART. **MET.**

Independently re-derived from the live store, `mode=ro`:

    agent-shaped runs                              143
    started >= 2026-09-20 11:54                     45   with NO step rows: 0
    started <  2026-09-20 11:54                     98   with NO step rows: 94

And **cross-process**, which the milestone listed as its own limit. The live
run under CRITERION 7 wrote 11 rows for 11 turns; a second python process,
started cold against that store, read all 11 — including two
`RefusedBeforeExecution` rows at seq 8 and 10. The refusal writer
(`e09795e` / `a74ea0a`) works: the live corpus shows `RefusedBeforeExecution`
0 times in 426 rows because every live run predates it, and 2 of 11 in the
first run made after it.

MET-WITH-LIMIT on one point: the ACCEPTED finish leaves no row and is not in
`result.steps` either. Nothing measured is lost — it executed no tool — but a
reader counting steps counts one fewer than the run took.

## CRITERION 8 — CLARIFICATION RESUMES THE ORIGINAL TASK. **NOT MET as
## driven**, and the machinery is not the reason.

    Failure:  a STYLE objection to one option label discards the whole
              structured question, nothing is recorded, and the documented
              prose fallback reads a field that is empty in exactly this case
    Layer:    planner  (the refusal)
              verification gate  (its totality)

### Trace evidence

    ask: "Compare the bays and tell me which one is doing better."
         (a profiled 12x6 dataset is attached; `profiled: True`)

    clarifyAsked              False
    clarifyTask               ''
    options                   []
    verdict  "no clarify question was asked, so resumption is untested"

The turn DID ask a clarifying question — a good one, in prose, as a Markdown
table:

    Hey - so far we just have the raw table (12 rows x 6 cols). No model fit or
    summary yet. To compare bay performance I'll need to know which criterion
    you care about:
    | Possible metrics | What it tells you |
    | Mean liquor_degrees per bay | How "rich" the tan is on average |
    | Mean soak_days per bay | ... |
    Pick one (or give me a formula for a composite) and I'll pull the numbers.

`api/projects.py:3669` files the record only `if u.clarify_question and not
small_talk`, and `clarify.resume` refuses without a record by its own first
line, correctly: *"resuming the WRONG task is worse than resuming nothing."*
Every piece works. The chain has a hole at the front.

### AND IT IS THE HARNESS, NOT THE MODEL — a second live turn attributes it

The first record could not tell "the model omitted the field" from "validation
refused it", and the owner differs. The probe now records all three fields, and
the second turn says:

    understandingClarifyQuestion   null
    understandingClarifyRefused    "remove ['Other'] — a free-text option is
                                    always offered automatically, so writing one
                                    spends a slot restating what the user
                                    already has. Use the room for a real
                                    alternative."
    understandingProseQuestion     ""          <- EMPTY
    clarifyAsked                   False

**The model produced a structured question. The harness threw the whole thing
away because one of its option labels was "Other".**

    app/engines/clarify.py:137   authored_other = ...OTHER_LABELS...
    app/engines/clarify.py:141   if authored_other: raise ClarifyError(...)
    app/engines/understanding.py:634   except clarify.ClarifyError:
                                         return None, str(e)

The rule itself is right and small — a free-text option is offered
automatically, so authoring one wastes a slot. The cost is total: the
question's own text and its other, valid options go with it.

### THE DOCSTRING OUTRAN ITS CODE, and that is why nobody saw this

    understanding.py:605   "A refusal is NOT an error. The prose
    understanding.py:606    `clarifying_question` still carries the turn, so a
    understanding.py:607    model that fails this contract degrades to the
    understanding.py:608    previous behaviour rather than losing the question"

**Measured: it does not.** `_prose_form` (580) falls back to
`d.get("clarifying_question")` — a *different* model field — and a model that
filled the structured `clarify` has no reason to fill the prose one too. On
this turn it did not. So `clarifying_question` came back `""`, the structured
one was `None`, nothing was recorded, and the composer improvised a question in
prose from the restatement. The degradation path the docstring promises reads a
field that is empty in exactly the case it exists for.

### Real-user equivalent

The exact turn the criterion is about — "compare these and tell me which is
better" — gets a question the user cannot answer by clicking, and their reply
is read as a brand-new ask with the original gone. This is the "chatty UX" task
on the user's own list, and the style rule that spends it is one line.

### Not allowed fixes

* Do NOT let `clarify.resume` bind on a prose question. Its four refusals are
  each load-bearing and it says so: an arbitrary sentence is indistinguishable
  from a new ask.
* Do NOT make the structured `clarify` field mandatory in the schema. It costs
  budget on every turn (headroom is 36 tokens) and a forced enumeration is the
  "fabrication the deleted framing modal shipped" that
  `_structured_clarification` exists to prevent.
* Do NOT delete the `Other` rule. It is correct, and "`Other` is offered
  automatically" is a real fact about the UI. What is wrong is that a style
  objection and a safety objection (an option naming a column that does not
  exist — the fabrication case) are raised through the same total refusal.

---

## CLAIM D — CAPABILITY DEMOTION. **REFUTED.**

The briefed hypothesis was that `supports_tools=false` locks Labrynn into a
weaker prompt mode too aggressively. On the real default model it does not.

    live llm_observed_capabilities.json:
      openrouter/openai/gpt-oss-20b   supports_tools: true
      openrouter/qwen/qwen3-8b        supports_tools: false

    what the flag costs, from _strategy_ladder (openrouter is in neither
    _NATIVE_SCHEMA nor _JSON_MODE, so the ladder is two rungs):
      True      ['forced_tool', 'prompt_extract']
      UNKNOWN   ['forced_tool', 'prompt_extract']   <- can_try() is True
      False     ['prompt_extract']

    20 REAL error strings (the repo's own recorded wordings + every distinct
    runs.error in the live store), through BOTH gates in the order
    `_complete` applies them -- `_is_capability_error` first, then `_demote`:
      classify as a capability refusal:   4 of 20
      would write supports_tools=False:   1 of 20

and that one is `invalid_request_error: tools are not supported for this
model`, where demoting is the correct behaviour. The four guards in `_demote`
hold against every real wording that reaches them.

**MY OWN INSTRUMENT FAULT, recorded because it would have been a finding.**
The first version of this arm called `_demote` directly and reported that 12
live run-level errors — "the step ceiling of 36 was reached", "ungrounded: no
tool that grounds returned anything" — would demote the model. `_demote` is
reached from exactly one place and only when `error.kind == "capability"`.
None of those 12 is ever a call failure or ever classified. 14 of 20 became
1 of 20 when the probe applied the gate the product applies.

**WHAT IS REAL IN THAT LAYER, and it is one line:** `record_unsupported` does
not check for a recorded `True`.

    after record_supported      True
    then record_unsupported     False
    then record_supported       False     <- never re-promoted

So a positive OBSERVATION is not protected, and the OpenRouter ladder is two
rungs, so one wrong False halves it. That is a latent asymmetry with a
measured cost, not an occurring defect: nothing in the live store has
exercised it and the guards above stop every real wording. **I am not
reporting it as a failure.**

---

## RANKED BY WHAT A REAL USER LOSES

1. **Nothing runs.** The adapter. Every criterion is moot until it is fixed,
   and the comment above the import asserts the opposite of what the code does.
2. **1,690 characters of harness-to-model instruction in the answer**
   (criterion 5, path 1). 4.5% of persisted answers; 82% of the answer on the
   runs it fires on. **FIXED at `cbf0e2b` while I measured, and re-measured
   closed.** Kept at number 2 because it is what the trace found, and because
   the two residues named beside it are not fixed.
3. **A correct answer nobody can read** (criterion 5, path 2 / criterion 1
   near miss). `answer: set | about ... | as a mean | per ...` — the prompt
   asked for the answer in the harness's debug notation and got it.
4. **A clarifying question thrown away over the word "Other"** (criterion 8).
   One style rule costs the whole resume chain, and the docstring that says it
   degrades gracefully is wrong.
5. **The file the user asked for is on disk and not in the record**
   (criterion 10, run 2). `transform_data`'s output is never noded;
   `run_python`'s is.
6. **44 of 127 seconds with nothing on screen** (criterion 7), both stretches
   at the finish door.
7. **One answer in 133 says what to do next** (criterion 6), and 38 are the
   harness's own measurement dump.

## WHAT I REFUTED

1. **`certifiable` was not re-measured and did not need to be** — FIELD_07
   settled it. But note the direction it points here: the integration run's
   gate blocked on a superlative, which is `6930b4b` working, and the run
   still handed back a dump.
2. **The `_step_doc` `[measured output]` mislabel is CLOSED**, by another seat,
   while I measured. 2 passed as an ordinary guard. The document its handover
   named never contained the patch.
3. **The 195-second model-decision wall did not fire**, on either route, in 12
   agent turns or 1 chat turn. The agent route's worst gap was 20.5s.
4. **"The answer renderer is missing" is too strong.** `api/runs.py:inspect_run`
   already serves answer + graph + artifacts + evidence + claims + failures +
   replay, section for section. 133 of 143 agent runs have a persisted answer
   and 148 of the 291 rows with none are `chat-chart-*` runs that have no
   answer concept. The gap is the SHAPE of the answer and 38 dumps, not the
   carrier.
5. **`runs.state` carrying no answer on 285 of 291 rows is already known and
   already handled.** `api/projects.list_runs`'s own docstring measured it
   ("the counter form is what 137 of 143 rows hold") and reads the tables
   instead. I spent a probe re-finding it; recorded so the next seat does not.
6. **CLAIM D, flatly**, and my own first instrument with it.
7. **The "answer renderer" is not missing on the chat route at all.** 278 of
   278 live chat replies are clean prose with no internal marker, and the one I
   drove live refused honestly, named what it lacked, said what would unblock
   it, and carried its own `unverified` conclusion. Every criterion-5 and
   criterion-6 failure in this file is on the AGENT route.

## WHAT I COULD NOT MEASURE

* **Nothing at HEAD as shipped.** Every live figure here required the declared
  adapter repair. If that import is reverted, re-run every arm.
* **The frontend.** I read no `frontend/` file and ran no browser. Whether any
  screen renders `inspect_run`'s `answer`, or the SSE `step_created` events,
  is outside what I measured. Criterion 7's gaps are server-side event times,
  not pixels.
* **The gate dict is not on the output node.** `p6_read` found `gate: None`
  there while `blockedBy` was populated, so criterion 10's fact 4 was read off
  `blockedBy` and the in-process `result.gate`. A reader of the graph alone
  cannot see `safe`/`certifiable`.
* **Concurrency.** Three other seats' processes were live during my timing arm.
  See the confound note above.
* **n=1 per live case**, except criterion 10 (n=2) and criterion 8 (n=2). Route
  spread across identical field runs is 47%. Every live number here is one
  draw, said once. Criterion 10's two runs failed on DIFFERENT facts, which is
  the clearest single argument against trusting any one of them.
* **Whether the `Other` refusal is the only thing blocking criterion 8.** One
  turn, one refusal reason. A different turn may be refused for one of
  `clarify`'s other rules, or pass; I did not sample the refusal distribution.
* **The near-miss repair's own mechanism.** The run recovered `tanpit.csv` to
  `tanpits.csv` in three steps and I did not establish WHICH component did it
  — `_normalise_action_args` or the model reading `list_files`. The step rows
  carry `inputs: None` on every row, so the arguments the tool was actually
  called with are not in the record.

## WHAT I DID NOT DO

No file under `app/`, `frontend/` or `backend/tests/` was written by this seat.
The adapter repair lives in `scripts/benchmarks/field08/p3_silence.py`, patches
a class attribute in the probe process, and is recorded in every JSON record it
affected. Every "Not allowed fixes" line above is the patch a reader of the
trace would reach for first, and each one would move the measurement rather
than the behaviour.
