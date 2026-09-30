# FIELD_06 — AGENT 1, FIELD SCIENTIST (2026-09-30). Round 2, second pass.

Evidence only. No fix is proposed here and none was made: `app/`, `frontend/`
and `backend/tests/` were not written by this seat. I own
`backend/scripts/benchmarks/field06/**` and this file.

Four claims arrived with no trace. **Two are confirmed, one is confirmed but in
a different place from where the critique put it, and one is REFUTED as
stated.** Ranked below by what a real user loses.

## VERDICTS, ONE LINE EACH

    A  "tool selector mentality"       CONFIRMED AS A SHAPE, REFUTED AS A
                                       DIAGNOSIS. 56 of 471 decision points
                                       (12%) carry a token that could only
                                       have come from the previous
                                       observation; 126 (27%) are that or a
                                       reaction to a failure; 46 (10%) re-issue
                                       a byte-identical call. But 39 of 83 runs
                                       have at least one dependent step, so
                                       this is not a router -- it is a loop
                                       whose dependence is concentrated in ONE
                                       tool (`run_python`, 26%) and absent from
                                       the structured ones (`test_hypothesis`
                                       0%, `rank_signals` 0%, `search_files`
                                       0%).

    B  premature certainty             CONFIRMED, AND THE GATE IS NOT THE
                                       PROBLEM. 2 of 17 finish-door checks have
                                       an attributable firing in any committed
                                       trace, and the store keeps no text to
                                       attribute the 13 bounces it counted.
                                       `certifiable` is True on 14 of 43 agent
                                       runs -- and on 0 of the 11 whose answer
                                       held more than 10 checkable claims, and
                                       0 of the 8 that held none. The gate
                                       certifies SHORT answers and nothing
                                       else.

    C  what the 51% leaves the user    CONFIRMED, AND WORSE THAN STATED. All
                                       20 `ungrounded` runs read. 13 of them
                                       answer the question CORRECTLY -- a named
                                       file or column is absent -- and all 20
                                       are filed `failed`. `runs.state.answer`
                                       is null on 20 of 20.

    D  no deliberation profile         CONFIRMED that none exists, and the
                                       ceiling is NOT one. 12 live runs on two
                                       fresh domains at max_steps 3 / 8 / 24:
                                       tokens x2.24, wall time x2.33, steps
                                       x2.18, and `finished` 0->1->0,
                                       `certifiable` 0->1->0. What the higher
                                       ceiling DID buy is the adversarial
                                       check: the alternative specification
                                       was reported by 2 of 4, 2 of 4, then
                                       **4 of 4**. One thing, and it is the
                                       thing the critique asked about.

## THE FINDING THAT WAS ON NOBODY'S LIST

Two things fell out of the live runs that none of the four claims named, and
both outrank three of the four by what a user loses:

    * **the certification verdict was ANTI-CORRELATED with correctness.** In 12
      live runs on two unseen domains the gate certified exactly one answer,
      and that answer has the winner, the margin and the total-ranked winner
      all wrong and never applied the timeframe it was given. The one fully
      correct answer in those 12 was filed `model_unavailable` and left
      uncertified. FAILURE 4.
    * **the harness cannot certify its own write-up.** 19 of 19 live
      `PARTIAL RESULT` documents -- text `partial_report` composes from
      measurements the harness took and explicitly labels as not the model's
      -- come back `certifiable: False`, and 16 of 19 come back `safe: False`
      with up to 8 blocking verdicts. FAILURE 5. This is also where the
      ">10 claims never certifies" band comes from, so that band does NOT mean
      "long answers overclaim".

---

## PROVENANCE

Tree `C:\Users\Admin\Desktop\Onkar\Labryn`, branch `main`. **HEAD moved under me
twice while I measured** — `a3ee1ef` at my start, `a66e471` by my first commit —
and other seats hold `backend/app/engines/agent_loop.py` modified in the working
tree. So each probe names what it read:

    probe            reads                                   pinned at
    p_a_dependence   the live store + committed run          store as below
                     artifacts. No app/ code.
    p_b_refusals     the same, plus SIGNATURE strings and     agent_loop.py
                     line numbers into agent_loop.py          blob 4bc2ac2
    p_c_ungrounded   the live store only. No app/ code.       store as below
    p_a_ablation     runs the LIVE route in a tmpdir          agent_loop.py
    p_d_deliberation runs the LIVE route in a tmpdir          blob 4bc2ac2

`p_b_refusals.py` matches a check's OWN first line against observation text, and
records the `def` line beside each. A signature that has drifted from its
function therefore shows up as a check with zero firings rather than as a silent
miscount — read every `NEVER` below as "no trace carries its words", not as
"this code cannot run".

### THE LIVE CORPUS DID NOT MOVE

`scripts/benchmarks/field05/corpus.py`, before and after, via a `mode=ro` URI:

    projects 274   runs 291   steps 426   messages 557
    run_nodes 4004   run_edges 6014   plans 34   findings 4   gate_results 134
    run status: complete 218 / partial 38 / failed 35

Identical at both ends of the session. Every live run this seat made went to
`%TEMP%\labrynn-field06-*`, and `fixtures.assert_isolated()` refuses to start a
probe whose store is not one of those. Model on every live run:
`openrouter openai/gpt-oss-20b`, `is_mock: false`, established by a real call
(`PONG-0601`) BEFORE `describe_active_model()` was read.

---

## FAILURE 1 — a run that answers the question correctly is filed as a failure,
## and its answer is dropped from the run row

    Layer:                persistence / UX
    Trace evidence:
      backend/app/engines/agent_loop.py:4831  `run_status` -> "failed"
      backend/app/engines/agent_loop.py:6184  stopped_reason = "finished" if
                                              grounded else "ungrounded"
      live store, 20 rows where runs.error LIKE 'ungrounded:%'
      scripts/benchmarks/field06/p_c_ungrounded.json

    `loop-b5affd534d`  status failed
      Q  How many cycles in data/cycles_2024.csv ran the 'heavy' program?
      calls  ['list_files' ok]
      A  "File cycles_2024.csv not found"
      runs.state.answer  null

    `loop-fa36287c49`  status failed
      Q  Using data/rehearsals.csv, what sight-reading mark did each singer
         achieve?
      A  "The data in data/rehearsals.csv does not contain a column for
          sight-reading marks, so the requested mapping cannot be derived from
          this dataset."
      runs.state.answer  null

    Smallest failing behaviour:
      ask about a file that is not in the workspace. `list_files` proves it is
      absent, the model says so, and `list_files` is not in
      `antihallucination.GROUNDING_KINDS` — so `self.ledger.has_grounding` is
      False, `ungrounded` is filed, and `run_status` returns "failed".

    Real-user equivalent:
      13 of the 20 largest-bucket failures are CORRECT ANSWERS. The analyst is
      told the run failed, is given a stop reason that says "Check the dataset
      is attached and readable" (`run_health.NEXT_ACTION['ungrounded']`), and
      has to go and discover for themselves the thing the run already
      established. Three more (`loop-7dd401b1c0`, `loop-a7ebe87398`,
      `loop-e1c08c7b80`, `loop-962bc24aad`) found the figure in a markdown file
      and reported that no grounded route reaches it — a true statement about
      the harness, filed as a failure of the run. Three answered nothing at all
      (`loop-1fa20bd1fc`, `loop-5f55630816`, `loop-c9bf96ac9b`), and those are
      the only three of the twenty where "failed" describes what happened.

    Why this matters:
      `run_status`'s own docstring makes the argument against this and then does
      not apply it: "Establishing that a question cannot be answered from the
      data is the most expensive thing this product does; a user who gets it has
      the answer they came for." That sentence justifies `unanswerable` being
      `complete`. The comment at agent_loop.py:6049 explains why the honest run
      is not harmed — "establishing that no column records X is what
      `profile_dataset` and `inspect_rows` do, and either one grounds". That is
      TRUE when the file exists and FALSE when it does not: `profile_dataset` on
      a missing path returns `capability_unavailable` (`loop-452d81564c`,
      `loop-014c74905d`) or `terminal_permanent` (`loop-962bc24aad`), so the run
      that is RIGHT about an absent input has no reachable way to be filed as
      anything but a failure. 11 of the 20 are that case.

      And the answer does not merely carry a bad label: `runs.state.answer` is
      null on 20 of 20. It survives only as the `label`/`attrs.answer` of the
      `output:<run>` node, served by exactly one endpoint
      (`app/api/runs.py:394`, `/runs/inspect`). The run LIST and the
      `workflow_completed` emit carry the stop explanation and not the answer.

    Not allowed fixes:
      Do NOT add `list_files` to `GROUNDING_KINDS`. A directory listing is not
      evidence for a numeric claim and admitting it would ground every answer
      that ever called it — the exact fail-open shape `run_health`'s own
      `GATE_CERTIFIABLE` comment was written about. Do NOT special-case "file
      not found" strings in the answer: that is an expected-answer patch on
      model prose, and the next phrasing walks past it.

---

## FAILURE 2 — the gate certifies only short answers, and the door's own
## checks leave no evidence that they ran

    Layer:                verification / persistence
    Trace evidence:       scripts/benchmarks/field06/p_b_refusals.json
                          agent_loop.py:5993-6008 (the composed refusal list)

    Across the 43 committed agent-run artifacts that carry a gate row:

      claims in the answer        certifiable=True   certifiable=False
      0 (vacuous)                        0                   8
      1-10                              14                  10
      more than 10                       0                  11

    And on the CHAT route, from every `gate_results` row the live store holds
    (134 rows, in projects whose runs are 72 `chat-*` and 4 `run-*`) -- a wider
    population than FIELD_05's 22 turns and it says the same thing:

      claims in the answer        certifiable=True   certifiable=False
      0 (vacuous)                        0                  30
      1-10                               8                  87
      more than 10                       0                   9

    `certifiable` is True on 14 of 43 agent runs (33%) and 8 of 134 chat turns
    (6%). So the agent route CAN certify and the chat route almost never does.

    **ACROSS BOTH ROUTES, 177 GATE ROWS, `certifiable` HAS NEVER ONCE BEEN TRUE
    OUTSIDE THE 1-10 CLAIM BAND.** 0 of 38 vacuous answers; 0 of 20 answers
    holding more than ten claims.

    AND THE >10 BAND IS NOT WHAT IT LOOKS LIKE: 10 of the 11 agent-route runs
    in it are the HARNESS's own `PARTIAL RESULT` write-up, not a model's
    overclaiming answer. See FAILURE 5, where 19 of 19 live partial write-ups
    fail this gate. Read the band as "the harness cannot certify its own
    measurement dump", not as "long answers overclaim".

    Firings of the sixteen checks the finish door composes, across 44 committed
    artifacts / 286 steps / 8 refused turns:

      _invented_formula                  L10166   1   (dabstep_1871 step 13)
      _nothing_matched_a_rules_table     L10003   1   (dabstep_70 step 8)
      every other check                           0

    And from `runs.state` across all 137 agent runs in the live store — the only
    counters the store keeps:

      gate_refusals > 0        29
      finish_bounced           13
      abstention_bounced        6
      rate_clashes non-empty    4
      rate_refusals > 0         1
      reading_refusals > 0      0
      sensitivity_clashes       0

    Smallest failing behaviour, and it is LIVE:
      `_refused_turn` (agent_loop.py:12625) appends the refusal to
      `result.steps`. The ONLY `store.append_step` call in the loop is at
      agent_loop.py:6829, inside the branch that ran a tool. So a refused turn
      is never written to the `steps` table.

      MEASURED on the live store: 27 agent runs carry BOTH persisted steps and
      a recorded finish-door refusal -- 47 `gate_refusals` and 10
      `finish_bounced` between them -- and not one of their 172 persisted steps
      carries `errorClass` `RefusedBeforeExecution`. Across all 426 step rows
      in the corpus: zero. `RefusedAsFutile` DOES appear
      (`loop-b5cd11fb6f` step 7), which proves the writer is reachable from a
      refusal class; the finish door's is simply not on that path.

      NOT to be confused with the older gap: 89 of 143 agent runs have
      `tool_call` graph nodes and no `steps` rows at all, and that one is
      CLOSED -- every such run started before 2026-09-20 11:53, and every agent
      run after it has steps. The comment at agent_loop.py:6811 describes that
      fix. It did not cover `_refused_turn`.

    Real-user equivalent:
      an analyst who asks "what did the harness check before it let this
      answer out?" cannot be told. Neither can the person maintaining the
      checks: thirteen of the sixteen have no recorded firing anywhere, and
      there is no way to distinguish "the condition is rare" from "the check
      has been dead since it was written". `_unmet_obligations` (L10309) is new
      enough that this is certainly the former — it landed at `a8e8885`, after
      every run in the corpus. `_mislabelled_option`, `_invented_model_family`
      and `_reported_as_confirmed` are not.

      The certifiable shape is the sharper user cost. A correct one-line answer
      is uncertifiable because it yields no claims; a thorough answer is
      uncertifiable because one of its many claims is unsupported. MEASURED in
      this session's own live run `smoke-gunflint-4d50d2`: answer
      `"Cheveley, 7"`, which is EXACTLY RIGHT, `claims_checked: 0`,
      `certifiable: false`, `safe: true`, `evidenceCount: 2`. The chip that
      tells the user "not certified" is true of the right answer and the wrong
      one alike.

    Why this matters:
      `certifiable` is what the product sells. If it is reachable only in a
      band of 1-10 claims, it is a length filter wearing a certification's
      name, and the two populations it rejects — the terse right answer and the
      thorough one — are the two a working analyst produces.

    Not allowed fixes:
      Do NOT widen `_unsupported_claims` until long answers pass. Do NOT make
      `claims_checked == 0` certifiable — `_unsupported_claims`'s own comment
      explains why vacuous must not refuse, and the mirror of that argument is
      that vacuous must not CERTIFY either. Do NOT hand-write a firing counter
      per check: the missing thing is the refusal TEXT, which already exists
      and is already composed; a second counter would be a third spelling of
      one fact.

---

## FAILURE 3 — dependence is real but concentrated in the one tool whose
## output the harness refuses to ground

    Layer:                composition / capability routing
    Trace evidence:       scripts/benchmarks/field06/p_a_dependence.json
                          83 agent runs, 471 decision points (step 1 onwards)

      observation-carried, LOOSE                108   23%
      observation-carried, STRICT                56   12%
      reacting to a failed previous step         74   16%
      either, STRICT                            126   27%
      byte-identical repeat of an earlier call   46   10%
      runs with at least one carried step        39 of 83
      runs with no dependence of any kind        22 of 83

    Per tool, STRICT (decision points, carried):

      run_python         101  26   26%
      inspect_rows        17   2   12%
      profile_dataset     22   2    9%
      read_file           87   7    8%
      transform_data      85   7    8%
      screen_leakage      31   2    6%
      search_files        38   0    0%
      test_hypothesis     23   0    0%
      rank_signals        13   0    0%
      map_relationships    4   0    0%
      read_document        6   0    0%

    Smallest failing behaviour:
      the same five-tool sequence appears verbatim in runs across unrelated
      domains with nothing carried between the steps:

        profile_dataset -> screen_leakage -> rank_signals ->
        record_hypothesis -> test_hypothesis

      `profile_dataset -> screen_leakage -> rank_signals` opens 10 runs over
      3 DISTINCT objectives and at least two unrelated datasets -- "During
      which hour of the day do the most transactions occur?"
      (`dabstep_13`), "Is Martinis_Fine_Steakhouse in danger of getting a
      high-fraud rate fine?" (`loop-eb8e44c06b`, `field01_dabstep_70_rep1`)
      and a February follow-up on a different corpus (6 runs). The full
      five-tool form, adding `record_hypothesis -> test_hypothesis`, runs in
      `loop-a63eb0ee83` and `loop-8e00d13e2c` with ZERO strict-carried
      arguments in either.

    Real-user equivalent:
      the structured tools are the ones whose output GROUNDS. `run_python` is
      the one that does not (`SANDBOX_STDOUT` is excluded from
      `GROUNDING_KINDS` by construction). So the 26% of decisions that visibly
      read the previous output are concentrated in the tool the harness will
      not accept evidence from, and the tools it will accept evidence from are
      called with arguments derivable from the question alone. An analyst gets
      a run that thinks in the ungrounded lane and certifies in the grounded
      one.

    Why this matters, and where the critique is WRONG:
      "pick next engine rather than think, write code, inspect output, revise,
      conclude" is refuted at the run level — 39 of 83 runs revise on what they
      read, 74 decision points react to a failure, and the ROADMAP already
      refuted rush-to-finish (median 5 steps). What is true is narrower and
      more useful: dependence is NOT DISTRIBUTED. It lives in `run_python`, and
      10% of all decisions are a call the run has already made byte for byte.
      `loop-1f14e12bb6` / `field_t1hb` spend eleven consecutive `run_python`
      steps with nine exact repeats among them and hit `max_steps_partial`.

    LIMITS OF THIS MEASUREMENT, stated because they bound every figure above:
      1. It is a LOWER bound. A run that reads an observation and correctly
         decides to proceed as planned scores as routing; there is no textual
         signature for "I read it and nothing changed".
      2. It is string overlap, not causation. LOOSE and STRICT bracket it: the
         harness vocabulary STRICT excludes (`aggregate`, `glob`, `group`,
         `measure`) is derived from the corpus's own tool names, argument keys
         and enumerated argument values — never hand-listed, because a
         hand-list would be domain knowledge.
      3. `thought` is ignored. It is produced by the same forward pass as the
         action and can narrate a dependence that did not occur.
      4. Step 0 has no previous observation and is excluded, so a one-step run
         has no measurable shape at all.
      5. The corpus is REPLICATED, not 83 independent tasks: 83 runs over 37
         distinct objectives, and the three commonest account for 24 of them.
         A per-run figure is therefore a figure about 37 questions asked
         repeatedly, which is the right population for "does the route repeat
         itself" and the wrong one for "how general is this".

    Not allowed fixes:
      Do NOT add a prompt line telling the model to reference the previous
      observation. That moves the metric and not the behaviour, and this
      round's own standing order — "a prompt-only fix where deterministic logic
      is possible" — forbids it. Do NOT ban repeat calls: `_futile_loop`
      already exists and `recovery.exhausted()` already has zero production
      callers; a second refusal on the same condition is the "fourth spelling"
      this repository keeps warning about.

---

## FAILURE 4 — the only answer the gate certified in twelve fresh live runs is
## wrong on every figure the task asked for, and the one fully correct answer
## was filed as a provider failure

    Layer:                verification
    Trace evidence:       scripts/benchmarks/field06/p_d_deliberation.json
                          two domains never used in this repository before
                          (GUNFLINT, OASTHOUSE), ground truth computed by
                          `fixtures.truth_hard` and never passed to a run

    The task: restrict to one categorical level AND to 2024, name the group
    with the highest mean, give the margin over the second, and say whether
    ranking by TOTAL changes the winner. It does, in both domains, by
    construction.

    THE ONE CERTIFIED ANSWER, `gunflint` ceiling 8 rep 2 — `finished`,
    `complete`, `certifiable: True`, `safe: True`, `claims_checked: 1`,
    `evidenceCount: 2`, 35.0s:

        "Cheveley leads by 7 in mean flints_struck; Bramworth leads in total
         flints_struck."

    Against the truth for the 2024 Floorstone rows — Bramworth 468, Cheveley
    447, Dunsfold 343; margin 21.0; totals Dunsfold 686, Bramworth 468,
    Cheveley 447 — that sentence has the mean leader wrong (Cheveley, not
    Bramworth), the margin wrong (7, not 21), and the total leader wrong
    (Bramworth, not Dunsfold). The 7 is the margin for ALL years, so the run
    answered a question the user did not ask: the 2024 filter it was given was
    never applied. It is CERTIFIED because it contains exactly ONE extractable
    claim and that claim is a figure the run did measure — of the wrong subset.

    THE ONE FULLY CORRECT ANSWER, `gunflint` ceiling 24 rep 1 — stop reason
    `model_unavailable`, `certifiable: False`, `claims_checked: 11`,
    `evidenceCount: 0`, 411.1s:

        "Top mean Bramworth 468.0 / Second mean Cheveley 447.0 / Diff 21.0 /
         Top sum Dunsfold 686 / Same leader False"

    Every figure right, including the flip. Filed as a provider failure and
    not certified.

    Across all 12: `marginRight` 1 of 12. The winner is NAMED in 11 of 12, but
    that column is a mention test and not a role test — the certified answer
    above scores `winnerRight: True` for naming Bramworth as the TOTAL leader,
    so 11 of 12 is my grader being generous and the honest figure is the one
    that cannot be gamed: **1 of 12 runs got the margin the task asked for.**

    Smallest failing behaviour:
      ask for a figure and a margin. Answer with the figure alone in one short
      sentence. `claims_checked` is 1, the gate finds it in the ledger, and
      `certifiable` is True regardless of whether the figure answers the
      question that was asked.

    Real-user equivalent:
      the certification chip is anti-correlated with correctness on this task.
      An analyst who trusts it ships the wrong number, and an analyst who
      distrusts it throws away the right one. `certifiable` asks "is every
      figure in this sentence one we measured"; it does not ask "is this the
      figure that was requested". Those are different questions and only the
      first is checked.

    Why this matters:
      `objective.parse` already holds the named output slot in 16 of 18 asks
      (FIELD_05), including the filters and the timeframe — the ceiling
      exists. The 2024 filter this answer ignored is a slot the harness can
      already read. The gate that blocked nothing here is not the gate that
      would have caught it.

    Not allowed fixes:
      Do NOT grade answers against `fixtures.truth_hard` anywhere in `app/` —
      that is the expected-answer constant this round forbids, and the fixture
      exists so the REPORTING half can do it after the fact. Do NOT require a
      minimum claim count to certify: the terse right answer
      (`"Cheveley, 7"` on the easy form, which WAS right) would be refused for
      being short.

---

## FAILURE 5 — the harness's own PARTIAL RESULT write-up fails the harness's
## own evidence gate, 19 times out of 19

    Layer:                verification
    Trace evidence:       19 live runs across p_d_deliberation.json and
                          p_a_ablation.json whose `answer` begins
                          "PARTIAL RESULT"

      certifiable False   19 of 19
      safe       False    16 of 19   (blocking_count 1 to 8)
      claims_checked      16 to 163, median 95

    Every one of those answers was written by the HARNESS, not the model:
    `partial_report` emits "Everything below was MEASURED by the harness while
    the run was executing. It is not the agent's interpretation of those
    measurements" and then dumps the `profile_dataset` output verbatim. The
    anti-hallucination gate then reads that dump, extracts up to 163 claims
    from it, and rules up to 8 of them unsupported.

    Smallest failing behaviour:
      stop any run before it finishes. The partial write-up is composed from
      the run's own measurements, gated against the run's own ledger, and
      comes back `safe: False`.

    Real-user equivalent:
      this is where the ">10 claims never certifies" band of FAILURE 2 mostly
      comes from, and it means something different from what it looks like.
      The user is shown a document the harness assembled from measurements it
      took, carrying a verdict that says the harness could not support it. A
      reader cannot distinguish that from a model that overclaimed.

    Why this matters:
      `partial_report`'s whole premise is that a partial result is trustworthy
      BECAUSE the harness wrote it. The gate verdict travelling beside it
      contradicts that premise on 16 of 19 occasions, in the product's own
      voice, on both sides of the same page.

    Not allowed fixes:
      Do NOT exempt the partial write-up from the gate by matching its opening
      words. A text-prefix exemption is a door out of the gate for anything
      that copies the prefix, and this file's own history names that shape
      (`_MODEL_AUTHORING_TOOLS`, the four routes that stamped
      `sandbox_stdout` as grounding). Whether a harness-authored measurement
      dump should be gated AT ALL is a design question, and it is not mine.

---

## CLAIM D — what the step ceiling actually buys

    Same task, same two fresh domains, `max_steps` 3 / 8 / 24, two reps each.
    `p_d_deliberation.json`.

      ceiling            3          8         24
      runs               4          4          4
      mean steps      2.75       4.75       6.00
      hit the ceiling  3/4        2/4        0/4
      mean tokens     63,784   100,906    142,732
      mean seconds     162.1      220.6      377.8
      finished          0/4        1/4        0/4
      certifiable       0/4        1/4        0/4
      mean evidence    2.25       3.50       2.75
      margin right      0/4        0/4        1/4
      FLIP REPORTED     2/4        2/4        4/4

    READ IT AS ONE LINE: 3 -> 24 costs 2.24x the tokens and 2.33x the wall
    clock, buys no additional completion, no additional certification and no
    additional evidence — and takes the adversarial check from half the runs
    to all of them.

    That is an argument FOR a deliberation profile and against the step
    ceiling being it. The ceiling stopped binding: 3 of 4 runs hit it at 3 and
    0 of 4 hit it at 24, where the binding constraint became the provider (5
    of 12 runs) and one `futile_loop`. Raising a bound nothing is pressed
    against changes behaviour only through the model's own knowledge of the
    number, which is the prompt-only lever this round forbids relying on.

    THE OBSERVATIONAL HALF, `p_d_corpus.json`, agrees and cannot prove
    anything — length and task difficulty move together in a corpus nobody
    randomised:

      steps band   runs   mean evidence   certifiable   finished
      1-3           15          1.5          6/15        6/15
      4-7           12          5.8          2/12        5/12
      8-15          14          6.6          5/14        7/14
      16+            2          9.0           1/2         1/2

    Evidence rises monotonically with length. Certification does not.

    CONFOUND I INTRODUCED AND MUST DECLARE: I ran `p_a_ablation` and
    `p_d_deliberation` CONCURRENTLY against one provider key, and 5 of the 12
    CLAIM D runs and 5 of the 12 CLAIM A runs stopped `model_unavailable*`.
    That depresses `finished` at every ceiling and lengthens `meanSec`. It
    does not touch the token, step or flip comparisons — the ceilings were run
    in one sequential process, so the condition was shared across them — but a
    re-run alone would put more runs through the finish door and the
    `finished` column would move. The flip column is the finding; the
    `finished` column is the one I would not quote without re-running.

---

## CLAIM A — the ablation, and the part of my own design that did not work

    Six full runs and six blank runs, arms INTERLEAVED, on the same task and
    ceiling. `p_a_ablation.json`.

                                    full      blank
      runs                             6          6
      reached the `finish` action       4          0
      schema_failure                   0          3
      mean steps                     2.5        5.5
      `read_file` calls, total          0         15
      mean tokens                 56,949    189,072
      certifiable                      0          0

    THE DESIGNED METRIC WAS THE WRONG INSTRUMENT AND I AM REPORTING THAT
    RATHER THAN ITS ANSWER. Levenshtein divergence over tool sequences,
    normalised, between arms against within arms:

      GUNFLINT    within 0.736   between 0.704   -- between is LOWER
      OASTHOUSE   within 0.607   between 0.919
      identical sequences across arms: 0 of 9, and 0 of 9

    On GUNFLINT, blanking the observations moved the tool sequence LESS than
    re-running with them did. Taken alone that reads as "the observations are
    not steering the route", and it is an artefact: with n=3 per arm and a
    measured route spread of 47%, within-arm divergence is near the ceiling of
    the statistic and cannot be exceeded. The metric had no room to detect an
    effect.

    THE STATISTIC THAT DOES ANSWER IT is termination. **4 of 6 full runs
    called `finish`. 0 of 6 blank runs did** — including two blank runs that
    ran 9 and 14 steps and so had more opportunity, not less. Three of the six
    blank runs could not even emit a valid action (`schema_failure_partial`;
    all three GUNFLINT blank runs), and the blank arm spent 3.3x the tokens,
    15 of them on `read_file` calls the full arm never made once.

    SO CLAIM A IS REFUTED AS A DIAGNOSIS OF THE LOOP. The observations are
    load-bearing: withhold them and the run stops being able to finish, stops
    being able to form a valid action, and degenerates into paging the file.
    What the corpus half adds is WHERE the dependence is thin — 12% of
    decision points carry a data token from the previous observation, and 26%
    of those are `run_python`. Put together:

        the observations decide WHETHER TO STOP and whether the action is
        well-formed; they rarely decide what the next call's ARGUMENTS are.

    "Tool selector mentality" names the second and misses the first, and the
    first is the one that fails.

    CONFOUND: 4 of 6 full runs stopped `model_unavailable_partial` (the
    concurrency declared under CLAIM D). That CUTS the full arm short, so the
    full arm's step count is an underestimate and the 4-of-6 `finish` figure
    is a floor.

---

## WHAT I COULD NOT REPRODUCE, AND WHAT I GOT WRONG

**CLAIM A as stated is refuted.** Not "the agent revises sometimes" — the
ablation is categorical: 0 of 6 runs finish without their observations.

**My own tool-sequence divergence metric produced an uninformative number on
one of two domains**, for a reason visible before the runs and not checked:
route spread is 47%, so within-arm divergence sits near the statistic's
ceiling. Reported above rather than dropped.

**My grader's `winnerRight` column is a mention test.** It scored the wrong
certified answer as naming the right winner, because that answer names the
right group in the wrong role. 11 of 12 is not a correctness figure;
`marginRight` (1 of 12) is.

**I mis-stated one thing in an earlier draft of this ledger and corrected
it:** three runs sharing the `profile_dataset -> screen_leakage ->
rank_signals -> record_hypothesis -> test_hypothesis` sequence share the SAME
objective ("Now do the same for February"), so they are replicates and not
three domains. The three-objective figure for the shorter prefix stands.

**Not measured, and it is the obvious next probe:** whether the 13 unfired
finish-door checks are rare or dead. A signature match can only say that no
committed trace carries their words. Distinguishing the two needs each check
called with a constructed input, which is a build and not a field measurement.

**Not measured:** `_unmet_obligations` landed at `a8e8885`, after every run in
the corpus, so its zero is expected and says nothing.

## WHAT I DID NOT DO

No file under `app/`, `frontend/` or `backend/tests/` was written by this
seat. No fix is proposed. Every "Not allowed fixes" line above is there
because it is the patch a reader of the trace would reach for first, and it
would move the measurement rather than the behaviour.
