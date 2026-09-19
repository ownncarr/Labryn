# BUILD_PROVENANCE.md — BUILDER-S1: which of three things a grounded figure is

**Input: the user's priority 5 — the gate should tell *"the paper reported X"*,
*"Labrynn reproduced X"* and *"Labrynn failed to reproduce X"* apart. Code
under test: `4c500fe`, plus the working tree where a measurement says so. My
diff is `backend/app/engines/antihallucination.py` and one new test file.
Nothing else was written; `run_graph.py` and `agent_loop.py` are BUILDER-S2's
and were read, never edited. No `git stash` / `checkout --` / `restore` at any
point; the baseline is a `git worktree add --detach`, removed after.**

---

## 0. WHAT IS ACTUALLY INDISTINGUISHABLE — MEASURED BEFORE ANYTHING WAS WRITTEN

MASTER handed me a correction to the field report's premise and a candidate for
the real one. **Both are confirmed, and the candidate is exactly right.**

The field report said the gate *"has no notion of a REPORTED figure as distinct
from a MEASURED one."* Reproduced at `4c500fe` on a two-item ledger written from
scratch — the paper as `EXTERNAL_SOURCE` (which is what `read_document` mints),
the recomputation as the run's own observation:

```
answer: "The paper reports a control mean of 1.02 ... Recomputing from the data
         gives a control mean of 0.9016666667 ... a difference of 4.77."

  numeric  1.02           grounded    blocks=False  ref=step-0:read_document   kind=external_source
  numeric  6.04           grounded    blocks=False  ref=step-0:read_document   kind=external_source
  numeric  5.02           grounded    blocks=False  ref=step-0:read_document   kind=external_source
  numeric  0.9016666667   grounded    blocks=False  ref=step-4:transform_data  kind=dataset_profile
  numeric  5.6716666667   grounded    blocks=False  ref=step-4:transform_data  kind=dataset_profile
  numeric  4.77           ungrounded  blocks=True   ref=None
```

**The gate DOES have the notion and it is already correct.** `EvidenceKind`
separates a document from a computation, `GROUNDING_KINDS` admits both, and
`ref_of` binds each figure to the right one. The paper's figures cite the
paper; the run's figures cite the run.

**What is indistinguishable is the VERDICT, not the evidence.** Here is the
whole payload a consumer receives for the paper's `1.02`:

```json
{"kind":"numeric","text":"1.02","span":[36,40],"verdict":"grounded",
 "reason":"matches a recorded observation","supporting_ref":"step-0:read_document",
 "blocks":false,"unresolved":false}
```

and the payload for the run's own `0.9016666667` is the same object with a
different `text` and `supporting_ref`. Same verdict, same reason, same shape.
`summary()` then says *"All N checkable claim(s) traced to recorded evidence"*
over both, and `confidence` counts them alike. **The kind is known inside the
ledger and dies at the verdict boundary.** MASTER's candidate is confirmed:
this is a DISCLOSURE problem, not a missing evidence kind, and it is much
smaller than the brief implies.

**The third case is genuinely absent, as MASTER believed.** Nothing anywhere
says that `1.02` is a figure this run read and did not reproduce.

### The `4.77` refusal: the field report's arithmetic is right, its diagnosis is not

`4.77` blocks with *"is not a difference, ratio or percentage of two of them"*,
and the answer spells out `5.6716666667 - 0.9016666667`. Measured:

```
ledger.measured_numbers()                                -> [2.0]
_measured_scalars(the document)                          -> []
_measured_scalars(the transform observation)             -> [2.0]      (its rowCount)
_is_derived_number("4.77", ledger.measured_numbers())    -> None
_is_derived_number("4.77", [5.6716666667, 0.9016666667]) -> "5.67167 - 0.901667"
```

**The detector is not broken; its operand pool does not contain the operands.**
`measured_numbers()` is `_measured_scalars` over the items, which admits a
`STATISTICAL_TEST`'s and a `MODEL_METRIC`'s reported scalars and, from a
`DATASET_PROFILE`, only `rowCount` — *"its sample values are the data, and the
data is not a finding."* The two arm means arrived as `transform_data` output,
which `_GROUNDING_TOOLS` labels `DATASET_PROFILE`. They are GROUNDED — both are
cited — and they are not legal derivation operands.

That is a deliberate, measured policy: widening the pool to the whole grounding
text is what produced a **65-96% false-certification rate on randomly
fabricated figures**, which is written down in `measured_numbers`' own
docstring. So this is not a provenance defect, I have not fixed it here, and §6
states what a fix would have to establish first.

### Frequency, measured, before any capability — and the population is NOT zero

`.labrynn/labrynn.db`, read-only: **255 runs, 2,813 steps.**

```
read_document / fetch_source / open_page / fetch_api      0 steps     0 runs
read_file                                               170 steps    61 runs
   ...of which the path ends .md                        134 steps    54 runs   <- 21% OF ALL RUNS
groundingKind recorded as external_source                 0 steps
artifact / restore                                        0 steps     0 runs
```

**A fifth of every run this product has ever done read a prose document**, and
every one of them read it with the ungrounded tool — MASTER's routing failure,
in the corpus, 54 times. Today that produces zero external-source verdicts,
which is why the field report saw 12 blocking refusals instead of 12
indistinguishable grounded ones. **On the day routing is fixed, 54 runs' worth
of quoted figures become GROUNDED and unlabelled.** The disclosure is what
stops that being a silent regression from "refused" to "certified as ours".

---

## 1. GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

**1. Delete both benchmarks from the world. Would a real user have filed this
bug?**

Yes, and the sentence contains no benchmark noun:

> *"The report says the pump's rated flow is 43.5 L/min and that our bench
> measured 41.2 L/min. Both numbers carry the same green 'traced to recorded
> evidence' tick. I cannot tell from the report which figure is the supplier's
> claim and which one we measured — and that is the only thing this report
> exists to tell me."*

The workflow is any comparison of somebody else's stated figure against your
own measurement: a vendor spec against a bench test, an invoice against a
ledger, a published result against a replication. **A gate that certifies both
sides identically has certified the supplier's marketing at the same confidence
as the reading off the instrument.** That is worse than not certifying either,
because the tick is what a reader stops at.

**2. What does this still REFUSE?**

**Nothing changes about refusal, and that is the strongest available answer to
this question.** No verdict, no `blocks`, no `unresolved`, no `certifiable` and
no `confidence` moves; the change adds a field to the payload and one sentence
to `summary()` when — and only when — the run actually read a source. Measured
in §5: **0 differences in every refusal-deciding field, over every verdict the
gate suite produces.** The 248-grounded-figures answer loses nothing, because
this round can take nothing.

What it refuses to CLAIM is the part worth writing down. A `reproduced` label
says a source and a measurement in this run **both carry the same figure**. It
does not say they are the same quantity — nothing in the harness pairs
quantities, and §7 is honest about it. The label is worded as what was checked.

And everything the gate refused before, it still refuses: an `EXTERNAL_SOURCE`
carrying nothing still grounds nothing, `read_file` is still not a grounding
tool, and a figure no pool carries still blocks.

**3. Would this exist if the model were better?**

Yes, and more so. Whether the observation a figure came out of is a document
somebody else authored or a computation this run ran is not a fact the model
has access to — only the harness holds both the figure and the ledger, and a
model asked to self-label would be the circularity this file exists to prevent.
A better model also quotes MORE source figures, because comparing against the
source is what careful reproduction looks like, so the count of claims whose
true status is *"the source says so and we did not check it"* grows with model
quality rather than shrinking.

---

## 2. THE ACTION: `patch engine`. A LABEL, NOT A VERDICT.

`REPORTED_KINDS = frozenset({EvidenceKind.EXTERNAL_SOURCE})` — one set, and it
is the line `agent_loop._LOCAL_GROUNDING` already draws over TOOLS (*"measures
something already here"* against *"goes and fetches it"*), pulled up to the
evidence, where a verdict can read it. Then three things, one file:

```
Provenance                enum: REPORTED | REPRODUCED | MEASURED
ClaimVerdict.provenance   Optional, None unless GROUNDED, carried in to_dict()
GateResult.reported       the run-level count, and one sentence in summary()
```

**The shape is forced by the property BUILDER-R1 was told not to break.**
`ref_of` filters with the judge's own predicate while `rank` only orders what
was accepted, so a citation cannot disagree with the verdict it hangs off. A
provenance label computed by a second, looser search would reintroduce that
exact defect one layer out — a figure labelled `reproduced` on evidence the
judge never accepted. So the label is asked the same way:

* the two pools are `numbers_from(REPORTED_KINDS)` and
  `numbers_from(GROUNDING_KINDS - REPORTED_KINDS)`, which **partition**
  `numbers()` — the same `_numbers_in` over a subset of the same items, and a
  `"\n"` join can neither create nor destroy a number. Neither pool can admit
  a figure the judge did not see, nor hide one it did;
* they are tested with `_is_grounded_number`, **the judge's own predicate**,
  not a second implementation of it;
* the verdict is already GROUNDED before provenance is asked. The label
  grounds nothing, refuses nothing, and returns None where it would be
  guessing.

**Stamped in ONE place — `check()`, after every judge has run.** Nine judges
construct verdicts and a tenth will; a field each of them sets is a field that
disagrees with itself by the third one, which is the defect shape this file
already names in `_is_interventional` and `_number_candidates`. `check()` is
the only place that holds both the ledger and every verdict.

### Why a figure gets two pools and a column name gets one

A figure is a VALUE, so *"does a source carry it"* and *"does a measurement
carry it"* are both askable, and the answer to **both** is what `REPRODUCED`
means. **One `supporting_ref` names one observation and can never say that two
kinds of evidence agree** — which is why the third state was unreachable before
and why no amount of better citation would have reached it.

A column name or a superlative has no second reading to compare, so there the
cited observation is the whole answer and the label is read off its kind. A
figure the two pools cannot place — a derivation, or a magnitude whose sentence
carries the sign in words — falls through to that same rule rather than being
relabelled by a predicate that did not judge it.

### The run that read nothing pays nothing

`reports_anything()` is asked first. With no external item the reported pool is
empty and the measured pool is `numbers()` itself — **the cached list the judge
already used, not a recomputation, and equal to it because the two pools
partition the groundable items.** That is every run in the stored corpus.

---

## 3. THE THREE-WAY, DEMONSTRATED

The §0 reproduction rerun on the working tree — same ledger, same answer, same
verdicts, one new field:

```
  1.02            grounded    ref=step-0:read_document    provenance = REPORTED
  6.04            grounded    ref=step-0:read_document    provenance = REPORTED
  5.02            grounded    ref=step-0:read_document    provenance = REPORTED
  0.9016666667    grounded    ref=step-4:transform_data   provenance = MEASURED
  5.6716666667    grounded    ref=step-4:transform_data   provenance = MEASURED
  4.77            ungrounded  ref=None                    provenance = None
```

and all three states in ONE answer, from the water domain of the Gate 2 pair,
where the contractor's report and the run's own telemetry both hold `0.37`:

```
answer: "The report states 4.81 and 0.37. Our telemetry gives 4.2049 and 0.37."

  4.81     grounded  ref=step-0:read_document    provenance = REPORTED
  0.37     grounded  ref=step-0:read_document    provenance = REPRODUCED
  4.2049   grounded  ref=step-3:transform_data   provenance = MEASURED
```

**`summary()` is where the run-level failure is stated**, because that is the
sentence a reader stops at:

```
before:  All 4 checkable claim(s) traced to recorded evidence.
after:   All 4 checkable claim(s) traced to recorded evidence. 1 claim(s) come from
         a source this run read and no measurement in this run reproduces them.
```

It is a **failure report, not a banner**. Measured, same ledger:

```
"Our telemetry gives 4.2049."   ->  All 1 checkable claim(s) traced to recorded evidence.
"Both agree on 0.37."           ->  All 1 checkable claim(s) traced to recorded evidence.
```

Nothing quoted, or everything quoted reproduced: no clause. Every existing
summary string is unchanged to the byte (§5).

---

## 4. WHAT I DECLINED, AND THE NUMBERS THAT DECIDED IT

### 4a. The registry-attestation `EvidenceKind` — BUILD_REACH Part VII item 2

The hand-off: mint an `EvidenceKind` for content the registry attests, after
which `artifact` joins `_GROUNDING_TOOLS` and the restore half of
`capabilities.UNPROMOTABLE_TOOLS["artifact"]` can be promoted.

**Declined on two measurements, and the second is the one that settles it.**

**Frequency.** `artifact` / `restore`: **0 steps in 255 runs.** The run graph
holds 160 nodes over 8 projects and **3 file paths with more than one
version** — the entire latent population a restore could serve. Against the 54
runs that read a document, it is not close. The tool was built hours ago so
zero is expected rather than damning; it is still zero, and this project's rule
is frequency before capability.

**And it would not do the job it was filed for.** The field objective's second
half is *"tell me its content hash"*, and the hand-off's complaint is that the
gate has nothing to check that against. Measured at the working tree:

```
"The restored file has SHA256 c8935c5975e839510fbee9a80e9ecfca9d31c901b0cc1fda94baa010521de5fb
 and came from step 0."                                    ->  claims_checked 0
"The restored version is 67 bytes and came from step 0."   ->  claims_checked 1  ('67', ungrounded)
```

**A content hash is not a claim this gate extracts.** Minting the evidence kind
would make the byte count and the version count groundable and would leave the
hash exactly as unchecked as it is today, because nothing turns a 64-character
hex string into a `Claim`. The blocker named in `UNPROMOTABLE_TOOLS` is real
for the PIPELINE argument and it is **not** the blocker for the field objective
it was filed under. Minting a kind here would have looked like closing the gap
and closed none of it.

**What would change this, in order, so the next round does not re-derive it:**
first an extractor that recognises a content hash as an identifier claim — the
`ENTITY` shape, not the `NUMERIC` one — and only then an evidence kind for what
the registry attests. The second without the first buys nothing that was asked
for.

### 4b. The `4.77` difference detector

Root-caused in §0: the operands are GROUNDED and are not legal derivation
OPERANDS, because `measured_numbers()` admits a `DATASET_PROFILE`'s `rowCount`
and not its content, and `transform_data` output is labelled `DATASET_PROFILE`.

**Not fixed, and not because it is someone else's file — it is mine.** Widening
that pool is the change whose cost is written into `measured_numbers`' own
docstring: **65-96% of randomly fabricated figures certified as "derived from
recorded observations"**. A real fix has to separate a `DATASET_PROFILE` that
is a FINDING the harness computed (a group-by mean) from one that is THE DATA
(a sample value), and `_GROUNDING_TOOLS` does not carry that distinction —
every `transform_data` result is one kind whether it aggregated or filtered.
That changes verdicts, so it is a routed decision with its own evidence round,
not something to slip in under a disclosure change.

### 4c. Pairing a reported figure to the measurement that contradicts it

The strongest reading of *"Labrynn failed to reproduce X"* is *"the paper says
1.02, we got 0.9017, and those are the same quantity."* **Refused, and it is
the main thing this round cannot do.** Nothing in the harness pairs a figure to
a quantity, and the cheap ways of guessing — same sentence, nearest value,
shared column word — would put a fabricated mismatch in front of a reader who
trusts this gate precisely because it does not guess. §7 states the limit
instead of papering over it.

---

## 5. THE MEASUREMENTS

### 5a. 1,699 verdicts judged TWICE, in one process, against `4c500fe`

Not two suite runs — six files in `app/` are being edited by other builders as
I write. **The `4c500fe` module is loaded out of a detached worktree into this
same process under a second name, and every judgement the gate suite makes is
made twice: once by the new module and once by the old one, on the same text
and a ledger ported item by item.** 49 gate-touching test files, working tree.

```
gate calls                                                651
verdicts judged by both                                 1,699
differing in VERDICT                                        0
differing in REASON                                         0
differing in SUPPORTING_REF                                 0
differing in UNRESOLVED                                     0
differing in KIND / TEXT / SPAN / BLOCKS                    0
differing in SAFE / CERTIFIABLE / VACUOUS                   0
differing in CONFIDENCE / CLAIMS_CHECKED / BLOCKING_COUNT   0
differing in SUMMARY                                       14
baseline construction errors                                0
ledger subclasses the port cannot reproduce                 8
```

**THE REFUSAL DISTRIBUTION DID NOT MOVE, AND THIS IS THE STRONGEST FORM OF
THAT CLAIM AVAILABLE: no refusal moved.** Not "the totals match" — every
single verdict, reason and citation is byte-identical to the one `4c500fe`
produces for the same input. The 248-grounded-figures answer is untouched
because nothing in this round can touch a verdict.

**The 14 summary differences are the whole behavioural delta, and all 14 are
the appended clause.** In every one the baseline string is a strict PREFIX of
the new one:

```
base: "All 4 checkable claim(s) traced to recorded evidence."
new : "All 4 checkable claim(s) traced to recorded evidence. 1 claim(s) come from a
       source this run read and no measurement in this run reproduces them."
```

and all 14 come from this round's own test file, because it is the only file
in the repository whose ledgers hold an `EXTERNAL_SOURCE` item. **Every other
summary in the suite is unchanged to the byte** — which is the same fact §0's
corpus measurement predicts: 255 runs, zero external-source steps.

The 8 skipped calls are `EvidenceLedger` SUBCLASSES (BUILDER-R1's widened-pool
fixture); the port rebuilds a plain ledger, so the comparison is one the
harness cannot make rather than one it failed. Counted, not dropped.

### 5b. The label distribution over those 1,699 verdicts

```
measured    914      <- grounded, this run computed it
None        763      <- not grounded, or grounded with nothing cited
reported     14      ] this round's own test file: the only ledgers in the
reproduced    8      ] repository that hold a document
```

**Nothing in the pre-existing corpus is labelled `reported` or `reproduced`,
and that is the correct answer, not a gap** — no existing test ledger holds an
`EXTERNAL_SOURCE` item, because no route mints one until a document is read
with `read_document` (§7 item 5).

### 5c. What the stored corpus says this will label

`.labrynn/labrynn.db`, read-only, from §0: **54 of 255 runs read a `.md`
document**, all through `read_file`. Today those figures BLOCK. The moment
routing sends them to `read_document` they become GROUNDED, and without this
round they would be grounded and indistinguishable from the run's own
measurements. **The blast radius is bounded exactly: verdicts changed, 0;
runs whose disclosure changes the day routing is fixed, 54.**

---

## 6. THE GATES

**Gate 1 — the vocabulary scan.**
`tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7 passed** on the
working tree with this file in place. No dataset, column or task noun enters
`app/`; both test domains are invented in the test file and neither noun set
appears anywhere else in `app/` or `tests/` (checked, 10 tokens, 0 hits).

**Gate 2 — two domains sharing no vocabulary.** A municipal water-pressure
survey (`hydrant · mains_pressure_bar · district · leak_rate_lps ·
pipe_age_years · northgate`) and a variable-star photometry run
(`field_tile · magnitude_v · period_days · extinction_coeff · pulsation`). No
noun appears in both, and neither shares one with BUILDER-R1's
bicycle-workshop/vineyard pair, BUILDER-2's cold-chain/library pair, or the
paper-reproduction run the field report measured. **15 assertions, each run in
both domains, 30 tests, all pass in both — and every mutant below is killed in
BOTH, never one. Every failure count is even, which is the mechanical form of
that claim.**

The domains are not two skins on one fixture. Each carries the shape with its
own numbers: a figure the document alone states, a figure both the document
and the run's own telemetry carry (`0.37` / `1.084`), and a figure only the run
measured — so a rule that keyed on any particular value fails one of them.

**Gate 3 — the three questions.** §1, written before the code.

**Frequency before capability.** §0: 54 of 255 runs — 21% — read a prose
document. The declines in §4 are 0 of 255 and 0 of 255.

### The mutants, each applied to the working tree and reverted after

The file was restored from a byte copy taken by the mutant runner and verified
`cmp`-identical afterwards. No `git stash` / `checkout --` / `restore`.

| # | mutant | result |
|---|---|---|
| 1 | no evidence kind is "reported" — the distinction is deleted | **killed, 16 tests** |
| 2 | label read off the cited item only; the two-pool test dropped | **killed, 6** |
| 3 | reported/measured inverted on the non-numeric fallback | **killed, 2** |
| 4 | the GROUNDED guard dropped — a refusal can carry a label | **killed, 2** |
| 5 | the pools no longer partition (measured pool = every number) | **killed, 10** |
| 6 | the run-level failure clause is dropped from `summary()` | **killed, 2** |
| 7 | the clause becomes a banner, emitted when nothing failed | **killed, 4** |
| 8 | a reported figure starts BLOCKING — disclosure becomes refusal | **killed, 2** |

**Mutants 2 and 5 are the ones worth having.** Mutant 2 is the fix a reasonable
person writes first — "read the label off the observation you cited" — and it
cannot produce `REPRODUCED` at all, because one address cannot say that two
kinds of evidence agree. Mutant 5 is the subtle one: let the measured pool be
every number rather than the complement, and every quoted figure is also
"measured", so `REPORTED` never fires and a reproduction that reproduced
nothing reports success. **Mutants 3 and 4 survived the first pass** — the
non-numeric fallback and the refusal guard were untested — and the two tests
that kill them were written because of that, which is what the mutant table
is for.

### Regression

* 49 gate-touching files, working tree: **2 failed, 1,067 passed** (plain),
  and **2 failed, 1,067 passed** again with the double-judge plugin attached. Both
  failures are `tests/test_integration_wiring.py`
  (`..._is_a_test_mismatch`, `..._refuses_the_first_finish...`) — the same two
  BUILDER-R1 confirmed pre-existing at a clean worktree this morning, and they
  **fail identically with this file swapped back to `4c500fe`** (measured:
  4 failed / 1,035 passed at baseline, of which those two plus
  `test_engine_discovery` and the frontend contract test, which fails at
  baseline BECAUSE the TS type had already been updated).
* **Attribution, done properly rather than asserted:** the full suite was run
  with `antihallucination.py` swapped to the `4c500fe` byte copy and back
  (`cmp`-verified). Failures move between runs — `test_behaviour_evals`,
  `test_engine_discovery`, `test_an_option_letter...` and
  `test_the_answer_sees_what_the_gate_checks` each failed in exactly one of
  the three full runs and passed in isolation — because two other builders are
  editing `agent_loop.py` and `run_graph.py` while the suite reads them. **The
  only failure this round caused is the frontend contract, and it was caused
  deliberately** (below).
* `python -m app.run_health`: **ok**.

### THE ONE FILE I TOUCHED OUTSIDE MY SCOPE, DECLARED

`frontend/types/labryn.ts`, **five lines, one field**:
`provenance: string | null` on `GateClaimVerdict`.

`test_frontend_gate_contract.py::test_ts_types_mirror_gate_to_dict` asserts
`set(payload["verdicts"][0]) == _interface_fields(src, "GateClaimVerdict")` —
a key added to the payload with no declared type is a RED TEST by design, and
the design is right: the UI parses the wire. The alternatives were to ship a
failing contract test, or to keep the label off `to_dict()` — and a disclosure
that does not reach the payload is the §0 defect one layer further out, since
the two surfaces that render a verdict hold the payload and not the ledger.
**Nobody holds that file** (BUILDER-S2 has `agent_loop.py` and `run_graph.py`),
it is a type declaration with no behaviour, and it is flagged here rather than
slipped in. **Nothing renders the field yet** — that is a frontend round.

Eight things. The first three are the ones a reader could be misled by.

**1. It does not pair a figure to a QUANTITY.** "Failed to reproduce" is
expressed as *"a source states this and no measurement in this run carries
it"*, never as *"your 1.02 should have been 0.9017"*. The reader supplies the
pairing. Consequently a quoted figure the run **never tried** to reproduce —
a sample size, a publication year, a threshold from the methods section — is
labelled `REPORTED` exactly like one it tried and missed. The label is honest
about what it checked and cannot tell "did not try" from "tried and differed".

**2. `REPRODUCED` is figure-level, not quantity-level.** A source's 120
subjects and a run's 120 rows label as reproduced. That is a coincidence in
the same sense every numeric verdict in this file can be: the gate checks
values, and a value is all it has. Same epistemic footing as `supporting_ref`,
stated so nobody reads more into it.

**3. A reproduced figure still cites ONE observation.** Measured: `0.37` is
labelled REPRODUCED and cites `step-0:read_document`, because `ref_of` returns
one address and both items carry the figure equally. The LABEL says two kinds
of evidence agree; the REF names one of them. Widening `supporting_ref` to a
list is BUILD_RESOLVER §9.5's open item and this round adds a second consumer
for it.

**4. A REFUSED claim carries no provenance, deliberately.** Same rule as a
refusal carrying no citation (BUILD_RESOLVER §9.7): a label on a blocked claim
reads as evidence for the thing being refused. The cost is that *"the source
is supposed to state X and X is not in the source"* is not expressible — it
comes back as a plain UNGROUNDED.

**5. IT IS DARK UNTIL ROUTING IS FIXED, AND THAT IS NOT MY FILE.** 54 of 255
runs read a `.md` document through `read_file`, which is not a grounding tool,
so their sources are in the ledger as nothing at all and every quoted figure
BLOCKS. Until documents are read with `read_document`, this round labels
nothing in production. **That is the whole of the field report's 12 blocking
verdicts and it is a routing fix, not a gate fix** — MASTER measured it and it
lives in the tool the planner picks.

**6. `EXTERNAL_SOURCE` collapses three things.** A fetched CSV, a rendered web
page and a prose document are one kind, so `REPORTED` cannot say whether the
source is a peer-reviewed paper or a page somebody put on the internet. The
trust that distinguishes them travels with the observation, as
`GROUNDING_KINDS`' own comment says, and this label does not surface it.

**7. The denominator is the ANSWER, not the source.** `reported` counts claims
in this text, so an answer quoting one of a paper's ten figures reports 1. The
gate never sees the nine it did not quote, and *"you reproduced one table of
three"* is a question about the document, which nothing here reads.

**8. A two-observation derivation is unlabelled.** Neither pool carries the
figure as written and the judge cited nothing, so provenance is None — the
same 63-verdict population BUILD_RESOLVER §6 left unbound, now with a second
field that is empty for it.
