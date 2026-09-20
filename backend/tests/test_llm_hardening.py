"""The LLM layer must survive its own corrupt cache.

capabilities_for() is documented "Never raises" and sits on a LIVE preflight
path (describe_active_model / probe_model_capabilities / probe_environment).
It writes workspace/llm_observed_capabilities.json itself, so a kill mid-write
used to poison every subsequent start with an AttributeError.

These tests exercise the REAL entry points -- capabilities_for(),
LabrynnLLM.complete(), llm_factory.describe_active_model() -- not the private
loader, because the point is that the guard is reached on the paths that run.
"""
import json
from typing import Any, Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.engines import llm_factory
from app.engines.llm import LEDGER, LabrynnLLM, capabilities_for, reset_breaker
from app.engines.llm.capabilities import (
    _observed_path,
    _save_observed,
    record_supported,
    record_unsupported,
)

SCHEMA = {
    "type": "object",
    "properties": {"evidence": {"type": "string"}, "score": {"type": "number"}},
    "required": ["evidence", "score"],
}

# The measured crashers, plus a truncated write.
MALFORMED = {
    "list": "[]",
    "bare_string": '"garbage"',
    "entry_not_a_dict": '{"openai/gpt-4o": "broken"}',
    "truncated": '{\n  "openai/gpt-4o": {\n    "supports_to',
    "number": "17",
    "null": "null",
    "not_json_at_all": "-- not json --",
}


def _write(root, body: str) -> None:
    # `root` is the temp WORKSPACE; the store now lives in the state root
    # BESIDE it, out of reach of the sandbox. Ask the module where its own file
    # is rather than rebuilding the path -- a second definition of it here is
    # how a test goes on asserting against a location the product left.
    path = _observed_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Every malformed shape: resolution proceeds from the registry, no raise.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_malformed_cache_does_not_break_capability_resolution(name, temp_workspace):
    _write(temp_workspace, MALFORMED[name])

    caps = capabilities_for("openai", "gpt-4o")

    # Registry row still applied -> the bad file was discarded, not merged.
    assert caps.supports_response_schema is True
    assert caps.provenance == "registry"
    assert caps.as_dict()["provider"] == "openai"


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_malformed_cache_does_not_break_the_live_preflight(name, temp_workspace, no_llm):
    """describe_active_model() is the real caller; it must not raise either."""
    _write(temp_workspace, MALFORMED[name])

    snapshot = llm_factory.describe_active_model()

    assert "capabilities" in snapshot
    assert snapshot["capability_provenance"] in ("registry", "default", "observed")


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_malformed_cache_is_repaired_by_the_next_write(name, temp_workspace):
    """A demotion after a bad file must land, not append to the garbage."""
    _write(temp_workspace, MALFORMED[name])

    record_unsupported("openai", "gpt-4o", "supports_response_schema", "400 from provider")

    on_disk = json.loads(_observed_path().read_text(encoding="utf-8"))
    assert on_disk == {"openai/gpt-4o": {"supports_response_schema": False}}
    assert capabilities_for("openai", "gpt-4o").supports_response_schema is False


def test_non_bool_observed_value_is_not_read_as_a_grant(temp_workspace):
    """A truthy junk value used to be setattr'd straight onto the capability."""
    _write(temp_workspace, '{"openai/gpt-4o-2099": {"supports_tools": "yes please"}}')

    caps = capabilities_for("openai", "gpt-4o-2099")

    assert caps.supports_tools is None, "junk value granted a capability"
    assert caps.provenance == "default"


# ---------------------------------------------------------------------------
# 2. The write is atomic.
# ---------------------------------------------------------------------------
def test_save_is_atomic_and_leaves_no_temp_files(temp_workspace):
    record_supported("openai", "gpt-4o", "supports_tools")
    record_supported("anthropic", "claude-opus-5", "supports_tools")

    assert json.loads(_observed_path().read_text(encoding="utf-8"))["openai/gpt-4o"] == {
        "supports_tools": True
    }
    leftovers = [p.name for p in temp_workspace.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == [], f"non-atomic write left temp files behind: {leftovers}"


def test_a_killed_write_cannot_corrupt_the_existing_file(temp_workspace, monkeypatch):
    """Simulate the kill: os.replace never runs. The old file must survive."""
    record_supported("openai", "gpt-4o", "supports_tools")
    good = _observed_path().read_text(encoding="utf-8")

    import app.engines.llm.capabilities as capmod

    def die(*_a, **_k):
        raise KeyboardInterrupt("killed mid-write")

    monkeypatch.setattr(capmod.os, "replace", die)
    with pytest.raises(KeyboardInterrupt):
        _save_observed({"openai/gpt-4o": {"supports_tools": True, "supports_vision": True}})

    assert _observed_path().read_text(encoding="utf-8") == good
    assert capabilities_for("openai", "gpt-4o").supports_tools is True


# ---------------------------------------------------------------------------
# 3. The no-LLM path still completes with a corrupt cache present.
# ---------------------------------------------------------------------------
def test_no_llm_path_still_completes_with_a_corrupt_cache(temp_workspace, no_llm):
    _write(temp_workspace, "[]")

    result = LabrynnLLM(scope="hardening").complete("Summarise churn", schema=SCHEMA)

    assert result.ok is False
    assert result.source == "unavailable"
    assert result.text is None and result.data is None
    assert "no LLM provider configured" in result.reason


# ---------------------------------------------------------------------------
# 4. Capabilities are only recorded on evidence that supports them.
# ---------------------------------------------------------------------------
class _Fake(BaseChatModel):
    script: list = Field(default_factory=list)
    calls: list = Field(default_factory=list)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(kwargs)
        step = self.script.pop(0) if self.script else {"content": "{}"}
        if isinstance(step, Exception):
            raise step
        message = AIMessage(content=step.get("content", ""), tool_calls=step.get("tool_calls", []))
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=tools, **kwargs)

    @property
    def _llm_type(self) -> str:
        return "fake"


@pytest.fixture()
def fake_provider(monkeypatch, temp_workspace):
    reset_breaker()
    LEDGER.reset()

    def install(script, provider="openai", model="gpt-4o"):
        model_obj = _Fake(script=list(script))
        monkeypatch.setattr(llm_factory, "get_llm", lambda *a, **k: model_obj)
        monkeypatch.setattr(llm_factory, "describe_active_model", lambda: {
            "provider": provider, "model": model, "is_mock": False, "reason": "ok"})
        return model_obj

    return install


def test_json_in_the_body_does_not_promote_tool_support(fake_provider):
    """forced_tool ran, no tool call came back, the JSON was in the text.

    That is evidence the pinned tool was IGNORED. Recording supports_tools=True
    from it persists a grant the provider never gave.
    """
    record_unsupported("openai", "gpt-4o", "supports_response_schema", "seed: skip tier 1")
    fake_provider([{"content": '{"evidence":"abc","score":0.4}'}])

    result = LabrynnLLM(scope="h").complete("q", schema=SCHEMA)

    assert result.ok is True and result.strategy == "forced_tool"
    # gpt-4o's REGISTRY row already claims tools, so the tell is the observed
    # file: nothing may be persisted as evidence from this call.
    observed = json.loads(_observed_path().read_text(encoding="utf-8"))
    assert "supports_tools" not in observed.get("openai/gpt-4o", {})
    assert any("not promoted" in n for n in result.notes)


def test_a_real_tool_call_still_promotes_tool_support(fake_provider):
    record_unsupported("openai", "gpt-4o", "supports_response_schema", "seed: skip tier 1")
    fake_provider([{"content": "", "tool_calls": [
        {"name": "labrynn_result", "args": {"evidence": "abc", "score": 0.4}, "id": "1"}]}])

    result = LabrynnLLM(scope="h").complete("q", schema=SCHEMA)

    assert result.strategy == "forced_tool"
    observed = json.loads(_observed_path().read_text(encoding="utf-8"))
    assert observed["openai/gpt-4o"]["supports_tools"] is True


def test_provider_extra_rejection_does_not_demote_the_model(fake_provider):
    """The caller's unportable kwarg was rejected, not the schema feature."""
    fake_provider([Exception("BadRequestError: Unrecognized request argument: seed_wombat")])

    LabrynnLLM(scope="h").complete("q", schema=SCHEMA, provider_extra={"seed_wombat": 1})

    caps = capabilities_for("openai", "gpt-4o")
    assert caps.supports_response_schema is True, "demoted on the caller's own bad kwarg"
    assert caps.provenance == "registry"
