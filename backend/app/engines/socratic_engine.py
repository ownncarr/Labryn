import logging
import uuid
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger("labrynn.socratic")


class SocraticQuestion(BaseModel):
    id: str
    category: Literal["intent", "threshold", "prior_belief", "falsification", "confounder"]
    question: str
    rationale: str
    suggested_options: list[str] = Field(default_factory=list)


class SocraticFraming(BaseModel):
    session_id: str
    objective: str
    questions: list[SocraticQuestion]
    recommended_focus: str


class CompetingHypothesis(BaseModel):
    id: str
    name: str
    statement: str
    underlying_mechanism: str
    risk_of_false_attribution: str = "Moderate to High without subgroup control"
    falsification_test: str


class HypothesisChallenge(BaseModel):
    primary_hypothesis: str
    credibility_verdict: str  # "STRONGLY_SUPPORTED" | "PLAUSIBLE_BUT_CONFOUNDED" | "WEAKLY_SUPPORTED"
    critical_vulnerabilities: list[str]
    competing_hypotheses: list[CompetingHypothesis]
    discrimination_experiment: str


class SocraticInquiryEngine:
    """The Socratic Thinking Partner Engine.

    Assists scientists in framing objectives, uncovering latent biases,
    defining empirical falsification criteria, and challenging causal claims.
    """

    @classmethod
    def generate_socratic_framing(
        cls,
        objective: str,
        dataset_profile: Optional[dict[str, Any]] = None,
        scientist_intuition: Optional[str] = None,
    ) -> SocraticFraming:
        """Deepens a raw user objective into a rigorous scientific inquiry framework."""
        session_id = f"soc-{uuid.uuid4().hex[:6]}"
        cols = [c.get("name") for c in dataset_profile.get("columns", [])] if dataset_profile else []
        target = dataset_profile.get("targetCandidate", "target") if dataset_profile else "target"

        questions: list[SocraticQuestion] = [
            SocraticQuestion(
                id="q-intent",
                category="intent",
                question="What is the ultimate discovery goal of this research session?",
                rationale="Distinguishing mechanistic explanation from pure predictive classification determines model complexity and feature selection.",
                suggested_options=[
                    "Explain the underlying causal mechanism",
                    "Build the highest-accuracy predictive classifier",
                    "Discover unobserved subgroups or clusters",
                    "Identify optimal operational intervention points",
                ],
            ),
            SocraticQuestion(
                id="q-threshold",
                category="threshold",
                question="What would count as a meaningful scientific or operational discovery?",
                rationale="Setting clear effect sizes prevents over-indexing on statistically significant but practically negligible noise.",
                suggested_options=[
                    "A persistent >15% divergence across cohorts (p < 0.001)",
                    "A baseline model achieving ROC-AUC > 0.85 under 1GB RAM",
                    "Identifying a single dominant bottleneck driving >40% of variance",
                ],
            ),
            SocraticQuestion(
                id="q-falsification",
                category="falsification",
                question="What specific observations would convince you that your primary suspicion is wrong?",
                rationale="Falsification criteria are the hallmark of real scientific discovery versus confirmation bias.",
                suggested_options=[
                    f"If the relationship disappears when controlling for account tenure or time",
                    f"If high-performing cohorts exhibit the exact same pattern without negative impact",
                    f"If variance is explained entirely by seasonal or periodic cycles",
                ],
            ),
            SocraticQuestion(
                id="q-confounder",
                category="confounder",
                question=f"Which unmeasured or latent variables could create a spurious relationship with '{target}'?",
                rationale="Detecting confounders early prevents deploying models with dangerous label leakage.",
                suggested_options=[
                    "Simultaneous policy changes or pricing shifts",
                    "Survivorship bias in older cohorts",
                    "Data recording latency / asynchronous logging",
                ],
            ),
        ]

        # Contextual recommendation based on column schema
        if any("time" in c.lower() or "date" in c.lower() for c in cols):
            recommended_focus = (
                "Temporal structure detected in data. Recommend prioritizing longitudinal drift "
                "and lag effects before assuming static cross-sectional causation."
            )
        else:
            recommended_focus = (
                "Multi-attribute dataset detected. Recommend testing 2-3 competing hypotheses "
                "against an evidence matrix to eliminate false positive correlations."
            )

        return SocraticFraming(
            session_id=session_id,
            objective=objective,
            questions=questions,
            recommended_focus=recommended_focus,
        )

    @classmethod
    def challenge_hypothesis(
        cls,
        statement: str,
        dataset_profile: Optional[dict[str, Any]] = None,
    ) -> HypothesisChallenge:
        """Challenges a scientist's hypothesis by generating non-sycophantic competing explanations."""
        cols = [c.get("name") for c in dataset_profile.get("columns", [])] if dataset_profile else []

        competing = [
            CompetingHypothesis(
                id=f"comp-{uuid.uuid4().hex[:4]}",
                name="Hypothesis B: Latent Usage Decay",
                statement="The observed effect is driven by prior activity decline rather than the stated variable.",
                underlying_mechanism="Pre-existing disengagement precedes the observed trigger by several billing cycles.",
                risk_of_false_attribution="High if interaction latency is not lagged.",
                falsification_test="Cross-tabulate trigger occurrence against 30-day pre-trigger login trajectories.",
            ),
            CompetingHypothesis(
                id=f"comp-{uuid.uuid4().hex[:4]}",
                name="Hypothesis C: Subgroup Simpson's Paradox",
                statement="The relationship is positive in aggregate but inverts or vanishes across enterprise tiers.",
                underlying_mechanism="Heterogeneous cohort dynamics mask opposing effects.",
                risk_of_false_attribution="Severe if global average masks high-value enterprise divergence.",
                falsification_test="Stratify sample across customer tiers and compute separate per-cohort coefficients.",
            ),
            CompetingHypothesis(
                id=f"comp-{uuid.uuid4().hex[:4]}",
                name="Hypothesis D: Temporal / Seasonal Confounder",
                statement="Both variables covary with calendar time or contract renewal anniversaries.",
                underlying_mechanism="Periodic accounting boundaries induce artificial correlation.",
                risk_of_false_attribution="Extreme if data spans multiple quarters without seasonal differencing.",
                falsification_test="Perform time-differencing and test autocorrelation on residual errors.",
            ),
        ]

        vulnerabilities = [
            "Assumes direct linear causality without controlling for interaction latency.",
            "Potential for survivorship bias if terminated records are excluded.",
            "May exhibit Simpson's paradox across disparate account sizes.",
        ]

        return HypothesisChallenge(
            primary_hypothesis=statement,
            credibility_verdict="PLAUSIBLE_BUT_CONFOUNDED",
            critical_vulnerabilities=vulnerabilities,
            competing_hypotheses=competing,
            discrimination_experiment=(
                "Run a stratified cross-tabulation and lag-regression sandbox script to test "
                "whether the primary hypothesis holds after controlling for Usage Decay and Cohort Tier."
            ),
        )
