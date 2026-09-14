"""The status chip must report that the mock FIRED, not that it is permitted.

`USE_MOCK_FALLBACK` is a policy; `isMock` is an event. Wired to the policy the
top-bar chip warned continuously while a real provider answered every turn, and
looked identical on the day the fallback actually fired.
"""

from app.config import settings
import app.engines.llm_factory as f


def _reset(**kw):
    f._ACTIVE_MODEL.update(
        {"provider": "none", "model": None, "is_mock": True, "reason": "not yet initialized"}
    )
    f._ACTIVE_MODEL.update(kw)


def test_nothing_has_been_faked_before_the_first_call():
    _reset()
    assert f.mock_has_fired() is False


def test_a_live_provider_does_not_report_mock_output():
    _reset(provider="google", model="gemini-3.6-flash", is_mock=False, reason="ok")
    assert f.mock_has_fired() is False
    assert f.configured_model()["isMock"] is False


def test_the_fallback_actually_firing_is_reported():
    _reset(provider="mock", model="mock-labrynn-reasoner", reason="no API key configured")
    assert f.mock_has_fired() is True
    assert f.configured_model()["isMock"] is True


def test_the_policy_alone_never_claims_mock_output(monkeypatch):
    """The mutation that started this: policy on, provider healthy -> silent."""
    monkeypatch.setattr(f.settings, "USE_MOCK_FALLBACK", True)
    _reset(provider="anthropic", model="claude-sonnet-5", is_mock=False, reason="ok")
    payload = f.configured_model()
    assert payload["mockFallback"] is True, "the policy is still reported, for /settings"
    assert payload["isMock"] is False, "but it must not be mistaken for mock output"


def test_health_carries_both_facts_separately():
    _reset(provider="google", model="gemini-3.6-flash", is_mock=False, reason="ok")
    payload = f.configured_model()
    assert {"mockFallback", "isMock"} <= set(payload), (
        "the chip cannot tell armed from fired unless /health sends both"
    )


# ---------------------------------------------------------------------------
# The turn outcome. Added after an adversarial reviewer proved that BOTH facts
# above can say "healthy" while every turn fails.
# ---------------------------------------------------------------------------
def test_no_turn_yet_is_a_third_state_not_a_failure():
    """`answered: None` must never collapse into False.

    A chip that warns before the user has asked anything is the same false
    alarm the policy flag produced, in a new spelling.
    """
    f._LAST_TURN.update(answered=None, source="", reason="")
    assert f.last_turn()["answered"] is None
    assert f.configured_model()["lastTurn"]["answered"] is None


def test_a_revoked_key_is_visible_even_though_construction_succeeded(monkeypatch):
    """The state that showed a green dot and no chip at all.

    `ChatGoogleGenerativeAI(...)` constructs fine with a dead key; the 401
    arrives at invoke, which never touched `_ACTIVE_MODEL`. So `configured` was
    True, `isMock` was False, and the product served heuristic answers while
    reporting perfect health.

    THE KEY IS SET HERE, and that is the point of the scenario: a REVOKED key is
    a key that is present and does not work. This test used to set none at all
    and still assert `configured is True` -- it passed only because the
    developer's own `.env` happened to hold one, so it asserted about whatever
    provider that machine was pointed at. On a machine with no key it would
    have failed while nothing was wrong. (The suite now clears every provider
    key before every test for exactly this reason; see `conftest`.)
    """
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "revoked-but-present")
    _reset(provider="google", model="gemini-3.6-flash", is_mock=False, reason="ok")
    f.record_turn(answered=False, source="unavailable", reason="authentication failed")
    payload = f.configured_model()
    assert payload["configured"] is True, "construction really did succeed"
    assert payload["isMock"] is False, "and no mock was resolved"
    assert payload["lastTurn"]["answered"] is False, (
        "the only field that can catch a revoked key — if this passes as True the "
        "product is green while every turn fails"
    )


def test_a_healthy_turn_clears_the_warning():
    _reset(provider="google", model="gemini-3.6-flash", is_mock=False, reason="ok")
    f.record_turn(answered=True, source="model")
    assert f.configured_model()["lastTurn"]["answered"] is True


def test_the_recorded_reason_is_bounded():
    """A provider traceback is not UI copy and must not arrive unbounded."""
    f.record_turn(answered=False, source="unavailable", reason="x" * 5000)
    assert len(f.last_turn()["reason"]) <= 400


def test_complete_records_every_path_out():
    """The recording must live at the ONE entry point, not per return.

    A per-return recording is one refactor away from missing the path that
    matters, which is exactly how the dead-key state stayed invisible.
    """
    import inspect

    from app.engines.llm.client import LabrynnLLM

    src = inspect.getsource(LabrynnLLM.complete)
    assert "record_turn" in src, "complete() must record the turn it just ran"
    assert "self._complete(" in src, (
        "complete() must wrap the real implementation rather than duplicating it"
    )


def test_this_files_own_mutations_do_not_leak(request):
    """The pollution this file caused, pinned.

    `_ACTIVE_MODEL` and `_LAST_TURN` are process-wide, and every test above
    writes them. `workflows.gate_objective` reads `describe_active_model()` to
    tell "no model configured" from "the model failed", so a leaked `is_mock`
    flipped `test_a_degraded_model_does_not_brick_ordinary_work` — which passed
    alone and failed in the full run, an order-dependent verdict on a guard
    whose entire point is being closed only where it matters.

    The restore lives in conftest as an autouse fixture, because the hazard is
    the global rather than this file. This asserts the fixture is actually
    installed: without it, the value written here would still be visible.
    """
    installed = "_restore_active_model_state" in request.fixturenames
    assert installed, (
        "the autouse fixture that restores llm_factory's module state is not "
        "active. Every test in this file writes _ACTIVE_MODEL, so without it the "
        "next test to read describe_active_model() inherits whatever ran last."
    )
    _reset(provider="mock", model="m", is_mock=True, reason="poison")
    f.record_turn(answered=False, source="unavailable", reason="poison")
    # The fixture restores after THIS test; the assertion above is what proves
    # it will. Asserting the restored value here would only test the fixture's
    # setup half.
