# BUILD_ARTIFACTS.md — the Artifact Registry

BUILDER-5. Base commit **`e3feaa3`**. Shared worktree, three other builders in
it; baselines taken in a detached worktree, never by reverting the shared tree.
**No `git stash`, `git checkout --` or `git restore` was run at any point.**

This extends BUILDER-1's run graph (`3717315`). It does not rebuild it.

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written before `run_graph.py` was opened for editing, and not edited afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Three reports. None contains a benchmark noun, and the first one is **already
on file in FIELD.md as a measurement**, not as a hypothesis.

**The person who reran the same job three times.** Three pipeline runs, three
hashed `pipeline_runs` rows, and one file on disk. `agg_region.csv` held only
the last run's aggregate; the first two were gone. BUILDER-1 answered half of
this yesterday — writing a path twice now mints a second content-addressed node
and a `supersedes` edge, so the *loss is visible*. It is still a loss. She files
the follow-up: **"you now tell me exactly which content you destroyed, and you
still cannot give it back."** A registry that can name three versions and
produce one is a better obituary, not a fix.

**The reviewer holding a table.** Four months on, someone opens
`derived/quiet_by_station.csv` and asks the only question anyone ever asks of a
derived table: *where did this come from, what made it, from what, and is this
still the version the conclusion was written against.* Today that is four Python
functions with no caller, and three of the four facts she needs — what KIND of
artifact this is, whether the bytes on disk are still the recorded bytes, and
where the superseded bytes went — are not recorded at all.

**The analyst who edited a CSV by hand.** Between the run finishing and the
review, someone opens the output in Excel, fixes a typo and saves. The path is
still tracked. The node is still there. The bytes are **not the bytes any run
produced**, and nothing anywhere says so. She files: **"the record says this
file is accounted for, and it is not the file."** This is the untracked-evidence
clause in its real clothes: the dangerous case is not an unknown file, it is a
*known path holding unknown content*.

## Question 2 — what does this still REFUSE?

**It refuses to refuse a run, and that is deliberate, and it is the reason there
has to be a different refusal instead.** Last round a correct answer was thrown
away because it had been written to a `.txt`, and the fix was inverting an
allow-list to a deny-list, because **an allow-list fails closed and failing
closed IS the bug**. So nothing here blocks a step, a write or an answer. A
registry that can veto the run is a registry that will be deleted by the next
person it annoys, and then there is no registry.

What it refuses instead:

* **It refuses to certify content it has not hashed right now.** `attest()`
  returns `registered` only when the bytes **currently** at that path hash to a
  node this project recorded. Not "the path is known". Not "a node exists there".
  The hand-edited CSV above comes back `modified`, which is a different word
  from `untracked` on purpose: the first is a tracked path holding content no
  run produced, the second is a file nobody ever saw. Collapsing them is how a
  registry reports full coverage over a file it has never read.
* **It refuses to call a guess a fact.** Every type carries `typeBasis`:
  `structural` (a fact about the graph), `extension` (a guess from the name), or
  `assumed` (a guess about the world outside the registry). A consumer that
  wants only facts filters on one word.
* **It refuses to guess when it cannot.** An unmapped extension is
  `type: "unknown"`, never a default. This codebase has paid twice for
  collapsing *unknown* into a plausible value (`evidence_count = -1`,
  `costTokens = 0`) and BUILDER-1 refused it a third time yesterday.
* **It refuses to preserve silently or unboundedly.** Above the byte cap the
  node records `preserved: false, preserveSkipped: "size"`. A file whose bytes
  could not be copied says which reason. A registry that quietly keeps nothing
  is worse than one that keeps nothing loudly.
* **It refuses to serve bytes it is not sure of.** If the content store already
  holds an object at this digest whose length differs, that is a truncated
  digest collision and the write is refused as `preserveSkipped: "collision"`
  rather than deduplicated into the wrong bytes.
* **Inherited and unrelaxed:** a file that cannot be hashed gets no node at all
  (BUILDER-1), an edge with no basis is not written (`graph.Graph`), and the
  `supports` / `refutes` edges stay empty here (BUILDER-2 owns them).

**What it still admits, stated because the brief requires it** — see Part VII.
The short version: any file the registry never sees is admissible to everything,
because nothing consults the registry yet except the run record itself.

## Question 3 — would this exist if the model were better?

Yes, completely. A perfect model cannot copy bytes out of the way before a later
process overwrites them, cannot hash a file after the writing process exited,
and cannot tell you what content used to be at a path. Every line is harness:
one classification table, one content-addressed copy, and three read functions.
**No prompt text is added, no tool is registered, no engine exists that did not
exist yesterday.**

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: green
before and after (Part VI). The two Gate-2 domains are an apiary's hive-weight
log and a bus network's boarding counts, both invented here, neither any
benchmark's, and sharing no noun with each other or with BUILDER-1's two.

**Gate 2** — `tests/test_an_artifact_is_registered_not_just_written.py`,
parametrised over those two domains. Part V.

**The rule that outranks all three — frequency, measured, before capability.**
Not invoked as a pass here, because the count exists and is not 2-3 memorable
failures: FIELD.md records 3 runs → 3 records → 1 file, i.e. **a 100% loss rate
on repeated writes to a path**, which is a property of the design and not a
sample. Every run that writes an output path a second time loses the first.

---

# PART I — WHAT THIS EXTENDS, AND THE TABLE IT DID NOT CREATE

BUILDER-1 landed content-addressed file nodes the day before this. The
addressing is solved and nothing here re-solves it.

| the user's field | where it already was | what this adds |
|---|---|---|
| **path** | `Node.label` and `attrs.path` | — |
| **hash** | in the node id: `file:<path>@<sha[:12]>` | — |
| **creator** | the `produced_by` edge, file → step | surfaced as a named field by `describe`; still the edge, not a copy |
| **source inputs** | the `derived_from` edges, file → each input | same |
| **creation step** | the same `produced_by` target, plus `run_id` on the row | same |
| **type** | **nothing** | `attrs.type` + `attrs.typeBasis` |
| *(recoverability)* | **nothing** | `attrs.preserved` + a content store outside the workspace |
| *(is this still the recorded content)* | **nothing** | `attest()` |

**Five of the eight were already expressible and two of those were already
edges**, which is why there is no `artifacts` table. A second table keyed on the
same ids would be a duplicate of an identity that is already content-addressed,
and the duplicate is what drifts — this project has the receipt: `agent_loop`
and `api/workflows` both writing `steps`, in two shapes, one missing every key
the readers wanted.

So the registry is **three attributes on the node that already exists, one
directory of bytes, and four read functions.** `run_nodes` and `run_edges` are
unchanged. No migration, no new table, no new service, no new engine, no tool
registered, no prompt text.

## The one store change, and why it was not optional

`store.run_graph_nodes` now also returns `createdAt` and `seq` (the rowid).

A version history has to merge two node kinds — the same path is a `dataset`
when a run is handed it and a `file` when a run writes it — and two result sets
cannot be ordered without a key. The obvious key is the timestamp.
**`datetime('now')` has one-second granularity and two versions of a small file
are written well inside one second.** Measured on the first run of the new
suite: the tie broke on node id, which is a content hash, and it reversed the
direction of a `supersedes` assertion in BUILDER-1's existing test. The
insertion order is the real answer; it is one column and it is already the SQL
`ORDER BY`.

---

# PART II — HOW TYPE IS DETERMINED, AND WHETHER IT IS A GUESS OR A FACT

**Both, and the node records which.** `typeBasis` is one of four words and it is
the whole honesty of the feature.

## `structural` — a FACT, read off the graph

Two rules, and between them they cover the split that actually matters:

* **raw versus cleaned.** A data file the registry watched a step compute, from
  inputs it also recorded, is `cleaned_data`. A data file the run was *handed*
  is `raw_data`. Both are `.csv`; the extension cannot tell them apart and never
  could. `derived` is decided from **the step's input nodes** — the same fact
  that decides whether the step itself is a `transform` — so a file cannot be
  `cleaned_data` on a step the graph calls an ordinary `tool_call`.
* **`.pdf`.** Deliberately **absent from the extension table**, because it maps
  to three of the eight types — paper, report, a figure exported to print — and
  the name separates none of them. Resolved structurally instead: a PDF the run
  *produced* is its write-up; one it was *handed* is source literature.

## `extension` — a GUESS, from the name

`figure`, `code`, `report`, `model`, `citation`, and the data-ness of a data
file. A `.png` holding a scanned invoice is a figure to this table and a `.pkl`
holding a cached dict is a model. The table is right often enough to be useful
and wrong often enough that a consumer must be able to drop the row, which is
exactly what the basis is for.

## `assumed` — a guess about the world OUTSIDE the registry

A data file with no recorded producer is called `raw_data`, on the assumption
that nothing derived it. **The registry only sees what ran under it.** A file
some other tool computed last week is indistinguishable from a hand-collected
one, so it gets its own word, and a consumer filtering for provenance-backed raw
data can drop it.

## `none` — and the type is `unknown`

An unmapped extension is `unknown`. **Not a default.** This codebase has paid
twice for collapsing *unknown* into a plausible value — `evidence_count = -1`,
`remaining_tokens = None` — and BUILDER-1 refused it a third time yesterday with
`costTokens`. Calling a `.yaml` a report would put a guess into the one field a
consumer is meant to be able to trust.

**Attributes are written once, by the first observation** (BUILDER-1's
`save_run_graph` rule), and that turns out to matter here: a later step that
*reads* the file it produced has no structural evidence the file was derived,
and without write-once a two-step run would silently relabel its own output
`raw_data`. The node id is the content hash, so the second observation is the
same node and the first writer's type stands. Pinned by
`test_a_derived_file_is_not_downgraded_when_a_later_step_reads_it`.

---

# PART III — "PREVENT UNTRACKED FILES FROM BECOMING EVIDENCE"

The load-bearing clause, and it is two-sided.

**The obvious reading is an allow-list, and an allow-list fails closed.** Not a
hypothetical in this project: last round a correct answer was thrown away
because it had been written to a `.txt`, and the fix was inverting the
allow-list to a deny-list. Build the obvious reading and the first legitimate
run that writes somewhere unexpected loses its answer — after which the guard is
deleted by the next person it annoys, and there is no guard at all.

**So nothing here blocks anything.** `attest()` answers a question and the caller
decides. What changed is *which* question can be asked.

## The five verdicts, and why `modified` is the one that did not exist

| verdict | what it means |
|---|---|
| `registered` | the bytes **currently** at that path hash to a node a run recorded |
| `modified` | the path is tracked; **these bytes never were** |
| `superseded` | the content is recorded — but not the version the caller cited |
| `untracked` | a real file no run ever recorded |
| `missing` | nothing on disk |

**The verdict is about the bytes, not the path**, and that is the entire point. A
registry that answers "is this path known" reports full coverage over a file
somebody opened in a spreadsheet, fixed a typo in, and saved. That file is
`modified`, and it is the dangerous case: a tracked, accounted-for, cited path
holding content no run produced. `untracked` — a file nobody watched — is common
and usually fine. Collapsing the two loses the only one worth an alert.

`superseded` is the four-month-old conclusion checked against today's file. It
has been returning success for the life of the project.

## What is enforced, which is one thing

At `record_result`, every file the run read or wrote is re-attested **at the
moment the answer is formed**, and anything not `registered` lands on the output
node as `unattested: [{path, verdict, recoverable}]`. The answer is still
returned. An output overwritten while the run was still reasoning about it stops
being invisible; it does not stop being answered.

The empty list is the useful half: on a clean run it is `[]`, and that is the
positive statement — every file this answer stands on is still the content the
registry recorded.

## The contract for BUILDER-2's evidence edge — a REQUEST, not an edit

Nothing in `antihallucination.py` was touched. The shape, for MASTER to route:

* `attest(project_id, path)` is the call. A `supporting_ref` that resolves to a
  file should carry its verdict, and **`modified` is the interesting one** — a
  claim grounded in a file whose bytes no run produced is exactly the
  "untracked file became evidence" case, named.
* It must stay a **field on the verdict, never a refusal inside the ledger.** His
  measured 105-of-993 grounded verdicts with nothing to cite are the correct
  graph; a gate that started refusing on attestation would take the same shape as
  the `.txt` refusal.
* The `evidence` node id stays `EvidenceLedger.ref_for(e)` verbatim, unchanged
  from BUILDER-1's contract. Nothing here mints, slugs or renames one.

---

# PART IV — RECOVERABILITY, THE HALF THE GRAPH DID NOT FIX

Yesterday's content-addressed node made the overwrite **visible**: three runs,
three nodes, two `supersedes` edges. **The bytes were still destroyed.**
`versions_of` could name three contents and produce one.

So the bytes are copied, content-addressed, into
`state_root()/artifacts/<sha[:2]>/<sha>`.

**Outside the workspace, and that is the design, not the layout.**
`config.state_root()` exists because the database was moved out of the workspace
"to put it beyond a sandboxed script's relative reach". The same argument
decides this one harder: the whole point of preserving an artifact is that the
process about to overwrite it must not be able to reach the copy. A content
store inside the workspace is one `rm -rf derived/` away from being exactly as
lost as the thing it was protecting. Pinned by
`test_the_content_store_lives_outside_the_workspace`.

**Written once per distinct content.** The second and every later encounter of
the same bytes costs one `stat`. See Part VI.

**Three refusals, each named on the node rather than taken silently:**

* `preserveSkipped: "size"` — above `LABRYNN_ARTIFACT_MAX_BYTES` (16 MB default).
  A registry that copies every checkpoint a training loop writes is a disk bomb
  with a provenance feature attached; one that silently skips the big ones is a
  liar. The node — hash, type, lineage — is written exactly as usual; only the
  bytes are not kept, and `recoverable` is `False`.
* `preserveSkipped: "collision"` — the store already holds an object at this
  digest **whose length differs**. `sha256_file` truncates to 16 hex characters,
  so this is possible, and deduplicating into it would hand back the wrong bytes
  under a hash that promises otherwise. Refused and named.
* `preserveSkipped: "unwritable"` / `"unreadable"` — the disk said no.

And the copy goes to a side name and is renamed into place, so a crash mid-copy
cannot leave a truncated file sitting at a digest that claims to be the whole
thing.

---

# PART V — GATE 2, THE TWO-DOMAIN PROOF

`backend/tests/test_an_artifact_is_registered_not_just_written.py`.
**20 tests, 19 of them parametrised over two domains that share no vocabulary —
39 cases, all green.**

* **apiary** — hive weight logs. A run is handed `data/hive_weights.csv`,
  computes `derived/yield_by_hive.csv`, and leaves the debris a real analysis
  leaves: `figures/forage_curve.png`, `scripts/weigh_frames.py`,
  `notes/dearth_writeup.md`, `models/forager_rate.pkl`, `refs/pollination.bib`,
  `papers/pollination_survey.pdf`, and `logs/scale_serial.trace`.
* **transit** — bus boarding counts. `data/boarding_counts.csv` →
  `derived/dwell_by_stop.csv`, plus `figures/headway_spread.png`,
  `scripts/dwell_window.js`, `memo/peak_review.md`, `models/dwell_fit.joblib`,
  `refs/ridership.ris`, `papers/ridership_study.pdf`, `logs/farebox_dump.dat`.

Same semantics, not one shared noun — with each other, or with BUILDER-1's
bakery and seismic pair. Both invented here; neither is any benchmark's. **No
model is called anywhere in the file.**

## The silently-overwritten artifact, now recoverable

`test_a_silently_overwritten_artifact_is_recoverable`, both domains. Three runs
write the same derived path, exactly as FIELD.md measured:

```
versions of the path ..................... 3   (3 distinct sha256)
supersedes edges ......................... 3   (v2 over v1; v3 over both)
files on disk at that path ............... 1   holding v3 — the bug, unchanged
versions recovered byte-for-byte ......... 3   including the two that exist
                                               nowhere else on the filesystem
```

**The three contents are the same byte length**, deliberately. BUILDER-1 wrote a
`(path, mtime, size)` digest cache and deleted it again because equal-length
writes inside one timestamp tick collide on that key and the second version is
served the first version's digest. Every rewrite in this file is
length-preserving so that defect cannot come back green — and it doubles as the
adversarial case for the content store's own truncated-digest collision guard,
which compares lengths.

`test_the_first_run_can_be_recovered_after_the_file_is_deleted` covers the other
way to lose an artifact, which BUILDER-1 named as gap 8: "a deleted file's node
persists describing content that is gone." `attest` says `missing`; `restore`
produces the bytes.

## `supersedes` is newer-than, not a predecessor link

Three versions leave **three** edges, not two: v2 over v1, and v3 over both. That
is BUILDER-1's `_prior_versions` reading, found by this suite and **pinned rather
than changed** — a fan-out answers "is anything newer than the version I am
citing" in one hop, which is the question `attest(expect_sha=...)` asks. Anyone
reading the edge as a linked list will be wrong about it, so it is written down
here.

## The rest of the file, by what it refuses

| test | what would be broken without it |
|---|---|
| `..._raw_cleaned_split_is_structural_and_says_so` | the one type that is a fact reported as a guess, or vice versa |
| `..._type_read_off_the_name_is_labelled_a_guess` | five extension reads presented as structural |
| `..._pdf_is_split_structurally_because_its_name_cannot` | `.pdf` silently resolving to one of three types |
| `..._unrecognised_extension_is_unknown_and_not_a_default` | a `.trace` / `.dat` called a report |
| **`..._unrecognised_extension_is_still_fully_registered`** | **the allow-list coming back** — see below |
| `..._derived_file_is_not_downgraded_when_a_later_step_reads_it` | a run relabelling its own output raw |
| `..._hand_edited_output_is_modified_and_not_registered` | full coverage reported over content no run produced |
| `..._modified_and_untracked_are_different_words` | the only verdict worth an alert folded into the common one |
| `..._citing_an_old_version_of_a_live_path_is_superseded...` | a four-month-old citation reported as current |
| `..._answer_records_the_files_that_moved_under_it_without_refusing` | either the silence, or the refusal |
| `..._clean_run_flags_nothing` | a check that fires on normal runs, i.e. one that gets deleted |
| `..._describe_answers_where_this_table_came_from` | the user's question, unanswerable |
| `..._handed_dataset_names_no_creator_rather_than_a_wrong_one` | a provenance chain ending in a fiction |
| `..._file_over_the_cap_is_registered_but_says_it_was_not_kept` | a silent skip |
| `..._content_store_lives_outside_the_workspace` | the copy destroyable by the process it protects against |
| `..._file_that_cannot_be_hashed_gets_no_node_at_all` | BUILDER-1's refusal, relaxed |
| `..._registry_survives_the_process_that_built_it` | memoisation mistaken for persistence |

**`test_an_unrecognised_extension_is_still_fully_registered` is the one that
pins the named defect class.** A file of an unknown kind is hashed, versioned,
preserved and recoverable exactly like every other file — only its *type* is
unknown. Nothing is excluded from the registry for being unfamiliar. That is the
inverted allow-list, as a test.

And the persistence half is real persistence, not memoisation:
`test_the_registry_survives_the_process_that_built_it` clears
`store._INITIALISED`, re-enters through `init_db()` the way a fresh process
would, and asserts the whole `describe` record is identical **and** that the
superseded bytes still come back out of the content store.

---

# PART VI — HASHING COST, MEASURED

PULSE's standing envelope is that harness work stays far below the model round
trip, and the loop's measured round trip is **27 seconds a step**. The brief
says hashing must not become a per-step cost that shows up in wall clock, so it
was measured rather than asserted.

Isolated workspace and database, warm disk, 60 recorded steps per arm, this
builder's final tree.

## The primitives

| | median | max |
|---|---:|---:|
| `_digest`, 10 KB | 2.18 ms | — |
| `_digest`, 1 MB | 3.54 ms | 54 ms |
| `_digest`, 16 MB | 47.5 ms | 79 ms |
| `_preserve`, **first copy**, 10 KB | 4.25 ms | 36 ms |
| `_preserve`, **dedup hit**, 10 KB | **0.35 ms** | 1.5 ms |
| `_preserve`, first copy, 1 MB | 4.18 ms | 12.8 ms |
| `_preserve`, dedup hit, 1 MB | **0.36 ms** | 7.9 ms |
| `_preserve`, first copy, 16 MB | 25.2 ms | 62 ms |
| `_preserve`, dedup hit, 16 MB | **0.37 ms** | 2.8 ms |

**Deduplication is the whole cost story.** A content the store already holds
costs one `stat` — 0.35 ms — regardless of size. An input dataset read by every
step of a run is copied once and stat-ed thereafter.

## The whole recorded step, with and without preservation

A step reading a 10 KB input and writing a 10 KB output, 60 times, against a
path that accumulates a version each time:

```
                                 digest only     digest + preserve
step 1   (0 prior versions)        32.5 ms            42.6 ms
step 5                             36.7 ms            39.6 ms
step 20                            40.8 ms            44.0 ms
step 60  (59 prior versions)       45.6 ms            43.3 ms
median over 60                     40.9 ms            44.5 ms
end-of-run attestation sweep       72.9 ms            72.0 ms
```

**Preservation adds 3.6 ms to a recorded step — 0.013% of one model round
trip.** The whole registry write, hashing included, is **44.5 ms, 0.16%** of a
step. The end-of-run attestation sweep runs once per run, not per step, and at
60 versions costs 72 ms.

## The one thing that grows, named as a ceiling

Step cost rises from 32.5 ms at zero prior versions to 45.6 ms at
fifty-nine — about **+0.22 ms per accumulated version of the same path**, and it
is `_prior_versions`, which is BUILDER-1's and is a `label`-indexed SELECT. At
a thousand versions of one path it would be roughly a quarter second a step,
still two orders below the round trip. It is noted, not optimised: a project
that writes one path a thousand times has a different problem.

## And the cache that is still deleted

BUILDER-1 wrote a `(path, mtime, size)` digest cache here and removed it,
because equal-length writes inside one filesystem timestamp tick collide on
that key and version 2 is served version 1's digest. **These numbers are the
reason it stays deleted**: the thing it would have saved is 2.18 ms against a
27,000 ms step. The rewrites in both test domains are the same byte length so
it cannot come back green.

---

# PART VII — WHAT THE REGISTRY STILL CANNOT TRACK

Stated so nobody trusts it further than it goes. The first four are the ones
that matter.

1. **Any file it never sees is admissible to everything.** The registry is
   populated from a step's *declared* arguments and its *declared* `produced`
   list. A sandboxed script that reads a file no argument names, or writes one
   it does not report, leaves nothing — and because nothing consults the
   registry as a gate, that file is as usable as a registered one. **The clause
   "prevent untracked files from becoming evidence" is therefore honoured as
   *detect and record*, not as *prevent*.** Preventing it means either an
   allow-list, which fails closed, or filesystem watching, which is a service.
   Neither is in scope and both should be decided, not smuggled in.
2. **Nothing consults `attest()` yet.** It is called in exactly one place — the
   end-of-run sweep onto the output node. BUILDER-2's evidence edge is where it
   becomes an actual check on a citation, and that is a request through MASTER
   (Part III), not an edit made here.
3. **A user still cannot ask it anything.** `describe`, `attest`, `restore`,
   `versions_of` and `why` are Python functions with no HTTP route and no tool
   binding. BUILDER-1 listed this as gap 10 and it is still gap 10: thirteen
   tools already have no capability, and "promote before you add" says the tool
   surface is its own pass.
4. **The type is a guess for six of the eight kinds**, and the only thing
   protecting a consumer from that is their willingness to read `typeBasis`. A
   consumer that filters on `type == "figure"` and ignores the basis has
   believed an extension.
5. **No caller can declare a type.** A capability that *knows* it just wrote a
   fitted model cannot say so; the registry reads `.pkl` and guesses. A
   `declared` basis is one parameter away and is deliberately not added, because
   nothing passes it today and a field nobody writes is a field that lies by
   being empty.
6. **The content store never reclaims space.** Every distinct content under the
   cap is kept forever. There is no GC, no retention window and no total-size
   cap — only the per-file one. A long-lived project that rewrites a 10 MB table
   daily grows the store by 10 MB a day, silently.
7. **Over the cap is over the cap.** A 200 MB model is registered, typed and
   traced, and its bytes are not kept. `recoverable` is `False` and `restore`
   raises naming the reason, which is honest and is not a copy.
8. **The digest is 16 hex characters**, because `data_engine.sha256_file`
   truncates it and this registry did not change that. Two distinct contents
   colliding would be detected only when their lengths differ; equal-length
   collisions at 64 bits are negligible and are not zero.
9. **Cross-project lineage, still.** Nodes are scoped to a project, so a file
   copied between two workspaces is two unrelated records — BUILDER-1's gap 9,
   untouched. The content store is *not* project-scoped, so the bytes are shared
   and deduplicated across projects even though the records are not. That is an
   asymmetry, deliberate (it saves the disk) and worth knowing.
10. **It does not know the file is what it claims to be.** `type` says a `.csv`
    is data; nothing parses it. An empty file, a truncated write and a complete
    table are all `cleaned_data` with a hash.
11. **Lineage through a sandbox, still** — BUILDER-1's gap 7. `derived_from` is
    drawn between a step's *declared* inputs and outputs, so an output whose
    real input was never named has no ancestor. A visible gap rather than a
    wrong arrow, and the registry inherits it unchanged.
12. **`supersedes` is newer-than, not a predecessor link.** Three versions leave
    three edges. Anyone reading it as a chain will be wrong about it.
13. **Concurrency is not tested.** Two processes preserving the same content
    write to per-pid temporary names and rename, which is safe on both
    platforms; two processes recording the same node race on `ON CONFLICT`,
    which is idempotent. Neither is covered by a test and neither should be
    claimed.

---

# PART VIII — LINE DELTA

```
backend/app/engines/run_graph.py               +448  -6   (types, preserve,
                                                           attest, describe,
                                                           restore, self-check)
backend/app/store.py                            +13  -3   two columns + why
backend/tests/test_an_artifact_is...written.py +536       new
-----------------------------------------------------------------------------
                                               +997  -9
```

Three files. **No new table, no new module, no new engine, no new tool, no
migration, no dependency, no prompt text.** `pipeline_engine.py`, `replay.py`,
`reproduce.py`, `acquire.py`, `tests/conftest.py`, `agent_loop.py`,
`capabilities.py` and `antihallucination.py` were not opened for editing.

---

# PART IX — REGRESSION EVIDENCE

**Standing Order 4: a measurement names the code it ran.** Three other builders
hold uncommitted changes in the shared tree, so a run there attributes nothing
to anybody. Everything below was taken in **detached worktrees created with
`git worktree add --detach`** — one pristine at `e3feaa3`, one at `e3feaa3`
holding **only this builder's three files**, confirmed by `git status` in that
worktree showing exactly:

```
 M backend/app/engines/run_graph.py
 M backend/app/store.py
?? backend/tests/test_an_artifact_is_registered_not_just_written.py
```

**No `git stash`, `git checkout --` or `git restore` was run at any point.**

## The affected area, 19 files, isolated

Nineteen files covering the run graph, the knowledge graph, provenance,
pipeline provenance and staleness, the store, artifacts, agent-loop wiring,
replay grounding, and both gates.

```
e3feaa3, pristine ................  387 passed, 0 failed   (run twice: 387, 387)
e3feaa3 + this builder's 3 files .  426 passed, 0 failed
e3feaa3 + the FINAL 3 files ......  426 passed, 0 failed
```

The third line matters because four defect fixes (Part X) landed after the
second run's snapshot was taken, so the 426 was re-established on the exact
tree being handed over rather than on an earlier one.

**+39 passing, 0 new failures — and +39 is exactly the size of the new suite.**
Nothing else moved in either direction. The pristine baseline was run twice
because the first attempt died on a machine-level `0x8007000e`
(`ERROR_OUTOFMEMORY`) inside `platform.machine()` during a pandas import, with
twenty other `python.exe` processes alive on the box from the other builders;
the two clean runs agree at 387.

## Gates

```
test_no_benchmark_vocabulary_reaches_the_model (Gate 1) .... green, both arms
test_engine_discovery (BUILDER-3's reachability audit) ..... green, both arms
test_an_artifact_is_registered_not_just_written (Gate 2) ... 39 passed
test_a_run_is_a_graph_not_a_transcript (BUILDER-1) ......... 28 passed
```

Gate 1 is in both the 387 and the 426, unchanged. No dataset name, benchmark
id, expected answer or column name is introduced anywhere: the two Gate-2
domains are invented, and the only new vocabulary in `app/` is the eight
artifact types the user named plus `unknown`.

## On the shared tree, with all four builders' work in place

HEAD moved out from under the baseline while this was in flight — another
builder committed `5cef521`, `13fbccd` and `b1d7841`. Re-run at **`b1d7841`**
with this builder's three files still uncommitted on top:

```
test_an_artifact_is_registered_not_just_written (Gate 2) ... 39 passed
test_a_run_is_a_graph_not_a_transcript (BUILDER-1) ......... 28 passed
test_no_benchmark_vocabulary_reaches_the_model (Gate 1) ....  7 passed
test_engine_discovery (BUILDER-3) .......................... 19 passed
                                                             ----------
                                                             93 passed
python -m app.engines.run_graph (module self-check) ............. ok
```

The module's own `__main__` self-check now drives the registry as well as the
graph: a two-step run in a third invented domain writes an output path twice at
equal byte length, asserts two versions and a structural `cleaned_data` type,
and restores the version that is no longer on disk.

## What this work does NOT claim

Per LOOP.md, a re-run is a smoke test and never evidence that a fix helped. The
only claim made here is the invariant: **an artifact written twice to one path
has two records and both sets of bytes, and the registry will say which of the
two is currently on disk.** That is established by construction and by the
suite, not by any run coming back green.

---

# PART X — FOUR THINGS FOUND WHILE BUILDING, AND WHAT EACH COST

**1. `created_at` cannot order two versions of the same file.** The first run of
the new suite reversed a `supersedes` assertion inside BUILDER-1's *existing*
test. `datetime('now')` ties at one second, the tiebreak fell to the node id —
which is a content hash, i.e. random order — and a version history came back
backwards. Fixed by carrying the rowid. **The lesson is the shape, not the
column:** a sort key whose resolution is coarser than the thing it sorts does
not fail, it shuffles, and it shuffles differently on every machine.

**2. `supersedes` is newer-than, not a predecessor link.** Three versions leave
three edges, not two. Found by writing a test that assumed a chain. Pinned
rather than changed — the fan-out is the better structure for the query
`attest` actually asks — but anyone reading the edge as a linked list will draw
the wrong diagram, so it is now written down in two places.

**3. `MISSING` and unrecoverable were being conflated.** The first `attest`
returned `recoverable: False` for a deleted file unless the caller happened to
name a specific hash — while `restore` on that same file succeeded. A verdict
saying "gone" about bytes sitting one call away in the content store is the
exact failure mode this module exists to prevent, committed inside the module
that exists to prevent it. Caught by reading the two functions against each
other, not by a test; now asserted in
`test_the_first_run_can_be_recovered_after_the_file_is_deleted`.

**4. `_preserve` reported "unreadable" when the content store itself was
unavailable.** Two different faults — the file could not be read, versus there
is nowhere to put it — under one word, on a field whose whole purpose is to
name the reason. Split into `unreadable` and `nostore`. And the temporary copy
name now carries the pid, so two processes preserving the same content cannot
collide on one `.part`.

Three of the four are the same defect: **two different facts sharing one
value.** That is this codebase's signature failure and it now has four more
entries.

---

# PART XI — WHAT I DELIBERATELY LEFT

* **`pipeline_engine.py`, `replay.py`, `reproduce.py`, `acquire.py`,
  `tests/conftest.py`, `agent_loop.py`, `capabilities.py`,
  `antihallucination.py`** — other builders' files, not opened. The pipeline
  path gets the registry anyway, for free, because `record_pipeline_step`
  already routes through the same `_record_step` the agent path uses.
* **The claim → artifact edge.** BUILDER-2's. The contract is in Part III as a
  request through MASTER; `attest()` is the call, `modified` is the verdict that
  matters, and it must stay a field on the verdict rather than a refusal in the
  ledger.
* **An HTTP route or a tool binding** for `describe` / `attest` / `restore`.
  "Promote before you add" — thirteen tools already have no capability, and the
  tool surface is a decision, not an edit smuggled in beside the schema that
  justifies it. It is the single thing standing between this and the user's
  "let the user inspect".
* **A `declared` type basis.** One parameter away, and left out because nothing
  passes it today; a field nobody writes lies by being empty.
* **Garbage collection of the content store.** A retention policy is a decision
  about someone else's disk. The cap bounds the per-file cost; nothing bounds
  the total, and Part VII says so.
