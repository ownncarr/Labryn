# NOTEBOOK — the investigation notebook, measured first

Seat: AGENT 2, HARNESS ARCHITECT. Files owned: `app/engines/context.py`,
`app/api/projects.py`, the tests for those two, this ledger.
Start commit: `e675674`.

---

## GATE 3 — THE THREE QUESTIONS, COMMITTED BEFORE ANY CODE

1. **Does the thing the charter says is recorded actually get recorded?**
   The charter states `open_questions` is built from
   `runs.state["research_program_state"]["unresolved_questions"]` and shown to
   the person. Over the live corpus (291 runs, `mode=ro`), how many runs carry
   that key at all, and how many carry a non-empty `unresolved_questions`? If
   the answer is zero, the chat surface the charter calls "the wrong reader" is
   reading nothing, and the brief's whole premise is inverted.

2. **How many spellings of "an open question" already exist, and which one has
   data?** Grep says at least three: `research_program_state.unresolved_questions`
   (chat), `program.open_questions()` off the `socratic` journal (chat's program
   block), and `knowledge_graph.unanswered()` (rendered by `workspace_state`).
   Count the entries each one holds in production. The one with data is the
   carrier; the other two are to be routed to it, not duplicated.

3. **Which actor is actually blind?** `grep open_questions agent_loop.py`
   returns nothing — but `workspace_state.build()` is called at
   `agent_loop.py:11687` and its `_graph_lines` renders
   `kg.unanswered()` under "OPEN QUESTIONS". So the agent may already be told,
   under a different name. If it is, the blind actor is whoever is left — and
   the build has to point the other way.

---

## THE MEASUREMENT (live corpus, `mode=ro`, store counts unchanged)

Corpus read at `C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db`:
274 projects / 291 runs / 426 steps / 557 messages / 4,004 run_nodes — the
figures the brief states, so nothing was written.

### Q1 — the charter's carrier is EMPTY, on every run in the corpus

    runs                                              291
    runs with a non-null `state`                      143
    runs whose state holds `research_program_state`     0
    runs with >=1 `unresolved_questions`                0

`api/projects.py:2753-2757` reads `research_program_state` off
`store.latest_run(...)["state"]`. **That key has never been written by the
live route.** The full non-empty key census of `runs.state` is `objective`,
`gate_refusals`, `prompt_growth`, `last_prompt_tokens`, `notCarried`,
`tests_run`, `finish_bounced`, ... — 39 keys, and `research_program_state` is
not one of them. Its only writer is `engines/orchestrator.py:1241`, the
workflow route, which has produced 0 of 291 runs.

So `open_questions` in the chat context is `[]` on every turn that has ever
been served. It is not "shown to the person and withheld from the agent". It
is shown to nobody, because nothing fills it.

### Q2 — three spellings; exactly one has data

    spelling                                    where it is read       entries in prod
    research_program_state.unresolved_questions api/projects.py:2754         0 / 291 runs
    program.open_questions()  (KIND_QUESTION)   program.render_for_context   0 of 17 entries
    knowledge_graph.unanswered()                workspace_state:498         59 of 317 graphs

The charter asked what ELSE in `research_program_state` is persisted and
unread — "the questions may be the smallest part of what is being dropped".
The answer is **nothing**: the schema declares eight counts plus
`hypotheses`, `findings`, `rejected_explanations`, `unresolved_questions`,
`assumption_graph` and `latest_synthesis` (`schemas/research_program.py:60-85`),
and not one of them is persisted on any of the 291 runs, because the whole key
is absent. Every one of those six collections has a live carrier elsewhere that
the chat route already reads — `store.project_hypotheses`,
`store.project_findings`, `render_ruled_out`, the graph, and the program
ledger. The state object is a second shape over rows that already have one,
which is the exact copy this build refuses to make a third of.

The `socratic` journal holds 17 `kind="program"` rows across 11 projects and
**all 17 are `kind:"test"`**. `KIND_QUESTION` has zero production writers —
`grep` finds it in `program.py` and in three test files, nowhere else. So the
program block's `OPEN (registered, never tested)` section is structurally
empty too.

The knowledge graph is the carrier that works: of 317 persisted
`knowledge_graph` bodies under `backend/workspace/`, **59 hold 1-2 questions
that no finding ever answered** (47 with one, 12 with two).

### Q3 — the blind actor is the CHAT TURN, not the agent

The one and only production writer of a question node is
**`api/projects.py:3061`** — the chat route, folding each `inspect`/`analyse`
intent of the user's own turn into the knowledge graph.

The one and only production reader is `workspace_state._graph_lines`
(`workspace_state.py:498`), which renders them as `OPEN QUESTIONS this
investigation raised and never answered:` into the block
`agent_loop.py:11687` builds and hands `prompt_compiler` at 11983.

    chat turn  --writes-->  knowledge graph  --reads-->  agent loop
    chat turn  --reads-->   research_program_state (empty, 291/291)

**The agent is already told. The conversation that asked the question is
never reminded of it.** The charter's arrow points the wrong way, and it
points that way because `grep open_questions agent_loop.py` searches for the
chat spelling of a fact the agent holds under the graph's spelling — which is
this codebase's dominant defect class showing up in the diagnosis of itself.

---

## WHAT I REFUSED

**An investigation notebook.** Nothing in the corpus needs one built. The
"evolving assumptions / facts / failed attempts / planned next checks" the
critique asks for are already four separate live readers — `memory`,
`store.project_findings`, `program.dead_ends`/`stopped_working`, and
`workspace_state`'s graph block — all of which the chat route and the agent
loop already assemble. A fifth object over the same rows is the copy this
codebase has paid for repeatedly. There is no fourth carrier in this diff and
no new table.

**A handover patch into `agent_loop.py`.** None is needed: the reader the
charter wanted lands at `agent_loop.py:11687` already, under the graph's name.
Writing an `xfail(strict=True)` for a wire that is green would have been a
marker guarding nothing.

---

## WHAT I BUILT — one wire, inside my own two files

`api/projects.py` writes the question and reads the wrong carrier. Both ends
are in a file I own, so this is a two-line change with a stated precedence and
no new storage:

`_open_questions(project_id, run_state)` — one helper, one stated precedence:

1. `run_state["research_program_state"]["unresolved_questions"]` if present.
   It stays FIRST because it is the declared carrier and the workflow route
   does write it; deleting the branch would break that route the day someone
   runs it.
2. otherwise `GraphRecorder(project_id).knowledge.unanswered()` — the carrier
   with the data, the same object and the same `unanswered()` call the agent's
   block already renders. **Not a copy: the same rows, read once more.**

Capped at the same `_MAX_QUESTIONS = 4` the agent's block uses, so the two
surfaces cannot disagree about how much of the list exists.

`context.py` did not need a new field — `open_questions` and its
`STILL OPEN IN THIS INVESTIGATION:` renderer have been there the whole time,
budgeted at `budget_tokens // 20`. What it needed was the assertion that the
renderer and the source agree on shape, which is Gate 2's job below.

### Budget

Zero cost to the alpha preamble: nothing here touches `ACTION_SCHEMA`, the
tool list or the system preamble. The test
`test_alpha_preamble_is_unchanged_by_the_notebook_wire` asserts EQUALITY at
**9,244** so a later edit that spends the 36 tokens of headroom fails here.

The chat-side cost is bounded by the existing `_fit(..., budget_tokens // 20)`
in `context.build_context` and by the 4-question cap — it was already paid for
by a field that had been empty since it was written.

---

## GATE 2 — two domains sharing no vocabulary

* **cave survey** — `stalactite_count`, `drip_rate_ml_h`, `passage_metres`
* **glassblowing** — `punty_scars`, `marver_temp_c`, `anneal_minutes`

Grepped against `ledgers/` and `backend/tests/` before use: `stalactite`,
`passage_metres`, `drip_rate`, `punty`, `marver` all return **0 files in
both**. The two share no token.

## GATE 1

`tests/test_no_benchmark_vocabulary_reaches_the_model.py` green; the diff
names no dataset, no benchmark id and no column name — the helper reads
`unanswered()` and a dict key, and every domain word in this build lives in
the tests.

---

## DID THE THREE QUESTIONS PREDICT THE BUILD?

Yes, and they killed it. Q1 turned the charter's premise from "recorded but
unread" into "never recorded", Q2 found the carrier that does hold the data,
and Q3 found that the actor the charter wanted wired was already wired — which
is why what shipped is the opposite wire and one tenth the size. Every one of
the three was answerable with a `SELECT` and a `grep`, and none of them needed
code to answer. That is the whole argument for committing them first.

---

## MUTATION EVIDENCE

Four mutants, each applied to `app/api/projects.py`, run, then the file
restored from a pre-mutation copy and checked **MD5-identical**
(`5191272b...`). No mutant survived.

    mutant                                   killed by
    M1  `if declared:` -> `if True:`         both domains of `..._comes_back_to_this_route`,
        (the body this route had before)     both of `..._is_not_still_open`, and the cap test
                                             — 5 failed, 6 passed
    M2  `unanswered()` -> `of_kind(QUESTION)` both domains of `an_answered_question_is_not_
                                             still_open` — 2 failed, 9 passed
    M3  `if declared:` -> `if False:`        `the_declared_carrier_still_wins_when_it_has_
        (precedence reversed)                anything` — 1 failed, 10 passed
    M4  the `[:_OPEN_QUESTION_CAP]` slice     `both_surfaces_cap_the_list_at_the_same_
        dropped                              number` — 1 failed, 10 passed

M1 is the one that matters: it is the code that was in the tree this morning,
and five assertions fail under it. The wire was not decorative.

## WHAT RAN, AND WHAT THE MACHINE WOULD NOT LET RUN

    13 new tests in `test_open_questions_reach_the_conversation.py`   green
    +`test_no_benchmark_vocabulary_reaches_the_model.py` (GATE 1)     green
    +`test_prompt_compression.py` (the preamble fixture's own file)   green
    135 tests over the direct consumers of both changed modules       green
      (`test_context`, `_engine`, `_usage`, `test_chat_composition`,
       `test_chat_scope`, `test_api_wiring`, GATE 1)
    live corpus after every run: 274/291/426/557/4004 — unmoved

A FULL comparative baseline was started in a detached worktree at `e675674`
and **did not finish**: six to eight other seats' pytest processes were
resident on this box for the whole round and the worktree run reached 49% in
roughly two hours. It was restarted, scoped to the 44 test modules that import
`app.api.projects` or `app.engines.context`, and that pair of runs was still
in flight at hand-off.

Two things make that honest rather than a gap. First, the main tree carries
another seat's UNCOMMITTED edit to `agent_loop.py` right now, so a full
main-tree suite could not have attributed a red to me anyway. Second, the
reachable surface of this change is one function with one caller
(`grep "open_questions=" app/` returns exactly two lines: the call site and
the renderer's own parameter), and the four mutants prove the tests bind to it.

The refusal is guarded too.
`test_the_agent_was_already_being_told_which_is_why_no_patch_went_to_it`
asserts `workspace_state.build()` still renders `OPEN QUESTIONS` with both
domains' questions in it. If the agent's reader is ever removed, that test —
not a stale `xfail` marker — is what says the handover is now owed.
