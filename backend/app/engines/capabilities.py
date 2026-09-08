"""Capability & tool registry — the harness made declarative and model-agnostic.

Why this module exists
----------------------
Labrynn's claim is that the harness is the product: most of what it does is real
work that needs no model at all. That claim is only credible if it is *legible*
and *checkable*. This registry is where it becomes both:

  * every capability declares ``requires`` honestly (llm / sandbox / dataset /
    vision / structured_output). ``registry.moat_summary()`` then reports, from
    the data rather than from marketing, how many capabilities run with no model
    configured;
  * a capability whose requirements are unmet raises ``EnvironmentUnavailable``
    (error class ``CAPABILITY_UNAVAILABLE``) — a *different type*, never a
    result-shaped object. Structurally impossible to mistake a degraded path for
    a real answer. This is the anti-fabrication rule promoted from the LLM layer
    to the tool layer;
  * nothing here keys on provider names. Gating is on declared/measured model
    capabilities (tool_calling, structured_output, vision, long context), so a
    future model that is better at everything makes the harness better without
    any code change here.

Registration is by *wrapping* the engines that already exist. This module owns
no analysis logic and computes no statistics of its own — it cannot fabricate a
number because it never produces one.
"""
from __future__ import annotations

import logging
import os
import re
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from app.config import settings
from app.engines.data_engine import DataEngine
from app.engines.investigation import InvestigationEngine
from app.engines.llm_factory import describe_active_model
from app.engines.sandbox import ExecutionSandbox

logger = logging.getLogger("labrynn.capabilities")


# ======================================================================
# ERROR TAXONOMY
# ======================================================================
class ErrorClass(str, Enum):
    """Retry semantics, not prose. The retryable/terminal split is the point.

    A caller must be able to decide *what to do next* from the type alone —
    blind retry is a documented production failure mode (auth failures and
    post-write timeouts must never be repeated).
    """

    RETRYABLE_TRANSIENT = "retryable_transient"        # same args, after backoff
    RETRYABLE_MODIFIED = "retryable_modified"          # corrected args only
    TERMINAL_PERMANENT = "terminal_permanent"          # replan; never retry
    CAPABILITY_UNAVAILABLE = "capability_unavailable"  # degrade honestly; NOT a failure


class CapabilityError(Exception):
    """Base for every classifiable capability failure.

    Carries remediation text because "read the file again" recovers where "error
    code 4" does not, and ``details`` so nothing measured (e.g. a timed-out run's
    stdout) is thrown away by the act of raising.
    """

    error_class: ErrorClass = ErrorClass.TERMINAL_PERMANENT

    def __init__(
        self,
        message: str,
        *,
        capability_id: Optional[str] = None,
        remediation: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.capability_id = capability_id
        self.remediation = remediation
        self.details = details or {}

    @property
    def retryable(self) -> bool:
        return self.error_class in (
            ErrorClass.RETRYABLE_TRANSIENT,
            ErrorClass.RETRYABLE_MODIFIED,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": type(self).__name__,
            "error_class": self.error_class.value,
            "capability_id": self.capability_id,
            "message": self.message,
            "remediation": self.remediation,
            "retryable": self.retryable,
            "details": self.details,
        }


class InvalidArguments(CapabilityError):
    """Arguments did not match the declared schema. Retry with corrected args."""

    error_class = ErrorClass.RETRYABLE_MODIFIED


class EnvironmentUnavailable(CapabilityError):
    """A declared requirement is not satisfied right now (no model, no dataset...).

    Not a failure of the capability — a truthful statement about the environment.
    """

    error_class = ErrorClass.CAPABILITY_UNAVAILABLE


class ExecutionFailed(CapabilityError):
    """The capability ran and failed for a reason repeating it will not fix."""

    error_class = ErrorClass.TERMINAL_PERMANENT


class Timeout(CapabilityError):
    """Wall-clock ceiling hit. Safe to repeat only when the capability is idempotent."""

    error_class = ErrorClass.RETRYABLE_TRANSIENT


class BudgetExceeded(CapabilityError):
    """A resource ceiling (RAM, tokens, cost) was hit. The same call repeats it."""

    error_class = ErrorClass.TERMINAL_PERMANENT


# ======================================================================
# MODEL CAPABILITIES  (detection, never version sniffing)
# ======================================================================
# Declared floors for model families we know about. Field names deliberately
# mirror LiteLLM's catalog (supports_vision / supports_response_schema / ...) so
# adopting a real catalog later is a rename, not a redesign.
#
# An UNKNOWN model must degrade to "assume nothing beyond text completion" —
# never to "assume the last model I knew about". That is the whole rule.
@dataclass(frozen=True)
class ModelCapabilities:
    """What the configured model can actually be asked to do."""

    provider: str = "none"
    model: Optional[str] = None
    configured: bool = False           # a real provider is reachable
    tool_calling: bool = False
    parallel_tool_calls: bool = False
    structured_output: bool = False
    strict_schema: bool = False
    vision: bool = False
    long_context_tokens: int = 0
    prompt_caching: bool = False
    source: str = "no model configured"

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "configured": self.configured,
            "tool_calling": self.tool_calling,
            "parallel_tool_calls": self.parallel_tool_calls,
            "structured_output": self.structured_output,
            "strict_schema": self.strict_schema,
            "vision": self.vision,
            "long_context_tokens": self.long_context_tokens,
            "prompt_caching": self.prompt_caching,
            "source": self.source,
        }


def probe_model_capabilities() -> ModelCapabilities:
    """Report what the configured model can do, asserting nothing unproven.

    Delegates entirely to app.engines.llm.capabilities via describe_active_model().
    That module is the single source of truth: it resolves from a vendored
    registry, treats an unknown model as UNKNOWN rather than guessing, and
    DEMOTES a capability when the provider actually rejects it — persisting that
    observation.

    This function previously matched model-name substrings against a local
    table, which meant "my-claude-clone-local" was granted vision, structured
    output and a 200,000-token context because it contains "claude", and that
    guess overrode a rejection the sibling module had already observed. Two
    modules shipping opposite rules is worse than either rule alone.

    Tri-state is collapsed conservatively here: only an explicit True enables a
    capability, because this value gates whether a capability is offered. UNKNOWN
    (None) reads as "not yet proven", and `source` says so rather than implying
    the model lacks the feature.
    """
    active = describe_active_model()

    has_key = bool(settings.ANTHROPIC_API_KEY or settings.OPENAI_API_KEY)
    if not has_key:
        return ModelCapabilities(
            provider="none",
            model=None,
            configured=False,
            source=(
                "no OPENAI_API_KEY or ANTHROPIC_API_KEY set "
                f"(last resolved: {active.get('provider')}/{active.get('model')})"
            ),
        )

    model = active.get("model") if not active.get("is_mock") else None
    model = model or settings.DEFAULT_MODEL
    provider = active.get("provider") if not active.get("is_mock") else None
    provider = provider or ("anthropic" if settings.ANTHROPIC_API_KEY else "openai")

    # Resolve for the CONFIGURED provider/model, not for whatever was last used.
    # describe_active_model()["capabilities"] reflects the most recent get_llm()
    # call, so on a fresh process — or after settings change — it reports the
    # mock's capabilities for a real configured model.
    from app.engines.llm.capabilities import capabilities_for

    resolved = capabilities_for(str(provider), str(model))
    caps = resolved.as_dict()
    provenance = resolved.provenance

    def yes(key: str) -> bool:
        """True only on an explicit True. None (UNKNOWN) is not a grant."""
        return caps.get(key) is True

    unknowns = [k for k in (
        "supports_tools", "supports_response_schema", "supports_vision",
        "supports_prompt_caching",
    ) if caps.get(k) is None]

    return ModelCapabilities(
        provider=provider,
        model=model,
        configured=True,
        tool_calling=yes("supports_tools"),
        # No separate parallel-tool signal exists upstream; do not invent one.
        parallel_tool_calls=False,
        structured_output=yes("supports_response_schema") or yes("supports_json_mode"),
        strict_schema=yes("supports_response_schema"),
        vision=yes("supports_vision"),
        long_context_tokens=int(caps.get("max_input_tokens") or 0),
        prompt_caching=yes("supports_prompt_caching"),
        source=(
            f"llm.capabilities registry (provenance: {provenance})"
            + (f"; unproven: {', '.join(unknowns)}" if unknowns else "")
        ),
    )


# ======================================================================
# REQUIREMENTS + ENVIRONMENT
# ======================================================================
@dataclass(frozen=True)
class Requires:
    """What a capability needs in order to produce a real answer."""

    llm: bool = False
    sandbox: bool = False
    dataset: bool = False
    vision: bool = False
    structured_output: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {
            "llm": self.llm,
            "sandbox": self.sandbox,
            "dataset": self.dataset,
            "vision": self.vision,
            "structured_output": self.structured_output,
        }


@dataclass(frozen=True)
class Environment:
    """What is actually available right now, with a reason for each gap."""

    model: ModelCapabilities
    sandbox_ok: bool
    sandbox_reason: str
    dataset_ok: bool
    dataset_reason: str

    def unmet(self, requires: Requires) -> Optional[tuple[str, str]]:
        """Return (requirement, reason) for the first unmet requirement, else None."""
        if requires.llm and not self.model.configured:
            return ("llm", self.model.source)
        if requires.vision and not self.model.vision:
            return ("vision", f"active model has no vision capability ({self.model.source})")
        if requires.structured_output and not self.model.structured_output:
            return ("structured_output",
                    f"active model does not support structured output ({self.model.source})")
        if requires.sandbox and not self.sandbox_ok:
            return ("sandbox", self.sandbox_reason)
        if requires.dataset and not self.dataset_ok:
            return ("dataset", self.dataset_reason)
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model.to_dict(),
            "sandbox_ok": self.sandbox_ok,
            "sandbox_reason": self.sandbox_reason,
            "dataset_ok": self.dataset_ok,
            "dataset_reason": self.dataset_reason,
        }


def probe_environment(dataset_path: Optional[str] = None) -> Environment:
    """Measure the environment. Every 'not available' comes with a reason."""
    workspace = settings.WORKSPACE_ROOT
    try:
        workspace.mkdir(parents=True, exist_ok=True)
        writable = os.access(workspace, os.W_OK)
        sandbox_reason = "" if writable else f"workspace {workspace} is not writable"
    except OSError as e:
        writable = False
        sandbox_reason = f"workspace {workspace} is not usable: {e}"

    interpreter_ok = bool(sys.executable) and Path(sys.executable).exists()
    if writable and not interpreter_ok:
        sandbox_reason = f"no usable python interpreter at {sys.executable!r}"
    sandbox_ok = writable and interpreter_ok

    if not dataset_path:
        dataset_ok, dataset_reason = False, "no dataset attached to this run"
    elif not Path(dataset_path).exists():
        dataset_ok, dataset_reason = False, f"dataset path does not exist: {dataset_path}"
    else:
        dataset_ok, dataset_reason = True, ""

    return Environment(
        model=probe_model_capabilities(),
        sandbox_ok=sandbox_ok,
        sandbox_reason=sandbox_reason or "ok",
        dataset_ok=dataset_ok,
        dataset_reason=dataset_reason or "ok",
    )


# ======================================================================
# CAPABILITY DESCRIPTOR
# ======================================================================
# Portable JSON Schema subset. One schema cannot satisfy every provider at once
# (OpenAI strict mode rejects minLength/maxLength and requires every property;
# Anthropic rejects numeric bounds), so we register only what all of them accept
# and enforce the dropped bounds in Python, where we control the executor.
_PORTABLE_TYPES = {"string", "number", "integer", "boolean", "object", "array"}
_NON_PORTABLE_KEYS = {
    "minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum",
    "exclusiveMaximum", "pattern", "oneOf", "anyOf", "allOf", "not", "$ref",
    "patternProperties", "additionalItems",
}
_MAX_SCHEMA_DEPTH = 3

_PY_TYPES: dict[str, Any] = {
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
    "object": dict,
    "array": (list, tuple),
}


def validate_portable_schema(schema: dict[str, Any], _depth: int = 1) -> None:
    """Raise ValueError if `schema` leaves the cross-provider portable subset."""
    if _depth > _MAX_SCHEMA_DEPTH:
        raise ValueError(f"schema nests deeper than {_MAX_SCHEMA_DEPTH} levels")
    if not isinstance(schema, dict):
        raise ValueError("schema must be an object")
    if _depth == 1 and schema.get("type") != "object":
        raise ValueError("top-level schema type must be 'object'")
    offending = _NON_PORTABLE_KEYS & set(schema)
    if offending:
        raise ValueError(f"non-portable schema keys: {sorted(offending)}")
    stype = schema.get("type")
    if stype is not None and stype not in _PORTABLE_TYPES:
        raise ValueError(f"non-portable type: {stype!r}")
    props = schema.get("properties", {})
    if stype == "object" and not isinstance(props, dict):
        raise ValueError("'properties' must be an object")
    required = schema.get("required", [])
    if not isinstance(required, list):
        raise ValueError("'required' must be a list")
    for name in required:
        if name not in props:
            raise ValueError(f"required property {name!r} is not declared in properties")
    for name, sub in props.items():
        if not isinstance(sub, dict) or "type" not in sub:
            raise ValueError(f"property {name!r} must declare a type")
        if not sub.get("description"):
            # Argument names and descriptions carry most of the discriminating
            # signal for both tool search and argument filling — the cheapest
            # reliability win available. So require them at registration.
            raise ValueError(f"property {name!r} must have a description")
        validate_portable_schema(sub, _depth + 1)


@dataclass(frozen=True)
class Capability:
    """One thing Labrynn can do, described as data rather than as a function name.

    Annotation polarity matches MCP's ToolAnnotations exactly (read_only False,
    destructive True, idempotent False by default) so definitions can be
    exchanged with MCP servers with no translation table — and so the default
    assumption is "this can hurt you".

    Names live in the registry as data, not as Python function names, because
    naming scheme is an eval-tunable parameter, not a settled decision.
    """

    id: str
    name: str
    summary: str             # L1 card: always resident, one line
    description: str         # L2: loaded on selection
    input_schema: dict[str, Any]
    output_type: str
    fn: Callable[..., Any]
    requires: Requires = field(default_factory=Requires)
    # Numeric bounds cannot travel in input_schema — 'minimum'/'maximum' are
    # outside the cross-provider portable subset — so they live here and are
    # enforced locally. Without this the docstring's promise to "enforce the
    # dropped bounds in Python" was unimplemented: max_ram_mb=-1 was accepted
    # and came back as 'Peak RAM 1.9 MB exceeded ceiling of -1 MB', a nonsense
    # ceiling reported as a real budget failure.
    bounds: dict[str, tuple[Optional[float], Optional[float]]] = field(default_factory=dict)
    read_only: bool = False
    destructive: bool = True
    idempotent: bool = False
    tier: str = "L2"

    @property
    def requires_llm(self) -> bool:
        """Honest, single source of truth. Nothing else may claim otherwise."""
        return self.requires.llm

    def card(self) -> dict[str, Any]:
        """L1 card — what stays resident in context."""
        return {"id": self.id, "name": self.name, "summary": self.summary,
                "requires_llm": self.requires_llm, "read_only": self.read_only}

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.card(),
            "description": self.description,
            "input_schema": self.input_schema,
            "output_type": self.output_type,
            "requires": self.requires.to_dict(),
            "destructive": self.destructive,
            "idempotent": self.idempotent,
            "tier": self.tier,
        }


@dataclass(frozen=True)
class CapabilityStatus:
    id: str
    available: bool
    reason: str
    unmet_requirement: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "available": self.available, "reason": self.reason,
                "unmet_requirement": self.unmet_requirement}


# ======================================================================
# REGISTRY
# ======================================================================
_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())


class CapabilityRegistry:
    """Register, look up, list, shortlist, and invoke capabilities."""

    def __init__(self) -> None:
        self._caps: dict[str, Capability] = {}

    # -- registration -------------------------------------------------
    def register(self, cap: Capability) -> Capability:
        if cap.id in self._caps:
            raise ValueError(f"capability already registered: {cap.id}")
        # Validate at registration, not at call time, so a bad schema fails in
        # the unit test rather than in front of a user mid-run.
        validate_portable_schema(cap.input_schema)
        self._caps[cap.id] = cap
        return cap

    def unregister(self, capability_id: str) -> None:
        self._caps.pop(capability_id, None)

    # -- lookup / listing ---------------------------------------------
    def __contains__(self, capability_id: object) -> bool:
        return capability_id in self._caps

    def __len__(self) -> int:
        return len(self._caps)

    def get(self, capability_id: str) -> Capability:
        try:
            return self._caps[capability_id]
        except KeyError:
            near = ", ".join(c.id for c in self.search(capability_id, k=3)) or "none"
            raise InvalidArguments(
                f"unknown capability: {capability_id!r}",
                capability_id=capability_id,
                remediation=f"Use one of: {', '.join(sorted(self._caps))}. Closest: {near}.",
            ) from None

    def list(
        self,
        *,
        requires_llm: Optional[bool] = None,
        read_only: Optional[bool] = None,
    ) -> list[Capability]:
        caps = sorted(self._caps.values(), key=lambda c: c.id)
        if requires_llm is not None:
            caps = [c for c in caps if c.requires_llm is requires_llm]
        if read_only is not None:
            caps = [c for c in caps if c.read_only is read_only]
        return caps

    def cards(self) -> list[dict[str, Any]]:
        return [c.card() for c in self.list()]

    # -- deterministic shortlisting (no LLM, always available) ---------
    def search(self, intent: str, k: int = 5) -> list[Capability]:
        """Rank capabilities by token overlap with the intent.

        Shortlisting — not compression — is the point: a shorter candidate list
        measurably improves selection accuracy even when nothing is near a
        context limit. An LLM selector, when one exists, must re-rank THIS list
        rather than replace it, so the no-model path stays identical and a
        better model only improves the final pick.

        ponytail: token overlap, not BM25. Correct at this registry size;
        upgrade to a SQLite FTS5 table with bm25() ranking when the registry
        passes ~50 capabilities and recall measurably drops.
        """
        wanted = set(_tokens(intent))
        if not wanted:
            return []
        scored: list[tuple[int, Capability]] = []
        for cap in self.list():
            args = " ".join(cap.input_schema.get("properties", {}))
            score = (
                3 * len(wanted & set(_tokens(cap.id + " " + cap.name)))
                + 2 * len(wanted & set(_tokens(cap.summary)))
                + 2 * len(wanted & set(_tokens(args)))
                + len(wanted & set(_tokens(cap.description)))
            )
            if score:
                scored.append((score, cap))
        scored.sort(key=lambda pair: (-pair[0], pair[1].id))
        return [cap for _, cap in scored[:k]]

    # -- availability resolution --------------------------------------
    def availability(self, env: Optional[Environment] = None) -> list[CapabilityStatus]:
        env = env or probe_environment()
        out: list[CapabilityStatus] = []
        for cap in self.list():
            unmet = env.unmet(cap.requires)
            if unmet is None:
                out.append(CapabilityStatus(cap.id, True, "ok"))
            else:
                requirement, reason = unmet
                out.append(CapabilityStatus(
                    cap.id, False, f"requires {requirement}: {reason}", requirement
                ))
        return out

    def available(self, env: Optional[Environment] = None) -> list[Capability]:
        env = env or probe_environment()
        return [c for c in self.list() if env.unmet(c.requires) is None]

    def moat_summary(self) -> dict[str, Any]:
        """How much of Labrynn works with no model configured — counted, not claimed."""
        caps = self.list()
        no_llm = [c.id for c in caps if not c.requires_llm]
        return {
            "total": len(caps),
            "no_llm_count": len(no_llm),
            "no_llm_capability_ids": sorted(no_llm),
            "llm_capability_ids": sorted(c.id for c in caps if c.requires_llm),
            "read_only_ids": sorted(c.id for c in caps if c.read_only),
        }

    def report(self, env: Optional[Environment] = None) -> dict[str, Any]:
        env = env or probe_environment()
        return {
            "environment": env.to_dict(),
            "moat": self.moat_summary(),
            "capabilities": [s.to_dict() for s in self.availability(env)],
        }

    # -- invocation ---------------------------------------------------
    def invoke(
        self,
        capability_id: str,
        *,
        env: Optional[Environment] = None,
        **kwargs: Any,
    ) -> Any:
        """Run a capability, or raise a *typed* error. Never returns a fake result."""
        cap = self.get(capability_id)

        # Validate arguments BEFORE probing the environment. With the probe
        # first, a wrong-typed argument surfaced as CAPABILITY_UNAVAILABLE —
        # passing dataset_path=123 made _dataset_arg() yield nothing, so the
        # probe reported "no dataset attached" and the caller was told to attach
        # one when the real fix was to pass a string. Misclassified errors send
        # an agent down the wrong remediation path.
        _check_arguments(cap, kwargs)

        if env is None:
            # Requirement probing must see the dataset the caller is passing in,
            # otherwise every dataset-backed capability reports "no dataset".
            env = probe_environment(dataset_path=_dataset_arg(kwargs))

        unmet = env.unmet(cap.requires)
        if unmet is not None:
            requirement, reason = unmet
            raise EnvironmentUnavailable(
                f"{cap.id} requires {requirement}, which is not available: {reason}",
                capability_id=cap.id,
                remediation=_REMEDIATION.get(requirement, "Attach the missing resource."),
                details={"unmet_requirement": requirement},
            )

        try:
            return cap.fn(**kwargs)
        except CapabilityError:
            raise
        except FileNotFoundError as e:
            raise ExecutionFailed(
                f"{cap.id}: {e}", capability_id=cap.id,
                remediation="Check the path exists and is readable, then replan.",
            ) from e
        except (TypeError, ValueError) as e:
            # Schema validation is coarse by design (portable subset). Anything
            # the callee itself rejects is still an argument problem, so it is
            # RETRYABLE_MODIFIED: retry with corrected arguments.
            raise InvalidArguments(
                f"{cap.id} rejected the arguments: {e}", capability_id=cap.id,
                remediation=f"Correct the arguments to match: {cap.input_schema}",
            ) from e
        except Exception as e:  # noqa: BLE001 — classify, never swallow
            logger.exception("capability %s failed", cap.id)
            raise ExecutionFailed(
                f"{cap.id} failed: {type(e).__name__}: {e}", capability_id=cap.id,
                remediation="Inspect the error and replan; repeating this call will not help.",
            ) from e


_REMEDIATION = {
    "llm": "Set OPENAI_API_KEY or ANTHROPIC_API_KEY in backend/.env. Until then this "
           "capability is unavailable and no result can be produced for it.",
    "vision": "Configure a vision-capable model; the active model cannot read images.",
    "structured_output": "Configure a model that supports structured output.",
    "sandbox": "Make the workspace directory writable and ensure a python interpreter exists.",
    "dataset": "Attach a dataset file to the run and pass its path.",
}

_DATASET_ARG_NAMES = ("dataset_path", "file_path")


def _dataset_arg(kwargs: dict[str, Any]) -> Optional[str]:
    for name in _DATASET_ARG_NAMES:
        value = kwargs.get(name)
        if value:
            return str(value)
    return None


def _check_arguments(cap: Capability, kwargs: dict[str, Any]) -> None:
    """Validate at the trust boundary. Bad args are RETRYABLE_MODIFIED, with how-to."""
    props: dict[str, Any] = cap.input_schema.get("properties", {})
    required: list[str] = cap.input_schema.get("required", [])

    unknown = sorted(set(kwargs) - set(props))
    if unknown:
        raise InvalidArguments(
            f"{cap.id}: unknown argument(s) {unknown}", capability_id=cap.id,
            remediation=f"Accepted arguments: {sorted(props)}.",
        )
    missing = [name for name in required if name not in kwargs]
    if missing:
        raise InvalidArguments(
            f"{cap.id}: missing required argument(s) {missing}", capability_id=cap.id,
            remediation="; ".join(
                f"{n} ({props[n].get('type')}): {props[n].get('description')}" for n in missing
            ),
        )
    for name, value in kwargs.items():
        spec = props[name]
        if value is None and name not in required:
            continue  # optional argument explicitly cleared
        declared = spec.get("type")
        expected = _PY_TYPES.get(declared)
        # bool is a subclass of int in Python, so True would pass an isinstance
        # check for "integer"/"number". Reject it explicitly first.
        if declared in ("integer", "number") and isinstance(value, bool):
            raise InvalidArguments(
                f"{cap.id}: argument {name!r} must be {declared}, got bool",
                capability_id=cap.id,
                remediation=f"{name} ({declared}): {spec.get('description')}",
            )
        if expected and not isinstance(value, expected):
            raise InvalidArguments(
                f"{cap.id}: argument {name!r} must be {declared}, "
                f"got {type(value).__name__}",
                capability_id=cap.id,
                remediation=f"{name} ({declared}): {spec.get('description')}",
            )
        enum = spec.get("enum")
        if enum and value not in enum:
            raise InvalidArguments(
                f"{cap.id}: argument {name!r} must be one of {enum}", capability_id=cap.id,
                remediation=f"{name}: {spec.get('description')}",
            )
        lo, hi = cap.bounds.get(name, (None, None))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if lo is not None and value < lo:
                raise InvalidArguments(
                    f"{cap.id}: argument {name!r} must be >= {lo}, got {value}",
                    capability_id=cap.id,
                    remediation=f"{name} accepts {lo}..{hi if hi is not None else 'unbounded'}.",
                )
            if hi is not None and value > hi:
                raise InvalidArguments(
                    f"{cap.id}: argument {name!r} must be <= {hi}, got {value}",
                    capability_id=cap.id,
                    remediation=f"{name} accepts {lo if lo is not None else 'unbounded'}..{hi}.",
                )


# ======================================================================
# BUILT-IN CAPABILITIES — thin wrappers over engines that already exist.
# No analysis logic lives here; these adapt call shape and classify failure.
# ======================================================================
def _profile_dataset(file_path: str) -> dict[str, Any]:
    return DataEngine.profile_file(file_path).model_dump()


def _rank_signals(
    dataset_path: str, target: str, max_signals: int = 8
) -> list[dict[str, Any]]:
    # Returns [] when no association is measurable. That empty list is the
    # honest answer; it must never be padded with plausible-looking features.
    return InvestigationEngine.rank_candidate_signals(dataset_path, target, max_signals)


def _parse_result_block(stdout: str) -> Optional[dict[str, Any]]:
    # None means "the run printed no result block" — a real, reportable outcome,
    # and the reason a finding can never be authored without executed evidence.
    return InvestigationEngine.parse_result_block(stdout)


def _execute_python(
    code: str,
    dataset_path: Optional[str] = None,
    max_time_sec: int = 30,
    max_ram_mb: int = 1024,
) -> dict[str, Any]:
    # Constructed per call so a monkeypatched WORKSPACE_ROOT (tests, per-run
    # workspaces) is honoured instead of frozen at import time.
    result = ExecutionSandbox().execute_python(
        code=code, dataset_path=dataset_path,
        max_time_sec=max_time_sec, max_ram_mb=max_ram_mb,
    )
    payload = result.to_dict()
    message = result.error_message or ""
    # A script that exits non-zero is a normal, informative outcome: it is
    # returned with success=False so stdout/stderr survive. Only the harness's
    # OWN ceilings become typed errors, because those change what to do next —
    # and the full payload rides along in details so nothing measured is lost.
    #
    # ponytail: the ceiling is detected from ExecutionResult.error_message text
    # because ExecutionResult exposes no typed reason. Upgrade path: add a
    # `reason` field there (see shared_file_changes_needed) and switch on it.
    if "timed out after" in message:
        raise Timeout(message, capability_id="sandbox_execute_python",
                      remediation="Raise max_time_sec or reduce the work the script does.",
                      details=payload)
    if "Peak RAM" in message:
        raise BudgetExceeded(message, capability_id="sandbox_execute_python",
                             remediation="Raise max_ram_mb or process the data in chunks.",
                             details=payload)
    return payload


def register_builtins(registry: CapabilityRegistry) -> CapabilityRegistry:
    """Register the capabilities Labrynn actually has today.

    Every one of them declares requires.llm = False, because every one of them
    genuinely runs with no model configured. That is the moat, stated as data
    a test can assert on rather than as a claim in a README.
    """
    registry.register(Capability(
        id="dataset_profile",
        name="Profile dataset",
        summary="Measure schema, types, null counts and target candidate of a data file.",
        description=(
            "Reads a CSV/Parquet/JSON file and returns a DatasetProfile: per-column "
            "inferred type, null count, distinct count, sample values, numeric min/max/mean, "
            "row and column counts, a preview, and a heuristic target-column candidate. "
            "All values are measured from the file; nothing is inferred by a model."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "file_path": {"type": "string",
                              "description": "Absolute path to the dataset file to profile."},
            },
            "required": ["file_path"],
        },
        output_type="DatasetProfile",
        fn=_profile_dataset,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="investigation_rank_signals",
        name="Rank candidate signals",
        summary="Rank features by measured association (pearson, group-mean spread) with a target.",
        description=(
            "Loads a sample of the dataset and ranks every other column against the target "
            "by effect size: |pearson r| for numeric columns, group-mean spread over standard "
            "deviation for low-cardinality categoricals. Returns an empty list when the file "
            "is unreadable or the target is unusable, rather than inventing candidates."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "dataset_path": {"type": "string",
                                 "description": "Absolute path to the dataset file."},
                "target": {"type": "string",
                           "description": "Name of the target/outcome column to rank against."},
                "max_signals": {"type": "integer",
                                "description": "Maximum number of ranked signals to return."},
            },
            "required": ["dataset_path", "target"],
        },
        output_type="array<signal>",
        fn=_rank_signals,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="investigation_parse_result_block",
        name="Parse sandbox result block",
        summary="Extract the machine-readable result block a sandbox run printed to stdout.",
        description=(
            "Finds the <<<LABRYNN_RESULT>>>{json}<<<END>>> block in captured stdout and "
            "returns the decoded object. Returns null when no block is present or the JSON "
            "is malformed — which is how the harness knows a test did not actually run, "
            "instead of reporting a finding nobody computed."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "stdout": {"type": "string",
                           "description": "Captured stdout from a sandbox execution."},
            },
            "required": ["stdout"],
        },
        output_type="object|null",
        fn=_parse_result_block,
        requires=Requires(),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="sandbox_execute_python",
        name="Execute python in the sandbox",
        summary="Run a Python snippet in a monitored subprocess with RAM and time ceilings.",
        description=(
            "Executes code in an isolated subprocess with DATASET_PATH, WORKSPACE_DIR and "
            "PLOTS_DIR injected, enforcing wall-clock and peak-RAM ceilings with a kill-tree, "
            "and reporting stdout, stderr, duration, measured peak RAM and newly created plot "
            "artifacts. A non-zero exit is returned as success=False; hitting a harness "
            "ceiling raises Timeout or BudgetExceeded instead."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python source to execute."},
                "dataset_path": {"type": "string",
                                 "description": "Path bound to DATASET_PATH inside the script."},
                "max_time_sec": {"type": "integer",
                                 "description": "Wall-clock ceiling in seconds."},
                "max_ram_mb": {"type": "integer",
                               "description": "Peak RSS ceiling in MB, including child processes."},
            },
            "required": ["code"],
        },
        output_type="ExecutionResult",
        fn=_execute_python,
        requires=Requires(sandbox=True),
        # The ceilings are a trust boundary: a negative or absurd value must be
        # rejected here, not passed to the sandbox where it becomes a nonsense
        # budget failure ("Peak RAM 1.9 MB exceeded ceiling of -1 MB").
        bounds={
            "max_time_sec": (1, 3600),
            "max_ram_mb": (64, 65536),
        },
        # NOT read-only: it writes plot artifacts and whatever the script writes.
        # read_only means "cannot change state", so anything that logs or writes
        # is false here — mislabelling it would licence unsafe parallel fan-out.
        read_only=False, destructive=True, idempotent=False, tier="L1",
    ))
    return registry


REGISTRY = register_builtins(CapabilityRegistry())


def get_registry() -> CapabilityRegistry:
    """The process-wide registry. One instance; tests may build their own."""
    return REGISTRY
