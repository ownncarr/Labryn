"""A subagent should be able to DO what the parent can do — and prove no more.

The ask was "give subagents similar capabilities to the parent", and the honest
answer is not "give them everything". A subagent exists for CONTEXT ISOLATION
and UNBIASED GRADING, and two constraints have to survive the widening:

  * `delegate` stays excluded — a subagent must not spawn subagents in this
    build, and because a subagent holds the PARENT'S `_execute` (which knows how
    to delegate) that has to be REFUSED at dispatch rather than merely left out
    of the schema;
  * a subagent's summary still must not ground a claim: `delegate` stays out of
    `agent_loop._GROUNDING_TOOLS`. Widening what a subagent can DO must not
    widen what its prose can PROVE, and those are two separate mechanisms.

What the widening buys, and why it was needed: `screen` is sent to find the
columns that will make a model look spectacular and be worthless, and a column
is a leak because of what it MEANS — which is written in the data dictionary,
which is a PDF. It had six tools and `read_document` was not among them.
`adversary` is told to default to REFUTED unless it can break a finding, and it
could not screen for leakage, re-cut the file, or fetch the series that would
settle a confounder — a grader that cannot refute clears things.

The allow-lists are now DERIVED from the parent's own enum minus a named refusal
set, so a tool added to the loop reaches every subagent without anyone
remembering; these assertions are what keep that derivation honest.
"""
import pytest

from app.engines import affordances, subagent
from app.engines.agent_loop import ACTION_SCHEMA, _GROUNDING_TOOLS

PARENT_TOOLS: tuple[str, ...] = tuple(ACTION_SCHEMA["properties"]["tool"]["enum"])


# ----------------------------------------------------------------------
# The two constraints that must survive
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(subagent.SPECS))
def test_delegate_is_refused_inside_every_subagent(name):
    """Not "not offered": REFUSED. The subagent holds the parent's `_execute`,
    which has a `delegate` branch, so naming the tool the schema did not offer
    would otherwise reach it."""
    spec = subagent.SPECS[name]
    assert "delegate" not in spec.tools

    def _execute(*a, **k):  # pragma: no cover - reaching this IS the failure
        raise AssertionError("dispatch let a subagent through to the parent's _execute")

    observation, ok = subagent._dispatch(
        spec, "delegate", {"subagent": "adversary", "objective": "x"},
        project_id="p", execute=_execute, pages={}, claims={}, registry=None,
    )
    assert ok is False
    # A refusal must say what to do (house rule 6): the tools it MAY use.
    assert "does not spawn subagents" in observation
    assert spec.tools[0] in observation


def test_a_subagent_summary_still_grounds_nothing():
    """The other half, and the one that must not move: `delegate` absent from
    the grounding map is what stops a subagent's prose certifying a figure."""
    assert "delegate" not in _GROUNDING_TOOLS


@pytest.mark.parametrize("name", sorted(subagent.SPECS))
def test_the_universally_refused_tools_reach_no_subagent(name):
    """`finish`/`summarise` end the parent's run; `publish_signal` and
    `design_pipeline` write user-visible state attributed to a run whose ledger
    deliberately excludes the work behind it."""
    spec = subagent.SPECS[name]
    for tool in subagent.REFUSED_TO_SUBAGENTS:
        assert tool not in spec.tools, f"{name} may call {tool}"


@pytest.mark.parametrize("tool", sorted(subagent.REFUSED_TO_SUBAGENTS))
def test_every_refusal_relays_its_own_reason(tool):
    """The reason a tool is refused is written once, in the dict, and SHOWN.

    Asserting only that the values are non-blank guarded a write-only map:
    production read `set(REFUSED_TO_SUBAGENTS)` and nothing else, while the
    dispatch explained every refused tool as a delegation refusal — a `screen`
    worker that tried to publish a figure was answered with a non-sequitur about
    spawning subagents, and the recorded reason reached nobody.
    """
    reason = subagent.REFUSED_TO_SUBAGENTS[tool]
    assert reason.strip(), f"{tool} is refused for no stated reason"

    observation, ok = subagent._dispatch(
        subagent.SCREEN, tool, {}, project_id="p",
        execute=lambda *a, **k: ("unreachable", True, None),
        pages={}, claims={}, registry=None,
    )
    assert ok is False
    assert reason in observation, (
        f"{tool}'s refusal said something other than its recorded reason: {observation}"
    )
    # House rule 6 still: a refusal says what to do instead.
    assert subagent.SCREEN.tools[0] in observation


# ----------------------------------------------------------------------
# Parity: derived, not retyped
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(subagent.SPECS))
def test_a_spec_offers_nothing_the_parent_cannot_execute(name):
    """Every tool is either a parent tool or one this file dispatches itself."""
    spec = subagent.SPECS[name]
    unknown = set(spec.tools) - set(PARENT_TOOLS) - set(spec.local_tools)
    assert not unknown, f"{name} offers {sorted(unknown)}, which nothing can run"


@pytest.mark.parametrize("name", ("adversary", "screen"))
def test_the_measuring_subagents_have_parity_with_the_parent(name):
    """`adversary` and `screen` withhold NOTHING beyond the universal refusals.

    Asserted against the DISPATCH, not against the derivation. Re-typing
    `enum minus REFUSED_TO_SUBAGENTS minus withheld` here and comparing tuples
    restated the production line and tested nothing but `withheld`; what the
    parity claim actually means is that naming any of the parent's tools inside
    one of these workers RUNS it rather than being refused.
    """
    spec = subagent.SPECS[name]
    ran: list[str] = []

    def _execute(tool, action, step_index):
        ran.append(tool)
        return ("ok", True, None)

    for tool in PARENT_TOOLS:
        if tool in subagent.REFUSED_TO_SUBAGENTS or tool == "read_page":
            continue  # read_page is dispatched here, not through the parent
        observation, ok = subagent._dispatch(
            spec, tool, {}, project_id="p", execute=_execute,
            pages={}, claims={}, registry=None,
        )
        assert "is not available to the" not in observation, (
            f"{name} was refused {tool}, which the parent can run"
        )
    assert len(ran) > 15, "nothing reached the parent's _execute; the loop proved nothing"


def test_screen_can_reach_the_data_dictionary():
    """The specific gap that motivated this: a column is a leak because of what
    it MEANS, and what it means is in a PDF."""
    assert "read_document" in subagent.SCREEN.tools


def test_the_adversary_can_actually_try_to_refute():
    """A grader defaulting to REFUTED needs the tools to change its mind."""
    for tool in ("screen_leakage", "transform_data", "test_precedence", "train_model"):
        assert tool in subagent.ADVERSARY.tools


def test_literature_may_fetch_but_may_not_measure():
    """It reads the outside world; it does not produce numbers about the user's
    rows. The withheld set is DERIVED from `_GROUNDING_TOOLS` by kind, so the
    acquisition tools — which also ground, as EXTERNAL_SOURCE — survive."""
    tools = set(subagent.LITERATURE.tools)
    assert {"web_search", "read_page", "record_claim", "read_document"} <= tools
    assert not ({"test_hypothesis", "rank_signals", "train_model", "run_python"} & tools)


@pytest.mark.parametrize("name", sorted(subagent.SPECS))
def test_every_declared_arg_has_a_schema(name):
    """`_schema` raises on an arg with no description anywhere; this is that
    check run over the DERIVED key set rather than a hand-written one."""
    props = subagent._schema(subagent.SPECS[name])["properties"]
    for key in subagent.SPECS[name].arg_keys:
        assert key in props
        assert props[key].get("description")


@pytest.mark.parametrize("name", sorted(subagent.SPECS))
def test_the_schema_offers_exactly_the_allowed_tools(name):
    spec = subagent.SPECS[name]
    enum = subagent._schema(spec)["properties"]["tool"]["enum"]
    assert set(enum) == set(spec.tools) | {"report"}


# ----------------------------------------------------------------------
# The prompt describes only what the dispatch will accept
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(subagent.SPECS))
def test_the_tool_prompt_describes_no_refused_tool(name):
    """The descriptions are READ from the parent's TOOLS block, so the filter is
    what keeps `delegate`'s paragraph out of a prompt that cannot use it."""
    spec = subagent.SPECS[name]
    text = subagent.tool_prompt(spec)
    for tool in subagent.REFUSED_TO_SUBAGENTS:
        assert f"\n  {tool}(" not in text, f"{name} was handed {tool}'s description"
    # And every allowed tool is at least NAMED — a tool nobody mentions is a
    # tool nobody calls, which is the measured defect this whole change is
    # about.
    for tool in spec.tools:
        assert tool in text, f"{name} was never told it has {tool}"


def test_the_tool_prompt_is_read_from_the_parent_not_copied(monkeypatch):
    """Mechanically: edit the parent's line, and the subagent's prompt changes.

    A second set of descriptions here would be the copy that goes stale, and it
    would be the one the subagent is trained on.
    """
    from app.engines import agent_loop

    marker = "SENTINEL-LINE-4c1f"
    patched = list(agent_loop.SYSTEM_RULES)
    idx = next(i for i, line in enumerate(patched) if line.startswith("  read_file("))
    patched[idx] = f"  read_file(path)  — {marker}"
    monkeypatch.setattr(agent_loop, "SYSTEM_RULES", patched)
    assert marker in subagent.tool_prompt(subagent.SCREEN)


# ----------------------------------------------------------------------
# The affordance block a subagent receives
# ----------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(subagent.SPECS))
def test_a_subagent_is_never_offered_an_affordance_it_cannot_take(name, monkeypatch):
    """Scoped at the only place that knows the spec. An affordance naming a tool
    the allow-list will refuse is a control that offers itself and then says no,
    and a subagent cannot ask why — it just burns a step."""
    from app import store
    from app.engines import credentials, knowledge, pipeline_design, resources, signals
    from app.engines import workspace_tools as wt

    spec = subagent.SPECS[name]
    monkeypatch.setattr(resources, "index", lambda **kw: [
        resources.Resource(kind=resources.KIND_DATASET, ref="data/x.csv",
                           name="x.csv", projectId="p"),
        resources.Resource(kind=resources.KIND_MODEL, ref="m1", name="m1", projectId="p",
                           detail={"scoreable": True, "algorithm": "rf",
                                   "targetColumn": "y", "metricName": "auc",
                                   "metricScore": 0.7}),
    ])
    monkeypatch.setattr(credentials, "names", lambda pid: ["ALPHA_KEY"])
    monkeypatch.setattr(knowledge, "for_context", lambda pid: [])
    monkeypatch.setattr(knowledge, "withheld", lambda pid: [
        {"claimId": "c", "verdict": "stale", "text": "z"}])
    monkeypatch.setattr(signals, "list_signals", lambda pid: [{"slug": "churn-rate"}])
    monkeypatch.setattr(pipeline_design, "load_draft", lambda pid: None)
    monkeypatch.setattr(wt, "list_files", lambda pid: {"files": [{"path": "docs/dd.pdf"}]})
    monkeypatch.setattr(store, "get_project", lambda pid: {"datasetProfile": {
        "rowCount": 50, "columns": [{"name": "day", "type": "datetime64[ns]"}]}})

    scoped = affordances.build("p", tools=spec.tools)
    parent = affordances.build("p", tools=PARENT_TOOLS)
    assert parent, "the parent's block was empty, so the comparison proves nothing"

    for tool in subagent.REFUSED_TO_SUBAGENTS:
        assert tool not in scoped, f"{name} was offered {tool}"

    # And the other direction, which is the one that bit. `len(scoped) <=
    # len(parent)` was vacuous by construction — every spec's allow-list is a
    # subset of the parent's, so the scoped block can never be longer — and it
    # certified as correct behaviour the deletion of the two facts this module
    # exists for: the stored credential and the fitted model reached no subagent
    # at all, because each line mentioned one refused tool in passing.
    #
    # A fact the parent was told, whose tools this spec HOLDS, must survive
    # scoping. Checked by the fact rather than by the sentence: the clause
    # naming a refused tool is expected to be dropped, the fact is not.
    for fact, needs in (
        ("ALPHA_KEY", ("fetch_api",)),                 # the stored credential
        ("ALREADY TRAINED", ("train_model",)),          # the fitted artefact
        ("docs/dd.pdf", ("read_document",)),            # the data dictionary
        ("ORDERED IN TIME", ("test_precedence",)),      # the clock in the rows
    ):
        assert fact in parent, f"the parent was never told about {fact}"
        if set(needs) <= set(spec.tools):
            assert fact in scoped, (
                f"{name} holds {needs} and was not told about {fact}, so the block "
                "told it this workspace cannot do something it can"
            )


def test_the_block_a_subagent_gets_is_rebuilt_every_turn(monkeypatch):
    """The block's own rule is EVERY LINE MUST BE TRUE OF THIS WORKSPACE AT THIS
    MOMENT, and it was built once before the loop and re-appended on all
    `max_steps` turns.

    The defending comment said a subagent's workspace "does not meaningfully
    change under it", which is false for every spec there is: `literature` holds
    fetch_source/fetch_api/open_page, `adversary` and `screen` hold
    transform_data/train_model/write_file. A literature worker that fetched a
    file on step 1 read "THERE IS NO DATASET HERE ... ACQUISITION is the only
    move" on the seven turns where it should have been reading what it fetched.
    """
    seen: list[str] = []
    state = {"text": "  • FIRST TURN STATE"}
    monkeypatch.setattr(subagent._affordances, "build", lambda pid, **kw: state["text"])

    class _TwoTurns:
        n = 0

        def complete(self, plan, **kw):
            seen.append("\n".join(plan.volatile))
            self.n += 1
            # The fetch a literature worker makes on step 1: the workspace it is
            # described by is a different workspace from here on.
            state["text"] = "  • THE WORKSPACE MOVED"
            if self.n == 1:
                return type("_R", (), {"ok": True, "data": {"tool": "web_search"}})()
            return type("_R", (), {"ok": False, "data": None, "reason": "done"})()

    subagent.run("literature", "x", project_id="p",
                 execute=lambda *a, **k: ("searched", True, None),
                 llm=_TwoTurns(), budget=None, registry=None)
    assert "FIRST TURN STATE" in seen[0]
    assert "THE WORKSPACE MOVED" in seen[1], (
        "turn 2 was handed turn 1's affordance block, which is the stale-furniture "
        "state the module docstring calls worse than no block"
    )
