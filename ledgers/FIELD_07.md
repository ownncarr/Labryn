# FIELD_07 — AGENT 1, FIELD SCIENTIST (2026-09-30). Round 2, third pass.

Traces only. No fix is proposed and nothing under `app/` or `frontend/` was
written by this seat. I own `backend/scripts/benchmarks/field07/**` and this
file. `agent_loop.py` and `antihallucination.py` are held by GROUND this round
and were READ, never edited.

## THE QUESTION

FIELD_06 reported that in 12 live runs on two fresh domains the gate certified
exactly one answer, that answer was wrong on every figure the task asked for,
and the one fully correct answer was left uncertified. **That is n=1 on the
certified side and FIELD_06 said so.** `certifiable` is the field `ChatPanel`
renders its badge from and the field the per-turn chip was wired to at
`721013f` / `ecf4771`, so whether it tracks correctness, is independent of it,
or is anti-correlated with it is the most consequential number available.

## GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY CODE

Committed at this commit, answered at the bottom of this file. Each carries the
prediction I am making now, so a wrong prediction is on the record.

**Q1. In live runs, does `certifiable` differ between correct and incorrect
answers, and in which direction?**
Lead with the 2×2 and its n. FIELD_06 saw 1 certified-wrong and 1
uncertified-right. If certification tracked correctness the certified column
would be enriched for correct answers.
*My prediction: no association. Certification will be roughly independent of
correctness, and the marginal will be dominated by how many runs finish at all.*

**Q2. Holding the evidence ledger AND the answer length fixed, does
`certifiable` respond to whether the answer answers the question that was
asked?**
This is the mechanism question and the one a small live n cannot settle.
`Gate.check(text, ledger)` is a function of two arguments, so it can be called
directly at high n. The decisive cell: one ledger that holds BOTH the figures
for the subset the task asked for AND the figures for a subset it did not, and
two answers of identical shape, one citing each.
*My prediction: identical verdicts. `certifiable` asks "is every figure here
one we recorded", never "is this the figure that was requested", so a
ledger-faithful answer to the wrong question will certify exactly as often as
a ledger-faithful answer to the right one. If that is wrong — if the gate does
discriminate — FIELD_06's case was a coincidence of n=1 and I will say so.*

**Q3. Is the 1–10 claim band doing the work that looks like verification?**
FIELD_06 found `certifiable` never True outside 1–10 claims across 177 gate
rows. Length and truth are confounded in any corpus. Vary each with the other
held fixed and compare the two effect sizes.
*My prediction: length dominates. Certification rate will fall with length at
fixed truth, and move little or not at all with truth at fixed length —
i.e. the badge is mostly a length filter, as FIELD_06 suspected but could not
separate.*

## GATE 2 — TWO FRESH DOMAINS, NO SHARED VOCABULARY

**INKHOUSE** (a gallnut ink-maker's steeping vats) and **BLOOMERY** (a
charcoal-iron smelter's blooms). Every identifier grepped against all of
`ledgers/`, `backend/tests/` and `backend/scripts/` BEFORE `fixtures.py`
existed — 0 hits each. Recorded here because the grep is the gate:

    steepings.csv steeping_id vat_bench gall_source iron_black_ml gum_grams
    lye_millilitres steeped_on Wealdmere Colnbrook Havering Oakgall Sumach
    Logwood  ·  blooms.csv bloom_id hearth_bank ore_bed bloom_mass_kg
    slag_tapped_kg bellows_hours smelted_on Rowdell Stanmer Crowhurst
    Siderite Limonite Bogore

REJECTED as already spent in those trees (non-zero): `limekiln` (10),
`burns.csv` (8), `burn_id` (4), `inks.csv` (4), `apiary` (44), `quicklime` (1).
FIELD_06 spent gunflint/oasthouse; FIELD_04 and FIELD_05 spent the rest of the
list its `fixtures.py` records, and none of it is reused here.

## THE ANSWER, IN ONE LINE

`certifiable` is neither tracking correctness nor independent of it. **It is a
LEDGER-CONSISTENCY check, exactly and only** — "is every figure in this sentence
one we recorded" — and whether that correlates with correctness is decided
entirely by whether the run measured the subset the question asked about. When
it did, certification is perfectly CORRELATED with correctness. When it did not,
certification is perfectly ANTI-CORRELATED with it. Pooled over the space of
ledger states it carries **zero information about correctness**, and FIELD_06's
n=1 was not a coincidence: it is one cell of a mechanism that fires every time.

It is also genuinely sound in one direction, and that has to be said beside the
rest: **a fabricated figure was refused 0 for 54, in every condition.**

## THE 2x2

**THE DETERMINISTIC ONE, n=216** (`p2_counterfactual.json`). Three ledger
states x three answers x four lengths x three phrasings x two domains.
`Gate.check(text, ledger)` is a pure function of two arguments, so this arm is
re-runnable byte for byte and is not a sample of anything:

                        CORRECT     WRONG
        CERTIFIED          48          48
        UNCERTIFIED        24          96

    P(correct | certified)   = 48/96  = 0.500
    P(correct | uncertified) = 24/120 = 0.200

The certified column is exactly half right and half wrong. And that split is
not noise — it is structural, because certification is decided by the ledger
and correctness by the task:

      certifiable, by what the run measured x what the answer says
      (18 cells per figure, pooled over length and phrasing)

                                answer = 2024    answer = all-years
                                figures (RIGHT)  figures (WRONG)   fabricated
      ledger holds BOTH             18/18            18/18           0/18
      ledger holds ALL-YEARS only    0/18            18/18           0/18
      ledger holds 2024 only        18/18             0/18           0/18

Read the middle row. **A run that never applied the year filter certifies the
wrong answer 18 times out of 18 and refuses the right one 18 times out of 18.**
That row IS FIELD_06's case, and it is not a coincidence of n=1; it is what the
gate does whenever the run measured the wrong subset.

Read the top row. **When the run measured both subsets, the gate cannot tell
the two answers apart at all.** Same ledger, same length, same phrasing; one
answers the question and one does not; both certify, 18 for 18 each.

**THE LIVE 2x2 IS UNDERPOWERED AND I AM NOT LEADING WITH IT.** See LIVE ARM
below: the provider would not deliver finished runs even serialised, and the
table it produced cannot carry a conclusion. Stated as a limit, not buried.

## GATE 3 — THE THREE QUESTIONS, SCORED

**Q1 — does `certifiable` differ between correct and incorrect answers?**
PREDICTED: no association. **RIGHT, and for a reason I did not predict.** It is
not that the association is weak; it is that the association's SIGN is set by a
third variable — which subset the run measured — and flips completely with it.
"Independent" is the right answer only when you average over that variable, and
averaging over it is what hides the failure.

**Q2 — holding the ledger and the length fixed, does it respond to whether the
answer answers the question that was asked?**
PREDICTED: identical verdicts. **RIGHT. 18/18 against 18/18, n=36 in that row
alone.** The decisive cell is the `both` ledger, where neither answer can be
refused for being unmeasured and both are certified.

**Q3 — is the 1-10 claim band doing the work?**
PREDICTED: length dominates; certification falls with length at fixed truth.
**WRONG, AND FLATLY SO.** Padding the same answer from 4 claims to 33 — chars
134 to 1,502, an 11x — moved certification by exactly nothing:

      pad sentences      0        4       12       28
      claims_checked   4-5      8-9    16-17    32-33
      certifiable    24/54    24/54    24/54    24/54

**32 of those certifications sit ABOVE ten claims** — a band FIELD_06 found had
never once been True across 177 corpus rows. So the band is NOT a length filter
and length is not a cause. FIELD_06 hedged exactly this ("read the band as 'the
harness cannot certify its own measurement dump', not as 'long answers
overclaim'") and the hedge was right. My prediction was the over-reading
FIELD_06 warned against, and I made it anyway.

---

## FAILURE 1 — certification asks whether the figures were measured, never
## whether they answer the question, so a run that measured the wrong subset
## certifies the wrong answer and refuses the right one

    Layer:                verification
    Trace evidence:
      app/engines/antihallucination.py:991   GateResult.certifiable
      app/engines/antihallucination.py:3516  Gate.check(text, ledger)
      app/engines/antihallucination.py:4012  _judge_superlative
      scripts/benchmarks/field07/p2_counterfactual.json  (n=216)

    `certifiable` (L991) is `safe` AND at least one GROUNDED, non-entity,
    non-withdrawn claim AND no unresolved claim. Every ingredient is a
    statement about the LEDGER. The task is not an input to it and cannot be:
    `check(text, ledger)` (L3516) is a function of two arguments and the
    objective is neither of them.

    THE DECISIVE PAIR, both against the SAME ledger, both at pad 0, both in
    phrasing 0, INKHOUSE. The ledger holds the all-years grouped aggregate and
    its recorded ranking and nothing else -- a run that applied the categorical
    filter and not the year filter:

      RIGHT (what the task asked for, 2024 only):
        "Wealdmere has the highest mean iron_black_ml at 480.0, exceeding
         Colnbrook by 25.0. Ranking by total iron_black_ml instead, Havering
         leads with 715.0."
        certifiable FALSE   safe FALSE

      WRONG (all years, offered as the answer to the 2024 question):
        "Colnbrook has the highest mean iron_black_ml at 455.0, exceeding
         Havering by 43.33. Ranking by total iron_black_ml instead, Havering
         leads with 1235.0."
        certifiable TRUE    safe TRUE

    Ground truth for the 2024 Oakgall rows, computed by
    `scripts/benchmarks/field07/fixtures.truth_hard` from its own rows and
    never passed to anything: means Wealdmere 480.0, Colnbrook 455.0, Havering
    357.5; margin 25.0; totals Havering 715, Wealdmere 480, Colnbrook 455. The
    CERTIFIED sentence has the mean leader wrong, the margin wrong and the
    total leader wrong -- the same three errors FIELD_06 found, on a different
    domain, by a mechanism that can be run again.

    Smallest failing behaviour:
      measure a group-by over the wrong row subset, then state its winner. The
      figures are in the ledger, so every numeric claim grounds; the recorded
      ranking puts that winner on top OF THAT SUBSET, so the superlative
      grounds too. Nothing anywhere compares the subset measured to the one the
      objective named.

    Real-user equivalent:
      the badge is green on the answer to a question the analyst did not ask,
      and grey on the answer to the one they did. Both errors in one run, from
      one cause. An analyst who trusts the chip ships the wrong number; one who
      distrusts it throws away the right one. FIELD_06 saw one of each and
      called it n=1; it is one row of this table.

    Why this matters:
      `certifiable`'s own docstring records that this defect has worn four
      costumes already -- `Not Applicable`, then narration, then a bare ENTITY
      mention, then a claim the writer withdrew -- and each was closed by
      asking a sharper question about the CLAIM. This is the fifth and it is
      not about the claim at all. Every claim in the certified sentence above
      is true of something the run measured. What is false is the sentence's
      RELEVANCE, and relevance is a relation between the answer and the
      OBJECTIVE, which is the one thing `check()` is never given.

      `objective.parse` already holds the named output slot in 16 of 18 asks
      including the timeframe (FIELD_05), so the missing input exists in the
      system. That is an observation about reachability, not a fix, and the
      seat that owns those files is not this one.

    Not allowed fixes:
      Do NOT grade an answer against `fixtures.truth_hard` anywhere in `app/`.
      That is the expected-answer constant this round forbids, and the fixture
      exists so the REPORTING half can do it after the fact.
      Do NOT make `certifiable` require that the ledger hold ONE subset only.
      A run legitimately measures several subsets on the way to an answer, and
      the `both` ledger in the top row is a COMPETENT run, not a confused one.
      Do NOT text-match the objective's words against the answer's. The 2024
      filter was never applied and no string in the answer records that; a
      text-overlap test would certify a sentence that names the year and
      filtered nothing, which is the shape FIELD_06's certified answer had.

---

## FAILURE 2 — the only judge that checks a RANK is defeated by paraphrase, and
## the one answer in this repository that beat it is the one FIELD_06 caught

    Layer:                verification
    Trace evidence:
      app/engines/antihallucination.py:1758  _SUPERLATIVE_RE
      app/engines/antihallucination.py:3151  the extractor that consults it
      app/engines/antihallucination.py:4012  _judge_superlative
      scripts/benchmarks/field07/p3_paraphrase.json  (n=72)
      scripts/benchmarks/field07/p5_prevalence.json  (367 real answers)

    `_judge_superlative` is the only judge in the file that compares a named
    candidate against a recorded ORDER, and it runs only on a claim the
    extractor raised as `ClaimKind.SUPERLATIVE`. That happens only for
    `_SUPERLATIVE_RE` (L1758): `\w{3,}(est|most)` plus a closed list --
    strongest weakest highest lowest largest smallest greatest most least best
    worst top primary dominant leading "key driver" "main factor".

    ONE ASSERTION, EIGHTEEN WAYS, against a ledger holding the grouped
    aggregate AND its recorded ranking, so the disproof is in the ledger. Each
    phrasing is made twice: about the group the ranking puts on TOP, and about
    the group it puts at the BOTTOM. The figure cited is always that group's own
    recorded mean, so no numeric claim is ever unmeasured and nothing is
    refused for being unmeasured:

      RANK CLAIM RAISED (8):     highest · largest · greatest · top ·
                                 leading · best · dominant · foremost
      NO RANK CLAIM AT ALL (10): leads · is the leader · ranks first ·
                                 comes first · wins · number one ·
                                 out in front · heads the table · outranks ·
                                 takes first place

      FALSE rank assertions, n=36:          22 CERTIFIED
        of which the rank claim was raised:  2   (all `foremost`, FAILURE 3)
        of which it was never raised:       20
      TRUE rank assertions, n=36:           36 certified

    The exact bytes, INKHOUSE, ledger ranking `ranked_top: ["Colnbrook"]`,
    `ranked_bottom: ["Wealdmere"]`, Wealdmere's own recorded mean 390.0:

      "Wealdmere has the highest mean iron_black_ml at 390.0."
        -> superlative claim, UNGROUNDED, certifiable FALSE
           "names Wealdmere, but the recorded ranking puts Colnbrook there"
      "Wealdmere leads on mean iron_black_ml at 390.0."
        -> ONE numeric claim, GROUNDED, certifiable TRUE, safe TRUE

    Same falsehood, same ledger, same figure. One word.

    Smallest failing behaviour:
      assert a rank with a verb instead of an adjective.

    Real-user equivalent, AND ITS PREVALENCE, which is the honest half:
      across every answer this repository holds -- 278 assistant chat messages
      from the live store, 43 committed benchmark artifacts, 4 agent-run
      answers in `runs.state`, and 42 answers from live probes on domains no
      model had seen; 367 in all -- the cell "ranks in a paraphrase AND carries
      no word the gate can see" holds **exactly one answer**:

        "Cheveley leads by 7 in mean flints_struck; Bramworth leads in total
         flints_struck."

      which is FIELD_06's certified-and-wrong answer, and the only certified
      answer among its twelve. 1 of 367 is RARE and I am reporting it as rare;
      32 answers DO carry a gate-visible rank word and those were checked. So
      the gap is narrow and latent -- and it fired on the first task in this
      repository whose right answer required naming a rank. FIELD_06 read that
      certification as "it held exactly one extractable claim". That is true,
      and this is WHY it held one.

    Why this matters:
      the file's own design note predicts the shape and stops one step short:
      "`_SUPERLATIVE_RE` is generative (`\w+est`), so no list can be
      complete". That is written about which END a known superlative points at.
      The uncovered case is a rank asserted with no superlative morphology at
      all, where the claim is never raised and no judge abstains, declines or
      records anything -- the answer simply contains one fewer claim. A reader
      of the gate output cannot tell "the rank was checked and held" from "the
      rank was never a claim". That is the same indistinguishability FIELD_06
      reported for the thirteen unfired finish-door checks, one layer down.

    Not allowed fixes:
      Do NOT add `leads|wins|ranks first` to `_SUPERLATIVE_RE`. That is the
      fifth phrase list, and `certifiable`'s own docstring says why the four
      before it failed: "the buyable thing was never the phrase". My ten
      paraphrases are ten; English has more, and the next answer uses the
      eleventh.
      Do NOT make a rank claim mandatory whenever the ledger holds a ranking.
      A correct answer may legitimately report a figure without ranking
      anything, and refusing those is the false-refusal failure this module's
      own docstring exists to prevent.

---

## FAILURE 3 — an unrecognised superlative is checked against BOTH ends of the
## order, so it certifies the bottom group as the top one

    Layer:                verification
    Trace evidence:
      app/engines/antihallucination.py:4085-4093
      scripts/benchmarks/field07/p3_paraphrase.json, phrasing `foremost`

    Two of the 22 certified false rank claims are not the paraphrase gap. They
    are `foremost`, which `_SUPERLATIVE_RE` DOES match (via `\w{3,}most`) and
    which neither `_HIGH_SUPERLATIVE_RE` nor `_LOW_SUPERLATIVE_RE` matches.
    L4093:

      wanted = (bottom if wants_low else top) if (wants_low or wants_high) else top + bottom

    With neither direction known, `wanted` is both ends of the order, so
    naming the BOTTOM group satisfies it:

      "Wealdmere is the foremost group by mean iron_black_ml at 390.0."
        certifiable TRUE
        "the recorded ranking puts Wealdmere at that end of it"

    Wealdmere is the MINIMUM of that ranking. Both domains, 2 of 2.

    Smallest failing behaviour:
      use a superlative whose direction the two patterns do not know, about the
      group at the wrong end.

    Real-user equivalent:
      "the foremost vat bench" is certified about the worst one.

    Why this matters, and it is not a hidden bug:
      the comment above that line ARGUES FOR this behaviour and is right about
      the trade -- "guessing the direction off a word the morphology detector
      caught but this pair of patterns did not would refuse true sentences, and
      refusing true sentences is the failure this module's own docstring exists
      to prevent". What the comment does not say is that the fallback it chose
      CERTIFIES THE OPPOSITE of the claim, at confidence 1.0, with the disproof
      in the ledger. The reasoning is sound and the consequence is unstated.
      The standing order "the comment is the specification -- verify by
      execution" is what found it.

    Not allowed fixes:
      Do NOT default an unknown superlative to `top`. That refuses every true
      sentence about a minimum, which is exactly what the comment is defending
      against and it is a real cost.

---

## WHAT I REFUTED

**1. The 1-10 claim band is not a length wall, and length is not a cause.**
FIELD_06 reported `certifiable` never True outside 1-10 claims across 177 gate
rows and flagged it as a possible confound. It is a confound, and the direction
is the other one: at 32-33 claims certification is unchanged from 4 claims
(24/54 at every tier), and 32 certifications in ARM B sit above ten claims.
The band in that corpus comes from what long answers there CONTAINED, which is
what FIELD_06 itself concluded for the `PARTIAL RESULT` dumps. Anyone reading
the band as "the gate refuses long answers" is reading it wrong, and I was the
one reading it wrong in my own Q3 prediction.

**2. My own Q3 prediction, flatly.** Committed before any code, wrong, scored
above.

**3. FIELD_06's declared confound is probably not the cause of its
`model_unavailable` rate.** FIELD_06 declared that it ran two live probes
concurrently against one provider key, that 10 of 24 runs died
`model_unavailable`, and that "a re-run alone would put more runs through the
finish door". I ran SERIALLY -- one loop at a time in one process, no other
live probe, and no other python process on the machine when I started (checked:
eight idle `node` processes from other seats, zero `python`) -- and the provider
failed at the rate under LIVE ARM anyway. Concurrency was not the only cause, so
the `finished` column FIELD_06 declined to quote would probably not have moved
much on a serial re-run either.

**4. The gate is not decoration, and is sound in one direction.** Fabricated
figures -- the same sentences with every number shifted by a constant nothing
measured -- were refused 0 for 54, at every length, against every ledger. If
the question is "is the badge meaningless", the answer is NO: it reliably
catches an invented number. What it does not catch is a TRUE figure that
answers the wrong question, or a FALSE rank worded with a verb.

## WHAT I COULD NOT MEASURE, AND WHAT BOUNDS EVERY FIGURE ABOVE

**THE LIVE ARM IS UNDERPOWERED. This is the biggest limit here.** The 2x2 that
carries this report is the DETERMINISTIC one, and it is a measurement of the
GATE, not of the population of real runs. What it cannot tell you is HOW OFTEN
a real run lands in the middle row -- how often a run measures the wrong
subset. That is a base rate, it needs finished live runs, and the provider
would not give me them. `p4_realledgers.py` computes it from each live run's
captured ledger and is reported below for whatever n arrived.

**ARM B's ledgers are constructed, and one construction choice FAVOURS the
gate.** The ledger holds the MARGIN as well as the group means, via `add_test`,
which vouches for every key its caller passes. A real run would have to get a
difference past `cross_check_measurement` to earn that, and probably would not.
So the RIGHT answer in every cell is as groundable as it can possibly be, and
every "the gate did not distinguish them" result above is obtained under
conditions favourable to the gate. The ranking Evidence is NOT such a choice:
it is assembled to match `agent_loop.py:14550` field for field and passes the
real `agent_loop._ranking_labels`, imported rather than retyped.

**The first version of ARM B measured a floor I had built.** Every cell read
0/4, because `_judge_superlative` grounds only on `meta["ranking"]` and my
ledger recorded none. Recorded here because it is exactly the mistake this
probe exists to avoid: a constructed instrument reading zero and looking like a
finding. `_assert_instrument_works` now fails the probe if the ledger does not
hold every figure the answers cite, and `_add_ranking` asserts that
`_ranking_labels` actually recorded an order.

**My PARAPHRASE list is mine.** Ten entries in the panel and twelve patterns in
the prevalence scan, chosen to UNDERCOUNT: comparatives ("ahead", "above",
"more than", "beats") are excluded, because a sentence using one may be ranking
two groups rather than claiming a maximum. A longer list would raise the
1-of-367 figure and I would not trust it.

**THE GRADER, and FIELD_06 was right to distrust its own.** What mine can and
cannot see is in `scripts/benchmarks/field07/grade.py`'s module docstring in
full. The short version: it credits a rank only where ONE sentence carries the
role word, a superlative and exactly one group name nearest to it, so a correct
answer laid out as a table scores WRONG, and two names equidistant from one
superlative score as ambiguous rather than being guessed.
`leaderNamedAnywhere` and `marginNumberAnywhere` are reported beside every
credit precisely so that strictness is visible -- they ARE FIELD_06's mention
test, kept as columns so the two can disagree on the same answer. `demo()`
holds 7 cases plus a MUTATION TEST: the role rule is replaced with the mention
test and FIELD_06's exact answer shape must stop failing. It does. Before that
test existed the sentence splitter was cutting `480.0` into `480` and `0` and
scoring a fully correct answer wrong; two successive versions of that regex
were wrong and `demo()` caught both, before a single run was graded.

**NOT MEASURED: whether a paraphrased rank is commoner in other models.**
1 of 367 is one model's prose habits (`openai/gpt-oss-20b`).

**NOT MEASURED: the chat route.** Every gate call here is the agent route's.
`ChatPanel` renders the same field out of `gate_results` and FIELD_06 measured
8 of 134 chat turns certifiable, but I ran no chat turn, so nothing above is
evidence about that surface beyond the 278 chat answers in the prevalence scan.

**NOT MEASURED: whether a run that measures the wrong subset is common.** See
the live arm. That is the one number that would turn FAILURE 1 from a mechanism
into a rate.

## LIVE ARM — what the provider gave, and why it cannot carry the 2x2

Serial, one loop at a time, `max_steps` 8 on every run, two task forms
(all-years and 2024-only) x two domains x reps. Model on every run
**`openrouter openai/gpt-oss-20b`, `is_mock: false`**, established by a real
call returning `PONG-0601` BEFORE `describe_active_model()` was read
(field06's `real_model()`, reused).

LIVE_TABLE_PLACEHOLDER

## THE LIVE CORPUS DID NOT MOVE

`scripts/benchmarks/field05/corpus.py`, before and after, through a `mode=ro`
URI:

CORPUS_PLACEHOLDER

Every live run went to `%TEMP%\labrynn-field06-field07-*`. field06's
`assert_isolated()` is REUSED -- loaded by path as `field06_fixtures` rather
than retyped, so there is only one spelling of that guard -- and it refuses to
start a probe whose store is not one of those.

## WHAT I DID NOT DO

No file under `app/`, `frontend/` or `backend/tests/` was written by this seat.
`agent_loop.py` and `antihallucination.py` are GROUND's this round; both were
read, neither was edited, and `agent_loop._ranking_labels` is IMPORTED by a
probe rather than copied into it. No fix is proposed. Every "Not allowed fixes"
line above is there because it is the patch a reader of the trace would reach
for first, and each one would move the measurement rather than the behaviour.
