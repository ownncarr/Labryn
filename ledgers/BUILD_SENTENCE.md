# BUILD_SENTENCE — two producers, one sentence

AGENT 2 (harness architect). File owned: `app/engines/agent_loop.py`.
Items: `FIELD_03` **F5b**, **F7**, **F4**, **F5a**, **F8**.

**GATE 3 IS COMMITTED FIRST, BEFORE ANY CODE**, per `LOOP.md`. It is written
here rather than appended to `ARCH.md` because `ARCH.md` is shared and two
other Architects are live in this tree right now (`antihallucination.py`,
`objective.py`).

The title is the shape under four of the five. A fact about the world is
produced in one place and *stated* in another, and the stating end quotes a
number it does not own:

| item | the fact | who owns it | who states it | what the statement says |
|---|---|---|---|---|
| F5b | how much of the file exists | the reader | `delivered` | a page size, as if it were the file |
| F4  | which remedies this call affords | the dispatch | `delivered` | two remedies, fixed, neither afforded |
| F5a | how many characters the file holds | the file | the paging guard | `st_size`, which is bytes |
| F7  | which fields the run went near | the executed steps | `_run_terms` | also the turns that never ran |

F8 is the same shape once more and smaller: the harness enumerates a route
set when it refuses a turn, and the field built to carry it is not filled.

---

## THE FIVE, RESTATED FROM THE TRACE

**F5b** — a live regression this loop shipped last round. `read_file` now
fetches `observation_cap(window)` instead of `MAX_READ_BYTES`. The reader
appends its own truncation marker AFTER the content, so a truncated read is
always `cap + len(marker)` characters, always over `delivered`'s limit, and
`delivered` always cuts the reader's line off. The survivor is
`delivered`'s own `[CUT: you were shown N of M characters]` — whose `M` is
`len(observation)`, i.e. the size of the FETCH. Re-derived below: the model
is told it has seen 99.1% of a document it has seen 20.3% of.

**F7** — a refused `finish` files `args={"answer", "cites"}`; `_run_terms`
flattens step args; the words the gate threw away satisfy the coverage slots
of a run that measured neither field. This reopens `BUILD_TOUCHED`'s
"touched is not measured" through a new door in the round that closed it.

**F4** — the cut announcement fires correctly, 0 false positives, and
18 of 18 firings (21 of 21 on my snapshot) are on a tool whose only argument
is `path`. Both remedies it prints need an argument that tool has not got.

**F5a** — `unreadable = _bytes_on_disk(path) > _PAGES_BEFORE_A_SCRIPT *
observation_cap(window)`: bytes on the left, characters on the right. A
supplier export in a non-Latin script is refused on page zero as "would take
more than 3 reads". It takes 2.

**F8** — `_refused_turn` builds its `Step` without `options`, so the field
added last round is absent exactly where it was meant to appear.

---

# GATE 3 — THE THREE QUESTIONS, PER ITEM

## F5b — the cut sentence

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**Yes, and it is the one complaint this function exists to answer.** A
consultant attaches a long policy handbook and asks for a summary. The agent
reads page one, is told in plain language that it was shown 28,608 of 28,877
characters, concludes it holds 99% of the document, and writes a summary of
the first fifth of it. Nothing in the report distinguishes that summary from a
complete one. The user's only route to discovering it is to already know the
document — which is why they asked.

`delivered`'s own docstring is the specification and names this exact
incident from the other side: *"a silent truncation makes the agent reason
about a file it only partly saw and never know it."* A truncation announced
with the wrong denominator is worse than a silent one: it does not merely
fail to warn, it actively reassures.

The mechanism has no benchmark in it. *A window onto a file does not know how
big the file is* is true of every document any user will ever attach.

### Q2 — What does this still REFUSE, and what does it newly refuse?

It refuses nothing new; it **claims** less. The cut is still announced on
every truncated observation, the continuation action is still printed as
emit-able JSON with the exact next offset, and the non-paged tools keep the
`N of M` form — for those, `M` is the whole observation and `delivered` is
the producer of it, so the number is its own to state.

What it stops doing is asserting a character-total for an observation that is
itself one window of something larger.

### Q3 — Would this exist if the model were better?

**No.** A better model would believe the harness faster. The number is
produced by the harness, in the harness's own sentence, and no amount of
model quality recovers a total that was never measured.

### Which number is the true one, decided before the code

**Neither.** Re-derived below: the reader's marker says
`[TRUNCATED at <max_bytes> bytes of <st_size>]` — a character count labelled
bytes, against a byte count from `stat()`. `delivered`'s marker says
`N of len(observation)` — a fetch size presented as a file size. The file's
length **in characters** is known to nobody without reading the whole file,
and F5a's trace forbids paying for that read.

So the authoritative facts are exactly two, and each already has an owner:

* **that there is more after this** — owned by the reader, which asks the
  file directly (`more = fh.read(1)`), in the unit the read was performed in;
* **how many characters were shown, and where the next one starts** — owned
  by `delivered`, which applied the cut.

`delivered` emits the sentence, because it is the last hand on the text and
the only one that knows what survived. It emits **only those two facts** for
a paged observation, and no total.

## F7 — a refused turn's args

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**Yes.** An analyst asks for a figure. The model drafts an answer; the
evidence gate bounces it as unsupported; the run ends without ever measuring
the field. The report then says the run covered the subject and the grouping
the question named — because the **bounced draft** used those words. The
user is shown a contract check that says the question was honoured, on a run
whose only mention of the fields was a sentence the harness rejected.

That is `BUILD_TOUCHED`'s own sentence — *a false PRESENCE certifies a run
that answered a different question, and this project prices those the other
way round* — arriving from the answer side in the same round the file side
was closed.

### Q2 — What does this still REFUSE, and what does it newly refuse?

Everything the coverage half refuses today, it still refuses. A field the run
named in no executed argument is still VIOLATED. A run with no terms still
degrades to UNCHECKED rather than to false alarms. A subject the **shipped**
answer names is still satisfied through `_check_coverage`'s answer pool —
that protection is untouched and is what keeps a correct report from being
accused.

What it newly refuses is exactly one thing: **a coverage slot whose only
evidence is a turn that never reached a tool.**

### Q3 — Would this exist if the model were better?

**No.** A better model drafts better answers; it does not change what the
harness counts as evidence that a tool ran. This is the harness reading its
own record of a call it declined to make.

### What a refused turn's args ARE — decided before the code, and no tool name

A `Step` filed by `_refused_turn` records **a turn the harness refused before
the tool ran**. Its `args` are the model's *proposal*, not the harness's
*record*: no tool received them and no observation came back. They are
neither of the two things `_run_terms` exists to collect — what the run ASKED
A TOOL FOR, and what the run REPORTED.

This codebase already has one name for that class and one consumer reading
it: `recovery.NOT_RUN = {"RefusedAsFutile", "RefusedBeforeExecution"}`, and
`_refused_turn`'s own docstring says why — *"`recovery` reads that name to
keep a call that was never made out of the failure history."* `_run_terms`
reads the same name to keep a call that was never made out of the **evidence**
history. One constant, two engines, one meaning. No tool-name list, and the
string `finish` appears nowhere in the change.

### The pre-registered ship condition, fixed before the numbers are seen

Dropping terms can only turn SATISFIED into VIOLATED or UNCHECKED, so this
trades a false SATISFIED for a possible false VIOLATED — and in this codebase
**a false positive is worse than a miss**.

> **Ship only if: zero satisfied→VIOLATED on any run that finished and
> answered.** An UNCHECKED is a miss and is allowed. Both arms are measured —
> `NOT_RUN` (both classes) and `RefusedBeforeExecution` alone — and if the
> wider arm moves a healthy slot and the narrower does not, the narrower
> ships.

## F4 — the remedy the firing tool has not got

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**Yes.** A user attaches a wide export and asks for an overview. The
surveying tool caps its own output, the harness truthfully says so, and then
tells the agent to do two things the call cannot express. The agent's options
are to invent the missing columns or to spend a step discovering the advice is
dead — and this project has already measured, twice, what telling a model to
do something costs when the route is not there.

### Q2 — What does this still REFUSE, and what does it newly refuse?

Nothing changes about **when** the note fires: the trigger is untouched,
still `tool in _SELF_CAPPING_TOOLS and len(body) == MAX_OBSERVATION_CHARS`,
still 0 false positives. Only the remedy sentence changes, and it still names
a remedy on every tool that has one.

What it stops doing is naming a remedy on a tool that has none.

### Q3 — Would this exist if the model were better?

**No.** The note is harness prose. A better model would follow impossible
advice more diligently.

### The deterministic source, named before the code

`_arguments_each_tool_reads()` already parses `_dispatch` for exactly this —
which arguments each tool actually reads — and `_wrong_tools_argument` already
depends on it. The remedy is chosen from that map, not from a list of tool
names. **The cap is not raised**; `BUILD_UNITS`' open finding 1 says that
needs its own round and its own double judge.

## F5a — the guard's discriminator

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**Yes, and it is a whole class of user rather than a file.** Any export whose
free-text columns are in Japanese, Chinese, Korean, Greek, Cyrillic, Hebrew,
Arabic or Thai — or a European export carrying accents and currency signs —
is refused at roughly half the size an English one is allowed, before the
first read, with a message asserting a false fact about the file. The user
does not see a guard; they see the product declining to open their data and
explaining, incorrectly, that it is too big.

### Q2 — What does this still REFUSE, and what does it newly refuse?

It still refuses the case it was built for — a file genuinely larger than the
pages this run will ever buy — and that is re-confirmed by execution below at
the multi-megabyte scale. It refuses **nothing new**: the estimate can only
move the threshold up, never down, so every file refused after this change was
already refused before it.

The page-count branch (`this run has already read N pages`) is untouched.

### Q3 — Would this exist if the model were better?

**No.** The comparison is arithmetic in the harness, performed before the
model is consulted.

### The unit fix, named before the code

The guard needs a CHARACTER count and holds a BYTE count. Reading the file to
count characters is forbidden — it spends the page the guard exists to save.
So the bytes-per-character ratio is **measured from a small fixed head
sample** and `st_size` divided by it. No encoding, language or suffix is
named anywhere; the ratio is a property of the file, measured.

**The known ceiling, stated rather than discovered later:** a file whose head
is not representative of its body (an ASCII header over multibyte rows) is
estimated from its head and can still be over-refused — less than today, not
never. The sample is sized so a file anywhere near the boundary is read from
mostly-body.

## F8 — the field that is not filled

### Q1 — Delete both benchmarks from the world. Would a real user file this?

**Yes, as the reader of a run report.** `Step.options` exists so a reader can
tell an exhausted refusal from one taken with routes still open — *"the exact
question the stop gate is criticised for not asking"*, in its own words. On
the refusals a user is most likely to be looking at, the field is absent, so
the question cannot be asked of them.

### Q2 — What does this still REFUSE, and what does it newly refuse?

Nothing. This is a record, not a gate. `to_dict` still omits the key when
there is nothing to say, so a default run's artifact is unchanged except on
the refusals that genuinely enumerated a route set.

### Q3 — Would this exist if the model were better?

**No.** The set is the harness's own, computed by the harness, for a turn the
harness refused.

### Where the set comes from, and why four of five sites will still carry none

`Step.options` says *"THE SAME TUPLE, NOT A RESTATEMENT. Re-deriving the set
here would be a second opinion about one fact, and the two would disagree
first on the run that mattered."* That rule is kept.

Of the five `_refused_turn` sites, exactly one refuses a **call** and has an
enumerated route set already in hand — `self._ground_gate`, the allow-list
that turn computed, which `_ground_refusal` reads to build its own note. That
set is passed through verbatim. The other four refuse an **answer**: the gate
bounced what was written, and no route set was enumerated for them. Their
`options` stays absent, and after this change that absence means something
rather than meaning the field was never wired.

---

# GATE 2 — THE TWO DOMAINS

**KELP** — a seaweed-bed harvest register (`kelp_beds.csv`: `bed_id`,
`frond_len_cm`, `holdfast_kg`, `raft_no`, `cut_date`).

**ARMOURY** — a plate-armour storekeeping log (`armoury_log.csv`:
`piece_id`, `gorget_mm`, `pauldron_mm`, `rivet_count`, `proof_mark`).

Every one of those twelve tokens greps to **zero** across `ledgers/`,
`backend/app/`, `backend/tests/` and `backend/scripts/` at this commit. They
share no vocabulary with each other — cutting and rafting seaweed against
storing and proofing armour — and neither is among the ~80 domains already
spent (`letterpress, horology, icehouse, herbarium, tramway, dyehouse,
tannery, sawmill, falconry, oyster, curling, kayak, dovecote, philately,
scriptorium, observatory, farriery, basketry, lapidary, marquetry, thatch,
cidery, fletching, limekiln, puppetry, windmill, lamproom, apiary, millinery,
ropewalk, quarry, saltern, chandlery, glassblowing, cooperage, bellfoundry,
funicular, orrery, bookbindery, …`).

Five earlier picks were dropped **because the grep found them**, not excused:
`creamery`, `curd`, `rennet`, `affinage`, `luthier` (6, 5, 3, 6 and 14 files
respectively), and `campanology`, `numismatic`, `turbary`, `coppice`,
`slipway`, `trawler`, `warp`, `weft`, `varnish` on the same scan.

---

# THE DISTRACTOR, NAMED BEFORE THE TESTS ARE WRITTEN

Every regression in this round carries one, and each is the blunter fix that
passes every other assertion in its file:

* **F5b** — *drop the denominator everywhere.* Passes every paged assertion
  and fails `test_a_whole_observation_still_states_its_own_total`: for a tool
  that is not a window, `delivered` **is** the producer of the whole object
  and the total is its own to state. The rule is about who owns the number,
  not about disliking numbers.
* **F7** — *drop every step that failed.* Passes every refused-draft
  assertion and fails `test_a_tool_that_ran_and_errored_still_counts`: a
  `run_python` that raised still ASKED for the column it named, and the tool
  really ran. The rule is about turns that never reached a tool, not about
  turns that went badly.
* **F4** — *say "there is no remedy" on every firing.* Passes every
  `profile_dataset`-shaped assertion and fails
  `test_a_tool_that_can_narrow_is_still_told_to_narrow`.
* **F5a** — *divide `st_size` by a constant.* Passes the multibyte assertion
  and fails `test_an_ascii_file_over_the_budget_is_still_refused`.

---
---

# THE BUILD

Gate 3 above was committed first, at **`8cde2f5`**, before any code.

    app/engines/agent_loop.py                      +216  -19
    tests/test_two_producers_one_sentence.py        529 lines, 32 tests, new
    tests/test_reread_is_not_progress.py            one assertion replaced
    tests/test_a_guard_counts_what_it_protects.py   one renamed reference

**ALL FIVE SHIPPED.** Nothing was left unreached.

**NO MODEL RAN, AND THAT IS THE RESULT RATHER THAN A GAP.** Every number below
is a pure function of executed code and recorded artifacts, so there is nothing
for a mock to have silently answered and the 195 s wall — which fired on 5 of 7
fresh run-units last round — had nothing to fire on. The model was verified
real anyway, so that no fixture could mock one without saying so:
`invoke("Reply with exactly the word: PONG")` -> `'PONG'` in **2.50 s**, THEN
`describe_active_model()` -> `{'provider': 'openrouter', 'is_mock': False,
'reason': 'ok', 'capability_provenance': 'observed'}`.

## 0. THE TREE, THE CORPUS AND WHAT MOVED UNDER ME

* Branch `main`, `backend/`. Gate 3 at `8cde2f5`; the build against that tree.
* **`antihallucination.py` MOVED UNDER THIS ROUND, and it is not mine.**
  Newline-normalised md5 against `HEAD`: `objective.py` **IDENTICAL**,
  `recovery.py` **IDENTICAL**, `workspace_tools.py` **IDENTICAL**,
  `antihallucination.py` **DIFFERS** — another Architect is live in it, along
  with `backend/g3_*.py` and two of their test files. Nothing I measured runs
  through it: the F7 double judge is `_run_terms` -> `objective.check`, and
  `objective.py` is byte-identical to HEAD, so zero gate movement was required
  rather than hoped for. Reported because a reader of these numbers is
  entitled to know the tree was not still.
* **Corpus PINNED at 2026-09-25 06:18 UTC**, copied out of the tree before
  anything was measured, because `scripts/benchmarks/dabstep_*_run.json` is
  gitignored and rewritten by whichever run went last: **51 benchmark
  artifacts and 288 persisted evidence ledgers**. Every measurement below ran
  against the copy.
* **Store, read-only (`mode=ro`), before and after: runs 136, projects 111,
  steps 235, run_nodes 3422, mem 234 — IDENTICAL.** Not one row was written by
  this work.
* `WORKSPACE_ROOT` repointed at a scratch directory for every probe.
* **No `git stash`, no `checkout --`, no `restore`.** The base comparison ran
  in a detached worktree at `8cde2f5` with single-file swaps; the base file was
  restored with `git show 8cde2f5:... > file`, which reads rather than checks
  out.
* No artifact I measured was overwritten: nothing here ran a benchmark.

---

## 1. F5b — WHICH NUMBER IS AUTHORITATIVE, AND WHO OWNS EMITTING IT

**Re-derived at HEAD before the fix, on one 140,579-character document at
`observation_cap(131072) = 28,835`, both fetch sizes in one process:**

    BEFORE F5 (fetch = MAX_READ_BYTES 200,000)
      fetched 140,579 chars, truncated=False
      "[CUT: you were shown 28,607 of 140,579 characters. ..."
    AFTER  F5 (fetch = observation_cap 28,835)
      fetched  28,877 chars, truncated=True
      "[CUT: you were shown 28,608 of  28,877 characters. ..."

FIELD_03's trace reproduces exactly. 28,608/28,877 is **99.07%**; the model had
28,608 of 140,579, which is **20.35%**. And the reader's own marker was cut off
in BOTH arms — `content` on a truncated read is `cap + 42` characters here
(the marker's length varies with its digits, which is why nothing hardcodes
41), always over the limit, so the line carrying the file's size is destroyed
by construction on every paged read.

### THE ANSWER: NEITHER NUMBER IS AUTHORITATIVE, AND THAT IS THE FINDING

The two vocabularies were measured, not assumed:

* the reader emits `[TRUNCATED at <max_bytes> bytes of <st_size>]` — a
  **character** count printed under the word "bytes", against a **byte** count
  from `stat()`. F5a proves in the same file that those units differ by up to
  1.8x. So the survivor of that collision would have been wrong too.
* `delivered` emits `N of len(observation)` — the size of what it was HANDED,
  which is the file only while the caller hands it the whole file.

**The file's length IN CHARACTERS is known to nobody**, and counting it means
reading the whole file, which is the cost the paging guard exists to refuse.
So there are exactly two authoritative facts and each already has an owner:

| fact | owner | how it is produced |
|---|---|---|
| there is more after this | `workspace_tools.read_file` | `more = fh.read(1)` — asked of the file, in the unit the read was performed in |
| how many characters were shown, and the exact next offset | `delivered` | it applied the cut |

**`delivered` emits the sentence**, because it is the last hand on the text and
the only one that knows what survived the cut — and after this round it emits
**only what it owns**. On an observation that is itself a window it states no
total; on one it was handed whole it still states its own, because there it is
the producer.

### THE TEST THAT PROVES IT, AND WHY IT IS THE RIGHT TEST

`test_the_cut_sentence_does_not_move_when_the_fetch_size_does` reads the same
file twice — once at `MAX_READ_BYTES`, once at one page — and asserts the cut
sentence is **byte-identical** across the two. That is `BUILD_UNITS`' own
acceptance turned into an assertion: *"the DELIVERED bytes are identical either
way"*. If the delivery did not change, the sentence describing it may not
either. Executed after the fix, both arms produce the identical marker, and
`shown` is 28,543 in both.

### WHAT IT COSTS, NAMED

The honest sentence is longer: the paged marker goes from 228 to **292
characters**, so a truncated read now delivers **28,543** instead of 28,607 —
**64 characters, about 16 tokens, once per truncated read**. A whole-observation
marker is 193 characters and delivers 28,642. That is the price of not telling
the model it has finished a document it has seen a fifth of.

**F5b's fetch change is untouched.** The reader still fetches one page, the
86% waste is still gone, and the budget deaths FIELD_03 measured as fixed stay
fixed — nothing in this round goes near the fetch.

### HOW IT KNOWS, WITHOUT NAMING A TOOL

`"offset" in _arguments_each_tool_reads()[tool]`. **A tool that takes an offset
is a tool whose observation is a window onto something larger** — read off
`_dispatch` by the helper `_wrong_tools_argument` already depends on, so a
second paging tool inherits the honest sentence instead of silently regressing
to the old one. Executed: `offset` is read by `read_file` and by nothing else.
The continuation JSON now names `tool` rather than the literal `"read_file"`,
for the same reason. With the map unavailable the answer to both questions is
unknown and the sentence that claims least ships.

---

## 2. F7 — THE HEALTHY-RUN MEASUREMENT

The change is three lines: `_run_terms` skips a step whose `error_class` is in
`recovery.NOT_RUN`. One existing constant, two engines, one meaning — and the
string `finish` appears nowhere in the diff.

**Double judge, on the pinned snapshot, through the SHIPPED `_run_terms` called
unbound on real `Step` objects. Contract, answer, `cited` and `sources` held
fixed; `cited` and `sources` empty in BOTH arms, so the arithmetic and
elementhood slots are UNCHECKED identically either side and every difference is
a coverage difference:**

    run-units with a parsed contract : 43
      finished AND answered          : 21
      stopped early / unanswered     : 22
    slots compared                   : 337
    field-level comparisons          : 1,011   (slot / status / detail)
      fields differing               : 0
    verdict-level differences        : 0
    steps dropped from the bag       : 12

    the 12, by class and tool:
      RefusedBeforeExecution  profile_dataset 3   finish 2   list_files 2
                              inspect_rows 1
      RefusedAsFutile         transform_data 2    read_file 1   run_python 1

**Zero satisfied->VIOLATED, on all 43 units and on all 21 that finished and
answered.** The ship condition fixed in Gate 3 before the numbers were seen is
met with no exceptions to explain. **Nothing correct was newly accused**, and
this is the direction that could have accused: dropping terms can only turn
SATISFIED into VIOLATED or UNCHECKED.

`BUILD_TOUCHED` measured 40 units / 314 slots / 942 field-level comparisons and
21 healthy. Re-derived on the same pinned-artifact method, the corpus has grown
to 43 / 337 / 1,011 and the healthy population is **21 — unchanged**, which is
the check that the two measurements are of the same thing.

**THE NARROWER ARM WAS MEASURED TOO AND IS ALSO ZERO**: keying only on
`RefusedBeforeExecution` drops 8 steps instead of 12 and moves no slot either.
The wider arm ships because it is one constant the codebase already has rather
than a new one, and because `RefusedAsFutile` is the same fact — a call that
was never made. A filter that costs a new name and buys nothing is the same fix
with a place for a bug to live.

**THE CORPUS CANNOT SHOW THE TRUE POSITIVE, AND THAT IS STATED RATHER THAN
HIDDEN.** It holds only 2 refused-finish steps — the shape landed last round —
and neither draft happens to name a field in its run's contract. So the
recorded corpus proves the ABSENCE of false positives and nothing else. The
presence of the true positive is proved by the synthetic regression, in two
domains, where a refused draft naming both the subject and the grouping leaves
both slots VIOLATED and the identical text shipped as the answer leaves the
subject SATISFIED.

**NOTHING BLOCKS, AND IT IS ASSERTED RATHER THAN CLAIMED.** `_run_terms` still
has exactly ONE call site, still reaches only `objective.check`'s `run_terms`,
and the result still reaches only `result.objective`. `agent_loop.py` says it
in prose at that call — *"`answer`, `gate`, `stopped_reason`, `run_status` and
`completed` are all settled above this line"* — and
`test_the_term_bag_reaches_the_objective_check_and_nothing_else` PARSES the
module and pins it. Re-run green.

---

## 3. F4 — THE REMEDY IS NOW THE ONE THE CALL AFFORDS

**Re-derived on the pinned snapshot** (FIELD_03's figures were 18 / 208 on a
corpus that has since moved; the shape is identical and the ratio stronger):

    self-capping observations                        169
    landing on EXACTLY 6,000                          21  (12.4%)
      of those, tool = profile_dataset              21/21
      false positives                                   0
    profile_dataset's arguments, all 37 recorded calls: {('path',): 37}
    per-tool ceilings actually reached:
      profile_dataset 37 / 6000   transform_data 38 / 4735
      run_python      41 / 2068   inspect_rows   12 / 4789
      test_hypothesis 12 / 4667   screen_leakage 19 /  920
      read_document    6 / 2897   rank_signals    4 / 2872

`run_python` — the motivating story — still tops out at **2,068 characters,
34% of the cap**, and has never fired this branch.

**The remedy is now chosen from `_arguments_each_tool_reads()`**, the same
dispatch parse `_wrong_tools_argument` already uses. Executed, after:

    profile_dataset  "THIS CALL HAS NO REMEDY: it takes no argument that
                      narrows what it returns and none that sends its output
                      anywhere but here ... Ask for the part you need from a
                      tool that returns a SELECTION."
    read_document    same
    rank_signals     same
    screen_leakage   same
    test_hypothesis  same
    inspect_rows     "Ask for less with `columns` or `limit`."
    transform_data   "Send the whole of it to a file with `output_path` and
                      read that file back in pieces."
    run_python       "Have the code write its full output to a file and read
                      that file back in pieces."

No tool is named in the note, the cap is not raised, and **the trigger is
untouched** — 5,999 and 6,001 still do not announce, `read_file` still does
not, and the 0-false-positive record is the same record.

---

## 4. F5a — THE DISCRIMINATOR IS NO LONGER THE ALPHABET

**Re-derived before the fix**, real `_paging_instead_of_querying` and real
`workspace_tools.read_file`, the only stand-in being `self`:

    page 28,835 CHARACTERS   budget 3 pages = 86,505 CHARACTERS
    supplier export : 52,043 chars / 94,809 bytes (1.82)
      st_size seen by the guard 94,809  ->  REFUSED on page zero
      "REFUSED. ... paging it would take more than 3 reads ..."
      pages actually required: 2
    ASCII control   : 52,043 chars / 55,931 bytes (1.07)  ->  ALLOWED

**After**, same two files, same process:

    supplier export : guard sees 53,191 chars  ->  ALLOWED   (true 52,043)
    ASCII control   : guard sees 53,338 chars  ->  ALLOWED   (true 52,043)

`_bytes_on_disk` became `_chars_on_disk` — the rename IS part of the fix, since
the defect was a name that told the truth about its return value and a caller
that wanted a different unit. `st_size` is divided by a bytes-per-character
ratio measured from a **64 KiB head sample**, never below 1.0. No encoding,
language or suffix is named anywhere; the ratio is a property of the file,
measured, so a script that does not exist yet is measured rather than
classified. The file is never read to count it.

The estimate overshoots the true count by **2.2%** on the multibyte case, from
the ASCII header in the sample — the ceiling Gate 3 named in advance. Both
oversized cases, ASCII and multibyte, are still refused, and the distractor
that proves it is sized JUST over the line on purpose.

---

## 5. F8 — THE ROUTE SET, FILED WHERE THERE IS ONE

`_refused_turn` now takes `options` and passes it to `Step`. Of its five call
sites, exactly one refuses a **call** and holds an enumerated route set
already: the grounding refusal, whose `_ground_refusal` prints
`self._ground_gate` as prose. That same allow-list is now filed structured,
**not re-derived** — the rule `Step.options` states in its own comment. The
four that refuse an **answer** enumerate nothing and pass nothing, and because
`to_dict` omits an empty `options`, that absence now means "none was
enumerated" instead of "the field was never wired".

**AND THE OPPORTUNITY BUILD IS NOT MADE.** FIELD_03 found two fresh
opportunities and the loop TOOK the enumerated route in both, two and four
steps later. That strengthens `BUILD_UNITS`' refusal to withdraw the tool from
`reachable`, and the refusal stands. Nothing here forces the model's hand.

---

## 6. THE PREAMBLE, AND WHAT THIS ROUND COSTS THE PROMPT

**9,244 against a ceiling of 9,280, headroom 36 — EQUALITY asserted through
the real `tests/test_prompt_compression.alpha_reachable` fixture, imported
rather than rebuilt**, and `ALPHA_RUN_CEILING` imported beside it rather than
restated. Measured before and after: **identical, 9,244.**

Cost 0, as predicted. Every change is post-run bookkeeping (`_run_terms`,
`Step.options`), a guard that runs before a tool (`_chars_on_disk`), or the
text of an observation handed to the model AFTER a tool ran (`delivered`).
None of it is in the per-call preamble.

The per-observation cost is real and is named in §1: 64 characters on a
truncated read, and ~99 characters on a self-cap note for a tool with no
remedy.

---

## 7. THE SYNTHETIC REGRESSION

`tests/test_two_producers_one_sentence.py`, **32 tests**, two domains sharing
no vocabulary — a kelp bed harvest register and an armoury's plate-storekeeping
log, every token grepped to zero first and five earlier picks dropped BECAUSE
the grep found them (`creamery`, `curd`, `rennet`, `affinage`, `luthier`), plus
`racking` dropped by hand at 25 substring hits and replaced with `shelf_ref`.

**19 of the 32 fail at base**, in a detached worktree at `8cde2f5`. The 13 that
pass on both sides are deliberate: the premise check, the protections, and the
distractors.

### EVERY DISTRACTOR WAS EXECUTED AGAINST ITS MUTANT, NOT ASSERTED

The shipped `agent_loop.py` was copied into the worktree, one mutation applied,
and the named test run. A distractor that does not fail here is not a
distractor:

    F5b  no total for anything     -> test_a_whole_observation_still_states_its_own_total   FAILED
    F7   drop every failed step    -> test_a_tool_that_ran_and_errored_still_counts         FAILED (both domains)
    F4   no remedy for anything    -> test_a_tool_that_can_narrow_is_still_told_to_narrow   FAILED
    F5a  st_size over a constant   -> test_an_ascii_file_over_the_budget_is_still_refused   FAILED (both domains)

The F5a distractor **did not catch its mutant on the first attempt** and is
recorded rather than quietly repaired: the fixture was ten times the budget, so
a wrong divisor refused it too. It was re-sized to sit between the budget and
the budget times any plausible constant, and only then did it fail. A test that
passes because its fixture is extreme is not a test of the rule.

The F7 distractor is the sharp one. Every run profiles a file before it touches
it and every refused turn has `ok=False`, so *drop every failed step* passes
every refused-draft assertion in the file — and fails on a `transform_data`
that REACHED the tool and came back with a `KeyError`. That call still asked
for the column it named. The rule is about turns that never ran, not turns that
went badly.

---

## 8. ONE INHERITED ASSERTION WAS CHANGED, AND IT WAS ASSERTING THE DEFECT

`test_reread_is_not_progress.py::test_an_observation_too_big_for_the_prompt_says_it_was_cut`
asserted `f"{len(MANUAL):,}" in out` — *"the marker must say how much there
was"*. That is exactly the claim F5b refutes: the only number `delivered` holds
is how much it was HANDED, and the assertion passed happily while the marker
read "28,608 of 28,877" on a 140,579-character document, because it reads a
number back out of the string the code just wrote.

Its own docstring says what it is for — *"Silent is the whole defect: 2697
could not tell a short file from a beheaded one"* — and that is what it now
asserts: that the cut is announced, that the model is told this is one window,
and that the next offset is named. **The comment was the specification; the
assertion had drifted off it.**

The only other inherited change is one renamed reference in
`test_a_guard_counts_what_it_protects.py`.

---

## 9. WHAT THE LOOP STILL TELLS THE MODEL THAT IS NOT TRUE OF THE WORLD

Named because the round closed four of these and not the rest.

1. **A satisfied coverage slot still cannot prove a measurement.** It says the
   run's executed arguments, its tool names or its shipped answer carried that
   word. It does not say the column was read, that it was read from the file
   the question meant, or that the figure reported came from it. Coverage is an
   ABSENCE detector; this round only removed one more way of faking the
   absence. `slotVerified` is still always `None`.
2. **The continuation offset is exact; the END is not knowable from the
   message.** A run paging a file learns where to go next and never learns when
   to stop, because no one holds the character total. The reader's `truncated`
   flag settles it and does not survive the cut — a run finds the end by
   reading past it and being told so.
3. **`read_file` still reports `size_bytes` under a `content` measured in
   characters**, and its own marker still prints a character count under the
   word "bytes". The fix above stops the model being told a false total; it
   does not repair the reader's sentence, which is a cross-file change and is
   written out verbatim in §10.
4. **The step-ref route is still advertised and still taken 0 times in 58
   turns.** FIELD_03 Part 1. Nothing in this round touches it, and it remains
   the third time this loop has measured that telling a model about a route is
   not a harness.
5. **`_chars_on_disk` estimates from a head sample**, so a file whose body is
   unlike its head is still estimated wrong — less often and by less, never
   never.
6. **A refusal of an ANSWER still files no route set**, because none was
   enumerated. The reader can now distinguish that from a missing field, which
   is progress and is not the same as knowing what was open.

---

## 10. THE CROSS-FILE CHANGE, WRITTEN OUT VERBATIM AND NOT APPLIED

`workspace_tools.py` is not my file, so this is stated rather than made. It is
**not required** by anything above — the shipped fix is entirely inside
`agent_loop.py` and does not read the reader's marker — but the second
vocabulary is still wrong in its own right and the next reader deserves to know
in one place.

In `app/engines/workspace_tools.py::read_file`, the truncation marker currently
reads:

```python
        "content": (
            content + (
                f"\n\n... [TRUNCATED at {max_bytes} bytes of {size}]" if truncated else ""
            )
```

`max_bytes` is the count handed to `fh.read()` on a TEXT handle, which is
CHARACTERS, and `size` is `stat().st_size`, which is BYTES. The function's own
comment eleven lines above says so — *"`size` is BYTES from stat() and
`content` is CHARACTERS"* — and then the marker prints one under the other's
name. The honest form states each in its own unit and claims no ratio between
them:

```python
        "content": (
            content + (
                f"\n\n... [TRUNCATED after {len(content)} characters; "
                f"the file is {size} bytes]" if truncated else ""
            )
```

This changes no behaviour in the loop: the marker is appended past the delivery
cap and `delivered` removes it on every truncated read. It matters to anyone
reading the tool's output directly, and to whoever next tries to recover a file
size from that line.

---

## 11. RISK, NAMED

* **F7** — a run whose only record of a field is a call the harness refused
  before it ran now reports VIOLATED rather than SATISFIED. Zero occurrences in
  43 contract-bearing run-units and 337 slots; it is the shape to watch, and it
  is the same shape `BUILD_TOUCHED` left watching `rank_signals`.
* **F5a** — a file whose head is unrepresentative of its body is still
  over-refused. The direction of the change is monotone: every file refused
  after it was refused before it, so nothing newly refuses.
* **F5b** — the model is told less than it was told. It was told something
  false, and a run that used the old denominator to decide it was finished will
  now read on. The cost is steps on a document whose end is only discoverable
  by reaching it.
* **F4** — a tool that gains a narrowing argument gets the right advice for
  free; a tool whose narrowing lives somewhere other than an argument name gets
  "NO REMEDY" wrongly. `run_python` is the case that nearly was, and it is
  caught because `code` is checked for by name.
* **The corpus is 43 contract-bearing run-units.** Above this system's noise
  floor for a MECHANISM and below it for a RATE. No rate is claimed.

---

## 12. ACCEPTANCE

* **F5b — the cut sentence no longer varies with the fetch**: met, asserted by
  byte-identical comparison across the two fetch sizes, in two domains.
* **F7 — zero satisfied->VIOLATED on a run that finished and answered**: met,
  0 of 337 slots over 43 units, 21 of them healthy; 1,011 field-level
  comparisons, 0 fields differing.
* **F4 — every firing names a remedy the call affords**: met, executed for all
  nine self-capping tools.
* **F5a — the same file in two alphabets gets one verdict**: met, and both
  oversized cases still refused.
* **F8 — a refusal that enumerated routes files them**: met; the four that
  enumerate none file none, and that is now a statement.
* **The filed tuple unmoved except where F7 deliberately moves coverage
  verdicts**: met — and F7 moved **none**, counted and named.
* **Preamble equality at zero cost**: met, 9,244 / 9,280 / headroom 36, through
  the real fixture.
* **Gate 1 green**: met, `test_no_benchmark_vocabulary_reaches_the_model.py`,
  7 passed.
* **Known reds exactly `test_integration_wiring` (2) and
  `test_promoted_tools_replay` (4)**: met, re-run and unchanged. The full suite
  is 3+ hours; **31 affected suites were selected by grepping the tests for
  every symbol this round touches** and run — 815 passed, 1 xfailed, plus the
  6 known reds. The one further red this round produced is §8, and it was the
  test asserting the defect.

