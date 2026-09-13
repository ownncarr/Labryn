"""A run must never spend its last token on a step and have none left to answer.

MEASURED on an alpha run of 28 professional tasks against the live backend.
Every single run ended `stoppedReason=budget_exhausted`, `runStatus=failed`,
`answer=None`, zero findings, after 5-6 steps. On the Simpson's-paradox dataset
the harness had ALREADY measured the reversal correctly — crude coefficient
-5.804, sign flipping once conditioned on district — and the run then hit the
ceiling and reported itself as a failure with nothing to show. The analysis was
right and the deliverable was thrown away.

Three defects, three groups of tests here:

  1. THE CEILINGS WERE WRONG. `max_calls = max_steps + 4` assumes ~1 model call
     per step. Measured: 16 calls bought 5 steps — 3.2 calls per step — so
     maxSteps=10 delivered five. And `max_total_tokens` was a literal inside
     `AgentLoop.__init__` with no field on `StartAgentRunRequest`, so no user
     could raise the wall they had just hit.
  2. THERE WAS NO RESERVE. The loop spent right up to the ceiling and the
     answer was the thing that did not fit.
  3. RUNNING OUT WAS REPORTED AS FAILING. A run that measured a genuine effect
     and ran out of room has produced work; calling it failed destroys it.

And one rule that is not about budget at all: nothing that PERSISTS may be
created without consent. Measured: 30 of the 31 pipelines in the store were
auto-created from run objectives, exactly one was designed by a user.
"""
import math

import pytest

from app.engines import agent_loop
from app.engines.agent_loop import (
    FINISH_CALLS,
    MEASURED_CALLS_PER_STEP,
    PARTIAL_REASONS,
    STOP_REASONS,
    AgentLoop,
)
from app.engines.llm import LEDGER
from app.engines.llm.budget import Budget, TokenUsage, estimate_tokens
from tests.conftest import code_text


class _BudgetedLLM:
    """A scripted model that SPENDS, so the budget behaves as it does live.

    The refuse-before / record-after order is the real client's
    (`client._complete`): a budget that is checked afterwards is a spend
    report, not a budget. A fake that never records would leave `_headroom`
    looking at zero spend forever and every test below vacuously green.
    """

    def __init__(self, actions, output_tokens=400):
        self._actions = list(actions)
        self.output_tokens = output_tokens
        self.scope = "?"
        self.prompts: list[str] = []
        self.calls = 0

    def __call__(self, *a, **k):
        self.scope = k.get("scope") or "?"
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        text = prompt.full_text()
        estimated = estimate_tokens(text)
        refusal = LEDGER.refusal_reason(budget, self.scope, estimated)
        if refusal:
            return CompletionResult(ok=False, source="unavailable", reason=refusal)
        LEDGER.record(self.scope, TokenUsage(
            input_tokens=estimated, output_tokens=self.output_tokens,
            calls=1, measured=True,
        ))
        self.calls += 1
        self.prompts.append(text)
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


def _csv(project_id: str) -> str:
    """A real dataset inside the workspace, so `profile_dataset` really measures."""
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(7)
    n = 200
    tickets = rng.poisson(3, n)
    pd.DataFrame({
        "tickets": tickets,
        "churn": 0.3 * tickets + rng.normal(0, 1, n),
    }).to_csv(wt.project_root(project_id) / "d.csv", index=False)
    return "d.csv"


def _loop(monkeypatch, actions, *, output_tokens=400, **kw):
    llm = _BudgetedLLM(actions, output_tokens=output_tokens)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    loop = AgentLoop("proj-budget", max_steps=8, **kw)
    return loop, llm


def _profile(path):
    return {"thought": "look first", "tool": "profile_dataset", "path": path}


def _one_turn_cost(monkeypatch, path, output_tokens=100):
    """What one turn of this loop actually costs, MEASURED by running one.

    Hard-coding a token budget here would be a second guess at the size of a
    prompt this suite does not own: every paragraph added to SYSTEM_RULES would
    quietly move these tests from "the reserve fired" to "the first call was
    refused", and they would still be green for the wrong reason.
    """
    probe, _ = _loop(monkeypatch, [_profile(path)], output_tokens=output_tokens)
    probe.run("what predicts churn?", path)
    assert probe._last_prompt_tokens > 0
    return probe._last_prompt_tokens + output_tokens


def _asked(ask: str):
    """A READ turn that asked for something, in `consent.gate`'s own vocabulary.

    `method="model"` is what `Understanding.readable` keys on — an unread turn
    must never clear a gate by default, so a fixture that skipped it would be
    testing the unreadable path while claiming to test the granted one.
    """
    from app.engines import consent
    from app.engines.resources import KIND_PIPELINE
    from app.engines.understanding import Intent, Understanding

    kind = getattr(consent, "OPERATE", "operate")
    turn = Understanding(
        restatement=ask, user_goal=ask, reasoning="",
        intents=[Intent(kind=kind, ask=ask)], method="model",
        # The gate now reads `asks_to_create`, the model's own answer to the one
        # question it asks. It used to key on an intent of kind `operate`, which
        # the prompt defines as BOTH "save a repeatable pipeline" AND "manage the
        # workspace" -- so "delete project X" granted a pipeline save.
        asks_to_create="pipeline",
    )
    # A PRECONDITION, not an assertion about the loop. `consent.py` belongs to
    # another part of the system and decides for itself what counts as an ask;
    # if it stops granting on this turn, the tests below must say "the fixture
    # no longer represents a granting turn", not "promotion is broken".
    assert consent.gate(KIND_PIPELINE, turn, subject="x").granted, (
        "consent.gate no longer grants on this turn shape; the fixture is stale"
    )
    return turn


# ---------------------------------------------------------------------------
# 1. The ceilings themselves
# ---------------------------------------------------------------------------
def test_max_calls_is_derived_from_the_measured_calls_per_step(temp_workspace):
    """3.2, measured — not 1, assumed.

    A step is not a call: a structured-output repair, a strategy step-down, a
    gate refusal and an adjudication bounce each spend one inside the same
    step. `+4` was a margin on the wrong quantity.
    """
    assert MEASURED_CALLS_PER_STEP == 3.2
    for steps in (1, 5, 10, 24):
        loop = AgentLoop("proj-calls", max_steps=steps)
        assert loop.budget.max_calls == math.ceil(steps * 3.2) + FINISH_CALLS
        # The concrete regression: maxSteps=10 must buy the ten steps it names.
        assert loop.budget.max_calls > steps + 4

    ten = AgentLoop("proj-calls", max_steps=10).budget.max_calls
    assert ten >= 32, (
        "the measured run spent 16 calls on 5 steps; a 10-step run needs ~32 and "
        f"this budget allows {ten}"
    )


def test_max_total_tokens_is_settable_from_the_api():
    """The wall the alpha runs hit, with a lever on it at last.

    `maxSteps` was settable and `maxTokens` was not, so raising maxSteps just
    bought more steps against the same 200,000-token ceiling — which is exactly
    what the measured runs did.
    """
    from app.api.workflows import StartAgentRunRequest

    field = StartAgentRunRequest.model_fields["maxTokens"]
    # The default is now None, meaning DERIVE FROM maxSteps -- the API and the
    # loop still cannot disagree about an unspecified budget, because both of
    # them defer to `budget_for_steps`. A flat default was the defect: at the
    # measured per-step cost, 200,000 tokens buys 7.4 steps, so a run asked for
    # 40 was refused at 7 with everything measured and nothing concluded.
    assert field.default is None
    assert StartAgentRunRequest().maxTokens is None
    assert AgentLoop("p", max_steps=40).budget.max_total_tokens ==         agent_loop.budget_for_steps(40)
    # A bigger run gets a bigger ceiling, which is the whole point.
    assert (AgentLoop("p", max_steps=40).budget.max_total_tokens >
            AgentLoop("p", max_steps=10).budget.max_total_tokens)
    # An explicit ceiling still wins, so an operator capping spend is obeyed.
    assert StartAgentRunRequest(maxTokens=500_000).maxTokens == 500_000
    assert AgentLoop("p", max_tokens=500_000).budget.max_total_tokens == 500_000
    # And the floor holds for a tiny run.
    assert AgentLoop("p", max_steps=2).budget.max_total_tokens >=         agent_loop.DEFAULT_MAX_TOKENS


def test_the_api_passes_the_token_ceiling_through_to_the_loop():
    """Accepting a field and never forwarding it is the same as not having it.

    Scanned through `code_text`, which strips comments. A raw substring search
    was satisfied by `# max_tokens=max_tokens was dropped, the loop default is
    fine` — a green guard over a route that silently ignores `maxTokens` and
    caps every run at DEFAULT_MAX_TOKENS again, which is the exact defect this
    test is named for. That trap has fired five times in this codebase, always
    in the direction where the comment makes the guard PASS.
    """
    import inspect

    from app.api import workflows

    params = inspect.signature(workflows.run_agent_execution).parameters
    assert "max_tokens" in params
    src = code_text(inspect.getsource(workflows.run_agent_execution))
    assert "max_tokens=max_tokens" in src


def test_the_route_hands_the_loop_its_reading_of_the_objective():
    """Otherwise `consent.gate` answers UNREADABLE on every run, forever.

    `gate_objective` already reads the objective once per run, for the ethics
    and export boundaries. It used to discard the reading, so the ONLY
    `AgentLoop(...)` in `app/` passed `understanding=None`, the gate's grant
    branch was unreachable from the product, and no agent run could produce the
    pipeline this product exists to produce however plainly the user asked. The
    reading is threaded from the one call rather than read a second time.
    """
    import inspect

    from app.api import workflows

    assert "understanding" in inspect.signature(workflows.run_agent_execution).parameters
    src = code_text(inspect.getsource(workflows.run_agent_execution))
    assert "understanding=understanding" in src, (
        "the route accepts a reading of the objective and never gives it to the loop"
    )
    assert "return reading" in code_text(inspect.getsource(workflows.gate_objective)), (
        "gate_objective reads the objective and throws the reading away again"
    )


def test_the_pipeline_outcome_reaches_the_client():
    """A refusal written to a field no endpoint serves is not a refusal.

    `pipeline_note` went into `to_dict()` -> `runs.state` and stopped there: the
    only reader of run state pulls `research_program_state` and nothing else, so
    the sentence saying why no pipeline was saved and how to get one reached
    nobody. It is on the terminal event now, beside the id it explains.
    """
    import inspect

    from app.api import workflows

    src = code_text(inspect.getsource(workflows.run_agent_execution))
    assert '"pipelineNote": result.pipeline_note' in src
    assert '"pipelineId": result.pipeline_id' in src


# ---------------------------------------------------------------------------
# 2. The reserve
# ---------------------------------------------------------------------------
def test_the_reserve_is_measured_not_guessed(temp_workspace, monkeypatch):
    """`_headroom` reserves what a finish turn actually costs: three parts.

    The prompt this run last paid for, how much BIGGER the next one is (history
    grows by one observation a turn), and an answer. Before any call there is no
    measured prompt, so the cheapest prompt the loop can send stands in — a real
    lower bound, not a guess.
    """
    growth = agent_loop._OBSERVATION_GROWTH_TOKENS
    floor_prompt = agent_loop.preamble_tokens(agent_loop._ALWAYS_REACHABLE)

    loop, llm = _loop(monkeypatch, [_profile(_csv("proj-budget"))], output_tokens=900)
    remaining, reserve = loop._headroom()
    assert remaining == loop.budget.max_total_tokens
    assert reserve == floor_prompt + growth + agent_loop._ANSWER_FLOOR_TOKENS, (
        "with nothing measured the reserve must be the declared FLOORS, not a guess "
        "dressed up as a measurement"
    )

    # Once this run has spent something, the reserve is arithmetic on what it
    # observed: the prompt it just paid for, the observation about to be added
    # to it, and this run's own mean output per call.
    loop._last_prompt_tokens = 4_000
    LEDGER.record(loop.scope, TokenUsage(
        input_tokens=3_800, output_tokens=4_000, calls=2, measured=True,
    ))
    try:
        remaining, reserve = loop._headroom()
        assert reserve == 4_000 + growth + 2_000, (
            "the reserve must be the measured prompt, the observation it is about to "
            "grow by, and this run's measured output"
        )
        assert remaining == loop.budget.max_total_tokens - 7_800
    finally:
        LEDGER.reset(loop.scope)

    # THE FLOOR, doing the one job its name and its comment claim. The loop's
    # own calls emit a small action JSON (~250 tokens measured), so the mean
    # output per CALL is a fraction of a 1-2k-token finish answer; an unfloored
    # mean reserved 250 tokens for an answer that cannot fit in it, and the run
    # overshot its declared ceiling by the answer's whole output. Before this,
    # `_ANSWER_FLOOR_TOKENS` was unreachable after call 1.
    LEDGER.record(loop.scope, TokenUsage(
        input_tokens=3_800, output_tokens=250, calls=1, measured=True,
    ))
    try:
        _, reserve = loop._headroom()
        assert reserve == 4_000 + growth + agent_loop._ANSWER_FLOOR_TOKENS, (
            "a measured mean BELOW the floor was reserved as if it were an answer"
        )
    finally:
        LEDGER.reset(loop.scope)

    # And `_last_prompt_tokens` is a real measurement of a real prompt, not a
    # number this test wrote: run once and it comes back non-zero on its own.
    fresh, _ = _loop(monkeypatch, [_profile(_csv("proj-budget"))])
    fresh.run("what predicts churn?", _csv("proj-budget"))
    assert fresh._last_prompt_tokens > agent_loop.preamble_tokens({"finish"})


def test_the_reserve_covers_the_call_it_is_protecting(temp_workspace, monkeypatch):
    """Measured against the loop's own figure for the next prompt, turn by turn.

    The reserve is computed from the prompt the loop LAST sent, and the finish
    turn it protects would send a BIGGER one — history grows by the observation
    of the turn in between. Measured without an allowance for that: 4,707
    reserved against 5,045 actually charged, 5,271 against 5,607, and so on — a
    systematic shortfall on INPUT alone, every turn, before any room for the
    answer itself. The client only projects input (`client.estimated_input`), so
    the answer's output is never refused, only overspent.

    `_last_prompt_tokens` is the loop's own measurement of each turn's prompt, so
    this compares the reserve with the quantity it is a prediction of rather than
    with a second estimate written here.
    """
    path = _csv("proj-budget")
    seen: list[tuple[int, int]] = []
    original = AgentLoop._headroom

    def spy(self):
        out = original(self)
        # (the prompt this run has measured so far, the reserve taken from it)
        seen.append((self._last_prompt_tokens, out[1]))
        return out

    monkeypatch.setattr(AgentLoop, "_headroom", spy)
    loop, llm = _loop(monkeypatch, [_profile(path)] * 6, output_tokens=100)
    loop.run("what predicts churn?", path)

    assert len(seen) >= 3, "too few turns ran to compare a reserve with its next call"
    for (_, reserve), (next_prompt, _) in zip(seen, seen[1:]):
        assert reserve >= next_prompt + agent_loop._ANSWER_FLOOR_TOKENS, (
            f"the reserve was {reserve}, and the call it was protecting cost "
            f"{next_prompt} on input alone, leaving "
            f"{reserve - next_prompt} for an answer"
        )


def test_no_step_is_taken_when_the_finish_could_not_be_afforded(
    temp_workspace, monkeypatch
):
    """The whole point: stop taking steps while the answer still fits.

    The script would happily profile forever. The budget is set so that the
    second step cannot be afforded alongside a finish turn, and the loop must
    stop rather than spend the reserve on a step whose result nobody reads.
    """
    path = _csv("proj-budget")
    # Two and a half turns' worth. The script would happily profile eight
    # times; the reserve must stop it well before the budget is gone.
    ceiling = int(2.5 * _one_turn_cost(monkeypatch, path))
    loop, llm = _loop(monkeypatch, [_profile(path)] * 8, output_tokens=100)
    loop.budget = Budget(
        max_total_tokens=ceiling, max_calls=loop.budget.max_calls, scope=loop.scope,
    )

    result = loop.run("what predicts churn?", path)

    assert len(result.steps) < 8, "the loop spent its whole budget on steps"
    assert result.stopped_reason == "budget_partial"
    assert result.answer, "the run ended with nothing to show for its measurements"
    # THE DISCRIMINATOR. Without a reserve the run still ends 'budget_partial',
    # because the backstop catches the provider's own refusal — so every
    # assertion above passes with the reserve deleted. What only the reserve can
    # produce is a run that STOPPED ITSELF with the finish still affordable, and
    # that is what `stopped_detail` records.
    assert "a finish turn was measured to need" in (result.stopped_detail or ""), (
        "the run was stopped by the wall, not by the reserve: "
        f"{result.stopped_detail!r}"
    )


def test_the_model_is_told_it_is_on_its_last_step(temp_workspace, monkeypatch):
    """An agent told 'one step left' behaves differently from one cut off.

    The notice goes into the OBSERVATION stream, which is what the model reads
    and acts on, and it names the action to take (house rule 6).
    """
    path = _csv("proj-budget")
    ceiling = int(2.5 * _one_turn_cost(monkeypatch, path))
    loop, llm = _loop(monkeypatch, [_profile(path)] * 8, output_tokens=100)
    loop.budget = Budget(
        max_total_tokens=ceiling, max_calls=loop.budget.max_calls, scope=loop.scope,
    )

    loop.run("what predicts churn?", path)

    told = [p for p in llm.prompts if "THIS IS YOUR LAST STEP" in p]
    assert told, "the run stopped without ever telling the model it was the last step"
    notice = loop._last_step_notice(500, 400)
    assert "finish(answer)" in notice, "the notice does not say what to do"
    assert "already observed" in notice


# ---------------------------------------------------------------------------
# 3. Running out is not failing
# ---------------------------------------------------------------------------
def test_a_budget_exhausted_run_with_measurements_finishes_and_is_not_failed(
    temp_workspace, monkeypatch
):
    """The alpha run's defect, end to end.

    A real measurement was made, the budget ran out, and the run must come back
    with an answer built from what it measured, a stop reason that says so, and
    a `run_status` that is not the word `failed`.
    """
    path = _csv("proj-budget")
    ceiling = int(2.5 * _one_turn_cost(monkeypatch, path))
    loop, llm = _loop(monkeypatch, [_profile(path)] * 8, output_tokens=100)
    loop.budget = Budget(
        max_total_tokens=ceiling, max_calls=loop.budget.max_calls, scope=loop.scope,
    )

    result = loop.run("what predicts churn?", path)

    assert result.stopped_reason == "budget_partial"
    assert result.stopped_reason in PARTIAL_REASONS
    assert result.run_status == "partial"
    assert result.run_status != "failed"
    assert result.run_status != "complete", "nothing here answered the objective"
    assert result.answer
    assert "PARTIAL RESULT" in result.answer
    assert "WHAT WAS MEASURED" in result.answer
    assert "STILL OPEN" in result.answer
    # The measurement itself, not a paraphrase of it: the answer quotes the
    # step, so every figure in it is in the evidence ledger by construction.
    assert "profile_dataset" in result.answer
    assert result.to_dict()["runStatus"] == "partial"
    assert STOP_REASONS["budget_partial"]


def test_the_harness_write_up_is_not_read_as_a_claim_about_columns(
    temp_workspace, monkeypatch
):
    """The rescue deliverable has to survive the gate the rescue path runs it through.

    MEASURED before this: the write-up pasted `json.dumps(profile)` verbatim, so
    every JSON KEY became a quoted identifier and the gate read it as a column
    claim — `{"kind": "entity", "text": "fileName", "verdict": "contradicted",
    "reason": "no column named 'fileName' exists in the attached dataset",
    "blocks": true}`, the same for fileSize, rowCount, columnCount, columns,
    name: 100 blocking verdicts, safe=False, certifiable=False, confidence=0.0,
    summary "100 unsupported claim(s)". `_finding_from_loop` then filed the run
    the whole partial path exists to rescue at ZERO confidence with the gate's
    complaint as its metricImpact. A transcript asserts nothing; this pins that
    it no longer looks like it does.
    """
    path = _csv("proj-budget")
    ceiling = int(3.0 * _one_turn_cost(monkeypatch, path))
    loop, llm = _loop(monkeypatch, [_profile(path)] * 8, output_tokens=100)
    loop.budget = Budget(
        max_total_tokens=ceiling, max_calls=loop.budget.max_calls, scope=loop.scope,
    )

    result = loop.run("what predicts churn?", path)
    assert result.stopped_reason == "budget_partial"

    verdicts = (result.gate or {}).get("verdicts") or []
    assert verdicts, "nothing was checked at all, so this guard would pass on anything"
    named = [v["text"] for v in verdicts]
    for key in ("fileName", "fileSize", "rowCount", "columnCount"):
        assert key not in named, (
            f"the JSON key {key!r} was extracted as a claim from the harness's own "
            "transcript"
        )
    assert not [v for v in verdicts if v["kind"] == "entity"], (
        "the write-up quotes identifiers as if it were asserting they are columns: "
        f"{[v for v in verdicts if v['kind'] == 'entity'][:3]}"
    )
    assert not [v for v in verdicts if v["verdict"] == "contradicted"]
    # And the quoting did not cost the figures their grounding: the numbers in a
    # verbatim transcript are, by construction, the ones the ledger recorded.
    assert [v for v in verdicts if v["kind"] == "numeric" and v["verdict"] == "grounded"]


def test_the_partial_answer_titles_itself_after_this_run(temp_workspace):
    """`_finding_title` takes the answer's first line, and memory carries it.

    That title is what the planner reads back as `prior_findings` and what the
    retriever indexes across runs, so a fixed boilerplate opener made every
    budget-partial run in the store remember itself as the same run: "PARTIAL
    RESULT - this run reached its token budget before the agent wrote a
    conclusion...".
    """
    from app.api.workflows import _finding_from_loop, _finding_title
    from app.engines.agent_loop import LoopResult, Step

    loop = AgentLoop("proj-partial")
    one = LoopResult(stopped_reason="budget_partial")
    one.steps = [Step(0, "t", "profile_dataset", {}, "rows 200", True, 0.0)]
    two = LoopResult(stopped_reason="budget_partial")
    two.steps = one.steps + [
        Step(1, "t", "rank_signals", {}, "tickets 0.31", True, 0.0),
    ]
    for r in (one, two):
        r.answer = loop._partial_answer(r.steps, "budget_exhausted")

    assert _finding_title(one) != _finding_title(two), (
        "two different runs are remembered under one boilerplate title"
    )
    assert "rank_signals" in _finding_title(two)
    # The title is what actually reaches the store, capped at 120 chars there.
    assert _finding_from_loop("run-1", two)["title"] != _finding_from_loop(
        "run-0", one
    )["title"]


def test_the_last_step_notice_cannot_be_stepped_over(temp_workspace, monkeypatch):
    """Swept, not staged on one budget that happens to land inside the window.

    The notice window used to be exactly `reserve` wide, and one turn costs MORE
    than `reserve` — the prompt grows by the new observation every turn — so
    `remaining` could step straight over it. Reproduced at
    max_total_tokens=9,136 and 10,915: told-last-step was False on every call,
    the run stopped 'budget_partial', and the model's queued finish() never ran.
    A single scenario cannot see that; the failure is a hole in a range.
    """
    path = _csv("proj-budget")
    turn = _one_turn_cost(monkeypatch, path)

    skipped = []
    for tenths in range(15, 46):
        loop, llm = _loop(monkeypatch, [_profile(path)] * 8, output_tokens=100)
        loop.budget = Budget(
            max_total_tokens=turn * tenths // 10,
            max_calls=loop.budget.max_calls, scope=loop.scope,
        )
        result = loop.run("what predicts churn?", path)
        told = any("THIS IS YOUR LAST STEP" in p for p in llm.prompts)
        if result.stopped_reason == "budget_partial" and result.steps and not told:
            skipped.append(turn * tenths // 10)

    assert not skipped, (
        "the run ran out of budget without ever telling the model it was on its last "
        f"step, at max_total_tokens={skipped}"
    )


def test_a_run_that_measured_nothing_does_not_pretend_to_have_a_partial_answer(
    temp_workspace, monkeypatch
):
    """Absence is a real value. No measurements means no partial result.

    A write-up of nothing would be the harness manufacturing a deliverable,
    which is the same defect as the one above wearing the opposite sign.
    """
    loop, llm = _loop(monkeypatch, [], output_tokens=100)
    loop.budget = Budget(max_total_tokens=1, max_calls=4, scope=loop.scope)

    result = loop.run("what predicts churn?")

    assert result.answer is None
    assert result.stopped_reason == "budget_exhausted"
    assert result.run_status == "failed"


def test_the_partial_answer_never_quotes_a_script_the_model_wrote(temp_workspace):
    """Generated source never leaves, on any path, including this one.

    `run_python`'s observation is stdout from a script the model authored. It
    is excluded even when its result block was independently re-derived and
    admitted to the ledger, because what would be quoted is still the script's
    own output.
    """
    from app.engines.agent_loop import Step, _GROUNDING_TOOLS

    loop = AgentLoop("proj-partial")
    steps = [
        Step(0, "t", "run_python", {}, "import pandas as pd  # secret source", True, 0.0,
             grounding_kind="result_block"),
        Step(1, "t", "profile_dataset", {}, "rows 200, columns 2", True, 0.0),
    ]
    answer = loop._partial_answer(steps, "budget_exhausted")
    assert "secret source" not in answer
    assert "rows 200" in answer
    assert "run_python" not in _GROUNDING_TOOLS


def test_a_quoted_observation_is_cut_on_a_line_not_mid_number(temp_workspace):
    """Half of `-5.804` is `-5.8`, a figure the ledger does not contain.

    The gate would then report the harness's own write-up as an unsupported
    claim, which is the worst possible outcome for a rescue path.
    """
    body = "\n".join(f"coefficient {i}: -5.804{i}" for i in range(200))
    kept = agent_loop._whole_lines(body, 200)
    assert len(kept) <= 200 + len("  … (truncated; the full observation is on this run's step)")
    for line in kept.splitlines():
        assert line.startswith("  …") or line in body.splitlines()


# ---------------------------------------------------------------------------
# 4. Consent: nothing persists unasked
# ---------------------------------------------------------------------------
def test_a_finished_run_does_not_save_a_pipeline_by_itself(temp_workspace, monkeypatch):
    """30 of 31 stored pipelines were auto-created. None more will be.

    The run says what it COULD save, which is the difference between offering
    and doing.
    """
    path = _csv("proj-budget")
    loop, llm = _loop(monkeypatch, [
        _profile(path),
        {"thought": "done", "tool": "finish",
         "answer": "I could not determine this from the available data."},
    ])
    assert loop.save_pipeline is False, "auto-promotion is on by default again"

    result = loop.run("profile a large csv", path)

    assert result.stopped_reason == "finished"
    assert result.pipeline_id is None, "a pipeline was persisted without being asked for"
    assert result.pipeline_note
    # A refusal must say what to do: the note offers the pipeline rather than
    # reporting a dead end.
    assert "haven't created" in result.pipeline_note
    assert "Say the word" in result.pipeline_note


def test_an_unread_turn_offers_and_does_not_grant(temp_workspace, monkeypatch):
    """`consent.gate` is the decision, not a second rule inside the loop.

    With no `understanding` the gate answers UNREADABLE — "nothing read this
    turn, so whether it asked is unknown" — which offers and does not grant.
    The note the run comes back with must be the gate's own offer sentence, so
    there is no second wording here to drift.
    """
    from app.engines import consent
    from app.engines.resources import KIND_PIPELINE

    path = _csv("proj-budget")
    loop, llm = _loop(monkeypatch, [
        _profile(path),
        {"thought": "done", "tool": "finish",
         "answer": "I could not determine this from the available data."},
    ])
    assert loop.understanding is None

    result = loop.run("profile a large csv", path)

    assert result.pipeline_id is None
    decision = consent.gate(KIND_PIPELINE, None, subject="")
    assert decision.state is consent.Consent.UNREADABLE
    assert not decision.granted
    # The run's note IS the gate's offer, not a paraphrase of it.
    assert result.pipeline_note
    assert "Say the word" in result.pipeline_note


def test_a_turn_that_asked_for_a_pipeline_gets_one(temp_workspace, monkeypatch):
    """The positive half, so the guard above is not vacuous by construction.

    Without this, a `_settle_pipeline` hard-wired to `return` would pass every
    other assertion in this section.
    """
    path = _csv("proj-budget")
    loop, llm = _loop(monkeypatch, [
        _profile(path),
        {"thought": "done", "tool": "finish",
         "answer": "I could not determine this from the available data."},
    ])
    loop.understanding = _asked("save this as a pipeline I can re-run monthly")

    promoted = []
    monkeypatch.setattr(
        AgentLoop, "_promote_to_pipeline",
        lambda self, result, objective, decision=None: promoted.append(objective),
    )
    result = loop.run("profile a large csv", path)

    assert promoted == ["profile a large csv"], (
        "an explicit ask for a pipeline did not produce one"
    )
    assert result.pipeline_note is None


def test_a_run_with_nothing_replayable_does_not_offer_a_pipeline(temp_workspace):
    """A control that will refuse must not offer itself.

    No step maps to a pipeline capability, so there is no pipeline to save and
    nothing to ask about. Offering one here would produce a "yes" that then
    fails.
    """
    from app.engines.agent_loop import LoopResult, Step

    loop = AgentLoop("proj-empty")
    loop.understanding = _asked("save this as a pipeline")
    result = LoopResult(stopped_reason="finished")
    result.steps = [Step(0, "t", "read_file", {}, "hello", True, 0.0)]

    loop._settle_pipeline(result, "read a file")

    assert result.pipeline_id is None
    assert "no pipeline to save" in result.pipeline_note
    assert "Say the word" not in result.pipeline_note
