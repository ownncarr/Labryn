# BUILD_TEXTDOC.md — BUILDER-S3: a paper in plain text is a paper

Action: **patch engine** (`extract`), **fix reachability** (`affordances`).
Baseline `git worktree add --detach 547a92f` at
`%TEMP%\labrynn-base-s3` — every "before" number below was produced by running
the measurement script against THAT tree, not by reading the diff. Removed at
the end.

Files touched: `app/engines/extract.py`, `app/engines/affordances.py`,
`tests/test_a_plain_text_document_reaches_the_document_route.py` (new),
`ledgers/ARCH.md` (Gate 3, written before the code).
**`agent_loop.py` and `run_graph.py` were NOT touched** — see §8 for the two
behaviour changes that reach BUILDER-S2's files through a constant they import.

---

## 0. THE DEFECT IN ONE PAIR OF FACTS

```
affordances._text_documents  names manual.md / README.md / codebook.md
                             and told the agent to open them with read_file
read_file                    is NOT in _GROUNDING_TOOLS  (deliberately)
read_document                IS  in _GROUNDING_TOOLS     (as EXTERNAL_SOURCE)
extract.read_document("manual.md")
                             ok=False  method='unread'
                             "I can't read .md yet."
```

The harness points at the one file that says what a column MEANS and routes it
to the one reader whose output is certified as *not evidence*. Every figure
quoted from it BLOCKS at the gate.

`affordances.py:415` said this, correctly, in a comment, while the code did the
opposite — **standing order 2, again**. The comment was the specification; only
execution showed the code had never met it.

---

## 1. THE CENSUS, BEFORE ANYTHING WAS CHANGED

I was told not to add `".md"` to a tuple, and to find every copy first. Here is
every list in `app/` that touches this, measured by executing
`scratchpad/census.py` against the working tree, and sorted by **which question
it answers** — because that is the distinction that decides which ones merge.

### 1a. THE QUESTION "WHAT CAN `read_document` OPEN" — one truth, four statements

| # | where | form | status |
|---|---|---|---|
| 1 | `extract.SUPPORTED_SUFFIXES` (extract.py:149 before) | tuple | **THE TRUTH.** `extract()` dispatches on it at line 1245, so it cannot be wrong about itself |
| 2 | `sources.READABLE_SUFFIXES` (sources.py:37-41) | literal tuple, 11 document suffixes retyped | **HAND COPY** |
| 3 | `sources._MENTION` (sources.py:55) | the same 11, a third time, as a regex alternation | **HAND COPY, in the same file as #2** |
| 4 | `capabilities` `document_read.summary` + `_document_read.__doc__` | prose: "Extract a PDF/DOCX/XLSX/scan" | **HAND COPY, and it is the one the MODEL reads** |

Derived correctly, and therefore not copies — five call sites that import the
constant and cannot drift: `acquire._document_suffixes()` (acquire.py:145),
`affordances._documents` (683), `agent_loop._unadjudicated_reproduction`
(8786), `api/datasets.py` (172), `api/projects.py` (1357).

### 1b. THE QUESTION "WHAT IS PLAIN-TEXT DOCUMENTATION" — one statement, nowhere near #1a

| # | where | form | status |
|---|---|---|---|
| 5 | `affordances._TEXT_DOC_SUFFIXES` (affordances.py:424) | literal tuple `(".md",".txt",".rst",".markdown")` | **THE THIRD APPEARANCE.** It answers 1a's question for files 1a's truth had never heard of |

`agent_loop._invented_formula` (8680) imports #5 — derived, fine.

### 1c. LISTS THAT LOOK THE SAME AND ARE NOT — do NOT merge these

| where | the question it actually answers |
|---|---|
| `workspace_tools.TEXT_SUFFIXES` (14 entries, incl. `.py`, `.csv`, `.json`) | what `read_file` may dump INLINE without killing the context window |
| `api/workspace.py:_TEXT_SUFFIXES` (12) | what the HTTP file viewer renders as text in the browser |
| `run_graph._TYPE_BY_EXT` (66, `.md` -> `report`) | what KIND OF ARTIFACT a written file is |
| `resources.DATA_SUFFIXES` | rows — grounded by MEASURING them, a different and stronger route |
| `acquire.ALLOWED_SUFFIXES` / `_DOCUMENT_TYPE_SUFFIX` | what the downloader accepts / content-type -> extension |
| `boundaries.SCRIPT_SUFFIXES`, `agent_loop._QUERYABLE_SUFFIXES`, `_SKIPPED_FOR_REPLAY`, `acquire._ARTIFACT_*` | five more genuinely separate questions |

**So the census answer to "why does every caller keep its own copy" is not
laziness.** Four of the five copies restate a question `extract` already
answers, and the fifth — the one that caused this — exists because
**`extract` had no answer at all for the plain-text case.** A caller invents a
private list exactly when the module that owns the question is silent. That is
the general rule this round is built on, and it is why the fix is not a tuple
edit.

---

## 2. THE STRUCTURAL FIX

`extract` is the module that DECIDES what `read_document` opens, because it
holds the dispatch. So `extract` is made to state all three facts, each named
by the question it answers, and the two lists in `affordances` are made to
DERIVE:

```python
# extract.py
EXTRACTED_SUFFIXES = PDF + IMAGE + DOCX + XLSX   # text has to be RECOVERED
TEXT_SUFFIXES      = (".md", ".markdown", ".txt", ".rst")   # the text IS the file
SUPPORTED_SUFFIXES = EXTRACTED_SUFFIXES + TEXT_SUFFIXES     # what read_document opens

# affordances.py
_TEXT_DOC_SUFFIXES = _extract.TEXT_SUFFIXES        # was a literal tuple
_documents(...)    keys on EXTRACTED_SUFFIXES      # was SUPPORTED_SUFFIXES
```

Three statements, not one, **because the three questions are genuinely
different** and the audit told me to say so rather than flatten them:

* `EXTRACTED_SUFFIXES` is the set that carries an OCR confidence, a page
  count that had to be worked out, and a table that had to be recovered.
  `_documents`' whole offer is about those properties; none of them is true
  of a README, so that offer must NOT widen.
* `TEXT_SUFFIXES` is the set `_text_documents` names. It is now the same
  object, not an equal one — `test_the_offer_reads_its_suffixes_from_the_
  module_that_owns_them` asserts `is`, because equality passes on a retyped
  copy that happens to agree today, which is exactly the state this was found
  in.
* `SUPPORTED_SUFFIXES` is the union and the one answer to the one question.
  The refusal message is generated from it, so a suffix becoming readable
  stops being advertised as unreadable in the same edit.

The two offers stay two offers and are now **disjoint** (asserted), so a `.md`
is named once, under the heading that describes it.

### The reader: identity, held to the full contract

`_extract_text` is ~25 lines and does no parsing, because there is nothing to
parse. What it is not allowed to do is get the contract wrong:

```
ok True · kind 'md' · method 'text-layer' · confidence 0.99
pageCount 1 · pagesRead 1 · textPath <the source> · textChars 69
datasetPath '' · tableCount 0 · pageOffsets {1: 0} · error ''
```

* **`method` is never `unread` on a success.** `unread` is this module's word
  for *its content is unknown*; a successful read reporting it is the
  silent-blank lie in the field that names it.
* **One page, and it is not a guess** — the same thing `_extract_docx` says
  about a `.docx` and for the same reason. Inventing a page every N characters
  would put a page number on a figure the file does not have.
* **`TEXT_LAYER_CONFIDENCE`, the module's own constant.** Not 1.0, for the
  same reason a PDF's text layer is not 1.0: the constant means "read, not
  recognised", and a second number would be a second definition of it.
* **Newlines normalised.** Every other reader emits `\n`-joined text; a CRLF
  file must not slice its 1,200-character preview differently.

### `textPath` is the SOURCE, and that is not a shortcut

`to_text_file` writes `<stem>-text.txt` beside an extracted document. For a
document that IS text, that copy is not merely wasteful: **`.txt` is now itself
a document this reader opens**, so the copy would be listed as a second
document beside the original, and reading *it* would write a third. The source
already holds the full text, which is what `textPath` promises.
`test_reading_a_text_document_does_not_write_a_second_one` pins it.

Offset `{1: 0}` is exact rather than conventional: there is no page marker in
front of page 1.

### Where the reader is NAMED, and why not in `Offer.tools`

`read_document` is **not** in `_ALWAYS_REACHABLE`, so in a workspace whose only
documents are plain text it was not offered at all. Naming it in `Offer.tools`
would have been wrong: `tools` is the GATE, `build()` drops an offer whose
tools the receiver lacks, and that would delete *"WHAT THE DATA MEANS MAY BE
WRITTEN HERE"* — this offer's older and unrelated job — for any receiver
without the reader. The module docstring records that exact bug happening to
the credential line. So the clause goes in `extra`/`extra_tools`, beside the
`reproduce` clause that is already there, and is dropped **on its own**.

Rendered clause, 140 characters:

> ` read_document(path) opens one and is the only read that can be CITED: a
> figure quoted from read_file is not evidence and the gate refuses it.`

---

## 3. WHAT DID NOT CHANGE, AND THE PROOF

**`_GROUNDING_TOOLS` was not touched.** That was the named wrong branch and I
did not take it.

```
"read_file"     not in _GROUNDING_TOOLS     PASS
"write_file"    not in _GROUNDING_TOOLS     PASS
"read_document"     in _GROUNDING_TOOLS     PASS
```

`git diff` touches two files, neither of which contains `_GROUNDING_TOOLS`.
The write->read laundering hole (`write_file("n.md","r = 0.94")` then
`read_file("n.md")`) is exactly as closed as it was this morning: the fix sends
the DOCUMENT down the document route and changes nothing about what a file read
is worth.

**And being plain text is not the criterion.** Measured, all refused:

```
run.py     a source file is not a document — admitting it would certify a
           figure a run read back out of its own script
rows.csv   data is MEASURED, not read; profile_dataset grounds it properly
config.yaml / page.html / book.ipynb        refused
blank.md   0 bytes -> ok=False
whitespace.md -> ok=True, method='blank'    (read it, nothing there)
scan.md (a binary) -> refused, "does not decode as text"
```

That last one matters: `errors="replace"` never raises, so a JPEG called `.md`
would have come back as 10,240 characters of replacement glyphs **reported at
0.99 text-layer confidence**. `MAX_REPLACEMENT_RATIO = 0.02` refuses it, and
`test_a_document_of_ordinary_prose_with_an_accent_is_not_refused` proves the
guard does not fire on a real document — a guard that cries wolf is deleted by
the next person it annoys.

---

## 4. THE 54 RUNS — AND THE CORPUS THEY LIVED IN IS GONE

**Stated first, because it is the biggest limitation in this file.**
`backend/.labrynn/labrynn.db` — the 255-run, 2,813-step store BUILD_PROVENANCE
§0 read one hour ago — **no longer exists on this machine.** I searched the
whole user profile: 10,735 `.labrynn/labrynn.db` paths, every one of them a
pytest tmpdir or a builder's worktree, none with more than 78 rows in `runs`
and none with a single row in `steps`. I did not delete it and I cannot say who
did; `BUILD_HYGIENE` §493 explicitly says it deleted nothing. **S1's query
cannot be re-run, by me or by anyone, and that is not a thing I can fix.**

So I measured the **population those runs read**, which is still on disk, and
which is a per-FILE and per-PROJECT question rather than a per-step one — and
routing is a per-file question, so this is the right denominator anyway.

### The population is the same one

`workspace/`, 680 project directories, `.md` files by name:

```
manual.md            180 projects
payments-readme.md   179 projects     <- the two DABstep documents
codebook.md           20 projects
paper.md               1 project      <- BUILD_ROUTING's reproduction case
r7_repro.md, repro.md, worklog.md, lineage.md, ok_report.md   1 each
                                       9 distinct names, 386 files, 205 projects
```

These are the workspaces of the runs S1 counted. 21% of 255 is 54; 205 of 680
project directories is 30%, and the gap is that many projects hold a document
and never got a run.

### Before and after, same script, two trees

`scratchpad/measure_route.py`, run against the **detached worktree at
`547a92f`** and then against the working tree, both with `WORKSPACE_ROOT`
pointed at the same real workspace:

| | `547a92f` | working tree |
|---|---|---|
| `.md` documents `read_document` can open | **0 / 386** | **386 / 386** |
| ...method reported | `unread` x386 | `text-layer` x386 |
| projects rendering the plain-text offer | 204 / 205 | 204 / 205 |
| **...whose block names `read_document(`** | **2** | **205** |
| affordance block, median chars | 910 | 1,024 |

The 2 in the baseline are projects that also hold a PDF, so `_documents`
named the reader for the PDF's sake; the `.md` beside it was still routed to
`read_file`. The 205th after the fix is a project with a `.md` and no dataset
— `_text_documents` is gated on `has_data`, so its plain-text offer does not
render, and its reader comes from a PDF (see §7).

**So: 386 of 386 documents, and 204 of the 205 projects that hold one, now
route to the grounding tool. Against S1's 54, that is all of them** — the 54
runs read `manual.md`, `payments-readme.md`, `codebook.md` or `paper.md`, and
every one of those four names is in the 386.

### What that does NOT mean, measured

Routing to the grounding tool is not the same as every figure entering the
ledger. The evidence content is the step's OBSERVATION, whose document text is
`summarise_for_context`'s **1,200-character preview**. Measured over the same
386 files with `reproduce.reported_values`:

```
documents with >=1 reported figure inside the preview   204
documents whose figures are ALL past it                   2
documents with no reported figure                       180
individual figures: 2,593 inside the preview / 13,701 past it
```

So essentially every document now puts *something* citable in the ledger, and
**84% of individual figures still do not reach it.** That ceiling is
`read_document`'s, not this change's — a PDF's figures on page 9 have always
had it, and BUILD_PROVENANCE §3's worked example is a figure that happened to
be in the preview. Naming it is the honest thing; raising it is a change to
what every document costs the prompt, which is a separate decision with its own
evidence round.

---

## 5. GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

Not water-pressure/photometry (S1), not bicycle/vineyard (R1), not
cold-chain/library (B2).

```
KILN     glaze-shop / firing_schedule.md
         "Cone 6 oxidation. Hold the bisque soak at 1180 C for 40 minutes."
         Table 1: measured shrinkage | body | shrinkage_pct | stoneware | 12.4 |
         data/rows.csv: body,shrinkage_pct

APIARY   orchard-hives / yield_note.md
         "Second super, buckwheat flow. Uncapped at 18 percent moisture."
         Table 1: measured harvest | colony | harvest_kg | hive-three | 11.4 |
         data/rows.csv: colony,harvest_kg
```

Same operation, no shared noun, unit, verb of art or file name — and
`test_the_two_domains_share_no_vocabulary` checks that mechanically rather than
on my say-so, allowing only the sentence frame (`measured`, `table`, `second`,
`note`).

Both assert the pair that IS the bug: the block **names the document** and
**names `read_document`**, and `read_document` **actually opens it** and puts
the domain's figure in the summary. Either half alone was already true before.

**Run against the baseline worktree, both domains fail identically; against the
working tree, both pass identically.** A pass on one and a fail on the other
would have meant the harness learned a domain.

---

## 6. VERIFICATION, NAMING THE CODE THAT RAN

Working tree, `backend/.venv/Scripts/python.exe`, parent commit `547a92f`.

```
tests/test_a_plain_text_document_reaches_the_document_route.py   40 passed
GATE 1  tests/test_no_benchmark_vocabulary_reaches_the_model.py   7 passed
tests/test_affordances.py + test_extract.py
      + test_reproduction_routing.py                    137 passed, 1 xfailed
full suite                                              (see the tail of this file)
```

**The mutant is the baseline itself.** The new file copied into the detached
`547a92f` worktree and run there: **24 failed, 12 passed** — including both
Gate 2 domains, the identity assertion, the union assertion, every contract
field and the mis-named-binary guard. A test file that passes on the tree it
was written to fix is decoration; this one does not.

Line delta: **+186 / -20 across two files, of which 73 added lines are code**
and the rest is the argument. New test file 343 lines.

Gate 1 note: the tokens this round introduces — `firing_schedule`, `kiln`,
`apiary`, `shrinkage`, `harvest` — are test fixtures in `tests/`, not strings
that reach a model, and every token added to `app/` (`TEXT_SUFFIXES`,
`EXTRACTED_SUFFIXES`, `read_document`, `markdown`) is ordinary English a
general codebase can hold. The tripwire's own criterion.

---

## 7. WHAT STILL CANNOT BE READ, AND WHAT IS STILL WRONG

**1. `sources.READABLE_SUFFIXES` is now PROVABLY stale, and it is not my
file.** Measured after the change:

```
sources.READABLE_SUFFIXES minus DATA_SUFFIXES   11 document suffixes
missing versus extract.SUPPORTED_SUFFIXES       ['.markdown', '.md', '.rst', '.txt']
```

Consequence: a `.md` is not listed as a referenceable SOURCE in the UI and
`@paper.md` does not resolve. That is the status quo, not a regression — but
the census's whole point is that the copy is what makes a change here need an
edit over there, and the copy is still there, twice (`READABLE_SUFFIXES` and
the `_MENTION` regex, in one file). The one-line fix is to derive both from
`extract.SUPPORTED_SUFFIXES`; whether a prose document should be
`@`-mentionable is a product decision I was not asked to make.

**2. The capability's own prose still says "PDF/DOCX/XLSX/scan"** —
`capabilities.py:3602`, and it is the copy the MODEL reads. It is now wrong by
four suffixes. `capabilities.py` is not in my scope.

**3. `_text_documents` is gated on `has_data`.** A workspace holding a paper
and no dataset yet gets no plain-text offer at all, so `read_document` stays
unreachable there — measured: 1 of the 205. `_documents` has no such gate, so a
`paper.pdf` in the same empty workspace IS offered. The asymmetry is real; the
gate's stated reason (not competing with the acquisition block) is also real.
Not changed, because that is a routing decision with its own evidence.

**4. 84% of individual figures still never reach the ledger** (§4). The
document is routed; its page 9 is not.

**5. `EXTERNAL_SOURCE` still collapses three things** — BUILD_PROVENANCE §7.6.
A README the user wrote and a published paper now ground identically, and this
change makes that collapse LOUDER because plain text is where the user's own
notes live. A note the run's own author wrote is not a publisher's claim, and
nothing here distinguishes them.

**6. A markdown TABLE is not a table.** `_extract_docx` walks `<w:tbl>` and
produces `Table` objects, so a docx's results table becomes a CSV the profiler
can measure. A pipe table in a `.md` does not — `tableCount` is 0 and
`datasetPath` is "". The identity function was what I was asked for and it is
the right first step; parsing pipe tables through the existing
`_table_from_grid` is the obvious next one, and it is the route by which a
paper's results become MEASURED rather than merely quoted.

**7. Encoding is UTF-8 or nothing.** A legacy cp1252 document with enough
accented characters trips `MAX_REPLACEMENT_RATIO` and is refused. Refusing is
the right direction to be wrong in; a fallback decode is a small later change.

---

## 8. TWO BEHAVIOUR CHANGES THAT REACH FILES I DID NOT TOUCH — DECLARED

Both come from `agent_loop.py` **importing** a constant I widened. No line of
`agent_loop.py` or `run_graph.py` was edited; BUILDER-S2 holds both.

**8a. `_unadjudicated_reproduction` (agent_loop.py:8786)** lists the
workspace's documents from `SUPPORTED_SUFFIXES`, so its document set is no
longer empty in the 205 `.md` projects. It fires only when the ANSWER contains
two or more comparison words AND no claims are registered, and it bounces once.
This is a widening in the gate's own direction: a run comparing figures to a
`paper.md` previously escaped it entirely, which is the R3 case.

**8b. `_invented_formula` (agent_loop.py:8680)** imports
`_TEXT_DOC_SUFFIXES`, which is now `extract.TEXT_SUFFIXES` — same four
suffixes, reordered. Its `opened` set already counts `read_document` alongside
`read_file`, so a run that follows the new route still clears the gate. **No
change needed in S2's file, checked by reading it.**

`api/datasets.py` also changes: a `.md` upload now goes down the document path
and returns a document profile instead of failing to parse as a dataset. That
is the route working as designed.

---

## 9. THE RULE THIS ROUND ADDS

**A list appears in a second place when the module that owns the question has
no answer for the case.** Four of the five copies in §1 restate an answer
`extract` already gives, and are ordinary duplication. The fifth — the one that
cost 54 runs their grounding — is different in kind: it was not a copy of the
truth, it was a **private answer to a question the truth had never been asked.**
Deduplicating the first four would not have prevented this. Noticing that
`affordances` was answering `extract`'s question would have.

The mechanical form, which is in the test file rather than in this ledger:
**every suffix an offer NAMES must be one the tool that offer NAMES can open**,
parametrised over the offer's own list, so a fourth copy fails on arrival.
