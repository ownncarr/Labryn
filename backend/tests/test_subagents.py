"""Subagents buy context isolation and unbiased grading, or they buy nothing.

Multi-agent systems consume 3 to 10 times the tokens of a single agent, so every
property that justifies the cost has to be mechanically true, not intended:

  * a subagent sees NO parent transcript — otherwise it pays the multiple and
    still fills the window it was supposed to protect;
  * NOTHING it does grounds the parent's claim — not its summary, and not its
    MEASUREMENTS either. The second half is the one that shipped broken: a
    subagent holds the parent's `_execute`, which writes the parent's ledger, so
    a `screen` subagent profiling a file certified the parent's answer at
    confidence 1.0 for a figure that appears in no step of the run. The prose
    denying this was written in five places and enforced in none;
  * what it RAN is on the record — its tool calls build no Step of their own, so
    without the trace an operator sees one "delegate" activity and cannot tell
    whether python executed inside it;
  * the adversary defaults to REFUTED when uncertain — a grader whose silence
    reads as approval is not a grader, and an agent asked to grade its own work
    praises it;
  * its cost lands on the PARENT'S budget — a separate bucket would hide the
    multiple from the only accounting that can stop it;
  * it cannot spawn subagents — it holds the parent's `_execute`, which knows
    how to delegate, so this has to be refused rather than merely not offered.
"""
import inspect

import pytest

from app.engines import subagent
from app.engines.agent_loop import _GROUNDING_TOOLS, ACTION_SCHEMA, AgentLoop

SENTINEL = "PARENT-ONLY-THOUGHT-8f3a2b"
#: A figure that exists nowhere but in a subagent's prose.
SUBAGENT_FIGURE = "0.9911"


class _ScriptedLLM:
    """Replays fixed actions for the parent AND its subagents.

    One object on purpose: the subagent is handed the parent's llm, so every
    prompt either side sends arrives here in order, which is what lets these
    tests assert what a subagent was and was not told.
    """

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []
        self.budgets: list[object] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        self.budgets.append(budget)
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


def _loop(monkeypatch, actions):
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    return AgentLoop("proj-sub", max_steps=12, save_pipeline=False), llm


def _subagent_prompt(llm, name):
    return next(p for p in llm.prompts if f"you are the {name} subagent" in p)


# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------
def test_a_subagent_sees_no_parent_transcript(temp_workspace, monkeypatch):
    loop, llm = _loop(monkeypatch, [
        {"thought": SENTINEL, "tool": "list_files", "pattern": "*.csv"},
        {"thought": "get it screened", "tool": "delegate", "subagent": "screen",
         "objective": "screen churn.csv for leakage"},
        {"thought": "done", "tool": "report", "summary": "nothing to screen", "verdict": "clean"},
        {"thought": "answer", "tool": "finish", "answer": "No answer is possible from what is here."},
    ])

    result = loop.run("what predicts churn?")
    # `ungrounded`, not `finished`, and that is the zero-evidence floor doing its
    # job rather than a break here: this scripted run calls list_files, delegate,
    # report and finish, none of which grounds anything, and a run whose evidence
    # ledger is empty may no longer be filed complete. The answer it gives is an
    # honest non-answer and is still REPORTED — what changed is the status, not
    # whether the run may speak. This test is about transcript isolation; the
    # assertions that carry that are below and are untouched.
    assert result.stopped_reason in ("finished", "ungrounded")
    assert result.answer, "the run was silenced, which is not what the floor does"

    sub = _subagent_prompt(llm, "screen")
    assert SENTINEL not in sub, "the subagent was handed the parent's transcript"
    # Not vacuous: the sentinel IS in the parent's own later prompt, so a leak
    # would have been visible to exactly this assertion.
    assert any(SENTINEL in p for p in llm.prompts if p is not sub)
    # It got what it needs and nothing else: its own objective and the project.
    assert "screen churn.csv for leakage" in sub
    assert "WORKSPACE:" in sub


def test_run_has_no_parameter_that_could_carry_a_transcript(temp_workspace):
    """Structural, not a rule someone has to remember.

    `context` is built by the harness out of facts. If a `history`/`messages`
    parameter ever appears here, the isolation becomes a convention — and a
    convention is what the parent will break the first time a subagent seems
    confused.

    `step_index` is an int travelling the other way — the parent's step number,
    so the subagent's work is stamped with the step that caused it. An int
    cannot carry a transcript, which is exactly why the assertion is on the
    whole parameter SET and not on a list of forbidden names.
    """
    params = set(inspect.signature(subagent.run).parameters)
    assert params == {
        "name", "objective", "project_id", "execute", "llm", "budget", "registry",
        "context", "step_index",
    }


# ---------------------------------------------------------------------------
# A summary is not a measurement
# ---------------------------------------------------------------------------
def test_delegation_is_not_a_grounding_tool(temp_workspace):
    assert "delegate" not in _GROUNDING_TOOLS
    assert "delegate" in ACTION_SCHEMA["properties"]["tool"]["enum"], (
        "if the tool is gone this assertion is vacuous"
    )


def test_a_subagent_summary_cannot_ground_the_parents_answer(temp_workspace, monkeypatch):
    """The two halves meeting: a figure that exists only in a subagent's prose
    must not get through the finish gate."""
    from app.engines.agent_loop import MAX_GATE_REFUSALS

    answer = f"The strongest leak is account_status (AUC {SUBAGENT_FIGURE})."
    loop, llm = _loop(monkeypatch, [
        {"thought": "delegate the screen", "tool": "delegate", "subagent": "screen",
         "objective": "screen for leakage"},
        {"thought": "report", "tool": "report", "verdict": "leakage_found",
         "summary": f"account_status leaks: AUC {SUBAGENT_FIGURE}."},
    ] + [{"thought": "answer", "tool": "finish", "answer": answer}] * (MAX_GATE_REFUSALS + 1))

    result = loop.run("is there leakage?")

    # The step ran, and it entered the ledger as nothing.
    delegate_step = next(s for s in result.steps if s.tool == "delegate")
    assert delegate_step.ok and delegate_step.grounding_kind is None
    # The subagent's figure did reach the model...
    assert SUBAGENT_FIGURE in delegate_step.observation
    # ...and did not certify the parent's answer.
    assert result.stopped_reason == "uncertified"
    assert SUBAGENT_FIGURE in result.stopped_detail


def test_the_observation_says_what_it_is_before_it_says_anything_else(temp_workspace):
    res = subagent.SubagentResult(
        name="adversary", objective="break it", ok=True,
        summary="it holds up", verdict="stands",
    )
    first = res.observation().splitlines()[0]
    assert "SUMMARY" in first and "not a measurement" in first


# ---------------------------------------------------------------------------
# Unbiased grading
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("action,expected", [
    (None, "refuted"),                                              # never reported
    ({"tool": "report", "summary": "looks fine"}, "refuted"),       # no verdict given
    ({"tool": "report", "summary": "x", "verdict": "nonsense"}, "refuted"),  # not in the vocabulary
    ({"tool": "report", "summary": "x", "verdict": "stands"}, "stands"),     # said so explicitly
])
def test_the_adversary_defaults_to_refuted_under_uncertainty(
    temp_workspace, monkeypatch, action, expected
):
    """Only an explicit "stands" clears a finding.

    The last row is what keeps this honest: if every input produced "refuted"
    the assertion would be satisfied by a function that returns a constant.
    """
    llm = _ScriptedLLM([action] if action else [])
    result = subagent.run(
        "adversary", "try to break: tickets predict churn",
        project_id="proj-sub", execute=lambda *a, **k: ("", True, None),
        llm=llm, budget=object(), registry=object(),
    )
    assert result.verdict == expected
    # And an unreported run says so rather than passing off an empty summary as
    # a finding: "the model stopped answering" and "I found nothing" differ.
    assert result.ok is bool(action)
    if not action:
        assert result.detail and not result.summary


def test_the_adversary_is_told_it_may_not_see_the_reasoning(temp_workspace, monkeypatch):
    """The isolation has to be in the prompt too, or the model asks for it."""
    rules = "\n".join(subagent.ADVERSARY.rules)
    assert "NOT given the reasoning" in rules
    assert "Default to REFUTED" in rules


# ---------------------------------------------------------------------------
# Budget
# ---------------------------------------------------------------------------
def test_a_subagent_spends_the_parents_budget(temp_workspace, monkeypatch):
    loop, llm = _loop(monkeypatch, [
        {"thought": "delegate", "tool": "delegate", "subagent": "literature",
         "objective": "what is the accepted definition of churn?"},
        {"thought": "report", "tool": "report", "summary": "definitions vary"},
        {"thought": "answer", "tool": "finish", "answer": "No answer is possible from what is here."},
    ])
    loop.run("define churn")

    # Every call — the parent's and the subagent's — was refused or allowed by
    # the SAME budget object, on the SAME scope. A fresh Budget here (or a
    # turn_scope) would make the subagent's cost invisible to the run.
    assert llm.budgets, "nothing was asked of the model at all"
    assert all(b is loop.budget for b in llm.budgets)
    assert loop.budget.scope == loop.scope == f"proj-sub/{loop.run_id}"


# ---------------------------------------------------------------------------
# Depth and tool bounds
# ---------------------------------------------------------------------------
def test_a_subagent_cannot_spawn_subagents(temp_workspace):
    """It holds the parent's `_execute`, which HAS a delegate branch."""
    calls = []

    def _execute(tool, action, index):
        calls.append(tool)
        return "should never run", True, None

    observation, ok = subagent._dispatch(
        subagent.SCREEN, "delegate", {"subagent": "literature", "objective": "x"},
        project_id="p", execute=_execute, pages={}, claims={}, registry=object(),
    )
    assert not ok and not calls, "the parent's delegate branch was reachable"
    assert "does not spawn subagents" in observation
    # A refusal must say what to do: the tools it CAN use.
    for tool in subagent.SCREEN.tools:
        assert tool in observation


@pytest.mark.parametrize("spec", list(subagent.SPECS.values()), ids=list(subagent.SPECS))
def test_every_spec_is_bounded_and_offers_only_what_it_has(temp_workspace, spec):
    assert "delegate" not in spec.tools
    assert 0 < spec.max_steps <= 10, "a subagent that can run forever is not a saving"
    schema = subagent._schema(spec)
    # The enum is the allow-list plus report, and nothing else.
    assert set(schema["properties"]["tool"]["enum"]) == set(spec.tools) | {"report"}
    # Every declared argument has a schema, and the shared ones are READ from
    # the parent's ACTION_SCHEMA rather than described a second time.
    for key in spec.arg_keys:
        assert key in schema["properties"]
        if key in ACTION_SCHEMA["properties"]:
            assert schema["properties"][key] is ACTION_SCHEMA["properties"][key]


def test_the_prompt_advertises_exactly_the_subagents_that_exist(temp_workspace):
    """The parent's tool list is derived, so it cannot offer a subagent that is
    not there — a control that will refuse must not offer itself."""
    from app.engines.agent_loop import SYSTEM_RULES

    rules = "\n".join(SYSTEM_RULES)
    assert set(ACTION_SCHEMA["properties"]["subagent"]["enum"]) == set(subagent.SPECS)
    for name in subagent.SPECS:
        assert f"    {name} — " in rules


# ---------------------------------------------------------------------------
# Literature returns checked claims, not pages
# ---------------------------------------------------------------------------
def test_literature_returns_checked_claims_and_never_the_unchecked_ones(
    temp_workspace, monkeypatch
):
    """`for_context` is the ONLY admissible route for an external claim into a
    prompt; `list_claims` returns the unchecked and contradicted ones too."""
    from app.engines import knowledge

    checked = [{"claimId": "c1", "text": "churn is measured monthly",
                "verdict": "corroborated", "independentSources": 2}]
    monkeypatch.setattr(knowledge, "for_context", lambda pid, **k: list(checked))
    monkeypatch.setattr(knowledge, "withheld", lambda pid: [{"claimId": "c2"}])
    monkeypatch.setattr(knowledge, "list_claims", _forbidden)

    llm = _ScriptedLLM([{"tool": "report", "summary": "the sources agree on the definition"}])
    result = subagent.run(
        "literature", "how is churn defined?", project_id="proj-sub",
        execute=lambda *a, **k: ("", True, None), llm=llm, budget=object(),
        registry=object(),
    )

    assert result.payload["checkedClaims"] == checked
    # Absence is a real value: 1 claim is being held back and the parent is told
    # so, rather than shown a shorter list that looks complete.
    assert result.payload["withheldCount"] == 1
    assert result.payload["withheldNote"]
    assert "c1" in result.observation()


def _forbidden(*a, **k):
    raise AssertionError(
        "list_claims returns unchecked and contradicted claims; it must never reach a prompt"
    )


def test_a_page_is_not_a_claim(temp_workspace, monkeypatch):
    """`record_claim` goes through `knowledge`, which refuses a quote the page
    does not contain. A fabricated citation survives review; no citation does not."""
    from app.engines import knowledge

    page = {"url": "https://example.org/a", "finalUrl": "https://example.org/a",
            "sha256": "abc", "text": "churn is measured monthly", "title": "t"}
    observation, ok = subagent._dispatch(
        subagent.LITERATURE, "record_claim",
        {"url": page["url"], "text": "churn is annual", "quote": "churn is measured annually"},
        project_id="proj-sub", execute=lambda *a, **k: ("", True, None),
        pages={page["url"]: page}, claims={}, registry=object(),
    )
    assert not ok
    assert "does not appear" in observation
    assert isinstance(knowledge.ClaimRefused("x"), ValueError)


def _csv(project_id: str, n: int = 200) -> str:
    """A real dataset inside the project workspace.

    `profile_dataset` has to actually measure something here, or the tests below
    prove nothing about what a measurement does to the parent's ledger.
    """
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(3)
    tickets = rng.poisson(3, n)
    pd.DataFrame({
        "tickets": tickets,
        "churn": 0.3 * tickets + rng.normal(0, 1, n),
    }).to_csv(wt.project_root(project_id) / "churn.csv", index=False)
    return "churn.csv"


def test_a_subagents_measurement_does_not_enter_the_parents_ledger(
    temp_workspace, monkeypatch
):
    """The half the prose asserted and the code did not do.

    A subagent holds the parent's `_execute`, and `_execute` writes
    `self.ledger` directly. Shared, a `screen` subagent profiling churn.csv took
    the parent's ledger from 0 entries to 1 while `result.steps` held a single
    `delegate`, and the parent then finished "the dataset has 200 rows" with
    gate {safe: True, certifiable: True, confidence: 1.0} — a figure measured in
    no step, no SSE event and no persisted run state, certified.

    The earlier version of this test scripted a subagent that called NO tool, so
    it only ever exercised the prose path and was blind to this by construction.
    """
    from app.engines.agent_loop import MAX_GATE_REFUSALS

    answer = "The dataset has 200 rows and the churn column is present."
    loop, llm = _loop(monkeypatch, [
        {"thought": "screen it", "tool": "delegate", "subagent": "screen",
         "objective": "screen churn.csv for leakage"},
        # The subagent MEASURES. This is the input the old test never supplied.
        {"thought": "profile it", "tool": "profile_dataset", "path": "churn.csv"},
        {"thought": "report", "tool": "report", "verdict": "clean",
         "summary": "200 rows, churn present, nothing quarantined."},
    ] + [{"thought": "answer", "tool": "finish", "answer": answer}] * (MAX_GATE_REFUSALS + 1))
    _csv("proj-sub")

    result = loop.run("is churn.csv clean?")

    # Not vacuous: the measurement really happened, inside the delegation.
    delegate_step = next(s for s in result.steps if s.tool == "delegate")
    assert "profile_dataset" in delegate_step.observation
    assert "FAILED" not in delegate_step.observation
    # And this run's evidence ledger is still empty, so the figure is uncertified.
    assert loop.ledger.items == []
    assert delegate_step.grounding_kind is None
    assert result.stopped_reason == "uncertified"
    assert "200" in (result.stopped_detail or "")


def test_a_subagent_does_not_move_the_parents_pre_registration_verdict(
    temp_workspace, monkeypatch
):
    """Two runs that differ only by a delegation must report the same verdict.

    `_dispatch` passed a hardcoded 0 as the step index, so
    `first_test_step.setdefault(feature, 0)` froze the feature's first test at
    step 0 and `registered_at_step < first_tested_at_step` (0 < 0) was False: a
    hypothesis registered before every parent test came back NOT pre-registered,
    with `firstTestedAtStep=0` naming a step at which nothing was tested.
    """
    register = {"thought": "predict first", "tool": "record_hypothesis",
                "hypothesis": "tickets predict churn", "falsifier": "p >= 0.05",
                "feature": "tickets", "target": "churn"}
    test = {"thought": "test it", "tool": "test_hypothesis",
            "path": "churn.csv", "feature": "tickets", "target": "churn"}
    finish = {"thought": "done", "tool": "finish",
              "answer": "I could not determine anything further from the available data."}

    def _run(actions):
        loop, _llm = _loop(monkeypatch, actions)
        _csv("proj-sub")
        return loop.run("do tickets predict churn?")

    plain = _run([register, test, finish])
    # Same run, with one delegation in the middle whose subagent re-measures the
    # SAME feature — the adversary's whole job.
    delegated = _run([
        register,
        {"thought": "grade it", "tool": "delegate", "subagent": "adversary",
         "objective": "try to break: tickets predict churn"},
        dict(test, thought="re-measure inside the subagent"),
        {"thought": "report", "tool": "report", "verdict": "stands",
         "summary": "I could not break it."},
        test,
        finish,
    ])

    entry = next(e for e in plain.pre_registration if e["feature"] == "tickets")
    assert entry["preRegistered"] is True and entry["firstTestedAtStep"] == 1
    with_sub = next(e for e in delegated.pre_registration if e["feature"] == "tickets")
    assert with_sub["preRegistered"] is True, "a delegation unregistered the hypothesis"
    assert with_sub["firstTestedAtStep"] == 2, "the subagent's test was counted as the parent's"
    # The subagent's p-value is not in the parent's denominator either — but it
    # was spent, so it is DECLARED rather than dropped: absence is a real value.
    assert len(delegated.uncounted_tests) == 1
    declared = delegated.uncounted_tests[0]
    assert declared["source"] == "subagent:adversary"
    assert declared["step"] == 1 and declared["counted_in_denominator"] is False


def test_the_delegate_step_records_what_the_subagent_ran(temp_workspace, monkeypatch):
    """A subagent's tool calls build no Step, so the delegation's own step is the
    only place an operator can see them.

    Without this the live stream showed one `delegate` activity for a subagent
    that had run python in the project sandbox. The trace is tool names and
    outcomes, never code and never a transcript — `client_step` would strip the
    code anyway, and the rule is that generated code never reaches a reader.
    """
    loop, _llm = _loop(monkeypatch, [
        {"thought": "screen it", "tool": "delegate", "subagent": "screen",
         "objective": "screen churn.csv for leakage"},
        {"thought": "profile it", "tool": "profile_dataset", "path": "churn.csv"},
        {"thought": "and again", "tool": "profile_dataset", "path": "nope.csv"},
        {"thought": "report", "tool": "report", "verdict": "clean", "summary": "fine"},
        {"thought": "answer", "tool": "finish", "answer": "No answer is possible from what is here."},
    ])
    _csv("proj-sub")

    result = loop.run("is churn.csv clean?")
    observation = next(s for s in result.steps if s.tool == "delegate").observation

    assert "WHAT IT RAN" in observation
    assert "[1] profile_dataset — ok" in observation
    # The failure is on the record as a failure, not smoothed into the summary.
    assert "[2] profile_dataset — FAILED" in observation


def test_a_subagent_that_ran_nothing_says_so(temp_workspace):
    """An unread list and an empty list must not look the same.

    A subagent that reported immediately and one that ran six tools produced
    byte-identical observations, so "it measured nothing" was indistinguishable
    from "its measurements are not shown".
    """
    res = subagent.SubagentResult(
        name="adversary", objective="break it", ok=True, summary="it holds up",
        verdict="stands",
    )
    assert "no tool at all" in res.observation()
    ran = subagent.SubagentResult(
        name="adversary", objective="break it", ok=True, summary="it holds up",
        verdict="stands", trace=["  [1] test_hypothesis — ok (0.10s): TEST"],
    )
    assert "no tool at all" not in ran.observation()
    assert "test_hypothesis" in ran.observation()


# ---------------------------------------------------------------------------
# A delegation that runs nothing is a failed step
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("action,expect", [
    ({"subagent": "literature_review", "objective": "read the papers"}, "No subagent named"),
    ({"objective": "read the papers"}, "No subagent named"),
    ({"subagent": "adversary"}, "needs 'objective'"),
    ({"subagent": "adversary", "objective": "   "}, "needs 'objective'"),
])
def test_a_delegation_that_runs_nothing_is_not_a_successful_step(
    temp_workspace, monkeypatch, action, expect
):
    """`web_search`/`read_page` return InvalidArguments for the equivalent.

    delegate returned ok=True with the refusal as its observation, so a typo'd
    name recorded a tool that succeeded and `_mark_plan_step` ticked off the
    planned step behind it. An empty objective is the same defect with worse
    consequences: the subagent is DENIED the transcript, so the objective is its
    only input, and an adversary run with a blank one came back 'stands' — an
    empty grader clearing a finding.
    """
    loop, _llm = _loop(monkeypatch, [])
    observation, ok, error_class = loop._execute("delegate", dict(action, tool="delegate"), 3)

    assert not ok and error_class == "InvalidArguments"
    assert expect in observation
    # A refusal must say what to do: either the names that DO exist, or what
    # the missing argument has to contain.
    assert "read what they are for" in observation or "name the file" in observation


def test_a_valid_delegation_is_still_a_successful_step(temp_workspace, monkeypatch):
    """Guard on the guard above: the refusals are about ARGUMENTS, not about
    delegation. A subagent that runs and does not report is ok=True — 'refuted'
    is a real answer, and a grader's silence must not read as a broken tool."""
    loop, _llm = _loop(monkeypatch, [])  # the script is empty: the subagent cannot report
    observation, ok, error_class = loop._execute(
        "delegate", {"subagent": "adversary", "objective": "break it"}, 3
    )
    assert ok and error_class is None
    assert "DID NOT REPORT" in observation and "VERDICT: refuted" in observation


def test_every_spec_tool_is_a_real_tool_of_the_parent_loop(temp_workspace):
    """The `train_model` bug's shape, in the name set the tripwire missed.

    `SPECS[*].tools` re-lists parent tool names. Rename or drop one and SCREEN
    keeps offering it in its schema AND instructing its use in its rules;
    `_dispatch`'s allow-list admits it; `_execute` falls through to
    "Unknown tool" for all 8 steps, burning the parent's budget for no report.

    `record_claim` is the one legitimate exception and is named here rather than
    skipped by a rule, because a rule would silently cover the next one too.
    """
    enum = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    handled_locally = {"record_claim"}
    for spec in subagent.SPECS.values():
        for tool in spec.tools:
            if tool in handled_locally:
                continue
            assert tool in enum, f"{spec.name} offers {tool!r}, which the loop does not have"
