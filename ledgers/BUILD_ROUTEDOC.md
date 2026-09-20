# BUILD_ROUTEDOC.md — BUILDER-D1: a document is evidence because of what it IS

Action: **patch engine** (`agent_loop`). Base commit **`29f835e`**.
Baseline `git worktree add --detach 29f835e` at
`%TEMP%\labrynn-base-d1` — every "before" number below was produced by
EXECUTING a script against THAT tree, never by reading a diff. Removed at the
end.

Files touched by me: `app/engines/agent_loop.py` (**+98 / −3, three hunks**),
`tests/test_a_document_read_is_citable_whichever_door_opened_it.py` (new),
`ledgers/ARCH.md` (Gate 3, written before the code).

**`extract.py` and `affordances.py` were NOT touched** — `TEXT_SUFFIXES` is
consumed, never redefined. **`_GROUNDING_TOOLS` was NOT touched.**

**THE SHARED TREE HAS THREE BUILDERS IN IT.** Standing Order 4, applied
honestly: `git status` during my work showed `antihallucination.py` (D2),
`objective.py` and `retriever.py` (D3 and another) also modified. So "working
tree" in every measurement below means *my agent_loop change PLUS their
in-flight edits*, and "baseline" means `29f835e`. Where that matters — the
gate's refusal distribution — it is called out rather than papered over.

---

## 0. THE DEFECT IN ONE PAIR OF FACTS

```
step 0  search_files  "certified.*total throughput.*2024"
        133 files scanned -> 1 match -> docs/appendix_g_reconciliation.md:5
step 1  read_file     docs/appendix_g_reconciliation.md
        observation CONTAINS "Certified total throughput for 2024: 18,437 units."
ANSWER  "I could not determine the certified total throughput for 2024."
        evidence_count 0 · gate_refusals 1 · stopped ungrounded
```

It found the right number, in the right file, and abstained. The whole cause:

```
read_document   in _GROUNDING_TOOLS   (EXTERNAL_SOURCE)  and .md IS in extract.SUPPORTED_SUFFIXES
read_file       NOT in _GROUNDING_TOOLS
```

`BUILD_TEXTDOC` had already spent 140 preamble characters saying
*"read_document(path) ... is the only read that can be CITED"*. **The model
read that and chose `read_file` anyway.** Advice has failed here seven times,
so this round is harness-side only: nothing was added to `SYSTEM_RULES`, to the
enum, or to the wire schema.

---

## 1. THE MECHANISM, AND WHY THE OTHERS LOSE

**Chosen: POST-HOC PROMOTION.** The CALL is left exactly as it is — same tool,
same arguments, same bytes, same observation, `offset` paging intact — and only
its **WORTH** is decided afterwards, by WHAT WAS READ rather than by WHICH DOOR
read it. Three hunks:

```python
# 1. the predicate, beside _GROUNDING_TOOLS, keyed on extract's own tuple
def _document_read_kind(tool, path) -> Optional[EvidenceKind]:
    if tool != "read_file" or _EXTERNAL_SOURCE_KIND is None: return None
    suffix = pathlib.PurePath(str(path or "")).suffix.lower()
    from app.engines.extract import TEXT_SUFFIXES
    return _EXTERNAL_SOURCE_KIND if suffix in TEXT_SUFFIXES else None

# 2. at the ledger gate, replacing `if ok and tool in _GROUNDING_TOOLS:`
_grounds_as = _GROUNDING_TOOLS.get(tool)
if ok and _grounds_as is None and not _tainted_source:
    _grounds_as = _document_read_kind(tool, action.get("path"))
if ok and _grounds_as is not None:

# 3. the admit branch reads `_grounds_as`, and only the promoted door explains
#    itself (_DOCUMENT_READ_NOTE, to history, on that turn only)
```

### Why the ALIAS loses — measured, not argued

The brief's first candidate was a `_FINISH_ALIASES`-shaped rewrite of
`read_file` → `read_document` before any gate looks at the action. I measured
it before picking, and it loses twice on facts the design could not have been
guessed from.

**(a) It is a door that leads to itself.** `extract.read_document` on a text
document returns `textPath == THE SOURCE` — BUILD_TEXTDOC §2 made that
deliberate, because writing a `-text.txt` copy of a `.txt` would list a second
document beside the first. Measured, `os.path.abspath(textPath) ==
os.path.abspath(source)` → **True**. And the `read_document` branch of
`_execute` then emits, verbatim:

```
THE TEXT ITSELF is NOT above - it is written to docs/appendix_g_reconciliation.md
(357 characters...). To read what it SAYS ... emit:
{"tool": "read_file", "path": "docs/appendix_g_reconciliation.md"}
```

That is **the exact call an alias rewrites back into `read_document`.** The
harness would instruct the model to make the call it had just rewritten, on the
same path, forever.

**(b) It would bank evidence that omits the answer.** `read_document`'s
observation is metadata plus a preview; `read_file`'s is the text.

| document | `read_document` obs | contains the figure | `read_file` obs | contains the figure |
|---|---|---|---|---|
| the field's 357-char appendix | 1,840 chars | **yes** | 358 chars | yes |
| a 3,527-char note, figure at the end | 2,612 chars | **NO** | 3,528 chars | **yes** |

The field case is the lucky one. `BUILD_TEXTDOC` §4 already measured the
general shape: **2,593 figures inside the preview, 13,701 past it — 84% of
figures would have been promoted into a ledger entry that does not contain
them.** Promotion carries the observation the model was actually handed, so it
grounds what the run actually read.

**(c) It breaks paging.** `read_document` takes no `offset`. Rewriting the call
turns every page of a long document into the same preview — this codebase has
already measured that failure as `[5828, 5828, 5828]` across a 25,800-character
file. Promotion changes no argument, and
`test_an_offset_read_still_pages_and_still_counts` pins it.

**Why REFUSE-AND-NAME loses:** the brief called it worse itself, and the
recovery map agrees — it costs a turn and the model does not always take a
named fact. It also forbids a real move: `read_file` is how the agent pages a
long document, and refusing that read to send it to a reader with no `offset`
removes the capability instead of grounding it.

**Why this is not "read_file became a grounding tool":** what is admitted is
the SUBJECT, not the door. The four suffixes in `extract.TEXT_SUFFIXES` are
already `EXTERNAL_SOURCE` when `read_document` opens them; the bytes are
identical whichever door fetched them, so their worth cannot depend on the
model's choice of door. `"read_file" not in _GROUNDING_TOOLS` and
`"read_file" not in _LOCAL_GROUNDING` are both still true and both asserted.

---

## 2. A `.py`, A `.csv` AND A `.json` ARE BYTE-IDENTICAL — PROVED, NOT ASSERTED

`scratchpad/identical.py` drives the real loop over twelve files and prints a
digest of **everything the loop records** for the `read_file` step: `ok`,
`error_class`, `sha256(observation)`, `len(observation)`, `grounding_kind`,
ledger size, `has_grounding`, `step.produced`. Run in the baseline worktree and
in the working tree, same venv.

```
$ diff <(head -10 work.txt) <(head -10 base.txt)
NON-DOCUMENT READS: IDENTICAL (diff empty, 10 cases)
```

The ten: `analysis.py`, `rows.csv`, `config.json`, `settings.yaml`,
`page.html`, `book.ipynb`, `rows.tsv`, `dump.log`, `README` (no suffix at all),
`query.sql`. Every one of them holds the figure **18437** and every one of them
still grounds nothing:

```
{"file": "analysis.py",  "ok": true, "observation_sha": "7e5d45a230cb35db",
 "grounding_kind": null, "ledger_items": 0, "has_grounding": false}   <- both trees
{"file": "rows.csv",     "ok": true, "observation_sha": "dd764cbea01edfc6",
 "grounding_kind": null, "ledger_items": 0, "has_grounding": false}   <- both trees
{"file": "config.json",  "ok": true, "observation_sha": "10f711764d90956a",
 "grounding_kind": null, "ledger_items": 0, "has_grounding": false}   <- both trees
```

And the contrast row, which is the whole change in one line — **the observation
sha is the same in both trees; only the worth moved**:

```
baseline  {"file": "note.md", "observation_sha": "670404889411b1a6",
           "grounding_kind": null,              "ledger_items": 0}
working   {"file": "note.md", "observation_sha": "670404889411b1a6",
           "grounding_kind": "external_source", "ledger_items": 1}
```

`.pdf`, `.xlsx`, `.zip`, `.pkl` are refused too, and deliberately: `read_file`
on a PDF hands the model bytes nobody decoded, and promoting that would certify
mojibake. The predicate keys on `TEXT_SUFFIXES`, never on `SUPPORTED_SUFFIXES`.

---

## 3. THE FIELD CASE

### 3a. The route the field run took: it GROUNDS now

Three live re-runs (below) took three different routes and none of them called
`read_file`, which is the measured 47% step spread and not a result. `LOOP.md`
forbids claiming an improvement from a re-run anyway. So the route the field
run ACTUALLY TOOK was replayed deterministically over the **real 133-document
corpus** — real tools, real ledger, real gate, only the model scripted —
in both trees (`scratchpad/d1_field_replay.py`):

```
                          BASELINE 29f835e            WORKING TREE
corpus documents          133                         133
step 1 read_file          grounding_kind None         grounding_kind external_source
ledger items              0  []                       1  ['external_source']
has_grounding             False                       True
reports_anything          False                       True
stopped_reason            model_unavailable           finished
gate safe / certifiable   False / False               True / True
blocking verdicts         2                           0
  "2024"                  ungrounded  (blocks)        grounded   provenance reported
  "18,437"                ungrounded  (blocks)        grounded   provenance reported
```

On the baseline the finish is REFUSED twice and the run dies with the answer in
its hand. On the working tree the identical three actions produce a `finished`
run whose certified figure is **18,437, provenance `reported`**. The case the
fix was written for is closed for the route that produced it.

### 3b. Three LIVE re-runs still abstain, and the reason is NOT this change

Named, because a fix that hides its own remaining failure is worse than one
that reports it. `scripts/benchmarks/field_run.py`, own project each,
`openrouter/openai/gpt-oss-120b`:

| run | steps | route | answer |
|---|---|---|---|
| `t4d1`  | 3 | search_files → list_files → search_files | "…cannot be grounded by a supported measurement tool." |
| `t4d1r2`| 1 | run_python (a grep written in Python) | "…no supported method to extract and ground that number." |
| `t4d1r3`| 2 | profile_dataset(docs/) ✗ → search_files | "…cannot be grounded by a supported measurement tool." |

**Not one of them read a file.** The promotion was never reached, so these runs
measure something else, and I measured what:

```
affordances.build(<the 133-document corpus>, dataset_path="")   1,065 chars
  names read_document : True
  names read_file     : False
  names any .md file  : False
  opening line        : "THERE IS NO DATASET HERE. Nothing can be measured,
                         profiled, tested or modelled until data arrives"
  read_document line  : "the material is already here - It is not rows: a PDF,
                         a scan, a DOCX or an XLSX, read with its OCR confidence"
```

A workspace holding 133 markdown documents is described to the model as
**empty**, and the one reader that could open them is advertised for formats it
does not contain. `_text_documents` — the offer that would have named them —
is gated on `has_data`, which `BUILD_TEXTDOC` §7.3 already logged as open and
measured at 1 of 205 projects; this corpus is the 2nd. `_documents` keys on
`EXTRACTED_SUFFIXES`, correctly, so it says nothing either.

The model's own words — *"no supported method to extract and ground that
number"* — are a faithful reading of the block it was given. **That is an
`affordances.py` defect and `affordances.py` is READ-ONLY this round.** It is
the next lever and it is a one-line gate, not a design question.

**And one sentence in that file is now FALSE.** `_text_documents` renders
*"a figure quoted from read_file is not evidence and the gate refuses it."*
After this change that is wrong for a `.md`, `.txt`, `.rst` or `.markdown`.
It must be corrected by whoever owns that file; a harness that lies about its
own rule will steer runs into exactly the abstention above.

---

## 4. THE PREAMBLE — +0, MEASURED THROUGH THE REAL FIXTURE

Measured with `tests/test_prompt_compression`'s own `alpha_reachable` fixture,
imported and driven by pytest, **not** a hand-built stand-in — that
substitution is what produced this project's bogus 9,044 figure.

```
BASELINE 29f835e   ALPHA PREAMBLE = 9244  CEILING = 9280  HEADROOM = 36  ENUM = 31
WORKING TREE       ALPHA PREAMBLE = 9244  CEILING = 9280  HEADROOM = 36  ENUM = 31
```

An alias is free and a new tool is not (+94 on every turn, because
`reachable_tools` narrows what is DESCRIBED and the enum is untouched by
compression). This adds no enum member, no `SYSTEM_RULES` sentence and no wire
schema property, and `test_the_preamble_did_not_move` asserts **equality**
rather than the ceiling — 36 tokens of headroom means a ceiling assertion would
pass on a +35 regression.

The one string this round adds to the prompt, `_DOCUMENT_READ_NOTE`, is 318
characters that reach **history**, on a turn that read a document, and nothing
otherwise. It is a fact about the call that returned, not advice about the next
one — which is the distinction the six failed prompt rounds did not have.

---

## 5. REPORTED, NOT MEASURED

`EvidenceKind.EXTERNAL_SOURCE`, which is exactly what `read_document` records
and exactly what `antihallucination.REPORTED_KINDS` contains. Measured end to
end in §3a: the gate returns `provenance: "reported"` for both figures.
`test_a_routed_document_is_REPORTED_and_never_MEASURED` asserts the ledger
holds `{EXTERNAL_SOURCE}` and nothing else, that the set is inside
`REPORTED_KINDS`, and that the verdict's provenance is `reported`.

`BUILD_PROVENANCE` measured 54 of 255 runs reading a `.md` through `read_file`.
Those runs' figures now enter the ledger as *reported*. **None of them becomes
*measured*** — nothing in this change can put a document's number in the
measured pool, `_provenance_of` reads the kind, and a run that quotes a paper
still says so.

---

## 6. THE GATE'S REFUSAL DISTRIBUTION

**I did not touch anything the gate reads.** My diff is three hunks in
`agent_loop.py`; the gate is `antihallucination.py`, and my name is not on it.

The double-judge was run anyway, and it caught something worth stating: the
shared tree's `antihallucination.py` is **NOT** byte-identical to `29f835e` —
**that is BUILDER-D2's in-flight edit, not mine.** So the paired judgement
below is a joint result about the tree as it stands, which is the more useful
one:

```
antihallucination.py  working  a2fc57116b650db0fc4a4f7d4136d75a...
antihallucination.py  baseline 01e4b70122f5e10a82b65e94a4ccc624...
IDENTICAL FILE: False        <- D2's change, declared

Both modules loaded into ONE process; 21 evidence-kind pairs x 6 ledger
contents x 10 answers, every case judged twice, comparing safe / certifiable /
vacuous / blocking_count / claims_checked and every verdict's
(kind, text, verdict, provenance, blocks):

PAIRED JUDGEMENTS:            1260      (bar: 1,190)
VERDICT-LEVEL DIFFERENCES:       0
```

What this round changes is not how the gate judges a ledger — it is what is IN
the ledger, and §2 is the measurement of exactly which reads now put something
there and which put nothing.

---

## 7. GATE 2 — TWO DOMAINS SHARING NO VOCABULARY

**DESALINATION** and **FALCONRY**. Not water-pressure/photometry,
bicycle/vineyard, cold-chain/library, orchard/kiln, apiary/pipe-organ,
oyster-hatchery/stained-glass, lighthouse/taxidermy, marble-quarry/perfumery,
or any other pair on the spent list.

```
DESALINATION  rack_commissioning.md  "**Certified permeate flux: 18,437 litres
                                      per hour.**"
              rack.py                "FLUX = 18437"
              claim: "The membrane rack delivers 18,437 litres per hour of permeate."

FALCONRY      mews_weighing.md       "**Certified flying weight: 1,062 grams.**"
              mews.py                "WEIGHT = 1062"
              claim: "The bird flies at 1,062 grams."
```

Both assert **both halves**, because either half alone was already true before:
the DOCUMENT read grounds as `EXTERNAL_SOURCE` with `provenance: reported` and
the run files `finished`; the SCRIPT read, carrying the same figure through the
same door on the same turn, grounds nothing and the run does not finish.

`test_the_two_domains_share_no_vocabulary` checks the disjointness
mechanically rather than on my say-so, allowing only the sentence frame.

**Against the baseline worktree both domains fail identically; against the
working tree both pass identically.** A pass on one and a fail on the other
would have meant the harness learned a domain.

---

## 8. VERIFICATION, NAMING THE CODE THAT RAN

Working tree (parent `29f835e`, plus D2/D3's in-flight edits),
`backend/.venv/Scripts/python.exe`.

```
tests/test_a_document_read_is_citable_whichever_door_opened_it.py   33 passed
GATE 1  tests/test_no_benchmark_vocabulary_reaches_the_model.py      7 passed
test_a_plain_text_document_reaches_the_document_route.py
  + test_prompt_compression.py
  + test_a_run_that_observed_nothing_is_not_offered...
  + test_a_citation_names_the_observation_that_carries_the_figure.py
  + test_a_grounded_figure_says_whose_figure_it_is.py     125 passed, 1 failed
      the 1 = test_every_schema_property_survives_compression, a DECLARED
      pre-existing red, red on the baseline worktree too

FULL SUITE   9 failed, 7,258 passed, 7 xfailed   (43m 23s)
```

Eight of the nine are the declared pre-existing reds, and I ran their four
files on their own first so the classification is not a guess:
`test_integration_wiring` (2), `test_promoted_tools_replay` (4),
`test_prompt_compression::test_every_schema_property_survives_compression`
(1), `test_source_nodes` (1) — **7 failed, 61 passed** in that targeted run,
exactly the declared set.

**The ninth is not mine and the proof is two facts.**
`test_reachability::test_no_new_engine_module_becomes_unreachable` failed with
`engine module(s) nothing imports: ['families', 'formalize']`. `git status`
shows `app/engines/families.py` and `app/engines/formalize.py` as UNTRACKED
files from another builder; my diff adds no module. Re-run on its own after
they wired them up: **1 passed in 90s.** A 43-minute suite over a tree three
builders are writing to catches their intermediate states, which is a fact
about the tree and not about this change.

**THE MUTANT IS THE BASELINE.** The new file copied into the detached
`29f835e` worktree (with a documented 2-line shim so the module imports at all
— the baseline has neither new name, and a collection error proves nothing
about behaviour): **10 failed, 23 passed.** The 10 are every route assertion —
all four `TEXT_SUFFIXES`, the admitted document, REPORTED provenance, the
offset page, and both Gate 2 domains. The 23 that pass are the CONSTRAINT
tests, which must pass on both trees and do. A test file that passes on the
tree it was written to fix is decoration.

Gate 1 note: the tokens this round introduces into `app/` are `read_file`,
`TEXT_SUFFIXES`, `EXTERNAL_SOURCE`, `document` — ordinary English a general
codebase can hold, which is the tripwire's own criterion. `desalination`,
`permeate`, `falconry`, `mews` are test fixtures in `tests/` and reach no
model.

**THE STORE.** I did not repoint `WORKSPACE_ROOT` for the three live field
runs, so they wrote rows, and here is the count I measured rather than one I
inherited — `%LOCALAPPDATA%\Labrynn\state\labrynn.db`, which is where
`config.state_root()` actually points (**not** `backend/.labrynn`, which does
not exist):

```
before   runs 95   steps 16   run_nodes 1564   run_edges 2139
after    runs 98   steps 16   run_nodes 1592   run_edges 2164
```

Three runs, 28 nodes. Every replay and every probe used a tmpdir
`WORKSPACE_ROOT` and added nothing. Artifacts left behind:
`scripts/benchmarks/field_t4d1{,r2,r3}_run.json`, projects
`workspace/field-t4-d1{,r2,r3}`.

---

## 9. WHAT STILL REACHES THE GATE UNCITABLE

**1. `search_files` — and in the field run it held the answer.** The grep
printed `docs/appendix_g_reconciliation.md:5 "Certified total throughput for
2024: 18,437 units."` and grounds nothing. Two of my three live re-runs ended
holding that line. It is deliberately NOT promoted here: the regex is the
MODEL's, matched against a corpus of the model's choosing, returning the line
the model went looking for — structurally closer to `read_page` (whose
exclusion has a paragraph of its own) than to a document read. Admitting it is
a real decision with its own evidence round, and
`test_a_search_result_is_still_not_evidence` pins the current answer so the
change has to be deliberate.

**2. A document the RUN wrote.** By design — declined, not refused, so a run
re-reading its own worklog gets no new accusation. What that costs: a run that
legitimately transcribes a source into a `.md` and reads it back grounds
nothing. The honest route is `read_document` on the original, or the replay
tier.

**3. Everything past `MAX_OBSERVATION_CHARS`.** The evidence content is the
step's observation, so a 200 KB document contributes only what `read_file`
returned for that call. Better than `read_document`'s 1,200-character preview
by a wide margin (§1b), but a figure on the un-paged part of a long document is
still outside the ledger. This is `BUILD_TEXTDOC` §4's ceiling, moved, not
removed.

**3b. WHAT DOES NOT NEED FIXING, checked rather than assumed.**
`store.grounding_kind_of` READS `step.grounding_kind` before falling back to
the tool table — its docstring says so and names the `run_python` case it was
written for — so a promoted read persists to SQLite, the HTTP layer and the UI
as `external_source` with no edit in `store.py` or `api/`. Two derivations of
one fact would have been the defect; there is only one.

**4. `_partial_answer` will not quote a promoted read.** It selects on
`s.tool in _GROUNDING_TOOLS` and the comment says explicitly that it does so
"rather than on `grounding_kind`" — to keep `run_python`'s stdout out. A
promoted `read_file` is therefore in the LEDGER but not in the PARTIAL. That
fails safe and I left it: widening it needs a second set or a
`grounding_kind`-plus-exclusion rule, and that is a change to what the user is
shown, not to what can be cited.

**5. `_stale_figure` tracing (`agent_loop.py:8979`) also selects on the tool
name**, so a figure that came from a promoted document read is not traced for
staleness. Same shape as 4, same reason, same fix if either is taken.

**6. A document with NO suffix.** `README`, `LICENSE`, `CHANGELOG` — measured
in §2, `grounding_kind: null`. The predicate keys on the suffix because that is
the question `extract` answers; sniffing content to decide whether a
suffix-less file is prose is a different question and a much worse guess.
`read_document` cannot open them either, so this is `extract`'s ceiling rather
than a new one.

**7. A `read_document` followed by the `read_file` it recommends now files the
document TWICE.** `read_document` on a text document returns `textPath` == the
source and tells the model to read it; both steps are now `EXTERNAL_SOURCE`.
Two overlapping rows of the same document is harmless to the gate — it is a
pool of text, not a count — but it is a symptom of that note being wrong for a
text document, which is the same `affordances`/`extract` seam as 7 below.

**8. The affordance block calls a 133-document workspace EMPTY** (§3b), and
tells the model `read_file` cannot be cited — which is now false. That is the
largest remaining hole and it is in a file this round could not touch.

---

## 10. THE RULE THIS ROUND ADDS

**When two doors return the same bytes, the harness may not price them
differently — and it must not ask the model to know which is which.**

`BUILD_TEXTDOC` made `read_document` open a `.md` and then told the model, in
the preamble, to use it. The sentence was true, correct, cheap and measured,
and the very next field run read it and did the other thing. The general form
of the failure is that **the harness kept a fact the model had to act on
instead of acting on it itself** — the same shape as `delivered()` computing
the next `offset` because the model could not do the addition, and the same
shape as `_tool_that_can_run` routing a payload rather than asking for a
correction.

The mechanical test of it, which is in the test file rather than here:
parametrise over the OWNING module's list — `extract.TEXT_SUFFIXES` — so a
suffix added there is promoted without an edit here, and a fifth private copy
of that list fails on arrival.
