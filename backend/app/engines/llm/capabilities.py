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
import threading
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

from app.config import state_path

logger = logging.getLogger("labrynn.llm.capabilities")

UNKNOWN: Optional[bool] = None

#: EVERY WRITER IN THIS MODULE IS READ-MODIFY-WRITE, AND EVERY PROVIDER CALL IN
#: THIS CODEBASE RUNS IN ITS OWN `threading.Thread`
#: (`client._call_with_result_timeout`). Two threads that both load the file,
#: both mutate their own copy and both `os.replace` it produce a LAST-WRITER-
#: WINS drop: the atomic write guarantees the file is never half-written, not
#: that an update is never lost. That is survivable for a capability demotion
#: (it is re-learned on the next rejection, at the cost of one call) and NOT
#: survivable for a window shrink, which is the one fact this module holds that
#: is paid for with a failed run.
#:
#: A process-wide lock, not a per-store one: the two stores share `_save_json`
#: and contention is a few microseconds a few times a turn. `PrefixStore` paid
#: for the sibling of this lesson with `InterfaceError` on its first concurrent
#: run.
#:
#: WHAT IT DOES NOT COVER, stated so nobody trusts it too far: two Labrynn
#: PROCESSES against one workspace still race, and the loser loses an update
#: rather than corrupting a file. Fixing that needs a lock file or SQLite, and
#: nothing measured here justifies either yet.
_WRITE_LOCK = threading.Lock()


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
    # OUT OF THE WORKSPACE, WHICH IS THE ROOM THE AGENT IS STANDING IN. This
    # was `WORKSPACE_ROOT / ...`, a sibling of every project directory the
    # agent lists, and the sandbox runs generated scripts with cwd set there --
    # so `Path(".").glob("*.json")` in a script the model wrote reached it.
    # `state_path` moves an existing file once rather than starting fresh.
    #
    # Resolved per call, exactly as before: tests repoint WORKSPACE_ROOT, and
    # `state_root()` deliberately follows it, so this still lands in the test's
    # own directory (test_a_repointed_workspace_still_gets_its_own_sibling_state).
    return state_path("llm_observed_capabilities.json")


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
    _save_json(_observed_path(), data)


def _save_json(path, data: dict[str, Any]) -> None:
    """Atomic write, or a warning and nothing else. Never raises."""
    try:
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
        logger.warning("Could not persist %s: %s", getattr(path, "name", path), e)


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
    with _WRITE_LOCK:  # read-modify-write; see _WRITE_LOCK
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
    with _WRITE_LOCK:  # read-modify-write; see _WRITE_LOCK
        data = _load_observed()
        entry = data.setdefault(key, {})
        if entry.get(feature) is True or entry.get(feature) is False:
            return  # never silently re-promote something a provider rejected
        entry[feature] = True
        _save_observed(data)


# ---------------------------------------------------------------------------
# OBSERVED WINDOW — the provider's refusal is the only ground truth
# ---------------------------------------------------------------------------
# `client._CONTEXT_ERRORS` has recognised `context_length_exceeded` and its five
# sibling wordings for a long time, and `_is_context_error` turns them into
# `kind="context"`. NOTHING RECORDED IT. Labrynn read the provider saying "your
# prompt is too long" on every over-length call and started the next run from
# the same number that produced it -- the same shape as the prefix cache, where
# the provider's cache usage was read on every response and caching was never
# once requested.
#
# WHY THE MODEL IS NEVER ASKED, and the reason is sharper than hallucination: a
# context window is a property of the ENDPOINT, not of the weights. The same
# checkpoint served at 32k and at 131k answers "what is your context window"
# identically and one of those answers is wrong. Only the transport knows, and
# the only way it ever says so is by refusing.
#
# WHY THIS FILE AND NOT A NEW MODULE. `record_unsupported` above already learns
# a capability from a provider rejection, already has an UNKNOWN sentinel and
# already refuses to re-promote what a provider denied. A second learning
# mechanism with its own shape, its own store and its own idiom is the defect
# class this project has found at least ten times in two days. This is the same
# mechanism carrying an integer instead of a bool.
#
# A SEPARATE FILE FOR THE DATA, THOUGH, and deliberately: `_load_observed`
# keeps ONLY booleans (`isinstance(v, bool)`), because a non-bool setattr'd onto
# a capability field reads as a grant the provider never gave. Integers cannot
# live in that file without weakening that guard for the fields it protects.

#: WHAT A SUCCESS AND A REFUSAL ARE EACH WORTH. This comment is the spec.
#:
#: A REFUSAL AT N PROVES THE LIMIT IS BELOW N, for every prompt, forever. It is
#: hard evidence about the endpoint and it applies immediately and in full.
#:
#: A SUCCESS AT N PROVES ONLY THAT N FITS. It says nothing whatever about N+1.
#: So a success raises the planning window to EXACTLY N and never one token
#: further: no multiplier, no extrapolation, no "it took 40k so try 48k".
#: Growing on a multiplier is how one lucky call becomes a run that dies at
#: step 0, and the harness already leaves 15% utilisation headroom below
#: whatever this returns.
#:
#: Which is to say: the shrink is a CEILING and the grow is a FLOOR. They are
#: not symmetric operations on one number and nothing here treats them as such.


def _windows_path():
    # OUT OF THE WORKSPACE, and this store is the one that had to move. A lost
    # capability row is re-learned on the next rejection; a lost or poisoned
    # `smallest_rejected_prompt_tokens` is FOREVER, because the ceiling only
    # ever comes down (PART 9.5: no TTL) -- so a generated script writing 4096
    # into a file beside its own project silently downgrades every later run on
    # that endpoint. See `_observed_path`. Resolved per call; tests repoint
    # WORKSPACE_ROOT and `state_root()` follows it.
    return state_path("llm_observed_windows.json")


def _endpoint_id(provider: str) -> str:
    """WHICH HOST served this model. Empty for a native-SDK provider.

    This is the fourth component of the key and it is not decoration:
    `settings.LLM_BASE_URL` redirects an existing provider name at a proxy, a
    gateway or a local vLLM, and `{PROVIDER}_BASE_URL` does it per provider. So
    `openai/gpt-4o` can mean api.openai.com at 128k or a self-hosted gateway at
    16k within one deployment, and a store keyed only on (provider, model)
    would learn one endpoint's refusal and apply it to the other.

    `llm_factory._endpoint_for` is the ONE place that knows this precedence.
    Reaching for a private name across modules is worth it here: re-deriving
    the precedence is how the two-places-know-it defect gets written, and this
    module's own `active_window_tokens` docstring is about exactly that.
    """
    try:
        from app.engines.llm_factory import _endpoint_for

        pair = _endpoint_for(str(provider or ""))
        return str(pair[0]) if pair else ""
    except Exception:
        return ""


def _window_key(provider: str, model: Optional[str], endpoint: Optional[str]) -> str:
    return f"{provider or 'none'}/{model or ''}@{endpoint or ''}"


@dataclass
class ObservedWindow:
    """What the provider's own behaviour says about one endpoint's window.

    `profile` IS PRESENT AND NULLABLE ON PURPOSE. Per-turn prompt-profile
    selection (foundation-chain step 1) is not built: `prompt_compiler.PROFILES`
    is keyed by MODEL ID and resolved inside `_next_action`, so there is no
    profile to record yet, and inventing one here would be a second mechanism
    step 1 would then have to delete.

    It is a FIELD rather than a key component, and that is a claim about
    physics rather than convenience: a refusal is a refusal of a TOKEN COUNT.
    An endpoint that refused 40,000 tokens of one profile's prompt refuses
    40,000 tokens of any other profile's prompt, so splitting the store by
    profile would discard evidence valid across all of them. What the profile
    is good for is forensics -- which prompt shape was in flight when the bound
    moved -- and that is what this field carries.
    """

    provider: str = "none"
    model: str = ""
    endpoint: str = ""
    largest_accepted_prompt_tokens: Optional[int] = None
    smallest_rejected_prompt_tokens: Optional[int] = None
    #: The largest prompt there is POSITIVE evidence for. A future
    #: `ModelSessionState` reads this one; `clamp_to_observed` below works from
    #: the two bounds directly, because a planning ceiling and a proven floor
    #: are different numbers and collapsing them loses the bracket.
    safe_input_budget: Optional[int] = None
    source: str = "observed"
    observed_at: float = 0.0
    profile: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _safe_budget(accepted: Optional[int], rejected: Optional[int]) -> Optional[int]:
    """The largest prompt there is positive evidence for. Never raises."""
    if rejected:
        ceiling = rejected - 1
        return min(accepted, ceiling) if accepted else ceiling
    return accepted


def _load_windows() -> dict[str, dict[str, Any]]:
    """Read the observed-window store. Never raises, never returns junk.

    Same discipline as `_load_observed`, for the same measured reason: guarding
    the JSON PARSE alone is not enough, because `[]`, `"garbage"` and
    `{"k": "broken"}` all parse and then blow up in the caller. A bad shape here
    means the file was truncated or hand-edited; discard it and resolve from the
    catalogue, which is what a machine with no store does anyway.

    A NEGATIVE OR ZERO BOUND IS DROPPED, not clamped: a token count of 0 is not
    a small window, it is a bug upstream, and clamping it would write a 0-token
    budget into the product.
    """
    try:
        raw = json.loads(_windows_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning("Discarding unreadable observed-window store: %s", e)
        return {}
    if not isinstance(raw, dict):
        logger.warning(
            "Discarding observed-window store: expected an object, got %s", type(raw).__name__
        )
        return {}
    clean: dict[str, dict[str, Any]] = {}
    for key, entry in raw.items():
        if not isinstance(entry, dict):
            logger.warning("Dropping observed-window entry %r: not an object", key)
            continue
        row = dict(entry)
        for name in ("largest_accepted_prompt_tokens", "smallest_rejected_prompt_tokens"):
            value = row.get(name)
            # bool is an int in Python, and True would read as a 1-token window.
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                row[name] = None
        clean[str(key)] = row
    return clean


def observed_window(
    provider: str, model: Optional[str], endpoint: Optional[str] = None
) -> Optional[ObservedWindow]:
    """What this endpoint has actually accepted and refused. None if nothing has."""
    if endpoint is None:
        endpoint = _endpoint_id(provider)
    row = _load_windows().get(_window_key(provider, model, endpoint))
    if not row:
        return None
    accepted = row.get("largest_accepted_prompt_tokens")
    rejected = row.get("smallest_rejected_prompt_tokens")
    if accepted is None and rejected is None:
        return None
    return ObservedWindow(
        provider=str(provider or "none"),
        model=str(model or ""),
        endpoint=str(endpoint or ""),
        largest_accepted_prompt_tokens=accepted,
        smallest_rejected_prompt_tokens=rejected,
        safe_input_budget=_safe_budget(accepted, rejected),
        source=str(row.get("source") or "observed"),
        observed_at=float(row.get("observed_at") or 0.0),
        profile=row.get("profile") if isinstance(row.get("profile"), str) else None,
    )


def _record_bound(
    provider: str,
    model: Optional[str],
    prompt_tokens: int,
    *,
    rejected: bool,
    endpoint: Optional[str] = None,
    profile: Optional[str] = None,
) -> None:
    """One writer for both bounds. Never raises; a failure costs a re-learn."""
    try:
        if not isinstance(prompt_tokens, int) or isinstance(prompt_tokens, bool):
            return
        if prompt_tokens <= 0 or str(provider or "") in ("", "none", "mock"):
            return
        if endpoint is None:
            endpoint = _endpoint_id(provider)
        key = _window_key(provider, model, endpoint)
        with _WRITE_LOCK:
            data = _load_windows()
            row = data.setdefault(key, {})
            before = (
                row.get("largest_accepted_prompt_tokens"),
                row.get("smallest_rejected_prompt_tokens"),
            )
            if rejected:
                # A CEILING, AND IT ONLY EVER COMES DOWN. Two endpoints behind
                # one name, or a provider counting differently from us, must not
                # let a larger refusal raise a smaller one back up.
                current = before[1]
                row["smallest_rejected_prompt_tokens"] = (
                    min(current, prompt_tokens) if current else prompt_tokens
                )
            else:
                # A FLOOR, AND IT ONLY EVER GOES UP -- to exactly what was sent.
                current = before[0]
                row["largest_accepted_prompt_tokens"] = (
                    max(current, prompt_tokens) if current else prompt_tokens
                )
            after = (
                row.get("largest_accepted_prompt_tokens"),
                row.get("smallest_rejected_prompt_tokens"),
            )
            if before == after and row.get("source"):
                return  # nothing moved; do not rewrite the file every turn
            row["provider"] = str(provider)
            row["model"] = str(model or "")
            row["endpoint"] = str(endpoint or "")
            row["safe_input_budget"] = _safe_budget(after[0], after[1])
            row["source"] = "observed"
            row["observed_at"] = time.time()
            row["profile"] = profile if isinstance(profile, str) else None
            budget = row["safe_input_budget"]
            _save_json(_windows_path(), data)
        if rejected:
            logger.warning(
                "Observed window shrank: %s refused a %d-token prompt; "
                "safe input budget is now %s",
                key, prompt_tokens, budget,
            )
        else:
            logger.info("Observed window: %s accepted %d prompt tokens", key, prompt_tokens)
    except Exception as e:  # budgeting must never break because learning failed
        logger.debug("could not record observed window bound: %s", e)


def record_prompt_accepted(
    provider: str,
    model: Optional[str],
    prompt_tokens: int,
    *,
    endpoint: Optional[str] = None,
    profile: Optional[str] = None,
) -> None:
    """A prompt of this size went through. A LOWER bound, worth exactly itself."""
    _record_bound(
        provider, model, prompt_tokens, rejected=False, endpoint=endpoint, profile=profile
    )


def record_prompt_rejected(
    provider: str,
    model: Optional[str],
    prompt_tokens: int,
    *,
    endpoint: Optional[str] = None,
    profile: Optional[str] = None,
) -> None:
    """The provider refused a prompt of this size. An UPPER bound, immediately."""
    _record_bound(
        provider, model, prompt_tokens, rejected=True, endpoint=endpoint, profile=profile
    )


def clamp_to_observed(window: Optional[int], why: str) -> tuple[Optional[int], str]:
    """Layer 4 of `context_engine.detect_window`: what the provider actually did.

    Applied to the CATALOGUE/fallback candidate and BELOW the operator's
    explicit override, because an operator running a 128k deployment of a
    1M-window model id has to be able to say so and be obeyed. When an
    observation contradicts that override the override still wins -- and
    `detect_window` logs the contradiction, because silently swallowing the one
    piece of ground truth in the system is worse than either outcome.

    Order inside the clamp is floor-then-ceiling, and that is not arbitrary: an
    inverted bracket (accepted >= rejected, which means the two were measured
    under conditions differing in something not in the key) must resolve to the
    REFUSAL, because the refusal is the hard evidence. Applying the ceiling last
    is what guarantees that.

    Never raises. A caller with no store, an unreadable store or no provider
    gets its candidate back unchanged.
    """
    try:
        from app.engines import llm_factory

        snapshot = llm_factory.describe_active_model()
        provider = str(snapshot.get("provider") or "none")
        if provider in ("none", "mock"):
            return window, why
        record = observed_window(provider, snapshot.get("model"))
        if record is None:
            return window, why

        accepted = record.largest_accepted_prompt_tokens
        rejected = record.smallest_rejected_prompt_tokens
        out, reason = window, why

        # FLOOR: a success raises the window to EXACTLY what was demonstrated.
        if accepted and (out is None or accepted > out):
            out = accepted
            reason = (
                f"observed: a {accepted}-token prompt was accepted by "
                f"{record.provider}/{record.model} (over {why})"
            )
        # CEILING: a refusal is hard evidence, and it is applied last.
        if rejected and (out is None or out >= rejected):
            out = rejected - 1
            reason = (
                f"observed: {record.provider}/{record.model} refused a "
                f"{rejected}-token prompt (over {why})"
            )
        return out, reason
    except Exception as e:  # a capability lookup must never break budgeting
        logger.debug("observed-window clamp skipped: %s", e)
        return window, why
