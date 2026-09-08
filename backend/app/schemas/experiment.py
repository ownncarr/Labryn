from typing import Literal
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
    isTruthCertified: bool = True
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
    metricScore: float
    isFeasible: bool
    rejectionReason: str | None = None
    status: Literal["BEST_FEASIBLE", "FEASIBLE", "EXCEEDED_RAM", "TIMEOUT"]
