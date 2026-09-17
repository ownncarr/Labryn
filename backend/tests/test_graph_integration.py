"""The graphs, driven by the REAL engines rather than by fixtures I wrote.

WHY THIS FILE EXISTS. Building the graph builders, I wrote three readers that
guessed at the keys the engines emit, and all three guessed wrong:

    map_relationships   emits `map`             — I tried five other names
    screen_leakage      emits `flags` /
                        `quarantined_columns`   — I tried five other names
    dataset_profile     emits `targetCandidate` — I tried three other names

Every one of those mistakes was SILENT. The builders were written to be
tolerant, so a wrong key produced an empty graph rather than an error: the run
completed, both `.labrynn` files were written, the sidebar showed them, and
they contained nothing. A unit test against a fixture I had written myself
would have passed all three times, because the fixture had the same wrong keys
as the reader.

So the protection cannot be a fixture. These tests run the actual capability
registry over an actual file and assert the graph LEARNED something — which is
the only assertion that fails when a reader stops matching what an engine
emits.
"""
import pathlib
import tempfile

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def loop(monkeypatch):
    """A real AgentLoop over a real file with a planted structure.

    `exit_survey` is the target restated with noise — a leak — and `row_id` is
    an identifier. Both are here because the graph has a tier for each and
    those tiers are where a user gets hurt.
    """
    from app.config import settings

    root = pathlib.Path(tempfile.mkdtemp())
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-graph-int"
    data = root / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(0)
    n = 600
    tenure = rng.normal(24, 8, n)
    calls = rng.normal(3, 1, n) + tenure * 0.05
    churn = (0.4 * tenure / 24 + 0.1 * calls + rng.normal(0, 0.4, n) > 1.2).astype(int)
    pd.DataFrame({
        "tenure": tenure,
        "support_calls": calls,
        "churn": churn,
        "exit_survey": churn * 5 + rng.normal(0, 0.01, n),
        "row_id": range(n),
    }).to_csv(data / "c.csv", index=False)
    return AgentLoop(pid, dataset_path="data/c.csv")


def _run(loop, tool, **args):
    obs, ok, err = loop._execute(tool, {"tool": tool, **args}, 1)
    assert ok, f"{tool} failed: {err} / {obs[:300]}"
    return obs


# ----------------------------------------------------------------------
# EACH READER, AGAINST THE ENGINE THAT FEEDS IT
# ----------------------------------------------------------------------
def test_profiling_teaches_the_graph_its_columns_and_its_target(loop):
    """`dataset_profile` emits `targetCandidate`. Three other spellings were
    tried here first, and the graph ended up with no target — so nothing could
    be ranked, and `drivers_of` returned [] on a fully built graph."""
    _run(loop, "profile_dataset", path="data/c.csv")
    dep = loop.graphs.dependency
    labels = {n.label for n in dep.graph.nodes}
    assert {"tenure", "support_calls", "churn"} <= labels
    targets = [n.label for n in dep.graph.nodes if (n.attrs or {}).get("isTarget")]
    assert targets, "profile_dataset taught the graph no target"


def test_mapping_teaches_the_graph_real_edges(loop):
    """`map_relationships` emits `map`. A reader that looked for `edges`,
    `pairs`, `relationships`, `strong` or `associations` found nothing and said
    nothing about it."""
    _run(loop, "profile_dataset", path="data/c.csv")
    _run(loop, "map_relationships", path="data/c.csv")
    dep = loop.graphs.dependency
    assert dep.graph.edges, "map_relationships taught the graph no edges"
    measured = [e for e in dep.graph.edges if e.weight is not None]
    assert measured, "no edge carries a measured strength"
    assert all(e.basis for e in dep.graph.edges), "an edge with no basis was admitted"


def test_the_leak_screen_teaches_the_graph_its_quarantines(loop):
    """`screen_leakage` emits `flags` / `quarantined_columns`."""
    _run(loop, "profile_dataset", path="data/c.csv")
    _run(loop, "screen_leakage", path="data/c.csv", target="churn")
    dep = loop.graphs.dependency
    from app.engines.dependency_graph import LEAKS, UNUSABLE

    kinds = {e.kind for e in dep.graph.edges}
    assert kinds & {LEAKS, UNUSABLE}, "the screen taught the graph nothing"


# ----------------------------------------------------------------------
# AND THE WHOLE THING TOGETHER
# ----------------------------------------------------------------------
def test_a_planted_leak_is_never_the_top_driver(loop):
    """`exit_survey` IS the target restated. `screen_leakage`'s statistical
    check needs a single test result and is skipped without one, so this column
    reaches the graph at strength ~1.0 screened by nothing — and a graph that
    ranks by association would hand the user the one column that cannot
    possibly be a handle."""
    from app.engines.dependency_graph import SUSPECTED_LEAK

    _run(loop, "profile_dataset", path="data/c.csv")
    _run(loop, "screen_leakage", path="data/c.csv", target="churn")
    _run(loop, "map_relationships", path="data/c.csv")

    dep = loop.graphs.dependency
    ranked = {d["column"]: d["relation"] for d in dep.drivers_of("churn")}
    assert ranked, "nothing was learned about the target"
    assert ranked.get("exit_survey") == SUSPECTED_LEAK, ranked

    # MEASURED, and the reason `usable` exists: on this file
    # `map_relationships` rated ONLY the leak and the row identifier strong
    # enough to keep — every genuine driver fell below its threshold. So the
    # ranking is made entirely of disqualified columns, and the honest answer
    # is that no handle was found rather than an ordered list of bad ones.
    assert dep.usable_drivers_of("churn") == [], dep.drivers_of("churn")
    obs = _run(loop, "query_graph", target="churn")
    assert "NO USABLE HANDLE" in obs
    assert "do not act on the order below" in obs


def test_the_files_are_written_as_the_run_goes(loop):
    """Not at the end: the user watches the workspace while the run happens,
    and a run that dies half way is the one whose reasoning matters most."""
    from app.config import settings

    _run(loop, "profile_dataset", path="data/c.csv")
    loop.graphs.persist(force=True)
    names = sorted(p.name for p in (settings.WORKSPACE_ROOT / loop.project_id).glob("*.labrynn"))
    assert "dependency_graph.labrynn" in names
    # The point of this test is that the file lands DURING the run rather than
    # at the end, and the dependency graph above is what carries it. The
    # knowledge graph has nothing in it after one profile step, and `force`
    # means "write even though nothing changed", not "write an empty graph" —
    # so it is legitimately absent here.
    assert "knowledge_graph.labrynn" not in names

    # And it lands mid-run too, the moment it has content — same guarantee,
    # checked on the graph that was empty a line ago.
    loop.graphs.observe_hypothesis("tickets predict churn", step=2)
    loop.graphs.persist()
    assert "knowledge_graph.labrynn" in sorted(
        p.name for p in (settings.WORKSPACE_ROOT / loop.project_id).glob("*.labrynn")
    )


def test_both_graphs_reach_the_prompt(loop):
    """The "used as context" half. A pair conditioned on turn 3 must not be
    re-measured on turn 20."""
    from app.engines import workspace_state as ws

    _run(loop, "profile_dataset", path="data/c.csv")
    _run(loop, "map_relationships", path="data/c.csv")
    loop.graphs.persist(force=True)
    rendered = "\n".join(ws._graph_lines(loop.project_id))
    assert "DEPENDENCY GRAPH" in rendered
    assert "vanishes_under_conditioning" in rendered or "survives_conditioning" in rendered


# ----------------------------------------------------------------------
# query_graph
# ----------------------------------------------------------------------
def test_query_graph_reports_an_absence_as_an_absence(loop):
    """"Nothing has looked" and "there is nothing" are different facts, and
    only one of them is a finding."""
    obs = _run(loop, "query_graph", target="churn")
    assert "nothing has looked" in obs.lower()


def test_query_graph_answers_from_what_was_measured(loop):
    _run(loop, "profile_dataset", path="data/c.csv")
    _run(loop, "map_relationships", path="data/c.csv")
    obs = _run(loop, "query_graph", target="churn")
    # Either a ranking or the finding that nothing usable was found — both are
    # answers from what was measured, and which one appears depends on the
    # file. What must NOT happen is silence.
    assert "WHAT BEARS ON" in obs or "NO USABLE HANDLE" in obs
    assert any(t in obs for t in
               ("survives_conditioning", "associates_with", "suspected_leak", "unusable"))


def test_query_graph_says_its_figures_are_not_evidence(loop):
    """The graph persists across runs, so a figure in it may have been measured
    by a run whose evidence is not in this ledger. Citing it would be exactly
    the laundering the gate exists to stop, so the tool says so rather than
    letting the model spend a step being refused."""
    obs = _run(loop, "query_graph")
    assert "CONTEXT rather than evidence" in obs
    assert "No edge here asserts causation" in obs


def test_query_graph_needs_no_arguments(loop):
    """With no target and no column it reports what the investigation left
    open, which is a real answer."""
    obs = _run(loop, "query_graph")
    assert "OPEN QUESTIONS" in obs


def test_querying_the_graph_is_not_grounding(loop):
    """NON-VACUITY on the design decision above: if `query_graph` grounded,
    a run could cite a figure it never measured."""
    from app.engines.agent_loop import _GROUNDING_TOOLS

    assert "query_graph" not in _GROUNDING_TOOLS


# ----------------------------------------------------------------------
# "WHY DOES IT SAY THAT?"
# ----------------------------------------------------------------------
def _investigation(loop):
    kg = loop.graphs.knowledge
    intent = kg.add_intent({"restatement": "why is churn rising in the north",
                            "user_goal": "reduce churn"}, basis="run:1")
    q = kg.add_question("does support load explain the north spike",
                        basis="step-2", raised_by=intent.id)
    h = kg.add_hypothesis("support_calls relates to churn", basis="step-3",
                          from_question=q.id)
    kg.add_adjudication(h.id, {"verdict": "null_established", "reason": "precise null"},
                        basis="step-6")
    kg.add_finding("support load does not explain the north spike",
                   basis="step-9", rests_on=[h.id], answers=[q.id])
    return kg


def test_why_returns_the_chain_from_the_request_to_the_claim(loop):
    """The question this product is most often asked about its own output, and
    until the graph existed the only answer was a transcript."""
    _investigation(loop)
    obs = _run(loop, "query_graph", why="support load does not explain")
    assert "WAS ARRIVED AT" in obs
    assert "why is churn rising in the north" in obs
    # The chain passes THROUGH the question and the hypothesis, not straight
    # from request to answer — that middle is the audit.
    assert "does support load explain the north spike" in obs


def test_why_matches_an_imprecise_quote(loop):
    """A caller quoting a report quotes it loosely."""
    _investigation(loop)
    assert "WAS ARRIVED AT" in _run(loop, "query_graph", why="north spike")


def test_why_on_something_not_in_the_record_says_so(loop):
    """NON-VACUITY, and the honest distinction: "no node carries that wording"
    is not "this claim is unsupported"."""
    _investigation(loop)
    obs = _run(loop, "query_graph", why="revenue grew 40% in Q3")
    assert "Nothing in this investigation's record matches" in obs
    assert "not the finding that it is unsupported" in obs


def test_a_claim_with_no_chain_behind_it_is_reported_as_such(loop):
    """A finding nothing connects to the request is itself worth reporting —
    it is a claim that arrived from nowhere."""
    loop.graphs.knowledge.add_finding("margins are healthy", basis="step-4")
    obs = _run(loop, "query_graph", why="margins are healthy")
    assert "no chain behind it" in obs
