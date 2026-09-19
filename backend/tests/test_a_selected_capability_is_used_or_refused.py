"""A capability the run selected is used, or the record says why it was not.

THE MEASURED SHAPE. A run stated an approach, executed one measurement and
finished. The capability it named was never called and nothing the reader saw
mentioned it.

THE SIGNAL THIS TESTS, AND THE ONE IT REFUSES. Labrynn has exactly one place
where a capability selection is STRUCTURAL: `plan.steps[].action`, which the
planner's schema constrains to the `PLANNABLE` enum. Everything else -- the
answer, a `thought`, an observation -- is prose, and
`test_no_obligation_comes_from_the_answer_text` is the guard that keeps it out.
See BUILD_OBLIGATION.md Part II for the measurement that forces that split.

TWO DOMAINS, NO SHARED VOCABULARY, per the generalization gate:

  * `orchard` -- canopy shade against fruit-lot moisture;
  * `kiln`    -- soak duration against firing-batch warp.

Both invented here. The tool names are necessarily common to both, because the
tools are the thing under test; no other noun is.
"""
from __future__ import annotations

import pytest
from types import SimpleNamespace

from app import store
from app.engines import run_graph
from app.engines.agent_loop import ACTION_SCHEMA, AgentLoop, Step, SYSTEM_RULES
from app.engines.planner import Plan, PlanStep

# --- the two domains -------------------------------------------------------
# `target` and `feature` are the only per-domain values the plans carry, and
# they are carried as `detail` -- free text the harness never parses.
DOMAINS = {
    "orchard": {
        "objective": "Does canopy shade change the moisture of each fruit lot?",
        "dataset": "data/fruit_lots.csv",
        "measured": "canopy_shade against lot_moisture",
        "reported": "which orchard rows carry the driest lots",
    },
    "kiln": {
        "objective": "Does soak duration change the warp of each firing batch?",
        "dataset": "data/firing_batches.csv",
        "measured": "soak_minutes against batch_warp",
        "reported": "which firing batches warped furthest",
    },
}
DOMAIN_IDS = sorted(DOMAINS)


def _loop(domain: str, actions, *, ever_reachable=None) -> AgentLoop:
    """A loop holding a plan, with no model and no workspace behind it."""
    d = DOMAINS[domain]
    plan = Plan(
        objective=d["objective"], approach="measure it, then report it",
        steps=[PlanStep(a, p, detail) for a, p, detail in actions],
    )
    loop = AgentLoop(f"proj-{domain}", plan=plan)
    if ever_reachable is not None:
        loop._ever_reachable = set(ever_reachable)
    return loop


def _step(index: int, tool: str, *, ok: bool = True, error_class=None) -> Step:
    return Step(index, "", tool, {}, "", ok, 0.0, error_class=error_class)


def _abandoned(div):
    return {d["action"]: d for d in div if d["kind"] == "abandoned"}


# ---------------------------------------------------------------------------
# 1. The obligation, and the one reason that is an accusation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_selected_capability_never_called_is_an_unexplained_obligation(domain):
    """Offered, never called, nothing failed. This is the user's rule.

    *Mutant:* drop the reason and every abandonment reads the same, which is
    the state that made the existing record useless -- see test 2 and 3.
    """
    d = DOMAINS[domain]
    loop = _loop(domain, [
        ("profile_dataset", "look first", ""),
        ("rank_signals", "order the candidates", d["measured"]),
    ], ever_reachable={"profile_dataset", "rank_signals", "summarise"})
    loop._mark_plan_step("profile_dataset", 0)

    got = _abandoned(loop.divergence_report([_step(0, "profile_dataset")]))
    assert set(got) == {"rank_signals"}
    assert got["rank_signals"]["reason"] == run_graph.UNEXPLAINED
    assert got["rank_signals"]["planStep"] == 2


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_capability_this_workspace_never_offered_is_not_an_accusation(domain):
    """The harness never opened the route, so the run did not skip anything.

    This is the case the feature exists to get RIGHT. A record that blames a
    run for not calling a tool it was never handed is the circuit-breaker
    failure this project has already paid for once, in a report instead of in
    a block.
    """
    loop = _loop(domain, [
        ("profile_dataset", "look first", ""),
        ("train_model", "fit something", ""),
    ], ever_reachable={"profile_dataset", "summarise"})
    loop._mark_plan_step("profile_dataset", 0)

    got = _abandoned(loop.divergence_report([_step(0, "profile_dataset")]))
    assert got["train_model"]["reason"] == "unreachable"
    assert "never offered" in got["train_model"]["detail"]
    assert "was never executed" not in got["train_model"]["detail"], (
        "the old sentence blames the run for a workspace limitation"
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_capability_tried_and_failed_is_refused_with_its_cause(domain):
    """Attempted and broken is a refusal WITH a reason, not an abandonment."""
    d = DOMAINS[domain]
    loop = _loop(domain, [
        ("profile_dataset", "look first", ""),
        ("test_hypothesis", "test it", d["measured"]),
    ], ever_reachable={"profile_dataset", "test_hypothesis"})
    loop._mark_plan_step("profile_dataset", 0)

    got = _abandoned(loop.divergence_report([
        _step(0, "profile_dataset"),
        _step(1, "test_hypothesis", ok=False, error_class="ValueError"),
    ]))
    assert got["test_hypothesis"]["reason"] == "attempted"
    assert "ValueError" in got["test_hypothesis"]["detail"]


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_no_obligation_is_raised_for_a_capability_the_run_used(domain):
    """THE CASE WHERE AN OBLIGATION IS CORRECTLY NOT RAISED.

    Every planned capability ran. The report is empty, and an empty report is
    the normal outcome -- a feature that fires on a compliant run is a feature
    the next person deletes.
    """
    d = DOMAINS[domain]
    loop = _loop(domain, [
        ("profile_dataset", "look first", ""),
        ("rank_signals", "order the candidates", d["measured"]),
        ("inspect_rows", "read them back", d["reported"]),
    ], ever_reachable={"profile_dataset", "rank_signals", "inspect_rows"})
    for i, tool in enumerate(("profile_dataset", "rank_signals", "inspect_rows")):
        loop._mark_plan_step(tool, i)

    steps = [_step(i, t) for i, t in enumerate(
        ("profile_dataset", "rank_signals", "inspect_rows"))]
    assert _abandoned(loop.divergence_report(steps)) == {}
    assert run_graph._obligations(SimpleNamespace(
        divergence=loop.divergence_report(steps))) == []


# ---------------------------------------------------------------------------
# 2. THE REFUSAL: no obligation is ever inferred from text
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_no_obligation_comes_from_the_answer_text(domain):
    """An answer naming eight tools it never called raises nothing.

    *Mutant:* the obvious implementation -- scan the answer for members of the
    tool enum. Measured on the trace that motivated this feature, that scan
    returns 18 names where one capability was selected, and 8 of the 18 appear
    only under a heading the run itself wrote as "Unavailable / blocked
    paths". It would therefore accuse a run of abandoning exactly the
    capabilities it correctly declined.

    The answer below is that shape. The plan holds one step and the run ran
    it, so the correct report is empty no matter how many tool names the prose
    contains.
    """
    d = DOMAINS[domain]
    named = ["rank_signals", "test_hypothesis", "test_precedence", "screen_leakage",
             "map_relationships", "train_model", "transform_data", "query_graph"]
    answer = (
        f"{d['objective']}\n\nAvailable: " + ", ".join(named[:5])
        + "\nUnavailable / blocked paths: " + ", ".join(named[5:])
        + f"\nFirst capability to use: `{named[0]}`."
    )
    loop = _loop(domain, [("profile_dataset", "look first", "")],
                 ever_reachable=set(ACTION_SCHEMA["properties"]["tool"]["enum"]))
    loop._mark_plan_step("profile_dataset", 0)

    div = loop.divergence_report([_step(0, "profile_dataset")])
    assert _abandoned(div) == {}
    assert run_graph._obligations(
        SimpleNamespace(divergence=div, answer=answer)) == [], (
        "an obligation was derived from prose"
    )


def test_the_reason_reads_no_text_the_model_wrote():
    """A structural guard: the classifier touches `tool`, `ok` and `error_class`.

    *Mutant:* a later builder reaches for `step.thought` or `step.observation`
    because the reason field is right there and the phrasing is usually
    helpful. Both fields are populated here with the name of a planned tool
    that was never called; the verdict must not move.
    """
    loop = _loop("orchard", [
        ("profile_dataset", "look first", ""),
        ("rank_signals", "order the candidates", ""),
    ], ever_reachable={"profile_dataset", "rank_signals"})
    loop._mark_plan_step("profile_dataset", 0)

    noisy = Step(0, "I will use rank_signals next", "profile_dataset", {},
                 "rank_signals is unnecessary here", True, 0.0)
    got = _abandoned(loop.divergence_report([noisy]))
    assert got["rank_signals"]["reason"] == run_graph.UNEXPLAINED, (
        "a thought claiming the capability is unnecessary is not a refusal the "
        "harness can check, and must not discharge the obligation"
    )


# ---------------------------------------------------------------------------
# 3. It reaches the graph, and survives the process
# ---------------------------------------------------------------------------
@pytest.fixture()
def db(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return temp_workspace


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_obligation_survives_the_process_that_recorded_it(db, monkeypatch, domain):
    """Written to SQLite, read back by a fresh reader, unchanged.

    A run that records an obligation and cannot hand it back has not recorded
    anything -- which is the state the measured trace was in: the abandonment
    was computed, written to a workspace file, and read by nobody.
    """
    d = DOMAINS[domain]
    project, run = f"proj-{domain}", f"run-{domain}"
    plan = Plan(objective=d["objective"], approach="a",
                steps=[PlanStep("profile_dataset", "look first"),
                       PlanStep("rank_signals", "order the candidates")])
    run_graph.record_request(run, project, d["objective"], plan=plan)
    run_graph.record_result(run, project, SimpleNamespace(
        answer="an answer that names no tool",
        steps=[_step(0, "profile_dataset")],
        run_status="complete", gate=None, state={},
        divergence=[
            {"kind": "abandoned", "planStep": 2, "action": "rank_signals",
             "purpose": "order the candidates", "reason": run_graph.UNEXPLAINED,
             "detail": "Planned step 2 (rank_signals) was never executed."},
            {"kind": "unplanned", "planStep": None, "action": "profile_dataset",
             "purpose": "", "reason": "unplanned", "detail": "not pre-registered"},
        ],
    ), d["objective"])

    # A fresh process: nothing in memory between the write and the read.
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()

    rows = run_graph.obligations(project, run)
    assert [r["action"] for r in rows] == ["rank_signals"], (
        "an `unplanned` entry is not an obligation: nothing selected it"
    )
    assert rows[0]["reason"] == run_graph.UNEXPLAINED and rows[0]["planStep"] == 2
    assert run_graph.obligations(project, run, unexplained_only=True) == rows


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_run_that_kept_its_plan_records_no_obligation(db, domain):
    """The empty case, through the graph rather than through the report."""
    d = DOMAINS[domain]
    project, run = f"proj-kept-{domain}", f"run-kept-{domain}"
    run_graph.record_request(run, project, d["objective"])
    run_graph.record_result(run, project, SimpleNamespace(
        answer="done", steps=[_step(0, "profile_dataset")],
        run_status="complete", gate=None, state={}, divergence=[],
    ), d["objective"])
    assert run_graph.obligations(project, run) == []


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_an_older_record_with_no_reason_is_not_called_unexplained(db, domain):
    """Absent is not `unexplained`.

    A divergence row written before this feature carries no `reason`.
    Defaulting it manufactures an accusation out of a missing field, which is
    the `evidence_count = -1` mistake this codebase has made twice.
    """
    d = DOMAINS[domain]
    project, run = f"proj-old-{domain}", f"run-old-{domain}"
    run_graph.record_request(run, project, d["objective"])
    run_graph.record_result(run, project, SimpleNamespace(
        answer="done", steps=[], run_status="complete", gate=None, state={},
        divergence=[{"kind": "abandoned", "planStep": 1, "action": "rank_signals",
                     "purpose": "", "detail": "was never executed"}],
    ), d["objective"])

    rows = run_graph.obligations(project, run)
    assert rows[0]["reason"] is None
    assert run_graph.obligations(project, run, unexplained_only=True) == []


# ---------------------------------------------------------------------------
# 4. What it did NOT cost
# ---------------------------------------------------------------------------
def test_the_graph_gained_no_node_kind_and_no_edge_kind():
    """12 and 7, unchanged.

    An obligation nobody discharged is the ABSENCE of an edge. `blocked_by`
    means "what stopped it", and an abandoned plan step did not stop the
    answer -- the answer was written anyway, on less.
    """
    assert len(run_graph.NODE_KINDS) == 12
    assert len(run_graph.EDGE_KINDS) == 7


def test_the_obligation_costs_the_model_nothing():
    """Not one word of this reaches a prompt or a wire schema.

    Headroom under `ALPHA_RUN_CEILING` was 36 tokens when this was built. The
    whole feature is a classifier over facts the process already held, so the
    correct price is zero and this asserts it structurally rather than by a
    token count that would drift with every unrelated edit.
    """
    import json

    wire = json.dumps(ACTION_SCHEMA)
    rules = "\n".join(SYSTEM_RULES)
    for word in ("obligation", "unexplained", "unreachable", "abandonment"):
        assert word not in wire.lower(), f"{word!r} entered the wire schema"
        assert word not in rules.lower(), f"{word!r} entered SYSTEM_RULES"


def test_the_reachable_union_is_populated_by_the_real_prompt_path(db):
    """`_ever_reachable` fills from the set the prompt was actually built from.

    *Mutant:* classify against `_reachable_this_turn`. That set is overwritten
    every turn, so a tool offered at step 0 and gone by the last turn -- the
    workspace changed underneath it -- would be reported as a route the
    harness never opened.
    """
    loop = AgentLoop("proj-reach")
    assert loop._ever_reachable == set()
    loop._next_action("Does canopy shade change fruit-lot moisture?", None, [])
    assert "finish" in loop._ever_reachable, (
        "no turn populated the union, so every planned step would read as "
        "unreachable and the whole report would invert"
    )
