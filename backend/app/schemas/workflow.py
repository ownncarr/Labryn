from typing import Literal
from pydantic import BaseModel, Field
from .dataset import DatasetProfile
from .experiment import DynamicActionOption, Finding, ModelExperiment, StepChart, FactCheckAudit

AutonomyMode = Literal["autonomous", "supervised", "step-by-step"]
StepType = Literal["PROFILE", "HYPOTHESIS", "EXECUTION", "OBSERVATION", "FINDING"]


class OperationalConstraints(BaseModel):
    maxRamMb: int = 1024
    maxTimeMin: int = 10
    hardware: Literal["CPU Only", "GPU Accelerated"] = "CPU Only"


class InvestigationStep(BaseModel):
    id: str
    timestamp: str
    type: StepType
    title: str
    description: str
    codeSnippet: str | None = None
    stdout: str | None = None
    peakRamMb: float | None = None
    durationSec: float | None = None
    chart: StepChart | None = None
    factCheck: FactCheckAudit | None = None


class StartWorkflowRequest(BaseModel):
    projectId: str | None = None
    objective: str
    dataset: DatasetProfile | None = None
    constraints: OperationalConstraints = Field(default_factory=OperationalConstraints)
    autonomyMode: AutonomyMode = "autonomous"


class ExecuteActionRequest(BaseModel):
    actionId: str
    customInstructions: str | None = None


class ProjectSchema(BaseModel):
    id: str
    name: str
    description: str
    createdAt: str
    autonomyMode: AutonomyMode
    constraints: OperationalConstraints
    dataset: DatasetProfile | None = None
    objective: str
    status: Literal["idle", "profiling", "analyzing", "ready"] = "idle"
    steps: list[InvestigationStep] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    nextActionOptions: list[DynamicActionOption] = Field(default_factory=list)
    models: list[ModelExperiment] = Field(default_factory=list)
