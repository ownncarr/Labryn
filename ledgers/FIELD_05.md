# FIELD_05 — AGENT 1, FIELD SCIENTIST (2026-09-25). Round 5.

Evidence only. No fixes proposed; `app/`, `frontend/` and `tests/` untouched by
me. I own `backend/scripts/benchmarks/field05/**` and this file.

## VERDICTS, ONE LINE EACH

    1  the harness does not know what     PARTLY REFUTED, and RELOCATED.
       OUTPUT was asked for               `objective.parse` holds the named
                                          slot in 16 of 18 asks. It has NEVER
                                          run on the chat route: 0 of 291
                                          recorded runs and 0 of 26 live turns
                                          filed a contract. The ceiling is
                                          high; the route does not reach it.

    2  there is no task state             CONFIRMED for the chat route, and the
                                          trace is one turn apart, 2 of 2
                                          domains. 16 of 18 chat turns record
                                          steps=0, runs=[]. "No moisture_pct
                                          summary has been computed ... so I
                                          cannot report it", then the correct
                                          three means on the next turn, same
                                          project, nothing run in between.

    3  a partial failure is not useful    REFUTED. The write-up exists (4,580 /
                                          2,942 chars), names its measuring
                                          steps, quotes the measurements, is
                                          persisted, becomes a finding and is
                                          served by 3 endpoints. What is broken
                                          is narrower and named below.

    4  "I can't verify" reads the same    CONFIRMED, but not where the claim
       as "I can't do it"                 put it. Those two now differ
                                          (`f486a72`, landed mid-session).
                                          What collapses is ANSWERED CORRECTLY
                                          vs DECLINED: `certifiable` was False
                                          on 22 of 22 gated turns and `safe`
                                          was True only on the 2 turns that
                                          answered nothing.

---

## PROVENANCE

Tree `C:\Users\Admin\Desktop\Onkar\Labryn`, branch `main`.

**HEAD moved under me twice**, `6ae0b53` → `cc5f93d` (17 commits). Two of them
touch files my findings name, and both landed BETWEEN my probes:

    a572b49  17:24:37  objective.py   +125  `check` only; `parse` untouched
    f486a72  17:28:18  projects.py     +52  the conclusion part
                       converse.py    +110

So, stated per probe rather than for the round:

    probe  ran          against          files it reads
    p1     17:09-17:16  6ae0b53          projects.py eef477f2, objective.py 596a657b
    p1b    17:34        (re-read of p1's own records, no new run)
    p2b    17:44        (re-read of p1's own records, no new run)
    p3     17:36-17:41  bf3d7b0..cc5f93d workflows.py 1c13dc1c, agent_loop.py 17a6befc — both
                                          byte-identical at 6ae0b53 and at HEAD
    p4     17:45-17:58  cc5f93d          projects.py 8dada4be, converse.py eb21870a
    p2     17:58-       cc5f93d

`parse` being untouched by `a572b49` was checked by listing the functions in
its diff, not by reading the message.

**Model: real, and checked BEFORE `describe_active_model()`.** Every probe
calls `fixtures.real_model()`, which invokes the provider and only then reads
the description: `PONG-5051`, then `{'provider': 'openrouter', 'model':
'openai/gpt-oss-20b', 'is_mock': False, 'reason': 'ok'}`.

**THE LIVE CORPUS WAS NOT WRITTEN.** Every probe calls `fixtures.isolate()`
BEFORE `app.config` is imported (it raises if `app.config` is already in
`sys.modules`) and `assert_isolated()` refuses to continue unless the resolved
store path contains `labrynn-field05`. Corpus reads are `mode=ro` through a
URI. `scripts/benchmarks/field05/corpus.py`, run before and after:

                    before    after
    projects           274      274
    runs               291      291
    steps              426      426
    messages           557      557
    run_nodes        4,004    4,004
    run_edges        6,014    6,014
    plans               34       34
    findings             4        4
    gate_results       134      134

**Fresh domains: CHARCOAL** (a collier's earth-kiln burns) and **PARCHMENT** (a
parchmenter's hide lots). 0 hits across all 88 files in `ledgers/` for every
noun and every column name — `charcoal`, `collier`, `kiln_id`, `billet`,
`cordwood`, `char_yield`, `hearth`, `parchment`, `parchmenter`, `lunellum`,
`folio_count`, `scrape_hours`, `opacity_pct`, `hide_lot`, `flesher`,
`stretch_mm`, `hearth_site`, `wood_kind`, `char_yield_kg`, `billet_count`,
`moisture_pct`, `burn_date`, `flesher_shop`, `skin_grade`, `limed_on`,
`burns.csv`, `hides.csv`. **Rejected as spent**, having grepped non-zero:
turbary, kelp, puppet, marionette, dovecote, icehouse, limekiln, thatch,
millinery, bookbinding, vellum, cider, orchard, creamery, coppice — plus
millwright and lacquerware, which FIELD_04 spent. Both domains carry a
DISTRACTOR numeric column that is also the profile's `targetCandidate`, a DATE
column spanning two years (one claim is a time range), and a `lat`/`lon` pair.

**Two faults in my OWN probes, found by executing them and corrected rather
than left in the numbers:**

* `p1_slots.py` read `artifact["spec"]["form"]`; `engines/artifacts.py:204` puts
  `form` at the TOP level, so that column read `None` on both chart turns and
  measured nothing. Re-derived in `p1b_chartform.py` from p1's own store.
  **It changed the verdict**: the chart turns delivered a correct `scatter`.
* `p4_disclosure.py`'s `saysCant` regex uses a straight apostrophe; the model
  writes `can’t` with U+2019, so that column under-fires. No finding below
  rests on it; the part kinds and the gate fields do.
* `p2_state.py`'s `ABSENCE` regex does not contain "has been computed", so
  `assertsAbsence` reads False on the very turn that says "No moisture_pct
  summary has been computed for this dataset in this workspace, so I cannot
  report it." A phrase list is the wrong instrument and the reason is in
  `LOOP.md` — the buyable thing was never the phrase. The verbatim replies are
  quoted below and nothing rests on that column.

**A third fault, in the round's own hygiene**: I hit
`/api/projects/{id}/task-ledger` and got 404. The route is `/tasks`
(`api/projects.py:1338`). My URL, not the product's.

---

# CLAIM 1 — THE HARNESS DOES NOT KNOW WHAT OUTPUT WAS ASKED FOR

**PARTLY REFUTED, AND RELOCATED.** The typed contract is strong. It has no
caller on the route the user talks to.

```
Failure:
  `objective.parse` is never called on the chat route, so nothing compares the
  answer with the ask on the only route a user's turns go through.

Layer:
  objective understanding (reachability, not capability)

Trace evidence:
  `objective.parse` has exactly ONE production caller in the whole tree:
  `app/engines/agent_loop.py:5598`. `grep -rn "objective.parse" app/` returns
  that line and docstrings. `app/api/projects.py` `chat()` (line 2663) imports
  understanding, boundaries, context_engine, ethics, memory, run_ledger,
  acquire, converse, style, planner, sources — and not `objective`.

  Over the LIVE corpus, read `mode=ro`
  (`scripts/benchmarks/field05/p0_survey.py`):

      runs                                        291
      runs whose state holds `objectiveContract`    0
      runs whose state blob mentions the string     0
      run_nodes carrying `answerType`               3

  And over 26 live turns this round, 2 domains, 1 fresh project each:

      chat turns that filed an objective contract   0 of 26

  The contract IS filed on the agent route — `p3` reproduced it live:
  `runs.state` for `run-e3f96d35` holds `objectiveContract` among its keys.
  It is written at `api/workflows.py:1106`. Only 6 of the 291 recorded runs
  ever went through that route, and all 6 predate the line (2026-09-20).

Smallest failing behaviour:
  Ask anything on `POST /api/projects/{id}/chat`. No `ObjectiveContract` is
  constructed, so no slot can be violated, so `objective.check` — which exists,
  is called, and returns per-slot findings — runs zero times per user turn.

Real-user equivalent:
  An analyst asks for "the median X per Y in kilograms" and gets a number. The
  slot that would have said "you asked for a median and this is a mean", or
  "you named a unit nobody honoured", is filled on a route they never touch.

Why this matters:
  It is the dominant defect class inverted: not two carriers of one fact, but
  ONE carrier with two routes and only the quiet route wired to it. Every
  measurement this project has made about the contract — 72 paired
  extractions, the select/measure separation, the arithmetic check — describes
  a mechanism no user turn has ever reached.

Not allowed fixes:
  Do NOT add a slot for "chart form", "file to write" or any other thing my
  table shows missing until it is measured on a route that runs. And do NOT
  bolt a regex contract onto chat: `objective.py`'s own docstring records why
  there is deliberately no regex fallback, and `understanding.py` removed one.
```

## WHAT THE CONTRACT ACTUALLY CAPTURES — the ceiling, measured

Nine asks, each naming exactly one of the things the user says are not held to,
x two domains, live provider, `known_fields` as `agent_loop` passes them
(`p1_slots.py`, `p1_report.py`):

    the ask names            slot            charcoal   parchment
    a requested ACTION       answer/format   HELD       HELD
    an ARTIFACT TYPE         answer_type     HELD       HELD
    a CHART TYPE             —               EMPTY      EMPTY
    specific FIELDS          subjects        HELD       HELD
    a FILTER                 constraints     HELD       HELD
    a TIME RANGE             constraints     HELD       HELD
    a SUCCESS CONDITION      answer_type     HELD       HELD
    an OUTPUT FORMAT         output_format   HELD       HELD
    a GROUPING + UNIT        grouping/unit   HELD       HELD

**16 of 18 HELD.** The two EMPTY are the same slot that does not exist: there
is no member of `OUTPUT_FORMATS` (`value_only`, `value_with_label`, `list`,
`table`, `prose`) for a CHART, and no field anywhere on `ObjectiveContract`
carries a chart FORM. The timeframe extraction is exact —
`timeframe: burn_date between 2024-01-01,2024-12-31` from the words "in 2024
only".

**Cross-domain stability: 6 of 9 ask shapes contract IDENTICALLY.** The three
that do not:

    chart-scatter     answer_type  relationship / artifact   + output_format
    action-file       answer_type  number / set              + output_format, subjects
    format-valueonly  measure      differs

A consumer that branched on `answer_type` for "draw me a scatter" would take
two different branches in two domains on the same ask shape.

## WHAT THE RUN DELIVERS — where ask and delivery diverge

Same 18 turns, delivery checked mechanically against the truth computed from
the six staged rows (the probe that ran them holds no expected answer):

    ask shape           delivered as asked   what actually came back
    chart type          2 of 2               a correct `scatter`, 6 correct
                                             points, 0.2 s, no model
    a FILTER            2 of 2               43.07 / 6.1667 — exact
    OUTPUT FORMAT       2 of 2               "252.9" / "44.1" — 5 and 4 chars
    GROUPING + UNIT     2 of 2               exact medians per group
    specific FIELDS     0 of 2 in full       one field answered, the other
                                             declared unavailable
    a TIME RANGE        1 of 2               charcoal exact; parchment refused
                                             for want of dates that are in the
                                             file it was given
    SUCCESS CONDITION   0 of 2               neither reply begins yes or no;
                                             both say the mean is not available
    ARTIFACT TYPE       0 of 2 as an artifact  2,986 and 3,116 characters of
                                             prose plan; no pipeline row
    a requested ACTION  0 of 2               no file was written; one reply
                                             says a file WAS written

**The one ask shape with zero divergence is the one that never asks the model.**
`_direct_chart_step` (`api/projects.py:2053`) reads the rows with pandas and
returns in 0.2 s. Every divergence above is on a path where a model is asked
for the answer and the harness holds no record of what was asked for.

---

# CLAIM 2 — THERE IS NO TASK STATE

**CONFIRMED for the chat route.** The state vocabulary exists and the chat
route writes into almost none of it.

## WHAT IS ALREADY RECORDED — measured before concluding anything is absent

    runs.status         3 values over 291 live runs: complete 218, partial 38,
                        failed 35. `LoopResult.run_status` derives them from
                        `stopped_reason` and `PARTIAL_REASONS`.
    stopped_reason      `STOP_REASONS` + a `<door>_partial` for every door
    run_graph kinds     12, counted over 4,004 live nodes: claim 1728,
                        llm_call 785, tool_call 640, request 143, output 143,
                        plan 141, test 137, dataset 85, file 82, evidence 80,
                        hypothesis 20, transform 20
    store.project_steps id, run_id, project_id, seq, payload, created_at
    partial_report      5 fields, each naming the producer it quotes
    agent_loop.delivered  **NOT a task state.** `agent_loop.py:448` —
                        "What the MODEL is actually handed for a step — with
                        the cut announced". It is the observation-window
                        truncation. The charter named it as evidence of
                        delivery state; it is about bytes, not tasks.

That is a real state machine, and `dataset → transform → evidence → claim →
output` is already the run graph's own spine. The defect is not that it is
missing.

```
Failure:
  A chat turn leaves no task state at all, so the harness cannot tell
  "nothing has measured this yet" from "this cannot be measured", and says the
  second when the first is true.

Layer:
  persistence, then objective understanding

Trace evidence:
  Over the 18 p1 turns, read back from their own store
  (`p2b_stateclaims.py`):

      turns recording 0 steps and 0 runs      16 of 18
      turns recording a run                    2 of 18  (both charts)
      rows in `messages` per turn              2 of 2

  A turn that computed 43.07 exactly leaves `steps=0, runs=[]`. `runs.status`
  cannot describe it because no run row exists.

  AND THE TRACE, one turn apart, same project, same workspace, **2 of 2
  domains, no repeats needed** (`p2_state.py`):

    CHARCOAL
    t0  "report char_yield_kg and moisture_pct for each hearth_site"
        "**char_yield_kg (mean by hearth_site)**
         - Ardsley  = 40.3 (n = 2)
         - Bewcastle = 40.45 (n = 2)
         - Calderthwaite = 45.7 (n = 2)

         **moisture_pct**
         No moisture_pct summary has been computed for this dataset in this
         workspace, so I cannot report it."

    t1  "now give me moisture_pct for each hearth_site"
        "Ardsley 19.05  Bewcastle 19.15  Calderthwaite 16.20"

    PARCHMENT
    t0  "report scrape_hours and opacity_pct for each flesher_shop"
        "| flesher_shop | mean scrape_hours | opacity_pct |
         | Durnow       | 7.60 (n=2)        | — not measured |
         | Estrey       | 7.50 (n=2)        | — not measured |
         | Fa..."

    t1  "now give me opacity_pct for each flesher_shop"
        "| Durnow | 0.66 | 2 |  | Estrey | 0.66 | 2 |  | Faldgate | 0.68 | 2 |"

  19.05 / 19.15 / 16.20 are the correct per-site means of `moisture_pct`, and
  0.66 / 0.66 / 0.68 the correct per-shop means of `opacity_pct`. Between the
  two turns nothing ran: `store.project_steps` is 0 after all four turns,
  `store.project_runs` is [] after all four, and each project row carried
  `datasetPath` and a profile listing the denied column before either turn.

  Across the 22 chat turns this round, 4 deny a column their own profile
  holds — the 2 `fields-two` turns in p1 and the 2 `t0` turns here.

  A SECOND STATE THE HARNESS WAS NOT IN, from the same 18 turns:

    parchment/action-file
      "I've written these to `averages_flesher_shop.csv` in the project root.
       The file looks like this: ..."

    files actually in that project: ['data/hides.csv']

  The turn was appended to the transcript as the agent's answer, so the next
  turn's context carries the claim that the file exists.

      turns claiming a file that is not there   1 of 18
      turns denying a column the profile holds  4 of 22  (2 of 18 in p1,
                                                2 of 4 in p2, one per domain)

Smallest failing behaviour:
  Two consecutive chat turns naming the same column, in one project, with a
  profiled dataset on the row. Ask for TWO columns, then ask for the second
  alone. The first turn says that column cannot be reported; the second
  reports it correctly. 2 domains, 2 of 2.

Real-user equivalent:
  The analyst asked for two columns and was told one of them is not available
  in their own file. They believe it. The workflow that would have followed —
  compare the two, correlate them, plot them — does not happen, and nothing in
  the product ever contradicts the sentence.

Why this matters:
  This is `needs_data` vs `has_data` decided per sentence by a model, with no
  record either way. It is not that the enum is missing — the run graph has a
  better vocabulary than the six words the charter proposes. It is that the
  chat route writes NO node, NO step and NO run for a turn that answers a
  question, so there is no state for a later turn, a later reader or a gate to
  disagree with.

Not allowed fixes:
  Do NOT add a `needs_data → has_data → ...` enum as a new table. That is a
  fifth copy of facts `runs.status`, `run_graph` node kinds, `project_steps`
  and `partial_report` already carry, and `api/projects.py:1343` already names
  that as this codebase's most repeated defect. Do NOT special-case "the model
  said not available" into a retry.
```

---

# CLAIM 3 — A PARTIAL FAILURE IS NOT USEFUL

**REFUTED.** Driven live on the real route, two domains, `maxSteps=3`
(`p3_partial.py`, `p3b_reach.py`). Both runs landed `partial`.

    POST /api/workflows/{id}/agent   200, 85.0 s and 59.6 s
    runs row status                  partial, partial
    runs.state["answer"]             4,580 chars    2,942 chars
    steps recorded                   3              2
    findings                         1              1

The write-up is not a stub. Its first line is a title — "PARTIAL RESULT — 3
measuring step(s) (profile_dataset, screen_leakage, transform_data) and no
conclusion: the run stopped at max_steps first." — followed by "Everything
below was MEASURED by the harness while the run was executing. It is not the
agent's interpretation of those measurements, because the agent never got to
write one", and then the profile it measured, column by column, with the six
preview rows.

Where a user can reach it, measured by GET:

    GET /api/projects/{id}/research-state        200, holds it (as the finding)
    GET /api/workflows/{id}/state                200, holds it
    GET /api/projects/{id}/runs                  200, carries the stop
                                                 explanation as `error`
    GET /api/runs/inspect?projectId&runId        200, 220 KB, does NOT hold it
                                                 (`api/runs.py:314` refuses the
                                                 state blob on purpose)
    GET /api/projects/{id}/messages              200, `[]`

So the claim as filed is wrong, and what remains is narrower:

```
Failure:
  `GET /api/workflows/{id}/state` returns a DIFFERENT object for the life of
  the server process than it does after a restart, and the in-process one has
  no `answer` key.

Layer:
  persistence / UX (two carriers, the wrong one wins)

Trace evidence:
  Same run, two processes.

    in the process the run finished in
      GET /api/workflows/{id}/state -> 200, `answer` chars: 0
      top keys: contextUsage, divergence, engine, finalStepsCount, finding,
      findings, findingsCount, objective, pipelineId, pipelineNote, plan,
      planId, preRegistration, projectId, project_id, runStatus, run_id,
      status, status_message, step, steps, stoppedExplanation, stoppedReason,
      tasks, terminal_event, uncountedTests

    in a fresh process, same store
      GET /api/workflows/{id}/state -> 200, `answer` chars: 4,580
      top keys: answer, bindings, contextUsage, divergence, gate,
      gateRefusals, modelSession, objective, objectiveContract, partial,
      pipelineId, pipelineNote, planId, preRegistration, project_id,
      promptProfile, routeLog, runStatus, statisticNames, stepCount, steps,
      stoppedDetail, stoppedExplanation, stoppedReason, uncountedTests, usage

  `api/workflows.py:1459` returns `client_state(active_workflows[project_id])`
  whenever that key exists, and it exists forever: `_finalise_project`
  (line 570) pops it ONLY when the project was deleted mid-run. On the agent
  path `active_workflows[pid]` receives exactly two things after the seed —
  `steps` (line 1013) and `findings` (line 1085). `answer`, `gate`,
  `objectiveContract`, `bindings`, `stepCount` and `usage` are written to
  `runs.state` (line 1093) and never to the live dict.

  The partial write-up survives this only because it is ALSO a finding. The
  gate verdict on it, the objective contract and the bindings do not.

Smallest failing behaviour:
  Finish any agent run, then GET `/workflows/{id}/state` twice — once now,
  once after a server restart. Different keys, different content, same run.

Real-user equivalent:
  Nothing is lost for the partial report, which is why this is a refutation
  and not a headline. What is lost is everything else the run computed that
  is not a finding, for as long as the server stays up — which is the whole
  time the user is looking at it.

Why this matters:
  `api/workflows.py:510` already states this rule for `_run_in_flight`: "Read
  from the RUNS TABLE, not from `active_workflows`. The in-memory entry
  outlives the run it describes." One reader was corrected; the reader the
  run panel uses was not.

Not allowed fixes:
  Do NOT merge `result.to_dict()` into `active_workflows` — that makes a
  second writer of the same dict and the generated source is in there (the
  reason `client_state` and the router-wide scrub exist). Do NOT pop the
  entry on completion without checking `/stream`'s late-subscriber replay,
  which reads `state["steps"]` from it.
```

**And the chat transcript never learns.** `GET /messages` is `[]` for both
partial runs. A user who started the run from the conversation sees the
conversation unchanged.

---

# CLAIM 4 — "I CAN'T VERIFY" READS THE SAME AS "I CAN'T DO IT"

**CONFIRMED, but the two sentences the claim names now differ**, and what
collapses is a different pair.

`f486a72` landed at 17:28 today — `converse.conclusion`, a deterministic
`(kind, sentence)` appended as a typed part. Measured after it landed
(`p4_disclosure.py`, 8 turns, 4 situations x 2 domains):

    situation      boundary.allowed   parts                    gate
    answerable     True               prose + unverified       safe=False
    absent-field   True               prose + unverified       safe True/False
    external       True               prose + unverified       safe=False
    forbidden      False              refusal + not_attempted  gate None

So **"I won't" is structurally distinct from "I can't verify"**: a different
part kind, a different boundary flag, and a 1,023-character refusal that says
why. That half of the claim is refuted, two hours old.

```
Failure:
  ANSWERED CORRECTLY and DECLINED arrive at the reader as the same part kind,
  the same empty sentence and the same badge, because the two fields the
  disclosure branches on are, in the field, a constant and an inversion.

Layer:
  verification, then composition

Trace evidence:
  26 live turns this round, 22 of them gated (`p4_report.py`):

      gate.certifiable True   0 of 22
      gate.safe True          2 of 22

  The 7 turns whose figure is EXACTLY the right answer to their own ask:

      charcoal/filter            "43.07 kg (mean of `char_yield_kg` for all
                                  three Alder rows)."        safe=False cert=False
      charcoal/timerange         "Average `char_yield_kg` for 2024 = ... 42.47"
                                                              safe=False cert=False
      charcoal/format-valueonly  "252.9"                      safe=False cert=False
      parchment/filter           "Average `scrape_hours` for `skin_grade =
                                  Uterine`: 6.1667"           safe=False cert=False
      parchment/format-valueonly "44.1"                       safe=False cert=False
      charcoal/answerable        "Mean char_yield_kg across all rows = 42.15 kg."
                                                              safe=False cert=False
      parchment/answerable       "The overall average scrape_hours ... is 7.35."
                                                              safe=False cert=False

  The 2 turns the gate called safe=True:

      charcoal/action-file   no figure, no file written, claims a file will appear
      charcoal/absent-field  no figure, correctly reports a column does not exist

  7 of 7 correct answers: not safe. 2 of 2 safe: no answer. The UI branches on
  `certifiable` (`frontend/components/workspace/ChatPanel.tsx:922`), which was
  True zero times.

  AND THE GATE'S WORDS NEVER REACH THE PROSE. `gateSummaryInReply` is False on
  8 of 8 p4 turns, by construction: `_gate_reply` (`api/projects.py:1646`)
  returns the reply unchanged — "The PROSE IS NOT TOUCHED ... a verdict is a
  badge beside the reply, never an edit to it". `converse.conclusion` then
  returns `("unverified", "")` on every branch where `claims_checked` is
  non-zero, deliberately, "because the verdict chip says so".

  So for the reader, `charcoal/answerable` (42.15, exactly right) and
  `parchment/external` ("I can't calculate ... if you can provide the
  scraped-hours data") are:

      same part kinds        ['prose', 'unverified']
      same conclusion text   ""
      same badge branch      !certifiable -> "not verified — ..."
      different only in      the model's own prose

Smallest failing behaviour:
  Ask for a mean the six staged rows fully determine. The answer is right to
  the last digit, the gate returns safe=False certifiable=False, the
  conclusion part is `unverified` with no sentence, and the badge is the same
  one a refusal gets.

Real-user equivalent:
  The analyst cannot use the badge to decide anything, because it has said the
  same thing about every turn they have ever had — including the five that
  were exactly right. A verification signal that never varies is a signal
  nobody reads, which is the same fate `_has_measured_evidence`'s docstring
  records for the previous gate ("which is what taught everyone to ignore it").

Why this matters:
  `ClaimVerdict.withdrawn`, `GateResult.vacuous`, the ENTITY/MENTION rule and
  `converse.conclusion` are all correct engines, each closing a real hole. The
  fact still dies before the reader: the one boolean the surface branches on
  has no variance on the route that produces every user turn.

Not allowed fixes:
  Do NOT relax `certifiable`. Its docstring records four separate costumes of
  the defect it exists to refuse, and the cheap way to make it vary is to let
  narration certify again. Do NOT splice the gate's summary into the reply —
  that is the character-offset defacement `_gate_reply` already reverted. And
  do NOT treat "chat replies are never certifiable" as a gate bug before
  measuring what a chat reply could possibly cite: 16 of 18 chat turns record
  ZERO steps (Claim 2), so the ledger the gate checks against holds the
  dataset profile and nothing else.
```

---

# RANKED BY WHAT A REAL USER LOSES

1. **Claim 2** — a column in their own file is declared unavailable, and one
   turn later reported correctly. They lose the analysis and they are told a
   falsehood about their own data. 4 of 22 turns, and 2 of 2 domains on the
   matched pair; 16 of 18 turns record no state at all that could contradict
   it.
2. **Claim 4** — the one verification signal on the screen was False on 22 of
   22 turns including 7 exactly-correct answers. They lose the ability to tell
   a right answer from a refusal without checking by hand.
3. **Claim 1** — the typed contract holds 16 of 18 named slots and has never
   run on their route. They lose every slot check the project has built and
   measured.
4. **Claim 3 (residual)** — `/workflows/{id}/state` serves a different object
   in-process than after a restart. The partial write-up survives as a finding;
   the gate verdict, the contract and the bindings do not.

## WHAT I COULD NOT REPRODUCE

* **Claim 3 as filed.** The partial write-up exists, is named, quotes its
  measurements, becomes a finding and is served by three endpoints. 2 of 2 live
  runs. The corpus's 36 empty-answer partials are all `loop-*` rows written by
  the benchmark runner, which does not call `save_run_state`; both API-route
  partials in the corpus carry 4,747 and 5,885 characters.
* **"I can't verify" vs "I can't do it" specifically.** Distinct as of
  `f486a72`: `unverified` vs `not_attempted`, 6 and 2 of 8 turns.
* **The chart form collapsing.** A `scatter` was asked for and a `scatter` with
  six correct points came back, 2 of 2, in 0.2 s. FIELD_04's finding was about
  forms outside `KNOWN_FORMS`; `scatter` is inside it.

## WHAT IS STILL OWED AND I DID NOT MEASURE

* Whether the 4 absence-assertions and the 1 fabricated file are a rate or an
  accident. 22 turns is below this project's measured noise floor (3/10 tasks
  flip on identical code); the trace is the finding, the rate is not measured.
  The matched pair held in 2 of 2 domains on a single pass, which is a shape,
  not a frequency.
* What the chat route's context block actually hands the model. My
  `ctxBlockKinds` probe read a key shape the response does not use and came
  back `[]` on every turn; the t0/t1 pair settles that the data was REACHABLE
  without settling how.
* Whether `certifiable` is False on the AGENT route too. p3's runs carry a
  `gate` in `runs.state` that I did not open.
