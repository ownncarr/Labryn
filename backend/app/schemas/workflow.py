from typing import Any, Literal
from pydantic import BaseModel, Field
from .dataset import DatasetProfile
from .experiment import DynamicActionOption, Finding, ModelExperiment, StepChart, FactCheckAudit

AutonomyMode = Literal["autonomous", "supervised", "step-by-step"]
StepType = Literal["PROFILE", "HYPOTHESIS", "EXECUTION", "OBSERVATION", "FINDING"]


class OperationalConstraints(BaseModel):
    """Sandbox ceilings for a run.

    Bounded HERE rather than at one call site: the capability registry checked
    its own range, but the orchestrator calls the sandbox directly and skipped
    it, so a request could ask for a one-year wall clock and an unreachable RAM
    ceiling — a subprocess plus a polling loop that never ends.
    """

    maxRamMb: int = Field(default=1024, ge=64, le=65_536)
    maxTimeMin: int = Field(default=10, ge=1, le=180)
    hardware: Literal["CPU Only", "GPU Accelerated"] = "CPU Only"


class InvestigationStep(BaseModel):
    id: str
    timestamp: str
    type: StepType
    title: str
    description: str
    codeSnippet: str | None = None
    stdout: str | None = None
    #: EvidenceKind this step's stdout may be cited as, or None if it may not
    #: ground anything. The agent loop decides provenance per tool at run time
    #: (a file read is not a measurement), but that decision used to be dropped
    #: when the step was persisted — so a later reader saw only "a step with
    #: stdout" and re-admitted `write_file` -> `read_file` output as evidence,
    #: letting a model's own invented figure ground itself. Provenance is
    #: recorded once, where it is known, and travels with the step.
    groundingKind: str | None = None
    peakRamMb: float | None = None
    durationSec: float | None = None
    chart: StepChart | None = None
    factCheck: FactCheckAudit | None = None
    #: The gate's verdict on this step, when one was computed.
    #:
    #: DECLARED because `response_model` strips what is not — the same bug
    #: `Finding.gate` in `schemas/experiment.py` already carries a comment
    #: about. `_CLIENT_STEP_FIELDS` in `api/workflows.py` sends `gate`, and
    #: `frontend/types/labryn.ts` declares it, so the live SSE stream carried
    #: it and `GET /api/projects` dropped it silently at validation: the same
    #: step showed a verdict during the run and none after a reload.
    #:
    #: `dict` rather than a typed model, matching `Finding.gate`: the gate's
    #: own shape is owned by `engines/` and a second declaration of it here is
    #: the drift this codebase keeps paying for. The frontend's `GateResult`
    #: is the one place its fields are named for a reader.
    gate: dict[str, Any] | None = None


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
    #: "build" or "execute". Absent on a row written before the column existed,
    #: and normalised to "build" on the way out — every workspace has been in
    #: build mode, and a migration must not take a permission away from one
    #: that already had it.
    #:
    #: A plain `str` rather than a Literal: `engines/modes` is the definition,
    #: and a second enumeration here is the drift this codebase keeps paying
    #: for. The route validates against `modes.MODES`.
    mode: str = "build"
    constraints: OperationalConstraints
    dataset: DatasetProfile | None = None
    objective: str
    status: Literal["idle", "profiling", "analyzing", "ready"] = "idle"
    steps: list[InvestigationStep] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    #: HOW MANY, for the list endpoint, which does not send the bodies.
    #:
    #: `GET /api/projects` embedded every workspace's full steps and findings:
    #: measured at 560 workspaces it returned 17.7 MB in 7.3 s, of which 11.1 MB
    #: was `steps` and 3.6 MB was `findings` — and then the client ran its
    #: redactor over all of it before the first screen could paint. Nothing on a
    #: list screen reads a step body; one row shows a COUNT.
    #:
    #: `None` is not zero. On the detail route the bodies are present and these
    #: are absent, so a reader that sees `None` knows to count `steps` itself
    #: rather than reporting a workspace with fifty steps as having none.
    stepCount: int | None = None
    findingCount: int | None = None
    nextActionOptions: list[DynamicActionOption] = Field(default_factory=list)
    models: list[ModelExperiment] = Field(default_factory=list)
