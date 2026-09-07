from typing import Any, Optional


class ContextEngine:
    """Active Context Synthesis & Token Budgeting Engine.
    
    Extracts the minimal, high-signal state slice needed for the LLM to make
    grounded technical decisions without context window pollution.
    """

    @classmethod
    def assemble_prompt_context(
        cls,
        objective: str,
        constraints: dict[str, Any],
        dataset_profile: Optional[dict[str, Any]],
        active_hypothesis: Optional[dict[str, Any]],
        findings: list[dict[str, Any]],
        hypotheses: list[dict[str, Any]],
        recent_observation: Optional[str] = None,
    ) -> str:
        sections: list[str] = []

        # 1. Goal & Operational Constraints
        ram_mb = constraints.get("maxRamMb", 1024)
        time_min = constraints.get("maxTimeMin", 10)
        hardware = constraints.get("hardware", "CPU Only")
        sections.append(
            f"=== HARNESS OBJECTIVE & BOUNDS ===\n"
            f"GOAL: {objective}\n"
            f"CONSTRAINTS: RAM <= {ram_mb} MB | Time <= {time_min} mins | Hardware: {hardware}"
        )

        # 2. Compact Dataset Schema
        if dataset_profile:
            cols = dataset_profile.get("columns", [])
            col_summary = ", ".join(
                [f"{c.get('name')} ({c.get('type')})" for c in cols[:20]]
            )
            sections.append(
                f"=== DATASET PROFILE ===\n"
                f"File: {dataset_profile.get('fileName')}\n"
                f"Dimensions: {dataset_profile.get('rowCount'):,} rows × {dataset_profile.get('columnCount')} columns\n"
                f"Target Candidate: {dataset_profile.get('targetCandidate', 'None detected')}\n"
                f"Columns: {col_summary}"
            )

        # 3. Verified Empirical Findings
        if findings:
            finding_bullets = "\n".join(
                [
                    f"• {f.get('title')}: {f.get('description')} (Impact: {f.get('metricImpact')}, Conf: {f.get('confidence')})"
                    for f in findings[-4:]
                ]
            )
            sections.append(
                f"=== VERIFIED EVIDENCE & FINDINGS ===\n{finding_bullets}"
            )

        # 4. Tested Hypotheses & Dead-ends
        tested_hypo = [h for h in hypotheses if h.get("status") in ["supported", "refuted"]]
        if tested_hypo:
            hypo_bullets = "\n".join(
                [f"• [{h.get('status').upper()}] {h.get('statement')}" for h in tested_hypo[-3:]]
            )
            sections.append(
                f"=== PREVIOUSLY TESTED HYPOTHESES ===\n{hypo_bullets}"
            )

        # 5. Active Hypothesis under investigation
        if active_hypothesis:
            sections.append(
                f"=== CURRENT HYPOTHESIS UNDER TEST ===\n"
                f"Statement: {active_hypothesis.get('statement')}\n"
                f"Rationale: {active_hypothesis.get('rationale')}"
            )

        # 6. Latest Execution Observation
        if recent_observation:
            sections.append(
                f"=== LATEST TOOL OBSERVATION ===\n{recent_observation}"
            )

        return "\n\n".join(sections)
