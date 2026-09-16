"""A finding the run did not predict may not be reported as one it did.

`test_hypothesis` already ends its observation with "Report it as exploratory,
not as a confirmed prediction." That is TELLING THE MODEL, which this codebase
has now measured not to work six separate times -- most starkly on DABstep 1273,
where the harness computed the correct figure, put it in the observation
LABELLED, and the run answered the other one anyway.

And the consequence existed the whole time, unreachable:
`fact_checker.check_hypothesis` takes `is_exploratory` and answers "allowed to
run, not certified". Its only callers are the gRPC service and a test. The loop
has never passed it. So the fact was computed, written into prose for the model,
and handed to nobody who could act on it.

EXPLORATION IS NEVER REFUSED. It is how most findings start, the measurement is
real, and the effect, interval and p-value may all be reported. The one sentence
the evidence cannot support is that the result was FORESEEN -- a confirmed
prediction and a discovered association carry different weight, and only the
harness knows which this run earned.

Every test invokes the gate. None reads source text.
"""
import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.run_state import RunState


@pytest.fixture
def loop():
    def _make(exploratory=(("beauty", "no hypothesis covering it was ever recorded"),)):
        lp = AgentLoop.__new__(AgentLoop)
        lp.state = RunState()
        for feature, why in exploratory:
            lp.state.exploratory_tests.append({"feature": feature, "why": why})
        return lp
    return _make


# ---------------------------------------------------------------------------
# It catches the claim the run did not earn
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("sentence", [
    "This confirms that beauty raises evaluations.",
    "As we predicted, beauty raises evaluations.",
    "The effect of beauty validates our hypothesis.",
    "Beauty bears out the expected relationship.",
    "As hypothesised, beauty is associated with higher scores.",
])
def test_claiming_an_unregistered_result_was_predicted_is_refused(loop, sentence):
    said = loop()._reported_as_confirmed(sentence)
    assert said, sentence
    assert "beauty" in said
    assert "exploratory" in said.lower()
    # It must say the MEASUREMENT survives, or a run will go back and re-measure
    # something that was never wrong.
    assert "stands" in said


def test_the_refusal_names_why_it_was_exploratory(loop):
    said = loop((("beauty", "registered at step 7, after 'beauty' was first tested "
                            "at step 3"),))._reported_as_confirmed(
        "This confirms beauty matters.")
    assert "after" in said and "step 3" in said


def test_it_names_the_sentence_the_model_wrote(loop):
    """A refusal that does not quote the text leaves the model guessing which
    of five sentences to change."""
    said = loop()._reported_as_confirmed(
        "Age was flat. This confirms that beauty raises evaluations. Tenure varied.")
    assert "This confirms that beauty raises evaluations." in said
    assert "Tenure varied" not in said


# ---------------------------------------------------------------------------
# Exploration itself is never refused -- the larger half
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("answer", [
    pytest.param("Beauty is associated with higher evaluations (b=0.13, p=0.004).",
                 id="reported-plainly"),
    pytest.param("Exploratory: beauty is associated with higher evaluations.",
                 id="already-labelled"),
    pytest.param("Beauty shows a positive association; this was not predicted in advance.",
                 id="explicitly-disclaimed"),
    pytest.param("We found no relationship between beauty and evaluations.",
                 id="a-null-result"),
])
def test_a_plain_report_of_an_exploratory_finding_passes(loop, answer):
    assert loop()._reported_as_confirmed(answer) == "", answer


def test_a_confirmation_about_a_DIFFERENT_feature_is_none_of_its_business(loop):
    """THE SCOPE CONTROL. `age` was pre-registered; only `beauty` was not, and a
    rule keyed on the whole answer would convict the sentence about age."""
    said = loop()._reported_as_confirmed(
        "As predicted, age lowers evaluations. Beauty was also associated with them.")
    assert said == ""


def test_a_run_with_nothing_exploratory_says_nothing(loop):
    assert loop(())._reported_as_confirmed("This confirms everything.") == ""


def test_an_empty_answer_is_left_alone(loop):
    assert loop()._reported_as_confirmed("") == ""


# ---------------------------------------------------------------------------
# The fact is recorded, not narrated
# ---------------------------------------------------------------------------
def test_the_record_is_kept_on_the_run_not_in_the_observation(loop):
    lp = loop(())
    lp._note_exploratory("beauty", "no hypothesis covering it was ever recorded")
    assert lp.state.exploratory_tests == [
        {"feature": "beauty", "why": "no hypothesis covering it was ever recorded"}]


def test_one_feature_is_recorded_once(loop):
    lp = loop(())
    lp._note_exploratory("beauty", "first")
    lp._note_exploratory("beauty", "second")
    assert len(lp.state.exploratory_tests) == 1, "a re-test must not duplicate the entry"


def test_a_feature_with_no_name_is_not_recorded(loop):
    lp = loop(())
    lp._note_exploratory("", "why")
    assert lp.state.exploratory_tests == []


def test_it_is_carried_in_the_batched_refusal_group():
    """A gate of its own would spend the run's single bounce on whichever fired
    first -- measured on DABstep 1273, where the formula gate fired, the model
    recomputed exactly as asked, and the second defect was never mentioned."""
    import inspect

    src = inspect.getsource(AgentLoop.run)
    batched = src.split("refusals = abstention + [r for r in (")[1].split(") if r]")[0]
    assert "_reported_as_confirmed" in batched
