"""Investigation engine: real hypothesis formation and evidence-derived findings.

Design contract
---------------
Findings are NEVER authored by this module. The sandbox script computes the
statistics and prints a machine-readable result block; this module parses that
block and reports what it says. If the block is missing or the test could not
run, the finding says so. That makes fabricated numbers structurally
impossible: a number can only reach the UI if executed code produced it.

    <<<LABRYNN_RESULT>>>{"...": ...}<<<END>>>
"""
import datetime
import hashlib
import json
import logging
import re
import uuid
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

from app.schemas.experiment import (
    ChartDataPoint,
    DynamicActionOption,
    EvidenceTrace,
    Finding,
    StepChart,
)
from app.schemas.research_program import (
    AssumptionDependency,
    RejectedExplanation,
    ResearchProgramState,
    ResearchSynthesis,
    UnresolvedQuestion,
)

logger = logging.getLogger("labrynn.investigation")

RESULT_START = "<<<LABRYNN_RESULT>>>"
RESULT_END = "<<<END>>>"

# Rows sampled when ranking candidate signals. Signal ranking only needs to be
# approximately right; the sandbox then tests the chosen hypothesis on full data.
_SCAN_ROWS = 20000


def _hypothesis_id(target: Optional[str], feature: str) -> str:
    """Stable id for a (target, feature) hypothesis across graph iterations."""
    digest = hashlib.sha1(f"{target}::{feature}".encode("utf-8")).hexdigest()[:8]
    return f"hypo-{digest}"


class InvestigationEngine:
    """Hypothesis formation, evidence testing, and epistemic state tracking."""

    # ------------------------------------------------------------------
    # SIGNAL DISCOVERY — measured from the real file
    # ------------------------------------------------------------------
    @classmethod
    def rank_candidate_signals(
        cls,
        dataset_path: Optional[str],
        target: Optional[str],
        max_signals: int = 8,
    ) -> list[dict[str, Any]]:
        """Rank features by measured association with the target.

        Returns [] when the file is unreadable or there is no usable target —
        the caller must then say it could not form data-driven hypotheses
        rather than inventing some.
        """
        if not dataset_path or not target:
            return []
        path = Path(dataset_path)
        if not path.exists():
            return []

        try:
            df = cls._load_sample(path)
        except Exception as e:
            logger.warning("Signal ranking failed to load %s: %s", path, e)
            return []

        if target not in df.columns or df.empty:
            return []

        y_raw = df[target]
        y = pd.to_numeric(y_raw, errors="coerce")
        # A categorical target with exactly two levels is usable as 0/1.
        if y.isna().all():
            levels = y_raw.dropna().unique()
            if len(levels) != 2:
                return []
            y = y_raw.map({levels[0]: 0, levels[1]: 1}).astype(float)

        signals: list[dict[str, Any]] = []
        for col in df.columns:
            if col == target:
                continue
            series = df[col]
            null_rate = float(series.isna().mean())
            if series.nunique(dropna=True) <= 1:
                continue

            numeric = pd.to_numeric(series, errors="coerce")
            usable = numeric.notna().mean() > 0.8

            try:
                if usable:
                    pair = pd.concat([numeric, y], axis=1).dropna()
                    if len(pair) < 3:
                        continue
                    r = float(pair.iloc[:, 0].corr(pair.iloc[:, 1]))
                    if np.isnan(r):
                        continue
                    signals.append({
                        "feature": col,
                        "kind": "numeric",
                        "effect_size": abs(r),
                        "effect_label": f"|pearson r| = {abs(r):.3f}",
                        "n": int(len(pair)),
                        "null_rate": round(null_rate, 4),
                    })
                elif series.nunique(dropna=True) <= 25:
                    pair = pd.concat([series, y], axis=1).dropna()
                    if len(pair) < 3:
                        continue
                    grouped = pair.groupby(pair.columns[0])[pair.columns[1]].mean()
                    if len(grouped) < 2:
                        continue
                    spread = float(grouped.max() - grouped.min())
                    denom = float(pair.iloc[:, 1].std()) or 1.0
                    signals.append({
                        "feature": col,
                        "kind": "categorical",
                        "effect_size": abs(spread / denom),
                        "effect_label": f"group-mean spread = {spread:.4g}",
                        "n": int(len(pair)),
                        "null_rate": round(null_rate, 4),
                        "levels": int(len(grouped)),
                    })
            except Exception:
                continue

        signals.sort(key=lambda s: s["effect_size"], reverse=True)
        return signals[:max_signals]

    @staticmethod
    def _load_sample(path: Path) -> pd.DataFrame:
        suffix = path.suffix.lower()
        if suffix == ".csv":
            return pd.read_csv(path, nrows=_SCAN_ROWS)
        if suffix == ".tsv":
            return pd.read_csv(path, sep="\t", nrows=_SCAN_ROWS)
        if suffix == ".parquet":
            return pd.read_parquet(path)
        if suffix == ".jsonl":
            return pd.read_json(path, lines=True, nrows=_SCAN_ROWS)
        if suffix == ".json":
            return pd.read_json(path)
        return pd.read_csv(path, nrows=_SCAN_ROWS)

    # ------------------------------------------------------------------
    # HYPOTHESES — grounded in the ranked signals
    # ------------------------------------------------------------------
    @classmethod
    def generate_initial_hypotheses(
        cls,
        objective: str,
        dataset_profile: dict[str, Any],
        dataset_path: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Form hypotheses from measured associations in the actual data."""
        target = dataset_profile.get("targetCandidate")
        columns = [c.get("name") for c in dataset_profile.get("columns", [])]
        path = dataset_path or dataset_profile.get("filePath")

        signals = cls.rank_candidate_signals(path, target)

        hypotheses: list[dict[str, Any]] = []
        for sig in signals:
            feature = sig["feature"]
            if sig["kind"] == "numeric":
                statement = (
                    f"'{feature}' is associated with '{target}' "
                    f"(observed {sig['effect_label']} on {sig['n']} rows)."
                )
                rationale = (
                    f"Ranked by measured association: {sig['effect_label']}. "
                    "Direction and significance are established by the sandbox test, not assumed."
                )
            else:
                statement = (
                    f"'{target}' differs across levels of '{feature}' "
                    f"(observed {sig['effect_label']} across {sig.get('levels', '?')} levels)."
                )
                rationale = (
                    f"Ranked by measured between-group difference: {sig['effect_label']}. "
                    "Significance is established by the sandbox test."
                )

            hypotheses.append({
                # Deterministic per (target, feature): the graph re-runs this
                # node each iteration, and a fresh uuid every time meant prior
                # test results could never be matched back, so the loop kept
                # re-testing the top-ranked hypothesis forever.
                "id": _hypothesis_id(target, feature),
                "statement": statement,
                "rationale": rationale,
                "status": "untested",
                # Prior is the measured effect size, clamped — not a hand-picked number.
                "confidence": round(min(0.9, max(0.1, sig["effect_size"])), 3),
                "target_feature": feature,
                "feature_kind": sig["kind"],
                "measured_effect": sig["effect_label"],
                "sample_n": sig["n"],
            })

        if not hypotheses:
            # Honest empty state: say why, do not substitute a narrative.
            reason = (
                "no target column could be identified"
                if not target
                else f"no feature showed a computable association with '{target}'"
            )
            hypotheses.append({
                "id": f"hypo-{uuid.uuid4().hex[:6]}",
                "statement": f"No data-driven hypothesis could be formed: {reason}.",
                "rationale": (
                    "Labrynn ranks candidate features by measured association before forming "
                    "hypotheses. Supply a dataset with an identifiable target column, or set one "
                    "explicitly, to enable hypothesis generation."
                ),
                "status": "not_formed",
                "confidence": 0.0,
                "target_feature": columns[0] if columns else "",
                "feature_kind": "unknown",
                "measured_effect": "none",
                "sample_n": 0,
            })
        return hypotheses

    # ------------------------------------------------------------------
    # SANDBOX SCRIPT — computes the statistics and emits a result block
    # ------------------------------------------------------------------
    @classmethod
    def create_sandbox_code_for_hypothesis(
        cls,
        hypothesis: dict[str, Any],
        dataset_path: str,
        target_col: str,
    ) -> str:
        feature = hypothesis.get("target_feature", "")
        return f'''import json
import numpy as np
import pandas as pd
from scipy import stats

TARGET = {target_col!r}
FEATURE = {feature!r}
RESULT = {{"feature": FEATURE, "target": TARGET}}

df = pd.read_csv(DATASET_PATH)
print("--- shape ---")
print(df.shape)
RESULT["rows"] = int(df.shape[0])
RESULT["cols"] = int(df.shape[1])

if FEATURE not in df.columns or TARGET not in df.columns:
    RESULT["status"] = "columns_missing"
    RESULT["detail"] = "feature or target not present in the dataset"
else:
    y = pd.to_numeric(df[TARGET], errors="coerce")
    if y.isna().all():
        levels = df[TARGET].dropna().unique()
        if len(levels) == 2:
            y = df[TARGET].map({{levels[0]: 0, levels[1]: 1}}).astype(float)
            RESULT["target_encoding"] = {{str(levels[0]): 0, str(levels[1]): 1}}

    x_num = pd.to_numeric(df[FEATURE], errors="coerce")
    treat_numeric = x_num.notna().mean() > 0.8

    if y.isna().all():
        RESULT["status"] = "target_not_numeric"
        RESULT["detail"] = "target could not be coerced to a numeric or binary scale"
    elif treat_numeric:
        pair = pd.concat([x_num, y], axis=1).dropna()
        pair.columns = ["x", "y"]
        if len(pair) < 3:
            RESULT["status"] = "insufficient_data"
            RESULT["n"] = int(len(pair))
        else:
            r, p = stats.pearsonr(pair["x"], pair["y"])
            RESULT["status"] = "ok"
            RESULT["test"] = "pearson"
            RESULT["n"] = int(len(pair))
            RESULT["r"] = float(r)
            RESULT["p_value"] = float(p)
            RESULT["direction"] = "positive" if r > 0 else "negative"
            lo, hi = pair["x"].quantile(0.25), pair["x"].quantile(0.75)
            RESULT["chart"] = [
                {{"label": f"{{FEATURE}} <= p25", "value": float(pair[pair["x"] <= lo]["y"].mean())}},
                {{"label": f"{{FEATURE}} >= p75", "value": float(pair[pair["x"] >= hi]["y"].mean())}},
            ]
            print("--- pearson ---")
            print(f"r={{r:.4f}} p={{p:.3e}} n={{len(pair)}}")
    else:
        pair = pd.concat([df[FEATURE], y], axis=1).dropna()
        pair.columns = ["g", "y"]
        groups = [g["y"].values for _, g in pair.groupby("g") if len(g) >= 2]
        summary = pair.groupby("g")["y"].agg(["count", "mean"]).sort_values("mean")
        print("--- group means ---")
        print(summary.to_string())
        if len(groups) < 2:
            RESULT["status"] = "insufficient_groups"
            RESULT["n"] = int(len(pair))
        else:
            f_stat, p = stats.f_oneway(*groups)
            RESULT["status"] = "ok"
            RESULT["test"] = "anova"
            RESULT["n"] = int(len(pair))
            RESULT["f_stat"] = float(f_stat)
            RESULT["p_value"] = float(p)
            RESULT["groups"] = int(len(groups))
            RESULT["spread"] = float(summary["mean"].max() - summary["mean"].min())
            RESULT["chart"] = [
                {{"label": str(idx), "value": float(row["mean"])}}
                for idx, row in summary.tail(6).iterrows()
            ]
            print(f"F={{f_stat:.4f}} p={{p:.3e}} groups={{len(groups)}}")

print("{RESULT_START}" + json.dumps(RESULT, default=str) + "{RESULT_END}")
'''

    # ------------------------------------------------------------------
    # PARSING + FINDING SYNTHESIS
    # ------------------------------------------------------------------
    @staticmethod
    def parse_result_block(stdout: str) -> Optional[dict[str, Any]]:
        """Extract the structured result the sandbox printed, if any."""
        if not stdout:
            return None
        match = re.search(
            re.escape(RESULT_START) + r"(.*?)" + re.escape(RESULT_END), stdout, re.DOTALL
        )
        if not match:
            return None
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            return None

    @classmethod
    def synthesize_finding_from_observation(
        cls,
        hypothesis: dict[str, Any],
        stdout: str,
        step_id: str,
    ) -> Finding:
        """Build a Finding strictly from what the sandbox measured."""
        feature = hypothesis.get("target_feature", "")
        result = cls.parse_result_block(stdout)

        if not result or result.get("status") != "ok":
            detail = (result or {}).get("detail") or (result or {}).get("status") or "no result block returned"
            return Finding(
                id=f"find-{uuid.uuid4().hex[:6]}",
                title=f"Inconclusive: {str(hypothesis.get('statement'))[:70]}",
                description=(
                    f"The test did not produce a usable result ({detail}). No conclusion is drawn. "
                    "Labrynn reports the absence of evidence rather than substituting an estimate."
                ),
                metricImpact="no measurable effect reported",
                confidence=0.0,
                columnRef=feature,
                chart=None,
            )

        n = int(result.get("n", 0))
        p = result.get("p_value")
        test = result.get("test", "unknown")
        significant = p is not None and p < 0.05

        if test == "pearson":
            r = float(result.get("r", 0.0))
            effect = f"r = {r:.3f}"
            impact = f"{'positive' if r > 0 else 'negative'} correlation, r = {r:.3f}"
            title = (
                f"{'Supported' if significant else 'Not supported'}: "
                f"'{feature}' vs '{result.get('target')}' ({effect})"
            )
        else:
            f_stat = float(result.get("f_stat", 0.0))
            spread = float(result.get("spread", 0.0))
            effect = f"F = {f_stat:.3f}"
            impact = f"between-group mean spread = {spread:.4g} across {result.get('groups')} groups"
            title = (
                f"{'Supported' if significant else 'Not supported'}: "
                f"'{result.get('target')}' differs by '{feature}' ({effect})"
            )

        description = (
            f"Test: {test}. {effect}, p = {p:.3ე}".replace("ე", "e") if False else
            f"Test: {test}. {effect}, p = {p:.3e}, n = {n}. "
            + (
                "The association is statistically significant at alpha = 0.05."
                if significant else
                "The association is NOT statistically significant at alpha = 0.05; "
                "the hypothesis is not supported by this test."
            )
            + " All figures are read from the sandbox result block."
        )

        chart = None
        points = result.get("chart") or []
        if points:
            chart = StepChart(
                title=f"{result.get('target')} by {feature}",
                type="comparison" if test == "pearson" else "bar",
                data=[
                    ChartDataPoint(label=str(pt.get("label")), value=float(pt.get("value", 0.0)))
                    for pt in points
                    if pt.get("value") is not None
                ],
            )

        # Confidence is derived from the measured p-value, not chosen.
        confidence = round(float(min(0.99, max(0.0, 1.0 - p))), 3) if p is not None else 0.0

        return Finding(
            id=f"find-{uuid.uuid4().hex[:6]}",
            title=title,
            description=description,
            metricImpact=impact,
            confidence=confidence,
            columnRef=feature,
            chart=chart,
        )

    # ------------------------------------------------------------------
    # EPISTEMIC STATE — derived, never narrated
    # ------------------------------------------------------------------
    @classmethod
    def generate_rejected_explanations(
        cls,
        hypotheses: list[dict[str, Any]],
        step_id: Optional[str] = None,
    ) -> list[RejectedExplanation]:
        """Report only hypotheses this run actually tested and failed to support."""
        rejected: list[RejectedExplanation] = []
        for h in hypotheses:
            if h.get("status") != "refuted":
                continue
            ev = h.get("evidence", {}) or {}
            p = ev.get("p_value")
            rejected.append(
                RejectedExplanation(
                    id=f"rej-{uuid.uuid4().hex[:6]}",
                    hypothesis_statement=str(h.get("statement", "")),
                    rejection_reason=(
                        f"Tested and not supported: p = {p:.3e} exceeds alpha = 0.05."
                        if isinstance(p, (int, float)) else
                        "Tested and not supported by the executed statistical test."
                    ),
                    falsification_test=str(ev.get("test", "statistical test")),
                    counter_evidence=str(ev.get("summary", "see sandbox result block")),
                    falsified_in_step_id=h.get("tested_in_step_id") or step_id,
                    confidence_in_rejection=(
                        round(float(min(0.99, max(0.0, 1.0 - float(p)))), 3)
                        if isinstance(p, (int, float)) else 0.0
                    ),
                )
            )
        return rejected

    @classmethod
    def generate_unresolved_questions(
        cls,
        objective: str,
        dataset_profile: dict[str, Any],
    ) -> list[UnresolvedQuestion]:
        """Derive open questions from real gaps in this dataset."""
        questions: list[UnresolvedQuestion] = []
        columns = dataset_profile.get("columns", []) or []
        target = dataset_profile.get("targetCandidate")
        row_count = int(dataset_profile.get("rowCount", 0) or 0)

        # Columns with substantial missingness are a real, measurable limitation.
        for col in columns:
            null_count = int(col.get("nullCount", 0) or 0)
            if row_count and null_count / row_count > 0.2:
                questions.append(
                    UnresolvedQuestion(
                        id=f"unres-{uuid.uuid4().hex[:6]}",
                        question=(
                            f"Is missingness in '{col.get('name')}' "
                            f"({null_count}/{row_count} rows, {null_count / row_count:.0%}) random?"
                        ),
                        why_uncertain=(
                            "Non-random missingness biases any estimate involving this column, "
                            "and this dataset carries no indicator of why values are absent."
                        ),
                        potential_confounders=["Unrecorded collection failure", "Systematic non-response"],
                        recommended_probe=(
                            f"Compare '{target}' between rows where '{col.get('name')}' is present vs absent."
                            if target else
                            f"Compare row characteristics where '{col.get('name')}' is present vs absent."
                        ),
                        severity="CRITICAL" if null_count / row_count > 0.5 else "MODERATE",
                    )
                )

        if not target:
            questions.append(
                UnresolvedQuestion(
                    id=f"unres-{uuid.uuid4().hex[:6]}",
                    question="What is the outcome variable this investigation should explain?",
                    why_uncertain="No target column was identified, so no association can be tested.",
                    potential_confounders=[],
                    recommended_probe="Specify the target column for this project.",
                    severity="CRITICAL",
                )
            )

        if row_count and row_count < 100:
            questions.append(
                UnresolvedQuestion(
                    id=f"unres-{uuid.uuid4().hex[:6]}",
                    question=f"Is {row_count} rows sufficient to support any conclusion here?",
                    why_uncertain="Small samples yield wide confidence intervals and unstable estimates.",
                    potential_confounders=["Sampling bias", "Outlier dominance"],
                    recommended_probe="Collect more observations, or report interval estimates only.",
                    severity="CRITICAL",
                )
            )

        # Observational data cannot establish causation — always true, and load-bearing.
        questions.append(
            UnresolvedQuestion(
                id=f"unres-{uuid.uuid4().hex[:6]}",
                question="Are the measured associations causal?",
                why_uncertain=(
                    "These tests measure association in observational data. No treatment "
                    "assignment, instrument, or temporal ordering was used."
                ),
                potential_confounders=["Unmeasured common causes", "Reverse causation", "Selection effects"],
                recommended_probe="Design an intervention or identify a natural experiment.",
                severity="MODERATE",
            )
        )
        return questions

    @classmethod
    def generate_assumptions(cls, findings: list[Finding]) -> list[AssumptionDependency]:
        """State the assumptions the executed tests actually rely on."""
        assumptions: list[AssumptionDependency] = []
        for f in findings:
            if f.confidence <= 0.0:
                continue
            desc = f.description or ""
            if "pearson" in desc:
                items = [
                    "Pearson correlation assumes an approximately linear relationship.",
                    "Sensitive to outliers; no outlier treatment was applied.",
                    "Observations are assumed independent.",
                ]
            elif "anova" in desc:
                items = [
                    "One-way ANOVA assumes approximately normal within-group residuals.",
                    "Assumes homogeneity of variance across groups; this was not tested.",
                    "Observations are assumed independent.",
                ]
            else:
                items = ["Observations are assumed independent."]
            items.append("Association is not causation; no causal identification strategy was used.")
            assumptions.append(
                AssumptionDependency(
                    conclusion_id=f.id,
                    conclusion_title=f.title,
                    assumptions=items,
                    vulnerability_level="MEDIUM",
                )
            )
        return assumptions

    @classmethod
    def generate_data_driven_actions(
        cls,
        findings: list[dict[str, Any]],
        dataset_profile: dict[str, Any],
    ) -> list[DynamicActionOption]:
        """Propose next steps that reference this dataset's real columns."""
        actions: list[DynamicActionOption] = []
        columns = dataset_profile.get("columns", []) or []
        row_count = int(dataset_profile.get("rowCount", 0) or 0)
        col_count = len(columns)
        target = dataset_profile.get("targetCandidate")

        # RAM estimate scales with the actual data, rather than being a fixed literal.
        est_ram = max(64, int((row_count * max(col_count, 1) * 8) / (1024 * 1024)) + 96)

        supported = [f for f in findings if float(f.get("confidence", 0) or 0) >= 0.95]
        if supported:
            top = supported[0]
            actions.append(
                DynamicActionOption(
                    id="act-deep-dive",
                    title=f"Deep dive: {top.get('columnRef')}",
                    rationale=(
                        f"'{top.get('columnRef')}' showed the strongest supported association "
                        f"({top.get('metricImpact')}). Stratify it to test whether the effect is uniform."
                    ),
                    actionType="DEEP_DIVE",
                    targetColumn=str(top.get("columnRef")),
                    estimatedRamMb=est_ram,
                    estimatedTimeSec=30,
                )
            )

        high_null = [
            c for c in columns
            if row_count and int(c.get("nullCount", 0) or 0) / row_count > 0.2
        ]
        if high_null:
            names = ", ".join(str(c.get("name")) for c in high_null[:3])
            actions.append(
                DynamicActionOption(
                    id="act-clean-data",
                    title=f"Handle missingness in {len(high_null)} column(s)",
                    rationale=f"{names} exceed 20% nulls, which biases any estimate that uses them.",
                    actionType="CLEAN_DATA",
                    targetColumn=str(high_null[0].get("name")),
                    estimatedRamMb=est_ram,
                    estimatedTimeSec=20,
                )
            )

        if target:
            actions.append(
                DynamicActionOption(
                    id="act-model-tournament",
                    title=f"Train baseline models for '{target}'",
                    rationale=(
                        f"Fit and cross-validate candidate models against '{target}' "
                        f"on {row_count} rows to quantify how much signal is present."
                    ),
                    actionType="MODEL_TRAIN",
                    targetColumn=str(target),
                    estimatedRamMb=est_ram * 2,
                    estimatedTimeSec=90,
                )
            )

        numeric_cols = [c for c in columns if c.get("type") == "numeric"]
        if len(numeric_cols) >= 2:
            actions.append(
                DynamicActionOption(
                    id="act-feature-engineering",
                    title="Engineer interaction terms",
                    rationale=(
                        f"{len(numeric_cols)} numeric columns are available; pairwise interactions "
                        "may expose signal that marginal tests miss."
                    ),
                    actionType="FEATURE_ENGINEERING",
                    estimatedRamMb=est_ram,
                    estimatedTimeSec=45,
                )
            )
        return actions

    # ------------------------------------------------------------------
    # SYNTHESIS
    # ------------------------------------------------------------------
    @classmethod
    def build_research_synthesis(
        cls,
        objective: str,
        findings: list[Finding],
        evidence_traces: list[EvidenceTrace],
        rejected_explanations: list[RejectedExplanation],
        unresolved_questions: list[UnresolvedQuestion],
        next_actions: list[DynamicActionOption],
        stdout_summary: str = "",
    ) -> ResearchSynthesis:
        return ResearchSynthesis(
            objective=objective,
            what_i_found=findings,
            evidence_traces=evidence_traces,
            verifiable_stdout_summary=stdout_summary,
            what_i_ruled_out=rejected_explanations,
            what_im_uncertain_about=unresolved_questions,
            what_i_recommend_testing_next=next_actions,
        )

    @classmethod
    def build_research_program_state(
        cls,
        project_id: str,
        objective: str,
        hypotheses: list[dict[str, Any]],
        findings: list[Finding],
        rejected: list[RejectedExplanation],
        unresolved: list[UnresolvedQuestion],
        assumptions: list[AssumptionDependency],
        models_count: int = 0,
        steps_count: int = 0,
        synthesis: Optional[ResearchSynthesis] = None,
    ) -> ResearchProgramState:
        now = datetime.datetime.now().isoformat()
        return ResearchProgramState(
            project_id=project_id,
            objective=objective,
            created_at=now,
            last_updated=now,
            hypotheses_count=len(hypotheses),
            experiments_count=steps_count,
            datasets_count=1,
            findings_count=len(findings),
            rejected_explanations_count=len(rejected),
            unresolved_questions_count=len(unresolved),
            models_count=models_count,
            artifacts_count=steps_count + len(findings),
            hypotheses=hypotheses,
            findings=findings,
            rejected_explanations=rejected,
            unresolved_questions=unresolved,
            assumption_graph=assumptions,
            latest_synthesis=synthesis,
        )
