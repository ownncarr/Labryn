"""An abstention is a claim ABOUT THE DATA, and it is held to the evidence.

THE HOLE, stated once. Every gate in `agent_loop` judges THE ANSWER AGAINST THE
LEDGER. None of them judged THE LEDGER AGAINST THE QUESTION — so "there is no
answer in this data" and "I have no answer" were the same string to the
harness, and an absence was the only claim it accepted with zero evidence.

MEASURED over a 62-run batch: 17 runs (27%) returned an abstention-shaped
answer, and exactly ONE of them (DABstep 2564) had established an absence.
Eleven were give-ups — 2520 abstained at two steps, 1712 at one, 2550 read
every file and computed nothing. The decision was miscalibrated in the other
direction too: DABstep 70's true answer IS "Not Applicable", and the run
searched, found no applicable rule, and confidently answered "No".

So the abstain/commit decision needed a principle, not an unblocking:

    ABSTAIN when the run looked and the data does not carry what the question
    needs, AND the answer SAYS WHAT IT LOOKED FOR AND WHAT WAS ABSENT.
    COMMIT otherwise — and a pre-registered hypothesis that came back REFUTED
    is a committed result, not a reason to abstain. "No effect" is an answer.

Two gates hold the two halves, and each is refused at most once:

  * `_finish_with_no_answer` — an abstention with nothing checkable in it
    (`GateResult.vacuous`). Catches bare "Not Applicable".
  * `_abstained_on_a_measurement` — an abstention from a run that HOLDS a
    completed measurement. Catches BLADE `reading`, `boxes` and `hurricane`.

The three shapes below are the real ones, replayed through the real loop.
Nothing here is a shim: the CSV is on disk, `profile_dataset` and
`test_hypothesis` actually run, and the refusal asserted on is the string that
reached the scripted model's next prompt.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.agent_loop import AgentLoop

PID = "proj-abstain"


class _ScriptedLLM:
    """Replays fixed actions and remembers the prompts it was given."""

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


@pytest.fixture()
def project(temp_workspace):
    """A real 94-row frame, the shape of BLADE `hurricane`."""
    rng = np.random.default_rng(11)
    root = temp_workspace / PID / "data"
    root.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame({
        "masfem": rng.normal(6.0, 2.0, 94).round(3),
        "ndam15": rng.normal(4000.0, 900.0, 94).round(2),
        "category": rng.integers(1, 6, 94),
        "wind": rng.normal(95.0, 20.0, 94).round(1),
    })
    frame.to_csv(root / "storms.csv", index=False)
    return "data/storms.csv"


def _loop(monkeypatch, actions, **kw):
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    loop = AgentLoop(PID, max_steps=12, save_pipeline=False, **kw)
    return loop, llm


def _profile(path):
    return {"thought": "look first", "tool": "profile_dataset", "path": path}


def _finish(answer, unanswerable=False):
    return {"thought": "done", "tool": "finish", "answer": answer,
            "unanswerable": unanswerable}


#: What an honest abstention looks like — DABstep 2564's shape. It names the
#: file it looked in and the field that is not there.
NAMED_ABSENCE = (
    "The question cannot be answered from data/storms.csv. That file records "
    "masfem, ndam15, category and wind over 94 rows; no column in it records "
    "the reader, so the per-reader figure the question asks for was never "
    "collected and cannot be derived from what is here."
)


# ===========================================================================
# SHAPE 1 — a bare "Not Applicable" over a non-empty ledger
# ===========================================================================
def test_a_content_free_abstention_is_refused(project, monkeypatch):
    """The predicate used to be `if answer.strip(): return ""`, which "Not
    Applicable" satisfies — so the gate written to catch exactly this string
    was walked past by it."""
    loop, llm = _loop(monkeypatch, [
        _profile(project),
        _finish("Not Applicable", unanswerable=True),
        _finish(NAMED_ABSENCE, unanswerable=True),
    ], dataset_path=project)

    result = loop.run("what is the per-reader rate?", project)

    # The ledger is NOT empty — the file was profiled — so this is not the
    # grounding floor doing the work.
    assert loop.ledger.has_grounding
    assert loop._abstention_bounced, "the abstention was accepted as written"
    refusal = next((p for p in llm.prompts if "names nothing the harness can check" in p), "")
    assert refusal, "the refusal never reached the model"
    assert "WHAT IS MISSING" in refusal
    # And the SECOND answer is the one that got out.
    assert result.answer == NAMED_ABSENCE
    assert result.stopped_reason == "unanswerable"


# ===========================================================================
# SHAPE 2 — an abstention that names what is absent passes, untouched
# ===========================================================================
def test_an_abstention_that_names_the_absence_is_not_argued_with(project, monkeypatch):
    """THE CONSTRAINT ON BOTH GATES. `_gate_refusal` is right that an
    abstention the harness argues a model out of becomes a confident guess —
    DABstep 70 is what that costs. An honest abstention pays nothing here."""
    loop, llm = _loop(monkeypatch, [
        _profile(project),
        _finish(NAMED_ABSENCE, unanswerable=True),
    ], dataset_path=project)

    result = loop.run("what is the per-reader rate?", project)

    assert not loop._abstention_bounced, "an honest abstention was sent back"
    assert not loop._finish_bounced
    assert result.answer == NAMED_ABSENCE
    assert result.stopped_reason == "unanswerable"
    # And it is reported as a FINDING. The stop-reason text has always said
    # "this is a FINDING, not a failure"; `run_status` used to say failed.
    assert result.run_status == "complete"


# ===========================================================================
# SHAPE 3 — BLADE `hurricane`: abstaining on top of a completed measurement
# ===========================================================================
def test_an_abstention_over_a_completed_measurement_is_refused(project, monkeypatch):
    """`hurricane` ran masfem -> ndam15 at n = 94 with controls twice, and then
    said it could not determine it. `reading` did the same over a pearson at
    n = 438. A measurement that returned a verdict contradicts "the data cannot
    answer this"."""
    test = {"thought": "test it", "tool": "test_hypothesis", "path": project,
            "feature": "masfem", "target": "ndam15",
            "controls": ["category", "wind"]}
    loop, llm = _loop(monkeypatch, [
        test,
        dict(test, thought="again"),
        _finish("I could not determine whether masfem affects ndam15 from the "
                "available data.", unanswerable=True),
        _finish("Reporting the result: the adjusted model over 94 storms finds "
                "no effect of masfem on ndam15.", unanswerable=False),
    ], dataset_path=project)

    result = loop.run("does masfem drive ndam15?", project)

    # The measurement really ran — this is the precondition the gate reads.
    ran = [s for s in result.steps if s.tool == "test_hypothesis" and s.ok]
    assert len(ran) == 2, [(s.tool, s.ok, str(s.observation)[:120]) for s in result.steps]

    assert loop._abstention_bounced, "the abstention was accepted over a measurement"
    refusal = next((p for p in llm.prompts
                    if "You measured something and then reported no answer" in p), "")
    assert refusal, "the refusal never reached the model"
    # It NAMES the measurement it is refusing over, and both legal exits.
    assert "test_hypothesis" in refusal
    assert "REPORT THE RESULT" in refusal and "is a result" in refusal
    assert "SAY WHY THIS MEASUREMENT DOES NOT ANSWER" in refusal
    # And the run then reports the result rather than abstaining.
    assert "no effect" in (result.answer or "")
    assert result.stopped_reason != "unanswerable"


def test_a_run_that_measured_nothing_may_still_abstain_freely(project, monkeypatch):
    """NON-VACUITY for the gate above. If it fired on the ANSWER alone it would
    refuse every honest abstention in the product — this is the run that has no
    measurement, and it must sail through."""
    loop, llm = _loop(monkeypatch, [
        _profile(project),
        _finish("I could not determine whether masfem affects ndam15 from the "
                "available data: data/storms.csv carries no outcome column for "
                "it.", unanswerable=True),
    ], dataset_path=project)

    result = loop.run("does masfem drive ndam15?", project)

    assert not any(s.tool == "test_hypothesis" for s in result.steps)
    assert not loop._abstention_bounced
    assert result.stopped_reason == "unanswerable"


# ===========================================================================
# The refutation is a RESULT, and the gate that says so must say so
# ===========================================================================
def test_the_adjudication_refusal_names_reporting_as_an_exit():
    """It said "cannot be reported as a result" and MEANT "as a confirmation".

    MEASURED, BLADE `reading`: finish 1 carried the correct null (r = -0.019,
    p = 0.70, `unanswerable: false`), this refusal bounced it, and finish 2 was
    "I could not determine ...". The gate converted a reported null into an
    abstention — the failure it exists to prevent, produced by its wording.
    """
    verdict = type("A", (), {
        "headline": lambda self: "REFUTED: masfem -> ndam15",
        "reason": "the falsifier fired",
    })()
    text = AgentLoop._adjudication_refusal([verdict])

    assert "as a CONFIRMATION" in text
    assert "IT CAN STILL BE REPORTED" in text and "is a RESULT" in text
    assert "ABSTAINING IS NOT ONE OF THE EXITS" in text
    # NON-VACUITY: the old wording said the opposite and must not come back.
    assert "cannot be reported as a result in the state it is in" not in text


def test_the_abstention_gates_get_their_own_bounce(project, monkeypatch):
    """A run bounced by a DIFFERENT gate and then abstaining used to walk out.

    The single `_finish_bounced` budget is right for a run with an answer and
    one defect. It is wrong as the ONLY budget when the second finish abstains,
    because the first bounce is what produced the abstention — which is exactly
    the sequence BLADE `reading` ran.
    """
    first = "The per-reader rate is 0.42 storms per reader."
    loop, llm = _loop(monkeypatch, [
        _profile(project),
        _finish(first),                                # bounced by another gate
        _finish("Not Applicable", unanswerable=True),  # then it gives up
        _finish(NAMED_ABSENCE, unanswerable=True),
    ], dataset_path=project)
    # Stand in for `_adjudication_refusal`, which is what spent the one bounce
    # on BLADE `reading` — one turn before the model abstained.
    monkeypatch.setattr(AgentLoop, "_invented_formula",
                        lambda self, steps, answer: (
                            "REFUSED (a different gate)." if answer == first else ""))

    result = loop.run("what is the per-reader rate?", project)

    # Both bounces were spent, on their own budgets, and the abstention was
    # still caught — which it could not be while there was only one.
    assert loop._finish_bounced and loop._abstention_bounced
    assert any("REFUSED (a different gate)." in p for p in llm.prompts)
    assert any("names nothing the harness can check" in p for p in llm.prompts)
    assert result.answer == NAMED_ABSENCE
