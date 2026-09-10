import json
import logging
from typing import Any, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.config import settings

logger = logging.getLogger("labrynn.llm_factory")


class MockLabrynnChatModel(BaseChatModel):
    """Deterministic, high-fidelity mock LLM for offline harness execution and testing."""

    model_name: str = "mock-labrynn-reasoner"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        last_msg = messages[-1].content if messages else ""
        text_content = str(last_msg)

        # This mock exists so the harness is runnable without an API key. It must
        # never emit invented statistics, findings or confidence scores: those
        # flow downstream into the UI and become indistinguishable from real
        # analysis. It emits only self-identifying placeholders, and the one
        # genuinely useful thing it can produce — code that inspects the real
        # dataset, whose output is then real.
        if "CODE" in text_content.upper() or "EXECUTE" in text_content.upper():
            # Real, runnable introspection. Whatever this prints is measured from
            # the user's actual file, not invented here.
            response = (
                "```python\n"
                "import pandas as pd\n"
                "df = pd.read_csv(DATASET_PATH)\n"
                "print('shape:', df.shape)\n"
                "print(df.dtypes.to_string())\n"
                "print(df.describe(include='all').to_string())\n"
                "print('nulls per column:')\n"
                "print(df.isna().sum().to_string())\n"
                "```"
            )
        else:
            response = (
                "[MOCK LLM — NO REASONING PERFORMED]\n"
                "Labrynn is running without an LLM provider, so no hypotheses, findings or "
                "conclusions can be generated. Set OPENAI_API_KEY or ANTHROPIC_API_KEY in "
                "backend/.env to enable real inference."
            )

        generation = ChatGeneration(message=AIMessage(content=response))
        return ChatResult(generations=[generation])

    @property
    def _llm_type(self) -> str:
        return "mock-labrynn-chat-model"


# Backward compatibility alias
MockLabrynChatModel = MockLabrynnChatModel


class NoModelAvailableError(RuntimeError):
    """Raised when no real provider can be reached and mocking is not permitted."""


# Records what the last get_llm() call actually resolved to, so callers (and the
# UI) can state which model produced a result instead of assuming it was real.
_ACTIVE_MODEL: dict[str, Any] = {
    "provider": "none",
    "model": None,
    "is_mock": True,
    "reason": "not yet initialized",
}


def describe_active_model() -> dict[str, Any]:
    """Return the provider/model actually in use, plus what it can do.

    "What will degrade?" has to be answerable before a run starts, so this
    reports the resolved capability set and its provenance (registry / default /
    observed) alongside the provider. Capabilities are rebuilt on every call —
    they are never a shared nested dict a caller could mutate.
    """
    snapshot = dict(_ACTIVE_MODEL)
    # Local import: app.engines.llm imports nothing from this module at import
    # time, but keeping it lazy makes the direction of dependency unambiguous.
    from app.engines.llm.capabilities import capabilities_for

    caps = capabilities_for(str(snapshot.get("provider") or "none"), snapshot.get("model"))
    snapshot["capabilities"] = caps.as_dict()
    snapshot["capability_provenance"] = caps.provenance
    return snapshot


def _resolve_provider(model: str) -> Optional[str]:
    """Decide which provider to use.

    Routing on substrings of the model name alone silently disables every
    provider whenever DEFAULT_MODEL is something like 'mock-labrynn-agent'
    (which the shipped .env.example sets), so key presence is also honoured.
    """
    lowered = model.lower()
    if lowered.startswith("gpt") or lowered.startswith("o1") or lowered.startswith("o3") or "gpt" in lowered:
        return "openai" if settings.OPENAI_API_KEY else None
    if "claude" in lowered:
        return "anthropic" if settings.ANTHROPIC_API_KEY else None
    if "gemini" in lowered:
        return "google" if settings.GEMINI_API_KEY else None
    # Unrecognised/mock model name: fall back to whichever key is configured.
    if settings.ANTHROPIC_API_KEY:
        return "anthropic"
    if settings.OPENAI_API_KEY:
        return "openai"
    if settings.GEMINI_API_KEY:
        return "google"
    return None


#: The model id used when DEFAULT_MODEL is a placeholder that the resolved
#: provider would reject (the shipped .env.example sets 'mock-labrynn-agent').
_PROVIDER_DEFAULT_MODEL = {
    "openai": "gpt-4o",
    "anthropic": "claude-sonnet-5",
    "google": "gemini-3.6-flash",
}


def _target_model(provider: str, model: str) -> str:
    """The model id that will actually be sent to `provider`."""
    lowered = model.lower()
    named_for_provider = {
        "openai": "gpt" in lowered or lowered.startswith(("o1", "o3")),
        "anthropic": "claude" in lowered,
        "google": "gemini" in lowered,
    }.get(provider, False)
    return model if named_for_provider else _PROVIDER_DEFAULT_MODEL[provider]


def configured_model() -> dict[str, Any]:
    """What the harness WOULD use, resolved from the environment alone.

    `describe_active_model` reports the last get_llm() call, so it reads "none"
    until something has run. This answers "is a model configured?" before any
    work starts, which is what a status display needs.
    """
    model = settings.DEFAULT_MODEL
    provider = _resolve_provider(model)
    if not provider:
        return {
            "provider": "none",
            "model": None,
            "configured": False,
            "source": "environment",
            "reason": "No OPENAI_API_KEY, ANTHROPIC_API_KEY or GEMINI_API_KEY set in backend/.env.",
            "mockFallback": bool(settings.USE_MOCK_FALLBACK),
        }
    return {
        "provider": provider,
        "model": _target_model(provider, model),
        "configured": True,
        "source": "environment",
        "reason": "",
        "mockFallback": bool(settings.USE_MOCK_FALLBACK),
    }


def get_llm(model_name: Optional[str] = None, temperature: float = 0.2) -> BaseChatModel:
    """Instantiate the configured ChatModel.

    Falls back to the deterministic mock ONLY when settings.USE_MOCK_FALLBACK is
    true. The fallback is logged at WARNING because a silent downgrade makes
    canned strings indistinguishable from model output.
    """
    model = model_name or settings.DEFAULT_MODEL
    provider = _resolve_provider(model)
    failure_reason = "no API key configured"

    if provider == "openai":
        target = _target_model("openai", model)
        try:
            from langchain_openai import ChatOpenAI

            llm = ChatOpenAI(model=target, api_key=settings.OPENAI_API_KEY, temperature=temperature)
            _ACTIVE_MODEL.update(provider="openai", model=target, is_mock=False, reason="ok")
            logger.info("LLM resolved: openai/%s", target)
            return llm
        except Exception as e:
            failure_reason = f"ChatOpenAI init failed: {e}"
            logger.warning("Failed to initialize ChatOpenAI: %s", e)

    elif provider == "anthropic":
        target = _target_model("anthropic", model)
        try:
            from langchain_anthropic import ChatAnthropic

            llm = ChatAnthropic(model=target, api_key=settings.ANTHROPIC_API_KEY, temperature=temperature)
            _ACTIVE_MODEL.update(provider="anthropic", model=target, is_mock=False, reason="ok")
            logger.info("LLM resolved: anthropic/%s", target)
            return llm
        except Exception as e:
            failure_reason = f"ChatAnthropic init failed: {e}"
            logger.warning("Failed to initialize ChatAnthropic: %s", e)

    elif provider == "google":
        target = _target_model("google", model)
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            llm = ChatGoogleGenerativeAI(
                model=target, google_api_key=settings.GEMINI_API_KEY, temperature=temperature
            )
            _ACTIVE_MODEL.update(provider="google", model=target, is_mock=False, reason="ok")
            logger.info("LLM resolved: google/%s", target)
            return llm
        except Exception as e:
            failure_reason = f"ChatGoogleGenerativeAI init failed: {e}"
            logger.warning("Failed to initialize ChatGoogleGenerativeAI: %s", e)

    if not settings.USE_MOCK_FALLBACK:
        _ACTIVE_MODEL.update(provider="none", model=None, is_mock=True, reason=failure_reason)
        raise NoModelAvailableError(
            f"No LLM provider available ({failure_reason}) and USE_MOCK_FALLBACK is disabled. "
            "Set OPENAI_API_KEY or ANTHROPIC_API_KEY."
        )

    _ACTIVE_MODEL.update(
        provider="mock", model="mock-labrynn-reasoner", is_mock=True, reason=failure_reason
    )
    logger.warning(
        "USING MOCK LLM (%s). Output is canned text, NOT model reasoning. "
        "Set OPENAI_API_KEY or ANTHROPIC_API_KEY for real inference.",
        failure_reason,
    )
    return MockLabrynnChatModel()
