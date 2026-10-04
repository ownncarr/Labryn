import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Optional
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
try:  # LangChain's BaseChatModel is still pydantic-v1 shaped in this env.
    from pydantic.v1 import Field
except Exception:  # pragma: no cover - pydantic v1 installs expose only this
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


class NoModelAvailableError(RuntimeError):
    """Raised when no real provider can be reached and mocking is not permitted."""


class DirectOpenAICompatibleChatModel(BaseChatModel):
    """Minimal OpenAI-compatible chat client used when LangChain packages drift.

    Labrynn's provider seam is the OpenAI-compatible HTTP protocol, not the
    importability of one optional adapter package. OpenRouter, local vLLM,
    Ollama-compatible gateways and OpenAI-compatible enterprise proxies all
    expose `/chat/completions`; if `langchain_openai` and `langchain_core` are
    version-skewed, falling back to the canned mock is a harness failure.
    """

    model_name: str
    api_key: str
    base_url: str
    temperature: float = 0.2
    max_tokens: int = 4096
    timeout: int = 180
    request_kwargs: dict[str, Any] = Field(default_factory=dict)
    tool_defs: list[dict[str, Any]] = Field(default_factory=list)
    tool_choice_name: Optional[str] = None

    @property
    def _llm_type(self) -> str:
        return "direct-openai-compatible-chat-model"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"model_name": self.model_name, "base_url": self.base_url}

    def bind(self, **kwargs: Any) -> "DirectOpenAICompatibleChatModel":  # type: ignore[override]
        merged = dict(self.request_kwargs)
        merged.update(kwargs)
        return self.copy(update={**self._langchain_runtime_fields(), "request_kwargs": merged})

    def bind_tools(
        self,
        tools: list[dict[str, Any]],
        *,
        tool_choice: Optional[str] = None,
        **kwargs: Any,
    ) -> "DirectOpenAICompatibleChatModel":
        model = self.copy(update={
            **self._langchain_runtime_fields(),
            "tool_defs": list(tools or []),
            "tool_choice_name": tool_choice,
        })
        return model.bind(**kwargs) if kwargs else model

    def _langchain_runtime_fields(self) -> dict[str, Any]:
        """Preserve BaseChatModel runtime fields across pydantic-v1 copies."""
        return {
            name: getattr(self, name, None)
            for name in (
                "callbacks", "tags", "metadata", "verbose", "cache",
                "rate_limiter", "disable_streaming",
            )
        }

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        import httpx

        body: dict[str, Any] = {
            "model": self.model_name,
            "messages": [_wire_message(m) for m in messages],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if stop:
            body["stop"] = stop
        extra = dict(self.request_kwargs)
        extra.update(kwargs)
        extra_body = extra.pop("extra_body", None)
        body.update({k: v for k, v in extra.items() if v is not None})
        if isinstance(extra_body, dict):
            body.update(extra_body)
        if self.tool_defs:
            body["tools"] = self.tool_defs
            if self.tool_choice_name:
                body["tool_choice"] = {
                    "type": "function",
                    "function": {"name": self.tool_choice_name},
                }

        url = self.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        response = httpx.post(url, headers=headers, json=body, timeout=float(self.timeout))
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(f"{exc.response.status_code} {exc.response.text[:800]}") from exc
        payload = response.json()
        choice = (payload.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        tool_calls = []
        for call in message.get("tool_calls") or []:
            fn = call.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    pass
            tool_calls.append({
                "id": call.get("id") or "",
                "name": fn.get("name") or "",
                "args": args,
            })
        ai = AIMessage(
            content=message.get("content") or "",
            tool_calls=tool_calls,
            response_metadata={
                "model": payload.get("model") or self.model_name,
                "finish_reason": choice.get("finish_reason"),
                "token_usage": payload.get("usage") or {},
            },
        )
        return ChatResult(generations=[ChatGeneration(message=ai)])


def _wire_message(message: BaseMessage) -> dict[str, Any]:
    role = getattr(message, "type", "") or ""
    if role == "human":
        role = "user"
    elif role == "ai":
        role = "assistant"
    elif role not in {"system", "user", "assistant", "tool"}:
        role = "user"
    content = getattr(message, "content", "")
    return {"role": role, "content": content if isinstance(content, str) else str(content)}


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


def mock_has_fired() -> bool:
    """True only once a turn has actually been answered by the canned mock.

    `USE_MOCK_FALLBACK` is a POLICY ("if every provider fails, answer with the
    mock rather than erroring"). Whether output IS canned is a different fact,
    and a user acts on them differently: the policy is a configuration note,
    the event means what you are reading was not reasoned. A status chip wired
    to the policy warns continuously while a real model is working, which
    trains the user to ignore the one chip that has to be believed on the day
    it matters — and today it renders identically in both cases, so it cannot
    report the event it exists for.

    `get_llm` is the only writer: it sets provider="mock" on the fallback path
    and the real provider name otherwise. The module-level default is "none",
    so this is False before anything has run, which is correct — nothing has
    been faked yet.
    """
    return _ACTIVE_MODEL.get("provider") == "mock"


#: What the LAST completed turn actually was. `_ACTIVE_MODEL` records what
#: `get_llm` CONSTRUCTED, which is a different fact and the wrong one for a
#: How long one provider request may take before the run gives up on it.
#:
#: MEASURED: a DABstep run stopped dead after a 3-millisecond `read_file` and
#: sat there for 45 minutes. No CPU was burning, no sandbox was running, no
#: files were being written — an HTTP request had been issued and never
#: returned, and not one of the three clients below was constructed with a
#: timeout, so there was nothing to end it. The run held its budget, its
#: workspace and the benchmark behind it indefinitely.
#:
#: Generous rather than tight: a long structured completion over a big prompt
#: legitimately takes a while, and killing honest work to catch a hang would be
#: the worse trade. What it must not be is absent.
def _request_timeout_seconds() -> int:
    """How long one provider request may run before it is treated as failed.

    Read from settings at client construction time so a benchmark process can
    lower it with `LLM_REQUEST_TIMEOUT_SECONDS=30` without changing source.
    """
    try:
        value = int(getattr(settings, "LLM_REQUEST_TIMEOUT_SECONDS", 180) or 180)
    except (TypeError, ValueError):
        return 180
    return max(1, value)

#: How OpenRouter should choose WHO serves each call.
#:
#: Left unset it picks per request, and MEASURED on four identical calls it used
#: three different providers (CoreWeave, DekaLLM, SiliconFlow). That is not a
#: cosmetic detail: a prompt-prefix cache lives on ONE provider, so a run that
#: bounces between them pays the full prefix every turn. The observed cache hit
#: rate across a real run was 0.1% -- 64 cached tokens out of 44,963 -- and the
#: harness had done its half correctly (stable prefix first, in its own
#: SystemMessage, byte-identical across turns).
#:
#: NOT SORTED BY PRICE. That was tried, measured as "33% cheaper", and was
#: WRONG -- the measurement counted what the calls cost and never checked that
#: the responses were usable.
#:
#: MEASURED, 4 identical structured-output calls each way:
#:
#:     sort=price   3 of 4 returned content 'None'   (all served by the
#:                  cheapest endpoint, which declares `structured_outputs:
#:                  true` and does not honour it)
#:     default      4 of 4 returned valid JSON
#:
#: A provider's own declaration is not evidence that it works -- the same
#: lesson `record_unsupported` is built on ("Registries lag; a 400 is the only
#: honest source of truth"). Price-sorting overrode OpenRouter's default
#: routing, which already weighs each endpoint's error rate and uptime, and
#: that weighting is exactly the signal that catches an endpoint returning
#: nothing. A run that cannot parse its own model's reply costs infinitely more
#: than one that pays full rate, so the cheap lever is left alone.
#:
#: `require_parameters` is what remains, and it is a real guard rather than a
#: preference: it refuses any endpoint that does not accept the parameters this
#: request actually carries, so a structured-output call can never be routed to
#: an endpoint with no structured-output support (two of the fourteen serving
#: this model have none). Derived from the request, not a list of names.
#:
#: FALLBACKS STAY ON. One provider's outage must not be a dead harness.
#:
#: `ignore` carries the one thing neither of the above can express: an endpoint
#: that DECLARES a capability and does not honour it. See
#: `OPENROUTER_IGNORE_PROVIDERS` -- a setting, because which endpoints are
#: broken is perishable fact rather than logic.


#: Upstream endpoints this PROCESS has watched reject a call for a reason that
#: belongs to the endpoint rather than to the model. Added at runtime, unioned
#: into `_routing()`'s `ignore`, and never persisted: it is a fact about who
#: served a request today, not about a vendor's model.
#:
#: MEASURED, BLADE `reading` on gpt-oss-20b: Groq, reached through OpenRouter,
#: validates tool calls strictly and failed the whole call --
#: "attempted to call tool 'read_file' which was not in request.tools" -- where
#: other endpoints for the SAME model return the response and `_unwrap_channel`
#: reads the name out of the envelope. The ladder already steps down to a
#: toolless strategy, and `_demote` already refuses to write anything about the
#: model. What neither does is stop the NEXT call landing on the same endpoint,
#: so every call re-paid the step-down and the run lost its best strategy
#: repeatedly rather than once.
_QUARANTINED: set[str] = set()

#: THE RUN'S OWN, when there is one. `_QUARANTINED` above is process-wide, and a
#: process serves more than one run: two concurrent investigations shared its
#: routing decisions in both directions -- A's quarantine narrowed B's funnel,
#: and B starting up CLEARED A's mid-flight.
#:
#: A ContextVar is per-task, which is the same boundary a run has under the
#: async server, so each run accumulates its own and neither can reach the
#: other's. The process-wide set remains as a CACHE: an endpoint this process
#: has already watched reject the harness is worth avoiding on the next run's
#: first call too, before that run has learned anything itself.
_RUN_QUARANTINE: "ContextVar[Optional[set[str]]]" = ContextVar(
    "labrynn_run_quarantine", default=None)

#: Never let the funnel be emptied. `_routing`'s own history is the reason:
#: `require_parameters` took 14 endpoints to 0 and "every run died with a 404
#: before its first step". A quarantine is a preference between endpoints, and
#: past a few entries it stops being that and becomes an outage.
_MAX_QUARANTINED = 3


def begin_run_quarantine() -> set[str]:
    """Give the calling run its own quarantine set and return it.

    Seeded from the process-wide cache rather than empty: what this process has
    already watched an endpoint do is the best available guess for a run that
    has not made a call yet, and re-learning it costs a step-down.

    No reset. A ContextVar is per-task, so the next run in this task simply sets
    its own and a run in another task never saw this one -- which is the whole
    isolation being bought. `run_quarantine` is the scoped form for callers that
    want the old value back.
    """
    own = set(_QUARANTINED)
    _RUN_QUARANTINE.set(own)
    return own


@contextmanager
def run_quarantine() -> "Iterator[set[str]]":
    """`begin_run_quarantine`, restored on the way out. For tests and for a
    caller that runs something inside its own scope and then carries on."""
    token = _RUN_QUARANTINE.set(set(_QUARANTINED))
    try:
        yield _RUN_QUARANTINE.get()
    finally:
        _RUN_QUARANTINE.reset(token)


def quarantine_endpoint(name: str) -> bool:
    """Stop routing to `name` for the rest of this run. True if it took."""
    cleaned = str(name or "").strip()
    if not cleaned or cleaned.lower() in {"openrouter", "unknown"}:
        return False
    # The run's set when a run owns one, the process cache otherwise -- a call
    # made outside any run (a health probe, a script) still learns something
    # worth keeping, it just has nowhere run-scoped to put it.
    target = _RUN_QUARANTINE.get()
    if target is None:
        target = _QUARANTINED
    if cleaned in target or len(target) >= _MAX_QUARANTINED:
        return False
    target.add(cleaned)
    # AND THE CACHE, so the next run does not re-learn it by spending a
    # step-down. The cap applies to each independently; the cache filling up
    # must not stop a run recording what it just measured.
    if len(_QUARANTINED) < _MAX_QUARANTINED:
        _QUARANTINED.add(cleaned)
    logger.warning("quarantined upstream endpoint: %s", cleaned)
    return True


def quarantined_endpoints() -> tuple[str, ...]:
    """What is being routed around right now -- this run's, or the cache."""
    own = _RUN_QUARANTINE.get()
    return tuple(sorted(_QUARANTINED if own is None else own))


def clear_quarantine() -> None:
    """Forget every runtime quarantine. For tests, and for an operator who has
    fixed the endpoint. A RUN no longer needs this -- `run_quarantine` gives it
    its own set, so starting one cannot wipe another's mid-flight."""
    _QUARANTINED.clear()
    own = _RUN_QUARANTINE.get()
    if own is not None:
        own.clear()


def _routing() -> dict:
    """The `provider` block sent with every OpenRouter call.

    Built per client rather than held as a constant so an operator changing
    `OPENROUTER_IGNORE_PROVIDERS` does not need a code change to take effect --
    and so a runtime quarantine added mid-run reaches the NEXT call. `_resolve`
    calls `get_llm` once per completion, so that is the granularity available.
    """
    # NO `require_parameters`. It was tried and it emptied the routing funnel:
    # 14 endpoints -> 13 (regional) -> 12 (ignored) -> 0 at "Filter by
    # Parameters", and every run died with a 404 before its first step. The
    # harness sends at least one parameter that no endpoint for this model
    # DECLARES, even though endpoints serve it fine in practice -- so requiring
    # declarations is stricter than requiring the thing to work.
    #
    # It looked safe because it was tested with a hand-built minimal request
    # rather than the client the harness actually uses. The narrow guard that
    # does hold -- refusing endpoints measured to return nothing -- is `ignore`.
    block: dict = {"allow_fallbacks": True}
    ignored = [p.strip() for p in
               str(getattr(settings, "OPENROUTER_IGNORE_PROVIDERS", "") or "").split(",")
               if p.strip()]
    # The operator's list and what this process measured, in that order. Both
    # are "endpoints that do not work for us"; the difference is only that one
    # was learned an hour ago and the other five minutes ago.
    for name in quarantined_endpoints():
        if name not in ignored:
            ignored.append(name)
    if ignored:
        block["ignore"] = ignored
    return block


#: status display: `ChatGoogleGenerativeAI(...)` constructs perfectly well with
#: a dead key, and the 401 only arrives at invoke — so a product serving
#: heuristic answers on a revoked key reported "Configured", a green dot, and
#: no warning chip at all. Construction is also STICKY: one mock resolution
#: pinned the warning on forever, and one later success cleared it while
#: mock-authored replies were still on screen.
#:
#: This records the turn instead, which is the thing the user is looking at.
_LAST_TURN: dict[str, Any] = {"answered": None, "source": "", "reason": ""}


def record_turn(*, answered: bool, source: str = "", reason: str = "") -> None:
    """Record whether the turn just finished was answered by a real model.

    Called from exactly one place — `llm.client.complete`, the single public
    entry point — so there is no second definition of "answered" to drift.
    """
    _LAST_TURN.update(answered=bool(answered), source=str(source or ""),
                      reason=str(reason or "")[:400])


def last_turn() -> dict[str, Any]:
    """The last turn's outcome, or `answered: None` if none has run yet.

    None is a third state and must not be collapsed into False: "no turn has
    run" is not "the last turn failed", and a status chip that warns before the
    user has asked anything is the same false alarm in a new spelling.
    """
    return dict(_LAST_TURN)

#: Output room reserved for a structured answer.
#:
#: An agent action is ~60-200 tokens of JSON. The rest of this is headroom for
#: providers that spend output tokens REASONING before they answer: a measured
#: gemini-3.6-flash call produced 2,547 output tokens of which 2,393 were
#: reasoning. With no cap the provider default applied, the reasoning ran long,
#: and the JSON was truncated mid-object — which arrived as
#: `schema_failure: response truncated at the output token limit` and killed a
#: run that had already measured three things.
#:
#: Deliberately generous rather than tight: too small truncates the answer,
#: which is the failure this exists to stop, and unused output tokens cost
#: nothing.
MAX_OUTPUT_TOKENS = 8192


def _output_cap(provider: str, model: str) -> int:
    """What this model will actually let the answer be, not a flat guess.

    MEASURED, alpha task 01A: `response truncated at the output token limit;
    result would be incomplete: response contained no parseable JSON`. An
    ordinary action is ~450 output tokens, so 8,192 is enormous for one -- but
    a FINISH turn carries the whole report in its `answer` field, and reasoning
    tokens are spent from the same budget before a single character of it is
    written. On the turn that matters most, 8,192 is tight.

    THE SAME DEFECT AS THE WINDOW, in the other direction. `detect_window`
    ignored the capability registry and returned 32,000 on every provider; this
    ignored it and sent 8,192 to a model that allows 65,536. A registry nothing
    reads is a registry that is wrong for free.

    Falls back to the constant when the model is unknown, which is the honest
    answer: too small truncates an answer, and asking for more than a provider
    allows is a 400 on every call.
    """
    from app.engines.llm.capabilities import capabilities_for

    caps = capabilities_for(provider, model)
    known = caps.max_output_tokens
    cap = max(MAX_OUTPUT_TOKENS, int(known)) if isinstance(known, int) and known > 0 else MAX_OUTPUT_TOKENS

    # THE OUTPUT SHARES THE WINDOW WITH THE PROMPT, and a provider counts both
    # against the same limit BEFORE it starts generating. So the model's
    # standalone maximum is not a legal request -- it is only legal for an empty
    # prompt.
    #
    # MEASURED, DABstep 1273: gpt-oss-20b allows 117,964 output tokens in a
    # 131,072 window. The harness asked for all of it, and as soon as the
    # transcript passed ~13,000 tokens every call returned
    # "you requested about 132394 tokens (14430 of text input, 117964 in the
    # output)". The run died at step 3, and would have died at step 3 of every
    # run, on a model that was working perfectly.
    #
    # This is a REGRESSION FROM THE CATALOGUE WIRING, not an old bug: before the
    # board was consulted `max_output_tokens` was None here and the flat 8,192
    # fallback happened to be safe. Reading a real number made the arithmetic
    # wrong, which is the honest hazard of replacing a conservative default with
    # a true one.
    #
    # HALF THE WINDOW, DERIVED, NOT PER-MODEL. The split has to hold for a model
    # nobody has configured by hand -- that is what plug-and-play means -- so it
    # is a fraction of whatever window the model reports rather than a table of
    # exceptions. Half leaves a prompt as large as the answer, which is the
    # correct shape for an agent loop whose transcript grows every turn; the
    # floor keeps a small-window model's answer usable.
    window = _window_for(provider, model)
    if window:
        cap = min(cap, max(MAX_OUTPUT_TOKENS, window // 2))
    return cap


def _window_for(provider: str, model: str) -> int:
    """This model's context window, or 0 when nothing knows it.

    0 rather than a default: the caller must be able to tell "the window is
    small" from "nobody said", and only the second one justifies leaving the
    output cap alone.
    """
    from app.engines.llm.capabilities import capabilities_for

    caps = capabilities_for(provider, model)
    window = caps.max_input_tokens
    if isinstance(window, int) and window > 0:
        return window
    override = getattr(settings, "CONTEXT_WINDOW_TOKENS", 0)
    return int(override) if isinstance(override, int) and override > 0 else 0



def _resolve_provider(model: str) -> Optional[str]:
    """Decide which provider to use.

    Routing on substrings of the model name alone silently disables every
    provider whenever DEFAULT_MODEL is something like 'mock-labrynn-agent'
    (which the shipped .env.example sets), so key presence is also honoured.
    """
    from app.engines.llm.providers import configured_specs, spec_for_key

    # 1. AN EXPLICIT ENDPOINT WINS. An operator who names a base URL has stated
    #    their intent more precisely than any inference could, and this is the
    #    path that reaches a host nothing in this codebase has heard of.
    if settings.LLM_BASE_URL and (settings.LLM_API_KEY or _any_key()):
        return "custom"

    reachable = configured_specs(settings)
    if not reachable:
        return None

    # 2. THE MODEL ID, only where it is genuine evidence. A `vendor/model` id is
    #    an OpenRouter id -- "anthropic/claude-opus-5" belongs to OpenRouter and
    #    NOT to Anthropic, which is the one case a naive name match gets
    #    catastrophically wrong (a key sent to the wrong vendor's API).
    names = {s.name for s, _ in reachable}
    if "/" in model and "openrouter" in names:
        return "openrouter"

    # 3. THE KEY DECIDES. Substring tests on the model name are gone: they could
    #    not route an unknown model, and a name is not evidence of who serves
    #    it. Where several keys are configured, `configured_specs` has already
    #    put the most specific first.
    #
    #    A model id that names a vendor still breaks the tie among keys that are
    #    actually present -- "claude-opus-5" with both an Anthropic and an
    #    OpenAI key configured means Anthropic -- but it can never select a
    #    provider whose key is missing.
    lowered = model.lower()
    for spec, _key in reachable:
        if spec.name in lowered or any(
            hint in lowered for hint in _VENDOR_HINTS.get(spec.name, ())
        ):
            return spec.name
    return reachable[0][0].name


def _endpoint_for(provider: str) -> Optional[tuple[str, str]]:
    """(base_url, api_key) for an OpenAI-compatible provider, else None.

    None means "not reachable this way" -- either a native-SDK provider
    (Anthropic, Google) whose own branch handles it, or nothing configured.
    Returning the pair rather than setting globals keeps `get_llm` honest about
    where a call is actually going, which the log line then states.
    """
    from app.engines.llm.providers import spec_for_key, spec_for_name

    if provider == "custom":
        key = str(settings.LLM_API_KEY or "")
        if not key:
            # An explicit endpoint with no generic key: use whichever dedicated
            # key is set, so `LLM_BASE_URL` alone can redirect an existing
            # deployment at a proxy without re-entering its key.
            from app.engines.llm.providers import configured_specs

            reachable = configured_specs(settings)
            key = reachable[0][1] if reachable else ""
        return (str(settings.LLM_BASE_URL), key) if key else None

    spec = spec_for_name(provider)
    if not spec or not spec.openai_compatible:
        return None

    key = str(getattr(settings, spec.settings_key, "") or "") if spec.settings_key else ""
    if not key:
        generic = str(settings.LLM_API_KEY or "")
        if generic and spec_for_key(generic) is spec:
            key = generic
    if not key:
        return None

    # A per-provider base-url override, where one exists, beats the table: an
    # operator behind a proxy needs to redirect a KNOWN provider too.
    base = str(getattr(settings, f"{spec.name.upper()}_BASE_URL", "") or "") or spec.base_url
    return (base, key) if base else None


def _any_key() -> bool:
    from app.engines.llm.providers import SPECS

    return any(getattr(settings, s.settings_key, "") for s in SPECS if s.settings_key)


#: Words in a MODEL ID that point at a provider, used only to break a tie
#: between keys that are already configured -- never to select one that is not.
#:
#: Derived-ish rather than exhaustive on purpose: an unknown model reaching an
#: unknown provider is the normal case now, and it resolves by key instead.
_VENDOR_HINTS: dict[str, tuple[str, ...]] = {
    "openai": ("gpt", "o1-", "o3-", "o4-"),
    "anthropic": ("claude",),
    "google": ("gemini", "gemma"),
    "groq": ("llama", "mixtral"),
}


#: The model id used when DEFAULT_MODEL is a placeholder that the resolved
#: provider would reject (the shipped .env.example sets 'mock-labrynn-agent').
_PROVIDER_DEFAULT_MODEL = {
    "openai": "gpt-4o",
    "anthropic": "claude-sonnet-5",
    "google": "gemini-3.6-flash",
    # A cheap, widely available id to fail over to. It is only ever used when
    # DEFAULT_MODEL is a placeholder; a real OpenRouter id passes through
    # untouched -- see `_target_model`.
    "openrouter": "openai/gpt-4o-mini",
}


def _target_model(provider: str, model: str) -> str:
    """The model id that will actually be sent to `provider`."""
    # THE ID IS THE OPERATOR'S. It is rewritten in exactly one case: the shipped
    # .env.example sets a PLACEHOLDER ("mock-labrynn-agent") that no provider
    # would accept, and substituting a working default there is the difference
    # between a first run that works and one that 400s.
    #
    # Everything else passes through VERBATIM -- including ids for providers
    # this file has never heard of, which is the whole point of plug-and-play.
    # Rewriting an id the operator actually chose would silently run a different
    # model than they asked for; in a model comparison that invalidates the
    # experiment without a single visible error.
    if not _is_placeholder(model):
        return model
    return _PROVIDER_DEFAULT_MODEL.get(provider, model)


#: Model ids in the shipped example config that are not real models anywhere.
#: Listed rather than pattern-matched: "does this look fake?" would eventually
#: reject somebody's real model, and the cost of missing one is a clear 400 from
#: the provider rather than a silent substitution.
_PLACEHOLDER_MODELS = frozenset({
    "mock-labrynn-agent", "mock-labrynn-reasoner", "mock", "none", "",
    "your-model-here", "changeme",
})


def _is_placeholder(model: str) -> bool:
    return str(model or "").strip().lower() in _PLACEHOLDER_MODELS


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
            "isMock": mock_has_fired(),
            "lastTurn": last_turn(),
        }
    return {
        "provider": provider,
        "model": _target_model(provider, model),
        "configured": True,
        "source": "environment",
        "reason": "",
        "mockFallback": bool(settings.USE_MOCK_FALLBACK),
        "isMock": mock_has_fired(),
        "lastTurn": last_turn(),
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

    # ONE BRANCH FOR EVERY OPENAI-COMPATIBLE HOST.
    #
    # OpenRouter, Groq, Together, Fireworks, Cerebras, xAI, Perplexity, NVIDIA,
    # DeepInfra, OpenAI itself, and any endpoint named by `LLM_BASE_URL` -- a
    # local Ollama, a vLLM server, an enterprise gateway -- all speak the same
    # wire protocol, so they all get the same client, and with it every repair,
    # budget and schema path the harness has. Supporting a new one is a row in
    # `providers.SPECS` or a URL in `.env`, never an edit here.
    endpoint = _endpoint_for(provider)
    if endpoint:
        base_url, api_key = endpoint
        target = _target_model(provider, model)
        try:
            from langchain_openai import ChatOpenAI

            kwargs: dict[str, Any] = dict(
                model=target, api_key=api_key, base_url=base_url,
                temperature=temperature,
                # Asked about the id AS GIVEN: an output cap is a property of
                # the model, not of who is serving it.
                max_tokens=_output_cap(provider, target),
                timeout=_request_timeout_seconds(),
            )
            # `extra_body`, NOT `model_kwargs`. The latter is spread into
            # `Completions.create()`, which rejects any argument the OpenAI SDK
            # does not define -- and `provider` is OpenRouter's extension, not
            # OpenAI's. It raised TypeError before a single token was sent, so
            # every run died at `schema_failure` with 0 calls. Extra body fields
            # pass through to the endpoint untouched, which is what a vendor
            # extension needs. Sent ONLY to OpenRouter: another host would
            # reject a field it has never defined.
            if provider == "openrouter":
                kwargs["extra_body"] = {"provider": _routing()}

            llm = ChatOpenAI(**kwargs)
            _ACTIVE_MODEL.update(provider=provider, model=target,
                                 is_mock=False, reason="ok")
            logger.info("LLM resolved: %s/%s via %s", provider, target, base_url)
            return llm
        except Exception as e:
            logger.warning(
                "Failed to initialize %s LangChain client: %s; trying direct OpenAI-compatible client",
                provider, e,
            )
            try:
                llm = DirectOpenAICompatibleChatModel(
                    model_name=target,
                    api_key=api_key,
                    base_url=base_url,
                    temperature=temperature,
                    max_tokens=_output_cap(provider, target),
                    timeout=_request_timeout_seconds(),
                    request_kwargs=(
                        {"extra_body": {"provider": _routing()}}
                        if provider == "openrouter" else {}
                    ),
                )
                _ACTIVE_MODEL.update(provider=provider, model=target,
                                     is_mock=False, reason="direct_openai_compatible")
                logger.info("LLM resolved directly: %s/%s via %s", provider, target, base_url)
                return llm
            except Exception as direct:
                failure_reason = f"{provider} init failed: {e}; direct client failed: {direct}"
                logger.warning("Failed to initialize %s direct client: %s", provider, direct)

    elif provider == "openai":
        target = _target_model("openai", model)
        try:
            from langchain_openai import ChatOpenAI

            llm = ChatOpenAI(model=target, api_key=settings.OPENAI_API_KEY,
                             temperature=temperature, max_tokens=_output_cap(provider, target),
                             timeout=_request_timeout_seconds())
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

            llm = ChatAnthropic(model=target, api_key=settings.ANTHROPIC_API_KEY,
                                temperature=temperature, max_tokens=_output_cap(provider, target),
                                timeout=_request_timeout_seconds())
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
                model=target, google_api_key=settings.GEMINI_API_KEY, temperature=temperature,
                max_output_tokens=_output_cap("google", target),
                timeout=_request_timeout_seconds()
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
