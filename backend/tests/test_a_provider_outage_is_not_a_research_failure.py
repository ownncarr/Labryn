"""A provider outage is infrastructure. It must not end a run as research failure.

WHAT WAS WRONG, AND IT WAS REACHABILITY RATHER THAN ABSENCE. Both mechanisms
already existed at `6d3672c`:

  * `llm_factory._QUARANTINED` + `_routing()` -- take a named upstream endpoint
    out of the funnel.
  * `llm.client._BREAKER` -- stop calling a provider that keeps failing.

Neither could act on what the failing call had just learned. `_routing()` is
rebuilt inside `_resolve()`, which `_complete` calls ONCE, so a quarantine
reaches the NEXT completion; and `_BREAKER_THRESHOLD` is 3, so the breaker opens
on the third failure. `AgentLoop._next_action` returns None on the FIRST non-ok
result, which ends the run. A run that dies at step 0 makes exactly one
completion, so both mechanisms were "help the next call" in a path with no next
call.

GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY. The domain here is the provider
ecosystem, because that is where a fix could overfit: a rule keyed to one
vendor's wording, one endpoint's name or one model's id is a rule that learned a
vendor rather than the operation. Every behaviour below is parameterised over
two ecosystems whose provider names, model ids, endpoint names, error phrasings
and tool names have no token in common:

    ecosystem A   provider `cormorant`   model `tidewater-8b`   endpoint Saltmarsh
    ecosystem B   provider `obsidian`    model `quarry-30b`     endpoint Granite

Pass on one and fail on the other would mean the layer learned a vendor.
"""

from __future__ import annotations

from typing import Any, Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.engines import llm_factory
from app.engines.llm import LEDGER, LabrynnLLM, reset_breaker
from app.engines.llm import client as client_module
from app.engines.llm.budget import Budget

SCHEMA = {
    "type": "object",
    "properties": {"finding": {"type": "string"}},
    "required": ["finding"],
    "additionalProperties": False,
}

#: (label, provider, model, endpoint, a 5xx in that ecosystem's own words,
#:  an answer that satisfies SCHEMA)
ECOSYSTEMS = [
    (
        "saltmarsh",
        "cormorant",
        "tidewater-8b",
        "Saltmarsh",
        "Upstream error from Saltmarsh: Internal Server Error (500)",
        '{"finding": "the tide gauge series is complete"}',
    ),
    (
        "granite",
        "obsidian",
        "quarry-30b",
        "Granite",
        "Upstream error from Granite: error code: 503 - upstream service unavailable",
        '{"finding": "the shift ledger balances"}',
    ),
]
IDS = [e[0] for e in ECOSYSTEMS]


class _Scripted(BaseChatModel):
    """Replays a script. An `Exception` entry is raised instead of answered."""

    script: list = Field(default_factory=list)
    calls: int = 0
    bind_raises: Optional[Any] = None

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        step = self.script.pop(0) if self.script else {"content": "{}"}
        if isinstance(step, Exception):
            raise step
        message = AIMessage(
            content=step.get("content", ""),
            tool_calls=step.get("tool_calls", []),
            additional_kwargs=step.get("extra", {}),
        )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(self, tools, **kwargs):
        if self.bind_raises is not None:
            raise self.bind_raises
        return self.bind(tools=tools, **kwargs)

    def bind(self, **kwargs):
        if self.bind_raises is not None:
            raise self.bind_raises
        return super().bind(**kwargs)

    @property
    def _llm_type(self) -> str:
        return "scripted"


@pytest.fixture()
def ecosystem(monkeypatch, temp_workspace):
    """Install a scripted provider and give this test its OWN quarantine set.

    `_QUARANTINED` and `_BREAKER` are process globals and have been measured
    leaking between tests (BUILD_HYGIENE). `run_quarantine()` is the scoped form
    the factory already provides; using it means one test's routing decisions
    cannot decide another test's routing, which is the measurement hazard as
    much as the bug.
    """
    reset_breaker()
    LEDGER.reset()
    llm_factory.clear_quarantine()

    def install(script, provider, model, *, bind_raises=None):
        obj = _Scripted(script=list(script), bind_raises=bind_raises)
        monkeypatch.setattr(llm_factory, "get_llm", lambda *a, **k: obj)
        monkeypatch.setattr(
            llm_factory,
            "describe_active_model",
            lambda: {"provider": provider, "model": model, "is_mock": False, "reason": "ok"},
        )
        return obj

    with llm_factory.run_quarantine():
        yield install
    reset_breaker()
    llm_factory.clear_quarantine()


# ---------------------------------------------------------------------------
# 1. THE HEADLINE. A blip at step 0 no longer ends the run.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_a_transport_failure_is_rerouted_and_the_second_attempt_answers(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """Mutant: delete the `kind == "transport"` retry in `complete()`.

    The result is then `ok=False, kind="transport"` and the run dies at step 0
    holding no measurement -- which is the shape this whole item exists for.
    """
    fake = ecosystem([Exception(outage), {"content": answer}], provider, model)

    result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.ok is True, result.reason
    assert result.data == {"finding": answer.split('"finding": "')[1].rstrip('"}')}
    assert fake.calls == 2, "the second attempt was never made"
    assert any("retried once after a provider transport failure" in n for n in result.notes)


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_the_endpoint_named_by_the_outage_leaves_the_routing_funnel(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """Mutant: remove `_quarantine_from(error.detail)` from the transport branch.

    `quarantined_endpoints()` is then empty and the retry is served by the same
    sick upstream -- a retransmission rather than a reroute.
    """
    ecosystem([Exception(outage), {"content": answer}], provider, model)

    LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert endpoint in llm_factory.quarantined_endpoints()


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_an_outage_that_names_no_endpoint_removes_no_capacity_but_is_still_retried(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """THE FALSE-POSITIVE GUARD, and it is the reason this is not reckless.

    A dropped connection names no upstream. Guessing which endpoint served the
    call and removing it on that guess takes working capacity out of the funnel
    for nothing -- and `_routing`'s own history is what an emptied funnel cost:
    14 endpoints to 0, every run dying with a 404 before its first step. The
    retry still happens, because a retransmission is exactly right for a
    dropped connection.
    """
    ecosystem([Exception("APIConnectionError: Connection error."), {"content": answer}],
              provider, model)

    result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.ok is True
    assert llm_factory.quarantined_endpoints() == ()


# ---------------------------------------------------------------------------
# 2. THE REFUSALS. This is the whole feature: which failures are NOT the
#    provider's, measured rather than asserted in prose.
# ---------------------------------------------------------------------------
def _refuses(provider, model, endpoint):
    """(case, script kwargs, expected kind) for every failure that must NOT reroute."""
    return [
        # the provider refused a FEATURE -- the strategy ladder is the remedy
        ("capability", [Exception("400 - response_format is not supported by this model")] * 6,
         "capability"),
        # the PROMPT was too long -- every endpoint refuses it identically
        ("context", [Exception("prompt is too long: 205331 tokens > 200000 maximum")] * 6,
         "context"),
        # the provider asked for a WAIT; an immediate retry is what it said not to do
        ("rate_limit", [Exception("error code: 429 - rate limit reached")] * 6, "rate_limit"),
        # the KEY is wrong, and it is wrong at every endpoint
        ("auth", [Exception("error code: 401 - invalid_api_key")] * 6, "auth"),
        # the MODEL declined. That is research content. Rerouting it is
        # shopping for a provider that will say yes.
        ("refusal", [{"content": "", "extra": {"refusal": "I cannot help with that"}}], "refusal"),
    ]


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_only_an_infrastructure_fault_is_rerouted(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """Every other failure gets ONE attempt, and the endpoint keeps its place.

    A gate that reroutes everything has not been improved, it has been removed:
    it would quarantine a working endpoint over a bad prompt, a wrong key or the
    model's own answer, and this project has already measured a circuit breaker
    that blocked a correct call and turned a recoverable argument bug into
    permanent loss of a tool.
    """
    for case, script, expected_kind in _refuses(provider, model, endpoint):
        llm_factory.clear_quarantine()
        reset_breaker()
        fake = ecosystem(script, provider, model)

        result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

        assert result.ok is False, case
        assert result.kind == expected_kind, f"{case}: got {result.kind}"
        assert not any("retried once" in n for n in result.notes), f"{case} was rerouted"
        assert llm_factory.quarantined_endpoints() == (), f"{case} removed an endpoint"
        del fake


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_our_own_binding_bug_never_costs_a_provider_its_place(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """`local` -- the provider was never contacted.

    The named incident: passing a routing field through `model_kwargs` raised
    "got an unexpected keyword argument", was filed against the vendor, and
    removed a strategy from that model for every later run. A harness bug must
    not cost an endpoint its place either.
    """
    ecosystem([{"content": answer}], provider, model,
              bind_raises=TypeError("create() got an unexpected keyword argument 'routing'"))

    result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.kind != "transport"
    assert llm_factory.quarantined_endpoints() == ()
    assert not any("retried once" in n for n in result.notes)


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_an_open_breaker_is_not_retried_into(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """`unreachable` bills nothing and learns nothing, so it must not loop."""
    fake = ecosystem([Exception(outage)] * 12, provider, model)
    state = client_module.breaker_state(provider, model)
    state["failures"] = float(client_module._BREAKER_THRESHOLD)
    state["open_until"] = client_module.time.time() + 60.0

    result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.kind == "unreachable"
    assert fake.calls == 0, "an open breaker still reached the provider"


# ---------------------------------------------------------------------------
# 2b. THE ISOLATION THAT EXISTED AND WAS INVISIBLE.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_what_a_run_learns_about_an_endpoint_lands_in_that_run_s_own_funnel(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """Mutant: build the worker with a bare `threading.Thread` again.

    A thread starts in a FRESH context, so `_RUN_QUARANTINE` read its default
    inside every provider call and the run-scoped funnel -- added because "two
    concurrent investigations shared routing decisions in both directions" --
    could neither be read nor written from the only path that uses it. The
    quarantine fell through to the process-wide set every time, which is
    exactly the cross-run bleed it was built to stop.
    """
    ecosystem([Exception(outage), {"content": answer}], provider, model)
    own = llm_factory.begin_run_quarantine()
    assert own == set()

    LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert endpoint in own, "the completion's quarantine never reached this run's set"


# ---------------------------------------------------------------------------
# 3. THE COST OF THE RETRY IS BOUNDED AND REPORTED.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_the_reroute_is_bounded_at_one(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """A persistent outage costs two attempts, not a storm.

    The breaker then has two failures recorded from one decision, so it opens on
    the next -- faster than before, which is correct: the count is of provider
    calls that failed, and two of them did.
    """
    fake = ecosystem([Exception(outage)] * 12, provider, model)

    result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.ok is False
    assert result.kind == "transport"
    assert fake.calls == 2, f"expected exactly one reroute, got {fake.calls} calls"
    assert any("the second attempt also failed" in n for n in result.notes)


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_a_failed_reroute_still_reports_the_outage_and_not_its_aftermath(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """Mutant: let the second result win unconditionally.

    The first attempt hit the upstream; the second met whatever the degraded
    endpoint did next -- here, an empty body that fails the schema on every
    rung. Reporting the second turns "the provider is down" into "structured
    output failed on every available strategy", which `classify_stop` renders
    to the operator as *try a different model*. Wrong instruction, and this
    file has already paid for that exact mis-report once over a 401.
    """
    ecosystem([Exception(outage), {"content": ""}], provider, model)

    result = LabrynnLLM(scope="s", max_transport_retries=0, repair_attempts=0).complete(
        "q", schema=SCHEMA)

    assert result.ok is False
    assert result.kind == "transport", result.kind
    assert endpoint in result.reason
    assert "structured output failed" not in result.reason


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_the_retry_reports_what_both_attempts_cost(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """`attempts` is what the run's accounting reads back. Reporting only the
    second half would under-report a billed call -- the undercount this file
    already fixed once ("COUNTED FROM WHAT WAS ACTUALLY CALLED")."""
    ecosystem([Exception(outage), {"content": answer}], provider, model)

    result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q", schema=SCHEMA)

    assert result.attempts >= 2, result.attempts


@pytest.mark.parametrize("_l,provider,model,endpoint,outage,answer", ECOSYSTEMS, ids=IDS)
def test_the_reroute_still_passes_through_the_budget_gate(
    ecosystem, _l, provider, model, endpoint, outage, answer
):
    """The retry re-enters `_complete`, so it meets the ledger before it spends.

    STATED HONESTLY, because the first version of this test claimed more than
    is true and failed: a FAILED provider call records an empty `TokenUsage`,
    so it does not move `max_calls` or `max_total_tokens`, and a reroute after a
    transport failure is therefore free in budget terms. What bounds it is the
    retry limit of one, asserted above -- not the ceiling. The ceiling's job
    here is only that it is still consulted, which is what this asserts.
    """
    fake = ecosystem([Exception(outage), {"content": answer}], provider, model)

    result = LabrynnLLM(scope="s", max_transport_retries=0).complete(
        "q", schema=SCHEMA, budget=Budget(max_calls=0, scope="s"))

    assert result.kind == "budget"
    assert fake.calls == 0, "the ceiling was consulted after the provider, not before"
