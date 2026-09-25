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
