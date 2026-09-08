"""Model training engine — real fits, real measurements, no fabricated numbers.

WHY THIS FILE WAS REWRITTEN
---------------------------
The previous implementation carried a CANDIDATE_MODELS table with literal
``"expected_auc": 0.814 / 0.862 / 0.891 ...`` values and reported them to the UI
as ``metricScore``. ``actualRamMb`` / ``actualTimeSec`` were the *estimates*
multiplied by 0.92 / 0.95 under a comment that admitted it simulated
measurement. Nothing was ever trained; every number on that screen was invented.
All of it is deleted. There is no code path left in this module that can emit a
metric that an sklearn fit did not produce, or a resource number that psutil did
not measure.

CONTRACT
--------
* Every estimator is a ``Pipeline``; preprocessing is fit inside each CV fold, so
  a fold boundary is real and there is no train/test leakage (sklearn's own docs
  measure this at 0.76 vs 0.50 accuracy on pure noise).
* A Dummy baseline is always fit through the same pipeline and the same splitter
  and always reported, so a model that beats nothing is visibly worthless.
* The headline metric is D2 (skill vs. the class prior / the mean) — it is
  <= 0 exactly when the model is no better than the trivial predictor.
* RAM and wall time are measured (psutil RSS sampled at 25ms during the fit).
  The only estimated quantities are the pre-flight extrapolations from a pilot
  fit, and they are used solely to decide whether to *attempt* a full run.
* No LLM is involved anywhere in this module.

The ``ModelExperiment`` schema (app/schemas/experiment.py) is fixed and narrower
than what is measured here, so :meth:`ModelEngine.run_tournament` returns the
full honest report (baselines, fold scores, corrected SE, leakage audit,
caveats) and :meth:`ModelEngine.evaluate_model_tournament` projects the subset
that fits the schema. Candidates that errored are *omitted* from the projection
rather than being dressed up as one of the four allowed statuses.
"""
from __future__ import annotations

import gc
import logging
import math
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
import pandas as pd
import psutil
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.model_selection import (
    GroupKFold,
    KFold,
    StratifiedGroupKFold,
    StratifiedKFold,
    TimeSeriesSplit,
    cross_validate,
    permutation_test_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.schemas.experiment import ModelExperiment

logger = logging.getLogger("labrynn.model_engine")

# Splitters get integer seeds, never RandomState instances: an instance makes
# split() return different folds on every call, so two candidates compared in
# one session would be scored on different data.
_SEED = 42

# Rows read for training. Beyond this the desktop budget is the binding
# constraint, not the statistics. Subsampling is reported as a caveat.
_DEFAULT_ROW_CAP = 100_000

# Pilot fit size used for the pre-flight feasibility estimate.
_PILOT_ROWS = 2_000


class _Unsupported(Exception):
    """Training cannot honestly be attempted; carries the measured reason."""


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------
def _measured(fn: Callable[[], Any], out: dict[str, float]) -> Any:
    """Run ``fn``, recording wall seconds and peak process-RSS growth into ``out``.

    ``out`` is filled in a ``finally`` block so a raising candidate (MemoryError
    especially) still reports what it actually consumed before it died.
    """
    proc = psutil.Process()
    gc.collect()
    baseline = proc.memory_info().rss
    peak = [baseline]
    stop = threading.Event()

    def _sample() -> None:
        while not stop.wait(0.025):
            try:
                peak[0] = max(peak[0], proc.memory_info().rss)
            except Exception:  # process gone / permission — stop sampling
                return

    sampler = threading.Thread(target=_sample, daemon=True)
    sampler.start()
    started = time.perf_counter()
    try:
        return fn()
    finally:
        out["seconds"] = time.perf_counter() - started
        stop.set()
        sampler.join(timeout=1.0)
        try:
            peak[0] = max(peak[0], proc.memory_info().rss)
        except Exception:
            pass
        out["peak_rss_mb"] = max(0.0, (peak[0] - baseline) / (1024 * 1024))


def _scale(n_from: int, n_to: int, kind: str) -> float:
    """Cost ratio for growing a fit from ``n_from`` to ``n_to`` rows.

    The only guessed numbers in this module. Sourced from sklearn's complexity
    notes: linear models are ~O(n) per iteration, tree ensembles ~O(n log n).
    Used ONLY to decide whether to attempt a run — never reported as a result.
    """
    if n_from <= 0 or n_to <= n_from:
        return 1.0
    ratio = n_to / n_from
    if kind == "nlogn":
        return ratio * (math.log2(max(n_to, 2)) / math.log2(max(n_from, 2)))
    return ratio


# ---------------------------------------------------------------------------
# Data preparation
# ---------------------------------------------------------------------------
def _read_frame(path: Path, row_cap: int) -> pd.DataFrame:
    ext = path.suffix.lower()
    if ext == ".parquet":
        return pd.read_parquet(path).head(row_cap)
    if ext in (".json", ".jsonl"):
        return pd.read_json(path, lines=(ext == ".jsonl")).head(row_cap)
    return pd.read_csv(path, nrows=row_cap)


def _infer_task(y: pd.Series) -> tuple[str, str]:
    """Task shape from the target's measured distribution."""
    distinct = int(y.nunique(dropna=True))
    if distinct < 2:
        raise _Unsupported(f"target has {distinct} distinct non-null value(s); nothing to learn")
    if distinct == 2:
        return "binary", f"target has exactly 2 distinct values ({distinct})"
    numericish = pd.api.types.is_numeric_dtype(y) and not pd.api.types.is_bool_dtype(y)
    if numericish and (distinct > 20 or distinct > 0.05 * len(y)):
        return "regression", f"numeric target with {distinct} distinct values"
    if distinct <= 20:
        return "multiclass", f"target has {distinct} distinct classes"
    raise _Unsupported(
        f"target has {distinct} distinct non-numeric values — neither a classification "
        "target (too many classes) nor a regression target (not numeric)"
    )


def _split_columns(df: pd.DataFrame, target: str) -> tuple[list[str], list[str], dict[str, str]]:
    """Partition features into numeric / categorical, recording what was dropped and why."""
    numeric: list[str] = []
    categorical: list[str] = []
    dropped: dict[str, str] = {}
    n = len(df)
    for col in df.columns:
        if col == target:
            continue
        s = df[col]
        distinct = int(s.nunique(dropna=True))
        if distinct <= 1:
            dropped[col] = f"constant ({distinct} distinct value)"
        elif pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            numeric.append(col)
        elif pd.api.types.is_datetime64_any_dtype(s):
            dropped[col] = "datetime column (used for ordering, not as a feature)"
        elif distinct > 50 and distinct > 0.5 * n:
            dropped[col] = f"identifier-like: {distinct} distinct values over {n} rows"
        else:
            categorical.append(col)
    return numeric, categorical, dropped


def _preprocessor(numeric: list[str], categorical: list[str]) -> ColumnTransformer:
    """One preprocessor, always inside the Pipeline, therefore always inside the fold."""
    steps: list[tuple[str, Any, list[str]]] = []
    if numeric:
        steps.append((
            "num",
            Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]),
            numeric,
        ))
    if categorical:
        steps.append((
            "cat",
            Pipeline([
                ("impute", SimpleImputer(strategy="most_frequent")),
                # max_categories caps the one-hot width: a high-cardinality column
                # is otherwise a silent RAM multiplier.
                ("onehot", OneHotEncoder(handle_unknown="ignore", max_categories=20, sparse_output=False)),
            ]),
            categorical,
        ))
    return ColumnTransformer(steps, remainder="drop")


# ---------------------------------------------------------------------------
# CV design
# ---------------------------------------------------------------------------
def _to_datetime(s: pd.Series) -> pd.Series:
    """Parse to datetime or return all-NaT; never raise on a column of junk."""
    if pd.api.types.is_datetime64_any_dtype(s):
        return s
    try:
        return pd.to_datetime(s, errors="coerce", format="mixed")
    except Exception:
        return pd.Series(pd.NaT, index=s.index)


def _detect_time_column(df: pd.DataFrame, target: str) -> Optional[str]:
    """A datetime-parsable column whose values are >=95% non-decreasing."""
    for col in df.columns:
        if col == target:
            continue
        s = df[col]
        named = any(k in str(col).lower() for k in ("date", "time", "ts", "timestamp", "period"))
        if not (pd.api.types.is_datetime64_any_dtype(s) or named):
            continue
        parsed = _to_datetime(s)
        if parsed.notna().mean() < 0.95:
            continue
        vals = parsed.dropna()
        if len(vals) < 3:
            continue
        if (vals.diff().dropna() >= pd.Timedelta(0)).mean() >= 0.95:
            return col
    return None


def _detect_group_column(df: pd.DataFrame, target: str, n_splits: int) -> tuple[Optional[str], str]:
    """A repeated entity key whose target is near-constant within group.

    That shape is a leak vector: a random split puts the same entity on both
    sides of the fold boundary and the score is inflated with no metric warning.
    """
    n = len(df)
    y = df[target]
    best: tuple[Optional[str], float, int] = (None, 0.0, 0)
    for col in df.columns:
        if col == target:
            continue
        s = df[col]
        distinct = int(s.nunique(dropna=True))
        if distinct < 5 * n_splits or distinct > 0.5 * n:
            continue
        if n / distinct < 1.5:  # groups must actually repeat
            continue
        constant_frac = float((y.groupby(s, observed=True).nunique(dropna=False) <= 1).mean())
        if constant_frac > best[1]:
            best = (col, constant_frac, distinct)
    col, frac, distinct = best
    if col is not None and frac >= 0.9:
        return col, (
            f"grouped by '{col}': {distinct} groups over {n} rows and the target is "
            f"constant within {frac:.0%} of them, so a random split would leak the entity across folds"
        )
    return None, ""


def _choose_splitter(df: pd.DataFrame, target: str, task: str, n_splits: int) -> dict[str, Any]:
    time_col = _detect_time_column(df, target)
    if time_col is not None:
        return {
            "splitter": TimeSeriesSplit(n_splits=n_splits),
            "name": "TimeSeriesSplit",
            "reason": f"'{time_col}' parses as datetime and is >=95% non-decreasing; folds are ordered, never shuffled",
            "time_col": time_col,
            "group_col": None,
            "groups": None,
        }

    group_col, group_reason = _detect_group_column(df, target, n_splits)
    if group_col is not None:
        groups = df[group_col].astype(str).to_numpy()
        if task == "regression":
            return {
                "splitter": GroupKFold(n_splits=n_splits),
                "name": "GroupKFold",
                "reason": group_reason,
                "time_col": None,
                "group_col": group_col,
                "groups": groups,
            }
        return {
            "splitter": StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=_SEED),
            "name": "StratifiedGroupKFold",
            "reason": group_reason,
            "time_col": None,
            "group_col": group_col,
            "groups": groups,
        }

    if task == "regression":
        return {
            "splitter": KFold(n_splits=n_splits, shuffle=True, random_state=_SEED),
            "name": "KFold",
            "reason": "no time ordering and no repeated entity key detected",
            "time_col": None,
            "group_col": None,
            "groups": None,
        }
    return {
        "splitter": StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=_SEED),
        "name": "StratifiedKFold",
        "reason": "no time ordering and no repeated entity key detected; class ratios preserved per fold",
        "time_col": None,
        "group_col": None,
        "groups": None,
    }


def _corrected_se(fold_scores: np.ndarray, n_test: int, n_train: int) -> float:
    """Nadeau-Bengio corrected standard error of the k-fold mean.

    std/sqrt(k) understates the true variance because the training sets overlap
    (Bengio & Grandvalet, JMLR 5: no unbiased estimator exists). The correction
    replaces the 1/k variance factor with 1/k + n_test/n_train.
    """
    k = len(fold_scores)
    if k < 2 or n_train <= 0:
        return float("nan")
    var = float(np.var(fold_scores, ddof=1))
    return float(math.sqrt(max(var, 0.0) * (1.0 / k + n_test / n_train)))


# ---------------------------------------------------------------------------
# Leakage audit — deterministic, runs before training
# ---------------------------------------------------------------------------
def _leakage_findings(
    df: pd.DataFrame,
    target: str,
    task: str,
    numeric: list[str],
    splitter: dict[str, Any],
) -> list[str]:
    findings: list[str] = []

    dupes = int(df.duplicated().sum())
    if dupes:
        findings.append(
            f"{dupes} exactly duplicated row(s) ({dupes / len(df):.1%}); duplicates split across "
            "folds are leakage that no group key catches"
        )

    if task in ("binary", "regression") and numeric:
        y = df[target]
        if task == "binary":
            codes = pd.Categorical(y).codes.astype(float)
            codes[pd.isna(y).to_numpy()] = np.nan
            y_num = pd.Series(codes, index=y.index)
        else:
            y_num = pd.to_numeric(y, errors="coerce")
        for col in numeric:
            r = pd.to_numeric(df[col], errors="coerce").corr(y_num)
            if r is not None and not pd.isna(r) and abs(r) > 0.98:
                findings.append(
                    f"feature '{col}' correlates |r|={abs(r):.4f} with the target — almost certainly "
                    "the target under another name, or a post-outcome field"
                )

    if splitter["time_col"] is None:
        has_datetime = any(
            pd.api.types.is_datetime64_any_dtype(df[c]) for c in df.columns if c != target
        )
        if has_datetime:
            findings.append(
                "a datetime column is present but no usable time ordering was detected, so a "
                "shuffled splitter was used; if the rows are time-ordered this leaks the future into the past"
            )
    return findings


# ---------------------------------------------------------------------------
# Candidate ladder
# ---------------------------------------------------------------------------
def _candidates(task: str) -> list[dict[str, Any]]:
    """A short fixed ladder, not a search.

    Auto-sklearn 2.0 (JMLR 23): a fixed portfolio beats online search under a
    short budget. Kernel SVM is absent by design — O(n^2) memory makes it the
    OOM machine on anything past ~10k rows. Nothing here is tuned, so no
    selection-optimism bias is introduced.
    """
    if task == "regression":
        return [
            {"name": "Baseline (DummyRegressor, mean)", "algorithm": "DummyRegressor",
             "make": lambda: DummyRegressor(strategy="mean"), "cost": "linear", "baseline": True},
            {"name": "Ridge Regression (L2)", "algorithm": "Ridge",
             "make": lambda: Ridge(random_state=_SEED), "cost": "linear", "baseline": False},
            {"name": "Hist Gradient Boosting (defaults)", "algorithm": "HistGradientBoostingRegressor",
             "make": lambda: HistGradientBoostingRegressor(random_state=_SEED), "cost": "nlogn", "baseline": False},
            {"name": "Random Forest (200 trees, capped leaves)", "algorithm": "RandomForestRegressor",
             "make": lambda: RandomForestRegressor(
                 n_estimators=200, min_samples_leaf=2, max_leaf_nodes=512, random_state=_SEED),
             "cost": "nlogn", "baseline": False},
        ]
    return [
        {"name": "Baseline (DummyClassifier, class prior)", "algorithm": "DummyClassifier",
         "make": lambda: DummyClassifier(strategy="prior"), "cost": "linear", "baseline": True},
        {"name": "Logistic Regression (L2)", "algorithm": "LogisticRegression",
         "make": lambda: LogisticRegression(max_iter=1000, random_state=_SEED), "cost": "linear", "baseline": False},
        {"name": "Hist Gradient Boosting (defaults)", "algorithm": "HistGradientBoostingClassifier",
         "make": lambda: HistGradientBoostingClassifier(random_state=_SEED), "cost": "nlogn", "baseline": False},
        {"name": "Random Forest (200 trees, capped leaves)", "algorithm": "RandomForestClassifier",
         "make": lambda: RandomForestClassifier(
             n_estimators=200, min_samples_leaf=2, max_leaf_nodes=512, random_state=_SEED),
         "cost": "nlogn", "baseline": False},
    ]


def _scoring(task: str) -> tuple[dict[str, str], str, str]:
    """(scorer map, headline key, human name of the headline metric).

    Headline is D2 for classification: 1 - loss(model)/loss(prior), so <= 0
    means the model is no better than predicting the class prior. Selection is
    on a proper scoring rule (log loss), never on accuracy. ROC-AUC is carried
    as ranking quality; average precision is carried WITH the prevalence
    baseline, because AP without the base rate implies a quality it does not have
    (Patterns 2024 / arXiv:2401.06091).
    """
    if task == "binary":
        return (
            {"d2": "d2_log_loss_score", "roc_auc": "roc_auc", "average_precision": "average_precision",
             "neg_log_loss": "neg_log_loss", "neg_brier": "neg_brier_score", "balanced_accuracy": "balanced_accuracy"},
            "d2",
            "D2 log-loss skill vs. class prior",
        )
    if task == "multiclass":
        return (
            {"d2": "d2_log_loss_score", "roc_auc_ovr_weighted": "roc_auc_ovr_weighted",
             "neg_log_loss": "neg_log_loss", "balanced_accuracy": "balanced_accuracy"},
            "d2",
            "D2 log-loss skill vs. class prior",
        )
    return (
        {"r2": "r2", "neg_rmse": "neg_root_mean_squared_error", "neg_mae": "neg_mean_absolute_error"},
        "r2",
        "R2 vs. mean predictor",
    )


class ModelEngine:
    """Trains candidate models under a measured resource budget and reports what happened."""

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @classmethod
    def evaluate_model_tournament(
        cls,
        dataset_profile: dict[str, Any],
        constraints: dict[str, Any],
    ) -> list[ModelExperiment]:
        """Project the measured tournament onto the ModelExperiment schema.

        Returns [] when training could not honestly be attempted (no file, no
        usable target, unreadable data). The reason is in
        ``run_tournament()['error']`` and in the log — it is never papered over
        with placeholder candidates.
        """
        report = cls.run_tournament(dataset_profile, constraints)
        if report.get("error"):
            logger.warning("Model tournament not run: %s", report["error"])
            return []

        experiments: list[ModelExperiment] = []
        for i, c in enumerate(report["candidates"]):
            if c["status"] == "error":
                # The schema has no ERROR status. Presenting a crashed fit as
                # FEASIBLE/TIMEOUT/EXCEEDED_RAM would be a fabricated outcome,
                # so it is omitted here and kept in the full report.
                continue
            experiments.append(
                ModelExperiment(
                    id=f"exp-{i + 1:02d}",
                    name=c["name"],
                    algorithm=c["algorithm"],
                    featuresUsed=report["n_features"],
                    estimatedRamMb=int(round(c["estimated_ram_mb"])),
                    actualRamMb=int(round(c["peak_rss_mb"])),
                    estimatedTimeSec=int(round(c["estimated_time_sec"])),
                    actualTimeSec=int(round(c["measured_seconds"])),
                    metricName=report["metric_name"],
                    # None, not 0.0: a candidate that never ran has no score, and
                    # a zero is indistinguishable from a measured zero downstream.
                    metricScore=round(float(c["mean"]), 6) if c["mean"] is not None else None,
                    isFeasible=c["status"] in ("ok", "selected"),
                    rejectionReason=(
                        c.get("reason")
                        if c["mean"] is not None
                        else f"NO SCORE COMPUTED. {c.get('reason')}"
                    ),
                    status={
                        "ok": "FEASIBLE",
                        "selected": "BEST_FEASIBLE",
                        "exceeded_ram": "EXCEEDED_RAM",
                        "timeout": "TIMEOUT",
                    }[c["status"]],
                )
            )
        return experiments

    # ------------------------------------------------------------------
    @classmethod
    def run_tournament(
        cls,
        dataset_profile: dict[str, Any],
        constraints: dict[str, Any],
    ) -> dict[str, Any]:
        """Fit every candidate under real CV and return the full measured report."""
        max_ram_mb = float(constraints.get("maxRamMb", 1024) or 1024)
        time_budget = float(constraints.get("maxTimeMin", 10) or 10) * 60.0
        # auto-sklearn 2.0's rule: no single candidate may eat the whole budget.
        per_candidate_budget = max(5.0, time_budget / 10.0)
        row_cap = int(constraints.get("maxTrainRows", _DEFAULT_ROW_CAP) or _DEFAULT_ROW_CAP)

        report: dict[str, Any] = {
            "error": None,
            "caveats": [],
            "leakage_findings": [],
            "candidates": [],
            "n_rows": 0,
            "n_features": 0,
            "metric_name": "not computed",
        }

        try:
            df, target = cls._load(dataset_profile, row_cap, report)
            task, task_reason = _infer_task(df[target])
        except _Unsupported as exc:
            report["error"] = str(exc)
            return report
        except Exception as exc:  # unreadable file, bad parquet, etc.
            report["error"] = f"could not load the dataset: {exc}"
            return report

        y = df[target]
        numeric, categorical, dropped = _split_columns(df, target)
        if not numeric and not categorical:
            report["error"] = (
                "no usable feature columns after dropping constants, identifiers and datetimes: "
                + "; ".join(f"{k} ({v})" for k, v in dropped.items())
            )
            return report

        n_rows = len(df)
        n_splits = 5
        class_counts: dict[str, int] = {}
        if task in ("binary", "multiclass"):
            counts = y.value_counts()
            class_counts = {str(k): int(v) for k, v in counts.items()}
            min_class = int(counts.min())
            if min_class < 2:
                report["error"] = (
                    f"rarest class has {min_class} row(s); cross-validation needs at least 2"
                )
                return report
            if min_class < n_splits:
                n_splits = min_class
                report["caveats"].append(
                    f"n_splits reduced to {n_splits}: the rarest class has only {min_class} rows"
                )

        if n_rows < n_splits * 2:
            report["error"] = f"{n_rows} usable rows is too few for {n_splits}-fold cross-validation"
            return report

        split = _choose_splitter(df, target, task, n_splits)
        if split["time_col"]:
            # Time-ordered folds are only meaningful on time-ordered rows.
            order = np.asarray(_to_datetime(df[split["time_col"]]).argsort())
            df = df.iloc[order].reset_index(drop=True)
            y = df[target]

        X = df[numeric + categorical]
        scoring, headline, metric_human = _scoring(task)
        metric_name = f"{metric_human} ({n_splits}-fold {split['name']} CV)"

        report.update({
            "task": task,
            "task_reason": task_reason,
            "n_rows": n_rows,
            "n_features": len(numeric) + len(categorical),
            "numeric_features": numeric,
            "categorical_features": categorical,
            "dropped_columns": dropped,
            "target": target,
            "class_balance": class_counts,
            "splitter": split["name"],
            "splitter_reason": split["reason"],
            "group_col": split["group_col"],
            "time_col": split["time_col"],
            "n_splits": n_splits,
            "metric_name": metric_name,
            "metric_key": headline,
            "pipeline_steps": ["ColumnTransformer(impute+scale | impute+onehot)", "estimator"],
            "leakage_findings": _leakage_findings(df, target, task, numeric, split),
        })
        if task == "binary" and class_counts:
            # AP is meaningless without the base rate next to it.
            report["positive_rate"] = round(min(class_counts.values()) / n_rows, 6)

        if task in ("binary", "multiclass"):
            # Encode labels to integers with the MINORITY class as 1. roc_auc /
            # average_precision raise on string labels with no pos_label, which
            # would fail every fold; and for binary the minority class is the
            # one the positive-class metrics are meant to be about.
            order = [k for k, _ in sorted(class_counts.items(), key=lambda kv: -kv[1])]
            mapping = {label: idx for idx, label in enumerate(order)}
            y = y.astype(str).map(mapping).astype(int)
            report["class_encoding"] = mapping

        # Reliability: events per parameter. Not a refusal (EPV alone is not
        # sufficient grounds), but an unflagged point estimate from an
        # under-powered fit would be misleading.
        n_features = report["n_features"]
        events = min(class_counts.values()) if class_counts else n_rows
        epp = events / max(n_features, 1)
        report["reliability"] = {"epp": round(epp, 2), "low_power": bool(epp < 10)}
        if epp < 10:
            report["caveats"].append(
                f"low statistical power: {epp:.1f} events per predictor (rule of thumb is >=10); "
                "fold-score spread is wide at this size and the point estimates are not stable"
            )

        preprocessor = _preprocessor(numeric, categorical)
        pilot_n = min(_PILOT_ROWS, n_rows)
        spent = 0.0

        # sklearn's temporary chunk allocations get a fraction of the ceiling.
        working_memory = max(64, int(max_ram_mb // 4))
        with sklearn.config_context(working_memory=working_memory):
            for cand in _candidates(task):
                entry = cls._run_candidate(
                    cand=cand,
                    X=X,
                    y=y,
                    preprocessor=preprocessor,
                    split=split,
                    scoring=scoring,
                    headline=headline,
                    n_rows=n_rows,
                    n_splits=n_splits,
                    pilot_n=pilot_n,
                    max_ram_mb=max_ram_mb,
                    remaining_budget=max(0.0, min(per_candidate_budget, time_budget - spent)),
                    time_budget=time_budget,
                )
                spent += entry["measured_seconds"]
                report["candidates"].append(entry)

            cls._select(report, headline)
            cls._permutation_gate(report, X, y, preprocessor, split, headline, scoring, spent, time_budget)

        report["caveats"].append(
            "no hyperparameters were searched, so these scores carry no selection-optimism bias; "
            "they are also not the best achievable — only the best of a fixed 4-candidate ladder"
        )
        for f in report["leakage_findings"]:
            report["caveats"].append(f"possible leakage: {f}")
        return report

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    @staticmethod
    def _load(dataset_profile: dict[str, Any], row_cap: int, report: dict[str, Any]) -> tuple[pd.DataFrame, str]:
        raw_path = dataset_profile.get("filePath")
        if not raw_path:
            raise _Unsupported(
                "dataset profile carries no filePath, so there is nothing to train on. "
                "Nothing was trained and no metric is reported."
            )
        path = Path(raw_path)
        if not path.exists():
            raise _Unsupported(f"dataset file no longer exists at {path}")

        df = _read_frame(path, row_cap)
        total = int(dataset_profile.get("rowCount") or len(df))
        if total > len(df):
            report["caveats"].append(
                f"trained on the first {len(df):,} of {total:,} rows (row cap {row_cap:,}); "
                "this is a head sample, not a random sample, so an ordered file biases it"
            )

        target = dataset_profile.get("targetCandidate")
        if target not in df.columns:
            if target:
                raise _Unsupported(f"target column '{target}' is not in {path.name}")
            target = str(df.columns[-1])
            report["caveats"].append(
                f"no target was declared; used the last column '{target}' — verify this is the intended target"
            )
        before = len(df)
        df = df[df[target].notna()].reset_index(drop=True)
        if len(df) < before:
            report["caveats"].append(f"dropped {before - len(df):,} row(s) with a missing target")
        if df.empty:
            raise _Unsupported(f"every row has a missing '{target}'")
        return df, str(target)

    # ------------------------------------------------------------------
    @classmethod
    def _run_candidate(
        cls,
        cand: dict[str, Any],
        X: pd.DataFrame,
        y: pd.Series,
        preprocessor: ColumnTransformer,
        split: dict[str, Any],
        scoring: dict[str, str],
        headline: str,
        n_rows: int,
        n_splits: int,
        pilot_n: int,
        max_ram_mb: float,
        remaining_budget: float,
        time_budget: float,
    ) -> dict[str, Any]:
        base = {
            "name": cand["name"],
            "algorithm": cand["algorithm"],
            "is_baseline": cand["baseline"],
            "params_source": "default",
            "fold_scores": [],
            "mean": None,
            "corrected_se": None,
            "secondary": {},
            "measured_seconds": 0.0,
            "peak_rss_mb": 0.0,
            "estimated_time_sec": 0.0,
            "estimated_ram_mb": 0.0,
            "status": "ok",
            "reason": None,
        }

        def _pipeline() -> Pipeline:
            return Pipeline([("prep", preprocessor), ("model", cand["make"]())])

        # --- pilot fit: a real, measured fit on a subsample -----------------
        pilot_stats: dict[str, float] = {}
        try:
            _measured(lambda: _pipeline().fit(X.head(pilot_n), y.head(pilot_n)), pilot_stats)
        except MemoryError:
            base.update(
                status="exceeded_ram",
                measured_seconds=pilot_stats.get("seconds", 0.0),
                peak_rss_mb=pilot_stats.get("peak_rss_mb", 0.0),
                estimated_ram_mb=pilot_stats.get("peak_rss_mb", 0.0),
                estimated_time_sec=pilot_stats.get("seconds", 0.0),
                reason=(
                    f"MemoryError during the pilot fit on {pilot_n:,} rows after "
                    f"{pilot_stats.get('peak_rss_mb', 0.0):.0f} MB of measured growth"
                ),
            )
            return base
        except Exception as exc:
            base.update(
                status="error",
                measured_seconds=pilot_stats.get("seconds", 0.0),
                peak_rss_mb=pilot_stats.get("peak_rss_mb", 0.0),
                reason=f"pilot fit failed: {type(exc).__name__}: {exc}",
            )
            return base

        pilot_sec = pilot_stats["seconds"]
        pilot_ram = pilot_stats["peak_rss_mb"]
        growth = _scale(pilot_n, n_rows, cand["cost"])
        # k folds, each fitting (k-1)/k of the data, plus a 1.2 safety margin on RAM.
        est_time = pilot_sec * growth * n_splits * ((n_splits - 1) / n_splits)
        est_ram = max(pilot_ram, pilot_ram * growth * 1.2)
        base["estimated_time_sec"] = est_time
        base["estimated_ram_mb"] = est_ram
        base["measured_seconds"] = pilot_sec
        base["peak_rss_mb"] = pilot_ram
        pilot_note = (
            f"extrapolated from a real pilot fit on {pilot_n:,} of {n_rows:,} rows that measured "
            f"{pilot_sec:.2f}s and {pilot_ram:.0f} MB; the reported actual figures are that pilot, "
            "not a full run"
        )

        if est_ram > max_ram_mb:
            base.update(
                status="exceeded_ram",
                reason=f"not run: estimated {est_ram:.0f} MB exceeds the {max_ram_mb:.0f} MB ceiling — {pilot_note}",
            )
            return base
        if est_time > remaining_budget:
            base.update(
                status="timeout",
                reason=(
                    f"not run: estimated {est_time:.0f}s exceeds the {remaining_budget:.0f}s remaining for this "
                    f"candidate (total budget {time_budget:.0f}s, capped at a tenth per candidate) — {pilot_note}"
                ),
            )
            return base

        # --- full cross-validation, measured --------------------------------
        cv_stats: dict[str, float] = {}
        try:
            cv = _measured(
                lambda: cross_validate(
                    _pipeline(), X, y,
                    cv=split["splitter"], groups=split["groups"], scoring=scoring,
                    return_train_score=False, error_score="raise",
                ),
                cv_stats,
            )
        except MemoryError:
            base.update(
                status="exceeded_ram",
                measured_seconds=cv_stats.get("seconds", 0.0),
                peak_rss_mb=cv_stats.get("peak_rss_mb", 0.0),
                reason=(
                    f"MemoryError during cross-validation after {cv_stats.get('peak_rss_mb', 0.0):.0f} MB "
                    f"of measured growth and {cv_stats.get('seconds', 0.0):.1f}s"
                ),
            )
            return base
        except Exception as exc:
            base.update(
                status="error",
                measured_seconds=cv_stats.get("seconds", 0.0),
                peak_rss_mb=cv_stats.get("peak_rss_mb", 0.0),
                reason=f"cross-validation failed: {type(exc).__name__}: {exc}",
            )
            return base

        base["measured_seconds"] = cv_stats["seconds"]
        base["peak_rss_mb"] = cv_stats["peak_rss_mb"]
        folds = np.asarray(cv[f"test_{headline}"], dtype=float)
        if not np.isfinite(folds).any():
            base.update(status="error", reason=f"every fold returned a non-finite {headline}")
            return base

        n_test = n_rows // n_splits
        base["fold_scores"] = [round(float(v), 6) for v in folds]
        base["mean"] = float(np.nanmean(folds))
        base["corrected_se"] = _corrected_se(folds[np.isfinite(folds)], n_test, n_rows - n_test)
        base["secondary"] = {
            key: round(float(np.nanmean(cv[f"test_{key}"])), 6)
            for key in scoring if key != headline and f"test_{key}" in cv
        }

        # Measured, not estimated: the ceilings are checked against what happened.
        if base["peak_rss_mb"] > max_ram_mb:
            base.update(
                status="exceeded_ram",
                reason=f"measured {base['peak_rss_mb']:.0f} MB peak growth, over the {max_ram_mb:.0f} MB ceiling",
            )
        elif base["measured_seconds"] > remaining_budget:
            base.update(
                status="timeout",
                reason=(
                    f"measured {base['measured_seconds']:.1f}s, over the {remaining_budget:.0f}s allowed for one "
                    "candidate; the score below is real but the run does not fit the budget"
                ),
            )
        return base

    # ------------------------------------------------------------------
    @staticmethod
    def _select(report: dict[str, Any], headline: str) -> None:
        """Pick a champion only if it beats the baseline by more than the corrected SE."""
        baseline = next((c for c in report["candidates"] if c["is_baseline"] and c["mean"] is not None), None)
        report["baseline"] = (
            {"name": baseline["name"], "mean": round(baseline["mean"], 6), "fold_scores": baseline["fold_scores"]}
            if baseline else None
        )
        runners = [
            c for c in report["candidates"]
            if not c["is_baseline"] and c["status"] == "ok" and c["mean"] is not None
        ]
        if not runners:
            report["selected"] = None
            report["selection_reason"] = "no non-baseline candidate completed inside the resource ceilings"
            return

        best = max(runners, key=lambda c: c["mean"])
        base_mean = baseline["mean"] if baseline else 0.0
        gap = best["mean"] - base_mean
        se = best["corrected_se"]
        se = 0.0 if se is None or math.isnan(se) else se

        if gap <= se:
            report["selected"] = None
            report["selection_reason"] = (
                f"nothing was selected: the best candidate ({best['name']}, {report['metric_key']}="
                f"{best['mean']:.4f}) beats the baseline ({base_mean:.4f}) by {gap:.4f}, which is inside "
                f"its own corrected standard error ({se:.4f}, Nadeau-Bengio). That gap is noise."
            )
            report["caveats"].append(
                "no candidate separated itself from the trivial baseline by more than one corrected SE"
            )
            return

        best["status"] = "selected"
        report["selected"] = best["name"]
        report["selection_reason"] = (
            f"{best['name']} scored {best['mean']:.4f} vs the baseline's {base_mean:.4f} "
            f"(gap {gap:.4f} > corrected SE {se:.4f})"
        )
        spread = float(np.std(best["fold_scores"], ddof=1)) if len(best["fold_scores"]) > 1 else 0.0
        if gap > 0 and spread > gap / 3:
            # ponytail: flagged, not auto-escalated. Repeated k-fold would settle
            # it at 2-3x the compute; spending that silently is worse than saying so.
            report["caveats"].append(
                f"fold-score spread ({spread:.4f}) exceeds a third of the model-minus-baseline gap "
                f"({gap:.4f}); a single {report['n_splits']}-fold CV cannot cleanly separate them — "
                "repeated k-fold would be needed"
            )

    # ------------------------------------------------------------------
    @staticmethod
    def _permutation_gate(
        report: dict[str, Any],
        X: pd.DataFrame,
        y: pd.Series,
        preprocessor: ColumnTransformer,
        split: dict[str, Any],
        headline: str,
        scoring: dict[str, str],
        spent: float,
        time_budget: float,
    ) -> None:
        """Empirical 'is there any signal' p-value — only when it is affordable.

        A permutation test is n_permutations full CV runs. It is run only when
        that whole cost fits in a quarter of the remaining budget; otherwise it
        is skipped and the skip is recorded, never quietly omitted.
        """
        winner = next((c for c in report["candidates"] if c["status"] == "selected"), None)
        if winner is None:
            report["permutation_test"] = {"ran": False, "reason": "no candidate was selected"}
            return
        n_perm = 30
        cost = winner["measured_seconds"] * (n_perm + 1)
        affordable = min(30.0, max(0.0, time_budget - spent) * 0.25)
        if cost > affordable:
            report["permutation_test"] = {
                "ran": False,
                "reason": (
                    f"skipped: {n_perm} permutations would cost about {cost:.0f}s "
                    f"({winner['measured_seconds']:.1f}s per CV), over the {affordable:.0f}s allowed"
                ),
            }
            report["caveats"].append("permutation significance test skipped for budget; see permutation_test.reason")
            return

        cand = next(c for c in _candidates(report["task"]) if c["name"] == winner["name"])
        pipe = Pipeline([("prep", preprocessor), ("model", cand["make"]())])
        try:
            score, _, p_value = permutation_test_score(
                pipe, X, y, groups=split["groups"], cv=split["splitter"],
                scoring=scoring[headline], n_permutations=n_perm, random_state=_SEED,
            )
        except Exception as exc:
            report["permutation_test"] = {"ran": False, "reason": f"failed: {type(exc).__name__}: {exc}"}
            return
        report["permutation_test"] = {
            "ran": True, "n_permutations": n_perm,
            "score": round(float(score), 6), "p_value": round(float(p_value), 6),
        }
        if p_value > 0.05:
            report["caveats"].append(
                f"permutation test p={p_value:.3f}: the score is not distinguishable from what this "
                "model achieves on shuffled labels"
            )
