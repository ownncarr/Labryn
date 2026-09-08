import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field
from app.schemas.experiment import Finding, DynamicActionOption, EvidenceTrace


class RejectedExplanation(BaseModel):
    """An alternative hypothesis or explanation that was empirically ruled out."""
    id: str
    hypothesis_statement: str
    rejection_reason: str
    falsification_test: str
    counter_evidence: str
    falsified_in_step_id: Optional[str] = None
    confidence_in_rejection: float = 0.95


class UnresolvedQuestion(BaseModel):
    """An epistemic boundary, unmeasured confounder, or data limitation."""
    id: str
    question: str
    why_uncertain: str
    potential_confounders: list[str] = Field(default_factory=list)
    recommended_probe: str
    severity: Literal["CRITICAL", "MODERATE", "INFORMATIONAL"] = "MODERATE"


class AssumptionDependency(BaseModel):
    """Computational trace linking a finding/conclusion to its underlying assumptions."""
    conclusion_id: str
    conclusion_title: str
    assumptions: list[str] = Field(default_factory=list)
    vulnerability_level: Literal["HIGH", "MEDIUM", "LOW"] = "LOW"


class ResearchSynthesis(BaseModel):
    """The 5-Part Research Synthesis Standard returned to the scientist."""
    objective: str
    generated_at: str = Field(default_factory=lambda: datetime.datetime.now().isoformat())
    
    # 1. What I Found
    what_i_found: list[Finding] = Field(default_factory=list)
    
    # 2. Evidence Grounding
    evidence_traces: list[EvidenceTrace] = Field(default_factory=list)
    verifiable_stdout_summary: str = ""
    
    # 3. What I Ruled Out
    what_i_ruled_out: list[RejectedExplanation] = Field(default_factory=list)
    
    # 4. What I'm Uncertain About
    what_im_uncertain_about: list[UnresolvedQuestion] = Field(default_factory=list)
    
    # 5. What I Recommend Testing Next
    what_i_recommend_testing_next: list[DynamicActionOption] = Field(default_factory=list)


class ResearchProgramState(BaseModel):
    """The Living Research Program State (The True Moat).
    Computational representation of ongoing research over weeks/months.
    """
    project_id: str
    objective: str
    created_at: str
    last_updated: str
    
    # Metrics
    hypotheses_count: int = 0
    experiments_count: int = 0
    datasets_count: int = 0
    findings_count: int = 0
    rejected_explanations_count: int = 0
    unresolved_questions_count: int = 0
    models_count: int = 0
    artifacts_count: int = 0
    
    # Active State Collections
    hypotheses: list[dict] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    rejected_explanations: list[RejectedExplanation] = Field(default_factory=list)
    unresolved_questions: list[UnresolvedQuestion] = Field(default_factory=list)
    assumption_graph: list[AssumptionDependency] = Field(default_factory=list)
    
    # Latest 5-Part Synthesis
    latest_synthesis: Optional[ResearchSynthesis] = None
