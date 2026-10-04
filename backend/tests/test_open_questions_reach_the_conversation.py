"""The questions a conversation raises come back to that conversation.

THE DEFECT, MEASURED BEFORE IT WAS FIXED. `api/projects.py` is the only
production writer of a question node: every `inspect`/`analyse` intent of a
chat turn goes into the knowledge graph via `GraphRecorder.observe_question`.
`workspace_state._graph_lines` reads `knowledge_graph.unanswered()` back out
and renders it into the block `agent_loop` compiles — so the AGENT has always
been told. The chat route read a different carrier entirely,
`runs.state["research_program_state"]["unresolved_questions"]`, which over the
live corpus is present on **0 of 291 runs**: its only writer is the workflow
route in `engines/orchestrator.py`, which produced none of them. Meanwhile 59
of 317 persisted graphs held a question nobody had answered.

So the field was `[]` on every turn ever served, and the surface that ASKED the
question was the one surface never reminded of it. `ledgers/BUILD_NOTEBOOK.md`
holds the counts and the queries.

There is no new carrier here. `_open_questions` reads the same graph object and
calls the same `unanswered()` the agent's block already calls.
"""
import pytest

from app import store
from app.api.projects import _OPEN_QUESTION_CAP, _open_questions
from app.engines import context
from app.engines.graph_recorder import GraphRecorder

#: THE REAL FIXTURE, imported rather than rebuilt: a local copy that omitted the
#: workspace block would pin a ceiling on a prompt no run ever pays for.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)

# ----------------------------------------------------------- the two domains
# Grepped against `ledgers/` and `backend/tests/` before use: `stalactite`,
# `passage_metres`, `drip_rate`, `punty` and `marver` each returned 0 files in
# both. The two share no token, so nothing here can pass by recognising a word.

CAVE_SURVEY = [
    "does drip_rate_ml_h rise with passage_metres from the entrance",
    "which chambers carry a stalactite_count above the system median",
]
GLASSBLOWING = [
    "do punty_scars track marver_temp_c across the batch",
    "is anneal_minutes shorter on the pieces that cracked",
]


@pytest.fixture
def project(temp_workspace):
    store._INITIALISED = False
    store.init_db()
    pid = "nb-open-questions"
    store.upsert_project(pid, name=pid, objective="measure it")
    return pid


def _raise(project_id, questions):
    """Record questions exactly the way the chat route does, and persist."""
    graphs = GraphRecorder(project_id)
    ids = [
        graphs.observe_question(q, basis="message:m1", raised_by="") for q in questions
    ]
    graphs.persist()
    return ids


# --------------------------------------------------------------- the wire
@pytest.mark.parametrize("questions", [CAVE_SURVEY, GLASSBLOWING])
def test_a_question_this_route_recorded_comes_back_to_this_route(project, questions):
    """Both domains. The writer at `projects.py` is now also the reader.

    Reverting `_open_questions` to the `research_program_state`-only body it had
    fails this on both domains, because that key is written by nothing this
    route ever runs.
    """
    _raise(project, questions)
    assert _open_questions(project, {}) == questions


@pytest.mark.parametrize("questions", [CAVE_SURVEY, GLASSBLOWING])
def test_an_answered_question_is_not_still_open(project, questions):
    """`unanswered()`, not "every question node".

    A question with a finding hanging off it has been answered, and telling the
    turn it is still open is worse than saying nothing: it invites the model to
    re-ask what this workspace has already measured. Swapping `unanswered()`
    for `of_kind(QUESTION)` turns this red.
    """
    ids = _raise(project, questions)
    graphs = GraphRecorder(project)
    graphs.knowledge.add_finding(
        f"measured: {questions[0]}", basis="step-1:finish", answers=[ids[0]])
    graphs.persist(force=True)

    assert _open_questions(project, {}) == questions[1:]


def test_the_declared_carrier_still_wins_when_it_has_anything(project):
    """PRECEDENCE, STATED ONCE. The workflow route's shape is not dead code.

    `research_program_state` is written by `engines/orchestrator.py` and by
    nothing else; it produced 0 of 291 corpus runs, which is a reason to add a
    fallback and not a reason to delete the branch. Reversing the order fails
    here: the graph's cave questions would shadow the workflow's.
    """
    _raise(project, CAVE_SURVEY)
    run_state = {
        "research_program_state": {
            "unresolved_questions": [
                {"question": GLASSBLOWING[0]},
                {"question": ""},           # dropped: a blank is not a question
                {"not_a_question": "x"},    # dropped: wrong shape
                "not even a dict",          # dropped: wrong type
            ]
        }
    }
    assert _open_questions(project, run_state) == [GLASSBLOWING[0]]


def test_both_surfaces_cap_the_list_at_the_same_number(project):
    """One list, two renderers, one cap.

    `workspace_state._MAX_QUESTIONS` bounds what the agent is shown. If this
    route showed more, the two surfaces would disagree about how much of the
    investigation is open — and the disagreement would be invisible, because
    neither block says how many it dropped.
    """
    from app.engines.workspace_state import _MAX_QUESTIONS

    assert _OPEN_QUESTION_CAP == _MAX_QUESTIONS
    _raise(project, [f"is punty_scars {n} explained by marver_temp_c"
                     for n in range(_MAX_QUESTIONS + 3)])
    assert len(_open_questions(project, {})) == _MAX_QUESTIONS


def test_an_unreadable_graph_is_no_questions_and_not_a_failed_turn(project, monkeypatch):
    """A record of the turn must never be able to fail the turn."""
    import app.engines.graph_recorder as gr

    _raise(project, CAVE_SURVEY)
    monkeypatch.setattr(gr, "GraphRecorder", _boom)
    assert _open_questions(project, {}) == []


def _boom(*_a, **_k):
    raise RuntimeError("graph store is gone")


# ------------------------------------------------------- the renderer agrees
@pytest.mark.parametrize("questions", [CAVE_SURVEY, GLASSBLOWING])
def test_the_chat_context_renders_what_this_helper_returns(questions):
    """Shape agreement: `list[str]` in, one block out, both domains.

    `context.ConversationContext.open_questions` has existed and been budgeted
    since it was written; what it never had was a source with rows in it. This
    asserts the two halves fit — a helper returning dicts would render
    `{'question': ...}` at the model and no other test would notice.
    """
    ctx = context.build([], open_questions=questions)
    block = next(b for b in ctx.as_blocks() if "STILL OPEN" in b)
    for q in questions:
        assert q in block


def test_conversation_scope_still_drops_the_questions():
    """`scope="conversation"` means "no work context", and that is unchanged.

    Filling a field that was always empty must not smuggle workspace state into
    the scope that exists to exclude it.
    """
    ctx = context.build([], open_questions=CAVE_SURVEY, scope="conversation")
    assert ctx.open_questions == []
    assert not any("STILL OPEN" in b for b in ctx.as_blocks())


# ------------------------------------------------- the other reader is real
@pytest.mark.parametrize("questions", [CAVE_SURVEY, GLASSBLOWING])
def test_the_agent_was_already_being_told_which_is_why_no_patch_went_to_it(
    project, questions
):
    """THIS TEST IS THE REFUSAL. Do not delete it without re-reading the ledger.

    The charter asked for a patch into `agent_loop.py` on the grounds that
    `grep open_questions agent_loop.py` returns nothing. It returns nothing
    because the agent holds the fact under the GRAPH's name: `workspace_state.
    build()` is called at `agent_loop.py:11687` and its `_graph_lines` renders
    `knowledge_graph.unanswered()` into the compiled prompt. Shipping an
    `xfail(strict=True)` handover for a wire that is already green would have
    guarded nothing.

    So this asserts the green wire instead. The day someone removes the agent's
    reader, this fails — and that failure, not a marker, is the signal that the
    handover the charter wanted is finally owed to someone.
    """
    from app.engines import workspace_state

    _raise(project, questions)
    block = workspace_state.build(project)
    assert "OPEN QUESTIONS" in block
    for q in questions:
        assert q in block


# ------------------------------------------------------------- the budget
def test_the_notebook_wire_costs_the_alpha_preamble_nothing(alpha_reachable):
    """+0, asserted as EQUALITY. Headroom under the ceiling is 36 tokens.

    Nothing here touches `ACTION_SCHEMA`, the tool list or the system preamble:
    the change is a chat-route read of a graph the agent already reads. A
    notebook that spends the 36 tokens is a notebook that cannot ship, so this
    is an equality and not a `<=`.
    """
    from app.engines import agent_loop

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9254, f"the alpha preamble moved to {measured}"
    assert measured <= ALPHA_RUN_CEILING
