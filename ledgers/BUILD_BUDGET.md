# BUILD_BUDGET.md — the harness stops resending the bytes it can fetch back

BUILDER-W2, Wave 3 item 10 (**Prompt Budget Governor**). Base commit
**`6d3672c`**, shared tree clean at start. All measurement in detached
worktrees (`git worktree add --detach`). **No `git stash`, `git checkout --`
or `git restore` was run at any point.**

---

# PART 0 — GATE 3, ANSWERED BEFORE THE CODE

Written before `agent_loop.py` was opened for editing, and not edited
afterwards.

## Question 1 — delete both benchmarks from the world. Would a real user have filed this bug?

Two reports, neither containing a benchmark noun.

**The person who paid for the same page eleven times.** She points Labrynn at a
folder holding a 30-page operating manual and asks a question whose answer is in
section 7. The run reads the manual at step 3 and works for another eleven
steps. **Every one of those eleven prompts carries the whole manual again**,
because HISTORY re-sends each kept turn verbatim. She files against the invoice:
*"it read the document once and I was billed for it twelve times."* This is not
hypothetical arithmetic — `observation_cap` hands a 131k-window model 28,835
characters (~7,200 tokens) of ONE read, and the history budget at that window is
43,230 tokens, so three document pages fill half of it and are re-sent on every
remaining turn of the run.

**The person whose long run went stupid at step 14.** History is a BUDGET
(`_HISTORY_WINDOW_SHARE = 0.33`). When document bodies fill it, the budget walk
drops whole older turns — thought, tool, result and all — and the run loses the
constraint it was given at turn 2. She files: *"it forgot what I told it, and
the thing it kept instead was a page of text it had already finished with."*
The turns are not dropped because the run is long. They are dropped because
three files' worth of prose is sitting in the budget's way.

Neither sentence needs a benchmark to exist. Both are the same defect: **the
harness re-sends bytes it can fetch back on demand, and pays for that with the
turns it cannot fetch back.**

## Question 2 — what does this still REFUSE?

* **It refuses to demote anything it cannot prove is re-fetchable.** Exactly one
  tool qualifies: `read_file`, because (a) `offset` addresses the identical
  bytes, (b) `_reading_ledger` already prints the path and the exact span on
  EVERY turn, so the handle is in the prompt before the selector needs it, and
  (c) the cut has a precedent in `delivered`, which already ends a truncated
  read with the exact next call. `run_python`, `profile_dataset`,
  `search_files`, `read_page`, `fetch_api` are all refused: re-issuing them is
  not guaranteed to return the same bytes, and **an evidence ID the agent cannot
  resolve is a dead reference this codebase has shipped before.**
* **It refuses to demote a file this run has since written to.** If a later step
  reports the path in `step.produced`, the bytes on disk are no longer the bytes
  that were read, so the handle would resolve to something else. That is the
  same defect wearing a different hat, and the guard is three lines.
* **It refuses to demote the turns the next decision rests on.** The newest
  `_VERBATIM_TURNS` turns keep their full body. A selector that demotes the read
  the model is reasoning about right now is not a budget governor, it is
  amnesia.
* **It refuses to summarise.** No model call, no paraphrase, no "key points".
  What replaces the body is a HEAD AND TAIL EXCERPT of the same bytes plus the
  exact call that returns the rest. An excerpt cannot misrepresent what the
  agent holds; a summary can, and `_reading_ledger` telling the agent that 45 KB
  it was holding was UNREAD is this project's measured proof of that.
* **It refuses to leave the reading ledger lying.** The ledger's own sentence is
  *"do not read these bytes again, they taught you what they were going to."*
  The moment a body is demoted that sentence is false for that file, and a
  budget saving bought by a false sentence is the second occurrence of the exact
  bug named above. **The demotion and the ledger's wording are computed once and
  shared**, not derived twice.
* **It refuses to spend a prompt token to ask for cooperation.** Nothing is
  added to `SYSTEM_RULES`, nothing to `ACTION_SCHEMA`, nothing to the wire
  schema. The model does not opt in and is not asked to be economical. The
  harness does the conversion. Six measured failures of the other approach are
  on this project's record.
* **It refuses to refill the freed budget by default.** Demotion happens BEFORE
  the budget walk, so a long run does keep more turns — but on the ordinary run
  that never hit the ceiling, the tokens are returned rather than respent. Both
  numbers are reported in Part III; a saving that is immediately consumed is not
  a saving, and item 4 cannot be bought with one.

## Question 3 — would this exist if the model were better?

Yes, and more so. A perfect model cannot choose not to be sent something. What
is in the window is decided entirely by the harness before the model sees a
byte, and the cost is paid at the provider whatever the model then does with it.
A better model would notice faster that it had read the page already — which is
the one thing this change does NOT depend on, because the excerpt and the
`read_file offset=` handle are both harness-written facts read off the run's own
steps.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`, run
before and after.

**Gate 2** — two domains sharing no vocabulary, in
`tests/test_the_window_holds_what_the_answer_needs.py`. Domains invented here: a
**glacier** borehole ice-core log and a **switchboard** call-duration log.
Neither is any benchmark's, neither is water-pressure/photometry,
bicycle/vineyard, cold-chain/library or orchard/kiln, and they share no noun.

---

# PART I — WHAT WAS BUILT

Three changes, all in `app/engines/agent_loop.py`. No new engine, no new tool,
no new HTTP route, no new node or edge kind, nothing added to `SYSTEM_RULES` or
the wire schema.

## 1. `demote_finished_reads` — the selector

The older kept turns of HISTORY give the MIDDLE of a finished `read_file` back
to the window. What stays is the first 400 characters, the last 200, every
FIGURE that was in the middle, and the exact call that returns the rest:

```
[... 20,415 characters of this read are withheld from THIS turn to keep the
   window for work you have not done yet. They are unchanged on disk:
   read_file(path="kohavi1996-text.txt", offset=0) returns exactly these bytes
   again. Every figure in that text, so none of them leaves the window with it
   (text, NOT measurements - re-read for what each one means): 1993, 2.95, ...,
   84.47, 0.04, 0.05, 2109, 2213, 81.91, 81.69, 30,162, 15,060, ... ...]
```

21,058 characters became 1,689. **The harness does the conversion**: the model
is not asked to reference an ID, not asked to be economical, and cannot opt in
or out. Six measured failures of the other approach are on this project's
record.

**WHY HISTORY AND NOTHING ELSE.** Every other volatile block is rebuilt from
the store every turn and is already bounded — workspace state, the reading
ledger, the attempt ledger, `MEASURED SO FAR`, the affordances, the handoff.
HISTORY is the only one that ACCUMULATES, because a turn appends one
observation of up to `observation_cap` characters and every later turn re-sends
it verbatim.

## 2. The order: WINDOW FIRST, THEN COMPACT — and the first version had it backwards

Compacting before the budget walk frees budget, and a budget walk spends what
it is given.

```
compact -> window   8,000-token window, turn 10:   6,931 -> 8,331   (+1,400, WORSE)
window -> compact   8,000-token window, turn 10:   6,931 -> 6,930
```

The freed room refilled with turns the walk used to drop. That is a change that
helps at 200k and hurts at 8k, which is a regression however good the headline
looks — so the turn set is now byte-for-byte the one the run would have had
anyway, and the compaction is pure saving at every window.
`test_compaction_never_changes_which_turns_the_window_keeps` is the guard.

It also deleted a duplicate: `history_window` was called twice per turn, at the
handoff trigger and again at the HISTORY block, and both answers are now one.

## 3. The reading ledger stops lying — and pays nothing when there is nothing to say

`_reading_ledger`'s sentence is *"do not read these bytes again, they taught you
what they were going to."* That is FALSE for a file whose text the selector just
took out of the window, and **this is the second occurrence of that exact
defect in this exact function** — the first told a run that 45 KB it was holding
was UNREAD. So the demoted set is computed ONCE in `_next_action` and read in
both places; a second derivation in the ledger would disagree first about
exactly the file this touched.

The reworded header is paid only on a turn where something was demoted. On
every other turn the sentence is the original one, to the byte: a governor
charging 15 tokens a turn for a caveat that is false on most of them is
spending what it came to save.

## Why the delivered body is STORED and not recomputed

`self._delivered_bodies[i]` holds the exact string the turn carried.
Recomputing it in the selector would call `delivered` with a `cap` from
`observation_cap(self._window_tokens())`, and the window is probed from the
live client — a later turn can get a different cut, and a compactor that cannot
locate the body silently stops saving anything. Matching by POSITION is already
wrong: `history` takes appends that are not steps (the last-step notice, the
gate refusals), so index N of one list is not index N of the other. The entry
is found by its own `[step N] tool` header, which the harness wrote.

---

# PART II — TOKENS RETURNED PER TURN, AT EVERY WINDOW

**HOW.** Both sides run the SAME script (`measure_budget.py`), which drives the
real `AgentLoop._next_action` and reads the prompt off a recorder LLM —
`estimate_tokens(stable_text + volatile_text)`, the whole prompt, not a model of
it. Detached worktrees from `git worktree add --detach`: `6d3672c` pristine
versus `6d3672c` + this builder's two files. Ten-step run: page a document three
times, profile, four computations, a test, a row inspection. Measured at turns
3-10, at four windows, in **both domains**.

```
domain        window    cap  meanBEFORE  meanAFTER  saved/turn      %  worst turn
glacier         8000   6000       8,081      7,640         441   5.5%           0
glacier        32000   7040      11,059      8,813       2,246  20.3%          +1
glacier       131000  28820      25,352     12,218      13,135  51.8%           0
glacier       200000  40000      32,690     13,966      18,724  57.3%           0
switchboard     8000   6000       8,082      7,630         452   5.6%           0
switchboard    32000   7040      11,060      8,792       2,267  20.5%          +1
switchboard   131000  28820      25,354     12,220      13,134  51.8%           0
switchboard   200000  40000      32,691     13,966      18,725  57.3%           0
```

**"worst turn" is the SMALLEST saving over the eight turns measured, and it is
never negative.** A change that helps at 200k and hurts at 8k is a regression;
this one is 441 tokens better at 8k and 18,724 better at 200k, and never worse
at any turn of any window in either domain.

By the last turn of the run, where the accumulated history is largest:

```
window       8,000    32,000   131,000   200,000
last turn       +1     3,383    19,718    28,099   tokens returned
```

**The two domains agree to within 2%** (441 vs 452 at 8k; 18,724 vs 18,725 at
200k), which is Gate 2 on the measurement rather than only on the assertions:
the saving is a property of the operation, not of the nouns.

## The preamble is untouched, and that is the honest half

Measured with the alpha fixture `test_prompt_compression` pins its ceiling
against, same script both sides:

```
                                6d3672c      + this      delta
alpha run (dataset + affordances)  9,244       9,244         0
empty workspace                    7,837       7,837         0
every tool reachable              11,251      11,251         0
tools in the enum                     31          31         0
```

**The 36 tokens of headroom under `ALPHA_RUN_CEILING` (9,280) are still 36.**
This build returns VOLATILE tokens, not preamble tokens, and saying otherwise
would be the kind of claim this project has been wrong about seven times.

---

# PART III — IS ITEM 4 AFFORDABLE NOW

**Not by headroom. By the alternative the ceiling's own comment demands.**

`PREAMBLE_WINDOW_SHARE`'s comment, verbatim:

> *A SIXTH increase: … Before a sixth, measure the ALTERNATIVE and publish the
> number the way the 85 above is published — a raise whose alternative was never
> priced is not a decision, it is a default.*

BUILDER-S2 declined item 4's structured `next` field at **40-60 tokens of
always-paid preamble against 36 tokens of headroom**, because the alternative
had never been priced. **It is priced now, at the exact window the ceiling is
written against:**

```
DEFAULT_WINDOW_TOKENS                                     32,000
ALPHA_RUN_CEILING = int(32,000 * 0.29)                     9,280
measured alpha preamble, before and after                  9,244
headroom                                                      36   unchanged

item 4's structured `next` field                          40 - 60  tokens/turn
item 10 returns, same 32,000 window, mean over 8 turns       2,246  tokens/turn
item 10 returns, same 32,000 window, last turn               3,383  tokens/turn
                                                          ------------------
                                                          37x to 85x its cost
```

**So the answer is yes, and the shape of the yes matters.** Raising
`PREAMBLE_WINDOW_SHARE` from 0.29 to 0.30 makes the ceiling 9,600 and the
headroom 356 — comfortably item 4's 40-60 — and it is no longer a default,
because the alternative to the raise has been measured and taken: the prompt
this ceiling protects is 20.3% smaller at 32,000 tokens, 51.8% at 131,000 and
57.3% at 200,000.

**I did not make that raise.** `tests/test_prompt_compression.py` is not this
builder's file, the raise belongs in the same commit as the field it pays for,
and item 4's builder should make it with this number in hand rather than
inherit it as a fait accompli. What was owed here was the number.

---

# PART IV — NOTHING THE ANSWER USED WAS DROPPED, REPLAYED

**Not asserted. Replayed over the stored corpus.**

**FIRST, A CORRECTION TO THE BRIEF — and MASTER has since confirmed the cause:
the store was deleted with `rm -rf .labrynn` during an unrelated verification,
it is gitignored, and it is unrecoverable.** The SQLite under
`config.state_root()` (`backend/.labrynn/labrynn.db`) is **EMPTY** — 69 pages, 0 rows in all 20
tables including `runs` and `steps`, mtime today 01:08. The ~255 runs / 2,813
steps are not there. The durable half survived as the per-project record:
**253 `findings.labrynn` and 253 `evidence.labrynn` files under
`backend/workspace/`, of which 219 carry an answer.** Every number below is
from those, and the step-level observations are genuinely gone, which is why
the replay is a WORST CASE rather than a literal re-execution. **That corpus is
on this machine but NOT in git.** Part VII repeats the whole measurement against
`scripts/benchmarks/qa_log.jsonl`, which IS committed, and states which number
came from which corpus.

**THE METHOD.** For each of the 219 answered runs, every text file in the
project is paged at `observation_cap(window)` and **every page is put through
the real `demote_finished_reads`** — not a model of it; a replay that reimplements
the thing it checks proves the reimplementation. That is the worst case twice
over: it assumes every file was read, and it ignores the `_VERBATIM_TURNS`
exemption that keeps the newest two turns whole. Then every numeric literal the
ANSWER cites is classified:

* **survived** — it is in `EvidenceLedger.measured_numbers()` (the `MEASURED SO
  FAR` block, rebuilt every turn), or in an evidence item's own content, or in
  what the digest keeps;
* **exposed** — it is in a withheld middle and in none of those.

## The first result was a real hole, and it had exactly one shape

With head-and-tail only:

```
window      cap    runs   cited   exposed(any)   exposed(DOCUMENT)   runs hit
  8,000   6,000     219   6,886             90                  32          5
 32,000   7,040     219   6,886            118                  41          6
131,000  28,820     219   6,886            223                  46          7
200,000  40,000     219   6,886            238                  45          7
```

Every document exposure was one shape — **a paper-reproduction answer quoting a
figure the SOURCE printed**: `81.69`, `30,162`, `15,060`, `2,109`, `84.47` from
`kohavi1996-text.txt`; `1.5` from `gorman2014-text.txt`; fee identifiers from
`manual.md`. Those numbers are never MEASURED by the harness, so they never
enter the evidence ledger and `MEASURED SO FAR` cannot carry them. Nothing else
in the prompt did either.

**PRICED THREE WAYS BEFORE CHOOSING**, on a real paper and a real manual, as a
share of the withheld text:

```
                                        kohavi1996-text.txt    manual.md
keep every digit-bearing LINE                  36.6 - 36.9%    19.7 - 20.2%
keep a +/-25-character window per figure       38.9 - 52.0%    10.6 - 12.4%
keep the deduped FIGURES alone                   3.0 -  4.0%     0.7 -  0.8%
```

Same hole closed, an order of magnitude cheaper. The figures are carried,
deduped, in document order, capped at 1,500 characters with the cut ANNOUNCED
(a silent cut here is the defect `delivered` exists to stop, one layer down).

## The result with the figures carried

```
window      cap    runs   cited   exposed(any)   exposed(DOCUMENT)
  8,000   6,000     219   6,886              1                   0
 32,000   7,040     219   6,886              2                   0
131,000  28,820     219   6,886             15                   0
200,000  40,000     219   6,886             16                   0
```

**Zero document exposures at every window, over 219 answers and 6,886 cited
figures.** And the 16 residuals were not waved through — each was resolved to
its file:

```
blade-caschools 0.666  data/caschools.csv     proj-30c72377 7.38/7.42/90.5 data/feature_launch_ab.csv
blade-fertility 196    data/fertility.csv     proj-57db9a5a 78.64          data/churn_panel.csv
blade-reading-* 0.01 / 0.91   data/*.csv      proj-91f9675a 7.87 / 1.01    data/churn_panel.csv
proj-8eb5086a   7.38 / 7.42   data/feature_launch_ab.csv
proj-c7c34d37   7.87 / 1.01   data/churn_panel.csv
proj-f2653dcd   0.4615 data/model_monitoring.csv
proj-f550d47d   0.009  data/credit_default.csv
```

**All sixteen are cells in `data/*.csv`.** Tabular data does not reach a run
through `read_file` — `profile_dataset`, `inspect_rows` and `transform_data`
COMPUTE over the file, and this selector never touches their observations. Each
is a computed result that also happens to occur as a cell value somewhere in
the table. **This selector cannot have dropped any of them**, and they are
listed rather than filtered so the claim can be checked.

---

# PART V — GATE 2, THE TWO-DOMAIN PROOF

`backend/tests/test_the_window_holds_what_the_answer_needs.py`. **27 tests**,
the domain-dependent ones parametrised over two domains that share no
vocabulary:

* **glacier** — firn density against ice-core melt layers, `notes/borehole.md`.
* **switchboard** — trunk holding time against ringdown failures,
  `notes/exchange.md`.

Neither is any benchmark's; neither is water-pressure/photometry,
bicycle/vineyard, cold-chain/library or orchard/kiln. The tool names are
necessarily common to both because the tools are the thing under test; no other
noun is.

```
27 passed     on 6d3672c + this builder's two files
COLLECTION ERROR on 6d3672c pristine, same file
```

The baseline result is an `ImportError` on `demote_finished_reads`, not a failure
count — the file cannot be collected without the code. Reported as what it is
rather than dressed up as "27 failed".

**And Gate 2 holds on the MEASUREMENT as well as on the assertions**, which is
the stronger half: 441 vs 452 tokens saved per turn at 8k, 18,724 vs 18,725 at
200k. Within 2%. The saving is a property of the operation, not of the nouns.

## The cases where the selector correctly does NOTHING — six of them

1. `test_an_observation_that_cannot_be_fetched_back_is_never_demoted`,
   parametrised over `run_python`, `profile_dataset` and `search_files`. Only
   `read_file` addresses its bytes.
2. `test_a_file_a_later_step_rewrote_is_not_demoted` — `step.produced` names
   it; the handle would resolve to different bytes.
3. `test_a_failed_read_and_a_small_read_are_left_alone`.
4. `test_the_turns_the_next_decision_rests_on_keep_their_full_text` — loops
   over every trailing count below `_VERBATIM_TURNS` and asserts nothing is
   demoted, then asserts it IS at the frontier. A feature that fires on the
   turn the model is reasoning about is amnesia, not a budget.
5. `test_a_history_entry_that_is_not_a_step_is_never_touched` — a harness
   notice is inserted mid-history, and the real read is still found. This is
   the position-versus-header bug pinned rather than argued.
6. `test_the_governor_costs_the_model_nothing_to_be_told_about` — no phrase
   this feature coined may enter `SYSTEM_RULES` or the wire schema. It bans
   PHRASES, not words: "withheld" is already in `SYSTEM_RULES` for an unrelated
   reason, and a guard that fires on a token a general codebase may hold is the
   guard the next person deletes — Gate 1's own rule, applied here.

Plus `test_the_reading_ledger_stops_claiming_a_demoted_file_is_still_in_hand`,
which asserts BOTH halves: the honest sentence when something was demoted, and
the original sentence to the byte when nothing was.

And `test_the_prompt_the_model_is_actually_sent_is_smaller_and_still_resolvable`
drives the real `_next_action` and reads what the client was handed — because a
selector that shrinks a list and never reaches the wire is the twelfth
complete-but-unwired mechanism in this codebase rather than the first budget
governor.

---

# PART VI — WHAT THE SELECTOR STILL CANNOT SAFELY DROP

Stated so nobody trusts this further than it goes.

1. **Every observation that is not a `read_file`.** `run_python`,
   `profile_dataset`, `search_files`, `inspect_rows`, `read_page`, `fetch_api`
   and the rest keep their full body forever. They are the larger half of a
   compute-heavy run's history, and the reason is not caution: re-issuing them
   is not guaranteed to return the same bytes, so the digest's pointer would be
   a reference the agent cannot resolve. **That is the shape this codebase has
   already shipped once and it is refused here rather than softened.** Closing
   it needs an addressable store of past observations — the run graph already
   records the steps, and a `read_step(run, index)` capability over it is the
   route. That is a build, not a tightening.
2. **A file this run has written to.** Any write anywhere in the run
   disqualifies the path for the whole run. Cheap and over-broad on purpose:
   deciding WHICH read a write invalidated is a second judgement, and the cheap
   answer is the safe one.
3. **The newest two turns, forever.** A run whose window is filled by two
   consecutive document reads gets no saving from this at all. Measured: at the
   8,000-token window the budget keeps only three turns (the
   `_HISTORY_MIN_TURNS` floor), so exactly ONE turn is ever demotable and the
   saving is 441-452 tokens rather than 18,724. The governor helps least
   exactly where the window is tightest, and that is the honest shape of it.
4. **The figure list is capped and the cap can bite.** 1,500 characters, cut
   announced ("and N more"). A page of a dense numeric table overflows it. That
   is why the residual 16 corpus exposures exist at all, and every one of them
   is in a `data/*.csv` this selector never touches — but if `read_file` is
   ever pointed at a wide table, the figures past the cap leave the window with
   the text.
5. **Figures only. Not names, not units, not dates-as-words.** A demoted page
   whose load-bearing content is a COLUMN NAME or a term of art in the middle
   keeps it only if it falls in the first 400 or last 200 characters. The
   corpus replay measures numerals because that is what an answer cites and
   what the gate checks; a text claim resting on a mid-document phrase is not
   covered and I did not measure it.
6. **The corpus replay is a WORST CASE built from what survived, not a
   re-execution.** The step-level observations are gone — `steps` is empty in
   the SQLite. The replay assumes every text file in the project was read and
   demoted, which over-states exposure; it also cannot see a read of a file the
   run later deleted, which under-states it. Both directions are named here
   rather than one.
7. **Nothing here touches the preamble.** The 36 tokens under
   `ALPHA_RUN_CEILING` are the same 36. See Part III for what that does and does
   not buy item 4.
8. **A model that ignores the resolver.** The digest names the exact
   `read_file(path=..., offset=N)` and the reading ledger repeats the span
   every turn, but nothing forces a re-read. This is the one place the feature
   depends on the model doing something, and it is the fallback rather than the
   mechanism: the excerpt plus every figure is designed so the common case
   needs no re-read at all. If a run does re-read, it costs one step — the same
   step the old behaviour spent re-reading anyway when the turn scrolled out.

---

# PART VII — THE SECOND CORPUS, COMMITTED, AND WHICH NUMBER CAME FROM WHERE

MASTER's correction, taken: **the SQLite run corpus is gone** — deleted with
`rm -rf .labrynn` while verifying an unrelated fix, gitignored, unrecoverable.
No number in this file comes from it. Three corpora are named instead, and
every figure above and below says which one it is from.

| corpus | what it is | in git | what it can prove |
|---|---|---|---|
| `backend/.labrynn/labrynn.db` | the run/step store | no | **NOTHING — it is empty.** 0 runs, 0 steps |
| `backend/workspace/*/` | 253 `findings.labrynn` + 253 `evidence.labrynn`, **219 with an answer** | no (gitignored, but present on this machine) | the answer AND the evidence ledger, per run — Part IV |
| `backend/scripts/benchmarks/qa_log.jsonl` | 52 runs, **42 with an answer, 30 of which used `read_file`** | **yes** | the answer AND the tool sequence — below |

**The committed corpus, replayed the same way** (documents paged at
`observation_cap`, every page through the real `demote_finished_reads`, every
numeral in the answer classified):

```
qa_log.jsonl · 52 runs · 42 answered · 30 used read_file · 12 documents in _dab

window      cap    pool              runs  cited  exposed
  8,000   6,000    all answered        42     48        0
  8,000   6,000    used read_file      30     33        0
 32,000   7,040    all answered        42     48        0
 32,000   7,040    used read_file      30     33        0
131,000  28,820    all answered        42     48        3
131,000  28,820    used read_file      30     33        2
200,000  40,000    all answered        42     48        2
200,000  40,000    used read_file      30     33        2
```

The two or three residuals are the SAME SHAPE as the workspace corpus's
sixteen, and they are named: `420` and `484` in
`merchant_category_codes.csv` — a code table — and `0.84` in a `.json`. **Not
one is prose in a document.** `toolSeq` is the sharper half here: restricting to
the 30 runs that actually called `read_file` does not raise the count, which the
worst-case workspace replay could not show because it had to assume every file
was read.

**HONEST LIMIT ON THIS ONE.** `qa_log.jsonl` is committed; `backend/_dab/`,
which holds the documents those runs read, is **gitignored**. So the answers are
reproducible from git and the documents are not. Anyone re-running this needs
both; the script is `replay_qalog.py` and it names the twelve files it used.

**Both corpora agree, and they share no runs**: zero document exposures at
every window, and every residual is a cell in a table or a value in a JSON
file — reached through `profile_dataset` / `inspect_rows` / `transform_data`,
whose observations this selector never touches.

## And the durable record was never the thing being cut

Worth stating because it is the strongest form of the accuracy argument and it
is structural rather than measured: `step.observation` — the tool's full
output — still feeds `record_agent_step`, the evidence ledger, `on_step`, the
persisted step and `_partial_answer`, all unchanged. **This selector edits the
PROMPT and nothing else.** A demoted read is missing from one turn's window; it
is missing from no record anywhere.

---

# PART VIII — REGRESSION EVIDENCE

Detached worktrees at `6d3672c` (`git worktree add --detach`), one pristine and
one holding only this builder's two files. The shared tree was not used for any
measurement: two other builders were editing it. **No `git stash`, `git checkout
--` or `git restore` was run at any point.**

```
6d3672c, pristine .................  11 failed, 6,267 passed, 33 skipped, 10 xfailed  (25:06)
6d3672c + this builder's two files   11 failed, 6,294 passed, 33 skipped, 10 xfailed  (22:44)
```

**The two failure sets are identical, name for name:**

```
test_api_surface_counts                x2
test_integration_wiring                x2
test_labels::test_the_router_docstring_count_matches_the_routers_actually_mounted
test_promoted_tools_replay             x4
test_prompt_compression::test_every_schema_property_survives_compression
test_source_nodes::test_a_redirect_is_refused_because_the_request_carries_a_key
```

**+27 passing, 0 new failures**, and the +27 is exactly this builder's test
file (6,267 + 27 = 6,294). `test_every_schema_property_survives_compression` is
the pre-existing `_STRUCTURED_FALSIFIER_PROPERTY` failure; it is not mine, it was
not touched, and the asymmetry underneath it was not papered over by widening
the test's reader.

**The suite runs name the FINAL file.** Two earlier after-runs were killed and
restarted rather than quoted: once when a helper was inlined, once when the
function was renamed. Neither change was behaviour-visible, and "behaviour-
identical" is the claim this project has been wrong about often enough that a
45-minute re-run is cheaper than making it.

**Gate 1** — `tests/test_no_benchmark_vocabulary_reaches_the_model.py`: **7
passed**, on the final file, in the same invocation as the new test file and
`test_handoff_reaches_the_prompt` and `test_agent_loop_wiring` (**101 passed**).

## Per-turn cost

```
12-turn history, 4 demotable 28.8 KB reads     5.7 ms per turn, ZERO model calls
                                               93,830 chars -> 9,774
```

5.7 ms of CPU against a model call measured in hundreds of milliseconds to
seconds, to return up to 28,099 tokens. Reported rather than buried: it is
larger than the 1.75 microseconds the last builder's per-turn addition cost,
because this one scans the bodies it is replacing. The two substring scans on
the demotion path (`body not in entry`, then `entry.replace`) are one scan more
than the job needs and are the obvious place to look if this ever matters.

## LINE DELTA

```
backend/app/engines/agent_loop.py                        +256 -12
backend/tests/test_the_window_holds_what_the_answer_needs.py  +309   new
------------------------------------------------------------------
                                                         +565 -12
```

Of the 256 lines in `agent_loop.py`, **about 60 are statements**: five
constants, one regex, `_withheld_figures`, `demote_finished_reads`, one
`_delivered_bodies` initialisation, the store at the append site, two lines in
`_next_action` (which also DELETE a duplicate `history_window` call), and the
`demoted` branch in `_reading_ledger`. The rest is comment.

## THIS WORK IS UNCOMMITTED as of writing

`backend/app/engines/agent_loop.py` modified;
`backend/tests/test_the_window_holds_what_the_answer_needs.py` and this file new.
**No other builder's file was touched**: `app/llm/*` (BUILDER-W1),
`app/engines/conclude.py` and `app/engines/antihallucination.py` (BUILDER-W3)
were not opened.

---

# PART IX — THE TWO HAND-OFFS, DECLINED, WITH REASONS

Both arrived mid-verification and both are edits to `agent_loop.py`, which this
builder holds. **Neither was taken, and "another builder wrote it down" was not
treated as a reason either way.**

**BUILDER-W1's second completion attempt** (`BUILD_PROVIDER.md` PART 7, three
lines, untested). It is a RETRY POLICY, and a retry at the same step changes run
economics, the step budget and `classify_stop`'s inputs — none of which this
pass measured and all of which it would have to. It is also not a budget
change: it makes a run cost more, not less, which is the opposite axis. It
should be taken by someone who can run the pair of full suites it needs.

**BUILDER-W3's two one-line wirings** (`conclude.from_robustness` /
`from_statistical_test`, with a strict xfail already waiting at
`test_robustness_reaches_the_answer.py:33-63`). **This one is genuinely cheap
and I would take it next.** It is declined here for one reason only: the
regression evidence in Part VIII names a file without it, and adding two lines
that change what reaches the ANSWER invalidates that pair of 25-minute runs.
Promoting a zero-caller engine is exactly the charter's `Promote` action and it
should not wait long — but it is item 3's deliverable, not item 10's, and
shipping it inside this commit would mean the suite pair proves neither.

---

**POST-RUN NOTE.** The shared tree moved from `6d3672c` to `f381078` while this
was in flight (BUILDER-W3 landed `2655b11`, MASTER `1559c6e`, BUILDER-W1
`f381078`). `git diff 6d3672c..f381078 -- backend/app/engines/agent_loop.py` is
**EMPTY**, so every number above still names the code that produced it.
`app/engines/llm/client.py` did move (+171, BUILDER-W1): it changes what
`complete()` does with a failed call, not how the prompt is built, so the token
measurements are unaffected — and they were taken in worktrees that hold neither
builder's work, which is what makes that statement checkable rather than hopeful.
