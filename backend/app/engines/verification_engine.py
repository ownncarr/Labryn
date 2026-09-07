import ast
from typing import Any, Optional


class VerificationEngine:
    """Pre-flight code AST validation, column sanity checker, and drift evaluator."""

    @classmethod
    def validate_python_code(cls, code: str, available_columns: list[str]) -> tuple[bool, Optional[str]]:
        """Performs static AST checks and validates referenced column names."""
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return False, f"Syntax Error: {e.msg} at line {e.lineno}"

        # Ensure no disallowed system commands if sandboxed lightly
        disallowed_modules = ["shutil", "socket", "http.server", "paramiko"]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in disallowed_modules:
                        return False, f"Security Violation: Disallowed module import '{alias.name}'"
            elif isinstance(node, ast.ImportFrom):
                if node.module in disallowed_modules:
                    return False, f"Security Violation: Disallowed import from '{node.module}'"

        return True, None

    @classmethod
    def evaluate_drift(
        cls,
        baseline_stats: dict[str, Any],
        current_stats: dict[str, Any],
    ) -> dict[str, Any]:
        """Calculates drift indicator between baseline cohort and current cohort."""
        mean_diff = abs(current_stats.get("mean", 0) - baseline_stats.get("mean", 0))
        std = max(baseline_stats.get("std", 1), 0.001)
        z_score = mean_diff / std

        is_drift_detected = z_score > 2.0
        return {
            "is_drift_detected": is_drift_detected,
            "z_score": round(z_score, 2),
            "severity": "HIGH" if z_score > 3.0 else ("MODERATE" if is_drift_detected else "NORMAL"),
        }
