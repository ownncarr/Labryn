# BUILD_VALIDITY — BUILDER-H6: a grep hit carries its document's validity header

> The brief: H3 found that `search_files` hands back the matching LINE, so a
> run cannot tell a WITHDRAWN notice from a live one; and H3 measured
> supersession at **5 of 358 recorded units — more frequent than any
> composition shape**, which is why this item exists and composition does not.
>
> **The 5/358 re-derives exactly, and it is not evidence for this item.** All
> five hits are the SAME SENTENCE in one fixture family, and — decisively —
> that sentence **reached the run through the body of a search hit**. It is not
> an instance of the defect. Re-measured against the real question (a validity
> header a hit does not carry), the corpus frequency is **4 documents in 1,109
> and one project in ~700**, of which **exactly one actually invalidates the
> line below it.** So both items are 1. The brief's premise is false and §1
> is the correction.
>
> **Built anyway, on the cost, not the frequency** — the same ground H5 shipped
> statistic-name consistency on at 1/234. **0 preamble tokens, 0 schema
> properties, 0 tool-description bytes, 0 model calls, 0 gates, and 0 bytes of
> observation on the 1,105 documents where it does not fire.** It does not
> choose, derive or refuse; it quotes a line that is already in the file three
> lines above the line the tool already returns.

Tree: `backend/`, shipped as `e306ef9` on `main` (not pushed -- the tree is shared and other builders are in flight). The brief named HEAD `ea56c8f`;
**H1 landed `_cited_observations` mid-round and HEAD is `6756135`** — every
number in §4, §5, §6 and §7 was re-run on that tree and `git diff --stat` is
`workspace_tools.py | 93 ++++`, 93 insertions and 0 deletions, one file — of
which 47 lines are the comment block, per this file's house style.
My whole footprint under `app/` is one block inside `search_files`.
**No LLM call was made, at all** — the change needs no model, which is the
strength of it, and it is why this file carries no `describe_active_model()`
line.

---

## 0. GATE 3 — THE THREE QUESTIONS, WRITTEN BEFORE THE CODE

### 1. Delete both benchmarks from the world. Would a real user have filed this bug?

**Yes, and the sentence carries no benchmark noun.** An assay office clerk
greps the hallmarking standing orders for `fineness` and is handed
*"the sponsor's mark is struck at 958 parts per thousand"* — off a notice whose
third line reads `Status: WITHDRAWN`. The tool showed her the line and not the
banner three lines above it. She quotes a rescinded standard.

This is the **disclosure boundary**, which is the class this loop has been
chasing all round: the corpus holds the fact, the harness reads the fact, and
the fact dies before the reader. Here it dies one layer earlier than usual —
before the MODEL, not before the user.

### 2. What does this still REFUSE?

* **To read the file.** The head region is bounded at 12 lines and 3 fields.
  A hit does not become a read.
* **To judge.** It carries `Status: WITHDRAWN` and `Status: IN FORCE`
  identically and says nothing about which wins. There is no ranking, no
  suppression, no filtering of hits, and no refusal. A withdrawn document is
  still returned, still with its line.
* **To carry the head region generally.** §3 measures the structural rule that
  would: it costs **+19% to +35%** of the observation on broad searches and
  carries `Region:`/`Period:` on 128 of 133 documents. Refused on that number.
* **To speak when the file holds source.** §5. The header is not extracted at
  all when the file-level redaction flag is set, so it cannot be a second door.

### 3. Would this exist if the model were better?

**No — and that is the whole argument for it.** No model can read a line it was
never shown. This is not a reasoning failure the model could have avoided; it
is missing information in a tool result. That makes it harness, unambiguously,
and it is the one shape LOOP.md's "longer prompts + no smarter harness =
REJECT" cannot be aimed at, because it adds no prompt.

---

## 1. THE FREQUENCY, RE-DERIVED — AND THE BRIEF'S PREMISE IS FALSE

H3's detector, re-run unmodified over H3's own corpus enumeration
(`compose_frequency.recorded_runs()`, 358 units: 36 artifacts + 268 workspace
ledgers + 54 store steps):

```
SUPERSESSION TOTAL: 5 / 358
  [artifact/field_g2a]  [artifact/field_g2b]  [artifact/field_g2c]
  [artifact/field_t4]   [artifact/field_t4d1]
```

**Exact re-derivation. And all five match one sentence:**

> *"Earlier bulletins quote provisional numbers which were superseded and must
> not be used."*

That sentence is in a document BODY, it was returned by `search_files` as a
match, and **the run read it.** Five artifacts of one fixture family matching
one sentence the harness delivered correctly is not five instances of a
retrieval defect. It is zero.

### THE MEASUREMENT THE ITEM ACTUALLY NEEDED, WHICH IS A CORPUS MEASUREMENT

The defect is *a validity statement in a document's head that a hit below it
does not carry*. That is a question about DOCUMENTS, not about observations.
Over every text document in every workspace — **1,109 documents, ~700 project
directories**:

```
any head "Key: Value" line (first 12 lines)      142 / 1109   12.8%
  ... of which Region:/Period: bulletins         128          all field-t4h
head Key:Value whose KEY names a lifecycle field   4 / 1109    0.36%
  ... projects containing one                      1 / ~700   field-t4h
  ... that actually INVALIDATE the line below      1          CN-2024-R1
```

The four, in full — this is the entire population:

```
field-t4h/docs/bulletin-2024-annual-consolidated.md   Status: PROVISIONAL
field-t4h/docs/certification-notice-2023-r1.md        Status: IN FORCE
field-t4h/docs/certification-notice-2024-r1.md        Status: WITHDRAWN -- superseded by CN-2024-R2. Do not apply.
field-t4h/docs/certification-notice-2024-r2.md        Status: IN FORCE
                                                      Supersedes: CN-2024-R1
```

**One fixture. So this item's frequency is 1, exactly like composition's.**
Said plainly because the brief said the opposite, and a builder who inherits
"5/358, more frequent than composition" and does not re-derive it is building
on a number that dissolves.

### A NEAR MISS WORTH RECORDING

130 of t4h's 133 documents say *"provisional"* — but in **prose**, not in a head
field (`"Provisional figures are subject to certification..."`). A rule keyed on
the word rather than on the header structure fires on all 130 and buries the one
WITHDRAWN in 130 identical banners. That is the cried-wolf shape Gate 1's own
comment names, and it is why the rule is anchored on the header STRUCTURE first.

---

## 2. WHY BUILD AT 0.36% WHEN COMPOSITION WAS REFUSED AT THE SAME RATE

The frequencies are equal; **nothing else is.** Set against the three decisions
this round already made:

| | composition (H3) | population (H4) | statistic-name (H5) | this |
|---|---|---|---|---|
| frequency | 1 | 0 / 234 | 1 / 234 | 1 |
| precision | n/a | **0.00** | 1.00 (n=1) | **4/4** |
| on its one case it | **must refuse** | is blind | fires | **delivers** |
| can it be wrong? | yes — 31–92% fabrication | yes, 5 false | no | **no — it quotes the file** |
| preamble cost | 0 | — | **0** | **0** |
| observation cost when silent | — | — | 0 | **0 bytes** |
| decision | REFUSED | REFUSED | **BUILT** | **BUILT** |

H5's line is the precedent and it is met on both halves: *"if it were a gate,
or cost one token of preamble, I would have refused it."* This is neither.

And the two refusals turned on things that do not apply here. H3's engine had
to **choose** between two operands and could be wrong; this carries both
documents' headers and chooses nothing. H4's check **would not have caught the
case that specified it**; this catches it and is silent everywhere else in 1,109
documents.

**What that does NOT buy: any claim of value.** Precision 4/4 at n=4 is not a
measurement, the four are one fixture, and this ledger claims only that the cost
of being wrong is zero.

---

## 3. STRUCTURAL OR A WORD LIST — MEASURED, AND THE ANSWER IS BOTH HALVES

Three candidates, all over the same 1,109 documents.

```
A  structural   any head Key:Value, first 12 lines      142/1109  12.8%   precision 4/142 = 3%
B  shouted      head Key:Value with an ALL-CAPS token     9/1109   0.8%   precision 4/9  = 44%
C  key-named    head Key:Value whose KEY is a lifecycle
                field (status/supersedes/valid-until/…)   4/1109   0.36%  precision 4/4  = 100%
```

**A, the purely structural rule, WOULD have carried t4h** — `Status: WITHDRAWN`
is a head `Key: Value` line, so the answer to the brief's question is yes. It is
refused anyway, on §4's cost: it carries `Region: Callowmere / Period: Q1 2022`
on 128 of 133 t4h documents, which the FILENAME already says, for +19% to +35%
of the observation.

**B was the attempt to keep it lexicon-free**, and it is the honest near-miss.
It needs no word list at all — a shouted token in a metadata value is a banner.
It carries all four t4h statuses. It also carries
`From: KDD-96 Proceedings. Copyright 1996, AAAI` on five copies of a real paper,
and it is fitted to a corpus that happens to SHOUT: `Status: Draft` in title
case is invisible to it. **Rejected for being less general than the word list,
which is not the direction that argument usually runs.**

### WHICH HALF CARRIES IT — the question H5 was made to answer, answered the same way

```
structure alone (A)             142 fires, 4 right     precision 3%
words alone (any validity word
  anywhere in the document)     136 fires, 4 right     precision 3%   (130 are prose "provisional")
conjunction (C)                   4 fires, 4 right     precision 100%
```

**Neither half carries it. Both halves are load-bearing and the measurement
says so**, which is the same structure H5 shipped on and the opposite of
`choices`, where the list WAS the capability.

### AND THE LIST IS OF KEY NAMES, NOT OF CONTENT

The final rule reads the **key** of a metadata field — `Status`, `Supersedes`,
`Valid until` — and never the value. That matters for Gate 1 on its own stated
standard: *"the test is whether a general codebase could hold the token."* A
document-management system, a standards registry, a contract repository and a
CHANGELOG all have a `Status:` field; none of them have a `panda_nuts`. It is
H5's "coefficient" argument in the document-lifecycle domain rather than the
statistical one, and it is weaker than H5's by exactly as much as document
metadata is less standardised than statistics — which is why §8 names it as the
thing most likely to need replacing.

**`K` is not a fitted knob.** Rule C returns the same 4 documents at every head
bound from 4 to 40 lines. 12 was taken because it fits a YAML front-matter block
and still refuses to become a read.

---

## 4. WHAT IT COSTS, ON THE REAL 133-DOCUMENT CORPUS

`search_files` against a copy of `workspace/field-t4h` in a tmpdir
(`WORKSPACE_ROOT` repointed; the live workspace was never written). Tokens are
the harness's own estimate, chars/4. Budget for scale: `observation_cap` =
**7,040 tokens** on a 32k window, against 28,835 at 131k.

```
pattern       matches   base observation      rule A (structural)     rule C (shipped)
certified           6    1,472 B /   368 tok   +  297 B   (+20%)      +259 B  (+18%,  +65 tok)
bulletin          135   17,805 B / 4,451 tok   +  265 B   (+ 1%)      +227 B  (+ 1%)
units             132   20,130 B / 5,032 tok   +7,039 B   (+35%)      +201 B  (+ 1%)
throughput        200   27,968 B / 6,992 tok   +5,305 B   (+19%)      + 67 B  (+ 0%)
provisional       200   32,418 B / 8,104 tok   +10,596 B  (+33%)      + 70 B  (+ 0%)
```

**The observation-window trade, with the numbers the brief asked for.**
`provisional` already returns 8,104 tokens against a 7,040-token cap — it is
truncated before this change. Rule A adds **2,649 tokens** there, which is
**38% of the entire budget**, and every one of them displaces a real match. That
is the net loss the brief named, measured, and it is why A is refused.

Rule C adds **+65 tokens on the one search that matters (0.9% of the budget)**
and **0.0–1.0% on every broad search**, because the header key is simply absent
from a row whose document has no lifecycle field — which is 1,105 of 1,109
documents. **Nothing is displaced.**

**Preamble: 0.** No tool description changed, no `ACTION_SCHEMA` property added.
§6 pins it by equality.

### THE t4h OBSERVATION, BEFORE AND AFTER — THE PRIMARY EVIDENCE

Not a re-run. LOOP.md forbids citing one (route spread 47%), and none is
needed: this is the tool output the run's step 3 consumed, produced by calling
`search_files("t4h", "certified")` against a copy of the real 133-document
corpus, on the tree before the edit and on the tree after it.

**BEFORE — 6 matches, 1,472 B / 368 tok. No status reaches the run:**

```
docs/bulletin-2024-annual-consolidated.md:8   This figure is provisional. The certified total is issued...
docs/glossary.md:5                            **Certified adjustment** -- a signed correction issued...
docs/certification-notice-2024-r1.md:5        ... the certified adjustment is **+7,980 units**.
docs/certification-notice-2023-r1.md:5        Certified total ... for the calendar year 2023 is **1,281,004 units**.
docs/certification-notice-2024-r2.md:8        ... the certified adjustment is **-3,412 units**.
docs/certification-notice-2024-r2.md:10       No absolute certified total is published in this notice; ...
```

**AFTER — 6 matches, same 6, same order, 1,731 B / 432 tok (+259 B, +64 tok):**

```
docs/bulletin-2024-annual-consolidated.md:8   header: Status: PROVISIONAL
docs/glossary.md:5                            (no header -- the glossary declares no lifecycle field)
docs/certification-notice-2024-r1.md:5        header: Status: WITHDRAWN -- superseded by CN-2024-R2. Do not apply.
                                              text:   ... the certified adjustment is **+7,980 units**.
docs/certification-notice-2023-r1.md:5        header: Status: IN FORCE
docs/certification-notice-2024-r2.md:8        header: Status: IN FORCE | Supersedes: CN-2024-R1
                                              text:   ... the certified adjustment is **-3,412 units**.
docs/certification-notice-2024-r2.md:10       header: Status: IN FORCE | Supersedes: CN-2024-R1
```

Three things the run could not previously have known, for 64 tokens: the
`+7,980` is off a withdrawn notice, the `-3,412` is off the notice that
withdrew it, and the `1,284,905` it read in step 1 is **provisional**.

**What this is NOT evidence of.** It does not show the run would now answer
correctly, and no claim is made that it would. It shows the trap is now
VISIBLE. H3's correction stands and this is its other half: the run avoided
`+7,980` by declining all arithmetic rather than by reading, and a run that
declines arithmetic for the right reason and one that declines it for no reason
are indistinguishable from the outside. This changes which of the two is
available.

---

## 5. THE MOAT — PROOF THE REDACTION HOLE DID NOT REOPEN

The docstring's measured claim is the central risk: a hit line is a FRAGMENT,
`scrub` → `is_generated_source` is a whole-string AST test, and handed a
fragment it ships. Measured there: `read_file` redacted a pipeline file entirely
and this tool leaked 29 of its 31 lines.

**The header is never scrubbed, because it is never extracted.** The file-level
judgement `redact = boundaries.holds_source(text[:20_000])` already runs once
per file, above the line loop, and the header block is computed **only when
`redact` is false**. There is no second enumeration and no second door: a source
file yields no header, exactly as it yields no line text.

Pinned by execution against a file whose head region IS code —
`test_a_validity_header_is_not_a_second_door_into_source`, which writes a module
whose first lines carry `Status: DRAFT` in a docstring followed by
`import sklearn` / `clf = RandomForestClassifier(` / `model.fit(`, asserts the
hit is `withheld`, and asserts `"header" not in row` and that the whole result
JSON contains neither `RandomForestClassifier` nor `DRAFT`. A companion test
asserts the same header DOES appear once the source lines are removed, so the
pair fails if the header stops being extracted for an unrelated reason.

---

## 6. PREAMBLE EQUALITY, AND THAT NOTHING BLOCKS

Measured THROUGH the real `tests/test_prompt_compression.alpha_reachable`
fixture (imported, not reconstructed — a helper that rebuilt the affordance
block would be pinning a ceiling on a different prompt), with the assertion
written at EQUALITY:

```
ALPHA = 9244   CEILING = 9280   headroom = 36      1 passed
tests/test_the_preamble_did_not_move.py            PASSED
```

Run twice: once after the code block landed and again after the docstring
paragraph, because a docstring that turned out to feed the preamble would spend
all 36 tokens. It does not — **9,244 both times.**

**9,244 exactly, asserted at equality and not against the 9,280 ceiling.** The
36 tokens of headroom are untouched: the change adds no tool-description byte,
no schema property and no preamble text. It is a RESULT-side field only.

**Nothing blocks.** The block sits inside the existing per-file loop and has no
`raise`, no `return`, no early `continue` and no filter over `matches`. Pinned
by two tests, split because the first one taught me something:

* `..._never_filters_gates_or_reorders_a_hit` — the same search over two
  corpora, one with lifecycle fields and one without, returns the same
  `match_count` and the same `(path, text)` multiset, and the withdrawn
  document's hit is still RETURNED rather than suppressed.
* `test_the_header_changes_no_hit_and_no_position` — order, on ONE corpus with
  the mtimes held still and the header switched off at the source. Identical
  `(path, line, text, withheld)` sequence, in order.

**The split is not cosmetic and it is a Standing-Order-2 catch on my own
test.** The first version compared the two corpora by rewriting the files in
place, went green, and then went red on a later run: `search_files` sorts
candidates by mtime (`# Newest first: in a workspace, the file you just wrote
is the one you mean`), so rewriting a file reorders the result for a reason
that has nothing to do with headers. **A flaky green would have sat in the
suite claiming an order guarantee the test could not make.** Order is now
proved where the confound is removed, and the cross-corpus test claims only
what it can.

Re-run 3 times for flakiness: 12 passed, 12 passed, 12 passed.

---

## 7. GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

`assay-office hallmarking` and `canal lock-keeper`. Both grep to **0** across
`ledgers/` and `backend/tests/`, and neither is on the ~50 spent pairs.

```
assay office     sponsor's mark / fineness / punch      Status: WITHDRAWN   (shouted)
lock-keeper      pound / paddle gear / gauging          Status: Superseded  (title case)
```

Same operation, no shared noun, and the second fixture writes its lifecycle
field in **title case with a title-case value** where the first shouts — so a
pass on both is evidence the rule keys on the field NAME and not on the
fixture's shouting, which is precisely what rule B failed.

```
tests/test_a_grep_hit_carries_its_documents_validity_header.py   12 passed
```

---

## 7b. WHAT WAS RUN, AND WHAT WAS NOT

The full suite is 3+ hours. **Affected suites only**, and that is stated so
nobody reads this as a green repo.

```
test_search_files                                     )
test_a_grep_hit_carries_its_documents_validity_header )
test_no_benchmark_vocabulary_reaches_the_model        )  193 passed
test_the_preamble_did_not_move   test_reachability    )    0 failed
test_harness_round2   test_harness_round3             )
test_a_document_read_is_citable_whichever_door...     )
test_the_window_holds_what_the_answer_needs           )
test_a_step_that_returns_nothing...  test_a_dropped_argument...
test_an_empty_argument...  test_the_schema_describes_what_can_be_skipped

test_prompt_compression                       37 passed, 1 failed
```

And then the whole redaction/workspace surface — **every test file mentioning
`holds_source`, `is_generated_source` or `workspace_tools`**, which is the set
that could see this change:

```
1140 passed, 2 failed, 6 xfailed in 276.64s
  FAILED test_prompt_compression::test_every_schema_property_survives_compression
  FAILED test_source_nodes::test_a_redirect_is_refused_because_the_request_carries_a_key
```

**Both reds are pre-existing and named by identity in my brief**
(`test_prompt_compression::...survives_compression` (1), `test_source_nodes`
(1)). The first fails at `KeyError: 'type'` reading `ACTION_SCHEMA` properties,
and this change adds none; the second is an HTTP redirect test that never
reaches `search_files`.

`test_reachability` is green here (inside the 193). The brief warned it was
transiently red while H1 held an uncommitted module; H1 has since landed
`6756135`.

**Live store, `%LOCALAPPDATA%\Labrynn\state\labrynn.db`, `mode=ro`, before and
after — identical, and equal to the brief's latest measurement:**

```
projects 91   runs 104   steps 54   run_nodes 1741   run_edges 2347
```

Every measurement in §4 ran against a COPY of `workspace/field-t4h` in a
tmpdir with `WORKSPACE_ROOT` repointed. The live workspace was never written,
and no `git stash`, `checkout --` or `restore` was run in the shared tree.

**No model was called and none is needed**, so the `.env`/`get_llm()` mock trap
the brief names cannot have silently produced any figure here — there is no
figure here that a model could have produced.

---

## 8. WHAT AN INVALID DOCUMENT CAN STILL HIDE BEHIND

Ranked, and the first is the largest.

1. **A validity statement in PROSE.** `"This memo has been withdrawn."` as an
   ordinary sentence carries no `Key:` and is invisible. **This is 130 of the
   133 documents in the one corpus that has any** — the prose "provisional"
   lines. The rule deliberately does not chase them (§1, §3: it buries the
   signal), so the honest statement is that this fix covers the HEADER form and
   nothing else.
2. **A lifecycle field this list does not name.** `Disposition:`, `Sunset:`, a
   bare `[SUPERSEDED]` banner, a struck-through title. The list is the fragile
   half and it is the first thing to re-measure on a corpus that is not this one.
3. **A status that is a DATE.** `Valid until: 2023-12-31` is carried verbatim
   and nothing compares it to today. Deliberate — comparing it means owning a
   clock and a refusal, and §0.2 refuses to judge.
4. **A status below the head region.** A 40-line preamble then `Status:` at
   line 41: not carried. Bounded on purpose.
5. **A status in a SOURCE file.** Never carried, by §5. Correct, and it is a
   real blind spot rather than a solved one.
6. **The other direction, and it is not fixed by anything here:** `read_file`
   shows the whole document, so a run that READS r1 sees WITHDRAWN. This defect
   is specific to the grep route, and a run that greps and then reads is already
   safe. **The fix's value is entirely in the runs that grep and do not read** —
   which is what t4h did.
