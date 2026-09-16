"""A new provider must cost a row of config, never a code change.

WHAT THIS REPLACES. Provider selection was substring tests on the MODEL NAME --
`"gpt" in model`, `"claude" in model`, `"gemini" in model` -- so:

  * a model the table had never heard of could not be routed at all;
  * "anthropic/claude-opus-5", which is an OPENROUTER id, was sent to
    Anthropic's API with an OpenRouter key;
  * an operator who pasted a valid Groq or Together key was told "no API key
    configured", because no branch existed for it.

Routing now reads the API KEY, whose prefix identifies its issuer as a matter of
fact rather than inference, and passes the model id through untouched.

EVERY TEST HERE IS ABOUT SOMETHING NOBODY EDITED CODE FOR. The Groq, Together,
xAI and local-vLLM cases below have no branch anywhere in `llm_factory`; they
work because a key prefix and a base URL are data.
"""
import pytest
import types

from app.engines import llm_factory
from app.engines.llm.providers import SPECS, spec_for_key


@pytest.fixture
def env(monkeypatch):
    """A blank provider environment. Every key off unless a test sets one."""
    for spec in SPECS:
        if spec.settings_key:
            monkeypatch.setattr(llm_factory.settings, spec.settings_key, "", raising=False)
    monkeypatch.setattr(llm_factory.settings, "LLM_API_KEY", "", raising=False)
    monkeypatch.setattr(llm_factory.settings, "LLM_BASE_URL", "", raising=False)
    return monkeypatch


# ----------------------------------------------------- the key is the evidence
@pytest.mark.parametrize("key,expected", [
    ("sk-or-v1-abc", "openrouter"),
    ("sk-ant-api03-abc", "anthropic"),
    ("AIzaSyAbc", "google"),
    ("gsk_abc", "groq"),
    ("tgp_v1_abc", "together"),
    ("fw_abc", "fireworks"),
    ("csk-abc", "cerebras"),
    ("xai-abc", "xai"),
    ("pplx-abc", "perplexity"),
    ("nvapi-abc", "nvidia"),
    ("sk-proj-abc", "openai"),
])
def test_a_key_identifies_its_provider(key, expected):
    spec = spec_for_key(key)
    assert spec is not None and spec.name == expected


def test_longest_prefix_wins_so_sk_does_not_swallow_the_others():
    """NON-VACUITY for the table's ordering.

    Every Anthropic and OpenRouter key also starts with `sk-`. A first-match
    scan would route both to OpenAI depending on row order, which is the bug
    the longest-match rule exists to make impossible.
    """
    assert spec_for_key("sk-ant-xyz").name == "anthropic"
    assert spec_for_key("sk-or-v1-xyz").name == "openrouter"
    assert spec_for_key("sk-plainopenai").name == "openai"


# ------------------------------------------- providers with no code path at all
@pytest.mark.parametrize("key,model,provider", [
    ("gsk_abc", "llama-3.3-70b-versatile", "groq"),
    ("tgp_v1_abc", "meta-llama/Llama-3.3-70B-Instruct-Turbo", "together"),
    ("xai-abc", "grok-4", "xai"),
    ("csk-abc", "llama3.1-8b", "cerebras"),
])
def test_an_unheard_of_provider_resolves_from_its_key_alone(env, key, model, provider):
    env.setattr(llm_factory.settings, "LLM_API_KEY", key, raising=False)
    assert llm_factory._resolve_provider(model) == provider
    endpoint = llm_factory._endpoint_for(provider)
    assert endpoint and endpoint[0].startswith("http") and endpoint[1] == key


def test_a_model_id_nobody_has_heard_of_is_sent_verbatim(env):
    """The id is the operator's. Rewriting it runs a different model in silence."""
    env.setattr(llm_factory.settings, "LLM_API_KEY", "gsk_abc", raising=False)
    for model in ["some-future-model-v9", "vendor/thing-2030", "llama-4-400b"]:
        assert llm_factory._target_model("groq", model) == model


def test_a_local_endpoint_needs_no_provider_at_all(env):
    """An Ollama / vLLM / gateway URL: no key prefix, no table row, still works."""
    env.setattr(llm_factory.settings, "LLM_BASE_URL", "http://localhost:11434/v1", raising=False)
    env.setattr(llm_factory.settings, "LLM_API_KEY", "not-a-real-prefix", raising=False)
    assert llm_factory._resolve_provider("qwen2.5-coder:7b") == "custom"
    base, key = llm_factory._endpoint_for("custom")
    assert base == "http://localhost:11434/v1" and key == "not-a-real-prefix"


def test_an_explicit_base_url_overrides_an_inferred_provider(env):
    """An operator naming an endpoint has been more specific than any inference."""
    env.setattr(llm_factory.settings, "OPENROUTER_API_KEY", "sk-or-v1-abc", raising=False)
    env.setattr(llm_factory.settings, "LLM_BASE_URL", "https://proxy.internal/v1", raising=False)
    assert llm_factory._resolve_provider("openai/gpt-oss-20b") == "custom"
    base, key = llm_factory._endpoint_for("custom")
    assert base == "https://proxy.internal/v1"
    # The dedicated key is reused, so redirecting a deployment at a proxy does
    # not mean re-entering credentials it already has.
    assert key == "sk-or-v1-abc"


# ------------------------------------------------------ the old bugs stay fixed
def test_an_openrouter_id_never_reaches_the_vendor_it_names(env):
    """`anthropic/claude-opus-5` is an OPENROUTER id. The old substring test
    sent it to Anthropic's API with an OpenRouter key."""
    env.setattr(llm_factory.settings, "OPENROUTER_API_KEY", "sk-or-v1-abc", raising=False)
    assert llm_factory._resolve_provider("anthropic/claude-opus-5") == "openrouter"
    assert llm_factory._resolve_provider("google/gemini-3.6-flash") == "openrouter"


def test_a_vendor_hint_only_breaks_ties_between_keys_that_exist(env):
    """A model name must never select a provider whose key is absent."""
    env.setattr(llm_factory.settings, "OPENAI_API_KEY", "sk-plain", raising=False)
    # No Anthropic key: "claude-opus-5" cannot route to Anthropic.
    assert llm_factory._resolve_provider("claude-opus-5") == "openai"
    # With one, the hint decides.
    env.setattr(llm_factory.settings, "ANTHROPIC_API_KEY", "sk-ant-abc", raising=False)
    assert llm_factory._resolve_provider("claude-opus-5") == "anthropic"


def test_no_keys_at_all_is_still_none(env):
    assert llm_factory._resolve_provider("gpt-4o") is None


def test_a_placeholder_model_is_the_only_id_ever_rewritten(env):
    """The shipped .env.example sets a fake model; substituting there is what
    makes a first run work. Everything else passes through."""
    assert llm_factory._target_model("openai", "mock-labrynn-agent") != "mock-labrynn-agent"
    assert llm_factory._target_model("openai", "gpt-4o") == "gpt-4o"
    assert llm_factory._target_model("openai", "anything-else") == "anything-else"


def test_provider_clients_use_the_configured_request_timeout(env, monkeypatch):
    """A benchmark must be able to bound a wedged upstream per provider call.

    The timeout existing as a constant is not enough: the measured DABstep hang
    was a single HTTP read holding the whole run. The value has to reach the
    ChatOpenAI constructor used by OpenRouter and every OpenAI-compatible host.
    """
    seen = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setitem(
        __import__("sys").modules,
        "langchain_openai",
        types.SimpleNamespace(ChatOpenAI=FakeChatOpenAI),
    )
    env.setattr(llm_factory.settings, "OPENROUTER_API_KEY", "sk-or-v1-abc", raising=False)
    env.setattr(llm_factory.settings, "DEFAULT_MODEL", "openai/gpt-oss-20b", raising=False)
    env.setattr(llm_factory.settings, "LLM_REQUEST_TIMEOUT_SECONDS", 17, raising=False)

    llm_factory.get_llm("openai/gpt-oss-20b")

    assert seen["timeout"] == 17
