"""A run that computed the answer may not report that it could not.

MEASURED, DABstep 1464: "What is the fee ID or IDs that apply to account_type = R
and aci = B?"

    step 0  profile_dataset  ok=True
    step 1  run_python       ok=False   (a traceback)
    step 2  run_python       ok=True    "Wrote 416 ids to fee_ids.txt"
    ANSWER: Not Applicable

The expected answer is 416 ids. The file held 416 ids. The sets match EXACTLY --
no misses, no extras. The run solved the task, wrote the answer to disk, and
then said it could not determine one.

`_abstained_on_a_measurement` exists precisely to stop that. Its docstring calls
it "the single failure mode this engine exists to avoid". It did not fire,
because it counted only steps whose tool maps to `EvidenceKind.STATISTICAL_TEST`
and `run_python` is not in `_GROUNDING_TOOLS` at all. The gate asked "did this
run perform a hypothesis test?" when the question it means to ask is "did this
run determine the thing it now says it could not determine?" -- the same
question for an analysis task, and a completely different one for a lookup. The
whole DABstep family answers in a sandbox script, so the gate was structurally
blind to every one of them.

WHY "UNREAD", and not simply "the run called run_python": a script that PRINTED
its answer into the observation has already told the model, and bouncing that
would refuse a run that did everything right. A script whose answer went to DISK
told the model only that a file exists -- 1464's observation carried the COUNT,
"Wrote 416 ids", never the ids.

Every test here invokes the code. None reads source text.
"""
import pytest

from app.engines.agent_loop import AgentLoop, Step


def _step(i, tool, args, produced=(), ok=True, observation="x"):
    return Step(index=i, thought="", tool=tool, args=args, observation=observation,
                ok=ok, duration_sec=0.0, produced=list(produced))


def _dabstep_1464():
    """The real shape, from the recorded run."""
    return [
        _step(0, "profile_dataset", {"path": "fees.json"}),
        _step(1, "run_python", {"code": "..."}, ok=False),
        _step(2, "run_python", {"code": "..."}, produced=["fee_ids.txt"],
              observation="Wrote 416 ids to fee_ids.txt"),
    ]


# ---------------------------------------------------------------------------
# The signal
# ---------------------------------------------------------------------------
def test_output_written_and_never_opened_is_found():
    found = AgentLoop._unread_output(_dabstep_1464())
    assert [(s.tool, f) for s, f in found] == [("run_python", ["fee_ids.txt"])]


def test_a_file_the_run_read_back_is_not_unread():
    """The control that stops this bouncing correct work."""
    steps = _dabstep_1464() + [_step(3, "read_file", {"path": "fee_ids.txt"})]
    assert AgentLoop._unread_output(steps) == []


def test_a_different_spelling_of_the_same_path_still_counts_as_read():
    """A tool writes `data/out.csv`; the next reads `workspace/p/data/out.csv`.

    Comparing full strings here would call that unread and bounce a run that did
    exactly the right thing. Path spelling is not the question -- whether the
    model opened its own output is.
    """
    steps = [
        _step(0, "run_python", {"code": "."}, produced=["data/out.csv"]),
        _step(1, "inspect_rows", {"dataset_path": "workspace/p/data/out.csv"}),
    ]
    assert AgentLoop._unread_output(steps) == []


def test_a_step_that_failed_carries_no_output():
    """A traceback did not produce a result, whatever the tool reported."""
    steps = [_step(0, "run_python", {"code": "."}, produced=["x.txt"], ok=False)]
    assert AgentLoop._unread_output(steps) == []


def test_a_run_that_produced_nothing_holds_nothing():
    assert AgentLoop._unread_output([_step(0, "read_file", {"path": "a.csv"})]) == []


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------
@pytest.fixture
def loop():
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = __import__("app.engines.run_state", fromlist=["RunState"]).RunState()
    lp.project_id = "t"
    return lp


def test_the_1464_abstention_is_refused(loop):
    """The measured run, end to end through the gate that should have caught it."""
    said = loop._abstained_on_a_measurement(_dabstep_1464(), "Not Applicable")
    assert said, "a run holding 416 correct ids must not file Not Applicable"
    # The refusal has to NAME the file, or the model is told it is wrong and not
    # told where its own answer is -- which is how a bounce costs a step and
    # buys nothing.
    assert "fee_ids.txt" in said
    assert "nothing has read it back" in said


def test_a_real_abstention_with_nothing_computed_is_left_alone(loop):
    """The paired control, and the reason this is a gate and not a ban.

    A run that genuinely could not determine an answer, and produced nothing,
    must still be allowed to say so. "The data cannot answer this" is a real
    result and refusing it would force a fabrication.
    """
    steps = [_step(0, "profile_dataset", {"path": "d.csv"}),
             _step(1, "read_file", {"path": "notes.md"})]
    assert loop._abstained_on_a_measurement(steps, "Not Applicable") == ""


def test_a_positive_answer_is_never_touched(loop):
    """The gate reads abstentions. An actual answer is none of its business."""
    assert loop._abstained_on_a_measurement(
        _dabstep_1464(), "The applicable fee IDs are 1, 2, 5, 6, 8.") == ""


def test_a_run_that_read_its_output_back_may_still_abstain(loop):
    """Having looked at the file and still finding no answer is honest.

    This is what separates the gate from "you used run_python, so you must have
    an answer". The model that opened its own output and concluded the question
    cannot be answered from it has done the work the refusal would ask for.
    """
    steps = _dabstep_1464() + [_step(3, "read_file", {"path": "fee_ids.txt"})]
    assert loop._abstained_on_a_measurement(steps, "Not Applicable") == ""


def test_the_refusal_still_fires_for_a_statistical_test(loop):
    """The original behaviour is not replaced, only widened.

    BLADE `reading` is the run this gate was built for: a completed correlation
    reported as "I could not determine". Widening the entry condition must not
    cost that.
    """
    from app.engines.agent_loop import _GROUNDING_TOOLS
    from app.engines.antihallucination import EvidenceKind

    tool = next(t for t, k in _GROUNDING_TOOLS.items()
                if k is EvidenceKind.STATISTICAL_TEST)
    loop.state.adjudications = {}
    steps = [_step(0, tool, {"path": "d.csv"}, observation="TEST: pearson r=-0.019")]
    assert loop._abstained_on_a_measurement(steps, "I could not determine anything.")


def test_the_refusal_says_which_kind_of_holding_it_is(loop):
    """"measured" for a completed test, "computed" for an unopened file.

    Not cosmetic. The first version of this widening changed the headline to
    "computed" for BOTH, and that broke the test which reads the sentence out of
    the prompt the model actually received -- a fair thing to pin, because the
    refusal is the entire product of this gate. A message describing the CLASS
    of refusal rather than this instance makes a model guess at what it did.
    """
    from app.engines.agent_loop import _GROUNDING_TOOLS
    from app.engines.antihallucination import EvidenceKind

    holding_a_file = loop._abstained_on_a_measurement(_dabstep_1464(), "Not Applicable")
    assert "You computed something" in holding_a_file, holding_a_file[:120]

    tool = next(t for t, k in _GROUNDING_TOOLS.items()
                if k is EvidenceKind.STATISTICAL_TEST)
    loop.state.adjudications = {}
    holding_a_test = loop._abstained_on_a_measurement(
        [_step(0, tool, {"path": "d.csv"}, observation="TEST: pearson r=-0.019")],
        "I could not determine anything.")
    assert "You measured something" in holding_a_test, holding_a_test[:120]
