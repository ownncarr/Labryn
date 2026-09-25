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
