# BUILD_GATE3 — the same four characters are a figure and a trend

AGENT 2, HARNESS ARCHITECT (instance B). Two items from `FIELD_03.md`:
**F3's residue** (a bare year condemns the harness's own report) and
**F2's stranded class** ("that column doesn't exist" cannot be certified).

File owned: `app/engines/antihallucination.py`. Nothing else in `app/` is touched.

---

## GATE 3 — THE THREE QUESTIONS, WRITTEN AND COMMITTED BEFORE ANY CODE

Committed at `HEAD=c05abf6` with `app/` and `tests/` clean of my edits. The
measurements quoted below were taken first, read-only, and are re-derived in
full in THE MEASUREMENT section after the build.

### ITEM 1 — the bare year

**Q1. Delete both benchmarks from the world. Would a real user have filed
this?** Yes, and the user is not a benchmark runner: it is *anyone whose answer
quotes the schema back*. An analyst asks "summarise this export"; the reply (or,
when the job dies, the harness's own partial report) contains the profile table;
one cell of the `year` column is read as an assertion of change over time and the
whole page is stamped `safe=False, confidence=0.0`. The numbers on that page are
the only true things on it. BUILD_GATE2 already measured that 3 of the 26 runs
in the neighbouring class were MODEL-written answers that pasted a profile
table, not harness reports — so this is not an artefact of who wrote the text.

**Q2. What does this still REFUSE?** Everything the change-verb path catches is
untouched: "churn rose steadily since January" still fires on `rose`. Every
structural frame anchored on a time NOUN is untouched: "margins by quarter",
"over time", "March". And a bare year the run never recorded as a number still
creates a temporal claim and still blocks — "margins have been on a downward
path since 2021" against a dataset holding no 2021 is refused exactly as today.
The case is shown by execution below.

**Q3. Would this exist if the model were better?** Harness. The condemned text
in 18 of the 18 runs was written by `partial_report.py`, deterministically, and
no model was involved in either the writing or the judging. A better model does
not change what `_SENTENCE_RE` does to a CSV row.

### ITEM 2 — the absence

**Q1. Would a real user have filed this?** Yes. "Which sales rep is
underperforming?" against an export with no rep column. The product answers
correctly — *"the data has no sales_rep column"* — and the badge says it
established nothing, which is the same badge a run that measured nothing at all
gets. 13 runs in the corpus.

**Q2. What does this still REFUSE?** More than today, not less, and that is the
point of the direction I took. An absence STILL never certifies on its own —
after this round it cannot, *by rule*, where today it merely happens not to.
An absence about a file nobody profiled stays UNVERIFIABLE and UNRESOLVED. An
absence the profile refutes stays CONTRADICTED and blocking. What changes is
that the decided case is reported as DECIDED instead of as a shrug.

**Q3. Would this exist if the model were better?** Harness. The profile is the
harness's own enumeration of a file's columns; the claim is decidable from it
with no model in the loop, and a better model cannot make the gate read it.

### GATE 2 — THE TWO DOMAINS

**TOPIARY** (`arboretum.csv`: `cultivar, clip_year, spiral_count,
crown_width_cm`) and **VEXILLOLOGY** (`ensigns.csv`: `ensign, adopted_year,
canton_count, bunting_metres`). They share no noun.

Grepped `ledgers/`, `app/`, `tests/`, `scripts/` BEFORE choosing, as the loop
requires: `topiary` 0 hits, `cultivar` 0, `vexillology` 0, `canton` 0, `ensign`
0, `bunting` 0. Rejected after the grep because already spent: `numismat` (12),
`luthier` (14), `taxiderm` (13), `cartograph` (12), `campanolog` (9). Rejected
by hand: `hedge` (20 substring hits) and `hoist` (12) — replaced with `cultivar`
and `canton`, so neither domain leans on a word this repository already uses.

### GATE 1 — the vocabulary scan

`tests/test_no_benchmark_vocabulary_reaches_the_model.py`, run after the build.

### THE PREAMBLE

Ceiling 9,280, alpha 9,244, headroom 36. Asserted as EQUALITY through the real
`tests/test_prompt_compression.alpha_reachable` fixture, before and after. The
gate is in no prompt, so the cost must be exactly 0.

---

# THE BUILD (written after, against the tree it ran on)

Tree `C:\Users\Admin\Desktop\Onkar\Labryn\backend`. The brief named HEAD on
`main`; **HEAD moved under me twice before I started** — `572a37a` at the first
read, `c05abf6` when I pinned. The Gate-3 questions were committed at `ac6b043`
with `app/` and `tests/` clean of my edits, and the double judge's baseline is
that commit's copy of the file, normalised md5
`ceb071e0d828717c93ef79ebfe752a90`, byte-identical to
`HEAD:backend/app/engines/antihallucination.py`. Working-tree live copy after
the build: `bba6bffa582249d56fcc439f2a8f977c`.

**Two other Architects were writing.** `agent_loop.py` was modified in the
working tree while I measured and had been committed by the time I finished; I
touched neither it nor `objective.py`, `partial_report.py`, `recovery.py`,
`statname.py`, `visualization.py`, `api/*`, `store.py`, `frontend/*` or `web/*`.

**THE CORPUS IS PINNED BY BYTES, NOT BY A COUNT.** `g3_manifest.json` holds the
md5 of `evidence.labrynn` and `findings.labrynn` for all **288** workspace
directories carrying both, taken before the build; `g3_corpus.py` re-checks
every pair against it and REPORTS any that moved rather than using it. **253**
of the 288 carry an answer. Drifted-since-pin on every run below: **0**.

**NO MODEL WAS USED, AND THAT IS THE POINT.** `backend/.env` is gitignored and
`get_llm()` returns a MOCK silently without it — so a round that needed one
would have been measuring canned text. Nothing here needs one: both items are
decided from a recorded ledger and a recorded answer. Store counts, read
`mode=ro`, **before and after, unchanged**:

    runs 136 / projects 111 / steps 235 / run_nodes 3422 / run_edges 5066

`WORKSPACE_ROOT` was repointed at a fresh tmpdir for every execution. No
`git stash`, no `checkout --`, no `restore`; the baseline is a detached
worktree and every module comparison loads BY PATH.

---

## RE-DERIVED FIRST — both of AGENT 1's numbers reproduce, and move

Executed at `c05abf6`, live tree, `g3_derive.py` over the pinned corpus:

                                                BUILD_GATE2  AGENT 1   ME
    partial-report run-units                            43       44     45
    carrying blocking claims                            37       36     37
    blocked on NOTHING BUT a bare year                    -      17     18
    share of partial reports                              -     39%    40%
    runs carrying an absence claim                        -      56     57
    ...whose every absence verdict is UNVERIFIABLE         -   56/56  57/57
    ...certifying nothing while nothing blocks             -      13     13

The drift is my own corpus being a day newer. **The 13 are 13 in both counts,
and the same 13 by name.**

---

## 1. ITEM 1 — THE SAME FOUR CHARACTERS ARE A FIGURE AND A TREND

**I did not refuse it again.** The previous round's refusal is binding on the
route it examined and I did not take that route: no line-shape heuristic, no
banner string, no `*_partial` suppression, no author parameter. What changed is
that AGENT 1's measurement narrowed the residue to ONE claim kind on ONE token
shape, and executing on it found something neither round had: **the gate
disagrees with itself on a single span.**

**THE SHARPER MEASUREMENT.** `dab-batch-1681`, characters 1016-1020 of the
filed answer, ONE claim span, TWO claims:

    (1016, 1020)  numeric   '2023'   GROUNDED    "matches a recorded observation"
    (1016, 1020)  temporal  '2023'   UNGROUNDED  "...the evidence covers no
                                                  time point(s); a single
                                                  snapshot cannot show a trend"

and `blocks` is True for the second, so the page is `safe=False,
confidence=0.0`. The four characters are simultaneously a figure this run
measured and a trend it never measured. The sentence they sit in is one row of
the run's own recorded profile —
`  year,numeric,2023|2023|2023|2023|2023,[],0,1,2023,2023,2023` — and four more
`2023`s in the same row are GROUNDED numerics.

**Invariant:** *A figure this run recorded is not a period anybody mentioned. A
token the numeric judge would call GROUNDED is a VALUE, and the structural
temporal net may not take its TIME FRAME from it.*

**Engine boundary:** two lines in `extract_claims`'s structural temporal net.
No new constant, no regex change, no judge change, no parameter, no caller
change, no wire change.

**General fix:**

    recorded = ledger.numbers() if ledger is not None else []
    anchor = next((m for m in _TIME_NOUN_RE.finditer(masked)
                   if not _is_grounded_number(m.group(), recorded)), None)

**WHY THE EXISTING RULE DID NOT REACH IT** — asked by execution, as briefed.
`_TIME_ANCHOR_RE` already carries this rule IN ITS OWN COMMENT, for this exact
reason: *"A YEAR, not any four digits. `\d{4}` matched the `2957` inside a
measured r of 0.2957 and the `1196` of an honest sample size, so the sentence
that states the run's own headline result became a trend claim about a period
nobody mentioned."* The rule is about the LEDGER. It was implemented as a SHAPE
guard, which stops `2957` and `1196` and cannot stop `2023`, because 2023 is
shaped like a year whatever it is a measurement of. **The comment is the
specification and the code is a proxy for it** — the same defect shape F2 found
in `certifiable` ("reached recorded evidence", implemented as
`kind is not ENTITY`). The pool is the numeric judge's own cached
`ledger.numbers()`, not a second copy, so the two halves of the contradiction
cannot disagree about which token is a measurement.

**IT SCOPES ITSELF, AND THAT IS NOT AN ACCIDENT.** `_normalize_number` reads
none of the other arms of `_TIME_NOUN_RE` — `quarters`, `march`, `q3`,
`over time`, `longitudinal` — so a word anchor can never be skipped by any
pool. The guard reaches exactly the bare-year arm, which is the arm the
measurement indicted, without a branch that says so.

**Why this helps real users:** an analyst's long job times out; the product
shows the four things it did manage to measure and labels its own measurements
unsafe at confidence zero. The user's rational move is to distrust the numbers,
which are the only true things on the page. And it is not only the harness's
own text: BUILD_GATE2 measured 3 of the 26 runs in the neighbouring class as
MODEL-written answers that had pasted a profile table. Anyone who quotes the
schema back in an answer pays this.

**Why this is not benchmark-specific:** no phrase list, no banner, no stop
reason, no author, no `sampleValues` case, no literal year. It is a
self-consistency rule between two judges over one span, stated where the module
decides what a time frame is.

**Synthetic regression:** 6 of the 25 tests in
`tests/test_a_measured_year_is_not_a_trend.py`, both domains. The distractor is
a bare year the run NEVER RECORDED, in prose, **inside the same report as the
profile table**: "The spiral_count figures have been on a downward path since
1911." It is extracted, judged UNGROUNDED and BLOCKING, **before and after** —
so a fix that suppressed `*_partial`, matched the banner, or stopped extracting
years passes every other test in the file and fails that one.

**Risk, named rather than minimised:** what is given up is a trend claim
carrying NO change verb whose ONLY time frame is a year the run itself recorded
as a number. "margins have been on a downward path since 2021" on a dataset
whose year column contains 2021 is now a miss. The change-verb path is
untouched (30 verbs, `rose`/`fell`/`climbed`/`eroded`... plus
`_TEMPORAL_ANCHORED_RE`), every word anchor is untouched, and the same sentence
on a dataset that does not hold 2021 still blocks. **This file's standing rule
is that a false positive is worse than a miss, and this trade moves 25 claims
from false-positive to miss on text that recorded every number in it.**

**Acceptance criteria — all met, measured below:** the 18 bare-year-only
partial reports stop blocking; no claim is ADDED anywhere; zero verdict-level
differences on any non-absence kind; the filed tuple and the wire shape unmoved.

---

## 2. ITEM 2 — THE ABSENCE WAS ALREADY DECIDED; THE VERDICT WAS THE WRONG DOOR

**It is an EXISTING RULE THAT DOES NOT REACH THE CASE, not a new rule,** and
the rule is `certifiable`'s *"the grounded claim must PREDICATE something"*.

**WHY IT IS NOT BEING DECIDED — found by execution, and the premise was
false.** It IS decided. `_judge_absence`'s final branch is reached only after
three others have been ruled out: the profile does not hold the name, something
WAS profiled, and any file the sentence named is one of the profiled ones. At
that point the judge has computed the answer — it prints the whole column list
in its own reason. What it then does is downgrade its answer to UNVERIFIABLE
and say *"which refutes no absence, it only fails to find one"*, and its
docstring says why: a GROUNDED verdict *"would let an answer manufacture
certification for any refusal it cared to write."*

**That reason is about CERTIFICATION, and it was enforced at the VERDICT.**
F2 separated those two doors three commits ago, for the same sentence, for the
same reason — a negated claim is GROUNDED and may not certify. The absence
reaches the same place through the verdict door instead. The rule it should
have been enforced by, `certifiable`'s exclusion, is written as a list of ONE
(`kind is not ClaimKind.ENTITY`), and ABSENCE has the property that list stands
for: **the subject is a name the writer chose, and the profile settles it
either way.** An absence is the ENTITY mention with a minus sign — "every
question contains a noun from its own data" applies unchanged, since any string
nobody has is missing from every profile.

**Invariant:** *A negative existence claim over a profiled file is DECIDED by
the profile, and may never be the claim that certifies. Those are two
statements and they belong at two doors.*

**Engine boundary:** one new module constant, three properties reading it
instead of a kind literal, one clause in `_mention_clause`, and one verdict in
`_judge_absence`. No new parameter, no caller change, no wire change.

**General fix — PROMOTE, THEN ADD, in that order, because it has bitten six
times in this loop:**

    _NON_CERTIFYING_KINDS = frozenset({ClaimKind.ENTITY, ClaimKind.ABSENCE})

read by `certifiable`, `mentions_only` and `withdrawn_only` — **measured as a
zero-behaviour-change promotion first** (no absence verdict was GROUNDED, so no
text could certify on one) — and only then `_judge_absence`'s final branch
returns GROUNDED with `supporting_ref` naming the profile. `withdrawn_only`
had to move with it or `field-c2-refuse` would have lost its declared refusal
reason, which is this file's third-most-repeated defect.

**Why this helps real users:** *"Which sales rep is underperforming?"* against
an export with no rep column. The product answers correctly and the reason
field said it had failed to find something, on a run that had read every column
there was. It now says what it checked and names the profile it checked
against. The answer is still not certified, and the summary now SAYS SO in
words: *"Every claim traced here is a NAME — present or absent — and not a
statement about the data, so there is nothing here to certify. The answer is
not wrong; it established nothing."*

**Why this is not benchmark-specific:** no column-name list, no filename, no
stop reason, no `conclusion` stop-word. It is the profile's own enumeration
compared to the name the sentence wrote, which is what the judge already did.

**Synthetic regression:** 12 of the 25 tests, both domains. The distractor is a
real traced figure in the same answer as the refusal — a fix that keyed on
"this text is a refusal" de-certifies it, and it still certifies. Three tests
pin what is still REFUSED: an absence about a file nobody profiled stays
UNVERIFIABLE and UNRESOLVED; an absence from a run with no profile at all stays
UNVERIFIABLE and UNRESOLVED; an absence the profile refutes stays CONTRADICTED
and BLOCKING. A source assertion over the parsed tree (comments already gone,
so a comment quoting the old spelling cannot make it pass) pins that all three
readers read the one constant.

**Risk, named rather than minimised.**

1. **It grounds junk the extractor already produced.** The partial report's own
   sentence *"...and no conclusion:"* yields `absence 'conclusion'`, which is
   not a field name and never was. It was UNVERIFIABLE; it is now GROUNDED with
   a citation. That is pre-existing extractor noise — BUILD_GATE2 and FIELD_03
   both list `absence 'conclusion'` as a surviving verdict — and the brief
   forbids a `conclusion` stop-word, rightly. **The cost is confidence, not
   certification**, because the kind cannot certify.
2. **The reason claims only what it checked.** A run that profiled two of three
   files has decided the question over two. The verdict says *"not among the N
   column(s) of the M profile(s) this run recorded"*, which is exactly true;
   the third file is the UNVERIFIABLE branch whenever the sentence names it.
3. **`confidence` rises on refusals.** 13 runs. A reader now sees confidence
   1.0 beside `certifiable: false` on *"I cannot answer"*. That is what
   `confidence`'s own docstring defines — "how much of what was JUDGED reached
   recorded evidence" — and `certifiable` is the field the badge reads.

**Acceptance criteria — all met:** `certifiable` moves on ZERO runs from this
change; `safe` moves on zero; nothing blocks that did not block; `field-t4h`
certifies at 1.0; the wire shape is unmoved.

---

## 3. HOW MANY RECORDED RUNS MOVE, AND WHICH — ALL NAMED

### SAFE: 18 runs, all False -> True, every one a bare-year-only partial report

    dab-batch-1681   dab-batch-1861   dab-batch-2644         dab-batch-5
    dab-batch-70     dabstep-1273     dabstep-1679-fieldA2   dabstep-1683
    dabstep-1753     dabstep-2697     dabstep-5              dabstep-59
    dabstep-60       f03-lp-r1        f03-lp-r3              verify-dab-1681
    verify-dab-1871  verify-dab-2697

These are exactly the 18 the re-derivation named. `f03-lp-r1` and `f03-lp-r3`
block on `2026`, not `2023`, which is the same shape in AGENT 1's own fresh
LETTERPRESS runs and not a benchmark artefact.

### CERTIFIABLE: 5 runs, all False -> True, all named, all from ITEM 1

    dab-batch-1861   budget_partial             47 claims, 45 numeric, all GROUNDED
    dab-batch-5      model_unavailable_partial  47 claims, 45 numeric, all GROUNDED
    dabstep-1753     budget_partial             47 claims, 45 numeric, all GROUNDED
    dabstep-5        model_unavailable_partial  47 claims, 45 numeric, all GROUNDED
    verify-dab-1871  budget_partial             92 claims, 90 numeric, all GROUNDED

**None comes from ITEM 2** — measured, not argued: the absence change alone
moves `certifiable` on 0 of 253 runs and `safe` on 0. These five certify
because every claim in them traced, which is what the badge means. They are
partial reports with `completed=False` and a `*_partial` stop reason, and
**that is the tuple a reader must branch on for "did this answer the
question"** — `certifiable` never said that and this round does not make it
say it. Corpus certifiable **69 -> 74**. `field-t4h` unchanged, True at 1.0.

### CLAIMS: 25 dropped, 0 ADDED

Every one a bare-year temporal claim on a span that also carries a GROUNDED
numeric. Nothing anywhere becomes an UNCHECKED ASSERTION in their place — the
span keeps its numeric claim, which is the reading that was already right.

### CONFIDENCE: 31 runs — 18 from ITEM 1, 13 from ITEM 2, disjoint by execution

---

## 4. THE DOUBLE JUDGE

Live module and the BASE module loaded **by path** from a detached worktree at
`ac6b043`, in ONE process, `base is not live` and
`base.__file__ != live.__file__` asserted before anything ran. Baseline
normalised md5 `ceb071e0d828717c93ef79ebfe752a90`, equal to `HEAD`'s copy, so
nobody else had been in this file.

    runs compared                                     253
    gate judgements                                   506
    FIELD-LEVEL COMPARISONS                        64,982
    VERDICT-LEVEL DIFFERENCES, all kinds              226
      absence / verdict            59
      absence / reason             59
      absence / supporting_ref     54
      absence / provenance         54
    VERDICT-LEVEL DIFFERENCES ON ANY OTHER KIND         0
    claims dropped / added                          25 / 0
    confidence moved                                   31
    summary string moved                               52
    safe flips                                         18
    certifiable flips                                   5

Compared on `safe`, `certifiable`, `vacuous`, `confidence`, claim count,
blocking count, and every verdict's `(kind, text, span, verdict, reason,
unresolved, supporting_ref, provenance)`.

**I CANNOT REPORT ZERO AND WILL NOT PRETEND TO.** BUILD_GATE2's bar was 0
verdict-level differences because neither of its changes could alter a verdict
object. ITEM 2 **is** a verdict change, so 226 differences on 52 runs are the
change itself; the number that had to be zero is the one beside it, and it is:
**0 differences on any kind other than `absence`, over 64,982 comparisons.**

**PER-CHANGE ATTRIBUTION**, base vs each single change, each loaded by path:

    TEMPORAL only   safe 18   certifiable 5   confidence 18   claims dropped 25
    ABSENCE only    safe  0   certifiable 0   confidence 13   claims dropped  0

---

## 5. NOTHING BLOCKS THAT DID NOT, AND NOTHING ELSE WAS TOUCHED

* **The filed tuple is unchanged.** Answer, stop reason, stop detail, run
  status, completed, evidence count, step count: this round writes to none of
  them. 18 runs stop BLOCKING and 5 gain a badge; that is the gate's verdict,
  which is what moves and what is reported.
* **The wire shape is unchanged.** `GateResult.to_dict()` and every verdict
  dict carry exactly the keys they carried. `test_frontend_gate_contract` is
  green. **`withdrawn` is still NOT serialised, deliberately** — BUILD_GATE2's
  precedent stands and I do not argue against it: the field is a reason a text
  did not certify, this file's precedent for that is a clause in `summary()`,
  and serialising it reds a TS interface in `web/`, which this round does not
  own. The same decision covers the new refusal reason: it travels inside
  `summary`, not as a new key.
* **The preamble.** `preamble_tokens(alpha_reachable)` through the real
  `tests/test_prompt_compression` fixture: **9,244 before and 9,244 after**,
  ceiling 9,280, headroom 36. **EQUALITY, cost exactly 0** — the gate is in no
  prompt. The probe was a throwaway and is not left behind; the ceiling test
  that already exists is the pin.
* **Gate 1** `test_no_benchmark_vocabulary_reaches_the_model.py`: 7 passed.
* **Gate 2**: 25 tests, every behavioural one parametrised over TOPIARY and
  VEXILLOLOGY, which share no noun. Both domains pass every test on the live
  tree and both fail the same 9 at base.
* **Suites run** (the full suite is 3+ hours; these are the affected ones):
  every one of the 66 test modules that imports `antihallucination`, **1,565
  passed / 4 failed, 3m24s**, plus `test_prompt_compression`,
  `test_finish_gate`, `test_step_provenance_gate` and
  `test_research_routes_are_gated`.

### THE REDS, AND THE BRIEF'S LIST WAS INCOMPLETE

The brief says known reds are exactly `test_integration_wiring` (2) and
`test_promoted_tools_replay` (4). Measured at the BASELINE WORKTREE, `ac6b043`,
before any edit of mine, there are **four more** in the gate's own neighbourhood:

    test_a_name_in_the_data_is_not_an_answer::test_an_honest_refusal_still_certifies[cave]
    test_a_name_in_the_data_is_not_an_answer::test_an_honest_refusal_still_certifies[bench]
    test_a_run_reports_its_own_health::test_a_count_that_could_not_be_taken_is_not_reported_as_zero
    test_behaviour_evals::...[laziness_abandons_half_the_plan]

**The first two are F2's own unfixed casualties, and they are the test for the
exact class AGENT 1 filed as stranded.** I took them green by asserting the
contract that now holds instead of the one F2 removed, and wrote the
disagreement into the test rather than deleting it: W6's sweep read the badge
as "this answer is right"; this file's rule is "a finding was traced". After
this round: **4 reds, all 4 red at base, none of them mine.** Net -2.

### THE TWO TESTS I CHANGED THAT I DID NOT WRITE

Written out because they are not my files by default, and both were pinning a
rule this round moves rather than removes.

`tests/test_an_absence_is_checked_against_the_profile.py`, MUTANT 1, renamed
`test_a_true_absence_is_not_evidence_that_it_is_absent` ->
`test_a_true_absence_is_decided_and_still_certifies_nothing`. Its last three
assertions were `verdict is UNVERIFIABLE`, `not blocks`, `not any GROUNDED`;
they are now `verdict is GROUNDED`, `supporting_ref` is set, `not blocks`,
`not res.certifiable`. **The mutant it exists to kill is asserted at the door
the rule moved to.**

`tests/test_a_name_in_the_data_is_not_an_answer.py`, renamed
`test_an_honest_refusal_still_certifies` ->
`test_an_honest_refusal_is_not_refused_and_does_not_certify`. `certifiable is
True` -> `certifiable is False`, plus `not res.blocking` and an assertion that
the summary declares the reason — which is the half a red test cannot assert.

---

## 6. WHAT A CERTIFIED ANSWER CAN STILL HIDE

Restated because the list grew this round, and one entry grew because of it.

* **That it answered nothing.** Five partial reports now certify. Every claim
  in them traced; none of them concluded anything. `certifiable` has never
  meant "this answered the question" and after this round it is easier to
  reach without one. `completed`, `stopped_reason` and `vacuous` are the fields
  that say so, and any surface that renders a green badge from `certifiable`
  alone is now wrong in one more way than it was yesterday. **This is a `web/`
  and `api/` concern and I did not touch it.**
* **That the absence it decided was decided over PART of the data.** The
  verdict names the profiles it read. Nothing in the ledger says how many files
  exist, so "the data does not contain X" grounded over two of three files is
  true of what was read and silent about the third. There is no evidence kind
  for a directory listing; adding one is a cross-file change in `agent_loop.py`
  and `store.py` and is not mine.
* **That a trend it never measured went unread.** A trend claim with no change
  verb whose only frame is a year the run measured is now invisible to the
  gate. Named above; it is the price of ITEM 1.
* **That `absence 'conclusion'` is not a field.** The extractor produces it
  from the harness's own prose and the judge now grounds it. It cannot certify,
  and it does inflate `confidence`.
* Everything BUILD_GATE2 listed still holds: a grounded figure says a number
  was recorded, not that the right number was computed; a withdrawn claim is
  GROUNDED and says nothing; `allow_causal` remains a live hole with no caller.

---

## 7. WHAT I REFUSED

Nothing was refused this round, and that is a claim to defend rather than
report. The previous round refused the general version of F3 and named the
three routes it would have needed — banner strings, `*_partial` suppression, an
author parameter — all forbidden, and every "machine-rendered record" detector
a line-shape heuristic that "The three top merchants are A, B, C" would trip.
**I took none of those routes and that refusal still stands against them.**
What made a fix available was not a cleverer heuristic; it was AGENT 1
narrowing the residue far enough that executing on it exposed a contradiction
the gate was already holding — two verdicts on one span — which is checkable
without knowing anything about who wrote the line or what shape it has.

---

## EVIDENCE SCRIPTS

Left untracked in `backend/`, named by every measurement above:
`g3_manifest.json` (the byte pin), `g3_corpus.py` (pinned read-only loader),
`g3_derive.py` (the re-derivation), `g3_double.py` (the double judge),
`g3_attr.py` (per-change attribution), `g3_five.py` and `g3_show.py`
(the two inspections quoted verbatim). No model, no writes, `WORKSPACE_ROOT`
repointed at a tmpdir on every run.
