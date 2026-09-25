# FIELD_03 — AGENT 1, FIELD SCIENTIST (2026-09-25). Round 3.

Evidence only. No fixes proposed; `app/` and `tests/` untouched by me.

## HEADLINE — PART 1, THE STEP-REF UPTAKE RATE

    7 fresh instrumented run-units, 2 domains, real model
      model turns                                    58
      turns that CARRIED a step-ref block            33  (57%)
      distinct refs advertised to the model          13
      filed steps                                    51
      STEP-REF UPTAKE                                 0  =  0.0%
      distill.resolve() calls                         0

**It is still zero, and this time the route provably worked.** All 13 advertised
refs resolve against the store (executed, per run id). So 0% is not a broken
route; it is a named, correct, free route that no run took in 58 turns.

## VERDICTS, ONE WORD EACH

    F2   gate, `withdrawn`            HOLDS    (on its named set; one class it strands)
    F3   gate, partial                NARROW   (residue re-derived, worse shape than stated)
    F4   the cut announcement         NARROW   (fires correctly; its advice fits no firing tool)
    F5a  paging guard                 NARROW   (over-refuses multibyte, proved)
    F5b  `read_file` fetches the cap   REFUTED  (regressed the marker it exists to emit)
    F6   the step-ref route           HOLDS    (built exactly as claimed; uptake 0.0%)
    F7   refused turns recorded       NARROW   (a refused finish now clears coverage slots)
    F8   `NOT_RUN`                    HOLDS    (nesting gone at 3 refusals; 2 new opportunities found)
    clip `continuity_context` elide   NARROW   (6/6 separation, failure moved not removed)

---

## PROVENANCE

- Tree `C:\Users\Admin\Desktop\Onkar\Labryn\backend`. The brief named HEAD
  `2bc9cd1`; **HEAD moved under me five times**, to `3509bc9`, `430cff4` and finally
  `dc809c0` (a roadmap commit, no code). Every measurement below names the
  tree it ran on.
  Commits that landed mid-round: `661ca5c`, `d18220d`, `15cc2f1` (viz),
  **`3509bc9` "Touched is not measured"** — which is BUILD_GATE2's F1b patch,
  taken verbatim by `agent_loop.py`'s owner — and `430cff4` (BUILD_VIZ2).
- **Which runs straddle the Architects' edits.** All 7 Part-1 run-units ran
  between 11:02 and 11:31; the commits land 11:06–11:31. The measured path is
  provably untouched across the whole range:

        git diff --stat 2bc9cd1 HEAD -- app/engines/distill.py        -> EMPTY
        git diff 2bc9cd1 HEAD -- app/engines/agent_loop.py | wc -l    -> 49 lines
        ...of which lines matching distill|step-|read_file|
           observation_cap|_refused_turn                              -> 0

  So Part 1, F4, F5 and F8 are unaffected by the straddle. **F7's coverage
  finding is pinned to `3509bc9`/`430cff4`, not to `2bc9cd1`**, and that is
  stated in the finding because it only exists at the newer tree.
- Model: **real, verified BEFORE `describe_active_model()`** —
  `invoke("Reply with exactly the word: PONG")` -> `'PONG'` in **4.88 s**, then
  `{'provider':'openrouter','model':'openai/gpt-oss-20b','is_mock':False,
  'reason':'ok','max_input_tokens':131072,'capability_provenance':'observed'}`.
  Every filed run records `is_mock=False`.
- **The 195 s wall fired on 5 of 7 run-units (71%)**, against the brief's 29%.
  Reported rather than hidden: three run-units were launched in parallel, which
  plausibly inflates it — but `lp-r1` ran **alone** and hit it too, so
  contention is not the whole cause. Stops: 5 `model_unavailable*`, 2
  `uncertified`. A timeout is not a result, so nothing below rests on a step
  count; the block/uptake counts are cumulative over the turns that did run.
- Store, `sqlite3.connect(f"file:{db}?mode=ro", uri=True)`:

        table         before   after
        runs             127     136
        run_nodes       2821    3422
        run_edges       4074    5066
        projects         104     111
        steps            170     235
        mem              167     234
        socratic          17      17
        findings           4       4
        gate_results       4       4

  +9 runs = my 7 Part-1 run-units + the two DABstep re-runs. All mine.
- **I overwrote two gitignored artifacts**: `scripts/benchmarks/dabstep_1871_run.json`
  and `dabstep_70_run.json`, by re-running those tasks as the brief asked.
  Neither is tracked (`git show HEAD:...` -> no such path) so no tracked corpus
  moved, but FIELD_01's F7 scan measured those two files and they are now the
  fresh runs. Recorded so nobody re-derives F7's old numbers from them.
- **No `git stash`, no `checkout --`, no `restore`.** I committed nothing.
- Evidence scripts left in `backend/` (untracked, named by every finding):
  `f03_run.py` (observer-only driver), `f03_corpus.py`, `f03_six.py`, `f03_f3.py`,
  `f03_f4.py`, `f03_f5.py`, `f03_f7.py`, `f03_f8.py`, `f03_clip*.py`,
  `f03_part1.py`, `f03_part3.py`, `f03_uptake.py`.
- **Domains.** Grepped `ledgers/*.md`, `app/`, `tests/`, `scripts/` first.
  Used, 0 hits each: **letterpress, horology, icehouse, herbarium, tramway,
  dyehouse**. Rejected AFTER the grep because already spent: tannery (10),
  sawmill (8), falconry (8), oyster (6). `forme` rejected by hand (19 substring
  hits) and replaced with `quoin`/`em_quads`. `oast` rejected by hand — it
  shares the kiln vocabulary of limekiln, spent. None shares a noun with
  curling, kayak, dovecote, philately, scriptorium, observatory, farriery,
  basketry, lapidary, marquetry, thatch, cidery, fletching, limekiln, puppetry,
  windmill, lamproom, apiary, millinery, ropewalk, quarry, saltern, chandlery,
  glassblowing, cooperage, bellfoundry, funicular or orrery.

---

# PART 1 — DOES A RUN EVER USE A STEP REF?

## THE DESIGN

Two tasks that force an eviction: a wide CSV profiled early (a
`profile_dataset` observation is the only tool in the corpus that has ever hit
the cap), then a three-part question whose last part needs a whole-file fact
from that first profile. LETTERPRESS (`press_log.csv`, 240 rows, 9 columns) and
HOROLOGY (`service_book.csv`, 240 rows, 9 columns). Driver `f03_run.py` wraps
`distill.distil_history` and `distill.resolve` to RECORD what they returned and
calls straight through — an observer, not a change.

## THE MEASUREMENT

    run    turns  blkTurns  refs  resolve  UPTAKE  steps  stop
    ho-r1     11         8     3        0       0     10  model_unavailable_partial
    ho-r2      7         0     0        0       0      6  model_unavailable
    ho-r3      9         6     2        0       0      8  uncertified
    ho-r4      3         0     0        0       0      2  model_unavailable
    lp-r1      6         3     2        0       0      5  model_unavailable_partial
    lp-r2     11         8     4        0       0     10  uncertified
    lp-r3     11         8     2        0       0     10  model_unavailable_partial

    model turns 58   turns carrying a block 33 (57%)   refs advertised 13
    filed steps 51   STEP-REF UPTAKE 0 = 0.0%          resolve() calls 0

**The spread the brief warned about is the dominant feature.** `blkTurns` runs
0..8 across seven replicates of two tasks — two run-units never evicted anything
at all (both went straight to `run_python`, whose 49 recorded observations max
out at 2,068 characters, below `MIN_CHARS`). Three runs would have given any
answer between "the route is on screen most turns" and "the route never
appears". That is why this needed seven.

## AND THE WIDER RECORD, RE-DERIVED

    artifacts (55 run-units)            348 steps    53 read_file    step-refs 0
    store run_nodes                    3,290 rows                    step-refs 0
    store steps table                    219 rows                    step-refs 0
    workspace evidence files             285 files                   step-refs 0
    my 7 fresh instrumented run-units     51 steps                   step-refs 0
    the two fresh DABstep re-runs         26 steps                   step-refs 0

## I CORRECTED MYSELF HERE, AND THE CORRECTION MATTERS

I first read `run_graph.record_agent_step`'s own comment — *"a script-driven run
still leaves `steps` empty"* — plus the fact that `distil_history` has an
in-memory resolver fallback while `read_file`'s branch calls `distill.resolve`
(store only), and concluded F6 advertised a route that could not be taken.
**Executed, that is false.** Every one of my seven runs has store step rows
(10, 3, 5, 2, 5, 6, 6), and all 13 advertised refs resolve:

    ho-r1 loop-6acf46e935  store rows 10  refs 3  would RESOLVE: all True
    lp-r2 loop-87c64471db  store rows  6  refs 4  would RESOLVE: all True
    ...

The comment is stale; the writer works. **So the zero is clean: the route is
named at the right moment, in the right shape, and it resolves — and no model
took it in 58 turns.**

One durability caveat that IS real: corpus-wide, **42 of 136 runs have any row
in `steps`**. The 94 without are historical, and for those a ref printed in a
resumed run or a partial report would not resolve. Not a defect introduced by
F6; a limit on how far back the route reaches.

```
Failure:
  The step-ref route is advertised at the moment it is useful, in the exact
  JSON to emit, at zero preamble cost, and resolves correctly — and is taken
  0 times in 58 model turns across 7 run-units and 2 domains, 33 of which
  turns carried the advertisement.

Layer:
  capability routing

Trace evidence:
  f03_runs/*.json. 13 distinct refs advertised, e.g. lp-r2's
  ['step-0:profile_dataset','step-1:transform_data','step-2:transform_data',
   'step-3:transform_data']. RESOLVE_CALLS = [] on every run.
  ho-r1 BLOCKS_PER_TURN shows 'step-0:profile_dataset' present on turns 4
  through 11 inclusive; the run re-derived from `press_log.csv`/
  `service_book.csv` with fresh run_python each time instead.

Smallest failing behavior:
  A block naming `{"tool":"read_file","path":"step-0:profile_dataset"}` is in
  the prompt on turn 4 and every turn after. The model's next action is a
  run_python that recomputes what that observation held.

Real-user equivalent:
  A long session where the opening profile scrolls out. The user pays for the
  same measurement three times and risks the cut each time.

Why this matters:
  BUILD_UNITS' acceptance was explicitly partial — "that a model then takes it
  ... is a measurement for AGENT 1 over more runs than three." Seven runs, and
  the answer is no. This is the loop's own measured lesson a third time: told
  a route, the model does not take it. `delivered` learned it (told a
  signature, three runs wrote arguments into the path), `_paging` learned it
  (a harness beats advice). F6 is the same lesson refused one more time — and
  unlike those two, F6 is advice, not a harness.

Not allowed fixes:
  Must not hardcode profile_dataset, a tool list or a figure. Must not raise
  the block's prominence by spending preamble — headroom is 36 tokens. Must
  not make the harness fetch the observation ON the model's behalf without
  first measuring whether the run wanted it; one route taken zero times is not
  evidence that taking it automatically is right.
```

---

# PART 2 — THE ROUND'S FIXES

## F2 — the gate, `withdrawn`. **HOLDS**

Re-derived independently over 247 (answer, ledger) pairs rebuilt from
`workspace/*/{evidence,findings}.labrynn`:

    the six named runs, recorded certifiable=True -> LIVE certifiable=False
      blade-hurricane  dab-batch-1464  field-c2-refuse
      field-paper-local  field-unanswerable  proj-4341f933
    field-t4h   recorded True -> LIVE True, confidence 1.0   CONFIRMED UNCHANGED
    corpus live certifiable 68 (BUILD_GATE2 predicted 74 -> 68)

**I hunted the honest abandonment that should certify and now cannot, and the
six are not it** — every one of them establishes nothing. Printed in full: each
carries exactly one or two verdicts, all `causal`/`absence`, no figure, no
measurement. The trade BUILD_GATE2 describes is the trade that happened.

**But the hunt found the class, one layer down.**

```
Failure:
  The commonest correct refusal in analytics — "I cannot answer because column
  X does not exist" — is now structurally uncertifiable. Its causal clause is
  withdrawn (F2, correctly), and its absence clause ABSTAINS by design even
  when the run profiled the entire file and the absence is decidable.

Layer:
  verification

Trace evidence:
  field-c2-refuse, live, executed:
    answer "Cannot identify underperforming sales reps because the data does
            not contain a sales_rep column."
    causal  'because'    GROUNDED      (withdrawn -> no longer certifies)
    absence 'sales_rep'  UNVERIFIABLE  reason, verbatim:
       "'sales_rep' is not among the 3 column(s) this run profiled
        (month, region, revenue_eur) - which refutes no absence, it only
        fails to find one"
  The ledger holds a COMPLETE profile: rowCount 6, columnCount 3, and
  revenue.csv is the only file in the workspace. The absence is decidable and
  the gate declines to decide it.
  Corpus: 251 answers, 56 carry an absence claim, 56 of 56 have EVERY absence
  claim UNVERIFIABLE, and 13 of those now certify nothing while nothing blocks.

Smallest failing behavior:
  `_judge_absence` treats "not in the profiled columns" as evidence of nothing.
  That is right when the run profiled one of six files. It is the same verdict
  when the run profiled the only file there is.

Real-user equivalent:
  "Which sales rep is underperforming?" against an export that has no rep
  column. The product answers correctly and the badge says it established
  nothing — the same badge a run that measured nothing at all would get.

Why this matters:
  BUILD_GATE2's Q2 says "what it newly refuses is exactly one thing: a text
  whose only traced claim is one the writer withdrew." Measured, it refuses
  one thing MORE: every refusal whose other claim is an absence, because that
  claim can never be grounded. 13 runs. This is F2's stated risk direction
  arriving through a door F2 did not look at.

Not allowed fixes:
  Must not hardcode sales_rep, revenue.csv or a column-name list. Must not
  ground an absence merely because the profile is short — the abstention is
  correct whenever the run has not seen everything. Must not certify on
  `stopped_reason`; that is the field F2 correctly says is not the badge.
```

## F3 — the gate, partial. **NARROW**

Residue re-derived, and it reproduces:

    partial-report run-units                44   (BUILD_GATE2: 43)
    carrying blocking claims                36   (BUILD_GATE2: 35)
    commonest blocking survivor   temporal '2023'  22 claims
    others: universal 'all' 6, superlative 'highest' 3, 'Eggnest' 3

The one-run difference is my own fresh runs entering the corpus. **Confirmed.**

```
Failure:
  17 of 44 partial-report run-units (39%) are stamped safe=False,
  confidence=0.0 on nothing whatsoever except a bare four-digit year read out
  of a profile row — and the text being judged is the HARNESS's own
  deterministic report, which says so in its first paragraph.

Layer:
  verification · UX

Trace evidence:
  Executed over the corpus. Every blocking verdict on these 17 is
  temporal '2023', nothing else:
    dab-batch-1681  budget_partial            safe=False conf=0.0 blocking=['2023']
    dab-batch-1861  budget_partial            safe=False conf=0.0 blocking=['2023']
    dab-batch-2644  budget_partial            safe=False conf=0.0 blocking=['2023']
    dab-batch-5     model_unavailable_partial safe=False conf=0.0 blocking=['2023']
  and the text it judged, verbatim:
    "PARTIAL RESULT - 1 measuring step(s) (profile_dataset) and no conclusion:
     the run stopped at budget_exhausted first.
     Everything below was MEASURED by the harness while the run was executing.
     It is not the agent's interpretation of those measurements, because the
     agent never got to write one."

Smallest failing behavior:
  `_SENTENCE_RE` splits on newlines, so a table row IS a sentence; the row
  names a column `year`; the structural temporal net reads the cell `2023` as
  a claim of change over time. Nothing in it was written as prose.

Real-user equivalent:
  An analyst's long job times out. The product shows the four things it did
  manage to measure and labels its own measurements unsafe at confidence zero.
  The user's rational move is to distrust the numbers — which are the only
  true things on the page.

Why this matters:
  BUILD_GATE2 shipped F3 honestly as partial and pinned a test so nobody reads
  it as done. This is the measurement it asked for: the residue is not a long
  tail of assorted survivors, it is ONE shape in 39% of partial reports, and
  in all 17 it is the SOLE reason the report is condemned.

Not allowed fixes:
  Must not suppress `*_partial`, must not take an author parameter, must not
  banner-match — BUILD_GATE2 forbids all three and is right. Must not stop
  extracting years; a year in prose is a real temporal claim. Must not special
  case the literal 2023.
```

## F4 — the cut announcement. **NARROW**

Executed at the live window with the keyword `cap` (my first probe passed it
positionally into `start` and measured the 6,000-floor case; re-run correctly):

    observation_cap(131072) = 28,835
    delivered('x'*6000, 'profile_dataset', cap=28835) -> 6,215  announced=True
    delivered('x'*6000, 'run_python',      cap=28835) -> 6,215  announced=True
    delivered('x'*6000, 'read_file',       cap=28835) -> 6,000  announced=False
    5,999 -> not announced          6,001 -> not announced

**It fires at the live window, which it provably could not before. The
acceptance is met.** And the risk the brief asked about does not occur:

    self-capping observations in the recorded artifacts        208
    landing on EXACTLY 6,000                                    18  (8.7%)
    of those, tool = profile_dataset                         18/18
    per-tool ceilings actually reached:
      profile_dataset  n=44 max=6000   inspect_rows   n=13 max=4789
      run_python       n=49 max=2068   transform_data n=49 max=3018
      test_hypothesis  n=16 max=4667   rank_signals   n=9  max=2872
      read_document    n=6  max=2897   screen_leakage n=22 max=920
      read_page        n=0

A `profile_dataset` of a real dataset is never naturally 6,000 characters, so
all 18 are true positives and **0 false positives in 208**.

```
Failure:
  The announcement is correct on 18 of 18 firings, and the remedy it prints is
  unavailable on the only tool that has ever fired it.

Layer:
  UX · recovery

Trace evidence:
  The note, verbatim, executed:
    "[CUT: this tool capped its own output at 6,000 characters. The rest was
     not returned and no offset brings it back. Ask for less, or have the work
     write its full output to a file and read that file back in pieces.]"
  18 of 18 firings are profile_dataset. Its arguments across all 44 recorded
  calls: Counter({('path',): 44}). There is no parameter to ask for less with,
  and no parameter to make it write its output to a file.
  The tool the note's advice DOES fit, run_python, has a recorded ceiling of
  2,068 characters — 33% of the cap — and has never fired this branch.

Smallest failing behavior:
  One note for nine tools. Eight of them can honour it; the ninth is the only
  one that triggers it.

Real-user equivalent:
  "Profile this 60-column export." The agent is told, truthfully, that it saw
  6,000 of N characters, and then told to do two things neither of which the
  tool permits. Its options are to guess at the missing columns or to spend a
  step discovering the advice is dead.

Why this matters:
  FIELD_01 F4's motivating story was "a script prints 40 KB of diagnostics" —
  and measured, run_python has never come near the cap. The fix is right; its
  justification named the wrong tool, and the note inherited that tool's
  affordances.

Not allowed fixes:
  Must not name profile_dataset in the note (that is a tool list). Must not
  raise the cap to make it go away — BUILD_UNITS' own open finding 1 says that
  needs its own round and its own double judge.
```

## F5 — the paging guard. **NARROW** / the fetch change. **REFUTED**

### F5a, the guard: the multibyte over-statement is real and is not marginal

A DYEHOUSE ledger exported by a Japanese supplier — an ordinary shape, not a
stunt. 52,043 characters, 95,563 bytes, 1.84 bytes/character.

    page (CHARACTERS)                    28,835
    budget  3 pages                      86,505 CHARACTERS
    guard compares st_size in BYTES      95,563 > 86,505  -> REFUSED on page 0
    REAL read_file, executed:
      page 1: chars=28,876 truncated=True
      page 2: chars=23,167 truncated=False
      => the file FINISHES in 2 pages. The budget is 3.
    ASCII control, IDENTICAL character count (52,043), 52,043 bytes -> ALLOWED

And `workspace_tools.read_file` says the unit itself: `fh.read(max_bytes)` on a
text handle, with its own comment — *"`size` is BYTES from stat() and `content`
is CHARACTERS"*. So a page is characters and the threshold is bytes.

```
Failure:
  A queryable file is refused on page zero with a message asserting it "would
  take more than 3 reads". It takes 2. The discriminator is the alphabet, not
  the size: the same file in ASCII, same character count, is allowed.

Layer:
  tool args (unit) · UX

Trace evidence:
  f03_f5.py, real AgentLoop._paging_instead_of_querying and real
  workspace_tools.read_file; the only stand-in is `self`.
    st_size seen by the guard: 95,563
    GUARD ON PAGE ZERO -> REFUSED
    "REFUSED. dye_lots.csv is too large to read through this window: paging it
     would take more than 3 reads..."
    pages actually required: 2
    ascii control, 52,043 bytes -> ALLOWED

Smallest failing behavior:
  `unreadable = self._bytes_on_disk(path) > _PAGES_BEFORE_A_SCRIPT *
  observation_cap(window)` — left side bytes, right side characters.

Real-user equivalent:
  Any CSV with Japanese, Chinese, Korean, Greek, Cyrillic, Hebrew, Arabic or
  Thai text; or a European export carrying euro signs and accents. Such a file
  is refused at roughly 54% of the size an English one is allowed, and told a
  false fact about itself.

Why this matters:
  BUILD_UNITS priced this risk as "a file within one page of the boundary is
  not the case that kills runs". This file is a FULL PAGE INSIDE the budget and
  is refused, because the over-statement is a 1.84x multiplier, not a margin.
  The refusal is not a soft nudge: it happens before the first read and the run
  never sees the file.

Not allowed fixes:
  Must not name an encoding, a language or a suffix. Must not read the file to
  count its characters — that spends the page the guard exists to save. Must
  not delete the size branch; the 23 MB payments.csv case it was built for is
  real and I re-confirmed it fires there.
```

### F5b, the fetch: **REFUTED**, and it regressed the marker `delivered` exists for

BUILD_UNITS' acceptance: *"The DELIVERED bytes are identical either way ... the
cut marker still names the exact next offset. What changes is only what was
never needed."* Executed both ways, one file, one process:

```
Failure:
  After F5, the cut marker tells the model the file is the size of one page.
  The delivered bytes are indeed identical; the DENOMINATOR in the marker is
  not, and the marker is the entire product of this function.

Layer:
  objective understanding · UX

Trace evidence:
  A 140,579-character handbook.md, executed at cap=28,835:
    BEFORE F5 (fetch = MAX_READ_BYTES):
      "[CUT: you were shown 28,607 of 140,579 characters. ..."
    AFTER  F5 (fetch = observation_cap):
      "[CUT: you were shown 28,608 of  28,877 characters. ..."
  and on the 52,043-character dye_lots_ascii.csv:
      BEFORE: "28,601 of 52,043"     AFTER: "28,601 of 28,876"
  Why it is now GUARANTEED rather than occasional: the reader appends
  "... [TRUNCATED at 28835 bytes of 52043]" (41 chars) AFTER reading exactly
  `cap` characters, so content is ALWAYS cap+41 on a truncated read, ALWAYS
  exceeds limit=cap, and `delivered` ALWAYS cuts the reader's marker off. The
  one line that carried the true file size is destroyed on every paged read.
  Production parity confirmed: agent_loop.py:6752 calls
  `delivered(step.observation, tool, offset, path,
             cap=observation_cap(self._window_tokens()))` — exactly my probe.

Smallest failing behavior:
  Two truncation vocabularies, one survives, and after F5 the survivor is the
  one that only knows about the fetch.

Real-user equivalent:
  "Summarise this 300-page handbook." The agent reads page one, is told it has
  seen 99.1% of the document, and writes the summary. It has seen 20%.

Why this matters:
  This is DABstep 2697 — the incident quoted in `delivered`'s own docstring as
  the reason the marker exists — recreated from the opposite side. There the
  model knew bytes were missing and spent five steps chasing them; here it will
  not chase them, because the harness has told it there are none. The docstring
  is the specification: "a silent truncation makes the agent reason about a
  file it only partly saw and never know it." BUILD_UNITS' own open finding 4
  called this collision "luck, not design". Measured, it is not luck: it is
  certain, on every truncated read, and F5 is what made it certain.

Not allowed fixes:
  Must not revert the fetch — reading 200,045 to deliver 28,604 was real waste
  and the budget deaths it caused are gone (below). Must not hardcode 41 or the
  marker's text.
```

### F5, the honest question: **does the budget death stop? YES.**

Both tasks re-run, 25 steps, real model:

    dabstep_1871   was: index gap at step 3, died of budget
                   now: stopped=finished, 16 steps, indices 0..15 contiguous
    dabstep_70     was: budget_partial
                   now: stopped=schema_failure_partial, 10 steps, 0..9 contiguous

**And the mechanism is visible, not just the stop reason.** dabstep_1871 step 1
is the new `PagingInsteadOfQuerying` refusal on `fees.json`, whose tail names
`search_files(regex, glob)` — and **step 4 is
`search_files(regex='"ID"\s*:\s*384', glob='data/fees.json')`**. The run took
the route the refusal named and went on to finish. (Its answer, -147.238546
against a gold of -0.948103, is wrong; that is not this fix's question.)

## F6 — the step-ref route. **HOLDS** — see Part 1.

Built exactly as the ledger claims: the call is named, at the decision point,
in emit-able JSON, at zero preamble cost, and it resolves. Uptake 0.0%.

## F7 — refused turns recorded. **NARROW**

The persistence half works and I confirm it: both fresh DABstep runs file
contiguous indices (0..15, 0..9) with the refused turns present and carrying
`RefusedBeforeExecution`. The holes are gone.

**The user-visible consumer BUILD_UNITS did not walk is the coverage checker,
and it moves a verdict.** BUILD_UNITS flagged `_run_terms` as "the one that
moves" and priced it as loosening — "more terms can only satisfy a slot, never
fail one ... Nothing blocks." That is true mechanically and wrong in
consequence.

```
Failure:
  A finish the harness REFUSED files a step whose `args` carry the whole
  rejected draft answer. `_run_terms` flattens step arguments, so words the
  gate threw away now satisfy the objective contract's coverage slots. Two
  VIOLATED become SATISFIED on a run that measured neither column.

Layer:
  verification

Trace evidence:
  f03_f7.py, real AgentLoop._run_terms and real objective.check, at HEAD
  430cff4 (NOT at 2bc9cd1 — see below). Domain TRAMWAY. One executed
  profile_dataset(car_log.csv), then one refused finish.
    terms WITHOUT the refused finish: ['profile_dataset', 'car_log.csv']
    terms WITH    the refused finish: [... 'finish',
      'Mean brake_block_mm by depot is 12.4 for Ashfield.', 'slot',
      'brake_block_mm', 'ref', 'step-0:profile_dataset']
    objective.check, contract subjects ('brake_block_mm',):
      WITHOUT:  subject:brake_block_mm  violated
                grouping:depot          violated
      WITH:     subject:brake_block_mm  SATISFIED  "named by the run or the answer"
                grouping:depot          SATISFIED  "the run touched 'depot'"
  The run touched neither. A rejected draft did.

Smallest failing behavior:
  `_refused_turn` sets `args={k: v for k, v in action.items()
  if k not in ("thought","tool")}`. For tool=="finish" that is `answer` and
  `cites`.

Real-user equivalent:
  The gate bounces an answer for being unsupported. The bounced text then
  vouches for the run's coverage of the very fields it was bounced over, and
  the contract check reports the question as honoured.

Why this matters:
  This is F1b's shape — "touched is not measured" — arriving through a new
  door in the same round the other door was closed. Commit `3509bc9`,
  "Touched is not measured: a profile of a file is not a use of its columns",
  deleted `ledger.known_columns()` from `_run_terms` for exactly this reason
  and its docstring says a false PRESENCE "certifies a run that answered a
  different question, and this project prices those the other way round."
  F7 reintroduces a false presence from the answer side.
  **Pinned to the tree**: at `2bc9cd1` the `known_columns()` source was still
  present and swamped this; the finding only exists at `3509bc9` and later. It
  is the newer tree that ships.

Not allowed fixes:
  Must not stop filing refused steps — F7's persistence half is right and the
  holes were real. Must not renumber. Must not filter `_run_terms` by a tool
  name list.
```

## F8 — `NOT_RUN`. **HOLDS**, and both deliberate refusals now have evidence

**The nesting is fixed at the root.** Executed with a growing chain, HERBARIUM:

    refusals=1: attempts=2  'NOT RUN' in the reason: False  nesting depth 0
    refusals=2: attempts=2  'NOT RUN' in the reason: False  nesting depth 0
    refusals=3: attempts=2  'NOT RUN' in the reason: False  nesting depth 0

A third refusal does not quote a nested nest. Confirmed.

**The second opportunity the brief asked for — I found two, and in both the
loop TOOK an enumerated route.**

    dabstep_1871 step 1  read_file(fees.json)  PagingInsteadOfQuerying
                 step 4  search_files(regex, glob=data/fees.json)   <- the route the tail names
    dabstep_70   step 7  read_file(fees.json)  RefusedAsFutile
                 step 9  transform_data(ops=[{op: match_rules, ...}]) <- the route the refusal names

**This strengthens BUILD_UNITS' refusal rather than weakening it.** The build it
declined would have withdrawn the tool from `reachable` and forced the model's
hand on every run reaching that gate. Two of two fresh opportunities show the
model reaching the named route unaided, two and four steps later. The frequency
argument now has evidence on its side, not merely an absence of it.

**But `Step.options` is filed on 0 of 5 refusals in the fresh runs.** Keys on
every step: `['args','durationSec','errorClass','groundingKind','index',
'observation','ok','produced','provenance','thought','tool']` — no `options`.
`step.options = _recovery_options` is set on the dispatch path
(`agent_loop.py:6383`); `_refused_turn` constructs its `Step` without it. So the
two `RefusedBeforeExecution` steps F7 newly files can never carry the field F8
added, and the `RefusedAsFutile` at dabstep_70 step 7 did not carry it either.
The half of F8 that was shipped to let a reader "tell an exhausted refusal from
one taken with three routes open" is, measured on the first runs after it
landed, still 0 for 5.

## THE CLIP FIX (`350edb5`, `_elide`). **NARROW**

`continuity_context` now elides the middle. **My C2 re-runs clean** — and the
fix moved the failure rather than removing it.

```
Failure:
  A first ask whose requirement sits in the MIDDLE loses it entirely, and the
  budget the fix bought for the tail is spent on the user's closing courtesy.
  Head-clipping — the behaviour this replaced — kept that same requirement.

Layer:
  objective understanding · verification

Trace evidence:
  Domain TRAMWAY (0 ledger hits). A 752-character opening ask; the requirement
  "exclude every car whose brake_block_mm is below 8" sits at characters
  ~220-311. Executed:
    HEAD-CLIP (the OLD behaviour) keeps the constraint: True
    MID-ELIDE (the NEW behaviour) keeps the constraint: False
    what the new tail spent its budget on, verbatim:
      "...result as a table when you have it, and thanks again for turning
       this round so quickly for us."
  Follow-up "Now break that down by depot as well." through
  continuity_context -> parse, three replicates each:
    ELIDED    rep1 constraints=['source eq car_log.csv']  subjects=('that',)
              rep2 constraints=[]                         subjects=('mileage',)
              rep3 constraints=[]                         subjects=('mileage',)
              parsed=True on all three
    UNCLIPPED rep1 constraints=['brake_block_mm ge 8']
              rep2 constraints=['brake_block_mm lt 8']
              rep3 constraints=['brake_block_mm ge 8']
  6 of 6 separation, zero overlap — the same shape as C2, inverted.

Smallest failing behavior:
  objective.py:1666  head = room // 2; tail = room - head.
  A fixed half-and-half split. It assumes the constraint is last. When the
  user signs off politely, the tail buys the sign-off.

Real-user equivalent:
  The single commonest shape of a long first message: file, caveats,
  requirement, formatting request, thanks. The requirement is in the middle
  because it is not the last thing a person writes; courtesy is.

Why this matters:
  The fix's own commit message says "An ask names its SUBJECT first and its
  CONSTRAINTS last. The head is also the part a follow-up most often restates,
  so it is the half the harness can afford to lose." Measured against a
  politely-closed ask, both halves of that are wrong: the constraint is not
  last, and what the tail bought was "thanks again". `parsed` stays True in
  3 of 3, so the loss is reported as an absence, not as a loss — which is C2's
  original complaint, unchanged.
  Note also UNCLIPPED rep2 returned `brake_block_mm lt 8`, the inverted
  direction, on a context that carried the sentence in full: 1 of 3. That is a
  separate extraction defect and is not what this verdict rests on.

Not allowed fixes:
  Must not hardcode car_log.csv, brake_block_mm, tramway, "thanks" or
  "exclude". Must not raise CONTINUITY_CHARS until this ask fits — one number
  clearing one fixture is the same bug at 800, which C2 already said. Must not
  keep only sentences that look like constraints; that is a lexicon. Must not
  drop closing pleasantries by pattern; that is the same lexicon wearing a hat.
```

---

# PART 3 — WHERE NOBODY HAS BEEN

## P1 — THE RECOVERY OPTION WALKS THE HOST FILESYSTEM, NOT THE WORKSPACE

Found while executing F8's nesting probe. **Ranked first: it is the only
finding this round with a disclosure component.**

```
Failure:
  `recovery.what_is_actually_there` resolves the model's raw path string with
  `Path(path).parent` and `iterdir()` — outside the project sandbox every
  other file path in the harness passes through. For a bare relative filename,
  which is what models send, the parent is the PROCESS CWD: the backend
  application root. The harness lists it to the model, calls the listing "not
  a guess", and instructs the model to re-send the call with `.env`.

Layer:
  tool args · UX · recovery

Trace evidence:
  Executed, cwd = C:\Users\Admin\Desktop\Onkar\Labryn\backend:
    recovery.what_is_actually_there('sheets.csv') ->
    "WHAT IS ACTUALLY THERE (the harness looked; this is a listing, not a
     guess): . holds 29 file(s): .env, .env.bak, .env.bak-20b, .env.example,
     .env.prev-openrouter-rename, .gitignore, README.md, _dab_ledger.py,
     _dab_run.py, _dab_sweep.py, _dab_truth.py, _observe_run.py, and 17 more.
     Re-send the same call with one of those names in place of 'sheets.csv'.
     The path to send, exactly as written:
         .env
     Nothing was opened on your behalf."
  The directory it walked: ...\Labryn\backend.  No os.chdir exists in
  agent_loop.py or workspace_tools.py, so the process CWD is the repo root for
  the whole run.
  Bare relative paths are the norm, not the exception: lp-r1 step 0
  args={'path': 'press_log.csv'}, dabstep_70 step 7 args={'path':
  'data/fees.json'}. A real recorded run, field01_f01-dove-r1_turns.json,
  shows the same message correctly scoped — because THERE the model happened
  to send an absolute path.

  CONTAINMENT HOLDS, and this is the honest bound:
    resolve_in_project('f03-lp-r1', '.env')    -> workspace\f03-lp-r1\.env (absent)
    resolve_in_project('f03-lp-r1', '../.env') -> REFUSED WorkspacePathError
  The secret cannot be READ. What leaks is the host application's directory
  listing, into the step observation, the prompt history and the provider's
  request body.

  AND EVERY OPTION IT OFFERS IS UNREACHABLE:
    of the 12 names printed, PRESENT inside the project: 0   absent/refused: 12
  It also tells the model "`.` holds 29 file(s)". The project holds 7.

Smallest failing behavior:
  One `Path(given).parent.iterdir()` on a caller-supplied string, in a module
  that never receives the project id.

Real-user equivalent:
  A user's agent mistypes a filename — the commonest error there is. The
  product replies with a directory listing of the server it runs on, names the
  credentials file first, and tells the agent to open it. Nothing breaks, and
  the user's run record now contains the deployment's file layout.

Why this matters:
  The function's own docstring is the specification and the code drifted from
  it: "THE SPELLING IS THE CALLER'S. Candidates ... are accepted by
  `workspace_tools.resolve_in_project`, which admits an absolute path that is
  already inside the project. A candidate the caller cannot send verbatim is
  not a recovery." Executed: the candidate is sendable verbatim, resolves to a
  different file, and that file does not exist. 0 of 12.
  It also partly answers F8's open question. BUILD_UNITS asks why the loop
  does not take an enumerated option. At least one class of enumerated option
  is wrong by construction — so declining it is correct behaviour, not only a
  harness gap.

Not allowed fixes:
  Must not hardcode '.env' or a denylist of filenames — the next deployment
  has a different secret with a different name. Must not delete the listing;
  it is a good recovery when it is scoped. Must not infer the project from the
  CWD; the CWD is the thing that is wrong.
```

## P2 — A FOLLOW-UP THAT REFERS TO WHAT FAILED CARRIES NO RECORD THAT ANYTHING DID

```
Failure:
  "That didn't work - try it on the other file instead." The contract carries
  the operation forward perfectly and names NO FILE AT ALL: source=None in
  3 of 3 replicates, parsed=True in 3 of 3. The one thing the follow-up was
  about is the one slot that stays empty — and 1 of 3 invented a filename the
  user never said.

Layer:
  recovery · objective understanding

Trace evidence:
  Domain ICEHOUSE (0 ledger hits), production line
  continuity_context -> parse.
    turn 1 "In pond_a_harvest.csv, give me the total block_kg cut per week,
            counting only draws where sawdust_depth_cm is at least 15."
    turn 2 "That didn't work - try it on the other file instead."
    rep1 parsed=True subjects=('block_kg',) agg=sum grouping=('week',)
         constraints=['sawdust_depth_cm ge 15']            source=None
    rep2 parsed=True  ... constraints=['sawdust_depth_cm ge 15',
                                       'file eq pond_b_harvest.csv']  source=None
    rep3 parsed=True  ... constraints=['sawdust_depth_cm ge 15']      source=None
  `pond_b_harvest.csv` appears in neither turn, in no fixture, and on no disk.
  The rendered context carries the earlier ASK and nothing about the earlier
  OUTCOME.

Smallest failing behavior:
  `continuity_context` carries prior asks. "That didn't work" is a statement
  about a prior RESULT, and no prior result is in scope, so the clause is
  extracted against nothing.

Real-user equivalent:
  The second-commonest second message in an analyst session, after "same
  again". The user believes they have redirected the work; the contract says
  the same question with no file named, and reports itself fully parsed.

Why this matters:
  BUILD_CONTINUITY2's invariant is that every ask after the first is extracted
  with that project's earlier asks in front of it. A failure is not an ask, so
  it is structurally out of scope — and this is the class of follow-up where
  the user is REACTING rather than asking. 1 of 3 filled the gap by inventing
  a plausible sibling filename, which is the worst of the three outcomes
  because it is the one that will run.

Not allowed fixes:
  Must not hardcode pond_a/pond_b, icehouse, block_kg or the phrase "didn't
  work". Must not start carrying whole prior ANSWERS into the context without
  measuring how often it is needed — BUILD_CONTINUITY2's objection stands and
  C3 already recorded it. Must not resolve "the other file" by listing the
  workspace and picking; see P1 for what that costs.
```

## P3 — A USER CORRECTING THE HARNESS IS INDISTINGUISHABLE FROM A USER REPEATING THE QUESTION

```
Failure:
  "No, that number is wrong. Check it again." produces a contract that is
  byte-identical to the one the original question would produce, parsed=True,
  with nothing anywhere recording that a previous answer was DISPUTED. The
  harness will recompute the same thing by the same route and return the same
  number.

Layer:
  recovery · objective understanding · UX

Trace evidence:
  Domain HERBARIUM (0 ledger hits), production line.
    turn 1 "From sheet_register.csv, how many specimens did Hallowes mount in
            1954? Only count sheets whose sheet_condition is 'sound'."
    turn 2 "No, that number is wrong. Check it again."
    rep1 parsed=True subjects=('specimens',) agg=count grouping=()
         constraints=['collector eq Hallowes','year eq 1954',
                      'sheet_condition eq sound']
    rep2 parsed=True  ... constraints=['mounter eq Hallowes', ...]
    rep3 parsed=True  ... constraints=['collector eq Hallowes', ...]
  3 of 3 reproduce turn 1's contract. No slot, field or flag anywhere in the
  contract distinguishes this from the user simply asking again.
  (Aside, 2 of 3: the user asked who MOUNTED; the contract says `collector`.)

Smallest failing behavior:
  The contract has a place for what the user wants computed and no place for
  what the user has rejected. A correction is therefore extracted as a
  restatement.

Real-user equivalent:
  The single most important message a user ever sends an analytics product.
  The user is supplying the one piece of information the harness cannot get
  any other way — that its output was wrong. The product discards it and
  replies with the same number, which reads to the user as being argued with.

Why this matters:
  Every recovery mechanism in this codebase is keyed on the HARNESS detecting
  its own failure: `recovery.assess`, the futile-loop stop, the finish gate,
  the grounding gate. There is no path at all for a failure the USER detects.
  LOOP.md: "a failure that repeats after correction is recovery incomplete" —
  here the correction never reaches the thing that would have to change.

Not allowed fixes:
  Must not hardcode "that number is wrong", "check it again", "no" or any
  phrase list — that is the lexicon this file keeps rejecting. Must not assume
  a correction means the answer was too high or too low. Must not re-run with
  a different tool on the guess that variety helps; the user said the number
  is wrong, not that the method was.
```

---

# WHAT DID NOT BREAK

* **Known reds are exactly the known reds.** Run and counted:
  `test_integration_wiring` **2 failed**, `test_promoted_tools_replay`
  **4 failed** — 6 failed, 23 passed. Same tests, same names. Neither is mine
  and neither moved. I checked the Architects' diffs before counting: the
  files they moved this round are `visualization.py`, `api/projects.py`,
  `agent_loop.py` and two viz tests, none of which is in either red suite.
* **Every suite covering what I challenged is green.** 13 files, **333 passed,
  0 failed**: `test_a_guard_counts_what_it_protects`,
  `test_a_distilled_block_is_an_index_not_a_source`,
  `test_paging_a_file_a_script_could_query`, `test_recovery`,
  `test_step_budget`, `test_the_observation_helper_does_not_eat_itself`,
  `test_read_step_tool`, `test_no_benchmark_vocabulary_reaches_the_model`
  (Gate 1), `test_prompt_compression`, `test_antihallucination`,
  `test_finish_gate`, `test_the_objective_contract`, and the new
  `test_profiling_a_file_is_not_using_its_columns`.
* **F2's acceptance survives its own trace.** `field-t4h` certifies, confidence
  1.0, on two numeric claims, unchanged. The six flip and only the six.
* **F7's persistence half is clean.** Both fresh DABstep runs file contiguous
  indices with the refusals present. No run grew a step it did not take.
* **F5's budget deaths are gone**, with the route visible: `dabstep_1871`
  finished in 16 steps after taking `search_files`, `dabstep_70` reached a
  different failure in 10.
* **F8's nesting is gone at three refusals**, and the futile stop still fires.
* **The continuity fix's own claim survives.** Both Part 3 shapes carried the
  operation, the aggregation, the grouping and the filter forward correctly
  across the turn. What failed in both was a slot the contract has no room for.
* **I changed no tracked file and committed nothing.** No `git stash`, no
  `checkout --`, no `restore`.

# STORE COUNTS

    table          before   after
    runs              127     136
    run_nodes        2821    3422
    run_edges        4074    5066
    projects          104     111
    steps             170     235
    mem               167     234
    socratic           17      17
    findings            4       4
    gate_results        4       4
    hypotheses          0       0
    plans               3       3

+9 runs: my 7 Part-1 run-units and the 2 DABstep re-runs. All corpus reads were
`mode=ro`.

# THE SHAPE UNDER THIS ROUND

Three of this round's five live-behaviour changes are correct engines whose
**message to the model is wrong about the world**: F4 names a remedy the firing
tool does not have, F5b names a file size that is the fetch size, and P1 names
a directory that is not the workspace. In each the engine was tested and the
sentence was not. That is Standing Order 2 pointed at output rather than at
code: **the comment is the specification, and so is the string the model reads.**

And the round's two clean holds are the two that cost the model nothing to
ignore — F6, taken 0 times in 58 turns, and F8's option set, filed on 0 of 5
refusals. The loop's own measured lesson, three rounds running: a harness beats
advice, and a route the model is merely told about is a route not taken.
