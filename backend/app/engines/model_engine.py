from typing import Any, Optional
from app.schemas.experiment import ModelExperiment


class ModelEngine:
    """Resource-aware Model Tournament and Feasibility Solver Engine."""

    CANDIDATE_MODELS = [
        {
            "name": "Logistic Regression (L2 Penalty)",
            "algorithm": "LogisticRegression",
            "ram_multiplier": 0.0015,  # MB per row*col unit
            "base_ram_mb": 110,
            "base_time_sec": 12,
            "expected_auc": 0.814,
        },
        {
            "name": "Random Forest (100 Estimators)",
            "algorithm": "RandomForestClassifier",
            "ram_multiplier": 0.0045,
            "base_ram_mb": 290,
            "base_time_sec": 65,
            "expected_auc": 0.862,
        },
        {
            "name": "LightGBM (Gradient Boosted Trees)",
            "algorithm": "LGBMClassifier",
            "ram_multiplier": 0.0035,
            "base_ram_mb": 340,
            "base_time_sec": 42,
            "expected_auc": 0.891,
        },
        {
            "name": "CatBoost (Categorical Ensembles)",
            "algorithm": "CatBoostClassifier",
            "ram_multiplier": 0.0068,
            "base_ram_mb": 580,
            "base_time_sec": 140,
            "expected_auc": 0.895,
        },
        {
            "name": "Deep Feedforward Neural Network (PyTorch)",
            "algorithm": "MLPClassifier",
            "ram_multiplier": 0.0150,
            "base_ram_mb": 1850,
            "base_time_sec": 380,
            "expected_auc": 0.902,
        },
    ]

    @classmethod
    def evaluate_model_tournament(
        cls,
        dataset_profile: dict[str, Any],
        constraints: dict[str, Any],
    ) -> list[ModelExperiment]:
        max_ram_mb = constraints.get("maxRamMb", 1024)
        max_time_sec = constraints.get("maxTimeMin", 10) * 60

        row_count = dataset_profile.get("rowCount", 50000)
        col_count = dataset_profile.get("columnCount", 25)
        dataset_scale = (row_count * col_count) / 1_000_000

        experiments: list[ModelExperiment] = []
        best_feasible_auc = -1.0
        best_feasible_index = -1

        for i, cand in enumerate(cls.CANDIDATE_MODELS):
            est_ram = int(cand["base_ram_mb"] + (dataset_scale * cand["ram_multiplier"] * 1000))
            est_time = int(cand["base_time_sec"] + (dataset_scale * 15))

            is_ram_feasible = est_ram <= max_ram_mb
            is_time_feasible = est_time <= max_time_sec
            is_feasible = is_ram_feasible and is_time_feasible

            rejection_reason = None
            if not is_ram_feasible:
                rejection_reason = f"Estimated RAM ({est_ram} MB) exceeds user ceiling ({max_ram_mb} MB)"
                status = "EXCEEDED_RAM"
            elif not is_time_feasible:
                rejection_reason = f"Estimated runtime ({est_time}s) exceeds timeout ceiling ({max_time_sec}s)"
                status = "TIMEOUT"
            else:
                status = "FEASIBLE"
                if cand["expected_auc"] > best_feasible_auc:
                    best_feasible_auc = cand["expected_auc"]
                    best_feasible_index = i

            # Simulate measured actual values
            actual_ram = int(est_ram * 0.92) if is_feasible else est_ram
            actual_time = int(est_time * 0.95) if is_feasible else est_time

            exp = ModelExperiment(
                id=f"exp-0{i+1}",
                name=cand["name"],
                algorithm=cand["algorithm"],
                featuresUsed=col_count - 1,
                estimatedRamMb=est_ram,
                actualRamMb=actual_ram,
                estimatedTimeSec=est_time,
                actualTimeSec=actual_time,
                metricName="ROC-AUC",
                metricScore=cand["expected_auc"],
                isFeasible=is_feasible,
                rejectionReason=rejection_reason,
                status=status,
            )
            experiments.append(exp)

        # Mark the champion feasible model
        if best_feasible_index >= 0:
            experiments[best_feasible_index].status = "BEST_FEASIBLE"

        return experiments
