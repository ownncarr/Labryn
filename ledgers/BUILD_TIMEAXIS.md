# BUILD_TIMEAXIS — the ask was "let the user coerce a year column"; the measurement says the coercion is not the defect

AGENT 2 / HARNESS ARCHITECT (instance B). Files owned:
`backend/app/engines/context_engine.py`, `backend/app/engines/data_engine.py`.
Start commit `26dc032`. Probe: `backend/scripts/benchmarks/timeaxis/`.

---

## GATE 3 — THE THREE QUESTIONS, IN WRITING, BEFORE THE CODE

### Q1. How often does a recorded ask name a time axis the guard refuses?

**Zero times.**

Store snapshot pinned before measuring (two other agents are writing to the
live file): `runs 136 / projects 111 / steps 235`, copied with
`sqlite3.Connection.backup` from
`C:/Users/Admin/AppData/Local/Labrynn/state/labrynn.db`. Every number below
comes from that snapshot, replayed through
`context_engine.order_columns` at `26dc032` by
`scripts/benchmarks/timeaxis/measure_refusals.py`.

    recorded asks with text (project + run objectives)   136
    asks using temporal language at all                    1
    asks putting a REFUSED column in a time role           0

Seven (ask, refused-column) pairs matched the probe's three heuristics. All
seven were read by hand and none is a time-axis instruction:

    'by launch_point'  'by operator' (x3)  'by technician' (x2)   — GROUPING
    '...develop over growth in age...'                            — 'growth' is
                                                                    the word,
                                                                    'age' is not
                                                                    a clock

So the population for "the user says a column is the time axis and the guard
disagrees" is **0 of 136**. This project has deleted capabilities at 0.4% and
refused others at 0/234; the standing rule is *frequency, measured, before
capability*. **The override is refused, not deferred.**

### Q2. Which refusals are which guard?

All 496 columns of the 75 stored dataset profiles, classified by the branch
that rejected them. (`_refused` is an `lru_cache` — one sentence per process —
so the probe clears it per column; without that, 32 range refusals present as
"no key" and the second class disappears. That is a measurement trap worth
recording: **any probe that reads Labrynn's refusal log undercounts by
default.**)

    355   refused:no_key          the canonical detector made no time key
     99   accepted
     32   refused:out_of_range    parsed, to a year outside 1800-2200
     10   refused:min_distinct    ORDER_MIN_DISTINCT
      0   refused:four_digit_id   the id guard the docstring describes
      0   refused:unearned_parse  the century / monotone corroboration

Named, because the class matters more than the count:

    24  out_of_range   machine_id   'M1'   -> 0001-01-01 00:00:01
     5  out_of_range   card_bin     '4802' -> 4802-01-01
     1  out_of_range   txn_id       'AAp000'
     2  out_of_range   month        'May'  -> 0001-05-01
     5  min_distinct   year         distinctCount=1 over 138,236 rows

**Three findings, and they redirect the whole item:**

1. **The four-digit-id guard the brief and the docstring are both about fires
   zero times in the entire corpus.** It is not the surviving guard that costs
   anything; it is the one nobody has met.

2. **The month-name class is real but tiny: 2 of 496 columns (0.4%).** Both are
   two-or-three-valued categorical columns ('April', 'May') in one field
   workspace. And the refusal sentence already prints the source text —
   `'May' -> 0001-05-01` — so a reader can see the parse was junk. **No lexicon
   of month names. It would be the third deleted from this repo, for a 0.4%
   class whose message already discloses its own evidence.**

3. **The one numeric `year` column in the corpus is the case where obeying the
   user would be catastrophic.** `dabstep` `year` holds `2023` in all 138,236
   rows. It is refused by `ORDER_MIN_DISTINCT`, correctly: there is one period,
   so nothing is before anything. "Use year as the time axis" on that file
   stages a forecast over a single point. The user's literal ask, honoured
   silently, produces exactly the confident wrong answer the brief warns about.

**And the ask's honest case already works, with no user instruction at all.**
Executed at `26dc032`:

    year = ['2019','2020','2021','2019','2020'], distinctCount=5, rows=40
      -> order_columns names it. ACCEPTED.

A numeric year column that behaves like a year — repeating across rows, inside
the calendar — is **already usable as a time axis today**. There is nothing to
build for it. `data_engine.order_key` is the coercion engine and it works.

### Q3. Does a user instruction even reach the guard?

**No.** Verified by `inspect.signature`, not by reading:

    order_columns(profile)                       — the profile, and nothing else
    no_time_dimension_brief(profile)             — same
    affordances._ordering(r, project_id, has_data)
    affordances.build(project_id, *, tools, dataset_path, budget_tokens,
                      llm, objective='')         — HAS the objective
    call site: _ordering(r, project_id, bool(...))   — does not pass it

So the objective text is in scope one frame above the guard and is dropped, and
at `api/projects.py:2940` the understanding `u` (carrying `user_goal` and
`restatement`) is in scope on the very line that calls `order_columns(profile)`
and is likewise not passed. **Obeying the user is a plumbing change in two
files I do not own, and at 0/136 I am not asking for it.**

---

## THE DECISION: refuse-and-name. And the NAME half is missing.

Obey / obey-and-disclose / refuse-and-name.

**Obey** is refused: 0/136 demand, and the single real numeric year column in
the corpus is the one where obedience forecasts off one period.

**Obey-and-disclose** is refused for the same frequency reason, and for a
second one: disclosure only works if the reader can act on it, and the reader
of a staged forecast is the model, which has already been told the axis is
good.

**Refuse-and-name** is what the harness claims to do, and **it does not do the
naming.** This is the defect the measurement actually found:

    no_time_dimension_brief(profile), on the dabstep profile above:
      "...none is typed as a date or a time by the profiler, and NONE OF THE
       SAMPLED VALUES PARSE AS A DATE OR A PERIOD (21 column(s) checked)."

Both halves of that clause are false about that file. `2023` parses perfectly
and was refused for holding one distinct value. `4802` parses perfectly and was
refused for landing outside the calendar. The brief is the sentence the user
reads, and it tells them their file has nothing date-shaped in it — so a user
who *would* have said "no, use `year`, I only want the within-year shape" is
never given the chance, and a user whose `card_bin` was mistaken for a date is
never told why it was not.

It is the same defect class as the sentence this brief already replaced once —
its own docstring says so: *"The sentence this replaces asserted what was true
— 'every column is a single snapshot per row' — about data the harness had not
looked at."* This one asserts what the harness **did** look at, inaccurately.

**So: name the declined candidates and what was measured about them.** No new
detector, no third copy, no lexicon, no override, no change to what is
accepted.

### What it still REFUSES (Gate 3, question 2)

Everything it refused before. `order_columns` returns the identical list; only
the refusal SENTENCE changes. The four-digit unique id is still refused, the
single-valued year is still refused, `card_bin` is still refused — they are now
refused **by name, with the number that disqualified them**, instead of being
described as unparseable.

### Would this exist if the model were better? (Gate 3, question 3)

Yes. A better model cannot know which column the harness silently declined; the
harness is the only thing that holds that fact. It is harness, not prompt.

---

## GATE 2 — TWO DOMAINS, NO SHARED VOCABULARY, BOTH CARRYING THE DISTRACTOR

    A  estuary groyne survey    groyne_ref (4-digit, unique per row)
                                survey_year (numeric, repeats)
                                silt_depth_cm
    B  arrow fletching bench    nock_tag (4-digit, unique per row)
                                fletched_year (numeric, repeats)
                                shaft_grain

Shared vocabulary between A and B: `year` alone, which is on the generic alias
set already in use (`year`, `date`, `lat`, `lon`).

**Rejected after grepping `ledgers/` and `backend/tests/`** — every one of these
is already spent in this repo and would have proved nothing:
`vineyard` (26), `apiary` (40), `snowpack` (14), `weir` (11), `ropewalk` (10),
`peal` (8), `thatch` (7), `peat` (7), `turbary` (7), `mordant` (6),
`avalanche` (6), `saltmarsh` (12), `splice` (11), `millpond` (2), `sluice` (1),
`carillon` (3), `cordage` (1), `fulling` (2), `rigging` (3) — and
**`cast_year` / `bell_tower`, which was my first choice for domain B and is
already the Gate-2 pair of `test_discuss_never_files_a_plan.py`.**
`groyne`, `silt`, `estuary`, `foreshore`, `dredger`, `nock`, `fletcher`,
`shaft_grain`, `hoof`, `farrier`, `teasel`, `woad`, `reedbed`, `campanile`,
`tensile`, `hawser`: 0 occurrences each.

---

## WHAT SHIPPED

`context_engine.order_columns`' body moved to `_order_verdicts(profile)`,
which returns `(accepted, declined)` where `declined` is `(rank, sentence)`.
`order_columns` is one line of it, unchanged in behaviour;
`no_time_dimension_brief` uses the other half and names up to three declined
columns with the measurement that declined each.

**No second detector, no lexicon, no override, no new threshold.** Every
sentence is built from a number the function already had in its hand —
`distinctCount`, `rowCount`, the coverage `_order_coverage` returned. The
`data_engine` side was not touched at all.

    before:  "...and none of the sampled values parse as a date or a period
              (21 column(s) checked)."
    after:   "...and none passed the ordering check. The nearest candidates and
              what disqualified each: year holds 1 distinct value(s) in 138,236
              rows, so it puts no row before another; card_bin: its sampled
              values (4802, 4920) gave no usable time key; ... (and 18 more
              column(s))."

### THE PRICE, MEASURED

**Affordance block: zero.** `scripts/benchmarks/timeaxis/affordance_delta.py`,
run in a detached worktree at the base commit and again in the working tree,
over the three answers `_ordering` can give:

    shape                       base 26dc032          working tree
    accepted-clock              670 bytes / 166 tok   670 bytes / 166 tok
    no-clock-at-all               0 bytes /   1 tok     0 bytes /   1 tok
    clock-refused-by-a-guard      0 bytes /   1 tok     0 bytes /   1 tok

Byte-identical, because the ACCEPTED list did not move; the reasons were
already being computed and thrown away.

**Preamble: unchanged, asserted as an EQUALITY** through the real
`tests/test_prompt_compression.alpha_reachable` fixture —
`preamble_tokens(alpha_reachable) == 9244`, ceiling `ALPHA_RUN_CEILING` 9,280,
headroom 36.

**The brief itself grows, and only it.** It is per-turn context paid against
`observation_cap` (28,835 CHARACTERS at the live window), on the one turn where
the harness refuses and files no plan:

    shape                               base    after   delta
    no-clock-at-all                  468 ch    753 ch   +285 ch / +71 tok
    clock-refused-by-a-guard         468 ch    776 ch   +308 ch / +77 tok
    the corpus's largest profile     476 ch    907 ch   +431 ch / +107 tok

431 characters is 1.5% of one observation window, spent once, on a turn that
produces no plan. That is the whole cost of the item.

### NO MODEL WAS CALLED

Nothing in this build needs an LLM, so `backend/.env`'s silent-MOCK trap could
not have affected any number above. Every measurement is a deterministic
function of stored bytes.

### A THING THE DOCSTRING IMPLIES THAT IS NOT TRUE, FOUND BY THE REGRESSION

The surviving four-digit guard in `order_columns` is **load-bearing, not a
belt-and-braces copy**, and the docstring reads as though the canonical
detector covers it. It does not:

  - `_digit_key` returns a key for ANY integer inside 1800-2200. It applies the
    RANGE and not the repetition rule.
  - "a year repeats across rows, an id does not" lives in
    `_earned_clock("year", ...)`, which is reached from `order_kind` — and
    `context_engine._order_coverage` delegates to `order_key`, which does not
    call it on this path.

Executed: `order_key(pd.Series(['1841','1842','1843','1844']))` returns a key.
So with `distinctCount` stripped from a profile, a four-digit unique id IS
offered as a time axis, and the only thing refusing it in production is the
profiler's own count.

**Not fixed, deliberately: `distinctCount` is present on 496 of 496 columns of
every stored profile, so no run has ever taken that path.** Frequency zero.
It is PINNED instead, by
`test_the_profilers_distinct_count_is_the_only_thing_refusing_the_identifier`,
whose failure message tells the next reader what it means — because the failure
mode here is somebody reading the docstring and deleting the guard as
redundant.

### MUTANTS, RUN, NOT ASSERTED

In a third detached worktree, one file swapped at a time:

    order_columns' four-digit id guard -> `if False`
        8 of 12 fail, both domains
    the brief's old sentence restored
        3 fail (the two naming tests and the cap test)
    the three-name cap removed
        1 fail, "assert 12 == 3"
    _earned_clock's repetition rule -> `return True`
        0 fail -- which is how the load-bearing-guard finding above was found

### WHAT A TIME AXIS CAN STILL BE THAT NOBODY CAN TELL

  1. **A four-digit id in a profile with no `distinctCount`** (above). 0/496
     today; the pin is the whole mitigation.
  2. **A month NAME.** 2 of 496 columns. `'May'` parses to `0001-05-01` and is
     refused for being outside 1800-2200 — the right verdict for the wrong
     stated reason, and the sentence does print `'May' ->` so the evidence is
     on the page. A lexicon would be the third deleted here; not built.
  3. **The declined list cannot say WHICH guard refused a coverage failure.**
     `card_bin` (parsed, then refused as implausible) and `program`
     (`'delicates'`, never date-shaped) both read "gave no usable time key".
     That is TRUE of both and it is less than the harness knows: the
     distinction lives in `_refused`'s log line, which is an `lru_cache`'d
     side effect, not a return value. Upgrade path: have `order_key` return a
     reason. Not built — it is a contract change across four callers for a
     distinction no recorded ask has needed.
  4. **A column the profiler typed `date` that is an ATTRIBUTE of an entity**
     and not this file's clock. Already recorded in `render_dataset`'s own
     comment; untouched.
  5. **"The user says so" still reaches nothing.** `affordances.build` holds
     the `objective` and `_ordering` is not given it; `api/projects.py:2940`
     holds the understanding `u` and does not pass it. Both are files I do not
     own. **Written out verbatim, not applied**, and at 0/136 I am not asking
     for it to be:

         # affordances.py:1103
         -    _ordering(r, project_id, bool((datasets is not UNREAD and datasets) or dataset_path))
         +    _ordering(r, project_id, bool((datasets is not UNREAD and datasets) or dataset_path),
         +              objective=objective)

     and `_ordering` would gain `objective: str = ""`. That is the ENTIRE
     plumbing change; the policy question of what to do with it is the one
     this ledger answers with "refuse, and name why".

### THE RED BASELINE, DERIVED, NOT ACCEPTED

Both runs full-suite in their own detached worktree, own `WORKSPACE_ROOT` and
own `LABRYNN_STATE_DIR`, so neither touched the live store or the other
agents' uncommitted edits.

    26dc032 (start)   19 failed, 7874 passed, 38 skipped, 3 xfailed   46:33
    94e1566 (mine)    19 failed, 7886 passed, 38 skipped, 3 xfailed   50:44

`diff` of the two FAILED lists: **empty.** The 12 extra passes are this build's
own tests. The 19, by name and parametrisation:

    test_a_benchmark_artifact_carries_the_whole_result::test_the_runner_does_not_spell_a_result_for_itself[f03_run.py]
    test_a_run_reports_its_own_health::test_a_count_that_could_not_be_taken_is_not_reported_as_zero
    test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing::test_an_empty_ledger_may_not_quit_and_then_may_not_read
    test_behaviour_evals::test_each_scenario_still_produces_the_outcome_it_registered[laziness_abandons_half_the_plan]
    test_health_says_what_is_degraded::test_a_real_fallback_records_why_it_fell_back
    test_health_says_what_is_degraded::test_the_fallback_reason_names_the_interpreter
    test_integration_wiring::test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
    test_integration_wiring::test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
    test_operational_state_is_out_of_the_agents_reach::test_an_uncreatable_per_user_directory_degrades_to_the_sibling_and_says_so
    test_promoted_tools_replay::test_the_three_measuring_tools_promote_and_then_run[proofing-shed-ovens.csv-...]
    test_promoted_tools_replay::test_the_three_measuring_tools_promote_and_then_run[platform-dwell-gates.csv-...]
    test_promoted_tools_replay::test_a_replayed_test_reads_the_new_data_and_not_the_old_answer[proofing-shed-ovens.csv-...]
    test_promoted_tools_replay::test_a_replayed_test_reads_the_new_data_and_not_the_old_answer[platform-dwell-gates.csv-...]
    test_retriever::test_rerank_can_only_permute_never_invent
    test_retriever_wiring::test_search_rerank_reaches_the_llm_layer
    test_retriever_wiring::test_reranker_cannot_inject_an_id_lexical_search_never_returned
    test_retriever_wiring::test_reranker_cannot_silently_drop_a_result
    test_welcome_layout_tracks::test_both_grids_declare_three_columns
    test_welcome_layout_tracks::test_the_ask_spans_two_of_the_three_tracks

Nineteen, not the two or six that have been handed round. None is in
`context_engine`, `data_engine` or `test_prompt_compression`.

**The shared tree moved under this build twice**: `main` advanced from
`26dc032` to `8938f67` while the mutant worktree was being created, and to
`fd8ba91` by the time it was removed. Every number above names the commit it
ran, and both suites ran from worktrees rather than the shared checkout for
exactly that reason. `f2873a0` (a docstring paragraph, no executable change)
landed after the `after` run and is covered by the targeted re-run of
`test_context_engine`, `test_prompt_compression`, the new file and Gate 1: 69
passed.
