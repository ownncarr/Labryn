# BUILD_CLIP2 — a clip chooses by what a sentence NAMES, not by where it sits

AGENT 2 (harness architect, instance C), 2026-09-25. **This section — Gate 3,
the three questions, and the deterministic measurement that chose the design —
is committed BEFORE any code in `app/`, per LOOP.md.**

Base: `c05abf6` on `main`. `app/engines/objective.py` md5
`76b60959690236b806d2ede62d9c959c` at the moment this was written; two other
Architects are in `agent_loop.py` and `antihallucination.py` and HEAD is
expected to move under me.

Model: `openai/gpt-oss-20b` via openrouter, verified REAL **before**
`describe_active_model()` — `invoke("Reply with exactly the word: PONG")`
returned `'PONG'` in **6.71 s**, then `{'provider': 'openrouter', 'model':
'openai/gpt-oss-20b', 'is_mock': False, 'reason': 'ok', 'max_input_tokens':
131072, 'capability_provenance': 'observed'}`.

---

## 0. WHAT I AM FIXING, AND WHY MY OWN LAST FIX WAS WRONG

`continuity_context` clips an ask that exceeds `CONTINUITY_CHARS`. It has now
been wrong twice, **in opposite directions**, and both times because the clip
selected on POSITION:

    ask[:CONTINUITY_CHARS]      head only    loses a requirement that sits LAST
    head + " [...] " + tail     both ends    loses a requirement that sits in the MIDDLE

AGENT 1 measured 6/6 separation against the first and 6/6 separation, inverted,
against the second. My commit message for the second said *"an ask names its
SUBJECT first and its CONSTRAINTS last"*. **That premise is measured false.**
A politely-closed ask ends with the courtesy, and the tail budget buys
*"thanks again for turning this round so quickly for us."*

Both clips are right on their own fixture and wrong on the other's, which is
the signature of a selector reading the wrong variable. **Position is the
wrong variable.** A requirement can sit anywhere in an ask. What it cannot do
is name nothing.

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?** Yes, and here is the user without a benchmark noun in the sentence: an
analyst opens a session with one long message — where the data is, which
source to trust, the one restriction that matters, how they want it laid out,
and a thank-you — then sends *"now break that down by crew as well."* The
restriction is dropped from the second turn's contract, the contract reports
`parsed=True`, and the finish gate certifies a run against a contract that
does not contain the only thing the user insisted on.

**Frequency, measured first, because that rule outranks the other three.**
Real corpus, `sqlite3 ... mode=ro`, 136 recorded asks over 111 projects:

    median ask                                  239 chars
    p90 / p99 / max                       320 / 805 / 805
    asks over CONTINUITY_CHARS (400)      10 of 136   (7.4%)
    asks INSIDE a multi-run project        46
      ...of those, over 400                 7 of 46   (15.2%)
    multi-run projects (conversations)     21 of 111

So the clip fires on about one ask in seven **of exactly the asks that get a
continuity context at all**. This is not a 2-3-failure capability.

**2. What does this still REFUSE?** Everything BUILD_CONTINUITY2 refused —
carry-forward, follow-up detection, the transcript, another project's
conversation — and on top of that:

* It refuses to raise `CONTINUITY_CHARS`. The bound does not move, so the
  measured 322 tokens at the ceiling, flat in turn count, is unchanged.
* It refuses to POOL the budget across asks, which was the other candidate and
  is measured below rather than dismissed.
* It refuses a word list. There is no lexicon, no pleasantry pattern and no
  constraint-phrase pattern; **the selector contains no alphabetic literal at
  all** and a test greps the implementation to keep it that way.
* It still refuses to carry answers (item 2/3 below), and it still drops
  something and marks the gap so a reader can see it.

**3. Would this exist if the model were better?** Yes. It is a budget
allocator: it decides which bytes are sent. No model can read text that was
never put in front of it.

## 2. MEASURE BEFORE YOU DESIGN — THE THREE-WAY, DETERMINISTIC

The last fix was designed from an intuition and cost a round, so this one is
chosen by execution before a line of `app/` moved. `backend/c3/selectors.py`
holds all three clips side by side; `backend/c3/fixtures.py` holds the asks.

**GATE 2 domains: KELP** (a cutter's landing sheet — beds, fronds, holdfasts)
and **ESPALIER** (a trained-fruit wall book — cordons, rootstocks, scions).
Grepped across `ledgers/`, `app/`, `tests/`, `scripts/` before use: `kelp`,
`frond`, `holdfast`, `stipe_`, `espalier`, `cordon`, `rootstock`, `scion`,
`grafting` — **0 hits each**. Neither is among the ~80 domains this effort has
spent (`sericulture` and `luthier` were checked first and are both spent —
BUILD_VIZ2 and BUILD_SUFFICIENCY). The two share no noun, no column, no unit.

**The same sentences, the requirement moved.** One subject sentence, one
provenance sentence, one stability sentence, one closing courtesy, and one
requirement naming a field and a threshold — assembled three ways, 640 and 653
characters, both over the 400-char bound. Every fixture also carries a
DISTRACTOR numeric field the requirement does not name.

    case               HEAD   MID    SENT      <- SENT is the proposal
    kelp/head          KEEP   KEEP   KEEP
    kelp/middle        KEEP   LOST   KEEP
    kelp/tail          LOST   KEEP   KEEP
    espalier/head      KEEP   KEEP   KEEP
    espalier/middle    KEEP   LOST   KEEP
    espalier/tail      LOST   KEEP   KEEP
    wordless/tail      LOST   KEEP   KEEP
    wordless/middle    KEEP   LOST   KEEP
    basketry/tail      LOST   KEEP   KEEP      <- the shipped suite's own fixture
                        5/9    6/9    9/9

**HEAD and MID are each wrong on a third of the positions, in opposite
thirds.** That is AGENT 1's two measurements in one table, re-derived here
rather than quoted.

## 3. WHAT I SELECTED ON INSTEAD OF POSITION

**A sentence's claim on the budget is what it NAMES.** Two rules, in order:

1. **Evidence.** Count the tokens in the sentence that contain a digit or an
   underscore — `holdfast_score`, `4`, `bed_a_cuts`, `2031`. A requirement
   names a field or a value or both. *"thanks again for turning this round so
   quickly for us"* names nothing and scores 0. This is a SHAPE, not a word:
   the regex is `\w*[\d_]\w*` and it has no letters in it.
2. **Cost.** At equal evidence, keep the CHEAPEST sentence first, because the
   clip's job is to retain as much of the ask as the budget allows and the
   sentence that costs most per unit of named content is the first thing that
   should go.

Then the survivors are put back in the ASK'S OWN ORDER and every gap is marked
` [...] `. Nothing is reordered, nothing is rewritten, nothing is inserted.

Rule 2 is not decoration — it is measured. With order alone as the tie-break
the selector scores 8/9; the `wordless/tail` row (a requirement that names
neither a field nor a value, placed last, against equally wordless filler) is
the one it loses, and cheapest-first recovers it. Both tie-breaks are in the
table above under SENT = cheapest-first.

**Why this is not "keep the sentences that look like constraints", which
AGENT 1 forbade.** That prohibition is about matching constraint PHRASING —
*exclude*, *only*, *at least* — which is a lexicon in a false beard. This rule
never reads a word. It keeps the SUBJECT sentence too (`frond_kg`,
`stipe_len_cm` are names), and it would keep a sentence naming a file or a
year with no constraint in it anywhere. It ranks sentences by how much of the
data vocabulary they carry, which is the same thing `ObjectiveContract` is
made of — a field and a value — expressed as a shape rather than as words.

## 4. THE CANDIDATE I DECLINED, AND THE NUMBER THAT DECLINED IT

**Pool the budget: bound the whole block at `CONTINUITY_ASKS *
CONTINUITY_CHARS` = 1,200 characters instead of bounding each ask at 400.**
The ceiling is identical, so it is free, and measured against the real corpus
it is dramatic: **no recorded ask reaches 1,200 characters (max 805), and
only 1 of 21 real conversations has a last-three-asks total over 1,200.** It
would delete the clip from 20 of 21 conversations outright.

**Declined, and this is the measurement that declined it.** Pooling pays for a
long ask by dropping an OLDER ask whole. BUILD_CONTINUITY2 measured what one
prior ask instead of two costs: **K=1 was wrong 6 of 6** — it recovers the
near turn and invents the quantity the far one named. So pooling trades a
failure measured at 15% of in-conversation asks for one measured at 0/6 when
it fires, and the shipped suite already pins the direction
(`test_one_enormous_ask_is_clipped_rather_than_dropped`: *"skipping an
over-long ask entirely turns the bound into a silent loss of exactly the turn
most likely to carry the requirements"*). **And it does not remove the
selector anyway** — 1 of 21 conversations still overflows a pooled budget, so
the within-ask choice still has to be made, and made correctly. Pooling is
therefore an optimisation on top of a fix, not the fix. It is not built.

## 5. THE PLAN

One function, `_elide` in `app/engines/objective.py`, rewritten; no signature
anywhere changes; `agent_loop.py` is not touched. `CONTINUITY_ASKS` and
`CONTINUITY_CHARS` do not move. The two tests that pin the clip are amended
with the reason in the docstring and no assertion weakened.

---

# PART TWO — WHAT WAS BUILT AND WHAT IT MEASURED

Written after the code. Everything above this line was committed at `b00f6dc`,
before `app/` moved; the fix is `6c99402`.

## 6. ITEM 1 — THE CLIP

    Invariant:
      When an ask does not fit the continuity budget, what is given up is
      decided by what a sentence NAMES and never by where it sits. No sentence
      naming a field or a value is surrendered for one that names neither; the
      survivors keep the ask's own order; every gap is marked.

    Engine boundary:
      `objective` owns the CONTEXT -- which earlier text reaches an extraction
      and how much of it. The clip is inside `continuity_context`, one private
      function, one module. No signature changed, no caller changed,
      `agent_loop.py` was not touched, and `_prior_asks` still owns whose text
      it is.

    General fix:
      `_elide` ranks the ask's sentences by (evidence, cost): evidence is the
      count of tokens carrying a digit or an underscore, cost is the sentence's
      length. It fills the budget from the top of that ranking, restores the
      ask's own order, and marks each gap. Nothing is rewritten, reordered or
      inserted; the bound is unchanged.

    Why this helps real users:
      The commonest shape of a long opening message is file, caveats, the one
      requirement, a formatting request, thanks. The requirement is wherever
      the user put it, and both shipped clips threw away a third of the
      positions. A dropped requirement does not report as a loss -- the
      contract still says `parsed=True` -- so the finish gate certifies the run
      against a contract missing the only thing the user insisted on.

    Why this is not benchmark-specific:
      It reads no word, no column, no dataset and no domain. Two fresh domains
      sharing no vocabulary, three requirement positions each, plus the shipped
      suite's own two domains. `test_the_clip_has_no_vocabulary_in_it` parses
      the module and asserts the ranking patterns contain no letter outside a
      regex escape and that `_elide` holds no string literal but its marker.

    Synthetic regression:
      `tests/test_a_clip_drops_what_names_nothing.py`, 35 tests, KELP and
      ESPALIER, every fixture carrying a distractor numeric field the
      requirement does not name. It covers HEAD, MIDDLE and TAIL -- the third
      of which the fix it replaces was never tested against -- and re-derives
      the two position clips in CI so the comparison cannot rot into a quote.

    Risk:
      A requirement that names neither a field nor a value, competing against
      filler that also names nothing. There the evidence rule is silent and
      only cost is left. It recovered the measured case and it is a heuristic;
      `test_a_requirement_that_names_nothing_still_beats_filler_that_names_
      nothing` pins that case, so the ledger's honesty about it has to be
      revised with it if it ever breaks.

    Acceptance criteria:
      Requirement recovered in the filed CONTRACT at all three positions, in
      both domains, three replicates; head and tail not regressed; the bound
      and the 322-token ceiling unmoved; turn 20 pays what turn 4 pays; the
      two pinned suites green with no assertion weakened.

### THE THREE-WAY, LIVE, THROUGH `continuity_context -> parse`

Real model, `known_fields` carrying the distractor first, three replicates,
36 calls. The measurement is whether the requirement's FIELD survives into the
filed contract's constraints -- not whether the text survived, which the
deterministic table in §2 already settled.

    requirement sits    MID (shipped)    SENT (this fix)
      head                 6 / 6            6 / 6
      middle               0 / 6            6 / 6      <- 6 of 6, zero overlap
      tail                 6 / 6            6 / 6
      TOTAL               12 / 18          18 / 18

`parsed=True` on 36 of 36 in BOTH arms, which is the point: the shipped clip's
six failures are reported as a contract with nothing missing.

### THE BUDGET, RE-DERIVED

    3 ordinary asks                                  54 tokens
    turn 4 == turn 20, ordinary                      54 == 54
    turn 4 == turn 20, asks that go through the clip 251 == 251
    3 asks at the clip ceiling                      322 tokens   (BUILD_CONTINUITY2: 322)

The ceiling is the same number to the token. `CONTINUITY_ASKS` and
`CONTINUITY_CHARS` did not move.

### THE FREQUENCY CLAIM IN §1, CORRECTED BY A HARDER MEASUREMENT

§1 priced this at 7 of 46 in-conversation asks. Rendering **every recorded
turn of every recorded project through both modules** gives a sharper and less
flattering number:

    renders: 136    byte-identical base vs live: 136    moved: 0
    turns whose rendered continuity window holds an ask over the clip: 0

**Not one recorded turn in the corpus would have been clipped**, because the
ten long asks are first asks or last asks: nothing follows them in their
project. So this fix changes nothing that has already happened, which is the
strongest possible "nothing blocks" -- and the corpus cannot price how often it
WILL fire, because continuity is one day old and 20 of the 21 multi-run
projects are benchmark re-runs with short asks.

What justifies the patch is therefore not frequency. It is that this is not a
new capability at all: it is a shipped one measured wrong twice, whose failure
when it does fire is total (6 of 6, twice, in opposite directions), whose cost
is zero tokens, and which AGENT 1 produced on the first try by driving the
production line with a realistic opening message. **Frequency-before-capability
governs what to BUILD; it does not license leaving a shipped decision wrong.**

## 7. ITEM 2 — "THAT DIDN'T WORK, TRY THE OTHER FILE". OUT OF SCOPE, MEASURED

    Invariant:              none proposed
    Engine boundary:        the missing fact is a RUN OUTCOME. `objective`
                            renders context; `agent_loop._prior_asks` owns
                            whose text it is and is the only place a run's
                            status can enter. Two Architects are in that file.
    General fix:            not built -- see the measurement
    Why this helps users:   it would not, on this evidence
    Synthetic regression:   none written; nothing shipped
    Risk:                   the risk is in BUILDING it
    Acceptance criteria:    a measurable change in the invented-file rate.
                            0 of 6 paired replicates showed one.

**Engaging with BUILD_CONTINUITY2 §8.1 rather than routing around it.** Its
reason for not carrying answers is that they are model-written prose,
unbounded, a different trust story. That reason is about ANSWERS. A run's
terminal status is none of those things: it is harness-written, one word, and
already durable -- `store.project_runs` returns it in the same row
`_prior_asks` already reads the objective from. So there IS a route that does
not contradict §8.1, and it was measured instead of argued.

**The measurement, 12 calls, two domains, three replicates each.** Turn 1 names
a file and a filter; turn 2 is *"That didn't work - try it on the other file
instead."* Arm A is today's context. Arm B adds one harness-written line:
*"The run that answered ask 1 did not complete; no answer was produced for
it."*

    arm                 parsed   names a file   invents a file
      asks only          6/6         0/6             0/6
      asks + outcome     6/6         0/6             0/6

**Two findings, one of them against the finding that sent me.** The half that
reproduces is that the follow-up's one subject -- the file -- is unresolved in
6 of 6 while the contract reports itself fully parsed. The half that does NOT
reproduce is the invention: FIELD_03 measured 1 of 3 inventing a sibling
filename; I measured **0 of 6 across two domains**. Against LOOP.md's own
noise floor (3 of 10 tasks flip on identical code; ~400 runs to detect a 10pp
move) 1 of 3 and 0 of 6 are the same number, and the invention is not
established.

**And the proposed fix moved nothing.** Arm B is identical to arm A on every
field that matters, 6 of 6. The outcome line is cheap, honest and available --
and it does not change the extraction. Building it would be a longer prompt
with no smarter harness, which LOOP.md rejects by name.

**What would actually be needed**, so the next round does not re-derive it: the
follow-up says *the other file*, and resolving it requires knowing which files
exist. P1 measured what the one mechanism that does that costs today -- it
lists the host's application directory and names `.env` first. So the honest
state is an UNRESOLVED source, and the place that can record "unresolved" is a
source slot the contract does not have. That is a contract change, not a
context change, and nothing measured says a reader wants it yet.

**If a future owner of `agent_loop.py` wants the outcome line anyway**, this is
the whole change, verbatim, and it needs no change in `objective` at all:

    # app/engines/agent_loop.py, in _prior_asks, replacing the list comp:
                asks = [
                    str(row.get("objective") or "")
                    + ("" if str(row.get("status") or "") == "complete"
                       else "  [this ask produced no completed answer]")
                    for row in rows
                    if row.get("id") != self.run_id
                    and not str(row.get("id") or "").startswith("plrun-")
                ]

**I measured it and did not ship it.**

## 8. ITEM 3 — "NO, THAT NUMBER IS WRONG". OUT OF SCOPE, MEASURED

    Invariant:              none proposed
    Engine boundary:        the missing fact is that an ANSWER was delivered
                            and rejected. `objective` never sees an answer
                            before the run; the gate and the loop do.
    General fix:            not built
    Why this helps users:   it would; that is not the question that decided it
    Synthetic regression:   none written; nothing shipped
    Risk:                   a detector keyed on contract equality fires on
                            every repeat, measured below
    Acceptance criteria:    a lexicon-free signal separating a correction from
                            a repetition. There is none in the contract: 6/6.

**FIELD_03's finding reproduces exactly, and the CONTROL it did not run is
what decides the scope.** Two domains, three replicates, plus each domain's
turn-1 contract as the reference:

    turn 2 is...                         contract identical to turn 1's
      "No, that number is wrong.
       Check it again."                            6 of 6
      turn 1, repeated verbatim                    6 of 6
    correction contracts that also appear among repeat contracts: 6 of 6

So the contract cannot tell a correction from a repetition -- **and neither can
any deterministic rule built on it**, because the two produce the same object.
Contract equality was the one lexicon-free signal available in my file, and it
is measured to fire identically on both. The corpus says the false-positive
half is real and not hypothetical: **10 of the 21 multi-run projects contain a
later ask byte-identical to an earlier one.**

That leaves exactly two routes and both are refused here:

* **A schema slot the model fills** ("does this ask dispute an earlier
  result?"). It is lexicon-free and needs no second call. Nothing in the
  harness would read it, because the thing that would have to act on it is the
  plan, in `agent_loop.py`. A slot nobody consumes is a longer prompt with no
  smarter harness -- LOOP.md rejects it by name, and BUILD_CONTINUITY2 §8.6
  already refused a field for the same reason.
* **The loop recording that an answer was delivered and then disputed.** That
  is the right fix and it is not in a file I own. It is also not a context
  change: the correction has to reach the PLAN, or the harness recomputes the
  same number by the same route and the user reads it as being argued with.

**What a follow-up can still refer to that the contract cannot name**, as of
this round: the previous ANSWER (§8.1, unchanged, and item 3 now measures the
consequence at 6/6); the previous OUTCOME (item 2, measured, and the obvious
fix measured not to help); anything older than three asks (§8.2, unchanged);
and -- newly bounded rather than newly opened -- whatever a clip dropped,
which is now only text that named nothing.

## 9. NOTHING BLOCKS

* **The filed tuple is unchanged for every run this work does not concern, by
  execution and not by construction.** All 136 recorded asks rendered through
  both modules, base loaded BY PATH from a detached worktree at `c05abf6`,
  `base is not live` and `base.__file__ != live.__file__` asserted:
  **136 of 136 byte-identical.**
* **DOUBLE JUDGE, BOTH WAYS ROUND.** 36 real contracts from the live
  measurement, judged against 12 recorded answers (`workspace/*/findings.
  labrynn`, read only), with `run_terms` and `cited` supplied so the coverage
  and arithmetic branches actually run:

        MODULE as the variable, contract fixed
          36 contracts x 12 answers, 4,296 slots,
          12,888 field-level comparisons, 0 differing
        CONTRACT as the variable, module fixed
          18 pairs x 12 answers, 2,184 slots,
          6,336 field-level comparisons, 828 differing,
          120 slot verdicts differing

  **0 is REQUIRED in the first, not merely expected**, because `check` did not
  change -- only `_elide` did -- so that run is a check on the measurement
  harness. The second is the fix's actual effect on what the gate checks
  against, and 72 of the 120 differing verdicts are `filter:holdfast_score` and
  `filter:rootstock_vigour`: a slot that EXISTS under the new clip and does not
  exist under the old one. That is the requirement the gate had stopped
  checking, priced.
* **Preamble: 9,244 against a ceiling of 9,280, headroom 36 -- EQUALITY
  asserted through the real `tests/test_prompt_compression.alpha_reachable`
  fixture**, imported rather than rebuilt, via
  `test_the_preamble_did_not_move` (2 passed). Cost of this round: **0**.
  `parse` is confirmed BY READING to be a separate schema-constrained call
  with its own `SYSTEM` and its own budget, not the run preamble:
  `LabrynnLLM(scope=scope, temperature=0).complete(PromptPlan(stable=SYSTEM,
  volatile=volatile), schema=OBJECTIVE_SCHEMA, budget=Budget(
  max_total_tokens=8_000, max_calls=2, scope=scope))` -- no `tools=`, no
  `ACTION_SCHEMA`.
* **The store was not touched.** `mode=ro` before and after, identical:
  `runs 136 · run_nodes 3422 · run_edges 5066 · projects 111 · steps 235 ·
  mem 234 · socratic 17 · findings 4 · gate_results 4 · hypotheses 0 ·
  plans 3`. Every model call in this round was a direct `objective.parse`;
  `WORKSPACE_ROOT` was repointed at a tmpdir in the driver regardless.
* **Suites run** (the full suite is 3+ hours, so these are the affected ones,
  said plainly): the three clip suites plus Gate 1
  `test_no_benchmark_vocabulary_reaches_the_model`, `test_prompt_compression`,
  `test_the_preamble_did_not_move`, `test_the_objective_contract`,
  `test_the_objective_reaches_a_reader`,
  `test_the_contract_reaches_the_durable_record`,
  `test_a_name_the_question_never_said_is_not_a_requirement` --
  **236 passed, 0 failed.**
* **Known reds are exactly the known reds.** `test_integration_wiring` **2
  failed**, `test_promoted_tools_replay` **4 failed**; 6 failed, 23 passed.
  Same names, neither mine.
* **A SHARED TREE, PINNED AND SAID SO.** `antihallucination.py` moved twice
  under me -- md5 `ceb071e0d828717c93ef79ebfe752a90` when I started,
  `f8a6fffd673ffdb2bbd76579d0521399` when I finished, against
  `9c4936019a22a48f1110b1b11e21e72b` at `c05abf6`. It is ANOTHER Architect's
  change, it is in neither judged path, and **no number in this file is
  attributed to it**: the double judge holds `antihallucination` fixed and
  varies `objective`, which is the only module I own. HEAD moved once under me
  too (`8cde2f5`, BUILD_SENTENCE's gate-3 commit).
* **No `git stash`, no `checkout --`, no `restore`.** The base module was read
  from `git worktree add` at `c05abf6`, detached, outside the repo. Both of my
  commits were staged and committed in ONE command.
* **Spend.** **63 real model calls, 789 s of provider wall time** -- 1 PONG
  (6.71 s) and 62 `objective.parse` (36 for the three-way, 12 for item 2, 14
  for item 3), all `openai/gpt-oss-20b` at a ~2k-token prompt. **The 195 s
  model-decision wall fired 0 times**; the slowest single call was **95.9 s**.
  A single `parse` is not a run-unit, so this neither contradicts nor confirms
  FIELD_03's 71%.

## 10. WHAT THIS ROUND REFUSED

* A third position rule. The variable was wrong, not the split.
* A larger `CONTINUITY_CHARS`. One number clearing one fixture is the same bug
  at 800.
* The pooled budget, measured and declined in §4 with the number that declined
  it -- and it does not remove the selector anyway.
* A pleasantry list, a constraint-verb list, a stop-word list. Two lexicons
  have been deleted here and a third refused; this one is refused
  MECHANICALLY, by a test that reads the module's own source.
* Carrying the prior run's outcome (item 2) -- measured, 0 of 6, not shipped.
* A `disputes_prior` slot (item 3) -- a prompt wearing a function's clothes
  while nothing reads it.
* Any claim that item 2's invented filename is established. It did not
  reproduce, and saying so is the point of the loop.
