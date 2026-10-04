"""The one route from a computed figure to an admissible one must not have a
footgun on the obvious way to use it.

MEASURED, alpha task 05A. The run computed per-100k outbreak rates, tried to
publish them through a `<<<LABRYNN_RESULT>>>` block, and the step died on

    ValueError: Invalid format specifier ' "spearman", "feature": ...

because the natural way to interpolate measured values into JSON is an f-string,
and `{` inside an f-string is a format expression. Nothing was printed, so the
measurement was lost with the step, and the run answered "regional rankings
could not be determined" — an honest non-answer instead of the deliverable,
caused entirely by a quoting rule nothing had told it.

The protocol is the ONLY way a `run_python` figure becomes citable. A footgun
there costs a whole class of answers, not one step.
"""
import pytest

from app.engines import agent_loop
from app.engines.agent_loop import (
    _result_block_in_final_answer,
    _sandbox_remedy,
    _without_figure_placement,
)
from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger

RULES = "\n".join(str(line) for line in agent_loop.SYSTEM_RULES)


# ----------------------------------------------------------------------
# The prompt says HOW, not just WHAT
# ----------------------------------------------------------------------
def test_the_prompt_names_the_safe_way_to_emit_a_result_block():
    assert "json.dumps" in RULES, (
        "the prompt shows the block's SHAPE but never how to print it, which is "
        "how the f-string failure happened"
    )


def test_the_prompt_warns_about_the_f_string_specifically():
    assert "f-string" in RULES
    assert "Invalid format specifier" in RULES, (
        "naming the exact error is what lets a model recognise it in one reading"
    )


def test_the_guidance_sits_in_the_part_of_the_prompt_that_is_always_sent():
    """It must survive tool compression: the failure happens in `run_python`,
    which is reachable in every workspace, but the rule is about the harness's
    own protocol and belongs with the constraints rather than in a tool line."""
    head = "\n".join(str(l) for l in agent_loop.SYSTEM_RULES[:agent_loop._TOOLS_START])
    assert "json.dumps" in head

    for reachable in ({"finish"}, {"run_python", "finish"}):
        rendered = "\n".join(str(b) for b in agent_loop.compressed_rules(reachable))
        assert "json.dumps" in rendered, "compression dropped the protocol rule"


# ----------------------------------------------------------------------
# The harness names the cause when it happens anyway
# ----------------------------------------------------------------------
def test_the_real_failure_gets_a_remedy():
    stderr = "ValueError: Invalid format specifier ' \"spearman\", \"feature\": \"hosp\"'"
    code = 'print(f"<<<LABRYNN_RESULT>>>{{\\"test\\": \\"spearman\\"}}<<<END>>>")'
    remedy = _sandbox_remedy(stderr, code)
    assert "json.dumps" in remedy
    assert "lost with the step" in remedy, "say that the measurement did not survive"


def test_a_numpy_value_reaching_json_dumps_gets_its_own_remedy():
    """The second half of the same journey: the block is built correctly and
    then `json.dumps` refuses a numpy float."""
    remedy = _sandbox_remedy(
        "TypeError: Object of type float32 is not JSON serializable", "json.dumps(d)")
    assert "float(x)" in remedy


@pytest.mark.parametrize("stderr,code", [
    ("ValueError: math domain error", "import math\nmath.sqrt(-1)"),
    # A format error with no result block anywhere near it is an ordinary
    # programming mistake, and an irrelevant lecture about result blocks would
    # be noise in the one place the model is trying to read a traceback.
    ("ValueError: Invalid format specifier", 'print(f"{x:qq}")'),
    ("ZeroDivisionError: division by zero", "1/0"),
    ("", ""),
])
def test_an_ordinary_error_collects_no_lecture(stderr, code):
    assert _sandbox_remedy(stderr, code) == ""


def test_both_needles_are_required():
    """NON-VACUITY. If either half of the match were dropped, the remedy would
    attach to unrelated failures — which is what makes a hint into noise."""
    only_error = _sandbox_remedy("ValueError: Invalid format specifier", "x = 1")
    only_context = _sandbox_remedy("NameError: nope", "<<<LABRYNN_RESULT>>>")
    assert only_error == "" and only_context == ""
    assert _sandbox_remedy(
        "ValueError: Invalid format specifier", "<<<LABRYNN_RESULT>>>") != ""


def test_the_legacy_end_marker_is_still_a_result_block():
    text = '<<<LABRYNN_RESULT>>>{"r": 0.42, "_labrynn_verified_keys": ["r"]}<<<END_LABRYNN_RESULT>>>'
    led = EvidenceLedger()
    led.add(Evidence(EvidenceKind.RESULT_BLOCK, text, ref_id="step-2:run_python"))

    assert 0.42 in led.numbers()
    assert _without_figure_placement("summary\n" + text) == "summary"


def test_a_result_block_in_finish_gets_actionable_remedy():
    note = _result_block_in_final_answer(
        'Done.\n<<<LABRYNN_RESULT>>>{"value": 7}<<<END_LABRYNN_RESULT>>>'
    )

    assert "FINAL ANSWER REFUSED" in note
    assert "execution tool emits" in note


def test_every_remedy_entry_is_actually_reachable():
    """A remedy whose needles can never co-occur is dead text that reads as a
    contract."""
    for needle, context, remedy in agent_loop._SANDBOX_REMEDIES:
        assert needle and context and remedy
        assert _sandbox_remedy(needle, context) == remedy
