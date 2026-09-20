"""The harness computes the next capability from state, and never forbids it.

WAVE 3 ITEM 4. The ask is "before each turn, compute the best next capability
from state; if a selected capability exists, constrain the next action or
require a refusal."

THIS FILE IS MOSTLY ABOUT THE SECOND HALF, because measurement settles it.
On the 85-run run-graph corpus the routed capability is NOT the tool the run
calls next on 49.7% of the turns a route is live (BUILD_ROUTER Part II). A
router that narrowed the enum to its own choice would therefore have overruled
the run on roughly half the turns it fired, and this project has already
shipped a circuit breaker that blocked a CORRECT call and turned a recoverable
argument bug into permanent loss of a tool. So the route CONSTRAINS NOTHING:
it is recorded, it gives an abandonment a reason, and it is named once on a
turn that had already failed.

WHAT IT REFUSES TO READ. No answer, no `thought`, no observation. The only
forward selection this system has in a closed vocabulary is
`plan.steps[].action`; BUILD_OBLIGATION Part II is the measurement of what a
prose-derived one does (18 selections where there was 1, 8 of them under the
run's own "Unavailable / blocked paths" heading).

TWO DOMAINS, NO SHARED VOCABULARY, per the generalization gate:

  * `aviary`  -- perch height against nest-box fledging;
  * `foundry` -- tap temperature against pour-ladle slag.

Both invented here. The tool names are necessarily common to both, because the
tools are the thing under test; no other noun is.
"""
from __future__ import annotations

import json

import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA,
    SYSTEM_RULES,
    AgentLoop,
    Step,
    compressed_action_schema,
    compressed_rules,
)
from app.engines.antihallucination import Evidence, EvidenceKind
from app.engines.planner import Plan, PlanStep

# --- the two domains -------------------------------------------------------
DOMAINS = {
    "aviary": {
        "objective": "Does perch height change how many chicks fledge per nest box?",
        "dataset": "data/nest_boxes.csv",
        "measured": "perch_height against fledged_count",
    },
    "foundry": {
        "objective": "Does tap temperature change the slag weight of each pour ladle?",
        "dataset": "data/pour_ladles.csv",
        "measured": "tap_celsius against slag_kg",
    },
}
DOMAIN_IDS = sorted(DOMAINS)

#: Every tool the router is ever offered in this file, so no test depends on
#: what a real workspace happens to afford.
WIDE = {"profile_dataset", "rank_signals", "test_hypothesis", "inspect_rows",
        "run_python", "summarise", "finish"}


def _loop(domain: str, actions, **kw) -> AgentLoop:
    d = DOMAINS[domain]
    plan = Plan(
        objective=d["objective"], approach="measure it, then report it",
        steps=[PlanStep(a, p, detail) for a, p, detail in actions],
    )
    return AgentLoop(f"proj-route-{domain}", plan=plan, **kw)


def _step(index: int, tool: str, *, ok: bool = True, error_class=None) -> Step:
    return Step(index, "", tool, {}, "", ok, 0.0, error_class=error_class)


def _plan_of(domain: str):
    d = DOMAINS[domain]
    return [
        ("profile_dataset", "look at the columns first", ""),
        ("rank_signals", "order the candidates", d["measured"]),
        ("test_hypothesis", "test the leader", d["measured"]),
    ]


def _abandoned(div):
    return {d["action"]: d for d in div if d["kind"] == "abandoned"}


# ===========================================================================
# 1. THE ROUTE: computed from state, from the plan, and from nothing else
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_route_is_the_first_pending_plan_step_that_is_reachable(domain):
    """The plan is the only closed-vocabulary forward selection there is.

    *Mutant:* return the LAST pending step and the router points past the work
    the run has not done yet.
    """
    loop = _loop(domain, _plan_of(domain))
    assert loop._route(WIDE, [])["action"] == "profile_dataset"

    loop._mark_plan_step("profile_dataset", 0)
    route = loop._route(WIDE, [_step(0, "profile_dataset")])
    assert route["action"] == "rank_signals"
    assert route["planStep"] == 2, "the plan's own numbering, not re-derived"
    assert route["source"] == "plan"
    assert route["purpose"] == "order the candidates", (
        "the plan's row travels, so nothing downstream re-derives the purpose "
        "from the action name"
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_run_with_no_plan_is_routed_by_state_and_only_to_its_precondition(domain):
    """REWRITTEN BY WAVE 4 ITEM 5, and the disagreement is recorded rather than
    quietly resolved.

    This was `test_a_run_with_no_plan_is_routed_nowhere`, and its docstring
    named the change that replaced it AS ITS OWN MUTANT: *"fall back to 'the
    first grounding tool' and the router invents a selection the run never made
    -- which is the prose detector with a different face."* The user's Wave 4
    item 5 asks for exactly that fallback, so the specification moved and this
    test moved with it. What the old objection got right is kept:

    * NOT PROSE. `_bootstrap_route` reads `ledger.has_grounding` and the turn's
      `reachable` set -- the same two facts `_next_action` already narrows the
      prompt and the wire schema on -- and no answer, thought or observation.
      `test_no_route_comes_from_the_answer_text` below holds that line.
    * NOT A SELECTION THE RUN MADE. `routeLog` records what the HARNESS offered,
      `source` is `"bootstrap"` so the two populations can be told apart by a
      later measurement, and nothing binds: no enum narrowed, no call blocked,
      no finish withheld.
    * IT STOPS AT THE PRECONDITION. Once the run has grounded evidence the
      bootstrap has nothing to say, because with no plan there is nothing to
      sequence against -- which is where inventing a selection would start.

    `tests/test_a_conclusion_reaches_a_reader.py` is the full treatment.
    """
    loop = AgentLoop(f"proj-route-{domain}-noplan")
    route = loop._route(WIDE, [])
    assert route is not None, "a planless run was switched off rather than judged"
    assert route["source"] == "bootstrap" and route["planStep"] is None
    assert route["action"] == "profile_dataset"
    assert loop.divergence_report([]) == []

    loop.ledger.add(Evidence(EvidenceKind.DATASET_PROFILE, "col: 40 rows", "step-0"))
    assert loop._route(WIDE, []) is None, (
        "the bootstrap kept talking after the state goal it exists for was met"
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_capability_this_turn_does_not_offer_is_not_a_route(domain):
    """Reachability is asked of THIS turn, not of the run's union.

    A tool offered at step 0 and gone at step 9 -- the workspace changed
    underneath it -- is not somewhere the model can go at step 9, and a router
    that says otherwise sends a run at a door that is shut.
    """
    loop = _loop(domain, _plan_of(domain))
    loop._mark_plan_step("profile_dataset", 0)
    narrow = WIDE - {"rank_signals"}
    assert loop._route(narrow, [_step(0, "profile_dataset")])["action"] == "test_hypothesis"


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_capability_that_already_failed_is_not_routed_at_again(domain):
    """A failed call belongs to `recovery`, which holds the attempt and cause.

    *Mutant:* drop the `failed` filter and the router re-offers the tool the
    run has just been refused for, once per turn, for the rest of the run.
    """
    loop = _loop(domain, _plan_of(domain))
    loop._mark_plan_step("profile_dataset", 0)
    steps = [_step(0, "profile_dataset"),
             _step(1, "rank_signals", ok=False, error_class="InvalidArguments")]
    assert loop._route(WIDE, steps)["action"] == "test_hypothesis"


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_router_does_not_nag(domain):
    """A route the model went past once is retired. MEASURED, not preferred.

    85 runs / 301 turns: re-offering costs hit rate (42.9% against 50.3%) and
    leaves 99 abandonments unexplained instead of 75. Patience 2 and 3 were
    measured too and both are worse than 1 on every axis.
    """
    loop = _loop(domain, _plan_of(domain))
    loop.route = loop._route(WIDE, [])
    assert loop.route["action"] == "profile_dataset"

    loop._note_route_departure("run_python")
    assert loop._route(WIDE, [])["action"] == "rank_signals", (
        "the same route offered twice is a router repeating itself at a model "
        "that has already answered it"
    )


# ===========================================================================
# 2. THE DEPARTURE, AND THE REASON IT BUYS
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_taking_the_route_records_no_departure(domain):
    """A compliant turn is silent. A feature that fires on compliance is
    deleted by the next person it annoys."""
    loop = _loop(domain, _plan_of(domain))
    loop.route = loop._route(WIDE, [])
    loop._note_route_departure("profile_dataset")
    assert loop._route_passed == {}


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_departure_records_the_turn_count_and_what_was_taken_instead(domain):
    loop = _loop(domain, _plan_of(domain))
    loop.route = loop._route(WIDE, [])
    loop._note_route_departure("run_python")
    loop._note_route_departure("run_python")
    loop._note_route_departure("inspect_rows")

    passed = loop._route_passed["profile_dataset"]
    assert passed["turns"] == 3
    assert passed["taken"] == ["run_python", "inspect_rows"], "in order, deduped"
    assert passed["planStep"] == 1


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_routed_capability_the_run_went_past_is_declined_not_unexplained(domain):
    """The verdict this whole build exists to produce.

    "was never executed" is an accusation with no author. "the harness routed
    to it on N turns and the run chose X instead" is a decision, and it is made
    of two facts the process already had.
    """
    loop = _loop(domain, _plan_of(domain))
    loop._ever_reachable = set(WIDE)
    loop.route = loop._route(WIDE, [])
    loop._note_route_departure("run_python")
    loop._mark_plan_step("run_python", 0)  # no plan step names it; a no-op

    got = _abandoned(loop.divergence_report([_step(0, "run_python")]))
    row = got["profile_dataset"]
    assert row["reason"] == "declined"
    assert "routed to it on 1 turn(s)" in row["detail"]
    assert "run_python" in row["detail"]
    assert "was never executed" not in row["detail"], (
        "the unexplained sentence is byte-identical downstream matching; a "
        "declined row must not borrow it"
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_capability_that_was_never_routed_to_stays_unexplained(domain):
    """The honest residue, and it is why `declined` is not the default.

    Only one capability is ever routed at a time. A later plan step that was
    reachable but never offered was not passed over by anybody, and the router
    does not accuse what it did not offer.
    """
    loop = _loop(domain, _plan_of(domain))
    loop._ever_reachable = set(WIDE)
    loop.route = loop._route(WIDE, [])
    loop._note_route_departure("run_python")

    got = _abandoned(loop.divergence_report([_step(0, "run_python")]))
    assert got["profile_dataset"]["reason"] == "declined"
    assert got["rank_signals"]["reason"] == "unexplained"
    assert got["test_hypothesis"]["reason"] == "unexplained"


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_unreachable_and_attempted_still_outrank_declined(domain):
    """A cause on the record beats an inference from the router.

    *Mutant:* put the `declined` branch first and a tool that was routed once
    and then CRASHED is reported as a choice rather than as a failure.
    """
    loop = _loop(domain, [
        ("profile_dataset", "look first", ""),
        ("rank_signals", "order them", ""),
        ("train_model", "fit something", ""),
    ])
    loop._ever_reachable = {"profile_dataset", "rank_signals", "summarise"}
    loop.route = {"action": "rank_signals", "source": "plan",
                  "planStep": 2, "purpose": "order them"}
    loop._note_route_departure("run_python")
    loop.route = {"action": "train_model", "source": "plan",
                  "planStep": 3, "purpose": "fit something"}
    loop._note_route_departure("run_python")

    steps = [_step(0, "run_python"),
             _step(1, "rank_signals", ok=False, error_class="InvalidArguments")]
    got = _abandoned(loop.divergence_report(steps))
    assert got["rank_signals"]["reason"] == "attempted"
    assert got["train_model"]["reason"] == "unreachable"


# ===========================================================================
# 3. THE CONSTRAINT THAT IS NOT ONE
# ===========================================================================
def test_the_router_puts_no_vocabulary_of_its_own_in_front_of_the_model():
    """The rules and the wire schema hold none of this build's words.

    A GENERAL NOUN IS NOT BANNED HERE, and that is deliberate: `transform_data`
    already describes "the entire route from ... to a grounded number", and a
    guard that fires on correct prose is deleted by the next person it annoys
    (Gate 1's own reasoning). What is banned is the vocabulary this build
    invented.
    """
    reach = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    blob = json.dumps(compressed_action_schema(reach)) + "\n".join(compressed_rules(reach))
    blob += "\n".join(SYSTEM_RULES) if isinstance(SYSTEM_RULES, (list, tuple)) else str(SYSTEM_RULES)
    for word in ("STILL OPEN", "declined", "routed to it on"):
        assert word not in blob, (
            f"'{word}' reached the model. The router is a harness fact; a "
            "seventh sentence of standing advice about the plan is the pattern "
            "this codebase has measured failing six times."
        )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_prompt_is_byte_identical_with_a_route_and_without_one(
        domain, workspace, monkeypatch):
    """Measured by EXECUTION on the same loop, with the router silenced.

    This is the "constrain nothing" half, and it is the half measurement
    forces: on 85 runs the route is not the tool the run calls next on 49.7% of
    the turns it fires. Narrowing `reachable` to it would have overruled the
    run on half of them, so `reachable` is not narrowed, the schema is not
    narrowed, and the prompt does not grow by a byte. That is also why
    `PREAMBLE_WINDOW_SHARE` is NOT raised: asking the model for the refusal
    instead priced at +644 to +1,225 always-paid tokens, because `_as_union`
    repeats a top-level property on all 31 branches.
    """
    from app import store
    from app.engines.llm import CompletionResult

    d = DOMAINS[domain]

    def _prompt_with(routing: bool) -> tuple[str, str]:
        monkeypatch.setattr(store, "_INITIALISED", False)
        # A FRESH PROJECT EACH TIME. The first run leaves `evidence.labrynn`
        # and `findings.labrynn` beside the data, and the workspace block
        # renders them -- so reusing the project compares run 1's prompt with
        # run 2's workspace, and the diff is the artifacts, not the route.
        pid = workspace(domain, "-routed" if routing else "-silent")
        plan = Plan(objective=d["objective"], approach="measure it",
                    steps=[PlanStep("profile_dataset", "look at the columns", "")])
        loop = AgentLoop(pid, dataset_path=d["dataset"], plan=plan,
                         save_pipeline=False, max_steps=1)
        if not routing:
            loop._route = lambda *a, **k: None
        seen: dict = {}

        class _Capture:
            def complete(self, prompt, schema=None, **k):
                seen.setdefault("stable", "\n\n".join(prompt.stable))
                seen.setdefault("volatile", prompt.volatile_text())
                seen.setdefault("schema", json.dumps(schema, sort_keys=True))
                return CompletionResult(ok=True, source="model",
                                        data={"thought": "", "tool": "finish",
                                              "answer": "none"})

        loop.llm = _Capture()
        loop.run(d["objective"], dataset_path=d["dataset"])
        assert seen, "the capture never saw a prompt"
        return seen["stable"] + seen["volatile"], seen["schema"]

    routed_prompt, routed_schema = _prompt_with(True)
    silent_prompt, silent_schema = _prompt_with(False)

    assert routed_prompt == silent_prompt, (
        "the route reached the prompt. Longer prompt + no smarter harness is "
        "the charter's reject."
    )
    assert routed_schema == silent_schema, (
        "the route narrowed the wire schema. A wrong route would then be a "
        "killed run, and it is wrong on 49.7% of the turns it fires."
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_no_route_comes_from_the_answer_text(domain):
    """An answer naming every tool it never called routes the run nowhere.

    The guard that keeps the prose detector out. BUILD_OBLIGATION Part II
    measured it at 1-in-18 precision, with the false positives landing on the
    capabilities the run correctly declined.
    """
    loop = AgentLoop(f"proj-route-{domain}-prose")
    answer = ("I considered rank_signals, test_hypothesis, screen_leakage and "
              "inspect_rows.\n\nUnavailable / blocked paths: train_model, "
              "fetch_source, reproduce, publish_signal.")
    loop.answer_text = answer  # nothing reads it; that is the point
    # The planless bootstrap now answers here (Wave 4 item 5), so "is None" no
    # longer states this guard. The guard is that the route is the one STATE
    # names -- unchanged by the prose sitting beside it -- and that not one of
    # the eight tool names in that text moved it.
    assert loop._route(WIDE, [])["action"] == "profile_dataset"
    assert loop.answer_text == answer  # untouched, and unread
    assert loop._route_passed == {}


# ===========================================================================
# 4. WHERE THE ROUTE REACHES THE MODEL: ONE FAILED TURN, AND NOWHERE ELSE
# ===========================================================================
class _Scripted:
    """Answers with fixed actions, then finishes."""

    def __init__(self, actions):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, **k):
        from app.engines.llm import CompletionResult

        if self._actions:
            return CompletionResult(ok=True, source="model", data=self._actions.pop(0))
        return CompletionResult(ok=True, source="model",
                                data={"thought": "done", "tool": "finish",
                                      "answer": "nothing was measured"})


@pytest.fixture()
def workspace(temp_workspace, request):
    """A project holding one small CSV, per domain."""
    def _make(domain: str, suffix: str = "") -> str:
        pid = f"proj-route-live-{domain}{suffix}"
        data = temp_workspace / pid / "data"
        data.mkdir(parents=True, exist_ok=True)
        name = DOMAINS[domain]["dataset"].split("/")[-1]
        rows = ["a,b"] + [f"{i},{i % 3}" for i in range(40)]
        (data / name).write_text("\n".join(rows), encoding="utf-8")
        return pid
    return _make


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_failed_step_is_told_the_route_is_open(domain, workspace, monkeypatch):
    """Driven through the REAL `run()`, not by setting the attribute.

    MEASURED, BUILD_EVAL Finding 4: a run spent 8 steps repeating one call
    against a filename that was not there while its plan's own first step was
    reachable on every one of those turns. The note is appended only to a step
    that had already failed, so it costs nothing on the turns that work.
    """
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    pid = workspace(domain)
    d = DOMAINS[domain]
    plan = Plan(objective=d["objective"], approach="measure it",
                steps=[PlanStep("profile_dataset", "look at the columns", "")])
    loop = AgentLoop(pid, dataset_path=d["dataset"], plan=plan,
                     save_pipeline=False, max_steps=3)
    loop.llm = _Scripted([
        {"thought": "guessing", "tool": "read_file",
         "path": "data/last_month_" + d["dataset"].split("/")[-1]},
    ])
    result = loop.run(d["objective"], dataset_path=d["dataset"])

    failed = [s for s in result.steps if not s.ok]
    assert failed, "the scripted first action has to fail for this to mean anything"
    assert "STILL OPEN: planned step 1 (profile_dataset)" in failed[0].observation
    assert "look at the columns" in failed[0].observation


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_successful_step_is_told_nothing(domain, workspace, monkeypatch):
    """The note is reserved for the turn that had already failed."""
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    pid = workspace(domain)
    d = DOMAINS[domain]
    plan = Plan(objective=d["objective"], approach="measure it",
                steps=[PlanStep("profile_dataset", "look at the columns", ""),
                       PlanStep("rank_signals", "order them", "")])
    loop = AgentLoop(pid, dataset_path=d["dataset"], plan=plan,
                     save_pipeline=False, max_steps=3)
    loop.llm = _Scripted([
        {"thought": "profiling", "tool": "profile_dataset", "path": d["dataset"]},
    ])
    result = loop.run(d["objective"], dataset_path=d["dataset"])

    ok_steps = [s for s in result.steps if s.ok]
    assert ok_steps, "the scripted profile has to succeed for this to mean anything"
    assert "STILL OPEN" not in ok_steps[0].observation


# ===========================================================================
# 5. THE RECORD THE RUN CARRIES OUT
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_route_log_is_written_by_the_real_prompt_path(domain, workspace, monkeypatch):
    """`_route` is called where `reachable` is final, so the log is what the
    turn actually offered.

    Driven through `run()` for the same reason the reachable union is: setting
    the attribute proves the reader, never the writer.
    """
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    pid = workspace(domain)
    d = DOMAINS[domain]
    plan = Plan(objective=d["objective"], approach="measure it",
                steps=[PlanStep("profile_dataset", "look at the columns", "")])
    loop = AgentLoop(pid, dataset_path=d["dataset"], plan=plan,
                     save_pipeline=False, max_steps=2)
    loop.llm = _Scripted([])
    result = loop.run(d["objective"], dataset_path=d["dataset"])

    assert result.route_log, "a run with a pending reachable plan step was routed nowhere"
    first = result.route_log[0]
    assert first["action"] == "profile_dataset"
    assert first["turn"] == 0
    assert first["source"] == "plan"


def test_the_route_log_is_empty_when_state_determines_no_route():
    """Empty is a real answer and is not the same as "not recorded"."""
    loop = AgentLoop("proj-route-empty")
    assert loop._route_log == []
    assert loop.route is None


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_run_record_carries_the_route_log(domain):
    """`to_dict` is the API's copy; a field the loop keeps to itself is a
    field the product does not have."""
    from app.engines.agent_loop import LoopResult

    result = LoopResult()
    result.route_log = [{"action": "rank_signals", "source": "plan",
                         "planStep": 2, "purpose": "", "turn": 3}]
    assert result.to_dict()["routeLog"] == result.route_log


# ===========================================================================
# 6. THE ORDERING DEFECT THIS PASS FIXED, VERIFIED BY EXECUTION
#
# `save_run_graph` writes a node's `attrs` ONCE, by the first observation, and
# `record_agent_step` was called ~200 lines before `step.grounding_kind` was
# assigned. So every agent run's graph said it grounded nothing while the
# run's own `steps` row said otherwise. The comment above `on_step` had
# claimed "the streamed and PERSISTED copies" carry the same verdict for as
# long as the ordering has been wrong -- Standing Order 2, again.
#
# Read back out of the store rather than off the object in memory, because the
# object was never the thing that was wrong.
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_grounded_step_reaches_the_graph_carrying_its_evidence(
        domain, workspace, monkeypatch):
    from app import store
    monkeypatch.setattr(store, "_INITIALISED", False)
    pid = workspace(domain, "-evidence")
    d = DOMAINS[domain]
    loop = AgentLoop(pid, dataset_path=d["dataset"], save_pipeline=False, max_steps=2)
    loop.llm = _Scripted([
        {"thought": "profiling", "tool": "profile_dataset", "path": d["dataset"]},
    ])
    result = loop.run(d["objective"], dataset_path=d["dataset"])

    profiled = [s for s in result.steps if s.tool == "profile_dataset" and s.ok]
    assert profiled, "the scripted profile has to succeed for this to mean anything"
    assert profiled[0].grounding_kind, "the in-memory step has no verdict either"

    # OUT OF SQLITE, not off the object in memory: the object was never the
    # thing that was wrong.
    graph = store.load_run_graph(pid, loop.run_id)
    node = next(n for n in graph.nodes
                if n.kind == "tool_call" and n.attrs.get("tool") == "profile_dataset")
    assert node.attrs.get("evidence") == profiled[0].grounding_kind, (
        "the persisted node and the step disagree about what this step "
        f"grounded: node={node.attrs.get('evidence')!r} "
        f"step={profiled[0].grounding_kind!r}"
    )
