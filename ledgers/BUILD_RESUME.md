# BUILD_RESUME — AGENT 2, HARNESS ARCHITECT (2026-09-25). Round 4.

Finding: `FIELD_04` claim 3 — *clarification does not continue*. 6/6 blocked
turns restate the task correctly and resume the work on none of them.

Files owned: `app/engines/clarify.py`, `app/engines/understanding.py`,
`backend/README.md`, `app/engines/README.md`, my own tests, this ledger.

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

Written and committed at `28664cb`, before a line of `app/` was edited.

### 1. Delete both benchmarks from the world. Would a real user have filed this?

Yes, and the user did — this is their #2 priority, filed from using the
product, not from a benchmark. The workflow: an analyst types an ambiguous ask
("compare them", "is it significant?"), Labrynn offers four buttons, the analyst
clicks one, and the product does not carry on with what they originally asked
for. No benchmark noun appears anywhere in that sentence. The affordance is a
two-step flow whose second step exists in the UI and in the engine and is joined
by nothing.

### 2. What does this still REFUSE?

Everything it refuses today, plus a new refusal that is the point of the build:

* **An answer to a question that was never asked resumes nothing.** There is no
  pending record, so there is nothing to rejoin to, so the turn behaves exactly
  as it does today.
* **An answer to a question asked more than one turn ago resumes nothing.** The
  pending record names the agent message that asked it; if that message is not
  the last thing in the transcript, the user has moved on and the record is
  stale.
* **A record already consumed resumes nothing.** Answering twice is one
  resumption, not two.
* **Text that is not one of the offered labels resumes nothing** — unless the
  client explicitly says which question it is answering. A free-text "Other"
  answer is indistinguishable from a new task by any honest server-side rule,
  so it does not resume until the transport carries the id. That is a REFUSAL,
  stated, not a gap: see the verbatim TypeScript below.

If none of those hold, nothing blocks and the filed tuple is unchanged.

### 3. Would this exist if the model were better?

No. A better model cannot recover a question the server never recorded. The
record is the capability; `FIELD_04` already measured that the model
reconstructs the *task* correctly 6/6 from the transcript, so more model is
demonstrably not what is missing. This is harness.

---

## MEASURED BEFORE BUILDING — the frequency the gate demands

Live store, snapshotted and read `mode=ro` (three other agents are writing):
`C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db`, copied to a tmpdir.

    runs      289
    projects  226
    steps     410
    messages  444   across 110 projects
    socratic   17   kind='program' only

    agent -> user adjacencies (an agent reply with a next turn)   112
    recorded conversations containing a clarify question            0
    rows anywhere in the store recording that a question was asked  0

**That zero is the finding, not a small sample.** `FIELD_04` measured 6 of 20
ambiguous asks producing a real four-option question against this same store, in
the traffic that produced these 444 rows — so questions are not rare, they are
*unrecorded*. `messages` has columns
`id, project_id, role, content, step_id, offered, created_at`; none of them holds
a question. `clarify` leaves the process in the HTTP response and nowhere else,
and the client holds it in `pendingClarify`, which is React state.

**So the answer to "what binds an answer to its question" is: nothing, and
nothing can, because the question does not survive the turn that asked it.**
The binding has no owner. Giving it one is the build.

`socratic` is the counter-example that makes the fix cheap: it is a per-project
append-only JSON journal keyed by `kind`, its own schema comment blesses reuse
for a ledger that is not socratic (`engines/memory.py`), and it is live — 17
rows under `kind='program'`. A pending question is one JSON blob per project.
No schema change, no second store, no `store.py` edit.

## GATE 2 — the two domains, and what was rejected

Grepped `ledgers/` for every candidate before choosing. Rejected as spent
(non-zero hits): `peat` 53, `kiln` 27, `foundry` 20, `reed` 18, `sump` 14,
`philately` 6, `bellfound` 5, `farrier` 5, `creamery` 5, `thatch` 4, `basketry`
4, `windmill` 4, `affinage` 3, `orrery` 3, `hydroponic` 3, `marquetry` 3,
`rennet` 2, `bookbind` 2, `loom` 2, `dyehouse` 2, `escapement` 1, `saddle` 1 —
plus `millwright` and `lacquerware`, which `FIELD_04` spent this round.

Chosen, 0 hits each and sharing no vocabulary:

* **KARST** — a cave survey: `doline`, `conduit`, `speleo`.
* **SADDLERY** — a saddler's bench: `stirrup`, `girth`.

## THE PLAN, SO IT CAN BE HELD AGAINST ME

Promote, do not add. `clarify.format_answer` exists, is correct, and has zero
production callers; this is the seventh "promote before you add" in this loop
and I am not writing a second one.

1. `clarify.py` gains a pending-record contract: what to journal when a question
   is asked, and one pure function that either returns the text the next turn
   reads or returns `None`. `format_answer` is what builds the sentence.
2. `understanding.py` is expected to need NO change — the question half already
   works there, which is exactly what the two READMEs deny. If I find a change
   it needs, it is written here with the measurement that forced it.
3. The route call sites and any client change are written out VERBATIM in this
   ledger. `api/projects.py` and `frontend/*` are not mine this round.
4. Both false README statements corrected.

---

# THE BUILD

## THE INVARIANT

**A turn that answers a question the harness asked is a continuation of the task
that question blocked, and the harness must be able to prove which question it
answers before it resumes anything.**

The second clause is the whole design. The first alone licenses guessing.

## ENGINE BOUNDARY

`app/engines/clarify.py`. It already owned what a question IS, what makes one
honest, and what an answer READS as (`format_answer`). It did not own the one
thing that makes a two-step flow a flow: the record that says a question is
outstanding. That record is `clarify`'s, not the route's and not the client's,
because it is the clarify contract's own state — a route that invented its own
would be the second enumeration this module exists to prevent.

`understanding.py` needed **no change**, and that is the finding the two READMEs
were hiding: the question half already works there.

## WHAT BINDS AN ANSWER TO ITS QUESTION, AND WHO OWNS THAT BINDING

**Today: nothing owns it, and nothing can.** Measured above — zero rows anywhere
in the store record that a question was ever asked. The structured question
leaves the process in the HTTP response body; the client holds it in
`pendingClarify`, which is React state and dies on refresh; the answer goes back
as `chosen.join(', ')` with no question, no task and no id. There is no artefact
on either side of the wire that both turns can see.

**After this: a per-project pending record, journalled by the engine, and four
independent things that must all hold.**

    record exists and holds a question    -> else: never asked. The distractor.
    record names a task to go back to     -> else: nothing to resume.
    it was asked in the message the       -> else: stale. The user scrolled past
      transcript still ends with             it and moved on.
    the answer is BOUND to it             -> either the client named the
                                             question's id, or every
                                             comma-separated part of the text is
                                             one of the labels THIS question
                                             offered.

Any failure returns `None` and the turn behaves exactly as it does today. The
route's own `if _resumed:` is the only place behaviour differs, so **nothing
blocks and the filed tuple is unchanged** on every turn that is not a
resumption.

The binding is **not inferred from the words of the answer**. There is no list
of answer shapes — no `"yes"`, no `"the first one"`, no option letters. The
labels are generated per question at runtime, so the matcher knows no word in
advance; a question about anything at all binds its own answers and nothing
else's. `test_nothing_here_knows_a_word_in_advance` strips comments and
docstrings and greps the code for exactly the lexicon that would undo this, and
`test_a_label_borrowed_from_a_different_question_resumes_nothing` proves the set
is per-question rather than global.

## GENERAL FIX

1. **`clarify.STORE_KIND` / `clarify.pending()`** — the pending record: the
   question, the task it blocked, and the id of the agent message that asked.
   Journalled with `store.save_socratic(project_id, STORE_KIND, ...)`. **No
   schema change and no `store.py` edit**: `socratic` is already a per-project
   append-only JSON journal keyed by `kind`, its own schema comment already
   blesses a non-socratic ledger living in it (`engines/memory`), and it is
   live — 17 rows under `kind='program'`. Consuming a record is writing `{}`,
   so the journal still holds what was asked and when.
2. **`clarify.resume()`** — one pure function, no I/O, returning the text the
   next turn reads or `None`. It calls `format_answer`, which has existed and
   been correct since the module was written and had **zero production
   callers**. This is the seventh promote-before-you-add in this loop and no
   second renderer was written.
3. **Both false README statements corrected** — `backend/README.md` and
   `app/engines/README.md`. Each now separates the wired question half from the
   unwired answer half instead of denying both.

Measured cost of a resumed turn, both Gate-2 domains, `estimate_tokens`:

    karst      bare answer  6 tokens -> resumed 29   +23
    saddlery   bare answer  8 tokens -> resumed 31   +23

    pending record on disk: 442 / 427 bytes of JSON, one row per question.

+23 tokens, and they are the task and the question — **both already inside the
budgeted transcript `build_context` hands `understand()` anyway**, so this is a
restatement in the turn's own words, not new context. It lands in `volatile`,
never in the stable preamble.

## PREAMBLE

Untouched, and asserted as EQUALITY through the real fixture rather than
re-derived: `test_the_preamble_is_untouched` imports `alpha_reachable` and
`ALPHA_RUN_CEILING` from `tests/test_prompt_compression.py` and asserts
`agent_loop.preamble_tokens(alpha_reachable) == 9244` and
`ALPHA_RUN_CEILING == 9280`. Headroom unchanged at 36. Nothing in this build
writes to `SYSTEM`, to `ACTION_SCHEMA` or to any stable block.

## THE CONTINUITY BUDGET

Flat, by construction rather than by assertion: this build touches no file on
that path. `continuity_context` lives in `objective.py` and its only caller is
`agent_loop.py:5600`; `_prior_asks` exists only in `agent_loop.py`. Neither is
edited here, and `preamble_tokens` is asserted equal above.

## DOES THE CONTINUITY PATH ALREADY SOLVE PART OF IT? — MEASURED, AND THE
## ANSWER IS "THE SAME BUG, SOLVED ON THE OTHER ROUTE"

Executed, not read: `grep -n 'continuity_context\|_prior_asks'
app/api/projects.py app/engines/understanding.py` returns **0 lines**. The
continuity work is on the RUN path — `agent_loop` feeds `objective.parse`. The
chat route is where clarify questions are asked (there is still no `ask_user`
tool in `ACTION_SCHEMA`, so a run cannot ask one), and it reaches none of it.
So the continuity path solves **none** of this, on the route where it happens.

But `continuity_context`'s own docstring is this finding, written for a
different extractor:

> *"a follow-up keeps exactly what it restates and loses exactly what it refers
> BACK to — which is the definition of a follow-up, so the loss is structural
> and not a model weakness."*

A clarify answer is that shape taken to its limit: it restates **nothing**. And
the resolution is the same one, measured there at 6 of 6 against 1 of 6 for
merging typed contracts — hand the earlier ask and the current turn to ONE
extraction as text. `clarify.resume` is that rule applied to the one turn whose
referred-back-to thing is a question the harness itself asked. Two routes, one
invariant; this build gives the second route an owner for it rather than a
second mechanism.

**What the chat route DOES already do, and why it is not enough.**
`build_context(transcript, ...)` carries the whole budgeted conversation into
`understand()`, so the blocked ask IS in the model's context — which is exactly
why FIELD_04 measured the restatement correct 6 of 6. What is absent is
anything DETERMINISTIC: whether the task comes back depends on what survived a
token budget and on the model choosing to look. That is a prompt, and
"telling the model to remember the question" is the failure mode measured
seven-plus times in this repo.

---

# WHAT I OWE YOU VERBATIM — the route and the client are not mine this round

**Nothing in this build runs in production until these land.** I am saying that
in the loudest available words, because shipping a promoted helper that still
has no caller is the exact defect I was sent to fix. `clarify.resume` today has
one caller — the synthetic regression — and `api/projects.py` belongs to another
Architect this round.

## A. `app/api/projects.py` — THREE INSERTIONS, no line moved, no line deleted

### A1 — the DTO gains one optional field

Anchor: `class ChatDto(BaseModel):` (currently line 1403). After `mode`, before
the class ends:

```python
    #: The clarify question this turn is ANSWERING, when the client knows —
    #: it does, it is holding `pendingClarify`. `None` — the field absent
    #: entirely — is today's behaviour byte for byte, and a client that never
    #: sends it still resumes on any answer that matches one of the offered
    #: labels. What the id buys is the FREE-TEXT answer: "Other" is by
    #: definition not one of the labels, so without an id it is
    #: indistinguishable from a brand new ask and `clarify.resume` refuses it.
    answersClarify: Optional[str] = None
```

### A2 — recover the pending question, immediately before `understand()`

Anchor: `    u = await asyncio.to_thread(` (currently line 2746). Insert
**above** it, and change the first positional argument from `message` to
`_resumed or message`:

```python
    # A CLARIFY ANSWER IS NOT A NEW TURN. If the previous agent message asked a
    # question with options and this turn answers it, what the harness READS is
    # the task that question blocked, rejoined to the choice that unblocked it.
    # The user's own words are what was persisted above and what the transcript
    # shows; this substitution reaches `understand()` and nothing else.
    #
    # Placed AFTER the direct-chart early return on purpose: a turn that never
    # reaches `understand()` must not consume the pending record.
    #
    # `transcript` was read before this turn's user row was appended, so
    # `transcript[-1]` is still the agent message that asked. That identity is
    # what makes staleness impossible: a question the user scrolled past cannot
    # capture an unrelated turn later.
    from app.engines import clarify as _clarify

    _resumed = _clarify.resume(
        store.latest_socratic(project_id, _clarify.STORE_KIND),
        message,
        last_message_id=(transcript[-1]["id"] if transcript else None),
        answers_question_id=req.answersClarify,
    )
    if _resumed:
        # Consumed here, not at the end: answering twice is one resumption, not
        # two. `socratic` is append-only, so `{}` closes the record without
        # erasing what was asked or when.
        store.save_socratic(project_id, _clarify.STORE_KIND, {})
        await _progress(project_id, "picking up where that question left off")
    u = await asyncio.to_thread(
        understand,
        _resumed or message,
        has_dataset=bool(profile),
        dataset_summary=dataset_summary,
        context_blocks=context_blocks,
    )
```

### A3 — journal the question that was just asked

Anchor: inside `if reply:` (currently ~line 3140), immediately after
`            agent_message["gate"] = gate`:

```python
        # THE QUESTION IS RECORDED, so the next turn can rejoin an answer to it.
        # Measured before this existed: 0 rows anywhere in the store recorded
        # that a question had ever been asked, which is why an answer had
        # nothing to BE an answer to. `task` is the turn this question blocked
        # — the thing the transport never carried — and `_resumed or message`
        # keeps it intact when one question leads to another.
        #
        # Guarded and quiet, the same trade `_record_workspace_state` makes: a
        # record of the turn must never be able to fail the turn.
        if u.clarify_question and not small_talk:
            try:
                store.save_socratic(
                    project_id, _clarify.STORE_KIND,
                    _clarify.pending(
                        _clarify.Question.from_dict(u.clarify_question),
                        task=_resumed or message,
                        asked_in_message=agent_message["id"],
                    ),
                )
            except Exception:
                logger.warning("could not journal the clarify question", exc_info=True)
```

**Note on `_clarify` scope:** A3 runs only on paths that passed through A2, so
the name is bound. If you would rather not rely on that, add
`from app.engines import clarify as _clarify` to the import block at the top of
`chat()` (currently line 2486, beside `boundaries, context_engine, ethics, ...`)
and drop the inline import in A2.

**Nothing else in the route changes.** `message` stays the message everywhere
else on purpose — `_direct_chart_step`, `check_export_request`, `measure_style`
and the persisted user row all keep seeing what the user actually typed. The
blast radius of a resumption is exactly one argument to `understand()`.

## B. `frontend/*` — TWO EDITS, and they are OPTIONAL

**The build works with today's client unchanged.** `answerClarify` sends
`chosen.join(', ')`, every part of which is an offered label, so it binds. These
two edits exist only to lift the stated refusal on free-text "Other" answers.

### B1 — `frontend/lib/api.ts`, `sendChatAPI` (line 1521)

```ts
export async function sendChatAPI(
  projectId: string,
  message: string,
  resources: ResourceRef[] = [],
  mode?: ChatTurnMode,
  /** The clarify question this message answers, when it answers one.
   *
   *  The client is the only party that knows this for a FREE-TEXT answer: an
   *  "Other" reply is by construction not one of the offered labels, so the
   *  server cannot tell it from a new ask and refuses to resume on it. The id
   *  is what makes it tellable. A clicked option needs none of this — it
   *  already matches a label — so omitting the argument keeps today's bytes. */
  answersClarify?: string
): Promise<ChatResult> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    // The conditionals are load-bearing: an unset field must put the SAME BYTES
    // on the wire as before it existed, which is what the default-path test on
    // the server asserts.
    body: JSON.stringify({
      message,
      resources,
      ...(mode ? { mode } : {}),
      ...(answersClarify ? { answersClarify } : {}),
    }),
  });
  if (!res.ok) throw await failure(res, 'The harness could not answer that message');
  return cleanDeep(await res.json());
}
```

### B2 — `frontend/lib/store.tsx`

`sendTurn` (line 1287) takes the id and passes it through:

```tsx
  const sendTurn = async (
    projectId: string,
    text: string,
    refs: ResourceRef[] = [],
    /** Set only when this turn is the answer to a clarify question. */
    answersClarify?: string
  ): Promise<void> => {
```

and at line 1312:

```tsx
      const result = await sendChatAPI(projectId, text, refs, undefined, answersClarify);
```

`answerClarify` (line 1730) names the question it is answering. **Read
`pendingClarify.id` BEFORE `setPendingClarify(null)`** — the existing order
clears it first, and a `null` read there would silently send no id and look
exactly like the old behaviour:

```tsx
  const answerClarify = (chosen: string[]) => {
    if (!pendingClarify || !chosen.length) return;
    // Read BEFORE the clear. `setPendingClarify(null)` on the next line is what
    // takes the buttons away, and reading after it would send `undefined` —
    // which fails open to today's label matching and would look like a working
    // build right up until the first "Other" answer.
    const answering = pendingClarify.id;
    setPendingClarify(null);
    const id = activeIdRef.current;
    if (!id) return;
    void sendTurn(id, chosen.join(', '), [], answering);
  };
```

Every other `sendTurn` call site is unchanged — the parameter is optional and
trailing.

Also update the interface declaration at `frontend/lib/store.tsx:116-117` so the
two signatures do not drift:

```tsx
  answerClarify: (chosen: string[]) => void;
  sendTurn: (
    projectId: string, text: string, refs?: ResourceRef[], answersClarify?: string
  ) => Promise<void>;
```

---

# WHAT WAS MEASURED, ON THE LIVE ROUTE

Real model on every run, checked by a real call BEFORE `describe_active_model()`:
`PING: True PONG-8813`, then
`{'provider': 'openrouter', 'model': 'openai/gpt-oss-20b', 'is_mock': False,
'reason': 'ok'}`. No run below reports a mock.

Store, snapshotted `mode=ro` before and read again after:

    runs      289 -> 291      projects  226 -> 274   (46 of them mine, `bres-`)
    messages  444 -> 557      steps     415 -> 426   socratic 17 -> 17

`socratic` is unchanged at 17 because **none of the probes ran the wired route**
— the end-to-end proof below ran in a detached worktree with `WORKSPACE_ROOT`
repointed at a tmpdir, so its journal rows are in a throwaway database. Every
project the probes made on the live store is named `bres-`.

## 1. THE BINDING HOLDS ON REAL QUESTIONS — `binds_live.py`

The one measurement here that is NOT noise-limited. Whether turn 2 does better
work is a model outcome needing ~400 runs per task; whether the binding holds is
deterministic given the question, so every blocked turn is one clean
observation. 5 asks written in advance and all driven every rep, 2 fresh
domains, 2 reps.

    ambiguous asks driven                    20
    produced a real four-option question      9      (FIELD_04: 6 of 20)

    of those 9, `clarify.resume` bound:
      a single click, `chosen.join(', ')`     9 / 9
      every option joined (multi-select)      8 / 9
      THE DISTRACTOR — same words, no
        pending record                        0 / 9   (correct: binds nothing)
      a stale record — the question is no
        longer the last thing said            0 / 9   (correct: binds nothing)

**The one refusal is real and its cause is named.** That question's labels
contain commas:

    "Two predictive models (e.g., linear regression vs random forest) to predict …"
    "Two statistical tests (e.g., t-test vs ANOVA) to compare groups"

so `chosen.join(', ')` for a MULTI-select answer is genuinely ambiguous text and
the label matcher refuses it — correctly, because guessing where the boundaries
are is how you resume the wrong task. Re-run with the question id supplied, the
same answer binds and arrives whole:

    "…The user chose: Two columns from the dataset as predictors for drip_ml_h,
     Two predictive models (e.g., linear regression vs random forest) to …"

**So the optional client edit is not optional for multi-select questions whose
labels contain commas: 1 in 9 measured.** Single clicks are unaffected — the
whole-string-first ordering already covers them, which is the fix the first A/B
run turned up.

## 2. END TO END, WITH THE ROUTE DIFF ACTUALLY APPLIED

The three insertions in section A were applied by script to a **detached
worktree** at my own HEAD, `WORKSPACE_ROOT` repointed at a tmpdir so the live
store is untouched, and the two-turn flow driven through the real HTTP route.
Anchors: each of the three appears exactly once, and the script refuses
otherwise. `app/api/projects.py` in the shared tree was not touched.

    [karst] "compare them"          blocked
      JOURNALLED: True   task: "compare them"
      SENT: "Numeric columns"                       <- what lib/store.tsx sends
      T2 restatement: "compare numeric columns"
      T2 kind: analyse
      RECORD CONSUMED: True   journal len: 2        <- {} appended, not deleted
      T3, THE SAME WORDS WITH NOTHING OUTSTANDING:
        restatement: "List the numeric columns in the dataset."

    [karst] "is it significant?"    blocked
      JOURNALLED: True   task: "is it significant?"
      SENT: "drip_ml_h vs depth_m"
      T2 restatement: "They want to know if the relationship between drip_ml_h
                       and depth_m is statistically significant."
      RECORD CONSUMED: True   journal len: 2
      T3, same words, nothing outstanding:
        restatement: "They want to evaluate the relationship between drip_ml_h
                      and depth_m."

Read the first and third lines of each block together. **Turn 2 restates the
task the question blocked, fused with the choice. Turn 3 sends the identical
text with no pending record and is read as a brand new turn.** That is the
invariant and its distractor, on the live route, not in a unit test.

A second pass over both domains, six asks, same worktree:

    blocked turns                       4 / 6
    JOURNALLED: True                    4 / 4
    RECORD CONSUMED, journal len 2      4 / 4
    T2 restatement carries the original ask, fused with the choice   4 / 4
    T3 — identical text, nothing outstanding — read as a NEW turn    4 / 4

      "compare them"        + "Numeric columns across bench categories"
        -> "Compare numeric columns across bench categories."
      "is it significant?"  + "Correlation between drip_ml_h and conduit_m"
        -> "They want to know if the correlation between drip_ml_h and
            conduit_m is significant."

**AND THE ONE THAT PROVES §3, in the same run.** Saddlery, *"is it
significant?"*, answer bound, task resumed perfectly — and the reply was

    "No data present to compute correlation."

on a workspace holding a six-row CSV the chart path reads in 0.2 s. That is
FIELD_04 claim 4 arriving intact through a correctly resumed turn. **The
binding is not the work**, and nothing in this build pretends otherwise.

## 3. WHAT THIS DOES NOT DO, WITH THE NUMBER — `ab_resume.py`

The A/B that would say whether turn 2 does better WORK cannot clear this
system's noise floor, and I am not going to pretend otherwise.

    rows (domain x ask)                    10
    control arm blocked                     5
    treatment arm blocked                   3
    BOTH arms blocked — usable pairs        2

`ledgers/LOOP.md`: three tasks is the noise floor and ~400 runs per task are
needed to see a 10pp move. **Two pairs is not evidence of anything**, in either
direction. What the two pairs show, recorded and not judged:

    saddlery "is it significant?"
      control    sent "Correlation between stirrup_g and girth_mm"
                 -> analyse, plan filed, "Running Pearson correlation now."
      treatment  sent the resumed text
                 -> analyse, plan filed, "I haven't run it yet. Shall we run the
                    plan to compute the Pearson correlation and p-value?"

    saddlery "compare them"
      control    -> "No comparison has been run yet"
      treatment  -> the resume was REFUSED (comma-bearing label, pre-fix code in
                    the running process — this is what found the defect in §1)

**Both arms stop at "shall we run it?".** Rejoining the answer to its task does
NOT, on its own, make the work happen. I am claiming the binding, not the
outcome. The turn-2 refusals FIELD_04 recorded — *"I don't have the numeric
values"* on a workspace whose file the chart path reads in 0.2 s — are claim 4's
defect at the delivery boundary, and they live in the data path, which is
another Architect's this round. A resumed task handed to a path that will not
read the file is a resumed task that still says no.

## 4. WHAT I REFUSED TO BUILD, WITH THE NUMBER

FIELD_04 measured **1 of 6** resumed turns asking a SECOND clarify question
instead of working. Suppressing the options on a turn that is itself an answer
is three lines in `understanding.py` and I did not write them: 1 of 6 is below
this repo's own stated noise floor of three, and removing an affordance on that
evidence is how a gate stops refusing anything. If it is real it will show up
again once the route change lands and questions are finally recorded — at which
point the frequency is countable from the journal instead of from six turns.

`understanding.py` is therefore **unchanged**. Its half already worked; the two
READMEs were what was wrong with it.

---

# WHAT A RESUMED TASK CAN STILL GET WRONG

Named so nobody reads this as "clarification now works".

1. **It resumes the task; it does not do the work.** Measured in §3 — both arms
   of the one usable pair end at *"shall we run it?"*. The delivery boundary
   (FIELD_04 claim 4) is untouched by this, and a resumed task handed to a path
   that will not read the file still answers *"I don't have the numeric
   values"*.
2. **A free-text "Other" resumes nothing until the client sends the id**, and
   with comma-bearing labels a multi-select click does not either — 1 in 9
   measured. Both are stated refusals with a named lift, not gaps.
3. **The task journalled is the turn's raw text, not a contract.** If the user's
   original ask was itself vague in a second way, the resumption carries that
   vagueness forward faithfully. It answers ONE question, which is all one
   question can answer.
4. **`_direct_chart_step` still runs first.** A chart word anywhere in the last
   four user turns routes the turn to the chart builder before `understand()`
   is reached, so a clarify answer arriving on such a project is answered with a
   picture and the pending record is left outstanding (correctly — A2 sits
   after that early return, so nothing is consumed). That is FIELD_04 claim 4C
   and it is not mine.
5. **One question per project at a time.** `latest_socratic` is the newest
   record; two questions outstanding cannot both be pending. `MAX_PER_TURN = 1`
   already makes that the contract, but this is now a second place that assumes
   it.
6. **A user who answers honestly with an option's words while meaning something
   new** will be resumed. The staleness guard makes this require the question to
   be the immediately preceding message, which is as close to intent as a server
   can honestly get. It is the residual risk, it is small, and it is bounded by
   the fact that the resumed text contains the original ask verbatim — so the
   user can see what happened and say so.

# RISK

**Low, and the shape of the risk is "nothing happens", not "something wrong
happens".** Every one of the four conditions fails closed. A turn that cannot be
rejoined takes today's path with today's bytes: same message to `understand()`,
same filed tuple, same reply. The only behavioural difference is on a turn where
a question was asked by this project, in the previous message, and answered with
its own options.

Three specific risks, each with what bounds it:

* **A wrong resumption.** Bounded by the four conditions and pinned by five
  refusal tests in two domains. The distractor — an answer to a question never
  asked — is `None` on 9 of 9 live questions.
* **The journal growing.** Two rows per question asked, ~440 bytes each,
  append-only. `socratic` already holds the durable fact ledger this way.
* **The route change being applied wrongly.** This is the real one, and it is
  why the diff was applied by script to a detached worktree and driven live
  before being handed over. The anchors are unique; the script refuses if any
  appears other than exactly once.

Not a risk: the preamble (untouched, 9244, headroom 36), the continuity budget
(no file on that path edited), and the 195 s wall (the chat route does not hit
it — 0 of 60 turns in FIELD_04, and my 60-odd turns had a median around 15 s).

# ACCEPTANCE CRITERIA

Mechanical, so the veto does not depend on anyone's judgement.

1. `tests/test_clarify_resumes_the_task_it_asked_about.py` — 18 cases, no
   model, no I/O. Two domains sharing no vocabulary, five distinct refusals, and
   a source grep that fails if a lexicon of answer shapes is ever added.
2. `tests/test_a_clarify_question_survives_the_turn_that_asked_it.py` — the
   persistence half: write the record the way the route will, read it back
   through a real store on a later turn, rejoin, consume, and prove the journal
   keeps what was asked. Plus a collision test against the three kinds
   `socratic` already holds.
3. `agent_loop.preamble_tokens(alpha_reachable) == 9244` through the real
   fixture, headroom 36, ceiling IMPORTED and never typed —
   `test_the_preamble_ceiling_has_one_definition` caught a literal `9280` in my
   first draft and the line is gone.
4. Gate 1 `test_no_benchmark_vocabulary_reaches_the_model.py` green.
5. A resumed turn costs `+23` volatile tokens in both domains, bounded by a test
   at 60 so a later edit cannot quietly make it a paragraph.
6. **The route change is not done until §A lands and a live turn shows
   `JOURNALLED: True` followed by a turn-2 restatement that contains the
   original ask.** Until then this build is inert and both READMEs say so.

# THE OUTPUT FORMAT, ANSWERED

    Invariant:
      A turn that answers a question the harness asked is a continuation of the
      task that question blocked -- and the harness must be able to PROVE which
      question it answers before it resumes anything.

    Engine boundary:
      `app/engines/clarify.py`. It owned what a question is and what an answer
      reads as; it did not own the record that says a question is outstanding.
      `understanding.py` needed no change -- its half already worked, which is
      what the two false READMEs were hiding.

    General fix:
      PROMOTE, do not add. A per-project pending record journalled through
      `store.save_socratic` (no schema change, no `store.py` edit), and one pure
      function that returns the text the next turn reads or None. It calls
      `format_answer`, which has been correct and uncalled since the module was
      written. Both READMEs corrected.

    Why this helps real users:
      Every user who clicks a button Labrynn offered them is in this. The
      product asks a question, spends their turn, and arrives back where it
      started -- 6 of 6 measured. A question the product cannot act on the
      answer to is worse than not asking.

    Why this is not benchmark-specific:
      No benchmark noun appears in the sentence describing the bug; the user
      filed it from using the product. Nothing in the binding knows a word in
      advance -- the only vocabulary is the labels the question generated at
      runtime. Two domains sharing no vocabulary, and the live probe bound 9 of
      9 real questions the model wrote about datasets neither domain had seen.

    Synthetic regression:
      Two files, 18 + 6 cases, small fake data, no benchmark fixture. Two
      domains: a cave survey and a saddler's bench. The distractor is the
      centre of it -- an answer to a question that was never asked resumes
      nothing, and so do a stale record, a consumed one, a label borrowed from
      another question, and free text without an id.

    Risk:
      Low and fails closed. Every condition failing means today's behaviour,
      byte for byte. The real risk is the hand-off, which is why the route diff
      was applied by script to a detached worktree and driven live first.

    Acceptance criteria:
      The six above -- and criterion 6 is the one that matters: this build is
      INERT until `api/projects.py` calls it.

---

# MY OWN RED BASELINE, DERIVED — not relayed

Detached worktree at my starting commit **`28664cb`**, `WORKSPACE_ROOT` on a
tmpdir of its own, `pytest tests/ -q -p no:randomly -m "not slow" -o addopts=""`.
The shared tree was never `stash`ed, `checkout --`ed or `restore`d.

    22 failed, 7504 passed, 38 skipped, 415 deselected, 3 xfailed  (39m 44s)

**The 22, by name, at `28664cb`, before I touched anything:**

    test_a_benchmark_artifact_carries_the_whole_result.py
      test_the_runner_does_not_spell_a_result_for_itself[f03_run.py]
      test_the_runner_does_not_spell_a_result_for_itself[live_run.py]
    test_a_run_reports_its_own_health.py
      test_a_run_reports_the_count_its_ledger_actually_holds[3-6]
      test_a_count_that_could_not_be_taken_is_not_reported_as_zero
    test_a_run_that_observed_nothing_is_not_offered_the_tools_that_observe_nothing.py
      test_an_empty_ledger_may_not_quit_and_then_may_not_read
    test_behaviour_evals.py
      test_each_scenario_still_produces_the_outcome_it_registered
        [laziness_abandons_half_the_plan]
    test_health_says_what_is_degraded.py
      test_a_real_fallback_records_why_it_fell_back
      test_the_fallback_reason_names_the_interpreter
    test_integration_wiring.py
      test_an_adjusted_odds_ratio_claim_tested_bivariately_is_a_test_mismatch
      test_a_blocking_verdict_refuses_the_first_finish_and_marks_the_second
    test_operational_state_is_out_of_the_agents_reach.py
      test_an_uncreatable_per_user_directory_degrades_to_the_sibling_and_says_so
    test_promoted_tools_replay.py                                    (4 params)
      test_the_three_measuring_tools_promote_and_then_run            x2
      test_a_replayed_test_reads_the_new_data_and_not_the_old_answer x2
    test_retriever.py
      test_rerank_can_only_permute_never_invent
    test_retriever_wiring.py
      test_search_rerank_reaches_the_llm_layer
      test_reranker_cannot_inject_an_id_lexical_search_never_returned
      test_reranker_cannot_silently_drop_a_result
    test_the_flow_record_spans_a_run.py
      test_the_real_run_scopes_itself
    test_welcome_layout_tracks.py
      test_both_grids_declare_three_columns
      test_the_ask_spans_two_of_the_three_tracks

**Not one of them names `clarify`, `understanding`, either README, or anything
this build touches.** They are somebody else's, or the tree's; I am reporting
them because the instruction was to derive my own list, and because a red list
that arrives without provenance is the thing that has been wrong twice.

The same suite at my HEAD, in a second detached worktree, is reported below.

## THE SAME SUITE AT MY HEAD — `9b3e48e`, second detached worktree

    19 failed, 7587 passed, 38 skipped, 415 deselected, 3 xfailed  (42m 33s)

`diff` of the two red sets, sorted:

    ONLY IN THE BASELINE (green at my HEAD), 3:
      test_a_benchmark_artifact_carries_the_whole_result.py
        ::test_the_runner_does_not_spell_a_result_for_itself[live_run.py]
      test_a_run_reports_its_own_health.py
        ::test_a_run_reports_the_count_its_ledger_actually_holds[3-6]
      test_the_flow_record_spans_a_run.py::test_the_real_run_scopes_itself

    ONLY AT MY HEAD (new reds), 0.

**Zero new reds.** The after set is a strict subset of the baseline.

**I am NOT claiming the three flips.** The interval `28664cb..9b3e48e` holds
ten other commits from three other Architects, and two of the three flipped
tests were EDITED in it — `git diff --stat` over the interval shows
`tests/test_a_run_reports_its_own_health.py` (+13/-…) and
`tests/test_the_flow_record_spans_a_run.py` (+11/-…) changed by somebody else,
and `live_run.py` is BUILD_UPTAKE's file. My own commits touch
`app/engines/clarify.py`, the two READMEs, two new test files, this ledger and
`scripts/benchmarks/clarify_resume/`. Nothing else.

    +83 passing (7504 -> 7587), of which 24 are my two new test files.
