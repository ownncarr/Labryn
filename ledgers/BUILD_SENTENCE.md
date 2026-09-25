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

Written below, after, against the tree it ran on.
