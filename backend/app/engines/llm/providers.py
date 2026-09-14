"""Which provider serves a key -- as data, so a new one needs no code.

THE PROBLEM THIS REPLACES. Provider selection was a chain of substring tests on
the MODEL NAME:

    if "gpt" in lowered:    return "openai"
    if "claude" in lowered: return "anthropic"
    if "gemini" in lowered: return "google"

Three things are wrong with that, and all three were hit in one afternoon:

  * It cannot route a model it has never heard of. Adding Groq, Together,
    Fireworks, DeepSeek, xAI, or a local vLLM meant editing the function --
    which is exactly the code change an operator should never have to make.
  * A model name is not evidence of a provider. "anthropic/claude-opus-5" is an
    OPENROUTER id, and the substring test sent it to Anthropic's API with an
    OpenRouter key. That was patched with a special case for "/", which is
    another hardcoded rule about a naming convention nobody promised to keep.
  * It said nothing about a key that IS present. An operator who pasted a valid
    key and a model the table did not recognise got "no API key configured".

THE KEY IS THE EVIDENCE. An API key carries its issuer in its prefix -- that is
what the prefix is FOR, and unlike a model name it is not a guess: `sk-ant-` is
Anthropic's and no one else's. So routing reads the key, and the model id is
passed through untouched to whoever the key belongs to.

ONE CLIENT FOR ALMOST EVERYTHING. Nearly every inference host now speaks the
OpenAI wire protocol at its own base URL, so `openai_compatible` providers all
share a single client construction and every budget, repair and schema path
along with it. Adding one is a row in `SPECS`. Anthropic and Google keep native
SDK paths because their own APIs are what the existing code is built on.

THE LAST RESORT IS NOT A GUESS. `LLM_BASE_URL` + `LLM_API_KEY` reach ANY
OpenAI-compatible endpoint -- a local Ollama or vLLM, an enterprise gateway, a
host launched after this file was written. Nothing here has to know its name.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ProviderSpec:
    """One inference host: how to recognise its key, and where to send calls."""

    name: str
    #: Where an OpenAI-compatible client points. Empty for native-SDK providers.
    base_url: str
    #: Prefixes that identify this provider's API keys. Longest match wins, so
    #: a more specific prefix can sit beside a broader one (`sk-ant-` vs `sk-`).
    key_prefixes: tuple[str, ...]
    #: False only where the provider is reached through its own SDK.
    openai_compatible: bool = True
    #: The settings field holding this provider's key, when it has a dedicated
    #: one. Providers recognised only by prefix read from `LLM_API_KEY`.
    settings_key: str = ""


#: ORDER IS NOT PRECEDENCE -- `spec_for_key` matches the LONGEST prefix, so a
#: bare `sk-` never shadows `sk-ant-` or `sk-or-` however the rows are sorted.
#:
#: Every base_url here is the provider's OpenAI-compatible endpoint. A row is
#: the whole cost of supporting a new host; there is no branch to add.
SPECS: tuple[ProviderSpec, ...] = (
    ProviderSpec("openrouter", "https://openrouter.ai/api/v1", ("sk-or-",),
                 settings_key="OPENROUTER_API_KEY"),
    ProviderSpec("anthropic", "", ("sk-ant-",), openai_compatible=False,
                 settings_key="ANTHROPIC_API_KEY"),
    ProviderSpec("google", "", ("AIza",), openai_compatible=False,
                 settings_key="GEMINI_API_KEY"),
    ProviderSpec("groq", "https://api.groq.com/openai/v1", ("gsk_",)),
    ProviderSpec("together", "https://api.together.xyz/v1", ("tgp_v1_",)),
    ProviderSpec("fireworks", "https://api.fireworks.ai/inference/v1", ("fw_",)),
    ProviderSpec("cerebras", "https://api.cerebras.ai/v1", ("csk-",)),
    ProviderSpec("xai", "https://api.x.ai/v1", ("xai-",)),
    ProviderSpec("perplexity", "https://api.perplexity.ai", ("pplx-",)),
    ProviderSpec("nvidia", "https://integrate.api.nvidia.com/v1", ("nvapi-",)),
    ProviderSpec("deepinfra", "https://api.deepinfra.com/v1/openai", ("di_",)),
    # LAST, and deliberately the broadest prefix: OpenAI's own keys are `sk-`
    # with no vendor segment, which is also the shape several hosts copied. It
    # only wins when nothing more specific matched.
    ProviderSpec("openai", "https://api.openai.com/v1", ("sk-",),
                 settings_key="OPENAI_API_KEY"),
)

BY_NAME = {s.name: s for s in SPECS}


def spec_for_key(key: str) -> Optional[ProviderSpec]:
    """The provider that issued `key`, by longest matching prefix.

    Longest-match rather than first-match because the prefixes nest: every
    Anthropic and OpenRouter key also starts with `sk-`, and a first-match scan
    would route them by whichever row happened to come first.
    """
    key = (key or "").strip()
    if not key:
        return None
    best: Optional[ProviderSpec] = None
    best_len = 0
    for spec in SPECS:
        for prefix in spec.key_prefixes:
            if key.startswith(prefix) and len(prefix) > best_len:
                best, best_len = spec, len(prefix)
    return best


def spec_for_name(name: str) -> Optional[ProviderSpec]:
    return BY_NAME.get(str(name or "").strip().lower())


def configured_specs(settings: object) -> list[tuple[ProviderSpec, str]]:
    """Every (spec, key) this environment can actually reach, most specific first.

    Reads the dedicated settings fields first -- an operator who set
    `ANTHROPIC_API_KEY` means Anthropic regardless of what any prefix says --
    then falls back to identifying a generic `LLM_API_KEY` by its prefix. That
    ordering is what keeps existing deployments behaving exactly as before while
    a bare pasted key still works with no other configuration.
    """
    found: list[tuple[ProviderSpec, str]] = []
    seen: set[str] = set()
    for spec in SPECS:
        if not spec.settings_key:
            continue
        key = str(getattr(settings, spec.settings_key, "") or "")
        if key and spec.name not in seen:
            found.append((spec, key))
            seen.add(spec.name)

    generic = str(getattr(settings, "LLM_API_KEY", "") or "")
    if generic:
        spec = spec_for_key(generic)
        if spec and spec.name not in seen:
            found.append((spec, generic))
            seen.add(spec.name)
    return found
