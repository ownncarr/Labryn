"""An answer must be the LATEST measurement, not merely a real one.

`AntiHallucinationEngine` asks whether a figure appears in the evidence. A stale
figure does appear -- it was genuinely measured, earlier, before the run
corrected itself -- so it passes a grounding check while being exactly wrong.

MEASURED, DABstep 1273 on gpt-oss-120b. The run computed 4.917154 from a formula
it had invented, was refused, read the manual as instructed, recomputed
correctly, and then answered 4.917154 anyway. Every existing gate passed: the
figure was in the ledger, the method had been corrected, the documents had been
read. The answer was simply the wrong one of the two the run held.

Only the ORDER distinguishes them, which is why this traces forward from the
figure to the steps that came after it.
"""
import pytest

from app.engines.agent_loop import AgentLoop, Step


@pytest.fixture()
def loop(temp_workspace):
    return AgentLoop("proj-trace", max_steps=4, save_pipeline=False)


def _step(tool: str, observation: str, ok: bool = True) -> Step:
    return Step(index=1, thought="", tool=tool, args={},
                observation=observation, ok=ok, duration_sec=0.0)


def test_the_superseded_figure_is_refused(loop):
    """The measured failure, pinned."""
    steps = [
        _step("transform_data", "result: fee 4.917154"),
        _step("read_file", "the manual says fee = fixed + rate * value / 10000"),
        _step("transform_data", "result: fee 0.120132"),
    ]
    refusal = loop._answer_quotes_a_superseded_figure(steps, "The average fee is 4.917154")
    assert refusal, "a figure the run itself replaced was reported unchallenged"
    assert "4.917154" in refusal and "0.120132" in refusal, (
        "the refusal must name BOTH figures -- which one was quoted and which "
        "one replaced it -- or the model cannot act on it"
    )


def test_the_latest_figure_is_allowed(loop):
    """NON-VACUITY. A guard that refuses the right answer too is not a guard."""
    steps = [
        _step("transform_data", "result: fee 4.917154"),
        _step("transform_data", "result: fee 0.120132"),
    ]
    assert not loop._answer_quotes_a_superseded_figure(steps, "0.120132")


def test_a_single_measurement_is_never_superseded(loop):
    steps = [_step("transform_data", "result: fee 4.917154")]
    assert not loop._answer_quotes_a_superseded_figure(steps, "4.917154")


def test_a_recomputation_that_agreed_is_not_a_supersession(loop):
    """Running the same tool twice and getting the same answer is confirmation."""
    steps = [
        _step("transform_data", "result: 0.120132"),
        _step("transform_data", "result: 0.120132"),
    ]
    assert not loop._answer_quotes_a_superseded_figure(steps, "0.120132")


def test_a_different_tool_is_not_a_redo(loop):
    """Two tools measuring two things is the normal case, not a contradiction.

    Without this the guard would fire on any run that profiled a dataset after
    transforming it -- which is most of them.
    """
    steps = [
        _step("transform_data", "result: fee 4.917154"),
        _step("profile_dataset", "rowCount 138236, mean 49995270520.65"),
    ]
    assert not loop._answer_quotes_a_superseded_figure(steps, "4.917154")


def test_a_failed_step_does_not_supersede_anything(loop):
    """A step that errored measured nothing, so it cannot replace a measurement."""
    steps = [
        _step("transform_data", "result: fee 0.120132"),
        _step("transform_data", "InvalidArguments: column 'x' not in the frame",
              ok=False),
    ]
    assert not loop._answer_quotes_a_superseded_figure(steps, "0.120132")


@pytest.mark.parametrize("answer", ["2023", "step 5", "10 rows", "id 42", "138236"])
def test_integers_are_not_traced(loop, answer):
    """Years, counts, indices and ids are not superseded measurements.

    `2023` is a YEAR, and the first version of this guard traced it and reported
    it as replaced by `2024`. Worse, a row count SHOULD differ between steps --
    123 rows before a filter, 144 after -- so treating a later count as
    superseding an earlier one refuses correct answers on any run that filters.
    """
    steps = [
        _step("transform_data", "year 2023, rowCount 10, id 42, total 138236"),
        _step("transform_data", "year 2024, rowCount 11, id 43, total 999999"),
    ]
    assert not loop._answer_quotes_a_superseded_figure(steps, answer)


def test_a_row_count_falling_after_a_filter_is_not_a_supersession(loop):
    """The case that makes integers unusable here, stated on its own.

    Filtering is SUPPOSED to change the row count, and an answer that quotes
    the filtered count is correct. A guard that reads the two counts as rival
    measurements of one quantity would refuse the right answer.
    """
    steps = [
        _step("transform_data", "query kept 1000 of 1000 row(s)"),
        _step("transform_data", "query kept 144 of 1000 row(s)"),
    ]
    assert not loop._answer_quotes_a_superseded_figure(steps, "144")


def test_a_figure_from_no_measurement_is_left_to_the_grounding_gate(loop):
    """Separation of duties.

    An INVENTED figure appears in no step at all; that is the antihallucination
    gate's job and it has the evidence ledger to do it properly. This one is
    only about a figure that WAS measured and was then replaced -- double-
    refusing would give the model two different corrections for one mistake.
    """
    steps = [
        _step("transform_data", "result: 0.120132"),
        _step("transform_data", "result: 0.117667"),
    ]
    assert not loop._answer_quotes_a_superseded_figure(steps, "99.999999")
