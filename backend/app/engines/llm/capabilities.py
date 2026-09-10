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
    ("anthropic", "claude-sonnet-5"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=False,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
    ),
    ("anthropic", "claude-opus-5"): dict(
        supports_response_schema=True, supports_tools=True, supports_json_mode=False,
        supports_vision=True, supports_streaming=True, supports_prompt_caching=True,
    ),
    # Deliberately short. Every id NOT listed resolves to UNKNOWN and is probed
    # by the first real call, which is cheaper and more honest than guessing
    # from the name.
}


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


def capabilities_for(provider: str, model: Optional[str]) -> ModelCapabilities:
    """Resolve capabilities for one model. Never raises."""
    model = model or ""
    caps = ModelCapabilities(provider=provider, model=model)

    row = _REGISTRY.get((provider, model))
    if row:
        for k, v in row.items():
            setattr(caps, k, v)
        caps.provenance = "registry"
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
