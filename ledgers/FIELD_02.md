# FIELD_02 — AGENT 1, FIELD SCIENTIST (2026-09-25). The mutual check on two shipped fixes.

Evidence only. No fixes proposed, `app/` and `tests/` untouched by me.

## VERDICT, ONE WORD EACH

    FIX 1  follow-up continuity  (BUILD_CONTINUITY2, d064a29)   NARROW
    FIX 2  visualization         (BUILD_VIZ,         27baf89)   NARROW

Both do what their ledger measured. Both fail an adjacent case inside their own
module, and in each case the failure is the ledger's own headline defect in a
place the fix did not reach.

---

## PROVENANCE, AND THE BOUNDARY THE MOVING TREE FORCED

- Tree: `C:\Users\Admin\Desktop\Onkar\Labryn\backend`. The brief named HEAD
  `c2231db`; HEAD moved under me to **`4226164`** (two Gate-3 commits, no code)
  while two Architects wrote to the tree.
- **`git status --porcelain`** at every run from the resume onward:

        M app/engines/agent_loop.py        (AGENT B)
        M app/engines/antihallucination.py (AGENT A)
        M app/engines/distill.py           (AGENT B)
        M app/engines/recovery.py          (AGENT B)
        ?? scripts/benchmarks/field_f02-curl-{r1,r2,r3}-{t1,t2}_run.json  (mine)

- **Why the verdicts are still clean.** Every line either fix owns is stable:

        git status --porcelain -- app/engines/objective.py \
              app/engines/visualization.py app/api/projects.py   -> empty
        git diff --stat d064a29 HEAD -- app/engines/objective.py  -> empty
        git diff --stat 27baf89 HEAD -- app/engines/visualization.py \
                                        app/api/projects.py       -> empty

  and AGENT B's `agent_loop.py` diff contains **0** occurrences of
  `prior_asks`, **0** of `continuity`, **0** of `_objective.parse`. The
  extraction path I measured is byte-identical to the commit that shipped it.

- **Which runs predate the Architects' edits.** File mtimes:
  `agent_loop.py` 09-25 00:18, `recovery.py` 00:18, `distill.py` 00:16,
  `antihallucination.py` **10:26**. My six curling run-units ran 00:10–00:20.
  So: **all six predate AGENT A's gate edits entirely**; r1 (00:10–00:12) and
  r2 (00:14–00:16) predate AGENT B's `agent_loop.py`; **r3 (00:18–00:20)
  straddles it.** Contract-layer claims are unaffected (the path is provably
  untouched). Run-layer observations on r3 — step counts, recovery thrash — are
  reported with that caveat and are not load-bearing for either verdict.

- Model: **real, verified before reading `describe_active_model()`** —
  `llm.invoke("Reply with exactly the word: PONG")` returned `'PONG'` in
  **4.52 s**, then `{'provider': 'openrouter', 'model': 'openai/gpt-oss-20b',
  'is_mock': False, 'reason': 'ok', 'max_input_tokens': 131072,
  'capability_provenance': 'observed'}`. No mock ran. No run below hit the
  195 s wall; the slowest single `parse` was 21.3 s.

- Store, both readings `sqlite3.connect(f"file:{store.db_path()}?mode=ro", uri=True)`:

        table          before   after
        runs              121      127
        run_nodes        2702     2821
        run_edges        3924     4074
        projects          101      104
        steps             147      170
        mem               144      167
        socratic           14       17
        findings            4        4
        gate_results        4        4
        hypotheses          0        0
        messages            0        0
        plans               3        3

  **+6 runs is exactly the six curling run-units**; +3 projects is their three
  projects. Every other probe ran against a tmpdir store, asserted inside the
  tmpdir before any write (`assert str(TMP) in str(store.db_path())`); the
  `_direct_chart_step` probes wrote 9 runs and the `parse` probes 21, all to
  tmpdirs, none to the corpus.

- **Domains.** Grepped `ledgers/*.md` first. Used, 0 hits each: **lapidary,
  marquetry, thatch, cidery, fletching, limekiln, basketry**. Rejected after
  the grep because already spent: apiary (16), millinery (6), ropewalk (5),
  quarry (5), saltern (4), chandlery (4), glassblowing (2), cooperage (2),
  bellfoundry (2), funicular (1). `orrery` greps 0 but was rejected by hand —
  it shares celestial vocabulary with observatory, spent this week. No two of
  the seven share a noun, a column or a unit, and none shares one with
  curling / kayak / dovecote.

---

# PART 1 — FIX 1: FOLLOW-UP CONTINUITY

## THE RERUN OF F1, AGAINST MY ORIGINAL 3/3 WRONG

Same curling fixture, unchanged: `scripts/benchmarks/fixtures-field01/curling/
draw_sheet.csv`, 215 rows, columns `draw_date, sheet, league, ends_played,
stones_delivered, sheet_fee_gbp, pebble_temp_c`. Same two turns, same driver
(`scripts/benchmarks/field_run.py`), same three replicates, each its own
project, turn 1 then turn 2 as two runs of one project.

    turn 1  "Using draw_sheet.csv, total the ends_played for each sheet in
             January 2026. Ignore any draw with fewer than 6 ends played."
    turn 2  "Now do the same for February."

**Turn 2's filed contract, three replicates** (`field_f02-curl-r{1,2,3}-t2_run.json`):

    r1  subjects=[ends_played]         agg=sum measure=sum grouping=[sheet]
        constraints: month eq February, year eq 2026, ends_played ge 6
    r2  subjects=[ends_played, sheet]  agg=sum measure=sum grouping=[sheet]
        constraints: month eq "February 2026", ends_played ge 6
    r3  subjects=[ends_played, sheet]  agg=sum measure=sum grouping=[sheet]
        constraints: draw_date between 2026-02-01,2026-02-28, ends_played ge 6

**3 of 3 correct, against 3 of 3 wrong in FIELD_01.** Every slot FIELD_01
recorded as lost is back in every replicate: the `sum`, the `grouping:[sheet]`,
the `ends_played >= 6` filter carried from turn 1, and the new month. r3 even
gets the YEAR right, where FIELD_01's r3 invented 2023 for a 2026 dataset.
**The objective-layer shape F1 named is gone.** That is the fix's own claim and
it survives its original trace.

**And the run still answers a different question, in 3 of 3.** The contract got
better; nothing downstream reads it.

    r1  steps: profile_dataset(aggregated_ends.csv) -> screen_leakage ->
        rank_signals -> record_hypothesis -> test_hypothesis
        `aggregated_ends.csv` is TURN 1's leftover file — the JANUARY totals.
        answer: "February aggregated data contain 4 observations ... The
                 ends_played values are 116 (A), 106 (B), 92 (C), 112 (D)."
        Those are January's numbers, which I computed independently in
        FIELD_01, presented as February's.
        gate: certifiable=false, confidence=0.0  (caught)

    r2  steps: profile_dataset(draw_sheet.csv) -> screen_leakage(target=
        pebble_temp_c) -> rank_signals(target=pebble_temp_c) ->
        record_hypothesis("Customers in Sunday Juniors league have lower
        pebble_temp_c than those in Tuesday Mixed") -> test_hypothesis x2
        over all 215 rows, unfiltered, not February.
        gate: {"safe": true, "certifiable": true, "vacuous": false,
               "confidence": 1.0,
               "summary": "All 10 checkable claim(s) traced to recorded evidence."}

    r3  step 1: transform_data {"ops":[{"op":"filter",
                 "query":"draw_date.str.contains('2023-02')"}]}
        The contract says 2026-02. The STEP filtered 2023-02, matched nothing,
        and the run then called list_files 4x and profile_dataset 3x and
        answered about "churn" — a word absent from both turns, the seven
        columns and the workspace.  (r3 straddles AGENT B's edits; r1/r2 do not
        and carry the same shape, so the finding does not rest on r3.)

## C1 — A CORRECT CONTRACT, A RUN THAT ANSWERS SOMETHING ELSE, CERTIFIED AT 1.0

```
Failure:
  Turn 2 files a fully correct contract (sum ends_played by sheet, February
  2026, ends_played>=6). The run measures pebble_temp_c by league over all 215
  rows. The contract checker rates four of the contract's slots SATISFIED, the
  answer gate rates the answer certifiable at confidence 1.0, and the one
  violation raised is cosmetic.

Layer:
  verification (primary) · composition (secondary)

Trace evidence:
  field_f02-curl-r2-t2_run.json, `objective.checks`, verbatim:
      subject:ends_played   satisfied  "named by the run or the answer"
      subject:sheet         satisfied  "named by the run or the answer"
      filter:ends_played    satisfied  "the run touched 'ends_played'"
      grouping:sheet        satisfied  "the run touched 'sheet'"
      filter:month          unchecked  "'February 2026' does not appear in the run"
      aggregation           unchecked  "the cited observation carries no readable table"
      measure               unchecked
      output_format         violated   "a table was asked for; the answer has no rows"
      violations: ["output_format"]
  and the answer gate on the same run:
      {"safe": true, "certifiable": true, "vacuous": false, "confidence": 1.0,
       "claims_checked": 10, "blocking_count": 0}
  The run's five steps name `pebble_temp_c` as the target in three of them and
  never compute a February sum.

Smallest failing behavior:
  The checker's evidence test for a subject, a filter and a grouping is that
  the run TOUCHED the name. `screen_leakage(path=draw_sheet.csv,
  target=pebble_temp_c)` touches `ends_played` (it is a column of the profiled
  frame) and `sheet` (likewise), so both report satisfied. Touched is not
  measured, and the two are the same word here.

Real-user equivalent:
  "Same again for February." The reply is a confident, cited, gate-certified
  significance test about ice temperature by league. A user reading the answer
  has no signal that it is not their question: the only violation raised is
  that the answer was prose rather than a table.

Why this matters:
  FIELD_01 ranked this failure first and BUILD_CONTINUITY2 §8.4 explicitly
  scoped it out — "this round removes the most common CAUSE of an empty
  contract; it does not change what the gate does when it gets one." Measured,
  it is worse than scoped: the certification does not need an empty contract.
  A CORRECT contract is certified against a run that contradicts it, which
  removes the only defence the previous ledger left standing ("the contract was
  empty, so there was nothing to check"). 1 of 3 replicates; the other two were
  caught, so the rate is not the claim — the mechanism is.

Not allowed fixes:
  Must not hardcode draw_sheet.csv, ends_played, sheet, pebble_temp_c, league,
  curling, month names, or "the run must not use a leftover file". Must not
  make `touched` stricter only for `subject:` and leave `filter:`/`grouping:`
  on the same test. Must not resolve it by refusing runs whose target differs
  from the contract's subject — r1 and r3 had the right target and were still
  wrong.
```

## C2 — `CONTINUITY_CHARS` CLIPS THE HEAD, AND REQUIREMENTS LIVE IN THE TAIL

```
Failure:
  A first ask longer than 400 characters is truncated from the front, so the
  requirement the user put LAST — the place people put the thing that matters —
  never reaches the follow-up's extraction. The follow-up files
  `constraints: []` and `parsed: true`, so the deleted requirement is not
  reported as lost; it is reported as absent.

Layer:
  objective understanding (primary) · verification (secondary)

Trace evidence:
  Domain BASKETRY (0 ledger hits). Turn 1 is 500 characters and ends:
      "... One thing matters more than the rest: exclude every batch whose
       soak_hours is below 24."
  `continuity_context` renders, verbatim, to the model:
      | Earlier asks in this conversation, oldest first:
      | 1. Please work from weave_log.csv, ... so a few ro
  — cut mid-word at character 400. The emphasised sentence is gone.

  Follow-up "Now break that down by willow_variety as well.", through the
  production line (AgentLoop._prior_asks -> continuity_context -> parse),
  three replicates:
      rep1  subjects=[stakes_count] agg=sum grouping=[weaver, willow_variety]
            constraints=[]                                       parsed=true
      rep2  identical                                            parsed=true
      rep3  identical                                            parsed=true
  CONTROL, the same ask with the same context UNCLIPPED, three replicates:
      ctl1  constraints=['soak_hours ge 24 [filter]']
      ctl2  constraints=['soak_hours ge 24 [filter]']
      ctl3  constraints=['soak_hours ge 24 [filter]']

  6 of 6 separation, zero overlap. The clip is the cause, not the length and
  not the model.

Smallest failing behavior:
  objective.py:1681
      kept.append(ask if len(ask) <= CONTINUITY_CHARS
                  else ask[:CONTINUITY_CHARS].rstrip() + "...")
  A head slice. Prose front-loads context and back-loads the ask.

Real-user equivalent:
  The first message of a session is the long one — it explains the file, the
  caveats and the spellings, and ends with the constraint. Every later turn in
  that session is extracted as if the constraint was never stated, and the
  contract that results has an empty `constraints` list, so the answer gate has
  nothing to check and will certify an unfiltered answer.

Why this matters:
  This is inside the fix's own module and contradicts the invariant it filed —
  "every ask after the first is extracted with that project's earlier asks in
  front of it". It is in front of it for 400 characters. BUILD_CONTINUITY2 §4
  priced the clip in tokens (322 at the ceiling) and never measured what the
  clip DELETES.

Not allowed fixes:
  Must not hardcode weave_log.csv, soak_hours, basketry, or the words
  "exclude"/"matters". Must not special-case a contract whose `constraints`
  came back empty. Must not raise CONTINUITY_CHARS until this one ask fits —
  one number that happens to clear one fixture is the same bug at 800. Must not
  keep only the sentences that look like constraints; that is a lexicon.
```

## C3 — A FOLLOW-UP THAT REFERS TO THE ANSWER FILES A CONTRACT THAT CHECKS NOTHING

```
Failure:
  Confirmed, as the ledger names it — and the shape of the loss is worse than
  "not recovered". The contract comes back with a SENTENCE in `subjects`,
  every measurement slot at `none`, and `parsed: true`.

Layer:
  objective understanding · verification

Trace evidence:
  Domain FLETCHING (0 ledger hits), through the production line.
      turn 1  "In shaft_log.csv, what is the mean straightness_thou for
               nock_type 'pin'?"
      turn 2  "Round that number to one decimal and tell me what share of the
               batch is worse than it."
  The context IS rendered (turn 1 reaches the extractor in full). Three
  replicates:
      rep1 subjects=["share of the batch worse than mean straightness_thou for
                     nock_type 'pin'"]  agg=none measure=none constraints=[]
      rep2 subjects=["share of the batch"] agg=none measure=none
           constraints=["nock_type eq pin [filter]"]
      rep3 subjects=["share of the batch"] agg=none measure=none constraints=[]
  3 of 3: no threshold, no `straightness_thou` as a field, aggregation none.

Smallest failing behavior:
  The earlier ASK reaches the extraction; the earlier ANSWER does not, and the
  number the follow-up pivots on exists only in the answer. The extractor then
  puts the unresolvable reference into `subjects` as prose rather than leaving
  the slot empty, and `parsed` stays true.

Real-user equivalent:
  "Take that number and tell me how many are worse." The commonest second
  sentence in an analyst session after "same again".

Why this matters:
  BUILD_CONTINUITY2 §8.1 names this as not covered and argues a LOST slot is
  cheap because it "reports UNCHECKED". Measured, it does not report UNCHECKED
  — it reports a filled `subjects` with a sentence in it and `parsed: true`,
  which is the same certification posture F1 recorded: nothing checkable, no
  violations, so whatever the run produces is signed off. The asymmetry the
  ledger relies on to justify the trade is not present in this class.

Not allowed fixes:
  Must not hardcode shaft_log.csv, straightness_thou, nock_type, fletching, or
  "that number"/"round that". Must not start carrying answers without measuring
  how often it is needed — the ledger's own objection stands. Must not detect
  it by testing whether `subjects[0]` contains a space.
```

## WHAT I TRIED THAT DID **NOT** BREAK — FIX 1

**The `CONTINUITY_ASKS = 3` ceiling did not produce a failure, and the control
says the bound is not the binding constraint.** Domain CIDERY, a five-turn
chain whose last ask refers back past three intervening turns:

    turn 1  "In press_log.csv, total the juice_litres for each orchard_block,
             counting only presses whose brix_deg is at least 12."
    turn 2  "Which press handled the most pomace_kg?"
    turn 3  "List every press that ran on more than 20 pressing_date values."
    turn 4  "What is the mean brix_deg for each press?"
    turn 5  "Now do the same for the 2032 season."

`_prior_asks()` returned 4; `continuity_context` rendered turns 2, 3, 4 and
dropped turn 1, as designed. The contract resolved "the same" against turn 4
(`mean brix_deg` grouped by `press`), 3 of 3.

**The control is what makes this a non-finding.** Handed all FOUR asks
unclipped, the extraction returned the same reading, 3 of 3 — turn 4, not turn
1. So the ceiling did not cost anything here: "do the same" resolves to the
most recent ask whether or not the older one is present, and that is a
defensible reading of the conversation rather than a loss. **I ran one chain
and it did not break; I did not go looking for a sixth phrasing.** What the
ledger calls "loses it, silently" past three asks is, on this measurement,
bounded by antecedent ambiguity rather than by the bound — past three turns a
user cannot refer back without naming the thing, and naming it removes the need
for continuity. The residual, stated and not ranked: nothing in the contract
records that the ask had two readings; `notes` is empty and confidence is not
expressed.

**The contamination cost the ledger admits did not reproduce in a third
domain.** Domain LIMEKILN. Turn 1 "which kiln produced the most quicklime_kg
during 2033?", turn 2 the genuinely new, self-contained "How many distinct
fuel_type values does burn_log.csv contain?".

    with context  subjects=[fuel_type] agg=count  3/3   measure=none  3/3
    no context    subjects=[fuel_type] agg=count  3/3   measure=count 2/3, none 1/3

No leakage of `kiln`, `quicklime_kg` or `2033` into the new contract in any
replicate. The only slot that moved is `measure`, and it moves WITHOUT context
too — a one-replicate difference on three replicates, **below the noise floor
this project has measured (three tasks)**, so I report it as not reproduced
rather than as refuted. The `count -> none` drift BUILD_CONTINUITY2 §8.3
admitted is real in its domain; it is not a general cost.

**And the rerun's turn 1 was correct.** FIELD_01's F2 (the harness computes the
table and answers "I could not determine the totals") did not reproduce:
r1 turn 1 answered A:116 B:106 C:92 D:112, matching the ground truth I computed
independently. One replicate of three; r3 turn 1 answered 15/13/12/13, which is
a count of draws rather than a sum of ends. Not this round's brief; recorded so
nobody inherits "F2 is fixed" from a single green run.

---

# PART 2 — FIX 2: VISUALIZATION

**The fix's own defect is fixed where it was applied.** Re-derived at HEAD,
columns `region, revenue, headcount`:

    mentions_in_order("headcount and revenue") -> ['headcount', 'revenue']
    mentions_in_order("revenue and headcount") -> ['revenue', 'headcount']

and the converted scatter branch transposes correctly in a fresh domain
(THATCH): `"scatter of yealm_count against pitch_deg"` -> x=yealm_count,
y=pitch_deg; the reverse phrasing -> x=pitch_deg, y=yealm_count.

## V1 — THE HEATMAP BRANCH IS THE FOURTH COPY, AND IT STILL READS DATASET ORDER

```
Failure:
  BUILD_VIZ replaced three copies of the profile-order matching rule with
  `mentions_in_order`. The heatmap branch is a fourth, and it was not
  converted: its two axes are `categorical[0]` and `categorical[1]` in PROFILE
  order. Two opposite phrasings produce the same picture, over two columns the
  user did not name, under a confident title.

Layer:
  tool args (primary) · objective understanding (secondary)

Trace evidence:
  Domain THATCH (0 ledger hits), live `api/projects._direct_chart_step`,
  WORKSPACE_ROOT in a tmpdir. Profile order:
      ['rick_id', 'coat_style', 'reed_source', 'ridge_pattern',
       'yealm_count', 'pitch_deg']

    "heat map of yealm_count by reed_source and ridge_pattern"
        -> {"x": "rick_id", "y": "yealm_count", "form": "heatmap", "bars": 144}
           xLabel=rick_id  yLabel=coat_style  title="Yealm count mean by rick id"
    "heat map of yealm_count by ridge_pattern and reed_source"
        -> {"x": "rick_id", "y": "yealm_count", "form": "heatmap", "bars": 144}
           xLabel=rick_id  yLabel=coat_style  title="Yealm count mean by rick id"

  Identical. Neither of the two columns the user named appears on either axis.
  The engine gets it right and is not asked:
      mentions_in_order("... by reed_source and ridge_pattern") ->
          ['yealm_count', 'reed_source', 'ridge_pattern']
      mentions_in_order("... by ridge_pattern and reed_source") ->
          ['yealm_count', 'ridge_pattern', 'reed_source']

  Same in LAPIDARY: "heat map of carat_weight by polisher and wheel_grit"
  -> x=stone_id, title "Carat weight mean by stone id".

Smallest failing behavior:
  api/projects.py, the `elif chart_form == "heatmap"` branch:
      categorical = [c for c in _column_names(profile) if ...]
      x_col, series_col = categorical[0], categorical[1]
  `_column_names(profile)` is dataset order. `mentions_in_order` is imported in
  the same file and used three lines of code away, in the scatter branch.

Real-user equivalent:
  "Heat map of yealm_count by reed_source and ridge_pattern." The user gets a
  144-cell grid of an ID column against a column they never mentioned, titled
  "Yealm count mean by rick id", filed as a step with
  `groundingKind: "result_block"` — grounded evidence for a picture of the
  wrong two variables.

Why this matters:
  This is BUILD_VIZ's own headline defect — "`_mentioned_column` returned
  `candidates[0]` in profile column order" — alive in a branch the fix did not
  visit, in a domain it never saw. Its ledger says the rule "replaced THREE
  independent copies"; there were four. The two-domain rule caught the
  ordering defect once; a four-copy rule needs the copies counted, and
  PHILATELY and SCRIPTORIUM did not exercise a heatmap.

Not allowed fixes:
  Must not hardcode rick_id, reed_source, ridge_pattern, thatch, lapidary, or
  "skip ID-looking columns". Must not fix only the heatmap branch — the finding
  is that a fourth copy existed, so whatever lands must make a fifth copy
  impossible or must name where the copies are.
```

## V2 — `MENTIONS_A_CHART` IS WIDE, AND IT IS ALSO STICKY

```
Failure:
  Two doors, both confirmed. (a) 15 of 16 ordinary analyst questions that want
  prose take the deterministic chart path. (b) The route's gate reads the JOIN
  of this turn and the last four, so ONE chart word anywhere in the last four
  user turns sends every subsequent turn down the chart path regardless of what
  it says.

Layer:
  capability routing

Trace evidence:
  (a) `visualization.MENTIONS_A_CHART.search`, executed, 16 sentences written
  as a user would type them. 15 matched. The worst, in order:
      "explain the growth in one paragraph, no visuals please"   -> growth
      "how many rows have a negative growth value?"              -> growth
      "the growth column is null for 40 rows - is that expected?"-> growth
      "map each SKU to its warehouse and count the duplicates"   -> map
      "can you map the customer ids to the account names?"       -> map
      "which columns map onto the finance ledger?"               -> map
      "what is our view on the Q3 shortfall?"                    -> view
      "give me a high level view in plain English"               -> view
      "is there a growth trend in churn, yes or no?"             -> growth
  The only one of the sixteen that did NOT match was "does the roadmap line up
  with the numbers?", and it survives by luck — `roadmap` is one word, so `\b`
  saves it. **"no visuals please" is the finding**: the sentence contains an
  explicit refusal of a chart and still routes to the chart builder.

  (b) With prior = "bar chart of carat_weight by rough_origin":
      current_has_chart_word=False  route_gate_fires=True
          "how many stones came from Ratnapura?"
      current_has_chart_word=False  route_gate_fires=True
          "is that difference statistically significant?"
      current_has_chart_word=False  route_gate_fires=True
          "no, I meant something else entirely - what is the median girdle_mm?"

Smallest failing behavior:
  api/projects.py:2024
      if not _CHART_WORDS.search(message or "") and not _CHART_WORDS.search(intent_text or ""):
          return None
  with `intent_text = prior_text + message`. BUILD_VIZ split the blob so that
  CHOICES read this turn first — but the gate deciding whether this is a chart
  turn at all still reads the blob, which is the same defect one level up.

Real-user equivalent:
  Ask for one chart, then ask three follow-up questions in prose. All three are
  answered with a chart, including "no, I meant something else entirely".

Why this matters:
  BUILD_VIZ §7 names the width and leaves it, arguing the trade is unmeasured.
  The stickiness is NOT named, and it is the larger door: width needs the user
  to type `map`/`view`/`growth`, stickiness needs them to have typed `chart`
  once in the last four turns and then never fires off.

Not allowed fixes:
  Must not trim the regex to whichever of `map`/`view`/`growth` these sixteen
  sentences happened to hit — that is tuning against my fixture. Must not add a
  "no visuals please" negation list. Must not narrow it by asking the model
  whether the user wants a chart without measuring what the model costs here.
```

## V3 — THE PRECEDENCE RULE HOLDS, AND THAT IS WHY THE CONSTRAINT FOLLOW-UP IS WRONG

This is the adjacent test the brief asked for: **does precedence hold for a
follow-up that changes a constraint with no chart in it at all?** It fires
exactly as designed and produces a wrong chart in 4 of 4 realistic phrasings.

```
Failure:
  A follow-up that constrains rather than chooses is read as a choice. The
  column named inside a filter clause wins the `current_explicit` slot and
  becomes the plotted column; the threshold is discarded. Where the follow-up
  names no column, it is a silent no-op that redraws the previous chart
  byte-for-byte.

Layer:
  objective understanding (primary) · tool args (secondary)

Trace evidence:
  Domain MARQUETRY (0 ledger hits), live route, tmpdir workspace. Columns
  `packet_id, workshop, timber, sheet_count, blade_gauge, waste_pct`.
      turn 1  "bar chart of sheet_count by workshop"
              -> x=workshop y=sheet_count grouped-bar, 3 bars
                 Attic 33.80 | Longbench 31.82 | Southwing 32.92

    "now only where blade_gauge is above 0.8"
        resolve_form   -> ('grouped-bar', 'prior_explicit')      correct
        resolve_mention-> ('blade_gauge', 'current_explicit')    correct, and fatal
        -> title "Blade gauge mean by workshop"
           Attic 0.8446 | Longbench 0.8342 | Southwing 0.7728
        The user asked to FILTER on blade_gauge > 0.8 and got a chart OF
        blade_gauge, unfiltered — Southwing's 0.7728 is below the threshold
        they just set, which is the proof the filter never ran.

    "actually only the walnut packets"
        resolve_mention-> ('packet_id', 'current_explicit')
        -> title "Sheet count mean by packet id", 12 bars, one per packet:
           M0006 8.0 | M0010 56.0 | M0011 59.0 | ...
        "packets" matched the column `packet_id` through `_terms_for`'s
        four-character word-part rule.

    "drop Southwing from that"     -> byte-identical to turn 1, Southwing still
                                      in it. Silent no-op.
    "exclude anything under 10 sheets" -> byte-identical to turn 1. Silent no-op.

  4 of 4. Two wrong charts, two silent no-ops. None of the four contains a
  chart word; all four reached the chart path through the sticky gate (V2b).

Smallest failing behavior:
  `resolve_mention(current, prior, names)` answers "which field did this text
  name" and has no way to answer "did it name it as the thing to plot or as the
  thing to filter on". BUILD_VIZ's own invariant says "what the user CHOOSES
  resolves against this turn first; what the user CONSTRAINS reads both" — but
  nothing in the module or the route distinguishes choose from constrain, so
  every mention is treated as a choice and getting precedence RIGHT is what
  makes the constraint case wrong.

Real-user equivalent:
  The second half of every charting conversation. "Now only the ones above 0.8."
  "Drop that region." "Just the walnut ones." The user watches the chart change
  to something they did not ask for, or not change at all while the harness
  says Done.

Why this matters:
  The fix was proved on follow-ups that CHOOSE (a different column, a different
  form) and its ledger is explicit that the two-string split "is what the
  precedence rule actually needs". It is what CHOICE needs. Constraint
  follow-ups are the other half of the same conversation and the rule inverts
  on them.

Not allowed fixes:
  Must not hardcode marquetry, blade_gauge, packet_id, workshop, or the words
  "only"/"drop"/"exclude"/"above". Must not lower `_terms_for`'s four-character
  floor to stop "packets" matching `packet_id` — the floor is shared with
  objective's `_DISTINCTIVE_CHARS` and this fixture is not a reason to move it.
  Must not add a filter parser to the chart route without a measurement of how
  often a chart follow-up constrains.
```

## V4 — NOTHING VALIDATES DATA AGAINST FORM (CONFIRMED), AND WHAT A USER SEES

```
Failure:
  Confirmed as BUILD_VIZ §7 names it. A scatter over a three-value column, a
  line over an unordered nominal category and a heatmap over a wide grid all
  render, with a correct-sounding title, filed as grounded evidence.

Layer:
  composition (primary) · UX (secondary)

Trace evidence:
  Domain LAPIDARY (0 ledger hits), 600 rows, live route.
    "scatter plot of cut_grade against carat_weight"
        -> x=cut_grade (3 distinct values: 1, 2, 3), y=carat_weight,
           200 points, title "carat weight by cut grade"
        A user sees three vertical stripes of dots and a scatter plot's
        implicit promise of a relationship between two continuous quantities.
    "line chart of carat_weight by dop_station"
        -> form=line, 8 groups, title "Carat weight mean by dop station"
        dop_station is a nominal bench id, sorted alphabetically. A user sees a
        trend line over a category that has no order, so the slope between S03
        and S04 is an artefact of the alphabet.
    "heat map of carat_weight by polisher and wheel_grit"
        -> 144 cells over x=stone_id (600 unique ids) — the V1 defect and the
           form defect in the same picture.

  On all three, `formRequested` is absent, which is correct: nothing was
  downgraded. The renderer drew exactly what was asked for, and what was asked
  for does not fit the data.

Smallest failing behavior:
  `render_form(requested, supported)` asks whether the FORM is drawable. No
  path asks whether the COLUMN is drawable in that form: no distinct-count
  test before scatter, no ordered-axis test before line, no cardinality test
  before heatmap.

Real-user equivalent:
  Any user who names a form they half-remember. The harness never says "that
  column has three values, a bar chart would show this better" — it draws it
  and titles it as a measurement.

Why this matters:
  The ledger says this "wants its own frequency measurement first". This is not
  a frequency claim; it is the confirmation the ledger asked for, plus the
  observation that the output is filed with `groundingKind: "result_block"`,
  so a misleading picture enters the evidence record on the same footing as a
  measured one.

Not allowed fixes:
  Must not hardcode a distinct-count threshold tuned to cut_grade's three
  values. Must not refuse the form — a user who asks for a scatter and gets a
  refusal is worse off than one who gets a scatter with a note.
```

## WHAT I TRIED THAT DID **NOT** BREAK — FIX 2

* The ordering fix itself, re-derived at HEAD and in a fresh domain: correct in
  `mentions_in_order`, `first_mentioned`, `resolve_mention`, and in the scatter
  branch that BUILD_VIZ converted (both transpositions produce the right axes).
* `resolve_form` precedence over four constraint follow-ups: `prior_explicit`
  4 of 4, never a hint, never the bare default. The form half of the invariant
  holds everywhere I put it.
* `render_form`'s `formRequested` stayed ABSENT on all nine live chart calls
  where nothing was lost, including the three misfitting forms in V4 — the "no
  bytes when silent" property the ledger claims is real.
* Three control sentences that SHOULD chart all charted.

---

## THE LOOP'S OWN CHALLENGE QUESTIONS, ANSWERED FOR BOTH

**Would this help if the benchmark disappeared?** Both: yes. Neither touches a
benchmark path. The continuity fix improved a two-turn conversation about
curling ice; the ordering fix is visible in a thatching register.

**Does it hardcode dataset names, column names, benchmark IDs, expected
answers?** Neither does. Re-read at HEAD: `objective.continuity_context` is a
pure function of a list of strings with no lexicon, no month names and no
follow-up detector; `visualization` holds form names and a four-character word
rule and no dataset vocabulary. `MENTIONS_A_CHART` contains `map`, `view` and
`growth`, which is over-broad English, not a hardcoded dataset.

**Can a normal user benefit?** Both: yes, and both measured on invented
domains, not on DABstep or BLADE.

**Does the failure SHAPE recur in a domain the fix never saw?** **Yes, for
both, and that is the verdict.** FIX 1's shape — a requirement the user stated
is silently absent from the contract, which still reports `parsed: true` —
recurs in BASKETRY through the fix's own 400-character clip, and in FLETCHING
through the answer reference. FIX 2's shape — a field resolved in dataset order
rather than the order of the words — recurs in THATCH and LAPIDARY in the
heatmap branch, the fourth copy of a rule the ledger said had three.

---

## SPEND AND HONESTY NOTES

* 6 curling run-units through the real driver (real store, +6 runs), 21 real
  `objective.parse` calls through the production line (tmpdir store), 9 live
  `_direct_chart_step` calls (tmpdir store), 1 PONG probe. All
  `openai/gpt-oss-20b`, real, is_mock False.
* **No timeout was reported as a result.** No call hit the 195 s wall; slowest
  single `parse` 21.3 s, slowest run-unit ~2 min.
* Every failure I report is replicated: 3 replicates for each `parse` probe,
  3 for the curling rerun, 2 phrasings for the heatmap transposition, 4
  phrasings for the constraint follow-ups, 16 sentences for the chart gate.
  The one place I had a single observation — the depth chain — I report as
  **did not break** rather than dressing it up.
* Nothing was tuned until it failed. The BASKETRY ask was written once, at 500
  characters, before I knew whether it would clip. The sixteen chart sentences
  were written in one pass before any was tested; 15 matched, and I report the
  one that did not.
* No `git stash`, no `checkout --`, no `restore`. `app/` and `tests/` carry no
  edit of mine: my only additions to the tree are the six
  `scripts/benchmarks/field_f02-curl-*_run.json` artifacts and this file.
* I did not run the test suites. Two Architects hold `agent_loop.py`,
  `recovery.py`, `distill.py` and `antihallucination.py` uncommitted, so a red
  I found could not be attributed by identity without reading their work in
  progress, and the brief's own rule is not to report a red another agent
  moved. Both verdicts rest on code proven byte-identical to its fix commit,
  which is why they survive the moving tree.
