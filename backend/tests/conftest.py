"""Shared fixtures.

Every test that touches the workspace gets an isolated temp root so runs never
read or clobber real project data.
"""
import pytest

from app.config import settings


@pytest.fixture()
def temp_workspace(tmp_path, monkeypatch):
    """Point settings.WORKSPACE_ROOT at an isolated directory for one test."""
    root = tmp_path / "workspace"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    return root


# Every provider key the factory can route on. Adding a provider without
# adding it here silently turns every degradation test into a LIVE test that
# bills a real API — which is exactly what happened when GEMINI_API_KEY landed.
PROVIDER_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY")


@pytest.fixture()
def no_llm(monkeypatch):
    """Force the no-provider path deterministically."""
    for key in PROVIDER_KEYS:
        monkeypatch.setattr(settings, key, "")
    monkeypatch.setattr(settings, "USE_MOCK_FALLBACK", True)


@pytest.fixture(autouse=True)
def _restore_active_model_state():
    """Snapshot and restore `llm_factory`'s module state around every test.

    `_ACTIVE_MODEL` and `_LAST_TURN` are process-wide by design — they record
    what the LAST `get_llm()` resolved to and whether the LAST turn was
    answered, which is exactly the kind of fact that cannot live on an
    instance. That makes them a shared mutable global, and a test that writes
    one changes the verdict of every test that runs after it.

    Measured: `test_mock_state_is_not_the_policy.py` left `_ACTIVE_MODEL` with
    `is_mock=True`, and `workflows.gate_objective` reads
    `describe_active_model()` to decide whether a degraded reading means "no
    model configured" or "the model failed". So
    `test_a_degraded_model_does_not_brick_ordinary_work` passed alone in 3.4s
    and FAILED in the full run — an order-dependent verdict on a guard whose
    whole job is "closed where it matters, not closed everywhere". By this
    suite's own standard that is not evidence in either direction: it would
    pass against a broken guard, or fail against a working one, and the suite
    could not tell you which.

    Autouse and suite-wide rather than fixed in the offending file, because the
    hazard is the global, not that one test. The next test to write it would
    reintroduce the same failure somewhere else entirely.
    """
    from app.engines import llm_factory

    active = dict(llm_factory._ACTIVE_MODEL)
    last_turn = dict(getattr(llm_factory, "_LAST_TURN", {}))
    try:
        yield
    finally:
        llm_factory._ACTIVE_MODEL.clear()
        llm_factory._ACTIVE_MODEL.update(active)
        if hasattr(llm_factory, "_LAST_TURN"):
            llm_factory._LAST_TURN.clear()
            llm_factory._LAST_TURN.update(last_turn)
