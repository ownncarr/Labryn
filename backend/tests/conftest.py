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
