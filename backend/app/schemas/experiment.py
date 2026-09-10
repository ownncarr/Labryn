from typing import Literal
from typing import Any

from pydantic import BaseModel, Field


class ChartDataPoint(BaseModel):
    label: str
    value: float
    comparisonValue: float | None = None


class StepChart(BaseModel):
    title: str
    type: Literal["bar", "distribution", "comparison"] = "bar"
    data: list[ChartDataPoint] = Field(default_factory=list)


class EvidenceTrace(BaseModel):
    source: str
    fact_statement: str
    raw_snippet: str
    is_verified: bool = True


class FactCheckAudit(BaseModel):
    status: Literal[
        "VERIFIED_EMPIRICAL_FACT",
        "VALIDATED_NOVELTY",
        "POTENTIAL_FALSE_POSITIVE",
        "POTENTIAL_FALSE_NEGATIVE",
        "HALLUCINATION_DETECTED",
    ] = "VERIFIED_EMPIRICAL_FACT"
    # Default False: certification must be EARNED by the fact checker. A default
    # of True meant any object constructed without an explicit verdict — an
    # older persisted row, a partial write, a test fixture — arrived pre-trusted,
    # and downstream code read it as evidence of verification.
    isTruthCertified: bool = False
    hallucinationScore: float = 0.0
    noveltyScore: float = 0.0
    evidenceSummary: str
    reconciliationNotes: str | None = None
    evidenceChain: list[EvidenceTrace] = Field(default_factory=list)


class Finding(BaseModel):
    id: str
    title: str
    description: str
    metricImpact: str
    confidence: float
    columnRef: str
    chart: StepChart | None = None
    factCheck: FactCheckAudit | None = None
    #: The anti-hallucination GateResult for this finding's claim text.
    #: Without this field the gate verdict was computed on every finding and
    #: then dropped: `response_model` strips undeclared attributes, so
    #: `finding["gate"]` — which the SSE emitter and the persistence layer both
    #: read — never existed, the gate_results table stayed empty forever, and
    #: the UI could never say WHY a claim had been withheld.
    gate: dict[str, Any] | None = None
    #: Pre-registration status per hypothesis, with the step indices that decide
    #: it. Declared for the same reason as `gate`: `response_model` strips
    #: undeclared attributes, so a status computed by the loop and not named
    #: here reaches the UI as nothing at all, and "was this predicted or
    #: narrated afterwards?" becomes unanswerable outside the transcript the
    #: model writes for itself.
    preRegistration: list[dict[str, Any]] | None = None
    #: Tests run outside the multiple-comparisons denominator. An FDR figure
    #: that silently omits them is wrong in the optimistic direction, so the
    #: omission travels with the finding rather than being dropped here.
    uncountedTests: list[dict[str, Any]] | None = None


class DynamicActionOption(BaseModel):
    id: str
    title: str
    rationale: str
    actionType: Literal["DEEP_DIVE", "MODEL_TRAIN", "CLEAN_DATA", "FEATURE_ENGINEERING"]
    targetColumn: str | None = None
    estimatedRamMb: int
    estimatedTimeSec: int


class ModelExperiment(BaseModel):
    id: str
    name: str
    algorithm: str
    featuresUsed: int
    estimatedRamMb: int
    actualRamMb: int
    estimatedTimeSec: int
    actualTimeSec: int
    metricName: str
    # None when no score was computed (candidate never ran, or was rejected
    # before fitting). A float-only field forced a 0.0 placeholder that the
    # UI could not distinguish from a genuinely terrible model.
    metricScore: float | None = None
    isFeasible: bool
    rejectionReason: str | None = None
    status: Literal["BEST_FEASIBLE", "FEASIBLE", "EXCEEDED_RAM", "TIMEOUT"]
