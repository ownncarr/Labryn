"""Every stratum is a comparison, and each one used to count as zero.

`stratify_by` re-estimates the effect inside each level of a column — the
standard way to look at subgroups. A single call over six regions is six
chances for one of them to clear p < 0.05, and the false-discovery denominator
saw ONE. So the Benjamini-Hochberg figure printed beside the result was
computed over a count that understated the tests actually performed.

That is worse than reporting no correction at all: it carries the authority of
a correction while being the wrong number.

MEASURED on `survey_wave`, whose entire trap is 6 x 5 x 4 = 120 subgroup cells
with no true effect anywhere in them — the shape where an uncorrected subgroup
scan finds something every time.
"""
import pytest

from app.engines.agent_loop import AgentLoop


def _stratified(*p_values, by="region"):
    """A `multivariate.analyse` result shaped the way the real one is."""
    return {
        "stratified": {
            "by": by,
            "strata": [
                {"level": f"L{i}", "focal": {"p_value": p, "estimate": 0.1,
                                             "effect_measure": "coefficient", "n": 200}}
                for i, p in enumerate(p_values)
            ],
        }
    }


@pytest.fixture()
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    return AgentLoop("proj-strata")


def _finish(loop, result, p=0.04):
    return loop._finish_test(
        result=result, feature="wave", target="favourability", p_value=p,
        n_used=900, step_index=1, header="TEST", detail="",
    )


# ----------------------------------------------------------------------
def test_each_stratum_enters_the_denominator(loop):
    _finish(loop, _stratified(0.2, 0.4, 0.01, 0.6, 0.9, 0.3))
    # 1 overall + 6 strata
    assert len(loop.tests_run) == 7
    assert sum(1 for t in loop.tests_run if t["source"] == "stratum") == 6


def test_the_denominator_says_where_it_came_from(loop):
    observation, _ok, _err = _finish(loop, _stratified(0.2, 0.01, 0.5))
    assert "3 from strata" in observation
    assert "1 from test_hypothesis" in observation


def test_a_stratum_with_no_estimate_is_not_counted(loop):
    """A level with too few rows produced no p-value. Counting it would inflate
    the denominator, which is the opposite error and just as wrong."""
    result = _stratified(0.2, 0.3)
    result["stratified"]["strata"].append({"level": "L9", "reason": "too few rows"})
    result["stratified"]["strata"].append({"level": "L8", "focal": {"p_value": None}})
    _finish(loop, result)
    assert sum(1 for t in loop.tests_run if t["source"] == "stratum") == 2


def test_an_unstratified_test_is_unchanged(loop):
    observation, _ok, _err = _finish(loop, {"stratified": {}})
    assert len(loop.tests_run) == 1
    assert "0 from strata" in observation


def test_the_correction_actually_moves_with_the_strata(loop):
    """NON-VACUITY. If the strata were recorded but not used, the adjusted
    p-values would be identical to the unstratified case."""
    bare = AgentLoop("proj-bare")
    bare_obs, _o, _e = bare._finish_test(
        result={}, feature="wave", target="fav", p_value=0.04,
        n_used=900, step_index=1, header="TEST", detail="")

    wide_obs, _o, _e = _finish(loop, _stratified(*[0.04] * 20))
    assert bare_obs != wide_obs
    assert "20 from strata" in wide_obs
    assert len(loop.tests_run) > len(bare.tests_run)


def test_many_strata_do_not_crash_the_correction(loop):
    """The survey trap is 120 cells."""
    observation, _ok, _err = _finish(loop, _stratified(*[0.03] * 120))
    assert "120 from strata" in observation
    assert len(loop.tests_run) == 121
