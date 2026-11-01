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

import inspect
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from types import UnionType
from typing import Any, Callable, Optional, Union, get_args, get_origin, get_type_hints

from app.config import settings
from app.engines.data_engine import DataEngine, OP_NAMES, _WIRE_FORM
from app.engines.investigation import InvestigationEngine
from app.engines.llm_factory import describe_active_model
from app.engines.sandbox import ExecutionSandbox
from app.engines.table_io import read_csv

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
    #: Reaches a host outside this machine. Only the web capabilities declare
    #: it, and it is not a fiction: on a box with no http client installed they
    #: cannot run at all, and an environment that has not been probed for it is
    #: not the same as one known to have it. Declaring nothing put them in
    #: `available()` for every environment — including the one `probe` reports
    #: when the workspace is unusable and no dataset is attached.
    network: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {
            "llm": self.llm,
            "sandbox": self.sandbox,
            "dataset": self.dataset,
            "vision": self.vision,
            "structured_output": self.structured_output,
            "network": self.network,
        }


@dataclass(frozen=True)
class Environment:
    """What is actually available right now, with a reason for each gap."""

    model: ModelCapabilities
    sandbox_ok: bool
    sandbox_reason: str
    dataset_ok: bool
    dataset_reason: str
    #: Defaults to NOT PROBED, which is refusal rather than permission: an
    #: environment built by hand (a test fixture, a caller constructing one for
    #: a gating decision) has said nothing about the network, and "said nothing"
    #: must not read as "yes". `probe_environment` fills both fields in.
    network_ok: bool = False
    network_reason: str = "outbound network was not probed for this environment"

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
        if requires.network and not self.network_ok:
            return ("network", self.network_reason)
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model.to_dict(),
            "sandbox_ok": self.sandbox_ok,
            "sandbox_reason": self.sandbox_reason,
            "dataset_ok": self.dataset_ok,
            "dataset_reason": self.dataset_reason,
            "network_ok": self.network_ok,
            "network_reason": self.network_reason,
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

    # What is actually checkable here without spending a request: whether this
    # process HAS an http client. It is the honest half of "can we reach the
    # web" — a box with no httpx cannot fetch anything, full stop — and the
    # reason says plainly that reachability itself is only known from the
    # request, so nothing downstream can read this as a promise that a host
    # will answer. A probe that opened a connection would make every capability
    # lookup pay for a round trip.
    try:
        import httpx  # noqa: F401

        network_ok, network_reason = True, (
            "an http client is installed; whether a host answers is known only from the "
            "request itself"
        )
    except Exception as e:  # pragma: no cover - httpx is a hard dependency here
        network_ok, network_reason = False, f"no usable http client in this process: {e}"

    return Environment(
        model=probe_model_capabilities(),
        sandbox_ok=sandbox_ok,
        sandbox_reason=sandbox_reason or "ok",
        dataset_ok=dataset_ok,
        dataset_reason=dataset_reason or "ok",
        network_ok=network_ok,
        network_reason=network_reason,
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


#: Annotation -> portable JSON type. `bool` before `int` is not needed here
#: (these are dict keys, not isinstance checks) but `bool` must be present, or
#: a boolean argument would fall through to the `int` entry it subclasses.
_JSON_TYPES: dict[Any, str] = {
    str: "string",
    bool: "boolean",
    int: "integer",
    float: "number",
    dict: "object",
    list: "array",
}


def _json_type(ann: Any) -> dict[str, Any]:
    """One resolved annotation -> the portable `{"type": ...}` it maps to.

    `Optional[X]` is X's type (a JSON schema in the portable subset cannot say
    "or null" — `anyOf` is non-portable — and every Optional here means "may be
    omitted", which `required` already carries). `list[str]` gains `items`;
    a bare `list`/`dict` gets none, which is what the hand-written schemas did.
    """
    origin = get_origin(ann)
    if origin is Union or origin is UnionType:
        inner = [a for a in get_args(ann) if a is not type(None)]
        if len(inner) != 1:
            raise ValueError(f"cannot map union annotation to one JSON type: {ann!r}")
        return _json_type(inner[0])
    if origin is not None:                      # list[str], dict[str, Any], ...
        if origin not in _JSON_TYPES:
            raise ValueError(f"cannot map annotation to a portable JSON type: {ann!r}")
        out: dict[str, Any] = {"type": _JSON_TYPES[origin]}
        args = get_args(ann)
        if origin is list and args:
            out["items"] = _json_type(args[0])
        return out
    if ann in _JSON_TYPES:
        return {"type": _JSON_TYPES[ann]}
    raise ValueError(f"cannot map annotation to a portable JSON type: {ann!r}")


def schema_of(
    fn: Callable[..., Any],
    docs: dict[str, Any],
) -> dict[str, Any]:
    """Build an `input_schema` FROM the handler it dispatches to.

    The STRUCTURAL half — which arguments exist, what JSON type each is, which
    are required — is read off `inspect.signature` + `get_type_hints`, so it
    cannot disagree with the function. The half a signature does not carry
    stays hand-written and arrives in `docs`, keyed by parameter name, as
    either a description string or a ``(description, extra)`` pair whose
    `extra` (an `enum`, a nested `items`) is merged verbatim.

    ``set(docs) != set(params)`` RAISES, and that raise is the whole mechanism:
    a parameter added to a handler with no `docs` entry — or a `docs` entry for
    a parameter that was removed — fails at module import, before `REGISTRY`
    exists. The drift that shipped `data_transform` with no `output_root` in
    its schema (a 100%-broken capability under a green suite) stops being a
    thing that can be committed, rather than a thing a test happens to notice.

    NO `default` is ever emitted. `_web_search.max_results` defaults to 0 as an
    UNSET sentinel while its own `bounds` are (1, MAX_SEARCH_RESULTS) —
    publishing that default would publish a value the same schema forbids.
    Numeric bounds likewise stay off the schema and on `Capability.bounds`:
    they are outside the cross-provider portable subset (see
    `_NON_PORTABLE_KEYS`) and are enforced in Python.
    """
    sig = inspect.signature(fn)
    hints = get_type_hints(fn)
    names = [p.name for p in sig.parameters.values()
             if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)]
    missing = sorted(set(names) - set(docs))
    extra_docs = sorted(set(docs) - set(names))
    if missing or extra_docs:
        raise ValueError(
            f"{getattr(fn, '__name__', fn)}: docs must name exactly the parameters "
            f"the function takes; undocumented={missing} not-a-parameter={extra_docs}"
        )
    props: dict[str, Any] = {}
    required: list[str] = []
    for name in names:
        if name not in hints:
            raise ValueError(f"{getattr(fn, '__name__', fn)}.{name} has no type annotation")
        doc = docs[name]
        description, extra = doc if isinstance(doc, tuple) else (doc, {})
        props[name] = {**_json_type(hints[name]), "description": description, **extra}
        if sig.parameters[name].default is inspect.Parameter.empty:
            required.append(name)
    return {"type": "object", "properties": props, "required": required}


@dataclass(frozen=True)
class Replay:
    """How a capability survives out of a live run and into a saved pipeline.

    THIS IS THE FIELD THE PROMOTION GAP LIVES IN, and it is declared beside the
    function rather than in `pipeline_engine` because the hand-kept version of
    it was two tables (`_TOOL_TO_CAPABILITY`, `REPLAYABLE`) that could disagree
    with each other and with the schema, and did: `knowledge_context` declares
    `project_id` REQUIRED, is mapped as a replayable tool, and was absent from
    the set that supplies `project_id` at replay time, so the step it promotes
    could only fail with a missing required argument.

    `replayable` DEFAULTS TO FALSE and that default is the allowlist. A
    capability registered tomorrow is not schedulable tomorrow: unattended
    repeat execution is a decision somebody makes, in writing, here.
    """

    #: Agent tool that promotes into this capability, "" when nothing does.
    #: A tool named here and nowhere in the action schema is a dangling
    #: promotion; the audit reports it.
    tool: str = ""
    #: agent argument name -> this capability's argument name. Empty is legal
    #: (a capability whose only arguments are runtime-owned).
    arg_map: dict[str, str] = field(default_factory=dict)
    #: Vetted for UNATTENDED repeat execution: writes nothing it should not,
    #: carries no credential it was not handed, and is bounded so next month's
    #: wider file cannot turn a scheduled run into an unbounded one.
    replayable: bool = False
    #: Why not, when not. Required by the audit whenever `replayable` is False
    #: and `tool` is set — "it is not replayable" is not a reason.
    reason: str = ""


#: THE REFUSALS, AS DATA, NEXT TO THE REGISTRY THEY ARE A REFUSAL ABOUT.
#:
#: Thirteen agent tools had no capability, which meant a pipeline could not
#: contain them. Four of those thirteen GROUNDED an answer and are now
#: registered above. These nine are the other half, and they are a decision
#: rather than a backlog: a tool is not promoted because it exists, and
#: unattended repeat execution is a thing somebody signs for.
#:
#: WHY A DICT AND NOT A COMMENT. `tests/test_engine_discovery.py` asserts the
#: promotion gap against THIS, so a refusal cannot be an omission and an
#: omission cannot be mistaken for a refusal. The same test fails when a name
#: here is no longer in the action schema, so an exemption cannot outlive the
#: tool it exempts and quietly become an excuse.
#:
#: `finish` and `summarise` are NOT here. They are loop control -- they end a
#: turn and do no work -- and the audit exempts them separately, as
#: `test_reachability` already did.
UNPROMOTABLE_TOOLS: dict[str, str] = {
    # -- content the MODEL wrote ---------------------------------------
    "write_file": (
        "MEASURED HIGHEST-COST REFUSAL, and still a refusal. `write_file` is what the "
        "agent reaches for when a user asks for something re-runnable, so it is the "
        "tool most often dropped from the pipeline a user asked for. It is refused on "
        "three counts, any one of which is enough. (1) It is in "
        "`agent_loop._MODEL_AUTHORING_TOOLS`: the live run marks what it writes "
        "`model_written` and `_authored_by_the_model` refuses that file as evidence. A "
        "pipeline carries no authorship set, so promoting it would launder, on a "
        "schedule, bytes the live run itself refuses. (2) Its `content` is a FROZEN "
        "LITERAL. A stored step binds only the dataset path, so the content cannot vary "
        "with next quarter's data: a scheduled run re-emits last quarter's figures under "
        "a fresh timestamp, and a later step that reads the file reads an invented "
        "number as if it were measured. That circularity is the whole objection. (3) It "
        "would not even work: `pipeline_engine._write_targets` reads `*output_path` "
        "arguments, so a promoted `write_file` would not register as a producer and "
        "every downstream reader would be dropped as stale. WHAT WOULD CHANGE THIS: not "
        "a capability. The field case was a user asking for re-runnability, and the "
        "pipeline IS that artifact -- what it lacked was the CONCLUSION, which is the "
        "`outputValue`/`config` gap, not this tool."
    ),
    "edit_file": (
        "Everything `write_file` is refused for, plus one it cannot argue its way out "
        "of: an edit is `old_string` -> `new_string` against a file's current contents. "
        "Replay it once and it applies; replay it twice and it either no-ops or fails, "
        "because the text it is looking for is the text it already wrote. A step whose "
        "outcome depends on how many times it has run before is not a pipeline step."
    ),
    # -- exploration: output for a reader who is not there --------------
    "read_file": (
        "Exploration. Its output is prose for the MODEL to read, and at replay there is "
        "no model reading anything. A pipeline holding it would spend time producing a "
        "page of text nobody consumes and report `complete` for having done so. What a "
        "replay needs from a file is a MEASUREMENT, and `dataset_profile`, "
        "`inspect_rows` and `data_transform` are the three that produce one."
    ),
    "list_files": (
        "Exploration, and worse than most: its answer is a property of the workspace at "
        "the moment it runs, so a scheduled listing is a different answer every time and "
        "nothing downstream is allowed to depend on it. A pipeline step that reads a "
        "file names that file; it does not go looking."
    ),
    "search_files": (
        "Exploration. A regex sweep over the workspace exists to tell the model where to "
        "look next, and at replay the decision it informs has already been made and "
        "stored as the step that follows it. Promoting it would freeze the SWEEP and not "
        "the finding, which is the wrong half."
    ),
    # -- state that does not survive the run ---------------------------
    "query_graph": (
        "There is nothing to promote. It reads the LIVE RUN's dependency and knowledge "
        "graphs, which are built in memory as the run proceeds and do not exist outside "
        "it. A replayed `query_graph` would interrogate an empty graph and report, "
        "truthfully and uselessly, that the investigation left nothing open. This is not "
        "a vetting decision; the state is per-run by construction."
    ),
    "record_hypothesis": (
        "IT BELONGS IN `provenance`, NOT IN A STEP, and this is the refusal that costs "
        "something. A pre-registration computes nothing, so as a capability it would be "
        "a step that measures nothing and reports success -- but re-running a test "
        "WITHOUT the hypothesis it was registered against turns a prediction into a "
        "story, and `hypothesis_test` is now promoted, so pipelines will run tests with "
        "no registration behind them. THE HOLE IS OPEN AND NAMED. The live loop holds a "
        "test to its registration (`_registered_test_mismatch`); a replay cannot, "
        "because the registration does not travel. The fix is to carry the registered "
        "claim, falsifier, direction and effect measure in the pipeline's `provenance` "
        "dict, where it is stored with the pipeline and read back beside the verdict -- "
        "and that is `from_agent_steps`' and `agent_loop`'s to write, not this module's."
    ),
    "artifact": (
        "DEFERRED WITH THE CONDITION NAMED, which is the honest word for it -- three of "
        "the four things it does would make sound pipeline steps and one would not. "
        "Listing a file's version history is exploration by the `read_file` argument: "
        "prose for a model to read, and at replay there is no model reading anything. "
        "RESTORING is the one worth arguing about, and the argument fails today for a "
        "reason outside this module: a restore writes bytes into the workspace and its "
        "whole value is that a later step may cite them, but `artifact` grounds nothing "
        "-- there is no `EvidenceKind` for a registry attestation, so a promoted restore "
        "would put a file into a scheduled pipeline that no verdict in that pipeline may "
        "rest on. WHAT WOULD CHANGE THIS: an evidence kind for content the registry "
        "attests, which lives in `antihallucination.py` and is not this round's to mint. "
        "Add it and the restore half should be promoted; the listing half should not."
    ),
    # -- tools that act on the machinery itself ------------------------
    "design_pipeline": (
        "A pipeline step that edits pipelines. A scheduled run would mutate the design it "
        "is running from, and the second run would not be the first one repeated. The "
        "circularity is structural, not a matter of vetting."
    ),
    "delegate": (
        "It runs subagents, which means it runs a MODEL -- and every registered "
        "capability declares `requires.llm = False`, which is not a coincidence but the "
        "moat this registry exists to state as data. A scheduled pipeline whose steps "
        "call an LLM has unbounded cost and non-deterministic output, which is the exact "
        "opposite of what `replayable` certifies. The work a delegation does is done by "
        "the tools the subagent calls; promote those."
    ),
}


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
    #: The `resources` KIND this capability LEAVES BEHIND, or "" for the ones
    #: that leave nothing. Declared here, next to the function that writes it,
    #: because the alternative is a hand-kept list in `consent.py` of "which
    #: capabilities persist" — and that list was already wrong on the day it was
    #: written (it named `model_train` and not `data_transform`, which writes a
    #: dataset `resources.py` indexes and shows on the user's resource list).
    #: `consent.creates()` derives its table from this; `tests/test_consent.py`
    #: fails if a capability the resource index counts as a dataset writer stops
    #: declaring it here.
    persists: str = ""

    # ------------------------------------------------------------------
    # REACHABILITY DECLARATIONS — the seven the audit needs, as data.
    #
    # Every one of these was, until now, either prose in a system prompt or a
    # hand-kept table in another module. Prose has lost six measured times in
    # this codebase (a correct `match_rules` absent from the list the model
    # reads; a `derive` schema that DENIED the date arithmetic it performs).
    # A table in another module has lost as often, because two tables about
    # one fact eventually disagree and nothing notices.
    #
    # These are declared here, next to the function, and
    # `tests/test_engine_discovery.py` fails when any of them stops agreeing
    # with the code, the schema, or the tables that still exist elsewhere.
    # ------------------------------------------------------------------

    #: (1) EVIDENCE PRODUCED — the `antihallucination.EvidenceKind` value this
    #: capability puts on the record, or "" for one that leaves none.
    #: "" is a real answer and the audit counts it: a capability that produces
    #: no evidence cannot support any sentence in a final answer, which is a
    #: fact about the product, not an oversight to be hidden by a default.
    evidence: str = ""
    #: (2) CLAIM TYPES IT CAN GROUND — `antihallucination.ClaimKind` values.
    #: NOT derivable from `evidence`: the evidence kind says what was measured,
    #: this says which sentences that measurement is allowed to support. The
    #: gap between them is where a correlation becomes "X drives Y", so the two
    #: are declared separately and the audit checks both against the live
    #: vocabularies rather than against each other.
    grounds: tuple[str, ...] = ()
    #: (3) FAILURE CLASSES — the `ErrorClass` values a caller must be ready to
    #: handle. Declared, then CHECKED against an AST scan of `fn`'s own source:
    #: a capability that raises a class it does not declare fails the audit.
    failures: tuple[ErrorClass, ...] = ()
    #: (4) REPLAY REQUIREMENTS — see `Replay`.
    replay: Replay = field(default_factory=Replay)
    #: (5) EXAMPLES — argument dicts, not prose. Each is validated against this
    #: capability's own `input_schema` by the audit, so an example cannot rot
    #: into a call that no longer type-checks. Paths are placeholders; the
    #: audit never executes them.
    examples: tuple[dict[str, Any], ...] = ()
    #: (6) WHEN TO USE — one sentence, the situation rather than the verb.
    use_when: str = ""
    #: (7) WHEN NOT TO USE — one sentence that NAMES THE ALTERNATIVE. The audit
    #: requires it to contain a registered capability id or the word "never",
    #: because "do not use this when it is inappropriate" reads like guidance
    #: and routes nobody.
    avoid_when: str = ""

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
            "persists": self.persists,
            "evidence": self.evidence,
            "grounds": list(self.grounds),
            "failures": [f.value for f in self.failures],
            "replay": {
                "tool": self.replay.tool,
                "argMap": dict(self.replay.arg_map),
                "replayable": self.replay.replayable,
                "reason": self.replay.reason,
            },
            "examples": [dict(e) for e in self.examples],
            "useWhen": self.use_when,
            "avoidWhen": self.avoid_when,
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

    # -- derived tables: the registry as SOURCE, not as a peer -----------
    #
    # Four tables that used to be hand-kept in `pipeline_engine` are computed
    # here from the declarations above. They are METHODS rather than module
    # constants because a constant is a snapshot and a method cannot go stale:
    # register a capability and every one of these answers moves with it.
    #
    # WHAT IS DELIBERATELY NOT DERIVED, and why, because a wrong derivation is
    # worse than an honest table: the action-schema tool enum, the dispatch
    # branches, `REQUIRED_ARGS`, the TOOLS prose block, `PROPERTY_OWNERS`,
    # `_GROUNDING_TOOLS` and `_DATASET_REACHABLE` all describe the fifteen
    # tools that have NO capability as well as the fifteen that do, so the
    # registry cannot be their source until those fifteen are promoted.
    # Deriving them now would silently drop half the tool surface. The audit
    # reports the disagreement instead.
    def tool_bindings(self) -> dict[str, tuple[str, dict[str, str]]]:
        """agent tool -> (capability id, agent-arg -> capability-arg).

        The promotion table. Replaces the hand-kept `_TOOL_TO_CAPABILITY`.
        """
        return {
            c.replay.tool: (c.id, dict(c.replay.arg_map))
            for c in self.list() if c.replay.tool
        }

    def replayable_ids(self) -> frozenset[str]:
        """Capabilities vetted for UNATTENDED repeat execution.

        Still an allowlist — `Replay.replayable` defaults to False, so a newly
        registered capability does not become schedulable by existing.
        """
        return frozenset(c.id for c in self.list() if c.replay.replayable)

    def needs_project(self) -> frozenset[str]:
        """Capabilities the runtime must hand a `project_id`.

        Derived from the schema that declares it, which is the only party that
        can be right about it: passing `project_id` to a capability that does
        not declare it is rejected by `invoke`, and withholding it from one
        that declares it REQUIRED fails the same call from the other side.
        """
        return frozenset(
            c.id for c in self.list()
            if "project_id" in c.input_schema.get("properties", {})
        )

    def needs_output_root(self) -> frozenset[str]:
        """Capabilities whose relative output path resolves against a root."""
        return frozenset(
            c.id for c in self.list()
            if "output_root" in c.input_schema.get("properties", {})
        )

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
            # THE MESSAGE NAMED WHAT IS ABSENT AND NEVER WHAT IS PRESENT.
            #
            # MEASURED, BUILD_EVAL Finding 4: the `recover` shape scored 0 of 18
            # across three models -- the only shape in that sweep with zero
            # spread between the strongest and the weakest, which is what makes
            # it the harness's problem rather than the model's. All ten
            # `capability_unavailable` failures in the corpus are one missing
            # dataset path sitting one token away from a file that IS there,
            # and this line is where the harness had the directory and said
            # nothing about it.
            #
            # Deferred import: `recovery` imports `ErrorClass` from this module.
            from app.engines import recovery as _recovery

            extra = _recovery.note(f"{ErrorClass.CAPABILITY_UNAVAILABLE.value}/{requirement}",
                                   path=_dataset_arg(kwargs))
            raise EnvironmentUnavailable(
                f"{cap.id} requires {requirement}, which is not available: {reason}",
                capability_id=cap.id,
                remediation=(_REMEDIATION.get(requirement, "Attach the missing resource.")
                             + (f"\n{extra}" if extra else "")),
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
    "network": "This capability reaches a host outside this machine and the environment "
               "has no usable http client. Install the backend's dependencies (httpx); "
               "nothing here can answer from memory instead.",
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
    """Measure a file, clearing a title banner first if that is what stopped it.

    `acquire._trim_preamble` exists for exactly one publisher behaviour — four
    lines of "Data Source","..." above the real header — and was reachable only
    from `acquire.verify`, on the `fetch_source` path. The path the model takes
    is `fetch_api` -> `profile_dataset`, which had neither this nor the archive
    reader, so a real bulk export arrived, unpacked, and died on `ParserError:
    Expected 3 fields in line 5, saw 72`.

    SECOND AND LAST ATTEMPT, and only for that one recoverable shape. The trim
    runs on evidence (the header is the first row whose field count matches most
    of the file) and returns [] for anything else, so an unreadable file stays a
    failure and its bytes are untouched — the same contract `verify` has.

    THREE STATES. `preambleDropped` is present with the lines when a banner was
    removed, absent when the first read worked, and an exception when the file
    is not a table at all. A key on every profile would say nothing.
    """
    from app.engines import acquire

    try:
        return DataEngine.profile_file(file_path).model_dump()
    except Exception:
        dropped = acquire._trim_preamble(str(file_path))
        if not dropped:
            raise
        out = DataEngine.profile_file(file_path).model_dump()
        # Said out loud: removing lines from a publisher's file is a fact about
        # our parsing, and a row count that quietly does not match the download
        # is the kind of silence this codebase keeps being bitten by.
        out["preambleDropped"] = dropped[:acquire.MAX_PREAMBLE_LINES]
        return out


#: Rows one `inspect_rows` call may return BY DEFAULT. A report names a league
#: table, not a dataset: 18 regions, 12 districts, 50 states. Past this the
#: answer is an aggregate, not a listing, and dumping the file into the context
#: window is how a grounded read becomes a token bill.
#:
#: THE QUESTION FAMILY THAT REASONING MISSED, and it is not a small one. "Which
#: records satisfy X" — which SKUs are below reorder point, which accounts are
#: in arrears, which rules govern this principal — has a LIST OF KEYS as its
#: answer, and no aggregate substitutes for it. There is no honest count that
#: answers "which ones".
#:
#: MEASURED on a 1,000-row constraint table with no payments vocabulary in it:
#: `match_rules` selected 356 rules correctly, `transform_data` reported "356
#: result rows — read them back with inspect_rows", and every `inspect_rows`
#: call returned 50 of them whatever `limit` asked for. The run had computed the
#: answer and the only grounded route back to the answer field could not carry
#: it. Same shape as DABstep 1464, where 416 correct ids sat on disk under an
#: answer of "Not Applicable".
MAX_INSPECT_ROWS = 50

#: So the ceiling on an EXPLICIT `limit` is the context those rows cost, not
#: their number — 356 one-column keys are 6.4 KB, while 50 twenty-column rows
#: are more. Measured in the wire form for the same reason
#: `data_engine.RESULT_PREVIEW_CHARS` is: pretty-printing costs per key, and a
#: budget enforced against the compact form has no idea what it is admitting.
#:
#: WHAT SET IT: what fits under the SMALLEST DELIVERED observation ceiling in
#: the product — a subagent's 4,000, below the agent loop's own 6,000 floor —
#: with room left for the rest of the record. A LARGER share of that ceiling
#: than `RESULT_PREVIEW_CHARS` takes, because this record is almost entirely
#: rows: a handful of short keys, where a transform record also carries a flow
#: report and an op log. Measured: at 3,000 the whole record lands on 3,988 of
#: 4,000, exactly on the line, so the budget is the ROWS and the remainder is
#: the head.
#:
#: NOT the live 28,600 cap, and the first version of this constant made that
#: mistake. `observation_cap()` DERIVES that number from the model's window; the
#: floor is 6,000 and a subagent gets 4,000. A record over the ceiling loses its
#: TAIL — and `truncated` and `detail`, the two keys that stop a partial listing
#: reading as a complete one, are at the END of this record. A budget set from
#: the live cap would have silently produced listings that no longer said they
#: were partial, which is the failure this whole change exists to close.
#:
#: Stated here rather than imported, for the reason `RESULT_PREVIEW_CHARS`
#: gives: a capability must not depend on its callers, and if a caller's
#: ceiling drops this is the constant that moves.
#:
#: It is a judgement, not a measurement, and it FAILS OPEN — over budget the
#: read is truncated and says `truncated: true` with the counts, exactly as it
#: does today. Nothing is ever refused by this number and no answer depends on
#: it being right; get it wrong and a listing is shorter or costlier than ideal.
#:
#: It applies ONLY when the caller asked for more than `MAX_INSPECT_ROWS`. The
#: default read is byte-identical to what it always was.
MAX_INSPECT_CHARS = 2500


def _inspect_rows(
    dataset_path: str,
    sort_by: Optional[str] = None,
    columns: Optional[list[str]] = None,
    descending: bool = True,
    limit: int = 20,
) -> dict[str, Any]:
    """READ THE ACTUAL ROWS, sorted, as a measurement. The missing third step.

    MEASURED, alpha task 05A across four separate runs. The agent could COMPUTE
    (`derive`) and could GROUP (`aggregate`) and then had no grounded way to
    REPORT — "which regions have the worst outbreak" needs the 18 regions and
    their rates, in order, and nothing returned rows.

    `profile_dataset` carries `previewRows`, but it is the first ten rows in
    file order: for eighteen regions ranked by a derived rate it is the wrong
    ten in the wrong order. So the agent fell to `run_python` — eight calls in
    one 18-step run — printing values that then could not be cited, because a
    figure a script prints is the model's word.

    This GROUNDS for the same reason `profile_dataset` does: the harness opened
    the user's file and read it. Nothing here is inferred.

    Deliberately not a query language. Sort, project, limit. `filter` and
    `aggregate` already exist in `transform_data`, and a second way to express
    them is a second thing that can disagree about the same file.
    """
    from pathlib import Path

    import pandas as pd

    out: dict[str, Any] = {"status": "ok", "path": dataset_path,
                           "sortedBy": sort_by, "descending": bool(descending)}
    path = Path(dataset_path)
    if not path.exists():
        return {**out, "status": "file_missing",
                "detail": f"no file at {dataset_path}", "rows": []}
    try:
        suffix = path.suffix.lower()
        if suffix == ".parquet":
            df = pd.read_parquet(path)
        elif suffix in (".json", ".jsonl"):
            df = pd.read_json(path, lines=(suffix == ".jsonl"))
        else:
            df = read_csv(path)
    except Exception as exc:
        # SAME SECOND ATTEMPT AS `profile_dataset`, and for the same measured
        # reason: this is the other tool the run reached for, and it returned
        # `file_unreadable` with pandas' ParserError on a file whose only
        # problem was a title banner above the header. The recovery lived in
        # `acquire.verify` and neither read tool called it.
        from app.engines import acquire

        dropped = acquire._trim_preamble(str(path))
        if not dropped:
            return {**out, "status": "file_unreadable",
                    "detail": f"{type(exc).__name__}: {exc}", "rows": []}
        try:
            df = read_csv(path)
        except Exception as again:
            return {**out, "status": "file_unreadable",
                    "detail": f"{type(again).__name__}: {again}", "rows": []}
        out["preambleDropped"] = dropped[:acquire.MAX_PREAMBLE_LINES]

    out["totalRows"] = int(len(df))
    # Reported BEFORE any narrowing by `columns`, so this is what the file
    # holds rather than what was asked for. The run records these as evidence
    # that the columns exist: reading a column back out of a real file is a
    # demonstration, and the gate used to refuse names this tool had just
    # printed.
    out["columns"] = [str(c) for c in df.columns]
    # AND UNDER A KEY THE NARROWING BELOW DOES NOT OVERWRITE. Both comments in
    # this function are right and they were fighting over one key: `columns`
    # must describe THIS RESULT (a caller referencing a column the rows do not
    # carry meets a KeyError), and the run needs the FILE's list as evidence
    # that a sibling column exists. The second assignment won, so a narrowed
    # read taught the entity universe only what it asked for -- and the gate
    # then refused a sentence naming a column of a file this run had just read,
    # which is the exact failure the first comment cites.
    out["fileColumns"] = list(out["columns"])
    if columns:
        missing = [c for c in columns if c not in df.columns]
        if missing:
            # A typo and "this column holds nothing" are different problems, and
            # returning [] for both is the defect `_rank_signals` documents.
            return {**out, "status": "column_missing", "rows": [],
                    "detail": f"no column(s) {missing}; the file has "
                              f"{list(map(str, df.columns))}"}
        df = df[list(columns)]
        # `columns` DESCRIBES THIS RESULT, not the file it came from.
        #
        # It was assigned before the selection above, so a call that asked for
        # two columns returned rows carrying two and a `columns` key naming all
        # of the file's — one key answering two different questions. A model
        # reading it back would reference a column its own rows do not have and
        # meet a KeyError a step later.
        #
        # The file's full list is not lost: `fileColumns` above holds it, which
        # is what the run registers as evidence.
        out["columns"] = [str(c) for c in df.columns]

    if sort_by:
        if sort_by not in df.columns:
            return {**out, "status": "column_missing", "rows": [],
                    "detail": f"cannot sort by {sort_by!r}; the file has "
                              f"{list(map(str, df.columns))}"}
        # `na_position="last"`: a null is not the largest value, and putting
        # nulls at the top of a "worst first" listing is a wrong answer that
        # reads as a right one.
        df = df.sort_values(sort_by, ascending=not descending, na_position="last")

    wanted = max(1, int(limit or 20))
    capped = min(wanted, MAX_INSPECT_ROWS)
    # A CALLER WHO ASKED FOR MORE GETS AS MANY AS FIT. See `MAX_INSPECT_CHARS`:
    # the row cap answers "how much context does this cost" with the wrong unit
    # for a narrow frame, and a list of keys is the one answer shape that cannot
    # be aggregated instead. Priced from the rows actually in hand rather than
    # guessed, and never fewer than the row cap already gave.
    if wanted > capped < len(df):
        per = len(json.dumps(df.head(capped).to_dict("records"), **_WIRE_FORM)) / capped
        capped = min(wanted, len(df), max(capped, int(MAX_INSPECT_CHARS / max(per, 1))))
    shown = df.head(capped)
    out["rows"] = shown.replace({float("nan"): None}).to_dict(orient="records")
    out["rowsReturned"] = int(len(shown))
    if len(df) > len(shown):
        # Never a silent truncation: a reader who thinks they have every row
        # will read a top-20 listing as the whole population.
        out["truncated"] = True
        out["detail"] = (f"showing {len(shown)} of {len(df)} row(s)"
                         + (f", highest {sort_by} first" if sort_by and descending else "")
                         + (f", lowest {sort_by} first" if sort_by and not descending else ""))
    return out


def _rank_signals(
    dataset_path: str, target: str, max_signals: int = 8
) -> dict[str, Any]:
    """Rank features by measured association, and SAY WHICH KIND of empty it is.

    The engine returns a bare list, and five different facts all arrive as `[]`:
    no target given, file missing, file unreadable, target column not present
    (a typo), and the one genuine answer — "we measured and there is nothing
    there". A user who mistypes a column name was told their data has no signal.

    So the caller gets a status, not a shape. `signals` is still the measured
    list and is still never padded; `status` is what distinguishes acting on the
    result from fixing the input.
    """
    def out(status: str, detail: str, signals: Optional[list] = None) -> dict[str, Any]:
        return {"status": status, "detail": detail, "signals": signals or [],
                "target": target, "datasetPath": dataset_path}

    if not target.strip():
        return out("no_target", "No target column was given, so there is nothing to rank against.")
    path = Path(dataset_path)
    if not path.exists():
        return out("file_missing", f"No file at {dataset_path}.")
    try:
        columns = _column_names(path)
    except Exception as e:
        return out("file_unreadable", f"{type(e).__name__}: {e}")
    if target not in columns:
        near = [c for c in columns if c.lower() == target.lower()] or [
            c for c in columns if target.lower() in c.lower() or c.lower() in target.lower()
        ]
        return out(
            "target_missing",
            f"'{target}' is not a column in this file. Columns: {columns}."
            + (f" Did you mean {near[0]!r}?" if near else ""),
        )

    signals = InvestigationEngine.rank_candidate_signals(dataset_path, target, max_signals)
    if not signals:
        # The genuine empty. Only reachable once the file read and the target
        # name have both been confirmed above.
        return out(
            "no_association",
            f"Measured every other column against '{target}' and none reached the "
            "reporting threshold. This is a real result, not a failure to look.",
        )
    return out("ok", f"{len(signals)} feature(s) ranked by measured association.", signals)


def _map_relationships(dataset_path: str) -> dict[str, Any]:
    """Every usable pair of columns, measured. A thin wrapper, on purpose.

    `relationships.map_relationships` already decides what is usable, what is
    underpowered, what survives conditioning and what the budget left out, and
    it reports each of those as its own field. Re-deciding any of it here would
    be a second opinion about one measurement.

    Imported inside the call because the module pulls in pandas and
    `pipeline_graph`; nothing else in this file pays that at import time.
    """
    from app.engines.relationships import map_relationships

    return map_relationships(dataset_path)


def _column_names(path: Path) -> list[str]:
    """Header only — enough to tell a typo from an unreadable file, cheaply."""
    import pandas as pd

    ext = path.suffix.lower()
    if ext == ".parquet":
        return [str(c) for c in pd.read_parquet(path).columns]
    if ext == ".jsonl":
        return [str(c) for c in pd.read_json(path, lines=True, nrows=1).columns]
    if ext == ".json":
        return [str(c) for c in pd.read_json(path).columns]
    return [str(c) for c in read_csv(path, nrows=0).columns]


def _parse_result_block(stdout: str) -> Optional[dict[str, Any]]:
    # None means "the run printed no result block" — a real, reportable outcome,
    # and the reason a finding can never be authored without executed evidence.
    return InvestigationEngine.parse_result_block(stdout)


def _execute_python(
    code: str,
    dataset_path: Optional[str] = None,
    max_time_sec: int = 30,
    max_ram_mb: int = 1024,
    project_id: Optional[str] = None,
) -> dict[str, Any]:
    # Constructed per call so a monkeypatched WORKSPACE_ROOT (tests, per-run
    # workspaces) is honoured instead of frozen at import time.
    #
    # project_id is what makes this the same workspace every other tool uses.
    # Without it the child ran with cwd = the SHARED workspace root, which was
    # both a containment hole (project B's script read and wrote project A's
    # files) and a functional break: a script written with write_file could not
    # be opened by run_python at a relative path, so the write-run-fix loop
    # never closed. One argument fixes both.
    workspace = None
    if project_id:
        from app.engines import workspace_tools as _wt

        try:
            workspace = _wt.project_root(project_id)
        except _wt.WorkspacePathError as e:
            raise InvalidArguments(
                str(e), capability_id="sandbox_execute_python",
                remediation="project_id must be a single alphanumeric path segment.",
            )
    result = ExecutionSandbox(workspace).execute_python(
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
    # The sandbox gained a disk-write and an open-handle ceiling, which emit
    # "Process terminated: Disk writes ..." and "... open handles exceeded ...".
    # Matching on two phrases meant those arrived as an ordinary success=False,
    # so a run that hit a resource ceiling was indistinguishable from a script
    # with a bug — and the caller retries one and not the other.
    if "Disk writes" in message or "open handles exceeded" in message:
        raise BudgetExceeded(
            message, capability_id="sandbox_execute_python",
            remediation=(
                "Write less to disk, or close files and sockets the script opened. "
                "These are harness ceilings, not a bug in the script."
            ),
            details=payload,
        )
    if "Peak RAM" in message:
        raise BudgetExceeded(message, capability_id="sandbox_execute_python",
                             remediation="Raise max_ram_mb or process the data in chunks.",
                             details=payload)
    return payload


def _data_transform(
    dataset_path: str,
    ops: list,
    output_path: Optional[str] = None,
    output_root: Optional[str] = None,
) -> dict[str, Any]:
    """Apply typed data operations and write the result.

    `output_root` is where a RELATIVE `output_path` lands. Passed by the agent
    loop, which resolved `dataset_path` against the workspace root and so is the
    only caller that knows it; without it the result lands beside the source,
    which is what every other caller means.
    """
    from app.engines.data_engine import TransformError, transform_dataset

    try:
        return transform_dataset(dataset_path, ops, output_path,
                                 output_root=output_root)
    except FileNotFoundError as e:
        raise EnvironmentUnavailable(
            str(e), capability_id="data_transform",
            remediation="Upload the dataset, or profile the workspace to find its real path.",
        )
    except TransformError as e:
        # The op list is wrong, not the environment: a corrected op list is
        # exactly the retry that succeeds.
        #
        # AND THE HARNESS CAN OFTEN WRITE THAT CORRECTED OP ITSELF. 13 of the
        # 20 `retryable_modified` failures in the run-graph corpus are a
        # `derive` expression spelling a duration with `.total_seconds()`,
        # `.astype('timedelta64[m]')` or `pd.to_datetime(...)`. The subtraction
        # in them is already right -- `_as_days` reads a date column as FLOAT
        # DAYS -- so only the unit is wrong, and the unit is a fact about this
        # harness that no model can infer from the schema. The rewrite is shown
        # and NOT run; see `recovery.rewrite_derive_expression`.
        from app.engines import recovery as _recovery

        extra = _recovery.note(f"{ErrorClass.RETRYABLE_MODIFIED.value}/data_transform",
                               ops=ops)
        raise InvalidArguments(
            str(e), capability_id="data_transform",
            remediation=("Fix the operation that failed and re-send the whole op list."
                         + (f"\n{extra}" if extra else "")),
        )
    except ImportError as e:
        # A `.parquet` output needs pyarrow, which this install does not have.
        # Untyped, that reached the caller through `invoke`'s catch-all as
        # "data_transform failed: ImportError: Unable to find a usable engine",
        # classified TERMINAL_PERMANENT -- replan -- when the work is done and
        # only the ENCODING is unavailable. It is exactly CAPABILITY_UNAVAILABLE,
        # and the remediation is one the caller can act on in its next call.
        raise EnvironmentUnavailable(
            f"this installation cannot write that format: {e}",
            capability_id="data_transform",
            remediation=(
                "Write the result as .csv instead (omit output_path to get the "
                "default), or install the parquet engine (pyarrow) on the server."
            ),
        )


# ======================================================================
# THE MODEL CATALOGUE -- which FAMILIES of model this file can carry
# ======================================================================
# ONE capability that dispatches, not six that are registered. The reason is
# arithmetic rather than taste: every capability id has to be added by hand to
# six other name sets -- `agent_loop.ACTION_SCHEMA`'s tool enum, its `_execute`
# branch, `_GROUNDING_TOOLS`, `planner.PLANNABLE`, `pipeline_engine.REPLAYABLE`
# + `_TOOL_TO_CAPABILITY`, and `pipeline_graph.KIND_CAPABILITIES` -- and
# `tests/test_tool_contract.py` records what missing one costs: `train_model`
# was plannable and was not a loop tool, so every plan that asked for a model
# had that step silently marked "skipped", with no error and no log line. Six
# new ids would be six more chances at that bug, bought for a distinction the
# CALLER cannot make anyway -- a user asking "build me a model" does not know
# whether their file wants a gradient booster, a clustering or an autoencoder.
# The DATA decides, so the choice belongs behind one door.
#
# The second reason is the consent gate. A trained model PERSISTS, so
# `agent_loop._execute` gates `train_model` on
# `consent.gate(consent.KIND_MODEL, ...)`, and deliberately does NOT gate a
# saved pipeline replaying the same capability because the user consented when
# they saved it. Every extra capability id is a second door, ungated until
# somebody remembers to gate it -- the exact shape of the defect the gate
# exists to stop. One id, one gate.
#
# `family` is therefore an ARGUMENT whose allowed values are read off
# `_CATALOGUE` below, so the registry enum and the dispatch table cannot drift.


#: Below this many rows a torch model is not offered AT ALL -- which is the rule
#: that stops "build me a model" putting a transformer on 200 rows of tabular
#: data. It is a threshold, not a law: a deep net has thousands of parameters
#: and there is no honest held-out split of a few hundred rows to show it did
#: not simply memorise them.
#: ponytail: one flat row floor, not a parameters-per-row rule; refine it when a
#: family actually reports its own parameter count.
_DEEP_MIN_ROWS = 5_000

#: The built-in tournament's family id. Named once: it is both a `_CATALOGUE`
#: entry and the one branch `_train_model` dispatches inline.
_SUPERVISED = "supervised_tabular"

#: What a family module is asked for. This is a CONTRACT BETWEEN FILES --
#: `unsupervised.py` and `deep.py` are owned elsewhere -- so it is written down
#: once here and quoted back verbatim by the refusals below when a module does
#: not match it. A wrong guess must present as "this module does not expose the
#: agreed entry point", never as a crash inside somebody else's file.
_FAMILY_ENTRY = "train"
_FAMILY_SIGNATURE = (
    "train(dataset_path, *, family, target, profile, nature, artifact_dir, "
    "run_id, max_ram_mb, max_time_min) -> "
    "{'error': str|None, 'models': [row, ...], 'report': {...}, 'artifact': {...}|None}"
)
#: ...and the mapping each family module publishes so this file never holds a
#: second list of architecture names beside the one that actually fits them:
#: `ARCHITECTURES: dict[family_id, tuple[str, ...]]`.
_FAMILY_ARCHITECTURES = "ARCHITECTURES"


@dataclass(frozen=True)
class _Family:
    """One family of model, beside the facts the DATA must show to earn it.

    The conditions are deliberately about the file: "has a target", "has a
    clock", "has enough rows". Whether torch is installed is an environment
    question, and it is still answered by the import failing and saying so --
    `_unavailable` asks `module`, never a second availability table here that
    can itself be wrong -- but it is asked BEFORE the family is offered rather
    than after it is chosen, because a family that cannot be fitted here must
    not present itself as available and then refuse.
    """

    id: str
    #: One line, carried into the capability's own schema so the model choosing
    #: a family reads what it would get instead of guessing from the id.
    produces: str
    #: The module that owns these fits. Read for its architecture list, and
    #: imported to run them.
    module: str
    needs_target: bool = False
    needs_clock: bool = False
    #: 0 means "this family states its own floor". `model_engine` already
    #: refuses a file with too few rows to cross-validate and says why; a
    #: second number here would be a second answer to that question.
    min_rows: int = 0


_CATALOGUE: tuple[_Family, ...] = (
    # ORDER IS THE DEFAULT. With no `family` argument the first family this
    # file qualifies for is the one trained, so the supervised tournament stays
    # what "train a model" means on a file with a target, and a torch net is
    # never reached by accident.
    _Family(
        _SUPERVISED,
        "a cross-validated champion that predicts the target column, measured against a baseline",
        module="app.engines.model_engine",
        needs_target=True,
    ),
    _Family(
        "anomaly",
        "a fitted outlier detector, the rows it flags and the contamination it assumed",
        module="app.engines.unsupervised",
    ),
    _Family(
        "clustering",
        "a fitted clustering, its cluster sizes, and its silhouette with the caveat that number carries",
        module="app.engines.unsupervised",
    ),
    _Family(
        "encoder",
        "a fitted dimensionality reduction and the share of variance it keeps",
        module="app.engines.unsupervised",
    ),
    _Family(
        "deep_tabular",
        "a torch MLP or autoencoder fitted on the rows as they stand",
        module="app.engines.deep",
        min_rows=_DEEP_MIN_ROWS,
    ),
    _Family(
        "deep_sequence",
        "a torch CNN, RNN/LSTM or transformer fitted along the time axis",
        module="app.engines.deep",
        needs_target=True,
        needs_clock=True,
        min_rows=_DEEP_MIN_ROWS,
    ),
)

#: Exactly the ids `_CATALOGUE` declares. The schema enum, the dispatch and
#: every message below read this; none of them keeps its own copy.
FAMILY_IDS: tuple[str, ...] = tuple(f.id for f in _CATALOGUE)


def _architectures(fam: _Family) -> Optional[list[str]]:
    """What this family can actually fit, ASKED OF THE MODULE THAT FITS IT.

    None means UNREAD -- the module is not importable here, or publishes no
    `ARCHITECTURES` mapping -- and that is not the same fact as an empty list,
    so it must never render as one. A hardcoded fallback list would be the
    duplicate-fact defect this codebase keeps paying for: the copy here would
    go on naming an architecture for weeks after it was deleted over there.
    """
    import importlib

    try:
        module = importlib.import_module(fam.module)
    except Exception:  # noqa: BLE001 -- torch, or the module itself, may be absent
        return None
    names = getattr(module, _FAMILY_ARCHITECTURES, None)
    if not isinstance(names, dict) or fam.id not in names:
        return None
    return [str(n) for n in names[fam.id]]


def _unavailable(fam: _Family) -> Optional[str]:
    """Why this family cannot be fitted HERE at all, in one sentence, or None.

    A CONTROL THAT WILL REFUSE MUST NOT OFFER ITSELF. `_train_in_family` has
    always asked this question, but it asks at call time, and by then the answer
    is an `EnvironmentUnavailable` whose remediation is addressed to whoever
    owns `fam.module` -- text that reaches the user verbatim through the loop's
    observation and through the graph API. `deep_tabular` was offered on any
    6,000-row file, accepted by `_choose_family`, and then failed with "must
    expose train(dataset_path, *, family, ...)". So the same question is asked
    where the catalogue is built, and an unreachable family is DECLINED beside
    the families that do work, with the ones that do work named in the refusal.

    Asked of the module that owns the fits, never of a second availability table
    here: the import failing IS the answer to "is torch installed", and a module
    that does not expose the agreed entry point cannot be dispatched however
    well the data suits it.
    """
    if fam.id == _SUPERVISED:
        # Dispatched inline by `_train_model` through `ModelEngine`, not through
        # `_FAMILY_ENTRY`, so the entry-point contract does not apply to it.
        return None
    import importlib

    try:
        module = importlib.import_module(fam.module)
    except Exception as e:  # noqa: BLE001 -- an absent module IS the answer here
        return (
            f"nothing in this installation can fit it: {fam.module} did not import "
            f"({type(e).__name__}: {e})"
        )
    if not callable(getattr(module, _FAMILY_ENTRY, None)):
        return (
            f"nothing in this installation can fit it: {fam.module} is present but "
            f"exposes no {_FAMILY_ENTRY}() to run"
        )
    return None


def _catalogue_for(nature: Any, rows: int, target: Optional[str]) -> dict[str, Any]:
    """Which families this file qualifies for, and WHY THE OTHERS DO NOT.

    Nothing here re-derives what the file is. `dataset_nature.describe` has
    already decided temporal-vs-cross-sectional, the target candidate, the
    protected attributes and the leakage suspects, cached on the file's sha256
    and carrying the sentence each verdict came from -- so the declines below
    quote its reason rather than running a second date detector that would
    eventually disagree with it.

    UNREAD IS NOT CROSS-SECTIONAL. A file nothing could open holds no verdict
    about a time axis, so a clock-needing family is declined for "unmeasured"
    and not for "no clock": the refusal a user can act on is the one that says
    which of the two happened.
    """
    offered: list[dict[str, Any]] = []
    declined: list[dict[str, Any]] = []
    for fam in _CATALOGUE:
        why: list[str] = []
        # The one condition here that is NOT about the file. A family whose
        # module cannot be dispatched would otherwise be offered on data that
        # suits it perfectly and fail afterwards, which is the shape this whole
        # function exists to prevent -- see `_unavailable`.
        cannot_fit = _unavailable(fam)
        if cannot_fit:
            why.append(cannot_fit)
        if fam.needs_target and not target:
            why.append(
                "no target column was identified in this file, and this family predicts one"
            )
        if fam.needs_clock:
            if not getattr(nature, "was_read", False):
                why.append(
                    "whether these rows carry a time axis is UNMEASURED: "
                    + str(getattr(nature, "order_reason", "the file could not be read"))
                )
            elif not nature.is_temporal:
                why.append(f"these rows carry no time axis ({nature.order_reason})")
        if rows < fam.min_rows:
            why.append(
                f"{rows:,} rows, and this family needs at least {fam.min_rows:,} before a "
                "held-out split can show it learned anything instead of memorising"
            )
        entry = {
            "family": fam.id,
            "produces": fam.produces,
            # Carried on a DECLINE too, so "a transformer was not considered"
            # is a sentence the user can read with the reason beside it, rather
            # than an absence they have to notice for themselves.
            "architectures": _architectures(fam),
        }
        if why:
            declined.append({**entry, "reason": "; ".join(why)})
        else:
            offered.append(entry)
    return {"offered": offered, "declined": declined}


def _choose_family(requested: Optional[str], catalogue: dict[str, Any]) -> str:
    """The family to train, or a refusal that says what to train instead.

    A control that will refuse must not offer itself, and a refusal must name
    the alternative: every branch below quotes the measured reason and lists
    the families this file does qualify for.
    """
    offered = [f["family"] for f in catalogue["offered"]]
    if requested:
        if requested in offered:
            return requested
        if requested not in FAMILY_IDS:
            raise InvalidArguments(
                f"no model family {requested!r}; the catalogue is {list(FAMILY_IDS)}",
                capability_id="model_train",
                remediation=f"Ask for one of {offered or list(FAMILY_IDS)}.",
            )
        why = next(d["reason"] for d in catalogue["declined"] if d["family"] == requested)
        raise InvalidArguments(
            f"{requested} does not suit this file: {why}",
            capability_id="model_train",
            remediation=(
                (f"Train one of {offered} on this file, "
                 if offered else "No family in this catalogue suits this file. ")
                + "or train on a file that carries what this family needs."
            ),
        )
    if not offered:
        raise EnvironmentUnavailable(
            "no model family suits this file: "
            + "; ".join(f"{d['family']} -- {d['reason']}" for d in catalogue["declined"]),
            capability_id="model_train",
            remediation=(
                "Name a target column, or train on a file with a time axis or more rows; "
                "profile the dataset to see what it actually carries."
            ),
        )
    return offered[0]


def _train_in_family(fam: _Family, **kwargs: Any) -> dict[str, Any]:
    """Run one non-supervised family through the module that owns it.

    The import is where "is torch installed" and "has that module been built
    yet" are answered together, in the module's own words. Both are
    EnvironmentUnavailable rather than a crash, because both are fixed by
    changing the environment and neither is fixed by repeating the call.
    """
    import importlib

    try:
        module = importlib.import_module(fam.module)
    except Exception as e:  # noqa: BLE001 -- an absent module IS the answer here
        raise EnvironmentUnavailable(
            f"the {fam.id} family lives in {fam.module}, which is not available here: "
            f"{type(e).__name__}: {e}",
            capability_id="model_train",
            remediation=(
                f"Install what {fam.module} needs, or train one of "
                f"{[f for f in FAMILY_IDS if f != fam.id]} instead."
            ),
        )
    fn = getattr(module, _FAMILY_ENTRY, None)
    if not callable(fn):
        raise EnvironmentUnavailable(
            f"{fam.module} does not expose {_FAMILY_ENTRY}(), so the {fam.id} family "
            "cannot be reached",
            capability_id="model_train",
            remediation=f"{fam.module} must expose {_FAMILY_SIGNATURE}",
        )
    try:
        return fn(family=fam.id, **kwargs)
    except TypeError as e:
        # A signature mismatch is a wiring fault BETWEEN TWO FILES, and saying
        # "the arguments were wrong" would send the caller off to fix their own
        # call. Name the contract that was broken instead.
        raise EnvironmentUnavailable(
            f"{fam.module}.{_FAMILY_ENTRY}() did not accept the agreed arguments: {e}",
            capability_id="model_train",
            remediation=f"{fam.module} must expose {_FAMILY_SIGNATURE}",
        )


def _train_model(
    dataset_path: str,
    target: Optional[str] = None,
    paper_method_path: Optional[str] = None,
    project_id: Optional[str] = None,
    run_id: Optional[str] = None,
    max_ram_mb: int = 1024,
    max_time_min: int = 5,
    family: Optional[str] = None,
    task: str = "auto",
    persist_model: bool = True,
    exclude_columns: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Fit a model from the catalogue; persist only when requested.

    ONE door for every family (see `_CATALOGUE` above for why it is one and not
    six), so the consent gate in `agent_loop._execute` covers a transformer
    exactly as it covers the supervised tournament, and a saved pipeline
    replaying this capability stays ungated exactly as it did before.

    Every call reports its `catalogue`: the families this file qualified for
    AND the families it did not, each with the measured reason. A user who
    asked for a model and got a gradient booster can see that the sequence
    models were not merely absent, they were declined, and why.
    """
    from app.engines import dataset_nature
    from app.engines import method_audit
    from app.engines.model_engine import ModelEngine, observed_method

    method_spec = None
    method_document = None
    method_constraints: dict[str, int] = {}
    if paper_method_path:
        from app.engines import workspace_tools as _wt

        try:
            spec_path = (
                _wt.resolve_in_project(project_id, paper_method_path)
                if project_id else Path(paper_method_path).resolve()
            )
            method_spec = method_audit.load_spec(spec_path)
            method_document = (
                _wt.resolve_in_project(project_id, method_spec["document"])
                if project_id else (spec_path.parent / method_spec["document"]).resolve()
            )
            if not method_document.is_file():
                raise ValueError(f"paper document does not exist: {method_spec['document']}")
            if not method_audit.source_matches(method_spec, method_document):
                raise ValueError("paper document bytes differ from documentSha256")
            method_constraints = method_audit.execution_constraints(method_spec, method_document)
        except (OSError, ValueError, json.JSONDecodeError, _wt.WorkspacePathError) as error:
            raise InvalidArguments(
                f"paper method could not be checked: {error}",
                capability_id="model_train",
                remediation="Provide a JSON method specification with workspace-relative document and quoted requirements.",
            ) from None

    path = Path(dataset_path)
    if not path.exists():
        raise EnvironmentUnavailable(
            f"no dataset at {dataset_path}", capability_id="model_train",
            remediation="Upload or build the dataset before training on it.",
        )
    profile = DataEngine.profile_file(path).model_dump()
    if exclude_columns is not None:
        if not isinstance(exclude_columns, list) or any(
            not isinstance(column, str) for column in exclude_columns
        ):
            raise InvalidArguments(
                "exclude_columns must be a list of column names",
                capability_id="model_train",
                remediation="Pass a list of exact column names from the dataset profile.",
            )
        columns = {column["name"] for column in profile.get("columns", [])}
        unknown = set(exclude_columns) - columns
        if unknown:
            raise InvalidArguments(
                f"excluded feature column(s) do not exist: {', '.join(sorted(unknown))}",
                capability_id="model_train",
                remediation="Use exact names from the dataset profile.",
            )
    if target:
        columns = [c["name"] for c in profile.get("columns", [])]
        if target not in columns:
            raise InvalidArguments(
                f"target {target!r} is not a column in {path.name}; have {columns}",
                capability_id="model_train",
                remediation="Name a column that exists, or omit target to use the detected one.",
            )
        profile["targetCandidate"] = target

    # WHAT KIND OF FILE IS THIS -- asked once, of the module that owns the
    # question. `dataset_nature` decides temporal-vs-cross-sectional, the target
    # candidate, the protected attributes and the leakage suspects, and caches
    # the lot on the file's sha256; re-deriving any of it here is how this
    # codebase ends up with two answers to "does this have a clock".
    nature = dataset_nature.describe(path)
    catalogue = _catalogue_for(
        nature,
        int(profile.get("rowCount") or 0),
        target or nature.target,
    )
    chosen = _choose_family(family, catalogue)

    if exclude_columns and chosen != _SUPERVISED:
        raise InvalidArguments(
            "exclude_columns is supported for supervised training only; this family "
            "cannot promise the declared columns will stay out of its fit.",
            capability_id="model_train",
            remediation="Choose the supervised family or prepare a dataset without those columns.",
        )

    if not persist_model and chosen != _SUPERVISED:
        raise InvalidArguments(
            "Evaluation without saving is available for supervised models only; "
            "this model family would leave a fitted artifact behind.",
            capability_id="model_train",
            remediation="Ask to keep the model, or evaluate a supervised target.",
        )

    artifact_dir = (
        (_project_models_dir(project_id) if project_id
         else settings.WORKSPACE_ROOT / "models")
        if persist_model else None
    )
    if chosen != _SUPERVISED:
        if method_spec is not None:
            raise InvalidArguments(
                "paper method audit currently compares supervised tabular fits only",
                capability_id="model_train",
                remediation="Choose supervised training, or report this paper method as unverified.",
            )
        fam = next(f for f in _CATALOGUE if f.id == chosen)
        result = _train_in_family(
            fam,
            dataset_path=str(path),
            target=target or nature.target,
            profile=profile,
            nature=nature,
            artifact_dir=artifact_dir,
            run_id=run_id,
            max_ram_mb=max_ram_mb,
            max_time_min=max_time_min,
        )
        if result.get("error"):
            raise EnvironmentUnavailable(
                result["error"], capability_id="model_train",
                remediation="Fix the data problem named above, then train again.",
            )
        return {
            "family": chosen,
            "catalogue": catalogue,
            "models": result.get("models") or [],
            # The family module's own report, VERBATIM. Nothing is reshaped into
            # the supervised tournament's keys: a clustering has no baseline and
            # no walk-forward verdict, and inventing null ones would make a row
            # that was never measured look like a row that measured nothing.
            "report": result.get("report"),
            "artifact": result.get("artifact"),
            "artifactNote": result.get("artifactNote"),
        }

    result = ModelEngine.train_and_persist(
        profile,
        {"maxRamMb": max_ram_mb, "maxTimeMin": max_time_min, "task": task,
         "excludeColumns": exclude_columns or [], **method_constraints},
        artifact_dir=artifact_dir,
        run_id=run_id,
    )
    if result.get("error"):
        # Training could not honestly be attempted. Not a crash and not a
        # result — the environment says why, in its own words.
        raise EnvironmentUnavailable(
            result["error"], capability_id="model_train",
            remediation="Fix the target/data problem named above, then train again.",
        )
    report = result["report"]
    paper_method_audit = (
        method_audit.audit(method_spec, method_document, observed_method(report))
        if method_spec is not None else None
    )
    # Record the champion against its baseline in the PROGRAM ledger. This is
    # the one place both the agent loop and the API reach training, so a
    # champion recorded here cannot be recorded twice or missed once.
    #
    # `differential` is the out-of-sample margin over the best honest baseline,
    # so its null is 0.0 and a champion that falls behind REVERSES SIGN — which
    # is what makes "v2 no longer beats v1" arrive through `stopped_working`
    # instead of needing a fourth list nobody reads.
    try:
        from app.engines import program

        wf = report.get("walk_forward") or {}
        if project_id and wf.get("ran"):
            program.record(project_id, {
                "kind": program.KIND_MODEL,
                "key": f"model:{report.get('target')}",
                "claim": f"{report.get('selected')} beats the best honest baseline "
                         f"for {report.get('target')}",
                "run_id": run_id or "",
                "verdict": ("supported" if wf.get("verdict") == "ROBUST"
                            else "supported_in_sample_only" if wf.get("verdict") == "NOT_ROBUST"
                            else "inconclusive"),
                "reason": wf.get("sentence") or wf.get("reason") or "",
                # `differential` is a DICT (baseline, mean, per_fold, dm,
                # sign_test) — storing it whole put `value: None` on every model
                # entry, so a champion falling behind its baseline could never
                # reverse sign and "v2 no longer beats v1" was undetectable.
                "value": (wf.get("differential") or {}).get("mean"),
                "effect_measure": "coefficient",
                "out_of_sample": wf,
            })
    except Exception:  # pragma: no cover - a ledger write must not fail a training run
        logger.warning("program ledger write failed for the champion", exc_info=True)
    return {
        "family": chosen,
        "selected": report.get("selected"),
        "paperMethodAudit": paper_method_audit,
        "observedMethod": observed_method(report),
        "catalogue": catalogue,
        "models": result["models"],
        "selectionReason": report.get("selection_reason"),
        "baseline": report.get("baseline"),
        # The out-of-sample verdict, not just its side effects. A cross-validated
        # score can look excellent on a target that a naive "same as last time"
        # baseline beats outright — a random-walk target scored CV R2 0.9953 and
        # was persisted. `walk_forward` is what catches that, and only its
        # caveats were reaching the agent; the verdict, the winning baseline, the
        # per-window differential and the computed sentence were dropped here.
        "walkForward": report.get("walk_forward"),
        "metricName": report.get("metric_name"),
        "task": report.get("task"),
        "target": report.get("target"),
        "nRows": report.get("n_rows"),
        "nFeatures": report.get("n_features"),
        "seed": report.get("seed"),
        "splitter": report.get("splitter"),
        "caveats": report.get("caveats"),
        "leakageFindings": report.get("leakage_findings"),
        "artifact": result.get("artifact"),
        "artifactNote": result.get("artifactNote"),
        "persisted": bool(persist_model and result.get("artifact")),
    }


def _score_model(artifact_path: str, dataset_path: str) -> dict[str, Any]:
    """Apply a saved model to a new file."""
    from app.engines.model_engine import ModelArtifactError, score_with_artifact

    try:
        return score_with_artifact(artifact_path, dataset_path)
    except ModelArtifactError as e:
        raise EnvironmentUnavailable(
            str(e), capability_id="model_score",
            remediation="Retrain the model, or score a file with the columns it was trained on.",
        )

# ======================================================================
# EXTERNAL PLATFORMS — a URL the user pasted, and nothing wider
# ======================================================================
# The standing permission this implements is worded, verbatim, on the
# workspace's own permissions card: "Reach the network only for a URL you
# paste, and it shows you what came back." So the argument surface is ONE url
# plus headers — no host list, no query builder, no path template, no method
# choice. A general HTTP client the model can aim anywhere is a different
# product with a different permission, and `boundaries.py`'s lesson is that a
# rule enforced only at the last mile is one the agent routes around.
#
# Every address decision is `acquire`'s, not a second copy: `_check_url` is the
# https-only, resolve-every-address predicate whose comment records why the
# hand-written private-range union leaked `100.64.0.0/10`, and `Provenance` /
# `record_provenance` are the citation record the download path already writes.
# A second SSRF predicate here would be the two-copies defect this codebase
# keeps paying for, and the outbound call is the one place it must not happen.
#: Query parameter names that ask an endpoint for a particular serialisation.
#: Not a whitelist of anything — it is read only to find out whether the caller
#: has ALREADY asked, so the refusal can stop telling them to.
_FORMAT_PARAMS = ("format", "f", "output", "outputformat", "downloadformat",
                  "accept", "type", "rformat", "resultformat")


def _format_advice(url: str) -> str:
    """What to say about serialisation, given what the URL already asks for.

    MEASURED, twice in one run: the refusal read "Ask the endpoint for JSON or
    CSV (most take a format= parameter)" against a URL that already carried
    `format=csv`, and the model complied with advice it had already followed.
    A refusal names the edit that would lift it, and an edit already in the
    address is not one — so the remediation reads the query string, which costs
    one parse and is the only measurement available here.

    Nothing is inferred about the platform: the sentence says what the request
    asked for and that the answer did not match it. That is a fact about the
    two strings in hand.
    """
    from urllib.parse import parse_qsl, urlsplit

    try:
        asked = [(k, v) for k, v in parse_qsl(urlsplit(url).query) if v]
    except Exception:  # pragma: no cover - defensive
        asked = []
    already = [f"{k}={v}" for k, v in asked if k.lower() in _FORMAT_PARAMS]
    if not already:
        return "Ask the endpoint for JSON or CSV (most take a format= parameter)."
    return (
        f"This URL already asks for a format ({', '.join(already)}) and the platform "
        "answered with something else, so repeating that parameter will not help. "
        "Either the path is a landing page rather than the export — look for the "
        "download URL the page links to — or this endpoint names the parameter "
        "differently. open_page(url) reports what a page actually links to."
    )


def _external_api_fetch(
    url: str,
    project_id: str,
    headers: Optional[dict] = None,
    params: Optional[dict] = None,
) -> dict[str, Any]:
    """Fetch ONE pasted URL into the project, with a citable provenance record.

    `headers` and `params` may hold `${NAME}` credential references in a STORED
    pipeline node; they are already values by the time they arrive here, because
    `PipelineEngine.run` resolves them immediately before the invoke and
    nowhere earlier. Those two arguments are the ONLY place a reference may sit
    — `PipelineStep.validate` refuses one anywhere else — and they are the two
    this function promises never to echo: not in the return value, not in the
    provenance record, not in any refusal sentence. A key that reaches a run
    record, an observation or a signal's evidence is a key in every download of
    that workspace.

    `params` exists because that promise has to be keepable. `resolve_references`
    walks a step's WHOLE args dict, so a `${NAME}` pasted into the `url` became
    the real key and was then written verbatim into the returned `url`, into
    `provenance.url` on disk and into the run summary that
    GET /api/pipelines/{id}/runs serves forever — and query-string auth is not
    an edge case, it is how FRED (the example this whole feature is built round)
    authenticates. So query-string credentials get an argument of their own, the
    request is built from it at the last moment, and `url` — the address the
    user actually pasted — is what gets recorded.

    Nothing is parsed: the bytes land in the workspace and `dataset_profile`
    measures them. That separation is deliberate — this capability must not be
    able to report a figure, only to record where one could be read from.
    """
    import datetime
    import hashlib
    import itertools as _itertools

    import httpx

    from app.engines import acquire
    from app.engines import workspace_tools as wt

    url = str(url or "").strip()
    try:
        acquire._check_url(url)
    except acquire.AcquisitionError as e:
        # The address was refused, and the sentence says which rule refused it.
        # RETRYABLE_MODIFIED: a corrected URL is exactly the retry that works.
        raise InvalidArguments(
            str(e), capability_id="external_api_fetch",
            remediation=(
                "Paste an https URL on a publicly routable host. localhost, a private or "
                "link-local address (169.254.169.254 included), and the file:// and http:// "
                "schemes are refused: a fetcher that reaches those is a way to read the "
                "machine Labrynn runs on."
            ),
        ) from None

    try:
        data_dir = wt.project_root(project_id) / "data"
    except wt.WorkspacePathError as e:
        raise InvalidArguments(
            str(e), capability_id="external_api_fetch",
            remediation="project_id must be a single alphanumeric path segment.",
        ) from None
    data_dir.mkdir(parents=True, exist_ok=True)

    sent = dict(acquire._HEADERS)
    for key, value in (headers or {}).items():
        sent[str(key)] = str(value)

    # The address that goes on the wire, and the ONLY variable holding a
    # query-string credential. `url` stays as the user pasted it and is what
    # every record and every refusal below quotes; this one is never stored,
    # never returned and never put in a message. `_check_url` already ran
    # against `url`, and appending a query string changes neither the scheme
    # nor the host it resolved, so the address decision is still `acquire`'s.
    request_url = url
    if params:
        from urllib.parse import urlencode, urlsplit

        request_url = url + ("&" if urlsplit(url).query else "?") + urlencode(
            {str(k): str(v) for k, v in params.items()}
        )

    # The caller's OWN header keys -- the ones that may hold a credential.
    # `acquire.redirect_guard` sends them to the host in `url` and deletes them
    # on any hop that leaves it, so a redirect can be FOLLOWED without the key
    # following it. The branch this replaces refused the fetch instead, and its
    # comment asserted "this request carries the user's key" while the code
    # never checked -- measured firing on anonymous requests.
    credential_keys = tuple(str(k) for k in (headers or {}))
    dropped: list[str] = []

    try:
        client_cm = (
            httpx.Client(follow_redirects=False, timeout=acquire.TIMEOUT_SEC)
            if credential_keys
            else acquire.http_client(url, credentials=credential_keys, dropped=dropped)
        )
        with client_cm as client:
            with client.stream("GET", request_url, headers=sent) as response:
                if credential_keys and 300 <= response.status_code < 400:
                    location = (response.headers.get("location") or "").strip()
                    raise ExecutionFailed(
                        "that URL redirected"
                        + (f" to {location}" if location else "")
                        + " while the request carried credentials.",
                        capability_id="external_api_fetch",
                        remediation=(
                            "Paste the final API URL directly, or store credentials for the "
                            "host that actually serves the data. Labrynn will not forward a "
                            "credentialed request through a redirect."
                        ),
                    )
                if response.status_code >= 400:
                    # The body is NOT quoted back: an auth error page is the one
                    # response most likely to echo the credential it rejected.
                    raise ExecutionFailed(
                        f"the platform returned {response.status_code} for that URL.",
                        capability_id="external_api_fetch",
                        remediation=(
                            ((acquire.dropped_note(dropped) + " ") if dropped else "")
                            + "401/403: the credential this node references is missing, wrong or "
                            "out of scope — check it in the workspace's credentials panel. "
                            "404: the path is wrong. 429: you are over the platform's rate limit."
                        ),
                    )
                ctype = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
                # Same reason as the acquisition path: a platform that serves
                # no content type is common, and this capability's whole job is
                # to keep the bytes. Pulled one chunk early and chained back
                # below, not read twice.
                _stream = response.iter_bytes(1 << 16)
                _first = next(_stream, b"")
                try:
                    name = acquire._safe_name(url, ctype, sample=_first)
                except acquire.AcquisitionError as e:
                    raise ExecutionFailed(
                        str(e), capability_id="external_api_fetch",
                        remediation=(
                            "This stores a data response, not a web page: the platform served "
                            f"{ctype or 'no content type'}. " + _format_advice(url)
                        ),
                    ) from None
                ceiling = acquire._ceiling_for(name)
                target_path = Path(acquire._claim_path(data_dir, name, url))
                digest = hashlib.sha256()
                written = 0
                try:
                    with open(target_path, "wb") as handle:
                        for chunk in _itertools.chain([_first], _stream):
                            written += len(chunk)
                            # Enforced WHILE streaming: a platform that lies in
                            # content-length still cannot fill the disk.
                            if written > ceiling:
                                raise ExecutionFailed(
                                    f"that response passed the {ceiling // (1024 * 1024)} MB "
                                    f"ceiling for {name.rsplit('.', 1)[-1]} files and was "
                                    "abandoned.",
                                    capability_id="external_api_fetch",
                                    remediation=(
                                        "Ask the endpoint for a narrower window — most APIs "
                                        "take a date range or a page size."
                                    ),
                                )
                            digest.update(chunk)
                            handle.write(chunk)
                except BaseException:
                    # A partial file left in `data/` is a file the user never
                    # chose, and the profiler would read it as a dataset.
                    target_path.unlink(missing_ok=True)
                    raise
                if written == 0:
                    target_path.unlink(missing_ok=True)
                    raise ExecutionFailed(
                        "that URL returned an empty response, so there is nothing to store.",
                        capability_id="external_api_fetch",
                        remediation=(
                            "An empty body under a 200 usually means the query matched nothing. "
                            "Check the parameters, then fetch again."
                        ),
                    )
                prov = acquire.Provenance(
                    url=url,
                    fetchedAt=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    sizeBytes=written,
                    sha256=digest.hexdigest(),
                    contentType=ctype,
                    # Verbatim or empty, and empty means UNKNOWN — never
                    # inferred from the host. A licence is a legal measurement.
                    licence=acquire._licence_of(response.headers),
                    lastModified=(response.headers.get("last-modified") or "").strip(),
                    etag=(response.headers.get("etag") or "").strip(),
                )
    except httpx.TimeoutException as e:
        raise Timeout(
            f"the platform did not respond within {acquire.TIMEOUT_SEC:.0f}s.",
            capability_id="external_api_fetch",
            remediation="Try again; if it keeps timing out, ask for a smaller window.",
        ) from e
    except httpx.HTTPError as e:
        raise ExecutionFailed(
            f"could not reach that URL: {type(e).__name__}.",
            capability_id="external_api_fetch",
            remediation="Check the host is reachable and the URL is exactly as published.",
        ) from e

    # THE ARCHIVE IS OPENED, exactly as `acquire.download` opens one.
    #
    # MEASURED: `fetch_api` stored `en.atm.co2e.zip` with full provenance and
    # stopped there, so the next tool met pandas' "Multiple files found in ZIP
    # file. Only one file per ZIP" — a refusal for a condition `_unpack` and
    # `_pick_member` have had a deterministic answer to all along, reachable
    # only from `download()`. The path the model actually takes had neither.
    #
    # HERE rather than in the profiler, for one reason: the provenance sidecar
    # is keyed by FILE NAME. Unpacking at read time would leave the record
    # pointing at an archive that is no longer on disk, and the source would
    # lose its citation — so the unpack belongs where the record is written.
    # `sizeBytes` and `sha256` still describe the ARCHIVE, which is what was
    # actually fetched; `download` makes the same choice for the same reason.
    try:
        final_path = Path(acquire._unpack(str(target_path), url))
    except acquire.AcquisitionError as e:
        raise ExecutionFailed(
            str(e), capability_id="external_api_fetch",
            remediation=(
                "The archive arrived and could not be opened. Look for the publisher's "
                "single-file export, or fetch the member URL directly if the catalog "
                "names one."
            ),
        ) from None
    unpacked = final_path != target_path
    target_path = final_path

    acquire.record_provenance(project_id, str(target_path), prov)
    return {
        "ok": True,
        "url": url,
        # Workspace-relative. The absolute form is this host's directory layout,
        # and a step's output is stored in the run record and served to a client.
        "path": _in_workspace(project_id, target_path),
        "name": target_path.name,
        "sizeBytes": prov.sizeBytes,
        "contentType": prov.contentType,
        "provenance": prov.to_dict(),
        "citation": prov.cite(),
        # Fetched is not verified. `acquire.fetch_source` calls something a
        # source only once it has parsed into rows; this stores a response, so
        # the distinction has to be said rather than implied by a success.
        "verified": False,
        "note": (
            (f"The response was an archive; {target_path.name} is the data member taken out "
             "of it, and the provenance below describes the archive that was fetched. "
             if unpacked else "")
            + "Stored, not parsed: read a document with read_document(path), or profile a "
            "dataset with profile_dataset(path), before citing anything from it. "
            "The licence is whatever the platform declared "
            "— empty means the publisher stated none, which is UNKNOWN, not permissive."
        ),
    }


def _in_workspace(project_id: str, path: Path) -> str:
    from app.engines import workspace_tools as wt

    # BOTH sides resolved. On Windows the workspace root arrives through a
    # symlinked temp directory in tests and through `%LOCALAPPDATA%` in
    # deployment, so comparing a resolved path against an unresolved root
    # raises and the caller falls back to a bare file name — which
    # `resolve_in_project` then reads as `<project>/series.json`, a file that
    # is not there.
    try:
        return str(
            path.resolve().relative_to(Path(wt.project_root(project_id)).resolve())
        ).replace("\\", "/")
    except (ValueError, OSError):  # pragma: no cover - defensive
        return f"data/{path.name}"



# ======================================================================
# THE OPEN WEB — search for an answer, read what you find
# ======================================================================
# `external_api_fetch` above fetches ONE pasted URL and stores the bytes
# unparsed. These two are the other half of the same machinery and share all of
# it: `acquire._check_url` decides every address, `acquire.Provenance` records
# every origin, `extract.py` reads every PDF. The single difference is that
# these RETURN TEXT instead of writing a file — which is why they exist at all,
# because a regulator's methodology note, a vendor's changelog and a paper
# describing an estimator are none of them datasets and all of them decide
# whether an analysis is right.
#
# Neither produces a verdict. A snippet is what a search engine's ranker chose
# to show; a page's text is what a stranger wrote. Whether either is TRUE is
# not answered here and must not be answered by a fetcher.
def _web_search(query: str, max_results: int = 0) -> dict[str, Any]:
    """Search for an answer to a question. Results are leads, never findings.

    `max_results` defaults to 0 meaning UNSET, not to a number: the cap lives in
    `acquire.MAX_SEARCH_RESULTS` and a second literal here is a second copy that
    drifts — the registered bounds, the schema description and this default were
    four copies of the figure 8 with nothing to fail when they disagreed.
    """
    from app.engines import acquire

    out = acquire.web_search(query, max_results=max_results or acquire.MAX_SEARCH_RESULTS)
    if not out.get("ok"):
        problem = str(out.get("problem") or "the search did not run")
        remediation = str(out.get("remediation") or "")
        if not str(query or "").strip():
            raise InvalidArguments(problem, capability_id="web_search",
                                   remediation=remediation)
        # Terminal rather than transient: the index answered and said no, or the
        # endpoint is misconfigured. Repeating the identical query fixes neither.
        raise ExecutionFailed(problem, capability_id="web_search",
                              remediation=remediation, details={"engine": out.get("engine")})
    return out


def _web_read_page(url: str) -> dict[str, Any]:
    """Read one https page or PDF and return its text, with its provenance."""
    from app.engines import acquire

    out = acquire.read_page(url)
    if out.get("ok"):
        return out
    problem = str(out.get("problem") or "that page could not be read")
    remediation = str(out.get("remediation") or "")
    if not out.get("statusCode"):
        # Nothing was ever fetched: a refused scheme, a private address, a
        # robots disallow, an unreachable host. A CORRECTED url is the retry
        # that works, which is exactly what RETRYABLE_MODIFIED means.
        raise InvalidArguments(problem, capability_id="web_read_page",
                               remediation=remediation)
    # It answered and there is no text. NOT an empty result object: a step that
    # "succeeded" with `text: ""` is a page that says nothing, and this whole
    # capability exists to keep those two apart.
    raise ExecutionFailed(
        problem, capability_id="web_read_page", remediation=remediation,
        details={k: out.get(k) for k in
                 ("finalUrl", "statusCode", "contentType", "how", "provenance")},
    )


# ======================================================================
# PUBLISHING A SIGNAL FROM A PIPELINE STEP
# ======================================================================
# `signals.py` owns slugs, versions, retraction, confidence and the due clock.
# This wrapper adds none of it: it reads the figure out of the file the upstream
# node produced and hands it to the same writer `refresh()` uses, so a value
# published by a step and one published by the clock are the same row written by
# the same code.
#
# ponytail: reaches `signals._insert_value` / `_signal_row`, which are private,
# because that module has no public single-value publish — every value today
# arrives through `refresh()`, which RUNS a pipeline and therefore cannot be the
# path a pipeline STEP takes. The upgrade is a public `signals.publish_value()`
# wrapping the same body (see sharedEdits). Re-deriving the versioning, the NaN
# refusal and the consumed-input lineage here instead would be the two-copies
# defect this codebase is organised against.
def _signal_publish(
    slug: str,
    value_key: str,
    dataset_path: str,
    project_id: str,
    kind: str = "number",
    run_id: Optional[str] = None,
) -> dict[str, Any]:
    """Publish the figure at `value_key` in `dataset_path` as the next version of `slug`.

    The FILE is the dataflow: a pipeline's nodes hand work to each other as
    files, so the value published here is the one an upstream node WROTE —
    either a JSON object holding the key, or captured output containing the
    `<<<LABRYNN_RESULT>>>` block that is already this codebase's named-output
    convention. Extraction is `pipeline_engine._extract_output`, the same
    function a standing signal's `output_spec` goes through, so the numeric
    check, the NaN refusal and the "absent is not weak" rule have exactly one
    implementation.
    """
    from app import store
    from app.engines import acquire, signals
    from app.engines import workspace_tools as wt
    from app.engines.pipeline_engine import _extract_output

    slug = str(slug or "").strip().lower()
    # Scoped to the project, and read through the public listing, so a step can
    # only publish to a signal its OWN workspace declared. A pipeline that could
    # name any slug on the machine would be a cross-workspace write.
    mine = {row["slug"]: row for row in signals.list_signals(project_id)}
    envelope = mine.get(slug)
    if envelope is None:
        raise InvalidArguments(
            f"this workspace has no signal {slug!r}.",
            capability_id="signal_publish",
            remediation=(
                "Declare the signal first (POST /api/signals with its slug, this pipeline's id "
                "and the output spec), then point this node at it. Declared here: "
                + (", ".join(sorted(mine)) or "(none)") + "."
            ),
        )
    if envelope["state"] == "retracted" and not envelope["refresh"]["enabled"]:
        # The rule `signals.refresh` enforces, for the reason `signals.retract`
        # records: a withdrawal the next run silently undoes is not a
        # withdrawal, which is why retracting stops the schedule. A pipeline
        # step is exactly the unattended republish that defeated it on stage.
        retraction = envelope.get("retraction") or {}
        raise ExecutionFailed(
            f"{slug!r} v{retraction.get('version')} was retracted"
            + (f" on {retraction['retractedAt']}" if retraction.get("retractedAt") else "")
            + f": {retraction.get('reason') or 'no reason recorded'}. Nothing was published.",
            capability_id="signal_publish",
            remediation=(
                f"Re-enable it deliberately (PATCH /api/signals/{slug} with enabled=true) if "
                "the withdrawal no longer stands, or publish the new definition under a new "
                "slug. The retraction record survives either way."
            ),
        )

    # RESOLVED IN THE PROJECT, not against the process's cwd. `Path(dataset_path)`
    # was a bare relative path away from reading a file outside the workspace:
    # a promoted investigation stores `data/result.json` with no binding, so
    # `resolved_args` leaves the literal, and the engine process's working
    # directory decided which `data/result.json` got published. Measured: a
    # decoy in the cwd published 999.0 as `complete` while the run's own file
    # held 0.7 — and with no decoy the run died with "no file at
    # data/result.json" naming a file that IS in the workspace. The agent-loop
    # branch already resolved it this way; this was the missing half of one fact.
    try:
        path = wt.resolve_in_project(project_id, dataset_path)
    except wt.WorkspacePathError as e:
        raise InvalidArguments(
            str(e), capability_id="signal_publish",
            remediation=(
                "Point this node at a file inside the workspace — the file the step "
                "before it writes, named relative to the workspace root."
            ),
        ) from None
    if not path.exists():
        raise EnvironmentUnavailable(
            f"no file at {dataset_path}", capability_id="signal_publish",
            remediation="Point this node at the file the step before it writes.",
        )
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        block: Any = json.loads(text)
    except ValueError:
        # Not JSON: treat the file as captured output and let the extractor look
        # for the result block, which is the other shape this codebase produces.
        block = {"stdout": text}
    if not isinstance(block, dict):
        block = {"stdout": text}

    spec = signals.validate_output_spec({"step": 0, "key": value_key, "kind": kind})
    extracted = _extract_output(block, spec)
    if not extracted.get("ok"):
        raise ExecutionFailed(
            f"{path.name} carries no publishable value at {value_key!r}: "
            + str(extracted.get("reason") or "the key is not there"),
            capability_id="signal_publish",
            remediation=(
                "Have the step before this one write a JSON object with that key, or print a "
                "<<<LABRYNN_RESULT>>> block containing it. Nothing is guessed and no "
                "placeholder is published."
            ),
            details={k: v for k, v in extracted.items() if k != "ok"},
        )

    summary = {
        "outputValue": extracted,
        # None, never "". `signals._insert_value` writes this straight into
        # `signal_values.pipeline_run_id`, and the agent-loop branch passes no
        # run id at all — so `or ""` made `producedByRun` an empty STRING: a
        # third state that reads to a consumer as "a run was recorded". An
        # unrecorded run and a recorded one must not look the same.
        "runId": run_id or None,
        # WHICH bytes the figure was read from, so a published value ties back
        # to the content that produced it rather than to a filename.
        "datasetSha256": acquire._sha256_file(str(path)),
    }
    with store.connect() as conn:
        row = signals._signal_row(conn, slug)
        if row is None:  # deleted between the listing and this write
            raise ExecutionFailed(
                f"signal {slug!r} was deleted while this step ran; nothing was published.",
                capability_id="signal_publish",
                remediation="Declare it again, or remove this node from the pipeline.",
            )
        signals._insert_value(conn, row["id"], summary, spec)

    published = signals.get_signal(slug) or {}
    return {
        "ok": True,
        "slug": slug,
        "version": published.get("version"),
        "value": published.get("value"),
        # The signal's own envelope, unedited: there is no read in which a value
        # arrives without its state, and re-describing it here would be a second
        # vocabulary for the same facts.
        "signal": published,
    }

def _project_models_dir(project_id: str) -> Path:
    from app.engines import workspace_tools as _wt

    directory = _wt.project_root(project_id) / "models"
    directory.mkdir(parents=True, exist_ok=True)
    return directory



def _knowledge_context(project_id: str) -> dict[str, Any]:
    """External claims fit to use as context, and the ones being withheld.

    BOTH halves, always. Returning only the usable claims would be the silent
    drop `knowledge.py` exists to prevent: a caller that cannot see what was
    withheld cannot tell "nothing was found" from "everything found is
    unchecked or contradicted", and those send a researcher somewhere
    completely different.

    `for_context` is the only admissible entry point. `list_claims` returns the
    unchecked and the contradicted too and must never be what feeds a prompt.
    """
    from app.engines import knowledge as kb

    return {
        "claims": kb.for_context(project_id),
        "withheld": kb.withheld(project_id),
    }


def _source_fetch(url: str, project_id: str) -> dict[str, Any]:
    """Fetch one URL as a DATASET: verified to parse into rows, with provenance.

    WHY THIS IS A CAPABILITY AND NOT JUST A TOOL. Only tools in
    `pipeline_engine._TOOL_TO_CAPABILITY` can become steps of a saved pipeline,
    and `fetch_source` was not in it -- it called `acquire.fetch_source`
    directly and so had no capability to map to. The consequence is the whole
    product promise: a run that reads a paper, works out which dataset the
    authors used, fetches it and reproduces their figures promoted to a
    pipeline containing the ANALYSIS and not the ACQUISITION. Handed to anyone
    else, that pipeline reads a file that is not on their machine. "One click
    to reproduce" cannot skip the step that brings the data in.

    RAISES rather than returning ok=False. `acquire.fetch_source` reports
    failure in its return value, which is right for the agent loop -- the model
    reads the reason and picks another URL. It is wrong inside a pipeline: a
    replay whose source step returned ok=False and did not raise would run
    every downstream step against whatever file happened to be on disk from the
    last run, and report success on stale data. That is the exact failure
    `_stale_data_paths` exists to refuse at design time, arriving at run time
    instead.
    """
    from app.engines import acquire

    out = acquire.fetch_source(url, project_id)
    if not out.get("ok"):
        raise ExecutionFailed(
            f"nothing was attached from {url}: "
            f"{out.get('error') or 'no reason reported'}",
            capability_id="source_fetch",
            remediation=(
                "Check the URL serves a file that parses into rows -- a landing page "
                "or a login wall does not. A publisher that has moved the file needs "
                "the new URL, not a retry."
            ),
        )
    return out


def _document_read(path: str, project_id: str) -> dict[str, Any]:
    """Read a PDF/DOCX/XLSX/scan and write its full text and tables out.

    In the pipeline table for the same reason as `source_fetch`: a paper
    reproduction BEGINS by reading the paper, and a pipeline that omits that
    step starts from an extracted text file the recipient does not have.

    Raises on failure, and for the same reason: downstream steps read the text
    file this writes, and a silent failure leaves them reading the previous
    run's copy of it.
    """
    from app.engines import extract as _extract
    from app.engines import workspace_tools as _wt

    try:
        resolved = str(_wt.resolve_in_project(project_id, path))
    except _wt.WorkspacePathError as e:
        raise InvalidArguments(
            str(e), capability_id="document_read",
            remediation="Name the document by a path relative to the workspace root.",
        ) from None
    out = _extract.read_document(resolved, project_id=project_id)
    if not out.get("ok"):
        raise ExecutionFailed(
            f"could not read {path}: {out.get('error') or 'no reason reported'}",
            capability_id="document_read",
            remediation=(
                "Confirm the file is at that path in this workspace and is one of the "
                "document kinds this reads. An encrypted PDF cannot be opened."
            ),
        )
    return out


def _reproduction_check(
    claims: list, values_path: str, project_id: str,
) -> dict[str, Any]:
    """Re-adjudicate a paper's claims against FRESHLY measured values.

    THE STEP THAT MAKES ONE CLICK MEAN ANYTHING. A promoted reproduction
    pipeline re-fetches the paper, re-fetches the dataset and recomputes -- and
    before this existed it could not re-decide whether the numbers matched,
    because `reproduce` was in no capability table and every reproduction step
    was dropped from the saved pipeline. The replay confirmed nothing; it just
    ran.

    THE CLAIMS ARE STORED AND THE VALUES ARE READ. That split is the whole
    design. A paper's claimed figure and the tolerance its precision allows are
    properties of the PAPER and do not change between runs, so they travel in
    the step. The recomputed values are properties of THIS replay, so storing
    them would mean adjudicating last month's numbers and reporting
    "reproduced" without having measured anything -- the stale-data failure
    `_stale_data_paths` refuses elsewhere, arriving through a door it does not
    watch.

    Raises when the values file is missing or names none of the claims, because
    a reproduction that silently adjudicates nothing and reports `complete` is
    the worst of the available outcomes.
    """
    from app.engines import reproduce as _reproduce
    from app.engines import workspace_tools as _wt

    parsed = [
        _reproduce.Claim.from_dict(x) for x in (claims or []) if isinstance(x, dict)
    ]
    if not parsed:
        raise InvalidArguments(
            "reproduction_check needs the paper's claims — each with the figure it "
            "states, the paper's method for it, and the tolerance registered for it.",
            capability_id="reproduction_check",
            remediation="Store the claims on the step; they do not change between runs.",
        )
    source_statuses = _reproduce.attest_claim_sources(project_id, parsed)
    invalid_sources = {
        claim_id: status for claim_id, status in source_statuses.items()
        if status.startswith("invalid:")
    }
    if invalid_sources:
        raise ExecutionFailed(
            f"paper source cannot support these registered claims: {invalid_sources}",
            capability_id="reproduction_check",
            remediation="Restore the original paper or register claims against the new source before replay.",
        )
    try:
        resolved = str(_wt.resolve_in_project(project_id, values_path))
    except _wt.WorkspacePathError as e:
        raise InvalidArguments(
            str(e), capability_id="reproduction_check",
            remediation="Name the values file by a path relative to the workspace.",
        ) from None

    values = _reproduce.values_from(resolved)
    if not values:
        raise ExecutionFailed(
            f"no recomputed values were readable from {values_path!r}, so nothing "
            "could be adjudicated. The earlier step that was supposed to write it "
            "either did not run or wrote a different shape.",
            capability_id="reproduction_check",
            remediation=(
                "The file needs an id column and a value column (or a JSON object of "
                "{claim_id: value}). Every id must match a registered claim."
            ),
        )
    matched = {c.id for c in parsed} & set(values)
    if not matched:
        raise ExecutionFailed(
            f"{values_path!r} named none of this pipeline's claims "
            f"({sorted(values)[:5]} against {[c.id for c in parsed][:5]}), so every "
            "verdict would be not_attempted while the run reported success.",
            capability_id="reproduction_check",
            remediation="Write the claim ids the pipeline registered, exactly.",
        )

    protocol = _reproduce.Protocol(claims=parsed)
    protocol.adjudicate_all(values)
    _reproduce.save(project_id, protocol)
    checks = _reproduce.consistency_checks(protocol)
    return {
        "figureMatches": sum(
            1 for a in protocol.attempts.values()
            if a.verdict is _reproduce.Verdict.FIGURE_MATCH),
        "figureMismatches": sum(
            1 for a in protocol.attempts.values()
            if a.verdict is _reproduce.Verdict.FIGURE_MISMATCH),
        "methodVerified": False,
        "derivationVerified": False,
        "sourceAttestation": source_statuses,
        "verdicts": {k: v.verdict.value for k, v in protocol.attempts.items()},
        "report": _reproduce.report(protocol) + (
            "\nPipeline replay read fresh values, but did not test each figure's "
            "dependence on the input dataset. Treat these as numeric comparisons, "
            "not source-derived reproductions."
        ),
        "checks": _reproduce.checks_report(checks),
        "path": _reproduce.PROTOCOL_FILE,
    }


# ======================================================================
# MILESTONE 2 — THE FOUR THAT GROUND, PROMOTED
#
# Each of these was a `tool ==` branch in `agent_loop` and nothing else, so a
# pipeline promoted out of a run that used one dropped that step: measured,
# `screen_leakage` was dropped from 2 of 2 pipelines promoted in one field
# cycle, and `test_hypothesis` -- 380 calls in the corpus, the second most-used
# tool there is -- from all of them. Their output is what a final answer is
# ALLOWED TO CITE, so the replayed version of such an analysis was the version
# without the measurement the conclusion rested on, reported `complete`.
#
# THESE ARE WRAPPERS AND NOTHING ELSE. Every number below is computed by
# `verification_engine`, `multivariate`, `timeseries`, `leadlag`,
# `dataset_nature` or `acquire` -- the same engines the live branch calls,
# reached by the same routing rule. No analysis moved here; nothing new was
# written. The live branches are untouched and keep running as they did.
#
# WHAT THEY DELIBERATELY DO NOT CARRY, because a replay is not a run:
#   * the run's evidence LEDGER. `add_test`, the `time_points` stamp and the
#     multiplicity correction are the live loop's, and a pipeline has no
#     ledger to add to. The measurement replays; the bookkeeping does not.
#   * the PRE-REGISTRATION check (`_registered_test_mismatch`). It reads the
#     run's registered hypotheses, which a pipeline does not carry. See
#     `UNPROMOTABLE_TOOLS['record_hypothesis']`.
#   * the harness's unrequested ADJUSTED READING. `admissible_controls` is
#     excluded by `derived_inputs(self._steps_so_far, ...)`, and a pipeline has
#     no steps-so-far. Fitting that probe with half its exclusions would offer
#     a control set that may be a mediator -- measured on a real file, three of
#     four tests would have adjusted for the target's own numerator. Better
#     absent than wrong.
# ======================================================================
def _hypothesis_test(
    dataset_path: str,
    feature: str,
    target: str,
    controls: Optional[list[str]] = None,
    stratify_by: Optional[str] = None,
) -> dict[str, Any]:
    """Test one feature against one target, adjusted or temporal as the file demands.

    THE ROUTE IS THE SAME RULE THE LIVE BRANCH USES, in the same order:
    ordered rows go to `timeseries` (a level regression between two integrated
    series is refused there, which is the only correct answer); `controls` or
    `stratify_by` go to `multivariate`; everything else is the bivariate
    pearson/anova pair with its assumption diagnostics.

    That rule is deliberately NOT re-derived from first principles here -- it
    is the same three engine calls in the same order, so the replayed test is
    the test that ran. What the route decides on is `dataset_nature`, which
    caches its verdict on the file's sha256: the live run and the replay ask
    one detector, not two that can disagree about the same bytes.
    """
    import pandas as pd

    from app.engines import dataset_nature, multivariate, timeseries
    from app.engines.verification_engine import anova_diagnostics, pearson_diagnostics

    controls = [str(c).strip() for c in (controls or []) if str(c).strip()]
    stratify_by = (stratify_by or "").strip() or None
    frame = read_csv(dataset_path)
    wanted = [feature, target, *controls] + ([stratify_by] if stratify_by else [])
    absent = [c for c in wanted if c not in frame.columns]
    if absent:
        raise InvalidArguments(
            f"{absent} is not a column of {dataset_path}",
            capability_id="hypothesis_test",
            remediation=f"Columns in this file: {list(frame.columns)}",
        )

    # ---- ordered rows: temporal, not cross-sectional ----------------
    if not stratify_by:
        order_by, _why = dataset_nature.describe(dataset_path).order_for(exclude=wanted)
        if order_by:
            out = timeseries.analyse(
                frame, feature, target, controls=controls, order_by=order_by)
            if out.get("status") == "error":
                raise ExecutionFailed(
                    "the temporal test could not be run: "
                    + str(out.get("reason") or "no reason reported"),
                    capability_id="hypothesis_test",
                    remediation="Check the ordering column still orders these rows.",
                )
            return out

    # ---- adjusted / stratified --------------------------------------
    if controls or stratify_by:
        out = multivariate.analyse(
            frame, feature, target, controls=controls, stratify_by=stratify_by)
        if out.get("status") != "ok":
            raise ExecutionFailed(
                "the adjusted model did not fit: "
                + str(out.get("reason") or "no reason reported"),
                capability_id="hypothesis_test",
                remediation="Drop a control that is collinear with the feature, or omit "
                            "controls and read the crude estimate.",
            )
        return out

    # ---- bivariate ---------------------------------------------------
    # `numeric` is decided on the share of NON-MISSING values that parse, which
    # is the rule the live branch settled on: at a row-count denominator a
    # genuine measurement with 30% missing fell to ANOVA over one group per
    # distinct value -- a different question, silently answered.
    y = pd.to_numeric(frame[target], errors="coerce")
    x = pd.to_numeric(frame[feature], errors="coerce")
    present = frame[feature].notna()
    n_present = int(present.sum())
    parsed = float(x[present].notna().mean()) if n_present else 0.0
    if parsed >= 0.9:
        pair = pd.concat([x, y], axis=1).dropna()
        diagnostics = pearson_diagnostics(pair.iloc[:, 0], pair.iloc[:, 1])
        p_value = diagnostics.get("pearson_p")
        test = "pearson"
    else:
        pair = pd.concat([frame[feature], y], axis=1).dropna()
        pair.columns = ["g", "y"]
        groups = [g["y"].tolist() for _, g in pair.groupby("g") if len(g) >= 2]
        diagnostics = anova_diagnostics(groups)
        p_value = diagnostics.get("recommended_p")
        test = "anova"
    if p_value is None:
        p_value = diagnostics.get("welch_p") or diagnostics.get("classic_p")
    return {"status": "ok", "test": test, "feature": feature, "target": target,
            "n": int(len(pair)), "p_value": p_value, "diagnostics": diagnostics}


def _leakage_screen(dataset_path: str, target: str = "") -> dict[str, Any]:
    """Quarantine columns that restate the target before anything is a finding.

    READS THE FILE'S CACHED VERDICT FIRST, exactly as the live branch does: the
    nature screen already ran against the profiler's own target candidate, and
    a second read of the same bytes is a second chance for two answers to
    differ. A DIFFERENT target is the one case that genuinely needs a fresh
    screen.
    """
    import pandas as pd

    from app.engines import dataset_nature
    from app.engines.verification_engine import screen_leakage

    nature = dataset_nature.describe(dataset_path)
    if nature.leakage is not None and (not target or target == nature.target):
        return dict(nature.leakage)
    return screen_leakage(
        _profile_dataset(dataset_path),
        frame=read_csv(dataset_path),
        target=target or None,
    )


def _precedence_test(
    dataset_path: str,
    feature: str,
    target: str,
    controls: Optional[list[str]] = None,
    order_by: Optional[str] = None,
    max_lag: int = 12,
) -> dict[str, Any]:
    """Does `feature` move BEFORE `target`? Cross-correlation plus nested F tests.

    REFUSES an unordered file rather than answering. Precedence is a statement
    about order, and running it on rows in the order they happen to sit in a
    file answers a question the data cannot pose -- which, on a schedule, is a
    confident timing claim nobody will re-check.
    """
    import pandas as pd

    from app.engines import dataset_nature, leadlag

    controls = [str(c).strip() for c in (controls or []) if str(c).strip()]
    order_by = (order_by or "").strip() or None
    max_lag = max(1, int(max_lag))
    frame = read_csv(dataset_path)
    wanted = [feature, target, *controls] + ([order_by] if order_by else [])
    absent = [c for c in wanted if c not in frame.columns]
    if absent:
        raise InvalidArguments(
            f"{absent} is not a column of {dataset_path}",
            capability_id="precedence_test",
            remediation=f"Columns in this file: {list(frame.columns)}",
        )
    if order_by is None:
        # The run's ONE verdict about this file, not a second opinion.
        order_by, _why = dataset_nature.describe(dataset_path).order_for(
            exclude=[feature, target, *controls])
    if order_by is None:
        raise InvalidArguments(
            f"no column in {dataset_path} orders these rows in time",
            capability_id="precedence_test",
            remediation="Pass order_by naming the time column, or use hypothesis_test -- "
                        "'does X precede Y' is not a question this file can answer.",
        )
    return leadlag.analyse(
        frame, feature, target, order_by=order_by, controls=controls, max_lag=max_lag)


def _page_open(url: str, project_id: str, render: bool = False) -> dict[str, Any]:
    """Report what data is ON a page, and write out any table that is only HTML.

    `render=True` is HOW THE RENDERED LEVEL GETS REQUESTED. It was unreachable:
    `browser.fetch_page(force_browser=True)` had no caller, no tool argument and
    no API field, so the only thing that could choose Chromium was a
    text-length heuristic — which fired on a 321-character XML response and
    missed every modern dashboard. A caller who has just been told "found no
    downloadable data files on it" is the one who knows to try, and now can.

    THE SIBLING ARGUMENT IS THE WHOLE JUSTIFICATION. `_ACQUIRING_TOOLS` holds
    three names -- `fetch_source`, `read_document`, `open_page` -- and the
    first two had capabilities while the third did not, so a pipeline could
    re-acquire a file and re-read a document and could not re-open the page
    that told it where either was. A reproduction pipeline that starts at a
    landing page starts at a step it cannot hold.

    RAISES rather than returning ok=False, for the reason `_source_fetch` does:
    inside a pipeline a soft failure runs every downstream step against
    whatever file the last run left on disk and reports success on it.
    """
    from app.engines import acquire

    out = acquire.open_page(url, project_id, render=bool(render))
    if not out.get("ok"):
        raise ExecutionFailed(
            f"{url} could not be opened: {out.get('note') or 'no reason reported'}",
            capability_id="page_open",
            remediation="A page that was refused (403, robots, a challenge screen) is not "
                        "a page with no data on it. Check the address, or fetch the file "
                        "directly with source_fetch.",
        )
    return out


def register_builtins(registry: CapabilityRegistry) -> CapabilityRegistry:
    """Register the capabilities Labrynn actually has today.

    Every one of them declares requires.llm = False, because every one of them
    genuinely runs with no model configured. That is the moat, stated as data
    a test can assert on rather than as a claim in a README.
    """
    # READ, not restated. The search cap and the snippet warning are decided in
    # `acquire` — it is the module that enforces one and emits the other — and
    # the registered bounds, the schema description and the capability text
    # below are three more places the same two facts used to be typed out by
    # hand. Raising `MAX_SEARCH_RESULTS` to 20 left `invoke(max_results=20)`
    # still refused with "must be <= 8" and every prose copy still saying 8.
    from app.engines.acquire import MAX_SEARCH_RESULTS, SNIPPET_NOTE
    # The artefact kinds arrive from the module that defines them, so `persists`
    # below cannot name a kind `resources` does not have. Imported inside the
    # function: `resources` reaches the store, and this module is imported from
    # it at process start.
    from app.engines.resources import KIND_DATASET, KIND_MODEL
    registry.register(Capability(
        id="dataset_profile",
        evidence='dataset_profile',
        grounds=('numeric', 'entity', 'absence'),
        failures=(),
        replay=Replay(
            tool='profile_dataset',
            arg_map={'path': 'file_path'},
            replayable=True,
            reason='',
        ),
        examples=({'file_path': 'data/readings.csv'},),
        use_when=(
            'Before anything else touches a file: it establishes which columns exist, which '
            'is what every later absence and entity claim is checked against.'
        ),
        avoid_when=(
            'Never for values — it reports types and counts, not rows; inspect_rows returns '
            'the actual rows.'
        ),
        name="Profile dataset",
        summary="Measure schema, types, null counts and target candidate of a data file.",
        description=(
            "Reads a CSV/Parquet/JSON file and returns a DatasetProfile: per-column "
            "inferred type, null count, distinct count, sample values, numeric min/max/mean, "
            "row and column counts, a preview, and a heuristic target-column candidate. "
            "All values are measured from the file; nothing is inferred by a model."
        ),
        input_schema=schema_of(_profile_dataset, {
            "file_path": "Absolute path to the dataset file to profile.",
        }),
        output_type="DatasetProfile",
        fn=_profile_dataset,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="inspect_rows",
        evidence='dataset_profile',
        grounds=('numeric', 'entity', 'absence', 'superlative'),
        failures=(),
        replay=Replay(
            tool='inspect_rows',
            arg_map={'path': 'dataset_path'},
            replayable=True,
            reason='',
        ),
        examples=(
            {'dataset_path': 'data/readings.csv', 'limit': 20},
            {'dataset_path': 'data/readings.csv', 'columns': ['site'], 'limit': 400},
        ),
        use_when=(
            'The answer IS rows — a set of keys, a top-n listing, a spot check that a value '
            'is really there.'
        ),
        avoid_when=(
            'Never as a query language: filtering, joining and aggregation are '
            'data_transform, and a listing wide enough to need them will truncate.'
        ),
        name="Inspect rows",
        summary="Read actual rows from a file, sorted and limited, as a measurement.",
        description=(
            "Opens the file and returns real rows: project to `columns`, order by "
            "`sort_by`, cap at `limit`. Returns {status, rows, totalRows, rowsReturned, "
            "truncated, detail} -- status is ok | file_missing | file_unreadable | "
            "column_missing, so a mistyped column is distinguishable from an empty "
            "result. Every value is read from the user's file; nothing is inferred, "
            "which is why it grounds. Not a query language: filtering and aggregation "
            "live in transform_data."
        ),
        input_schema=schema_of(_inspect_rows, {
            "dataset_path": "Absolute path to the dataset file.",
            "sort_by": "Column to order by. Omit to keep file order.",
            "columns": "Columns to return. Omit for all.",
            "descending": "Highest first. Default true.",
            # NOT "capped at 50", which was true and is the reason a run whose
            # answer is a list of 400 keys had no route to report it. The cap is
            # on what the rows COST, so narrowing `columns` buys rows.
            "limit": f"Rows to return. Above {MAX_INSPECT_ROWS} you get as many as fit "
                     f"{MAX_INSPECT_CHARS} characters, so narrow `columns` for a long "
                     f"list of keys.",
        }),
        output_type="RowListing",
        fn=_inspect_rows,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="investigation_rank_signals",
        evidence='statistical_test',
        grounds=('numeric', 'relational', 'superlative'),
        failures=(),
        replay=Replay(
            tool='rank_signals',
            arg_map={'path': 'dataset_path', 'target': 'target'},
            replayable=True,
            reason='',
        ),
        examples=({'dataset_path': 'data/readings.csv', 'target': 'yield_kg'},),
        use_when=(
            'A target column is known and the question is which other columns move with it.'
        ),
        avoid_when=(
            'Never for a causal reading — it measures association only; map_relationships '
            "conditions, and nothing here licenses 'X drives Y'."
        ),
        name="Rank candidate signals",
        summary="Rank features by measured association (pearson, group-mean spread) with a target.",
        description=(
            "Loads a sample of the dataset and ranks every other column against the target "
            "by effect size: |pearson r| for numeric columns, group-mean spread over standard "
            "deviation for low-cardinality categoricals. Returns {status, detail, signals}: "
            "status is ok | no_association | target_missing | file_missing | file_unreadable | "
            "no_target, so 'we measured and found nothing' is distinguishable from 'your "
            "target column name is a typo'. Candidates are never invented to fill the list."
        ),
        input_schema=schema_of(_rank_signals, {
            "dataset_path": "Absolute path to the dataset file.",
            "target": "Name of the target/outcome column to rank against.",
            "max_signals": "Maximum number of ranked signals to return.",
        }),
        output_type="RankedSignals",
        fn=_rank_signals,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    # The id is the string `relationships.map_relationships` stamps into the
    # `evidence.capability` of every Relationship it builds. One name, and
    # `test_relationships_wiring` fails if the two stop agreeing — an edge
    # citing a capability that does not exist is a lineage that leads nowhere.
    registry.register(Capability(
        id="map_relationships",
        evidence='statistical_test',
        grounds=('numeric', 'relational'),
        failures=(),
        replay=Replay(
            tool='map_relationships',
            arg_map={'path': 'dataset_path'},
            replayable=True,
            reason='',
        ),
        examples=({'dataset_path': 'data/readings.csv'},),
        use_when=(
            'No target is known and the question is the shape of the file: what moves with '
            'what, and what survives conditioning.'
        ),
        avoid_when=(
            'Never to establish direction — direction comes from a clock in the rows or a '
            "user's assertion; use investigation_rank_signals when a target is already "
            'chosen.'
        ),
        name="Map dataset relationships",
        summary="Measure every usable pair of columns: what moves with what, and what survives "
                "conditioning.",
        description=(
            "Scores every usable pair of columns on one 0..1 scale (|pearson r|, eta, Cramer's "
            "V, by the pair's types), then re-measures the strong pairs with the columns "
            "associated with BOTH sides held fixed. Returns {status, rows, columns_used, "
            "columns_skipped, map, underpowered, unscored, budget, direction_basis, layers, "
            "summary}. Each edge carries n, a THREE-state `survives` (True / False / None for "
            "not conditioned) and `not_causal_reason`. An empty `map` means the columns look "
            "independent on these rows, which is a result; pairs the budget could not reach "
            "are named in `budget`, never silently dropped. Direction comes only from a clock "
            "in the rows or from a user's assertion, never from association strength: nothing "
            "here licenses 'X drives Y'."
        ),
        input_schema=schema_of(_map_relationships, {
            "dataset_path": "Absolute path to the dataset file to map.",
        }),
        output_type="RelationshipMap",
        fn=_map_relationships,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="investigation_parse_result_block",
        # No tool promotes into it: the loop calls it INSIDE the run_python path rather
        # than as a step of its own, so it has no agent tool and cannot be a pipeline
        # node. Declared here so that absence is visible rather than inferred.
        evidence='result_block',
        grounds=('numeric',),
        failures=(),
        replay=Replay(tool='', arg_map={}, replayable=True, reason=''),
        examples=({'stdout': '<<<LABRYNN_RESULT>>>{"n": 3}<<<END>>>'},),
        use_when=(
            'A sandbox script printed a machine-readable block and the value has to come '
            'out of stdout as data rather than as prose.'
        ),
        avoid_when=(
            'Never as evidence on its own — the block grounds only after '
            'cross_check_measurement re-derives it from the file; see '
            'sandbox_execute_python.'
        ),
        name="Parse sandbox result block",
        summary="Extract the machine-readable result block a sandbox run printed to stdout.",
        description=(
            "Finds the <<<LABRYNN_RESULT>>>{json}<<<END>>> block in captured stdout and "
            "returns the decoded object. Returns null when no block is present or the JSON "
            "is malformed — which is how the harness knows a test did not actually run, "
            "instead of reporting a finding nobody computed."
        ),
        input_schema=schema_of(_parse_result_block, {
            "stdout": "Captured stdout from a sandbox execution.",
        }),
        output_type="object|null",
        fn=_parse_result_block,
        requires=Requires(),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="sandbox_execute_python",
        # grounds=() IS THE DECLARATION, not an omission. Sandbox stdout is the model's
        # own words wearing a subprocess as a costume: a script can print any number.
        # What grounds is the independent re-derivation of a <<<LABRYNN_RESULT>>> block
        # from the raw file, which is a different producer with a different kind.
        evidence='sandbox_stdout',
        grounds=(),
        failures=(
            ErrorClass.RETRYABLE_MODIFIED,
            ErrorClass.RETRYABLE_TRANSIENT,
            ErrorClass.TERMINAL_PERMANENT,
        ),
        replay=Replay(
            tool='run_python',
            arg_map={'code': 'code'},
            replayable=True,
            reason='',
        ),
        examples=({'code': "print('rows', 3)\n"},),
        use_when=(
            'The operation has no capability of its own and the result will be checked by '
            'something that does.'
        ),
        avoid_when=(
            'Never where data_transform, inspect_rows or investigation_rank_signals can do '
            'the same work — those ground and this does not.'
        ),
        name="Execute python in the sandbox",
        summary="Run a Python snippet in a monitored subprocess with RAM and time ceilings.",
        description=(
            "Executes code in an isolated subprocess with DATASET_PATH, WORKSPACE_DIR and "
            "PLOTS_DIR injected, enforcing wall-clock and peak-RAM ceilings with a kill-tree, "
            "and reporting stdout, stderr, duration, measured peak RAM and newly created plot "
            "artifacts. A non-zero exit is returned as success=False; hitting a harness "
            "ceiling raises Timeout or BudgetExceeded instead."
        ),
        input_schema=schema_of(_execute_python, {
            "code": "Python source to execute.",
            "dataset_path": "Path bound to DATASET_PATH inside the script.",
            "max_time_sec": "Wall-clock ceiling in seconds.",
            "max_ram_mb": "Peak RSS ceiling in MB, including child processes.",
            "project_id": "Project whose workspace becomes the working "
                          "directory. Omit only for project-less use.",
        }),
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

    registry.register(Capability(
        id="data_transform",
        evidence='dataset_profile',
        grounds=('numeric', 'entity'),
        failures=(ErrorClass.RETRYABLE_MODIFIED, ErrorClass.CAPABILITY_UNAVAILABLE),
        replay=Replay(
            tool='transform_data',
            arg_map={'path': 'dataset_path', 'ops': 'ops', 'output_path': 'output_path'},
            replayable=True,
            reason='',
        ),
        examples=(
            {'dataset_path': 'data/readings.csv',
             'ops': [{'op': 'aggregate', 'by': ['site'],
                      'agg': [{'column': 'yield_kg', 'value': 'sum'}]}],
             'output_path': 'by_site.csv'},
        ),
        use_when=(
            'Rows must be reshaped before they can be measured: filter, derive, aggregate, '
            'join.'
        ),
        avoid_when=(
            'Never for a computation the grammar cannot express — no conditionals, no '
            'calls, no date arithmetic; sandbox_execute_python can do it and will not '
            'ground it.'
        ),
        name="Transform a dataset",
        summary="Apply an ordered list of typed data operations and write the result.",
        # DERIVED FROM `OP_NAMES`, not typed again — the same correction
        # `agent_loop` already made to its own copy of this list, for the same
        # reason and with the same result.
        #
        # THE DRIFT THIS REMOVES, measured. The sentence below named fifteen
        # operations by hand while `_OPS` held sixteen and `OP_NAMES`
        # seventeen — and by the only test that counts, whether an op's NAME
        # appears in the one sentence the provider is handed, it advertised
        # FOURTEEN. `derive`, `match_rules` and `outliers` were in the enum, the
        # schema and the dispatch and in nothing any model ever read; "outlier
        # handling" is prose, not the name the dispatch answers to.
        #
        # `match_rules` reproduces a rules-table selection exactly when it is
        # called, and no model could know it was there. A capability nothing
        # names at the moment of decision is, measurably, a capability that does
        # not exist.
        description=(
            "Runs " + ", ".join(OP_NAMES) + " over a data "
            "file, in the order given, and writes the result where `output_path` says. "
            "Returns a "
            "per-operation record of the row and column counts either side of it plus the "
            "constants it fitted (scale means/sds, encode mappings, outlier bounds), and — "
            "when the result is a handful of rows — the RESULT ROWS themselves, so an "
            "`aggregate` with no `by` returns the single figure it measured rather than "
            "only the file it wrote. A join "
            "whose key is not unique on the right-hand side is REFUSED rather than silently "
            "multiplying rows, and an operation that leaves zero rows stops the chain."
        ),
        input_schema=schema_of(_data_transform, {
            "dataset_path": "Absolute path to the input data file.",
            # `derive` FIRST, and described by what it is FOR rather than by
            # what it does. Eight worked examples stood here and none of them
            # was `derive`, so the op that answers "the variable I need is not
            # a column" had no example on the one surface a caller reads to
            # learn how to call an op. MEASURED, twice: a run abandoned a study
            # because the dataset held dates rather than the variable, and
            # another because it held a rule table rather than the identifier.
            # Both are subtractions and lookups over columns that were present.
            "ops": (
                "Ordered operations. Each is an object with 'op' plus that op's "
                "arguments. A VARIABLE THE QUESTION NEEDS AND THE FILE DOES NOT "
                "HAVE IS A `derive`, not a reason to stop: "
                "{'op':'derive','name':'days_elapsed','expression':'end_date - "
                "start_date'} (dates are read as days), "
                "{'op':'derive','name':'rate','expression':'cases / population "
                "* 100000'}. Then e.g. {'op':'dedupe','subset':['id']}, "
                "{'op':'impute','columns':['age'],'strategy':'median'}, "
                "{'op':'join','right':'lookup.csv','on':['id'],'how':'left'}, "
                "{'op':'resample','on':'date','freq':'ME','agg':'sum'}, "
                "{'op':'encode','columns':['plan'],'method':'onehot'}, "
                "{'op':'scale','columns':['spend'],'method':'standard'}, "
                "{'op':'outliers','columns':['spend'],'method':'iqr',"
                "'action':'remove'}, {'op':'filter','query':'spend > 0'}."
            ),
            "output_path": "Relative path for the result, resolved "
                           "against `output_root` when one is given "
                           "and against the source's directory "
                           "otherwise. Defaults to "
                           "<source>__transformed.csv.",
            "output_root": (
                "Directory a relative `output_path` is resolved "
                "against. The agent loop passes the workspace root, "
                "so `path` and `output_path` mean the same thing in "
                "one call; callers with no workspace omit it and the "
                "result lands beside the source."
            ),
        }),
        output_type="TransformRecord",
        fn=_data_transform,
        requires=Requires(dataset=True),
        # PERSISTS a dataset: it writes the result at `output_path` resolved
        # against `output_root` -- the workspace root, from the agent loop -- or
        # `<source>__transformed.csv` in that same root when no name was given.
        # NOT "beside the source", which is what this comment used to say and
        # which `resources.py` was the only place still looking. It reports the
        # file as `outputPath`, which `resources.py` indexes as kind='dataset',
        # origin='written' and shows on the user's resource list.
        persists=KIND_DATASET,
        read_only=False, destructive=False, idempotent=True, tier="L1",
    ))

    # PERSISTS a model, and the check is NOT inside `fn`, deliberately: the same
    # function is reached two ways that differ entirely.
    #
    #   a stored pipeline replaying this step -- the user designed and saved that
    #     pipeline, so the consent was given once and covers every run. Gating a
    #     replay would refuse "design once, run repeatedly", which is the product.
    #     `pipeline_engine.REPLAYABLE` lists this id for exactly that reason.
    #   the AGENT deciding mid-conversation to train one -- nobody asked, and the
    #     artefact lands in the user's model list anyway. That is the path that
    #     should be gated, and `fn` cannot tell it from the replay: it sees one
    #     call with the same arguments either way.
    #
    # GATED, and gated THERE: `agent_loop._execute`'s `train_model` branch calls
    # `consent.gate(consent.KIND_MODEL, self.understanding, ...)` and returns the
    # offer instead of the model when it refuses. (This comment used to end "it
    # is owed, not done"; it is done, and a stale comment saying a gate is
    # missing is how a second unguarded door gets opened by somebody being
    # helpful.) `persists=KIND_MODEL` below is the declaration `consent.creates()`
    # reads, and it now covers EVERY family in `_CATALOGUE`, because adding an
    # architecture added no second capability id to gate.
    registry.register(Capability(
        id="model_train",
        evidence='model_metric',
        grounds=('numeric',),
        failures=(ErrorClass.RETRYABLE_MODIFIED, ErrorClass.CAPABILITY_UNAVAILABLE),
        replay=Replay(
            tool='train_model',
            arg_map={'path': 'dataset_path', 'target': 'target',
                     'exclude_columns': 'exclude_columns',
                     'paper_method_path': 'paper_method_path'},
            replayable=True,
            reason='',
        ),
        examples=({'dataset_path': 'data/readings.csv', 'target': 'yield_kg'},),
        use_when=(
            'The deliverable is a predictor, or a cross-validated score is the quantity '
            'being reported. A source-quoted paper method specification can also be compared '
            'with the supervised fit on its reported fields; that does not reproduce the '
            'paper\'s complete method.'
        ),
        avoid_when=(
            'Never to explain a relationship — a fitted score is not a test; '
            'investigation_rank_signals and map_relationships measure association.'
        ),
        name="Train a model",
        summary="Fit a model from the family the data qualifies for; persists the winner.",
        description=(
            "Picks a model FAMILY from what the file actually is -- its target, its clock, "
            "its row count, all read from dataset_nature's cached verdict -- then fits it. "
            "With a target column that is the supervised tournament: a fixed ladder of "
            "candidates (dummy baseline, linear, gradient boosting, random forest) under real "
            "k-fold cross-validation with the splitter chosen from the data's own structure, "
            "wall time and peak RSS measured for each, and a champion selected ONLY if it "
            "beats the baseline by more than its corrected standard error; the champion is "
            "refit on all rows and written to disk with its preprocessing, feature order, "
            "class encoding and seed, so it can score a new file later. Without a target, or "
            "when a family is named outright, it reaches the wider catalogue -- "
            + "; ".join(f"{f.id}: {f.produces}" for f in _CATALOGUE if f.id != _SUPERVISED)
            + ". EVERY call also reports which families were NOT considered and the measured "
            "reason for each, so a family that was declined cannot be mistaken for one that "
            "does not exist. Reports the baseline, the selection reason and every caveat."
        ),
        input_schema=schema_of(_train_model, {
            "dataset_path": "Absolute path to the training data file.",
            "target": "Target column. Omitted, the profiler's candidate is used.",
            "project_id": "Project whose models/ directory receives the artifact.",
            "run_id": "Run this training belongs to; prefixes the model ids.",
            "max_ram_mb": "RAM ceiling for the fits.",
            "max_time_min": "Wall-clock budget in minutes.",
            "persist_model": "Save the fitted champion when true; otherwise report only the evaluation.",
            "exclude_columns": "Exact feature columns declared by the source schema as identifiers or leakage; never fit on these columns.",
            "paper_method_path": "Optional source-quoted method JSON. Verified fold counts direct evaluation; other fields audit the observed fit, not complete method equivalence.",
            # The enum is READ OFF `_CATALOGUE`, never retyped: the values a
            # caller may pass and the families the dispatch knows how to run
            # are one fact, and the drift between two copies of it is the
            # defect this whole area exists to prevent. `_check_arguments`
            # enforces the enum, so an unknown family is refused before any
            # file is opened.
            "family": (
                "Which family to fit. Omitted, the first family this file qualifies "
                "for is used, which is the supervised tournament whenever there is a "
                "target. A family the data does not suit is REFUSED with the measured "
                "reason and the families that would work.",
                {"enum": list(FAMILY_IDS)},
            ),
            "task": (
                "Prediction task: auto infers from target values; regression treats a numeric "
                "target as a quantity even when it has few distinct values, such as an "
                "ordinal score. The tournament still selects by cross-validated R2; "
                "a paper's MAE or RMSE must be measured separately.",
                {"enum": ["auto", "regression"]},
            ),
        }),
        output_type="TournamentResult",
        fn=_train_model,
        requires=Requires(dataset=True),
        persists=KIND_MODEL,
        bounds={"max_ram_mb": (64, 65536), "max_time_min": (1, 120)},
        read_only=False, destructive=False, idempotent=True, tier="L2",
    ))

    registry.register(Capability(
        id="model_score",
        # NO AGENT TOOL. A model can be trained in a run and never scored on held-out
        # rows from the loop, because nothing in the action schema reaches this.
        evidence='model_metric',
        grounds=('numeric',),
        failures=(ErrorClass.CAPABILITY_UNAVAILABLE,),
        replay=Replay(tool='', arg_map={}, replayable=True, reason=''),
        examples=(
            {'artifact_path': 'models/m.joblib', 'dataset_path': 'data/holdout.csv'},
        ),
        use_when=(
            'A model_train artifact already exists and the question is how it does on rows '
            'it has not seen.'
        ),
        avoid_when=(
            'Never on the training file — the number it returns would answer nothing; '
            'model_train already reports cross-validated scores.'
        ),
        name="Score with a saved model",
        summary="Apply a persisted model to a new data file.",
        description=(
            "Loads a fitted pipeline written by model_train and predicts on a new file. The "
            "columns are reindexed to the exact feature order the model was trained on; a "
            "file missing any of those features is REFUSED rather than scored with nulls "
            "standing in for data the model never saw. Extra columns are ignored and named."
        ),
        input_schema=schema_of(_score_model, {
            "artifact_path": "Path recorded on the model as artifactPath.",
            "dataset_path": "Absolute path to the file to score.",
        }),
        output_type="ScoreResult",
        fn=_score_model,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="external_api_fetch",
        evidence='external_source',
        grounds=('numeric', 'entity', 'temporal'),
        failures=(
            ErrorClass.RETRYABLE_MODIFIED,
            ErrorClass.RETRYABLE_TRANSIENT,
            ErrorClass.TERMINAL_PERMANENT,
        ),
        replay=Replay(tool='fetch_api', arg_map={'url': 'url'}, replayable=True, reason=''),
        examples=({'url': 'https://example.org/v1/readings', 'project_id': 'p1'},),
        use_when=(
            'The rows are behind an HTTP endpoint and must land in the workspace before '
            'anything measures them.'
        ),
        avoid_when=(
            'Never to read prose off a page — that is web_read_page, and it does not '
            'ground.'
        ),
        name="Fetch from an external platform",
        summary="Fetch one pasted https URL into the workspace and record its provenance.",
        description=(
            "GETs the URL the user supplied — with optional headers and query params, "
            "which in a stored pipeline node hold ${NAME} credential references resolved "
            "only at the moment of the call, and which are the only two arguments a "
            "reference may sit in because they are the only two never recorded — streams "
            "the response into the project's data directory under a "
            "name Labrynn chooses, and records provenance: the url, the fetch time, the "
            "byte count, a sha256, the licence the platform declared VERBATIM (empty means "
            "the publisher stated none, which is UNKNOWN, not permissive) and its "
            "Last-Modified, so a figure read out of the file afterwards can be cited. "
            "https only, and every address the host resolves to must be publicly routable: "
            "localhost, private, link-local and reserved addresses and the file:// scheme "
            "are refused with the reason. A redirect is NOT followed, because the request "
            "carries the user's credential and the destination is chosen by the far end. "
            "Nothing is parsed and nothing is verified here — profile the file to measure it."
        ),
        input_schema=schema_of(_external_api_fetch, {
            "url": "The exact https URL to fetch, as the user gave it.",
            "headers": (
                "Request headers, e.g. {\"Authorization\": \"Bearer "
                "${FRED_API_KEY}\"}. A ${NAME} is the NAME of a credential "
                "this workspace stores; never paste the value itself."
            ),
            "params": (
                "Query parameters appended to the url at the moment of the "
                "call, e.g. {\"api_key\": \"${FRED_API_KEY}\"} — the shape "
                "FRED and most public data APIs authenticate with. This is "
                "where a query-string credential belongs: `headers` and "
                "`params` are the only two arguments a ${NAME} may sit in, "
                "and the only two never echoed into the run record, the "
                "provenance sidecar or a refusal. Ordinary parameters "
                "(series_id, dates) belong in the url, which IS recorded."
            ),
            "project_id": "Project whose data/ directory receives the "
                          "response. Supplied by the run.",
        }),
        output_type="FetchedResponse",
        fn=_external_api_fetch,
        # `sandbox` is declared for the WRITABLE-WORKSPACE half of it (see
        # `probe_environment`): the response is streamed into
        # `<project>/data`, so an unusable workspace is a truthful
        # EnvironmentUnavailable rather than an OSError discovered after a
        # credentialed request has already been spent. Not `dataset`: this
        # capability EXISTS to bring the data in, and requiring one first would
        # make a source node unavailable in exactly the workspace that needs it.
        requires=Requires(sandbox=True),
        # Writes a file into the workspace, so not read_only. Not idempotent
        # either: fetching the same URL tomorrow is meant to return tomorrow's
        # numbers, and claiming otherwise would licence caching a live series.
        read_only=False, destructive=False, idempotent=False, tier="L2",
    ))

    registry.register(Capability(
        id="source_fetch",
        evidence='external_source',
        grounds=('numeric', 'entity', 'temporal'),
        failures=(ErrorClass.TERMINAL_PERMANENT,),
        replay=Replay(
            tool='fetch_source',
            arg_map={'url': 'url'},
            replayable=True,
            reason='',
        ),
        examples=({'url': 'https://example.org/data/readings.csv', 'project_id': 'p1'},),
        use_when=(
            'A pipeline must be able to re-acquire its own input: without this step a '
            'replay on another machine reads a file that is not there.'
        ),
        avoid_when=(
            'Never for an address that does not parse into rows — it refuses rather than '
            'attaching a login wall that answered 200; use web_read_page for prose.'
        ),
        name="Attach a dataset from a URL",
        summary="Download one URL, verify it parses into rows, and attach it with its citation.",
        description=(
            "Downloads the URL, REFUSES it unless it parses into rows, and attaches it to "
            "the workspace's data directory with a provenance record: the url, the fetch "
            "time, the byte count, a sha256, and the licence the publisher declared "
            "verbatim (empty means the publisher stated none, which is UNKNOWN and not "
            "permissive). Use this rather than downloading inside a script: a file a "
            "script fetched has no recorded origin, so nothing measured from it can "
            "ground a finding, and every figure derived from it is refused. The "
            "verification is not a formality -- a landing page or a login wall returns "
            "200 and is not a dataset, and attaching it would put an HTML file where the "
            "rest of the run expects rows."
        ),
        input_schema=schema_of(_source_fetch, {
            "url": "The exact URL of the FILE, not of the page describing it.",
            "project_id": "Project whose data/ directory receives the "
                          "file. Supplied by the run.",
        }),
        output_type="AttachedSource",
        fn=_source_fetch,
        # `sandbox` for the writable-workspace half, exactly as
        # `external_api_fetch` declares it, and NOT `dataset`: this capability
        # exists to bring the first dataset in, so requiring one would make it
        # unavailable in the only workspace that needs it.
        requires=Requires(sandbox=True, network=True),
        # Writes a file. Not idempotent: re-fetching a live series tomorrow is
        # meant to return tomorrow's numbers, and claiming otherwise would
        # licence caching it.
        read_only=False, destructive=False, idempotent=False, tier="L2",
    ))

    registry.register(Capability(
        id="document_read",
        evidence='external_source',
        grounds=('entity', 'temporal', 'assertion'),
        failures=(ErrorClass.RETRYABLE_MODIFIED, ErrorClass.TERMINAL_PERMANENT),
        replay=Replay(
            tool='read_document',
            arg_map={'path': 'path'},
            replayable=True,
            reason='',
        ),
        examples=({'path': 'papers/study.pdf', 'project_id': 'p1'},),
        use_when=(
            'A document is sitting in the workspace and its text, or a table inside it, is '
            'the input to the next step.'
        ),
        avoid_when=(
            'Never as the reproduction itself — extracting text is not adjudicating a '
            'figure; reproduction_check decides the verdict.'
        ),
        name="Read a document",
        summary="Extract a PDF/DOCX/XLSX/scan to text and tables, with per-page confidence.",
        description=(
            "Reads the document page by page and reports, for each, whether the text came "
            "off a text layer or out of OCR and how confident that was -- so a figure "
            "lifted from a scan arrives with the chance it is a transcription error "
            "attached to it. Writes the FULL text to a .txt file beside the source, with "
            "page markers, because the summary describes the document and is not the "
            "document; read that file to find out what it SAYS. Any unambiguous table is "
            "also written as a CSV. Nothing here is a measurement of the user's data: a "
            "figure a paper claims is a claim, and reproducing it means measuring the "
            "data yourself."
        ),
        input_schema=schema_of(_document_read, {
            "path": "Workspace-relative path of the document.",
            "project_id": "Project the document belongs to. Supplied by the run.",
        }),
        output_type="ReadDocument",
        fn=_document_read,
        # Writes the text file and any table CSV into the workspace.
        requires=Requires(sandbox=True),
        # Idempotent: the same bytes extract to the same text, and a caller
        # re-reading a document should not be charged for a fresh decision.
        read_only=False, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="reproduction_check",
        evidence='statistical_test',
        grounds=('numeric', 'assertion'),
        failures=(ErrorClass.RETRYABLE_MODIFIED, ErrorClass.TERMINAL_PERMANENT),
        replay=Replay(
            tool='reproduce',
            arg_map={'claims': 'claims', 'values_path': 'values_path'},
            replayable=True,
            reason='',
        ),
        examples=(
            {'claims': [{'quantity': 'mean_yield', 'value': 4.2, 'tolerance': 0.1}],
             'values_path': 'computed.json', 'project_id': 'p1'},
        ),
        use_when=(
            'A document states figures and the run has computed its own: this decides '
            'match, mismatch or not-attempted, per claim, against a declared tolerance.'
        ),
        avoid_when=(
            'Never to produce the figures it adjudicates — it compares two records and '
            'computes nothing; data_transform or sandbox_execute_python produce the values '
            'file.'
        ),
        name="Check a paper's claims against fresh numbers",
        summary="Re-adjudicate pre-registered paper claims against values this run measured.",
        description=(
            "Takes the paper's claims — each figure it states, the paper's own method "
            "for that figure, and the tolerance its precision allows — and the path of "
            "a file this run's analysis wrote mapping claim id to measured value. "
            "Decides numeric figure matches and mismatches against a registered "
            "tolerance, plus underspecified or not attempted. It does not certify "
            "that the computation used the paper's method. The "
            "claims travel with the step because they are properties of the paper; the "
            "values are READ because they are properties of this run, and storing them "
            "would adjudicate a previous run's numbers and call it a reproduction."
        ),
        input_schema=schema_of(_reproduction_check, {
            # `items` DECLARED IN FULL, not left off a bare `{"type": "array"}`.
            # An object with no properties is not portable: a provider that
            # cannot carry a free-form field drops whatever is put in it, so the
            # claims would arrive empty and every verdict would be not_attempted
            # while the step reported success. Same failure the four comments in
            # ACTION_SCHEMA record for `args`, `name`, `query`, `slug` and
            # `value_key`, and `test_free_form_maps_survive_the_wire` is what
            # caught it here. The signature says `claims: list` and can say no
            # more, so this shape arrives through `extra` — already AT
            # `_MAX_SCHEMA_DEPTH`; nothing may be nested inside it.
            "claims": ("The paper's pre-registered claims.", {
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "quantity": {"type": "string"},
                        "claimed": {"type": "number"},
                        "method": {"type": "array", "items": {"type": "string"}},
                        "tolerance": {"type": "number"},
                        "unit": {"type": "string"},
                        "source": {"type": "string"},
                        "sourceDocument": {"type": "string"},
                        "sourceSha256": {"type": "string"},
                        "figureQuote": {"type": "string"},
                        "methodQuote": {"type": "string"},
                        "beats": {"type": "string"},
                        "parts": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["id", "quantity", "claimed", "method", "tolerance"],
                },
            }),
            "values_path": "Workspace-relative file mapping claim "
                           "id to the value measured this run.",
            "project_id": "Supplied by the run.",
        }),
        output_type="ReproductionVerdict",
        fn=_reproduction_check,
        # Writes the protocol into the workspace; reads a file from it.
        requires=Requires(sandbox=True),
        # Idempotent: the same claims against the same values give the same
        # verdicts, and re-deciding costs nothing.
        read_only=False, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="web_search",
        # evidence='' and grounds=() are deliberate and load-bearing. A snippet is the
        # text a ranker chose for a query; nobody read the page and the engine optimises
        # for relevance, not truth. This capability produces LEADS, not evidence.
        evidence='',
        grounds=(),
        failures=(ErrorClass.RETRYABLE_MODIFIED, ErrorClass.TERMINAL_PERMANENT),
        replay=Replay(
            tool='web_search',
            arg_map={'query': 'query'},
            replayable=True,
            reason='',
        ),
        examples=({'query': 'soil moisture sensor calibration'},),
        use_when='The next address to go and measure something at is unknown.',
        avoid_when=(
            "Never as support for a sentence in an answer — certifying 'the web says so' is "
            'the cheapest claim obtainable; measure the rows instead.'
        ),
        name="Search the web",
        summary="Ask a search engine a question and get back titles, urls and snippets.",
        description=(
            "Searches for an ANSWER, not for a file — a method, a definition, a paper, a "
            "regulator's guidance. Returns {ok, query, engine, note, results}: each result "
            "is {title, url, pdfUrl, snippet, snippetFrom, publishedAt, doi, arxivId, "
            "verified} and `verified` is False on every one of them, permanently. "
            + SNIPPET_NOTE +
            " `snippetFrom` names the engine that chose it. Where a result carries a DOI "
            "or an arXiv id it is surfaced, because a URL rots and a DOI does not. "
            "`results: []` with ok True means the engine answered and had nothing, which "
            "is a fact about the INDEX and not about the world. With no general endpoint "
            "configured the engine is a scholarly index, and the result says so rather "
            "than pretending to be the web."
        ),
        input_schema=schema_of(_web_search, {
            "query": "The question, in words. Not a URL and not a filename.",
            # No `default` is published for this: the signature default is 0, an
            # UNSET sentinel, and `bounds` below forbid 0. The one place the
            # ceiling is stated is MAX_SEARCH_RESULTS, read above.
            "max_results": f"How many results to return, up to {MAX_SEARCH_RESULTS}.",
        }),
        output_type="SearchResults",
        fn=_web_search,
        # `network`, and nothing else: no model, no sandbox, no dataset. This
        # declared NOTHING, on the reasoning that no requirement described
        # reaching the network — so `available()` offered it in an environment
        # with no workspace and no http client, which is the one environment
        # where it certainly cannot run. `Requires.network` is the honest gate.
        requires=Requires(network=True),
        # Reads nothing of the user's and writes nothing. NOT idempotent: an
        # index that returned the same results next month would be a stale one.
        read_only=True, destructive=False, idempotent=False, tier="L2",
        bounds={"max_results": (1, MAX_SEARCH_RESULTS)},
    ))

    registry.register(Capability(
        id="web_read_page",
        # Also deliberately groundless. It returns PROSE from an address the model
        # proposed, so grounding on it would certify a sentence with a stranger holding
        # the pen — the same circularity as raw sandbox stdout. A page is a LEAD: it
        # says what to go and measure over the user's own rows.
        evidence='',
        grounds=(),
        failures=(ErrorClass.RETRYABLE_MODIFIED, ErrorClass.TERMINAL_PERMANENT),
        replay=Replay(tool='read_page', arg_map={'url': 'url'}, replayable=True, reason=''),
        examples=({'url': 'https://example.org/notes'},),
        use_when='A page has to be read to find out what to fetch or measure next.',
        avoid_when=(
            'Never to support a figure — source_fetch brings back rows that can be '
            'measured, and the measurement is what grounds.'
        ),
        name="Read a web page",
        summary="Fetch one https page or PDF and return its readable text and provenance.",
        description=(
            "Fetches the URL and returns {ok, url, finalUrl, title, firstLine, fetchedAt, "
            "sha256, text, contentType, statusCode, robots} plus `how` it was read, "
            "`confidence`, `truncated`, `charCount`, a `doi`/`arxivId` when the address or "
            "the text carries one, and the `provenance` record every download here writes "
            "— url, fetch time, byte count, sha256, the licence the publisher declared "
            "VERBATIM (empty means they stated none, which is UNKNOWN, not permissive) and "
            "Last-Modified — with its `citation`. HTML becomes text; a PDF goes through the "
            "document reader, so a paper is read by its text layer where it has one and by "
            "OCR where it does not, and the per-page confidence comes back with it. `title` "
            "is the page's own <title> and is EMPTY for a PDF, which has none: a PDF's "
            "opening line comes back as `firstLine` because it is routinely a licence "
            "banner and not the title. `robots` repeats what robots.txt said, including "
            "that it could not be read. https only and every address the host resolves to "
            "must be publicly routable; robots.txt is honoured. A page that cannot be read "
            "SAYS WHICH — a 404, a login wall, a challenge screen, a scan with no OCR and "
            "an empty body are five different facts and none of them is 'the page says "
            "nothing'. A JS page a browser rendered says so in `how`; one that needed a "
            "browser and did not get one says 'html (NOT rendered)' and `problem` says the "
            "text is the unrendered shell, with a `remediation` naming what to do about "
            "it. `redirect` is non-empty when the site's own redirect DROPPED a query "
            "parameter the request asked with — the text is then a real page and not an "
            "answer to the address requested, which is how a search that landed on a "
            "homepage reads as a successful one. It returns what the page SAYS; whether "
            "that is true is not answered here."
        ),
        input_schema=schema_of(_web_read_page, {
            "url": "The exact https URL of the page or PDF to read.",
        }),
        output_type="ReadPage",
        fn=_web_read_page,
        # As `web_search`: reaches the network, writes nothing, needs no model.
        # Deliberately NOT `sandbox` — unlike `external_api_fetch` there is no
        # file written into the workspace, so a workspace that cannot be
        # written to is no reason to refuse a read.
        requires=Requires(network=True),
        # Not idempotent: a page re-read next month is meant to show next
        # month's page, and claiming otherwise would licence caching it.
        read_only=True, destructive=False, idempotent=False, tier="L2",
    ))

    registry.register(Capability(
        id="signal_publish",
        # Publishing a number is not measuring one. Letting an act of publication ground
        # a claim would let the harness cite itself.
        evidence='',
        grounds=(),
        failures=(
            ErrorClass.RETRYABLE_MODIFIED,
            ErrorClass.CAPABILITY_UNAVAILABLE,
            ErrorClass.TERMINAL_PERMANENT,
        ),
        replay=Replay(
            tool='publish_signal',
            arg_map={'slug': 'slug', 'value_key': 'value_key', 'path': 'dataset_path'},
            replayable=True,
            reason='',
        ),
        examples=(
            {'slug': 'weekly-yield', 'value_key': 'yield_kg',
             'dataset_path': 'by_site.csv', 'project_id': 'p1'},
        ),
        use_when=(
            'A value this workspace already declared as a signal has a new version to '
            'record.'
        ),
        avoid_when=(
            'Never to establish a figure — it records one that data_transform or '
            'investigation_rank_signals already measured.'
        ),
        name="Publish a signal value",
        summary="Publish a figure from a produced file as the next version of a signal.",
        description=(
            "Reads the value at `value_key` out of the file this node was pointed at — a "
            "JSON object holding the key, or captured output containing a "
            "<<<LABRYNN_RESULT>>> block — and writes it as the next VERSION of a signal "
            "this workspace has already declared, through signals.py itself: same version "
            "numbering, same confidence bases (`agreement` / `interval` / `not_computed`, "
            "with null a real answer), same consumed-input lineage, same refusal to store a "
            "non-finite number. A signal in another workspace cannot be named. A signal "
            "whose current version was RETRACTED and whose schedule was stopped is refused: "
            "a withdrawal an unattended run undoes is not a withdrawal, so re-enabling it "
            "has to be a deliberate act."
        ),
        input_schema=schema_of(_signal_publish, {
            "slug": "Slug of a signal this workspace has declared.",
            "value_key": "Key holding the answer in the file this node "
                         "reads, e.g. 'r'.",
            "kind": "'number' (default) or 'text'. A numeric signal "
                    "refuses a non-number rather than stringifying it.",
            "dataset_path": "File the value is read from. Supplied by "
                            "the run — ${DATASET} or this node's own input.",
            "project_id": "Workspace that owns the signal. Supplied by the run.",
            "run_id": "Run this publish belongs to; recorded on the "
                      "value as producedByRun. Supplied by the run.",
        }),
        output_type="PublishedSignal",
        fn=_signal_publish,
        # NOT `dataset`. `probe_environment` tests the dataset argument with a
        # bare `Path(...).exists()`, which cannot resolve a workspace-relative
        # path — and a workspace-relative path is exactly what a promoted step
        # stores (`data/result.json`, no binding). So the gate reported "dataset
        # path does not exist: data/result.json" for a file that IS in the
        # workspace, and where a same-named file happened to sit in the engine
        # process's cwd it reported the WRONG one as present. The file this
        # capability reads is not the run's attached dataset anyway: it is what
        # the node upstream produced, and `_signal_publish` checks for it itself
        # after resolving it inside the project. One check, in the one place
        # that can resolve the path. `sandbox` is the honest requirement: it
        # needs a usable workspace to read out of.
        requires=Requires(sandbox=True),
        # Writes into the knowledge layer. Never destructive — a new version
        # supersedes, it does not delete — and never idempotent: each call is a
        # new version, which is exactly what a signal's history is for.
        read_only=False, destructive=False, idempotent=False, tier="L2",
    ))

    registry.register(Capability(
        id="knowledge_context",
        # Reads what the project already recorded. It restates evidence rather than
        # producing any, so it grounds nothing on its own.
        evidence='',
        grounds=(),
        failures=(),
        replay=Replay(tool='knowledge_context', arg_map={}, replayable=True, reason=''),
        examples=({'project_id': 'p1'},),
        use_when=(
            'A run needs what earlier runs in this project established before deciding what '
            'to do next.'
        ),
        avoid_when=(
            'Never as a substitute for re-measuring — a recalled figure is not a fresh one; '
            'dataset_profile re-reads the file.'
        ),
        name="Recall checked knowledge",
        summary="External claims fit to use as context, with their source count and age.",
        description=(
            "Returns claims read from the world that have survived checking, each "
            "labelled with how many INDEPENDENT sources carry it and when that was "
            "last verified, plus the claims being withheld and why. A claim here is "
            "NOT a measurement: it is something sources say, and the source count is "
            "part of the fact."
        ),
        input_schema=schema_of(_knowledge_context, {
            "project_id": "The workspace whose knowledge base to read.",
        }),
        output_type="KnowledgeContext",
        fn=_knowledge_context,
        # It reads rows and judges nothing, so it needs no model — which is also
        # what lets the execute-mode bench use it.
        requires=Requires(),
        read_only=True,
        destructive=False,
        idempotent=True,
        tier="L1",
    ))

    # ------------------------------------------------------------------
    # MILESTONE 2 — the four grounding tools, promoted.
    #
    # `replayable=True` is FOUR SEPARATE DECISIONS and each one is argued at
    # its own `reason`/comment. Three read a file and write nothing; the
    # fourth writes into the project's own data directory and is bounded by
    # the same containment `fetch_source` is. None of them needs a model.
    # ------------------------------------------------------------------
    registry.register(Capability(
        id="hypothesis_test",
        evidence='statistical_test',
        # NOT `superlative`: a test says whether two columns move together, it
        # does not rank anything, and letting it licence "the largest" is how a
        # p-value comes to support a sentence about an ordering nothing sorted.
        grounds=('numeric', 'relational'),
        failures=(ErrorClass.RETRYABLE_MODIFIED, ErrorClass.TERMINAL_PERMANENT),
        replay=Replay(
            tool='test_hypothesis',
            arg_map={'path': 'dataset_path', 'feature': 'feature', 'target': 'target',
                     'controls': 'controls', 'stratify_by': 'stratify_by'},
            # VETTED FOR UNATTENDED REPEAT EXECUTION: it opens one file, writes
            # nothing, holds no credential, and its cost is bounded by the
            # file's own width -- next month's wider export costs more rows,
            # not an unbounded run. This is the single highest-value entry in
            # the promotion: 380 calls in the corpus and dropped from every
            # pipeline until now.
            replayable=True,
            reason='',
        ),
        examples=(
            {'dataset_path': 'data/plots.csv', 'feature': 'shade_hours',
             'target': 'yield_kg'},
            {'dataset_path': 'data/plots.csv', 'feature': 'shade_hours',
             'target': 'yield_kg', 'controls': ['rainfall_mm']},
        ),
        use_when=(
            'A stated relationship between two named columns has to be measured rather '
            'than asserted, with the columns that could explain it held fixed.'
        ),
        avoid_when=(
            'Never to find out WHICH columns matter — that is '
            'investigation_rank_signals; this answers a question you already have.'
        ),
        name="Test a hypothesis",
        summary="Measure one feature against one target: adjusted, stratified or temporal.",
        description=(
            "Routes to the test the file demands and says which it ran. Ordered rows go "
            "to the temporal fit, which REFUSES a level regression between two integrated "
            "series and reports the first-differences fit instead -- on 200 pairs of "
            "independent random walks the naive test called 88% significant. `controls` "
            "holds columns fixed; `stratify_by` re-estimates inside every level and "
            "compares the signs, which is what makes a reversal a measured fact. With "
            "neither, it is the bivariate pearson/anova pair with its assumption "
            "diagnostics. Every figure is computed over the user's own rows. IT DOES NOT "
            "CHOOSE CONTROLS FOR YOU here: the live loop offers an adjusted reading from "
            "a screen that excludes columns derived earlier in the same run, and a "
            "pipeline has no earlier run to read, so a replay reports the analysis it was "
            "given and no second opinion."
        ),
        input_schema=schema_of(_hypothesis_test, {
            "dataset_path": "Absolute path to the dataset file.",
            "feature": "Column whose effect is under test.",
            "target": "Column the effect is on.",
            "controls": "Columns to hold fixed. Omit for the crude estimate.",
            "stratify_by": "Re-estimate inside each level of this column and compare signs.",
        }),
        output_type="HypothesisTest",
        fn=_hypothesis_test,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="leakage_screen",
        evidence='statistical_test',
        # A quarantine verdict is a statement about how two columns stand to
        # each other -- "this restates the target" -- and nothing else.
        grounds=('relational',),
        failures=(),
        replay=Replay(
            tool='screen_leakage',
            arg_map={'path': 'dataset_path', 'target': 'target'},
            # THE ONE THE FIELD RUN LOST. Measured: dropped from 2 of 2
            # pipelines promoted in a cycle, so every replay skipped the
            # leakage screen the live run ran and reported `complete`. Reads
            # one file, writes nothing, and re-uses the cached verdict when the
            # bytes have not changed.
            replayable=True,
            reason='',
        ),
        examples=(
            {'dataset_path': 'data/plots.csv'},
            {'dataset_path': 'data/plots.csv', 'target': 'yield_kg'},
        ),
        use_when=(
            'Before any column is reported as a driver of the target, so a restatement of '
            'the target cannot be the finding.'
        ),
        avoid_when=(
            'Never as the ranking itself — it quarantines, it does not order; '
            'investigation_rank_signals ranks what survives.'
        ),
        name="Screen for target leakage",
        # WORDED AGAINST THE SHORTLISTER, and this is not cosmetic. `search`
        # is token overlap weighted 2x on the summary, so a summary carrying
        # common words ("the", "columns") outranks a capability whose NAME is
        # the query. Measured: this line, first written as "Quarantine columns
        # that restate ... the target", pushed `dataset_profile` out of the top
        # three for "profile the dataset columns". A summary is an affordance,
        # not a caption, and one capability's prose is allowed to make another
        # unfindable.
        summary="Quarantine any field that restates, encodes or post-dates a target.",
        description=(
            "An engine that ranks features by measured association surfaces a leaked "
            "column every single time, and the result is the most dangerous output this "
            "system can emit: a real, reproducible, spectacular, worthless number. This "
            "flags constants, row identifiers, near-perfect restatements of the target "
            "and name-pattern hints, each with its own severity -- quarantined columns "
            "are SURFACED, never silently dropped, because the leak is usually the most "
            "useful thing found. Re-uses the file's cached screen when the target is the "
            "one already screened; a different target gets a fresh read."
        ),
        input_schema=schema_of(_leakage_screen, {
            "dataset_path": "Absolute path to the dataset file.",
            "target": "The outcome column. Omit to screen against the file's own "
                      "target candidate.",
        }),
        output_type="LeakageScreen",
        fn=_leakage_screen,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L1",
    ))

    registry.register(Capability(
        id="precedence_test",
        evidence='statistical_test',
        # `temporal` is the one this adds that no other capability could: it is
        # the only registered measurement whose subject is order in time.
        grounds=('numeric', 'relational', 'temporal'),
        failures=(ErrorClass.RETRYABLE_MODIFIED,),
        replay=Replay(
            tool='test_precedence',
            arg_map={'path': 'dataset_path', 'feature': 'feature', 'target': 'target',
                     'controls': 'controls', 'order_by': 'order_by', 'max_lag': 'max_lag'},
            # Reads one file, writes nothing, and `max_lag` bounds the work
            # explicitly -- a wider file next month cannot turn a scheduled run
            # into an unbounded one.
            replayable=True,
            reason='',
        ),
        examples=(
            {'dataset_path': 'data/uplinks.csv', 'feature': 'link_flaps',
             'target': 'errors_per_hour'},
            {'dataset_path': 'data/uplinks.csv', 'feature': 'link_flaps',
             'target': 'errors_per_hour', 'order_by': 'sampled_at', 'max_lag': 6},
        ),
        use_when=(
            'The question is about ORDER — whether one column moves before another, or '
            'merely reflects it.'
        ),
        avoid_when=(
            'Never on rows with no clock: it refuses rather than answering, and '
            'hypothesis_test is the cross-sectional question.'
        ),
        name="Test precedence",
        summary="Does one column move before another? Cross-correlation plus nested F tests.",
        description=(
            "Orders the rows, profiles the cross-correlation across lags and runs the "
            "nested F tests, and reports a direction: PRECEDES, REFLECTS, SIMULTANEOUS or "
            "ASSUMPTION_VIOLATED. REFLECTS is the reason this exists -- an engine that can "
            "only report discoveries is a correlation printer with manners. It REFUSES a "
            "file whose rows carry no clock rather than reading the order they happen to "
            "sit in as time. Precedence is not causation and the output says so: it is "
            "timing, and the experiment that would earn a causal claim is a separate "
            "thing to state."
        ),
        input_schema=schema_of(_precedence_test, {
            "dataset_path": "Absolute path to the dataset file.",
            "feature": "Column that may move first.",
            "target": "Column that may follow.",
            "controls": "Columns to hold fixed in the nested fits.",
            "order_by": "Time column ordering the rows. Omit to use the file's own clock.",
            "max_lag": "How many lags to profile. Defaults to 12.",
        }),
        output_type="PrecedenceTest",
        fn=_precedence_test,
        requires=Requires(dataset=True),
        read_only=True, destructive=False, idempotent=True, tier="L2",
    ))

    registry.register(Capability(
        id="page_open",
        evidence='external_source',
        grounds=('numeric', 'entity'),
        failures=(ErrorClass.TERMINAL_PERMANENT,),
        replay=Replay(
            tool='open_page',
            arg_map={'url': 'url'},
            # The one of the four that WRITES, so the vetting is the one that
            # matters. It writes only into the project's own data directory,
            # through the same containment `fetch_source` uses; it carries no
            # credential, because there is no argument here that could hold
            # one; and a table it writes is verified through the profiler
            # before it is kept, so a schedule cannot accumulate HTML it
            # mistook for rows. Same standing as `fetch_source`, which is
            # already replayable and is its sibling in `_ACQUIRING_TOOLS`.
            replayable=True,
            reason='',
        ),
        examples=({'url': 'https://example.org/statistics', 'project_id': 'p1'},),
        use_when=(
            'The address is a PAGE rather than a file, and what is on it has to be '
            'established before anything is downloaded.'
        ),
        avoid_when=(
            'Never when the URL is already the file — source_fetch downloads and verifies '
            'it in one step.'
        ),
        name="Open a page",
        summary="Report what data is on a page, and write out a table that is only HTML.",
        description=(
            "Opens the page and reports the data on it as candidates -- each with its "
            "url, title, why it looks like data, whether it is reachable, its size and "
            "content type -- WITHOUT downloading anything. A table that exists only as "
            "HTML is written into the project and verified through the profiler, and "
            "comes back with the path it was written to; a candidate that failed "
            "verification reports no path, because naming a path nothing is at is worse "
            "than naming none. `note` is load-bearing: gated, robots-refused and errored "
            "are three different facts and only one of them means there is no data here. "
            "Concluding 'the page is empty' from an empty candidate list without reading "
            "the note is how a 403 becomes a finding. If the note says no data files were "
            "found and the page is a dashboard or a dataset listing, open it again with "
            "render=true: a page whose rows arrive by XHR serves real text, so nothing "
            "about the text it served can tell you the rows are missing."
        ),
        input_schema=schema_of(_page_open, {
            "url": "The exact URL of the page to open.",
            "project_id": "Project whose data/ directory receives any table written "
                          "out of the page. Supplied by the run.",
            "render": "Open it in a real browser instead of a plain fetch. Costs a "
                      "browser launch, so ask for it when a plain read of a page that "
                      "should list data came back with none.",
        }),
        output_type="OpenedPage",
        fn=_page_open,
        # `sandbox` for the writable-workspace half, exactly as `source_fetch`
        # declares it, and NOT `dataset`: this runs before there is one.
        requires=Requires(sandbox=True, network=True),
        # Not idempotent: a page re-opened next month is meant to show next
        # month's page, and claiming otherwise would licence caching it.
        read_only=False, destructive=False, idempotent=False, tier="L2",
    ))


    return registry


REGISTRY = register_builtins(CapabilityRegistry())


def get_registry() -> CapabilityRegistry:
    """The process-wide registry. One instance; tests may build their own."""
    return REGISTRY
