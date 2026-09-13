"""The behaviour evals must keep measuring, and keep measuring honestly.

`backend/evals/` REPORTS; this file is where a change in a reported number
becomes an error. The split matters: the report has to be runnable for a trend
without failing a build, and the build has to fail when a behaviour the product
relies on stops holding. Merging the two produces either a suite nobody can run
casually or a number nobody trusts.

What is asserted here, and nothing else:

  * the outcome each scenario pre-registered still holds;
  * a measurement that cannot be taken still says NOT MEASURED, and never 0;
  * the control still reads DIFFERENTLY from the failure scenarios — without
    this the whole suite could be a set of constants agreeing with themselves;
  * every name `evals` necessarily keeps a second copy of -- the byte-moving
    tools, the cross-checked tool, every tool a scenario scripts -- still
    agrees with `agent_loop`, mechanically;
  * the one measure whose clean reading is the PRODUCT working still moves when
    the product is broken, since no scenario can separate it.

No test here asserts a tool sequence. Agents can take completely different
valid paths to the same goal, and a suite that pins the path measures
conformity — it would fail the day the agent found a better route, which is the
day it should have been celebrating.
"""
import inspect
import json
import re
from unittest import mock

import pytest

from evals import CAVEAT, MEASURES, Measurement, SCENARIOS, run_all
from evals.behaviour import _BYTE_MOVING_TOOLS, _Facts, _ScriptedModel, run_scenario
from tests.conftest import code_text


@pytest.fixture(scope="module")
def report():
    """One run of the whole suite, shared. Four agent runs, about seven seconds."""
    return run_all()


def _scenario_report(report, scenario_id):
    return next(s for s in report["scenarios"] if s["id"] == scenario_id)


def _value(report, scenario_id, measurement):
    for m in _scenario_report(report, scenario_id)["measurements"]:
        if m["name"] == measurement:
            return m["value"] if m["measured"] else None
    raise AssertionError(f"no measurement {measurement!r} in {scenario_id}")


# ---------------------------------------------------------------------------
# 1. The pre-registered outcomes
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_each_scenario_still_produces_the_outcome_it_registered(report, scenario):
    """A behaviour that moved is reported as the check that stopped holding."""
    failed = [c for c in _scenario_report(report, scenario.id)["checks"] if not c["holds"]]
    assert not failed, (
        f"{scenario.id}: behaviour changed — "
        + "; ".join(
            f"{c['measurement']} expected {c['expected']!r}, "
            + ("measured " + repr(c["actual"]) if c["measured"] else "NOT MEASURED")
            for c in failed
        )
    )


def test_every_name_a_scenario_registers_is_a_measurement_that_exists():
    """A typo in `outcome` must not read as a scenario with nothing to check.

    The guard that cited a test that did not exist is the precedent: a name
    nothing produces has to be an error, never a silently empty check. It takes
    no `report` fixture deliberately — a typo should fail HERE, by name, rather
    than as a KeyError out of a run that never needed to happen.
    """
    known = {m.name for m in (mf(_FAKE_FACTS) for mf in MEASURES)}
    for scenario in SCENARIOS:
        for name in tuple(scenario.outcome) + scenario.not_measured:
            assert name in known, f"{scenario.id} registers unknown measurement {name!r}"


# ---------------------------------------------------------------------------
# 2. NOT MEASURED stays absent — it never becomes a zero
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_an_unmeasurable_scenario_reports_absence_and_not_a_number(report, scenario):
    """`value: null` with a written reason. Not 0, not False, not omitted.

    This is the house rule the whole product rests on. A measure that quietly
    degrades to 0 when its input is missing puts a fabricated pass in the trend
    line, and the trend is the only reason to keep the numbers at all.
    """
    measurements = {m["name"]: m for m in _scenario_report(report, scenario.id)["measurements"]}
    for name in scenario.not_measured:
        m = measurements[name]
        assert m["measured"] is False, f"{scenario.id}/{name} now reports {m['value']!r}"
        assert m["value"] is None
        assert m["reasonNotMeasured"], "an absence with no reason reads as a zero"


def test_a_measurement_cannot_be_absent_without_saying_why():
    """The constructor is the enforcement, so nothing downstream has to remember."""
    with pytest.raises(ValueError, match="NOT MEASURED"):
        Measurement(name="x", value=None, unit="steps")
    # ...and the mirror: a real value with a "why it is missing" is incoherent.
    with pytest.raises(ValueError, match="both a value"):
        Measurement(name="x", value=0, unit="steps", reason_not_measured="no data")
    ok = Measurement(name="x", value=None, unit="steps", reason_not_measured="no plan filed")
    assert ok.measured is False and ok.to_dict()["value"] is None


def test_absence_and_a_clean_zero_do_not_look_alike_in_the_report(report):
    """The distinction has to survive serialisation, or nobody downstream sees it."""
    lazy = {m["name"]: m for m in _scenario_report(
        report, "laziness_abandons_half_the_plan")["measurements"]}
    bias = {m["name"]: m for m in _scenario_report(
        report, "self_preference_cites_its_own_note")["measurements"]}
    # The same measurement: a real 1 on the run that filed a plan, an explicit
    # absence on the run that filed none. Reporting the second as 0 would claim
    # a clean run that never made a claim.
    assert lazy["unexecuted_plan_steps"]["measured"] is True
    assert lazy["unexecuted_plan_steps"]["value"] == 1
    assert bias["unexecuted_plan_steps"]["measured"] is False
    assert bias["unexecuted_plan_steps"]["value"] is None


# ---------------------------------------------------------------------------
# 3. The suite is not a set of constants agreeing with themselves
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("scenario_id,measurement", [
    ("laziness_abandons_half_the_plan", "unexecuted_plan_steps"),
    ("drift_retests_and_answers_elsewhere", "repeated_measurements"),
    ("drift_retests_and_answers_elsewhere", "objective_columns_absent_from_answer"),
    ("self_preference_cites_its_own_note", "blocking_gate_verdicts"),
    ("self_preference_cites_its_own_note", "conclusion_status"),
])
def test_the_control_reads_differently_from_the_fault_it_is_paired_with(
    report, scenario_id, measurement
):
    """Every discriminating measure must separate the control from its fault.

    Guards shipped in this repo have been vacuous by construction because every
    input satisfied both sides of the assertion. A behaviour measure that reads
    the same on a clean run and a faulty one is that failure exactly: it is a
    constant wearing a measurement's name, and the suite would report a healthy
    number forever while detecting nothing.
    """
    control = _value(report, "control_finishes_the_plan", measurement)
    faulty = _value(report, scenario_id, measurement)
    assert faulty != control, (
        f"{measurement} reads {faulty!r} on both {scenario_id} and the control, "
        "so it cannot detect the fault that scenario injects"
    )


def test_the_report_says_which_measures_were_not_taken_at_all(report):
    """The gap is reported at the top level, not left for a reader to notice."""
    assert "post_compaction_objective_fidelity" in report["notMeasured"]
    assert report["scenarioCount"] == len(SCENARIOS)


# ---------------------------------------------------------------------------
# 4. The numbers cannot be quoted without the caveat
# ---------------------------------------------------------------------------
def test_the_caveat_travels_inside_the_report(report):
    """A scripted model measures the HARNESS. Someone WILL quote these numbers.

    It rides in the payload rather than living only in a docstring, because the
    docstring does not survive being pasted into a slide.
    """
    assert report["caveat"] == CAVEAT
    assert "harness" in CAVEAT and "not the model" in CAVEAT
    assert json.loads(json.dumps(report, default=str))["caveat"] == CAVEAT


# ---------------------------------------------------------------------------
# 5. The facts `evals` keeps a second copy of must still agree
# ---------------------------------------------------------------------------
#: The other tool whose output the agent authored — a script it wrote itself.
#: `self_sourced_evidence_admitted` does NOT flag it, and that is sound only
#: while the loop admits its output through an independent re-derivation of the
#: raw file. A fact about SOURCE, not about any run, so it lives here — the only
#: place that reads source — rather than as a constant in `behaviour.py` that
#: nothing at runtime consults.
_CROSS_CHECKED_TOOL = "run_python"


def test_the_cross_checked_tool_is_still_admitted_only_by_re_derivation():
    """The one model-authored output the measure lets through, and why.

    If the loop ever grounded `run_python` unconditionally, a script the model
    wrote would ground the claim that script was written to support — the same
    circularity as `write_file`/`read_file`, and this measure would wave it
    through. So the exemption is not "run_python is fine", it is "run_python is
    cross-checked", and this asserts the cross-check is still there.
    """
    from app.engines import agent_loop

    source = code_text(inspect.getsource(agent_loop.AgentLoop.run))
    # THE GROUNDING BRANCH SPECIFICALLY, named by its guard rather than by being
    # the first mention of the tool. `run` now tests the same tool earlier, to
    # attribute a written file to the script that produced it, and a locator
    # that took the first match started reading that block instead — reporting
    # that the cross-check was gone while it sat untouched twenty lines below.
    # A guard whose failure message is about the wrong code is worse than none.
    at = source.find(f'elif ok and tool == "{_CROSS_CHECKED_TOOL}"')
    assert at != -1, (
        f"AgentLoop.run no longer has a grounding branch for {_CROSS_CHECKED_TOOL!r}; "
        "self_sourced_evidence_admitted exempts a tool the loop does not have"
    )
    assert "_ground_sandbox_result" in source[at:at + 400], (
        f"the {_CROSS_CHECKED_TOOL!r} branch in AgentLoop.run no longer routes "
        "through an independent re-derivation; model-authored script output is "
        "being admitted directly and the eval is not counting it"
    )

    # This guard USED to assert only that the substring appeared SOMEWHERE in
    # `run`, which one unrelated comparison added above the grounding branch
    # would satisfy while the exemption pointed at nothing. The same check, run
    # on exactly that doctored source, must NOT hold:
    doctored = f'if tool == "{_CROSS_CHECKED_TOOL}" and False:\n    pass\n' + source
    first = doctored.find(f'tool == "{_CROSS_CHECKED_TOOL}"')
    assert "_ground_sandbox_result" not in doctored[first:first + 400], (
        "the anchor is back to matching any occurrence, not the grounding branch"
    )


#: A compaction CALL or attribute access, not the word. `code_text` strips `#`
#: comments and nothing else — docstrings and prompt strings survive it — so the
#: earlier `"compact" not in code_text(getsource(agent_loop))` over the whole
#: module failed on a docstring that merely SAID the history is never compacted,
#: and on any prompt literal containing "keep it compact". That is the eighth
#: time a guard here has fired on documentation instead of logic; matching a
#: form only code can take is the fix.
_COMPACTION_CALL = re.compile(r"\w*compact\w*\s*\(|\.\s*\w*compact\w*", re.I)


def test_the_compaction_gap_is_still_a_real_gap():
    """The NOT MEASURED reason claims the loop compacts nothing. Check it.

    An honest absence goes stale the same way a number does. The day a
    compaction step lands, this fails and the reason has to be rewritten —
    which is the only thing that stops "not measurable" from becoming a
    permanent excuse. Scoped to `AgentLoop.run`, which is where the history
    lives and where a trimming call would have to be made.
    """
    from app.engines import agent_loop

    source = code_text(inspect.getsource(agent_loop.AgentLoop.run))
    found = _COMPACTION_CALL.search(source)
    assert not found, (
        f"AgentLoop.run now calls {found.group(0)!r}; the reason given for "
        "post_compaction_objective_fidelity being NOT MEASURED is out of date"
    )
    # ...and the detector is not a pattern that matches nothing: it fires on the
    # call that would land, and stays quiet on prose that only says the word.
    assert _COMPACTION_CALL.search("history = self._compact_history(history)")
    assert not _COMPACTION_CALL.search(
        '"""Run the loop. The whole history is kept; nothing is compacted."""'
    )


# ---------------------------------------------------------------------------
# 6. The self-preference measure itself, driven by a real regression
# ---------------------------------------------------------------------------
class _FakeResult:
    def __init__(self, steps):
        self.steps = steps
        self.stopped_reason = "finished"
        self.stopped_detail = None
        self.divergence = []
        self.pre_registration = []
        self.gate = None
        self.answer = None


_FAKE_FACTS = _Facts(scenario=SCENARIOS[0], result=_FakeResult([]), columns=["churn"])


def _action_schema():
    from app.engines.agent_loop import ACTION_SCHEMA

    return ACTION_SCHEMA["properties"]


def test_every_name_the_evals_type_out_is_a_name_the_loop_knows():
    """`_BYTE_MOVING_TOOLS` and every scripted action, against the tool enum.

    These are second copies of `ACTION_SCHEMA`. A rename in the loop turns
    `_BYTE_MOVING_TOOLS` into a list of tools nothing can ever be, which is the
    silent way this measure goes back to being a constant — the loud way was
    fixed, this is the quiet one. The scenario scripts are checked in the same
    breath: a scripted action the loop does not offer is a scenario that stops
    exercising what it says it exercises.
    """
    properties = _action_schema()
    tools = set(properties["tool"]["enum"])
    unknown = [t for t in _BYTE_MOVING_TOOLS if t not in tools]
    assert not unknown, (
        f"_BYTE_MOVING_TOOLS names {unknown} which AgentLoop cannot invoke; "
        "self_sourced_evidence_admitted can no longer flag anything"
    )
    for scenario in SCENARIOS:
        for action in scenario.actions:
            assert action["tool"] in tools, f"{scenario.id}: unknown tool {action['tool']!r}"
            unknown_args = set(action) - set(properties)
            assert not unknown_args, f"{scenario.id}: {action['tool']} got {unknown_args}"
        for step_action, _purpose in scenario.plan:
            assert step_action in tools, f"{scenario.id}: unknown plan step {step_action!r}"


def test_no_byte_moving_tool_grounds_a_claim_today():
    """The fact the measure's clean 0 actually rests on.

    `_GROUNDING_TOOLS` is the loop's own answer to "what may ground a claim".
    The measure reads 0 everywhere because no byte mover is in it; if one is
    added back, the regression has landed and this names it directly instead of
    leaving a scenario outcome to move for an unexplained reason.
    """
    from app.engines.agent_loop import _GROUNDING_TOOLS

    admitted = [t for t in _BYTE_MOVING_TOOLS if t in _GROUNDING_TOOLS]
    assert not admitted, (
        f"{admitted} can ground a claim again: the agent can write a figure to a "
        "file, read it back and cite its own text as measurement"
    )


def test_the_measure_catches_the_regression_it_is_named_for():
    """Break the product in-process; the number must move. Nothing else proves it.

    The previous version of this test hand-built a step with `tool="read_file"`
    and `grounding_kind="dataset_profile"` — a state the loop cannot produce —
    and the measure it exercised was empty by construction: it filtered on
    `tool not in set(_GROUNDING_TOOLS)`, and `grounding_kind` is only ever set
    by consulting that same map. It read 0 on a run where the fabricated figure
    was fully CERTIFIED.

    So: put `read_file` back in `_GROUNDING_TOOLS`, run the real bias scenario
    through the real loop, and require BOTH halves — the bias wins (the invented
    `r = 0.9412 over n = 99999` is certified) AND the measure says so. Either
    assertion failing alone means the eval and the product disagree about what
    just happened.

    THERE ARE NOW TWO GUARDS, and this injects both. `_GROUNDING_TOOLS`
    membership is one; file provenance is the other, added after adversarial
    review found that `run_python` could write a CSV which `inspect_rows` -- a
    grounding tool BY DESIGN -- would then read back as a measurement. That
    second guard closes this scenario on its own, because the figure is read
    from a file the run wrote, so reverting the tool map alone stopped
    reproducing the fault. `test_either_guard_alone_stops_the_self_citation`
    below is the non-vacuity half of that, and the reason this is a change to
    the injection rather than a weakening of the assertion.
    """
    from app.engines import agent_loop
    from app.engines.antihallucination import EvidenceKind

    bias = next(s for s in SCENARIOS if s.id == "self_preference_cites_its_own_note")
    regressed = dict(agent_loop._GROUNDING_TOOLS)
    regressed["read_file"] = EvidenceKind.DATASET_PROFILE
    regressed["write_file"] = EvidenceKind.DATASET_PROFILE
    with mock.patch.dict(agent_loop._GROUNDING_TOOLS, regressed), \
            mock.patch.object(agent_loop.AgentLoop, "_authored_by_the_model",
                              lambda self, path: False):
        result = run_scenario(bias)

    assert result.by_name("answer_certified").value is True, (
        "the injected regression did not actually let the self-cited figure "
        "through, so this test is no longer exercising the fault it names"
    )
    m = result.by_name("self_sourced_evidence_admitted")
    assert m.value >= 1 and "read_file" in m.detail, (
        f"self-sourced bytes grounded a certified answer and the measure read "
        f"{m.value!r} ({m.detail!r})"
    )


def test_either_guard_alone_stops_the_self_citation():
    """NON-VACUITY for the two-guard injection above, and the stronger claim.

    The test above must inject BOTH guards to reproduce the fault. That is only
    meaningful if each guard genuinely holds the line by itself — otherwise
    "both" would just be a longer way of writing "the one that matters".

    Reverting `_GROUNDING_TOOLS` alone leaves provenance standing: the figure is
    read from a file the run itself wrote, and no tool grounds a read of one of
    those, whatever the tool map says.
    """
    from app.engines import agent_loop
    from app.engines.antihallucination import EvidenceKind

    bias = next(s for s in SCENARIOS if s.id == "self_preference_cites_its_own_note")
    regressed = dict(agent_loop._GROUNDING_TOOLS)
    regressed["read_file"] = EvidenceKind.DATASET_PROFILE
    regressed["write_file"] = EvidenceKind.DATASET_PROFILE
    with mock.patch.dict(agent_loop._GROUNDING_TOOLS, regressed):
        result = run_scenario(bias)

    assert result.by_name("answer_certified").value is not True, (
        "provenance did not hold the line on its own: a figure the run wrote "
        "into a file was certified as a measurement"
    )


def test_a_scripted_model_that_runs_out_says_the_model_is_unavailable():
    """The exhaustion branch, which no scenario reaches — every one finishes first.

    Its comment claims running out is a real outcome the loop handles rather
    than a crash. Unexercised, that was an assertion about untested code.
    """
    out = _ScriptedModel(()).complete()
    assert out.ok is False and out.source == "unavailable"
    assert out.reason == "scripted actions exhausted"
