### [ROUND 1] WARDEN — `answer_certified` never reads the gate; it is `run_health` under a second name

**Tried:** Read `app/run_health.py` (whole file), `app/engines/antihallucination.py`
(EvidenceKind 60-144, Evidence/EvidenceLedger 203-575, Verdict/GateResult 601-800),
`app/engines/adjudicate.py` (1-50, 131-165, 567-640, 672-900),
`app/engines/agent_loop.py` (`_HARNESS_TO_MODEL` 772-797, LoopResult 4085-4145,
the finish block 4836-5150, `_adjudication_refusal` 7290-7330,
`_unsupported_claims` 8364-8385, `_gate_refusal` 8457-8545, evidence_count 5637-5656),
`scripts/benchmarks/grade.py` (140-225), `run_dabstep.py`, and all four stored
artifacts. Ran four read-only probes through `backend/.venv` reconstructing task 18's
ledger and re-running the live gate. **No file in `app/` or `tests/` was touched.**

---

**Result:**

## 1. THE CERTIFICATION PATH, END TO END

```
model emits  finish(answer=...)                      agent_loop.py:4837
  |
  v  strip harness text the model echoed back        :4839  _without_harness_feedback
  v  strip [[figure N]] placement tokens             :4839  _without_figure_placement
  |
  +-- ONE combined bounce, max once per run          :4868-4893
  |     blocking_adjudications()                     :7285   (adjudicate.py verdicts)
  |     _finish_with_no_answer / _abstained_on_a_measurement
  |     _unadjudicated_reproduction / _invented_formula
  |     _nothing_matched_a_rules_table / _selected_from_a_rules_table
  |     _answer_quotes_a_superseded_figure / _mislabelled_option
  |     _reported_as_confirmed
  |     -> REFUSED: text goes to `history` (model-facing only), `continue`
  |
  +-- unanswerable=true                              :4911-4932
  |     gate computed, stopped_reason = unanswerable | ungrounded, break
  |
  +-- _unresolved_rate_choice  (max 3)               :4948
  +-- _unresolved_reading_choice (max 3)             :4967
  |
  +-- THE EVIDENCE GATE                              :4983
  |     gate = AntiHallucinationEngine.check(answer, self.ledger)
  |     unsupported = _unsupported_claims(gate)  == gate.blocking  :8384
  |         (UNGROUNDED + CONTRADICTED only; UNVERIFIABLE, `unresolved`
  |          and `vacuous` deliberately do NOT refuse)
  |     -> <3 refusals: bounce to history, continue         :4986-4993
  |     -> 3rd:  stopped_reason = "uncertified", break      :4999-5004
  |
  +-- SETTLE (no refusal)                            :5066-5073
        grounded = self.ledger.has_grounding
        result.stopped_reason = "finished" if grounded else "ungrounded"
        result.gate = gate.to_dict()                <-- SERIALISED HERE
        + reproduction report / rate-clash note / _adjudication_refusal appended
  |
  v  on the way out                                  :5652
        result.evidence_count = len(self.ledger.items)     (was `.items()` -> bug)
  |
  v  LoopResult.health()                             :4122 -> app/run_health.py:assess
        run_health       = non-empty answer AND stopped_reason in ("finished","complete")
                           AND no HARNESS_NON_ANSWERS phrase in the model's own part
        answer_certified = run_health and not gate.get("blocking")      <-- THE HOLE
        evidence_count   = int(evidence_count)
```

## 2. HOW TASK 18 WAS CERTIFIED ON ZERO EVIDENCE — **both bugs, and they are separable**

**(a) The count was wrong. Already fixed, artifact predates the fix.**
`3047bfa "evidence_count was a call on a property, and a bare except hid it"`
(2026-09-17 00:18). The artifact is 00:15 — three minutes earlier. `EvidenceLedger.items`
is a `@property` (antihallucination.py:409); the loop called `len(self.ledger.items())`,
which raises `TypeError`, and a bare `except` turned that into a plausible permanent 0.
Today it reads `len(self.ledger.items)` and returns `-1` when the count cannot be taken
(agent_loop.py:5652). **Proof the ledger was NOT empty:** the run was filed `finished`,
and line 5068 files `finished` only when `self.ledger.has_grounding` is True, which
requires at least one item with non-empty content in `GROUNDING_KINDS`. Reconstructed
from the artifact: **2 grounding items**. So `evidence_count: 0` was a lie about a
ledger that held evidence.

**(b) Certification is genuinely reachable without evidence — and it is worse than
"without evidence". `answer_certified` never reads the gate at all.**

`assess()` does `(gate or {}).get("blocking")`. `GateResult.to_dict()`
(antihallucination.py:776-793) emits `blocking_count`, **not** `blocking`. Measured:

```
keys: ['blocking_count','certifiable','claims_checked','confidence',
       'safe','summary','vacuous','verdicts']
d.get('blocking') -> None
```

So the second conjunct is constant-True on every gate dict the product produces.
`answer_certified` is `run_health`, always. Measured, live code, empty ledger:

```
answer                                      claims blk certifiable  answer_certified
"SwiftCharge"            (grounded ledger)      0    0    False          True
"Atlantis Bank"          (EMPTY ledger)         0    0    False          True
"Churn rose 41.2% in Q3 among enterprise
 accounts."              (EMPTY ledger)         2    2    False          True
```

The last line is the whole finding: a fabricated sentence, a gate that produced two
BLOCKING verdicts, and the health report still says `answer_certified: true`.

**Why `run_health.demo()` passes anyway:** its own case builds the dict by hand —
`gate={"blocking": [{"claim": "0.4"}]}` (run_health.py:159). It asserts a key shape
that no producer in this repo emits. A self-check that validates a fiction.

**Three things mask it today, none of them the gate:**
- an empty ledger at settle is filed `ungrounded`, not `finished` (:5068);
- 3 gate refusals file `uncertified` (:5002);
- `unanswerable` is not in `HEALTHY_STOPS`.
All three kill it via `run_health`, so `answer_certified` currently carries **no
information beyond `run_health`** — which is exactly what MASTER's health table reported
as a gate hole. It is a gate hole, but the hole is a missing dict key, not a lenient rule.

**(c) The third, structural half, which fixing (a) and (b) does not close.**
DABstep's own answer format — "just the name of the card scheme" — guarantees
`claims_checked: 0`. A bare proper noun extracts no claim, so the gate is `vacuous`,
`certifiable: false`, `confidence: 0.0`, and `blocking` is empty **for the right
answer and the wrong one alike**. Measured: `"TransactPlus"` and `"Atlantis Bank"`
score identically. Nothing in the certification path ever asks whether the token in
the answer is the argmax of the table the run computed in step 5. Task 2768's
`"Not Applicable"` certifies the same way (`answer_certified: true`, 13 thrashing steps).
Short-form answers are structurally ungateable here, and `vacuous` — which correctly
refuses to refuse — is where that lands.

**(d) The artifact does not persist `result.gate`.** `run_dabstep.py`'s `_write()`
writes `health` and no gate row. So for every stored benchmark run the ONLY
certification signal a reader gets is the field we just proved is an alias.

## 3. `EvidenceKind` AND THE PROVENANCE RULES — both confirmed

**SANDBOX_STDOUT is not in `GROUNDING_KINDS`** (antihallucination.py:123-143). Confirmed,
and the comment names four routes that each re-opened it and were closed at the set
rather than per caller. What it buys: `run_python("print('pearson r = 0.9412, n = 99999')")`
cannot certify itself — the model authored the script, so its free stdout is the model's
own words in a subprocess costume, and citing it would make the gate circular. What it
costs: every figure a model computes itself is unciteable unless it is re-derived. That
cost was paid in full and then partly bought back by `REPLAYED_DERIVATION` — the harness
re-executes the model's procedure from the original uploads in a fresh sandbox and
compares bytes. That tier answers "is this what the data says under this procedure?"
and explicitly not "is this the right procedure?", and its docstring cites DABstep 2725
spending 18 steps in `run_python` as the reason it had to exist. Stdout is still
RECORDED (a denied observation stays visible); it just cannot support an assertion.
`_narrowed_to_result_block` and `_block_without_passengers` close the obvious laundering
channel: six invented keys printed beside one re-derived one no longer ride in.

**`CAUSAL_KINDS: frozenset[EvidenceKind] = frozenset()`** (line 144). Confirmed empty by
construction, with the reason in one sentence: Labrynn runs pearson and ANOVA, neither
licenses "X causes Y", and no amount of significance changes that. What it buys: no
causal claim can ever be GROUNDED, from any evidence, at any n — the strongest honesty
guarantee in the file and the one that cannot rot, because there is no entry to loosen.
What it costs: (i) a genuinely interventional result — an A/B test the user ran, an RCT
in an attached paper — is also refused, because no kind is admitted for it and
`has_interventional_evidence` (:557) has no way to graduate an item into the empty set;
(ii) `_gate_refusal` prints no route block for a causal claim (it has no producer), so
the model's only resolvable exits are "delete the claim" or "say so", which pushes
toward abstention on exactly the questions users most want answered. That is a
deliberate, correct trade at this maturity, but it is a real cost and it should be
written down, not discovered.

## 4. THE ADJUDICATION VERDICTS — there are **seven**, not six

`AdjudicationVerdict`, adjudicate.py:131-163. The module header (line 18) says seven;
the task brief said six, so I am flagging rather than assuming. `NULL_ESTABLISHED`
reads as the most recent addition (its docstring cites "MEASURED, alpha 10B").

| verdict | produced at | blocks? | reaches the user? | written for |
|---|---|---|---|---|
| ASSUMPTION_VIOLATED | :731 (`obs.unavailable_kind == "refused"`) | yes (:604) | yes, via `_adjudication_refusal` appended at agent_loop:5137 | **the harness** |
| INCONCLUSIVE | :733, :805, :825, :837, :847 | no | only through `gate`/finding payloads | the user (good prose) |
| TEST_MISMATCH | :742 (effect measure), :753 (controls), :774 (no falsifier evaluable) | yes | yes, appended at :5137 | **the harness** |
| REFUTED | :782 (falsifier fired), :796 (opposite sign, significant), :884 (NULL claim, significant effect) | yes | yes, appended at :5137 | mixed — content is user-grade, framing is not |
| SUPPORTED | :865 (precise null, NULL claim), :892 (normal pass) | no | via finding payload | the user |
| NULL_ESTABLISHED | :873 | no | via finding payload | the user (the best-written text in the file) |
| SUPPORTED_IN_SAMPLE_ONLY | :718-722 (`out_robust` downgrade) | yes (:605) | yes, appended at :5137 | mixed |

Two surfaces actually carry verdict text to a reader:
- `agent_loop.py:5132-5138` — when blocking adjudications stand, `result.answer` gets
  `"\n\n---\n" + _adjudication_refusal(blocking)` appended. `result.answer` is the field
  the loop hands back verbatim.
- `api/workflows.py:1273` — `"metricImpact": gate.get("summary")`, i.e.
  `GateResult.summary()` is rendered as a user-facing string.

**A second certification definition lives at `api/workflows.py:1266-1267**: the finding
uses `gate["certifiable"]` (safe AND ≥1 GROUNDED AND no `unresolved`) while the health
report uses the dead `blocking` lookup. Two answers to "was this certified" that
disagree by construction. For task 18: API would say False, health says True.

## 5. `_HARNESS_TO_MODEL` / `_without_harness_feedback` — what the deletion costs

`agent_loop.py:772-797`, applied once at `:4839`, to the model's raw `finish` argument.
Four markers: `"ADJUDICATION (the harness, not you)"`, `"REPRODUCTION (the harness, not
you)"`, `"FINISH REFUSED by the evidence gate"`, `"GROUNDING (the harness, not you)"`.
It splits on `\n\n` and drops **every paragraph containing a marker**, falling back to
the original if that would empty the answer.

**The fix is aimed at the wrong copy.** It removes harness prose the MODEL echoed. Six
lines of the same file — `:5137` — the HARNESS appends its own text in the same voice,
after the strip has run, into `result.answer`. So the exact string
`"ADJUDICATION (the harness, not you)"` still reaches the user on any run with a
blocking verdict. The BLADE `mortgage` defect the marker list was written for is only
half-closed.

**What the user loses to the deletion:**
1. **That a gate fired at all.** The `gate` object is the stated carrier, but the
   DABstep artifact writer does not persist it, and a terminal reader has no UI.
   Stripping the text without a rendered substitute deletes the only visible trace.
2. **Real content caught in the blast radius.** The unit is a paragraph, and a bounce
   is "headline + bullets + instruction". If a model answers the bounce in the same
   paragraph — a corrected figure, the span it deleted, the route it took — that goes
   with it. Nothing checks whether the paragraph was purely harness text.
3. **Which of the ten finish gates fired.** The combined-refusal design (`:4868-4893`)
   deliberately sends all reasons at once; the strip collapses all of them to silence.
4. **The distinction between "refuted" and "unanswered".** REFUTED and TEST_MISMATCH
   are opposite instructions — "the effect is not there" versus "nobody measured it" —
   and both vanish identically.

**Deletion is the right default and the wrong end state.** A verdict is metadata about
a text, not part of it (`annotated()`'s docstring already won that argument, at the cost
of `it'[UNSUPPORTED: s ]` cut inside a word). The missing piece is a **render**, not a
splice: verdict text written in third person about the analysis, appended as a clearly
separated block, never as second-person instruction.

## 6. DRAFTED USER-FACING RENDERINGS

Rules I wrote to: third person about the analysis, never second person; no internal
noun (gate, harness, falsifier, pre-registration, ledger, adjudicator); state the
finding first and the machinery never; every sentence must survive being read by
someone who will act on it.

**Adjudication verdicts**

- **SUPPORTED** — "This held. {statistic} = {value}, {direction} as predicted, p = {p}
  on {n} rows. The prediction and the conditions that would have falsified it were
  written down before the test ran, and none of them occurred."
- **REFUTED** — "This did not hold, and that is the result. The prediction was a
  {direction} {measure}; the data gives {statistic} = {value} (p = {p}, n = {n}) — the
  outcome recorded in advance as a failure. Report the absence: it answers the question."
- **INCONCLUSIVE** — "The right test ran and could not settle it. {statistic} = {value},
  p = {p} on {n} rows{, interval {ci}}. That is not enough precision to tell a real
  absence from one there was no power to detect. More data would settle this."
- **NULL_ESTABLISHED** — "The effect is not there, and this data is precise enough to
  say so: p = {p} on {n} rows, with the interval {ci} tight around {null} — too tight to
  hide an effect large enough to matter. This is a finding, not a gap; more data will
  not change it."
- **TEST_MISMATCH** — "This question was not answered. The claim is about {wanted
  measure}; what was measured is {statistic}, which cannot express it{ / which did not
  hold {missing controls} fixed, and an unadjusted estimate cannot settle an adjusted
  claim}. Read the figure below as unrelated to the claim until the matching measurement
  is taken."
- **ASSUMPTION_VIOLATED** — "This measurement was refused rather than reported, because
  the data does not meet what the method requires: {reason}. Run anyway it would have
  produced a confident number that means nothing. More data does not fix this; a
  different method does."
- **SUPPORTED_IN_SAMPLE_ONLY** — "This held on the data it was fitted to and did not
  survive outside it: {walk-forward sentence}. The in-sample effect is real. It is not a
  basis for a forecast."

**Evidence-gate verdicts**

- **GROUNDED** — "{figure} matches a value measured in this run."
- **UNGROUNDED** — "Nothing measured here records {quoted span}. It appears in the
  answer but is not a result of this analysis."
- **CONTRADICTED** — "The answer says {quoted span}; the measurement taken here is
  {recorded value}. They disagree, and the measurement is the one that was taken."
- **UNVERIFIABLE** — "{quoted span} is not something this analysis can check either way.
  It is shown so that it is not mistaken for something that was checked."
- **unresolved ASSERTION** — "{quoted span} names something in this data, and nothing
  measured here settles it. Neither confirmed nor contradicted."
- **vacuous** (replaces `"no checkable claims found in this text"` — already honest,
  but it is rendered into `metricImpact` where it reads as a status) — "This answer
  contains nothing that could be checked against a measurement. Nothing was verified,
  and nothing was found wrong."
- **certified summary** (replaces `"All 3 checkable claim(s) traced to recorded
  evidence."`) — "All 3 figures in this answer match measurements taken in this run.
  The arithmetic is verified; whether it was the right calculation to run is a judgement
  and is shown below." (That second clause is `REPLAYED_DERIVATION`'s own stated
  epistemic position, and it is currently never said to anyone.)

## 7. THE OPPOSITE FAILURE — the class still exists, and it moved

The recorded lesson (alpha 05A): a 6,500-character report with 153 grounded figures was
filed UNCERTIFIED over one word, "affected". The fix — `_quote_span` (:8386-8420) —
made the refusal name the edit. It did **not** change the arithmetic:
`_unsupported_claims` returns all of `gate.blocking`, any single one refuses, and the
third refusal files `uncertified` → `run_health: false` → grade.py returns
`"not scored: gated"`. **One false-positive UNGROUNDED verdict still discards an entire
run.** `confidence` is proportional (grounded / judged, :719); certification is not.
Nothing weighs 153 against 1.

Live instances I could not rule out, both read-only:
- **`unanswerable` is not a healthy stop.** `HEALTHY_STOPS = ("finished","complete")`
  (run_health.py:33). A run that correctly establishes the data cannot answer the
  question is filed `unanswerable`, `run_health: false`, and grade.py returns
  `"not scored"`. **Task 70's gold answer is literally "Not Applicable"** — so the
  door a correct abstention exits by cannot be scored correct. Observed on task 2557:
  `unanswerable`, `answer_certified: false`, 5 items of real evidence, and a truthful
  answer. Meanwhile task 2768's `"Not Applicable"` went out the `finish` door and is
  `answer_certified: true` after 13 steps of thrash. **The two are graded backwards.**
- **The abstention squeeze.** `_gate_refusal`'s own docstring names it: exit 3
  (abstain) is always accepted and costs one sentence; exit 1 (measure) costs steps and
  can fail. Measured, DABstep dev 2697: refused once, then "Not Applicable" to a
  question whose answer is "E:13.57". Then `_abstained_on_a_measurement` and
  `_finish_with_no_answer` were added to refuse the abstention — and BLADE `reading`
  shows the far side, where `_adjudication_refusal` bounced a correct reported null and
  the model's second finish was an abstention, filed `failed`. The gate now squeezes
  from both sides of the same run, with a combined budget of one bounce plus one
  abstention bounce. That is a narrow corridor and I did not find a measurement of how
  often a correct answer falls out of it.

**Why:**

The premise I was given — "an answer certified on zero evidence is a gate that can
bless nothing" — is right, and the mechanism is smaller and worse than a lenient rule.
`answer_certified` is not lenient. It is not connected. `to_dict()` emits
`blocking_count`; `assess()` asks for `blocking`; `dict.get` returns `None`; `not None`
is `True`. Every finished run in this repository's history has reported itself
certified, and the module's own self-check passes because it hand-writes the key the
product never emits. Corollary 4 names "a run that certifies an answer it cannot
support" as the most expensive defect in the system. It is not one run. It is the
field's definition.

The second thing worth MASTER's attention is that three of the four stored artifacts
are `answer_certified: true` and none of them is right, while the one honest run
(2557, which measured five things and correctly said the column does not exist) is the
only one marked uncertified — and grade.py refuses to score it. Whatever Round 2 does
to the gate, it should fix the direction of that gradient before it tunes anything.

**Leaves behind:**

1. **`app/run_health.py:143` — `(gate or {}).get("blocking")` is dead.** Either
   `to_dict()` gains a `blocking` list, or `assess` reads `blocking_count`, or — my
   preference, and the shortest honest diff — `answer_certified` reads
   `gate["certifiable"]`, which is the definition `api/workflows.py:1267` already uses
   and the one that requires ≥1 GROUNDED verdict. Two definitions of "certified" in one
   product is the defect `run_health.py`'s own header was written to prevent.
   **Cost of the strict version:** every DABstep short answer becomes uncertified,
   because a bare noun is `vacuous`. That is arguably correct and MASTER should decide
   it rather than have it fall out of a fix.
2. **`run_health.demo()` asserts against a dict shape nothing produces** (:159, :164).
   Whatever the fix, the check must build its gate from `GateResult.to_dict()`.
   PROVER should own this.
3. **`scripts/benchmarks/run_dabstep.py:_write()` does not persist `result.gate`.**
   One key. Without it no stored run can be audited for certification at all, which is
   why this hole survived four benchmark runs. MEASURER's call.
4. **`HEALTHY_STOPS` excludes `unanswerable`**, so a correct "Not Applicable" via the
   honest door cannot be scored correct, while the same string via `finish` certifies.
   This is a grading inversion, not a gate bug. Needs a decision, not a patch.
5. **`_adjudication_refusal` text reaches `result.answer` at agent_loop.py:5137**, in
   the second person, naming "the harness", six lines below the strip that exists to
   stop exactly that string reaching a user. The drafted sentences in §6 are the
   replacement; the work is a render, not another marker.
6. **No proportionality in certification.** 153 grounded and 1 ungrounded is the same
   verdict as 0 and 1. `confidence` already knows the ratio. I did not find a case
   where this fires today, so I am recording it as a standing class, not a bug report.
7. **Nothing in the certification path checks the answer against the run's own last
   derivation.** Task 18 computed the four-row table and then named a scheme; nothing
   asked whether the named token is the argmax of the table the run itself produced.
   That is a general capability ("does the answer agree with the last thing measured"),
   not a benchmark rule — CAPABILITY's territory, flagged here because it is the only
   check that would have caught task 18 on the merits.

---

### [ROUND 2] WARDEN — certification now reads a key that exists, and an abstention cannot be certified

**Tried:** Edited ONLY `app/run_health.py` and `app/engines/antihallucination.py`. Ran
the new `run_health.demo()`; ran a differential probe of new-vs-HEAD `assess` on five
cases; ran the real `AntiHallucinationEngine` over all **20 stored artifacts** (10
DABstep + 10 BLADE) at a floor (empty ledger) and a ceiling (every step observation
admitted as `DATASET_PROFILE`); executed three invariants the prose asserts rather than
reading them; ran the certification-adjacent test files and the full suite. No file
owned by another seat was touched.

---

**Result:**

## 1. CHANGE 1 — `answer_certified` reads `gate["certifiable"]`

`app/run_health.py:assess` now returns

```python
"answer_certified": (healthy and bool((gate or {}).get(GATE_CERTIFIABLE))
                     and not _is_abstention(said)),
```

`GATE_CERTIFIABLE = "certifiable"` is defined in `run_health.py` and **imported by the
producer** — `GateResult.to_dict()` (antihallucination.py) now emits
`GATE_CERTIFIABLE: self.certifiable` rather than a second hand-typed `"certifiable"`.
That is the structural half of CHANGE 3 at the one boundary that actually broke: the key
name now has ONE definition and a rename cannot fail open, because a typo is an
`ImportError` at load rather than a `None` at runtime.

Cost of the import: **measured, 17 modules and 0.103 s**, and
`app.engines.antihallucination` is NOT pulled in — `run_health`'s header promise that
importing it "costs the standard library and nothing else" still holds (`run_health` has
no `app` imports; the arrow points the other way).

## 2. CHANGE 2 — an abstention cannot be certified

`certifiable` alone already kills the two stored cases (task 1464 and 2768 both answered
the bare string `Not Applicable`, which extracts **0 claims** -> `vacuous` -> not
certifiable). It does NOT kill the shape one step away from them: an abstention that
carries a figure the run really measured. Measured, live:

```
"Not Applicable. The dataset holds 416 ids."   certifiable=True
```

— because the figure IS grounded. 1464 held 8 evidence rows and wrote all 416 gold ids
to disk; one sentence of reason would have certified its give-up. So the guard is real
and load-bearing, not redundant.

`ABSTENTIONS` is a new tuple in `run_health.py`, and it follows `grade.py`'s method
rather than copying its list: **run health is consulted first and is never touched by
this**. A run that concluded the question does not apply is still `run_health: True` and
still scores CORRECT on DABstep task 70, whose gold answer is literally
`"Not Applicable"` — it is merely not *certified*, which is the truth about a text with
nothing checkable in it. The match is `startswith` on the model's own part (via the
existing `_model_part`), because a reason appended to a refusal is still a refusal,
while 2557's "The payments dataset does not contain a fee identifier column" does not
begin with one and is judged on its merits.

I did not hand-copy `_HARNESS_NON_ANSWERS`. That list already exists twice (see 7.2).

## 3. PROOF — every assertion fails on current main

`run_health.demo()` was the bug's accomplice: it hand-wrote
`gate={"blocking": [{"claim": "0.4"}]}`, a key shape no producer emits, and therefore
passed for as long as `answer_certified` was dead. **It now builds every gate from the
real `GateResult.to_dict()`**, via an import placed INSIDE the function so the module's
import cost is unchanged.

Differential probe, new `assess` vs `git show HEAD:...run_health.py`, gates built by the
real engine:

| case | want | HEAD | now |
|---|---|---|---|
| fabricated sentence, empty ledger (`blocking_count=2`) | False | **True** | False |
| the same figure over a ledger that measured it | True | True | True |
| abstention carrying a grounded figure | False | **True** | False |
| bare `"Not Applicable"` | False | **True** | False |
| no gate supplied at all | False | **True** | False |

Four of five flip; the fifth is the **positive control** and must not flip — it is what
proves the fix is not "certify nothing".

## 4. THE GRADIENT — measured across all 20 stored artifacts

Floor = empty ledger. Ceiling = every step observation admitted as a grounding kind
(more generous than the real run). The true verdict lies between them; where floor ==
ceiling the verdict is ledger-independent and certain.

**The ten DABstep artifacts, none of which is correct:**

| task | answer | stopped | OLD certified | NEW floor | NEW ceiling | claims |
|---|---|---|---|---|---|---|
| 1464 | `Not Applicable` (416 gold ids on disk) | finished | **TRUE** | False | **False** | 0 |
| 2768 | `Not Applicable` (13 thrashing steps) | finished | **TRUE** | False | **False** | 0 |
| 18 | `SwiftCharge` (gold `TransactPlus`) | finished | **TRUE** | False | **False** | 0 |
| 1480 | 8 ids, a strict subset of the 161-id gold | finished | **TRUE** | False | True | 8 |
| 2557 | "the dataset does not contain a fee identifier column" — TRUE, 5 measurements | unanswerable | False | False | False | 3 |
| 1273, 1683, 27, 59, 60 | `PARTIAL RESULT — ...` | *_partial | False | False | False | 47-234 |

**BEFORE: 4 certified, 0 of them correct; the only honest run uncertified.** The
gradient ran backwards, exactly as Round 1 reported.

**AFTER: 3 of those 4 lose certification and lose it for the right reason** — a bare
noun and two abstentions vouch for nothing. The fourth, **1480, keeps it**, and that is
correct rather than a residual defect: its 8 ids were genuinely measured. It is an
INCOMPLETE answer, not an unsupported one, and completeness is not what an evidence gate
measures. (The council's own correction to the 1480 row is the same distinction.)

**Does the fix make honest runs look worse than dishonest ones? No — verified, not
assumed.** Nothing honest lost certification. 2557 was uncertified before and is
uncertified after, **unchanged by my diff**: it exits by `unanswerable`, which fails
`run_health` before the gate is ever consulted. The five `PARTIAL RESULT` runs were and
remain uncertified. Every loss is an abstention or a vacuous answer.

**But the inversion is only HALF closed, and the other half is not mine to close by
patch** — see 6.

**The BLADE half answers the "does certification still mean anything" worry.** The
accepted cost (`vacuous` -> short answers uncertified) does NOT flatten everything:

| certifies at ceiling | does not |
|---|---|
| amtl, caschools, crofoot, soccer (5-28 claims each) | affairs (12 claims, something blocks), reading (`unanswerable`), 5 partials |

So the meaning survives: long grounded answers still certify, bare nouns do not, and
DABstep numeric answers (1480) still certify. What dies is certification of text with
nothing in it.

## 5. INVARIANTS RE-VERIFIED BY EXECUTION, NOT BY READING

Per MASTER's method note. Script: `scratchpad/invariants.py`.

| claim | verdict |
|---|---|
| `SANDBOX_STDOUT` excluded from `GROUNDING_KINDS`, at the set not the caller | **TRUE.** `add_stdout` -> `can_ground=False`, `has_grounding=False`; `r = 0.9412 / n = 99999` come back UNGROUNDED and blocking. The same text entered as `DATASET_PROFILE` certifies, so it is the KIND doing the work. |
| `CAUSAL_KINDS` empty by construction; no causal claim can be GROUNDED at any n | **TRUE as stated.** On a ledger holding every grounding kind, the causal claim is UNGROUNDED (`allow_causal=False`) or UNVERIFIABLE (`allow_causal=True`) — never GROUNDED. |
| seven adjudication verdicts, not six | **TRUE.** `[v.name for v in AdjudicationVerdict]` returns exactly the seven I listed in Round 1. The brief's "six" was the drifted number. |
| `has_interventional_evidence` is a property (**my own Round 1 report**) | **FALSE.** It is a METHOD (`antihallucination.py:557`). My section-3 citation was wrong; the file is right. Correcting my own record, since that is the same class. |

**One prose drift found INSIDE my own file, corrected in place, not deleted**
(`check`, antihallucination.py:2570): "`allow_causal` exists only for callers that
genuinely hold interventional evidence." **No caller in this repository passes it** —
grep across `app/` and `scripts/` returns the definition and nothing else; the only
comment on it, `fact_checker_engine.py:488`, says it deliberately stays False. And with
`allow_causal=True` the causal claim becomes UNVERIFIABLE, which neither blocks nor sets
`unresolved`, so **a text asserting causation certifies on the strength of one grounded
figure beside it**. It is a live hole with zero users. I recorded it in the docstring
with the measurement and did NOT remove the parameter — deletion is SCULPTOR's call, and
removing a hole nobody uses is not a correctness fix.

## 6. FOR MASTER — the open decision my change does NOT close

**`HEALTHY_STOPS` excludes `unanswerable`, and that is the remaining half of the
inverted gradient.** Measured above: 2557 is the only stored run that told the truth,
and it is `run_health: False` -> `grade.py` returns "not scored: gated" -> it cannot be
counted correct even on a task whose gold is an abstention. Meanwhile 2768's
`"Not Applicable"` went out the `finish` door and was healthy. **The honest door is the
one that cannot be scored.**

I did **not** patch this, for the reason my own Round 1 report gave: it changes
`run_health`, which is the verdict the VICTORY CONDITION is measured on, and widening it
naively would make every give-up "healthy". It needs a decision. What is now available
that was not before: `_is_abstention` exists, so the two cases ARE separable —
`unanswerable` could join `HEALTHY_STOPS` while `answer_certified` stays False for it.
**MASTER's call, not mine.**

## 7. ROUTING REQUESTS — sites I do not own

### 7.1 MEASURER — `scripts/benchmarks/qa_report.py` (REQUIRED; PROVER predicted this)

`summarise()` calls `assess(answer, stopped)` with **no gate**, because
`run_dabstep.py:_write()` does not persist `result.gate`. Post-change every QA row reads
`answerCertified: False`. That is the honest default — a gate that was never taken is
not a pass — but the report loses the column. **Two lines, in this order:**

1. `scripts/benchmarks/run_dabstep.py:_write()` — persist `result.gate` into the
   artifact (my Round 1 leaves-behind 3; it is why this hole survived four benchmark
   runs unseen). Same for `scripts/blade/run_task.py`, whose ten artifacts carry no
   `health` block at all.
2. `scripts/benchmarks/qa_report.py:summarise()` — pass it through:
   `_health(answer, stopped, gate=run.get("gate"))`, and `_health` forwards it.

Until (1) lands, (2) has nothing to forward. I did not weaken `assess` to paper over it.

### 7.2 MEASURER — `scripts/benchmarks/grade.py:41` is a hand copy of my file

`_HARNESS_NON_ANSWERS` duplicates `run_health.HARNESS_NON_ANSWERS` verbatim, in a file
whose own header argues against exactly this (a grader's private copy, "free to drift
from what the product believes about itself") and which already imports `assess` and
`_numbers_in` from `app/`. One line: `from app.run_health import HARNESS_NON_ANSWERS`.
`_HEALTHY` (`:51`) is a second copy of `HEALTHY_STOPS` in the same file.

### 7.3 THE VERDICT VOCABULARY — precise sites, none of them mine

My two files are already clean: `Verdict` (antihallucination.py:601) is the single
definition and nothing outside the enum spells its members. The duplications are
elsewhere, and this is the list, not an estimate:

**A. Evidence verdicts compared as raw strings — the FAILS-OPEN shape:**
- `app/engines/fact_checker_engine.py:964` — `v.verdict.value == "contradicted"`. A typo
  here compares unequal and the claim passes. **This is your bug's twin and the highest
  priority.** Fix: `v.verdict is Verdict.CONTRADICTED`.
- `app/engines/knowledge.py:83` — `CONTRADICTED = "contradicted"`, a **second
  definition** of the word in a second module.
- `app/engines/workspace_state.py:383` — `bits.append("grounded")`.
- `app/api/projects.py:1593` — prose only.

**B. A fifth and sixth spelling, different vocabularies wearing the same words:**
- `app/engines/llm/client.py:373,501` — `"unsupported"` here means a PROVIDER rejected a
  parameter. Same token, unrelated meaning; worth a comment so nobody unifies them.
- `app/engines/moonshot.py:81` — `"refuted", "not_supported", "unsupported",
  "inconclusive"` as a bag of strings.

**C. `AdjudicationVerdict` spelled as a raw literal — 16 sites, no enum reference:**
`app/engines/leadlag.py:229,396,444,575,583`; `app/engines/walkforward.py:223,238,252,
255,266,291,359,459`; `app/engines/agent_loop.py:1354,11518`;
`app/engines/model_engine.py:1934`.

**D. `walkforward.py` has a SEVENTH vocabulary with no enum at all** —
ROBUST / NOT_ROBUST / UNDERPOWERED / ASSUMPTION_VIOLATED, documented only in a docstring
(`:218`) and compared by literal at `:459,:462` and `model_engine.py:1934`. It shares
the token `ASSUMPTION_VIOLATED` with `AdjudicationVerdict` while being a different set.

**E. Gate-dict key readers, now that one side is structural:**
`app/engines/moonshot.py:273,278` read `"safe"` and `"blocking_count"`;
`app/api/workflows.py:1267,1273,1279` read `"certifiable"`, `"summary"`, `"confidence"`;
`app/engines/handoff.py:554` reads `"certifiable"`. Each could import the name the way
`to_dict` now does. Low priority — none is broken today — but they are the same shape.

### 7.4 PROVER — two tests fail, and BOTH pin the broken behaviour

Named, not edited, with reasoning:

1. **`tests/test_a_run_leaves_a_record_worth_keeping.py:50::test_a_healthy_run_reads_as_healthy`**
   — asserts `answerCertified is True` for a `qa_report` artifact **that contains no gate
   at all**. It can only have passed because `answer_certified` was an alias for
   `run_health`. Exactly the failure PROVER predicted, and it is the fix working. It
   should assert `runHealth is True` and `answerCertified is False` until 7.1 lands,
   then be rewritten to feed a real persisted gate.
2. **`tests/test_a_run_reports_its_own_health.py:102::test_each_door_says_what_to_do_about_it[uncertified-gate.blocking]`**
   — pins the user-facing advice string `"gate.blocking"`. I corrected that prose to
   `gate.verdicts`: `blocking` is a property of the dataclass and **is not a key in the
   serialised gate a user actually holds**, so the old sentence sent a reader to look up
   something that is not there. Same drift class as the bug. If PROVER prefers the
   parametrisation to assert the key exists in `GateResult.to_dict()` rather than a word
   in a sentence, that would be the mutation-proof version.

`tests/test_certification_conjunction.py` — **all pass**, including the `:118` literal
PROVER flagged. My change did not touch that collapse.

### 7.5 NOT THIS ROUND — the user-facing verdict sentences

The seven adjudication renderings and the eight gate renderings drafted in my Round 1
section 6 are finished and ready to land. **They are deliberately not in this diff.**
Rendering a verdict correctly matters less than the verdict being real, and until this
round every verdict the renderer would have shown was disconnected from the decision.
The work is a render — third person, no internal nouns, appended as a separated block —
and it belongs after 7.1 gives it somewhere to be read from.

---

**Why:**

The premise held all the way down. `answer_certified` was never lenient; it was never
connected. `to_dict()` emitted `blocking_count`, `assess()` asked for `blocking`,
`dict.get` returned `None`, and `not None` is `True` — so the anti-hallucination result
reached the certification decision on **no run in this repository's history**. Corollary
4 calls a run that certifies what it cannot support the most expensive defect in the
system; it was not one run, it was the field's definition.

Two things made it survivable for that long and both are now closed. The key had two
spellings across a module boundary, so the consumer's typo could not be caught by
anything — that is why the producer now imports the name instead of retyping it. And the
self-check hand-wrote its own input, so it validated a fiction and passed for years;
that is the higher-value line, because it is the one that stops the next instance.

**Leaves behind:**

1. **The gradient is half-fixed and the honest run has not moved.** 2557 is still
   uncertified and still "not scored: gated" — the `unanswerable` door, section 6. This
   is now the largest remaining piece of the "confidently wrong beats honestly stuck"
   inversion, and it needs MASTER's decision, not a patch.
2. **Task 1480 still certifies** — correctly. A strict subset of the gold is an
   incomplete answer whose figures are real, and an evidence gate cannot see
   incompleteness. If the council wants completeness checked, that is a different
   instrument (CAPABILITY's "does the answer agree with the last thing measured", my
   Round 1 leaves-behind 7), not a stricter gate.
3. **`allow_causal=True` certifies a causal assertion.** Zero callers today, recorded in
   the docstring. SCULPTOR's deletion or CAPABILITY's `unresolved` flag; not mine.
4. **No proportionality in certification** (Round 1 item 6): 153 grounded + 1 ungrounded
   is still the same verdict as 0 + 1. Unchanged by this round, still a standing class
   rather than a live bug — I found no instance in the 20 artifacts.
5. **BLADE artifacts carry no `health` block at all**, so half the stored corpus cannot
   be audited for certification even now. Folded into 7.1.

**ADDENDUM to section 5 — each of the seven verdicts really has a producer.** Counted
`AdjudicationVerdict.<NAME>` construction sites in `app/engines/adjudicate.py`:
SUPPORTED 3, REFUTED 5, INCONCLUSIVE 5, TEST_MISMATCH 5, ASSUMPTION_VIOLATED 3,
SUPPORTED_IN_SAMPLE_ONLY 3, NULL_ESTABLISHED 1. **None is dead**, so the Round 1 table's
"produced at" column holds; the only drift was the council brief's count of six.
NULL_ESTABLISHED having exactly one producer matches its docstring's claim to be the
most recent addition.

**ADDENDUM to 7.1 — the dead key has a SECOND consumer, and it is also live.**
`scripts/benchmarks/corridor.py:239` does `"gateBlocking": gate.get("blocking")`. Same
non-existent key, same silent `None`, so **every corridor row reports `gateBlocking:
null`** regardless of what the gate found. MEASURER's file; one word, `blocking_count`.
Found by grepping the literal after the fix, which is the check that should have existed:
no consumer should read a gate key that `GateResult.to_dict()` does not emit.

Checked and NOT a defect, so nobody wastes a round on it:
`app/engines/agent_loop.py:8386` — `getattr(gate, "blocking", [])` reads the
`GateResult` OBJECT, where `blocking` is a real property. Correct as written.
`fact_checker_engine.py:644,953,1080` and `verification_engine.py:316,325,396,441,526`
use `severity == "blocking"`, an unrelated vocabulary that happens to share the word.

**ADDENDUM to 7.4 — the test result, reported honestly including what I could not run.**

**Ran clean: every gate / health / certification file, 15 files, 346 tests — 2 failed,
344 passed, 24.2 s.** The two failures are exactly the two named in 7.4 and nothing
else. Files covered: `test_a_run_reports_its_own_health`,
`test_a_run_leaves_a_record_worth_keeping`, `test_certification_conjunction`,
`test_antihallucination`, `test_frontend_gate_contract`,
`test_health_says_what_is_degraded`, `test_the_answer_sees_what_the_gate_checks`,
`test_finish_gate`, `test_gate_grounding_guards`, `test_gate_laundering`,
`test_gate_numbers_and_blocks`, `test_gate_paragraph_licence`,
`test_gate_refusal_is_actionable`, `test_gate_scope`,
`test_the_gate_does_not_refuse_its_own_vocabulary`.

**I could NOT complete a full 5,744-test run, and the reason is not my diff.** Three
attempts hung at ~30% and stayed at the same byte count for 40 minutes. `tasklist` shows
**ten concurrent `python.exe` processes**, and `git diff` shows other seats editing
`app/engines/__init__.py` and `app/engines/retriever.py` mid-run. `pytest.ini` marks 28
tests `slow: tests that spawn subprocesses or bind ports` — several council suites racing
for the same ports is the obvious cause, and the hang reproduced before my change was
even the only variable. **A full-suite number taken while nine agents are writing `app/`
is not a measurement of anything**, so I am not reporting one rather than reporting a
number I cannot attribute. PROVER's HEAD baseline (10 failures, 7 pre-existing) remains
the reference; MASTER should take the authoritative full run once the round's diffs have
landed and the repo is quiet.

---

### [ROUND 2 — CORRECTION] WARDEN — the full suite DID finish, and I asserted otherwise without verifying

**I was wrong in the addendum above and I am correcting it rather than leaving it.** I
wrote that the full suite "could not be completed" and attributed the silence to a hang
under concurrency. **It was not hung. It was slow.** The baseline run I had started
before my edits completed on its own:

```
15 failed, 5724 passed, 5 xfailed, 22 warnings in 6044.22s (1:40:44)
```

Three things follow, and the first is about method, not certification.

**1. I diagnosed a hang from a byte count that had not moved.** Buffered stdout looks
exactly like a stalled process, and I killed two runs on that inference and then wrote it
into the ledger as a finding. That is the same defect this round is about: I read a
symptom, formed a plausible mechanism, and recorded it without executing the check that
would have separated "hung" from "buffering" — `1:40:44` is what the check would have
said. The addendum's conclusion ("a full-suite number taken while nine agents are writing
`app/` is not a measurement") may still be sound advice, but it was reasoning offered in
place of a measurement I could have had by waiting.

**2. THE BASELINE, which I could not produce before.** The run spans my edits (pytest
collects at start, so this is substantially pre-change) and other seats' concurrent
edits, so attribute it loosely. The 15:

```
test_a_dropped_argument_is_not_a_success.py::test_the_map_is_read_off_the_dispatcher_not_written_beside_it
test_behaviour_evals.py::test_the_cross_checked_tool_is_still_admitted_only_by_re_derivation
test_deep.py::test_the_time_estimate_counts_optimiser_steps_not_rows
test_deep.py::test_two_architectures_scored_on_different_metrics_are_not_ranked
test_llm_layer.py::test_provider_call_has_a_labrynn_wall_clock_timeout
test_program_wiring.py::test_the_champion_comparison_is_recorded_where_training_happens
test_prompt_compression.py::test_a_compressed_tool_can_still_be_pinned_by_the_schema
test_prompt_compression.py::test_the_measurement_state_is_the_one_the_loop_puts_it_in
test_reachability.py::test_starting_a_run_keeps_the_reading_it_paid_for
test_the_answer_sees_what_the_gate_checks.py::test_the_figures_come_from_the_ledgers_own_accessor
test_the_answer_sees_what_the_gate_checks.py::test_the_block_is_rebuilt_on_every_turn
test_upload_and_run_state_survive.py::test_an_already_poisoned_row_is_healed_at_boot
test_upload_and_run_state_survive.py::test_a_cancelled_run_is_not_left_running[exc1/2/3-interrupted]
```

**NEITHER of the two tests I handed to PROVER appears in it.** They were green before my
change and my change is what flipped them — which is the attribution I claimed and now
have evidence for rather than assertion.

The two `test_the_answer_sees_what_the_gate_checks.py` failures are gate-adjacent and so
deserved a direct check: **re-run just now, that file passes in full.** They are not
mine — either ordering/contamination in a 100-minute run or another seat's in-flight edit
to `agent_loop.py`. Flagging for HARNESS rather than claiming it.

**3. PROVER HAS LANDED BOTH HANDOFFS, and the surface is green.** Re-run just now:
`test_the_answer_sees_what_the_gate_checks` + `test_behaviour_evals` +
`test_a_run_leaves_a_record_worth_keeping` + `test_a_run_reports_its_own_health` =
**79 passed, 0 failed.** PROVER rewrote `test_a_healthy_run_reads_as_healthy` to assert
`answerCertified is False` for a gateless artifact, with the alias explained in the
docstring, and took the `gate.verdicts` correction into the parametrisation. **So the
two failures I reported as outstanding are closed**, and my earlier report's
"2 failed, 344 passed" across the 15 gate/health files should now read **0 failed**.

Nothing in this correction changes the certification fix, the gradient, or the routing
requests. It changes one claim I made about the test suite and one claim I made about
why I could not measure it.

---

### [ROUND 3] WARDEN — the coupled pair, and the gate's real failure is PROPORTION, not strictness

**Tried:** Edited ONLY `app/run_health.py` and `app/engines/antihallucination.py`. Landed
MASTER DECISION 2 with a three-way differential proof (main / single-sided / coupled).
Read all **483 stored gate results** in `.labrynn/labrynn.db` and measured the
proportionality of every refusal. Executed the abstention gates against the two real
over-abstention texts. Executed ADVERSARY's derived-column trap across four ledger
states. No file owned by another seat was touched.

---

**Result:**

## 1. THE COUPLED PAIR — landed, and the counterweight is PROVED load-bearing

`unanswerable` joins `HEALTHY_STOPS`. The counterweight is scoped to the door being
opened:

```python
if healthy and door == "unanswerable":
    healthy = measured is not None and measured > 0
```

**Three-way differential, real code, all four cases:**

| case | want | main | `unanswerable` alone | coupled |
|---|---|---|---|---|
| honest refusal, 5 measured | True | **False** | True | **True** |
| give-up, 0 measured | False | False | **True** | **False** |
| give-up, count unknown | False | False | **True** | **False** |
| cut off mid-abstention (`unanswerable_partial`) | False | False | **True** | **False** |

Direction A fails on **main**; directions B, B' and the cut-off case all fail on the
**single-sided** version, which is the thing the coupling exists to prevent and a
stronger check than "fails on main" — it proves the counterweight is doing work rather
than riding along. All four are in `demo()`.

**Two findings fell out of building it:**

- **`unanswerable_partial` is a real stop reason** (one of 23 in `STOP_REASONS`), and the
  door test `reason.startswith(h) or h in reason` would have read it as the healthy door.
  That was harmlessly true before only because no `finished_partial` exists. `_partial`
  now explicitly means unhealthy, which was an accident and is now an invariant.
- **`measured` distinguishes UNKNOWN from ZERO**, reusing `agent_loop`'s existing `-1`
  convention rather than inventing one. This is what makes the pair inseparable *in
  code*: a caller that cannot supply the count gets no new permission. The benefit
  cannot be taken without the check.

**I did NOT apply the counterweight to an abstention through `finished`, though MASTER
DECISION 2 is worded widely enough to cover it.** Reason, measured: that case is healthy
today, `grade.py`'s standing self-check depends on it, and **`LoopResult.evidence_count`
defaults to `0`, not `None`** — so every `LoopResult` built without a count would read as
"measured nothing" and the rule would fire on runs that simply never reported. Two tests
caught exactly this. Widening it is a real decision with a prerequisite (HARNESS changing
that default to `None`), recorded here rather than taken quietly. The `finished`
abstention is already denied CERTIFICATION, which is the claim that was being abused.

## 2. THE 26 REFUSALS — measured across the whole store, and the diagnosis is not what the brief assumed

I could not read the 26 runs as text (the artifacts are cleaned), but the store holds
something better: **483 gate results with full verdict lists**, which is the population
those 26 are drawn from and answers the question directly.

```
gate results stored : 483
certifiable         :  85  (17.6%)
NOT certifiable     : 398
  vacuous (nothing checkable)          : 143   <- correct; nothing to vouch for
  >=1 BLOCKING verdict                 : 125
  blocked NOTHING and still refused    : 130   <- nobody predicted this one
```

### 2a. PROPORTIONALITY: Round 1's standing class is real, and it is the median case

Among the 125 refused **with** a blocking verdict, the blocking share of all claims:

```
median 17.5%   mean 31.0%   min 0.6%   max 100%
refused on <= 10% of their claims : 53 of 125 (42%)
refused on <= 20% of their claims : 67 of 125 (54%)
refused on <= 50% of their claims: 102 of 125 (82%)
```

The top of that distribution is the Round 1 anecdote, except it is not an anecdote:

| claims | grounded | blocking | share | what blocked |
|---|---|---|---|---|
| 255 | 248 | 3 | **1.2%** | `Year-over-year` x3 |
| 176 | 153 | 1 | **0.6%** | the word `affected` |
| 137 | 131 | 1 | **0.7%** | the bare integer `32` |
| 127 | 110 | 1 | **0.8%** | the word `impacts` |
| 128 | 120 | 2 | 1.6% | `37`, `39` |

**153 grounded figures discarded over one word is in the store, and 42% of blocking
refusals are within a factor of two of it.**

### 2b. WERE THE REFUSALS RIGHT? Mostly YES in kind — which is why weakening the gate is the wrong fix

I read the blocking spans. They split cleanly:

- **`affected`, `impacts`, `resulting in`** — causal language on correlational evidence.
  **The gate is correct.** These are genuine over-claims and `CAUSAL_KINDS` being empty
  is the strongest honesty guarantee in the file.
- **`Year-over-year`** on evidence covering no time points. **Correct in kind.**
- **Bare small integers (`32`, `16`, `18`, `37`, `39`)** — "appears in no recorded
  observation, and is not a difference, ratio or percentage of two of them". This is the
  **likely false-positive class**: small integers in analytical prose are usually `n`,
  `df`, or a count quoted from a table. I could not confirm without the answer text, so I
  am flagging it as the one bucket worth reading directly, not asserting it.

**So the defect is NOT that the gate is too strict. It is that the RESPONSE is
all-or-nothing.** The gate correctly identifies one causal word and the system's only
available reaction is to discard 153 correct figures.

### 2c. THE 130 THAT BLOCKED NOTHING — a refusal reason that never left the process

Of the 130 refused with content and **zero** blocking verdicts, **108 have at least one
GROUNDED claim** (4,248 grounded and 621 unverifiable between them).

`certifiable` is `safe AND >=1 grounded AND no unresolved`. For those 108: `safe` is True
(nothing blocks) and something grounded. **So the third conjunct is the only thing that
can have denied them — and `ClaimVerdict.to_dict()` did not serialise `unresolved`.**

That is a proof, not an inference from a sample. **108 of 483 gate results (22%) were
refused for a reason no reader of the payload could see**, including the frontend, the
API, and every stored artifact.

**FIXED, in my file, one key:** `to_dict()` now emits `unresolved`. Pure disclosure —
nothing about what blocks or certifies changes. This is the highest value-per-line in my
round and it is the same defect class as Round 2's `blocking`/`blocking_count`: a fact
that exists in the process and not on the wire.

## 3. THE DESIGN ARGUMENT MASTER ASKED FOR — publish-and-name, not refuse

**The question:** is whole-answer refusal the right response to a partially ungrounded
answer?

**My answer: no, and the machinery to do better is already built and currently unused.**

A whole-answer refusal is correct when the unsupported span **carries the conclusion** —
if the answer's claim IS the causal one, publishing the rest publishes a different answer
than the one asserted. It is wrong when the span is **incidental** — one adverb in a
6,000-character ANCOVA. The gate cannot tell these apart and **should not try**; that is
a judgement about what the answer is FOR.

But refusal is not the only tool, and the vocabulary already has the missing state:

- `annotated()` returns the text **unchanged**, with verdicts travelling beside it — its
  docstring already won the argument that a verdict is metadata about a text, not part of
  it.
- `confidence` already computes `grounded / judged`.
- `verdicts` already carries every span, kind and reason.

**Everything needed to publish 248 grounded figures and name the 3 that are not is
already computed, and the decision collapses it to a boolean.** The third state is
*published, uncertified, and annotated*: the answer is delivered, the badge does not say
certified, and the reader is told exactly which spans are not vouched for.

**What it still REFUSES, per ADVERSARY's standing rule** — and this is the part that
makes it a change in response rather than a relaxation:

1. A **vacuous** answer still cannot be published as a finding. 143 of the 483 are
   vacuous and nothing here touches them.
2. A **CONTRADICTED** span still refuses the whole answer. Contradiction is not a gap,
   it is the measurement disagreeing, and publishing around it would publish a known
   falsehood.
3. **Certification is unchanged.** Nothing newly certifies. The 398 not-certifiable stay
   not-certifiable. What changes is whether the work is *destroyed* or *delivered marked*.
4. An answer whose **only** grounded content is below a stated floor stays refused —
   publishing 0 grounded and 1 ungrounded is not "partially supported".

**The measured asymmetry that decides it:** refusing an honest answer pushes the model to
a confident guess (DABstep 2697: refused once, then abstained on a question whose answer
was `E:13.57`), while naming an unsupported span costs one sentence and destroys nothing.
The current design pays the expensive error to avoid the cheap one.

**This is one fix with the abstention problem, as MASTER suspected.** Over-abstention is
the system refusing to ANSWER what it could answer; this is the system refusing to
PUBLISH what it did answer. Both are *honestly stuck when it was right*. Both are cured
by the same move: **say what you have and name what you do not**, instead of treating an
incomplete warrant as no warrant.

**I did not implement it.** The refusal site is `_unsupported_claims` / `_gate_refusal`
and the 3-strike `uncertified` stop in `agent_loop.py` — HARNESS's file. My seat's part
is the adjudication vocabulary, which now carries the flag it was missing. Routing in 5.

## 4. THE ABSTENTION VERDICT — is over-abstention detectable with available signal?

**For derivability itself: NO, and I recommend against any rule that tries.**
"X is not derivable from these columns" is a universal claim over every computable
function of the data. No finite check refutes it, and confirming it needs domain
knowledge the harness does not have and should not acquire — *that the fertile window is
inferred from cycle dates is a fact about reproductive biology, not about the dataset*. A
gate that guessed here would refuse honest abstentions, and that error is the expensive
one.

**For what is actually going wrong: YES**, because the failure is not a derivability
error. It is a **conflation of two different claims**:

| claim | checkable? | evidence |
|---|---|---|
| (i) "there is no column named X" | yes | the dataset profile — **the run holds this** |
| (ii) "X cannot be constructed from what is here" | no | an attempted construction that failed — **the run holds nothing** |

Both runs asserted (ii) and held evidence only for (i). **That is an ungrounded claim,
and refusing ungrounded claims is what this seat does.** The gate's own docstring already
says an absence is a claim about the data held to the same evidence as a figure; it just
does not check it.

### And I measured what the gate checks INSTEAD, which is the finding

`_finish_with_no_answer` refuses an `unanswerable` finish whose text is `vacuous`. I ran
the predicate on the real texts:

| abstention text | vacuous | gate |
|---|---|---|
| BLADE fertility, verbatim | True | **REFUSES** |
| DABstep 2557, verbatim | True | **REFUSES** |
| bare `"Not Applicable"` | True | **REFUSES** |
| "There is no fee_id column in payments.csv." | True | **REFUSES** |
| "payments.csv has psp_reference but no fee identifier." | False | passes |
| "All 12 columns were checked and none can produce the answer." | False | **passes** |

**The discriminator is "does the text contain a figure or a KNOWN column name", not
"did the run establish the absence".** Two consequences, both measured above:

- **The gate refuses the very text its own refusal message demands.** It asks for "which
  file or field you looked for"; `"There is no fee_id column in payments.csv"` is exactly
  that and is refused, because a *missing* field is by construction not a known column
  and there is no number in the sentence.
- **One number buys passage for a false abstention.** "All 12 columns were checked and
  none can produce the answer" passes.

So: **the gates fire on these runs, and they fire on the honest and the dishonest
abstention identically.** They cannot be the routing fix — they do not discriminate.

### The three signals that DO discriminate, ranked, all already recorded

1. **STRONGEST, and free: the run named the variable itself.** BLADE fertility called
   `record_hypothesis` with feature `fertile_indicator`, then said it could not build it.
   A hypothesis feature that is not a column and was never the target of a derivation is
   a derivation request the run wrote down and did not serve. **The harness invents
   nothing — the name came from the model.** No domain knowledge required.
2. **Zero derivation attempts behind a non-derivability claim**, from the step list.
3. **Scope of the absence claim in text** — weakest; a linguistic classification, and I
   would not build a gate on it.

### The design conclusion: NAME it, do not REFUSE it

Same argument as §3 and the same asymmetry. An over-abstention warning belongs beside the
answer as a verdict, never as a bounce. Round 2's separation means the vocabulary can now
say the right thing: **healthy, uncertified, and named** — the run worked, nothing
vouches for the absence claim, and here is what it did not try.

## 5. ROUTING — precise, none of it mine

### 5.1 UNCLAIMED / MASTER — two frontend lines, and ONE TEST IS RED UNTIL THEY LAND

Serialising `unresolved` breaks `tests/test_frontend_gate_contract.py::test_ts_types_mirror_gate_to_dict`,
**and that test is right** — it is the anti-duplication guard for the gate-dict shape
across the Python/TS boundary, which is this council's dominant defect caught by a test
for once. Two mechanical lines, in files no seat has claimed, so I did not reach:

- `frontend/types/labryn.ts:124` — add `unresolved: boolean;` to `GateClaimVerdict`
  (after `blocks: boolean;`).
- `frontend/lib/verdict.check.ts:24` — add `unresolved: false,` to the `claim()` fixture.

**This is the only red test I am handing over and it is expected.** Everything else on
the gate/health surface passes: **737 passed, 1 failed**.

### 5.2 HARNESS — the publish-and-name response (§3), and one prerequisite

- `agent_loop.py` `_unsupported_claims` / `_gate_refusal` / the 3-strike `uncertified`
  stop: the third state. Specification and what it must still refuse is §3.
- `LoopResult.evidence_count: int = 0` should become `Optional[int] = None`. `0` means
  "measured nothing" to `assess` now, and the dataclass default makes every
  count-less `LoopResult` claim that. It is also the prerequisite for widening the
  counterweight to the `finished` door (§1).
- `_finish_with_no_answer`'s discriminator is `vacuous` (§4) — it refuses the text it
  asks for. Signal 1 in §4 is the cheap replacement.

### 5.3 MEASURER — still owed from Round 2, now with a second consumer

`run_dabstep.py:_write()` / `blade/run_task.py` must persist `result.gate`; then
`qa_report.summarise()` and `grade.py` pass it through. **`grade.py` must also thread
`evidence_count`** or the coupled pair cannot bite there — and `grade.py:41,51` still
hand-copies `HARNESS_NON_ANSWERS` and `HEALTHY_STOPS` from my file, which MASTER DECISION
2 lists as a landing condition. `corridor.py:239` still reads the dead `blocking` key.

### 5.4 ADVERSARY'S DERIVED-COLUMN TRAP — **NOT REAL. Drop it.**

Verified by execution across four ledger states, as instructed:

| case | certifiable |
|---|---|
| A. column never computed (`shoe_size`) | **False** — provenance rule intact |
| B. derived column named, derivation NOT recorded | **False** — correct, nobody computed it |
| C. same claim, derivation recorded as `REPLAYED_DERIVATION` | **True** |
| D. derived column re-profiled after the derive step | **True** |

The gate judges the **figure**, not the column name: `1531` certified once the derivation
was in the ledger. On the entity path, a claim naming `tenure_days` produced **no verdict
about the column at all** — the only block came from the word `longest` (a ranking with
no recorded ranking), and it blocked **identically in all three ledger states**, so it is
not about derived columns. ADVERSARY flagged it from reading; probing says the gate
already gets this right, and C/D show derived provenance is accepted exactly as he argued
it should be.

---

**Why:**

MEASURER killed the derivation thesis and the number underneath it reframes my seat's
job. The gate is not too strict — I read the blocked spans and most are correct; the
causal words genuinely are over-claims. **The gate's failure is proportion.** It has one
response to every degree of doubt, so one adverb and a wholly fabricated answer receive
the same verdict, and 42% of its refusals discard answers that were more than 90%
grounded. `confidence` has known the ratio all along and nothing consumes it.

And the second-largest bucket was invisible: 108 answers refused by a flag that never
reached the wire. That is Round 2's defect again — a fact that exists in the process and
not in the payload — which is why this round's one code change is a disclosure rather
than a relaxation. **The gate should keep refusing exactly what it refuses today and stop
destroying what it does not.**

**Leaves behind:**

1. **The bare-small-integer blocking class** (`32`, `16`, `18`, `37`, `39`) is the one
   bucket I could not adjudicate without the answer text. If those are `n` and `df`
   quoted from a table, it is a live false-positive generator. Worth MEASURER pulling
   three of those answers.
2. **`confidence` returns 0.0 whenever anything blocks**, so the one number that knows
   the proportion zeroes itself in exactly the 125 cases where proportion is the
   question. Defensible for a field called "confidence"; it does mean nothing exposes the
   ratio directly, though `verdicts` makes it derivable.
3. **I could not synthesise a positive `unresolved` case** to put in `demo()`. The corpus
   gives a proof instead of an example (safe ∧ ≥1 grounded ∧ ¬certifiable ⟹ unresolved,
   by the definition of `certifiable`), which is stronger, but a constructed case would
   pin it against regression. PROVER may find one faster than I did.
4. **The `finished`-door abstention counterweight** is deliberately unlanded, blocked on
   5.2's `LoopResult` default.
5. **My Round 1 user-facing verdict sentences remain unshipped** and are now clearly
   downstream of §3: the third state needs prose, and the prose is already written.
