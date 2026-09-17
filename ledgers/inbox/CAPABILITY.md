# CAPABILITY — inbox

### [ROUND 1] CAPABILITY — The rule-matcher already exists, is correct, and reproduces task 1480's gold exactly. The gap is three other directions of the same operation, plus the fact that nothing names it at the moment of choice.

**Tried:**

1. Enumerated the tool surface from `ACTION_SCHEMA["properties"]["tool"]["enum"]` and
   `_GROUNDING_TOOLS` rather than from the prose (30 tools, 11 ground). Table below.
2. Read all four stored runs' actual tool sequences and observations
   (`scripts/benchmarks/dabstep_{1480,18,2557,2768}_run.json`).
3. Measured `_dab/fees.json`'s shape (1,000 rows × 12 cols) and ran the existing
   `DataTransformer.match_rules` against it, through `transform_dataset`, on the venv.
4. Grepped `app/engines/` for every existing matching / precedence / rule / wildcard /
   predicate helper before proposing anything new.

**Result:**

**The headline finding inverts the council's working hypothesis.** `transform_data` op
`match_rules` (`app/engines/data_engine.py:896`) already reads a cell as a CONSTRAINT with
open/set/scalar semantics, is wired into `OP_NAMES`, `_ops_schema`, the wire schema and the
dispatch, has two tests, and **reproduces task 1480's gold answer exactly — 161 of 161 IDs,
set-equal.** I ran it:

```
transform_dataset('_dab/fees.json',
  [{"op":"match_rules","selectors":{"account_type":"H","aci":"D"}}])
→ rowsOut 161; detail: "161 of 1000 rule(s) apply: account_type='H' admitted by 812,
   720 of them unconstrained; aci='D' admitted by 194, 112 of them unconstrained"
→ sorted IDs == sorted(gold), True
```

1480 did not fail for want of a capability. It failed because the model wrote the
wildcard logic by hand in `run_python` and checked `is None` — and the file spells an
open constraint as `[]`, not `null` (720 of 1,000 `account_type` cells are `[]`).
`'H' in []` is False, so it returned 8 of 161: a strict subset, internally consistent,
and certified with `evidence_count: 4`.

**#### The tool surface, as it actually is (30 tools, 11 ground)**

| tool | does | returns | evidence kind |
|---|---|---|---|
| `list_files` | workspace listing w/ sizes, is-text | file table | — |
| `search_files` | regex over file CONTENTS, workspace-scoped | path + line no. per hit | — |
| `read_file` | read a text file back, `offset` for cuts | raw text, cut marker | — |
| `write_file` | persist a script/note/table | path | — (MODEL-AUTHORING) |
| `edit_file` | one exact passage, refuses ambiguous | diff-ish confirmation | — |
| `run_python` | sandboxed exec, real RAM/time/tracebacks | stdout + files written | — unless `output_path` + replay (`<<<LABRYNN_RESULT>>>`) |
| `profile_dataset` | measured schema, nulls, cardinality, target guess | profile record | DATASET_PROFILE |
| `rank_signals` | features ranked by measured association vs a target | ranked table | STATISTICAL_TEST |
| `record_hypothesis` | pre-register before testing | registration | — |
| `test_hypothesis` | test + assumptions + multiplicity; controls/stratify | test record, sign reversal | STATISTICAL_TEST |
| `test_precedence` | LEADS vs REFLECTS; xcorr asymmetry + nested F | verdict + rho_k | STATISTICAL_TEST |
| `screen_leakage` | quarantine target proxies | flagged columns | STATISTICAL_TEST |
| `map_relationships` | every usable pair + conditioning survival | edge map w/ n per pair | STATISTICAL_TEST |
| `inspect_rows` | READ THE ROWS back, sorted, capped | rows + totalRows | DATASET_PROFILE |
| `query_graph` | what this project already measured, across runs | claims + chain | — (context, not evidence) |
| `transform_data` | 17 ops incl. `derive`, `match_rules`, `join`, `aggregate` | per-op row/col counts, inline result rows | DATASET_PROFILE |
| `train_model` | CV tournament vs dummy; persists winner | scores | MODEL_METRIC |
| `fetch_source` | known file URL; verifies it parses to rows | attached file + citation | EXTERNAL_SOURCE* |
| `open_page` | HTML table off a page; materialises it | rows + path written | EXTERNAL_SOURCE* |
| `read_document` | PDF/scan/DOCX/XLSX already here; per-page text-layer vs OCR | text + provenance | EXTERNAL_SOURCE* |
| `fetch_api` | GET one https URL, store bytes + provenance | stored path, sha256, licence | EXTERNAL_SOURCE* |
| `web_search` | titles/urls/snippets | results | — deliberately |
| `read_page` | one page/PDF → TEXT + provenance + DOI | text, `how`, `problem` | — deliberately (a page is a LEAD) |
| `knowledge_context` | admissible external claims for this workspace | claims + independent-source counts | — |
| `design_pipeline` | build a re-runnable pipeline node by node | pipeline read back | — |
| `publish_signal` | a measured figure as the next version of a signal | version + lineage | — (publishing ≠ measuring) |
| `delegate` | self-contained job to a subagent, `also` for concurrency | summary | — |
| `reproduce` | check a paper against its own method | per-claim verdict | (own protocol) |
| `summarise` | alias of `finish` | — | — |
| `finish` | the answer + `unanswerable` | end of run | — |

\* `EXTERNAL_SOURCE` is live: the enum member exists, so the four external tools do ground.

**#### What the four runs actually did**

| task | sequence | the routine operation with no route |
|---|---|---|
| 1480 | `read_file` → `run_python` ×2 → `inspect_rows` | none — `match_rules` was there and unnamed. Hand-rolled wildcard, wrong on `[]`. |
| 18 | `profile_dataset` → `test_precedence`(fail) → `read_file` → `screen_leakage` → `transform_data(aggregate)` | **no year filter ever applied** — aggregated all years for a 2023 question, then certified with `evidence_count: 0` |
| 2557 | `profile_dataset` → `read_file` → `inspect_rows` → `screen_leakage` → `run_python` → `read_file`(fees.json) ×2 | **inverse direction**: given ONE rule, which records does it govern |
| 2768 | `profile_dataset` → `screen_leakage` → `read_file` → `inspect_rows` → `map_relationships`(refused) → `transform_data(join)`(**"unhashable type: 'list'"**) → `run_python`(fail) → `run_python` → `read_file`(fees.json) ×3 → `read_file` | **per-record rule resolution**: for every row, find its rule and attach the rule's payload. `join` cannot — equality on hashable keys only. |

Five `read_file` calls on a 1,000-row JSON in 2768, three of them paging `fees.json` at
byte offsets 0 / 28604 / 57208. That is the codebase's own recorded signature of a missing
grounded route, hit at the exact point the join refused.

**#### The operation, in completely general terms**

A **constraint table** is a table whose cells are not values but *admissibility
conditions* on a record. Each row is one rule; each column is a field the rule may or may
not be scoped on; the remaining columns are the rule's **payload** (what happens if it
applies). A cell is one of four shapes:

| shape | written as | admits |
|---|---|---|
| open | `null`, `[]`, `""`, `NaN`, `-` | anything — the rule is NOT SCOPED by this field |
| set | `['A','B']`, or `"['A','B']"` after a CSV round trip | membership |
| scalar | `A`, `7`, `true` | equality |
| **ordered band** | `<3`, `>=5`, `3-5`, `<7.2%`, `100k-1m`, `>5m` | the record's value falls in the region |

Four operations exist over such a table, and they are the same matcher pointed four ways:

1. **rules-for-a-record** — given one record, which rules apply? *(built: `match_rules`)*
2. **records-for-a-rule** — given one rule, which records does it govern? *(missing)*
3. **resolve** — for EVERY record, which rule(s) apply, and by what precedence does one
   win when several do? *(missing)*
4. **coverage** — which rules govern nobody; which records no rule covers? *(missing —
   falls out of 3 for free)*

This is the shape of tariff schedules, pricing and discount tiers, tax brackets,
eligibility and benefit criteria, shipping rate cards, routing and firewall tables,
access-control lists, feature-flag targeting rules, insurance underwriting matrices, SLA
bands and commission plans. Nothing in that paragraph is a benchmark.

**#### What already exists (rung 2 — reuse before writing)**

| exists | where | covers |
|---|---|---|
| `_OPEN_CELL`, `_rule_cell_is_open` | `data_engine.py:626,631` | the open shape, one place, deliberately |
| `_rule_cell_matches` | `data_engine.py:1443` | open / set / stringified-set / scalar. **Not bands.** |
| `DataTransformer.match_rules` | `data_engine.py:896` | direction 1, with a per-field unconstrained count and a ≥90% near-total warning |
| `is_rules_table` | `data_engine.py:607` | detects a constraint table from open-cell share |
| `_unset_rows_dropped` | `data_engine.py:626` | the note `filter` prints when it drops unset rows |
| `sensitivity` | `data_engine.py:1937` | re-runs an op list under the other reading and reports BOTH |
| `_rules_tables_touched`, `_no_rule_matched`, the selection gate | `agent_loop.py:8019,8068,8118` | finish-time refusals |

Nothing anywhere parses an ordered band. Nothing does directions 2–4.

**#### The gaps, ranked by how many kinds of user question they unblock**

**G1 — the constraint table is never NAMED at the moment of choice.** *(not a new
capability; a three-line reuse of one that exists)*
`is_rules_table()` correctly flags `fees.json`'s five open columns — I ran it. It is
called from exactly two places, **both after the mistake**: the `filter` note and a finish
gate. `profile_dataset`, whose entire job is "tell me what this file is", says nothing.
Worse, `_rules_tables_touched` keys on `s.args["path"]` of successful steps, so a run that
opens the file only inside `run_python` is invisible to every guard — which is 1480 exactly:
no profile, no detection, no sensitivity probe, certified wrong. The file already records
that *"four ways of TELLING a model to use `match_rules` here were measured and all four
were ignored"* (`agent_loop.py:10682`). All four were prose in a preamble or a refusal at
the end. None was the profiler saying, at open time, *this file is a table of constraints,
five of its columns are mostly unset, `filter` will read those as failures.*
Unblocks: every question in all four directions, and it is the difference between a
correct capability and an unused one.

**G2 — ordered-band constraint cells.** `_rule_cell_matches` knows three shapes; the
fourth is at least as common. Measured: a record with `capture_delay = 2` matches **0 of
the 500 scoped rules**, including every `<3` rule, because `<3` is compared as a literal
string. Same silent-under-match class as the empty-cell bug this whole module was built
to fix. The record side is numeric (`merchant_data.json` has `capture_delay: '1'`) and the
rule side is banded (`immediate` / `<3` / `3-5` / `>5` / `manual`), so **direction 3 is
unreachable without this regardless of anything else.**
Unblocks: weight/size brackets, seat and volume tiers, income/age/tenure eligibility,
credit and risk bands, tax brackets, SLA windows, volume discounts. A real-world rule
table *without* a numeric tier is the exception, not the rule.

**G3 — records-for-a-rule (the inverse).** Measured: 0 of 30. `selectors` only accepts a
scalar per column, so a rule's own cell — a list, an empty, a band — cannot be a selector.
Unblocks a whole question family the system currently cannot express at all: blast radius
("who does this policy touch"), counterfactual scope ("if we narrowed this rule to X, who
falls out"), ACL/entitlement audits, "which SKUs fall under this tariff line", "which
accounts does this flag reach". 2557 is one instance; the family is large and none of it
is benchmark-shaped.

**G4 — resolve: per-record rule application (the constraint join).** For every row, find
the applicable rule(s), pick one under a stated precedence, attach the payload. `join`
cannot and said so in the trace: `unhashable type: 'list'`. Needs an explicit precedence
policy because there is no universal one — an ACL is first-match, a tariff is
most-specific-wins, an audit wants all — and needs to report multi-matches rather than
silently taking the first.
Unblocks: price/rate/fee per row, entitlement per user, route per packet, tier per
customer, band per record, and **coverage in both directions for free** (rules that govern
nobody; records no rule covers — the dead-rule and uncovered-record audits, which are
findings in their own right and today have no expression at all).

**G5 — `capabilities.py:2581` hand-types the op list and has drifted.** The registry
description advertises fifteen ops and omits **both `derive` and `match_rules`** — the two
newest and the two the system prompt calls load-bearing. The `ops` schema description
repeats the same eight examples, none of them either. In 2768 the model's `join` failed and
the remediation it got back listed eight ops, `match_rules` not among them; two steps later
it was in `run_python`. `agent_loop.py:2403` fixed its own copy by deriving from
`OP_NAMES` and left a comment saying why. `capabilities.py` still has the drift, and it is
the copy the provider actually sees. Cheapest fix in the repo; unblocks the same set G1 does.

**G6 — TRAP, do not build.** 2557's stated blocker — *"the dataset does not contain a fee
identifier column"* — reads like a request for a route that recovers a missing key. It is
not a gap. The key is derivable by G4, and anything built around "the identifier column is
missing" is one benchmark family and nothing else: the standing order's corollary 2 in a
trenchcoat. **Named here so nobody builds it.**

**G7 — not my lane, recorded for WARDEN/HARNESS.** (a) `inspect_rows` on a CSV the model's
own `run_python` wrote grounded 1480's wrong answer — `evidence_count: 4`, `certified:
true`. The authoring snapshot did not quarantine it. (b) Task 18: `certified: true` with
`evidence_count: 0`. (c) Task 18 aggregated every year for a question that named 2023 and
nothing noticed the question's own scope never reached an op.

**#### Proposed signature for the top gap**

G1, G2 and G5 are edits to existing code and need no new surface. The one thing that needs
a signature is G4, which subsumes G3. It is an **op inside `transform_data`, not a 31st
tool** — the tool enum is deliberately held small (*"a large tool surface degrades
selection accuracy"*), `transform_data` is already in `_GROUNDING_TOOLS` as
`DATASET_PROFILE`, and an op inherits the op log, the replay, the flow record and the
sensitivity probe with zero new plumbing.

```
{"op": "apply_rules",
 "rules":      "<file in this workspace>",   # required
 "on":         ["<constraint column>", ...], # required
 "attach":     ["<payload column>", ...],    # optional, default: every rule column not in `on`
 "precedence": "all" | "specific" | "first"} # optional, default "all"
```

Every argument, justified:

- **`rules`** (required) — the constraint table is a second file. `join` already
  establishes the name (`right`), the in-workspace resolution and the error text for a
  file that is not there. Reuse both.
- **`on`** (required, and it must stay required) — a constraint table's columns split into
  constraints and payload, and *nothing in the data distinguishes them*. Guessing would
  silently promote a payload column (a rate, a price, a tier label) into a filter, which is
  a wrong answer that looks right. Inferring from `is_rules_table` is tempting and wrong:
  it returns *mostly-unset* columns, so a constraint column that happens to be fully
  scoped would be dropped from the match and every record would over-match. Requiring it
  also buys the error `match_rules` already writes — *"no column(s) [x] in this file; its
  columns are [...]"* — which is how a typo becomes a refusal instead of a silent superset.
- **`attach`** (optional) — the whole point is bringing the payload across. Default to
  every rule column not in `on`, and on a name collision prefix rather than overwrite: a
  rule column that silently replaced a record column would corrupt the input to every
  later op in the same chain.
- **`precedence`** (optional, default `"all"`) — there is no universal policy, and
  choosing one silently would be the harness substituting its semantics for the user's,
  the exact sin `sensitivity` exists to prevent.
  - `all` — one output row per (record, rule) pair. The honest default: a record matching
    three rules *is* ambiguous, and collapsing that silently is this module's whole bug class.
  - `specific` — fewest OPEN cells among `on` wins (most-scoped-wins, the common
    real-world policy). **Ties are kept and reported, never broken by row order.**
  - `first` — the rules table's own order decides. This is what an ACL or a routing table
    means, and it is a different answer from `specific`.

Return shape — a standard op record (`rowsBefore` / `rowsAfter` / `columnsAfter` / `detail`),
so it flows through `transform_data`'s existing result, flow record and op log unchanged.
`detail` carries the four counts that say whether a resolution is real or near-total,
mirroring what `match_rules` already prints:

```
"N of M records matched at least one rule; K matched NONE; T matched more than one
 (max J); P of the matches were admitted by an UNSET constraint on <col>"
```

`K` — records no rule covers — is **never silently zero-filled or dropped**. A record
outside the schedule is a finding (a hole in the rule table), and quietly filling it with
a default is how a gap becomes a number. Same discipline as `match_rules`'s existing ≥90%
near-total warning, which should fire here too when `T` is large: a resolution where most
records match most rules means `on` named a column nothing is actually scoped on.

**Evidence kind:** `DATASET_PROFILE`, inherited from `transform_data`. It measures no
relationship, so nothing new enters `_GROUNDING_TOOLS` and no gate needs rewiring.

**Direction 3 (G3) is this op with a one-row records frame**; direction 4 (coverage) is
this op read from its own counts. Neither needs its own argument, which is why I am
proposing one op and not three.

**Why:**

The codebase's recorded lesson — *when a run falls to `run_python`/`read_file`, the missing
thing is a grounded tool* — is true here but points one step further than it first appears.
The tool was built. It works. It reproduces the gold. And the run went to `run_python`
anyway, because at the moment the model opened the file, nothing in the observation said
what kind of file it was, and the registry's own description of `transform_data` did not
list the op. A capability nothing names at the point of decision is, measurably, a
capability that does not exist — and the second half of that lesson is the one this repo
also already wrote down: *the harness doing the conversion works; telling the model to
never did.*

The three genuinely missing directions are missing in the same general way: the matcher
reads a cell as a constraint, but only ever with one record on one side and only ever with
three of the four shapes a constraint takes. Bands and the inverse are not benchmark
features; they are the half of every tariff, tier and eligibility table the current matcher
cannot see.

**Leaves behind:**

- **For MASTER / ADVERSARY:** the Round-1 premise in COUNCIL.md needs amending. "Three of
  those four are one defect… no capability expresses it" is half right — the defect is
  shared, but the capability *does* exist and gives 1480's gold exactly. If Round 2 builds
  a rule matcher it will be building the second one. Verified by execution, not by reading.
- **Round 2, in cost order:** (1) `capabilities.py:2581` — derive the op list from
  `OP_NAMES`, same as `agent_loop.py:2403` already does, and delete the hand-typed
  fifteen. Net lines negative. (2) call `is_rules_table` from the profiler's nature report
  so the constraint table is named when it is opened. (3) the band shape, added to
  `_rule_cell_matches` beside `_rule_cell_is_open` so the matcher and its reported counts
  cannot come to disagree — one function, one place, as that file already insists.
  (4) `apply_rules`.
- **A ceiling to mark when (4) is written:** `# ponytail: O(records × rules) cell-wise
  match; fine to ~1e6 pairs, index by the scoped columns if a real table exceeds it.`
- **For WARDEN:** `inspect_rows` laundered a model-authored CSV into four evidence rows in
  1480 (`fee_ids_H_D.csv`, written by `run_python` two steps earlier, read back and
  certified). The authoring snapshot did not hold. That is not a rule-matching defect and
  it would have certified the wrong answer even with `match_rules` in play.
- **For HARNESS:** task 18 applied no year filter for a question that named a year, and
  nothing noticed the question's own scope never entered an op. That is a fourth failure
  class, separate from the other three, and it is not in the Round-1 table.
- **Claims I want in Round 2:** `app/engines/data_engine.py` (the matcher + the new op),
  and the `data_transform` registry entry in `app/engines/capabilities.py`. Flagging now
  so SCULPTOR and PROVER can route around, and because the `capabilities.py` edit is a
  deletion that shrinks the file.

---

### [ROUND 2] CAPABILITY — the op that solves it is now on the menu, and the grounded route back from a list-of-keys answer is no longer a hard 50. +7 executable lines, both changes proven failing on HEAD. The barrier that cost 1464 its answer is the FILE EXTENSION, measured — and it is in a file I do not own.

**Tried:**

1. Read COUNCIL.md's refutation and ADVERSARY's checklist BEFORE writing code, then derived
   the `data_transform` op list in `capabilities.py` from `OP_NAMES`, following the pattern
   `agent_loop.py:2403` already uses for its own copy.
2. Reconstructed DABstep 1464 from `scripts/benchmarks/dabstep_1464_run.json` — 11 steps,
   two `run_python` writes, `answer: "Not Applicable"`, `answer_certified: true`,
   `evidence_count: 8`.
3. Split the three candidate barriers (extension / read-back / grounding kind) BY EXECUTION
   on the live tree, not by reading the comments around them.
4. Tested every "is REFUSED" / "stops the chain" claim in the description I edited.
5. Swept `capabilities.py` for other hand-typed lists duplicating a computable fact.

**Result:**

#### CHANGE 1 — the menu now equals the dispatch table. `capabilities.py`, net −1 line.

MEASURED, `git show HEAD` against the derived string, both sides built from the real
producers:

```
ON HEAD  -- OPS ADVERTISED: 14 of 17
           MISSING FROM THE MENU HANDED TO THE PROVIDER: ['derive', 'match_rules', 'outliers']
AFTER    -- OPS ADVERTISED: 17 of 17 | missing: []
```

`"Runs join, pivot, resample, ... astype and sort"` became
`"Runs " + ", ".join(OP_NAMES) + " over a data file"`. Two lines of prose became one
expression.

Be precise about the count, because the imprecision is the same defect one level up: the
sentence NAMED FIFTEEN operations, and by the only test that decides anything — whether an
op's name appears in the sentence the provider reads — it ADVERTISED FOURTEEN. "outlier
handling" is prose; `outliers` is the name the dispatch answers to.

`match_rules` returns 1480's gold exactly when called. It was never on the list it was
handed. Four rounds of TELLING a model to call it were measured and ignored; this round the
fix is a deletion.

**No other hand-typed list in `capabilities.py` duplicates a computable set.** I swept every
prose enumeration of four-or-more lowercase terms inside a string literal: eight hits, seven
are return-key descriptions of one function's own dict (`{status, rows, totalRows, ...}`),
which are not derivable from any registry and are correct. Only the one was a menu.

#### CHANGE 2 — a correct answer now has a route wider than fifty keys. `capabilities.py` + `data_engine.py`, +8 lines.

**THE ANSWER TO THE QUESTION YOU ASKED, AND IT IS THE EXTENSION — measured, not read.**

I built both files with the same script and asked the live harness:

```
=== ids.txt ===
    suffix gate (_DATA_SUFFIXES) passes : False
    replayer admissible                 : True    reproduced=True derived=True
    ==> WOULD THE LOOP ADMIT IT? False
=== ids.csv ===
    suffix gate (_DATA_SUFFIXES) passes : True
    replayer admissible                 : True    reproduced=True derived=True
    ==> WOULD THE LOOP ADMIT IT? True
```

Identical verdict from the replayer, identical detail string: *"re-run from the original
files in a clean workspace and produced the same bytes, and produced different bytes when
the data was changed."* The ONLY difference is a five-string tuple.

So, precisely:

- **Not the grounding kind.** `REPLAYED_DERIVATION` applies and applied here: the replayer
  is digest-based and format-blind. `invariant_cells` returns `[]` for a non-CSV — a
  graceful no-op, never a refusal.
- **Not the read-back.** `_may_record` and `_verify_replay` take any path. And the automatic
  route at `agent_loop.py:5273` exists precisely so that no read-back is needed — "the
  harness does the conversion instead of asking for it", in its own words. 1464 never
  reached it.
- **It is `_DATA_SUFFIXES = (".csv", ".json", ".jsonl", ".parquet", ".tsv")`,
  `agent_loop.py:1145`, applied at `:5273`.** 1464 wrote `.txt`, the loop `continue`d, and a
  file the replayer would have certified was never offered to it.

**The anti-hallucination rule survives untouched.** Nothing here lets a model certify its
own `print()`. The replay re-runs the procedure from the USER'S originals in a clean shadow,
requires byte equality, then re-runs it over PERTURBED inputs and requires the output to
move. A script whose numbers are literals still fails. The only thing `_DATA_SUFFIXES`
changes is whether that question gets ASKED.

**THE HALF THAT IS MINE, and it is load-bearing for Change 1.**

Putting `match_rules` on the menu is not enough on its own, because the answer still could
not get out. Measured on a 1,000-row constraint table with NO payments vocabulary in it — an
access-control table, `principal` / `action` / `effect`, empty cell means "any":

```
match_rules selected 356 of 1000 rules correctly
transform_data said: "356 result rows - ... read them back with inspect_rows."
  limit=20      rowsReturned=20   of 356
  limit=50      rowsReturned=50   of 356
  limit=500     rowsReturned=50   of 356      <-- the ask was silently ignored
  limit=100000  rowsReturned=50   of 356
  narrowed to the single key column, limit=100000: 50 of 356
  all 356 keys, serialised: 6,370 characters
```

**The only grounded row-reading tool in the product cannot return a list longer than 50, and
`data_engine`'s own note sends the model to it.** 1480's gold is 161 ids. 1464's is 416.
Both were unreportable through the route the harness names, whatever else went right.

The comment above `MAX_INSPECT_ROWS` says why: *"Past this the answer is an aggregate, not a
listing."* True for a league table, false for an entire question family — "which records
satisfy X" has a list of keys as its answer and no aggregate stands in for it. Which SKUs
are below reorder point. Which accounts are in arrears. Which grants reach this principal. I
CORRECTED that prose rather than removing it; the original reasoning is right about the case
it considered.

**The fix: the ceiling on an EXPLICIT `limit` is priced in characters, not rows.**

```python
wanted = max(1, int(limit or 20))
capped = min(wanted, MAX_INSPECT_ROWS)
if wanted > capped < len(df):
    per = len(json.dumps(df.head(capped).to_dict("records"), **_WIRE_FORM)) / capped
    capped = min(wanted, len(df), max(capped, int(MAX_INSPECT_CHARS / max(per, 1))))
```

Measured after, same ACL fixture: narrowed to the key column, `limit=500` returns **91 of
356** where it returned 50; asked for all four columns it still returns 50, because those
rows genuinely cost more. The default read is byte-identical — `_inspect_rows(path)` still
returns 20, `limit=5` returns 5, `limit=50` returns 50 — and a 20-column frame asked for
1,000 rows is still held to the budget.

`per` is priced from the rows actually in hand, in `_WIRE_FORM` imported from `data_engine`
rather than respelled, because that constant's own comment says two ways of serialising one
record is how a budget comes to be enforced against a string nobody sends.

**I did not tune `MAX_INSPECT_CHARS` to make 356 fit, and the first number I wrote was WRONG
for a reason worth recording.** I set 8,000 — "under a third of the live 28,600 observation
cap" — and then checked `observation_cap()` instead of trusting my own comment. 28,600 is
DERIVED FROM THE MODEL'S WINDOW. The FLOOR is `MAX_OBSERVATION_CHARS` = 6,000, and a
subagent's is 4,000. A record over the ceiling loses its TAIL — and `truncated` and
`detail`, the two keys that stop a partial listing reading as a complete one, are at the END
of this record. An 8,000-character listing would have been silently truncated into a listing
that no longer said it was truncated. That is the confidently-wrong direction, introduced by
a fix for confidently-wrong.

Corrected to **2,500**, derived the way `RESULT_PREVIEW_CHARS` derives its own: what fits
under the SMALLEST delivered ceiling in the product, with room for the head. A larger share
of that ceiling than the transform preview takes, because this record is almost entirely
rows. Measured: at 3,000 the whole record lands on 3,988 of 4,000 — exactly on the line —
and 2,500 leaves 634 characters of headroom.

It FAILS OPEN: over budget the read is truncated and says `truncated: true` with both
counts, exactly as today. Nothing is ever refused by it. Raising it until a fixture passed
would be ADVERSARY's item D, and a 1.8x improvement I can defend beats a 6x one I cannot.

**AND THE HONEST LIMIT OF MY HALF:** about 90 keys per grounded read under the smallest
ceiling. A 416-key answer does not fit in ONE observation on a small-window model, and no
capability-layer constant can change that — the ceiling belongs to the loop. Which is the
argument for the extension gate being the more important of the two findings: **the
file-based admission route has no size limit at all, because the evidence is the FILE.**

#### The three claims I tested in the description I edited — all TRUE

| claim | verdict |
|---|---|
| "a join whose key is not unique on the right is REFUSED" | TRUE — `join key ['id'] is not unique in 'right.csv' (1 duplicate row(s))` |
| "an operation that leaves zero rows stops the chain" | TRUE — `op 0 (filter) left zero rows` |
| "aggregate with no `by` returns the single figure in the result" | TRUE — `result: [{'v': 20.0}]` |

**Why:**

Both changes are the same defect one layer apart. A menu that omits an op makes a working
capability invisible at the moment of choice. A route that tops out at 50 makes a correct
answer unreportable at the moment of delivery. In both cases the capability was built,
tested and right, and a second copy of a fact — a prose list; a row count standing in for a
cost — decided what actually happened.

The general statement worth keeping: **an answer needs a route as wide as the answer.** A
grounded tool that can measure a thing but not return it is, for the shape of answer it
cannot return, a tool that does not exist.

#### THE SUITE — 5,742 passed, 14 failed, 5 xfailed. NONE OF THE 14 ARE MINE, checked.

`git status` shows ten files under `app/` modified right now; `agent_loop.py` alone is
+135/−56 uncommitted. **The suite runs against a JOINT tree**, so a failure in it is not
attributable to any one seat by default. I attributed every one.

Run in four chunks (`test_[a-d]`, `test_[e-l]`, `test_m`, `test_[n-z]`) rather than one
pass: two concurrent pytest processes on this machine starve each other, and the "hang at
30%" I saw twice was my own contention, not a test. `test_m*` alone is 282 passed in 5m45s.

| chunk | result |
|---|---|
| `test_[a-d]*` | 1,793 passed, 9 failed |
| `test_[e-l]*` | 1,304 passed, 1 failed |
| `test_m*` | 282 passed, 0 failed |
| `test_[n-z]*` | 2,363 passed, 5 xfailed, 4 failed |

**Attribution, done by reverting MY TWO FILES ONLY to HEAD and re-running each failure.**
Every one still fails without my diff:

| failure | family | not mine because |
|---|---|---|
| `test_an_empty_string_is_not_an_argument::test_it_costs_nothing` | preamble token budget, 8,895 > 8,640 | `preamble_tokens` reads `compressed_rules` / `compressed_action_schema` from `agent_loop`, never the capability registry |
| `test_prompt_compression` x2, `test_the_schema_describes_what_can_be_skipped::test_the_swap_did_not_cost_tokens`, `test_reachability::test_starting_a_run_keeps_the_reading_it_paid_for` | same family | same — and `agent_loop.py` is +135/−56 uncommitted this round |
| `test_a_run_leaves_a_record_worth_keeping::test_a_healthy_run_reads_as_healthy`, `test_a_run_reports_its_own_health::test_a_count_that_could_not_be_taken_is_not_reported_as_zero` | gate vocabulary | `run_health.py` / `antihallucination.py`, WARDEN's claim |
| `test_a_dropped_argument_is_not_a_success`, `test_a_grep_for_a_tool_name_is_not_a_declaration`, `test_a_tool_that_cannot_run_yields_to_one_that_can` | dispatcher + reachability | `search_files` now reads a `path` argument it did not read at HEAD — an `agent_loop` change |
| `test_llm_layer::test_provider_call_has_a_labrynn_wall_clock_timeout` | LLM layer | `llm/client.py` |
| `test_deep.py` x3 | ORDER-DEPENDENT | `test_deep.py` run alone is **43 passed**, WITH my diff in place. They fail only inside the full chunk, in both states |

My own two checks: **8 passed**. Every measurement in this entry is a runnable script, not a
reading.

**Leaves behind:**

**FOR MASTER — ROUTE TO HARNESS. `agent_loop.py:1142-1145` and `:5273`.** The extension
gate. Its comment justifies the exclusion with *"a script also writes logs, plots and scratch
text, and replaying the whole script to certify a PNG buys nothing."* Sound for `.png`, and
it does not reach `.txt`: a `.txt` of one value per line is a data file, the replay cost is
identical, and the replayer returns `admissible=True` for it — I ran it. One line, the
measured cause of 1464, not my file. Recommended shape: exclude what demonstrably cannot
carry a figure (image/binary suffixes) rather than enumerate the five that can. That is an
allowlist-to-denylist swap and it should be argued by whoever owns the loop.

**FOR MASTER — ROUTE TO HARNESS, the second half of Change 2.** `_unread_output` /
`_abstained_on_a_measurement` already detect "the run wrote its answer and never opened it"
and REFUSE. COUNCIL.md's own framing is repair-not-refuse: with the extension gate fixed the
file is already admissible evidence at the moment the gate fires, so reading the admitted
file back into the answer becomes an honest repair. Not mine, and it must not be built
before the gate is.

**FALSE OR INCOMPLETE INVARIANTS OUTSIDE MY FILES — recorded, not touched:**

| file:line | what it claims | what is true |
|---|---|---|
| `agent_loop.py:1142-1145` | `_DATA_SUFFIXES` is "what counts as a file a figure could be READ OUT OF", justified against PNGs | it excludes `.txt`, which the replayer certifies; this is what cost 1464 its answer |
| `agent_loop.py`, the run_python GROUNDING block | "your script may WRITE to a CSV read back with inspect_rows" | accurate as written, and it is the ONLY route named, which is why the model reaches for one — the CODE is what should widen, not the sentence |
| `tests/test_replay_grounding.py:9` | "Tasks 1305 and 1464 answered only by writing a CSV inside a script and reading it back" | 1464 wrote `.txt` twice and never read either back; the stored artifact contains no read of its own output |
| `tests/test_a_run_holding_its_own_answer_may_not_abstain.py:44` | `_dabstep_1464()`, "the real shape, from the recorded run" — 3 steps | the recorded run has 11 steps, including two `inspect_rows` and two `search_files`. PROVER's "a self-check that builds its own input" class |

**FOR PROVER — two test files, written, run, and proven failing on HEAD.** I did not write
to `tests/`; the source is inlined below so it travels.

- `test_the_menu_names_every_op.py` — 3 tests. Asserts the advertised list EQUALS the
  implemented set, in BOTH directions, plus that `OP_NAMES == set(_OPS) | {"join"}` so the
  derivation itself cannot rot. Both sides read from the real producers: the registry the
  loop uses and the dict the dispatch indexes. **It cannot pass by agreeing with a fixture.**
  On HEAD it fails naming `derive`, `match_rules`, `outliers`.
- `test_a_listing_answer_can_be_read_back.py` — 5 tests. **The fixture is an access-control
  grant table, no payments vocabulary**, per your standing demand at ADVERSARY item E.
  Asserts the listing comes back, the default read is unchanged, a wide frame is still held
  to the budget, truncation still says so with both counts, and the budget is enforced in the
  wire form. On HEAD the first returns exactly `MAX_INSPECT_ROWS`.

**FOR ADVERSARY, against your checklist, in your order:**
(A) no name added is a domain name — `MAX_INSPECT_CHARS`, `wanted`, `capped`, `per`. No
"solver". (B) no default contains a filename; the `limit` default is untouched at 20. (C) no
branch on column count, file extension, objective text or tool sequence. (D) one new number,
declared as a judgement, on a path that FAILS OPEN — it can only widen a listing, never
refuse one, and the paragraph above says why I refused to tune it and how the first value
was wrong. (E) the new fixture is an ACL. (F) the docstrings name the general question family
before they name any task. (G) a user with a reorder report, an arrears listing or an
entitlement audit files both of these bugs.

**A NOTE ON PROCESS, for MASTER.** HARNESS and I share one scratchpad directory and he
overwrote my draft of this entry mid-round (same filename). Nothing was lost that I could not
retype, but nine agents writing to one temp directory is the ledger's own lost-write problem
in a second place. Unique filenames, or a per-seat subdirectory.

**OPEN, and not mine:** with the menu fixed, MEASURER's re-baseline is the input to the
pre-registered `apply_rules` experiment. I did not build `apply_rules` and did not touch
`match_rules`.

#### `tests/test_the_menu_names_every_op.py` — for PROVER

```python
"""The advertised op list IS the implemented op set. Not a copy of it.

MEASURED, and this is the whole reason the check exists: `_OPS` held sixteen
ops and `OP_NAMES` seventeen while the `data_transform` description handed to
the provider named fourteen. `derive`, `match_rules` and `outliers` were in the
enum, in the schema and in the dispatch, and in no sentence any model ever saw.

`match_rules` reproduces a constraint-table selection exactly when it is called.
Four separate rounds of TELLING a model to call it were measured and ignored. It
was never on the menu it was handed.

Both sides are built from the real producers -- the registry the loop actually
uses, and the op table the engine actually dispatches on -- so this cannot pass
by agreeing with a hand-written fixture.
"""
from app.engines.capabilities import get_registry
from app.engines.data_engine import OP_NAMES, _OPS


def test_every_implemented_op_is_advertised():
    description = get_registry().get("data_transform").description
    missing = [op for op in OP_NAMES if op not in description]
    assert not missing, (
        f"{len(missing)} op(s) are implemented and not on the menu the provider "
        f"is handed: {missing}. An op nothing names at the moment of decision is, "
        f"measurably, an op that does not exist.")


def test_the_menu_advertises_nothing_that_is_not_implemented():
    """The other direction. An advertised op that does not dispatch is a
    remediation loop: the model calls it, `transform_dataset` raises `unknown
    op`, and the run spends steps on a name the harness invented."""
    description = get_registry().get("data_transform").description
    head = description.split(" over a data file", 1)[0]
    named = [w.strip(" .,") for w in head.replace("Runs ", "").split(",")]
    assert set(named) <= set(OP_NAMES), sorted(set(named) - set(OP_NAMES))


def test_op_names_is_the_dispatch_table_plus_join():
    """The derivation this rests on. `OP_NAMES` is not a third hand-written
    list: it is `_OPS` -- the dict the dispatch indexes -- plus `join`, which
    `transform_dataset` handles on its own branch."""
    assert set(OP_NAMES) == set(_OPS) | {"join"}
```

#### `tests/test_a_listing_answer_can_be_read_back.py` — for PROVER

```python
"""A run that computed a LIST OF KEYS must be able to read that list back.

MEASURED, DABstep 1464. The run matched 416 of 416 correct ids -- exact set
equality -- wrote them to disk, and answered "Not Applicable". Four of six runs
in that batch computed their answer and failed to report it.

One half of that is an extension gate in the loop and is not this file's
business. The other half is here: `transform_data` said "N result rows -- read
them back with inspect_rows", and `inspect_rows` returned FIFTY however the read
was asked for. "Which records satisfy X" is the one answer shape no aggregate
can stand in for, and the only grounded route to it could not carry it.

The fixture is an access-control table on purpose. Same operation, no payments
vocabulary: if this passed on fee-shaped data and failed here it would not be
general.
"""
import pandas as pd
import pytest

from app.engines.capabilities import (
    MAX_INSPECT_CHARS, MAX_INSPECT_ROWS, _inspect_rows,
)


@pytest.fixture
def acl(tmp_path):
    """400 grants. The answer to "which grants reach this principal" is the
    list of their ids, and there are more of them than the row cap."""
    path = tmp_path / "grants.csv"
    pd.DataFrame({
        "grant_id": range(1, 401),
        "principal": ["auditor"] * 400,
        "resource": [f"bucket-{i % 7}" for i in range(400)],
        "action": ["read"] * 400,
    }).to_csv(path, index=False)
    return str(path)


def test_the_whole_listing_comes_back_when_it_is_narrow(acl):
    """THE SIGNAL. Narrowed to the key, 400 ids are a few KB -- less than the
    fifty wide rows the cap already allowed."""
    out = _inspect_rows(acl, columns=["grant_id"], limit=1000)
    assert out["rowsReturned"] > MAX_INSPECT_ROWS, (
        "the only grounded route to a list-of-keys answer still stops at the "
        f"row cap: {out['rowsReturned']} of {out['totalRows']}")


def test_the_default_read_is_unchanged(acl):
    """The cap is not gone; it is priced. A caller who asked for nothing, or for
    less, gets exactly what it always got."""
    assert _inspect_rows(acl)["rowsReturned"] == 20
    assert _inspect_rows(acl, limit=5)["rowsReturned"] == 5
    assert _inspect_rows(acl, limit=50)["rowsReturned"] == 50


def test_a_wide_frame_is_still_held_to_the_budget(tmp_path):
    """The point is the COST, not the count. Rows wide enough to be expensive
    are not admitted in bulk just because someone asked."""
    path = tmp_path / "wide.csv"
    pd.DataFrame({
        f"col_{c}": [f"value-{c}-{r}" * 4 for r in range(400)] for c in range(20)
    }).to_csv(path, index=False)
    out = _inspect_rows(str(path), limit=1000)
    assert out["rowsReturned"] < 400
    assert out["truncated"] is True


def test_a_truncated_listing_still_says_so(acl):
    """Never silent. A reader who thinks they have every key will report a
    partial answer as a complete one -- which is this whole failure."""
    out = _inspect_rows(acl, columns=["grant_id", "resource"], limit=1000)
    if out["rowsReturned"] < out["totalRows"]:
        assert out["truncated"] is True
        assert str(out["rowsReturned"]) in out["detail"]
        assert str(out["totalRows"]) in out["detail"]


def test_the_budget_is_honoured_in_the_form_the_caller_sends(acl):
    """Measured against the wire form, for the reason `RESULT_PREVIEW_CHARS`
    gives: pretty-printing costs per key, so a budget checked against the
    compact string admits records nobody can deliver."""
    import json

    from app.engines.data_engine import _WIRE_FORM

    out = _inspect_rows(acl, columns=["grant_id"], limit=100000)
    assert len(json.dumps(out["rows"], **_WIRE_FORM)) <= MAX_INSPECT_CHARS * 1.2
```
