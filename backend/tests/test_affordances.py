"""The affordance block is worth its tokens only if every line of it is true.

Measured before this existed: 26 tools offered on every turn, 9 ever called,
twelve never called once across 183 recorded steps. The static tool list in the
system prompt is identical on turn 1 of an empty workspace and turn 40 of one
holding three models and an API key, so it says nothing about which of the 26 is
reachable — and a block that repeated that mistake with better prose would spend
context to teach the model that this block is furniture too.

So the properties asserted here are the ones that make it trustworthy rather
than the ones that make it look useful:

  * it names a saved model when there is one and does NOT when there is none;
  * a workspace with no data gets acquisition as the loudest thing in it;
  * a WITHHELD knowledge claim is never presented as available knowledge;
  * a fact that could not be READ renders as unread, never as zero;
  * an empty workspace produces a SHORT block — vacuity is the failure mode, and
    a block padded out with things this workspace cannot do is the thing being
    replaced;
  * every tool an affordance names is one the agent that received it can
    actually call — checked against the REAL tool enum and the REAL subagent
    allow-lists, for the parent and for each spec. An offer the receiver's
    dispatch will refuse is house rule 6's defect exactly.
"""
import re

import pytest

from app import store
from app.engines import (
    affordances,
    credentials,
    knowledge,
    pipeline_design,
    resources,
    signals,
    subagent,
)
from app.engines import workspace_tools as wt
from app.engines.agent_loop import ACTION_SCHEMA

PARENT_TOOLS: tuple[str, ...] = tuple(ACTION_SCHEMA["properties"]["tool"]["enum"])

#: Every name that could be a tool anywhere in this system: the parent's enum
#: plus the tools that exist only inside a subagent. Read, not typed — a tool
#: added to either side has to be checked by `test_every_named_tool_is_callable`
#: without anyone remembering to add it here.
ALL_TOOL_NAMES: frozenset[str] = frozenset(PARENT_TOOLS) | {
    t for spec in subagent.SPECS.values() for t in spec.local_tools
}


def _dataset(name: str = "x.csv") -> resources.Resource:
    return resources.Resource(
        kind=resources.KIND_DATASET, ref=f"data/{name}", name=name, projectId="p",
    )


def _model(ref: str = "model-7", *, scoreable: bool = True) -> resources.Resource:
    return resources.Resource(
        kind=resources.KIND_MODEL, ref=ref, name=ref, projectId="p",
        detail={
            "algorithm": "gradient_boosting", "targetColumn": "churned",
            "metricName": "roc_auc", "metricScore": 0.81, "scoreable": scoreable,
        },
    )


@pytest.fixture
def workspace(monkeypatch):
    """A workspace whose every reading SUCCEEDS and returns nothing.

    The baseline has to be readable-and-empty rather than absent, because the
    whole point of the module is that those two are different: a test that ran
    against a missing project would exercise the unread path and never the
    empty one.
    """
    state = {
        "index": [],
        "credentials": [],
        "for_context": [],
        "withheld": [],
        "signals": [],
        "draft": None,
        "files": {"files": []},
        "project": None,
    }
    monkeypatch.setattr(resources, "index", lambda **kw: state["index"])
    monkeypatch.setattr(credentials, "names", lambda pid: state["credentials"])
    monkeypatch.setattr(knowledge, "for_context", lambda pid: state["for_context"])
    monkeypatch.setattr(knowledge, "withheld", lambda pid: state["withheld"])
    monkeypatch.setattr(signals, "list_signals", lambda pid: state["signals"])
    monkeypatch.setattr(pipeline_design, "load_draft", lambda pid: state["draft"])
    monkeypatch.setattr(wt, "list_files", lambda pid: state["files"])
    monkeypatch.setattr(store, "get_project", lambda pid: state["project"])
    return state


def _block(tools=PARENT_TOOLS, **kw) -> str:
    return affordances.build("p", tools=tools, **kw)


def _offer_count(block: str) -> int:
    """Bullets, which is offers — the unread block uses the same bullet, so it
    is subtracted rather than counted."""
    body = block.split(affordances.UNREAD_HEADER)[0]
    return body.count("\n  • ")


def test_only_runnable_saved_pipelines_are_offered_for_scheduling(workspace, monkeypatch):
    monkeypatch.setattr(store, "list_pipelines", lambda project_id: [
        {"pipelineId": "draft-p", "name": "Draft", "version": 0, "stepCount": 0},
        {"pipelineId": "ready-p", "name": "Measured workflow", "version": 1, "stepCount": 2},
    ])
    block = _block()
    assert "ready-p (Measured workflow)" in block
    assert "draft-p" not in block
    assert "design_pipeline(action='schedule')" in block
    assert "ready-p" not in _block(tools=("read_file",))


# ----------------------------------------------------------------------
# A saved model, and the absence of one
# ----------------------------------------------------------------------
def test_a_saved_model_is_named_and_an_absent_one_is_not(workspace):
    workspace["index"] = [_dataset()]
    without = _block()
    assert "model-7" not in without
    assert "ALREADY TRAINED" not in without

    workspace["index"] = [_dataset(), _model()]
    with_model = _block()
    # The id, because it is the handle: a line saying "you have a model" that
    # does not say WHICH cannot be acted on.
    assert "model-7" in with_model
    assert "roc_auc 0.81" in with_model
    assert "churned" in with_model


def test_a_model_with_no_artefact_is_not_offered_as_applicable(workspace):
    """`scoreable` is False on real rows that carry a real score.

    Saying such a model "can be applied to new rows" is a line the workspace
    cannot honour, and one false line is what teaches the model to skip the
    block.
    """
    workspace["index"] = [_dataset(), _model(scoreable=False)]
    block = _block()
    assert "model-7" in block
    assert "NOT APPLICABLE" in block
    assert "can be APPLIED" not in block


@pytest.mark.parametrize("scoreable", [True, False])
def test_the_two_renderings_of_a_model_agree_on_whether_it_can_be_run(workspace, scoreable):
    """A saved model is described to the model in two places — here and
    `resources.Resolution.as_prompt_block` — and the fields are the same five.

    They are not one string and should not be: one answers "what did this
    workspace train", the other "what did the user just point at". What must
    never differ is the VERDICT, because `scoreable` is the exact predicate for
    "there is a fitted artefact to run" and a prompt that says yes in one block
    and no in the other promises a prediction the artefact cannot make.
    """
    workspace["index"] = [_dataset(), _model(scoreable=scoreable)]
    block = _block()
    other = resources.ResolvedRefs(found=(_model(scoreable=scoreable),)).as_prompt_block() or ""

    applicable_here = "can be APPLIED" in block
    applicable_there = "cannot score new data" not in other
    assert applicable_here is applicable_there is scoreable, (
        f"affordances says applicable={applicable_here}, resources says "
        f"{applicable_there}, for scoreable={scoreable}"
    )


def test_a_model_with_no_recorded_score_does_not_render_as_zero(workspace):
    workspace["index"] = [_dataset(), _model()]
    workspace["index"][1].detail["metricScore"] = None
    block = _block()
    assert "not recorded" in block
    assert "roc_auc 0" not in block


# ----------------------------------------------------------------------
# No data at all
# ----------------------------------------------------------------------
def test_no_dataset_makes_acquisition_the_next_move(workspace):
    block = _block()
    assert "THERE IS NO DATASET HERE" in block
    # All four doors, because the measured failure was not that acquisition was
    # unmentioned — it was that three tools with overlapping summaries left
    # nothing saying WHICH door applies, and 5,141 lines behind them ran zero
    # times.
    for tool in ("fetch_source", "open_page", "read_document", "fetch_api"):
        assert tool in block
    # Loudest: it is the first thing after the header.
    assert block.index("THERE IS NO DATASET HERE") < len(affordances.HEADER) + 40


def test_a_dataset_present_removes_the_acquisition_block(workspace):
    workspace["index"] = [_dataset()]
    assert "THERE IS NO DATASET HERE" not in _block()


def test_an_unreadable_index_is_not_reported_as_an_empty_workspace(workspace):
    """`UNREAD` is not `[]`. Telling an agent its workspace is empty when the
    index merely would not open sends it to download a file already sitting
    there."""
    def boom(**kw):
        raise RuntimeError("index unavailable")

    workspace["index"] = []
    import app.engines.resources as res
    res.index = boom  # monkeypatch fixture restores it
    block = _block()
    assert "THERE IS NO DATASET HERE" not in block
    assert affordances.UNREAD_HEADER in block


# ----------------------------------------------------------------------
# Withheld knowledge
# ----------------------------------------------------------------------
def test_withheld_claims_are_never_presented_as_usable(workspace):
    workspace["index"] = [_dataset()]
    workspace["for_context"] = []
    workspace["withheld"] = [
        {"claimId": "c1", "verdict": "contradicted", "text": "x"},
        {"claimId": "c2", "verdict": "stale", "text": "y"},
    ]
    block = _block()
    assert "2 further claim(s) are WITHHELD" in block
    # The two counts must not be added together anywhere, and the withheld ones
    # must not be described as recallable.
    assert "no claim is admissible yet" in block
    assert "2 claim(s) are admissible" not in block


def test_admissible_and_withheld_are_counted_separately(workspace):
    workspace["index"] = [_dataset()]
    workspace["for_context"] = [
        {"claimId": "a", "independentSources": 2},
        {"claimId": "b", "independentSources": 1},
    ]
    workspace["withheld"] = [{"claimId": "c", "verdict": "unchecked", "text": "z"}]
    block = _block()
    assert "2 claim(s) are admissible" in block
    assert "1 carried by more than one independent source" in block
    assert "1 further claim(s) are WITHHELD" in block


# ----------------------------------------------------------------------
# Unread is not zero
# ----------------------------------------------------------------------
def test_a_fact_that_could_not_be_read_renders_as_unread_not_as_zero(workspace):
    """The vault will not open. "No credentials are stored" would be a lie with
    a consequence: the agent asks the user for a key they already gave."""
    def boom(pid):
        raise RuntimeError("vault sealed")

    workspace["index"] = [_dataset()]
    credentials.names = boom  # restored by the fixture's monkeypatch
    block = _block()
    assert affordances.UNREAD_HEADER in block
    unread = block.split(affordances.UNREAD_HEADER)[1]
    assert "credentials" in unread
    # Neither presented as available nor as absent.
    assert "CREDENTIALS ARE ALREADY STORED" not in block
    assert "no credentials" not in block.lower()


def test_a_truncated_listing_is_unread_not_an_absence_of_documents(workspace):
    """The third state, and the one the module dropped silently.

    `wt.list_files` caps at MAX_LIST_ENTRIES, sorted NEWEST FIRST. A data
    dictionary is typically the OLDEST file in the workspace — uploaded before
    any work started — so on a busy workspace it is outside the slice, and
    "there are no documents here" was being rendered under a header saying
    read_document is a capability this workspace cannot use. It is "not looked
    at", which is what UNREAD is for.
    """
    workspace["index"] = [_dataset()]
    workspace["files"] = {
        "files": [{"path": f"out/run{i}.csv"} for i in range(500)],
        "count": 600,
        "truncated": True,
    }
    block = _block()
    assert affordances.UNREAD_HEADER in block
    unread = block.split(affordances.UNREAD_HEADER)[1]
    assert "documents" in unread
    assert "500 of 600" in unread

    # The counterpart: a COMPLETE listing with no documents in it earns no line,
    # because that is a real answer rather than an unread one.
    workspace["files"] = {"files": [{"path": "out/run.csv"}], "count": 1,
                          "truncated": False}
    assert affordances.UNREAD_HEADER not in _block()


def test_rows_written_outside_data_are_not_reported_as_no_dataset(workspace):
    """`resources.index` scans the top-level `data/` directory only, and
    write_file/run_python/transform_data write wherever the model names. An
    agent that had just written results.csv was being sent to download the rows
    it was holding."""
    workspace["files"] = {"files": [{"path": "results.csv"}]}
    block = _block()
    assert "THERE IS NO DATASET HERE" not in block


def test_a_readable_empty_vault_says_nothing_at_all(workspace):
    """The counterpart. Read-and-empty earns no line; only unread does."""
    workspace["index"] = [_dataset()]
    block = _block()
    assert affordances.UNREAD_HEADER not in block
    assert "credential" not in block.lower()


# ----------------------------------------------------------------------
# Non-vacuity
# ----------------------------------------------------------------------
def test_an_empty_workspace_produces_a_short_block(workspace):
    """The failure mode this module exists to end is a long block of things the
    workspace cannot do. An empty workspace has exactly one thing to say."""
    empty = _block()
    assert _offer_count(empty) == 1

    workspace["index"] = [_dataset(), _model()]
    workspace["credentials"] = ["ALPHA_KEY"]
    workspace["signals"] = [{"slug": "churn-rate"}]
    workspace["files"] = {"files": [{"path": "docs/dictionary.pdf"}]}
    workspace["withheld"] = [{"claimId": "c", "verdict": "stale", "text": "z"}]
    rich = _block()
    assert _offer_count(rich) > _offer_count(empty)
    assert len(empty) < len(rich)


def test_an_empty_workspace_names_nothing_it_cannot_use(workspace):
    """Not merely short: every tool it does not name is one that would refuse."""
    empty = _block()
    for tool in ("train_model", "test_precedence", "publish_signal", "transform_data",
                 "knowledge_context", "design_pipeline", "rank_signals"):
        assert tool not in empty


def test_the_scoping_drops_the_clause_and_keeps_the_fact(workspace):
    """The defect this module shipped with, asserted from both sides at once.

    An empty workspace passes the test above because every reading is empty, not
    because any scoping happened — inverting the filter would not move it. This
    is the same claim on a workspace FULL of openings, where the filter is the
    only thing doing any work.

    `literature` may not call `design_pipeline`. That is a reason to drop the
    subordinate clause about pipeline source nodes. It is NOT a reason to delete
    the sentence saying a key is in the vault, which is the one fact this module
    was written to carry and which reached no subagent at all.
    """
    workspace["index"] = [_dataset(), _model()]
    workspace["credentials"] = ["ALPHA_KEY"]
    block = affordances.build("p", tools=subagent.LITERATURE.tools)

    assert "ALPHA_KEY" in block, "the stored credential was deleted for literature"
    assert "fetch_api" in block
    # ...and the clause that names the tool it may not call is gone with it.
    assert "design_pipeline" not in block
    # The model offer is FOR train_model, which literature may not call either,
    # so that whole offer is correctly absent.
    assert "ALREADY TRAINED" not in block


def test_a_workspace_with_nothing_true_to_say_produces_nothing(workspace):
    """A profiled dataset of unordered rows, and nothing else: no credential, no
    model, no document, no knowledge. There is no honest opportunity left to
    report, so the block is EMPTY rather than padded out with generalities."""
    workspace["index"] = [_dataset()]
    workspace["project"] = {"datasetProfile": {
        "rowCount": 10,
        "columns": [{"name": "id", "type": "int64"},
                    {"name": "amount", "type": "float64"}],
    }}
    assert _block() == ""


def test_an_unprofiled_dataset_says_so_without_claiming_a_tool_is_gated(workspace):
    """The one thing a dataset with no stored profile affords: profiling it.

    It used to end "and the temporal tools stay unavailable until it has", which
    was false twice over — `test_precedence` reads the CSV and checks only that
    the columns are real, and the loop's `profile_dataset` never wrote the
    stored profile, so the remedy could not have cleared the line anyway. The
    net effect was to suppress the one tool this module exists to surface, on
    precisely the ordered rows it was written for.
    """
    workspace["index"] = [_dataset()]
    block = _block()
    assert "NO DATASET PROFILE HAS BEEN STORED" in block
    assert "unavailable" not in block
    # Named, with what profiling actually buys: the ORDER COLUMN, not access.
    assert "test_precedence" in block
    assert "not gated on it" in block


def test_the_loop_stores_the_profile_it_is_told_to_take(workspace, monkeypatch):
    """The remedy this block prescribes has to be able to clear it.

    `profile_dataset` wrote the evidence ledger and never the store, so the
    "NO DATASET PROFILE HAS BEEN STORED" line came back identically on every
    later turn of a run whose agent had obeyed it — a block instructing the
    model to redo what it had just done, which is the "block is furniture"
    state the module docstring calls worse than no block.
    """
    from app import store as _store
    from app.engines.agent_loop import AgentLoop

    profile = {"rowCount": 3, "columns": [{"name": "day", "type": "datetime64[ns]"}]}
    written = {}
    monkeypatch.setattr(_store, "upsert_project",
                        lambda pid, **kw: written.update({"pid": pid, **kw}))

    loop = AgentLoop("p", run_id="r1")
    loop.registry = type("_R", (), {"invoke": staticmethod(lambda *a, **k: profile)})()
    monkeypatch.setattr(wt, "resolve_in_project", lambda pid, path: path)
    loop._execute("profile_dataset", {"path": "data/x.csv"}, 0)

    assert written.get("dataset_profile") == profile, (
        "profile_dataset did not store the profile, so the affordance block that "
        "asked for it can never stop asking"
    )


# ----------------------------------------------------------------------
# Nothing is offered that the receiver cannot call
# ----------------------------------------------------------------------
def _named_tools(block: str) -> set[str]:
    return {t for t in ALL_TOOL_NAMES if re.search(rf"\b{re.escape(t)}\b", block)}


@pytest.mark.parametrize(
    "receiver,allowed",
    [("parent", PARENT_TOOLS)]
    + [(name, spec.tools) for name, spec in subagent.SPECS.items()],
)
def test_every_named_tool_is_callable_by_the_agent_that_received_it(
    workspace, receiver, allowed
):
    """Against the REAL enum and the REAL allow-lists, never a copy of either.

    A block telling a `literature` subagent to train a model is a control that
    offers itself and then refuses — and the refusal arrives after the token
    spend, in a worker that cannot ask why.
    """
    workspace["index"] = [_dataset(), _model()]
    workspace["credentials"] = ["ALPHA_KEY"]
    workspace["signals"] = [{"slug": "churn-rate"}]
    workspace["files"] = {"files": [{"path": "docs/dictionary.pdf"}]}
    workspace["for_context"] = [{"claimId": "a", "independentSources": 2}]
    workspace["project"] = {"datasetProfile": {
        "rowCount": 100,
        "columns": [{"name": "day", "type": "datetime64[ns]"},
                    {"name": "sales", "type": "float64"}],
    }}
    block = affordances.build("p", tools=allowed)
    assert block, f"{receiver} got no block at all from a workspace full of openings"
    offered = _named_tools(block)
    assert offered, "the block named no tool, so this assertion proved nothing"
    assert offered <= set(allowed), (
        f"{receiver} was offered {sorted(offered - set(allowed))}, which its own "
        "allow-list refuses"
    )
    # The half with teeth. The subset check above passes on a block that dropped
    # every offer it should have kept — it passed while the credential line and
    # the fitted-model line reached NO subagent — and for the parent it cannot
    # fail at all, because `_named_tools` only ever finds parent tools. The
    # workspace above opens four specific doors; a receiver holding the tool
    # must be told the door is open.
    for tool, door in (
        ("fetch_api", "a credential is stored"),
        ("read_document", "a PDF is sitting here"),
        ("test_precedence", "the rows have a clock in them"),
        ("train_model", "a fitted model already exists"),
    ):
        if tool in set(allowed):
            assert tool in offered, (
                f"{receiver} holds {tool} and was never told that {door}"
            )


def test_an_empty_workspace_still_offers_only_callable_tools(workspace):
    """The acquisition block is the one that names the most tools at once, and
    `literature` cannot call every one of them."""
    for name, spec in subagent.SPECS.items():
        block = affordances.build("p", tools=spec.tools)
        assert _named_tools(block) <= set(spec.tools), name


# ----------------------------------------------------------------------
# Budget
# ----------------------------------------------------------------------
def test_the_block_fits_its_budget_and_says_what_it_dropped(workspace):
    workspace["index"] = [_dataset(), _model()]
    workspace["credentials"] = ["ALPHA_KEY"]
    workspace["signals"] = [{"slug": "churn-rate"}]
    workspace["files"] = {"files": [{"path": "docs/dictionary.pdf"}]}
    workspace["for_context"] = [{"claimId": "a", "independentSources": 2}]

    full = _block()
    squeezed = _block(budget_tokens=200)
    assert len(squeezed) < len(full)
    assert "omitted for context budget" in squeezed
    # The tail goes first: the credential, which nothing else in the prompt
    # reveals, outlives the signal list, which `publish_signal` would report.
    assert "CREDENTIALS ARE ALREADY STORED" in squeezed


def test_the_block_reaches_the_parents_prompt(workspace, monkeypatch):
    """Wiring, not just a renderer. A module nothing calls is a module that
    measured nothing — which is what `handoff` spent its first life as.

    It goes BESIDE the handoff rather than inside it: the handoff carries this
    RUN (objective, plan, ruled out, findings), this carries the WORKSPACE (a
    stored credential, a fitted artefact, a clock in the rows), and it has to be
    there on turn 1, where no handoff exists at all.
    """
    from app.engines.agent_loop import AgentLoop

    workspace["credentials"] = ["ALPHA_KEY"]
    workspace["index"] = [_dataset()]
    monkeypatch.setattr(wt, "workspace_tree", lambda pid, **kw: "  data/x.csv (10 bytes)")

    seen = {}

    class _Capture:
        def complete(self, plan, **kw):
            seen["volatile"] = list(plan.volatile)
            raise RuntimeError("stop here; the prompt is what is under test")

    loop = AgentLoop("p", run_id="r1")
    loop.llm = _Capture()
    with pytest.raises(RuntimeError):
        loop._next_action("why do customers churn", None, [])

    block = next((v for v in seen["volatile"] if v.startswith(affordances.HEADER[:20])), "")
    assert "ALPHA_KEY" in block, "the parent's prompt never got the affordance block"
    # Beside the handoff, and after the workspace tree it interprets.
    joined = "\n".join(seen["volatile"])
    # `FILES:` was called `WORKSPACE:` until the state block took that name.
    # The ordering being pinned is the same one: the listing of what is on
    # disk, then the block that says what having it makes possible.
    assert joined.index("FILES:") < joined.index(affordances.HEADER[:20])


def test_the_budget_tracks_the_window_instead_of_being_a_constant(workspace):
    """The docstring's claim — "never a constant, because a constant is wrong
    for every model whose window is not the one it was picked for" — tested as
    behaviour rather than re-typed as an expression.

    Re-typing `max(150, ContextBudget.detect().available // 20)` here and
    asserting equality could not fail and could not see the actual defect:
    `detect()` was called with no `llm`, so `detect_window` fell to
    DEFAULT_WINDOW_TOKENS and the "derived" budget was the same 1275 on every
    model in existence. Two windows, two budgets, is the property.
    """
    small = affordances.default_budget(type("_M", (), {"context_window": 32_000})())
    large = affordances.default_budget(type("_M", (), {"context_window": 200_000})())
    assert large > small * 4, (
        f"a 200k window and a 32k one produced {large} and {small}: the budget is "
        "not reading the model's window"
    )


def test_the_budget_is_the_shared_objects_arithmetic(workspace):
    """And it is still ONE budgeting scheme: the same object, the same share."""
    from app.engines.context_engine import ContextBudget

    llm = type("_M", (), {"context_window": 128_000})()
    assert affordances.default_budget(llm) == ContextBudget.detect(llm).available // 20


def test_a_total_drop_is_stated_rather_than_left_as_a_bare_header(workspace):
    """`build` popped offers until none were left and returned the HEADER alone.

    That header says "a capability not named here is one this workspace cannot
    currently use" — over zero named capabilities, on the exact turn where
    acquisition was the only move and the only problem was the budget. A drop is
    stated with a count, and the total drop is the one that most needs it.
    """
    squeezed = _block(budget_tokens=150)
    assert affordances.HEADER not in squeezed
    assert "1 workspace affordance(s) omitted entirely" in squeezed
    assert "NOTHING about what this workspace can do" in squeezed


def test_the_acquisition_doors_match_the_parents_own_words(workspace):
    """One fact, two renderings: the block's doors and the loop's TOOLS lines.

    They cannot be collapsed into one string — the loop's line also explains
    what each tool returns and why run_python cannot do it — so this is the
    mechanical join instead: the CONDITION that picks each door is written once,
    in `ACQUISITION_DOORS`, and has to still be in the parent's own line for
    that tool. Reword either side and this fails.
    """
    from app.engines.agent_loop import SYSTEM_RULES

    def _flat(text: str) -> str:
        return " ".join(text.split()).lower()

    lines = {
        line.strip().split("(")[0].strip(): _flat(line)
        for line in SYSTEM_RULES[SYSTEM_RULES.index("TOOLS") + 1:]
        if line.strip()
    }
    for call, condition, _what in affordances.ACQUISITION_DOORS:
        tool = call.split("(")[0]
        assert tool in lines, f"the parent's TOOLS block no longer describes {tool}"
        assert _flat(condition) in lines[tool], (
            f"{tool}: the affordance block picks this door with {condition!r}, which is "
            "no longer what the parent's own TOOLS line says"
        )
