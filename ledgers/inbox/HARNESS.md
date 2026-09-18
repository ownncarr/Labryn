### [ROUND 1] HARNESS — a step can succeed, cost a step, and leave the run exactly where it was

**Tried:** Read `_reading_ledger` (agent_loop.py:7356), `_attempt_ledger` (:7440),
`_paging_instead_of_querying` (:9935), `_is_a_repeat_of_an_earlier_step` (:10012),
`_produced_something` / the barren guard (:10049), `RunState` (run_state.py),
`recovery.fingerprint`/`meaningful_args`, and walked all 13 steps of
`scripts/benchmarks/dabstep_2768_run.json`. No file in `app/` or `tests/` was touched.

---

**Result:**

**1. What `_attempt_ledger` is and what it excludes.**
It rebuilds, every turn, from `result.steps` (so it cannot scroll away like an
observation): one line per DISTINCT `(tool, meaningful_args)` attempt, with a repeat
count `xN` and the LAST outcome. It carries three warnings — repeats that returned the
same thing, repeats that varied (so the shown outcome is the latest), and a
`(tool, path)` count `>= 3` calling out a file that has eaten the run. Shows the last
10 attempts, label clipped to 90 chars.

Excludes exactly two tools: `read_file` (delegated to `_reading_ledger` by byte range,
with the reason written down — two lines about one call would crowd the prompt and
eventually disagree) and `finish`.

Its `heavy` map has a second, undocumented exclusion: it keys on `args["path"]`, so
**`run_python` is invisible to it** — a script has no `path`. In 2768 three of thirteen
steps were `run_python` against `payments.csv`/`fees.json` and the heavy counter could
not see one of them.

**2. The `read_file` delegation — confirmed, and the byte ledger is currently WRONG.**
Confirmed. `_REPORTS_ITS_OWN_REPEATS = frozenset({"read_file"})` (:580) also takes it
out of the repeat guard, deliberately and with tests: "paging a long document is how
you read a long document."

The structured-vs-prose gap the task asks about is **already closed by a second guard**:
`_paging_instead_of_querying` refuses the 4th page of a `.json/.jsonl/.csv/.tsv/.parquet`
file (`_PAGES_BEFORE_A_SCRIPT = 3`) and names `transform_data` / `inspect_rows` /
`run_python` as the routes. So a byte-range ledger alone genuinely cannot tell prose
paging from structured thrash — but it is not alone. In 2768 that guard was **one step
from firing**: exactly three reads of `fees.json` (steps 9, 11, 12).

What is NOT closed, and is a live defect:

> `_reading_ledger` line 7404: `end = start + min(len(observation), MAX_OBSERVATION_CHARS)`
> — a hardcoded 6,000. The prompt's real cut is
> `delivered(..., cap=observation_cap(self._window_tokens()))` (:5611), which is
> **dynamic**: floor 6,000, ceiling 40,000. This file's own comment at :2842 states the
> measured live value — **28,600 chars**.

Proof from the artifact, not from reading: 2768's read offsets are `0`, `28,604`,
`57,208` — exact multiples of the delivered page, because the cut marker names the
continuing offset. The ledger would report `0-6,000`, `28,604-34,604`, `57,208-63,208`
and `UNREAD: 63,208-531,118 (read_file offset=63208)`. The truth is contiguous
coverage `0-85,812`. Two real consequences:

  * it declares `6,000-28,604` and `34,604-57,208` UNREAD under a header reading
    "ALREADY READ THIS RUN — do not read these bytes again", inviting the exact re-read
    it exists to prevent, over ~45 KB of a rule table;
  * its continuation pointer `offset=63208` is wrong by 22,604 bytes — following it
    re-reads bytes the run already holds.

Second latent bug in the same 15 lines: `merged[-1][1]` feeds the UNREAD line, so
**interior gaps are never reported at all**, only the tail. A run that skipped around is
told the front of the file is covered.

This one is not model waste. The harness manufactures it.

**3. Walk of `dabstep_2768_run.json` — where progress stopped, and what noticed.**
Status `complete`, stopped `finished`, answer `"Not Applicable"`, gold `D`, and
`answer_certified: true` with `evidence_count: 5` (WARDEN's lane; noted, not claimed).

| # | tool | ok | what it bought |
|---|---|---|---|
| 1 | profile_dataset(payments.csv) | T | real orientation, grounds |
| 2 | screen_leakage | T | grounds |
| 3 | read_file(manual.md) | T | the fee formula, in full (22,126 chars, one read) |
| 4 | inspect_rows(payments.csv) | T | column list — largely a restatement of step 1 |
| 5 | map_relationships | F | refused by scope guard |
| 6 | transform_data join fees.json | F | `unhashable type: 'list'` — **the real event** |
| 7 | run_python | F | `idxmin` on an empty frame |
| 8 | run_python | **T** | stdout `{"error": "No fee rules matched"}` + `GROUNDING: REFUSED` |
| 9 | read_file(fees.json, 0) | T | page 1 |
| 10 | run_python `f.seek(28604); f.read(2000)` | T | bytes at 28,604 |
| 11 | read_file(fees.json, 28604) | T | **the same bytes again, different tool** |
| 12 | read_file(fees.json, 57208) | T | page 3 |
| 13 | read_file(payments-readme.md) | T | a 1,719-char readme it had already profiled |

**The run stopped making progress at step 6 and knew it at step 8.**
Step 6 is the standing order's recorded defect: a rule table whose empty cells mean
*unscoped* cannot be joined, so `join` threw on the list-valued cells. Step 8 is the
decisive one — it **SUCCEEDED**, and its content was the run's own admission that the
matching produced nothing. `ok=True`, non-empty, not a byte-identical repeat, not the
4th page of a queryable file: every guard in the file was correctly silent.
`grounding_kind` was None and `produced` was empty — the run's holdings did not grow by
one row.

Steps 9-13 are five steps of hunting for why, and **not one of them grew the holdings
either**. Steps 10 and 11 fetch the identical byte range through two different tools:
`_reading_ledger` cannot see step 10 (`run_python`), `_attempt_ledger` cannot see step
11 (`read_file`), and `_is_a_repeat_of_an_earlier_step` requires same tool + same
fingerprint + byte-identical observation, so it misses all three ways at once.

**What noticed: nothing.** Six consecutive successful steps after the run was already
stuck, and the only thing that would have intervened — `_paging_instead_of_querying` —
needed a fourth read of `fees.json` that never came.

**4. The sub-cases of "succeeded but answered nothing", with AVAILABLE signal.**
Available means already in memory at `_execute`: no model call, no new plumbing.

| # | sub-case | signal that already exists |
|---|---|---|
| A | **Null-result success** — ran, returned content, and the content states an absence (0 rows, no match, an error payload inside a successful result). 2768 step 8. | `len(self.ledger.items)` unchanged + `Step.produced == []` + `grounding_kind is None`. No parsing of "no rows" needed — the absence shows up as *nothing accrued*. |
| B | **Cross-tool content duplicate** — the same bytes re-fetched by a different tool or a different argument spelling. 2768 steps 10/11. | Normalised content of every prior `step.observation`, already in `steps_so_far`. Must key on CONTENT, not call identity — call identity is precisely what differs. |
| C | **Same idea, four spellings** — each call returns different content, all of it about the same object; every call succeeds. Named in `_attempt_ledger`'s own comment (DABstep 1681). | The existing `(tool, path)` counter — but it must take the target from ANY path-shaped argument and from paths appearing in `code`, or `run_python` stays invisible. |
| D | **Progress without accrual** — the general case containing A, B and C: after the step the run holds exactly what it held before. | Evidence-ledger length delta, `Step.produced`, and observation novelty. All three already recorded. |
| E | **Accrual without applicability** — a real measurement entered the ledger, of the wrong thing. | **NOT AVAILABLE.** Requires the objective's semantics. Any detector for this is a wish; it belongs to WARDEN's adjudication, not to the step lifecycle. Named here so nobody builds it by accident. |
| F | **Manufactured waste** — the harness's own board reports coverage falsely (finding 2). | Exact and available: `observation_cap(self._window_tokens())` plus gap-aware span merging. |

**5. The detector: the ACCRUAL LEDGER.**
One bit per step: *did the run's holdings grow?* Sited in `_execute`, the single funnel
every tool and every subagent passes through — the same argument `_produced_something`
already makes for itself ("here, not in thirty branches").

*Observes*, per step, three numbers already in hand:

  * `d_evidence` = `len(self.ledger.items)` after minus before (the codebase already
    takes exactly this delta at :9921 for provenance);
  * `d_files` = paths in `Step.produced` not already in `state.model_written`;
  * `novel` = the fraction of the observation's content-shingles not seen in any earlier
    observation this run. Normalise whitespace, hash 64-char shingles every 32 chars into
    a run-scoped set (stdlib `hashlib` + `set`, O(len), no dependency). Observations
    under ~200 chars are exempt — too short to measure, and the exact-repeat check
    already owns them.

*Concludes*: the step **accrued** iff `d_evidence > 0 or d_files > 0 or novel >= NOVELTY_FLOOR`.
Otherwise it is **hollow**. `hollow_steps` is a consecutive counter in `RunState`,
declared beside `barren_steps`, in `_WINDOWED`, reset on any accrual — same shape, same
scope, same rule. It is the non-empty sibling of the fact that record already keeps.

*Does* — and this is the part that is not advice:

  1. Hollow 1 and 2: **nothing**. Recorded, silent. Learning that a thing is absent is
     legitimate work, exactly as the first empty file is.
  2. Hollow 3 (`_MAX_BARREN_STEPS`, the threshold already justified by measurement): the
     step is **refused** — `ok=False`, `error_class="ProducedNothingNew"` — by the same
     mechanism the barren guard uses. The run does not get to spend a 4th step in the
     hole, and `recovery` then owns the repetition, which it already does for failures.
     The observation content is KEPT, as `_produced_something` keeps it: the model is not
     deprived of what it fetched, only stopped from fetching it again.
  3. The harness-does-the-conversion half: on that refusal, **the tool that produced the
     streak is dropped from the offered schema for one turn** via `_reachable_this_turn`.
     Precedent is in this file — `_GROUND_BY` already narrows the offered tool set to the
     ones that can ground. A model cannot emit a tool that is not in the schema, so this
     changes behaviour where a sentence does not. `sensitivity_clashes` records this
     repo's starkest measurement of why: the run was handed the correct number, labelled,
     and answered with the wrong one.

*Avoids false positives on legitimate repetition* — each by construction, not by tuning:

  * **Paging a long document**: every page is bytes never seen → `novel` ≈ 1.0 → accrued,
    always. (Second reason finding 2 must be fixed first: with 6,000-char span arithmetic
    against a 28,600-char delivery, honest paging can be scored hollow. The detector
    inherits the ledger's error.)
  * **Write-then-verify**: the read after a write returns content that did not exist →
    novel; and the write itself set `d_files`.
  * **Learning an absence**: costs one or two hollow steps, which are free.
  * **Retry after failure**: `not ok` resets, as the barren guard already does — two
    engines must not speak about one problem.
  * **A confirming re-measurement**: appends an evidence row → accrued. Judgement call,
    written down: confirming a measurement is cheap and legitimate.
  * **Interleaving**: the streak resets on ANY accrual, so a run that alternates is never
    touched. Only three in a row is a loop.
  * Knows nothing about tools, tasks, file types or benchmarks. Three integers.

**6. Proof plan — designed before the code, two-sided so a broken detector fails it.**

  **A. Replay over the stored corpus, no LLM.** Feed each stored run's steps through the
  accrual rule alone. Pass requires BOTH:

  * it fires on the known-thrash runs — on 2768 it must mark steps 9-13 hollow and refuse
    at the third consecutive one, ending the run short of 13 steps;
  * it fires **zero** times on the runs the harness got right (1464, named in the code as
    answering 416 ids correctly from one `run_python`; the `_papers` paging runs).

  A rule tuned only on failures passes half of this. That is the point of the other half.

  **B. Mutation, because this repo's own rule is that a test which kills no mutant proves
  nothing.** Each of these must be killed by A:

  * `novel` pinned to 1.0 → 2768 stops firing → half 1 fails.
  * `novel` pinned to 0.0 → good runs fire → half 2 fails.
  * threshold 3 → 1 → document paging fires at page 2 → half 2 fails.
  * drop `d_evidence` from the accrual test → a run that grounded every step fires → half
    2 fails.
  * streak not reset on accrual → the fixture `accrue, hollow, hollow, accrue, hollow,
    hollow` must not fire, and does.

  A surviving mutant means the check is decoration.

  **C. The input the detector rests on gets its own test.** Two `read_file` steps at
  offsets 0 and 28,600 on a 100 KB file, `_window_tokens()` stubbed to 131,072; assert the
  ledger reports contiguous `0-57,200` and continuation `offset=57200`. Today it reports
  `0-6,000`, `28,600-34,600`, UNREAD from 34,600. **This test fails on current `main`** —
  which is what makes it a test rather than a description. A second case with a deliberate
  gap must show the gap in the UNREAD line.

  **D. The standing order's control.** Measure the detector over BLADE and `_papers`
  traces as well. If it only ever fires on DABstep, it has learned the benchmark and must
  not ship.

  **E. Threshold from data, not taste.** Sweep `NOVELTY_FLOOR` 0.05-0.50 under A and report
  the BAND over which the two-sided condition holds, not just the chosen value. A narrow
  band means a fragile detector and is itself a reason to stop.

  Cost constraint: zero extra model calls, three integers per step. If PULSE measures
  otherwise, it is the wrong design.

---

**Why:** Four guards watch the step lifecycle, and each asks a question that a
successful, non-empty, non-identical step passes: did the tool throw (`ok`), did it
return anything (`barren`), is this call byte-identical to an earlier one
(`_is_a_repeat_of_an_earlier_step`), is this the 4th page of a queryable file
(`_paging_instead_of_querying`). None asks whether the run HOLDS more than it did. 2768
passed all four for six consecutive steps after it was already stuck, because being stuck
is not any of those four things. The holdings delta is the missing question, and every
term of it is already recorded — the evidence ledger's length, `Step.produced`, and the
observations themselves.

**Leaves behind:**

1. **`_reading_ledger` uses a constant the tool it tracks stopped obeying** — 6,000 vs a
   measured live 28,600. Wrong coverage AND a wrong continuation offset. Round 2, small.
2. **Interior gaps are invisible** in the same function — only the tail is ever reported
   UNREAD.
3. **`_attempt_ledger`'s heavy counter cannot see `run_python`**, because it keys on
   `args["path"]`.
4. **Cross-tool duplicate fetching is invisible to every guard** — proven by 2768 steps
   10/11, the same bytes through two tools.
5. **Sub-case E (accrual of the wrong thing) is not detectable from run state.** For
   WARDEN. Do not let anyone build it here.
6. `answer_certified: true` on `"Not Applicable"` with `evidence_count: 5` — WARDEN's,
   flagged not claimed.
7. CLAIMS for Round 2, if MASTER agrees: `_reading_ledger`, `_attempt_ledger`,
   `_produced_something`, and `RunState.hollow_steps`.

---

### [ROUND 2] HARNESS — the enum and the branch set are one set now, and the reading ledger measures the page it actually delivered

**Tried:** Two changes in `app/engines/agent_loop.py` (the only file I touched under
`app/`), plus one new test file of my own, `tests/test_harness_round2.py`. No other
agent's file was opened for writing.

`agent_loop.py`: **12,618 → 12,618 lines.** The cap held exactly. Everything I added
was paid for out of my own prose plus two de-duplications in my lane (`_ALWAYS_PRECISE`
stopped restating the probe table that lives under `REQUIRED_ARGS`; `_next_action`
stopped restating the catch-all rationale that now lives at its source). `git diff`
against HEAD reports +135/−56 on the file, of which the other agent's uncommitted
working-tree diff is +79/−0.

---

## CHANGE 1 — THE ENUM/BRANCH INVARIANT

**One line of code.** `compressed_action_schema` ended with

```python
return _as_union(out, reachable | _ALWAYS_PRECISE)
```

and now ends with

```python
return _as_union(out, set(out["properties"]["tool"]["enum"]))
```

**The invariant is now established BY CONSTRUCTION, not by a rule anyone has to keep.**
`_as_union` derives its branches from the enum it is handed, and it is handed the enum.
There is no second set to drift.

### FIRST, VERIFYING THE CLAIM I WAS TOLD TO VERIFY

MASTER's brief said `test_precedence` "gets NO BRANCH". That is not what the code did,
and the difference matters. It got the **catch-all** branch at `_as_union`'s tail —
`tool.enum` = every non-precise tool, `required: ["thought", "tool"]`, and every
property any of those tools owns. So it was in a branch, and that branch stated, in
the only terms a constrained decoder reads, **that `test_precedence` requires nothing**
and that `value_key` and `values_path` are things it might take.

The note at `:9382-9391` is therefore **accurate about what it claims** — I checked it
rather than trusting it. `compressed_action_schema({'profile_dataset','finish'})` really
does admit `read_file`; the catch-all really does keep the enum whole. What the note
never claimed, and what nobody had separated, is that **EMITTABLE and UNSPECIFIED are
two different properties**. The note defends the first. Only the first was ever needed.
The `_ALWAYS_PRECISE` comment had already found the same pathology one tool at a time
("every junk key in the traces — `query`, `pattern`, `url`, `value_key`, `verdict` — is
drawn from that bag") and closed it for `search_files` alone, on a budget argument.

### THE DIRECTION, CHOSEN ON MEASUREMENT

I measured all four shapes on the alpha scenario the ceiling test pins (one CSV, an
affordance block naming `test_precedence`), through `preamble_tokens`, which is the
number a call actually pays:

| shape | wire schema | preamble | verdict |
|---|---|---|---|
| today (branch = `reachable \| _ALWAYS_PRECISE`) | 3,447 | 8,628 | the defect |
| **one branch per enum tool** | **3,897** | **9,078** | **chosen, +450** |
| catch-all grouped by `REQUIRED_ARGS` signature | 3,962 | 9,143 | WORSE than full |
| per-tool branches carrying only required args | 3,676 | 8,857 | drops optional keys |
| per-tool, descriptions stripped off unreachable | 3,820 | 9,001 | saves 77, not enough |

Two results worth keeping:

* **Grouping the catch-all by required-argument signature is more expensive than not
  grouping at all.** It looks like the thrifty option and is not: `path`, `target` and
  `url` are owned by many tools, so every group re-declares them. Measured, not
  assumed.
* **The "thin branch" (required args only) is the cheapest and is wrong.**
  `list_files(pattern)` would be offered a branch with no `pattern` in it, and a
  validating provider drops an undeclared key — the exact defect four separate comments
  in `ACTION_SCHEMA` already record costing `args`, `name`, `query`, `slug` and
  `value_key`.

**Removing branchless tools from the enum was rejected on measurement, not taste.**
With no dataset and no affordance, `reachable_tools` returns five tools —
`run_python`, `read_file`, `write_file`, `finish`, `delegate` — and **not one of them
acquires anything**. `fetch_source`, `web_search` and `read_document` would all leave
the enum on turn 1 of an empty workspace. That trade buys the invariant by taking away
every route into the product.

### WHAT IT COSTS AND WHY IT IS THE RIGHT PURCHASE

+450 tokens, **in the stable prefix, cached, paid once per run**, against 37 steps that
each re-sent a full ~9,000-token preamble and returned `InvalidArguments`. The
precedent for exactly this trade is written in `test_prompt_compression.py` already, by
whoever bought the union the first time: *"the union repeats each property once per
branch that takes it, so it costs roughly 1,400 tokens more — in the CACHED prefix,
paid once per run… Buying argument completeness with cached tokens is the right trade,
and a size target that forbids it is optimising the number that is not the problem."*

A second, unpriced gain: the branch **structure** no longer depends on `reachable`, so
the part of the stable prefix that used to change when a credential appeared or a model
was fitted now does not. Only descriptions still move.

**PULSE's envelope:** zero model calls, zero per-step work, nothing added to any
per-step path. Change 2's one new call (`observation_cap(self._window_tokens())`) is
once per TURN, resolves through local lookups only (`detect_window` reads an attribute,
a setting, a vendored table), and the ledger it feeds is in `volatile`.

### THE FOUR ESCALATING SCOLDS ARE NOW DEAD CODE FOR THIS FAILURE CLASS

Named, not deleted (SCULPTOR holds deletions):

1. `agent_loop.py:~11480` — `"test_precedence needs 'feature' and 'target'..."`, and its
   twelve siblings at `:10213, :11089, :11685, :11851, :11901, :11928, :11954, :12157,
   :12365, :12386, :12452, :9767`.
2. `agent_loop.py:~5187` — the `specification_of` append, *"`<tool>` was on one line
   this turn, so you have its signature but not its conditions."*
3. `recovery.py:~370` — `ESCALATE` on the first identical retry of an
   `InvalidArguments` call.
4. `recovery.py:~345` — `REFUSE` on circling, *"NOT RUN. `<tool>` has failed N DIFFERENT
   ways this run… each time with different arguments."* Its own comment names the
   measurement this change is aimed at: *"`crofoot` spent 15 of its 21 steps on
   `test_precedence` returning InvalidArguments."*

A payload missing a required argument can now only reach guard 1 if the provider
ignored the schema. They stay as the runtime backstop, which is what `REQUIRED_ARGS`'
own comment says they are for.

---

## CHANGE 2 — THE READING LEDGER

Three defects, fifteen lines, in `_reading_ledger`.

1. **The page width.** `end = start + min(len(obs), MAX_OBSERVATION_CHARS)` → `min(len(obs), cap)`
   where `cap = observation_cap(self._window_tokens())`, hoisted once per ledger. The
   same expression `delivered` uses at `:5611`.
2. **Interior gaps.** `UNREAD` was computed from `merged[-1][1]`, so only the tail was
   ever reported. It is now the complement of the merged spans, and the continuation
   offset is the FIRST hole rather than the end of the last span.
3. **The docstring.** *"Derived from `result.steps`, so it cannot drift from what
   actually happened"* → corrected, not removed, to say what is true: it cannot invent
   a read that never happened, and it DID drift about the size of one, because a page's
   width is a second fact and it was written down twice.

**A fourth, found while verifying rather than reading:** the file's own comment at
`:2842` and my Round 1 report both state the live cap as **28,600 chars**. It is
**28,835** today for a 131k window — the shares moved and the comment did not. My test
derives the cap instead of pinning it, for exactly this reason. `:2842` is in my lane
and I have left the number alone this round rather than spend lines on it; flagging it
so it is on the record.

---

## PROOF — `tests/test_harness_round2.py`, 7 checks, run BOTH ways

Run against `main` with my `agent_loop.py` stashed out, and again with it in:

```
stashed (before):  5 failed, 2 passed
applied  (after):  7 passed
```

The two that pass both ways are deliberate controls, and they are the half that makes
this a test rather than a demonstration:

* `test_the_whole_enum_is_still_emittable` — passes before AND after. It is the guard
  against the fix I did not take: if anyone closes this gap by shrinking the enum, this
  goes red.
* `test_a_small_window_still_pages_at_the_floor` — passes before AND after. With an
  unknown window `observation_cap` returns `MAX_OBSERVATION_CHARS`, and the ledger must
  still report 6,000-char pages honestly. It is what stops the fix being "replace one
  constant with a bigger constant".

The five that flip:

| check | before | after |
|---|---|---|
| `test_every_tool_in_the_enum_declares_what_it_requires` | every tool outside `reachable \| _ALWAYS_PRECISE` has `required: [thought, tool]` | all 30 declare their `REQUIRED_ARGS` |
| `test_a_tool_is_not_offered_another_tools_arguments` | `test_precedence` offered `value_key`, `values_path` and ~30 more | offered only what it owns; `feature`+`target` required |
| `test_the_ledger_measures_the_page_the_model_was_handed` | `read 0-6,000, 28,604-34,604, 57,208-63,208` | `read 0-85,812`, `UNREAD: 85,812-531,118` |
| `test_an_interior_gap_is_reported_not_just_the_tail` | `read 0-6,000, 50,000-56,000 UNREAD: 56,000-100,000` | `UNREAD: 10,000-50,000 … (offset=10000)` |
| `test_a_fully_covered_file_still_says_so` | `UNREAD: 6,000-20,000` on a file it holds whole | `(whole file seen)` |

These are PROVER's the moment they are wanted; the file is mine only so that nobody
else's test file moved this round.

---

## HANDOVER TO PROVER — THREE failures my change causes, plus two I inherited

CORRECTED after re-running against the finished diff: the first draft of this heading
said five were mine. Measured, **three are** (1, 2 and 3 below) and **two are the
working tree's** (4 and 5). I edited no test.

1. **`test_prompt_compression.py::test_the_preamble_stays_smaller_than_the_uncompressed_prompt`**
   — `9,078 tokens against a ceiling of 8,640`. The RATIO half of the same test still
   passes (9,078 ≤ 0.89 × 10,826). Only the pinned absolute fails. 9,078 is 28.4% of
   `DEFAULT_WINDOW_TOKENS`, so `PREAMBLE_WINDOW_SHARE` would go 0.27 → 0.285. That
   file's own log records three previous increases, each buying a measured behavioural
   fix, and a note that a further increase "should be resisted". **I am not asking for
   it to be waved through. I am reporting the number and the trade: 450 cached tokens
   against 53 of 101 steps.** MASTER's call, not mine.
2. **`test_a_tool_that_cannot_run_yields_to_one_that_can.py::test_an_unreachable_tool_is_not_a_reason_to_stop_looking`**
   — asserts `_tool_branch("read_page", DATASET) is None`. That literally pins "an
   unreachable tool has no branch", which is the defect. **The behaviour it actually
   protects still works** — I checked: `_tool_that_can_run` returns early only when
   `branch[1] <= supplied`, and `read_page` requires `url` which is not supplied, so
   the reroute to `read_file` still happens. The assertion needs to become
   `_tool_branch("read_page", DATASET)[1] == {"url"}`.
3. **`test_a_grep_for_a_tool_name_is_not_a_declaration.py::test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts`**
   — now flags `knowledge_context`. It is a TRUE positive of the test's letter and a
   false one of its spirit: `knowledge_context()` genuinely takes no arguments, and the
   residue guard it worries about is not vacuous for it — `_tool_named_in_payload`
   requires a non-empty residue AND `residue <= accepted`, and with `accepted == set()`
   those two are contradictory, so nothing can route there. The test predates the
   "residue must exist" fix. The exemption should be derived (`REQUIRED_ARGS[t] == ()`
   and no owned properties), not a name.
4 & 5. **`test_a_dropped_argument_is_not_a_success.py::test_the_map_is_read_off_the_dispatcher_not_written_beside_it`**
   and **`test_prompt_compression.py:616::test_a_compressed_tool_can_still_be_pinned_by_the_schema`**
   — **NOT MINE.** Pre-existing in the working tree, as MASTER relayed. My verdict,
   since I was asked for one: **the `path` line in the `search_files` branch of
   `_dispatch` is CORRECT and should stay.** It honours an argument that was measured
   being silently dropped (DABstep 1753, `search_files(regex=..., path='data/fees.json')`
   scanning `**/*` and answering about the whole workspace), and it says so in the
   observation. `search_files` therefore really does read `path`, the derived map is
   right, and it is the two contracts that are stale. Note the knock-on the second
   failure is reporting: `path` is now owned by an `_ALWAYS_PRECISE` tool, so its
   description rides in every call. That is a real token cost of the other agent's diff,
   not of mine, and it is inside the 9,078 I measured.

---

**Why:** both changes are the same defect and it is the round's defect. One fact,
written twice, and the system acts on the copy. The tool's argument contract is written
in `REQUIRED_ARGS` and in the branch the model is shown, and they disagreed for every
tool but one. The page width is written in `MAX_OBSERVATION_CHARS` and in
`observation_cap`, and they disagreed by 22,835 characters. Neither fix adds a
capability, a tool, or a sentence of advice to the model — the first one *removes* the
bag of other tools' arguments that the model was demonstrably filling from, and the
second stops the harness telling the run that it has not read what it is holding.

**Leaves behind:**

1. **`_ALWAYS_PRECISE` is dead** — nothing widens any more. Constant + comment, ~13
   lines. SCULPTOR.
2. **`_as_union`'s catch-all `rest` branch is dead on every call this loop makes** —
   `rest` is always empty now. ~28 lines including its comment. It is still correct
   general behaviour for a caller passing a narrower `precise`, so I did not take it.
   SCULPTOR decides.
3. **The four escalating scolds above are dead for the missing-argument class.**
   SCULPTOR, after a re-measure — not before, because their value is now empirical.
4. **`agent_loop.py:2842` says the live observation cap is 28,600. It is 28,835.**
   Mine, deliberately unspent this round.
5. **Round 1's open items are still open:** `_attempt_ledger`'s heavy counter cannot see
   `run_python` (it keys on `args["path"]`), and cross-tool duplicate fetching is
   invisible to every guard (2768 steps 10/11, the same bytes through two tools).
6. **No accrual detector was built.** Ruling accepted.

---

## ADDENDUM — two items MASTER routed to me mid-round, both landed

### A. CONTAMINATION REMOVED from two model-facing strings

`data/fees.json` was in two strings **the running system hands to the model**, and one
comment. Corollary 1 of the standing order, arrived via the working tree's
`search_files` change:

* `ACTION_SCHEMA["properties"]["glob"]["description"]` — shipped in the wire schema of
  **every call of every run in every workspace**.
* the `search_files` both-scopes refusal in `_dispatch`.

Both now read `'docs/notes.md'` / `'**/*.md'`. **The lesson survives intact** — "it can
name ONE file or many, and this is how you search a single file" is the general thing
that example teaches, and it is still taught. What changed is a path no task owns.

The COMMENT at `:10215` (`# called search_files(regex=..., path='data/fees.json')`) is
left, as instructed and as the corrected standing order 2 requires: a filename in a
comment is provenance for a measurement; in a string the system can read it is
contamination. The same rule leaves the `fees.json` references in `_reading_ledger`'s,
`_nothing_matched_a_rules_table`'s and `_selected_from_a_rules_table`'s docstrings,
which quote measured run output. **Net zero lines.**

### B. `NotRelevant` → `NotApplicableHere`. One word, and one of the seven pre-existing failures is gone.

`agent_loop.py:11866` — `map_relationships` refusing an objective that does not ask for
a relationship map — returned the error class `NotRelevant`, which appears **exactly
once in the entire repository** and is in no classification table. `recovery` could
therefore form no opinion about that refusal at all, so it fell through to the
"unrecognised class" path: the most forgiving reading any known class gets.

**I did not add it to `LEGACY_ERROR_CLASSES`** — that is `recovery.py` and not mine, and
more importantly a synonym is the wrong fix. `NotApplicableHere` already carries these
exact semantics, in its own comment: *"THE TOOL IS FINE AND THIS WORKSPACE IS NOT THE
PLACE FOR IT. No argument changes that, so it is TERMINAL rather than
retryable-modified."* That is precisely this refusal — the objective will not change
because the model re-sends `path`. So the fix is to stop inventing a second word for a
thing the vocabulary already names, which is the round's own defect class one level up.

`tests/test_recovery.py::test_every_error_string_the_loop_can_return_is_classified`
**now passes**, along with `test_relationships.py` and `test_relationships_wiring.py`
(82 passed in that group). PROVER's list of seven pre-existing failures is six.

### C. Noted, not acted on

`_PAGES_BEFORE_A_SCRIPT` has no real guard — `test_paging_a_file_a_script_could_query.py`
computes its expectations from the constant, so the constant can take any value and the
test moves with it. That is PROVER's file. I read `_paging_instead_of_querying` in
Round 1 and it was **one step from firing** on task 2768 (exactly three reads of the
same file, threshold three), so the value of that constant is load-bearing and is
currently unpinned. Worth a mutation-proof test before anyone tunes it.

---

## THE TEST-SUITE RESULT, HONESTLY

**I could not complete a full-suite run, and I am not going to report a number I did
not see.** The machine is running five other agents' suites concurrently — ~20-26
`python` processes throughout. My first full run reached 30% in 40 minutes and was
still crawling; a second reached 6% and stalled. That is contention, not my diff, and
PROVER's own warning about one load-sensitive test applies with much more force here.
`pytest-timeout` is not installed, so there is no way to bound it.

**What I DID run, with the finished diff in place:**

| group | result |
|---|---|
| `test_harness_round2.py` (mine) | **7 passed** (5 of the 7 fail on `main`) |
| `test_recovery` + `test_relationships` + `test_relationships_wiring` + `test_search_files` + mine | **82 passed** |
| the 10 files that pin the schema, the contracts and reachability | **137 passed, 6 failed** |

The six, attributed:

* **mine, and each pins the defect Change 1 removes:** `test_prompt_compression::test_the_preamble_stays_smaller_than_the_uncompressed_prompt`,
  `test_a_tool_that_cannot_run_yields_to_one_that_can::test_an_unreachable_tool_is_not_a_reason_to_stop_looking`,
  `test_a_grep_for_a_tool_name_is_not_a_declaration::test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts`.
* **the working tree's, not mine:** `test_prompt_compression::test_a_compressed_tool_can_still_be_pinned_by_the_schema`,
  `test_a_dropped_argument_is_not_a_success::test_the_map_is_read_off_the_dispatcher_not_written_beside_it`.
* **pre-existing, on PROVER's own list:** `test_reachability::test_starting_a_run_keeps_the_reading_it_paid_for`.

A full run is still going in the background; its output accumulates at
`C:\Users\Admin\AppData\Local\Temp\full_suite.txt` if anyone wants it later. The
command is `.venv/Scripts/python.exe -m pytest -q -p no:randomly` from `backend/`.
**Run it on a quiet machine before trusting any timing-sensitive verdict**, mine
included.

---

## CORRECTION — THE FULL SUITE FINISHED AFTER I FILED. THE NUMBER, AND I WAS UNDER-COUNTING MY OWN DAMAGE.

The background run completed: **16 failed, 5,737 passed, 5 xfailed, in 58m54s.** The
section above says I could not report a number. I can now, so here it is, and the first
thing it does is correct me.

**I said three failures were mine. Five are.** The two I missed are the same ceiling
again:

* `test_an_empty_string_is_not_an_argument.py::test_it_costs_nothing` — `assert 8895 <= 8640`
* `test_the_schema_describes_what_can_be_skipped.py::test_the_swap_did_not_cost_tokens` — `assert 8895 <= 8640`

Single-assertion failures, both, and both on the +450 tokens Change 1 buys. I did not
see them because I ran the ten files that pin the schema by NAME, and the names of
these two are about empty strings and about skippable properties. **A subset chosen by
what a file appears to be about is not a substitute for running the suite.** That is my
error, not the suite's, and it is worth recording because it is exactly the failure mode
the council spent Round 1 on: I reasoned from a label instead of running the thing.

### AND THE MISS IS ITSELF A FINDING — FOR PROVER, AND IT IS THIS ROUND'S DEFECT CLASS

**The 8,640 ceiling is written in THREE places, and only one of them derives it:**

| where | form |
|---|---|
| `test_prompt_compression.py:129` | `int(DEFAULT_WINDOW_TOKENS * PREAMBLE_WINDOW_SHARE)` — derived |
| `test_an_empty_string_is_not_an_argument.py:162` | `<= 8640` — **bare literal** |
| `test_the_schema_describes_what_can_be_skipped.py:126` | `<= 8640` — **bare literal** |
| `test_the_flow_record_spans_a_run.py:145` | `8640` in a comment |

So moving the ceiling means moving three numbers, two of which are magic literals that
no reader of `PREAMBLE_WINDOW_SHARE` would ever find. A fact written in three places,
two of which the system will not update — **the exact class this whole round is about,
living in the suite that is supposed to catch it.**

`tests/test_pipeline_schedule.py:412` already forbids precisely this pattern for a
different constant: *"`staleAfterSec` had three independent copies of 86400"*, and it
greps the source to make sure they stay gone. The suite knows the rule and does not
apply it to its own ceiling. If MASTER moves `PREAMBLE_WINDOW_SHARE`, the two literals
must become imports of `ALPHA_RUN_CEILING`, or the next person to touch it will move one
number and think they are done.

### THE FULL ATTRIBUTION, ALL SIXTEEN

**Mine — 5, every one a single assertion against a behaviour Change 1 removes:**
`test_prompt_compression::test_the_preamble_stays_smaller_than_the_uncompressed_prompt`,
`test_an_empty_string_is_not_an_argument::test_it_costs_nothing`,
`test_the_schema_describes_what_can_be_skipped::test_the_swap_did_not_cost_tokens`
(all three the same 8,640 ceiling, 8,895–9,078 depending on the scenario);
`test_a_tool_that_cannot_run_yields_to_one_that_can::test_an_unreachable_tool_is_not_a_reason_to_stop_looking`;
`test_a_grep_for_a_tool_name_is_not_a_declaration::test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts`.

**The working tree's `search_files` change — 2:**
`test_a_dropped_argument_is_not_a_success::test_the_map_is_read_off_the_dispatcher_not_written_beside_it`,
`test_prompt_compression::test_a_compressed_tool_can_still_be_pinned_by_the_schema`.

**Pre-existing, on PROVER's list — 6 of the original 7:**
`test_reachability::test_starting_a_run_keeps_the_reading_it_paid_for`,
`test_upload_and_run_state_survive::test_an_already_poisoned_row_is_healed_at_boot`,
`test_a_cancelled_run_is_not_left_running` x3,
`test_llm_layer::test_provider_call_has_a_labrynn_wall_clock_timeout`.
**The seventh, `test_recovery::test_every_error_string_the_loop_can_return_is_classified`,
is fixed** — item B above.

**Not mine and on nobody's list — 3.** Flagged, not claimed, and the middle one looks
like it is WARDEN's certification work landing mid-run:
`test_a_run_reports_its_own_health::test_each_door_says_what_to_do_about_it[uncertified-gate.blocking]`
(the gate key `blocking` — instance #2 of the Round 1 table),
`test_a_run_leaves_a_record_worth_keeping::test_a_healthy_run_reads_as_healthy`,
and `test_deep::test_the_time_estimate_counts_optimiser_steps_not_rows`, which is the
load-sensitive test PROVER named and which ran under 20+ concurrent processes.

**CAVEAT THAT MATTERS:** this run executed against a working tree in which five other
agents were editing `app/` concurrently (`run_health.py`, `capabilities.py`,
`antihallucination.py`, `engines/__init__.py`, `data_engine.py`, `retriever.py`,
`moonshot.py`, `api/`). The three unattributed failures are most likely theirs, in
flight. Nobody should treat 16/5737 as a verdict on any single diff, including mine.

---

### [ROUND 3] HARNESS — a file extension was deciding whether a correct answer could be cited, and the model was told a capability it has does not exist

**Tried:** three changes in `app/engines/agent_loop.py` (the only `app/` file I
touched) and one new test file of my own, `tests/test_harness_round3.py`.
Everything below was verified by EXECUTION, not by reading a comment — including
the two claims that were routed to me as already established.

**Line delta: 12,763 → 12,763. Net zero.**

A note on the cap before anything else: the brief says *"capped at 12,618 and may
only fall"*. **The file was at 12,763 when I opened it** — the user's own merge
(`b6c44d0`) added 145 lines. The stated cap is stale, and I cannot meet it
without deleting other people's code. I held myself to the INTENT instead: no net
growth from my Round 3 edits, paid for out of my own Round 2 prose. If the cap is
meant literally it needs restating against HEAD.

---

## CHANGE 1 — `_DATA_SUFFIXES` becomes `_SKIPPED_FOR_REPLAY`. The gate is inverted.

```python
_DATA_SUFFIXES = (".csv", ".json", ".jsonl", ".parquet", ".tsv")      # was
if not str(_out).lower().endswith(_DATA_SUFFIXES): continue

_SKIPPED_FOR_REPLAY = (".png", ".jpg", ".jpeg", ".gif", ".svg",       # is
                       ".webp", ".pdf", ".pkl", ".joblib", ".h5", ".zip")
if str(_out).lower().endswith(_SKIPPED_FOR_REPLAY): continue
```

**WHY A DENY-LIST AND NOT A DERIVED ALLOW-LIST.** I first built this as
`wt.TEXT_SUFFIXES | {".parquet", ...}` — shorter, derived from an existing fact,
and exactly the shape this council prefers. **I threw it away, and the reason is
the whole point of the change.** An allow-list fails CLOSED: an unlisted
extension is silently dropped, which IS the bug — `.txt` cost DABstep 1464 its
416 correct ids. A deny-list fails OPEN: an unknown extension costs one `verify`,
cached per path. When one failure mode costs a correct answer and the other costs
a cached function call, take the cheap one even when it is the longer list.

**AND I CUT THE LIST DOWN.** My first version had 25 entries — `.7z`, `.dll`,
`.exe`, `.pyc`, `.onnx`, `.tar`. A sandbox script does not write a `.dll`. Eleven
entries cover what a `run_python` step actually produces: plots, a PDF, a pickled
model, an archive. YAGNI applies to deny-lists too.

**WHAT I VERIFIED RATHER THAN ACCEPTED.** `replay.Verdict.admissible` is
`reproduced and derived is True` (`replay.py:184`) and `_verify` byte-digests the
target (`:306`) — **it never looks at the filename.** The suffix list was never a
guarantee, only a cost filter, and the comment justifying it argued only about
PNGs. That argument is sound and is preserved; it simply never reached `.txt`.

**ONE HONEST ASYMMETRY, found by reading rather than by being told.**
`replay.invariant_cells` returns `[]` for anything that is not `.csv`/`.tsv`
(`:525`), so a `.txt` gets the whole-file `derived` bit and no per-cell scrutiny.
**That is not a new weakening**: `.json`, `.jsonl` and `.parquet` were already
admitted on that same single bit, so three of the five extensions this replaces
were never cell-checked either. Worth knowing; not a reason to keep the bug.

### PROOF — `tests/test_harness_round3.py`, run BOTH ways

```
before (agent_loop.py stashed out):  7 failed,  9 passed
after:                              16 passed
```

The helper `_gate()` deliberately reads EITHER constant, because **a check that
fails with `AttributeError` proves a rename happened and says nothing about
behaviour.** My first draft did exactly that — 15 "failures" on the old code,
most of them meaningless. Caught and fixed before reporting.

The nine that pass both ways are the controls, and they are what makes this a
test rather than a demonstration:

* `test_the_replayer_does_not_care_what_the_file_is_called` — end to end: one
  script writes the SAME rows to `picked.csv` and `picked.txt`; same digest, and
  `reproduced` / `derived` / `admissible` all True and all EQUAL. If those
  verdicts differed, the gate would be defensible and this change would be wrong.
* `test_the_png_argument_still_holds` (7 cases) — passes before AND after.
  Without it, this change is just "admit everything".
* `test_the_filter_is_a_cost_filter_and_says_so` — pins `admissible`'s truth
  table, so a future edit cannot quietly make the suffix load-bearing again.

The seven that flip are `picked.txt` plus `answer.txt`, `ids.md`, `table.html`,
`rows.xlsx`, `notes.log`, `x.yaml` — **not one of which is a benchmark.** Every
analyst writes at least one of them.

---

## CHANGE 2 — `derive` does date arithmetic. The wire schema said it does not.

Routed as ADVERSARY's finding. **I re-proved it myself before touching anything**,
across four unrelated domains, calling `_safe_arithmetic` directly:

```
tenure (HR)          as_of - hire_date        -> 1768.0  dated=['as_of','hire_date']
days_to_ship (ops)   delivered - ordered      ->    3.0  dated=['delivered','ordered']
cycle day (survey)   tested - last_start      ->   12.0  dated=['tested','last_start']
margin (finance)     (price - cost) / price   ->    0.55 dated=[]
```

**THE CORRECTION IS AT ONE SITE, NOT THREE — AND ONLY ONE OF THE THREE WAS
ACTUALLY FALSE.** I checked each rather than relaying the count:

| site | what it says | verdict |
|---|---|---|
| `_OP_ARG_SCHEMA["expression"]` | *"Column names, **numbers** and + - * / ** % **only**"* | **FALSE. Fixed.** |
| the ops-array description | "each entry names its `op` and carries its arguments" + a rate example | omits, does not deny |
| the tool catalogue | "any rate, ratio, share, **difference** or percent change goes here" | omits, does not deny |

Only the first is a denial, and it is the one that matters: `expression` is
REQUIRED for `derive`, so `_ops_schema` KEEPS its description (optional arguments
are stripped — `agent_loop.py:1500`). **Verified by dumping the branch**: it ships
in the wire schema of every call that offers `transform_data`. It now reads

> *"A DATE column reads as days, so the difference of two dates is a number of days."*

ADVERSARY's wording, which names no cycle, no fee and no hire date. **+9 tokens.**

**I DELIBERATELY DID NOT TOUCH THE OTHER TWO**, and I want that on the record
rather than buried. They omit; they do not deny. Adding sentences to the TOOLS
block is (a) advice, which this codebase has measured failing six times, and (b)
STABLE-block tokens against a ceiling that is already breached and under review.
The schema is the lever — `REQUIRED_ARGS`' own probe says flat-bag-plus-prose
0/3, structure 3/3. If MEASURER's re-run still abstains, the schema fix was
necessary and not sufficient, and we learn that for the price of a sentence,
which is exactly the cheap test ADVERSARY proposed.

### `data_engine.py` NEEDS NO CHANGE — that half of the report is wrong

I was asked to specify the `derive` docstring for routing to CAPABILITY because
it "understates the code". **It does not.** `data_engine.py:1074-1083` says, in
its own heading, *"AND DATES ARE NUMBERS HERE, in DAYS"*, names the four
canonical cases (tenure, age, days-to-ship, time-to-churn), explains the old
`astype` resolution bug and points at `_as_days`. It was more complete than the
schema. **Do not route it; there is nothing to fix.** The drift was entirely in
my file, in the one place the model actually reads.

### THE END-TO-END CONFIRMATION, on the failing run's own data

```
_OPS["derive"](fertility.csv, "DateTesting - StartDateofLastPeriod")
  note: cycle_day = ... read as DAYS ...; range 0 to 37, n=275
  cycle_day: count=275, min=0, max=37, mean=15.47
```

**All 275 rows, range 0-37, mean 15.5 — a menstrual cycle-day distribution.** The
run said the dataset *"does not include any hormonal measurements that would
allow us to construct a fertility phase indicator"*. The indicator is one
`derive` over two columns it already had, and it works today, unmodified.

---

## THE DERIVATION SIGNAL — verdict: the signal is REAL, and the comparison IS NOT MISSING

Tested before building, as instructed. Both halves of the hypothesis hold — and
then a third finding overturns the prescription.

**1. The signal is there.** Verified in the stored artifact
`workspace/blade-fertility-rnd-092141/`:

* `findings.labrynn` → `body.pre_registration[1].feature == "fertile_indicator"`
  (and `.key`, and `.structured.feature` — three times over);
* `evidence.labrynn` → four `dataset_profile` items whose `meta.columns` lists
  the eleven real columns. `fertile_indicator` is not among them.

Both facts were in run state at the same moment. **Confirmed, not assumed.**

**2. But "nothing compared them" is true only of the AgentLoop path.**
`FactCheckerEngine.check_hypothesis` (`fact_checker_engine.py:378-410`) does
exactly this comparison, and even distinguishes the two cases — *"Exploratory
construct references no column"* versus a derivable one — via
`derivation_evidence` (`:244`). It is called from **`orchestrator.py:437` and
nowhere else.** The AgentLoop never calls it.

**This is Round 1's built-but-unwired class again**, the same shape as
`api/projects.py:1565`. The cheaper fix MASTER anticipated is the real one, and
it is a WIRING question rather than a building question.

**3. AND THE EXISTING COMPARISON RETURNS THE RIGHT ANSWER.** Run against the real
artifact rather than assumed:

```
derivation_evidence("Women in the fertile phase will report higher Rel1 ...",
                    "fertile_indicator", <the 11 real columns>)
  -> derivable=True  referenced=['Rel1','Sure1','Sure2','Relationship','ReportedCycleLength']
tenure_years -> (True, ['hire_date','as_of_date'])
days_to_ship -> (True, ['ordered','delivered'])
gross_margin -> (True, ['price','cost'])
```

Right verdict in all four, general across three domains sharing no vocabulary.
**One honest caveat:** it is a substring scan, not a derivation planner — it
matched the CONTROLS named in the sentence, not the two DATE columns the
derivation actually needs. It answers "is this derivable?" correctly, for a
partly wrong reason.

### THE PRESCRIPTION THIS CHANGES

`check_hypothesis` returns a LABEL — `POTENTIAL_FALSE_POSITIVE`,
`isTruthCertified=False`, and the prose *"is not a column and cannot be derived"*.
**Wiring it into the AgentLoop as-is would hand the model an annotation, and an
annotation is advice.** Worse, its "uncertified exploration" branch would attach a
discouraging label to a hypothesis that is in fact derivable — closer to
reinforcing the abstention than to repairing it.

So: **do not wire `check_hypothesis` in.** What a harness-does-the-conversion
version needs is the one bit underneath it — *a feature named in a hypothesis is
not a column* — turned into an ACTION in the step lifecycle, per the ruling
(extend `step_budget.reconsider`, no ninth judge). **I have not built that this
round**: the priority change came first, and the ruling says test before
building. What this round establishes is that the bit is cheap, present, already
implemented once, and correct. That is the input the design needed.

---

## ITEM 3 — THE TOKEN CEILING. Recommendation, and it is MASTER's call.

Unchanged from my Round 2 correction; Round 3 adds **+9 tokens** (the `derive`
description) on top of Round 2's +450. The ceiling lives in three places, one
derived and two bare `8640` literals
(`test_an_empty_string_is_not_an_argument.py:162`,
`test_the_schema_describes_what_can_be_skipped.py:126`).

**Recommendation, stated plainly so it can be refused:** make the two literals
import `ALPHA_RUN_CEILING`, then move `PREAMBLE_WINDOW_SHARE` 0.27 → 0.285. **The
de-duplication should happen whatever is decided about the number** — it is this
council's own defect class sitting inside the suite meant to catch it, and
`test_pipeline_schedule.py:412` already forbids exactly this pattern for a
different constant. I am not treating the number as decided. Both files are
PROVER's; I have edited no test but my own.

---

## TEST RESULT

`test_replay_grounding`, `test_harness_round2`, `test_harness_round3`,
`test_prompt_compression`, `test_grounded_routes`, `test_derive_op`,
`test_provenance_admission`, `test_pipeline_staleness`:
**206 passed, 1 failed in 5m07s.**

The one failure is `test_prompt_compression::test_a_compressed_tool_can_still_be_pinned_by_the_schema`
— the pre-existing `search_files`-reads-`path` tripwire from the working tree,
which survived the merge. **Not mine, and unchanged by this round.** I did not run
the whole suite again: yesterday it took 59 minutes under contention and none of
these three changes touches the step lifecycle, the prompt structure or the
budget.

---

**Why:** all three items are one shape, and it is Round 2's shape one level out.
**A capability the system has, that nothing names at the moment of decision, does
not exist** — and a capability the system actively DENIES at that moment is worse
than absent, because the model then reasons correctly from a false premise and
stops. The suffix gate denied a correct answer on the strength of four
characters; the schema denied date arithmetic that has worked since `63cb1d3`.
Neither fix adds a capability. Both remove something untrue that the harness was
saying.

**Leaves behind:**

1. **Wire the derivation bit as an ACTION, not a label.** Design input above; the
   ruling is respected and the thing is unbuilt.
2. **The `antihallucination` trap is real and is WARDEN's** — a derived column is
   by definition not an original column. I did not verify it myself (not my
   file), so treat it as relayed, not established.
3. **`check_hypothesis` is orchestrator-only.** CARTOGRAPHER should have this: it
   is the built-but-unwired class, and there are likely more.
4. **`_ALWAYS_PRECISE` is still dead** and is now referenced by three test files,
   so SCULPTOR's deletion needs PROVER in the same commit.
5. **The line cap 12,618 is stale** — HEAD is 12,763 after the user's merge.

---

## CHANGE 3 — `search_files` TOLERATES `path`; it does not OFFER it. The decision, and the mechanism.

Routed to me as a decision only I could make, because the prompt was shipping two
sentences about one argument and one of them was false whichever way you read it:

```
path : "File path for read/write/edit_file."                    <- false if search_files offers it
glob : "...This is how you search a single file — search_files has no `path`."  <- false if it does
```

### THE DECISION: TOLERATE, NOT OFFER. And I did not have to guess my own intent.

The comment I wrote in that branch settles it:

> *"Honoured rather than refused, because a path IS a file-scoped glob and the
> intent is unambiguous... Honoured AND SAID, **so the next call uses the
> argument the schema names**."*

The schema names `glob`. `path` is a MISSPELLING the harness accepts once and
corrects out loud. Advertising it would invite the exact spelling the note asks
the model to stop using — and would do so under a description written for
`read/write/edit_file`. So: tolerate, do not offer. PROVER read my intent
correctly.

### THE MECHANISM — and it is not a second list

The cause is the derivation working exactly as designed: `_arguments_each_tool_reads`
parses literal `action.get("...")` out of `_dispatch` to decide what a tool
OFFERS, so reading a key made it advertised. **Two different questions had
collapsed into one** — *does this branch read the key* and *should the model be
offered it*.

The obvious fix is a `_DELIBERATELY_UNOFFERED = {("search_files", "path")}`
frozenset. **I did not write it**, because a hand-maintained set beside a
source-derived map is precisely the defect class this council exists to kill, and
I would have been committing it inside the fix for it.

Instead the dispatcher SAYS which kind of read it is:

```python
def _tolerated(action: dict[str, Any], key: str) -> str:
    """A key the harness ACCEPTS but does not ADVERTISE. ..."""
    return str(action.get(key) or "").strip()

path = _tolerated(action, "path")          # was: str(action.get("path") or "").strip()
```

The parser matches a literal `action.get("<const>")`; the helper's own read uses a
variable, so it is invisible by construction. **The map stays derived from the
source, with nothing beside it.** One call-site change, one helper.

### MEASURED AFTER

```
_arguments_each_tool_reads()["search_files"] -> {'glob', 'regex'}
PROPERTY_OWNERS["path"]                      -> search_files no longer in it
search_files branch offers                   -> ['glob', 'regex'], required ['regex']
prompt, dataset turn: path -> (no description)    glob -> "Which files search_files scans."
```

Both sentences are true again. `glob`'s "search_files has no `path`" is now a true
statement about the schema, and `path`'s description is true of every tool that
offers it.

**AND IT GAVE TOKENS BACK.** `path` was riding with its description on every turn
where `search_files` was precise — which is every turn, since `search_files` is
`_ALWAYS_PRECISE`. The alpha-shaped scenario measures **9,143 → 9,078** and the
dataset scenario **8,960**, against PROVER's new 9,280. That headroom was bought
by deleting a false sentence, which is the cheapest kind.

### PROOF — both sides, in `tests/test_harness_round3.py`

* `test_search_files_still_honours_a_path_it_does_not_advertise` — the RUNTIME half,
  end to end through `_execute`: a real call with `path` and no `glob` still scopes
  to that file and still returns the "was read as the glob" note. **This is the half
  that must not regress**, and without it "do not offer" would quietly become "do
  not accept", re-opening DABstep 1753.
* `test_a_tolerated_key_is_not_advertised_to_the_model` — the SCHEMA half, asserting
  the derived map and `PROPERTY_OWNERS` together.

Tolerate and offer are now pinned as separate facts, which is what the concept
needed and what nothing had.

### ONE TEST IS STILL RED AND IT IS PROVER'S TO TURN

`test_a_dropped_argument_is_not_a_success.py:166` asserts
`reads["search_files"] == frozenset({"glob", "path", "regex"})` — the OFFER
reading. Given the decision above it should return to `{"glob", "regex"}`.
**I have not touched it.** The runtime tolerance it is presumably protecting is
covered by my first check above, so nothing is lost by the revert.

---

## ADDENDUM — THE CEILING, now decided

PROVER's raise (0.27 → 0.29, ceiling 9,280) lands and
`test_the_preamble_stays_smaller_than_the_uncompressed_prompt` **passes**. Two
things worth recording:

1. **He priced the alternative first — 85 tokens of de-duplication against 438 of
   overage — and that is the part that makes it a decision rather than a default.**
   My Round 2 report asked for the raise and did NOT price the alternative. His
   line is right and it is a correction of me.
2. My Round 3 work moved the number in BOTH directions: `+9` for the `derive`
   description, `−65` from un-advertising `path`. **Net −56.** The headroom he left
   deliberately is slightly larger than he measured it.

## TEST RESULT — 11 files, 186 passed, 4 failed

| failure | whose |
|---|---|
| `test_the_map_is_read_off_the_dispatcher_not_written_beside_it` | **mine to hand back** — pins the OFFER reading; see above |
| `test_an_unreachable_tool_is_not_a_reason_to_stop_looking` | Round 2 carry-over, PROVER's, unchanged |
| `test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts` | Round 2 carry-over, PROVER's, unchanged |
| `test_starting_a_run_keeps_the_reading_it_paid_for` | pre-existing on PROVER's original list |

**`test_prompt_compression.py` is fully green**, including PROVER's new
`test_no_compressed_branch_pays_for_prose` — the general guard that caught
`design_pipeline` carrying two descriptions. Worth noting what he found beside it:
**that file's own docstring already asserted the rule its code never held.**
Standing Order 2, inside `tests/`, which is the one place nobody thought to look.

**Line delta for Round 3, all three changes: 12,763 → 12,763. Net zero**, paid out
of my own Round 2 and Round 3 prose. The stale-cap note above still stands.
