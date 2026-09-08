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


@pytest.fixture()
def no_llm(monkeypatch):
    """Force the no-provider path deterministically."""
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(settings, "USE_MOCK_FALLBACK", True)
