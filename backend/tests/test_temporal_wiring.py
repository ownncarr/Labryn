"""The temporal engines must be REACHED, and the cross-sectional path must not move.

`timeseries.py` (862 lines) and `leadlag.py` (607) shipped verified, tested and
with zero callers, while `test_hypothesis` kept answering ordered data with a
Pearson r. Measured THROUGH THIS TOOL, 200 pairs of independent random walks at
n=300 (`scratchpad/c4_tool_probe.py`):

    before   88.0% reported significant  (and 89-99% on genuinely related pairs,
                                          i.e. no discrimination at all)
    after     4.5% (level 1.0% + first differences 3.5%), power 100% on a real
                   differenced relationship, 85% on a level one with AR(0.9)
                   errors

Every test here covers one branch that did not exist, and fails if that branch
is deleted. The cross-sectional assertions are the other half: a frame with no
time axis must behave exactly as it did before any of this.
"""
import numpy as np
import pandas as pd
import pytest

from conftest import observation_has

from app.engines.agent_loop import ACTION_SCHEMA, AgentLoop

PID = "proj-temporal"


@pytest.fixture()
def loop(temp_workspace):
    (temp_workspace / PID).mkdir(parents=True, exist_ok=True)
    # A turn that ASKED for a model. `train_model` is now gated on
    # `consent.gate(KIND_MODEL, ...)` because a trained model persists, and a
    # loop built with no Understanding reads as UNREADABLE and offers instead
    # of training. These tests are about the walk-forward record, not about
    # consent, so the fixture supplies the turn that makes training reachable.
    from app.engines.understanding import Intent, Understanding

    asked = Understanding(
        restatement="train a model on this", user_goal="a model", reasoning="",
        intents=[Intent(kind="operate", ask="train a model on this")],
        method="model", asks_to_create="model",
    )
    return AgentLoop(PID, save_pipeline=False, understanding=asked)


def _write(frame: pd.DataFrame, name: str = "d.csv") -> str:
    from app.config import settings

    frame.to_csv(settings.WORKSPACE_ROOT / PID / name, index=False)
    return name


def _dates(n):
    return pd.date_range("2015-01-01", periods=n, freq="D")


def _ar(n, phi, rng, scale=1.0):
    e = rng.normal(size=n) * scale
    out = np.zeros(n)
    for i in range(1, n):
        out[i] = phi * out[i - 1] + e[i]
    return out


def _random_walks(n=300, seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "date": _dates(n),
        "x": np.cumsum(rng.normal(size=n)),
        "y": np.cumsum(rng.normal(size=n)),
    })


def _stationary_pair(n=240, seed=0):
    """Both series clearly stationary, errors mildly autocorrelated — the case
    HAC exists for. Verified: temporal_verdict "stationary", se newey_west."""
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    return pd.DataFrame({"date": _dates(n), "x": x, "y": 0.6 * x + _ar(n, 0.3, rng)})


def _cross_sectional(n=240, seed=9):
    """No column here orders the rows: `id` is a measurement, not a clock."""
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    return pd.DataFrame({
        "id": rng.normal(size=n) * 100,
        "x": x,
        "y": 0.5 * x + rng.normal(size=n),
        "tier": rng.choice(["a", "b"], size=n),
    })


# ---------------------------------------------------------------------------
# 1. Routing: ordered -> timeseries, everything else unchanged
# ---------------------------------------------------------------------------
def test_ordered_rows_go_to_the_temporal_test(loop):
    obs, ok, err = loop._execute(
        "test_hypothesis", {"path": _write(_stationary_pair()), "feature": "x", "target": "y"}, 0
    )
    assert ok and err is None
    assert obs.startswith("TEST: timeseries"), obs[:200]
    assert "order_by=date" in obs
    # The fields that make the result readable as a temporal one, not a
    # relabelled OLS: without them the caller cannot tell an honest HAC p-value
    # from the i.i.d. one it replaced.
    assert "TEMPORAL VERDICT: stationary" in obs
    assert "newey_west" in obs
    assert "effective n:" in obs


def test_two_random_walks_are_refused_and_the_refusal_is_a_result(loop):
    """88% -> refused. `refused` is a RESULT: ok=True, with the reason and the
    differenced fit, because a previous integration reported it as a crash."""
    obs, ok, err = loop._execute(
        "test_hypothesis", {"path": _write(_random_walks()), "feature": "x", "target": "y"}, 0
    )
    assert ok is True and err is None, "a refusal is an answer, not an execution failure"
    assert "status=refused" in obs
    assert "REFUSED" in obs and "not a failure" in obs
    assert "unit root" in obs or "non-stationary" in obs, "the reason must be shown"
    # The differenced fallback is what takes power from 29% to 96.5% when the
    # level fit is refused. A refusal that hides its own answer is unusable.
    assert "ON FIRST DIFFERENCES" in obs
    assert "differenced p =" in obs
    # The differenced fit is a test SPENT. Leaving it out of the correction
    # denominator understates the false-discovery rate the run owes.
    assert '"n_tests": 1' in obs


def test_the_cross_sectional_path_does_not_move(loop):
    """No order column -> the exact bivariate branch that ran before."""
    frame = _cross_sectional()
    obs, ok, err = loop._execute(
        "test_hypothesis", {"path": _write(frame), "feature": "x", "target": "y"}, 0
    )
    assert ok and err is None
    assert obs.startswith("TEST: pearson"), obs[:200]
    assert "timeseries" not in obs.splitlines()[0]

    # And the number is still the one `verification_engine` computes directly.
    from app.engines.verification_engine import pearson_diagnostics

    direct = pearson_diagnostics(frame["x"], frame["y"])
    assert observation_has(obs, "pearson_r", direct["pearson_r"])


def test_controls_with_no_order_column_still_go_to_multivariate(loop):
    obs, ok, err = loop._execute(
        "test_hypothesis",
        {"path": _write(_cross_sectional()), "feature": "x", "target": "y",
         "controls": ["tier"]},
        0,
    )
    assert ok and err is None
    assert obs.startswith("TEST: multivariate"), obs[:200]


def test_stratify_by_stays_cross_sectional_even_on_ordered_rows(loop):
    """`timeseries` does not estimate a within-level reversal. Silently dropping
    `stratify_by` would answer a different question than the one asked."""
    frame = _stationary_pair()
    frame["tier"] = ["a", "b"] * (len(frame) // 2)
    obs, ok, err = loop._execute(
        "test_hypothesis",
        {"path": _write(frame), "feature": "x", "target": "y", "stratify_by": "tier"},
        0,
    )
    assert ok and err is None
    assert obs.startswith("TEST: multivariate"), obs[:200]
    assert "REVERSAL:" in obs


def test_the_column_under_test_is_never_used_as_the_clock(loop):
    """`year` is the FEATURE here. Sorting the rows by the very variable whose
    effect is being estimated, and calling it the time axis, would answer a
    question nobody asked — so the detector is told to skip the columns the
    test names."""
    rng = np.random.default_rng(1)
    n = 120
    year = np.repeat(np.arange(1980, 2010), 4)[:n]
    frame = pd.DataFrame({"year": year, "y": 0.5 * year + rng.normal(size=n)})
    obs, ok, err = loop._execute(
        "test_hypothesis", {"path": _write(frame), "feature": "year", "target": "y"}, 0
    )
    assert ok and err is None
    assert obs.startswith("TEST: pearson"), obs[:200]
    assert loop.ledger.time_points() == 0


# ---------------------------------------------------------------------------
# 2. time_points — the one line that unblocks a TRUE temporal sentence
# ---------------------------------------------------------------------------
def test_an_ordered_test_stamps_the_time_points_on_the_ledger(loop):
    assert loop.ledger.time_points() == 0
    loop._execute(
        "test_hypothesis", {"path": _write(_stationary_pair()), "feature": "x", "target": "y"}, 0
    )
    assert loop.ledger.time_points() == 240, (
        "with no producer for time_points every unhedged temporal sentence is UNGROUNDED, "
        "which zeroes the whole answer's confidence"
    )


def test_a_cross_sectional_test_stamps_no_time_points(loop):
    loop._execute(
        "test_hypothesis", {"path": _write(_cross_sectional()), "feature": "x", "target": "y"}, 0
    )
    assert loop.ledger.time_points() == 0, "a snapshot cannot license a trend"


def test_the_temporal_result_grounds_a_true_temporal_sentence(loop):
    """End to end through the gate: the sentence used to block on a time series."""
    from app.engines.antihallucination import AntiHallucinationEngine

    loop._execute(
        "test_hypothesis", {"path": _write(_stationary_pair()), "feature": "x", "target": "y"}, 0
    )
    gate = AntiHallucinationEngine().check(
        "x rose steadily over the period covered by the data.", loop.ledger
    )
    temporal = [v for v in gate.verdicts if v.claim.kind.value == "temporal"]
    assert temporal, "the sentence must reach the temporal judge at all"
    assert all(v.verdict.value == "grounded" for v in temporal), [v.reason for v in temporal]


# ---------------------------------------------------------------------------
# 3. Adjudication: the temporal result must be JUDGED, not shrugged at
# ---------------------------------------------------------------------------
def _register(loop, **over):
    action = {
        "tool": "record_hypothesis", "feature": "x", "target": "y",
        "hypothesis": "x is positively associated with y",
        "falsifier": "the coefficient is <= 0",
        "direction": "positive", "effect_measure": "coefficient",
        "falsifiers": [{"statistic": "coefficient", "comparator": "<=", "threshold": 0.0}],
    }
    action.update(over)
    loop._execute("record_hypothesis", action, 0)


def test_a_refused_temporal_fit_adjudicates_assumption_violated(loop):
    _register(loop)
    obs, ok, _ = loop._execute(
        "test_hypothesis", {"path": _write(_random_walks()), "feature": "x", "target": "y"}, 1
    )
    assert ok
    assert "VERDICT: ASSUMPTION_VIOLATED" in obs, obs[-1200:]


def test_an_ok_temporal_fit_is_adjudicated_not_inconclusive(loop):
    """`observed_from_result` reads the FitResult shape by its `reversal` key.
    Without the view the loop hands it, every temporal verdict is INCONCLUSIVE —
    a wired engine whose verdicts are all "no answer" is not wired."""
    _register(loop)
    obs, ok, _ = loop._execute(
        "test_hypothesis", {"path": _write(_stationary_pair()), "feature": "x", "target": "y"}, 1
    )
    assert ok
    assert "VERDICT: SUPPORTED" in obs, obs[-1200:]
    assert "INCONCLUSIVE" not in obs


def test_a_walk_forward_failure_downgrades_supported_to_in_sample_only(loop):
    """`SUPPORTED_IN_SAMPLE_ONLY` had no production producer: `_adjudicate`
    never passed `robustness=`."""
    _register(loop)
    loop._walk_forward["y"] = {
        "ran": True, "verdict": "NOT_ROBUST",
        "sentence": "a seasonal-naive baseline matched it in the most recent window.",
    }
    obs, ok, _ = loop._execute(
        "test_hypothesis", {"path": _write(_stationary_pair()), "feature": "x", "target": "y"}, 1
    )
    assert ok
    assert "VERDICT: SUPPORTED_IN_SAMPLE_ONLY" in obs, obs[-1200:]
    assert "seasonal-naive baseline" in obs


def test_a_walk_forward_on_another_target_does_not_downgrade(loop):
    """A model of `revenue` says nothing about a hypothesis regarding `y`."""
    _register(loop)
    loop._walk_forward["revenue"] = {"ran": True, "verdict": "NOT_ROBUST", "sentence": "nope"}
    obs, ok, _ = loop._execute(
        "test_hypothesis", {"path": _write(_stationary_pair()), "feature": "x", "target": "y"}, 1
    )
    assert ok
    assert "VERDICT: SUPPORTED —" in obs or "VERDICT: SUPPORTED\n" in obs
    assert "SUPPORTED_IN_SAMPLE_ONLY" not in obs


def test_train_model_records_its_walk_forward_report(loop, monkeypatch):
    """The report is produced in exactly one place; if the loop does not keep it,
    the adjudicator can never see it."""
    class _Registry:
        def invoke(self, capability, **kwargs):
            assert capability == "model_train"
            return {
                "models": [], "target": "y",
                "walkForward": {"ran": True, "verdict": "NOT_ROBUST", "sentence": "s"},
            }

    loop.registry = _Registry()
    _obs, ok, _err = loop._execute("train_model", {"path": "d.csv", "target": "y"}, 0)
    assert ok
    assert loop._walk_forward["y"]["verdict"] == "NOT_ROBUST"


def test_a_walk_forward_that_did_not_run_is_not_recorded(loop):
    class _Registry:
        def invoke(self, capability, **kwargs):
            return {"models": [], "target": "y",
                    "walkForward": {"ran": False, "reason": "skipped on budget"}}

    loop.registry = _Registry()
    loop._execute("train_model", {"path": "d.csv", "target": "y"}, 0)
    assert loop._walk_forward == {}, "a skipped gate is not a failed one"


# ---------------------------------------------------------------------------
# 4. test_precedence — the vision's headline question, askable at last
# ---------------------------------------------------------------------------
def test_precedence_is_a_tool_the_model_can_choose(loop):
    assert "test_precedence" in ACTION_SCHEMA["properties"]["tool"]["enum"]
    for arg in ("order_by", "max_lag", "feature", "target", "controls"):
        assert arg in ACTION_SCHEMA["properties"], arg


def test_precedence_runs_and_reports_a_direction(loop):
    rng = np.random.default_rng(4)
    n = 240
    lead = rng.normal(size=n)
    follow = np.concatenate([[0.0, 0.0], 0.8 * lead[:-2]]) + rng.normal(size=n) * 0.5
    frame = pd.DataFrame({"date": _dates(n), "x": lead, "y": follow})
    obs, ok, err = loop._execute(
        "test_precedence", {"path": _write(frame), "feature": "x", "target": "y"}, 0
    )
    assert ok and err is None
    assert obs.startswith("PRECEDENCE: "), obs[:200]
    assert "order_by=date" in obs
    assert "CROSS-CORRELATION: peak at lag" in obs
    assert "NOT causation" in obs
    # Every verdict arrives with what it MEANS for a report.
    from app.engines.agent_loop import _PRECEDENCE_MEANING

    direction = obs.split()[1]
    assert _PRECEDENCE_MEANING[direction] in obs


def test_precedence_grounds_only_its_headline_numbers(loop):
    """The 25-entry rho profile must not enter the grounding pool: a claim is
    checked against these numbers, and two dozen incidental correlations is how
    a fabricated figure finds a match."""
    rng = np.random.default_rng(6)
    n = 200
    x = rng.normal(size=n)
    frame = pd.DataFrame({"date": _dates(n), "x": x, "y": np.roll(x, 2) + rng.normal(size=n)})
    loop._execute("test_precedence", {"path": _write(frame), "feature": "x", "target": "y"}, 0)
    text = loop.ledger.grounding_text()
    assert "peak_lag=" in text and "peak_rho=" in text
    assert "profile" not in text, "the whole lag profile must not be admitted"


def test_precedence_refuses_rows_that_are_not_ordered(loop):
    """Precedence is a statement about ORDER. File position is not one."""
    obs, ok, err = loop._execute(
        "test_precedence", {"path": _write(_cross_sectional()), "feature": "x", "target": "y"}, 0
    )
    assert ok is False and err == "InvalidArguments"
    assert "ordered in time" in obs


def test_precedence_needs_both_columns(loop):
    obs, ok, err = loop._execute(
        "test_precedence", {"path": _write(_stationary_pair()), "feature": "x"}, 0
    )
    assert ok is False and err == "InvalidArguments"


def test_precedence_reports_a_missing_column_by_name(loop):
    obs, ok, err = loop._execute(
        "test_precedence",
        {"path": _write(_stationary_pair()), "feature": "x", "target": "nope"}, 0,
    )
    assert ok is False and err == "InvalidArguments"
    assert "nope" in obs


def test_reflects_reads_as_a_finding_not_as_a_failure(loop):
    """The demo's fourth hypothesis has REFLECTS as its ANSWER. A tool that
    presented it as a null result would send the model back to the correlation
    that cannot tell the two worlds apart."""
    from app.engines.agent_loop import _PRECEDENCE_MEANING

    assert _PRECEDENCE_MEANING["REFLECTS"].startswith("FINDING:")
    assert "not as a failure" in _PRECEDENCE_MEANING["REFLECTS"]
    # Every verdict leadlag can return has a sentence a report can carry.
    from app.engines import leadlag

    for verdict in ("PREDICTS", "REFLECTS", "BIDIRECTIONAL", "CONTEMPORANEOUS",
                    "DIRECTION_UNRESOLVED", "NO_RELATIONSHIP", "ASSUMPTION_VIOLATED"):
        assert _PRECEDENCE_MEANING.get(verdict), verdict
    assert leadlag.REFLECTS


def test_precedence_declares_the_tests_it_spent(loop):
    """Two nested F tests ran. An FDR figure that quietly ignores them is worse
    than no figure at all — the loop already says so for run_python."""
    frame = _stationary_pair()
    loop._execute("test_precedence", {"path": _write(frame), "feature": "x", "target": "y"}, 0)
    assert [u["source"] for u in loop.uncounted_tests] == ["test_precedence"]
    assert loop.uncounted_tests[0]["detected_call_sites"] == 2
