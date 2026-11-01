"""Contract tests for the model-agnostic LLM layer.

These run entirely offline. The provider is a scripted fake, which is the only
way the abstraction is actually testable rather than aspirational: the tests
assert WHICH strategy ran, WHAT was sent on the wire, and that a degraded path
reports itself as degraded instead of inventing content.
"""
import time
from typing import Any, Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.config import settings
from app.engines import llm_factory
from app.engines.llm import (
    LEDGER,
    Budget,
    LabrynnLLM,
    PromptPlan,
    TokenUsage,
    capabilities_for,
    extract_json,
    record_unsupported,
    reset_breaker,
    to_wire_schema,
    validate,
)
from app.engines.llm import client as client_mod
from app.engines.llm.schema import null_stripped


def test_missing_selector_is_restored_only_for_one_valid_action():
    schema = {"anyOf": [
        {"type": "object", "properties": {
            "tool": {"enum": ["read_file"]}, "path": {"type": "string"},
        }, "required": ["tool", "path"]},
        {"type": "object", "properties": {
            "tool": {"enum": ["finish"]}, "answer": {"type": "string"},
        }, "required": ["tool", "answer"]},
    ]}
    message = AIMessage(content='{"path":"notes.txt"}')

    data, errors, native = client_mod._parse_structured(
        message, message.content, "prompt_extract", schema,
    )

    assert data == {"path": "notes.txt", "tool": "read_file"}
    assert errors == []
    assert native is False


def test_missing_selector_is_not_guessed_when_actions_overlap():
    schema = {"anyOf": [
        {"type": "object", "properties": {
            "tool": {"enum": ["read_file"]}, "path": {"type": "string"},
        }, "required": ["tool", "path"]},
        {"type": "object", "properties": {
            "tool": {"enum": ["read_document"]}, "path": {"type": "string"},
        }, "required": ["tool", "path"]},
    ]}
    message = AIMessage(content='{"path":"notes.txt"}')

    data, errors, _ = client_mod._parse_structured(
        message, message.content, "prompt_extract", schema,
    )

    assert data == {"path": "notes.txt"}
    assert errors

# ---------------------------------------------------------------------------
# A scripted provider. Records every bound kwarg so the tests can assert what
# actually went on the wire.
# ---------------------------------------------------------------------------


class FakeChatModel(BaseChatModel):
    script: list = Field(default_factory=list)
    calls: list = Field(default_factory=list)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append({"messages": messages, "kwargs": kwargs})
        step = self.script.pop(0) if self.script else {"content": "{}"}
        if isinstance(step, Exception):
            raise step
        if step.get("sleep"):
            time.sleep(float(step["sleep"]))
        message = AIMessage(
            content=step.get("content", ""),
            tool_calls=step.get("tool_calls", []),
            usage_metadata=step.get("usage_metadata"),
            response_metadata=step.get("response_metadata", {}),
        )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=tools, **kwargs)

    @property
    def _llm_type(self) -> str:
        return "fake"


@pytest.fixture()
def fake(monkeypatch, temp_workspace):
    """Install a scripted provider and report it as a real (non-mock) model."""
    reset_breaker()
    LEDGER.reset()
    state = {}

    def install(script, provider="openai", model="gpt-4o"):
        model_obj = FakeChatModel(script=list(script))
        state["model"] = model_obj
        monkeypatch.setattr(llm_factory, "get_llm", lambda *a, **k: model_obj)
        monkeypatch.setattr(
            llm_factory,
            "describe_active_model",
            lambda: {"provider": provider, "model": model, "is_mock": False, "reason": "ok"},
        )
        return model_obj

    install.state = state
    return install


SCHEMA = {
    "type": "object",
    "properties": {
        "evidence": {"type": "string", "minLength": 3},
        "score": {"type": "number", "minimum": 0, "maximum": 1},
    },
    "required": ["evidence", "score"],
}


def kwargs_of(model: FakeChatModel, i: int) -> dict:
    return model.calls[i]["kwargs"]


# ---------------------------------------------------------------------------
# 1. The load-bearing test: no LLM configured
# ---------------------------------------------------------------------------
def test_no_provider_returns_unavailable_and_never_content(no_llm, temp_workspace):
    """With no key the layer must produce nothing, loudly. Not plausible text."""
    result = LabrynnLLM(scope="t").complete("Summarise the churn drivers", schema=SCHEMA)

    assert result.ok is False
    assert bool(result) is False
    assert result.source == "unavailable"
    assert result.degraded is True
    assert result.text is None, "returned content with no provider configured"
    assert result.data is None
    assert "no LLM provider configured" in result.reason
    # The mock's canned placeholder must not leak through as a completion.
    assert "MOCK" not in (result.text or "")


def test_provider_call_has_a_labrynn_wall_clock_timeout(fake, monkeypatch):
    fake([{"sleep": 2, "content": '{"evidence":"late","score":0.5}'}])
    monkeypatch.setattr(client_mod, "_provider_call_timeout_seconds", lambda: 1)

    result = LabrynnLLM(
        scope="timeout",
        max_transport_retries=0,
        repair_attempts=0,
    ).complete("q", schema=SCHEMA)

    assert result.ok is False
    assert "provider call exceeded 1s wall-clock limit" in result.reason


def test_model_decision_has_a_total_wall_clock_timeout(fake, monkeypatch):
    """A turn can spend several provider calls by stepping down/repairing.
    The per-request timeout alone does not bound that logical user-visible
    decision."""
    fake([{"sleep": 2, "content": '{"evidence":"late","score":0.5}'}])
    monkeypatch.setattr(client_mod, "_provider_call_timeout_seconds", lambda: 30)
    monkeypatch.setattr(client_mod, "_model_decision_timeout_seconds", lambda: 1)

    result = LabrynnLLM(
        scope="turn-timeout",
        max_transport_retries=0,
        repair_attempts=0,
    ).complete("q", schema=SCHEMA)

    assert result.ok is False
    assert result.kind == "timeout"
    assert "model decision exceeded 1s wall-clock limit" in result.reason


def test_public_complete_has_an_outer_wall_clock_timeout(monkeypatch):
    """The public boundary returns even if the internal ladder never does."""
    monkeypatch.setattr(client_mod, "_model_decision_timeout_seconds", lambda: 1)

    def stuck(*args, **kwargs):
        time.sleep(2)
        raise AssertionError("the outer watchdog waited for the stuck call")

    monkeypatch.setattr(LabrynnLLM, "_complete", stuck)

    started = time.monotonic()
    result = LabrynnLLM(scope="outer-timeout").complete("q", schema=SCHEMA)
    elapsed = time.monotonic() - started

    assert elapsed < 1.8
    assert result.ok is False
    assert result.kind == "timeout"
    assert result.strategy == "outer_watchdog"
    assert "before completion returned" in result.reason


def test_no_provider_text_path_is_also_empty(no_llm, temp_workspace):
    result = LabrynnLLM(scope="t").complete("Any prose at all")
    assert result.ok is False
    assert result.text is None


def test_unavailable_carries_no_fabricated_usage(no_llm, temp_workspace):
    result = LabrynnLLM(scope="t").complete("hello")
    assert result.usage.total_tokens == 0
    assert result.usage.calls == 0


# ---------------------------------------------------------------------------
# 2. Budget: refuses BEFORE the provider is touched
# ---------------------------------------------------------------------------
def test_budget_refuses_before_any_provider_call(fake, monkeypatch):
    model = fake([{"content": '{"evidence":"x","score":0.5}'}])
    LEDGER.record("run-1", TokenUsage(input_tokens=900, output_tokens=100, calls=1, measured=True))

    result = LabrynnLLM(scope="run-1").complete(
        "question", schema=SCHEMA, budget=Budget(max_total_tokens=1000)
    )

    assert result.ok is False
    assert "budget refused" in result.reason
    assert model.calls == [], "provider was called after the budget was exceeded"


def test_budget_refuses_on_call_count(fake):
    model = fake([{"content": "{}"}])
    LEDGER.record("run-2", TokenUsage(calls=3, measured=True))
    result = LabrynnLLM(scope="run-2").complete("q", budget=Budget(max_calls=3))
    assert result.ok is False
    assert "max_calls" in result.reason
    assert model.calls == []


def test_budget_allows_when_under_ceiling(fake):
    fake([{"content": "fine"}])
    result = LabrynnLLM(scope="run-3").complete("q", budget=Budget(max_total_tokens=10_000))
    assert result.ok is True


# ---------------------------------------------------------------------------
# 3. Token accounting: measured vs estimated is never blurred
# ---------------------------------------------------------------------------
def test_provider_usage_is_recorded_as_measured(fake):
    fake([{
        "content": "hi",
        "usage_metadata": {
            "input_tokens": 120,
            "output_tokens": 30,
            "total_tokens": 150,
            "input_token_details": {"cache_read": 100},
        },
    }])
    result = LabrynnLLM(scope="run-4").complete("q")
    assert result.usage.measured is True
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 30
    assert result.usage.cache_read_tokens == 100
    assert LEDGER.totals("run-4").total_tokens == 150


def test_missing_usage_is_estimated_and_labelled(fake):
    fake([{"content": "hi"}])
    result = LabrynnLLM(scope="run-5").complete("q" * 400)
    assert result.usage.measured is False, "an estimate was presented as a measurement"
    assert result.usage.input_tokens > 0


def test_usage_is_recorded_even_when_parsing_fails(fake):
    fake([
        {"content": "not json", "usage_metadata": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}},
        {"content": "still not json", "usage_metadata": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}},
    ])
    result = LabrynnLLM(scope="run-6", repair_attempts=0).complete("q", schema=SCHEMA)
    assert result.ok is False
    assert LEDGER.totals("run-6").total_tokens > 0, "spent tokens vanished from the ledger"


def test_ledger_is_scoped_per_run(fake):
    fake([{"content": "a"}, {"content": "b"}])
    LabrynnLLM(scope="p/r1").complete("q")
    LabrynnLLM(scope="p/r2").complete("q")
    assert LEDGER.totals("p/r1").calls == 1
    assert LEDGER.totals("p/r2").calls == 1


# ---------------------------------------------------------------------------
# 4. Capabilities and the strategy ladder
# ---------------------------------------------------------------------------
def test_registry_model_uses_native_schema(fake):
    model = fake([{"content": '{"evidence":"abc","score":0.4}'}])
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)
    assert result.strategy == "native_schema"
    assert "response_format" in kwargs_of(model, 0)


def test_capability_lie_falls_to_tier2_and_reports_it(fake):
    """supports_response_schema=False must skip tier 1 and SAY which tier ran."""
    record_unsupported("openai", "gpt-4o", "supports_response_schema", "test")
    model = fake([{
        "content": "",
        "tool_calls": [{"name": "labrynn_result", "args": {"evidence": "abc", "score": 0.2}, "id": "1"}],
    }])

    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)

    assert result.strategy == "forced_tool"
    assert "response_format" not in kwargs_of(model, 0)
    assert kwargs_of(model, 0).get("tool_choice") == "labrynn_result"
    assert result.data == {"evidence": "abc", "score": 0.2}


def test_unknown_model_is_probed_by_use_not_by_name(fake):
    """An unregistered id is UNKNOWN, not False: the first real call is the probe."""
    caps = capabilities_for("openai", "gpt-4o-2099-01-01")
    assert caps.supports_response_schema is None
    assert caps.provenance == "default"

    fake([{"content": '{"evidence":"abc","score":0.1}'}], model="gpt-4o-2099-01-01")
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)
    assert result.strategy == "native_schema"
    # ...and what worked is remembered.
    assert capabilities_for("openai", "gpt-4o-2099-01-01").supports_response_schema is True


def test_provider_rejection_demotes_capability_and_steps_down(fake):
    model = fake([
        Exception("BadRequestError: Unsupported parameter: 'response_format' is not supported"),
        {"content": "", "tool_calls": [{"name": "labrynn_result", "args": {"evidence": "abc", "score": 0.9}, "id": "1"}]},
    ])

    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)

    assert result.ok is True
    assert result.strategy == "forced_tool"
    assert len(model.calls) == 2
    # Persisted, so the next run does not pay for the same 400.
    assert capabilities_for("openai", "gpt-4o").supports_response_schema is False
    assert capabilities_for("openai", "gpt-4o").provenance == "observed"


def test_last_tier_is_prompt_extraction_and_still_validates(fake):
    for feature in ("supports_response_schema", "supports_tools", "supports_json_mode"):
        record_unsupported("openai", "gpt-4o", feature, "test")
    fake([{"content": 'Sure!\n```json\n{"evidence":"abc","score":0.5,}\n```'}])

    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)

    assert result.strategy == "prompt_extract"
    assert result.data == {"evidence": "abc", "score": 0.5}


def test_all_tiers_exhausted_degrades_honestly(fake):
    fake([{"content": "no json here"}] * 8)
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)
    assert result.ok is False
    assert result.degraded is True
    assert result.data is None
    assert "every available strategy" in result.reason


# ---------------------------------------------------------------------------
# 5. Repair: deterministic first, then ONE error-feedback re-ask, then stop
# ---------------------------------------------------------------------------
def test_invalid_value_triggers_error_feedback_reask(fake):
    for feature in ("supports_response_schema", "supports_tools", "supports_json_mode"):
        record_unsupported("openai", "gpt-4o", feature, "test")
    model = fake([
        {"content": '{"evidence":"abc","score":9}'},   # violates maximum:1
        {"content": '{"evidence":"abc","score":0.9}'},
    ])

    result = LabrynnLLM(scope="s", repair_attempts=1).complete("q", schema=SCHEMA)

    assert result.ok is True
    assert result.attempts == 2
    # The re-ask must name the violated constraint; a blind identical retry pays
    # full price for the same failure.
    repair_text = "\n".join(str(m.content) for m in model.calls[1]["messages"])
    assert "maximum" in repair_text


def test_repairs_are_capped(fake):
    for feature in ("supports_response_schema", "supports_tools", "supports_json_mode"):
        record_unsupported("openai", "gpt-4o", feature, "test")
    model = fake([{"content": '{"evidence":"abc","score":9}'}] * 6)

    result = LabrynnLLM(scope="s", repair_attempts=1).complete("q", schema=SCHEMA)

    assert result.ok is False
    assert len(model.calls) == 2, "repair loop ran unbounded"


def test_refusal_is_not_repaired(fake):
    model = fake([
        {"content": "", "response_metadata": {"refusal": "I can't help with that."}},
        {"content": '{"evidence":"abc","score":0.1}'},
    ])
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)
    assert result.ok is False
    assert "refused" in result.reason
    assert len(model.calls) == 1, "spent a billed repair on a safety refusal"


def test_truncation_asks_for_the_rest_instead_of_discarding_it(fake):
    """A CHANGED CONTRACT, not a loosened test.

    This asserted `truncation is reported, not repaired`: one call, result
    discarded. That was the wrong trade. A cut reply is the single failure mode
    where the model did nothing wrong -- the answer was being written correctly
    and the budget ended mid-sentence -- so the tokens that produced it were
    spent to report that they were wasted.

    The harness now asks the model to continue from where it stopped and joins
    the halves. What the old test was really protecting is asserted below and
    still holds: an incomplete answer is never passed off as a complete one.
    """
    model = fake([
        {"content": '{"evidence":"ab', "response_metadata": {"finish_reason": "length"}},
        {"content": 'c","score":0.2}'},
    ])
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)

    assert result.ok is True, "the two halves make a valid object; it must be used"
    assert result.data == {"evidence": "abc", "score": 0.2}
    assert len(model.calls) == 2, "the continuation was never asked for"
    assert any("continuation" in n for n in result.notes), (
        "a stitched answer must SAY it was stitched -- it is not evidence the "
        "model can produce this in one reply"
    )


def test_a_continuation_that_does_not_finish_is_still_a_failure(fake):
    """The half the old contract was right about.

    Repairing truncation must not become a way to return something incomplete
    with `ok=True`. When the continuation is itself cut off and the joined text
    still does not satisfy the schema, the result stays unavailable and says so.
    """
    cut = {"content": '{"evidence":"ab', "response_metadata": {"finish_reason": "length"}}
    model = fake([cut, cut, cut])
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)

    assert result.ok is False
    assert "truncated" in result.reason
    # Bounded: the first call plus at most _MAX_CONTINUATIONS, never a loop.
    assert len(model.calls) <= 3, "continuation is not bounded"


# ---------------------------------------------------------------------------
# 6. Transport failure and the circuit breaker degrade, never raise
# ---------------------------------------------------------------------------
def test_transport_failure_degrades_without_raising(fake):
    fake([ConnectionError("connection reset")] * 4)
    result = LabrynnLLM(scope="s", max_transport_retries=0).complete("q")
    assert result.ok is False
    assert result.degraded is True
    assert "provider call failed" in result.reason


def test_breaker_opens_and_short_circuits(fake):
    fake([ConnectionError("connection reset")] * 20)
    client = LabrynnLLM(scope="s", max_transport_retries=0)
    for _ in range(3):
        client.complete("q")
    model = fake.state["model"]
    before = len(model.calls)

    result = client.complete("q")

    assert result.ok is False
    assert "circuit breaker open" in result.reason
    assert len(model.calls) == before, "called the provider with the breaker open"


def test_retry_is_bounded_and_uses_injected_sleep(fake):
    model = fake([ConnectionError("reset"), {"content": "ok"}])
    slept = []
    result = LabrynnLLM(scope="s", max_transport_retries=1, sleep=slept.append).complete("q")
    assert result.ok is True
    assert len(model.calls) == 2
    assert slept, "retried with no backoff at all"


# ---------------------------------------------------------------------------
# 7. Schema portability: strip for the wire, enforce locally
# ---------------------------------------------------------------------------
def test_wire_schema_contains_no_unportable_keyword(fake):
    model = fake([{"content": '{"evidence":"abc","score":0.5}'}])
    LabrynnLLM(scope="s").complete("q", schema=SCHEMA)
    sent = kwargs_of(model, 0)["response_format"]["json_schema"]["schema"]
    flat = repr(sent)
    for keyword in ("minimum", "maximum", "minLength", "pattern", "default"):
        assert keyword not in flat
    assert sent["additionalProperties"] is False
    assert set(sent["required"]) == {"evidence", "score"}


def test_stripped_constraints_are_reported_not_silent(fake):
    fake([{"content": '{"evidence":"abc","score":0.5}'}])
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)
    assert any("minimum" in s for s in result.stripped_constraints)
    assert any("stripped for wire portability" in n for n in result.notes)


def test_stripped_constraint_is_still_enforced_locally(fake):
    fake([{"content": '{"evidence":"abc","score":42}'}] * 6)
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)
    assert result.ok is False, "a value the provider never checked was accepted"
    assert "maximum" in result.reason


def test_defaults_are_never_filled_in(fake):
    schema = {
        "type": "object",
        "properties": {"n": {"type": "integer", "default": 0}, "why": {"type": "string"}},
        "required": ["n", "why"],
    }
    wire, stripped = to_wire_schema(schema)
    assert "default" not in repr(wire)
    assert any("default" in s for s in stripped)

    fake([{"content": '{"why":"missing n"}'}] * 6)
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=schema)
    assert result.ok is False, "a schema default manufactured a value the model never produced"


def test_null_is_an_absence_not_a_value():
    assert null_stripped({"a": 1, "b": None, "c": [{"d": None}]}) == {"a": 1, "c": [{}]}


def test_recursive_schema_does_not_reach_the_wire():
    schema = {
        "type": "object",
        "properties": {"child": {"$ref": "#/$defs/Node"}},
        "$defs": {"Node": {"type": "object", "properties": {"child": {"$ref": "#/$defs/Node"}}}},
    }
    wire, _ = to_wire_schema(schema)
    assert "$ref" not in repr(wire)


def test_local_validator_catches_what_the_wire_cannot():
    assert validate({"evidence": "ab", "score": 0.5}, SCHEMA)      # minLength
    assert validate({"evidence": "abc", "score": 2}, SCHEMA)       # maximum
    assert validate({"evidence": "abc"}, SCHEMA)                   # required
    assert validate({"evidence": "abc", "score": True}, SCHEMA)    # bool is not a number
    assert validate({"evidence": "abc", "score": 0.5}, SCHEMA) == []


def test_extract_json_repairs_common_wrappers():
    assert extract_json('```json\n{"a": 1,}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": {"b": 2}} — hope that helps') == {"a": {"b": 2}}
    assert extract_json("no json at all") is None, "invented a parse out of nothing"


# ---------------------------------------------------------------------------
# 8. Cache-aware assembly
# ---------------------------------------------------------------------------
def test_stable_prefix_is_byte_identical_across_calls():
    base = PromptPlan(stable=["identity", "project context"])
    a = base.with_volatile("question one")
    b = base.with_volatile("a completely different question")
    assert a.stable_text() == b.stable_text()
    assert a.stable_fingerprint() == b.stable_fingerprint()
    assert a.full_text() != b.full_text()


def test_volatile_content_in_the_stable_prefix_is_flagged(fake):
    fake([{"content": "ok"}])
    plan = PromptPlan(stable=["You are Labrynn. Started 2026-09-08 11:30"], volatile=["q"])
    result = LabrynnLLM(scope="s").complete(plan)
    assert any("prompt cache" in n for n in result.notes)


def test_schema_lives_in_the_stable_prefix(fake):
    model = fake([{"content": '{"evidence":"abc","score":0.5}'}])
    LabrynnLLM(scope="s").complete(PromptPlan(stable=["identity"], volatile=["q"]), schema=SCHEMA)
    system = str(model.calls[0]["messages"][0].content)
    assert "evidence" in system, "schema landed in the volatile turn and will break the cache"


def test_answer_first_schema_is_flagged(fake):
    fake([{"content": '{"score":0.5,"evidence":"abc"}'}])
    answer_first = {
        "type": "object",
        "properties": {"score": {"type": "number"}, "evidence": {"type": "string"}},
        "required": ["score", "evidence"],
    }
    result = LabrynnLLM(scope="s").complete("q", schema=answer_first)
    assert any("field order" in n for n in result.notes)


# ---------------------------------------------------------------------------
# 9. Escape hatch and the existing factory contract
# ---------------------------------------------------------------------------
def test_provider_extra_is_merged_last(fake):
    model = fake([{"content": "ok"}])
    LabrynnLLM(scope="s").complete("q", provider_extra={"seed": 7, "top_p": 0.1})
    assert kwargs_of(model, 0)["seed"] == 7
    assert kwargs_of(model, 0)["top_p"] == 0.1


def test_get_llm_contract_is_unchanged(no_llm, temp_workspace):
    """Other engines import these two. Breaking them breaks the app."""
    from app.engines.llm_factory import MockLabrynnChatModel, describe_active_model, get_llm

    assert isinstance(get_llm(), MockLabrynnChatModel)
    active = describe_active_model()
    assert active["is_mock"] is True
    assert active["provider"] == "mock"
    assert "capabilities" in active
    assert active["capability_provenance"] in ("default", "registry", "observed")


def test_describe_active_model_capabilities_are_not_shared_state(no_llm, temp_workspace):
    from app.engines.llm_factory import describe_active_model, get_llm

    get_llm()
    first = describe_active_model()
    first["capabilities"]["supports_vision"] = "tampered"
    assert describe_active_model()["capabilities"]["supports_vision"] != "tampered"


def test_pydantic_schema_is_accepted(fake):
    from pydantic import BaseModel

    class Result(BaseModel):
        evidence: str
        score: float

    fake([{"content": '{"evidence":"abc","score":0.3}'}])
    out = LabrynnLLM(scope="s").complete("q", schema=Result)
    assert out.ok is True
    assert out.data == {"evidence": "abc", "score": 0.3}


def test_result_is_serialisable_for_a_step_row(fake):
    fake([{"content": "prose"}])
    payload = LabrynnLLM(scope="s").complete("q").as_dict()
    import json

    assert json.loads(json.dumps(payload))["source"] == "model"
    assert payload["usage"]["measured"] is False


def test_an_empty_reply_is_retried_not_repaired(fake):
    """Nothing arrived, so there is no constraint to re-state.

    MEASURED, DABstep 1681 on gpt-oss-20b: two consecutive replies with no
    content and no tool call (one of them `finish_reason=error`), every output
    token spent in the reasoning channel. The harness treated them as schema
    failures and spent its repair turns telling the model which constraint it
    had broken -- about a reply that did not exist. The run ended after one
    successful step.
    """
    model = fake([
        {"content": ""},
        {"content": ""},
        {"content": '{"evidence":"abc","score":0.3}'},
    ])
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)

    assert result.ok is True, "two blips must not end the call"
    assert result.data == {"evidence": "abc", "score": 0.3}
    assert len(model.calls) == 3, "the empty replies were not simply asked again"
    assert any("empty reply" in n for n in result.notes)


def test_empty_retries_are_bounded(fake):
    """A persistently mute provider still terminates, on ONE shared budget.

    The arithmetic: each rung of the strategy ladder gets its call, plus
    `_EMPTY_REPLY_RETRIES` for the whole `complete()` -- not per rung. Resetting
    the budget per strategy made a silent provider cost twelve calls, which is
    "bounded" only in the sense that it eventually stops.
    """
    from app.engines.llm.client import _EMPTY_REPLY_RETRIES

    model = fake([{"content": ""}] * 20)
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)
    assert result.ok is False
    ladder_rungs = 4
    assert len(model.calls) <= ladder_rungs + _EMPTY_REPLY_RETRIES, (
        f"unbounded retry: {len(model.calls)} calls for {ladder_rungs} rungs "
        f"plus {_EMPTY_REPLY_RETRIES} shared retries"
    )


def test_a_refusal_is_still_not_retried_as_a_blip(fake):
    """NON-VACUITY for the ordering.

    A safety refusal ALSO arrives with empty content, so the empty-reply retry
    has to sit after the refusal check. Putting it first re-asked a question the
    model had already declined -- the same "the refusal happens after the
    damage" ordering defect this codebase keeps finding.
    """
    model = fake([
        {"content": "", "response_metadata": {"refusal": "I can't help with that."}},
        {"content": '{"evidence":"abc","score":0.1}'},
    ])
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)
    assert result.ok is False
    assert "refused" in result.reason
    assert len(model.calls) == 1, "spent a billed call retrying a refusal"


def test_the_empty_retry_escalates_instead_of_repeating(fake):
    """A retry must differ from the attempt that failed.

    MEASURED, DABstep 1681 on gpt-oss-20b: four consecutive replies with no
    content, spending 435, 312, 297 and 1520 tokens in the reasoning channel.
    That is not a blip being retried, it is a behaviour being repeated -- and an
    identical re-ask pays full price for the same failure, which is the reason
    this file already gives for error-feedback on schema repairs.

    So the first empty retry caps the reasoning budget. Not by default: thinking
    is what the model is for, and a run that reasons less answers worse. Only
    once the model has shown it will not stop on its own.
    """
    model = fake([
        {"content": ""},
        {"content": '{"evidence":"abc","score":0.4}'},
    ])
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)

    assert result.ok is True
    assert len(model.calls) == 2
    # The FIRST call carries no escalation; the RETRY does.
    assert "reasoning" not in kwargs_of(model, 0), (
        "the default request was changed; capping reasoning must cost nothing "
        "for a model that never fails this way"
    )
    # MEDIUM first, not low. Gutting the reasoning made the model emit and
    # then give up -- zero steps where the un-escalated run managed six.
    assert kwargs_of(model, 1).get("reasoning") == {"effort": "medium"}, (
        f"the retry did not escalate correctly: {kwargs_of(model, 1)}"
    )
    assert any("reasoning_effort=medium" in n for n in result.notes)


def test_a_local_binding_error_never_demotes_the_model(fake, monkeypatch, tmp_path):
    """A harness stack trace is not evidence about a vendor's model.

    MEASURED, and it cost a day. Passing OpenRouter's `provider` routing field
    through `model_kwargs` raised

        TypeError: Completions.create() got an unexpected keyword argument 'provider'

    -- Python binding arguments to the SDK's own signature, before any network
    call. It was classified as a CAPABILITY failure and persisted
    `supports_tools: false` for openai/gpt-oss-20b. The wire bug was fixed within
    the hour; the demotion outlived it, silently removing `forced_tool` from that
    model's strategy ladder for every run afterwards, so it fell to unconstrained
    generation and emitted malformed JSON. Hours of failures were attributed to a
    model that had been making perfect tool calls the whole time.

    The tell was in the file: two models of the same family with identical tool
    protocols, one `true` and one `false`.
    """
    import app.engines.llm.capabilities as caps_mod
    from app.engines.llm.client import _bind

    store = tmp_path / "observed.json"
    monkeypatch.setattr(caps_mod, "_OBSERVED_PATH", store, raising=False)
    caps_mod._load_observed.cache_clear() if hasattr(caps_mod._load_observed, "cache_clear") else None

    def explode(*a, **k):
        raise TypeError("Completions.create() got an unexpected keyword argument 'provider'")

    monkeypatch.setattr("app.engines.llm.client._bind", explode)
    fake([{"content": '{"evidence":"abc","score":0.5}'}])
    result = LabrynnLLM(scope="s").complete("q", schema=SCHEMA)

    assert result.ok is False, "a binding failure should still fail the call"
    written = store.read_text(encoding="utf-8") if store.exists() else "{}"
    assert "supports_tools" not in written and "supports_response_schema" not in written, (
        "a LOCAL TypeError was written down as a capability demotion; the "
        f"provider was never called. Observed store: {written}"
    )


# ---------------------------------------------------------------------------
# A LOCAL BINDING FAILURE MUST STEP DOWN, not end the call.
#
# The comment above claimed it did. MEASURED, it did not: a local `TypeError`
# returned `_CallError("transport", ...)` and the loop's transport branch
# RETURNS unavailable at the first rung -- rungs that actually reached invoke:
# []. So the OpenRouter incident above would still have killed every call; only
# the durable poisoning had been fixed.
# ---------------------------------------------------------------------------
def test_a_binding_failure_on_one_rung_falls_through_to_the_next(fake, monkeypatch):
    real_bind = client_mod._bind
    bound_rungs = []

    def explode_on_the_top_rung(llm, strategy, wire, provider, provider_extra):
        bound_rungs.append(strategy)
        if strategy == "native_schema":
            raise TypeError(
                "Completions.create() got an unexpected keyword argument 'provider'")
        return real_bind(llm, strategy, wire, provider, provider_extra)

    monkeypatch.setattr(client_mod, "_bind", explode_on_the_top_rung)
    model = fake([{"content": '{"evidence":"abc","score":0.5}'}])
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)

    assert result.ok is True, (
        "a harness binding bug killed the whole call: "
        f"{result.reason}; rungs bound: {bound_rungs}")
    assert result.strategy != "native_schema"
    assert len(model.calls) == 1, "the lower rung never reached the provider"
    assert bound_rungs[0] == "native_schema" and len(bound_rungs) > 1


def test_a_binding_failure_is_not_a_transport_failure(fake, monkeypatch):
    """It must not feed the circuit breaker either: nothing left this process,
    so three harness bugs would have opened the breaker on a provider that was
    never asked anything."""
    def explode(*a, **k):
        raise TypeError("got an unexpected keyword argument 'provider'")

    monkeypatch.setattr(client_mod, "_bind", explode)
    fake([{"content": '{"evidence":"abc","score":0.5}'}])
    for _ in range(3):
        LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)

    assert client_mod.breaker_state("openai", "gpt-4o")["failures"] == 0
    assert client_mod._breaker_is_open("openai", "gpt-4o") is False


def test_a_binding_failure_costs_no_attempts(fake, monkeypatch):
    """`attempts` is what the ledger reads. Nothing was called, so it is 0."""
    def explode(*a, **k):
        raise TypeError("got an unexpected keyword argument 'provider'")

    monkeypatch.setattr(client_mod, "_bind", explode)
    fake([{"content": "{}"}])
    result = LabrynnLLM(scope="s", repair_attempts=0).complete("q", schema=SCHEMA)
    assert result.ok is False
    assert result.attempts == 0, (
        f"billed {result.attempts} attempt(s) for calls that never happened")


def test_attempts_counts_the_retry_inside_one_invoke(fake):
    """It under-reported: `_invoke` retries a transport failure itself, so two
    billed calls were reported as one."""
    model = fake([
        RuntimeError("Connection reset by peer"),
        {"content": '{"evidence":"abc","score":0.5}'},
    ])
    result = LabrynnLLM(
        scope="s", repair_attempts=0, max_transport_retries=1, sleep=lambda _s: None,
    ).complete("q", schema=SCHEMA)

    assert result.ok is True
    assert len(model.calls) == 2
    assert result.attempts == len(model.calls), (
        f"reported {result.attempts} attempt(s) for {len(model.calls)} provider calls")
