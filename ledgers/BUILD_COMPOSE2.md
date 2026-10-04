# BUILD_COMPOSE2 — Agent B, harness architect, charter COMPOSE2

Seat files: `app/engines/partial_report.py`, `app/engines/conclude.py`,
`app/engines/run_ledger.py`, tests I create, `ledgers/BUILD_COMPOSE2.md`.
Start commit `f8be049`.

MILESTONE: the stopping bar changed mid-round. `MILESTONE_TRUSTWORTHY_RUN_V1`
criterion 6 ("answer -> evidence -> caveat -> next step", 1 of 133) is now
`MILESTONE_DEFENSIBLE_DELIVERABLE_V1` **item 9** ("Separate answer, evidence,
caveat, and next action"), and three of its neighbours land on this seat:
**item 8** (explain in human prose), **item 10** (refuse without sounding
broken) and **item 14** (what did you use, what did you compute, why can I
trust it). Each is answered below, item 8 with a stated limit.

Predecessor: `ledgers/BUILD_COMPOSE.md`. It REFUSED a new composer with numbers
and that refusal stands here. It left two verbatim handovers; **this ledger
refutes half of the first one** (see Q1) and leaves the second alone.

## GATE 3 — three questions, my prediction for each, BEFORE any code

**Q1. Does the ANSWER slot need the foreign call-site change HANDOVER 1
specifies — a new `answer=` keyword on `build` plus a line in
`agent_loop.py`?**
Prediction: **NO — zero foreign lines.** `agent_loop.py:7453` calls
`run_graph.record_result` and `:7491` calls `partial_report.build`
*afterwards*, by its own comment, "because it reads the graph that call just
wrote". `record_result` writes `output:<run>` with `attrs["answer"]` in full
(`run_graph.py:1013-1016`), and `build` already loads that node into `out` via
`_output_attrs`. So slot one is already inside this module's own declared
source — the run graph — and HANDOVER 1's two-file shape collapses to one
file. I predict the handover's `agent_loop` half is unnecessary and its
`build(answer=...)` keyword is a second carrier for a fact already in hand.

**Q2. Does filling slot one by quoting that answer nest one harness document
inside another?**
Prediction: **YES, on exactly the partial doors.** `_finish_partial` sets
`result.answer` to `_partial_answer`'s own write-up, so on those runs the
output node's answer IS a harness document — FIELD_08 measured 38 of 133
answers in that shape. I predict a blind quote roughly doubles the narrative
on those runs and repeats its own measurement section verbatim, and that the
rule has to come from the RECORD (the stop reason the door filed), never from
matching the document's first line, because a first-line match is the
deny-list shape `api/workflows.py:54` already records costing a leak.

**Q3. What fraction of what a reader would hold from this module is machine
record rather than prose — an absolute filesystem path, a float carrying more
significant digits than any measurement has, or an internal engine name?**
Prediction: **all three present, the path on the majority.** `_established`
quotes graph node attrs, and FIELD_08's quote of the rival composer carries the
user's home directory twice, `effect_size: 3.1282314429180724`, and the module
name `data_engine` twice. I predict this module shares the first and third and
I will measure before writing a rule for any of them. **If a count is 0 I say
so and build nothing for it.**

Scored at the end of this ledger.

## GATE 2 — two fresh domains, no shared vocabulary

| | A | B |
|---|---|---|
| word | `OSIERBED` | `PACKHORSE` |
| columns | `bed_code`, `rod_length_mm`, `cutback_season`, `osier_variety` | `stage_id`, `load_weight_kg`, `drover_name`, `toll_paid` |

`grep -riw` over `ledgers/`, `backend/tests/` and `backend/scripts/`: **0 hits
for all ten tokens.** No token is shared between the two. (`SALTERN` 15 files,
`ROPEWALK` 17, `LIMEKILN` 9, `TURBARY` 9, `DOVECOTE` 10, `FULLING` 6,
`SALTMARSH` 4, `BOATHOUSE` 3 and `rod_length_cm` 1 were rejected on the same
grep; `rod_length_mm` replaced the last.)

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green, and no domain
word of mine in production code **or in its comments**.

## BUDGET

Asserted at EQUALITY: `agent_loop.preamble_tokens(alpha_reachable) == 9_244`.
Nothing here touches a prompt, a schema property or a declared tool.

---

# THE DESIGN QUESTION, ANSWERED WITH THE NUMBER THAT DECIDED IT

**Reading taken: the REPORT IS THE DELIVERABLE.** Not "the four slots belong to
the chat reply and the report is its long form", and not "two products".

The number: **the one field a reader holds has two authors and they differ in
size by 42x.** Measured over all 292 runs in the live store, `partial_report.
build` run against a COPY with the state root repointed:

    runs                                                    292
    answers present on the output node                      134
      ...written by the AGENT (run status not `partial`)      96   median   102 chars
      ...written by the HARNESS (`_finish_partial`)           38   median 4,257 chars
                                                                   max    7,104 chars
    reports carrying an answer under any heading              0 / 292
    output nodes carrying a blocking gate verdict            34 / 144

Reading "the slots belong to the reply" has **already been implemented, and it
is the measured defect**: `agent_loop._finish_partial` puts the long-form
write-up into the reply field, which is FIELD_08's "38 of 133 answers are a
measurement dump" and is what the user's cold read scored. Putting a
document-scale object in a one-paragraph slot is the conflation, not the cure.

Reading "two products" is refuted by the same 38 rows: they already share one
field.

So the report is the deliverable, and **the new milestone's item 14 is the
strongest argument for it** -- "what did you use, what did you compute, why can
I trust it" is `links` + `established` + the gate's recorded verdict, three
things this module already reads off the graph and no other composer holds
together.

## AND THE READER LANDED WHILE THIS WAS BEING BUILT, which settles reachability

At my start commit `f8be049`, `result.partial` had **2 references in all of
`backend/app/` -- both the writer -- and 0 in `frontend/`**. At `8ce60b7` the UI
seat committed `frontend/lib/run.ts`: `interface PartialReport` mirrors
`PartialReport.to_dict()` key for key and `runStateFrom` maps `narrative`. So
the predecessor's HANDOVER 2 has landed, its strict xfail XPASSED on this
tree, and **the xfail is deleted and inverted into a ratchet** -- a composer
whose only renderer is removed is the defect coming back.

This build is therefore NOT inert: slot one reaches that reader as prose the
day it lands, with no frontend change at all.

# WHAT I BUILT -- one file, four edits, no new module

`app/engines/partial_report.py`. `conclude.py` and `run_ledger.py` are
UNTOUCHED (see WHAT I REFUSED).

1. **`_answer_slot(answer, by_the_agent, blocked)`** -- slot one, three states,
   each a different recorded fact and none of them an error: an answer the
   agent wrote (quoted verbatim), an answer the HARNESS wrote at a door the
   agent never reached (attributed, deliberately NOT quoted, because what it
   contains is the sections below), and no answer at all.
2. **`build` derives all three from the output node.** `answer`,
   `status != "partial"`, `len(blockedBy)`. **No new keyword and no call-site
   change** -- see Q1.
3. **The preamble stopped saying something false of 96 runs.** It asserted
   "None of it is the agent's interpretation: the agent never wrote one" on
   EVERY door, and this module is built on every door. Now the claim is made
   only where it holds and the exception is named where it does not.
4. **The trailing addresses heading is `WHERE TO LOOK THIS UP`, not
   `EVIDENCE`.** A reader checking the four slots in order found the word
   EVIDENCE last of six headings, over a section holding node ids. Addresses
   are "what did you use"; the evidence slot is "what did you compute".

`to_dict()` grows `answer`, `answerIsTheAgentS`, `answerBlockedClaims`, so
item 9's "SEPARATE answer, evidence, caveat, next action" holds as data and not
only as prose -- a renderer cannot separate what arrives already joined.

## WHAT A READER HOLDS, BEFORE AND AFTER (same 292 runs, same probe)

| | before | after |
|---|---|---|
| reports whose slot one is the agent's own answer | 0 | **96** |
| reports naming the harness as the answer's author | 0 | **38** |
| report length, min / median / max | 746 / 808 / 4,314 | 873 / 1,000 / **4,787** |

The max grew by **473 characters, not by 7,104**: the harness-authored answers
are attributed, not nested. That is Q2's prediction, measured. (Re-measured
after the wording change, which shortened the head by 14 characters.)

## ITEM 10 -- "refuse without sounding broken" -- IS IN THE WORDING, AND IT IS ASSERTED

The three slot-one sentences are regressions, not comments. The no-answer
branch is checked for the register as well as the branch: no `error`,
`exception`, `Traceback` or bare `None` may appear inside slot one, in both
domains. And a CLEAN gate adds no sentence at all -- a deliverable that
announces "0 claims were held back" invites the reader to ask what the
machinery is.

## THE GATE'S VERDICT, AND THE ONE ASSERTION I HAD TO CORRECT BY RUNNING IT

Slot one reports **how many** claims the real gate held back; slot three
(`WHAT REMAINS OPEN`) already reports **why each one** was, from the producer
`_open` names. My first spelling asserted the reason was absent from the whole
report and FAILED on behaviour that is correct. The two slots divide one fact;
the test now guards the division rather than an absence.

## AND SLOT ONE IS NOT RE-JUDGED HERE, WHICH IS THE ONE RULE I BROKE ON PURPOSE

Every other line in this report goes through `admits`. Slot one does not, and
the measurement is the argument: `build`'s own docstring blesses calling it
with no ledger and the loop does, so `admits` here would be an EMPTY ledger
judging the one text in the report that the REAL gate has already judged with
the real ledger at the moment it was formed -- and it would withhold every
answer carrying a figure, which is 96 of the 134. The verdict travels as a
count instead, which is the answer this module already gives for evidence
addresses and for enumerated routes.

---

# HANDOVER -- ONE PATCH, THREE EDITS, ALL IN `frontend/lib/run.ts`

Proven by execution: applied to a copy, the strict xfail
`test_the_reader_can_tell_whose_words_the_answer_is` went RED (XPASS), and the
file was restored byte-identically (see MUTATION).

**LINE NUMBERS RE-DERIVED AT `2324393`**, after the UI seat moved the report
out of a Report tab and into the chat where the question was asked. 54/55, 120
and 287 are unchanged.

**WHY IT MATTERS, with the number.** `run.ts:287` fills the answer slot with
`s.answer` -- the loop's `answer` field. On the **38 of 134** runs whose status
is `partial` that field is the HARNESS's write-up, **median 4,257 characters**,
and the agent's own answer does not exist. So the four-slot card the UI seat
designed (BUILD_UI §5C) renders a measurement dump in slot one on 29% of runs
unless it reads authorship. The backend already sends it.

### 1. `frontend/lib/run.ts`, `interface PartialReport`, after line 55 (`narrative: string;`) -- replace those two lines

```ts
  links: string[];
  /** SLOT ONE in the AGENT's words, or '' when the agent never wrote an
   *  answer. Empty is also what a HARNESS-written answer leaves here, which is
   *  a different fact — `answerIsTheAgentS` tells the two apart. */
  answer: string;
  /** False when the loop's own `answer` field holds the harness's write-up
   *  rather than the agent's conclusion: `run_status === 'partial'`, which is
   *  true exactly when `agent_loop._finish_partial` wrote it. 38 of the 134
   *  answers in the store, median 4,257 characters against 102. */
  answerIsTheAgentS: boolean;
  /** How many claims in that answer the real gate held back. A count, never
   *  the verdict text — the reasons are in `open`. */
  answerBlockedClaims: number;
  narrative: string;
```

### 2. `frontend/lib/run.ts`, `runStateFrom`, line 120 -- replace that one line

```ts
        answer: String(p.answer ?? ''),
        answerIsTheAgentS: p.answerIsTheAgentS === true,
        answerBlockedClaims: num(p.answerBlockedClaims) ?? 0,
        narrative: String(p.narrative ?? ''),
```

### 3. `frontend/lib/run.ts`, the slot assembly, line 287 (`answer: s.answer,`) -- replace that one line

```ts
    // THE AGENT'S WORDS OR NOTHING. `s.answer` is the loop's answer FIELD, and
    // on a `partial` run the harness wrote it: a document-scale write-up of
    // the measurements, which is what the report below already renders. Slot
    // one takes the agent's own answer when there is one and says so when
    // there is not, rather than putting a 4,257-character record where a
    // sentence goes.
    answer: p && !p.answerIsTheAgentS ? null : (p?.answer || s.answer),
```

Acceptance: `tests/test_the_deliverable_opens_with_the_answer_it_gave.py::
test_the_reader_can_tell_whose_words_the_answer_is` XPASSES. Delete its
`xfail` marker. Nothing on the backend has to move -- the three keys are in the
`/state` payload already.

(If slot one is `null`, the card's own absent-slot wording applies; the full
sentence explaining whose words the answer field holds is already in
`partial.narrative`, under the first heading.)

---

# WHAT I REFUSED

## 1. A NEW COMPOSER, AND A SECOND RENDERER INSIDE THE ONE I OWN

My predecessor refused a sixth composer with numbers and that refusal stands.
I also refused the obvious follow-on: a reply-sized `deliverable()` beside
`_narrative`. **One renderer, four slots, one more heading.** Two renderers of
one object in one unread-until-today module is the same defect at a smaller
scale, and the slot that was missing was missing from `_narrative`, not from a
module that does not exist.

## 2. THE NEXT-ACTION SLOT STILL HAS ONE PRODUCER, AND HERE IS WHAT THE READER GETS

`conclude.NEXT_CAPABILITY_PRODUCER` measures the harness's own next-capability
signal at **42.9% over 85 runs / 301 turns**; `partial_report`'s module
docstring measures the text-derived version at **1 in 18**. A third producer
would be a second opinion two others refuse to publish as a value. `conclude.py`
is untouched this round.

The new milestone's item 9 asks for the SEPARATION, not for a recommendation,
so the slot is present on every report and says one of three things, in this
order of preference:

1. the plan step this run FILED, selected, and never called -- `_next_action`
   off `run_graph.obligations`, a capability name from the pre-registration,
   not from prose. **55 of the 292 reports** hold one (FIELD_09 measures 54 of
   the 134 answered runs from the other end, which agrees), and only **6 of the
   51** runs whose record holds all of answer, evidence and caveat hold it too
   -- so the slot is usually one of the other two branches, and saying which is
   the point.
2. otherwise, a COUNT of the routes the harness enumerated for a call it
   refused and the run did not take, with a pointer to `routesNotTaken`. Not
   the strings -- they are prose written for the model.
3. otherwise, that the harness can derive no next action from this run's state,
   and where what this run needs is written instead.

**Why that is honest rather than thin:** the alternative at 42.9% is a
recommendation the reader cannot tell from a derivation, in the slot a working
analyst acts on, in a document whose whole premise is that every line names the
code that produced it. A slot that says "nothing could be derived" is a fact
about the run; a slot that is right 3 times in 7 is a liability the reader
carries without knowing they are carrying it. FIELD_08's own "not allowed
fixes" names the other half: requiring a next-step sentence at the finish door
would convert a readability gap into a run failure for 118 of 133 answers.

## 3. I DID NOT SANITISE THE AGENT'S OWN WORDS

Q3 predicted this module prints machine record -- absolute paths,
over-precise floats, internal engine names -- and **it was REFUTED: 0 of 292
on all three** (see Q3 scored). After slot one lands, a path-and-float scan
finds 18 long floats across 8 reports and one engine-shaped word, and **every
one of them is inside the quoted agent answer**, verified run by run. Rounding
an agent's figure or deleting its wording inside a quotation would make slot
one a paraphrase, which is the one thing a verbatim slot cannot be.

The dumping FIELD_08 measured -- the user's home directory twice,
`effect_size` to 17 significant figures, `data_engine` twice -- is
`agent_loop._partial_answer`'s, which quotes raw step observations. That file
is not mine. It is named here so it is a decision rather than an omission, and
the one-line version of the fix is: that composer's whole output is this
module's `narrative` with one more section, and the two should not both exist.

## 4. I DID NOT TOUCH `run_ledger.py`

It is reachable (`api/projects.py:3461`, `api/workflows.py:668`) and it is
**MODEL-facing**: `render_run_status`'s own docstring says "rendered small
enough to sit in a prompt". Putting a user's deliverable there would spend
prompt tokens on the wrong audience and would be a seventh composer. Checked,
not assumed.

---

# TWO COMMENTS THAT OUTRAN THEIR CODE (Standing Order 1)

1. **`_narrative`'s head comment is false of this module.** It says "The first
   line is written to be a TITLE. `workflows._finding_title` takes the answer's
   first non-markup line and cross-run memory carries it". `_finding_title`
   takes the **RESULT** (`workflows.py:1220`, `_finding_title(result)`), and
   this narrative is never `result.answer` -- the identical comment at
   `agent_loop.py:8150` is true there, because `_partial_answer`'s output IS
   the answer. Carried across from the sibling composer. Left in place with
   this correction recorded rather than silently deleted: a future seat should
   not treat the report's head line as load-bearing for memory.
2. **The preamble's second sentence was false on 96 runs** and is fixed above.

---

# GATE 3 -- SCORED

**Q1 -- zero foreign lines. PREDICTION HELD, and the handover's own spelling is
refuted.** `build` grows no keyword and `agent_loop.py` is untouched. The
answer, its author and the gate's blocking count were already on
`output:<run>`, which `build` already loads, because the loop calls `build`
AFTER `run_graph.record_result` -- by its own comment, "because it reads the
graph that call just wrote". HANDOVER 1's `build(answer=...)` would have been a
second carrier fillable only by the one caller that remembered it, and the
derivation covers replay and the API for free. Kept as a regression:
`test_build_grows_no_answer_keyword`.

**Q2 -- yes, it nests, and the size is worse than I guessed. PREDICTION HELD.**
I predicted "roughly doubles". Measured over the 38 partial-door runs: report
median **2,295** chars, their harness-written answer median **4,257**, so a
blind quote gives **7,076 -- +208%**, with a worst case of **10,146**. The rule
is `status == "partial"`, one recorded field, and the deny-list alternative is
killed by `test_the_author_is_read_from_the_status_and_not_from_the_text`
(mutant M2).

**Q3 -- REFUTED, and I built nothing for it.** I predicted all three present,
the absolute path on the majority. Measured over all 292 reports at my start
commit:

    an absolute filesystem path        0 / 292
    a float with 7+ decimal places     0 / 292
    an internal engine name            0 / 292

This module's own prose prints none of it. The dump FIELD_08 quoted -- the home
directory twice, 17 significant figures, `data_engine` twice -- belongs to
`agent_loop._partial_answer`, which quotes raw step observations; this one
quotes items whose text it composed. **So no sanitiser was written**, per the
rule in the question. After slot one lands the same scan finds 18 long floats
in 8 reports and one engine-shaped word, and every hit is inside the quoted
agent answer, checked run by run -- which is a quotation, not a leak.

The question was still worth asking: it is the only reason I know that the
composer a reader will now see is clean, and it stopped me writing a
rounding rule that would have silently edited the agent's figures.

---

# MUTATION -- EVERY GUARD AND EVERY PROBE

Radius: the three files that concern this composer -- my new regression, the
predecessor's ordering file, and the no-model/gate file -- **81 tests**.
Baseline `80 passed, 1 xfailed`. Each mutant applied, run, reverted, and the
file verified byte-identical by sha256.

| mutant | effect |
|---|---|
| M1 authorship ignored, always the agent | **2 red** -- the harness-authored pair, both domains |
| M2 authorship keyed on the TEXT (deny-list) | **2 red** -- the mimic pair, both domains |
| M3 slot one re-judged by `admits` | **4 red** -- the figure-carrying domain's opening, no-ledger, mimic and blocked-claim cases |
| M4 slot one moved after slot two | **8 red** -- both order tests in both files, both domains |
| M5 the gate's count becomes its prose | **2 red** -- the slot-one/slot-three division, both domains |
| M6 the preamble denies the answer again | **2 red** -- both domains |
| M7 the addresses heading named `EVIDENCE` again | **1 red** |
| M8 the no-answer default flipped | **1 red** -- after the probe was fixed; see below |
| HANDOVER applied to `frontend/lib/run.ts` (both edits) | **1 XPASS -> RED**, which is the handover proven by execution |

`partial_report.py` sha256 `bbd09ea0bb62...`, `frontend/lib/run.ts` sha256
`fefaf5c1beb2...`, both verified after every mutant.

## M8 SURVIVED ITS FIRST PROBE, AND THE PROBE WAS THE DEFECT

The first spelling of the default test went through `build`, and
`store.load_run_graph` returns an **EMPTY `Graph`, not `None`**, for a project
it has never seen -- so `build`'s `g is None` branch is nearly unreachable and
the test exercised the COMPUTED value rather than the default it was named
after. A mutant flipping the default survived it. `_narrative` is now called
directly with the parts dict that branch really passes, and M8 is red. This is
the "a probe is a guard too" rule catching me once, recorded because the next
seat will reach for `build` the same way.

## AND THE MUTATION HARNESS ITSELF BIT ME, on a file I do not own

The first harness used `pathlib.write_text`, which on Windows translates `\n`
to `\r\n`. `frontend/lib/run.ts` is stored LF, so "restoring" it rewrote 292
line endings: `git diff` reported **0 bytes** (git normalises) while
`git status` reported it **modified**, and the file is STAGED by another seat.
Caught by the harness's own sha256 assertion, which is the only reason it was
caught at all. Restored from the index blob byte-for-byte --
`git show :frontend/lib/run.ts` written with `write_bytes` -- sha256 back to
`fefaf5c1beb2`, `git status` clean on that path, and the second harness does
all IO in binary. **A mutation harness that writes text on this platform
cannot prove it restored anything.**

---

# RED BASELINE -- DERIVED, NOT ACCEPTED FROM ANYONE

Detached worktree at `8ce60b7` in `%TEMP%/compose2_base`, `__pycache__` cleared
repo-wide first, the whole summary written to a file rather than tailed.

**RADIUS: 61 files / 1,196 tests** -- every test file that imports
`partial_report`, `conclude` or `run_ledger`, plus every file whose NAME
concerns an answer, a deliverable, a report, a conclusion, a ledger, a gate, a
result or a finish.

```
3 failed, 1193 passed, 3 skipped, 4 xfailed in 395.59s (0:06:35)

test_a_benchmark_artifact_carries_the_whole_result.py::test_the_runner_does_not_spell_a_result_for_itself[p3_silence.py]
test_a_benchmark_artifact_carries_the_whole_result.py::test_the_runner_does_not_spell_a_result_for_itself[p6_milestone.py]
test_absence_answers_are_durable_findings.py::test_grouped_percentage_rounding_at_half_unit_is_not_refused
```

**None is mine**, and these are the same three the predecessor attributed: the
two parametrised ones run over `backend/scripts/benchmarks/field08/`, a Field
Auditor's files, and the third fails identically at `6930b4b`. The coordinator's
note that `test_two_producers_one_sentence` is fixed at `d3f9a94` is confirmed:
it is green in this baseline.

---

# AND TWO WORDINGS, BECAUSE I RENDERED THE REPORT AND READ IT

Milestone item 10 is "refuse unsupported claims **without sounding broken**",
and the only way to score it is to look. Two real reports rendered off the live
copy -- one `complete`/`unanswerable`, one `futile_loop_partial` -- and the
first line of the first one read:

    PARTIAL REPORT (...) - the run stopped at unanswerable.

over a run whose answer was "the data set does not contain [the named field]
for any [unit], so this question cannot be answered from the available data" --
which is the most expensive correct thing this product does. **"PARTIAL" was
printed on all 219 `complete` runs of the store's 292**, because this module is
built on every door, and the door arrived as a bare kind string in the first
line a person reads. Both fixed: the document is named for its reader, and the
door is said ONCE under WHY IT STOPPED in the English sentence `STOP_REASONS`
keeps for it -- which is this module's own existing rule for the remedy,
applied to the name. `stop.reason` is still a field.

**And removing it cost a reader something, which a test caught and I did not
predict.** For a door the harness has NO sentence for -- `crashed`, `timeout`,
`unsummarisable`, 13 of 63 runs in the benchmark corridor -- the head was the
only place the word reached a reader, and
`test_a_stop_reason_the_harness_has_no_sentence_for_is_reported_not_withheld`
went red in both domains. The word moved into that sentence. **Not as a
`repr`**: the quotes make the gate read it as a column claim --
`agent_loop._undelimited` records the identical trap, "a JSON key is a quoted
identifier and the gate reads one as a column claim" -- and the WHOLE
explanation was then WITHHELD, so naming the word would have cost the reader
the sentence as well. Two failing runs to find that, both domains, and it is
why the rule in this project is to execute rather than to read.

| mutant | effect |
|---|---|
| M9 the head calls every run partial and names the door | **4 red** -- both wording tests, both domains |
| M10 an unrecognised door loses its word again | **2 red** -- the pre-existing test, both domains |
| M11 the word named as a `repr` | **2 red** -- the same test, by WITHHELD rather than by absence |

# ITEM 8, "EXPLAIN WHAT IT FOUND IN HUMAN PROSE" -- WHERE I STAND AND THE LIMIT

**Slot one IS the prose, and it is the agent's.** A harness-written narration
of the same material would be a second voice saying what the agent already
said, at the quality `NEXT_CAPABILITY_PRODUCER` measures for harness-derived
judgement. The harness's job here is the evidence, the caveat, the door and the
addresses; the explanation is the answer, quoted.

**The limit, stated rather than hidden: on the 38 partial-door runs there is no
agent prose at all**, and what the reader gets is the sections plus a sentence
saying why. Item 8 is NOT met on those runs by anything in my files, and the
fix is not another composer: it is that `agent_loop._partial_answer`'s whole
output is this module's `narrative` with one more section, and both exist.

---

# THE ACCEPTANCE GATE -- ALL SEVEN

* **Generality.** Two invented domains (`OSIERBED`, `PACKHORSE`) with
  deliberately different answer SHAPES -- one carries a figure and a file name,
  the other a bare ranking and no digit at all, which is what makes the
  `admits` case meaningful; the predecessor's `LIGHTVESSEL` / `SAWPIT` pair
  still exercises the ordering; and every figure in this ledger is taken over
  the **292 runs of 275 projects** in the live store, which is every domain
  this product has ever been pointed at.
* **Determinism.** No model, by the module's premise and still proved by
  `test_the_report_is_produced_with_no_provider_configured_at_all`. Slot one is
  a read of two recorded fields and a `len()`. Nothing is in a prompt.
* **Persistence.** Nothing new to persist: `answer`, `status` and `blockedBy`
  are already on `output:<run>`. The report's own carrier is the API path's
  `runs.state` and is now asserted hop by hop
  (`test_the_report_survives_the_carrier_the_reader_fetches`) -- **with a
  measured hole that is not mine**, below.
* **Reachability.** `frontend/lib/run.ts` (committed `3e510c9`) declares
  `PartialReport` key for key and maps `narrative`; the un-xfailed
  `test_the_composed_report_reaches_a_reader` is now the ratchet that keeps it.
  The structured separation needs three keys in that file: HANDOVER above,
  proven by execution.
* **Verification.** **33 cases in the new file (32 green + 1 strict xfail)**,
  both domains throughout; 84+ green across the three-file radius; **12
  mutants**, every one killed, every file restored byte-identically; ~1,223
  tests in the regression radius at three commits.
* **User value.** Slot one carries the agent's own answer on **96** reports
  that had none; **38** say whose words the answer field holds instead of
  nesting a second report; **219** stop being called partial; and the first
  line a reader sees stops being a kind string.
* **Benchmark neutrality.** No benchmark id, no dataset name, no
  expected-answer constant, no column-name logic. Gate 1 green (7 passed).

---

# THE CARRIER, AND A MEASURED HOLE THAT IS NOT IN MY FILES

`frontend/lib/run.ts` fetches `GET /api/workflows/{id}/state`, which serves
`client_state(runs.state)` -- a DENY-list of one key -- and the agent route
writes that blob as `{**result.to_dict(), ...}` (`workflows.py:1092`), and
`to_dict()` carries `partial` (`agent_loop.py:5058`). Asserted hop by hop by
execution, both domains.

**AND 0 OF THE 144 STATE BLOBS IN THE LIVE STORE CARRY `partial` AT ALL**,
including one written today (`loop-4530e01e8c`, 2026-10-04 08:33). Their 23
keys are `LoopResult.state` -- `abstention_bounced`, `budget_notes`,
`tests_run`, … -- the engine's own facts, not `to_dict()`. Every agent run in
this corpus is SCRIPT-DRIVEN, and that path persists `result.state` rather than
the serialised result, so the corpus cannot demonstrate the chain either way.
FIELD_09 measured the same zero from the other end and read it as "not
persisted, so a reader is building a recomputation". Both are right about
different carriers: the run GRAPH does not hold the report, `runs.state` does
on the API path, and no run in the store took that path.

Nothing to fix in my files. Recorded so the next seat does not read "0 of 144"
as the report being lost, and so whoever drives the acceptance run drives it
through the API rather than a script.

---

# AND THE NEXT-ACTION SLOT'S OWN WORDING, measured by the seat auditing me

FIELD_09 ran `partial_report.build` over the same corpus from the other end and
scored the slot I had just defended:

    {"text": "A planned step selected run_python and nothing in this run called
              it. Re-run and take that step."}   <- on an answer that says the
                                                    column is absent

Their verdict: "the harness's plan bookkeeping, not an analyst's next step...
item 10 one level out". **They are right and it is my file**, so it is fixed
here: the imperative is gone, and the sentence now ends by saying what the slot
cannot know -- that the record says the step is missing, not that taking it
would change the answer, which is the 42.9% measurement applied to the wording
rather than only to the decision.

**The capability name stays**, parenthesised and attributed to the plan that
named it. It is the recorded fact, and a next action nobody can act on is the
same failure from the other side. **Stated ceiling:** it is still an internal
word, and the registry's one-line summary per capability would read better for
someone forwarding this. Not built -- that is a second producer deciding how to
describe a tool, and this module quotes rather than describes.

| mutant | effect |
|---|---|
| M12 the old plan-bookkeeping imperative restored | **2 red**, both domains |

`partial_report.py` restored byte-identically after it, sha256 `c2cbb572e9c5`.

And the probe for it was wrong first, in the way this brief names: it ended in
`pytest.skip` when the slot was empty, and the slot was empty in BOTH domains,
so the case's name described a check it never ran. The abandonment is now
RECORDED by the fixture through `result.divergence`, which is the only carrier
`run_graph._obligations` reads, and `next_action is not None` is asserted before
the wording is.

---

# THE REGRESSION RADIUS, AT MY COMMITS, AND EVERY RED ATTRIBUTED

Same 61 files / ~1,223 tests, each run in a DETACHED WORKTREE at the commit
named, `__pycache__` cleared first, whole summary to a file.

| worktree | result |
|---|---|
| `8ce60b7` baseline (before my code) | 3 failed, 1,193 passed, 3 skipped, 4 xfailed |
| `74b274b` the answer slot | **4 failed**, 1,219 passed |
| `acabdd1` + the wording fixes | **8 failed**, 1,219 passed |

**`74b274b`'s one extra red is not mine.** `test_result_preview.py::
test_a_refused_grounding_step_is_not_quoted_as_a_measurement` fails identically
in a worktree at **`abe179e`**, the commit before mine, which another seat
landed on the loop's write-up path while this ran. Attributed by execution, in
its own worktree, not by reading.

**`acabdd1`'s four extra reds are all in one file that names none of my
modules, and three of the four are the measurement, not the code.**
`test_a_result_the_run_produced_is_not_the_models_to_withhold.py` contains zero
occurrences of `partial_report`, `narrative` or any heading this build touches
(`grep`). Run THREE ways at the same code:

| how | result |
|---|---|
| inside the 61-file radius, three pytest processes competing | **4 of 13 failed** |
| that file ALONE in the same worktree | **1 of 13** -- `test_the_attachment_does_not_promote_the_run[retail]`, on `result.answer == 'Not Applicable'` |
| that file alone in the MAIN tree | **1 of 13** -- a DIFFERENT one, `assert [] == ['repeat_devices.md']` |

So three were contention and the one that survives is environmental: the file
drives a real `AgentLoop` whose scripted model writes a file through the
sandboxed `run_python`, a worktree has no `backend/.env` so `get_llm()` is a
silent MOCK, and in the main tree the failure is instead the
`agentAction.filesWritten` / unregistered-artifact hole the milestone's own
"criterion 10 failed on different facts" section records -- which `aa7c170`
("The file transform_data wrote is reported as produced") landed on after this
was measured.

**A worktree ATTRIBUTES a red; it cannot COUNT one**, and neither can a radius
run sharing a machine with two others. This project's own rule, load-bearing
twice in one round.

---

# WHAT THIS BUILD IS NOT, in the auditor's words rather than mine

FIELD_09 drove three live runs against the new milestone's own acceptance test
and closed with the sentence this ledger should end on:

> Run `run-01369313`'s answer carries all four slots, in order, 1,061
> characters, not a harness document -- it passes V1's criterion 6 outright. It
> is still not a deliverable anyone could forward: the table is a colon, the
> subject is fabricated, and an internal tool name is in the next steps. The
> user's named next fix is real and it is not sufficient; **a better composer
> would have written a more persuasive wrong answer.**

I agree, and nothing here claims otherwise. This build fixes the FRAME -- slot
one exists, the author is named, the harness-written document is no longer
nested inside itself, a correct refusal no longer reads as a breakage, and the
next action stops issuing instructions. **It does not touch which file was
read, whether the subject is real, or whether a claim carries a ref**, and
FIELD_09 measured those as the binding constraints (`data/cullets.csv` named
truthfully as the file used, and it was the decoy; **2 of 8 claims across three
live runs carry a supporting ref**).

So the honest claim for item 9 is: the four slots are now SEPARABLE and
ORDERED, from the record, on every door, with the author of each named. Whether
what fills them is right is items 2, 3, 4 and 14, and they belong to other
seats.

---

# SUMMARY

    design reading taken       the report IS the deliverable
    the number that decided it one field, two authors, 42x apart
                               (102 vs 4,257 median chars, 38 of 134)
    files changed             1 engine + 2 test files, 3 commits
    foreign lines needed      0
    cases                     33 (32 green + 1 strict xfail), both domains
    mutants                   12, all killed, all restored byte-identically
    refuted                   HANDOVER 1's spelling (a keyword and a call site)
                              my own Q3 (0/292 on all three machine-record scans)
    refused                   a new composer; a second renderer; a third
                              next-action producer; sanitising the agent's words;
                              touching run_ledger (model-facing, checked)
    handed over               3 edits in frontend/lib/run.ts, verbatim, proven
