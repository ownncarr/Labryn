"""The deep half of the model engine: torch fits held to the sklearn contract.

WHY THIS IS NOT JUST "ADD A NEURAL NETWORK"
-------------------------------------------
``model_engine`` exists because the module before it reported invented numbers.
Everything it grew afterwards -- a dummy baseline through the same splitter, a
corrected standard error before a champion is declared, a walk-forward gate, a
leakage screen, ``schemas/model.py``'s contract -- is there because a model that
reports one bare score cannot be told apart from a model that is fooling you.

A deep model is the SAME problem with a bigger engine. It is easier to overfit,
not harder; it has more knobs nobody recorded; and a training loss falling
smoothly to zero looks exactly like success. So the rules here are the rules
there, and a few are stricter:

* **The score is measured on rows the fit never saw AND early stopping never
  selected on.** Three splits, not two. Stopping on a validation curve is model
  selection, so a score read off that same validation split is a selected-best
  number wearing a holdout's label. ``score.kind`` is ``held_out`` and says so.
* **Bounds are checked BEFORE the run, from a MEASURED pilot** -- two real
  optimiser steps on one real BATCH of rows -- exactly as
  ``model_engine._run_candidate`` does. Over the ceiling means NOT FEASIBLE with
  the arithmetic in the reason. Nothing is started and then killed: a process
  killed mid-epoch leaves a report that cannot say what it would have cost. The
  unit is the STEP, not the row: an Adam step costs about the same whether it
  carries 2 rows or 64, so extrapolating by row count under-estimated a small
  batch 27-fold and let exactly the run this bullet forbids get started.
* **Every epoch is recorded** (train loss, val loss, seconds). A deep model
  whose loss curve nobody kept is unauditable -- there is no way after the fact
  to tell a converged fit from one that diverged and got lucky on the last epoch.
* **A deep model must EARN its place.** On tabular data a gradient-boosted tree
  usually beats an MLP (Grinsztajn et al. 2022). :func:`compare_to_champion`
  states the comparison plainly, including when the neural network lost, because
  "we have a neural network now" must not read as an improvement it is not.

WHAT IS REUSED RATHER THAN REBUILT, and why each one matters:

    row cap, frame reading, task inference   model_engine
    which columns are usable as features     model_engine._split_columns
    impute + scale + one-hot                 model_engine._preprocessor
    the headline metric per task             model_engine._scoring
    wall time + peak RSS of a call           model_engine._measured
    cost of growing a fit n_from -> n_to     model_engine._scale
    "are these rows ordered", and by what    dataset_nature.describe
    the leakage screen's verdict             dataset_nature.leakage
    class balance / leakage contract shape   schemas.model

A second implementation of any of those is a second answer to a question that
already has one, which is the defect this codebase keeps paying for. In
particular the ordering question: a private "looks like a date" check here would
let an LSTM run on a file ``dataset_nature`` calls cross-sectional.

RUNS IN-PROCESS. ``capabilities._train_model`` calls the engine directly, so the
30s ``SANDBOX_TIMEOUT_SEC`` does not apply -- it bounds model-authored
``run_python`` scripts. The only thing standing between a user and an
eight-hour fit is the ceiling arithmetic below, which is why it refuses rather
than warns.

NOT PERSISTED YET. No artefact is written, so every row reports
``scoreable: False`` with a reason that says what to use instead. Writing a
``.pt`` nothing can load would be worse than not writing one -- it would read as
a scoreable model on the /models page.

TWO ENTRY POINTS, one of them a contract with another file. :func:`train_deep`
fits ONE named architecture and is what the tests and any future tuner drive.
:func:`train` is the signature ``capabilities._FAMILY_SIGNATURE`` writes down --
it fits a whole family's ladder and returns model ROWS -- and it exists because
that contract is what ``capabilities._unavailable`` checks for: while this
module exposed only ``train_deep``, both deep families were DECLINED on every
file in the product with "exposes no train() to run", so nothing here could ever
be reached. ``ARCHITECTURES`` is the other half of that contract.
"""
from __future__ import annotations

import copy
import logging
import math
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import numpy as np
import psutil
import torch
from sklearn.metrics import d2_log_loss_score, mean_squared_error, r2_score
from torch import nn

from app.engines import dataset_nature, deep_catalogue
from app.engines.data_engine import order_key
from app.engines.model_engine import (
    _DEFAULT_ROW_CAP,
    _SEED,
    _infer_task,
    _measured,
    _preprocessor,
    _read_frame,
    _scale,
    _scoring,
    _split_columns,
)
from app.schemas import model as model_contract
from app.schemas.experiment import ModelExperiment

logger = logging.getLogger("labrynn.deep")

#: CPU only, and stated rather than detected-and-hoped. Measured on this
#: machine: torch 2.14.0+cpu, 4 threads, 200 matmuls on 4096x64 in 0.06s. When
#: cloud execution arrives this becomes a decision with a device in it; until
#: then, claiming a device nothing checked would be the first invented number.
DEVICE = "cpu"

#: Every status :func:`train_deep` can return. Exhaustive on purpose -- a
#: consumer switching on this must be able to enumerate the cases, and a sixth
#: value invented at a call site is how a "failed" run renders as a successful
#: one with empty fields.
#:
#: ``refused``   the architecture does not fit this data (no clock for an LSTM,
#:               wrong task) -- the run was never appropriate.
#: ``not_feasible``  it fits the data but not the ceilings, per a measured pilot.
#: ``stopped``   it trained, then hit the wall clock or the RAM ceiling mid-run;
#:               the epochs up to that point are real and so is the score from
#:               the best checkpoint.
STATUSES = ("ok", "stopped", "refused", "not_feasible", "error")

#: Fractions of the rows given to train / validate / test. The validation split
#: is spent on EARLY STOPPING, so it is not available as a score; the test split
#: is what `score` reports.
SPLIT_FRACTIONS = (0.70, 0.15, 0.15)

#: Headline metric keys that are BIGGER-IS-BETTER. Both keys
#: ``model_engine._scoring`` can return (`d2`, `r2`) are skill scores against a
#: trivial predictor, so both are. ``tests/test_deep.py`` asserts that every key
#: `_scoring` returns is in here, so a fourth metric added there with the
#: opposite polarity breaks a test instead of silently reversing every champion
#: comparison. `RECONSTRUCTION_METRIC` is deliberately ABSENT: it is an error,
#: lower is better, and `compare_to_champion` refuses to rank it.
_HIGHER_IS_BETTER = ("d2", "r2")

#: The autoencoder's metric. Not from `_scoring`, which has no unsupervised
#: branch: there is no target, so there is no prior to be skilful against.
#: LOWER IS BETTER, which is why it is not in `_HIGHER_IS_BETTER` and why
#: `compare_to_champion` refuses to rank it against a supervised champion.
RECONSTRUCTION_METRIC = "reconstruction_mse"
RECONSTRUCTION_METRIC_HUMAN = "mean squared reconstruction error (held-out rows)"

#: TIMED optimiser steps in the pilot, each on one real `batch` of rows. A
#: further step runs first and is NOT timed: it pays torch's one-off allocator
#: warm-up, which at a small batch size is most of a first step's cost and would
#: otherwise be extrapolated across every step of the run.
_PILOT_STEPS = 2
#: Safety margin on the extrapolated RAM figure, matching the 1.2 that
#: `model_engine._run_candidate` applies to its own pilot extrapolation.
_RAM_MARGIN = 1.2


# ---------------------------------------------------------------------------
# Absence and score records
# ---------------------------------------------------------------------------
def _held_out_score(*, metric: str, value: Optional[float], reason: Optional[str],
                    splitter: str, rows: int) -> dict[str, Any]:
    """The `score` block for a single held-out split.

    A near-copy of `model_contract.score_record` was NOT used: that function
    hardcodes ``kind: cross_validated`` and a label promising k held-out folds,
    and this is one split. Relabelling a single split as cross-validated is a
    stronger claim than the run supports -- the whole point of the contract.
    """
    return {
        "metric": metric,
        # Never 0.0 as a stand-in: a measured zero is a real outcome (D2 <= 0
        # means no better than the prior), so a placeholder zero would be
        # indistinguishable from the worst honest result.
        "value": value if value is not None else model_contract.unknown(
            reason or "no score was computed for this run"),
        "splitter": splitter,
        "folds": model_contract.not_applicable(
            "a deep fit is scored on ONE held-out split, not on k folds: k full trainings "
            "of a net is k times the budget, and the ceilings here are a local CPU's"),
        "kind": "held_out",
        "label": (
            f"held out: {rows:,} rows the fit never saw AND early stopping never selected "
            "on. Those are different exclusions and both are needed -- stopping on a "
            "validation curve is model selection, so a score read off that curve is a "
            "selected best. This is still one split of one file: not a forecast, and not a "
            "second dataset."
        ),
    }


def _holdout_record(*, splitter: str, rows: int, order_column: Optional[str]) -> dict[str, Any]:
    """The `holdout` block.

    `model_contract.holdout_record` is not used here and the reason is not
    style: it projects ``report['walk_forward']``, and reading a report without
    that key it answers "no held-out evaluation of this model exists". For a
    deep run that sentence is FALSE -- there is a held-out test split, it is
    just not an expanding-origin walk-forward. So the block states what did
    happen and marks what did not as unknown-with-a-reason, rather than letting
    a true holdout read as no holdout.
    """
    return {
        "ran": True,
        "method": f"single held-out split ({splitter}); {rows:,} rows",
        "orderAxis": order_column,
        "verdict": model_contract.unknown(
            "the expanding-origin walk-forward gate (walkforward.walk_forward) was not run "
            "for this candidate: it refits the model once per origin, which is many full "
            "trainings of a net. The held-out score below is real; robustness ACROSS time "
            "origins is unmeasured, so do not read this as a forecast."),
        "sentence": (
            f"scored once on the last {rows:,} rows by {splitter}; no second dataset and no "
            "multi-origin robustness test"
        ),
    }


# ---------------------------------------------------------------------------
# Splitting
# ---------------------------------------------------------------------------
def _split_indices(n: int, *, ordered: bool, stratify: Optional[np.ndarray],
                   seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Row positions for train / validation / test.

    ORDERED rows are cut contiguously and IN ORDER: train first, then
    validation, then test last. A shuffled split of ordered rows lets the model
    read rows from after the ones it is scored on -- the look-ahead leakage
    `model_engine._split_columns` documents at length, and the reason that
    module drops every time axis from the feature matrix.
    """
    n_train = int(n * SPLIT_FRACTIONS[0])
    n_val = int(n * SPLIT_FRACTIONS[1])
    if ordered:
        idx = np.arange(n)
        return idx[:n_train], idx[n_train:n_train + n_val], idx[n_train + n_val:]
    rng = np.random.default_rng(seed)
    if stratify is None:
        idx = rng.permutation(n)
        return idx[:n_train], idx[n_train:n_train + n_val], idx[n_train + n_val:]
    # Stratified: each class is cut in the same proportions, so a rare class
    # cannot land entirely inside one split. A test split missing a class makes
    # d2_log_loss_score undefined, and the run would report "not scoreable" for
    # a reason that was an artefact of the shuffle rather than of the data.
    parts: list[list[np.ndarray]] = [[], [], []]
    for label in np.unique(stratify):
        where = rng.permutation(np.flatnonzero(stratify == label))
        c_train = int(len(where) * SPLIT_FRACTIONS[0])
        c_val = int(len(where) * SPLIT_FRACTIONS[1])
        for bucket, chunk in zip(parts, (where[:c_train], where[c_train:c_train + c_val],
                                         where[c_train + c_val:])):
            bucket.append(chunk)
    return tuple(np.concatenate(p) if p else np.array([], dtype=int) for p in parts)  # type: ignore[return-value]


def _split_shares(*parts: np.ndarray) -> str:
    """The proportions the split ACTUALLY produced, not the ones it was asked for.

    `splitter` is the one field a reader uses to reproduce the split, so it must
    describe the split that happened. Both branches of `_split_indices` floor --
    the ordered one floors once over the file, the stratified one floors ONCE
    PER CLASS and every class's leftover rows fall into the test slice -- so a
    100-row 3-class file really produces 70/12/18 under a label that used to
    read a flat "70/15/15". The requested fractions are stated beside the
    measured ones when they differ, because "why is the test split bigger than I
    asked for" is the next question a reader has.
    """
    total = sum(len(p) for p in parts) or 1
    measured = "/".join(str(round(100 * len(p) / total)) for p in parts)
    requested = "/".join(str(round(100 * f)) for f in SPLIT_FRACTIONS)
    if measured == requested:
        return measured
    return (f"{measured} of {total:,} rows, from a requested {requested}: each slice is "
            "floored, so the remainder lands in the test split")


def _windows(matrix: np.ndarray, targets: Optional[np.ndarray], window: int
             ) -> tuple[np.ndarray, Optional[np.ndarray]]:
    """Sliding windows WITHIN one contiguous segment.

    Built per split rather than once over the whole file, which is what stops a
    window from straddling the train/test boundary: a window that ends in the
    test segment but starts in the training segment carries training rows into
    the score. The price is ``window - 1`` windows lost at each boundary, which
    the caller reports as a caveat rather than absorbing silently.
    """
    count = len(matrix) - window + 1
    if count <= 0:
        return np.empty((0, window, matrix.shape[1]), dtype=np.float32), (
            None if targets is None else np.empty((0,), dtype=targets.dtype))
    stacked = np.stack([matrix[i:i + window] for i in range(count)]).astype(np.float32)
    # The target of a window is the target of its LAST row: the window is the
    # history up to and including that row, so this is "predict row t from the
    # last `window` rows", not a forecast of t+1. A forecast would need the
    # horizon declared, and nothing here has declared one.
    return stacked, (None if targets is None else targets[window - 1:])


# ---------------------------------------------------------------------------
# Feasibility -- measured, then extrapolated, then refused BEFORE the run
# ---------------------------------------------------------------------------
def _feasibility(model: nn.Module, sample: tuple[torch.Tensor, torch.Tensor],
                 loss_fn: nn.Module, *, n_train_rows: int, max_epochs: int, batch: int,
                 data_mb: float, max_ram_mb: float, time_budget_sec: float,
                 lr: float) -> dict[str, Any]:
    """Two real optimiser steps, then the arithmetic that decides whether to run.

    Same shape as `model_engine._run_candidate`'s pilot: measure a real fit on a
    subsample, extrapolate, and refuse before the full run rather than after.
    What differs is WHAT is extrapolated. RSS growth on a pilot is a bad
    predictor for a net, because training memory is roughly constant in the row
    count once the data is resident -- it is the parameters, their gradients and
    Adam's two moments (four float32 copies) plus one batch of activations. So
    parameters and data are computed EXACTLY and only the activation term comes
    from the pilot's measured growth.
    """
    params = sum(p.numel() for p in model.parameters())
    # 4 bytes each for the weights, their gradients and Adam's two moment
    # buffers. Adam is the optimiser used below; another optimiser would change
    # this multiplier, which is why it is not a bare literal.
    optimiser_copies = 4
    model_mb = params * 4 * optimiser_copies / (1024 * 1024)

    stats: dict[str, float] = {}
    xb, yb = sample
    opt = torch.optim.Adam(model.parameters(), lr=lr)

    def _step() -> None:
        opt.zero_grad(set_to_none=True)
        loss_fn(model(xb), yb).backward()
        opt.step()

    # The first step is UNTIMED. It pays torch's one-off allocator warm-up, and
    # with a small `batch` that warm-up is most of it: at batch=2 the measured
    # cost of a warm-up-inclusive step was ~5x a steady-state one, so an
    # estimate built on it refused runs that fit the budget comfortably. An
    # over-estimate is the safe direction, but a 5x one is a ceiling nobody can
    # reason about.
    _step()

    def _steps() -> None:
        for _ in range(_PILOT_STEPS):
            _step()

    _measured(_steps, stats)
    # The pilot's own tensors are inside this figure, so it double-counts a
    # little. Conservative in the safe direction: it can refuse a run that would
    # have fitted, never admit one that will not.
    activation_mb = max(0.0, stats["peak_rss_mb"])
    est_ram_mb = data_mb + model_mb + activation_mb * _RAM_MARGIN

    # EXTRAPOLATED BY STEPS, NOT BY ROWS, and the pilot is handed exactly one
    # `batch` of rows so a pilot step and a real step are the same unit of work.
    # A row-count extrapolation was measurably wrong in the only direction that
    # matters: an Adam step costs a python call, a backward pass and an
    # optimiser update whether it carries 2 rows or 64, so a run configured with
    # `batch=2` does 32x the steps of one with `batch=64` over the same rows and
    # takes correspondingly longer. Measured on a 400-row file at batch=2:
    # 0.075s estimated against 2.03s actual, a 27x under-estimate that let a run
    # start which the wall clock then cut off at an epoch boundary -- the exact
    # outcome this module's docstring promises cannot happen.
    steps_per_epoch = max(1, math.ceil(n_train_rows / max(1, batch)))
    total_steps = steps_per_epoch * max_epochs
    # `_scale` with the linear cost kind, for the same reason model_engine uses
    # it on its own pilot: cost is proportional to the number of steps taken.
    est_time_sec = stats["seconds"] * _scale(_PILOT_STEPS, total_steps, "linear")

    note = (
        f"extrapolated from {_PILOT_STEPS} real optimiser steps (after one untimed warm-up "
        f"step) on one {len(xb)}-row batch "
        f"that measured {stats['seconds']:.3f}s and {activation_mb:.0f} MB of process "
        f"growth, against {total_steps:,} steps for the run ({steps_per_epoch:,} batches of "
        f"{batch} per epoch x {max_epochs} epochs); {params:,} parameters ({model_mb:.0f} MB "
        f"with gradients and Adam's two moments) and {data_mb:.0f} MB of resident training "
        "data. The per-epoch validation pass is one forward pass and is not in this figure"
    )
    verdict: dict[str, Any] = {
        "parameters": params,
        # Four decimals, not one: a genuinely fast estimate rounded to 0.0
        # reads as "not measured", and an unmeasured field and a measured tiny
        # one must not look the same.
        "estimatedRamMb": round(est_ram_mb, 4),
        "estimatedTimeSec": round(est_time_sec, 4),
        "maxRamMb": max_ram_mb,
        "timeBudgetSec": time_budget_sec,
        "pilotSeconds": round(stats["seconds"], 4),
        "pilotRows": len(xb),
        "basis": note,
        "feasible": True,
        "reason": None,
    }
    if est_ram_mb > max_ram_mb:
        verdict.update(feasible=False, reason=(
            f"not run: an estimated {est_ram_mb:.0f} MB exceeds the {max_ram_mb:.0f} MB "
            f"ceiling — {note}. Raise max_ram_mb, lower `batch` or `hidden`, or train on "
            "fewer rows."))
    elif est_time_sec > time_budget_sec:
        verdict.update(feasible=False, reason=(
            f"not run: an estimated {est_time_sec:.0f}s exceeds the {time_budget_sec:.0f}s "
            f"budget — {note}. Raise max_time_min, lower `max_epochs` (currently "
            f"{max_epochs}), or train on fewer rows."))
    return verdict


# ---------------------------------------------------------------------------
# The training loop
# ---------------------------------------------------------------------------
def _fit(model: nn.Module, train: tuple[torch.Tensor, torch.Tensor],
         val: tuple[torch.Tensor, torch.Tensor], *, loss_fn: nn.Module,
         cfg: dict[str, Any], deadline: float, max_ram_mb: float, seed: int) -> dict[str, Any]:
    """Train with early stopping on the validation split, recording every epoch.

    Returns the per-epoch curve, the epoch training STOPPED at, and the epoch
    whose weights were KEPT. Those are two different numbers whenever early
    stopping fires -- it stops `patience` epochs after the best one -- and a
    report carrying only the first cannot say which weights produced the score.

    The wall clock and the RAM ceiling are checked at every epoch boundary. A
    run that crosses one is STOPPED with the crossing named, not killed: the
    epochs already measured are real, the best checkpoint is real, and a report
    that says "stopped at epoch 12 of 60, wall clock" is usable where a
    truncated one is not.
    """
    x_train, y_train = train
    x_val, y_val = val
    opt = torch.optim.Adam(model.parameters(), lr=float(cfg["lr"]))
    generator = torch.Generator().manual_seed(seed)
    batch = int(cfg["batch"])
    patience, min_delta = int(cfg["patience"]), float(cfg["min_delta"])
    max_epochs = int(cfg["max_epochs"])

    process = psutil.Process()
    # `_measured` measures a whole call and this needs a reading BETWEEN epochs,
    # so the baseline is taken here. Same quantity, same source (process RSS
    # growth), so the two figures are comparable.
    rss_baseline = process.memory_info().rss

    epochs: list[dict[str, Any]] = []
    best = {"loss": math.inf, "epoch": None, "state": None}
    since_best = 0
    stopped_reason: Optional[str] = None
    crossed_ceiling = False
    started = time.perf_counter()

    for epoch in range(1, max_epochs + 1):
        model.train()
        order = torch.randperm(len(x_train), generator=generator)
        total = 0.0
        for start in range(0, len(order), batch):
            rows = order[start:start + batch]
            opt.zero_grad(set_to_none=True)
            loss = loss_fn(model(x_train[rows]), y_train[rows])
            loss.backward()
            opt.step()
            total += float(loss.item()) * len(rows)
        train_loss = total / max(1, len(order))
        model.eval()
        with torch.no_grad():
            val_loss = float(loss_fn(model(x_val), y_val).item())
        peak_mb = max(0.0, (process.memory_info().rss - rss_baseline) / (1024 * 1024))
        epochs.append({
            "epoch": epoch,
            "trainLoss": round(train_loss, 6),
            "valLoss": round(val_loss, 6),
            "seconds": round(time.perf_counter() - started, 3),
            "peakRssMb": round(peak_mb, 1),
        })

        if val_loss < best["loss"] - min_delta:
            best = {"loss": val_loss, "epoch": epoch,
                    # A deep copy, not a reference: `state_dict()` hands back
                    # live tensors, so keeping it uncopied would "restore" the
                    # LAST epoch's weights under the best epoch's label.
                    "state": copy.deepcopy(model.state_dict())}
            since_best = 0
        else:
            since_best += 1
            if since_best >= patience:
                stopped_reason = (
                    f"early stopping: validation loss did not improve by more than "
                    f"{min_delta:g} for {patience} consecutive epochs; the weights from "
                    f"epoch {best['epoch']} were kept")
                break
        if peak_mb > max_ram_mb:
            crossed_ceiling = True
            stopped_reason = (
                f"stopped at epoch {epoch}: {peak_mb:.0f} MB of measured process growth "
                f"crossed the {max_ram_mb:.0f} MB ceiling")
            break
        if time.perf_counter() > deadline:
            crossed_ceiling = True
            stopped_reason = (
                f"stopped at epoch {epoch} of {max_epochs}: the wall-clock budget ran out "
                f"after {time.perf_counter() - started:.1f}s. The curve below is real and "
                "may not have converged — raise max_time_min to let it finish.")
            break

    if best["state"] is not None:
        model.load_state_dict(best["state"])
    return {
        "epochs": epochs,
        "stoppedEpoch": epochs[-1]["epoch"] if epochs else None,
        "bestEpoch": best["epoch"],
        "maxEpochs": max_epochs,
        "stoppedEarly": bool(epochs) and epochs[-1]["epoch"] < max_epochs,
        "stoppedReason": stopped_reason or (
            f"ran the full {max_epochs} epochs without early stopping firing; the "
            "validation loss was still improving, so more epochs may help"),
        "crossedCeiling": crossed_ceiling,
        "bestValLoss": None if best["epoch"] is None else round(float(best["loss"]), 6),
    }


# ---------------------------------------------------------------------------
# Scoring the held-out split
# ---------------------------------------------------------------------------
def _predict(model: nn.Module, x: torch.Tensor) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        return model(x).numpy()


def _score(task: str, model: nn.Module, x_test: torch.Tensor, y_test: np.ndarray,
           *, n_classes: int, y_scale: Optional[tuple[float, float]]
           ) -> tuple[str, str, Optional[float], Optional[str], dict[str, Any]]:
    """(metric key, human name, value, reason-if-none, extras) on the TEST split.

    The supervised metrics are the ones `model_engine._scoring` names as
    headline for the task, computed here on a torch model instead of a sklearn
    pipeline. Same metric, so the champion comparison is like for like; a
    different metric would make the comparison meaningless while still printing
    two numbers side by side.
    """
    raw = _predict(model, x_test)
    if task == deep_catalogue.RECONSTRUCTION:
        per_row = ((raw - y_test) ** 2).mean(axis=1)
        return (RECONSTRUCTION_METRIC, RECONSTRUCTION_METRIC_HUMAN,
                float(mean_squared_error(y_test, raw)), None,
                {"perRowError": per_row})
    _scorers, headline, human = _scoring(task)
    if task == "regression":
        preds = raw.reshape(-1)
        if y_scale is not None:
            mean, std = y_scale
            preds = preds * std + mean
        return headline, human, float(r2_score(y_test, preds)), None, {}
    # Classification: logits -> probabilities. softmax, not argmax, because the
    # headline metric is a proper scoring rule (D2 over log loss) and selecting
    # on accuracy is what `_scoring` explicitly refuses to do.
    proba = torch.softmax(torch.from_numpy(raw), dim=1).numpy()
    present = np.unique(y_test)
    if len(present) < 2:
        return headline, human, None, (
            f"the held-out split contains only class {present.tolist()}, so D2 against the "
            "class prior is undefined. Train on more rows, or on a file whose rare class "
            "has enough rows to reach every split."), {}
    return headline, human, float(
        d2_log_loss_score(y_test, proba, labels=list(range(n_classes)))), None, {}


# ---------------------------------------------------------------------------
# Does it earn its place?
# ---------------------------------------------------------------------------
def champion_from_report(report: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The sklearn champion, read off a `model_engine.run_tournament` report.

    Here rather than at the call site so the caller does not re-derive "which
    candidate won" from the candidate list -- `_select` already decided it, and
    a second reading of that list is a second answer to it. Returns None when
    the tournament selected nothing, which is a real outcome: nothing separated
    itself from the baseline, so there is no champion to beat.
    """
    name = report.get("selected")
    if not name:
        return None
    best = next((c for c in report.get("candidates", []) if c.get("name") == name), None)
    if best is None or best.get("mean") is None:
        return None
    return {
        "name": name,
        "metricKey": report.get("metric_key"),
        "metricName": report.get("metric_name"),
        "value": float(best["mean"]),
        "split": "cross_validated",
        "splitter": report.get("splitter"),
        "folds": report.get("n_splits"),
    }


def compare_to_champion(*, metric_key: str, value: Optional[float], architecture: str,
                        champion: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Did the deep model beat the sklearn champion? Say it plainly either way.

    There is no TIED verdict, and its absence is the point. Calling a tie needs
    a standard error on the difference, and a single held-out split does not
    produce one -- `model_engine._select` can declare a gap to be noise only
    because it has five folds and the Nadeau-Bengio correction. So the verdict
    is "beats it" or "does not beat it", and "does not" covers equal.
    """
    if champion is None:
        # TWO CAUSES, and this sentence must not pick one. `train()` calls this
        # with no champion because no sklearn tournament ran in that call at
        # all; `champion_from_report` returns None because one ran and selected
        # nothing. Asserting "the tournament selected nothing" covered only the
        # second and was simply false in the first.
        return {"verdict": "NO_CHAMPION", "sentence": (
            "no sklearn champion was supplied, so there is nothing to compare against. "
            "Either no supervised tournament has been run on this file, or one ran and "
            "selected nothing -- no candidate separated itself from the trivial baseline by "
            "more than its corrected standard error. Train the supervised_tabular family on "
            "this file and pass its champion to rank the two; until then judge this model "
            "against the trivial baseline, not against a champion that may not exist.")}
    if value is None:
        return {"verdict": "UNCOMPARABLE", "sentence": (
            f"no held-out score was computed for the {architecture}, so it cannot be "
            f"compared with {champion['name']}. See notScoreableReason.")}
    if champion.get("metricKey") != metric_key:
        return {"verdict": "UNCOMPARABLE", "sentence": (
            f"the {architecture} was scored on {metric_key} and {champion['name']} on "
            f"{champion.get('metricKey')}. Two different metrics are not a comparison. "
            "Score both on the same metric before ranking them.")}
    if metric_key not in _HIGHER_IS_BETTER:
        return {"verdict": "UNCOMPARABLE", "sentence": (
            f"{metric_key} has no declared direction here, so which of the two numbers is "
            "better is not something this code knows. Add it to _HIGHER_IS_BETTER with its "
            "polarity, or compare them by hand.")}
    gap = value - float(champion["value"])
    beats = gap > 0
    caveat = ""
    if champion.get("split") != "held_out":
        caveat = (
            f" These two numbers come from DIFFERENT splits — the {architecture} from one "
            f"held-out split, {champion['name']} from {champion.get('folds')} folds of "
            f"{champion.get('splitter')} — so the gap is indicative, not a like-for-like "
            "test. Score the champion on this same split to settle it.")
    return {
        "verdict": "BEATS_CHAMPION" if beats else "DOES_NOT_BEAT_CHAMPION",
        "gap": round(gap, 6),
        "championName": champion["name"],
        "championValue": champion["value"],
        "sentence": (
            f"the {architecture} scored {metric_key}={value:.4f} on its held-out split "
            f"against {champion['name']}'s {float(champion['value']):.4f}"
            + (f" (gap +{gap:.4f}, in the deep model's favour)." if beats else
               f" (gap {gap:.4f}). The deep model DOES NOT beat the existing champion — "
               "keep the champion. On tabular data a gradient-boosted tree usually wins, "
               "and this run is not evidence to the contrary.") + caveat
        ),
    }


# ---------------------------------------------------------------------------
# The contract
# ---------------------------------------------------------------------------
def _contract(report: dict[str, Any], *, score: dict[str, Any], holdout: dict[str, Any],
              output_shape: dict[str, Any], splitter: str) -> dict[str, Any]:
    """Every `model_contract.CONTRACT_FIELDS` key, for a torch fit.

    The same contract a Ridge regression fills, which is the whole rule: a
    neural network is held to the standard the contract work was built to
    enforce, not to a looser one because it is harder to measure.

    Two fields differ in a way worth naming:

    * ``sklearnVersion`` is None, never an unknown-dict. It is one of
      `model_contract.SCALAR_FIELDS`, whose readers stringify it -- an absence
      dict there renders `[object Object]` on the /models page and pushes
      `{'status': 'unknown', ...}` into LLM prompt text. The torch version is
      recorded next to it under `torchVersion`, which `api/models.py` already
      allow-lists for exactly this row: a row carrying `sklearnVersion: None`
      and no runtime at all cannot be told apart from one where no torch was
      involved, and an artefact that does not say which runtime fitted it
      cannot be reproduced.
    * ``scoreable`` is False with a deep-specific reason rather than
      `model_contract.scoreability`'s, which would say the candidate "was
      cross-validated and discarded, and only the selected champion is refit".
      That sentence describes the sklearn tournament and is simply untrue here.
    """
    task = report["task"]
    row: dict[str, Any] = {
        "task": task,
        "targetColumn": report.get("target"),
        "featureOrder": list(report["numeric_features"]) + list(report["categorical_features"]),
        "numericFeatures": list(report["numeric_features"]),
        "categoricalFeatures": list(report["categorical_features"]),
        "classEncoding": report.get("class_encoding") or model_contract.not_applicable(
            f"a {task} fit has no class labels to encode"),
        "outputShape": output_shape,
        "classBalance": model_contract.class_balance_record(report),
        "score": score,
        "holdout": holdout,
        "leakageScreen": model_contract.leakage_record(report),
        "sklearnVersion": None,
        "torchVersion": report["torchVersion"],
        "seed": report["seed"],
        "splitter": splitter,
        "scoreable": False,
        "notScoreableReason": (
            "deep models are not persisted yet: this run reports its measurements, and no "
            "artefact was written, so there is nothing to load and score a new file with. "
            "Use model_train's sklearn champion (model_score) to score a file, or re-run "
            "this architecture once deep persistence lands."
        ),
    }
    return row


def _output_shape(task: str, *, n_outputs: int, labels: Optional[list[Any]],
                  probe: np.ndarray) -> dict[str, Any]:
    """What a prediction looks like, MEASURED on a real forward pass.

    `probe` is the model's own output on held-out rows, so the dtype is read
    rather than assumed -- the same rule `model_engine._output_shape` follows
    when it calls `predict` instead of guessing from the estimator's class.
    """
    classification = task in model_contract.CLASSIFICATION_TASKS
    return {
        "task": task,
        "predictionDtype": str(np.asarray(probe).dtype),
        "labelOrder": labels if classification else model_contract.not_applicable(
            f"a {task} fit returns values, not labels"),
        # A softmax over the output layer is always available for a classifier
        # here because the loss IS cross-entropy over those logits -- unlike a
        # hinge-loss sklearn estimator, which exposes no predict_proba at all.
        "probabilities": classification,
        "probabilityColumns": n_outputs if classification else None,
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def train_deep(
    architecture: str,
    dataset_path: str | Path,
    *,
    target: Optional[str] = None,
    constraints: Optional[dict[str, Any]] = None,
    overrides: Optional[dict[str, Any]] = None,
    champion: Optional[dict[str, Any]] = None,
    seed: int = _SEED,
    row_cap: Optional[int] = None,
) -> dict[str, Any]:
    """Fit one deep architecture and report what actually happened.

    `champion` is a `champion_from_report` record, or None. Passing it is what
    makes the result readable: a deep score alone cannot tell a user whether
    they gained anything, and "we have a neural network" is not an improvement.
    """
    spec = deep_catalogue.get(architecture)
    constraints = constraints or {}
    max_ram_mb = float(constraints.get("maxRamMb", 1024) or 1024)
    time_budget = float(constraints.get("maxTimeMin", 10) or 10) * 60.0
    cap = int(row_cap or constraints.get("maxTrainRows", _DEFAULT_ROW_CAP) or _DEFAULT_ROW_CAP)

    report: dict[str, Any] = {
        "architecture": spec.key,
        "architectureName": spec.name,
        "shapes": list(spec.shapes),
        "supervision": spec.supervision,
        "status": "error",
        "reason": None,
        "seed": seed,
        "torchVersion": torch.__version__,
        "device": DEVICE,
        "threads": torch.get_num_threads(),
        "caveats": [],
        "config": None,
        "feasibility": None,
        "training": None,
        "contract": None,
        "championComparison": None,
    }

    # SEEDED HERE, before anything builds a module: `nn.Linear` draws its
    # initial weights at construction, so seeding after the build would leave
    # the initialisation -- the thing that most changes where a net lands --
    # outside the reproducible part of the run.
    torch.manual_seed(seed)

    path = Path(dataset_path)
    try:
        frame = _read_frame(path, cap)
    except Exception as exc:
        # The EXCEPTION TEXT IS NOT INTERPOLATED, and `path.name` is not enough
        # on its own to stop the leak: FileNotFoundError, PermissionError and
        # UnicodeDecodeError all carry the ABSOLUTE host path inside their own
        # message, and `api.projects.redact_source` does not strip it out of a
        # sentence. This reason reaches the model and the UI verbatim, so it
        # carries the exception's TYPE (which is what says what went wrong) and
        # the file's name, and nothing that came out of the host filesystem.
        report["reason"] = (
            f"could not read {path.name}: {type(exc).__name__}. Check the file is still "
            "there, is readable, and is a .csv, .json, .jsonl or .parquet this engine can "
            "open; profile the dataset to see what the workspace actually holds."
        )
        return report
    if frame.empty:
        report["reason"] = f"{path.name} has no rows to train on"
        return report
    if len(frame) >= cap:
        # `model_engine._load` makes exactly this comparison and appends exactly
        # this caveat; the omission here meant a 250k-row file trained on rows
        # 1-100,000 and said nothing, while `_holdout_record` went on claiming
        # the score came from "the last N rows". For a SEQUENCE architecture the
        # discarded tail is the most recent data -- the very window a held-out
        # split is meant to stand for.
        report["caveats"].append(
            f"trained on the first {len(frame):,} rows only (row cap {cap:,}); this is a "
            "head sample, not a random sample, so an ordered file biases it"
            + (". The rows dropped are the LAST rows in the file, which for this "
               "architecture is the most recent history and the part the held-out split "
               "is meant to represent" if spec.requires_order else ""))

    # ONE detector for "are these rows ordered", always consulted -- not only
    # for the architectures that require an order. A tabular model on an ordered
    # file needs a time-ordered SPLIT for the same reason the sklearn tournament
    # switches to TimeSeriesSplit: a shuffled split there lets the fit read rows
    # from after the ones it is scored on.
    nature = dataset_nature.describe(path)
    report["ordering"] = {
        "verdict": nature.ordering,
        "column": nature.order_column,
        "reason": nature.order_reason,
        "clean": nature.order_complete,
        "cleanReason": nature.order_completeness_reason,
    }
    if spec.requires_order and not nature.is_temporal:
        report["status"] = "refused"
        report["reason"] = (
            f"{spec.name} is a {'/'.join(spec.shapes)} architecture and these rows are "
            f"{nature.ordering.upper()} — dataset_nature says: {nature.order_reason}. "
            "Fitting a sequence model to rows with no clock produces a real-looking score "
            "that describes the FILE'S SORT ORDER, not the data. Use a tabular architecture "
            f"({', '.join(a.key for a in deep_catalogue.for_shape(deep_catalogue.TABULAR))}), "
            "or supply a dataset with a time/order column."
        )
        return report
    if spec.requires_order and nature.order_complete is False:
        report["caveats"].append(
            f"the ordering is not clean: {nature.order_completeness_reason}. Windows are cut "
            "by ROW POSITION, so gaps in the axis become gaps inside a window without "
            "anything marking them.")

    # --- target and task ------------------------------------------------
    if spec.supervision == deep_catalogue.UNSUPERVISED:
        task, task_reason = deep_catalogue.RECONSTRUCTION, (
            "unsupervised: no target column; the objective is rebuilding the input")
        target = None
    else:
        if not target:
            report["reason"] = (
                f"{spec.name} is supervised and no target column was named. Pass `target`, "
                "or use the autoencoder, which needs none.")
            return report
        if target not in frame.columns:
            report["reason"] = (
                f"target {target!r} is not a column in {path.name}; have "
                f"{list(frame.columns)}")
            return report
        before = len(frame)
        frame = frame[frame[target].notna()].reset_index(drop=True)
        if before != len(frame):
            report["caveats"].append(
                f"dropped {before - len(frame):,} row(s) with a missing target")
        if frame.empty:
            report["reason"] = f"every row has a missing {target!r}"
            return report
        try:
            task, task_reason = _infer_task(frame[target])
        except Exception as exc:
            report["reason"] = str(exc)
            return report
        if task not in spec.tasks:
            report["status"] = "refused"
            report["reason"] = (
                f"{spec.name} handles {', '.join(spec.tasks)}; this target is a {task} "
                f"target ({task_reason}). Choose an architecture that declares this task.")
            return report
    report["task"] = task
    report["task_reason"] = task_reason
    report["target"] = target

    # --- features -------------------------------------------------------
    order_col = nature.order_column if nature.is_temporal else None
    numeric, categorical, dropped = _split_columns(frame, target or "", order_col)
    if not numeric and not categorical:
        report["reason"] = (
            "no usable feature columns after dropping constants, identifiers and time axes: "
            + "; ".join(f"{k} ({v})" for k, v in dropped.items()))
        return report
    report.update(numeric_features=numeric, categorical_features=categorical,
                  dropped_columns=dropped)
    # `dataset_nature` already ran verification_engine.screen_leakage over this
    # file; its verdict is read, not re-derived. A second opinion on "does this
    # column restate the target" is two answers that drift.
    report["leakage_screen"] = nature.leakage

    if nature.is_temporal:
        key = order_key(frame[nature.order_column])
        readable = key.notna()
        if int((~readable).sum()):
            report["caveats"].append(
                f"dropped {int((~readable).sum()):,} row(s) with no readable value in "
                f"'{nature.order_column}': argsort places every one of them at the END, "
                "i.e. inside the held-out split")
            frame = frame[readable].reset_index(drop=True)
            key = key[readable].reset_index(drop=True)
        frame = frame.iloc[np.asarray(key.argsort(kind="mergesort"))].reset_index(drop=True)
        report["n_rows"] = len(frame)
        # The proportions are filled in AFTER the split, from what it actually
        # produced -- see `_split_shares`.
        splitter_head = f"time-ordered holdout by '{nature.order_column}' ("
        splitter_tail = ", train first, test last)"
    else:
        report["n_rows"] = len(frame)
        splitter_head = f"random holdout (seed {seed}, "
        splitter_tail = ")"
        if not nature.was_read:
            report["caveats"].append(
                f"the ordering could not be read ({nature.order_reason}), so the split is "
                "RANDOM. If these rows are in fact ordered, that split lets the fit see "
                "rows from after the ones it is scored on.")

    # --- target encoding -------------------------------------------------
    class_encoding: Optional[dict[str, int]] = None
    class_counts: dict[str, int] = {}
    y_scale: Optional[tuple[float, float]] = None
    if task in model_contract.CLASSIFICATION_TASKS:
        counts = frame[target].value_counts()
        class_counts = {str(k): int(v) for k, v in counts.items()}
        # Same mapping rule as model_engine: classes ordered by descending
        # count, so the minority class is the high index. Two different
        # encodings of one file would make the two engines' label orders
        # disagree on the /models page.
        labels_by_size = [k for k, _ in sorted(class_counts.items(), key=lambda kv: -kv[1])]
        class_encoding = {label: idx for idx, label in enumerate(labels_by_size)}
        y_all = frame[target].astype(str).map(class_encoding).to_numpy(dtype=np.int64)
        n_outputs = len(class_encoding)
        if min(class_counts.values()) < 3:
            report["status"] = "refused"
            report["reason"] = (
                f"the rarest class has {min(class_counts.values())} row(s); a "
                "train/validation/test split needs at least one of each in each split. "
                "Collect more of that class, or merge it into another.")
            return report
    elif task == "regression":
        y_all = frame[target].to_numpy(dtype=np.float32)
        n_outputs = 1
    else:
        y_all = None  # the autoencoder's target IS its input, built after scaling
        n_outputs = 0
    report["class_balance"] = class_counts
    report["class_encoding"] = class_encoding

    # --- split, then fit the preprocessing on TRAIN ONLY ------------------
    stratify = y_all if task in model_contract.CLASSIFICATION_TASKS else None
    tr, va, te = _split_indices(len(frame), ordered=nature.is_temporal,
                               stratify=stratify, seed=seed)
    if min(len(tr), len(va), len(te)) < 2:
        report["reason"] = (
            f"{len(frame)} rows split {SPLIT_FRACTIONS} leaves "
            f"{len(tr)}/{len(va)}/{len(te)} rows; every split needs at least 2. Train on "
            "more rows.")
        return report
    splitter = splitter_head + _split_shares(tr, va, te) + splitter_tail

    prep = _preprocessor(numeric, categorical)
    features = frame[numeric + categorical]
    # Fitted on the training rows alone. Fitting the imputer and the scaler on
    # the whole file is the textbook leak: the test split's mean would be inside
    # the numbers the model trained on.
    matrix_train = prep.fit_transform(features.iloc[tr]).astype(np.float32)
    matrix_val = prep.transform(features.iloc[va]).astype(np.float32)
    matrix_test = prep.transform(features.iloc[te]).astype(np.float32)
    n_features = matrix_train.shape[1]

    cfg = {**spec.defaults, **(overrides or {})}
    if spec.key == "autoencoder":
        n_outputs = n_features
        if int(cfg["latent"]) >= n_features:
            cfg["latent"] = max(1, n_features - 1)
            report["caveats"].append(
                f"latent width lowered to {cfg['latent']}: a bottleneck at least as wide as "
                f"its {n_features} inputs can learn the identity, and then every row "
                "reconstructs perfectly — including the anomalies the error is meant to find")

    # --- sequence windows -------------------------------------------------
    is_sequence = deep_catalogue.SEQUENCE in spec.shapes
    if is_sequence:
        window = int(cfg["window"])
        smallest = min(len(tr), len(va), len(te))
        if smallest < window + 1:
            report["status"] = "not_feasible"
            report["reason"] = (
                f"a window of {window} rows needs at least {window + 1} rows in every "
                f"split, and the smallest here has {smallest}. Lower `window`, or train on "
                "more rows.")
            return report
        x_tr, y_tr = _windows(matrix_train, y_all[tr], window)
        x_va, y_va = _windows(matrix_val, y_all[va], window)
        x_te, y_te = _windows(matrix_test, y_all[te], window)
        report["caveats"].append(
            f"windows are cut WITHIN each split, so none spans a split boundary; "
            f"{3 * (window - 1)} windows are lost at the two boundaries as a result")
    else:
        x_tr, x_va, x_te = matrix_train, matrix_val, matrix_test
        if task == deep_catalogue.RECONSTRUCTION:
            # The target IS the (scaled) input, which is why it is built here
            # and not with the supervised targets: it does not exist until the
            # preprocessing has run.
            y_tr, y_va, y_te = matrix_train, matrix_val, matrix_test
        else:
            y_tr, y_va, y_te = y_all[tr], y_all[va], y_all[te]

    if task == "regression":
        # Standardised on the TRAINING rows only, and undone before scoring, so
        # R2 is reported in the target's own units. Without this a target in the
        # millions produces gradients that blow the first epoch up; with it
        # scaled on all rows, the test split's mean leaks into training.
        mean, std = float(np.mean(y_tr)), float(np.std(y_tr)) or 1.0
        y_scale = (mean, std)
        y_tr = (y_tr - mean) / std
        y_va = (y_va - mean) / std

    def _tensor(a: np.ndarray, *, integer: bool) -> torch.Tensor:
        return torch.from_numpy(np.ascontiguousarray(
            a.astype(np.int64 if integer else np.float32)))

    integer_targets = task in model_contract.CLASSIFICATION_TASKS
    t_x_tr, t_x_va, t_x_te = (_tensor(a, integer=False) for a in (x_tr, x_va, x_te))
    t_y_tr, t_y_va = (_tensor(a, integer=integer_targets) for a in (y_tr, y_va))
    if task == "regression":
        t_y_tr, t_y_va = t_y_tr.reshape(-1, 1), t_y_va.reshape(-1, 1)

    loss_fn: nn.Module = (nn.CrossEntropyLoss() if integer_targets else nn.MSELoss())
    try:
        model = spec.build(n_features, n_outputs, cfg)
    except ValueError as exc:
        report["reason"] = str(exc)
        return report
    report["config"] = dict(cfg)
    report["parameters"] = sum(p.numel() for p in model.parameters())

    # --- feasibility, BEFORE the real run ---------------------------------
    # ONE BATCH, the configured one -- not a fixed 256 rows. The pilot must do
    # the same unit of work a real step does, or the extrapolation is counting
    # the wrong thing (see `_feasibility`).
    pilot_rows = max(1, min(int(cfg["batch"]), len(t_x_tr)))
    data_mb = float(sum(a.nbytes for a in (x_tr, x_va, x_te))) / (1024 * 1024)
    feasibility = _feasibility(
        model, (t_x_tr[:pilot_rows], t_y_tr[:pilot_rows]), loss_fn,
        n_train_rows=len(t_x_tr), max_epochs=int(cfg["max_epochs"]),
        batch=int(cfg["batch"]), data_mb=data_mb,
        max_ram_mb=max_ram_mb, time_budget_sec=time_budget, lr=float(cfg["lr"]),
    )
    report["feasibility"] = feasibility
    if not feasibility["feasible"]:
        report["status"] = "not_feasible"
        report["reason"] = feasibility["reason"]
        return report

    # The pilot moved the weights, so the run starts from a fresh, re-seeded
    # build. Training on top of two pilot steps would make the run depend on a
    # measurement, which is not something a seed can reproduce.
    torch.manual_seed(seed)
    model = spec.build(n_features, n_outputs, cfg)

    training = _fit(model, (t_x_tr, t_y_tr), (t_x_va, t_y_va), loss_fn=loss_fn, cfg=cfg,
                    deadline=time.perf_counter() + time_budget, max_ram_mb=max_ram_mb,
                    seed=seed)
    report["training"] = training

    metric_key, metric_human, value, no_score, extras = _score(
        task, model, t_x_te, y_te, n_classes=max(n_outputs, 2), y_scale=y_scale)
    if task == deep_catalogue.RECONSTRUCTION:
        per_row = extras["perRowError"]
        train_errors = ((_predict(model, t_x_tr) - y_tr) ** 2).mean(axis=1)
        threshold = float(np.quantile(train_errors, 0.99))
        report["anomalyScore"] = {
            "basis": "per-row mean squared reconstruction error",
            "thresholdSource": "the 99th percentile of the TRAINING rows' error",
            "threshold": round(threshold, 6),
            "heldOutRowsOverThreshold": int((per_row > threshold).sum()),
            "heldOutRows": int(len(per_row)),
            # Deliberately NOT an accuracy: nothing here labelled a row as
            # anomalous, so there is nothing to be right or wrong about. A
            # percentage called "accuracy" on an unsupervised fit is a
            # fabricated number, which is the defect this whole engine is against.
            "note": ("these are rows the model rebuilds worst, not rows known to be "
                     "anomalous — no label says which rows are anomalies, so no accuracy "
                     "can be computed and none is reported"),
        }
    report["metric_key"] = metric_key
    report["metric_name"] = f"{metric_human} (held-out split)"

    score = _held_out_score(metric=report["metric_name"], value=value, reason=no_score,
                            splitter=splitter, rows=len(x_te))
    holdout = _holdout_record(splitter=splitter, rows=len(x_te),
                              order_column=nature.order_column if nature.is_temporal else None)
    labels = (None if class_encoding is None
              else [label for label, _ in sorted(class_encoding.items(), key=lambda kv: kv[1])])
    report["contract"] = _contract(
        report, score=score, holdout=holdout, splitter=splitter,
        output_shape=_output_shape(task, n_outputs=n_outputs, labels=labels,
                                   probe=_predict(model, t_x_te[:5])),
    )
    report["championComparison"] = compare_to_champion(
        metric_key=metric_key, value=value, architecture=spec.name, champion=champion)
    report["status"] = "stopped" if training["crossedCeiling"] else "ok"
    if training["crossedCeiling"]:
        report["reason"] = training["stoppedReason"]
    return report


# ---------------------------------------------------------------------------
# The family entry point -- the contract `capabilities._train_in_family` quotes
# ---------------------------------------------------------------------------
#: What each family can fit, READ OFF the catalogue that actually fits it.
#: `capabilities._architectures` imports this by name (`_FAMILY_ARCHITECTURES`)
#: and `capabilities._unavailable` declines the family outright when it is
#: missing -- which is exactly what happened while this module exposed only
#: `train_deep`: both deep families were declined on every file in the product,
#: with the reason "exposes no train() to run".
#:
#: The SHAPE is the key fact and it comes from `deep_catalogue.for_shape`, never
#: from a hand-written list here: an architecture added to the catalogue joins
#: its family automatically, and one deleted stops being advertised. The two
#: family ids are the only thing retyped, because `capabilities._CATALOGUE`
#: owns them and importing it here would be a cycle --
#: `test_every_deep_family_in_the_capability_catalogue_is_answered_here` fails
#: mechanically if the two lists ever disagree.
ARCHITECTURES: dict[str, tuple[str, ...]] = {
    "deep_tabular": tuple(a.key for a in deep_catalogue.for_shape(deep_catalogue.TABULAR)),
    "deep_sequence": tuple(a.key for a in deep_catalogue.for_shape(deep_catalogue.SEQUENCE)),
}

#: Nothing is written to disk, said once and quoted by both the run report and
#: the caller's `artifactNote`. `_contract` says the same thing to a reader of
#: one row; this says it to a reader of the run.
_NO_ARTIFACT = (
    "no artefact was written: deep models are not persisted yet, so these rows report what "
    "was measured and nothing here can score a new file. Use the supervised_tabular "
    "champion (model_score) for that."
)

#: `train_deep` statuses that produced a real contract row, and the
#: `ModelExperiment.status` each becomes. A run that never reached a contract
#: has no measurements to project, so it stays in the report with its reason
#: rather than becoming a row of empty fields -- the same choice
#: `ModelEngine._project_experiments` makes for a crashed candidate.
_ROW_STATUS = {"ok": "FEASIBLE", "stopped": "TIMEOUT"}


def _experiment_row(run: dict[str, Any], *, model_id: str, family: str,
                    selected: bool) -> dict[str, Any]:
    """One `train_deep` report as a model row, in the shape `store.save_models` writes.

    The contract half is `_contract`'s row verbatim -- it is already every
    `model_contract.CONTRACT_FIELDS` key, measured on this run -- so nothing is
    re-derived here. What is added is the per-family facts `app/api/models.py`
    allow-lists for a torch row (`family`, `torchVersion`, `stoppedEpoch`) and
    nothing else: a key that file has not decided about is dropped silently at
    the boundary, so the names below are read off the blocks that own them
    rather than spelled again at this call site.
    """
    training = run["training"] or {}
    epochs = training.get("epochs") or []
    feasibility = run.get("feasibility") or {}
    score = run["contract"]["score"]["value"]
    measured = isinstance(score, (int, float))
    status = _ROW_STATUS[run["status"]]
    if selected:
        status = "BEST_FEASIBLE"
    elif run["status"] == "stopped" and "MB ceiling" in (run.get("reason") or ""):
        status = "EXCEEDED_RAM"
    exp = ModelExperiment(
        id=model_id,
        name=run["architectureName"],
        algorithm=run["architecture"],
        featuresUsed=len(run["contract"]["featureOrder"]),
        estimatedRamMb=int(round(feasibility.get("estimatedRamMb") or 0)),
        # The MEASURED peak across the epochs that ran. `_fit` records it per
        # epoch against a baseline taken before the first one, so it is process
        # growth on the same scale the ceiling is stated in.
        actualRamMb=int(round(max((e["peakRssMb"] for e in epochs), default=0.0))),
        estimatedTimeSec=int(round(feasibility.get("estimatedTimeSec") or 0)),
        actualTimeSec=int(round(epochs[-1]["seconds"] if epochs else 0.0)),
        metricName=run["metric_name"],
        # None, never 0.0: `_held_out_score` puts an absence dict on the
        # contract when no score could be computed, and a zero here would be
        # indistinguishable from a measured zero (D2 <= 0 is a real outcome).
        metricScore=round(float(score), 6) if measured else None,
        isFeasible=run["status"] == "ok",
        rejectionReason=run.get("reason") if measured else (
            f"NO SCORE COMPUTED. {score.get('reason')}"),
        status=status,
    )
    return {
        **exp.model_dump(),
        **run["contract"],
        "family": family,
        "stoppedEpoch": training.get("stoppedEpoch"),
    }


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
    """Fit this family's architectures and return rows in the supervised row shape.

    The signature is `capabilities._FAMILY_SIGNATURE` verbatim -- a contract
    between two files that are owned separately, so it is matched here rather
    than improved on. `artifact_dir` is accepted and NOT USED: nothing is
    persisted (see `_NO_ARTIFACT`), and taking the argument while writing
    nothing is the honest version of "not yet" -- the alternative is a `.pt`
    nothing can load, which would read as a scoreable model on /models.

    EVERY architecture in the family is fitted, not one chosen here, for the
    reason `deep_catalogue` exists: which of an LSTM, a GRU and a transformer
    suits a file is not knowable before measuring, and picking one silently
    would be this codebase's recurring defect in a new place. The wall clock is
    divided between them and each one's own MEASURED pilot refuses its slice
    before spending it -- so a family that does not fit the budget reports which
    architectures were refused and why, instead of one that ran and four that
    vanished.

    `nature` is accepted and deliberately not read: `train_deep` asks
    `dataset_nature.describe` itself (cached on the file's sha256, so it is the
    same answer at no extra cost), and threading a second copy of that verdict
    through here is how two answers to "does this file have a clock" begin.
    """
    prefix = run_id or f"drun-{uuid.uuid4().hex[:8]}"
    ladder = ARCHITECTURES.get(family)
    report: dict[str, Any] = {
        "error": None,
        "family": family,
        "architectures": list(ladder or ()),
        "torch_version": torch.__version__,
        "device": DEVICE,
        "seed": _SEED,
        "target": target,
        "artifact": None,
        "artifact_note": _NO_ARTIFACT,
        # Every attempt, in the words `train_deep` used. A refusal is a result:
        # "the transformer was not considered" and "the transformer was refused
        # because these rows carry no clock" are different facts, and only the
        # second one can be acted on.
        "runs": [],
        "selected": None,
        "selection_reason": None,
    }
    if not ladder:
        report["error"] = (
            f"unknown model family {family!r}. This module fits "
            f"{', '.join(sorted(ARCHITECTURES))}."
        )
        return {"error": report["error"], "models": [], "report": report, "artifact": None}

    budget_sec = float(max_time_min or 5) * 60.0
    # The same rule the sklearn tournament and the unsupervised ladder apply: no
    # single candidate may eat the whole budget. Divided by the ladder length
    # rather than by a flat ten, because a five-architecture ladder given a
    # tenth each would leave half the budget unspendable.
    per_candidate = max(5.0, budget_sec / len(ladder))
    row_cap = int((profile or {}).get("maxTrainRows") or _DEFAULT_ROW_CAP)
    spent = 0.0

    for key in ladder:
        slice_sec = min(per_candidate, budget_sec - spent)
        if slice_sec <= 0:
            report["runs"].append({
                "architecture": key,
                "architectureName": deep_catalogue.get(key).name,
                "status": "not_feasible",
                "reason": (
                    f"not run: the {budget_sec:.0f}s budget was already spent by the "
                    "architectures above it. Raise max_time_min to reach this one."),
            })
            continue
        run = train_deep(
            key, dataset_path, target=target,
            constraints={"maxRamMb": max_ram_mb, "maxTimeMin": slice_sec / 60.0,
                         "maxTrainRows": row_cap},
        )
        epochs = (run.get("training") or {}).get("epochs") or []
        spent += float(epochs[-1]["seconds"]) if epochs else 0.0
        report["runs"].append(run)

    fitted = [r for r in report["runs"] if r.get("status") in _ROW_STATUS]
    scored = [r for r in fitted if isinstance(r["contract"]["score"]["value"], (int, float))]
    # SELECTED ONLY WHEN THE NUMBERS ARE COMPARABLE. `deep_tabular` fits an MLP
    # scored on r2/d2 and an autoencoder scored on reconstruction error; calling
    # one of those "best" would rank two different metrics, which
    # `compare_to_champion` refuses to do for exactly the same reason. No
    # selection is a real answer and it says so, rather than a BEST_FEASIBLE
    # badge that means "first in the list".
    metrics = {r["metric_key"] for r in scored}
    best: Optional[dict[str, Any]] = None
    if len(metrics) == 1 and metrics <= set(_HIGHER_IS_BETTER):
        best = max(scored, key=lambda r: r["contract"]["score"]["value"])
        report["selected"] = best["architecture"]
        report["selection_reason"] = (
            f"highest {best['metric_key']} on its own held-out split, of the "
            f"{len(scored)} architecture(s) that produced one")
    elif len(metrics) > 1:
        report["selection_reason"] = (
            "no architecture is marked best: these runs were scored on "
            f"{', '.join(sorted(metrics))}, and two different metrics are not a comparison. "
            "Read each run against its own baseline.")
    elif scored:
        report["selection_reason"] = (
            f"no architecture is marked best: {', '.join(sorted(metrics))} has no declared "
            "direction here (see _HIGHER_IS_BETTER), so which of two numbers is better is "
            "not something this code knows.")
    else:
        report["selection_reason"] = (
            "no architecture produced a held-out score, so there is nothing to select "
            "between; each run below says why.")

    rows = [
        _experiment_row(run, model_id=f"{prefix}-exp-{i + 1:02d}", family=family,
                        selected=run is best)
        for i, run in enumerate(fitted)
    ]
    if not rows:
        # Nothing was fitted at all. An empty `models` list with no error would
        # present as "trained successfully, zero models", which is the shape of
        # absence this codebase keeps paying for.
        report["error"] = (
            f"no {family} architecture could be fitted on this file: "
            + "; ".join(f"{r.get('architecture')} -- {r.get('reason')}"
                        for r in report["runs"])
        )
        return {"error": report["error"], "models": [], "report": report, "artifact": None}
    return {
        "error": None,
        "models": rows,
        "report": report,
        "artifact": None,
        "artifactNote": _NO_ARTIFACT,
    }
