"""A RUN IS TOLD WHICH BUDGET IS ABOUT TO END IT, BY BOTH DOORS.

THE USER'S COMPLAINT, which is the whole reason this file exists: "as a model
gets bigger and smarter, the response quality should increase and not decrease.
Find the area which is making bigger models overthink."

MEASURED, FIELD_10 limit task — one reproduction job, 18 steps, three models,
two domains each, read cold from the six isolated stores those runs wrote:

    model          steps  refused before execution   called finish?
    qwen3-8b        11        1  (  9.1%)             yes / no (429)
    gpt-oss-20b     22        7  ( 31.8%)             3x each, both refused
    gpt-oss-120b    36       19  ( 52.8%)             NEVER, either domain

FOUR OF THE SIX RUNS WERE CUT OFF WITHOUT WRITING AN ANSWER, and this harness
owns a measured notice for exactly that moment — `_last_step_notice`, whose own
comment says "an agent told 'this is your last step, conclude' behaves
completely differently from one cut off mid-thought". It was wired to ONE of the
two ceilings that can end a run:

  * THE STEP CEILING had no notice at all. `grep "steps remaining|steps left|
    max_steps"` over `prompt_compiler.py` returns nothing, and in
    `agent_loop.py` "steps left" appears only inside the rare moonshot/deadlock
    branch. Both 120b runs met this ceiling. It is the ceiling a PERSISTENT run
    meets, which is why its silence penalises capability specifically: a model
    that concludes early never reaches it and never needed the notice.

  * THE TOKEN CEILING had one, with a window ONE CALL wide (`2 * reserve`) while
    a STEP is 3.2 calls by this file's own `MEASURED_CALLS_PER_STEP`. Both 20b
    runs stopped at step 11 of 18 with `remaining` at -22,345 and -21,927
    against reserves of 16,895 and 16,428 — one step moved `remaining` by at
    least 39,240 across a window 16,895 wide. `test_the_last_step_notice_cannot_
    be_stepped_over` sweeps ceilings and could not see it: its fake spends
    exactly `calls=1` per step, so the only case it proves is the one that was
    never broken.

NOTHING HERE READS THE TASK. Both notices are built from the loop's own
counters — the step about to be taken, the ceiling in force, what this run has
spent divided by the steps it took. `test_the_notice_says_nothing_about_the_task`
pins that over two domains sharing no vocabulary, because a conclusion trigger
fitted to the shape of a measured objective is the defect it was built to fix
wearing a different hat.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a NOCKING BENCH and a POMACE LOFT.
`nocking_bench`, `bench_code`, `arrow_spine`, `spine_weight`, `vane_set`,
`vane_count`, `cresting_depth`, `nocked_on`, `pomace_loft`, `loft_code`,
`cheese_stack`, `rack_cloth`, `must_gravity`, `milled_on`, `Elverton`,
`Harnsey`, `Pickthorn`, `Crowmarsh`, `Tythebarn`, `Wadborough` each grepped
`-riw` against `ledgers/`, `backend/tests/`, `backend/scripts/` and
`backend/app/` before this file existed — 0 hits each.
"""
from __future__ import annotations

import re

import pytest

from app.engines.agent_loop import MEASURED_CALLS_PER_STEP, AgentLoop
from app.engines.llm.budget import LEDGER, Budget, TokenUsage, estimate_tokens

NOTICE = "THIS IS YOUR LAST STEP"

#: The two domains, as (file, group column, measure column, date column, ask).
#: Parametrised rather than written twice: a guard that holds on one vocabulary
#: and not the other is a guard keyed on the vocabulary.
DOMAINS = (
    ("nocking.csv", "bench_code", "arrow_spine", "nocked_on",
     "which nocking_bench has the highest mean arrow_spine, and by how much"),
    ("pomace.csv", "loft_code", "must_gravity", "milled_on",
     "which pomace_loft has the highest mean must_gravity, and by how much"),
)


class _SpendingLLM:
    """A scripted model that SPENDS, with a settable number of calls per step.

    The refuse-before / record-after order is the real client's
    (`client._complete`): a budget checked afterwards is a spend report, not a
    budget, and a fake that never records leaves `_headroom` looking at zero
    spend forever and every test below vacuously green.

    `calls_per_step` is the whole point of this fake existing beside
    `test_budget_headroom._BudgetedLLM`, which records `calls=1`. A real step is
    3.2 calls — a structured-output repair, a strategy step-down, a gate refusal
    and an adjudication bounce each spend a CALL inside one step — and the
    arithmetic that decides when the last-step notice fires reads the LEDGER, so
    a fake that under-reports a step's cost cannot exercise it.
    """

    def __init__(self, actions, *, output_tokens=400, calls_per_step=1):
        self._actions = list(actions)
        self.output_tokens = output_tokens
        self.calls_per_step = calls_per_step
        self.scope = "?"
        self.prompts: list[str] = []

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
            input_tokens=estimated * self.calls_per_step,
            output_tokens=self.output_tokens * self.calls_per_step,
            calls=self.calls_per_step, measured=True,
        ))
        self.prompts.append(text)
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


def _write(project_id: str, name: str, group: str, measure: str, date: str) -> str:
    """A real dataset inside the workspace, so `profile_dataset` really measures."""
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(11)
    n = 90
    codes = rng.choice(["B1", "B2", "B3"], n)
    pd.DataFrame({
        group: codes,
        measure: rng.normal(60, 3, n).round(2),
        "spine_weight": rng.normal(2400, 40, n).round(1),
        date: pd.date_range("2026-03-01", periods=n, freq="D").astype(str),
    }).to_csv(wt.project_root(project_id) / name, index=False)
    return name


def _loop(monkeypatch, project, actions, *, max_steps=8, calls_per_step=1,
          output_tokens=100):
    llm = _SpendingLLM(actions, output_tokens=output_tokens,
                       calls_per_step=calls_per_step)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    return AgentLoop(project, max_steps=max_steps, save_pipeline=False), llm


def _steps(path, n):
    """`n` turns that each MEASURE something and none of which conclude.

    Alternating tools rather than one repeated: `recovery.assess` is entitled to
    refuse a repeated call, and a fixture whose later turns are refusals would be
    measuring the recovery engine while claiming to measure the budget.
    """
    out = []
    for i in range(n):
        out.append({"thought": "look", "tool": "profile_dataset", "path": path}
                   if i % 2 == 0 else
                   {"thought": "look wider", "tool": "list_files", "pattern": "**/*"})
    return out


# ---------------------------------------------------------------------------
# 1. THE STEP CEILING, WHICH HAD NO NOTICE AT ALL
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name,group,measure,date,ask", DOMAINS)
def test_the_step_ceiling_announces_itself_before_it_fires(
    temp_workspace, monkeypatch, name, group, measure, date, ask
):
    """The run that is about to be guillotined is told, while it can still act.

    A cap of 3 is used deliberately: `step_budget.reconsider` refuses to extend
    a ceiling below `WINDOW`, so this run's ceiling cannot move and "the last
    step" is a fact rather than a race. The movable case is below.
    """
    project = "proj-term-ceiling"
    path = _write(project, name, group, measure, date)
    loop, llm = _loop(monkeypatch, project, _steps(path, 6), max_steps=3)
    result = loop.run(ask, path)

    assert result.stopped_reason == "max_steps_partial", result.stopped_reason
    told = [p for p in llm.prompts if NOTICE in p]
    assert told, (
        "the run was cut off at its step ceiling having never been told the "
        "ceiling existed; prompts built: " + str(len(llm.prompts))
    )
    # ONCE, and on the LAST step. A notice on every turn is a per-turn cost for
    # a fact that is only actionable once, and one delivered after the ceiling
    # fired would be a record rather than an instruction.
    assert len(told) == 1, f"{len(told)} prompts carry the notice; it must be one"
    assert told[0] is llm.prompts[-1], "the notice did not reach the final turn"
    assert "step 3 of the 3" in told[0], (
        "the notice must carry the run's own arithmetic, not a bare warning"
    )


@pytest.mark.parametrize("name,group,measure,date,ask", DOMAINS)
def test_a_run_with_room_left_is_never_told_it_is_on_its_last_step(
    temp_workspace, monkeypatch, name, group, measure, date, ask
):
    """THE OVER-ADMIT DIRECTION, and it is the worse failure of the two.

    A run told to conclude while it has steps left concludes early, and
    premature conclusion is the failure this product can least afford — a wrong
    answer delivered confidently beats being cut off, from the user's side of
    it. `_deadlock_note` states the same rule for its own header: "OUT OF ROAD
    on a run that still has twenty steps is a false statement".

    The model FINISHES on turn 2 of a ceiling of 9, so every earlier turn had
    room and no turn may carry the notice.
    """
    project = "proj-term-room"
    path = _write(project, name, group, measure, date)
    actions = [{"thought": "look", "tool": "profile_dataset", "path": path},
               {"thought": "done", "tool": "finish",
                "answer": "Nothing was established that the harness can stand behind."}]
    loop, llm = _loop(monkeypatch, project, actions, max_steps=9)
    loop.run(ask, path)

    assert llm.prompts, "no call was made at all; the fixture is broken"
    assert not [p for p in llm.prompts if NOTICE in p], (
        "a run with 7 of 9 steps unspent was told it was on its last step"
    )


def test_a_ceiling_that_moves_takes_the_notice_with_it(temp_workspace, monkeypatch):
    """A MOVABLE ceiling makes "last" a claim that can be falsified afterwards.

    `step_budget.reconsider` may widen `self.max_steps` at the END of a step, so
    a run told "this is your last step" at the top of that step can be handed
    four more — a lie in the one message meant to make it conclude. The widening
    branch clears the told-flag, and the REAL last step announces itself.

    `reconsider` is stubbed rather than coaxed: the decision under test is the
    LOOP's response to a widening, and driving the real engine into one would be
    re-testing the engine and would couple this to its thresholds.

    THE WIDENING MUST LAND AFTER THE NOTICE HAS ALREADY GONE OUT, which is the
    whole fixture and is the half the first draft of this test got wrong. It
    stubbed the widening at `step_index >= 2` on a ceiling of 3, so the notice
    had not fired yet, clearing the flag was a no-op, and the `no_flag_reset`
    mutation SURVIVED. Recorded because it is the reason to run mutations at
    all: a guard widened to stop one failure has its other case untested by
    construction unless the fixture is built to reach it. With a cap of 3 the
    notice goes out at the top of step 3, so the widening is stubbed on the
    reconsider that FOLLOWS that step (`step_index >= 3`), and the run then has
    a second, real last step at 5 that must announce itself too.
    """
    from app.engines import step_budget

    project = "proj-term-moved"
    path = _write(project, *DOMAINS[0][:4])
    real = step_budget.reconsider
    state = {"widened": False}

    def once(**kw):
        if not state["widened"] and kw["step_index"] >= 3:
            state["widened"] = True
            return step_budget.Decision(cap=5, changed=True, reason="widened for the test")
        return real(**kw)

    monkeypatch.setattr(step_budget, "reconsider", once)
    loop, llm = _loop(monkeypatch, project, _steps(path, 10), max_steps=3)
    result = loop.run(DOMAINS[0][4], path)

    assert result.stopped_reason == "max_steps_partial", result.stopped_reason
    assert state["widened"], "the stub never fired; the fixture no longer widens"
    # COUNTED IN THE LAST PROMPT, not across prompts. The notice goes into
    # `history`, and history is carried into every later turn -- so a prompt
    # CONTAINING the notice is not a prompt that fired it, and the first draft of
    # this assertion counted three firings for two. The final prompt holds every
    # notice this run sent.
    final = llm.prompts[-1]
    assert final.count(NOTICE) == 2, (
        f"{final.count(NOTICE)} last-step notices on a run whose ceiling moved "
        "after the first one; the run was told 'last step' and then handed two more"
    )
    assert "step 3 of the 3" in final, "the first notice did not name the old ceiling"
    assert "step 5 of the 5" in final, (
        "the real last step was never announced, so the run was told 'last step' "
        "and then silently handed two more"
    )


# ---------------------------------------------------------------------------
# 2. THE TOKEN CEILING, WHOSE WINDOW WAS ONE CALL WIDE
# ---------------------------------------------------------------------------
def _one_turn_cost(monkeypatch, project, path, ask, output_tokens=100):
    """What one turn of this loop actually costs, MEASURED by running one.

    Hard-coding a token budget here would be a second guess at the size of a
    prompt this suite does not own: a paragraph added to SYSTEM_RULES would move
    these tests from "the notice fired" to "the first call was refused", and
    they would stay green for the wrong reason.
    """
    probe, _ = _loop(monkeypatch, project, [{"thought": "look",
                                             "tool": "profile_dataset",
                                             "path": path}],
                     output_tokens=output_tokens)
    probe.run(ask, path)
    assert probe._last_prompt_tokens > 0
    return probe._last_prompt_tokens + output_tokens


@pytest.mark.parametrize("name,group,measure,date,ask", DOMAINS)
def test_the_notice_survives_a_step_that_costs_more_than_one_call(
    temp_workspace, monkeypatch, name, group, measure, date, ask
):
    """Swept over ceilings, with a step that costs what a real step costs.

    THE EXISTING SWEEP CANNOT SEE THIS. `test_the_last_step_notice_cannot_be_
    stepped_over` records `calls=1` per step, so it proves the window survives a
    step one call wide — which is the only width it was ever wide enough for.
    At `calls_per_step=4` (3.2 measured, rounded up to a whole call) the old
    `2 * reserve` window is a third of what one step moves, and the run arrives
    at `budget_exhausted` having never been told.

    MEASURED LIVE, FIELD_10: gpt-oss-20b on both domains stopped at step 11 of
    18 with `remaining` at -22,345 and -21,927 — already tens of thousands of
    tokens past a ceiling whose check runs once a step.
    """
    project = "proj-term-tokens"
    path = _write(project, name, group, measure, date)
    calls = int(MEASURED_CALLS_PER_STEP) + 1
    turn = _one_turn_cost(monkeypatch, project, path, ask) * calls

    skipped = []
    for tenths in range(15, 46, 3):
        loop, llm = _loop(monkeypatch, project, _steps(path, 8),
                          calls_per_step=calls, output_tokens=100)
        loop.budget = Budget(max_total_tokens=turn * tenths // 10,
                             max_calls=loop.budget.max_calls, scope=loop.scope)
        result = loop.run(ask, path)
        told = any(NOTICE in p for p in llm.prompts)
        if (str(result.stopped_reason or "").startswith("budget")
                and result.steps and not told):
            skipped.append(turn * tenths // 10)

    assert not skipped, (
        "the run ran out of tokens without ever being told it was on its last "
        f"step, at max_total_tokens={skipped}"
    )


def test_the_window_is_the_runs_own_spend_and_never_narrower_than_before(
    temp_workspace, monkeypatch
):
    """BOUNDED IN BOTH DIRECTIONS, and the floor is what makes it safe to ship.

    `_measured_step_cost` widens the notice window by what THIS run has spent
    per step. Two properties have to hold together:

      * it is never narrower than the `reserve` it replaces, so no budget that
        used to be warned stops being warned — the regression that would cost
        an answer;
      * it is this run's own arithmetic and not a constant, so a run whose steps
        are cheap gets a narrow window and is not told to conclude four steps
        early.
    """
    project = "proj-term-window"
    path = _write(project, *DOMAINS[1][:4])
    loop, _ = _loop(monkeypatch, project, [], max_steps=8)

    # Before step 1 there is nothing to divide, so the floor IS the answer.
    assert loop._measured_step_cost(0, 5_000) == 5_000
    assert loop._measured_step_cost(-1, 5_000) == 5_000

    LEDGER.reset(loop.scope)
    LEDGER.record(loop.scope, TokenUsage(input_tokens=40_000, output_tokens=8_000,
                                         calls=4, measured=True))
    # 48,000 over 4 steps is 12,000 a step: above a 5,000 floor, below a 20,000
    # one. Both directions off one spend record, so a constant cannot pass this.
    assert loop._measured_step_cost(4, 5_000) == 12_000
    assert loop._measured_step_cost(4, 20_000) == 20_000
    LEDGER.reset(loop.scope)


# ---------------------------------------------------------------------------
# 3. THE STANDING CONSTRAINT: nothing here may read the task
# ---------------------------------------------------------------------------
def test_the_notice_says_nothing_about_the_task(temp_workspace, monkeypatch):
    """A conclusion trigger that reads the objective is a rule fitted to it.

    The user's standing constraint for this round, verbatim: "so that
    development moves in the right direction and nothing is hardcoded and
    labrynn generalises well." A budget signal derived from the shape of the
    task we happened to measure would behave differently on a workspace with
    different file names or a question phrased another way — which is the defect
    this seat was sent to fix, wearing a different hat.

    So the notice is checked for every word of BOTH domains' vocabularies, and
    the two notices are checked to be the same sentence apart from their
    numbers: a notice that varied with the task would differ between domains.
    """
    loop, _ = _loop(monkeypatch, "proj-term-words", [], max_steps=4)
    words = {w for dom in DOMAINS for field in dom
             for w in re.findall(r"[A-Za-z_]{4,}", str(field).lower())}
    words |= {"elverton", "harnsey", "pickthorn",
              "crowmarsh", "tythebarn", "wadborough"}
    # The words that are ordinary English and legitimately appear in advice
    # about concluding. Named, so this test cannot be weakened by quietly
    # growing the list: every other domain token must be absent.
    words -= {"highest", "much", "mean", "which"}

    for notice in (loop._final_step_notice(7, 7),
                   loop._last_step_notice(1_200, 9_000)):
        low = notice.lower()
        assert not [w for w in words if re.search(rf"\b{w}\b", low)], (
            "the last-step notice carries task vocabulary: "
            + str([w for w in words if re.search(rf"\b{w}\b", low)])
        )

    a, b = loop._final_step_notice(7, 7), loop._final_step_notice(31, 31)
    assert re.sub(r"\d+", "#", a) == re.sub(r"\d+", "#", b), (
        "the step notice is not one sentence with two numbers in it"
    )


# ---------------------------------------------------------------------------
# 4. A REFUSED TURN COSTS A STEP, AND FOUR STATEMENTS SAID IT DID NOT
# ---------------------------------------------------------------------------
def test_a_refused_turn_costs_a_step_and_nothing_says_otherwise(
    temp_workspace, monkeypatch
):
    """The loop's arithmetic, and the four statements that contradicted it.

    `_refused_turn`'s own docstring says it in capitals — "every turn consumes
    `i`" — because `continue` returns to a `for i in range(...)` and the
    `i >= self.max_steps` test at the top does not care why the turn ended. Four
    other statements in this file said the opposite, TWO OF THEM ADDRESSED TO
    THE MODEL:

        agent_loop.py  the ground-gate dispatch comment   "A REFUSAL COSTS NO STEP"
        agent_loop.py  `_ground_refusal`, finish branch   "no step was spent on this one"
        agent_loop.py  `_ground_refusal`, tool branch     "No step was spent on this call."
        recovery.py    the circling refusal (NOT THIS SEAT'S FILE)  x3

    MEASURED, FIELD_10: of gpt-oss-120b's 36 steps across two domains, 19
    (52.8%) were calls refused before execution, each announced as free; qwen3-8b
    spent 1 of 11 (9.1%) and gpt-oss-20b 7 of 22 (31.8%). The share of a run's
    budget this harness confiscates while telling the model the confiscation is
    free rises monotonically with the model's persistence.

    NO BEHAVIOURAL CLAIM IS MADE FOR THE WORDING. This seat could not run live
    work, so what is asserted is that the harness's prose and its arithmetic now
    agree — and that nothing can quietly put the false sentence back.
    """
    import pathlib

    from tests.conftest import code_text

    project = "proj-term-refused"
    path = _write(project, *DOMAINS[0][:4])
    # EVERY turn refused, by the gate the loop already has. A cap below
    # `_GROUND_BY` keeps the run-ending branch out of it, so what is measured is
    # the ARITHMETIC of a refused turn and not the ground gate's own exit.
    cap = agent_loop_GROUND_BY() - 1
    monkeypatch.setattr(AgentLoop, "_ground_refusal",
                        lambda self, tool: "NOT RUN. refused for this test.")
    loop, llm = _loop(monkeypatch, project, _steps(path, cap + 4), max_steps=cap)
    result = loop.run(DOMAINS[0][4], path)

    assert len(result.steps) == cap, (
        f"{len(result.steps)} steps recorded for a {cap}-step ceiling of refused "
        "turns; a refused turn either costs a step or it does not"
    )
    assert all(s.error_class == "RefusedBeforeExecution" for s in result.steps)
    assert [s.index for s in result.steps] == list(range(cap)), (
        "the refused turns do not carry the indices they consumed"
    )
    assert len(llm.prompts) == cap, "a refused turn costs a call as well as a step"

    # AND THE SENTENCE CANNOT COME BACK. Comments stripped, because the record of
    # the old claim lives in this file's own comments and a guard answered by
    # deleting the record is the seventh time that would have happened here.
    #
    # BOTH FILES. This guard read `agent_loop.py` alone, and the seat that
    # wrote it said so: the three copies in `recovery.py` were left to that
    # file's owner and "this patch is not pinned by anything and will not be
    # noticed if it is skipped". Those three are the ones that actually fired
    # 19 times on the 120b run. A guard that watches the file where the claim
    # was corrected and not the file where it was MEASURED is a guard aimed at
    # the wrong half.
    for module in ("app.engines.agent_loop", "app.engines.recovery"):
        src = code_text(pathlib.Path(
            __import__(module, fromlist=["x"]).__file__
        ).read_text(encoding="utf-8")).lower()
        for claim in ("no step was spent", "costs no step",
                      "refusal costs no step"):
            assert claim not in src, (
                f"{claim!r} is back in a live string in {module}")


def agent_loop_GROUND_BY() -> int:
    """`_GROUND_BY`, read rather than copied.

    A 3 typed here would be a second definition of the step at which the
    grounding gate's run-ending branch opens, and the two would disagree first
    on the run that mattered.
    """
    from app.engines import agent_loop

    return int(agent_loop._GROUND_BY)
