# BUILD_AFFORD.md — BUILDER-G2: a workspace full of documents is not an empty workspace

Action: **patch engine** (`affordances`). Base commit **`32ab70b`**.
Baseline `git worktree add --detach 32ab70b` under the session scratchpad —
every "before" number below was produced by EXECUTING a script or the test
file against a tree, never by reading a diff. Removed at the end.

Files touched by me: `app/engines/affordances.py` (**+107 / −20, four hunks;
12 executable lines, the rest is the comment that specifies them**),
`tests/test_a_workspace_full_of_documents_is_not_described_as_empty.py` (new),
`ledgers/ARCH.md` (Gate 3, written before the code).

**`agent_loop.py`, `extract.py`, `antihallucination.py`, `objective.py`,
`store.py`, `api/`, `retriever.py`, `baselines.py`, `families.py`,
`formalize.py` and `frontend/` were NOT touched.** `_grounds_as`,
`_GROUNDING_TOOLS` and `_document_read_kind` were read and are consumed by the
new test as a join; not one of them was edited.

**THE SHARED TREE HAS OTHER BUILDERS IN IT.** Standing Order 4, applied
honestly. `git status` when I started showed `objective.py` modified
(BUILDER-F1). `git status` when I finished showed `objective.py` clean and
`agent_loop.py` modified, **+132/−2 — that is BUILDER-G1's in-flight work, not
mine.** So "working tree" below means *my `affordances.py` change PLUS G1's
in-flight `agent_loop.py`*. Where that could matter — the preamble
measurement — it is called out and re-measured after G1's edit appeared, and
it did not move.

`main` also moved during the round — `32ab70b` -> `2e25f02` (three commits by
other builders). Every "before" number is against `32ab70b`, which is what
HEAD was when this round opened; my tests, the block measurements and the
preamble equality were all re-run on `2e25f02` afterwards and are unchanged.

---

## 0. THE DEFECT IN ONE MEASUREMENT

`scratchpad/shapes.py`, one process, real `affordances.build` with the real
`ACTION_SCHEMA` enum, `WORKSPACE_ROOT` at a tmpdir for the synthetic shapes:

```
BASELINE 32ab70b
  empty workspace   1,065 chars / 266 tokens
  133 .md documents 1,065 chars / 266 tokens     <- BYTE-IDENTICAL
```

A workspace holding 133 readable documents is described to the model in
exactly the same words as a workspace holding nothing. That is not "the block
was a bit wrong"; the block **could not distinguish the two states at all**.

---

## 1. THE BLOCK ON THE REAL 133-DOCUMENT CORPUS

`workspace/field-t4/` — 133 `.md` files under `docs/`, no dataset, the answer
in one of them and 553 decoy figures. Real workspace, real store, read-only.

### BEFORE — `32ab70b`, 1,065 chars / 266 tokens

```
WHAT THIS WORKSPACE OFFERS RIGHT NOW — derived from its own contents this turn, not a tool list. Every line is true of it now; a capability not named here is one this workspace cannot currently use.
  • THERE IS NO DATASET HERE. Nothing can be measured, profiled, tested or modelled until data arrives, so ACQUISITION is the only move that changes that, and it is four different doors:
      fetch_source(url)   you know the exact URL of a FILE — It downloads it, checks it parses into rows, and attaches it with its citation.
      open_page(url)      you know the PUBLISHER, NOT THE FILE — It reads the page's own HTML table and shows you the rows that are on it.
      read_document(path) the material is already here — It is not rows: a PDF, a scan, a DOCX or an XLSX, read with its OCR confidence.
      fetch_api(url)      GET one https URL the USER gave you — It stores the bytes with their provenance; it does not parse them.
    If you do not know which, web_search(query) first. Asking the user for a file is also a complete answer; guessing a URL is not.
```

### AFTER — working tree, 498 chars / 124 tokens

```
WHAT THIS WORKSPACE OFFERS RIGHT NOW — derived from its own contents this turn, not a tool list. Every line is true of it now; a capability not named here is one this workspace cannot currently use.
  • THE MATERIAL HERE IS DOCUMENTS, NOT ROWS: docs/appendix_g_reconciliation.md, docs/bulletin_131.md, docs/bulletin_130.md, docs/bulletin_128.md, docs/bulletin_129.md (+128 more). There are no rows to measure, so what this workspace can establish is what these STATE. read_document(path) opens one.
```

**−567 chars, −142 tokens, −53%**, and the workspace is named instead of
denied.

**One thing that is luck and is not claimed as design:**
`docs/appendix_g_reconciliation.md` — the document holding the answer — is
first in that list of five. That is `list_files`' own ordering, not a ranking.
The block's job here is to say *documents exist and here is the shape of
them*; finding the right one is `search_files`' job and the runs in §6 did it
that way.

---

## 2. THE FOUR SHAPES, BEFORE AND AFTER

Same script, same venv, synthetic shapes under a tmpdir `WORKSPACE_ROOT`.

| shape | before | after | delta |
|---|---|---|---|
| empty | 1,065 ch / **266 tok** | 1,128 ch / **282 tok** | **+63 ch / +16 tok** |
| data-only (1 CSV) | 686 ch / **171 tok** | 686 ch / **171 tok** | **0** |
| documents-only (133 `.md`) | 1,065 ch / **266 tok** | 440 ch / **110 tok** | **−625 ch / −156 tok** |
| mixed (CSV + `manual.md`) | 994 ch / **248 tok** | 883 ch / **220 tok** | **−111 ch / −28 tok** |
| **the real corpus, field-t4** | 1,065 ch / **266 tok** | 498 ch / **124 tok** | **−567 ch / −142 tok** |

### What was deleted to pay for it

**The 140-character sentence that was false** (item 4), on every shape that
holds a document: mixed pays −111 and documents-only pays part of its −625
from the same deletion.

**The whole acquisition offer**, on the documents-only and field shapes. That
is the bulk of the refund, and it is a refund rather than a saving because
the offer it deletes was the one asserting the workspace was empty.

**Where it GREW, named rather than buried: the empty workspace, +16 tokens.**
That is item 3 — `" ".join(extract.SUPPORTED_SUFFIXES)` (83 chars, 15
extensions) replacing `"a PDF, a scan, a DOCX or an XLSX"` (32 chars). It is
paid for at the block level by every other shape, and it buys two things: the
list cannot go stale again, and an exact extension is a lookup against the
file tree where a prose category is a guess. It is the ONLY shape that grew.

### The cap, and how it was chosen

I did not choose one: `_text_documents` already had `docs[:5]` plus a
`(+N more)` count, and that cap is why 133 documents cost the same as 6. I
kept it rather than raising it, and `test_the_block_does_not_grow_with_the_corpus`
pins it mechanically at 6 vs 301 documents — the block may grow by at most 2
tokens, which is the DIGITS of the count and nothing else.

---

## 3. THE FOUR ITEMS — HARNESS OR PROSE, FOR EACH

The brief's trap, taken seriously: *do not fix a wrong sentence by writing a
better sentence.*

### Item 1 — "THERE IS NO DATASET HERE. Nothing can be measured…" → **HARNESS**

The offer answered **"are there rows?"** and then asserted **"is there
anything here?"**. Two questions, one computation. The fix is the second
computation, in the same early return that already existed:

```python
material = DATA_SUFFIXES + _extract.SUPPORTED_SUFFIXES
if any(path.lower().endswith(material) for path in listing):
    return
```

Not one word of the acquisition prose changed. Where it still renders it is
still true, in full, all four doors — `test_a_workspace_with_nothing_readable_
still_gets_acquisition` asserts exactly that on a workspace holding the same
133 files with suffixes `extract` cannot open.

### Item 2 — names no `.md` file → **HARNESS**

`_text_documents`' `has_data` gate, deleted. Two words of code.

The gate's stated reason was real — *"with no dataset the acquisition block is
already shouting, and two blocks competing for the first move is how the real
one gets skimmed."* It was enforced on the wrong side. Item 1 moves it to the
other side: acquisition steps aside, so exactly one of the two speaks, and it
is now the one that is true. **One fact, one owner** — the alternative was
both offers rendering and the block growing to ~1,400 chars on the shape the
brief says must not grow.

### Item 3 — "a PDF, a scan, a DOCX or an XLSX" → **HARNESS**

Not a wording problem. It is a **hand-typed fourth copy of a list `extract`
owns**, two hundred lines above the comment on `_TEXT_DOC_SUFFIXES` that
records the last time a copy of that list caused a real bug. Derived:
`" ".join(_extract.SUPPORTED_SUFFIXES)`. A suffix added to `extract` is
advertised here without an edit, and
`test_the_reader_advertises_the_formats_extract_actually_opens` iterates the
real tuple so a fifth copy fails on arrival.

### Item 4 — "a figure quoted from read_file is not evidence" → **PROSE, and DELETED**

This one genuinely is prose: it is a false statement of fact. `3977a8a`
promotes a `read_file` of anything in `extract.TEXT_SUFFIXES` to
`EXTERNAL_SOURCE`, provenance `reported`. The gate does not refuse it.

**Deleted, not corrected — and that is the round's point.** Those 140
characters existed to make the model pick the right door. Telling it failed on
the very next field run, which is the eighth time advice has failed in this
codebase. `3977a8a` fixed it *in the harness*, by pricing both doors the same.
There is no longer a door to pick, so a sentence about how to pick it is
furniture whichever way it is worded — a corrected version would be a true,
cheap, useless line, which is precisely the shape BUILD_TEXTDOC already paid
for once.

What is KEPT is the NAME: `" read_document(path) opens one."` That is not
advice. `reachable_tools` scans this block for tool names, so that clause is
the only thing that keeps `read_document` fully specified in a workspace whose
documents are all plain text — deleting the name would have silently undone
BUILD_TEXTDOC's reachability fix.

The join that stops this drifting again is mechanical rather than a promise:
`test_the_block_does_not_deny_what_the_loop_actually_grounds` reads
`agent_loop._document_read_kind` for every suffix in `extract.TEXT_SUFFIXES`,
and only then asserts the block does not contradict it. Reword the promotion
or the block and one side fails.

---

## 4. WHICH SUFFIX SET, AND WHY

**`extract.SUPPORTED_SUFFIXES`** (= `EXTRACTED_SUFFIXES + TEXT_SUFFIXES`), for
both new uses.

The three sets are three different questions, and D1's warning was about a
different one:

| set | the question it answers | who needs it |
|---|---|---|
| `TEXT_SUFFIXES` | can a `read_file` of this be PROMOTED to evidence? | `agent_loop._document_read_kind` — and it must stay this one, because promoting a `.pdf` read through `read_file` would certify mojibake |
| `EXTRACTED_SUFFIXES` | did this file's text have to be RECOVERED (OCR, docx walk)? | `_documents`, whose whole subject is extraction confidence |
| `SUPPORTED_SUFFIXES` | **can this harness read it at all?** | `_acquisition`, and the door's advertised list |

`_acquisition`'s question is the third one. `TEXT_SUFFIXES` would leave the
block still calling a PDF-only workspace empty; `EXTRACTED_SUFFIXES` is the
set that misses plain text and is how the defect arrived in the first place.

And the union is covered on the other side without a gap:
`_text_documents` keys on `TEXT_SUFFIXES`, `_documents` on
`EXTRACTED_SUFFIXES`, and those two partition `SUPPORTED_SUFFIXES` exactly. So
for every file that newly makes `_acquisition` step aside, one of the other
two names it. **The block is never silent because of the half I added** —
which is the failure mode the brief named, and which a `TEXT_SUFFIXES` gate
would have produced on a PDF-only workspace.

Checked rather than assumed for the OTHER half: the pre-existing
`DATA_SUFFIXES` early return has no such partner offer, and a workspace whose
only file is a `results.csv` the run wrote gets its line from `_ordering`
instead. Measured — that block is non-empty. That path is unchanged by this
round; it is named so the guarantee above is not read wider than it is.

---

## 5. THE PREAMBLE — +0, MEASURED THROUGH THE REAL FIXTURE

`tests/test_prompt_compression.alpha_reachable`, imported and driven by
pytest. Not a hand-built stand-in.

```
BASELINE 32ab70b   ALPHA PREAMBLE = 9244  CEILING = 9280  HEADROOM = 36  ENUM = 31
WORKING TREE       ALPHA PREAMBLE = 9244  CEILING = 9280  HEADROOM = 36  ENUM = 31
```

**EQUALITY, not the ceiling.** With 36 tokens of headroom a ceiling assertion
passes on a +35 regression, which is D1's point today and the reason
`test_the_preamble_did_not_move` exists. It is green on the working tree.

Why it is +0 although the block changed on three shapes: the alpha fixture's
workspace is **one CSV and nothing else**, and the preamble is the SCHEMA and
RULES that `reachable_tools` selects — not the block's text. My change is
inert on that shape (no documents to name, a dataset present so acquisition
never fired), so it names no new tool, adds no enum member, no `SYSTEM_RULES`
sentence and no wire-schema property.

**Re-measured AFTER BUILDER-G1's +132-line `agent_loop.py` edit appeared in
the tree**, because a number measured before a neighbour's change and quoted
after it is the fastest-drifting kind: still **9,244**.

---

## 6. THE LIVE RUNS — A SMOKE TEST, AND NOT EVIDENCE OF IMPROVEMENT

`LOOP.md` forbids claiming an improvement from a re-run, and D1 measured a 47%
step spread across three identical field runs. So these are reported for what
they can show — that the loop does not crash and the block reaches the model —
and for their spread.

Three runs, `openai/gpt-oss-120b` via OpenRouter (D1's `openrouter/` prefix is
not a valid OpenRouter model id; the resolver adds the provider). A real call
was made and its reply read BEFORE trusting `describe_active_model()`, which
then reported `is_mock: False`.

| run | steps | route | answer |
|---|---|---|---|
| `g2a` | 2 | search_files → read_file | 18,437 units, docs/appendix_g_reconciliation.md |
| `g2b` | 3 | list_files → search_files → read_file | 18,437 units, docs/appendix_g_reconciliation.md |
| `g2c` | 4 | list_files ×2 → search_files → read_file | 18,437 units, docs/appendix_g_reconciliation.md |

All three: `stopped=finished`, `evidence_count=1`, `gate_refusals=0`, gate
`safe=True certifiable=True`. **Step spread 2–4 (100% of the minimum), which
is the noise this project has already measured** — three runs is the noise
floor and none of this is admissible as a result.

What it does show, and the only thing I claim from it: all three READ A FILE,
where all three of D1's read none. The grounding that follows is `3977a8a`'s,
not mine.

**THE STORE WAS NOT TOUCHED.** The runs used a scratchpad `WORKSPACE_ROOT`,
which repoints `state_root()` to its sibling by the coupling `config.py`
documents. Counted at the real store,
`%LOCALAPPDATA%\Labrynn\state\labrynn.db`, after the three runs:

```
runs 98   steps 16   run_nodes 1592   run_edges 2164
```

Identical to D1's "after" figures. Nothing of mine is in it. Artifacts:
`scripts/benchmarks/field_g2{a,b,c}_run.json`; the projects live in the
scratchpad and nothing was added to `backend/workspace/`.

*(The first attempt DID hit the trap and it is recorded rather than quietly
retried: run from a scratchpad cwd without `.env` beside it, `get_llm()`
returned the MOCK and the run ended `stopped=no_model` with 0 steps. `.env` is
read relative to the process's cwd, not `BASE_DIR`.)*

---

## 7. GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

**CARTOGRAPHY** and **CREAMERY**. Not desalination/falconry, trawler/mosaic,
ropewalk/withy-bed, chandlery/saltern, bindery/sawmill, kiln, apiary,
orchard/vineyard, lighthouse/taxidermy, marble-quarry/perfumery,
oyster-hatchery/stained-glass, cold-chain/library, bicycle, luthier,
campanology, millinery, tannery, peat, weir, foundry or photometry — the
`ledgers/` grep is in the test's header comment.

```
CARTOGRAPHY  sheet_registration.md  "**Certified contour interval: 12,480 centimetres.**"
             132 decoys             "A provisional bearing was logged for leg N."
CREAMERY     vat_affinage.md        "**Certified rennet yield: 9,315 wheels.**"
             132 decoys             "A provisional whey reading was taken for batch N."
```

`test_the_two_domains_share_no_vocabulary` checks disjointness mechanically —
every word of both fixtures, minus a declared sentence frame — rather than on
my say-so.

**Against the baseline worktree both domains fail identically; against the
working tree both pass identically.** A pass on one and a fail on the other
would have meant the harness learned a domain.

---

## 8. THE MUTANT IS THE BASELINE

The new test file, copied unchanged into the detached `32ab70b` worktree and
run with the same venv:

```
BASELINE 32ab70b   9 failed, 7 passed
WORKING TREE      16 passed
```

The 9 that fail on the baseline are every behavioural assertion, both domains:

```
test_a_workspace_of_documents_is_not_described_as_empty      [cartography] [creamery]
test_naming_the_documents_costs_less_than_calling_them_absent[cartography] [creamery]
test_the_block_does_not_grow_with_the_corpus                 [cartography] [creamery]
test_the_block_does_not_deny_what_the_loop_actually_grounds  [-mixed] x2
test_the_reader_advertises_the_formats_extract_actually_opens
```

The 7 that pass on both are the CONSTRAINT tests, which must: acquisition
still renders on an unreadable workspace with all four doors, a document is
never offered as rows, and the domains are disjoint. **A test file that passes
on the tree it was written to fix is decoration.**

One honest note on the mutant set: the `documents-only` half of
`test_the_block_does_not_deny_what_the_loop_actually_grounds` passes on the
baseline too — because there the offer carrying the false sentence did not
render at all. The `mixed` half is the mutant-killer, and it is the shape a
real user with a data dictionary is in every day.

---

## 9. VERIFICATION, NAMING THE CODE THAT RAN

Working tree (parent `32ab70b`, plus BUILDER-G1's in-flight `agent_loop.py`),
`backend/.venv/Scripts/python.exe`.

```
tests/test_a_workspace_full_of_documents_is_not_described_as_empty.py   16 passed
GATE 1  tests/test_no_benchmark_vocabulary_reaches_the_model.py          7 passed
test_the_preamble_did_not_move                                           1 passed

Every test file in tests/ that mentions "affordance", plus D1's file
and Gate 1 — 29 files:              590 passed, 1 failed, 1 xfailed
   the 1 = test_prompt_compression::test_every_schema_property_survives_
   compression, a DECLARED pre-existing red

FULL SUITE    27 failed, 7,426 passed, 7 xfailed   (27m 49s)
```

**THE FULL SUITE'S 27 ARE NOT 27 REGRESSIONS, AND THE PROOF IS A SECOND RUN
RATHER THAN AN ARGUMENT.** During those 27 minutes BUILDER-G1's
`agent_loop.py` grew from **+132/−2 to +195/−2**, `evals/scenarios.py` was
modified, and two new test files appeared — the tree was rewritten under the
run. D1 measured the same shape today and it produces exactly this: a
long suite over a shared tree catches other builders' intermediate states.

So the 17 modules holding those 27 failures were re-run on a detached
`32ab70b` worktree carrying **ONLY my `affordances.py` and my test file**,
same venv:

```
32ab70b + my affordances.py only     8 failed, 278 passed   (70s)
```

and the 8 are the DECLARED pre-existing reds, exactly and only:
`test_integration_wiring` (2), `test_promoted_tools_replay` (4),
`test_prompt_compression::test_every_schema_property_survives_compression`
(1), `test_source_nodes` (1). **The other 19 pass on my change and fail on
the shared tree, so they belong to the tree's other writers.** Named
individually because one of them reads like mine and is not:
`test_the_answer_sees_what_the_gate_checks::test_the_block_is_rebuilt_on_
every_turn` — a different block, green on my change alone.

Also re-checked in that same clean run: my own 16 tests pass there, so the
change stands on `32ab70b` without anything else in flight.

Gate 1 note: the tokens this round introduces into `app/` are `SUPPORTED_
SUFFIXES`, `material`, `documents`, `rows` — ordinary English a general
codebase can hold, which is the tripwire's own criterion. `cartography`,
`creamery`, `sheet`, `vat`, `contour`, `rennet` are fixtures in `tests/` and
reach no model.

---

## 10. WHAT THE BLOCK STILL SAYS THAT A READER WOULD HAVE TO CHECK THE CODE TO DISBELIEVE

Seven, and the first two are the ones I would fix next.

**1. "(+128 more)" is a count of the LISTING, not of the workspace.**
`workspace_tools.list_files` caps at `MAX_LIST_ENTRIES = 500`, newest first.
Past that the count under-reports and the five named documents are drawn from
the newest 500 only. `_documents` correctly adds an unread note about the
truncation; `_text_documents` does not, and its count reads as a fact about
the workspace. Pre-existing; `test_the_block_does_not_grow_with_the_corpus`
deliberately uses 301 documents rather than 601 so it measures the cap I own
instead of that one.

**2. The five names are the listing's ORDER, which is newest-first, and the
block does not say so.** A reader sees five file names and infers they are
representative. On a documents-only workspace they are the five most recently
written — and `_documents`' own truncation note records that *"a data
dictionary is usually the OLDEST file here"*. The block is not lying, but it
is silent about a selection it made. Ranking those five (oldest, or by
`_candidates_for`'s labelled-figure flag, which is already computed for the
first five) is the obvious next lever and it is a change to what the model is
shown, so it wants its own round.

**3. `THE MATERIAL HERE IS DOCUMENTS, NOT ROWS` counts a `.md` the RUN ITSELF
wrote.** A run that writes `worklog.md` into an empty workspace silences the
acquisition offer with its own output. This is not new — a `results.csv` the
run wrote already did it, deliberately, and the docstring says why — but plain
text makes it likelier, because worklogs are plain text. `build()` is handed a
listing and not the run's steps, so the exclusion `agent_loop._invented_
formula` makes is not available here. Marked `# ponytail:` at the site with
what to pass in if a run is ever measured doing it.

**4. `read_document(path) opens one` is true and incomplete.** On a text
document `read_document` returns `textPath == the source` and then tells the
model to `read_file` it — D1 measured that, §1(a) of `BUILD_ROUTEDOC`. So the
named door leads to the other door. Both are now citable, so nothing is lost,
but a reader of the block would not guess it.

**5. `web_search`, `fetch_source`, `open_page` and `fetch_api` lose their full
specifications in a documents-and-no-rows workspace.** Stated in the docstring
rather than discovered later. They remain callable — compression narrows what
is DESCRIBED, and the enum is untouched — but a run that legitimately needs to
go and fetch rows from a documents-only workspace is working from one-line
specs. BUILD_TEXTDOC measured this shape at 1 of 205 projects; the trade is
deliberate and it is the first thing to revisit if that share moves.

**6. The acquisition block's `read_document` door says "the material is
already here" on the only workspaces that now see it — where it is not.**
Since `_acquisition` steps aside for anything `read_document` can open, that
door's condition is false every time it renders. It was already false on a
bare workspace before this round; now it is false always. Left deliberately
and named at the site: the condition is the PARENT's own sentence, joined to
`agent_loop.SYSTEM_RULES` by a test, and that clause is the only thing keeping
`read_document` fully specified on a workspace that is still filling up.
Dropping it trades a forward-looking sentence for a real capability.

**7. The header still says "a capability not named here is one this workspace
cannot currently use".** That was already too strong and this round makes it
stronger, because acquisition is now omitted from more workspaces than before.
It is the module's oldest sentence, it is load-bearing for the module's whole
argument, and changing it is a decision about the header rather than about
this defect. Named, not touched.

---

## 11. THE RULE THIS ROUND ADDS

**Two questions are two computations. A block that computes one and asserts
the other will be wrong exactly where it matters most.**

`_acquisition` measured "are there rows?" and said "is there anything here?".
Every symptom in the brief follows from that single substitution: the workspace
called empty, the documents unnamed, the reader advertised for formats the
workspace does not hold. Nobody wrote a false sentence — the sentence was true
of the question that was asked, and the wrong question was asked.

Its corollary, which is the part that generalises past this file: **when one
offer's silence is another offer's precondition, the precondition belongs in
ONE of them.** `_text_documents` was gated on `has_data` to stay out of
`_acquisition`'s way, and `_acquisition` never checked whether it should be
there at all. Two offers each guessing at the other's turn is how a workspace
ends up with neither.
