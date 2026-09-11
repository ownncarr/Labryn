"""Modelling a file that has NO TARGET COLUMN — and saying what that can honestly mean.

WHY THIS FILE EXISTS
--------------------
`model_engine` can only model a dataset that carries a target: `_infer_task`
returned exactly "regression", "binary" or "multiclass", and a grep for
cluster / anomaly / outlier / pca / kmeans across it returned nothing. So logs,
transactions, sensor streams, embeddings — every file a user uploads to ask
"what is in here?" — could not be modelled at all.

WHY IT IS A SEPARATE MODULE AND NOT FOUR MORE ROWS IN THE LADDER
----------------------------------------------------------------
An unsupervised fit has NO GROUND TRUTH, so "which candidate won" is a
different question, not a harder one, and the supervised machinery CANNOT be
reused to answer it. Concretely, and this is the whole design:

* `cross_validate` needs a `y`. There is none. Every fit here is ONE fit on all
  rows, so nothing in this module may borrow the words "held out", "fold" or
  "out of sample" — which is exactly what `model_contract.score_record`'s label
  says, and why :func:`_score_record` replaces it rather than calling it.
* CLUSTERING indices (silhouette, Calinski-Harabasz, Davies-Bouldin) are
  INTERNAL: they measure how geometrically separated the groups this algorithm
  drew are, not whether those groups exist. Uniform noise scores a perfectly
  respectable silhouette. So the number is reported WITH that sentence attached
  and a selected clustering is never described as validated.
* ANOMALY detection with no labels has no precision and no recall. The only
  honest figures are the contamination rate we ASSUMED and the number of rows
  that came back flagged — and for IsolationForest those two are the same fact
  said twice, because the model flags 5% precisely because it was told to. So
  no anomaly candidate is ever selected: there is no measurement that could
  rank them, and inventing one is the defect this codebase keeps paying for.
* DIMENSIONALITY REDUCTION is the one family with an honest measurable number:
  explained variance ratio is a real property of the fit. PCA and TruncatedSVD
  report it. NMF and FastICA do not decompose variance at all, so they carry
  NO score and the reason — a reconstruction error is on a different scale and
  ranking it against a variance ratio would be a fabricated comparison.

WHAT IS REUSED
--------------
Everything that already exists: `model_engine._read_frame`, `_split_columns`,
`_preprocessor`, `_measured` (psutil RSS sampling), `_scale` + the pilot-fit
feasibility estimator, `_progress_shape`/`_send` for the live stream,
`save_model_artifact`, `ModelEngine._project_experiments` and
`schemas.model.contract`. Every row this module writes carries the SAME
contract fields as a supervised row — including `notScoreableReason`, which is
where "this clustering cannot label a new file" finally gets said out loud.
"""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
import pandas as pd
import sklearn
from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
from sklearn.covariance import EllipticEnvelope
from sklearn.decomposition import NMF, PCA, FastICA, TruncatedSVD
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)
from sklearn.mixture import GaussianMixture
from sklearn.neighbors import LocalOutlierFactor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import MinMaxScaler
from sklearn.svm import OneClassSVM

from app.engines.model_engine import (
    _DEFAULT_ROW_CAP,
    _PILOT_ROWS,
    _SEED,
    ENCODER_TASK,
    PROGRESS_SINK,
    ModelEngine,
    _measured,
    _preprocessor,
    _progress_shape,
    _read_frame,
    _scale,
    _send,
    _split_columns,
    save_model_artifact,
)
from app.schemas import model as model_contract

logger = logging.getLogger("labrynn.unsupervised")

#: The family ids this module answers for. They are `capabilities._CATALOGUE`'s
#: ids, not a private vocabulary — `test_unsupervised.py` fails mechanically if
#: the two lists ever disagree, because one fact enumerated twice is the defect
#: this codebase keeps paying for.
ANOMALY = "anomaly"
CLUSTERING = "clustering"
#: NOT re-typed: this same string is the `task` written into the encoder's
#: artefact, and `model_engine.score_with_artifact` dispatches on it to call
#: `transform` instead of `predict`. Two spellings of it would mean a saved
#: decomposition that cannot be applied while its row says it can.
ENCODER = ENCODER_TASK

#: The share of rows an outlier detector is TOLD to flag. It is an assumption,
#: not a measurement, and it is named once here so the estimator argument and
#: the sentence that confesses it cannot drift apart.
_CONTAMINATION = 0.05

#: How many groups the k-based clusterers are told to find. Also an assumption:
#: nothing in an unlabelled file says how many groups it holds. NOT swept over
#: a range, deliberately — picking k by the best silhouette means selecting on
#: the same internal index we then report, which reads as evidence and is not.
#: ponytail: fixed k; sweep it when a caller can state the k it wants.
_N_CLUSTERS = 4

#: Components asked of a decomposition, and the cumulative-variance line whose
#: crossing point is reported. Both are stated in the row, never implied.
_MAX_COMPONENTS = 10
_EVR_THRESHOLD = 0.90

#: silhouette_score is O(n^2) in memory. sklearn's own `sample_size` argument
#: (seeded) is the fix; above this many rows the index is a sample and the row
#: says so rather than quietly reporting a different measurement.
_SILHOUETTE_SAMPLE = 5_000


# ---------------------------------------------------------------------------
# The ladders
# ---------------------------------------------------------------------------
# Same shape as `model_engine._candidates`: a short fixed portfolio, nothing
# tuned, so no selection-optimism bias. `make` takes the component count so one
# call shape covers all three families; the two that have no components ignore
# it. `cost` feeds `_scale`: "quadratic" is the honest answer for the pairwise
# learners (OneClassSVM, LocalOutlierFactor, Agglomerative), and calling them
# "nlogn" would have let the pre-flight estimate wave through the exact fits
# that OOM a laptop.
_LADDERS: dict[str, tuple[dict[str, Any], ...]] = {
    ANOMALY: (
        {"name": "Isolation Forest (100 trees)", "algorithm": "IsolationForest", "cost": "nlogn",
         "make": lambda k: IsolationForest(contamination=_CONTAMINATION, random_state=_SEED)},
        {"name": "Local Outlier Factor (k=20)", "algorithm": "LocalOutlierFactor", "cost": "quadratic",
         "make": lambda k: LocalOutlierFactor(contamination=_CONTAMINATION)},
        {"name": "One-Class SVM (RBF)", "algorithm": "OneClassSVM", "cost": "quadratic",
         # OneClassSVM has NO contamination parameter. `nu` is an UPPER BOUND on
         # the outlier fraction, not a quota, which is why this candidate can
         # come back flagging a different share than the three that were handed
         # a contamination — and the row reports both numbers for that reason.
         "make": lambda k: OneClassSVM(nu=_CONTAMINATION, kernel="rbf", gamma="scale")},
        {"name": "Elliptic Envelope (robust covariance)", "algorithm": "EllipticEnvelope", "cost": "nlogn",
         "make": lambda k: EllipticEnvelope(contamination=_CONTAMINATION, random_state=_SEED)},
    ),
    CLUSTERING: (
        {"name": f"KMeans (k={_N_CLUSTERS})", "algorithm": "KMeans", "cost": "linear",
         "make": lambda k: KMeans(n_clusters=_N_CLUSTERS, n_init=10, random_state=_SEED)},
        {"name": "DBSCAN (eps=0.5, min_samples=5)", "algorithm": "DBSCAN", "cost": "quadratic",
         "make": lambda k: DBSCAN(eps=0.5, min_samples=5)},
        {"name": f"Agglomerative (Ward, k={_N_CLUSTERS})", "algorithm": "AgglomerativeClustering",
         "cost": "quadratic", "make": lambda k: AgglomerativeClustering(n_clusters=_N_CLUSTERS)},
        {"name": f"Gaussian Mixture ({_N_CLUSTERS} components)", "algorithm": "GaussianMixture",
         "cost": "linear",
         "make": lambda k: GaussianMixture(n_components=_N_CLUSTERS, random_state=_SEED)},
    ),
    ENCODER: (
        {"name": "PCA", "algorithm": "PCA", "cost": "nlogn",
         "make": lambda k: PCA(n_components=k, random_state=_SEED)},
        {"name": "Truncated SVD", "algorithm": "TruncatedSVD", "cost": "nlogn",
         "make": lambda k: TruncatedSVD(n_components=k, random_state=_SEED)},
        # NMF cannot take negative values, and the shared preprocessor ends in a
        # StandardScaler, which produces them on every numeric column. A
        # MinMaxScaler between the two is what makes this candidate runnable at
        # all; without it the pilot fit raises on every dataset and the row
        # reads "error" forever.
        {"name": "NMF (non-negative factorisation)", "algorithm": "NMF", "cost": "nlogn",
         "pre": lambda: [("nonneg", MinMaxScaler())],
         "make": lambda k: NMF(n_components=k, init="nndsvda", max_iter=500, random_state=_SEED)},
        {"name": "FastICA", "algorithm": "FastICA", "cost": "nlogn",
         "make": lambda k: FastICA(n_components=k, max_iter=500, whiten="unit-variance",
                                   random_state=_SEED)},
    ),
}

#: What each family can fit, READ OFF the ladder that actually fits it.
#: `capabilities._architectures` imports this; a hand-written copy there or here
#: would go on naming an algorithm weeks after it was deleted.
ARCHITECTURES: dict[str, tuple[str, ...]] = {
    family: tuple(c["algorithm"] for c in ladder) for family, ladder in _LADDERS.items()
}

#: Every family id this module answers for. Derived, never re-typed.
FAMILIES: tuple[str, ...] = tuple(ARCHITECTURES)

#: The headline metric per family, in the words the row will carry. The anomaly
#: entry is a refusal on purpose: a metric name is a promise that a number
#: exists, and for an unlabelled detector none does.
_METRIC_NAME: dict[str, str] = {
    ANOMALY: ("none: an unlabelled outlier detector has no precision, no recall and no "
              "held-out score — only the contamination it was given and the rows it flagged"),
    CLUSTERING: "silhouette (INTERNAL index: geometric separation, not correctness)",
    ENCODER: "explained variance ratio (share of variance kept by the components)",
}

#: One fit on every row. Said in the words `model_contract` puts on the row, so
#: nothing downstream can read a fold count that never existed.
_SPLITTER = ("none: one fit on all rows — with no target there is nothing to hold out "
             "and nothing to score a held-out fold against")


# ---------------------------------------------------------------------------
# Entry point — the contract `capabilities._train_in_family` quotes
# ---------------------------------------------------------------------------
def train(
    dataset_path: str,
    *,
    family: str,
    target: Optional[str] = None,
    profile: Optional[dict[str, Any]] = None,
    nature: Any = None,
    artifact_dir: Path,
    run_id: Optional[str] = None,
    max_ram_mb: int = 1024,
    max_time_min: int = 5,
) -> dict[str, Any]:
    """Fit one unsupervised family and return rows in the supervised row shape.

    The signature is `capabilities._FAMILY_SIGNATURE` verbatim — it is a
    contract between two files that are owned separately, so it is matched here
    rather than improved on.

    `target`, `profile` and `nature` are what the caller already measured about
    this file. `target` is NOT predicted here (nothing in this module predicts
    anything); it is EXCLUDED from the feature matrix, because clustering a
    file on a column the user calls the outcome produces groups that are about
    that column and says nothing else.
    """
    report: dict[str, Any] = {
        "error": None,
        "family": family,
        "task": family,
        "model_id_prefix": run_id or f"urun-{uuid.uuid4().hex[:8]}",
        "artifact": None,
        "seed": _SEED,
        "sklearn_version": sklearn.__version__,
        "caveats": [],
        "candidates": [],
        "n_rows": 0,
        "n_features": 0,
        "target": None,
        "metric_name": _METRIC_NAME.get(family, "not computed"),
        "metric_key": family,
        "splitter": _SPLITTER,
        # There is no future value to forecast, so the out-of-sample gate is not
        # skipped for budget — it does not apply. Written in the shape
        # `model_contract.holdout_record` already reads, so the row says so
        # without a second holdout vocabulary being invented here.
        "walk_forward": {"ran": False, "reason": (
            "an unsupervised fit has no target, so there is no future value to predict and no "
            "persistence, momentum or constant baseline that could be beaten. Nothing about this "
            "model has been tested out of sample.")},
    }
    if family not in _LADDERS:
        report["error"] = (
            f"unknown model family {family!r}. This module fits {', '.join(FAMILIES)}."
        )
        return _fail(report)

    path = Path(dataset_path)
    if not path.exists():
        report["error"] = f"dataset file no longer exists at {path}"
        return _fail(report)
    try:
        row_cap = int((profile or {}).get("maxTrainRows") or _DEFAULT_ROW_CAP)
        df = _read_frame(path, row_cap)
    except Exception as exc:
        report["error"] = f"could not load the dataset: {exc}"
        return _fail(report)
    if df.empty:
        report["error"] = f"{path.name} has no rows to fit"
        return _fail(report)

    # `_split_columns` already drops constants, identifiers, datetimes and every
    # second time axis, and records WHY for each. Reused rather than re-decided:
    # a second opinion on "is this column a feature" is two answers that drift.
    numeric, categorical, dropped = _split_columns(df, target)
    if target and target in df.columns:
        report["caveats"].append(
            f"'{target}' was excluded from the features: it is the column this file calls its "
            "outcome, and grouping or encoding a file by its own outcome describes that column "
            "rather than the data. Nothing here predicts it — train the supervised tournament for that."
        )
    if not numeric and not categorical:
        report["error"] = (
            "no usable feature columns after dropping constants, identifiers and datetimes: "
            + "; ".join(f"{k} ({v})" for k, v in dropped.items())
        )
        return _fail(report)

    X = df[numeric + categorical]
    n_rows = len(X)
    if n_rows < _N_CLUSTERS + 1:
        report["error"] = (
            f"{n_rows} usable row(s) is too few to fit any of these models: the k-based "
            f"clusterers alone need more than {_N_CLUSTERS}."
        )
        return _fail(report)

    report.update({
        "n_rows": n_rows,
        "n_features": len(numeric) + len(categorical),
        "numeric_features": numeric,
        "categorical_features": categorical,
        "dropped_columns": dropped,
    })

    preprocessor = _preprocessor(numeric, categorical)
    # Fitted ONCE here, and for one reason: a decomposition needs its component
    # count before it is built, and that count is bounded by the width AFTER
    # one-hot encoding, which nothing knows until the encoder has seen the data.
    # The pipelines below refit it in place exactly as the supervised ladder does.
    try:
        width = int(np.asarray(preprocessor.fit_transform(X.head(min(n_rows, 5_000)))).shape[1])
    except Exception as exc:
        report["error"] = f"the feature matrix could not be built: {type(exc).__name__}: {exc}"
        return _fail(report)
    # The width AFTER one-hot encoding, which is not `n_features` (the count of
    # original columns) and was stated as if it were: a file with one 5-level
    # categorical read "7 preprocessed columns" in `metric_name` and "3
    # preprocessed feature(s)" in the score label of the same row. Recorded once,
    # here, and read by both.
    report["preprocessed_width"] = width
    if family == ENCODER and width < 2:
        report["error"] = (
            f"only {width} column survives preprocessing, so there is nothing to reduce. "
            "An encoder needs at least 2 input columns to project from."
        )
        return _fail(report)
    # TruncatedSVD requires STRICTLY fewer components than columns, which is the
    # binding constraint of the four, so it sets the count for all of them —
    # comparing two decompositions fitted at different widths would compare the
    # widths rather than the methods.
    n_components = max(1, min(_MAX_COMPONENTS, width - 1, n_rows - 1))
    if family == ENCODER:
        report["n_components"] = n_components
        report["metric_name"] = (
            f"explained variance ratio over {n_components} components "
            f"(of {report['preprocessed_width']} preprocessed columns)"
        )

    time_budget = float(max_time_min or 5) * 60.0
    # auto-sklearn 2.0's rule, the same one the supervised tournament applies:
    # no single candidate may eat the whole budget.
    per_candidate = max(5.0, time_budget / 10.0)
    ladder = _LADDERS[family]
    spent = 0.0
    fitted: dict[str, Pipeline] = {}

    for position, cand in enumerate(ladder, start=1):
        entry = _run_candidate(
            cand=cand, family=family, X=X, preprocessor=preprocessor,
            n_components=n_components, n_rows=n_rows,
            max_ram_mb=float(max_ram_mb or 1024),
            remaining_budget=max(0.0, min(per_candidate, time_budget - spent)),
            time_budget=time_budget, index=position, count=len(ladder), fitted=fitted,
        )
        spent += entry["measured_seconds"]
        report["candidates"].append(entry)
        if entry.get("trained"):
            _send(PROGRESS_SINK.get(), phase="candidate_finished", candidate=entry["name"],
                  candidateIndex=position, candidateCount=len(ladder), status=entry["status"],
                  metric=family, score=entry["mean"], iteration=None, **entry["progress"])

    _select(report, fitted)
    _caveats(report, family)
    artifact = _persist(report, fitted, X, Path(artifact_dir))
    return {
        "error": None,
        "models": _rows(report, artifact),
        "report": report,
        "artifact": artifact,
        "artifactNote": report.get("artifact_note"),
    }


def _fail(report: dict[str, Any]) -> dict[str, Any]:
    """A refusal in the shape the caller reads, with no half-built model rows."""
    return {"error": report["error"], "models": [], "report": report, "artifact": None}


# ---------------------------------------------------------------------------
# One candidate
# ---------------------------------------------------------------------------
def _run_candidate(
    *,
    cand: dict[str, Any],
    family: str,
    X: pd.DataFrame,
    preprocessor: Any,
    n_components: int,
    n_rows: int,
    max_ram_mb: float,
    remaining_budget: float,
    time_budget: float,
    index: int,
    count: int,
    fitted: dict[str, Pipeline],
) -> dict[str, Any]:
    """Pilot fit, ceilings, full fit, honest measurement — in that order.

    The pilot-and-extrapolate shape is `model_engine._run_candidate`'s, and the
    two pieces that carry the actual arithmetic (`_measured`, `_scale`) are
    imported from it rather than copied. What is NOT shared is the middle: that
    function's body is `cross_validate` over k folds against a `y`, and there is
    no y here, so the fold arithmetic (`* n_splits * (n_splits - 1) / n_splits`)
    would be a cost this module never pays.
    """
    base: dict[str, Any] = {
        "name": cand["name"],
        "algorithm": cand["algorithm"],
        "family": family,
        "is_baseline": False,
        "params_source": "default",
        "fold_scores": [],
        "mean": None,
        "corrected_se": None,
        "secondary": {},
        "measurement": {},
        "measured_seconds": 0.0,
        "peak_rss_mb": 0.0,
        "estimated_time_sec": 0.0,
        "estimated_ram_mb": 0.0,
        "status": "ok",
        "reason": None,
    }

    def _pipeline() -> Pipeline:
        steps: list[tuple[str, Any]] = [("prep", preprocessor)]
        if cand.get("pre"):
            steps.extend(cand["pre"]())
        steps.append(("model", cand["make"](n_components)))
        return Pipeline(steps)

    pilot_n = min(_PILOT_ROWS, n_rows)
    stats: dict[str, float] = {}
    pilot_pipe = _pipeline()
    try:
        _measured(lambda: _fit_and_read(pilot_pipe, X.head(pilot_n), family), stats)
    except MemoryError:
        base.update(status="exceeded_ram", measured_seconds=stats.get("seconds", 0.0),
                    peak_rss_mb=stats.get("peak_rss_mb", 0.0),
                    estimated_ram_mb=stats.get("peak_rss_mb", 0.0),
                    estimated_time_sec=stats.get("seconds", 0.0),
                    reason=(f"MemoryError during the pilot fit on {pilot_n:,} rows after "
                            f"{stats.get('peak_rss_mb', 0.0):.0f} MB of measured growth"))
        return base
    except Exception as exc:
        base.update(status="error", measured_seconds=stats.get("seconds", 0.0),
                    peak_rss_mb=stats.get("peak_rss_mb", 0.0),
                    reason=f"pilot fit failed: {type(exc).__name__}: {exc}")
        return base

    growth = _scale(pilot_n, n_rows, cand["cost"])
    est_time = stats["seconds"] * growth
    est_ram = max(stats["peak_rss_mb"], stats["peak_rss_mb"] * growth * 1.2)
    base.update(estimated_time_sec=est_time, estimated_ram_mb=est_ram,
                measured_seconds=stats["seconds"], peak_rss_mb=stats["peak_rss_mb"])
    pilot_note = (
        f"extrapolated from a real pilot fit on {pilot_n:,} of {n_rows:,} rows that measured "
        f"{stats['seconds']:.2f}s and {stats['peak_rss_mb']:.0f} MB; the reported actual figures "
        "are that pilot, not a full run"
    )
    if est_ram > max_ram_mb:
        base.update(status="exceeded_ram", reason=(
            f"not run: estimated {est_ram:.0f} MB exceeds the {max_ram_mb:.0f} MB ceiling "
            f"— {pilot_note}"))
        return base
    if est_time > remaining_budget:
        base.update(status="timeout", reason=(
            f"not run: estimated {est_time:.0f}s exceeds the {remaining_budget:.0f}s remaining for "
            f"this candidate (total budget {time_budget:.0f}s, capped at a tenth per candidate) "
            f"— {pilot_note}"))
        return base

    # Announced only here, below both refusals: a candidate the ceilings turned
    # away was never trained, and a "started" frame with no finish renders in
    # the panel as live work that never ends.
    base["trained"] = True
    base["progress"] = _progress_shape(pilot_pipe.steps[-1][1], watchable=False)
    _send(PROGRESS_SINK.get(), phase="candidate_started", candidate=cand["name"],
          algorithm=cand["algorithm"], candidateIndex=index, candidateCount=count,
          iteration=None, **base["progress"])

    pipe = _pipeline()
    full: dict[str, float] = {}
    try:
        out = _measured(lambda: _fit_and_read(pipe, X, family), full)
    except MemoryError:
        base.update(status="exceeded_ram", measured_seconds=full.get("seconds", 0.0),
                    peak_rss_mb=full.get("peak_rss_mb", 0.0),
                    reason=(f"MemoryError during the full fit after "
                            f"{full.get('peak_rss_mb', 0.0):.0f} MB of measured growth"))
        return base
    except Exception as exc:
        base.update(status="error", measured_seconds=full.get("seconds", 0.0),
                    peak_rss_mb=full.get("peak_rss_mb", 0.0),
                    reason=f"fit failed: {type(exc).__name__}: {exc}")
        return base

    base["measured_seconds"] = full["seconds"]
    base["peak_rss_mb"] = full["peak_rss_mb"]
    measurement, score, why_no_score = _measure(family, pipe, X, out, n_rows)
    base["measurement"] = measurement
    base["mean"] = score
    if score is None:
        base["reason"] = why_no_score
    fitted[cand["name"]] = pipe

    # Measured, not estimated: the ceilings are checked against what happened.
    if base["peak_rss_mb"] > max_ram_mb:
        base.update(status="exceeded_ram", reason=(
            f"measured {base['peak_rss_mb']:.0f} MB peak growth, over the "
            f"{max_ram_mb:.0f} MB ceiling"))
    elif base["measured_seconds"] > remaining_budget:
        base.update(status="timeout", reason=(
            f"measured {base['measured_seconds']:.1f}s, over the {remaining_budget:.0f}s allowed "
            "for one candidate; the measurement below is real but the run does not fit the budget"))
    return base


def _fit_and_read(pipe: Pipeline, X: pd.DataFrame, family: str) -> Any:
    """Fit, and return the thing this family is actually about.

    One call, not fit-then-predict: `DBSCAN`, `AgglomerativeClustering` and
    `LocalOutlierFactor` have no `predict` at all — they label the rows they
    were fitted on and nothing else — so asking for labels any other way works
    for half the ladder and raises for the other half.
    """
    if family == ENCODER:
        return np.asarray(pipe.fit_transform(X))
    return np.asarray(pipe.fit_predict(X))


# ---------------------------------------------------------------------------
# Measurement — the only numbers this module is allowed to report
# ---------------------------------------------------------------------------
def _measure(
    family: str, pipe: Pipeline, X: pd.DataFrame, out: np.ndarray, n_rows: int
) -> tuple[dict[str, Any], Optional[float], Optional[str]]:
    """(what was measured, the selection score or None, why there is none).

    A `None` score is a first-class outcome here and NOT an error: it is what
    "no honest number exists for this candidate" looks like. Every caller that
    would otherwise reach for a default reads the reason instead.
    """
    if family == ANOMALY:
        flagged = int(np.sum(out == -1))
        return (
            {
                "contaminationAssumed": _CONTAMINATION,
                "contaminationParameter": (
                    "nu (an UPPER BOUND on the outlier fraction, not a quota)"
                    if isinstance(pipe.steps[-1][1], OneClassSVM) else "contamination"),
                "flagged": flagged,
                "flaggedShare": round(flagged / n_rows, 6) if n_rows else None,
                "rows": n_rows,
            },
            None,
            ("no score: with no labels there is no precision and no recall to compute, so nothing "
             "here can rank this detector against the others. It flagged "
             f"{flagged:,} of {n_rows:,} rows ({flagged / n_rows:.1%}) having been told to expect "
             f"{_CONTAMINATION:.1%}."),
        )

    if family == CLUSTERING:
        return _measure_clustering(pipe, X, out, n_rows)

    est = pipe.steps[-1][1]
    ratios = getattr(est, "explained_variance_ratio_", None)
    if ratios is None:
        # NMF and FastICA. They fit, they transform, and they do not decompose
        # variance — there is no explained-variance figure to read off them.
        # Reporting their reconstruction error as if it were comparable to a
        # variance ratio would be an invented metric, which is the one thing
        # this module is here not to do.
        return (
            {"components": int(np.asarray(out).shape[1]) if np.asarray(out).ndim > 1 else 1,
             "explainedVarianceRatio": None},
            None,
            (f"no score: {type(est).__name__} does not decompose variance, so it has no explained "
             "variance ratio. Its reconstruction error is on a different scale and ranking it "
             "against a variance ratio would compare two different quantities. Its fit is real and "
             "its output is usable; it simply cannot be scored against PCA."),
        )
    ratios = np.asarray(ratios, dtype=float)
    cumulative = np.cumsum(ratios)
    reached = np.argmax(cumulative >= _EVR_THRESHOLD) + 1 if (cumulative >= _EVR_THRESHOLD).any() else None
    return (
        {
            "components": int(len(ratios)),
            "explainedVarianceRatio": round(float(cumulative[-1]), 6),
            "perComponent": [round(float(r), 6) for r in ratios],
            "threshold": _EVR_THRESHOLD,
            # An absence, not a 0 and not the component count: "10 components do
            # not reach 90%" and "1 component reaches 90%" must not look alike.
            "componentsForThreshold": int(reached) if reached is not None else model_contract.unknown(
                f"{len(ratios)} components reach only {float(cumulative[-1]):.1%} of the variance, "
                f"short of the {_EVR_THRESHOLD:.0%} line — the crossing point is beyond what was fitted"),
        },
        round(float(cumulative[-1]), 6),
        None,
    )


def _measure_clustering(
    pipe: Pipeline, X: pd.DataFrame, labels: np.ndarray, n_rows: int
) -> tuple[dict[str, Any], Optional[float], Optional[str]]:
    """Silhouette + Calinski-Harabasz + Davies-Bouldin, on the matrix that was fitted.

    All three are INTERNAL indices, which is the fact the row has to carry —
    see :func:`_score_record`. Noise (-1, DBSCAN's own label) is EXCLUDED before
    any of them is computed: sklearn would otherwise treat "the rows that fit no
    cluster" as a cluster of its own, and a scattered noise set then pulls the
    index around for a group the algorithm explicitly declined to draw.
    """
    noise = int(np.sum(labels == -1))
    keep = labels != -1
    kept_labels = labels[keep]
    clusters = sorted({int(v) for v in kept_labels})
    sizes = {str(c): int(np.sum(kept_labels == c)) for c in clusters}
    measurement: dict[str, Any] = {
        "clusters": len(clusters),
        "clusterSizes": sizes,
        "noiseRows": noise,
        "assumedK": _N_CLUSTERS,
        "indexSampled": False,
    }
    if len(clusters) < 2:
        return measurement, None, (
            f"no score: this run produced {len(clusters)} cluster(s) over {n_rows:,} rows"
            + (f" plus {noise:,} rows labelled noise" if noise else "")
            + ". Every internal index needs at least two groups to compare, so there is nothing "
              "to measure — which is itself the finding: this algorithm found no structure here "
              "at these settings."
        )

    Xt = np.asarray(pipe[:-1].transform(X))[keep]
    sample = min(int(len(Xt)), _SILHOUETTE_SAMPLE)
    try:
        if sample < len(Xt):
            measurement["indexSampled"] = True
            measurement["indexSampleRows"] = sample
            sil = silhouette_score(Xt, kept_labels, sample_size=sample, random_state=_SEED)
        else:
            sil = silhouette_score(Xt, kept_labels)
        measurement["silhouette"] = round(float(sil), 6)
        measurement["calinskiHarabasz"] = round(float(calinski_harabasz_score(Xt, kept_labels)), 6)
        measurement["daviesBouldin"] = round(float(davies_bouldin_score(Xt, kept_labels)), 6)
    except Exception as exc:  # degenerate geometry (duplicate rows, one point per cluster)
        return measurement, None, (
            f"no score: the internal indices could not be computed on this labelling "
            f"({type(exc).__name__}: {exc})"
        )
    return measurement, measurement["silhouette"], None


# ---------------------------------------------------------------------------
# Selection — and the families where selecting at all would be a claim
# ---------------------------------------------------------------------------
def _select(report: dict[str, Any], fitted: dict[str, Pipeline]) -> None:
    """Pick a champion only where an honest number exists to pick on.

    `fitted` is here because the highest score is not on its own a usable
    answer: on the repo's own three-blob fixture DBSCAN wins the silhouette,
    cannot label a new file, and `_persist` then wrote NOTHING — a run whose
    KMeans scored 0.5212, has predict(), and was discarded for coming second.
    So the choice is over the candidates that can actually be reapplied, and
    the higher-scoring one that cannot becomes a stated caveat instead of a
    silently empty artefact.

    There is no baseline-plus-corrected-SE gate here and it is not an omission:
    that gate asks "did this beat predicting the mean", and predicting the mean
    is a thing you can only do with a target. The gate this family gets instead
    is the sentence attached to the number — see :func:`_score_record`.
    """
    family = report["family"]
    report["baseline"] = None
    if family == ANOMALY:
        report["selected"] = None
        report["selection_reason"] = (
            "nothing was selected, and nothing could be: an outlier detector fitted without "
            "labels has no precision, no recall and no held-out score, so there is no measurement "
            "that could rank these four. Each row reports the contamination it was given and the "
            "rows it flagged. To get a ranked answer, label a sample of the flagged rows and train "
            "the supervised tournament on that label; to choose without labels, choose by "
            "ASSUMPTION and read the matching row above — IsolationForest makes none about the "
            "shape of the data, EllipticEnvelope assumes one Gaussian blob. Picking one is not "
            "offered as an instruction because there is no control that would perform it: "
            "model_train takes a family, not an algorithm, and every fit here is seeded, so "
            "re-running returns this same set of rows."
        )
        return

    scored = [c for c in report["candidates"] if c["status"] == "ok" and c["mean"] is not None]
    if not scored:
        report["selected"] = None
        report["selection_reason"] = (
            "nothing was selected: no candidate produced a score inside the resource ceilings. "
            + "; ".join(f"{c['name']}: {c['reason']}" for c in report["candidates"] if c.get("reason"))
        )
        return

    ranked = sorted(scored, key=lambda c: c["mean"], reverse=True)
    best = next((c for c in ranked if _applicable(fitted.get(c["name"]), family)), None)
    passed_over = ranked[0] if (best is not None and best is not ranked[0]) else None
    if best is None:
        # Nothing in this run can be reapplied at all. The top scorer is still
        # the champion of the measurement — `_persist` refuses it and says why,
        # which is a different sentence from "no candidate scored".
        best = ranked[0]
    best["status"] = "selected"
    report["selected"] = best["name"]
    report["passed_over"] = None
    if passed_over is not None:
        report["passed_over"] = {
            "name": passed_over["name"], "score": passed_over["mean"],
        }
        report["caveats"].append(
            f"{passed_over['name']} scored higher ({passed_over['mean']:.4f}) than the selected "
            f"{best['name']} ({best['mean']:.4f}) and was NOT selected: it has no predict(), so it "
            "labels only the rows it was fitted on and no artifact of it could ever be applied to "
            "a new file. Its measurement stands and is in its own row; the champion is the best "
            "candidate that can label new rows."
        )
    if family == CLUSTERING:
        report["selection_reason"] = (
            f"{best['name']} has the highest silhouette ({best['mean']:.4f}) of the "
            f"{len(scored)} candidate(s) that produced one"
            + (f" AND CAN LABEL A NEW FILE — {passed_over['name']} scored "
               f"{passed_over['mean']:.4f}, higher, but has no predict(), so saving it would "
               "produce a model that could never be applied" if passed_over else "")
            + ". THIS IS NOT A VALIDATION: silhouette "
            "is an internal index — it says these groups are geometrically separated, not that "
            "they are real, and data with no clusters at all still scores one. Nothing here has "
            "tested whether the groups mean anything."
        )
    else:
        report["selection_reason"] = (
            f"{best['name']} keeps the largest share of variance "
            f"({best['mean']:.4f}) in {report.get('n_components')} components of the "
            f"{len(scored)} candidate(s) that report one."
        )


def _caveats(report: dict[str, Any], family: str) -> None:
    """The sentences that must travel with every row of this run."""
    report["caveats"].append(
        "no hyperparameters were searched, so these figures carry no selection-optimism bias; "
        "they are also not the best achievable — only the best of a fixed 4-candidate ladder"
    )
    report["caveats"].append(
        "nothing in this run was held out: with no target column there is no value to predict and "
        "nothing to score a held-out fold against. Every figure below describes the rows that were "
        "fitted."
    )
    if family == CLUSTERING:
        report["caveats"].append(
            f"k={_N_CLUSTERS} was ASSUMED for the k-based clusterers, not learned: an unlabelled "
            "file says nothing about how many groups it holds. DBSCAN chose its own count and its "
            "cluster count is in its row."
        )
    if family == ANOMALY:
        report["caveats"].append(
            f"contamination={_CONTAMINATION:.0%} was ASSUMED, not measured. IsolationForest and "
            "EllipticEnvelope flag that share BECAUSE they were told to — a flagged share equal to "
            "the contamination is the parameter being read back, not a discovery."
        )


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------
def _applicable(pipe: Optional[Pipeline], family: str) -> bool:
    """Can `model_engine.score_with_artifact` apply this fit to a NEW file?

    THE QUESTION IS NOT "what methods does this object have", and asking that
    was the bug: `hasattr(pipe, "transform")` is true of every pipeline here
    (the preprocessor alone has one), so a PCA champion went to disk with
    `scoreable: true` while `score_with_artifact` called `predict` on it and
    raised — a refusal that then blamed the user's file for a structural
    property of the model.

    The answer lives in the CALLER, so this mirrors its dispatch and nothing
    else: `predict()` for a labeller, `transform()` for an encoder, keyed on the
    same `ENCODER_TASK` this module writes into the artefact's `task`. sklearn's
    `available_if` is still what makes `hasattr` truthful about the first half
    (DBSCAN, Agglomerative and LocalOutlierFactor expose no `predict` at all),
    so no list of algorithm names is kept here either.
    """
    if pipe is None:
        return False
    if hasattr(pipe, "predict"):
        return True
    return family == ENCODER and hasattr(pipe, "transform")


def _persist(
    report: dict[str, Any], fitted: dict[str, Pipeline], X: pd.DataFrame, artifact_dir: Path
) -> Optional[dict[str, Any]]:
    """Write the champion, if there is one and it can be reapplied.

    No refit: unlike the supervised tournament, where cross-validation leaves no
    estimator behind, the fit measured here IS the model — it saw every row.
    """
    name = report.get("selected")
    if not name:
        report["artifact_note"] = "no model was persisted: " + str(report.get("selection_reason"))
        return None
    pipe = fitted.get(name)
    if not _applicable(pipe, report["family"]):
        report["artifact_note"] = (
            f"{name} was selected but NOT saved: it has no predict() or transform(), so it labels "
            "only the rows it was fitted on and could never be applied to a new file. Its "
            "measurements stand; there is no model to keep."
        )
        return None
    try:
        return save_model_artifact(pipe, report, Path(artifact_dir),
                                   f"{report['model_id_prefix']}-champion", X_sample=X)
    except Exception as exc:  # disk full, permissions
        report["artifact_note"] = f"could not write the model artifact: {exc}"
        logger.warning("unsupervised artifact not written: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Rows — the SAME contract a supervised row carries
# ---------------------------------------------------------------------------
def _score_record(report: dict[str, Any], cand: dict[str, Any]) -> dict[str, Any]:
    """The `score` block, with the meaning of the number attached to it.

    `model_contract.score_record` cannot be reused and is not a near-miss: its
    label reads "cross-validated: N held-out folds ... the estimator never saw
    the rows it was scored on", and every statement in that sentence is false
    here. `kind` is deliberately never "cross_validated", so a reader (or a
    test) can tell one of these rows from a supervised one without parsing prose.
    """
    family = report["family"]
    m = cand.get("measurement") or {}
    value: Any = cand["mean"] if cand["mean"] is not None else model_contract.unknown(
        cand.get("reason") or "no score was computed for this candidate")
    record: dict[str, Any] = {
        "metric": report["metric_name"],
        "value": value,
        "splitter": report["splitter"],
        "folds": model_contract.not_applicable(
            "there are no folds: an unsupervised fit has no target, so there is nothing to hold "
            "out and nothing a held-out fold could be scored against"),
        **m,
    }
    # A CANDIDATE THE CEILINGS REFUSED HAS NO MEASUREMENT AT ALL — `m` is {}.
    # Every label below used to be formatted with `.get(key, 0)`, so a fit that
    # never ran read "0 of 0 rows were flagged (0.0%)" and invited the user to
    # compare two numbers neither of which exists. `value` already carries the
    # unknown-with-a-reason; the label beside it has to agree with it.
    absent = cand.get("reason") or "the fit did not run, so nothing was measured"
    if family == ANOMALY:
        record["kind"] = "assumption_not_measurement"
        if "flagged" not in m:
            record["label"] = (
                f"NOT MEASURED: {absent} There is no flagged count and no flagged share for this "
                f"candidate — not zero of them — so there is nothing here to hold against the "
                f"{_CONTAMINATION:.1%} contamination it would have been given."
            )
            return record
        record["label"] = (
            f"{m.get('flagged', 0):,} of {m.get('rows', 0):,} rows were flagged "
            f"({(m.get('flaggedShare') or 0):.1%}) under an ASSUMED contamination of "
            f"{_CONTAMINATION:.1%}. This is not an accuracy and not a detection rate: with no "
            "labels, nothing here knows whether a flagged row is anomalous. A detector that flags "
            f"{_CONTAMINATION:.0%} because it was told to flag {_CONTAMINATION:.0%} has discovered "
            "nothing — compare the two numbers before reading anything into this row."
        )
    elif family == CLUSTERING:
        record["kind"] = "internal_index"
        if "silhouette" not in m:
            # Two ways to get here and both must read as absence: the ceilings
            # refused the fit (no `clusters` either), or it ran and drew fewer
            # than two groups, which is a finding and not a silhouette of 0.
            record["label"] = f"NO SILHOUETTE WAS COMPUTED for this candidate: {absent}"
            return record
        record["label"] = (
            f"silhouette over {m.get('clusters', 0)} cluster(s)"
            + (f", computed on a seeded sample of {m.get('indexSampleRows'):,} rows"
               if m.get("indexSampled") else "")
            + ". An INTERNAL index: it measures how geometrically separated the groups this "
              "algorithm drew are, NOT whether those groups are real and NOT how many rows it got "
              "right. There is no ground truth here, so there is no accuracy — uniform noise with "
              "no clusters in it still scores a silhouette."
        )
    else:
        record["kind"] = "explained_variance"
        if m.get("explainedVarianceRatio") is None:
            # NMF and FastICA reach here on a fit that WORKED, and a refused
            # candidate reaches it on one that never ran. "This one IS directly
            # measurable" was printed on both, next to a `value` that said the
            # opposite in the same dict.
            record["label"] = f"NO VARIANCE RATIO for this candidate: {absent}"
            return record
        record["label"] = (
            # `preprocessed_width`, not `n_features`: the width AFTER one-hot
            # encoding, which is what the components were fitted on and what
            # `metric` in this same block already states. The two disagreed by
            # 7 vs 3 on a file with one 5-level categorical, side by side.
            f"share of the variance of {report.get('preprocessed_width')} preprocessed column(s) "
            f"that {m.get('components')} component(s) keep. This one IS directly measurable: it is "
            "a property of the decomposition itself, not a judgement about the data. It says "
            "nothing about whether the kept components are useful for any later task."
        )
    return record


def _not_scoreable_reason(cand: dict[str, Any], report: dict[str, Any]) -> str:
    """Why THIS row cannot be handed a new file — the structural reason first.

    `model_contract.scoreability`'s own reason is "it was cross-validated and
    discarded; re-run training and select this algorithm", which is true of the
    supervised ladder and wrong twice over here: nothing was cross-validated,
    and for half these algorithms selecting them would not help because they
    cannot score a new file at all.
    """
    algorithm = cand.get("algorithm", "this estimator")
    if algorithm in ("DBSCAN", "AgglomerativeClustering", "LocalOutlierFactor"):
        head = (
            f"{algorithm} has no predict(): it assigns labels to the rows it was fitted on and "
            "cannot label a new file at all, so there is nothing that could be saved and reapplied. "
        )
        # A REFUSAL MUST NAME SOMETHING THE CALLER CAN DO. "use KMeans" was not
        # that: `model_train`'s schema has no `algorithm` argument, so a user
        # told to pick one had no control to pick it with, and every fit is
        # seeded — re-running hands back the identical champion. Since `_select`
        # now chooses among the candidates that CAN label a new file, the remedy
        # is this run's own champion, which already exists on disk.
        chosen = report.get("selected")
        if chosen and chosen != cand["name"]:
            return head + (
                f"{chosen} was selected and saved for this run precisely because it can — apply "
                "that model to label new rows."
            )
        return head + (
            "No model was saved for this run at all: " + str(report.get("selection_reason"))
        )
    if report.get("selected") != cand["name"]:
        return (
            "no fitted artifact was written for this candidate: only the selected champion is "
            "saved. "
            + (str(report.get("selection_reason")) if not report.get("selected")
               else f"{report.get('selected')} was selected instead.")
        )
    return str(report.get("artifact_note") or "no artifact was written for this run")


def _rows(report: dict[str, Any], artifact: Optional[dict[str, Any]]) -> list[dict[str, Any]]:
    """Model rows in the shape `store.save_models` already writes.

    `ModelEngine._project_experiments` and `model_contract.contract` do the work
    — the row shape, the id scheme and the absence shapes are not re-derived
    here. Three fields are then OVERWRITTEN, each because the shared version
    makes a supervised claim that is not true of this run: `score` (its label
    says held-out folds), `leakageScreen` (a screen for a feature restating the
    target, on a run with no target) and `notScoreableReason` (see above).
    """
    by_name = {c["name"]: c for c in report["candidates"]}
    rows: list[dict[str, Any]] = []
    for exp in ModelEngine._project_experiments(report):
        cand = by_name[exp.name]
        row = exp.model_dump()
        row.update(model_contract.contract(
            report,
            artifact if (artifact and exp.status == "BEST_FEASIBLE") else None,
            metric_score=exp.metricScore,
        ))
        row["score"] = _score_record(report, cand)
        row["leakageScreen"] = model_contract.not_applicable(
            "the leakage screen asks whether a feature restates the TARGET, and this run has no "
            "target. Nothing here can leak a label that does not exist."
        )
        if not row["scoreable"]:
            row["notScoreableReason"] = _not_scoreable_reason(cand, report)
        rows.append(row)
    return rows
