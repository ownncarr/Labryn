"""Proof that the Data Foundry actually routes through the LLM layer.

The engine's requirement analysis is the only production-reachable LLM call in
the backend (gRPC AnalyzeRequirements -> analyze_requirements). It used to
hand-roll get_llm().invoke() plus a regex scrape, bypassing the choke point that
enforces budget, schema and honest degradation.

These tests assert the REAL path reaches LabrynnLLM.complete() at runtime — not
that complete() works in isolation, which tests/test_llm_layer.py already covers.
"""
from typing import Any, Optional

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.engines import llm_factory
from app.engines.dataset_synthesis_engine import (
    DatasetSourcingError,
    DatasetSynthesisEngine,
)
from app.engines.llm import LEDGER, reset_breaker
from app.grpc_gen.labrynn.dataset_foundry.v1 import dataset_foundry_pb2
from app.grpc_services.dataset_foundry_service import DatasetFoundryGrpcService

_SPEC = (
    '{"target_domain": "Retail churn", "entity_type": "customer", '
    '"temporal_window": "2019-2024", "granularity": "monthly", '
    '"required_features": ["tenure_months", "region"], '
    '"derived_metrics": ["churn_rate"], '
    '"validation_criteria": ["no duplicate customer ids"]}'
)


class _ScriptedModel(BaseChatModel):
    """A provider that returns exactly what the test scripts, and records calls."""

    script: list = Field(default_factory=list)
    calls: list = Field(default_factory=list)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: Optional[list[str]] = None,
        run_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(messages)
        content = self.script.pop(0) if self.script else "{}"
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=content))]
        )

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=tools, **kwargs)

    @property
    def _llm_type(self) -> str:
        return "scripted"


@pytest.fixture()
def scripted(monkeypatch, temp_workspace):
    """Install a scripted provider that reports itself as a real (non-mock) model."""
    reset_breaker()
    LEDGER.reset()

    def install(*script: str, provider: str = "openai", model: str = "gpt-4o"):
        obj = _ScriptedModel(script=list(script))
        monkeypatch.setattr(llm_factory, "get_llm", lambda *a, **k: obj)
        monkeypatch.setattr(
            llm_factory,
            "describe_active_model",
            lambda: {"provider": provider, "model": model, "is_mock": False, "reason": "ok"},
        )
        return obj

    return install


# ---------------------------------------------------------------------------
# The wiring is reached
# ---------------------------------------------------------------------------
def test_analyze_requirements_goes_through_the_llm_layer(scripted):
    model = scripted(_SPEC)

    req = DatasetSynthesisEngine.analyze_requirements("customer churn by region")

    assert model.calls, "the LLM layer was never invoked — the call site is dead"
    assert req.target_domain == "Retail churn"
    assert req.required_features == ["tenure_months", "region"]
    # Provenance names what actually answered, so a heuristic can never pass as one.
    assert req.derivation_method == "llm:openai/gpt-4o"

    # It went through the layer, not a hand-rolled invoke: the layer injects the
    # compiled wire schema into the stable prefix.
    sent = "\n".join(str(m.content) for m in model.calls[0])
    assert "validation_criteria" in sent, "schema was not sent — this is not the layer"
    assert "customer churn by region" in sent


def test_objective_is_volatile_not_in_the_cached_prefix(scripted):
    """Two objectives must share a byte-identical cacheable prefix."""
    model = scripted(_SPEC, _SPEC)
    DatasetSynthesisEngine.analyze_requirements("customer churn by region")
    DatasetSynthesisEngine.analyze_requirements("freight cost per lane")

    systems = [str(msgs[0].content) for msgs in model.calls]
    assert systems[0] == systems[1]
    assert "customer churn" not in systems[0]


@pytest.mark.asyncio
async def test_grpc_analyze_requirements_reaches_the_layer(scripted):
    """The production entry point, not the engine method directly."""
    model = scripted(_SPEC)
    service = DatasetFoundryGrpcService()

    resp = await service.AnalyzeRequirements(
        dataset_foundry_pb2.AnalyzeRequirementsRequest(
            research_objective="customer churn by region"
        ),
        None,
    )

    assert model.calls, "gRPC path never reached the LLM layer"
    assert resp.target_domain == "Retail churn"
    assert list(resp.derived_metrics) == ["churn_rate"]


# ---------------------------------------------------------------------------
# ...and it degrades honestly
# ---------------------------------------------------------------------------
def test_no_llm_configured_still_completes(temp_workspace, no_llm):
    """The normal path today: no key, no exception, an honestly labelled spec."""
    reset_breaker()
    LEDGER.reset()
    req = DatasetSynthesisEngine.analyze_requirements("revenue from 2019 to 2024")

    assert req.derivation_method.startswith("heuristic:")
    assert req.temporal_window == "2019-2024"


def test_schema_violation_falls_back_instead_of_half_filling(scripted):
    """A response missing required keys must not become a spec with holes."""
    model = scripted(
        '{"target_domain": "Retail churn"}',   # missing six required keys
        '{"target_domain": "Retail churn"}',   # ...and again on the layer's repair
        '{"target_domain": "Retail churn"}',
        '{"target_domain": "Retail churn"}',
        '{"target_domain": "Retail churn"}',
        '{"target_domain": "Retail churn"}',
    )

    req = DatasetSynthesisEngine.analyze_requirements("customer churn by region")

    assert model.calls, "the layer was not reached"
    assert req.derivation_method.startswith("heuristic:")
    assert req.target_domain != "Retail churn"


def test_still_refuses_to_build_without_real_sources(scripted):
    """A configured model must not unlock dataset fabrication."""
    scripted(_SPEC)
    with pytest.raises(DatasetSourcingError) as exc:
        DatasetSynthesisEngine.synthesize_dataset("customer churn", "no-sources-proj")
    assert exc.value.requirements is not None
    assert exc.value.requirements.derivation_method == "llm:openai/gpt-4o"
