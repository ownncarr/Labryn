"""What the ACTIVE model can actually do.

Resolution order (never name-sniffing):
  1. vendored registry   -> provenance "registry"
  2. unknown             -> tri-state UNKNOWN (None), provenance "default"
  3. observed downgrade  -> provenance "observed", persisted, wins over 1 and 2

Why tri-state instead of bool:
  False = "we know it does not work, do not spend a call trying".
  None  = "we do not know". The layer then ATTEMPTS the feature once and
          records what actually happened. The first real call is the probe, so
          an unknown model id (a dated snapshot, a Bedrock/Vertex prefix, a
          local endpoint) is not permanently pinned to the dumbest strategy.
  True  = registry says yes; a provider rejection still demotes it to False.

`if "gpt-4" in model` is the anti-pattern this module exists to prevent: it
breaks on aliases and dated snapshots, and it confidently claims capabilities a
local endpoint serving the same name does not have.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger("labrynn.llm.capabilities")

UNKNOWN: Optional[bool] = None


@dataclass
class ModelCapabilities:
    """Capability descriptor for one (provider, model) pair.

    max_input_tokens is INFORMATIONAL only. We deliberately do not refuse a call
    for exceeding it: this table is a vendored snapshot and a stale row would
    reject valid work. The provider is the authority; an over-length request
    fails loudly and degrades honestly instead of being blocked on a guess.
    """

    provider: str = "none"
    model: str = ""
    supports_response_schema: Optional[bool] = UNKNOWN
    supports_tools: Optional[bool] = UNKNOWN
    supports_json_mode: Optional[bool] = UNKNOWN
    supports_vision: Optional[bool] = UNKNOWN
    supports_streaming: Optional[bool] = UNKNOWN
    supports_prompt_caching: Optional[bool] = UNKNOWN
    max_input_tokens: Optional[int] = None
    max_output_tokens: Optional[int] = None
    # Per-model, never hardcode: Anthropic's minimum cacheable prefix is
    # 512/1024/2048/4096 depending on the model. None = unknown.
    min_cacheable_prefix_tokens: Optional[int] = None
    provenance: str = "default"
    notes: list[str] = field(default_factory=list)

    def can_try(self, feature: str) -> bool:
        """True unless we positively know the feature does not work."""
        return getattr(self, feature, UNKNOWN) is not False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


# Vendored snapshot (trimmed, ~the fields we actually branch on). Same field
# vocabulary as LiteLLM's model_prices json / models.dev. It is data, it lags,
# and an observed rejection overrides any row here.
_REGISTRY: dict[tuple[str, str], dict[str, Any]] = {
    ("openai", "gpt-4o"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=128000, max_output_tokens=16384, min_cacheable_prefix_tokens=1024,
    ),
    ("openai", "gpt-4o-mini"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=128000, max_output_tokens=16384, min_cacheable_prefix_tokens=1024,
    ),
    ("openai", "gpt-4.1"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=1_000_000, max_output_tokens=32768, min_cacheable_prefix_tokens=1024,
    ),
    ("anthropic", "claude-sonnet-5"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=False,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=200_000, max_output_tokens=64000, min_cacheable_prefix_tokens=1024,
    ),
    ("anthropic", "claude-opus-5"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=False,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=200_000, max_output_tokens=64000, min_cacheable_prefix_tokens=1024,
    ),
    # `supports_prompt_caching=True`, RE-MEASURED and corrected.
    #
    # It was set False here on a measurement: four byte-identical 3,722-token
    # prompts returned `cache_read: 0` on all four. That was true of a 3,722-
    # token prefix. It is not true now -- the prefix grew past whatever minimum
    # applies and a real loop call reports `cache_read_tokens: 4603` of 7,858
    # input, a 59% hit.
    #
    # The lesson is about the FLAG, not the provider: a measurement is true of
    # the conditions it was taken under, and this one was recorded as a
    # property of the model. Leaving it False would now be exactly the kind of
    # falsehood in the API surface it was set to avoid.
    ("google", "gemini-3.6-flash"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=1_000_000, max_output_tokens=65536,
    ),
    ("google", "gemini-3.6-pro"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=1_000_000, max_output_tokens=65536,
    ),
    # The 2.5 family. Added because benchmarking against a DELIBERATELY weaker
    # model is how you separate what the harness contributes from what the
    # model already knew -- and an unregistered id resolves to UNKNOWN, which
    # means `active_window_tokens()` returns None (so every sub-budget is sized
    # for the conservative 32,000 rather than the real window) and
    # `_output_cap` falls back to a flat 8,192.
    #
    # That cap is the defect measured earlier on gemini-3.6-flash: a `finish`
    # turn carries the whole report plus its reasoning, and 8,192 truncates it.
    # Running a benchmark on an unregistered model would have measured that
    # bug and attributed it to the model.
    # The 2.5 family is NOT here, deliberately. `ListModels` still returns
    # gemini-2.5-flash, -flash-lite and -pro, and every one of them answers a
    # real call with
    #
    #     404 NOT_FOUND: This model is no longer available to new users.
    #
    # So the discovery endpoint lists models the account cannot call, and a row
    # here for one of them would be a promise this registry cannot keep. These
    # are the OLDER models that were probed and actually answered.
    ("google", "gemini-3-flash-preview"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=1_000_000, max_output_tokens=65536,
    ),
    ("google", "gemini-3.1-flash-lite"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=1_000_000, max_output_tokens=65536,
    ),
    ("google", "gemini-3.5-flash"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=1_000_000, max_output_tokens=65536,
    ),
    ("google", "gemini-3.5-flash-lite"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=True,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
        max_input_tokens=1_000_000, max_output_tokens=65536,
    ),
    # Deliberately short. Every id NOT listed resolves to UNKNOWN and is probed
    # by the first real call, which is cheaper and more honest than guessing
    # from the name.
}


def active_window_tokens() -> tuple[Optional[int], str]:
    """The ACTIVE model's input window, and where that number came from.

    `context_engine.detect_window` used to ask only the llm OBJECT, via
    attributes (`max_input_tokens`, `context_window`, ...) that LangChain chat
    models do not set. So it fell to its conservative 32,000 on every provider
    Labrynn actually ships with -- while this registry, in this file, held the
    real number and nothing read it. Two places knew the window and they were
    not connected; the smaller one won every time.

    That mattered beyond arithmetic: the sub-budgets are FRACTIONS of the
    window, so every recall block, affordance block and compaction on a
    1,000,000-token model was sized for 32,000 -- about 3% of the room actually
    available -- and dropped material there was thirty times the space for.

    Returns None when genuinely unknown, so the caller keeps its conservative
    default rather than inventing a window from a model name.
    """
    from app.engines import llm_factory

    snapshot = llm_factory.describe_active_model()
    provider = str(snapshot.get("provider") or "none")
    if provider in ("none", "mock"):
        return None, "no provider is active"
    caps = capabilities_for(provider, snapshot.get("model"))
    if isinstance(caps.max_input_tokens, int) and caps.max_input_tokens > 0:
        return caps.max_input_tokens, f"{caps.provenance} row for {provider}/{caps.model}"
    return None, f"no window recorded for {provider}/{snapshot.get('model')}"


def _observed_path():
    # Resolved per call: tests repoint WORKSPACE_ROOT.
    return settings.WORKSPACE_ROOT / "llm_observed_capabilities.json"


def _load_observed() -> dict[str, dict[str, Any]]:
    """Read the observed-capability cache. Never raises, never returns junk.

    Guarding only the JSON PARSE was not enough: `[]`, `"garbage"` and
    `{"openai/gpt-4o": "broken"}` all parse fine and then blow up in the
    callers below, which do `.items()` on an entry and `.setdefault(key, {})`
    on the top level. That AttributeError propagated out of capabilities_for()
    -- documented as "never raises" -- and took down describe_active_model()
    and the capability preflight on EVERY start after one bad file.

    This module is the only writer, so a bad shape means the file was truncated
    or hand-edited: discard it with a warning and resolve from the registry.
    """
    path = _observed_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning("Discarding unreadable observed-capability cache %s: %s", path, e)
        return {}

    if not isinstance(raw, dict):
        logger.warning(
            "Discarding observed-capability cache %s: expected an object, got %s",
            path, type(raw).__name__,
        )
        return {}

    clean: dict[str, dict[str, Any]] = {}
    for key, entry in raw.items():
        if not isinstance(entry, dict):
            logger.warning(
                "Dropping observed-capability entry %r: expected an object, got %s",
                key, type(entry).__name__,
            )
            continue
        # Only booleans are ever recorded here. A non-bool would be setattr'd
        # straight onto a capability field, where any truthy value reads as a
        # grant the provider never gave.
        clean[str(key)] = {f: v for f, v in entry.items() if isinstance(v, bool)}
    return clean


def _save_observed(data: dict[str, dict[str, Any]]) -> None:
    try:
        path = _observed_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Temp file in the SAME directory, then os.replace -- atomic on POSIX
        # and Windows. A bare write_text leaves a half-written file if the
        # process is killed mid-write, and that corpse is what every later
        # start then had to read.
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception as e:  # a cache write failure must never break a run
        logger.warning("Could not persist observed capabilities: %s", e)


def _board_fills(caps: "ModelCapabilities", provider: str, model: str) -> bool:
    """Fill a window from OpenRouter's own board. True when it could.

    THE VENDORED REGISTRY CANNOT COVER THIS PROVIDER. It is keyed on exact
    (provider, model) pairs and OpenRouter lists 445 models that change weekly,
    so every `vendor/model` id missed and `max_input_tokens` came back None.
    `context_engine.detect_window` then fell to its conservative 32,000 -- and
    gpt-oss-20b has 131,072, so every run was budgeted for 24% of its own
    context, with every sub-budget a fraction of that.

    This is the same defect the docstring on `active_window_tokens` describes
    being fixed for the built-in providers: "Two places knew the window and they
    were not connected; the smaller one won every time." Adding a provider whose
    models are not in the table re-opened it. The repair is not more table rows
    -- it is asking the party that actually knows.

    PROVENANCE IS RECORDED, not blurred into "registry": a number fetched from a
    live board and a number vendored in this file have different failure modes,
    and a reader deciding whether to trust a budget needs to know which it has.
    """
    if provider != "openrouter" or not model:
        return False
    try:
        from app.engines.llm import openrouter_catalogue as board
    except Exception:
        return False
    window = board.window_tokens(model)
    if not window:
        return False
    caps.max_input_tokens = window
    out = board.max_output_tokens(model)
    if out:
        caps.max_output_tokens = out
    caps.provenance = "openrouter-catalogue"
    caps.notes.append(f"window {window} read from OpenRouter's model board")
    return True


def capabilities_for(provider: str, model: Optional[str]) -> ModelCapabilities:
    """Resolve capabilities for one model. Never raises."""
    model = model or ""
    caps = ModelCapabilities(provider=provider, model=model)

    row = _REGISTRY.get((provider, model))
    if row:
        for k, v in row.items():
            setattr(caps, k, v)
        caps.provenance = "registry"
    elif _board_fills(caps, provider, model):
        pass
    else:
        caps.notes.append("model id not in vendored registry; capabilities will be probed by use")

    observed = _load_observed().get(f"{provider}/{model}") or {}
    for feature, value in observed.items():
        if hasattr(caps, feature):
            setattr(caps, feature, value)
            caps.provenance = "observed"
            caps.notes.append(f"{feature}={value} observed from a provider rejection")
    return caps


def record_unsupported(provider: str, model: Optional[str], feature: str, error: str) -> None:
    """Persist a demotion after the provider rejected a feature.

    Registries lag; a 400 is the only honest source of truth. Persisted so the
    next run does not pay for the same rejection.
    """
    key = f"{provider}/{model or ''}"
    data = _load_observed()
    entry = data.setdefault(key, {})
    if entry.get(feature) is False:
        return
    entry[feature] = False
    _save_observed(data)
    logger.warning("Capability demoted: %s %s -> False (%s)", key, feature, error[:200])


def record_supported(provider: str, model: Optional[str], feature: str) -> None:
    """Persist an UNKNOWN feature that actually worked, so we stop re-probing."""
    key = f"{provider}/{model or ''}"
    data = _load_observed()
    entry = data.setdefault(key, {})
    if entry.get(feature) is True or entry.get(feature) is False:
        return  # never silently re-promote something a provider rejected
    entry[feature] = True
    _save_observed(data)
