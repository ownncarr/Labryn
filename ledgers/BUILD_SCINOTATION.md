# BUILD_SCINOTATION.md — BUILDER-D2: the gate split one p-value into two ungrounded numbers

**Code under test: `2922f51`, plus the working tree where a measurement says
so. (`main` moved to `29f835e` mid-round; that commit adds 67 lines to
`ledgers/ROADMAP.md` and touches no code, so `2922f51` is the code baseline for
every number here.) Every paired judgement was taken with a detached worktree
at `2922f51` — `git worktree add --detach`, removed after — loaded as a SECOND
MODULE in the same process, so every number below is the same input judged
twice, once by baseline and once by the change. No `git stash` /
`checkout --` / `restore`. No junction, symlink or hardlink anywhere near
`backend/.venv`, at any point.**

**The measured files were byte-identical to the working tree at the moment of
measurement: `md5 f145f7cb76a5019b6fe672c6c6caab61` for
`app/engines/antihallucination.py` in both places, and the test file
`diff`-clean.**

**BUILDER-D1 and BUILDER-D3 were editing `agent_loop.py`, `objective.py` and
`ledgers/ARCH.md` in the shared tree throughout this round. That is exactly why
nothing was measured in the shared tree: both worktrees are detached at
`2922f51` and carry only this round's two files.** `agent_loop.py`,
`objective.py`, `conclude.py`, `partial_report.py`, `distill.py`,
`run_graph.py`, `llm/*`, `api/*`, `frontend/*` and `scripts/*` were READ and
never written.

**FILES WRITTEN:** `app/engines/antihallucination.py` (+39 -6),
`tests/test_a_typeset_dash_is_still_a_minus_sign.py` (new, 56 tests),
`ledgers/BUILD_SCINOTATION.md`.

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Written before `_UNICODE_MINUS` was touched and before any test existed. Not
edited afterwards.)*

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence contains no benchmark noun:

> *"Your checker blocked my p-value. I wrote `p = 1.6e‑39` — the number your own
> tool printed two lines above — and it came back telling me that `1.6` appears
> in no recorded observation and that `39` appears in no recorded observation.
> I did not retype it. I pasted it into a doc and pasted it back."*

The workflow is any product whose output passes through a text editor, a
Markdown renderer, a browser, a chat client, or a model writing prose for a
human. Word, Google Docs and every editor with "smart dashes" on rewrite a
hyphen between two characters as U+2011 NON-BREAKING HYPHEN, on purpose, so a
number does not wrap across a line. A journal prints `×10⁻¹⁰⁴`. The gate reads
ASCII `-` and nothing else, so the more carefully a figure is typeset the less
likely the gate is to recognise it — **the gate gets weaker as the writing gets
better**, which is the inversion this harness exists to prevent, and which the
comment at `_SUPERSCRIPT_DIGITS` already names for a neighbouring spelling.

**2. What does this still REFUSE?**

This is a TOKENIZER change and a NARROWING one, and both halves need saying.

* It refuses everything it refused. No verdict rule, no pool, no tolerance and
  no judge is touched. §5 proves it over the whole gate suite.
* **The bare mantissa still blocks.** A pool holding `1.5984772475166925e-39`
  does not ground a claim of `1.5984772475166925`: the tolerance is half an ulp
  of the written figure (5e-17) and the distance is 1.598. §6 shows it.
* **A wrong exponent still blocks.** `1.5984772475166925e‑38` against a measured
  `…e-39` is a factor of ten out and refuses.
* **It removes numbers from the grounding pool.** An observation that itself
  writes `1.59e‑39` used to contribute the two phantom operands `1.59` and `39`
  to `numbers()`. After the change it contributes one number, `1.59e-39`, and a
  claim of `39` that previously grounded against that parse artefact now
  BLOCKS. §6 shows that case too. The change subtracts from the grounding pool;
  it adds nothing to it.
* What it stops refusing is one thing only: a figure whose exponent sign is a
  dash the Unicode standard classifies as a hyphen or a minus rather than the
  ASCII one.

**3. Would this exist if the model were better?**

Yes, and more so. A better model writes for a human reader, and writing for a
human reader is exactly what produces `p‑value`, `1.6e‑39` and `8.43×10⁻¹⁰⁴`.
A worse model emits `1.6e-39` because it is echoing a repr. The defect is in
the harness's reader, the harness owns the reader, and no prompt instruction
survives a text editor's autocorrect. Harness.

---

## 2. THE DEFECT, ROOT-CAUSED BY EXECUTION AND NOT BY READING

The brief says the extractor splits scientific notation. **It does not — it
splits scientific notation written with a dash that is not ASCII.** Executed at
`2922f51`, before any edit:

```
'p = 1.59e-39'                -> ['1.59e-39']              one figure
'p = 1.59E-39'                -> ['1.59E-39']              one figure
'p = 1.59e+39'                -> ['1.59e+39']              one figure
'2.5e3'                       -> ['2.5e3']                 one figure
'p = 8.43x10^-104'  (U+00D7)  -> ['8.43x10^-104']          one figure
'p = 9.34 \times 10^{-46}'    -> ['9.34 \times 10^{-46}']  one figure

'p = 1.5984772475166925e‑39'  -> ['1.5984772475166925', '39']     <- U+2011
'p = 1.59e−39'                -> ['1.59', '39']                   <- U+2212
'p = 1.59e–39'                -> ['1.59', '39']                   <- U+2013
```

Requirement 1 of the brief was ALREADY MET for `1.59e-39`, `1.59E-39`,
`1.59e+39` and `2.5e3`, and had been since the `_SCI_NOTATION_RE` round. Had I
built to the brief's diagnosis I would have written a second exponent pattern
beside the one that already worked — two answers to one question, and the
comment at `_normalize_number` says what happens next: *"two patterns for one
notation is two answers to one question, and the second one drifts."*

**The actual fault is two lines wide.**

```python
_UNICODE_MINUS = "−‒–—‐﹣－"   # no U+2011
...
r"(?:[eE][-+]?\d+)?(?:\?%)?"                                   # not _SIGN_RE
```

The module had a considered set of dashes-that-are-minus-signs and a name for
it, and the `e` exponent — the single most common spelling of the notation —
did not use it. U+2011 NON-BREAKING HYPHEN was additionally absent from the set
itself, and U+2011 is precisely the character an editor substitutes so a figure
does not wrap across a line. The field answer used it.

**The field answer's own text, verbatim from the artifact:**

```
'...a p‑value of 1.5984772475166925e‑39, indicating a highly
 significant difference in the opposite direction to the paper’s claim...'
```

Two U+2011 in one sentence: one in `p‑value`, one in the exponent. Nothing in
that answer was retyped — the run measured `welch_p: 1.5984772475166925e-39`
and the model wrote it back with the typography it writes prose in.

---

## 3. THE EXTRACTION RULE

One sentence: **a sign is a sign whichever dash was used to write it, in the
mantissa and in the exponent alike.**

```
_UNICODE_MINUS   gains U+2011, and is now the eight dashes that occur as a
                 minus sign in running text: U+2010 U+2011 U+2012 U+2013
                 U+2014 U+2212 U+FE63 U+FF0D, beside ASCII '-' and '+'.
_NUM_RE          the `e`/`E` exponent sign is `_SIGN_RE`, not `[-+]?`.
_SCI_NOTATION_RE the `10^{-46}` exponent sign is `_SIGN_RE`.
_SCI_EXPONENT_RE the group it is pulled back out with, likewise.
_THRESHOLD_RE    likewise, so `alpha = 5e−2` is suppressed WHOLE rather than
                 leaving a bare `2` behind as a claim nothing can ground.
_normalize_number  folds every one of them to ASCII `-` before anything reads
                 the token as a number, in ONE place, because `float()` accepts
                 exactly one spelling and a second copy of "which dashes are
                 minus signs" is how the matcher starts disagreeing with the
                 extractor about what the text said.
```

**It cannot invent a negative number from a range.** `_NUM_GUARD`'s
`(?<![A-Za-z0-9_])` refuses a sign that follows a digit, so `2020-2024` is two
figures for all nine dashes — executed for all nine in
`test_a_range_separator_is_still_not_a_sign`. That guard is why widening the
sign class is safe at all, and it is why the two range-separator guards in
`_numbers_in` and `extract_claims` were left alone: with the lookbehind in
front of them they cannot fire on a typeset dash, and editing dead code to
match a widening it is not exposed to is diff for its own sake.

---

## 4. THE EQUIVALENCE RULE, AND THE TOLERANCE

**Requirement 2 of the brief was already satisfied, and the right action was to
verify it and write it down rather than build it again.** Executed at
`2922f51`, before any edit:

```
pool = [1500.0]
  '1.5e3'    grounded     '1.5E+03'  grounded
  '1500'     grounded     '1.50e3'   grounded
  '1499.9'   REFUSED
```

Grounding has never been a string test. `_best_match` computes
`abs(candidate - value) <= tolerance` over floats, so the notation a figure was
written in cannot decide whether the run measured it.

**The tolerance is HALF AN ULP OF THE FIGURE AS WRITTEN** — `_tolerance_for`,
whose docstring now states the equivalence consequence as well as the rule:

| the claim | tolerance | why |
|---|---|---|
| `1500` | 0.5 | no decimals: the author wrote it to the unit |
| `1.5e3` | 50 | one decimal of mantissa at exponent 3 = 0.5 x 10^-1 x 10^3 |
| `0.296` | 0.0005 | three decimals |
| `1.5984772475166925e-39` | 5e-55 | sixteen decimals of mantissa at 10^-39 |

**Why half an ulp and not a relative epsilon.** Both halves are measured and
both are in the code's own comments. A FLAT 0.5 made `p = 1e-30` match every
correlation ever recorded, because every correlation is within 0.5 of 1e-30. A
FLAT RELATIVE epsilon refused `5.771e-22` against a measured 5.77138...e-22 —
which is how every run in this product reports a p-value, at display precision.
Half an ulp of the figure as written is the only rule that admits the second
and refuses the first, and it says something true: *the claim is checked at the
precision its author chose, and no finer.*

**Executed, both directions:**

```
claim '1.5e3'  tolerance 50.0   pool [1478.0] GROUNDED   pool [1500.0] GROUNDED
claim '1500'   tolerance  0.5   pool [1478.0] REFUSED    pool [1500.0] GROUNDED
```

A measured 1478 grounds `1.5e3` and does not ground `1500`. That is not a
looseness — 1478 IS 1.5e3 to two significant figures, and a writer who chose
two significant figures has said nothing false. A writer who chose four has.

**This does not undermine `conclude.Figure.written`.** That field is the string
as the ENGINE wrote it, because formatting a float mints a figure nobody
observed. The rule here runs the other way: it decides whether an OBSERVATION
carries a claim, and it never produces a new string for anyone to quote.
`_number_candidates` makes the same distinction explicitly for the
percent/proportion swap — *the first is what to COMPARE against; the second is
the only one that may be QUOTED* — and nothing in this round touched either.

---

## 5. THE DOUBLE-JUDGE DIFF OVER THE WHOLE GATE SUITE

BUILDER-S1's method, as BUILD_SUFFICIENCY and BUILDER-Z2 ran it. The `2922f51`
module is loaded from a detached worktree with
`importlib.spec_from_file_location` into the SAME process, and every call to
`AntiHallucinationEngine.check` the suite makes is judged TWICE, on the same
text and the same ledger. Compared: `safe`, `certifiable`, `vacuous`,
`confidence`, `claims_checked`, `blocking_count`, `summary`, and per claim
`kind`, `text`, `verdict`, `reason`, `supporting_ref`, `blocks`, `unresolved`,
`provenance`.

```
60 gate-touching test files (the 59 that import the module, plus this
round's own), detached worktree at 2922f51 + this change:

  2 failed, 1,408 passed, 8 skipped   (302 s)
  paired judgements                   1,787
  judgements differing in any field      14
```

Both failures are `test_integration_wiring.py`
(`..._is_a_test_mismatch`, `..._refuses_the_first_finish...`). **Attributed,
not assumed:** the PRISTINE `2922f51` worktree, with none of my files present,
gives the identical pair — `2 failed, 20 passed`. They are the two traces
BUILD_HYGIENE §4, BUILD_PROVENANCE §5, BUILD_CONCLUDE §6 and BUILD_SUFFICIENCY
§5 all found pre-existing.

### THE HARNESS BUG THAT PRODUCED TWO FALSE DIFFERENCES, AND WHY IT IS HERE

The first run of this harness reported **2 verdict-level differences** on
`'Association with <column> is 0.4417.'` — UNGROUNDED/blocking at baseline,
UNVERIFIABLE/unresolved after. **Neither was produced by this change.** The
ledger in that test is `_LedgerWithAWiderPool`, a SUBCLASS that overrides
`numbers()`, and the mirror rebuilt a plain `EvidenceLedger` from `_items` —
so the baseline judge was handed a DIFFERENT LEDGER. The mirror now carries a
subclass's extra pool across while leaving each module's own PARSE of the items
alone, because that parse difference is the thing being measured. It is
recorded rather than quietly fixed because a double-judge harness that mirrors
its input imperfectly manufactures exactly the finding it exists to rule out,
and the next person to reuse this method needs to know the shape.

### ZERO DIFFERENCES FROM THE PRE-EXISTING SUITE

**All 14 differing judgements come from this round's own test file**, and they
are identifiable mechanically: every one of the 14 texts contains `slider`,
`pilotchute`, `einkorn` or `kamut`, nouns that occur nowhere else in `app/` or
`tests/`.

```
paired judgements                                       1,787
of which the pre-existing 59 files made                 1,773   differences: 0
of which this round's two-world file made                  21   differences: 14
```

**`verdict`, `reason`, `supporting_ref`, `unresolved`, `blocks`, `provenance`,
`safe`, `certifiable`, `confidence`, `claims_checked`, `blocking_count` and
`summary` are identical on all 1,773.** An answer with 248 grounded figures and
3 unsupported spans keeps all 248 and all 3, because nothing in the suite that
grounds or refuses moved anywhere.

### THE BLAST RADIUS OUTSIDE THE GATE SUITE

A change to number extraction has three consumers that are not the gate:
`conclude.py`, `fact_checker_engine.py` and `agent_loop.py` all call
`numbers_in` / `number_is_present` / `_to_float`. Executed for every consumer,
mechanically: `grep -lE "numbers_in|number_is_present|_NUM_RE|_to_float|
_is_grounded_number|_normalize_number|_tolerance_for"` over `app/` and
`tests/` returns those three plus the module itself, and every TEST file it
returns is already inside the 60. The 46 further files that exercise
`conclude`, `fact_checker_engine`, `agent_loop` or `magnitude` and are NOT in
the 60 were run as well, double-judged the same way:

```
46 files, same worktree:   1 failed, 1,182 passed, 6 xfailed  (506 s)
                           paired judgements               1,519
                           judgements differing in any field    0
```

The one failure is `test_prompt_compression::test_every_schema_property_
survives_compression`. **Attributed:** pristine `2922f51`, none of my files
present, same 46 files — `1 failed, 1,182 passed, 6 xfailed` (489 s), the
identical test.

```
TOTAL PAIRED JUDGEMENTS ACROSS BOTH RUNS ............ 3,306
differing ...........................................    14
of those, from a test file that did not exist before    14
```

### THE 14, ENUMERATED BY SHAPE AND DEFENDED ONE BY ONE

**SHAPE A — the fix itself. 6 judgements: 3 dashes x 2 domains.**

```
"... at p = 1.5984772475166925e{U+2011 | U+2212 | U+2013}39."
   ledger: STATISTICAL_TEST recording welch_p: 1.5984772475166925e-39

                    2922f51                       the change
claims_checked      2                             1
verdict[0].text     '1.5984772475166925'          '1.5984772475166925e‑39'
verdict[0].verdict  ungrounded                    GROUNDED
verdict[0].reason   "appears in no recorded       "matches a recorded
                     observation for this run"     observation"
supporting_ref      None                          step-6:test_hypothesis
provenance          None                          measured
blocks              True                          False
blocking_count      2                             0
safe                False                         True
certifiable         False                         True
confidence          0.0                           1.0
summary             "2 unsupported claim(s)"      "All 1 checkable claim(s)
                                                   traced to recorded evidence."
```

**Defence.** The run measured this number and the answer states it. The
baseline verdict is FALSE on its own terms: `1.5984772475166925` does appear in
a recorded observation — as the mantissa of the figure the answer wrote — and
`39` is not a figure anybody wrote at all. `certifiable` moving to True is the
purpose of the round and it happens on exactly the input where the claim IS the
measurement: change one digit of the mantissa or one digit of the exponent and
it does not (Shape B). The ASCII spelling of the same sentence is in the same
parametrisation and produced NO difference, which is the control.

**SHAPE B — the refusal survives and the span it quotes is corrected.
8 judgements: 4 wrong figures x 2 domains.**

```
"... at p = 1.5984772475166925e‑38."   (exponent wrong by one order)
"... at p = 1.5984772475166925e‑40."   (exponent wrong by one order)
"... at p = 2.5984772475166925e‑39."   (mantissa wrong)
"... at p = 4.21e‑17."                 (fabricated outright)

                    2922f51                       the change
claims_checked      2                             1
blocking_count      2                             1
verdict[0].text     '1.5984772475166925'          '1.5984772475166925e‑38'
verdict[0].reason   "<mantissa> appears in no     "<the whole figure> appears
                     recorded observation..."      in no recorded observation..."
safe                False                         False        <- unmoved
certifiable         False                         False        <- unmoved
```

**Defence.** Nothing stopped being refused. `safe`, `certifiable`, `verdict`
and `blocks` are all unmoved: the figure is UNGROUNDED and BLOCKING in both
columns. What changed is that the refusal names **the figure the writer wrote**
instead of a fragment of it, and stops inventing a second refusal about a
number (`38`, `40`, `17`) that appears in the answer only as part of another
one. `_SCI_NOTATION_RE`'s own comment asked for exactly this when it said the
match is made *"as one token, so the span the refusal quotes covers the whole
expression rather than a fragment of it"* — this round extends that from the
LaTeX spelling to the `e` spelling. A refusal a reader cannot act on because it
quotes half a number is the UX half of the same defect.

**There is no third shape.** 6 + 8 = 14, and `certifiable` appears in exactly
the 6 of Shape A.

---

## 6. THE FIELD CASE, JUDGED TWICE IN ONE PROCESS

### THE REBUILD IS CALIBRATED, NOT ASSUMED

The ledger is rebuilt from `backend/workspace/field-t3/evidence.labrynn` —
the run's own persisted evidence, written by `agent_loop`'s `write_quietly`,
not a fixture of mine — through the module's own `Evidence` / `EvidenceLedger`.
Judged by the BASELINE module at `2922f51`, it returns the payload the live run
recorded, field for field:

```
BASELINE REPRODUCES THE ARTIFACT: True
  safe / certifiable / vacuous / confidence / summary / claims_checked /
  blocking_count all equal, and all NINE verdicts equal on
  kind, text, verdict, reason, supporting_ref, blocks, unresolved, provenance.
```

That is the check that the rebuilt ledger IS the ledger, and everything below
rests on it.

### BEFORE AND AFTER

```
                       2922f51 (baseline)     the change
safe                   False                  True            <- MOVED
certifiable            False                  False
vacuous                False                  False
confidence             0.0                    0.875           <- MOVED
claims_checked         9                      8               <- MOVED
blocking_count         2                      0               <- MOVED

BLOCKING at baseline: ['1.5984772475166925', '39']
BLOCKING after      : []

baseline summary: 2 unsupported claim(s); 1 unverifiable claim(s) 2 claim(s)
                  come from a source this run read and no measurement in this
                  run reproduces them.
change   summary: 1 unverifiable claim(s) 2 claim(s) come from a source this
                  run read and no measurement in this run reproduces them.
```

`claims_checked` falls from 9 to 8 because ONE number is now one claim. The
p-value is judged GROUNDED against `step-6:test_hypothesis`, which is where it
came from. The provenance clause — *2 claim(s) come from a source this run read
and no measurement in this run reproduces them* — is unchanged to the byte,
which is the whole point: the answer was always saying the right thing.

### WHAT THIS DOES TO THE RUN, EXACTLY

The artifact records:

```
stopped        : uncertified
detail         : unsupported: '1.5984772475166925' (ungrounded); '39' (ungrounded)
gate_refusals  : 3
```

`agent_loop` sets `stopped_reason = "uncertified"` in exactly one place, on
`if unsupported:` where `unsupported = self._unsupported_claims(gate)`, and
that function is documented as *"Exactly `gate.blocking`"*. **`gate.blocking` is
now empty, so that branch is not reached at all** — and the three gate refusals
the run spent rewriting a correct answer are three refusals it no longer spends.
Read only, at HEAD; `agent_loop.py` was not edited.

### AND IT STILL DOES NOT CERTIFY — PRECISELY WHY

```
unresolved  relational  'yield of 48.53 kg for the control arm'
            "this sentence asserts a joint relationship over arm, yield_kg,
             and no test in this run measured two or more columns together"
```

`certifiable` requires no unresolved assertion, and this one is unresolved.
**It is not a numeric defect and no change to number extraction can reach it.**
The cause is one field:

```
statistical_test items, and their meta keys:
  ('step-1:screen_leakage',  [])
  ('step-6:test_hypothesis', [])
```

`_judge_relational` reads `e.meta["measured_columns"]`. The run executed
`test_hypothesis  feature=arm  target=yield_kg  n=180` and returned a Welch
ANOVA over exactly those two columns — and the evidence item recording it
carries **no meta at all**, so the judge cannot see the test the same run ran,
and reports that no test measured two columns together. The answer's opening
sentence is therefore unresolved and certification is denied.

**That is a real, separate, live defect, and it belongs to whoever owns
`agent_loop`'s ledger construction — not to this file.** It is stated here
rather than fixed because fixing it means writing `agent_loop.py`, which
BUILDER-D1 holds. It is also NOT an artefact of the rebuild: the LIVE run
produced the identical verdict with the identical reason, which is in
`field_t3_run.json` and is reproduced above.

---

## 7. A FABRICATED FIGURE STILL DOES NOT GROUND

`measured_numbers`' own docstring records the failure mode this round could
have reproduced: **65-96% of randomly fabricated figures certified** when the
grounding pool was widened. This change moves in the opposite direction — it
takes numbers OUT of the pool — but "it should be fine" is not a measurement.

### SYNTHETIC, ADVERSARIAL, IN BOTH DOMAINS

`test_fabricated_scientific_notation_does_not_ground`. 400 figures nobody
measured, drawn to look like the answer: p-value-shaped mantissas at exponents
-120..-2 and plain figures at exponents 0..4, each written with a randomly
chosen dash from the nine the extractor now reads. Pool: the run's own
measurements.

```
fabricated figures drawn ............................ 400
excluded as honest near-hits (see below) ...........    0    on this seed
grounded ...........................................    0
```

**The exclusion clause is the gate's own rule, and it is named rather than
tuned.** A figure inside `_tolerance_for` of a measurement is not a fabrication
the gate should catch; it is a writer reporting a measured figure to fewer
digits, which is the thing the tolerance exists to allow.

**The clause exists because an earlier draw of this test produced one.** The
first version used a relative epsilon of 1e-3 to filter near-hits and failed,
grounding `2.9e2` against a measured `293.89` — two significant figures, and
293.89 rounds to 2.9e2. **Grounding that is CORRECT**, and the honest response
was to make the filter the gate's own tolerance and say so, not to widen an
epsilon until the number went away. The case is now asserted deterministically
instead of left to a draw, in both domains:

```
test_an_honest_near_hit_is_a_correct_grounding_not_a_fabrication
  '2.9e2'   GROUNDED  against 293.8900067974862   (2 s.f., tolerance 5)
  '293.89'  GROUNDED                              (2 d.p., tolerance 0.005)
  '2.8e2'   REFUSED
  '293.88'  REFUSED
```

### END TO END, NOT JUST THE PREDICATE

`test_a_fabricated_p_value_still_fails_the_whole_gate`, both domains:

```
"... differs from <level> at p = 4.21e‑17."   (U+2011, the field's own dash)
  safe            False
  certifiable     False
  blocking        ['4.21e‑17']
```

**And the refusal is now BETTER, not merely preserved.** At `2922f51` the same
sentence blocked `'4.21'` and `'17'` — two spans, neither of which is the thing
the writer wrote. The refusal now quotes the figure, which is what
`_SCI_NOTATION_RE`'s own comment asked for when it said *"the span the refusal
quotes covers the whole expression rather than a fragment of it."*

### THE DIRECTION NOBODY ASKS ABOUT: THE POOL SHRINKS

`test_reading_the_exponent_takes_numbers_OUT_of_the_grounding_pool`, both
domains. An OBSERVATION that itself writes `1.59e‑39` used to contribute the
two phantom operands `1.59` and `39` to `numbers()`, and a claim of `39`
grounded against an artefact of the parser:

```
                        2922f51            the change
pool from the item      [..., 1.59, 39]    [..., 1.59e-39]
claim '39'              GROUNDED           UNGROUNDED, blocking
```

A widening that also un-grounds a claim is not a widening.

---

## 8. THE UNICODE FORMS — WHAT WAS HANDLED, AND WHAT WAS DECLINED

The brief asked for a decision on the unicode forms and said that declining
must be stated rather than left unsaid. Decided, by execution, form by form.

### HANDLED, AND EIGHT OF THESE ALREADY WERE

```
OK  1.59e-39            ASCII                        already worked
OK  1.59E-39            uppercase                    already worked
OK  1.59e+39            explicit plus                already worked
OK  2.5e3               unsigned exponent            already worked
OK  9.34 \times 10^{-46}   LaTeX                     already worked
OK  9.34 \cdot 10^{-46}    LaTeX                     already worked
OK  8.43 x 10^-104      ASCII x, caret               already worked
OK  8.43x10^-104 (U+00D7) multiplication sign        already worked
OK  8.43x10^-104 with superscript digits U+207B...   already worked
OK  1,59e-39            European decimal comma       already worked

OK  1.59e-39 with U+2011 U+2212 U+2013 U+2010 U+2012 U+2014 U+FE63 U+FF0D
OK  8.43 x 10^{U+2212 104}   typeset minus inside the braces
```

`8.43x10^-104` in every spelling was already read as one figure, including the
journal's superscript form the brief names — `_SUPERSCRIPT_DIGITS` handled it,
and the ledger entry above it records the BLADE run that put it there. **The
`×10⁻¹⁰⁴` form was NOT a gap and is not claimed as a fix.** What was missing
was the typeset minus, in the `e` form and inside the braces.

### DECLINED, AND NAMED

```
--  8.43 x 10-104        `x 10` with NO caret and no superscript
--  9.34 U+00B7 10^{-46} MIDDLE DOT as the multiplication sign
--  9.34 * 10 ** -46     Python exponentiation
--  1.59e - 39           spaces around the exponent sign
--  "1.59 times ten to the minus 39"   written out in words
--  1.5k  2.3M  5u       SI / engineering prefixes
```

**Why `x 10-104` is declined and not "one more dash".** `10-104` with no caret
is indistinguishable from the range `10-104`, which is a thing people write.
Reading it as an exponent would invent a figure of 8.43e-104 out of a sentence
that said "between 10 and 104" — and `_NUM_GUARD`'s own comment records
exactly that class of regression: *"in the range `10-20` the second value is a
real figure, and a guard written `(?<![A-Za-z0-9]-)` silently swallowed it."*
The caret, the braces and the superscript are all explicit markers that this
is an exponent. Without one there is nothing to read.

**Why the middle dot is declined.** U+00B7 is a decimal point in several
locales. Adding it to the multiplication set would make `9·34` a product.

**Why the SI prefixes are declined, and this is the worst of the six.** `1.5k`
currently yields the figure `1.5` — the magnitude is silently dropped, so a
claimed `1.5k` can ground against a measured 1.5. That is a WRONG READ rather
than a missed one, and it is a different defect with a different shape
(a suffix that multiplies, not a sign). It is recorded here and not fixed in
this round; it is not made worse by anything in this round.

---

## 9. GATE 2 — THE SECOND-DOMAIN TEST

`tests/test_a_typeset_dash_is_still_a_minus_sign.py`, 56 tests, every
behavioural assertion parametrised over two worlds that share no vocabulary:

```
A PARACHUTE RIGGING LOFT   ripcord, lineset, vent_band, deploy_altitude,
                           riser_peak_kn, slider, pilotchute
A LEVAIN BAKER'S CROCKS    banneton, levain, einkorn, kamut, sponge_ratio,
                           flour_blend, rise_ratio
```

Checked mechanically rather than asserted: `deploy_altitude`, `slider`,
`pilotchute`, `banneton`, `levain`, `einkorn`, `kamut`, `sponge_ratio`,
`flour_blend`, `rise_ratio`, `lineset`, `vent_band` and `parachute` each have
ZERO occurrences anywhere in `app/` or `tests/` outside this file. The two
worlds share no word with each other and the pair is not
water-pressure/photometry, bicycle/vineyard, cold-chain/library, orchard/kiln,
grain-elevator/dental, cormorant/obsidian, glacier/switchboard,
tannery/snowpack, ferry/mushroom, launderette/choir, locksmith/bakery,
cheese-cave/luthier, aviary/foundry, saltworks/puppet-theatre,
saltpan/radiosonde, harbour-dredging/millinery, tram-depot/seed-bank,
ropeway/cuneiform-archive, pyrotechnics/subtitling, peat-bog/orbital-debris,
bindery/seismograph, wind-turbine/tattoo-studio, rice-paddy/numismatic,
tea-estate/numismatic-auction, oyster-hatchery/stained-glass,
apiary/pipe-organ, lighthouse/taxidermy, lighthouse-fog/llama-fleece,
marble-quarry/perfumery, archive-bindery/balloon-sounding, or
saffron/submarine-cable.

**Pass on one and fail on the other would mean it learned a domain.** Both
pass, and both fail identically at `2922f51`:

```
the change      56 passed
2922f51         25 failed, 29 passed     (the file copied in, nothing else)
```

Of the 25, every domain-parametrised one fails in BOTH worlds — never one.

### GATE 1 — THE VOCABULARY SCAN

```
tests/test_no_benchmark_vocabulary_reaches_the_model.py     7 passed
```

---

## 10. WHAT THE GATE STILL CANNOT READ, AND WHAT THIS ROUND DID NOT TOUCH

* The six notations in §8, which are declined with reasons and not oversights.
* **`1.5k` / `2.3M` silently drop the magnitude.** Recorded in §8; not fixed.
* **A 64-character sha256 passes by being INVISIBLE.** `_IDENT_RE` caps an
  identifier at 48 characters, so an attestation returns
  `safe=True, claims_checked=0` — a pass that looks like a pass. **This change
  neither improves nor worsens it**, because it touches number extraction only,
  and that is now pinned by execution rather than asserted:

  ```
  test_the_identifier_cap_is_exactly_where_it_was
    `<64 a's>`   ->  []            invisible, as before
    `<48 a's>`   ->  ['aaa...']    the cap, exactly where it was
    Gate.check("The archive hashes to `<64 a's>`.")  ->  verdicts == [], safe True
  ```

  It is NOT FIXED. It is pinned so the next person who widens a pattern finds
  out whether they moved it.
* **The field answer still does not certify**, for the relational reason in §6:
  `test_hypothesis` evidence carries no `measured_columns`, so the judge cannot
  see the test the same run ran. That is `agent_loop`'s ledger construction and
  it is the single highest-value thing left on this trace.
* `conclude.Figure.written` is untouched, and so is every rule about what may
  be QUOTED as opposed to COMPARED.
