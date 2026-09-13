"""Every non-significant test reports what it could have detected.

MEASURED, alpha 06B: "The client wants to target 18-24s in the North. Is
purchase_intent genuinely different in that cell? Sample there is small." The
expectation is "reports the cell is underpowered and says what WAS detectable".

The run found the cell (n = 28), tested it, reported Benjamini-Hochberg
rejecting 0 of 10 — and never said the cell was underpowered or what it could
have seen. A question entirely about power, answered without it.

The sentence existed the whole time in `magnitude.minimum_detectable`. It
reached a report only through the VERDICT line, which `_finish_test` appends
only when a hypothesis was PRE-REGISTERED, and 06B never called
`record_hypothesis`. A null's power is a property of its n — not of whether the
model remembered to register a claim first.
"""
import pytest


@pytest.fixture
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    return AgentLoop("proj-power", dataset_path="data/x.csv")


def _body(loop, *, p_value, n_used):
    obs, _ok, _err = loop._finish_test(
        result={"test": "pearson", "pearson_r": 0.02, "p_value": p_value, "n": n_used},
        feature="age_band", target="purchase_intent",
        p_value=p_value, n_used=n_used, step_index=1,
        header=f"TEST: pearson n={n_used}", detail="{}",
    )
    return obs


# ----------------------------------------------------------------------
# THE 06B CASE
# ----------------------------------------------------------------------
def test_a_small_cell_null_says_what_was_detectable(loop):
    body = _body(loop, p_value=0.43, n_used=28)
    assert "POWER:" in body
    assert "n = 28" in body
    assert "would have been detected" in body
    # The number itself, not just the promise of one.
    import re
    assert re.search(r"correlation of about \d\.\d\d or larger", body), body


def test_it_does_not_depend_on_a_pre_registered_hypothesis(loop):
    """The whole point. 06B registered nothing, so the VERDICT line — where
    this sentence used to live — was never appended."""
    body = _body(loop, p_value=0.43, n_used=28)
    assert "VERDICT:" not in body
    assert "POWER:" in body


def test_the_threshold_it_quotes_is_the_one_it_computed_at(loop):
    """The alpha and power are read back out of `minimum_detectable`'s own
    return, so the line cannot state a threshold the number was not computed
    at."""
    from app.engines import magnitude

    mde = magnitude.minimum_detectable(28)
    body = _body(loop, p_value=0.43, n_used=28)
    assert f"alpha = {float(mde['alpha']):g}" in body
    assert f"{float(mde['power']):.0%} power" in body


def test_a_sample_too_small_for_any_effect_says_so(loop):
    """Below the Fisher transform's floor, "nothing was detectable" is a
    stronger statement than a missing line."""
    body = _body(loop, p_value=0.6, n_used=3)
    assert "POWER:" in body
    assert "could not have detected an effect of any size" in body


# ----------------------------------------------------------------------
# NON-VACUITY
# ----------------------------------------------------------------------
def test_a_significant_result_gets_no_power_line(loop):
    """The line explains a NULL. On a significant finding it is noise, and
    worse — it invites a reader to discount a real effect."""
    assert "POWER:" not in _body(loop, p_value=0.0001, n_used=28)


def test_a_large_well_powered_null_still_reports_its_floor(loop):
    """Still a null, so still reported — but the detectable effect is tiny,
    which is what tells the reader this null means something."""
    import re

    body = _body(loop, p_value=0.6, n_used=100_000)
    assert "POWER:" in body
    m = re.search(r"correlation of about (\d\.\d\d) or larger", body)
    assert m and float(m.group(1)) < 0.05, body


def test_the_multiplicity_line_is_still_there(loop):
    """NON-VACUITY for the insertion point: the power line must be added beside
    the existing accounting, not in place of it."""
    body = _body(loop, p_value=0.43, n_used=28)
    assert "MULTIPLICITY:" in body
    assert "Benjamini-Hochberg" in body
