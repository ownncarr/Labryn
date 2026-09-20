# BUILD_SUFFICIENCY.md — BUILDER-W9: Wave 3 item 7, the Evidence Sufficiency Gate

**Code under test: `b8c1877`, plus the working tree where a measurement says so.
Every measurement in this file was taken with a detached worktree at `b8c1877`
(`git worktree add --detach`, removed after) loaded as a SECOND MODULE in the
same process, so every number below is a paired judgement of the same input by
baseline and by the change. No `git stash` / `checkout --` / `restore`, no
junction/symlink/hardlink anywhere near `backend/.venv`, at any point.
`agent_loop.py`, `capabilities.py`, `llm/*`, `app/api/*`, `frontend/*` and
`scripts/*` were READ and never written.**

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

*(Written before `certifiable` was touched and before `Sufficiency` existed.
Not edited afterwards.)*

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and there are two sentences because there are two halves, neither
containing a benchmark noun:

> *"Your panel says 'All 1 checkable claim traced to recorded evidence' under a
> reply that never answers me. It repeated my question back and your tool put a
> green tick on it. So what is the tick for?"*

> *"It had the answer at step four and kept going for another thirty-two,
> because nothing in it ever asks 'is this enough?'."*

The workflow is any product that certifies its own output and then decides
whether to keep working. Both halves are the same question — *what can be
safely stated from what we hold* — asked once of a finished text and once of a
run in flight. The first half is a trust badge that can be bought with a noun
lifted from the question; every question contains a noun from its own data, so
the badge is purchasable in every task this product will ever run. The second
half cannot be built on top of the first while the first is buyable.

**2. What does this still REFUSE?**

The certification change is a CONJUNCT, so it can only ever refuse MORE, never
less, and it touches nothing that blocks:

* **It still refuses everything it refused.** `blocks`, `safe`, `unresolved`,
  `confidence`, every `verdict`, every `reason` and every `supporting_ref` are
  untouched — proved by paired judgement over the whole gate suite in §5. An
  answer with 248 grounded figures and 3 unsupported spans keeps all 248 and
  all 3 refusals.
* **What it newly refuses, named:** certification for a text whose ONLY
  grounded claim is a bare ENTITY — a name that exists in the data — with
  nothing predicated of it. That is the echo, and it is also a terse one-word
  answer. §4 states why the second is correct and not collateral damage.
* **The sufficiency gate refuses to say "stop looking".** It answers
  *can a claim be safely stated*, never *has everything worth doing been done*.
  It is published as a NECESSARY condition on finishing and never a sufficient
  one, so a caller may use it to refuse a finish and may not use it to command
  one. §7 gives the measurement that forces that boundary.
* **It refuses to compute "unresolved" as "not settled".** Every unresolved
  item names the producer that recorded it. `settled` is a property of the
  verdict WORD (BUILD_CONCLUDE §8.4) and contributes one labelled source among
  several, never the list.

**3. Would this exist if the model were better?**

Yes, and the certification half is the sharper case. A better model writes
prose with MORE nouns from the data in it, so the buyable claim is more
available, not less; the defect is in the predicate, and no model has access to
the predicate. The sufficiency half exists because the decision *have we got
enough* is a property of the evidence the harness holds and of the gate the
harness owns — a model asked to self-assess sufficiency is being asked to grade
its own homework against evidence it can only see through its own summary of
it. Both are harness, and both REMOVE an LLM dependence rather than adding one.

---

## 2. FREQUENCY, MEASURED, BEFORE CAPABILITY — AND WHERE THE ANSWERS ACTUALLY WERE

**The brief says W6's 78 harness rows carry real answers. They do not.**
`qa_report.py:11` is explicit about it — *"WHAT IT DELIBERATELY DOES NOT STORE.
Not observations, not the answer text"* — and the per-attempt artifacts
(`scripts/benchmarks/harness_*.json`) are gone: 0 on disk, 0 in git, because
`harness_eval.py` writes them beside itself and nothing commits them. Of the 78
rows, 75 carry `answerCertified`, `correct`, `question` and `whyCorrect`, and
**none carries the text that was judged.**

**The answers are in the run graph.** `.labrynn/labrynn.db` at HEAD holds W6's
rebuilt corpus — 85 runs, 1,204 nodes, 1,610 edges — and every `output` node
carries `attrs.answer`. `steps` is empty on that path BY DESIGN, so the
`EvidenceLedger` those runs held is not stored either; but the `dataset` nodes
carry a `sha256` and **`.labrynn/artifacts` still holds the bytes** (15
content-addressed blobs). So the ledger is rebuildable from the file the run
actually read, through the product's own `DataEngine.profile_file` and
`EvidenceLedger.add_profile` — not through a fixture of mine.

```
output nodes carrying an answer ....................... 77
of those, matched to a harness_eval task by objective .. 71
datasets preserved and re-profilable .................. 15 blobs
pre-existing 52-run corpus: answers stored ............. NONE. Cannot be re-judged.
```

**THE RECONSTRUCTION IS CALIBRATED, NOT ASSUMED.** W6 measured Finding 1 live at
`f381078`, from an artifact that no longer exists. Rebuilt here at `b8c1877`
from the preserved bytes, the gate returns the payload W6 printed, field for
field:

```
certifiable true · vacuous false · claims_checked 1 · blocking_count 0
verdict[0] kind=entity text='delicates' verdict=grounded
           reason="an observed value of column 'program' in the attached dataset"
run_health.assess -> answer_certified: True
```

That is the check that the rebuilt ledger IS the ledger, and everything in §6
rests on it.

### THE FREQUENCY

```
CORPUS A -- W6's run graph, 77 answers (71 matched to a task), judged at b8c1877
  answers the GATE certified ..................... 11 of 77
  of those, grounded ONLY on a bare name ..........  2   = 18% of all certifications
  answers run_health certified ....................  6 of 71
  of those, grounded ONLY on a bare name ..........  2   = 33% of all certifications
  both are the weak model, both restate the question, and both are WRONG

CORPUS B -- this repository's own gate suite, 59 files, measured AT b8c1877
  gate judgements made .......................... 1,190
  judgements that CERTIFIED .....................   293
  of those, grounded ONLY on bare names ..........    58   = 20% of all certifications
  certifications that survive the change .........   235   (= 293 - 58, exactly)
```

**One in five of everything this repository's own gate certifies is a text with
nothing predicated in it.** That is a property of the predicate, measured on the
corpus the project maintains for the gate, and it is the frequency the capability
rests on -- not the two live rows, which are the proof that it reaches real runs.

**The rule that outranks the three gates is about CAPABILITIES justified by 2-3
failures, and this is not one.** Two rows is a small numerator and the numerator
is not the argument: *every question contains a noun from its own data*, so the
certification is buyable in **every task this product will ever run**. The
denominator that matters is not "runs that did it" but "certifications that
could have been bought", and on the only corpus that survived with answers in it
that is one in three.

---

## 3. THE QUESTION-ECHO ANSWER, BEFORE AND AFTER

Same text, same rebuilt ledger, same process, `b8c1877` against the change:

```
"We need to summarise the results to find the number of cycles that ran the
 'delicates' program."

                     b8c1877                      the change
safe                 true                         true          <- unmoved
blocking_count       0                            0             <- unmoved
claims_checked       1                            1             <- unmoved
vacuous              false                        false         <- unmoved
confidence           1.0                          1.0           <- unmoved
verdict[0]           entity 'delicates' GROUNDED  identical     <- unmoved
supporting_ref       the dataset                  identical     <- unmoved

certifiable          TRUE                         FALSE
answer_certified     True                         False
summary              "All 1 checkable claim(s)    ... + "Every claim traced here
                      traced to recorded              is a NAME that exists in the
                      evidence."                      data and not a statement
                                                      about it, so there is nothing
                                                      here to certify."
```

**Nothing is refused that was not refused before.** The claim is still grounded,
still cited, still not blocking. What stopped is the badge.

---

## 4. THE CHANGE, AND IT IS ONE CONJUNCT

`GateResult.certifiable` required *safe, at least one GROUNDED claim, no
unresolved assertion*. It now requires the grounded claim to **predicate
something**:

```python
and any(v.verdict is Verdict.GROUNDED and v.claim.kind is not ClaimKind.ENTITY
        for v in self.verdicts)
```

A grounded `ENTITY` is a MENTION — *this name exists in the data*. Every other
kind is a statement ABOUT the data. Grounding a mention says the noun is real;
it has never said the sentence around it is.

**Why this and not a phrase list.** "Not Applicable" certified until
`ABSTENTIONS` closed it; narration certified straight past `ABSTENTIONS`; a
third list is beaten by the fourth phrasing. What is buyable was never the
phrase — it is the claim KIND, and a kind is a closed set of nine where a
phrasing is not.

**Which way a tenth kind defaults, stated because someone will add one.**
Everything except `ENTITY` counts, so a new kind certifies by default. The other
default would let an unrelated addition start REFUSING certification to answers
that hold it today, and losing a certification silently is the expensive
direction here.

**`mentions_only` is the second half and it is disclosure only.** This file has
twice found a refusal reason that never left the process — `unresolved`, then
`provenance` — so the state gets a name and one clause of `summary()`. Empty
whenever it is not the case, on the terms `_reproduction_clause` already set, so
every other summary string is unchanged to the byte.

### WHAT IT NEWLY REFUSES, INCLUDING THE PART THAT LOOKS LIKE COLLATERAL

**A terse one-word answer — "alto", "M1" — no longer certifies.** That is the
honest verdict and not a regression, and the reason is the same sentence the
defect is: grounding `alto` establishes that the word is a value of a column. It
has never established that alto is the longest, the largest, or the answer. The
gate cannot distinguish a correct bare noun from an echoed one and never could —
before this change it certified both, which made the badge worth nothing on
either. A caller who wants a terse answer certified should have the harness
STATE the claim, which is exactly what `conclude`'s five adapters do.

**What it does NOT refuse, measured rather than argued:** six of the eleven
certifications in W6's graph are the shape *"the file has no X, so Y cannot be
determined"* — the strongest model's honest abstentions — and every one of them
still certifies. §5 shows that none of them moved.

---

## 5. THE DOUBLE-JUDGE DIFF OVER THE WHOLE GATE SUITE

BUILDER-S1's method, reproduced: the `b8c1877` module loaded from a detached
worktree with `importlib.spec_from_file_location` into the SAME process, and
every call to `AntiHallucinationEngine.check` the suite makes judged twice, on
the same text and the same ledger OBJECT — comparing `safe`, `certifiable`,
`vacuous`, `confidence`, `claims_checked`, `blocking_count`, `summary`, and per
claim `kind`, `text`, `verdict`, `reason`, `supporting_ref`, `blocks`,
`unresolved`, `provenance`.

**59 test files, 1,190 paired judgements.**

```
field                differing judgements
-------------------  --------------------
verdict                             0
reason                              0
supporting_ref                      0
unresolved                          0
blocks                              0
provenance                          0
safe                                0
confidence                          0
claims_checked                      0
blocking_count                      0

certifiable                        58
summary                            62
```

Against the 293 certifications the suite produces at baseline: **58 stop, 235
are untouched.** The 58 are enumerated below; the 235 include every conclusion
`conclude.py` builds, every reproduction comparison, and every honest refusal.

**Zero differences in everything that refuses.** An answer with 248 grounded
figures and 3 unsupported spans keeps all 248 and all 3, because no verdict, no
`blocks` and no `safe` moved anywhere in 1,190 judgements.

### THE 62, ENUMERATED

Every one is a text with a name in it and nothing said about that name.

| n | shape | example, verbatim from the run |
|---|---|---|
| 31 | a TOOL NAME, from the gate-vocabulary probes | ``I used `screen_leakage` to establish this.`` |
| 22 | a column or level named, nothing predicated | `The column 'freezer_bay' matters.` · `Among 'enterprise' accounts the effect is absent.` · `` Applications through `branch` default less often than `broker`. `` |
| 5 | a harness STATISTIC name | ``Reported as `spearman`.`` |
| 4 | **summary only** — the text ALREADY had a refusal | `` The `otif_drop` column is largest for R00. `` (`1 unsupported claim(s)`) |

The last four moved `summary` and not `certifiable`, because they were already
not certifiable: something blocked. The clause is additive there and changes
nothing about the refusal.

**The 31 tool-name probes are the group worth pausing on.** They exist to prove
the gate does not REFUSE its own vocabulary — that `screen_leakage` is not
reported as an invented column — and that is exactly what they still prove: the
verdict is still GROUNDED, with the reason *"names a harness tool or statistic,
not a data column"*, unchanged. What changed is that a sentence whose only
content is a tool's name no longer wears a verification badge, which is the same
judgement this whole round makes.

### THE SUITE

```
59 gate-touching test files, detached worktree at b8c1877 + this change:
    2 failed, 1,336 passed, 3 skipped   (423 s)
```

Both failures are `tests/test_integration_wiring.py`
(`..._is_a_test_mismatch`, `..._refuses_the_first_finish...`). **Attributed, not
assumed:** the PRISTINE `b8c1877` worktree, with none of my files present, gives
the identical pair — `2 failed, 20 passed`. They are the two traces
BUILD_HYGIENE §4, BUILD_PROVENANCE §5 and BUILD_CONCLUDE §6 all found
pre-existing, to the pre-registered-controls guard in `agent_loop.py`.

**The 23 further files that touch `certif` or a `gate` payload and are NOT in
the 59** were run as well, because a certification change with a blast radius
outside the gate suite is exactly the thing a gate suite cannot see:

```
23 files, same worktree:   2 failed, 529 passed, 1 xfailed  (60 s)
```

Both failures attributed at PRISTINE `b8c1877` — identical pair, none of my
files present: `test_source_nodes.py::test_a_redirect_is_refused_...` (an HTTP
error-message assertion against `TooManyRedirects`, environmental) and
`test_the_identification_verdict_reaches_the_reader.py` (an `xfail(strict)`
waiting on a promotion into `agent_loop.py`, per `BUILD_ROUTING.md`).

```
python -m app.run_health                                      ok
tests/test_a_name_in_the_data_is_not_an_answer.py             22 passed
git diff --stat backend/app/engines/partial_report.py         (empty)
```

W4's file is untouched: item 7 READS its `Item`s and re-derives none of them.

---

## 6. CERTIFICATION AGAINST CORRECTNESS, BEFORE AND AFTER

71 real answers, judged twice in one process by the two modules, with
correctness computed by `harness_eval._correct` — the eval's own function,
through the product's own definitions — fed the gate each judge produced.

```
model                               n    correct   certified OLD   certified NEW
meta-llama/llama-3.1-8b-instruct    20      5%          10%              0%
openai/gpt-oss-20b                  22     36%           0%              0%
openai/gpt-oss-120b                 24     71%          17%             17%
(model not recorded on the node)     5      0%           0%              0%
```

**Before, `certified` runs against `correct`:** the 8B model certifies 10% at
5% correct while the 20B certifies 0% at 36% correct. That is W6's inversion,
reproduced on a different corpus, at a different commit, from a rebuilt ledger.
**After, it is monotone with correctness: 0% · 0% · 17% against 5% · 36% ·
71%.**

As a correlation over the same 71 rows (a = certified and correct, b =
certified and wrong):

```
              a    b    c    d     phi      precision of the certified set
b8c1877       3    3   23   42   +0.084          0.50
the change    3    1   23   44   +0.195          0.75
```

**Two rows moved, and only two.** Both are the weak model; both restate the
question; both are wrong:

```
count-choir        "count the rows with 'alto' voice_part"
count-launderette  "We need to summarise the results to find the number of
                    cycles that ran the 'delicates' program."
```

**Every correct answer that certified before still certifies** — a = 3 in both
columns — and every honest refusal the strong model made still certifies. The
change removed two false certifications and zero true ones.

**What this measurement is not.** It is 71 run-graph rows, not W6's 72 sweep
attempts, and correctness here (5 / 36 / 71%) is not W6's published 4 / 29 /
58%: different denominators, and `_correct`'s refusal branch consults the gate,
so it is itself re-derived here. The ORDERING of the three models is identical
in both, which is what the inversion claim is about. 4 of 24 correctness cells
flipping between two identical runs is this project's measured noise floor, and
a 2-row certification move is well inside it AS A COUNT — which is why the
claim here is not "certification improved by N points" but the structural one:
**the two rows that moved are the two that bought the badge with a noun, and
they are identifiable by name.**

---

## 7. "ENOUGH TO ANSWER" IS NOT "ENOUGH TO STOP LOOKING", AND ONLY ONE IS BUILT

### WHAT `answerable` IS COMPUTED FROM

`conclude.sufficiency(conclusions, ledger, open_items=())`, and there is exactly
one predicate in it:

> a conclusion is STATABLE when `Conclusion.survives(ledger)` comes back
> **certifiable** — the same `AntiHallucinationEngine.check` the model's own
> answer faces, through the same `survives` W3 wrote. `answerable` is
> `bool(statable)`.

Not "the statement is non-empty", not "the ledger carries its figures", not a
count of evidence items. A sufficiency gate with a LOOSER test than the
certifier would declare an answer available that the certifier then refuses;
that is `carried()`'s rule — *the judge's own predicate over the judge's own
pool* — one layer out.

This is also why the two halves of this round are one job. Before §4,
`answerable` would have been TRUE for a run whose only conclusion restated the
question, because that statement certified. A sufficiency gate layered on an
invertible certification signal inherits the inversion.

### WHAT `unresolved` IS COMPUTED FROM, AND WHAT IT IS NOT

Four sources, each quoting the producer that recorded it, and `settled` is the
last and weakest of them:

| source | quoted |
|---|---|
| `partial_report.Item`, passed in | verbatim — W4's five records of things that HAPPENED |
| `conclude.from_<kind>: caveats` | the producing engine's own caveat |
| `Conclusion.survives` refused / empty statement | the gate's own summary for that sentence |
| `conclude._UNSETTLED` | the verdict WORD, labelled in `source` as the verdict word |

**`unresolved` is NOT `not settled` and `answerable` is NOT `not unresolved`.**
Both mistakes are on the board already, made from the other side
(BUILD_CONCLUDE §8.4, BUILD_HANDOFF §4), and two tests hold each line: a
certifiable statement beside a caveat is answerable AND unresolved, and an
unsettled verdict with a certifiable statement is still answerable.

**An empty `unresolved` is impossible when nothing was adjudicated.** A run with
no conclusions gets one note saying so, because an empty list would read as
"everything is resolved", which is the opposite of the truth.

### THE HALF I DID NOT BUILD, AND WHY

The ask ends *"If yes, prefer finishing over more exploration."* I built the
gate and I publish it in the direction that cannot be wrong:

> **`answerable` is a NECESSARY condition on finishing and never a sufficient
> one. A caller may use it to REFUSE a finish. A caller may not use it to
> COMMAND one.**

The hazard is measured, not imagined:

* **`BUILD_EVAL` Finding 2.** The weak model took 36 steps against a requested
  budget of 8, because `step_budget` counts ledger items as progress: a run can
  accumulate evidence indefinitely while getting no nearer an answer. So
  "enough has happened" is not "enough to stop".
* **`BUILD_EVAL`'s shape table.** The strong model's single correct step was an
  honest REFUSAL. A rule that prefers finishing whenever something is statable
  would have talked it out of the one answer it got right.

And the thing that actually blocks the other half is not a threshold: **nothing
in this system can decide whether a statable claim is the claim the OBJECTIVE
asked for.** Pairing a claim to a question by shared words is the heuristic
BUILD_PROVENANCE §4c refused for figures — same-sentence, nearest-value,
shared-word — and it is no better here. Without that pairing, "we have enough"
can only ever mean "there is something we could say", and a gate that said
"stop" on that basis would stop runs that have said something true about the
wrong thing. So it says "do not stop" when there is nothing, and stays silent
otherwise.

---

## 8. WHAT SUFFICIENCY CANNOT DECIDE

Six, and the first two are the ones a reader could be misled by.

**1. Whether a statable claim ANSWERS THE QUESTION.** The whole gap in §7.
`answerable` means a claim exists that the certifier will accept. It does not
mean it is about what was asked. This is Finding 1's own lesson from the other
side: the echo was *about* the question and said nothing; a statable claim can
*say something* and not be about the question. Neither direction is decidable
here.

**2. Whether more evidence would change the answer.** Nothing records what was
NOT looked at. `BUILD_EVAL`'s "the robustness pass has never been shown to
change a conclusion" is the same hole one layer down. A gate that read
`answerable` as "stop" would be asserting a negative about unexplored evidence.

**3. `settled` is still a property of the verdict WORD.** Quoted, labelled, and
last. A SUPPORTED adjudication on 12 rows settles exactly as one on 12,000 does;
power lives in `adjudicate`'s own power clause and in `caveats`, and neither
reaches `settled`.

**4. `caveats` are QUOTED, so their quality is the producing engine's.** Nothing
here checks that a caveat is true, or that an engine emitted the ones it should
have. An engine that reports no failure conditions produces a conclusion with no
caveats, and that is not the same as there being none.

**5. Certification is still not correctness.** §6 moves the precision of the
certified set from 0.50 to 0.75 on 71 rows; it does not reach 1.0 and cannot.
The gate checks that claims trace to recorded evidence, and a claim can trace
perfectly and still be the wrong claim, or rest on a mistaken transform. `phi`
at +0.195 is an association, not a guarantee, and nobody should read
`certified` as `correct`.

**6. `confidence` still reads 1.0 on a text that certifies nothing.**
`GateResult.confidence` is "how much of what was JUDGED reached recorded
evidence", which is honestly 1.0 for a sentence whose single entity is
grounded — and it now sits beside `certifiable: false`. I left it alone
deliberately: it answers a different question from the badge, and redefining it
in the same round as the badge would have moved a number 1,190 paired
judgements say is currently stable. `certifiable` and `summary` are the fields
a reader should branch on, and `GateResult`'s own docstring already says so.

---

## 9. THE WIRING, WRITTEN OUT VERBATIM FOR BUILDER-W8

`agent_loop.py` is W8's and I did not open it to write. Two lines at the finish
seam, and **the direction matters more than the code**:

```python
from app.engines.conclude import sufficiency

# At the finish seam, with the conclusions this run's engines produced and the
# partial report already built (W4's `partial_report.build(...)`):
suf = sufficiency(conclusions, self.ledger, open_items=report.open)
if not suf.answerable:
    # REFUSE the finish and hand the model `suf.unresolved` -- each line names
    # the producer that recorded it, so this is not advice, it is a list of
    # things on the record.
    ...
```

**`answerable` is a VETO, not a trigger.** `if not suf.answerable: refuse` is
the supported use. `if suf.answerable: finish` is NOT, and §7 gives the two
measurements that say why. If W8 wants a finish-early signal, it needs
something this gate does not have — a way to tell that a statable claim is the
claim the objective asked for — and that does not exist in this system today.

`suf.statable` carries the claims themselves, each with the code address that
produced it, which is what a "here is what we can say" surface renders.
`open_items` accepts `partial_report.Item` directly; no conversion is needed.

**Note the ORDER of the two guards.** Nothing here replaces the existing
finish gate. `run_health.assess` still owns `answer_certified` and now benefits
from §4 for free; this is a second, earlier question — *is there anything to
certify yet* — and it is asked of the harness's own conclusions rather than of
the model's prose.

---

## 10. THE MUTANTS — ALL TEN KILLED, EVERY ONE IN BOTH DOMAINS

Applied in a detached worktree, byte-exact read/write, each restore verified
with `filecmp.cmp(shallow=False) -> True`. No `git stash` / `checkout --` /
`restore` at any point.

| # | mutant | result | failures | killed in |
|---|---|---|---|---|
| 1 | `certifiable` ignores the claim KIND | **killed** | 4 | both |
| 2 | the conjunct inverted — only a bare ENTITY certifies | **killed** | 12 | both |
| 3 | `mentions_only` never fires, so the summary never says why | **killed** | 4 | both |
| 4 | `answerable` is the absence of `unresolved` | **killed** | 4 | both |
| 5 | statable needs only a non-empty statement, not certification | **killed** | 2 | both |
| 6 | the caller's open items are dropped | **killed** | 2 | both |
| 7 | a run that adjudicated nothing reports nothing open | **killed** | 2 | both |
| 8 | the unsettled verdict word is not reported | **killed** | 2 | both |
| 9 | caveats are not reported | **killed** | 2 | both |
| 10 | a conclusion with no sayable sentence is silent | **killed** | 2 | both |

**Mutant 2 is the one the table exists for.** Inverting the conjunct — certify
only on a bare name — kills twelve assertions rather than four, and every extra
one is a CORRECT answer or an honest refusal losing its badge. That is the
measurement that the change is a filter on nonsense and not a tightening that
happens to catch it.

## THE GATES

**Gate 1 — the vocabulary scan.**
`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed** with
both files in the tree.

**Gate 2 — two domains sharing no vocabulary.** A **cheese cave**
(`wheel_id · rind_wash · affinage_shelf · brine_hours · tomme · morbier ·
raclette · curd_ph`) and a **violin luthier's bench** (`instrument_id ·
varnish_batch · rib_thickness · bow_hours · copal · garnet · ochre ·
scroll_pattern`). Checked mechanically: **all sixteen nouns have 0 occurrences
anywhere in `app/` or `tests/` outside my own test file.** Neither shares a word
with the other, nor with launderette/choir, water-pressure/photometry,
bicycle/vineyard, cold-chain/library, orchard/kiln, grain-elevator/dental,
apiary/transit, bakery/seismic, or any other pair on the board. *(An apiary was
the first draft and was discarded: `grep` found it already in use as another
builder's domain, which is what the mechanical check is for.)*

The two carry DIFFERENT shapes — a three-level categorical against a
three-level one with different cardinalities, an integer measure against a
float, and a missing name that reads like a chemistry term in one and like a
carving term in the other — so a rule keying on any particular value fails one
of them.

**Gate 3 — the three questions.** §1, written before the code.

**Frequency before capability.** §2, on two corpora, with both denominators
named.

## THE RELATED HOLE: THE HASH EXTRACTOR. DECLINED, AND HERE IS THE NUMBER.

BUILDER-S1's order stands and I am not the round that breaks it: a hash
extractor (`ENTITY` shape, not `NUMERIC`) must land WITH an `EvidenceKind` for
registry-attested content, never before it, because alone it turns a silent
0-claim into an active BLOCKING refusal on exactly the answers an attestation
exists to support.

Frequency has not moved and I measured it rather than quoting it:

```
answers in W6's run graph containing a 40-64 character hex string ..... 1 of 77
and that one is a fetched-source metadata dump inside a harness partial
report, not an attestation sentence.
attestation prose carrying a hash ..................................... 0 of 77
`artifact` / `restore` tool calls in the run graph .................... 0 of 303
```

**One thing HAS changed and it is worth recording for whoever does take it.**
The attestation case and Finding 1 are the same failure — *a pass that means
nothing* — approached from opposite ends, and §4 closes only the end where
something grounded. A hash sentence produces ZERO claims, so `vacuous` is True,
`certifiable` is already False, and `mentions_only` does not fire: the
attestation path is untouched by this round, exactly as W3 left it, with its
silence asserted rather than mistaken for a pass.

## FILES

```
app/engines/antihallucination.py    +65 / -3    one conjunct, one property, one summary clause
app/engines/conclude.py            +139 / -0    Note, Sufficiency, sufficiency() -- appended
tests/test_a_name_in_the_data_is_not_an_answer.py   new, 22 tests, 11 in each of two domains
ledgers/BUILD_SUFFICIENCY.md        new
```

`app/engines/partial_report.py` was READ and is UNCHANGED — zero-line diff.
`agent_loop.py`, `capabilities.py`, `recovery.py`, `app/llm/*`, `app/api/*`,
`frontend/*` and `scripts/*` were READ and never written; all of those show
modified in `git status` and none of it is mine.

**A note on HEAD.** Every measurement here names `b8c1877`. HEAD moved to
`453fb7c` mid-round; `git diff b8c1877 453fb7c` touches only
`app/api/README.md`, `app/api/router.py` and `app/config.py`, and
`antihallucination.py`, `conclude.py`, `partial_report.py` and `run_health.py`
are byte-identical across it. So the baseline is valid at both, and it is stated
rather than assumed.

**Alphabetical-order note, because BUILD_HYGIENE predicts it.** My test file
sorts after `test_a_grounded_claim_...` and before `test_a_partial_report_...`,
so it is not the first caller of `_harness_vocabulary()`
(`lru_cache(maxsize=1)`); the 59-file run above is the check that the autouse
reset still holds, and it does.
