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
  and always reported, so a model that beats nothing is visibly worthless. On a
  numeric target that is not enough on its own -- beating the train mean only
  means the model learned the level -- so a champion is also scored against
  PERSISTENCE, MOMENTUM and CONSTANT on expanding-origin out-of-sample windows
  (``walkforward.walk_forward``) and is NOT persisted when that comes back
  NOT_ROBUST. Measured: a random-walk target scored CV R2 0.9953 against the
  train mean and -306.6 against naive-last, and was persisted with
  ``artifact_note: None``.
* The headline metric is D2 (skill vs. the class prior / the mean) — it is
  <= 0 exactly when the model is no better than the trivial predictor.
* The time axis comes from ONE detector, ``data_engine.order_column``, which
  decides by PARSING VALUES. The column it names is dropped from the feature
  matrix whatever its dtype, and both the splitter and the leakage advisory read
  that one answer -- a name-based rule gave byte-identical daily values a
  TimeSeriesSplit under the name `date` and a shuffled one under `as_of`.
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
import uuid
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

import joblib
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
from sklearn.metrics import log_loss
from sklearn.model_selection import (
    GroupKFold,
    KFold,
    RepeatedKFold,
    RepeatedStratifiedKFold,
    StratifiedGroupKFold,
    StratifiedKFold,
    TimeSeriesSplit,
    cross_validate,
    permutation_test_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.engines import flow_inspector as _flow
from app.engines.data_engine import order_column, order_key, order_kind, sha256_file
from app.schemas import model as model_contract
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


# ---------------------------------------------------------------------------
# Progress reporting
# ---------------------------------------------------------------------------
# The tournament used to report NOTHING while it ran: `cross_validate` is one
# blocking call per candidate, `_refit_champion` is one `pipe.fit`, and the
# whole thing sits inside a single `asyncio.to_thread`, so the panel got one
# frame after it had finished. What follows makes it say where it is — and,
# where it cannot, say THAT instead.
#
# MOST OF WHAT THIS TRAINS HAS NO EPOCHS. Two of the four candidates in either
# ladder (`DummyRegressor`/`DummyClassifier` and `Ridge`) are closed-form: they
# have no iterations, so a percentage over them would be a number nobody
# measured, on the one screen whose entire claim is that its figures were
# measured. Hence a KIND on every frame instead of a denominator on every frame.

#: How the progress in one frame was measured. Exactly the three values
#: `_progress_shape` can return, and no more: there is deliberately no
#: "per_fold" kind, because `cross_validate` hands back every fold at once and
#: nothing here can honestly report fold position. Declaring a fourth kind that
#: nothing emits is the drift `schemas/events.py` documents at length.
PROGRESS_KINDS = ("per_iteration", "iterative_not_observable", "one_shot")

#: The callback progress frames are handed to, or None for "nobody is listening"
#: — which is the case for every caller that is not a live run (the graph path,
#: the API, every test that does not set it), and which must stay a silent
#: no-op.
#:
#: A ContextVar rather than a parameter because the chain from the route to here
#: is `run_agent_execution -> AgentLoop.run -> capabilities.invoke ->
#: _train_model -> train_and_persist -> run_tournament`, and those middle files
#: belong to other subsystems: threading one callback through five signatures is
#: five places it can be dropped. `asyncio.to_thread` COPIES the caller's
#: context (`contextvars.copy_context`), so a sink set on the event loop before
#: `agent.run` goes off-thread is visible in here — and that `to_thread` is the
#: only thread boundary on the path. `boundaries._THREAD_PROJECT` and
#: `program._RETRACTING` are the same pattern for the same reason.
#:
#: A bare `threading.Thread` inherits NO context, so the iteration watcher below
#: is HANDED the sink its parent captured instead of reading this. Reading it
#: from the watcher would find the default `None` and every per-iteration frame
#: would vanish silently.
PROGRESS_SINK: "ContextVar[Optional[Callable[[dict[str, Any]], None]]]" = ContextVar(
    "labrynn_training_progress", default=None
)

#: Poll interval for the iteration watcher. Same technique and the same reason
#: as `_measured`'s RSS sampler: the fit is one blocking call, so the only place
#: to read it from is another thread.
_PROGRESS_POLL_SEC = 0.1


def _send(sink: Optional[Callable[[dict[str, Any]], None]], **frame: Any) -> None:
    """Hand one frame to the sink, if there is one.

    Swallowing-and-logging rather than raising: a telemetry frame must never
    kill a training run. It is LOGGED rather than ignored because a callback
    that silently drops frames is worse than no callback at all — the panel
    would sit there looking like a fit that never progressed.
    """
    if sink is None:
        return
    try:
        sink(frame)
    except Exception as exc:  # a closed loop, a gone client
        logger.warning("training progress frame dropped: %s: %s", type(exc).__name__, exc)


#: The one hardcoded attribute name in this section: the list an estimator
#: APPENDS TO once per iteration while it fits. scikit-learn has no public
#: fit-progress callback, so watching the object the fit is writing into is the
#: only way to read its position WITHOUT driving the fit ourselves — and driving
#: it (`warm_start` plus a growing `max_iter`, stepped from out here) would
#: change the model, which is unacceptable for the refit whose artefact gets
#: persisted and reported against a CV score measured on the undriven fit.
#:
#: Private on purpose, and load-bearing: if scikit-learn renames it, no reading
#: is ever taken and the kind degrades to `iterative_not_observable`, which
#: `test_training_progress.py` fails on mechanically rather than shipping a
#: progress bar that never moves.
_ITER_TRACE_ATTRS = ("_predictors",)  # HistGradientBoosting{Classifier,Regressor}

#: Parameters that CAP the iteration count, i.e. the only honest denominator.
_ITER_BUDGET_PARAMS = ("max_iter", "n_estimators")


def _iteration_trace(estimator: Any) -> Optional[str]:
    """Name of the growing per-iteration list on this estimator, or None."""
    for attr in _ITER_TRACE_ATTRS:
        if isinstance(getattr(estimator, attr, None), list):
            return attr
    return None


def _iteration_budget(estimator: Any) -> Optional[int]:
    """The iteration ceiling this estimator was configured with, or None.

    Read off `get_params()`, not off a table beside `_candidates`: the fact that
    would drift is which learners are iterative and how many rounds they were
    given, and it is already written once, in the ladder.
    """
    try:
        params = estimator.get_params()
    except Exception:  # pragma: no cover - not a scikit-learn estimator
        return None
    for name in _ITER_BUDGET_PARAMS:
        value = params.get(name)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _iterations_done(estimator: Any) -> Optional[int]:
    """Iterations this fit ACTUALLY ran, measured off the fitted estimator.

    None is not zero. It means this estimator publishes no count — the honest
    answer for a closed-form fit, and for a forest that reports none — and a
    caller that renders it as 0 is reporting a measurement nobody took.
    """
    trace = _iteration_trace(estimator)
    if trace is not None:
        return int(len(getattr(estimator, trace)))
    n_iter = getattr(estimator, "n_iter_", None)
    if isinstance(n_iter, bool):
        return None
    if isinstance(n_iter, (int, np.integer)):
        return int(n_iter)
    if isinstance(n_iter, np.ndarray) and n_iter.size:
        # LogisticRegression reports one count per class/target.
        return int(np.max(n_iter))
    return None


def _progress_shape(estimator: Any, *, watchable: bool) -> dict[str, Any]:
    """How progress can honestly be reported for this FITTED estimator.

    Returns ``{"kind", "iterationTotal", "note"}``. The CURRENT position is not
    in here on purpose — it belongs to a moment, not to an estimator, so every
    call site supplies it (and supplies ``None`` when there is nothing to
    supply).

    ``watchable=False`` is the cross-validation phase. `cross_validate` fits
    CLONES of the pipeline inside one blocking call, so the fitting objects are
    unreachable from here and nothing can be watched — for a boosting learner
    just as much as for a forest. The kind degrades to
    `iterative_not_observable`, which is the truth about that phase; claiming
    `per_iteration` because the learner would allow it on a fit we owned would
    promise the panel a curve that cannot arrive.
    """
    trace = _iteration_trace(estimator)
    budget = _iteration_budget(estimator)
    name = type(estimator).__name__
    if trace is not None and watchable:
        return {
            "kind": "per_iteration",
            "iterationTotal": budget,
            "note": (
                f"{name} appends one entry to `{trace}` per iteration, so its position is read "
                "off the fit while it runs — the fit itself is untouched"
            ),
        }
    if budget is not None or trace is not None:
        return {
            "kind": "iterative_not_observable",
            "iterationTotal": budget,
            "note": (
                f"{name} is iterative but publishes nothing mid-fit here"
                + (
                    "; cross_validate fits clones inside one blocking call, so there is no "
                    "object to read a position off"
                    if trace is not None and not watchable
                    else ", so the only count is the one it finishes on"
                )
            ),
        }
    return {
        "kind": "one_shot",
        # BOTH None. A one-shot fit has no numerator and no denominator, and a
        # zero in either would be a fabricated measurement of a fit that has no
        # iterations to measure.
        "iterationTotal": None,
        "note": (
            f"{name} fits in one shot and has no iterations at all — there is no denominator "
            "here, so no count and no fraction is reported"
        ),
    }


def _fit_with_progress(
    pipe: Pipeline, X: pd.DataFrame, y: pd.Series, *, candidate: str, phase: str
) -> dict[str, Any]:
    """``pipe.fit(X, y)`` — unchanged — with the estimator's own counter read as it runs.

    Nothing here drives the fit: the watcher reads a list length and no more, so
    the model left behind is the same object the single `fit` call always
    produced. That matters because this is the fit that gets PERSISTED, next to
    a CV score measured on undriven fits of the same estimator.

    Returns the measured shape of this fit.
    """
    estimator = pipe.steps[-1][1]
    # Captured HERE, on the fitting thread: `_watch` runs in a bare
    # threading.Thread, which inherits no contextvars, so reading PROGRESS_SINK
    # inside it would find the default None and drop every frame in silence.
    sink = PROGRESS_SINK.get()
    stop = threading.Event()
    seen = [0]

    def _watch() -> None:
        while not stop.wait(_PROGRESS_POLL_SEC):
            trace = _iteration_trace(estimator)
            if trace is None:
                # Nothing published (yet, or ever). Say nothing — an unobserved
                # position is not iteration 0.
                continue
            done = len(getattr(estimator, trace, ()))
            if done > seen[0]:
                seen[0] = done
                # kind AND denominator READ off `_progress_shape`, never restated
                # here. A literal `kind="per_iteration"` on this frame was a
                # second copy of the kind vocabulary that no test could see, so
                # renaming a kind in `PROGRESS_KINDS` left the live frames
                # shipping a name no client vocabulary contained while the
                # closing frame shipped the new one, suite green.
                shape = _progress_shape(estimator, watchable=True)
                _send(
                    sink, phase=phase, candidate=candidate, iteration=done,
                    kind=shape["kind"], iterationTotal=shape["iterationTotal"],
                )

    watcher = threading.Thread(target=_watch, daemon=True)
    watcher.start()
    failure: Optional[BaseException] = None
    try:
        pipe.fit(X, y)
    except BaseException as exc:  # re-raised below, untouched
        failure = exc
        raise
    finally:
        stop.set()
        watcher.join(timeout=1.0)
        # IN THE `finally`, so a phase this function opened cannot stay open.
        # A raising fit used to emit live `refit` frames and no closing frame at
        # all — the phantom-live-row failure `_run_candidate` guards against
        # ("a 'starting' frame with no finish renders as live work that never
        # ends"), and reachable for the documented reason: CV fits 4/5 of the
        # rows while THIS fit takes all of them, so it is the fit most likely to
        # die on the RAM ceiling the pilot extrapolated.
        #
        # The closing frame carries the EXACT count read after the fit returned,
        # not the watcher's last sample: a fit shorter than one poll interval
        # would otherwise finish having reported nothing, and "no frames" reads
        # as a stalled fit rather than a fast one. After a failure it is the
        # PARTIAL count, which is the truth about how far the fit got.
        shape = _progress_shape(estimator, watchable=True)
        _send(sink, phase=f"{phase}_finished", candidate=candidate,
              iteration=_iterations_done(estimator),
              # The type name only. The message can carry a host path (an
              # OSError does), and no frame that reaches a browser may.
              **({"status": "failed",
                  "reason": f"the fit raised {type(failure).__name__}"} if failure else {}),
              **shape)
    return shape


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
    notes: linear models are ~O(n) per iteration, tree ensembles ~O(n log n),
    and the pairwise learners (kernel SVM, LocalOutlierFactor, Ward linkage) are
    ~O(n^2) in both time and memory. Used ONLY to decide whether to attempt a
    run — never reported as a result.

    "quadratic" exists because `engines.unsupervised` fits three of those
    pairwise learners. Calling them "nlogn" would not have been a rounding
    error: at 100k rows the n log n estimate is ~300x under the n^2 one, which
    is the difference between a candidate the ceiling turns away and a candidate
    that takes the process out with it.
    """
    if n_from <= 0 or n_to <= n_from:
        return 1.0
    ratio = n_to / n_from
    if kind == "quadratic":
        return ratio * ratio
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
    from app.engines.table_io import read_csv

    return read_csv(path, nrows=row_cap)


#: What `_infer_task` answers when the file has no column that can serve as a
#: target. It is a ROUTING ANSWER, not an error: a file with no target is not a
#: broken file, it is most files — logs, transactions, sensor streams — and
#: `engines.unsupervised` fits three families of model on exactly those.
UNSUPERVISED = "unsupervised"

#: The `task` an `engines.unsupervised` ENCODER run records in its artefact, and
#: the string `score_with_artifact` dispatches on to call `transform` instead of
#: `predict`. Defined HERE, where the reader is, and imported by
#: `unsupervised.ENCODER` rather than typed there a second time: the two copies
#: drifting would mean a saved decomposition that this build cannot apply while
#: its row says it can — which is the defect that put this constant here.
ENCODER_TASK = "encoder"


def _unusable_target_reason(y: pd.Series, column: str) -> Optional[str]:
    """Why this column cannot be a supervised target, or None if it can be one.

    Consulted at the ONE place a target is guessed (`_load`, when the profile
    declares none) so the guess and the task inference cannot disagree about
    what a target is. The three shapes below are the ones that silently became
    "targets" before: an id column made a 50,000-class classification, a
    timestamp made a regression on the clock, and a constant made a fit with
    nothing to learn.

    A DECLARED target is never sent through here. If a user names a column, the
    supervised path says why it will not work in its own words (`_infer_task`
    below) instead of quietly training something else on a different question.
    """
    distinct = int(y.nunique(dropna=True))
    n = len(y)
    if distinct < 2:
        return f"the only candidate column '{column}' has {distinct} distinct non-null value(s)"
    axis = _time_axis(y)
    if axis.verdict():
        return (f"the only candidate column '{column}' is a time/order axis, which orders rows "
                "rather than being a thing to predict")
    if not axis.ran:
        # UNKNOWN IS NOT "NO". This column was never chosen by anyone -- it is a
        # guess -- and a guess nothing could characterise is not one to train a
        # regression on. The cost is a supervised run declined on a file whose
        # candidate column is pathological; the alternative cost is a model of
        # the calendar with a good-looking score on it.
        return (f"the only candidate column '{column}' could not be characterised: {axis.why}. "
                "A column that may be a clock is not guessed at as a target")
    numericish = pd.api.types.is_numeric_dtype(y) and not pd.api.types.is_bool_dtype(y)
    if not numericish and distinct > 20:
        return (f"the only candidate column '{column}' has {distinct:,} distinct non-numeric "
                f"values over {n:,} rows — an identifier or free text, not a label")
    return None


def _infer_task(y: Optional[pd.Series], *, no_target_reason: Optional[str] = None) -> tuple[str, str]:
    """Task shape from the target's measured distribution — or that there is no target.

    ``y is None`` is not a failure and does not raise: it is `_load` reporting
    that nothing in this file can serve as a target and that it therefore
    invented none. The supervised tournament cannot run on that, but the file
    can still be modelled, so the answer is the route rather than a dead end.
    """
    if y is None:
        return UNSUPERVISED, (no_target_reason
                              or "no column in this file can serve as a target")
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
    # AN ID COLUMN, A FREE-TEXT FIELD OR A DATE. This used to be a dead end:
    # "neither a classification target nor a regression target", and nothing
    # after it. But the column being unusable as a target does not make the FILE
    # unusable, and the target here is usually not something a user chose -- it
    # is `dataset_nature`'s candidate, or the last column. So the answer is the
    # route, not the wall. `_unusable_target_reason` is not consulted for this:
    # it is asked BEFORE a column is guessed at, this is asked AFTER one was
    # handed over, and both end in the same place.
    return UNSUPERVISED, (
        f"the target column '{y.name}' holds {distinct:,} distinct non-numeric values — an "
        "identifier, a date or free text, which is neither a classification target (too many "
        "classes) nor a regression target (not numeric)"
    )


def _time_axis(series: pd.Series) -> _flow.Check:
    """Does this column order rows in time? The ONE canonical detector, tri-state.

    ``ran=False`` means the detector could not tell, and THAT IS NOT "no". This
    used to `return False` on any exception, which is the fail-open shape this
    codebase keeps paying for: a leakage screen that threw left `leakage = None`,
    the caller read it as clean, and a finding built on a target proxy certified
    itself.

    What it cost HERE, measured on the two callers:

      * `_split_columns` drops every time axis from the feature matrix. A
        detector that answers "no" when it means "I could not look" admits that
        column as a FEATURE -- and a period column next to a shuffled splitter
        lets the model read a period's target level off other rows in the same
        period. That file's own docstring records the size of it: KFold R2
        -0.0001 against an honest out-of-time R2 of -2.82.
      * `_unusable_target_reason` refuses to GUESS a clock as a target. Failing
        open there trains a regression on the calendar.

    Both errors move the reported score UPWARDS, and nobody investigates a model
    that scored well. So unknown is treated as "yes, a time axis" by both
    callers, and the cost is stated where it is paid: a column the detector
    could not read is dropped from the features (the model loses a column, and
    `dropped` says why), or a guessed target is declined (the run routes to the
    unsupervised families, which name themselves in the refusal).
    """
    try:
        found = order_kind(series) is not None
    except Exception as exc:  # a pathological column
        return _flow.Check(False, False,
                           f"the time-axis detector raised "
                           f"{type(exc).__name__}: {exc}")
    return _flow.Check(True, found,
                       "parses as a time axis" if found else "does not order rows in time")


def _split_columns(
    df: pd.DataFrame, target: str, time_col: Optional[str] = None,
    excluded: frozenset[str] = frozenset(),
) -> tuple[list[str], list[str], dict[str, str]]:
    """Partition features into numeric / categorical, recording what was dropped and why.

    EVERY time axis is dropped, not just the one chosen to split on. Dropping
    only datetime-dtype columns is what let a string `month` become seven
    one-hot features and an integer `epoch` become a numeric one, next to a
    shuffled splitter: the model then reads the target level for a period off
    other rows in the same period. That is the strongest form of look-ahead
    leakage and it was constructed silently.

    ``time_col`` alone was not enough, because `_choose_splitter` returns ONE
    winner. Measured on a shuffled frame carrying `quarter`, `month` and `date`:
    ``time_col=None`` (nothing is monotone, so KFold), `date` dropped only by
    accident as identifier-like, and **`quarter` and `month` both entered as
    one-hot FEATURES**. Cost on a monthly random-walk level with a
    RandomForest: KFold R2 -0.0001 against an honest out-of-time R2 of -2.82.
    """
    numeric: list[str] = []
    categorical: list[str] = []
    dropped: dict[str, str] = {}
    n = len(df)
    for col in df.columns:
        if col == target:
            continue
        if col in excluded:
            dropped[col] = "excluded by the declared feature schema"
            continue
        s = df[col]
        distinct = int(s.nunique(dropna=True))
        if time_col is not None and col == time_col:
            dropped[col] = "time/order column (used for ordering, not as a feature)"
            continue
        # ONE detector call per column: `order_kind` parses values, and asking it
        # the same question three times in one elif-chain is three passes.
        axis = _time_axis(s)
        if axis.verdict():
            dropped[col] = "time/order column (a second time axis is not a feature)"
        elif not axis.ran:
            # FAIL CLOSED. A column the detector could not read MIGHT order these
            # rows, and admitting it as a feature next to a shuffled splitter is
            # the look-ahead route this function exists to close. Dropping it
            # costs the model one column and says so; admitting it costs a score
            # that is too high and says nothing.
            dropped[col] = (f"possible time/order column: {axis.why}; "
                            "a column that may order rows is not admitted as a feature")
        elif distinct <= 1:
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
def _order_info(df: pd.DataFrame, target: str, *, path: Optional[str] = None) -> Optional[dict[str, Any]]:
    """The frame's time axis, from the ONE canonical detector.

    ``data_engine.order_column`` decides by PARSING VALUES. The rule this
    replaced was ``is_datetime64_any_dtype(s) or`` a name containing
    date/time/ts/timestamp/period, which meant byte-identical daily values got a
    TimeSeriesSplit under the name `date` and a shuffled StratifiedKFold under
    the name `as_of` -- and the integer pair `timestamp` / `epoch` did the same.
    """
    if path:
        from app.engines import dataset_nature

        # The run's ONE verdict about this file, not a fifth re-derivation of
        # it. Identical detector underneath (`order_column`), so this cannot
        # change an answer -- it can only stop two call sites disagreeing.
        nature = dataset_nature.describe(path)
        if nature.was_read:
            column, _ = nature.order_for(exclude=[target])
            return nature.order_detail if column else None
    return order_column(df, exclude=[target])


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
    order = _order_info(df, target)
    time_col = order["column"] if order and order["monotone_frac"] >= 0.95 else None
    if time_col is not None:
        return {
            "splitter": TimeSeriesSplit(n_splits=n_splits),
            "name": "TimeSeriesSplit",
            "reason": (
                f"'{time_col}' parses as a {order['kind']} ({order['unit']}) on "
                f"{order['coverage']:.0%} of its values over {order['n_periods']} distinct "
                f"periods and is {order['monotone_frac']:.0%} non-decreasing; folds are "
                "ordered, never shuffled"
            ),
            "order": order,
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
                "order": order,
            }
        return {
            "splitter": StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=_SEED),
            "name": "StratifiedGroupKFold",
            "reason": group_reason,
            "time_col": None,
            "group_col": group_col,
            "groups": groups,
            "order": order,
        }

    if task == "regression":
        return {
            "splitter": KFold(n_splits=n_splits, shuffle=True, random_state=_SEED),
            "name": "KFold",
            "reason": "no time ordering and no repeated entity key detected",
            "time_col": None,
            "group_col": None,
            "groups": None,
            "order": order,
        }
    return {
        "splitter": StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=_SEED),
        "name": "StratifiedKFold",
        "reason": "no time ordering and no repeated entity key detected; class ratios preserved per fold",
        "time_col": None,
        "group_col": None,
        "groups": None,
        "order": order,
    }


def _fold_indices(split: dict[str, Any], X: pd.DataFrame, y: pd.Series) -> list:
    """``[(train_positions, test_positions), ...]``, from the splitter itself.

    THE MEMBERSHIP, not a summary of it. `_fold_sizes` below wants the two
    lengths and the flow inspector wants which rows -- and a second call site
    that re-derived "which rows" from the splitter's NAME would be guessing at
    exactly the fact that goes wrong.
    """
    try:
        return list(split["splitter"].split(X, y, groups=split["groups"]))
    except Exception:  # pragma: no cover - a splitter that will fail in CV anyway
        return []


def _fold_sizes(split: dict[str, Any], X: pd.DataFrame, y: pd.Series) -> list[tuple[int, int]]:
    """``[(n_train, n_test), ...]`` from the splitter itself, not from arithmetic."""
    return [(int(len(tr)), int(len(te))) for tr, te in _fold_indices(split, X, y)]


def _corrected_se(fold_scores: np.ndarray, fold_sizes: "Sequence[tuple[int, int]]") -> float:
    """Nadeau-Bengio corrected standard error of the k-fold mean.

    std/sqrt(k) understates the true variance because the training sets overlap
    (Bengio & Grandvalet, JMLR 5: no unbiased estimator exists). The correction
    replaces the 1/k variance factor with ``1/k + n_test/n_train``.

    THE FOLD SIZES COME FROM THE SPLITTER. The code passed
    ``n_test = n_rows // n_splits`` and ``n_train = n_rows - n_test`` for every
    splitter, which is right only when the folds are equal. Measured on 1000
    rows, 5 splits::

        TimeSeriesSplit  assumed n_test=200 n_train=800   -> factor 0.4500
                         real    n_test=166 (x5)
                                 n_train=[170, 336, 502, 668, 834] -> factor 0.6497

    a 16.8% understatement of the SE. That SE **is** the selection gate
    (``if gap <= se: nothing is selected``), so the gate was at its most
    permissive on exactly the data where look-ahead makes a score least
    trustworthy. GroupKFold and StratifiedGroupKFold folds are uneven too.
    """
    k = len(fold_scores)
    sizes = [(a, b) for a, b in (fold_sizes or []) if a > 0 and b > 0]
    if k < 2 or not sizes:
        return float("nan")
    var = float(np.var(fold_scores, ddof=1))
    factor = float(np.mean([1.0 / k + b / a for a, b in sizes]))
    return float(math.sqrt(max(var, 0.0) * factor))


# ---------------------------------------------------------------------------
# Leakage audit — deterministic, runs before training
# ---------------------------------------------------------------------------
def _target_correlations(
    df: pd.DataFrame, target: str, task: str, numeric: list[str]
) -> dict[str, float]:
    """Pearson r between each numeric feature and the target, computed ONCE.

    Read by `_leakage_findings` for its advisory string and recorded at the
    model seam for `flow_inspector`, so the two cannot come to disagree about
    the same column -- which is the whole defect class the inspector watches
    for, and one worth not reproducing inside its own supplier.

    Empty for multiclass: a Pearson correlation against an unordered label is
    not defined, and a number computed anyway would be a made-up one.
    """
    if task not in ("binary", "regression") or not numeric:
        return {}
    y = df[target]
    if task == "binary":
        codes = pd.Categorical(y).codes.astype(float)
        codes[pd.isna(y).to_numpy()] = np.nan
        y_num = pd.Series(codes, index=y.index)
    else:
        y_num = pd.to_numeric(y, errors="coerce")
    out: dict[str, float] = {}
    for col in numeric:
        r = pd.to_numeric(df[col], errors="coerce").corr(y_num)
        if r is not None and not pd.isna(r):
            out[col] = float(r)
    return out


def _leakage_findings(
    df: pd.DataFrame,
    target: str,
    task: str,
    numeric: list[str],
    splitter: dict[str, Any],
    correlations: dict[str, float],
) -> list[str]:
    # ONE OWNER for "is this feature the target under another name":
    # `verification_engine.NEAR_PERFECT_ASSOCIATION`. It is the line the leakage
    # screen quarantines on, the line `dependency_graph` refuses to rank past,
    # and the line `flow_inspector._the_target_does_not_survive_in_the_features`
    # applies to the very `targetCorrelation` dict THIS module records at its
    # own seam a few hundred lines below.
    #
    # This module held a private 0.98 for the same question. Its comment claimed
    # the number was "read TWICE -- by the advisory below and by the seam
    # record"; the seam records the raw correlations, not a threshold, so it had
    # exactly one reader and one job. What the extra hundredth bought was a band
    # -- 0.98 <= |r| < 0.99 -- in which the fit report told the user a column was
    # "almost certainly the target under another name" while the inspector, the
    # screen and the dependency graph, reading the same number, all said nothing.
    # Two answers to one question is the drift class; the owner's answer wins.
    from app.engines.verification_engine import NEAR_PERFECT_ASSOCIATION

    findings: list[str] = []

    dupes = int(df.duplicated().sum())
    if dupes:
        findings.append(
            f"{dupes} exactly duplicated row(s) ({dupes / len(df):.1%}); duplicates split across "
            "folds are leakage that no group key catches"
        )

    for col, r in correlations.items():
        if abs(r) >= NEAR_PERFECT_ASSOCIATION:
            findings.append(
                f"feature '{col}' correlates |r|={abs(r):.4f} with the target — almost certainly "
                "the target under another name, or a post-outcome field"
            )

    if splitter["time_col"] is None:
        # The screen keys on the canonical detector, not on
        # `is_datetime64_any_dtype`. That dtype test is false for every string a
        # CSV ever produced, which is why a file with a `month` column got a
        # shuffled splitter AND zero leakage findings.
        order = splitter.get("order")
        if order:
            findings.append(
                f"'{order['column']}' orders these rows in time (parses as a {order['kind']}, "
                f"{order['unit']}, over {order['n_periods']} distinct periods) but the file is "
                f"only {order['monotone_frac']:.0%} non-decreasing, so a shuffled splitter was "
                "used: the model trains on later periods and tests on earlier ones. Sort the "
                "file by that column before training."
            )
    return findings


def _leakage_screen(
    dataset_profile: dict[str, Any], fitted: pd.DataFrame, target: str
) -> dict[str, Any]:
    """``verification_engine.screen_leakage`` on the frame that was actually FITTED.

    `fitted` is the feature matrix plus the target -- NOT the file. The
    distinction is the whole value of the field: `_split_columns` has already
    dropped constants, identifiers and datetimes, and those are precisely what
    the screen quarantines, so screening the file makes every row that happens
    to sit next to an id column read QUARANTINED while naming two columns the
    model never saw. A leakage verdict about the file belongs to the dataset;
    this one is stored ON THE MODEL and has to be about the model.

    A model row that says nothing about leakage lets the most dangerous output
    this system can emit — a real, reproducible, spectacular, worthless number —
    reach the user with a confident score beside it. The screen that catches it
    already exists and, before this call, had no caller on the training path.

    Imported inside the function: `verification_engine` imports a good deal more
    than this module needs, and `model_engine` is imported by the agent loop at
    startup. Failures are recorded, not raised — a screen that crashed must not
    lose a fit that succeeded, and `schemas.model.leakage_record` turns the
    recorded error into an UNKNOWN with the reason rather than into "clean".

    ponytail: the screen groups by every column, so it is O(columns) passes over
    the frame. Fine next to four cross-validated fits; if a very wide file ever
    makes this the visible cost, sample the frame HERE and record the sample
    size in the screen's own `basis` — do not silently screen fewer columns.
    """
    from app.engines import verification_engine

    try:
        return verification_engine.screen_leakage(dataset_profile, frame=fitted, target=target)
    except Exception as exc:  # pragma: no cover - the screen is defensive already
        logger.warning("leakage screen not run: %s: %s", type(exc).__name__, exc)
        return {"error": f"{type(exc).__name__}: {exc}"}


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


def _d2_log_loss(estimator: Any, features: pd.DataFrame, target: pd.Series) -> float:
    probabilities = estimator.predict_proba(features)
    classes = np.asarray(estimator.classes_)
    observed = np.asarray(target)
    prior = np.asarray([(observed == label).sum() for label in classes], dtype=float)
    prior /= len(observed)
    reference = np.broadcast_to(prior, probabilities.shape)
    reference_loss = log_loss(observed, reference, labels=classes)
    if reference_loss <= 0:
        return float("nan")
    return float(1 - log_loss(observed, probabilities, labels=classes) / reference_loss)


def _scoring(task: str) -> tuple[dict[str, Any], str, str]:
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
            {"d2": _d2_log_loss, "roc_auc": "roc_auc", "average_precision": "average_precision",
             "neg_log_loss": "neg_log_loss", "neg_brier": "neg_brier_score", "balanced_accuracy": "balanced_accuracy"},
            "d2",
            "D2 log-loss skill vs. class prior",
        )
    if task == "multiclass":
        return (
            {"d2": _d2_log_loss, "roc_auc_ovr_weighted": "roc_auc_ovr_weighted",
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
        **kwargs: Any,
    ) -> list[ModelExperiment]:
        """Project the measured tournament onto the ModelExperiment schema.

        Returns [] when training could not honestly be attempted (no file, no
        usable target, unreadable data). The reason is in
        ``run_tournament()['error']`` and in the log — it is never papered over
        with placeholder candidates.
        """
        report = cls.run_tournament(dataset_profile, constraints, **kwargs)
        if report.get("error"):
            logger.warning("Model tournament not run: %s", report["error"])
            return []
        return cls._project_experiments(report)

    @classmethod
    def train_and_persist(
        cls,
        dataset_profile: dict[str, Any],
        constraints: dict[str, Any],
        *,
        artifact_dir: Optional[Path],
        run_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Train and optionally persist the champion; return measured candidate rows.

        The single entry point the agent loop and the API both use, so there is
        one definition of "a trained model was saved" rather than two that drift.
        """
        report = cls.run_tournament(
            dataset_profile, constraints,
            artifact_dir=artifact_dir, model_id_prefix=run_id,
        )
        if report.get("error"):
            return {"error": report["error"], "models": [], "report": report}

        artifact = report.get("artifact") or {}
        # No timestamp is put on the row: `models.created_at` is written by the
        # store for every row and is what `engines.resources` already reads. A
        # second "when was this made", in a second format, on the same row, is
        # the one-fact-twice defect this whole contract is meant to be against.
        rows: list[dict[str, Any]] = []
        for exp in cls._project_experiments(report):
            row = exp.model_dump()
            # THE CONTRACT AND THE PROVENANCE, derived in `schemas.model` from
            # what this run measured. Every field is read from `report` or from
            # the artefact bundle — the bundle is the thing that will actually
            # be loaded, so the row and the bundle cannot disagree about what
            # the model takes and returns.
            #
            # `featuresUsed` is a COUNT, so a row used to be a model you could
            # not call: nothing said which columns, in which order, of which
            # type, or what came back. And `metricScore` was one bare number
            # with no statement of which split produced it, which is why
            # `score` carries its own provenance and `holdout` says, in the
            # row, when the out-of-sample test did not run.
            row.update(model_contract.contract(
                report,
                # Only the selected model has a fitted artefact — the others
                # were cross-validated and discarded, which is what they are
                # for, and `scoreability` turns that into the refusal reason.
                artifact if (artifact and exp.status == "BEST_FEASIBLE") else None,
                metric_score=exp.metricScore,
            ))
            rows.append(row)
        return {
            "error": None,
            "models": rows,
            "artifact": artifact or None,
            "artifactNote": (report.get("artifact_note") if artifact_dir is not None
                             else "Evaluation only: no fitted model was saved."),
            "report": report,
        }

    @classmethod
    def _project_experiments(cls, report: dict[str, Any]) -> list[ModelExperiment]:
        # `models.id` is the PRIMARY KEY and save_models does INSERT OR REPLACE,
        # so ids of "exp-01".."exp-04" meant every project's models overwrote
        # every other project's. The run prefix narrows that but does NOT close
        # it: `run_id` is a caller-supplied `model_train` argument, so two
        # projects passing the same one still collide. The project component is
        # added by `store.scoped_model_id` at the single write path, which is
        # the only place that knows which project a row belongs to.
        prefix = report.get("model_id_prefix") or f"mrun-{uuid.uuid4().hex[:8]}"
        experiments: list[ModelExperiment] = []
        for i, c in enumerate(report["candidates"]):
            if c["status"] == "error":
                # The schema has no ERROR status. Presenting a crashed fit as
                # FEASIBLE/TIMEOUT/EXCEEDED_RAM would be a fabricated outcome,
                # so it is omitted here and kept in the full report.
                continue
            experiments.append(
                ModelExperiment(
                    id=f"{prefix}-exp-{i + 1:02d}",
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
        *,
        artifact_dir: Optional[Path] = None,
        model_id_prefix: Optional[str] = None,
    ) -> dict[str, Any]:
        """Fit every candidate under real CV and return the full measured report.

        With `artifact_dir`, the selected champion is refit on all rows and
        written to disk with its preprocessing, feature order, class encoding
        and seed — so the saved model can score a new file instead of being a
        row of numbers about a model that no longer exists.
        """
        max_ram_mb = float(constraints.get("maxRamMb", 1024) or 1024)
        time_budget = float(constraints.get("maxTimeMin", 10) or 10) * 60.0
        # auto-sklearn 2.0's rule: no single candidate may eat the whole budget.
        per_candidate_budget = max(5.0, time_budget / 10.0)
        row_cap = int(constraints.get("maxTrainRows", _DEFAULT_ROW_CAP) or _DEFAULT_ROW_CAP)

        report: dict[str, Any] = {
            "error": None,
            "model_id_prefix": model_id_prefix or f"mrun-{uuid.uuid4().hex[:8]}",
            "artifact": None,
            "seed": _SEED,
            "sklearn_version": sklearn.__version__,
            "caveats": [],
            "leakage_findings": [],
            "candidates": [],
            "n_rows": 0,
            "n_features": 0,
            "metric_name": "not computed",
        }

        try:
            df, target = cls._load(dataset_profile, row_cap, report)
            task, task_reason = _infer_task(
                df[target] if target else None,
                no_target_reason=report.pop("no_target_reason", None),
            )
            requested_task = str(constraints.get("task") or "auto")
            if requested_task not in ("auto", "regression"):
                raise _Unsupported(
                    f"task must be 'auto' or 'regression', not {requested_task!r}"
                )
            if requested_task == "regression":
                if target is None or not pd.api.types.is_numeric_dtype(df[target]) \
                        or pd.api.types.is_bool_dtype(df[target]):
                    raise _Unsupported(
                        "regression was requested, but the selected target is not numeric"
                    )
                task = "regression"
                task_reason = "numeric regression explicitly requested for this target"
        except _Unsupported as exc:
            report["error"] = str(exc)
            return report
        except Exception as exc:  # unreadable file, bad parquet, etc.
            report["error"] = f"could not load the dataset: {exc}"
            return report

        if task == UNSUPERVISED:
            # NOT a dead end, and not this function's job either. Fitting a
            # clustering from here would be a second door into model training,
            # past the family catalogue and past the consent gate that covers
            # it (`capabilities._train_model` is deliberately one door for every
            # family). So the refusal names the route instead — house rule: a
            # control that will refuse must say what to do instead.
            from app.engines import unsupervised

            report["task"] = task
            report["task_reason"] = task_reason
            report["supports"] = list(unsupervised.FAMILIES)
            report["error"] = (
                f"{task_reason}, so there is nothing to predict and the supervised tournament "
                "cannot run. This file CAN still be modelled without a target — re-run model_train "
                "with one of: "
                + "; ".join(
                    f"family={fam} ({', '.join(unsupervised.ARCHITECTURES[fam])})"
                    for fam in unsupervised.FAMILIES
                )
                + "."
            )
            return report

        y = df[target]
        excluded = frozenset(
            str(column) for column in (
                list(dataset_profile.get("declaredExcludedColumns") or [])
                + list(constraints.get("excludeColumns") or [])
            )
        )
        unknown = excluded - set(df.columns)
        if unknown:
            report["error"] = f"excluded feature column(s) do not exist: {', '.join(sorted(unknown))}"
            return report
        if target in excluded:
            report["error"] = f"target column {target!r} cannot also be excluded"
            return report
        order = _order_info(df, target)
        if order is not None and order["monotone_frac"] >= 0.95:
            # A row with no readable time value cannot be placed on the axis, and
            # `argsort` put every one of them at the END: measured, 10 of 200
            # rows with an unparseable date landed at positions 190-199, i.e.
            # entirely inside the final TimeSeriesSplit test fold, and nothing
            # said so. The detector already requires 95% coverage, so at most one
            # row in twenty is lost here, and the loss is reported.
            key = order_key(df[order["column"]])
            unreadable = int(key.isna().sum())
            if unreadable:
                df = df[key.notna()].reset_index(drop=True)
                y = df[target]
                report["caveats"].append(
                    f"dropped {unreadable:,} row(s) with no readable value in "
                    f"'{order['column']}': they cannot be placed in a time-ordered fold, and "
                    "sorting puts every one of them inside the final test window"
                )
        numeric, categorical, dropped = _split_columns(
            df, target, order["column"] if order else None, excluded
        )
        if not numeric and not categorical:
            report["error"] = (
                "no usable feature columns after dropping constants, identifiers and datetimes: "
                + "; ".join(f"{k} ({v})" for k, v in dropped.items())
            )
            return report

        n_rows = len(df)
        requested_splits = constraints.get("nSplits")
        if requested_splits is not None and (
            type(requested_splits) is not int or not 2 <= requested_splits <= 100
        ):
            report["error"] = "nSplits must be an integer from 2 to 100"
            return report
        n_splits = requested_splits if requested_splits is not None else 5
        n_repeats = constraints.get("nRepeats", 1)
        if type(n_repeats) is not int or not 1 <= n_repeats <= 100:
            report["error"] = "nRepeats must be an integer from 1 to 100"
            return report
        if n_splits * n_repeats > 200:
            report["error"] = "requested cross-validation exceeds 200 fits per candidate"
            return report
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
                if requested_splits is not None:
                    report["error"] = (
                        f"requested {n_splits} folds, but the rarest class has only "
                        f"{min_class} rows; the method cannot be executed on this population"
                    )
                    return report
                n_splits = min_class
                report["caveats"].append(
                    f"n_splits reduced to {n_splits}: the rarest class has only {min_class} rows"
                )

        if n_rows < n_splits * 2:
            report["error"] = f"{n_rows} usable rows is too few for {n_splits}-fold cross-validation"
            return report

        split = _choose_splitter(df, target, task, n_splits)
        if n_repeats > 1:
            if split["name"] == "KFold":
                split["splitter"] = RepeatedKFold(
                    n_splits=n_splits, n_repeats=n_repeats, random_state=_SEED,
                )
            elif split["name"] == "StratifiedKFold":
                split["splitter"] = RepeatedStratifiedKFold(
                    n_splits=n_splits, n_repeats=n_repeats, random_state=_SEED,
                )
            else:
                report["error"] = (
                    f"repeated random cross-validation cannot safely replace {split['name']}; "
                    "use a method-specific time or group splitter"
                )
                return report
            split["name"] = type(split["splitter"]).__name__
        if split["time_col"]:
            # Time-ordered folds are only meaningful on time-ordered rows, and
            # the sort key comes from the same detector that chose the column --
            # re-parsing here is how two spellings of the same values diverged.
            key = order_key(df[split["time_col"]])
            # Stable, so rows sharing a period (a monthly file has many) keep
            # their file order instead of being permuted inside the period.
            df = df.iloc[np.asarray(key.argsort(kind="mergesort"))].reset_index(drop=True)
            y = df[target]

        X = df[numeric + categorical]
        folds = _fold_indices(split, X, y)
        unavailable = [
            column for column in X.columns
            if any(not X.iloc[train][column].notna().any() for train, _ in folds)
        ]
        if unavailable:
            for column in unavailable:
                dropped[column] = "no observed values in at least one training fold"
            numeric = [column for column in numeric if column not in unavailable]
            categorical = [column for column in categorical if column not in unavailable]
            report["caveats"].append(
                "Excluded predictors absent from at least one training window: "
                + ", ".join(unavailable)
                + ". An imputer cannot fit a feature it has never observed."
            )
            if not numeric and not categorical:
                report["error"] = "no predictor has observed values in every training fold"
                return report
            X = df[numeric + categorical]
        scoring, headline, metric_human = _scoring(task)
        metric_name = f"{metric_human} ({n_repeats}x{n_splits}-fold {split['name']} CV)" if n_repeats > 1 else f"{metric_human} ({n_splits}-fold {split['name']} CV)"
        correlations = _target_correlations(df, target, task, numeric)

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
            "order_column": split.get("order"),
            "n_splits": n_splits,
            "n_repeats": n_repeats,
            "metric_name": metric_name,
            "metric_key": headline,
            "pipeline_steps": ["ColumnTransformer(impute+scale | impute+onehot)", "estimator"],
            "leakage_findings": _leakage_findings(df, target, task, numeric, split,
                                                  correlations),
            # The OTHER leakage question, and not this module's to answer.
            # `_leakage_findings` above is about the SPLIT (is a time axis being
            # crossed, does a group key straddle folds); whether a FEATURE
            # restates the target is `verification_engine.screen_leakage`, which
            # already implements constant / identifier / functional-dependence /
            # duplicate-row checks. It is called, not reimplemented: a second
            # opinion on "does this column leak" is two answers that drift.
            # The FITTED columns plus the target, not `df`: see `_leakage_screen`.
            "leakage_screen": _leakage_screen(dataset_profile, df[numeric + categorical + [target]],
                                              target),
        })
        # WHAT CROSSED THE BOUNDARY INTO THE FIT.
        #
        # `data_engine` has watched the seam between two ops since the inspector
        # shipped, and it is the right seam for a retype that moves a
        # coefficient. It is not the seam where a confidently wrong ANSWER is
        # made. That happens here: the same row on both sides of a fold, a
        # series cut at random, the target still sitting in the design matrix.
        # None of those raises, none shows in the shape of anything, and every
        # one of them moves the score UP -- and nobody investigates a model that
        # scored well.
        #
        # RECORDED, NOT INFERRED, like every other handoff: fold membership
        # exists only inside the call that produced it. The facts go in; the
        # judgement stays in `flow_inspector`, which is the only place that can
        # be pointed at a handoff and asked whether it is legal.
        # MIRRORED, because this ledger was otherwise DROPPED ENTIRELY: nothing
        # here returns `flow.report()`, so the split and the score seams were
        # inspected and then forgotten. See `flow_inspector.run_ledger`.
        flow = _flow.FlowLedger(mirror=_flow.run_ledger())
        order_detail = split.get("order") or {}
        order_values = (order_key(df[order_detail["column"]])
                        if order_detail.get("column") in df.columns else None)
        design_shape = _flow.shape_of(X)
        flow.record(
            "data_engine", "model_engine", _flow.SPLIT,
            before=_flow.shape_of(df), after=design_shape,
            args={
                # Named so the column checks can tell a deliberate drop from a
                # column that vanished: see `_a_column_does_not_vanish_unannounced`.
                "target": target,
                "dropped": sorted(dropped),
                "cv": {
                    **_flow.fold_facts(
                        _fold_indices(split, X, y),
                        order_key=order_values,
                        # ONLY A DECLARED KEY. An entity the engine did not split
                        # on is not contamination -- the same customer in two
                        # folds of a TIME split is the normal shape of panel
                        # data. See the ceiling note on the check itself.
                        ids=(df[split["group_col"]] if split["group_col"] else None),
                    ),
                    "splitter": split["name"],
                    "timeColumn": split["time_col"],
                    "orderColumn": order_detail.get("column"),
                    "orderPeriods": order_detail.get("n_periods"),
                    "idColumn": split["group_col"],
                },
                "design": {
                    "target": target,
                    # QUARANTINE SURFACES A COLUMN, IT DOES NOT REMOVE ONE. The
                    # screen above names what it distrusts and the fit proceeds
                    # on it regardless; until now nothing compared the two lists.
                    "quarantined": (report["leakage_screen"].get("quarantined_columns") or []),
                    "targetCorrelation": correlations,
                },
            },
        )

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
        # Bound once: the ladder is the progress DENOMINATOR the panel gets, and
        # `_candidates(task)` called twice is two chances for them to disagree.
        ladder = _candidates(task)
        with sklearn.config_context(working_memory=working_memory):
            for position, cand in enumerate(ladder, start=1):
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
                    n_repeats=n_repeats,
                    pilot_n=pilot_n,
                    max_ram_mb=max_ram_mb,
                    remaining_budget=max(0.0, min(per_candidate_budget, time_budget - spent)),
                    time_budget=time_budget,
                    candidate_index=position,
                    candidate_count=len(ladder),
                )
                spent += entry["measured_seconds"]
                report["candidates"].append(entry)
                if entry.get("trained"):
                    # Only for a candidate that actually trained — see the note
                    # beside `base["trained"]`. The closing frame carries the
                    # measured score (or None, which is what a crashed fold
                    # leaves behind and must not be rendered as a zero score).
                    _send(
                        PROGRESS_SINK.get(), phase="candidate_finished",
                        candidate=entry["name"], candidateIndex=position,
                        candidateCount=len(ladder), status=entry["status"],
                        metric=headline, score=entry["mean"], iteration=None,
                        **entry["progress"],
                    )

            cls._select(report, headline)
            # THE SECOND MODEL SEAM: the design matrix becomes a number the run
            # will report. The rows do not change here -- scoring reads them --
            # so both shapes are the design matrix, and the CLAIM travels in the
            # arguments, because a claim is not a shape.
            champion = next((c for c in report["candidates"]
                             if c["status"] == "selected"), None)
            flow.record(
                "model_engine", "run_report", _flow.SCORE,
                before=design_shape, after=design_shape,
                args={"score": {
                    "metric": headline,
                    "model": champion["name"] if champion else None,
                    "value": champion["mean"] if champion else None,
                    "baseline": (report.get("baseline") or {}).get("mean"),
                    "task": task,
                    "rows": n_rows,
                    "features": report["n_features"],
                }},
            )
            cls._permutation_gate(report, X, y, preprocessor, split, headline, scoring, spent, time_budget)
            cls._robustness_gate(report, df, target, X, preprocessor, task,
                                 max(0.0, time_budget - spent))

            if artifact_dir is not None:
                champion = None if report.get("persist_blocked") else _refit_champion(
                    report, X, y, preprocessor)
                # A run with the same run_id and the same artifact_dir used to
                # leave the PREVIOUS run's champion on disk, so anyone holding
                # that artifactPath kept scoring a model trained on entirely
                # different data while this run's report said "no model was
                # persisted".
                stale = Path(artifact_dir) / f"{report['model_id_prefix']}-champion.joblib"
                if champion is None and stale.exists():
                    try:
                        stale.unlink()
                        report["caveats"].append(
                            f"removed the previous champion at {stale.name}: this run selected "
                            "nothing, and leaving it there would keep an artifact whose report "
                            "no longer exists")
                    except OSError as exc:  # pragma: no cover - locked file
                        logger.warning("stale artifact not removed: %s", exc)
                if champion is None:
                    # Nothing beat the baseline by more than its corrected SE.
                    # Persisting a model the harness just declined to select
                    # would hand the user an artifact its own report says is
                    # noise, so it says so instead.
                    report["artifact_note"] = (
                        "no model was persisted: "
                        + str(report.get("persist_blocked")
                              or report.get("selection_reason") or "no champion")
                    )
                else:
                    try:
                        report["artifact"] = save_model_artifact(
                            champion, report, Path(artifact_dir),
                            f"{report['model_id_prefix']}-champion",
                            X_sample=X,
                        )
                    except Exception as exc:  # disk full, permissions
                        report["artifact_note"] = f"could not write the model artifact: {exc}"
                        logger.warning("model artifact not written: %s", exc)

        # THE INSPECTOR'S VERDICT ON THE MODEL SEAMS, as data and as caveats.
        #
        # Data, because the caller decides what a halting violation is worth --
        # the same contract `transform_dataset` hands the loop. Caveats too,
        # because this report's caveats are what reach a reader, and a finding
        # that lives only in a nested key nobody opens guards nothing. A check
        # that could NOT run stays in `flow` alone: "we did not look" belongs on
        # the record, but it is not a finding about this model.
        report["flow"] = flow.report()
        for v in flow.violations:
            if not v.ran:
                continue
            report["caveats"].append(
                ("the flow inspector could not explain this fit: " if v.severity == "halt"
                 else "flow note: ") + v.why
            )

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
    def _load(
        dataset_profile: dict[str, Any], row_cap: int, report: dict[str, Any]
    ) -> tuple[pd.DataFrame, Optional[str]]:
        """The frame and its target — or the frame and ``None``, meaning this file has none."""
        raw_path = dataset_profile.get("filePath")
        if not raw_path:
            raise _Unsupported(
                "dataset profile carries no filePath, so there is nothing to train on. "
                "Nothing was trained and no metric is reported."
            )
        path = Path(raw_path)
        if not path.exists():
            raise _Unsupported(f"dataset file no longer exists at {path}")

        input_fingerprint = sha256_file(path, length=64)
        df = _read_frame(path, row_cap)
        if sha256_file(path, length=64) != input_fingerprint:
            raise _Unsupported(
                "dataset changed while training rows were being read; no result can be "
                "attributed to one input version. Retry with an unchanged file."
            )
        report["dataset_fingerprint"] = input_fingerprint
        total = int(dataset_profile.get("rowCount") or 0)
        # `or len(df)` made the caveat conditional on the CALLER: with no
        # rowCount key, total == len(df) and a 250k-row file capped at 100k
        # reported no caveat at all. Hitting the cap is evidence in itself.
        if total > len(df) or len(df) >= row_cap:
            report["caveats"].append(
                f"trained on the first {len(df):,} of "
                f"{format(total, ',') if total > len(df) else 'at least ' + format(len(df), ',')}"
                f" rows (row cap {row_cap:,}); this is a head sample, not a random sample, so an "
                "ordered file biases it"
            )

        target = dataset_profile.get("targetCandidate")
        if target not in df.columns:
            if target:
                raise _Unsupported(f"target column '{target}' is not in {path.name}")
            last = str(df.columns[-1])
            # THE GUESS IS CHECKED BEFORE IT IS MADE. "The last column is the
            # target" is a convention, not a measurement, and on a file that has
            # no target at all it manufactured one: an id column became a
            # 50,000-class classification and a timestamp became a regression on
            # the clock. No target is invented here — `None` travels out and
            # `_infer_task` turns it into the unsupervised route.
            unusable = _unusable_target_reason(df[last], last)
            if unusable:
                report["no_target_reason"] = f"no target column was declared and {unusable}"
                return df, None
            target = last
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
        n_repeats: int,
        pilot_n: int,
        max_ram_mb: float,
        remaining_budget: float,
        time_budget: float,
        candidate_index: int,
        candidate_count: int,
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
        # The pipeline is KEPT rather than discarded inside the lambda: the
        # fitted estimator is what `_progress_shape` reads to say whether this
        # learner has iterations at all. Asking the unfitted one is not the same
        # question — `_predictors` does not exist until a fit creates it.
        pilot_pipe = _pipeline()
        try:
            _measured(lambda: pilot_pipe.fit(X.head(pilot_n), y.head(pilot_n)), pilot_stats)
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
        est_time = pilot_sec * growth * n_splits * n_repeats * ((n_splits - 1) / n_splits)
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
        # ANNOUNCED HERE, below both refusals, deliberately: a candidate the
        # ceilings turned away was never trained, so it must not appear in the
        # progress stream at all. A "starting" frame with no finish renders as
        # live work that never ends — the phantom-row failure `lib/api.ts`
        # documents for a malformed step frame. `trained` is the flag
        # `run_tournament` keys the closing frame on, so the two frames cannot
        # disagree about whether this candidate ran.
        base["trained"] = True
        base["progress"] = _progress_shape(pilot_pipe.steps[-1][1], watchable=False)
        _send(
            PROGRESS_SINK.get(), phase="candidate_started", candidate=cand["name"],
            algorithm=cand["algorithm"], candidateIndex=candidate_index,
            candidateCount=candidate_count, folds=n_splits * n_repeats,
            # None, not 0: the clones cross_validate is about to fit are
            # unreachable from here, so this fit's position is NOT MEASURED.
            iteration=None, **base["progress"],
        )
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

        sizes = _fold_sizes(split, X, y)
        base["fold_scores"] = [round(float(v), 6) for v in folds]
        base["mean"] = float(np.nanmean(folds))
        base["corrected_se"] = _corrected_se(folds[np.isfinite(folds)], sizes)
        base["fold_sizes"] = [{"train": a, "test": b} for a, b in sizes]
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
    def _robustness_gate(
        report: dict[str, Any],
        df: pd.DataFrame,
        target: str,
        X: pd.DataFrame,
        preprocessor: ColumnTransformer,
        task: str,
        remaining: float,
    ) -> None:
        """Score the champion against PERSISTENCE, and refuse to persist what fails.

        The only baselines in the tournament are ``DummyRegressor(strategy="mean")``
        and ``DummyClassifier(strategy="prior")``, so "beat the baseline" means
        "learned the level". Measured, 3000 rows, target = a random walk, the
        only informative feature the row index::

            splitter KFold, time_col None, leakage findings []
            selected  Random Forest (200 trees), reason "scored 0.9953 vs the
                      baseline's -0.0053 (gap 1.0006 > corrected SE 0.0005)"
            artifact written True, artifact_note None
            permutation_test  skipped: 30 permutations would cost about 217s

            honest out-of-time R2 vs the TRAIN MEAN  = +0.6217
            honest out-of-time R2 vs NAIVE-LAST      = -306.6

        and on a pure trend a CONSTANT scores R2 = 0.9416 against the harness's
        own baseline. So the gate certified nothing, and the one check that
        would have caught it -- the permutation test -- was skipped for budget
        and downgraded to a caveat.

        ``walkforward.walk_forward`` already implements persistence, momentum,
        constant and previous-champion baselines on identical expanding-origin
        folds with an embargo, and it had ZERO callers. This is the caller.
        ``horizon=0`` is the faithful evaluation of what was trained (features at
        t predicting y at t), which makes persistence ``y[t-1]`` -- the naive-last
        baseline the random walk beats nobody at.

        NOT_ROBUST blocks persistence. UNDERPOWERED and ASSUMPTION_VIOLATED do
        not: "not robust" is itself a finding and has to be earned like any
        other, and refusing on a test that could not run would be the same
        overclaim in the other direction.
        """
        winner = next((c for c in report["candidates"] if c["status"] == "selected"), None)
        if winner is None:
            report["walk_forward"] = {"ran": False, "reason": "no candidate was selected"}
            return
        if task != "regression":
            report["walk_forward"] = {"ran": False, "reason": (
                "persistence and momentum are defined for a numeric forecast target; this is a "
                f"{task} task, so the out-of-sample baselines that would test it do not apply")}
            return
        cost = float(winner["measured_seconds"])
        if cost > max(10.0, remaining * 0.5):
            report["walk_forward"] = {"ran": False, "reason": (
                f"skipped: a walk-forward is about {cost:.0f}s more of fitting, over the "
                f"{max(10.0, remaining * 0.5):.0f}s allowed")}
            report["caveats"].append(
                "out-of-sample robustness was NOT tested for budget; the reported score is a "
                "cross-validated interpolation, not a forecast — see walk_forward.reason")
            return

        from app.engines import walkforward

        cand = next((c for c in _candidates(task) if c["name"] == winner["name"]), None)
        if cand is None:  # pragma: no cover - the ladder is fixed
            report["walk_forward"] = {"ran": False, "reason": "the champion is not in the ladder"}
            return
        pipe = Pipeline([("prep", preprocessor), ("model", cand["make"]())])
        # The order column is NOT a feature but it IS needed to order the folds,
        # so it travels with the frame.
        needed = [*X.columns, target] + ([report["time_col"]] if report.get("time_col") else [])
        frame = df[[c for i, c in enumerate(needed) if c not in needed[:i]]]
        try:
            wf = walkforward.walk_forward(
                frame, target=target, order_col=report.get("time_col"),
                horizon=0, features=list(X.columns), estimator=pipe,
            )
        except Exception as exc:  # pragma: no cover - estimator dependent
            report["walk_forward"] = {"ran": False, "reason": f"failed: {type(exc).__name__}: {exc}"}
            return

        report["walk_forward"] = {
            "ran": True,
            "verdict": wf.get("verdict"),
            "best_baseline": wf.get("best_baseline"),
            "out_of_sample": wf.get("out_of_sample"),
            "last_window": wf.get("last_window"),
            "differential": wf.get("differential"),
            "assumptions": wf.get("assumptions"),
            "sentence": wf.get("sentence"),
            "reason": wf.get("reason", ""),
            "order_axis": report.get("time_col") or "file row order (no time column was detected)",
        }
        if wf.get("verdict") == "NOT_ROBUST":
            report["persist_blocked"] = (
                f"the champion does not beat the {wf.get('best_baseline')} baseline out of "
                f"sample. {wf.get('sentence')}"
            )
            report["caveats"].append("possible zero skill: " + str(wf.get("sentence")))
        elif wf.get("verdict") in ("UNDERPOWERED", "ASSUMPTION_VIOLATED"):
            report["caveats"].append(
                f"out-of-sample robustness is {wf.get('verdict')}, so this model is neither shown "
                f"to generalise nor shown not to: {wf.get('sentence') or wf.get('reason')}")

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


# ===========================================================================
# PERSISTENCE — a saved model must be able to score a new file
# ===========================================================================
# Before this, a "saved model" was thirteen scalars. ModelEngine really trained,
# and the fitted Pipeline objects were local variables inside cross_validate
# that got garbage collected: no estimator, no preprocessing, no feature order,
# no class encoding. Nothing that could be handed a new row.
#
# The ColumnTransformer lives INSIDE the sklearn Pipeline, so dumping the whole
# Pipeline carries imputation, scaling and one-hot encoding with it — the saved
# artifact and the thing that was cross-validated are the same object.

#: Bumped when the recorded shape changes, so a stale artifact is refused rather
#: than silently loaded into code that expects different keys.
#:
#: NOT bumped when `outputShape` was added. The key is ADDITIVE and every reader
#: in this build takes it with `.get`, so a bundle written before it loads and
#: simply has no output record — which is the honest answer for a fit that never
#: measured one. A bump would have made every artefact already on disk
#: unloadable (`load_model_artifact` refuses a mismatch outright, by design) in
#: exchange for nothing. Bump it when an EXISTING key changes meaning or goes
#: away, because that is when a `.get` returns something wrong rather than
#: nothing.
MODEL_ARTIFACT_VERSION = 1


class ModelArtifactError(RuntimeError):
    """A saved model could not be loaded or applied to the given data."""


def _api_version(version: str) -> tuple[str, str]:
    """``major.minor`` of a version string; sklearn's own compatibility boundary."""
    parts = str(version).split(".")
    return (parts[0] if parts else "", parts[1] if len(parts) > 1 else "")


def _refit_champion(
    report: dict[str, Any],
    X: pd.DataFrame,
    y: pd.Series,
    preprocessor: ColumnTransformer,
) -> Optional[Pipeline]:
    """Refit the selected candidate on ALL rows.

    Cross-validation measures; it does not leave a model behind. The champion is
    refit on the full frame here because that is the model you would deploy —
    and the score reported next to it stays the CV score, which is the honest
    out-of-sample estimate, never a re-scoring of this fit on its own data.
    """
    name = report.get("selected")
    if not name:
        return None
    cand = next((c for c in _candidates(report["task"]) if c["name"] == name), None)
    if cand is None:
        return None
    pipe = Pipeline([("prep", preprocessor), ("model", cand["make"]())])
    # The ONE fit in this module whose estimator we hold while it runs, and the
    # longest single one (all rows, no folds) — so it is the only place a real
    # per-iteration count can be read. The measured shape is NOT copied onto the
    # report: `report["refit_progress"]` had no reader in the backend, the tests
    # or the frontend, and a field kept for a caller that does not exist is a
    # claim the next reader believes.
    _fit_with_progress(pipe, X, y, candidate=str(name), phase="refit")
    return pipe


#: Rows fed through the fitted pipeline to measure what it returns. Small
#: because this is a dtype/width probe, not a scoring run.
_OUTPUT_PROBE_ROWS = 5


def _output_shape(
    pipe: Pipeline,
    report: dict[str, Any],
    X_sample: Optional[pd.DataFrame] = None,
) -> dict[str, Any]:
    """What a prediction FROM this model looks like, measured on the fitted object.

    `task` plus `classEncoding` was the ENTIRE output contract, and it says what
    kind of problem was solved rather than what values come back: no dtype, no
    column order for the probability matrix, no statement of whether
    probabilities exist at all. So callers guessed by algorithm name, and that
    guess is wrong in both directions — an SGD classifier fitted with a hinge
    loss exposes no `predict_proba` at all, and an estimator can expose the
    method and still raise when handed real columns (`score_with_artifact`
    already swallows exactly that case). Hence: read off the fitted pipeline,
    and where "read" means CALL it, call it.

    `None` here means NOT MEASURED, which is a different fact from `False` or
    an empty list and must not be rendered as one.
    """
    encoding = report.get("class_encoding") or {}
    estimator = pipe.steps[-1][1] if isinstance(pipe, Pipeline) else pipe
    classes = getattr(estimator, "classes_", None)
    shape: dict[str, Any] = {
        "task": report.get("task"),
        "predictionDtype": None,
        "labelOrder": None,
        "probabilities": None,
        "probabilityColumns": None,
    }
    if classes is not None:
        # The fit saw ENCODED integers (`y` is mapped so the positive-class
        # metrics can run at all), so `classes_` is [0, 1, ...]. The ORDER is
        # the fact worth keeping — it is the column order of `predict_proba` —
        # and the names come back through the encoding so a caller reads its own
        # labels instead of our integers.
        inverse = {idx: label for label, idx in encoding.items()}
        shape["labelOrder"] = [inverse.get(_py(c), _py(c)) for c in classes]
    if X_sample is None or len(X_sample) == 0:
        # No rows to probe: dtype and probability availability stay unmeasured
        # rather than being filled in from the algorithm's name.
        return shape
    head = X_sample.head(_OUTPUT_PROBE_ROWS)
    if not hasattr(pipe, "predict") and hasattr(pipe, "transform"):
        # A DECOMPOSITION (`engines.unsupervised`'s encoder family) returns a
        # matrix and has no `predict` at all. Probing it with `predict` and
        # recording the AttributeError as "not measured" would have been a
        # measurable fact thrown away — and a warning logged on every encoder
        # run, which is how people learn to ignore the log.
        try:
            out = np.asarray(pipe.transform(head))
            shape["predictionDtype"] = str(out.dtype)
            shape["outputColumns"] = int(out.shape[1]) if out.ndim > 1 else 1
            shape["probabilities"] = False
        except Exception as exc:  # pragma: no cover - estimator dependent
            logger.warning("output shape not probed: %s: %s", type(exc).__name__, exc)
        return shape
    try:
        shape["predictionDtype"] = str(np.asarray(pipe.predict(head)).dtype)
    except Exception as exc:  # pragma: no cover - a pipeline that cannot predict its own X
        logger.warning("output shape not probed: %s: %s", type(exc).__name__, exc)
        return shape
    if not hasattr(pipe, "predict_proba"):
        shape["probabilities"] = False
        return shape
    try:
        proba = np.asarray(pipe.predict_proba(head))
        shape["probabilities"] = True
        shape["probabilityColumns"] = int(proba.shape[1])
    except Exception:
        # Exposed and unusable. Recording False is the point: it is what stops a
        # caller promising a probability column it will never be given.
        shape["probabilities"] = False
    return shape


def observed_method(report: dict[str, Any]) -> dict[str, Any]:
    method = {
        "coverage": "reported_fields_only",
        "datasetSha256": report.get("dataset_fingerprint"),
        "family": "supervised_tabular",
        "target": report.get("target"),
        "populationRows": report.get("n_rows"),
        "numericFeatures": report.get("numeric_features"),
        "categoricalFeatures": report.get("categorical_features"),
        "droppedColumns": report.get("dropped_columns"),
        "preprocessing": report.get("pipeline_steps"),
        "selectedEstimator": report.get("selected"),
        "splitter": report.get("splitter"),
        "folds": report.get("n_splits"),
        "metric": report.get("metric_name"),
        "seed": report.get("seed"),
    }
    if "n_repeats" in report:
        method["repetitions"] = report["n_repeats"]
    return method


def save_model_artifact(
    pipe: Pipeline,
    report: dict[str, Any],
    directory: Path,
    model_id: str,
    X_sample: Optional[pd.DataFrame] = None,
) -> dict[str, Any]:
    """Write the fitted pipeline plus everything needed to reuse it.

    `X_sample` is the training frame, used only to probe what the fit RETURNS.
    Optional so a caller that has no frame to hand still writes an artefact —
    with the output record marked unmeasured rather than invented.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{model_id}.joblib"
    bundle = {
        "artifactVersion": MODEL_ARTIFACT_VERSION,
        "pipeline": pipe,
        "target": report.get("target"),
        # Column ORDER, not just names: a ColumnTransformer selects by name, but
        # a frame with the columns in a different order and duplicate dtypes is
        # exactly the kind of difference that produces a wrong answer quietly.
        "featureOrder": list(report.get("numeric_features", []))
        + list(report.get("categorical_features", [])),
        "numericFeatures": list(report.get("numeric_features", [])),
        "categoricalFeatures": list(report.get("categorical_features", [])),
        "task": report.get("task"),
        "classEncoding": report.get("class_encoding"),
        # The OUTPUT half of the contract. Measured on `pipe` here, at the only
        # moment the fitted object and its training frame are both in scope.
        "outputShape": _output_shape(pipe, report, X_sample),
        "seed": _SEED,
        "metricName": report.get("metric_name"),
        "metricKey": report.get("metric_key"),
        "splitter": report.get("splitter"),
        "sklearnVersion": sklearn.__version__,
        "trainedRows": report.get("n_rows"),
        "observedMethod": observed_method(report),
    }
    joblib.dump(bundle, path)
    return {"path": str(path), **{k: v for k, v in bundle.items() if k != "pipeline"}}


def load_model_artifact(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise ModelArtifactError(
            f"model artifact is missing at {p}. The model row survives, but the fitted "
            "estimator does not — retrain to score new data."
        )
    bundle = joblib.load(p)
    version = bundle.get("artifactVersion")
    if version != MODEL_ARTIFACT_VERSION:
        raise ModelArtifactError(
            f"artifact at {p} was written by version {version}, this build reads "
            f"{MODEL_ARTIFACT_VERSION}. Retrain rather than guess at the difference."
        )
    # `sklearnVersion` was written into every bundle and READ BY NOTHING. A
    # bundle rewritten to claim 0.19.1 scored 900 rows with no error and no
    # warning. sklearn does not promise that a pickled estimator unpickles
    # correctly across versions -- it warns and keeps going, and "keeps going"
    # here means predictions from an object whose internals may have been
    # reinterpreted. The pin is on major.minor, which is sklearn's own
    # compatibility boundary; a patch bump is fine.
    written = str(bundle.get("sklearnVersion") or "")
    if _api_version(written) != _api_version(sklearn.__version__):
        raise ModelArtifactError(
            f"artifact at {p} was fitted with scikit-learn {written or 'an unrecorded version'} "
            f"and this build runs {sklearn.__version__}. scikit-learn does not guarantee that a "
            "pickled estimator unpickles correctly across versions, so its predictions here "
            "would be unverifiable. Retrain on this build."
        )
    return bundle


def score_with_artifact(artifact_path: str | Path, dataset_path: str | Path) -> dict[str, Any]:
    """Apply a saved model to a new file. The point of saving one at all."""
    bundle = load_model_artifact(artifact_path)
    source = Path(dataset_path)
    if not source.exists():
        raise ModelArtifactError(f"no file to score at {source}")
    df = _read_frame(source, _DEFAULT_ROW_CAP)

    order = list(bundle["featureOrder"])
    missing = [c for c in order if c not in df.columns]
    if missing:
        # Silently filling these with NaN would produce predictions from a model
        # that never saw those features. Refuse.
        raise ModelArtifactError(
            f"this file is missing {len(missing)} feature(s) the model was trained on: "
            f"{missing[:20]}. Scoring it would be a prediction from data the model "
            "was not given."
        )
    X = df[order]
    coverage, refusals = _score_coverage(bundle, X)
    if refusals:
        raise ModelArtifactError(
            "this file cannot be scored by this model: "
            + " ".join(refusals)
            + " Imputing the training median or mode for these and returning predictions "
            "anyway is a prediction from data the model was not given -- the same refusal the "
            "missing-column check makes, for the same reason."
        )

    pipe = bundle["pipeline"]
    # AN ENCODER HAS NO predict() AT ALL. `engines.unsupervised`'s encoder family
    # saves a decomposition: it PROJECTS rows onto components, it does not label
    # them. Calling `predict` on it raised "this 'Pipeline' has no attribute
    # 'predict'" wrapped in "the file is not what the model was trained on" —
    # blaming the user's file for a structural property of the model, on a row
    # that had already advertised `scoreable: true`. The dispatch is on the
    # RECORDED SHAPE (`save_model_artifact` measured it by calling `transform`),
    # not on `hasattr`, for the same reason the probability branch below is.
    encoder = (
        (bundle.get("outputShape") or {}).get("task") == ENCODER_TASK
        and not hasattr(pipe, "predict")
    )
    try:
        preds = pipe.transform(X) if encoder else pipe.predict(X)
    except Exception as exc:
        # Everything except the missing-column case used to escape as a raw
        # ValueError, which `capabilities.invoke` classifies as InvalidArguments
        # with the remediation "correct the arguments" -- so an agent retried the
        # identical call forever on what is a FILE problem.
        raise ModelArtifactError(
            f"this model could not be applied to {source.name}: {type(exc).__name__}: {exc}. "
            "The arguments are fine; the file is not what the model was trained on."
        ) from exc

    if encoder:
        # One row of the projection per input row, so `predictions[i]` still
        # means "what this model made of row i" — a list of component values
        # instead of a single label. `components` says how wide that is without
        # the caller having to measure the first row and hope the rest match.
        matrix = np.asarray(preds)
        if matrix.ndim == 1:
            matrix = matrix.reshape(-1, 1)
        values: list[Any] = [[_py(v) for v in row] for row in matrix]
    else:
        values = [_py(v) for v in preds]

    out: dict[str, Any] = {
        "rowsScored": int(len(X)),
        "coverage": coverage,
        "target": bundle.get("target"),
        "task": bundle.get("task"),
        "featureOrder": order,
        "extraColumnsIgnored": [c for c in df.columns if c not in order][:20],
        "predictions": values[:50],
        "predictionsTruncated": len(values) > 50,
    }
    if encoder:
        out["components"] = int(matrix.shape[1])
    encoding = bundle.get("classEncoding")
    if encoding:
        inverse = {v: k for k, v in encoding.items()}
        out["labels"] = [inverse.get(int(v), _py(v)) for v in preds[:50]]
        out["classEncoding"] = encoding
    # THE RECORDED SHAPE IS WHAT DECIDES. `outputShape["probabilities"]` was
    # written, stored and shipped and READ BY NOTHING -- this repo's named
    # unwired-export failure -- while this path re-discovered the same fact by
    # `hasattr` on every file. It is the WEAKER answer of the two: `hasattr`
    # says yes for an estimator that exposes `predict_proba` and raises when
    # handed real columns, which is the case the `except` below exists for. The
    # save-time record measured that by CALLING it, so a recorded `False` means
    # "do not ask again". `None` (not measured) and an artefact written before
    # `outputShape` existed both fall back to the probe, which is what this code
    # has always done -- absent is not `False`.
    if (bundle.get("outputShape") or {}).get("probabilities") is not False and hasattr(
        pipe, "predict_proba"
    ):
        try:
            proba = pipe.predict_proba(X)
            out["probabilities"] = [[round(float(p), 6) for p in row] for row in proba[:50]]
        except Exception:  # some estimators expose it but cannot compute it here
            pass
    out["allPredictions"] = values
    if coverage.get("warnings"):
        out["warnings"] = coverage["warnings"]
    if len(X) >= _DEFAULT_ROW_CAP:
        out["warnings"] = list(out.get("warnings") or []) + [
            f"only the first {_DEFAULT_ROW_CAP:,} rows of {source.name} were read and scored; "
            "the rest of the file has no predictions here"
        ]
    return out


#: A trained feature this empty (or this unrecognisable) in the file being
#: scored carries no information at all, so a prediction from it is a prediction
#: from the training median.
_UNUSABLE_SHARE = 1.0

#: Below this the column still carries information but the predictions lean on
#: imputed values often enough that the caller has to be told.
_NOTABLE_SHARE = 0.2


def _score_coverage(bundle: dict[str, Any], X: pd.DataFrame) -> tuple[dict[str, Any], list[str]]:
    """How much real data each trained feature actually carries in this file.

    THE REFUSAL WAS NAME-ONLY. The docstring's own justification -- "silently
    filling these with NaN would produce predictions from a model that never saw
    those features; refuse" -- applies word for word to a column that is present
    and ENTIRELY NULL, and to a categorical column whose every value is a level
    the model never saw. `OneHotEncoder(handle_unknown="ignore")` emits an
    all-zero row for an unseen level, which is exactly the encoding of the
    dropped reference level: the same "a NaN silently became level `a`" failure
    `multivariate._design_columns` has a nine-line comment about.

    Measured, 900 rows, four trained features::

        file                      accuracy   mean predicted code   warning fields
        intact                      0.7511                0.2800   none
        amount all-null             0.6656                0.1811   none
        ALL FOUR all-null           0.6356                0.0000   none
        plan -> an unseen level     0.7211                0.2744   none
        tenure -> bool dtype        0.6100                0.6211   none

    A file carrying no data at all in any trained column was scored for 900
    rows, collapsed to a single predicted class, and the returned dict had no
    null rate, no coverage and no warning key.
    """
    numeric = list(bundle.get("numericFeatures") or [])
    categorical = list(bundle.get("categoricalFeatures") or [])
    seen = _encoder_categories(bundle, categorical)

    columns: dict[str, Any] = {}
    refusals: list[str] = []
    warnings: list[str] = []
    n = max(len(X), 1)
    for col in X.columns:
        s = X[col]
        entry: dict[str, Any] = {"nullShare": round(float(s.isna().mean()), 6)}
        usable = ~s.isna()
        if col in numeric:
            coerced = pd.to_numeric(s, errors="coerce")
            entry["nonNumericShare"] = round(float((s.notna() & coerced.isna()).mean()), 6)
            usable = coerced.notna()
            if pd.api.types.is_bool_dtype(s):
                warnings.append(
                    f"'{col}' was trained as a number and arrives as a boolean; True/False are "
                    "being scored as 1/0, which is a different scale from the training values"
                )
        elif col in seen:
            known = s.astype(str).isin(seen[col])
            entry["unseenLevelShare"] = round(float((s.notna() & ~known).mean()), 6)
            entry["unseenLevels"] = sorted({str(v) for v in pd.unique(s[s.notna() & ~known])})[:10]
            usable = s.notna() & known
        share = 1.0 - float(usable.mean())
        entry["unusableShare"] = round(share, 6)
        columns[str(col)] = entry
        if share >= _UNUSABLE_SHARE:
            why = ("is entirely empty" if float(s.isna().mean()) >= 1.0
                   else "carries no value the model was trained on"
                   if col in seen else "has no readable number in any row")
            refusals.append(f"the trained feature '{col}' {why} ({n} rows).")
        elif share > _NOTABLE_SHARE:
            warnings.append(
                f"'{col}' is unusable in {share:.1%} of rows (null, non-numeric, or an unseen "
                "level); those rows are predicted from the training median or mode, not from data"
            )
    return {"rows": int(len(X)), "columns": columns, "warnings": warnings}, refusals


def _encoder_categories(bundle: dict[str, Any], categorical: list[str]) -> dict[str, set]:
    """The levels the fitted OneHotEncoder actually saw, per categorical column."""
    if not categorical:
        return {}
    try:
        prep = bundle["pipeline"].named_steps["prep"]
        encoder = prep.named_transformers_["cat"].named_steps["onehot"]
        cats = encoder.categories_
    except Exception:  # pragma: no cover - a differently shaped pipeline
        return {}
    if len(cats) != len(categorical):
        return {}
    return {col: {str(v) for v in levels} for col, levels in zip(categorical, cats)}


def _py(value: Any) -> Any:
    try:
        return value.item()
    except AttributeError:
        return value
