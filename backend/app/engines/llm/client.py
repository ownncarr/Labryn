"""The single choke point through which Labrynn talks to any model.

Design constraints this file implements, in priority order:

1. NOTHING HERE IS A PREREQUISITE. `complete()` always returns a typed
   CompletionResult. With no provider configured it returns
   source="unavailable", ok=False, text=None, data=None. It never returns
   plausible-looking content, and it never raises at the caller.

2. THE CALLER IS TOLD WHAT ACTUALLY HAPPENED. `source`, `strategy`, `degraded`,
   `reason`, `usage.measured` and `stripped_constraints` are all on the result.
   A layer that hides which structured-output strategy ran, or that reports an
   estimate as a count, is how fabrication gets laundered into a finding.

3. NO PROVIDER NAMES IN BUSINESS LOGIC. Provider differences live in the two
   adapter tables at the bottom of this section and nowhere else. `provider_extra`
   is the documented escape hatch: it is merged last into the call kwargs and is
   explicitly unportable, so callers never have to bypass this layer.

Structured-output tier ladder (the tier that ran is reported as `strategy`):
    1 native_schema  - provider-native constrained decoding
    2 forced_tool    - single tool call, tool_choice pinned
    3 json_mode      - json_object + validate
    4 prompt_extract - schema in the prompt + tolerant extraction + validate
    5 (no tier left) - unavailable, degraded=True; the CALLER runs its
                       deterministic path, because only the caller knows what
                       the honest non-LLM answer is.
"""
from __future__ import annotations

from contextlib import contextmanager
import contextvars
import json as _json

import json
import logging
import queue
import re
import signal
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Union

from app.engines.llm.budget import (
    LEDGER,
    Budget,
    TokenLedger,
    TokenUsage,
    estimate_tokens,
    usage_from_message,
)
from app.engines.llm.capabilities import (
    ModelCapabilities,
    capabilities_for,
    record_prompt_accepted,
    record_prompt_rejected,
    record_supported,
    record_unsupported,
)
from app.engines.llm.schema import (
    extract_json,
    last_resort_fill,
    null_stripped,
    restore_unique_discriminator,
    to_wire_schema,
    unwrap_single_key,
    validate,
)

logger = logging.getLogger("labrynn.llm.client")

TOOL_NAME = "labrynn_result"

#: How many times a reply carrying NOTHING is simply asked again.
#:
#: Not a repair: there is no constraint to re-state to a model that emitted no
#: content and no tool call. See the retry site for the measured case.
_EMPTY_REPLY_RETRIES = 2

#: How the reasoning budget is tightened across successive empty replies.
#:
#: GRADUATED, and it has to be. Jumping straight to "low" was MEASURED on
#: DABstep 1681: the model emitted (good) and then immediately answered "Not
#: Applicable" (worse than the failure it replaced), because with reasoning
#: gutted it never worked out that the merchant file joins to the fee file. Zero
#: steps, where the un-escalated run had managed six.
#:
#: "medium" first: enough less thinking to force an answer out, enough left to
#: reach one. "low" only if the model is STILL silent, where the alternative is
#: no reply at all and a shallow answer is strictly better than none.
_REASONING_LADDER = ("medium", "low")


# ---------------------------------------------------------------------------
# Cache-aware prompt assembly
# ---------------------------------------------------------------------------
# THE RULE, and why it is a type rather than a convention:
#   Providers cache a prompt PREFIX. Anything that changes invalidates the cache
#   from that point on, and you still pay the ~1.25x write premium for the miss.
#   So: everything stable (identity, instructions, tool/schema text, project
#   context) goes in `stable`, in a fixed order, and everything that changes per
#   call goes in `volatile`, last. A single "current time" or run id in the
#   stable block costs every cache hit for the whole run.
#   `stable_fingerprint()` exists so a test can assert two requests that differ
#   only in the user turn serialise to a byte-identical prefix.
_VOLATILE_MARKERS = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}"          # ISO timestamps
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}\b"  # uuids
    r"|\brun[_-]?id\b",
    re.IGNORECASE,
)


class Section(str):
    """A prompt block that knows which budget category it belongs to.

    The label exists so the context panel can report where the window went
    WITHOUT a second enumeration of what a prompt contains. That second
    enumeration is the recurring defect in this codebase: a `CATEGORIES` table
    listing "history, workspace, rules, ..." kept beside an assembler that
    actually emits a different set drifts the moment either side gains a block,
    and the drift is invisible because both halves keep working. Here the label
    travels WITH the text, so a block that exists is a block that is counted.

    A `str` SUBCLASS rather than a wrapper, and that is the whole design. Every
    existing caller does `"\\n".join(blocks)`, `len(block)`, `block[:80]`,
    `re.search(..., block)` — a wrapper breaks all of them and forces an
    unwrapping call at each site, which is a new way for the rendered prompt to
    diverge from the measured one. Subclassing means the text IS the string:
    rendering is byte-identical, every existing caller is untouched, and a
    plain `str` block stays legal and simply reports as `UNLABELLED`.

    An unlabelled kilobyte in the window is exactly the signal a reviewer
    wants — a block nobody has decided the cost of.
    """

    __slots__ = ("label",)

    def __new__(cls, label: str, text: str) -> "Section":
        obj = super().__new__(cls, text)
        obj.label = label
        return obj

    def __repr__(self) -> str:
        return f"Section({self.label!r}, {str.__repr__(self)[:40]}…)"


#: What a block with no label is reported as. Deliberately loud.
UNLABELLED = "unlabelled"

Block = Union[str, Section]


def _text(block: Block) -> str:
    return str(block)


def _label(block: Block) -> str:
    return getattr(block, "label", UNLABELLED)


@dataclass
class PromptPlan:
    """Append-only prompt: stable prefix first, volatile content last.

    Blocks may be plain strings or `Section`s. Rendering is identical; the only
    difference is that a Section can be accounted for by name.
    """

    stable: list[Block] = field(default_factory=list)
    volatile: list[Block] = field(default_factory=list)

    def with_stable(self, *blocks: Block) -> "PromptPlan":
        return PromptPlan(stable=[*self.stable, *[b for b in blocks if b]], volatile=list(self.volatile))

    def with_volatile(self, *blocks: Block) -> "PromptPlan":
        return PromptPlan(stable=list(self.stable), volatile=[*self.volatile, *[b for b in blocks if b]])

    def stable_text(self) -> str:
        return "\n\n".join(_text(b) for b in self.stable)

    def volatile_text(self) -> str:
        return "\n\n".join(_text(b) for b in self.volatile)

    def stable_fingerprint(self) -> str:
        import hashlib

        return hashlib.sha256(self.stable_text().encode("utf-8")).hexdigest()[:16]

    def full_text(self) -> str:
        return (self.stable_text() + "\n\n" + self.volatile_text()).strip()

    def parts(self) -> list[tuple[str, str, str]]:
        """Every block as (zone, label, text). The one source for accounting.

        Zone is "stable" or "volatile" because those cost differently: a stable
        block is paid once and then cached, a volatile block is paid in full on
        every turn. A usage report that adds them together hides the only lever
        anyone has.
        """
        return (
            [("stable", _label(b), _text(b)) for b in self.stable]
            + [("volatile", _label(b), _text(b)) for b in self.volatile]
        )

    def warnings(self) -> list[str]:
        """Flag volatile-looking content sitting in the cacheable prefix."""
        hits = [_text(b)[:80] for b in self.stable if _VOLATILE_MARKERS.search(_text(b))]
        return [
            "cache: stable prefix contains volatile-looking content "
            "(timestamp/uuid/run id); it will miss the prompt cache: " + h
            for h in hits
        ]

    def messages(self) -> list[Any]:
        from langchain_core.messages import HumanMessage, SystemMessage

        out: list[Any] = []
        if self.stable:
            out.append(SystemMessage(content=self.stable_text()))
        out.append(HumanMessage(content=self.volatile_text() or self.stable_text()))
        return out


PromptLike = Union[str, PromptPlan]


def _as_plan(prompt: PromptLike) -> PromptPlan:
    return prompt if isinstance(prompt, PromptPlan) else PromptPlan(volatile=[str(prompt)])


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------
@dataclass
class CompletionResult:
    """What the layer returns. Always. `ok` is the only thing worth branching on.

    source:
      "model"        - a configured provider produced this
      "unavailable"  - nothing was produced; caller must run its own path
    There is deliberately no "mock" source that carries content: the mock model
    emits self-identifying placeholders, and passing those on as a completion is
    exactly the fabrication this product cannot ship.

    `kind` is WHY, as a value rather than as a sentence. Nine distinct causes
    used to return this same `ok=False, source="unavailable"` shape differing
    only in PROSE, so the consumer -- `agent_loop.classify_stop` -- was a chain
    of `if "budget refused" in text:`, and two of the nine ("model refused: ..."
    and "provider call failed: ...") fell through together: a model ANSWERING NO
    was reported identically to a dropped TCP connection. The taxonomy was
    already being computed one layer down, in `_CallError.kind`; it was thrown
    away at the boundary.

    Empty on a successful result -- there is no cause to name. On a failure it
    is one of:
      "budget"      the ledger refused the call before anything was spent
      "no_provider" nothing is configured
      "auth"        the provider rejected the KEY
      "capability"  the provider rejected the FEATURE (the ladder ran out)
      "context"     the PROMPT was too long -- see `_CONTEXT_ERRORS`
      "rate_limit"  a 429 -- a wait, not a fault
      "transport"   a call failed at the wire
      "unreachable" the circuit breaker is open
      "refusal"     the model replied, and the reply was a refusal
      "truncated"   cut at the output cap and the continuation did not finish it
      "local"       binding our own arguments failed; never left this process
      "timeout"     this one model decision exceeded its total wall-clock budget
    """

    ok: bool
    source: str
    kind: str = ""
    strategy: str = "none"
    text: Optional[str] = None
    data: Optional[Any] = None
    degraded: bool = False
    reason: str = ""
    provider: str = "none"
    model: Optional[str] = None
    usage: TokenUsage = field(default_factory=TokenUsage)
    attempts: int = 0
    stripped_constraints: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    capabilities: dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self.ok

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "source": self.source,
            "kind": self.kind,
            "strategy": self.strategy,
            "text": self.text,
            "data": self.data,
            "degraded": self.degraded,
            "reason": self.reason,
            "provider": self.provider,
            "model": self.model,
            "usage": self.usage.as_dict(),
            "attempts": self.attempts,
            "stripped_constraints": self.stripped_constraints,
            "notes": self.notes,
        }


def unavailable(reason: str, **kw: Any) -> CompletionResult:
    """The honest empty result. No text, no data, no invented anything."""
    return CompletionResult(ok=False, source="unavailable", degraded=True, reason=reason, **kw)


# ---------------------------------------------------------------------------
# Provider adapters. The ONLY place a provider name appears.
# ---------------------------------------------------------------------------
def _openai_native(wire: dict[str, Any]) -> dict[str, Any]:
    """OpenAI strict mode, and it does its OWN strict shaping.

    `strict: true` requires a closed object with every key in `required`. That
    shaping used to happen in `to_wire_schema` for every provider, which cost
    every other provider 41 empty fields per call (2,547 output tokens against
    48, measured). It belongs here, in the adapter, which this file's own
    header calls the only place a provider name appears.
    """
    from app.engines.llm.schema import to_wire_schema

    strict_wire, _ = to_wire_schema(wire, strict=True)
    return {
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": TOOL_NAME, "schema": strict_wire, "strict": True},
        }
    }


def _anthropic_native(wire: dict[str, Any]) -> dict[str, Any]:
    # output_config.format, not the superseded output_format; the
    # structured-outputs beta header is no longer required.
    return {"output_config": {"format": {"type": "json_schema", "schema": wire}}}


def _google_native(wire: dict[str, Any]) -> dict[str, Any]:
    """Gemini's own structured output: a mime type plus the schema.

    google was simply MISSING from the table below, and the table is what
    `_strategy_ladder` tests with `provider in _NATIVE_SCHEMA` -- so
    `native_schema` never entered the ladder for it whatever its capabilities
    said, and every call fell to `forced_tool` and then `prompt_extract`.
    Measured: 4 provider calls and ~30k input tokens for ONE decision.

    No strict flag: Gemini accepts a real `required` list and omits what it does
    not need, which is the whole saving (48 output tokens against 2,547).
    """
    return {"response_mime_type": "application/json", "response_schema": wire}


_NATIVE_SCHEMA: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "openai": _openai_native,
    "anthropic": _anthropic_native,
    "google": _google_native,
}

#: Providers whose native schema mode demands OpenAI-style strict shaping.
#: Everything else gets its `required` list left alone -- see `to_wire_schema`
#: for what that is worth in output tokens.
_STRICT_NATIVE = frozenset({"openai"})

_JSON_MODE: dict[str, dict[str, Any]] = {
    "openai": {"response_format": {"type": "json_object"}},
}

# Substrings that mean "the provider refused this FEATURE", as opposed to a
# transport blip. A feature rejection must demote the capability and step down a
# tier; retrying it is three billed copies of the same 400.
_CAPABILITY_ERRORS = (
    "response_format", "json_schema", "output_config", "output_format",
    "not supported", "unsupported", "unrecognized", "unexpected keyword",
    "invalid_request_error", "does not support", "unknown parameter",
    "tool_choice", "tools are not",
    # LISTED EXPLICITLY THOUGH `tool_choice` ABOVE ALREADY MATCHES IT, because
    # `test_the_two_markers_agree` requires every `_NOT_ABOUT_THE_MODEL` marker
    # to appear here verbatim — and the invariant it protects is real: an
    # exemption suppresses the demotion, so a marker the ladder does not
    # recognise would suppress the demotion AND fail to step down, leaving the
    # call dead with nothing learned. Matching is unchanged (anything matching
    # the longer string already matched the shorter); what changes is that the
    # pair stays checkable.
    "tool_choice parameter",
    # The provider REJECTED THE WHOLE RESPONSE because the model called a tool
    # that was not in `request.tools`. Under `forced_tool` exactly one tool is
    # offered, and some providers (measured: Groq, via OpenRouter, on
    # gpt-oss-20b) validate strictly and fail the call rather than hand back
    # what the model said. Others return it and `_unwrap_channel` reads the
    # name out of the envelope, which is why this only appears on some routes.
    #
    # MEASURED, BLADE `reading`, twice in a row and at step 0 and step 1:
    #   "Upstream error from Groq: Tool call validation failed: ... attempted
    #    to call tool 'read_file' which was not in request.tools"
    # The run died with nothing measured, having spent one call.
    #
    # It belongs here so the ladder STEPS DOWN to `prompt_extract`, which sends
    # no tools at all and therefore cannot trip this validation. It must NOT
    # demote `supports_tools` -- see `_NOT_ABOUT_THE_MODEL` in `_demote`.
    "was not in request.tools", "tool call validation failed",
    "tool choice is required", "did not call a tool",
)

#: Rejections that are about THIS CALL, never about what the model can do.
#:
#: A provider refusing a response over the TOOL PROTOCOL -- the model named a
#: tool that was not offered, or returned prose when `tool_choice` was pinned --
#: is evidence about that one response. Demoting on it would write
#: `supports_tools: false` into `llm_observed_capabilities.json` for the life of
#: the workspace, which is precisely the poisoning that removed `forced_tool`
#: from gpt-oss-20b's ladder for hours and made unconstrained generation look
#: like a model limitation.
#:
#: THE FAMILY, NOT ONE MEMBER OF IT. The first version of this listed the two
#: substrings from the one error that had been seen, and the sibling took out a
#: whole batch: 12 of the first 15 runs of a 62-run sample died on
#:
#:     Upstream error from Groq: Tool choice is required, but model did not
#:     call a tool
#:
#: which is the same fact from the other side -- pinned tool, no tool call --
#: and matched nothing. A ledger built on that sample would have described
#: Groq's tool protocol and been read as a report about Labrynn.
#: A FOURTH MEMBER OF THE SAME FAMILY, measured FIELD_13 2026-10-05 and found
#: the same way as the Groq one above — by a sibling losing a batch of runs to
#: it. Alibaba's OpenRouter endpoint rejects the REQUEST SHAPE:
#:
#:     400 ... "invalid_parameter_error" ... "The tool_choice parameter ..."
#:
#: which is a statement about a parameter this caller sent, not about whether
#: the model can use tools. It demoted `supports_tools`, and because
#: `record_supported` never re-promotes what `record_unsupported` wrote, the
#: run then continued WITH NO TOOLS, persisted zero steps, and EXITED
#: REPORTING SUCCESS in 22-25 seconds. Three of six 8B cells in that matrix are
#: empty for this reason and were reported unmeasured; the harness had called
#: them complete.
#:
#: That last part is why this is worth more than one substring: the failure
#: mode is not "the model is weak", it is "the harness quietly removed the
#: model's hands and scored the result". The 8B has been unmeasured across four
#: separate attempts this week and a 429 was blamed each time.
_NOT_ABOUT_THE_MODEL = (
    "was not in request.tools", "tool call validation failed",
    "tool choice is required", "did not call a tool",
    "tool_choice parameter",
)

#: THE PROMPT WAS TOO LONG. A transient fact about ONE REQUEST, and the same
#: model answers the same request with less text in it.
#:
#: This tuple exists because `invalid_request_error` is in `_CAPABILITY_ERRORS`
#: (it has to be: it is also how a provider says "unsupported parameter") and
#: OpenAI and OpenRouter return exactly that `type` for
#: `context_length_exceeded`. So an oversized prompt read as "the provider
#: refused this FEATURE": it demoted `supports_response_schema`, stepped down
#: the ladder, overflowed again, demoted `supports_tools`, then
#: `supports_json_mode`. `record_supported` refuses to ever re-promote what
#: `record_unsupported` wrote, so ONE long prompt stripped three capabilities
#: off a model for the life of the workspace, invisibly, and
#: `ModelCapabilities.max_input_tokens` is documented informational so nothing
#: pre-empts it.
#:
#: THE FAMILY, NOT ONE MEMBER OF IT -- see `_NOT_ABOUT_THE_MODEL` above for what
#: listing only the wording that had been seen cost last time. The wordings,
#: with where each was read:
#:   openai / vLLM / azure  "This model's maximum context length is 8192 tokens.
#:                          However, you requested 10000 tokens", code
#:                          `context_length_exceeded`, type
#:                          `invalid_request_error`
#:   openrouter             "This endpoint's maximum context length is 200000
#:                          tokens. However, you requested about 210000 tokens"
#:   anthropic              "prompt is too long: 205331 tokens > 200000 maximum",
#:                          type `invalid_request_error`
#:   google                 "The input token count (1236488) exceeds the maximum
#:                          number of tokens allowed (1048576)."
#:   azure / gateways       "...exceeds the model's maximum context length.
#:                          Please reduce the length of the messages or
#:                          functions."
#:   mistral                "Too many tokens in prompt"
_CONTEXT_ERRORS = (
    "context_length_exceeded", "context length exceeded",
    "maximum context length", "maximum context size",
    "prompt is too long", "input is too long", "too many tokens",
    "exceeds the maximum number of tokens", "input token count",
    "exceed context limit", "reduce the length of",
    "string_above_max_length",
)

#: A 429. Also a wait rather than a fault, and also not evidence about the
#: model. It used to classify as `transport`, which counts toward
#: `_BREAKER_THRESHOLD` -- so three rate-limited calls took the provider out for
#: `_BREAKER_COOLDOWN_SEC` on top of the wait the provider had already asked
#: for, and the run was told the provider was unreachable.
_RATE_LIMIT_ERRORS = (
    "rate_limit_exceeded", "rate limit", "ratelimiterror", "too many requests",
    "error code: 429", "status_code: 429", "status code: 429", "http 429",
    "resource_exhausted", "resource has been exhausted",
    "quota exceeded", "overloaded_error",
)
#: Substrings that mean "the provider rejected the KEY". Checked BEFORE
#: _CAPABILITY_ERRORS, and that ordering is the fix: OpenAI returns
#: `invalid_request_error` for an auth failure too, so a wrong API key matched
#: "the provider refused this feature", walked the whole strategy ladder, and
#: came back as "structured output failed on every available strategy — try a
#: different model". Two different facts needing two different user actions, and
#: the wrong one was reported. Worse, each rung of that ladder DEMOTED a
#: capability, so a transient 401 durably wrote `supports_tools: false` into
#: llm_observed_capabilities.json and the model stayed marked incapable after
#: the key was fixed.
_AUTH_ERRORS = (
    "error code: 401", "status_code: 401", "status code: 401",
    "invalid_api_key", "invalid api key", "api key not valid",
    "incorrect api key", "api_key_invalid", "no api key provided",
    "authentication_error", "authentication failed", "invalid x-api-key",
    "unauthenticated",
)
#: Auth markers that are ALSO how a provider phrases a refusal about a FEATURE.
#: Measured shape: `403 - Unauthorized: model does not support tools` is a
#: capability rejection; reading it as auth aborted the call at the first rung
#: and told the operator to replace a key that works. Safe direction, wrong
#: remediation, and no lower rung was ever tried.
#:
#: So a broad marker means auth only when nothing in the same message names a
#: feature. `invalid_request_error` is deliberately NOT a feature phrase --
#: OpenAI returns it for a bad key, which is the ordering bug `_AUTH_ERRORS`
#: exists to fix.
_AUTH_ERRORS_BROAD = ("unauthorized", "permission_denied", "permission denied")
_FEATURE_PHRASES = (
    "does not support", "not supported", "unsupported", "response_format",
    "json_schema", "tool_choice", "tools are not", "was not in request.tools",
    "tool call validation failed", "did not call a tool",
)

_REFUSAL_MARKERS = ("refusal", "i cannot", "i can't help")


# ---------------------------------------------------------------------------
# Circuit breaker, per (provider, model)
# ---------------------------------------------------------------------------
_BREAKER: dict[tuple[str, Optional[str]], dict[str, float]] = {}
_BREAKER_THRESHOLD = 3
_BREAKER_COOLDOWN_SEC = 60.0


def breaker_state(provider: str, model: Optional[str]) -> dict[str, float]:
    return _BREAKER.setdefault((provider, model), {"failures": 0.0, "open_until": 0.0})


def reset_breaker() -> None:
    _BREAKER.clear()


def _breaker_is_open(provider: str, model: Optional[str]) -> bool:
    return breaker_state(provider, model)["open_until"] > time.time()


def _breaker_record(provider: str, model: Optional[str], failed: bool) -> None:
    state = breaker_state(provider, model)
    if not failed:
        state["failures"] = 0.0
        state["open_until"] = 0.0
        return
    state["failures"] += 1
    if state["failures"] >= _BREAKER_THRESHOLD:
        state["open_until"] = time.time() + _BREAKER_COOLDOWN_SEC


# ---------------------------------------------------------------------------
# The client
# ---------------------------------------------------------------------------
def _record_window_observation(result: "CompletionResult", prompt: PromptLike) -> None:
    """Write down what the provider just did with a prompt of THIS SIZE.

    THE WHOLE OPENING IS THAT THIS LINE WAS MISSING. `_CONTEXT_ERRORS` has
    recognised six providers' wordings for "your prompt is too long" for a long
    time and `_is_context_error` turns them into `kind="context"`; nothing
    recorded the size that was refused, so every run started from the same
    number that produced the refusal.

    ONLY TWO OUTCOMES ARE EVIDENCE ABOUT A WINDOW:
      * `kind == "context"`    the provider refused this SIZE -> upper bound.
      * `ok` and source=model  a prompt of this size went through -> lower bound.
    A budget refusal, an auth failure, a capability rejection, a 429, a
    transport fault, a breaker trip, a timeout and a model REFUSAL all say
    nothing whatever about how much room there is, and none of them is recorded.

    THE SIZE IS OUR OWN ESTIMATE, AND BOTH OF ITS ERRORS LAND ON THE SAFE SIDE.
    It is `estimate_tokens(plan.full_text())` over the prompt as the CALLER
    passed it, which omits the JSON-schema envelope `_complete` appends, so it
    UNDER-counts. Under-counting a refusal makes the ceiling lower: more
    conservative. Under-counting a success makes the floor lower: also more
    conservative. There is no version of this estimate being wrong that invents
    room the endpoint does not have.

    On a success the provider's own `usage.input_tokens` is more exact, so it is
    used -- but only via `min()`, because `usage` is SUMMED across repairs,
    continuations and the rerouted retry, and a three-attempt success would
    otherwise report a prompt three times the size of the one that actually fit
    and raise the window above the truth.

    NOT PARSING THE NUMBER OUT OF THE PROVIDER'S PROSE. Four of the six wordings
    state the real limit ("maximum context length is 8192 tokens"). Reading it
    would converge in one step instead of two, and it would be a second
    per-provider wording table to keep correct in a file that has already paid
    twice for one. ponytail: estimate-only; parse the stated limit if refusals
    are ever measured to cost more than the table costs.
    """
    kind = str(getattr(result, "kind", "") or "")
    accepted = bool(result.ok) and str(result.source or "") == "model"
    if kind != "context" and not accepted:
        return
    provider = str(getattr(result, "provider", "") or "none")
    if provider in ("none", "mock"):
        return
    tokens = estimate_tokens(_as_plan(prompt).full_text())
    if tokens <= 0:
        return
    if kind == "context":
        record_prompt_rejected(provider, result.model, tokens)
        return
    usage = getattr(result, "usage", None)
    measured = int(getattr(usage, "input_tokens", 0) or 0)
    if getattr(usage, "measured", False) and measured > 0:
        tokens = min(tokens, measured)
    record_prompt_accepted(provider, result.model, tokens)


class LabrynnLLM:
    """Provider-agnostic client. One instance per logical scope (a run)."""

    def __init__(
        self,
        *,
        scope: str = "default",
        model: Optional[str] = None,
        temperature: float = 0.2,
        max_transport_retries: int = 1,
        repair_attempts: int = 1,
        ledger: Optional[TokenLedger] = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        # THE LEDGER KEY IS A STRING, AND NOTHING USED TO SAY SO IN CODE.
        #
        # The signature above says `scope: str` and the class docstring says
        # "one instance per logical scope"; neither is enforced at runtime, and
        # `TokenLedger` keys a plain dict, which accepts any hashable. MEASURED
        # on `moonshot.py`: `LabrynnLLM(scope=turn_scope("moonshot"))` — the
        # context manager CALLED but never entered — put a live
        # `_GeneratorContextManager` in that dict. The generator never ran, so
        # `turn_scope`'s `finally: LEDGER.reset(key)` never ran either, and
        # every call minted an orphan bucket that lived for the process. The
        # label never reached a usage panel, and a leak check that greps the key
        # for its label cannot see it, because `"moonshot" in <object>` is not a
        # match — it is a TypeError swallowed by the check.
        #
        # STRUCTURE, NOT ADVICE. That is this repository's own measured lesson
        # (`harness beats advice`): the prose was correct and three call sites in
        # two files did not follow it. A type that refuses the mistake is the
        # only version of this rule that cannot be ignored, and it costs one
        # isinstance at construction — not per call.
        #
        # A FIXED STRING IS STILL LEGAL, and must be: run-scoped work keys on
        # `"<project_id>/<run_id>"` on purpose, where a cumulative ceiling is
        # exactly the point. What this refuses is a non-string, which is never
        # anything but a bug.
        if not isinstance(scope, str):
            raise TypeError(
                f"scope must be a str; got {type(scope).__name__}. "
                "turn_scope() is a context manager -- use "
                "`with turn_scope(label) as scope:`."
            )
        self.scope = scope
        self.model_name = model
        self.temperature = temperature
        # Bounded on purpose: an uncapped repair loop is the classic way a token
        # budget disappears, since every repair is a full billed call.
        self.max_transport_retries = max(0, max_transport_retries)
        self.repair_attempts = max(0, repair_attempts)
        self.ledger = ledger or LEDGER
        self._sleep = sleep

    # -- resolution ---------------------------------------------------------
    def _resolve(self) -> tuple[Optional[Any], dict[str, Any]]:
        """Return (llm, active). llm is None when there is no real provider."""
        from app.engines.llm_factory import (
            NoModelAvailableError,
            describe_active_model,
            get_llm,
        )

        try:
            llm = get_llm(self.model_name, temperature=self.temperature)
        except NoModelAvailableError as e:
            return None, {"provider": "none", "model": None, "is_mock": True, "reason": str(e)}
        active = describe_active_model()
        if active.get("is_mock"):
            # The mock emits self-identifying placeholders. Those are useful as a
            # signal and worthless as content, so they stop here.
            return None, active
        return llm, active

    def capabilities(self) -> ModelCapabilities:
        _, active = self._resolve()
        return capabilities_for(str(active.get("provider") or "none"), active.get("model"))

    # -- the one public entry point ----------------------------------------
    def complete(
        self,
        prompt: PromptLike,
        *,
        schema: Optional[Any] = None,
        budget: Optional[Budget] = None,
        provider_extra: Optional[dict[str, Any]] = None,
    ) -> CompletionResult:
        """Run one completion and RECORD whether a model actually answered it.

        Wraps `_complete` rather than adding a line to each of its returns:
        the status surface must describe every path out of here, and a per-
        return recording is one refactor away from missing the path that
        matters. What the product needs to display is not which client object
        was constructed — that succeeds on a revoked key — but whether the
        answer on screen came from a model.
        """
        from app.engines.llm_factory import record_turn

        timeout = _model_decision_timeout_seconds()

        def attempt() -> CompletionResult:
            return _call_with_result_timeout(
                lambda: self._complete(
                    prompt, schema=schema, budget=budget, provider_extra=provider_extra
                ),
                timeout,
                lambda seconds: self._completion_timeout_result(seconds),
            )

        result = attempt()
        # ONE REROUTED RETRY, AND ONLY FOR AN INFRASTRUCTURE FAULT.
        #
        # THE DEFECT THIS CLOSES IS REACHABILITY, NOT ABSENCE. Both mechanisms
        # already existed and neither could ever help the call that met the
        # fault:
        #   * `_QUARANTINED` is applied by `_routing()`, which is rebuilt inside
        #     `_resolve()` -> `get_llm()`, and `_complete` resolves ONCE. So a
        #     quarantine learned during a completion reaches the NEXT
        #     completion.
        #   * `_BREAKER` opens at `_BREAKER_THRESHOLD` = 3 transport failures.
        #     Measured at `6d3672c`: failures 1, 2, then open on 3.
        # And `AgentLoop._next_action` returns None on the FIRST non-ok result,
        # which ends the run. A run that dies at step 0 therefore makes exactly
        # one completion, so neither the quarantine nor the breaker can act on
        # what it just learned. Both were "help the next call" mechanisms in a
        # path with no next call.
        #
        # A second `_complete` re-resolves, so it is served a routing block that
        # now excludes the endpoint the first attempt named -- an alternate
        # ROUTE, which is what `_routing()` already supports. Not an alternate
        # MODEL: that is new configuration and a silently weaker answer, and no
        # measurement on record shows a run a different model would have saved
        # and a different route would not. See ARCH.md, Gate 3.
        #
        # `transport` ONLY. The kind is the LLM layer's own classification and
        # this file has spent a great deal of care on it; reading it is reuse,
        # and writing a second classifier here would be the drift this codebase
        # has already paid for four times. What it refuses is the point:
        # `capability` (step down the ladder), `local` (our bug, nothing was
        # contacted), `context` (every endpoint refuses it), `rate_limit` (the
        # provider asked for a WAIT), `auth` (wrong everywhere), `refusal` (the
        # MODEL declined -- that is research, and rerouting it is shopping for a
        # provider that will say yes), `timeout` (the turn's clock is spent),
        # `unreachable` (the breaker is open; the retry would hit it and learn
        # nothing). Enumerated and asserted in
        # `tests/test_a_provider_outage_is_not_a_research_failure.py`.
        #
        # Bounded at one. The budget is re-checked inside `_complete` before
        # anything is spent, so a retry cannot overspend a ceiling.
        if getattr(result, "kind", "") == "transport":
            logger.warning(
                "provider transport failure; rerouting and retrying once: %s",
                str(getattr(result, "reason", ""))[:300],
            )
            retried = attempt()
            # THE COST OF BOTH ATTEMPTS, not of the second one. The ledger is
            # already right -- `_complete` records into it on every path -- but
            # `result.usage` and `result.attempts` are what a caller reads back,
            # and a retry that reported only its own half would under-report a
            # billed call. `attempts` is the number the run's own accounting
            # uses; this file already fixed the same class of undercount once
            # ("COUNTED FROM WHAT WAS ACTUALLY CALLED").
            retried.usage = retried.usage + result.usage
            retried.attempts = retried.attempts + result.attempts
            if retried.ok:
                retried.notes = list(retried.notes or []) + [
                    "retried once after a provider transport failure ("
                    + str(getattr(result, "reason", ""))[:200] + ")"
                ]
                result = retried
            else:
                # THE RETRY WINS ONLY WHEN IT ANSWERS. On a second failure the
                # FIRST result is what is reported, and that is not tidiness.
                #
                # The first result diagnoses the outage; the second is a
                # symptom downstream of it. MEASURED: with the second result
                # winning, `test_provider_call_has_a_labrynn_wall_clock_timeout`
                # went from "provider call exceeded 1s wall-clock limit" to
                # "structured output failed on every available strategy" --
                # and `classify_stop` turns that text into "try a different
                # model", which is the wrong instruction for a provider that
                # was hanging. This file has already paid for that exact
                # mis-report once, over a 401 (see `_AUTH_ERRORS`).
                #
                # It also keeps the blast radius of this change at zero for
                # every existing failure contract: a transport failure still
                # reports as `transport`, with the same reason it always had.
                # What is added is a note saying a reroute was tried and what
                # it met.
                result.usage = retried.usage
                result.attempts = retried.attempts
                result.notes = list(result.notes or []) + [
                    "rerouted and retried once; the second attempt also failed ("
                    + str(getattr(retried, "kind", "") or "unknown") + ": "
                    + str(getattr(retried, "reason", ""))[:200] + ")"
                ]
        # HERE FOR THE SAME REASON `record_turn` IS HERE, stated above: the
        # status surface must describe every path out of this method, and a
        # per-return recording is one refactor away from missing the path that
        # matters -- which for a window is the refusal.
        try:
            _record_window_observation(result, prompt)
        except Exception:  # learning must never break a real answer
            logger.debug("could not record observed window", exc_info=True)
        try:
            record_turn(
                answered=bool(result.ok) and not result.degraded,
                source=str(result.source or ""),
                reason=str(getattr(result, "reason", "") or ""),
            )
        except Exception:  # a status side-effect must never break a real answer
            logger.debug("could not record turn outcome", exc_info=True)
        return result

    def _completion_timeout_result(self, seconds: int) -> CompletionResult:
        """Outer watchdog for one public completion call.

        `_complete` also carries a deadline, but the live QA run found a hole:
        if any lower layer blocks before that deadline can be checked again, the
        caller still waits in silence. The public method is the product boundary,
        so it owns the final guarantee that a model decision returns a typed
        failure rather than trapping the run.
        """
        provider = "none"
        model: Optional[str] = None
        try:
            _, active = self._resolve()
            provider = str(active.get("provider") or "none")
            model = active.get("model")
        except Exception:
            pass
        return unavailable(
            "model decision exceeded "
            + str(seconds)
            + "s wall-clock limit before completion returned",
            kind="timeout",
            provider=provider,
            model=model,
            usage=TokenUsage(),
            attempts=0,
            strategy="outer_watchdog",
        )

    def _complete(
        self,
        prompt: PromptLike,
        *,
        schema: Optional[Any] = None,
        budget: Optional[Budget] = None,
        provider_extra: Optional[dict[str, Any]] = None,
    ) -> CompletionResult:
        """Run one completion. Never raises; always returns a CompletionResult.

        `schema` may be a JSON Schema dict or a pydantic BaseModel subclass.
        `budget` is checked BEFORE the provider is touched.
        `provider_extra` is merged last into the call kwargs (unportable).
        """
        plan = _as_plan(prompt)
        notes = plan.warnings()

        full_schema, wire, stripped = _prepare_schema(schema)
        if full_schema is not None:
            notes.extend(_ordering_notes(full_schema))
            if stripped:
                # Visible, not silent: these are enforced by the local validator.
                notes.append(
                    "schema constraints stripped for wire portability and enforced "
                    "locally: " + ", ".join(stripped[:8])
                )
            # The literal schema goes in the STABLE prefix: it improves adherence
            # on every tier, and keeping it identical means a tier step-down does
            # not invalidate the prompt cache.
            plan = plan.with_stable(
                "Respond with a single JSON object matching this schema exactly. "
                "No prose, no code fences.\n" + json.dumps(wire, sort_keys=True)
            )

        estimated_input = estimate_tokens(plan.full_text())

        # 1. Budget refusal happens here, before anything is spent.
        refusal = self.ledger.refusal_reason(budget, self.scope, estimated_input)
        if refusal:
            return unavailable(
                refusal, kind="budget", notes=notes, stripped_constraints=stripped)

        # 2. Resolve the provider.
        llm, active = self._resolve()
        provider = str(active.get("provider") or "none")
        model = active.get("model")
        if llm is None:
            return unavailable(
                "no LLM provider configured (" + str(active.get("reason") or "mock path") + "); "
                "caller must use its deterministic path",
                kind="no_provider",
                provider=provider,
                model=model,
                notes=notes,
                stripped_constraints=stripped,
            )

        caps = capabilities_for(provider, model)
        caps_dict = caps.as_dict()

        # 3. Open breaker degrades, it does not raise. That is the difference
        #    between this product and one that just fails.
        if _breaker_is_open(provider, model):
            return unavailable(
                "circuit breaker open for " + provider + "/" + str(model)
                + " after repeated transport failures",
                kind="unreachable",
                provider=provider,
                model=model,
                notes=notes,
                capabilities=caps_dict,
                stripped_constraints=stripped,
            )

        strategies = _strategy_ladder(caps, provider, full_schema is not None)
        messages = plan.messages()
        total = TokenUsage(measured=True)
        attempts = 0
        last_reason = "no strategy produced a valid result"
        turn_timeout = _model_decision_timeout_seconds()
        deadline = time.monotonic() + float(turn_timeout) if turn_timeout > 0 else 0.0

        def timed_out() -> bool:
            return bool(deadline and time.monotonic() >= deadline)

        def timeout_result(stage: str) -> CompletionResult:
            return unavailable(
                "model decision exceeded "
                + str(turn_timeout)
                + "s wall-clock limit"
                + (f" before {stage}" if stage else ""),
                kind="timeout",
                provider=provider,
                model=model,
                usage=total,
                attempts=attempts,
                strategy=strategy if "strategy" in locals() else "none",
                notes=notes,
                capabilities=caps_dict,
                stripped_constraints=stripped,
            )

        # ONE BUDGET FOR THE WHOLE CALL, not one per strategy.
        #
        # SEPARATE from `repairs_left`, because an empty reply and an invalid
        # one are different failures with different remedies: sharing a budget
        # lets a provider hiccup spend the allowance meant for a schema the
        # model actually got wrong.
        #
        # But it must not RESET per strategy either. Two retries inside a
        # four-rung ladder is twelve calls to a provider that is saying nothing,
        # and "bounded" has to mean bounded for the call, not for a rung.
        empty_retries_left = _EMPTY_REPLY_RETRIES
        #: Per-attempt provider fields added by an escalation. See the empty
        #: reply retry: a retry that asks the same question the same way pays
        #: full price for the same failure, which is the reasoning this file
        #: already applies to schema repairs.
        turn_extra: dict[str, Any] = {}

        for strategy in strategies:
            if timed_out():
                return timeout_result(f"trying {strategy}")
            repairs_left = self.repair_attempts if full_schema is not None else 0
            turn_messages = list(messages)
            while True:
                if timed_out():
                    return timeout_result(f"calling {strategy}")
                # `turn_extra` carries the ESCALATION. It is empty on a first
                # attempt and only gains a field after a specific failure, so
                # the default request is unchanged for every model that never
                # fails this way.
                call_timeout = _provider_call_timeout_seconds()
                if deadline:
                    remaining = max(1.0, deadline - time.monotonic())
                    call_timeout = min(call_timeout, max(1, int(remaining)))
                message, error, calls = self._invoke(
                    llm, turn_messages, strategy, wire, provider,
                    {**(provider_extra or {}), **turn_extra} or None, model,
                    call_timeout_seconds=call_timeout,
                )
                # COUNTED FROM WHAT WAS ACTUALLY CALLED. This was `+= 1` before
                # the call, so a transport retry inside `_invoke` (two billed
                # calls) and a local bind failure (none at all) both reported
                # one -- and `attempts` is the number the ledger reads back.
                attempts += calls
                if timed_out():
                    return timeout_result(f"receiving {strategy}")
                if error is not None:
                    total = total + error.usage
                    self.ledger.record(self.scope, error.usage)
                    if error.kind == "auth":
                        # Stop here. Stepping down a tier would demote a
                        # capability on evidence that is about the key, and
                        # would bill two more rejected calls to learn nothing.
                        # The wording matters as much as the abort: `classify_stop`
                        # reads this text, and anything containing "structured
                        # output failed" is reported to the user as "try a
                        # different model" — which is the wrong instruction for
                        # a key that needs replacing.
                        logger.error(
                            "Provider rejected the API key for %s/%s: %s",
                            provider, model, error.detail[:300],
                        )
                        return unavailable(
                            "authentication failed: " + provider + " rejected the API key. "
                            "Set a valid key for this provider in backend/.env and restart. "
                            "(" + error.detail + ")",
                            kind="auth",
                            provider=provider, model=model, usage=total, attempts=attempts,
                            notes=notes, capabilities=caps_dict, stripped_constraints=stripped,
                        )
                    if error.kind == "context":
                        # STOPS HERE, DEMOTES NOTHING, AND DOES NOT TOUCH THE
                        # BREAKER. The prompt was too long: the provider, the
                        # key and the model are all fine, and the remedy is
                        # about the RUN's data. Stepping down the ladder would
                        # bill the same overflow three more times and -- before
                        # `_demote` learned this -- write three permanent
                        # capability demotions no later run could undo.
                        logger.warning(
                            "Prompt exceeded the context window for %s/%s (%s tokens "
                            "estimated): %s", provider, model, estimated_input,
                            error.detail[:300],
                        )
                        return unavailable(
                            "prompt too long for " + provider + "/" + str(model)
                            + " (about " + str(estimated_input) + " input tokens estimated); "
                            "reduce what is in context or use a model with a larger window. "
                            "(" + error.detail + ")",
                            kind="context",
                            provider=provider, model=model, usage=total, attempts=attempts,
                            strategy=strategy, notes=notes, capabilities=caps_dict,
                            stripped_constraints=stripped,
                        )
                    if error.kind == "rate_limit":
                        # Also stops here, and also leaves the breaker alone: a
                        # 429 is the provider asking for a wait, and counting it
                        # as a transport failure took the provider out for
                        # `_BREAKER_COOLDOWN_SEC` on top of that wait.
                        return unavailable(
                            "provider rate limited this call (" + provider + "/" + str(model)
                            + "); wait and retry. (" + error.detail + ")",
                            kind="rate_limit",
                            provider=provider, model=model, usage=total, attempts=attempts,
                            strategy=strategy, notes=notes, capabilities=caps_dict,
                            stripped_constraints=stripped,
                        )
                    if error.kind in ("capability", "local"):
                        # Both step down; only a PROVIDER rejection is written
                        # down. A local bind failure is our bug, and the next
                        # rung binds differently -- see `_invoke`.
                        if error.kind == "capability":
                            _demote(
                                provider, model, strategy, error.detail,
                                extra_keys=tuple(provider_extra or ()),
                            )
                        last_reason = error.detail
                        break  # step down a tier
                    # transport
                    _breaker_record(provider, model, failed=True)
                    # AND THE ENDPOINT COMES OUT OF THE FUNNEL, on the same
                    # evidence the tool-protocol branch already acts on.
                    #
                    # `_quarantine_from` was reachable from ONE place --
                    # `_demote`'s `_NOT_ABOUT_THE_MODEL` branch -- so the whole
                    # class this quarantine exists for was half covered. An
                    # aggregator that returns "Upstream error from <X>: Internal
                    # Server Error" is naming a sick endpoint exactly as
                    # precisely as one returning a tool-protocol rejection, and
                    # it classified `transport`, which quarantined nothing and
                    # routed the next call straight back at it.
                    #
                    # MEASURED at `6d3672c` over 21 real provider error strings:
                    # 6 of 9 endpoint-specific failures were never quarantined,
                    # and every one of the 6 was in this branch.
                    #
                    # The false-positive guard is `_quarantine_from`'s own and
                    # is unchanged: a transport failure that NAMES no upstream
                    # quarantines nothing. A direct-vendor 502 therefore removes
                    # no capacity, which is right -- there is no alternative
                    # endpoint to move to.
                    quarantined = _quarantine_from(error.detail)
                    last_reason = error.detail
                    if _breaker_is_open(provider, model):
                        return unavailable(
                            "provider unreachable; circuit breaker opened: " + error.detail,
                            kind="unreachable",
                            provider=provider, model=model, usage=total, attempts=attempts,
                            notes=notes, capabilities=caps_dict, stripped_constraints=stripped,
                        )
                    if quarantined:
                        notes = notes + [
                            "upstream endpoint '" + quarantined + "' taken out of the "
                            "routing funnel for this run"
                        ]
                    return unavailable(
                        "provider call failed: " + error.detail,
                        kind="transport",
                        provider=provider, model=model, usage=total, attempts=attempts,
                        notes=notes, capabilities=caps_dict, stripped_constraints=stripped,
                    )

                _breaker_record(provider, model, failed=False)
                text = _text_of(message)
                usage = usage_from_message(message, plan.full_text(), text)
                total = total + usage
                self.ledger.record(self.scope, usage)


                # A safety refusal is not a schema failure. Repairing it spends
                # tokens re-asking a question the model already declined.
                refusal_reason = _refusal_of(message)
                if refusal_reason:
                    return unavailable(
                        "model refused: " + refusal_reason,
                        kind="refusal",
                        provider=provider, model=model, usage=total, attempts=attempts,
                        strategy=strategy, notes=notes, capabilities=caps_dict,
                        stripped_constraints=stripped,
                    )

                # AN EMPTY REPLY IS NOT A SCHEMA FAILURE EITHER.
                #
                # Nothing arrived: no content, no tool call. The model has not
                # violated a constraint -- it has said nothing -- and the repair
                # turn that follows tells it which constraint it broke, which is
                # a question about a reply that does not exist. Those repairs
                # came back empty too, and the run died having spent its whole
                # schema budget on a provider hiccup.
                #
                # MEASURED, DABstep 1681 on gpt-oss-20b: response 2 reported
                # `finish_reason=error` with 101 output tokens, all of them
                # reasoning; response 3 the same with 249. The run ended after
                # ONE successful step. The isolated case is not reproducible on
                # demand -- four identical calls all returned content -- which is
                # what an intermittent provider fault looks like, and what a
                # plain retry is for.
                #
                # Retried on its OWN small budget so it can never eat the schema
                # ladder's attempts, and bounded so a persistently mute provider
                # still terminates.
                if (not (text or "").strip()
                        and not (getattr(message, "tool_calls", None) or [])
                        and empty_retries_left > 0):
                    empty_retries_left -= 1
                    # THE RETRY DIFFERS FROM THE ATTEMPT THAT FAILED.
                    #
                    # The model spent its whole output in the reasoning channel
                    # and emitted nothing. Asking again identically reproduces
                    # it -- MEASURED on DABstep 1681, four consecutive empty
                    # replies of 435, 312, 297 and 1520 reasoning tokens, which
                    # is not a blip being retried but a behaviour being repeated.
                    #
                    # So the reasoning budget is capped for the retry only.
                    # MEASURED on that task's own prompt: 4/5 replies carried
                    # content uncapped, 5/5 capped, with reasoning falling from
                    # 69-874 tokens to 0-126. It is NOT the default, because
                    # thinking is what the model is for and a run that reasons
                    # less answers worse; it is what is tried once the model has
                    # shown it will not stop.
                    #
                    # Providers that do not understand the field ignore it, and
                    # a rejection is a capability signal handled like any other.
                    rung = _EMPTY_REPLY_RETRIES - empty_retries_left - 1
                    effort = _REASONING_LADDER[min(rung, len(_REASONING_LADDER) - 1)]
                    turn_extra["reasoning"] = {"effort": effort}
                    notes.append(
                        f"empty reply; retrying with reasoning_effort={effort} "
                        "rather than repeating the same request")
                    continue

                if full_schema is None:
                    # No schema was requested, so this call is no evidence about
                    # structured-output support. Promoting here credited a
                    # capability that was never exercised.
                    return CompletionResult(
                        ok=True, source="model", strategy="text", text=text,
                        provider=provider, model=model, usage=total, attempts=attempts,
                        notes=notes, capabilities=caps_dict,
                    )

                data, errors, native = _parse_structured(message, text, strategy, full_schema)
                if not errors:
                    # Promote ONLY when the model honoured the strategy itself.
                    # Promoting on a tolerant-extractor rescue recorded
                    # "supports_response_schema" as OBSERVED for a model that had
                    # just wrapped its JSON in prose — evidence against the
                    # capability, persisted as evidence for it, which then
                    # overrode a real provider rejection.
                    if native:
                        _promote(provider, model, strategy)
                    else:
                        notes.append(
                            f"{strategy}: parsed only after local extraction; "
                            "capability not promoted"
                        )
                    return CompletionResult(
                        ok=True, source="model", strategy=strategy, text=text,
                        data=null_stripped(data), provider=provider, model=model,
                        usage=total, attempts=attempts, notes=notes,
                        stripped_constraints=stripped, capabilities=caps_dict,
                    )

                last_reason = "; ".join(errors[:5])
                # TRUNCATED IS NOT LOST. Ask for the REST.
                #
                # This used to give up: a reply cut at the output cap was thrown
                # away whole, and every token spent producing it was wasted to
                # report that it was incomplete. But a cut reply is the one
                # failure where the model did nothing wrong -- the answer was
                # being written correctly and the budget ended mid-sentence.
                #
                # So the harness asks it to carry on from where it stopped and
                # joins the halves. Two pieces of a complete answer beat one
                # piece of none, and it works identically on an 8B model and a
                # 2T one because "continue" needs no capability either lacks:
                # no tool support, no schema support, no instruction-following
                # beyond not starting over.
                if _hit_output_cap(message, text):
                    joined, cont_usage, cont_notes, cont_calls = _continue_truncated(
                        self.model_name, self.temperature, turn_messages, text,
                    )
                    attempts += cont_calls          # billed, therefore counted
                    total = total + cont_usage
                    self.ledger.record(self.scope, cont_usage)
                    notes.extend(cont_notes)
                    if joined and joined != text:
                        data, errors, _ = _parse_structured(
                            message, joined, strategy, full_schema)
                        if not errors:
                            # NEVER `native`. The structure arrived across two
                            # calls stitched together here, which is no evidence
                            # the model can honour the constraint in one -- and
                            # promoting on it would record a capability the
                            # provider has not demonstrated.
                            notes.append(
                                "answer was truncated and completed by "
                                "continuation; capability not promoted")
                            return CompletionResult(
                                ok=True, source="model", strategy=strategy,
                                text=joined, data=null_stripped(data),
                                provider=provider, model=model, usage=total,
                                attempts=attempts, notes=notes,
                                stripped_constraints=stripped,
                                capabilities=caps_dict,
                            )
                        last_reason = "; ".join(errors[:5])
                    # A FAILED CONTINUATION FALLS THROUGH TO REPAIR. It is an
                    # EXTRA recovery, never a replacement for the one that was
                    # already there.
                    #
                    # This used to `return unavailable` here, and when truncation
                    # began being detected by SHAPE as well as by the provider's
                    # own flag, that return started swallowing replies the repair
                    # turn had been handling perfectly well: DABstep 1273 on
                    # gpt-oss-20b went from 6 steps to 1, because an unparseable
                    # reply now took the continuation path and gave up instead of
                    # being re-asked.
                    #
                    # The provider SAYING `length` is still a hard stop -- there
                    # is no point re-asking for a reply that will be cut at the
                    # same place -- but an INFERRED truncation that the
                    # continuation could not finish is just an unparseable reply,
                    # and those have a repair path.
                    meta = getattr(message, "response_metadata", None) or {}
                    said_length = str(
                        meta.get("stop_reason") or meta.get("finish_reason") or ""
                    ).lower() in ("max_tokens", "length")
                    if said_length:
                        return unavailable(
                            "response truncated at the output token limit and the "
                            "continuation did not complete it: " + last_reason,
                            kind="truncated",
                            provider=provider, model=model, usage=total,
                            attempts=attempts, strategy=strategy, notes=notes,
                            capabilities=caps_dict, stripped_constraints=stripped,
                        )
                    notes.append(
                        "reply looked truncated and the continuation did not "
                        "complete it; falling back to a repair turn")
                if repairs_left <= 0:
                    # LAST RESORT, AND ONLY AFTER THE RE-ASK. A response whose
                    # every remaining violation is a missing `thought` names a
                    # tool the harness can run, and killing the run over the
                    # commentary field spends every step already taken to report
                    # that the model would not narrate one. MEASURED, DABstep
                    # 70: `schema_failure_partial` with four steps of real work
                    # behind it. `schema.last_resort_fill` states which fields
                    # qualify and why no argument ever will.
                    filled, gaps = last_resort_fill(data, errors, full_schema)
                    if not gaps:
                        notes.append(
                            "accepted after the repair turn with "
                            + ", ".join(sorted(set(filled) - set(data or {})))
                            + " empty; the model named a tool but would not "
                            "narrate it. Capability NOT promoted.")
                        return CompletionResult(
                            ok=True, source="model", strategy=strategy, text=text,
                            data=null_stripped(filled), provider=provider,
                            model=model, usage=total, attempts=attempts,
                            notes=notes, stripped_constraints=stripped,
                            capabilities=caps_dict,
                        )
                    break
                repairs_left -= 1
                # Error-feedback re-ask: the retry is told exactly which
                # constraint it violated. A blind identical retry pays full price
                # for the same failure.
                turn_messages = _with_repair_turn(turn_messages, text, errors)

        return unavailable(
            "structured output failed on every available strategy (" + ", ".join(strategies)
            + "): " + last_reason,
            kind="capability",
            provider=provider, model=model, usage=total, attempts=attempts,
            notes=notes, capabilities=caps_dict, stripped_constraints=stripped,
        )

    # -- one provider call --------------------------------------------------
    def _invoke(
        self,
        llm: Any,
        messages: list[Any],
        strategy: str,
        wire: Optional[dict[str, Any]],
        provider: str,
        provider_extra: Optional[dict[str, Any]],
        model: Optional[str],
        *,
        call_timeout_seconds: Optional[int] = None,
    ) -> tuple[Optional[Any], Optional["_CallError"], int]:
        try:
            bound = _bind(llm, strategy, wire, provider, provider_extra)
        except TypeError as e:
            # A LOCAL ERROR IS NOT EVIDENCE ABOUT THE MODEL.
            #
            # `TypeError` here comes from Python binding arguments to the SDK's
            # own function signature. The provider was never contacted, so the
            # call says nothing whatsoever about what the model supports -- and
            # recording it as a capability demotion is a harness bug being
            # blamed on a vendor, permanently.
            #
            # MEASURED, and it cost a day. Passing OpenRouter's `provider`
            # routing field through `model_kwargs` raised
            # "Completions.create() got an unexpected keyword argument
            # 'provider'". That was filed as a capability failure and persisted
            # `supports_tools: false` for openai/gpt-oss-20b. The wire bug was
            # fixed within the hour; the demotion outlived it in
            # `llm_observed_capabilities.json`, silently removing `forced_tool`
            # from that model's strategy ladder for every run afterwards -- so
            # it fell to unconstrained generation, emitted `{"thought":"…","tool"`
            # and stopped, and the harness reported "no parseable JSON". Hours
            # of failures attributed to a 21B model that had been making perfect
            # tool calls the whole time.
            #
            # `local`, NOT `transport`, and that distinction is the repair.
            #
            # This used to return `transport` under a comment claiming "the
            # ladder still steps down, so a genuinely unsupported feature is
            # still found". IT DID NOT. The loop's transport branch RETURNS
            # unavailable at the first rung, so the incident above would still
            # kill the call today -- measured, rungs that reached invoke: [].
            # Only the durable poisoning had been fixed. It also fed the circuit
            # breaker, so three harness bugs would open it against a provider
            # that was never asked anything.
            #
            # Nothing was billed and nothing was contacted, so the honest
            # handling is to try the NEXT rung -- which binds differently, and
            # `prompt_extract` binds nothing at all -- while still writing down
            # nothing about the model.
            detail = _describe(e)
            logger.warning(
                "binding %s failed locally (%s); NOT recording a capability "
                "demotion -- the provider was never called", strategy, detail)
            return None, _CallError("local", detail, TokenUsage()), 0
        except Exception as e:  # a provider REJECTION is a capability signal
            detail = _describe(e)
            kind = "auth" if _is_auth_error(detail) else "capability"
            return None, _CallError(kind, detail, TokenUsage()), 0

        attempt = 0
        calls = 0            # BILLED calls, reported so `attempts` is not a guess
        while True:
            try:
                calls += 1
                with _provider_call_wall_clock_limit():
                    return (
                        _call_with_thread_timeout(
                            bound,
                            messages,
                            int(call_timeout_seconds or _provider_call_timeout_seconds()),
                        ),
                        None,
                        calls,
                    )
            except Exception as e:
                detail = _describe(e)
                if _is_auth_error(detail):
                    # Never retried: a rejected key is rejected identically the
                    # second and third time, and each attempt is billed.
                    return None, _CallError("auth", detail, TokenUsage()), calls
                if _is_context_error(detail):
                    # Never retried and never stepped down: the retry sends the
                    # same prompt, and the next rung sends a slightly different
                    # one that is still too long. Three more billed 400s to
                    # learn nothing -- and, before this branch existed, to write
                    # three permanent capability demotions.
                    return None, _CallError("context", detail, TokenUsage()), calls
                if _is_capability_error(detail):
                    return None, _CallError("capability", detail, TokenUsage()), calls
                if attempt >= self.max_transport_retries:
                    # A 429 keeps the transport RETRIES (it does clear), but is
                    # not reported as a transport failure: `_complete` counts
                    # those toward the circuit breaker, so a rate limit took the
                    # whole provider down for `_BREAKER_COOLDOWN_SEC`.
                    kind = "rate_limit" if _is_rate_limit_error(detail) else "transport"
                    return None, _CallError(kind, detail, TokenUsage()), calls
                attempt += 1
                # Jittered-enough backoff; the retry budget is max_transport_retries.
                self._sleep(0.5 * attempt)


@dataclass
class _CallError:
    kind: str  # "auth"|"capability"|"context"|"rate_limit"|"transport"|"local"
    #: "context" and "rate_limit" are transient conditions about THIS REQUEST.
    #: Neither may demote a capability and neither may open the breaker.
    #: "local" never left this process: binding our own arguments failed. It is
    #: not evidence about the model, not a transport failure, and not billed.
    detail: str
    usage: TokenUsage


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _provider_call_timeout_seconds() -> int:
    try:
        from app.config import settings

        return int(getattr(settings, "LLM_REQUEST_TIMEOUT_SECONDS", 180) or 180)
    except Exception:
        return 180


def _in_a_thread(fn: Callable[[], None], name: str) -> "threading.Thread":
    """A daemon worker that can still SEE, AND MUTATE, this run's state.

    A `threading.Thread` starts in a FRESH context, not a copy of its parent's,
    so every `ContextVar` reads its default inside the worker. Both wall-clock
    guards in this file run the provider call in such a thread, and the whole
    provider path -- `_resolve` -> `get_llm` -> `_routing`, and
    `quarantine_endpoint` on the way back -- runs inside it.

    MEASURED at `6d3672c`, in a detached worktree:

        main thread   _RUN_QUARANTINE.get() is set
        worker thread _RUN_QUARANTINE.get() is NoneType
        the run's set after the worker quarantined an endpoint   []
        the process-wide set                                     ['<endpoint>']

    So `llm_factory._RUN_QUARANTINE` -- added precisely because "two concurrent
    investigations shared routing decisions in both directions: A's quarantine
    narrowed B's funnel, and B starting up CLEARED A's mid-flight" -- was
    invisible from the only code path that reads or writes it. Every quarantine
    fell through to the process-wide set, which is the cross-run bleed the
    ContextVar exists to prevent. The comment was the specification and the code
    had drifted; this is the third time today that ordering held.

    `copy_context()` fixes both directions at once. Reads see the run's set.
    Writes reach it too -- not because a `ContextVar.set` in a copied context
    propagates back (it does not) but because the VALUE is a mutable set and
    `quarantine_endpoint` mutates it in place. Anything that needs to `set` a
    new value from inside a worker still cannot, and that is worth knowing
    before relying on it.
    """
    return threading.Thread(
        target=contextvars.copy_context().run, args=(fn,), name=name, daemon=True)


def _call_with_thread_timeout(bound: Any, messages: list[Any], seconds: int) -> Any:
    """Invoke a provider call with a hard wall-clock timeout.

    HTTP clients sometimes ignore or fail to surface their own timeout, and a
    SIGALRM does not reliably interrupt every stack the SDK can be sitting in.
    This isolates the blocking call in a daemon thread and returns control to
    the run at the same deadline the public setting promises. The worker may
    eventually finish, but it cannot keep the QA loop/user turn waiting.
    """
    if seconds <= 0:
        return bound.invoke(messages)
    out: "queue.Queue[tuple[bool, Any]]" = queue.Queue(maxsize=1)

    def run() -> None:
        try:
            out.put((True, bound.invoke(messages)))
        except BaseException as e:  # returned to caller and classified there
            out.put((False, e))

    worker = _in_a_thread(run, "labrynn-provider-call")
    worker.start()
    try:
        ok, value = out.get(timeout=float(seconds))
    except queue.Empty as e:
        raise TimeoutError(f"provider call exceeded {seconds}s wall-clock limit") from e
    if ok:
        return value
    raise value


def _call_with_result_timeout(
    fn: Callable[[], CompletionResult],
    seconds: int,
    on_timeout: Callable[[int], CompletionResult],
) -> CompletionResult:
    """Run a completion-producing callable with an outer wall-clock limit."""
    if seconds <= 0:
        return fn()
    out: "queue.Queue[tuple[bool, Any]]" = queue.Queue(maxsize=1)

    def run() -> None:
        try:
            out.put((True, fn()))
        except BaseException as e:
            out.put((False, e))

    worker = _in_a_thread(run, "labrynn-completion")
    worker.start()
    try:
        ok, value = out.get(timeout=float(seconds))
    except queue.Empty:
        return on_timeout(seconds)
    if ok:
        return value
    raise value


def _model_decision_timeout_seconds() -> int:
    """Wall-clock ceiling for one logical model decision.

    Provider clients already have per-request timeouts. A single Labrynn turn can
    still spend several of those in sequence: forced-tool, repair, prompt-extract,
    continuation. This bounds the whole decision so a user turn cannot silently
    become "N request timeouts back to back".
    """
    try:
        from app.config import settings

        raw = getattr(settings, "LLM_TURN_TIMEOUT_SECONDS", None)
        value = int(raw if raw is not None else 0)
    except Exception:
        value = 0
    if value > 0:
        return value
    return max(30, _provider_call_timeout_seconds() + 15)


@contextmanager
def _provider_call_wall_clock_limit():
    seconds = _provider_call_timeout_seconds()
    if seconds <= 0:
        yield
        return
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    if not hasattr(signal, "SIGALRM") or not hasattr(signal, "setitimer"):
        yield
        return

    def _timeout(_signum: int, _frame: Any) -> None:
        raise TimeoutError(f"provider call exceeded {seconds}s wall-clock limit")

    old_handler = signal.getsignal(signal.SIGALRM)
    old_timer = signal.getitimer(signal.ITIMER_REAL)
    try:
        signal.signal(signal.SIGALRM, _timeout)
        signal.setitimer(signal.ITIMER_REAL, float(seconds))
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, old_timer[0], old_timer[1])
        signal.signal(signal.SIGALRM, old_handler)


def _prepare_schema(
    schema: Any, *, strict: bool = False,
) -> tuple[Optional[dict], Optional[dict], list[str]]:
    if schema is None:
        return None, None, []
    if isinstance(schema, dict):
        full = schema
    elif hasattr(schema, "model_json_schema"):  # pydantic BaseModel subclass
        full = schema.model_json_schema()
    else:
        raise TypeError("schema must be a JSON Schema dict or a pydantic model class")
    wire, stripped = to_wire_schema(full, strict=strict)
    return full, wire, stripped


def _ordering_notes(full_schema: dict) -> list[str]:
    """JSON is generated in order: an answer-first schema removes the model's
    room to reason before committing. This is the real cause behind the widely
    cited 'structured output hurts reasoning' claim."""
    props = list((full_schema.get("properties") or {}).keys())
    if not props:
        return []
    first = props[0].lower()
    if any(w in first for w in ("reason", "evidence", "analysis", "rationale", "thought")):
        return []
    return [
        "schema field order: '" + props[0] + "' is generated first; put a "
        "reasoning/evidence field before the answer field for better quality"
    ]


def _strategy_ladder(caps: ModelCapabilities, provider: str, has_schema: bool) -> list[str]:
    if not has_schema:
        return ["text"]
    ladder: list[str] = []
    if provider in _NATIVE_SCHEMA and caps.can_try("supports_response_schema"):
        ladder.append("native_schema")
    if caps.can_try("supports_tools"):
        ladder.append("forced_tool")
    if provider in _JSON_MODE and caps.can_try("supports_json_mode"):
        ladder.append("json_mode")
    ladder.append("prompt_extract")  # always available: it is just text
    return ladder


def _bind(
    llm: Any,
    strategy: str,
    wire: Optional[dict[str, Any]],
    provider: str,
    provider_extra: Optional[dict[str, Any]],
) -> Any:
    kwargs: dict[str, Any] = {}
    if strategy == "native_schema" and wire is not None:
        kwargs.update(_NATIVE_SCHEMA[provider](wire))
    elif strategy == "json_mode":
        kwargs.update(_JSON_MODE[provider])
    elif strategy == "forced_tool" and wire is not None:
        tool = {
            "type": "function",
            "function": {
                "name": TOOL_NAME,
                "description": "Return the result. Call this exactly once.",
                "parameters": wire,
            },
        }
        bound = llm.bind_tools([tool], tool_choice=TOOL_NAME)
        return bound.bind(**provider_extra) if provider_extra else bound
    if provider_extra:
        kwargs.update(provider_extra)  # escape hatch, merged last
    return llm.bind(**kwargs) if kwargs else llm


def _text_of(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # provider content-part lists
        parts = [p.get("text", "") if isinstance(p, dict) else str(p) for p in content]
        return "".join(parts)
    return str(content)


def _refusal_of(message: Any) -> Optional[str]:
    meta = getattr(message, "response_metadata", None) or {}
    extra = getattr(message, "additional_kwargs", None) or {}
    for source in (meta, extra):
        refusal = source.get("refusal")
        if refusal:
            return str(refusal)
        if str(source.get("stop_reason") or "").lower() == "refusal":
            return "stop_reason=refusal"
    return None


#: How many times a cut answer may be asked to carry on.
#:
#: Two, because the point is to rescue an answer that ran a little past the
#: cap, not to assemble an unbounded document one slice at a time. A reply that
#: is still truncated after two continuations is not near-complete; it is a
#: request that does not fit, and saying so is more useful than paying for a
#: third slice.
_MAX_CONTINUATIONS = 2


def _continue_truncated(
    model_name: Optional[str], temperature: float, messages: list[Any], partial: str,
) -> tuple[str, TokenUsage, list[str], int]:
    """Ask for the rest of a cut-off reply. Returns (joined, usage, notes, calls).

    `calls` is how many BILLED provider calls this made, because the caller
    reports `attempts` and a continuation is a real call like any other.

    THE INSTRUCTION IS DELIBERATELY STUPID. "Continue from exactly where you
    stopped. Do not repeat anything." -- no schema talk, no role-play, no
    reference to tools or JSON validity. An 8B model and a 2T model can both
    obey it, which is the only property that matters here: the harness must not
    need a clever model to recover from its own budget running out.

    WHAT IT DOES NOT DO: it never re-sends the schema constraint. A constrained
    decode restarted mid-document produces a NEW well-formed document, not the
    tail of the old one, so the halves would not join. The continuation is plain
    text and the JOINED text is validated afterwards, which is also why the
    result is never promoted as native capability.
    """
    from langchain_core.messages import AIMessage, HumanMessage

    from app.engines.llm_factory import get_llm

    joined = partial
    usage = TokenUsage(measured=True)
    notes: list[str] = []
    calls = 0
    try:
        # Its OWN client, unbound. The schema constraint must NOT be re-sent --
        # see the docstring -- and the bound object in the caller carries it.
        llm = get_llm(model_name, temperature=temperature)
    except Exception as e:
        return joined, usage, [f"continuation unavailable: {type(e).__name__}"], calls
    for attempt in range(1, _MAX_CONTINUATIONS + 1):
        try:
            calls += 1
            reply = llm.invoke([
                *messages,
                AIMessage(content=joined),
                HumanMessage(content=(
                    "Your reply was cut off because it ran out of room. "
                    "Continue from exactly where you stopped. "
                    "Do not repeat anything you already wrote. "
                    "Do not start over. Write only the missing rest."
                )),
            ])
        except Exception as e:  # a failed continuation must not lose the partial
            notes.append(f"continuation {attempt} failed: {type(e).__name__}")
            break

        tail = _text_of(reply)
        usage = usage + usage_from_message(reply, "", tail)
        if not tail.strip():
            notes.append(f"continuation {attempt} returned nothing")
            break

        # A model that ignored "do not repeat" and restarted gives back
        # something beginning with what we already hold. Taking the longer of
        # the two is the whole repair: if it restarted and finished, its reply
        # IS the complete answer; if it continued, the join is.
        joined = tail if tail.startswith(joined[:200].strip()[:80]) and len(tail) > len(joined) \
            else joined + tail
        if not _hit_output_cap(reply, tail):
            notes.append(f"completed after {attempt} continuation(s)")
            return joined, usage, notes, calls
        notes.append(f"continuation {attempt} was itself truncated")
    return joined, usage, notes, calls


#: The channel envelope some open-weight models emit as plain text.
#:
#:     <|start|>assistant<|channel|>commentary to=read_file <|constrain|>json
#:     <|message|>{"path":"data/manual.md","offset":0}
#:
#: A FORMAT, not a vendor. Models trained on channel-structured output emit this
#: when the server does not strip it, and the payload inside is a perfectly good
#: action -- the TOOL NAME is in `to=`, the ARGUMENTS are after `<|message|>`.
_CHANNEL_TOOL = re.compile(r"\bto=([A-Za-z_][\w.]*)")
_CHANNEL_MESSAGE = re.compile(r"<\|message\|>", re.IGNORECASE)
_CHANNEL_MARKUP = re.compile(r"<\|[a-z_]+\|>", re.IGNORECASE)


def _unwrap_channel(text: str) -> tuple[str, str]:
    """Strip a channel envelope. Returns (payload, tool_name_or_empty).

    MEASURED, DABstep 1273 on gpt-oss-20b. Twelve steps of correct work, and
    then replies like

        <|start|>assistant<|channel|>commentary to=read_file
        <|constrain|>json<|message|>{"path":"data/manual.md","off

    reached the parser as opaque text. The JSON inside is valid as far as it
    goes and the tool is named in the envelope, but the harness saw neither: it
    read the whole string, found no parseable object, and spent a repair turn.
    Those runs ended at `schema_failure` holding measurements they could not
    report.

    IT ALSO EXPLAINS THE `tool`-LESS ACTIONS seen all day. When the envelope IS
    stripped by the server, what survives is the `<|message|>` payload alone --
    which carries the arguments and NOT the tool name, because the name was in
    the part that was removed. Every "your action named no tool" note traces
    back here, and inferring the tool from its arguments was treating the
    symptom.

    Returns the text unchanged when there is no envelope, so nothing that parses
    today takes a different path tomorrow.
    """
    body = text or ""
    if not _CHANNEL_MARKUP.search(body):
        return body, ""
    tool = ""
    found = _CHANNEL_TOOL.search(body)
    if found:
        tool = found.group(1)
    # Everything after the LAST <|message|> marker: a reply may carry an
    # analysis channel before the one that holds the action.
    parts = _CHANNEL_MESSAGE.split(body)
    payload = parts[-1] if len(parts) > 1 else body
    # Any trailing channel markup (`<|end|>`, `<|return|>`) is not content.
    payload = _CHANNEL_MARKUP.sub("", payload).strip()
    return payload, tool


def _schema_allows_tool(schema: Any, name: str) -> bool:
    """True when `name` is a value the schema's `tool` field actually permits.

    The guard on restoring a branch name from a tool call. A provider that
    compiles an `anyOf` into one tool per branch sends back a REAL tool name;
    one that takes a single pinned envelope sends back the envelope's name. The
    two are indistinguishable from the call alone, and only the schema knows
    which vocabulary it speaks.

    Absent a `tool` field anywhere in the schema the answer is False, which is
    the safe direction: the payload is returned exactly as the model sent it.
    """
    found = False

    def walk(node: Any) -> bool:
        nonlocal found
        if isinstance(node, dict):
            prop = (node.get("properties") or {}).get("tool")
            if isinstance(prop, dict):
                found = True
                enum = prop.get("enum")
                if enum is None or name in enum:
                    return True
            return any(walk(v) for v in node.values())
        if isinstance(node, list):
            return any(walk(v) for v in node)
        return False

    return walk(schema) and found


def _hit_output_cap(message: Any, text: str = "") -> bool:
    """Was this reply CUT OFF? Read the provider, then read the reply itself.

    THE PROVIDER IS NOT ALWAYS RIGHT ABOUT THIS, and trusting it alone loses
    runs. MEASURED on openai/gpt-oss-20b, DABstep 1273: the finish turn came
    back with `finish_reason=stop` and content

        {"thought":"Computed average fee for GlobalCard credit transactions
         at 10 EUR using derived fee10.","tool":"fi

    -- 481 output tokens of which 451 were REASONING, leaving about thirty for
    the answer, which ran out mid-token. The reply is plainly incomplete and the
    provider called it finished, so the continuation never fired, the harness
    spent its repair turns instead, and both retries came back as pure reasoning
    with no content at all. The run died at `schema_failure` holding a correct
    measurement it could not emit.

    So truncation is also detected by SHAPE. A reply that opens a JSON object
    and never closes it did not stop early by choice; no model emits half an
    object on purpose. That is a fact about the bytes rather than about the
    vendor's metadata, which is what makes it portable across providers that
    report `stop` for everything.

    CONSERVATIVE BY CONSTRUCTION: it fires only on text that STARTS as JSON and
    has more opening braces than closing ones. Prose, an empty reply, and a
    balanced object are all left alone, so nothing that parses can be dragged
    into a continuation it did not need.
    """
    meta = getattr(message, "response_metadata", None) or {}
    stop = str(meta.get("stop_reason") or meta.get("finish_reason") or "").lower()
    if stop in ("max_tokens", "length"):
        return True

    body = (text or "").strip()
    if not body.startswith(("{", "[")):
        return False
    depth = 0
    in_string = escaped = False
    for ch in body:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
    # Unclosed braces, or the reply ended inside a string literal.
    return depth > 0 or in_string


def _parse_structured(
    message: Any, text: str, strategy: str, full_schema: dict
) -> tuple[Any, list[str], bool]:
    """Returns (data, errors, native).

    ``native`` is True only when the provider delivered the structure through the
    mechanism the strategy asked for — a tool call for forced_tool, or text that
    is already valid JSON for the schema/json_mode tiers. It is False when the
    tolerant extractor had to rescue JSON out of prose or code fences, because
    that is evidence the model did NOT honour the constraint.
    """
    data: Any = None
    native = False

    # A TOOL CALL IS AN ANSWER, WHICHEVER STRATEGY ASKED.
    #
    # This block used to run only for `forced_tool`. Under every other strategy
    # a reply that arrived as a tool call was ignored, the empty `content` was
    # parsed instead, and the turn was reported as "response contained no
    # parseable JSON" -- a model failure that never happened.
    #
    # MEASURED, DABstep 1273 on openai/gpt-oss-20b: 2 of 4 provider responses
    # carried `finish_reason=tool_calls` and
    # `tool_calls=[('read_file', {'path': 'data/fees.json', 'offset': 0})]` --
    # complete, correct, schema-shaped actions. Both were discarded and the run
    # died at `schema_failure` with one step taken.
    #
    # WHY IT HAPPENS AT ALL: an `anyOf` action schema is commonly compiled by
    # the provider into one tool per branch, so the branch name arrives as the
    # TOOL NAME and the branch fields as its arguments. Which channel the
    # structure comes back on is the provider's choice, not the model's, and a
    # harness that only accepts one of them is refusing correct work over a
    # transport detail.
    calls = getattr(message, "tool_calls", None) or []
    if calls:
        first = calls[0]
        args = first.get("args") if isinstance(first, dict) else getattr(first, "args", None)
        name = first.get("name") if isinstance(first, dict) else getattr(first, "name", None)
        if isinstance(args, dict):
            # The branch name is the discriminator the schema asks for, so it is
            # restored as the field it was compiled out of -- but only when the
            # arguments do not already carry one, which would be the model's own
            # answer and must win.
            #
            # AND ONLY WHEN THE NAME IS REALLY A TOOL. `forced_tool` pins ONE
            # envelope called `labrynn_result`; that name is the transport, not
            # a choice the model made, and injecting it wrote
            # `{"tool": "labrynn_result"}` into every payload -- corrupting a
            # result that had arrived perfectly well. The schema is asked
            # whether the name is a legal value before it is believed.
            data = dict(args)
            if name and name != TOOL_NAME and not data.get("tool"):
                if _schema_allows_tool(full_schema, name):
                    data["tool"] = name
        elif args is not None:
            data = args
        # NATIVE only for `forced_tool`. Everywhere else a tool call is evidence
        # the model did NOT honour the constraint that was actually requested,
        # which is exactly what this flag exists to record -- the answer is
        # still used, the capability is just not promoted on the strength of it.
        native = data is not None and strategy == "forced_tool"
    if data is None:
        # A CHANNEL ENVELOPE IS NOT PROSE. When one is present the action is
        # inside it, and the tool name is in the envelope rather than the JSON.
        # Unwrapped BEFORE parsing so the payload gets the same treatment as any
        # other reply -- including the truncation repair, which could not see a
        # cut-off object while it was buried in markup.
        stripped, channel_tool = _unwrap_channel(text)
        stripped = stripped.strip()
        try:
            data = _json.loads(stripped)
            if isinstance(data, dict) and channel_tool and not data.get("tool"):
                if _schema_allows_tool(full_schema, channel_tool):
                    data["tool"] = channel_tool
            # Whole response parsed as-is: the model emitted clean JSON.
            # But for forced_tool the ONLY evidence of tool support is an actual
            # tool call. JSON in the message body means the pinned tool was
            # ignored -- evidence AGAINST supports_tools -- so it must not
            # promote it. (We already reach here only when tool_calls was empty.)
            native = strategy != "forced_tool"
        except Exception:
            # The tolerant extractor works on the UNWRAPPED payload too, so a
            # channel-wrapped reply gets the same rescue as a fenced one.
            data = extract_json(stripped) or extract_json(text)
            if isinstance(data, dict) and channel_tool and not data.get("tool"):
                if _schema_allows_tool(full_schema, channel_tool):
                    data["tool"] = channel_tool
            native = False
    if data is None:
        return None, ["response contained no parseable JSON"], False
    data = null_stripped(unwrap_single_key(data, full_schema))
    repaired = restore_unique_discriminator(data, full_schema)
    if repaired is not data:
        data = repaired
        native = False
    return data, validate(data, full_schema), native


def _with_repair_turn(messages: list[Any], text: str, errors: list[str]) -> list[Any]:
    from langchain_core.messages import AIMessage, HumanMessage

    return [
        *messages,
        AIMessage(content=text),
        HumanMessage(
            content=(
                "That response failed validation:\n- "
                + "\n- ".join(errors[:8])
                + "\nReturn corrected JSON only. Do not invent values to satisfy a "
                "field you cannot determine; use null instead."
            )
        ),
    ]


def _describe(e: Exception) -> str:
    return type(e).__name__ + ": " + str(e)


def _is_auth_error(detail: str) -> bool:
    """True if the provider rejected the CREDENTIAL rather than the request.

    Two tiers, because the markers are not equally decisive: a 401 or an
    `invalid_api_key` is about the key and nothing else, while `unauthorized`
    and `permission_denied` are also how several providers say "not for this
    model". A broad marker therefore only decides when the message names no
    feature -- see `_AUTH_ERRORS_BROAD`.

    This picks the REMEDIATION for one call. What gets remembered forever is
    `_demote`'s decision, and that one still treats every marker as auth.
    """
    lowered = detail.lower()
    if any(marker in lowered for marker in _AUTH_ERRORS):
        return True
    return (any(marker in lowered for marker in _AUTH_ERRORS_BROAD)
            and not any(phrase in lowered for phrase in _FEATURE_PHRASES))


def _is_context_error(detail: str) -> bool:
    """True if the provider rejected the SIZE of this request. See `_CONTEXT_ERRORS`."""
    return any(marker in detail.lower() for marker in _CONTEXT_ERRORS)


def _is_rate_limit_error(detail: str) -> bool:
    """True if the provider said 'wait'. See `_RATE_LIMIT_ERRORS`."""
    return any(marker in detail.lower() for marker in _RATE_LIMIT_ERRORS)


#: How an aggregator names the endpoint that actually served a call. OpenRouter
#: writes "Upstream error from Groq: ..."; the error is the only place the
#: choice is visible, because the request never names one.
_UPSTREAM_NAMED = re.compile(
    r"upstream (?:error|failure) from ([A-Za-z0-9][A-Za-z0-9 ._-]{0,30}?)\s*[:,]", re.I)


def _quarantine_from(detail: str) -> str:
    """Take the endpoint named in `detail` out of the routing funnel.

    Returns the name quarantined, or "" -- an unattributed failure quarantines
    NOTHING. Guessing which endpoint served a call and removing it on that guess
    would take working capacity out of the funnel to no purpose, and
    `_routing`'s own history is what an empty funnel costs: 14 endpoints to 0,
    "every run died with a 404 before its first step".
    """
    found = _UPSTREAM_NAMED.search(detail or "")
    if not found:
        return ""
    name = found.group(1).strip()
    try:
        from app.engines.llm_factory import quarantine_endpoint

        return name if quarantine_endpoint(name) else ""
    except Exception:  # pragma: no cover - routing is never worth a crash
        return ""


def _is_capability_error(detail: str) -> bool:
    lowered = detail.lower()
    if _is_auth_error(lowered):
        # An auth failure says nothing whatsoever about what the model supports.
        return False
    if _is_context_error(lowered) or _is_rate_limit_error(lowered):
        # Neither does an oversized prompt or a 429, and both of them carry
        # `invalid_request_error` / other markers that ARE in the list below.
        # Ruled out HERE, in the shared predicate, rather than at the one call
        # site in `_invoke` -- the ladder must not step down on either, and
        # every caller of this function gets the rule for free.
        return False
    return any(marker in lowered for marker in _CAPABILITY_ERRORS)


_STRATEGY_FEATURE = {
    "native_schema": "supports_response_schema",
    "forced_tool": "supports_tools",
    "json_mode": "supports_json_mode",
}


def _demote(
    provider: str,
    model: Optional[str],
    strategy: str,
    detail: str,
    extra_keys: tuple[str, ...] = (),
) -> None:
    feature = _STRATEGY_FEATURE.get(strategy)
    if not feature:
        return
    # provider_extra is merged into the same call kwargs as the strategy's own.
    # If the SDK rejected one of THOSE keys, that is evidence about the caller's
    # unportable escape hatch, not about the model. Demoting on it would persist
    # a false "does not support schemas" for the life of the workspace.
    lowered = detail.lower()
    if any(str(k).lower() in lowered for k in extra_keys):
        logger.warning(
            "Not demoting %s: rejection names a provider_extra key (%s)", feature, detail[:200]
        )
        return
    # The same rule, for a rejection about WHAT THE MODEL CALLED rather than
    # what it can do. The ladder still steps down for this call; nothing is
    # written about the model. See `_NOT_ABOUT_THE_MODEL`.
    if any(marker in lowered for marker in _NOT_ABOUT_THE_MODEL):
        logger.warning(
            "Not demoting %s: the provider rejected a tool NAME, which says nothing "
            "about tool support (%s)", feature, detail[:200]
        )
        # IT SAYS NOTHING ABOUT THE MODEL AND EVERYTHING ABOUT THE ENDPOINT, and
        # only half of that was being acted on. The ladder steps down for THIS
        # call and nothing is written about the model -- both right -- but the
        # next call was routed to the same endpoint, stepped down again, and the
        # run kept losing its best strategy instead of losing it once. Measured
        # on BLADE `reading`: the same Groq rejection at step 0 and step 1.
        #
        # The endpoint is named in the error ("Upstream error from Groq"), so
        # the one that failed can be taken out of the funnel without touching
        # any other. `quarantine_endpoint` refuses to empty it.
        _quarantine_from(detail)
        return
    # AND THE SAME RULE FOR A TRANSIENT CONDITION, which is the one that wrote
    # PERMANENT damage. An oversized prompt and a 429 are facts about this
    # request; what is written here is believed forever, because
    # `record_supported` refuses to re-promote anything `record_unsupported`
    # wrote. Without this line one long prompt walked the whole ladder and
    # stripped `supports_response_schema`, `supports_tools` and
    # `supports_json_mode` off the model for the life of the workspace.
    # See `_CONTEXT_ERRORS`.
    if any(marker in lowered for marker in _CONTEXT_ERRORS + _RATE_LIMIT_ERRORS):
        logger.warning(
            "Not demoting %s: the rejection is about the SIZE of this request or a rate "
            "limit, neither of which says anything about what the model supports (%s)",
            feature, detail[:200]
        )
        return
    # AND THE AUTH GUARD LIVES HERE, not only at the one call site that checks
    # it. The whole defence against the documented poisoning -- a transient 401
    # persisting `supports_tools: false` for the life of the workspace -- rested
    # on a single `if` in `_complete`, so the next caller of `_demote`
    # reintroduces the bug. This is the function that WRITES, so this is where
    # the rule belongs.
    #
    # The BROAD markers count here even though `_is_auth_error` discounts them
    # when a feature is named: classification chooses what to tell the operator
    # about one call, this chooses what is believed about the model forever, and
    # the two fail in opposite directions on purpose.
    if any(marker in lowered for marker in _AUTH_ERRORS + _AUTH_ERRORS_BROAD):
        logger.warning(
            "Not demoting %s: the rejection reads as a credential problem, which says "
            "nothing about what the model supports (%s)", feature, detail[:200]
        )
        return
    record_unsupported(provider, model, feature, detail)


def _promote(provider: str, model: Optional[str], strategy: str) -> None:
    feature = _STRATEGY_FEATURE.get(strategy)
    if feature:
        record_supported(provider, model, feature)
