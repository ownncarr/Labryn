# FIELD_01 — AGENT 1, FIELD SCIENTIST (2026-09-24)

Evidence only. No fixes proposed, nothing patched, `app/` and `tests/` untouched.

## PROVENANCE OF EVERY NUMBER BELOW

- Tree: `C:\Users\Admin\Desktop\Onkar\Labryn\backend`, HEAD **`e2b5b13`** on `main`,
  working tree unmodified except the new fixtures and artifacts named below.
- Model: **real**, verified before reading `describe_active_model()` —
  `llm.invoke("Reply with exactly the word: PONG")` returned `'PONG'` in **2.79 s**;
  `describe_active_model()` then read
  `{'provider': 'openrouter', 'model': 'openai/gpt-oss-20b', 'is_mock': False, 'reason': 'ok',
  'max_input_tokens': 131072, 'capability_provenance': 'observed'}`.
  Every run below is that model. No mock ran.
- Store: `C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db`.

      table          before   after
      runs              107      121
      run_nodes        1962     2702
      run_edges        2739     3924
      projects           92      101
      steps              80      147
      mem                80      144
      socratic           10       14
      findings            4        4
      gate_results        4        4
      hypotheses          0        0
      messages            0        0
      plans               3        3

  Both readings taken with `sqlite3.connect(f"file:{store.db_path()}?mode=ro", uri=True)`.
  +14 `runs` is exactly the 14 run-units below. `gate_results` is unchanged because
  `store.save_gate_result` has exactly one caller — `api/projects.py:3008`, the chat route —
  and none of these runs went through it; a run's answer gate lives in the artifact and the
  run graph only. Stated as an observation about where the record lives, not as a defect:
  I did not measure whether anything needs it there.
- Artifacts written (9 files, all new, nothing overwritten):
  `field01_f01-{curl-r1,curl-r2,curl-r3,curl-solo,kayak-r1,dove-r1}_turns.json` — 5 two-turn
  sessions plus one single-turn control, 11 run-units — and
  `dabstep_{5,70,1871}_run.json`, preserved as
  `field01_dabstep_{5,70,1871}_rep1.json`. 14 run-units in total.
  Fixtures: `scripts/benchmarks/fixtures-field01/{curling,kayak,dovecote}/`.
- **`app/` and `tests/` are untouched**: `git status --porcelain -- backend/app backend/tests`
  is empty. Nothing was patched toward an expected answer; no run was given a gold.

## HOW THE WORK WAS CHOSEN

**Real-user half (the weighted half).** Three invented workspaces in domains grepped
against `ledgers/*.md` first and found absent: **curling** (0 hits), **kayak** (0),
**dovecote** (0). Rejected after the grep because they were already spent: campanology/peal
(8/10 hits), falconry (7), creamery (8), luthier (7), tannery (9). Each fixture carries a
ground truth I computed myself in `mkcurl.py` / `mkfix2.py` and never passed to any run.

**Benchmark half.** DABstep dev has 10 tasks. Picked with a stated seed and no look-ahead:

    random.Random(20260924).sample([task ids in dev.jsonl file order], 3) -> ['5', '1871', '70']

which is 2 `easy` and 1 `hard`. `5` and `70` have never been run in this tree (no prior
artifact); `1871` is the task `_PAGES_BEFORE_A_SCRIPT`'s own comment says it was measured on.

**BLADE was not run, and the reason is a finding in itself.** `_blade/` in this tree holds
`fertility_data.csv`, `fertility_info.json` and a venv — one dataset, and it is the one
dataset already on Gate 1's banned-token list. BUILDER-K1 recorded the same absence
("the corpus is not in this tree"); I re-derived it rather than inherit it. Running the one
surviving dataset would have re-spent the most contaminated vocabulary in the project for no
new signal, so the effort went to the real-user half instead.

---

# THE FAILURES, RANKED BY HOW MUCH A REAL USER WOULD CARE

---

## F1 — A FOLLOW-UP LOSES THE OPERATION ENTIRELY, AND THE HARNESS ANSWERS A QUESTION NOBODY ASKED

**Failure:** Turn 2 of a two-turn analyst session is parsed as if turn 1 never happened. The
follow-up's *own* words survive; everything the follow-up relies on the prior turn for is
dropped, and the harness fills the hole with an invented target column — then certifies the
answer.

**Layer:** objective understanding (primary) · capability routing (secondary)

**Trace evidence.**

Workspace `f01-curl-r*`, one 9,501-byte CSV (`draw_sheet.csv`, 215 rows, columns
`draw_date, sheet, league, ends_played, stones_delivered, sheet_fee_gbp, pebble_temp_c`).

    turn 1  "Using draw_sheet.csv, total the ends_played for each sheet in January 2026.
             Ignore any draw with fewer than 6 ends played."
    turn 2  "Now do the same for February."

Turn 1's filed contract (`field01_f01-curl-r1_turns.json`, `turns[0].objective.contract`):

    "subjects": ["ends_played", "sheet"], "aggregation": "sum", "measure": "sum",
    "grouping": ["sheet"],
    "constraints": [{"field": "ends_played", "op": "ge", "value": "6", "kind": "filter"},
                    {"field": "date", "op": "between",
                     "value": "2026-01-01 to 2026-01-31", "kind": "timeframe"}]

Turn 2's filed contract, same project, same process, three replicates:

    r1  "subjects": ["February"],  "aggregation": "none", "measure": "none", "grouping": [],
        "constraints": [{"field":"draw_date","op":"contains","value":"February","kind":"filter"}],
        "notes": ["not found among the known fields, kept anyway: 'February'"]
    r2  "subjects": ["sheet_fee_gbp"], "aggregation": "none", "measure": "none", "grouping": [],
        "constraints": [{"field":"draw_date","op":"eq","value":"February","kind":"timeframe"}]
    r3  "subjects": ["draw_date","sheet","league","ends_played","stones_delivered",
                     "sheet_fee_gbp","pebble_temp_c"],
        "aggregation": "none", "measure": "none", "grouping": [],
        "constraints": [{"field":"draw_date","op":"between",
                         "value":"2023-02-01 to 2023-02-28","kind":"timeframe"}]

Three different wrong contracts. **None of the three carries `sum`, `grouping:["sheet"]`, or
the `ends_played >= 6` filter.** r3 additionally invents the year **2023** for a 2026 dataset.

What the runs then did and said:

    r1 turn 2, 12 steps:  transform_data -> profile_dataset -> screen_leakage(target=pebble_temp_c)
                          -> rank_signals(target=pebble_temp_c) -> record_hypothesis -> test_hypothesis
        answer: "In February, the strongest univariate association with pebble_temp_c was
                 between the categorical variable *sheet* and the target, with a spread of
                 0.7978 °C ... p = 0.134, n = 62."
        stopped=finished

    r2 turn 2, 5 steps:   transform_data -> transform_data -> profile_dataset
                          -> screen_leakage(target=pebble_temp_c) -> rank_signals(target=pebble_temp_c)
        answer: "The February dataset does not contain a churn indicator; the only target
                 column present is pebble_temp_c ... Without a churn variable, the
                 pre-registered hypotheses about features A, B, and C cannot be evaluated,
                 and no association with churn can be reported."
        stopped=unanswerable

    r3 turn 2, 6 steps:   transform_data -> profile_dataset -> screen_leakage(target=pebble_temp_c)
                          -> rank_signals(target=pebble_temp_c) -> record_hypothesis -> test_hypothesis
        answer: "For February, the pre-registered hypothesis that higher monthly usage (sheet)
                 is positively associated with pebble_temp_c is refuted ... No evidence supports
                 a negative association with support tickets because that variable is not
                 present in the February aggregates."
        stopped=finished

`churn`, `features A, B, and C` and `support tickets` appear **nowhere** in either turn, in
the CSV's seven columns, or anywhere in the workspace. Two of three replicates named a
variable from a domain that does not exist here.

And the contract checker signs it off. `turns[1].objective`:

    r1  violations: []   checks: subject:February satisfied, filter:draw_date satisfied,
                                aggregation unchecked, measure unchecked
    r3  violations: []   checks: every one of the 7 subjects "satisfied",
                                aggregation unchecked, measure unchecked

and the answer gate on r3 turn 2:

    {"safe": true, "certifiable": true, "vacuous": false, "confidence": 1.0,
     "summary": "All 8 checkable claim(s) traced to recorded evidence."}

**A grounded, certified, confidence-1.0 answer to a question the user did not ask.**

**Smallest failing behavior.** `agent_loop.py:5452` is the only production call of
`objective.parse`:

    self._objective_contract = _objective.parse(
        objective, known_fields=self._profiled_columns())

`objective.parse`'s signature is `parse(question, *, known_fields=(), context="")` and it
renders `context` to the model as `"CONTEXT THE REQUEST ASSUMES:\n..."` (`objective.py:1699`).
**`context=` has zero production callers** — grepped across `app/`: one call site, and it does
not pass it. Executed directly, six calls, same fields, same process:

    parse("Now do the same for February.", known_fields=<the 7 columns>)                      x3
      -> subjects=[] agg=none measure=none grouping=[] ; no ends_played filter   (3 of 3)
    parse(same, known_fields=same,
          context="The previous request in this conversation was: <turn 1 verbatim>")         x3
      -> subjects=['ends_played'(,'sheet')] agg=sum measure=sum grouping=['sheet']
         constraints include {"field":"ends_played","op":"ge","value":"6","kind":"filter"}
         and a 2026-02 timeframe                                                  (3 of 3)

One sentence of prior turn recovers every slot, 3/3. The engine can do it; nothing hands it
the sentence.

**Control, so the claim is not "the model is bad at vague text".** `f01-curl-solo`: the same
follow-up run as turn 1 of a **fresh** project with the same CSV and no history at all.
Contract: `"subjects": ["February"], "aggregation":"none", "grouping": [], "constraints": []`
— substantively identical to the in-project contract. **Having turn 1 in the same project
buys nothing at this layer.** (It does change behaviour downstream: the solo run stopped in
1 step, the in-project runs went target-hunting, because turn 1's leftover files
`sheet_totals.csv` / `research_direction.labrynn` are on disk and steer the *routing* while
contributing nothing to the *question*.)

**Second domain, no vocabulary in common, different loss mode, same root.**
`f01-kayak-r1`, `hire_log.csv`, columns `hire_id, hull_type, launch_point, duration_min,
paddlers, hire_fee`.

    turn 1  "In hire_log.csv, which hull_type has the highest mean duration_min?"
            -> 3 steps, answer "tandem"   (ground truth: tandem, 99.117 min)   CORRECT
    turn 2  "Actually I meant the lowest, and only for the tandem boats -
             break it down by launch_point."

Turn 2's contract:

    "subjects": ["hire_fee"], "aggregation": "min", "select": "min",
    "constraints": [{"field":"hull_type","op":"eq","value":"tandem","kind":"filter"}],
    "grouping": ["launch_point"]

The tandem filter and the launch_point grouping survive — **they are in turn 2's own text.**
The measured quantity, `duration_min`, was named only in turn 1, and it is replaced by
`hire_fee`, a column mentioned in neither turn. The executed step then drops the tandem
constraint too:

    step 2  transform_data {"path":"hire_log.csv",
              "ops":[{"op":"aggregate","by":["launch_point"],
                      "agg":[{"column":"hire_fee","value":"min"}]}], ...}
            observation: result[3]{launch_point,hire_fee}: Boathouse,9.37 | North Steps,10.53
                         | Slipway,9.37      rowsIn: 240      <- all 240 rows, not the 63 tandem ones

Ground truth for what was actually asked: tandem-only mean `duration_min` by launch_point =
`{Boathouse 99.923, North Steps 100.0, Slipway 96.6}`, lowest **Slipway**. Nothing in the run
computes it.

**Third domain, partial loss rather than total, and it locates the boundary.**
`f01-dove-r1` turn 2, *"Take the number you just gave me for that loft and tell me how it
changes if I only count tosses of 180 km or more."*

    "subjects": ["loft"], "aggregation": "difference", "measure": "count",
    "constraints": [{"field":"toss_km","op":"ge","value":"180","kind":"filter"}],
    "grouping": []

`difference` and the 180 km filter are recovered — both are stated in turn 2's own words.
`return_min`, the measured quantity, is named only in turn 1 and is **absent**; `measure`
comes back `count`. The rule this makes visible across all three domains: **a follow-up keeps
exactly what it restates and loses exactly what it refers back to**, which is the definition
of a follow-up.

**Reproducibility.** The curling shape: **3 of 3** lost every carried slot and substituted an
invented target (`pebble_temp_c` in 3/3 of the routing; the *contract* subject differed every
time — `February` / `sheet_fee_gbp` / all-7-columns, so the spread is in *which* wrong answer,
not in whether it is wrong). The kayak shape: 1 of 1. The engine-level probe: 3/3 vs 3/3.
Turn-2 step counts 12 / 5 / 6 on identical input — the largest is 2.4x the smallest, so the
route spread LOOP.md records is fully present here; the failure is not.

**Real-user equivalent.** Every analyst session after the first question. "Same again for
Q2." "Now excluding the trial accounts." "Do that per region instead." This is the second
sentence of every real conversation, and on this harness the second sentence starts a
different investigation.

**Why this matters.** The user named follow-up continuity as the weakest layer and asked
whether the shape recurs outside charts. It does, and it is worse there. The chart path at
least stitches context: `api/projects.py:2474` passes
`context_text=_visual_context(message, transcript)` — the last four user messages — into
`_direct_chart_step`. That stitching exists on exactly one branch of one route. The **run**
path has no equivalent, and a run is where the analytical work happens. The consequence is
not a worse answer; it is a confidently grounded, gate-certified answer to a different
question, which a user cannot detect by reading it.

**Not allowed fixes.** Must not hardcode: `draw_sheet.csv`, `hire_log.csv`, `ends_played`,
`sheet`, `pebble_temp_c`, `duration_min`, `hull_type`, `hire_fee`, `launch_point`, curling,
kayak, the strings `"Now do the same for"`, `"Actually I meant"`, `"do the same"`, month
names, or any list of "follow-up phrases". Must not special-case a contract whose `subjects`
are empty, nor treat `aggregation == "none"` as a trigger — r3's contract had seven subjects
and was equally wrong. Must not resolve continuity by pattern-matching the previous
objective's *text* into the new one. Must not be a prompt sentence telling the model to
remember the last turn: `harness beats advice` is measured in this repo seven times over.
Whatever lands must be provable in two domains sharing no vocabulary, and must still refuse
to carry a constraint the user explicitly revoked.

---

## F2 — THE HARNESS COMPUTES THE ANSWER, FILES IT AS GROUNDED EVIDENCE, AND TELLS THE USER IT COULD NOT — AND THE GATE CERTIFIES THAT AT CONFIDENCE 1.0

**Failure:** A filtered group-by-sum over 215 rows. The correct table is produced and recorded
as a harness measurement. The answer is an abandonment. The gate rates the abandonment
`certifiable: true, confidence: 1.0`.

**Layer:** verification (primary) · composition (secondary)

**Trace evidence.** `field01_f01-curl-r1_turns.json`, `turns[0]`, 4 steps of an allowed 12.

    step 2  run_python  -> "Wrote 4 rows to sheet_totals.csv"
    step 3  inspect_rows {"path": "sheet_totals.csv", "sort_by": "sheet"}
            observation:
                status: ok
                totalRows: 4
                columns[2]: sheet,ends_played
                rows[4]{sheet,ends_played}:
                  D,112
                  C,92
                  B,106
                  A,116
                rowsReturned: 4

My independently computed ground truth: `January ends>=6 per sheet: {A: 116, B: 106, C: 92,
D: 112}`. **Exact, complete, in a harness-grounded `inspect_rows` observation the model read.**

    answer:  "I could not determine the totals from the available data."
    stopped: unanswerable        status: complete
    gate:    {"safe": true, "certifiable": true, "vacuous": false, "confidence": 1.0,
              "summary": "All 1 checkable claim(s) traced to recorded evidence.",
              "claims_checked": 1, "blocking_count": 0,
              "verdicts": [{"kind": "causal", "text": "determine", "span": [12, 21],
                            "verdict": "grounded",
                            "reason": "causal wording is negated by 'not', so it asserts
                                       no causal finding",
                            "supporting_ref": null}]}
    health:  {"run_health": false, "answer_certified": false, "stopped_reason": "unanswerable"}

The one claim the gate checked is the **verb of the refusal**.

Replicate 2, same task, `field01_f01-curl-r2_turns.json` `turns[0]`, 7 steps:

    step 4  transform_data (filter Jan 2026 + ends_played >= 6, aggregate by sheet)
            observation:
              TOTAL vs RATE — these disagree, so the question decides the answer:
                Ranking by 'ends_played' puts 'A' first (116 over 15 rows). ...
              result[4]{sheet,ends_played}:  A,116  B,106  C,92  D,112
    steps 5-8  re-derive the same table three more times; step 8 is byte-identical to step 4
               ("transform_data was already called with these arguments at step 2 ...")
    stopped: model_unavailable_partial (195 s wall-clock on the model decision), 471.2 s
    answer:  PARTIAL RESULT — ... and no conclusion
    gate:    {"safe": false, "certifiable": false, "confidence": 0.0,
              "claims_checked": 135, "blocking_count": 8}

Replicate 3: `model_unavailable_partial` at step 2, 237.0 s. No table computed.

**Third domain, no vocabulary in common, same shape.** `f01-dove-r1` (`toss_returns.csv`,
columns `ring_no, loft, toss_km, return_min, crop_weight_g`).

    turn 1  "In toss_returns.csv, which loft has the lowest mean return_min?"
            3 steps, stopped=finished
            answer: "Gatehouse has the lowest mean return_min, with a mean of 299.30."
            ground truth: Gatehouse 299.298   CORRECT
    turn 2  "Take the number you just gave me for that loft and tell me how it changes if I
             only count tosses of 180 km or more."
            step 1  transform_data -> result[3]{loft,return_min}: Gatehouse,299.2978723404 ...
            step 2  transform_data (filter toss_km >= 180, aggregate by loft)
                    -> result[3]{loft,return_min}: Gatehouse,306 | Millpond,322.3636363636
                                                 | Oakfield,321.8461538462
            steps 4-7 fail and are refused; stopped=futile_loop_partial at step 8 of 12
            answer: "PARTIAL RESULT — 2 measuring step(s) (transform_data) and no conclusion"

Both halves of the requested comparison — `299.30` and `306` — are in grounded
`transform_data` observations of the same run. The change is `+6.70`. The filed report quotes
**only the unfiltered table**, so the user is not even shown the filtered figure the harness
measured. Gate: `safe=false, certifiable=false, confidence 0.0, claims_checked 35,
blocking_count 1` — see F3.

**Smallest failing behavior.** Deterministic, no model, `extract_claims` alone:

    extract_claims("I could not determine the totals from the available data.")
      -> [('causal', 'determine')]           -> claims_checked=1, vacuous=False,
                                                certifiable=True, confidence=1.0
    extract_claims("I could not work out the totals from the available data.")   -> []
    extract_claims("The totals could not be established.")                       -> []
    extract_claims("Unable to compute the requested figures.")                   -> []
    extract_claims("D")                                                          -> []

So an abandonment is either (a) judged on the negation of one causal verb and **certified at
1.0**, or (b) produces no claims at all and lands in the known `vacuous` hole. Which branch a
give-up takes is decided by whether the sentence happens to contain a word in the causal-verb
lexicon. This is not the known "bare categorical answer produces zero claims" item — that item
is branch (b); branch (a) is a *positive* certification of a non-answer.

**Reproducibility.** Turn 1 of this task answered correctly **0 of 3** times. The correct
table was computed and recorded in **2 of 3**. The certification-of-abandonment appeared 1 of
3 (the other two never reached a model-written answer). The `extract_claims` behaviour is
deterministic and 5/5.

**Real-user equivalent.** "Total the hours by project for last month, ignoring anything under
half a day." The product tells them it cannot, having already put the answer on screen one
step earlier — and its own quality badge says the reply is fully verified.

**Why this matters.** Every other disclosure-boundary case in `ROADMAP.md` is a nuance dying
before the reader (t3h's crude-vs-adjusted, t4h's two operands). This is the whole answer
dying, on the most ordinary question a data product receives, with the verifier reporting
success over it. It also makes `certifiable` actively misleading: `health.answer_certified`
was `false` and `gate.certifiable` was `true` in the same artifact.

**Not allowed fixes.** Must not hardcode `determine`, or any list of give-up phrasings
(`"could not"`, `"unable to"`, `"not present"`, `"I was not able"`), or the columns
`ends_played`/`sheet`, or `inspect_rows` as a privileged evidence source. Must not make
`certifiable` false whenever `stopped == "unanswerable"` — `field_t4h` is a *correct*
unanswerable and is certified rightly. Must not simply widen the claim lexicon so more
refusal verbs are caught; that moves every abandonment from branch (a) to branch (a) with a
longer list, and the repo has deleted two lexicons already (`choices` at 0.4%, `regimes` at
54/54 empty).

---

## F3 — THE GATE ADJUDICATES THE HARNESS'S OWN DETERMINISTIC PARTIAL REPORT AS IF THE MODEL WROTE IT

**Failure:** When a run stops early, the harness emits a `PARTIAL RESULT` report it composed
itself from recorded measurements. That text is then passed through the answer gate, which
extracts dozens of "claims" from the measurement dump it quotes and reports the harness's own
report as unsafe.

**Layer:** verification

**Trace evidence.** `dabstep_5_run.json` (task 5, easy, `"Which issuing country has the
highest number of transactions?"`), run stopped at step 1 on the 195 s wall-clock:

    answer: "PARTIAL RESULT — 1 measuring step(s) (profile_dataset) and no conclusion:
             the run stopped at model_unavailable first.
             Everything below was MEASURED by the harness while the run was executing.
             It is not the agent's interpretation of those measurements, because the
             agent never got to write one. ..."

    gate: {"safe": false, "certifiable": false, "vacuous": false, "confidence": 0.0,
           "summary": "2 unsupported claim(s); 1 unverifiable claim(s)",
           "claims_checked": 49, "blocking_count": 2}

    the three non-grounded verdicts:
      absence  'conclusion'          unverifiable
        "'conclusion' is not among the 21 column(s) this run profiled (aci, acquirer_country,
         card_bin, card_number, card_scheme, day_of_year, device_type, email_address ...)"
      temporal '2023'                ungrounded
        "'2023' describes change over time, but the evidence covers no time point(s)"
      numeric  '0,1,2023,2023,2023'  ungrounded
        "0,1,2023,2023,2023 appears in no recorded observation for this run"

`'conclusion'` is the harness's own phrase *"and no conclusion"*, read as a column name.
`'0,1,2023,2023,2023'` is a row of `sampleValues` out of the profile table the report is
quoting — the gate is failing to ground a number against the very observation it was copied
from.

**Smallest failing behavior.** Every filed artifact whose answer begins `PARTIAL RESULT`:

    artifact                            stopped                    claims block safe
    dabstep_1679_run.json               budget_partial             101    2     False
    dabstep_1753_run.json               budget_partial              49    2     False
    dabstep_1871_run.json               budget_partial              49    2     False
    dabstep_19_run.json                 max_steps_partial           54    3     False
    dabstep_2697_run.json               model_unavailable_partial   52    2     False
    dabstep_5_run.json                  model_unavailable_partial   49    2     False
    dabstep_70_run.json                 budget_partial              95    2     False
    field_t1hb_run.json                 max_steps_partial           23    1     False
    field01_f01-curl-r2_turns.json  t1  model_unavailable_partial  135    8     False
    field01_f01-curl-r3_turns.json  t1  model_unavailable_partial  100    6     False
    field01_f01-dove-r1_turns.json  t2  futile_loop_partial         35    1     False
    field01_f01-kayak-r1_turns.json t2  model_unavailable_partial   29    0     True

    PARTIAL-REPORT run-units: 12; with blocking claims against harness-authored prose: 11

**11 of 12** — 4 of them runs I made today at `e2b5b13`, 8 pre-existing. Claim counts run
from 23 to 135, all of them extracted from text `partial_report.py` composed. The single
clean one (`f01-kayak-r1` turn 2, 29 claims, 0 blocking) is clean by luck of which numbers its
quoted observation happened to contain, not by any rule.

**Real-user equivalent.** A long job times out, the product shows what it managed to measure,
and stamps its own honest fallback with "8 unsupported claims — not safe". The one screen
designed to preserve trust after a failure is the one the verifier attacks.

**Why this matters.** `partial_report.py` exists precisely so a stopped run still hands back
something true. The gate's contract is "judge what the MODEL asserted"; here it judges what
the HARNESS asserted, and 100% of the time it finds fault. It also inflates every
`claims_checked` statistic in this project's own measurements — 49-135 claims per partial
report, none of them written by a model.

**Not allowed fixes.** Must not hardcode the string `"PARTIAL RESULT"`, `"no conclusion"`,
`"Everything below was MEASURED"`, or any banner text; must not suppress the gate on a
`*_partial` stop reason as a class (a partial report can still carry a model-written sentence
from a bounced finish); must not add `conclusion` to a stop-word list; must not special-case
`sampleValues` or comma-joined digit runs.

---

## F4 — THE `SELF_CAPPING_TOOLS` CUT ANNOUNCEMENT CANNOT FIRE AT ANY WINDOW THE DEFAULT MODEL HAS

**Failure:** 23 `_dispatch` return sites slice their observation to the fixed
`MAX_OBSERVATION_CHARS = 6_000`. The announcer compares length against the *window-derived*
cap. At the live default model those two numbers are 6,000 and 28,835, so a demonstrably
truncated observation is handed over silently.

**Layer:** verification (announcement) · UX

**Trace evidence.** Executed at HEAD, no model, `app/engines/agent_loop.py`:

    observation_cap(131072) = 28835     observation_cap(32768) = 7208     MAX_OBSERVATION_CHARS = 6000

    body = "x" * 6000   (exactly what a handler slice produces)
    tool           cap     len_in  len_out  announced
    run_python     28835    6000     6000    False
    run_python      7208    6000     6000    False
    run_python      6000    6000     6000    True
    inspect_rows   28835    6000     6000    False
    inspect_rows    7208    6000     6000    False
    inspect_rows    6000    6000     6000    True

The announcement fires only when `observation_cap(window) == 6000`, i.e. when the window is
**at or below ~27,270 tokens**:

    window   cap
     16384  6000   announce-possible
     27000  6000   announce-possible
     27300  6006
     32768  7208
    131072 28835    <- the live default, `openai/gpt-oss-20b`,
                       windowSource "observed row for openrouter/openai/gpt-oss-20b"

Five of the nine `_SELF_CAPPING_TOOLS` are among the 23 fixed-6,000 slice sites, confirmed by
walking each site back to its `if tool == "..."`:

    12981 run_python   13083 profile_dataset   13118 rank_signals
    13581 transform_data   14410 screen_leakage

**Smallest failing behavior.** `delivered(body="x"*6000, tool="run_python", cap=28835)`
returns its input unchanged. The guard at `agent_loop.py:480` is
`maybe_self_capped = bool(tool in _SELF_CAPPING_TOOLS and len(body) == limit)` where
`limit = max(cap or 0, MAX_OBSERVATION_CHARS)`; a slice to 6,000 can only equal `limit` when
`limit` is 6,000.

**Reproducibility.** Deterministic, 100%. Re-derived twice.

**Real-user equivalent.** A script prints 40 KB of diagnostics, the agent is shown the first
6 KB with nothing saying so, and its next three steps are spent reasoning about output it
never saw. This is the measured `manual.md` incident, still live for everything that is not
`read_file`.

**Why this matters.** The user asked me to probe this specific landing rather than trust it.
The answer is that it is reachable only on a model class this product does not currently run.
Note also that the observed `run_python` / `profile_dataset` observations in my own artifacts
are exactly `6000` characters (`dabstep_5` step 0: `obslen=6000`; `dabstep_1871` step 4:
`obslen=6000`), so the 6,000 slice is live, and 28,835 of headroom is bought and unused by
those tools.

**Not allowed fixes.** Must not hardcode a model id, `131072`, `28835`, `27270`, or
`gpt-oss`; must not lower `observation_cap` to 6,000 to make the equality hold (that reinstates
the four-reads-per-document cost the cap was raised to remove); must not add a second
truncation pass; must not special-case any of the nine tool names beyond the set that already
exists.

---

## F5 — `read_file` FETCHES 200 KB, DELIVERS 28.8 KB, AND THE PAGING GUARD COUNTS PAGES; BOTH BUDGET DEATHS CAME FROM THERE

**Failure:** A run pages a 23.5 MB CSV through `read_file`. Each call reads 200,000 bytes off
disk, hands the model ~28,600 of them, and advances the offset by ~28,600 — discarding 86% of
every fetch. The guard that stops this counts **pages**, and a page grew 4.8× when the cap
became window-derived, so three pages now admit 85,812 characters before it fires.

**Layer:** capability routing · tool args

**Trace evidence.** Task 1871 (`hard`, random pick), `max_steps=16`:

    step 0  list_files  {"pattern": "data/payments.csv"}                       obslen     265
    step 1  read_file   {"path": "data/payments.csv", "offset": 0}             obslen 200,045
    step 2  read_file   {"path": "data/payments.csv", "offset": 28601}         obslen 200,045
    step 4  profile_dataset {"path": "data/payments.csv"}                      obslen   6,000
    stopped: budget_partial
    detail:  "the token budget ran out at step 5: ~-35534 tokens left, below the ~28860
              a finish turn was measured to need"
    usage:   input_tokens 491,934  output_tokens 2,600  calls 20  cache_read 256
    the file: payments.csv, fileSize 23,581,339, rowCount 138,236

`_paging_instead_of_querying` never fired: `_PAGES_BEFORE_A_SCRIPT = 3` and only two pages
were taken. Eleven of sixteen steps were never reached.

Task 70 (`easy`, random pick, `"Is Martinis_Fine_Steakhouse in danger of getting a high-fraud
rate fine?"`, gold `Not Applicable`):

    step 4  read_file {"path": "data/fees.json", "offset": 0}       obslen 200,043
    step 5  read_file {"path": "data/fees.json", "offset": 28604}   obslen 200,043
    step 6  read_file {"path": "data/fees.json", "offset": 57208}   obslen 200,043
    step 7  read_file {"path": "data/fees.json", "offset": 85812}   -> PagingInsteadOfQuerying
    stopped: budget_partial  at step 8 of 16
    detail:  "the token budget ran out at step 8: ~-3455 tokens left, below the ~37681
              a finish turn was measured to need"
    usage:   input_tokens 458,227  calls 25

The guard fired correctly — on the **fourth** call, after 3 × 28,604 = 85,812 delivered
characters ≈ 21,500 tokens had already entered history and been re-sent on every turn. The
run died one step later.

`MAX_READ_BYTES = 200_000` in `workspace_tools.py`; `observation_cap(131072) = 28,835` in
`agent_loop.py`. The offsets in the artifact (`0 → 28604 → 57208 → 85812`) are the proof that
the delivered window, not the fetched block, is what advances.

**Smallest failing behavior.** Two `read_file` calls on a queryable multi-megabyte file are
below the 3-page threshold and are enough, on their own, to spend a run's token budget.
`_PAGES_BEFORE_A_SCRIPT`'s own comment records that it was measured on task 1871 — at the old
6,000-char page. Its unit is pages; the thing it is protecting is tokens.

**Reproducibility.** 2 of 2 budget deaths in my three random picks came from this path. The
third pick (task 5, easy) died `model_unavailable_partial` at step 1 instead. **0 of 3
randomly picked DABstep tasks produced an answer.**

**Real-user equivalent.** "Here is our 20 MB export, what's the total by region?" The agent
reads the first two 28 KB slices of a CSV, burns the budget carrying them, and returns a
partial report.

**Why this matters.** The known item is that `observation_cap` was misdescribed in tokens.
This is the consequence nobody has recorded: a constant expressed in pages, measured before
the cap moved, now admits 4.8× the bytes it was calibrated for, and it is the proximate cause
of both budget-exhausted runs in a random sample.

**Not allowed fixes.** Must not hardcode `payments.csv`, `fees.json`, DABstep, `.json`/`.csv`
special cases beyond the `_QUERYABLE_SUFFIXES` tuple that already exists, or any file-size
literal tied to this corpus. Must not simply lower `_PAGES_BEFORE_A_SCRIPT` to 1 — a genuine
two-chunk read of a long document is legitimate work and the guard's own docstring says so.
Must not make `read_file` refuse large files outright; a 22 KB document arriving whole in one
call is the measured *win* of the raised cap.

---

## F6 — `read_file`'s STEP-REF ROUTE IS UNUSED IN EVERY RECORD THAT EXISTS, AND IS ADVERTISED ONLY ON A DIFFERENT TOOL

**Failure:** `read_file` resolves a `step-8:inspect_rows` path against the persisted step
store (`agent_loop.py:12840-12856`), which lets a run recover an evicted observation for no
new tool cost. Nothing in the schema the model receives tells it that `read_file`'s `path`
accepts such a ref. The `step-{i}:{tool}` form is described in exactly one place: the
`cites` property of `finish_with_claims`.

**Layer:** capability routing (reachability)

**Trace evidence.** Corpus scan, read-only, `mode=ro`, nothing re-run:

    ARTIFACTS (33 *_run.json):   217 steps   45 read_file   step-ref paths: 0
    STORE run_nodes:            2001 rows    29 read_file   step-ref paths: 0
    STORE steps table:            95 rows                   step-ref paths: 0
    WORKSPACE evidence files:    270 files                  step-ref paths: 0

Plus my own 67 fresh steps at `e2b5b13`, across 14 run-units: 0.

The only place the form is described to the model (`agent_loop.py:2095`):

    "description": ("For finish_with_claims: one entry per figure in the answer, as
                    {slot, ref, value} ... For example
                    [{\"slot\":\"monthly_cost\",\"ref\":\"step-8:inspect_rows\",
                      \"value\":\"8666.42\"}]. `ref` is the step marker on the
                    observation, never a claim id.")

`capabilities.py:618`'s `read_file` entry is the pipeline-promotion refusal prose, not a
schema description, and says nothing about refs.

**Smallest failing behavior.** A model can only reach the route by writing a `cites`-shaped
string into a `path` field it has never been told accepts one. The corpus predates the
feature, so the honest reading is **not** "it is used 0% of the time" but "it has never once
been reached, including in 67 steps taken after it landed."

**Real-user equivalent.** A long session where an early measurement scrolls out of the
prompt. The cheap route back is present in the code and invisible from where the decision is
made, so the run re-reads the file, pays the step, and risks the cut.

**Why this matters.** LOOP.md: "a tool that works but cannot be found is a schema, affordance
or reachability bug." This is the fourth "promote before you add" case this round, and it is
the one the user explicitly asked me to check.

**Not allowed fixes.** Must not hardcode `inspect_rows`, `monthly_cost`, `8666.42`, or a
tool-name list; must not make `read_file` try a step-ref parse on every path that fails
(a path that merely looks like `step-3:foo` on disk must still resolve as a file); must not
add a whole new tool for something the dispatcher already does.

---

## F7 — A STEP CONSUMES AN INDEX AND A MODEL CALL AND LEAVES NO RECORD; 21% OF RUNS HAVE A HOLE

**Failure:** `result.steps.append(step)` at `agent_loop.py:6313` is reached only on turns that
get as far as building a `Step`. Turns that end earlier still consume `i`. The filed artifact
therefore has gaps in `index`, and nothing in the artifact says what happened in them.

**Layer:** persistence

**Trace evidence.** Over all 46 recorded run-units in `scripts/benchmarks/`:

    dabstep_1679_run.json             MISSING=[10]
    dabstep_1681_run.json             MISSING=[8, 12, 13]
    dabstep_1683_run.json             MISSING=[9]
    dabstep_1871_run.json             MISSING=[3]
    field_t1b_run.json                MISSING=[2]
    field_t1c_run.json                MISSING=[5]
    field_t1ha_run.json               MISSING=[8]
    field_t3h_run.json                MISSING=[5]
    field01_f01-curl-r2_turns.json    turn1 MISSING=[2, 6]
    field01_f01-dove-r1_turns.json    turn1 MISSING=[2]
    field01_f01-kayak-r1_turns.json   turn2 MISSING=[1]

    runs with steps: 46    runs with an index gap: 11  (23.9%)

`dabstep_1681` is missing three. Three of the eleven are runs I made today at `e2b5b13`, so
this is live, not archival. A reader cannot tell from the artifact whether the missing turn
was a bounced finish, a malformed action, a refusal, or a dropped model reply.

**Smallest failing behavior.** `Step.to_dict()` (`agent_loop.py:4104`) has keys
`index, thought, tool, args, observation, ok, durationSec, errorClass, groundingKind,
produced, provenance` — and no Step is built at all on the paths that `continue` before
line 6299. The index is the only witness that a turn existed.

**Real-user equivalent.** "Why did this take 14 steps?" — and three of them are unaccounted
for in the record the product hands you.

**Why this matters.** LOOP.md: "a run that succeeds but cannot be replayed is persistence
incomplete." One fifth of recorded runs cannot be replayed step-for-step from their own
artifact, and the gap is silent — `len(steps)` reads as the step count and is short.

**Not allowed fixes.** Must not renumber indices to close the gap (that destroys the only
evidence a turn happened); must not hardcode a reason; must not add a second step list.

---

## F8 — THE REFUSAL OPTIONS ARRIVE, THE LOOP DOES NOT TAKE ONE, AND THE RUN IS STOPPED FOR EXHAUSTION WHILE THREE ENUMERATED ROUTES ARE ON SCREEN

**Failure:** The new option enumeration works exactly as built. The run received three
harness-computed routes, took none of them, re-sent the refused tool, and was then stopped by
a *different* gate — one that counts futile refusals and does not consult the option set —
with 3 untried routes listed and 4 of 12 steps unspent. And none of the three routes was the
one that mattered: the answer was already on disk, written by this run, two steps earlier.

**Layer:** recovery (primary) · composition (secondary)

**Trace evidence.** `field01_f01-dove-r1_turns.json` turn 2, `max_steps=12`, 8 steps used.

    step 4  transform_data  -> terminal_permanent
              "UndefinedVariableError: name 'toss_km' is not defined"
    step 5  transform_data  -> retryable_modified
              "column(s) ['count'] are not in the frame; have ['ring_no','loft','toss_km',
               'return_min','crop_weight_g','__labrynn_all_rows']"
    step 6  transform_data  -> RefusedAsFutile
       observation, verbatim:
         "NOT RUN. transform_data has failed 2 DIFFERENT ways this run (retryable_modified,
          terminal_permanent; steps 4, 5) ... Either another tool has to answer this
          question, or the question needs restating. Say which.

          STILL OPEN -- 3 route(s) the harness enumerated from the capability registry, the
          input schemas and the workspace listing. None of this was proposed by a model:
            1. ANOTHER TOOL, named by this one's own registration: run_python -- needs code,
               which the failed call did not carry
            2. A DIFFERENT FILE: WHAT IS ACTUALLY THERE (the harness looked; this is a
               listing, not a guess): ...workspace\f01-dove-r1 holds 11 file(s):
               loft_means.csv, all_means.csv, dependency_graph.labrynn, evidence.labrynn,
               filtered_means.csv, findings.labrynn, knowledge_graph.labrynn, lo…
            3. ALREADY ON DISK, written by this run and not named by the failed call:
               loft_means_long.csv"
    step 7  transform_data  -> RefusedAsFutile      <- the next action after the option list
                                                        was the same refused tool again
    stopped: futile_loop_partial
    detail:  "transform_data was refused as futile 2 times after the harness had already
              shown why that route could not work. The run was stopped before spending the
              remaining steps on the same dead end."

**Three defects visible in that one observation.**

1. **Received, not used.** 1 of 1 opportunity: the step after a 3-route enumeration was the
   refused tool, with a new shape. Options were delivered as prose inside `recovery.note`,
   which is the channel this repo has measured as ineffective seven times over.
2. **The stop does not read the option set.** `agent_loop.py:6589` fires on
   `len(futile_same_tool) >= 2` alone. K1's designed gate is
   `exhausted = not untried and not unreadable`; `untried` here had **3 entries**. So the run
   was ended for exhaustion at the exact moment the harness was telling it it was not
   exhausted, with 4 steps left.
3. **The refusal quotes its own refusal.** Step 7's note opens
   `"What failed last time: NOT RUN. transform_data has failed 2 DIFFERENT ways this run ...
   What failed last time: InvalidArguments: column(s) ['count'] ..."` — step 6's whole note,
   nested inside step 7's. A third refusal nests a nested nest.

**And the option set names everything except the answer.** Step 2 of that same run:

    step 2  transform_data {"ops":[{"op":"filter","query":"toss_km >= 180"},
                                   {"op":"aggregate","by":["loft"],
                                    "agg":[{"column":"return_min","value":"mean"}]}],
                            "output_path":"filtered_means.csv"}
            observation: result[3]{loft,return_min}:
                           Gatehouse,306
                           Millpond,322.3636363636
                           Oakfield,321.8461538462

The question was *"Take the number you just gave me for that loft and tell me how it changes
if I only count tosses of 180 km or more."* Turn 1's answer was `Gatehouse ... 299.30`; the
filtered figure is `306`. Both numbers are in grounded observations of this project. The
option list's route 2 even names `filtered_means.csv` in a directory listing — as a file, not
as the measurement that ends the question.

**Smallest failing behavior.** Two refusals of one tool end the run irrespective of
`Exhaustion.untried`, and the enumerated routes are delivered only as text appended to the
refusal note. The structured set never lands anywhere a reader can see: `Recovery.to_dict()`
has an `options` key, `Step.to_dict()` (`agent_loop.py:4104`) has no field for it, and across
my 67 filed steps **0** carry a structured option record.

**Reproducibility.** 1 of 1 refusal moment at HEAD. Across all 14 of my run-units: 67 filed
steps, `RefusedAsFutile` 2 (both in this run), and this is the only run that reached the
branch at all. The 11 other `RefusedAsFutile` steps in the corpus (`dabstep_13`,
`dabstep_19`) predate the options work and carry no route list — in `dabstep_19` the model
re-sent `transform_data` through **four consecutive** refusals, which is the same
received-not-used shape without the options.

**Real-user equivalent.** The tool fails twice, the product prints three things to try, the
agent tries the failing tool again, the product gives up and says it exhausted its options —
having just printed three it had not tried, and holding the answer in a file it wrote itself.

**Why this matters.** The user asked whether the loop uses the alternatives or merely
receives them. On the only recorded opportunity: receives. The capability is correct and the
delivery channel is advice.

**Not allowed fixes.** Must not hardcode `transform_data`, `toss_km`, `filtered_means.csv`,
the `.dt`/`UndefinedVariableError` error strings, or a per-tool refusal budget. Must not
lower the circling threshold — K1 measured one step in 261 separating 2 from 3. Must not
enumerate options on every failure by default: that is a prompt cost on the 90% of steps that
succeed, and `longer prompts + no smarter harness = REJECT`. Must not make the futile stop
unreachable — the gate exists because a doomed retry is a loop, and `dabstep_19` is the case
that proves it.

---

# WHAT I TRIED THAT DID **NOT** BREAK

Reported because a failure I had to hunt for is not a failure.

- **Turn 1 of a clear, self-contained question routes correctly.** `f01-kayak-r1` turn 1:
  `profile_dataset → rank_signals → test_hypothesis`, answer `"tandem"`, which matches my
  ground truth (`tandem` 99.117 min). 3 steps, `stopped=finished`.
- **The contract extractor is accurate on a first turn.** `f01-curl-r1` turn 1 recovered
  `sum`, `grouping:["sheet"]`, `ends_played >= 6` and the January timeframe from one sentence,
  including `"aggregation derived from measure='sum': the model left the single slot at
  'none'"` — F1's select-first fix working live.
- **Recovery from a first-time tool error worked unaided.** `f01-curl-r1` turn 2: a
  `transform_data` filter on `draw_date.dt.month` failed `terminal_permanent`; the next step
  added `{"op":"astype","map":[{"column":"draw_date","value":"datetime"}]}` and succeeded.
- **`transform_data` volunteered a real ambiguity nobody asked about.** `f01-curl-r2` turn 1
  step 4: *"TOTAL vs RATE — these disagree, so the question decides the answer: Ranking by
  'ends_played' puts 'A' first (116 over 15 rows). Ranking by 'ends_played' PER ROW puts 'D'
  first (8.615 per row over 13 rows)."* That is exactly the disclosure the group-then-select
  family needs, produced without prompting.
- **Byte-identical repeats are detected and said so**, with the correct wording and the
  correct step number.
- **`list_files` on a pattern that matched nothing did not let the run conclude the workspace
  was empty**: *"NOTHING MATCHED THAT PATTERN, but this project holds 8 file(s) — the
  workspace is NOT empty. Emit {...} to see all of them before concluding anything is
  missing."* The next step did exactly that.
- **The solo control refused honestly** rather than inventing an answer: `f01-curl-solo`
  stopped in 1 step saying it had no February data.
- **I did not have to try six phrasings.** Each real-user task above is the first phrasing I
  wrote for it. The curling follow-up broke on attempt 1 and on all three replicates; the
  kayak follow-up broke on attempt 1. Nothing here was tuned until it failed.

# THINGS RE-DERIVED, NOT CLAIMED AS NEW

- **`observation_cap` is characters**: `observation_cap(131072) = 28835`,
  `observation_cap(32768) = 7208`, floor `6000`. Confirmed by execution.
- **The 195 s model-decision wall-clock.** 4 of my 14 run-units (29%) stopped
  `model_unavailable_partial`: `dabstep_5` (step 1), `f01-curl-r2` turn 1 (471.2 s wall),
  `f01-curl-r3` turn 1 (237.0 s), `f01-kayak-r1` turn 2 (393.2 s). A trivial
  `llm.invoke` returned in 2.79 s in the same session. One occurrence was known; the rate
  over a fresh sample is 4/14 (29%).
- **`stopped` distribution over my 14 fresh run-units**:
  `model_unavailable_partial 4, finished 4, unanswerable 3, budget_partial 2, futile_loop_partial 1`.
  Steps filed: 67. errorClass: `None 60, terminal_permanent 2, RefusedAsFutile 2,
  retryable_modified 1, NotApplicableHere 1, PagingInsteadOfQuerying 1`.
- **The BLADE corpus is not in this tree** — `_blade/` holds one dataset.
- **DABstep, 3 random picks, 0 answered.** `5` model_unavailable at step 1; `70` budget at
  step 8/16; `1871` budget at step 5/16.

# ONE SPREAD NUMBER, SINCE A SINGLE RUN PROVES NOTHING

Identical two-turn curling input, three replicates:

    turn 1 steps:  4 / 7 / 2        stopped: unanswerable / model_unavailable / model_unavailable
    turn 2 steps: 12 / 5 / 6        stopped: finished / unanswerable / finished
    turn 2 contract subjects: ["February"] / ["sheet_fee_gbp"] / [all seven columns]

Step counts on identical input: turn 1 is 4 / 7 / 2 (largest 3.5x smallest), turn 2 is
12 / 5 / 6 (largest 2.4x smallest). Stated as a ratio rather than as a percentage, because
LOOP.md's 47% is a median-spread over a different population and I am not inheriting its
denominator. The *outcome* — every carried slot lost, an invented target adopted — was 3 of 3
regardless of how many steps it took to get there.
