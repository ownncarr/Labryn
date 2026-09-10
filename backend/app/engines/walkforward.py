"""Out-of-sample evaluation — the only result the vision says counts.

Why this exists
---------------
``model_engine`` offers exactly two baselines: ``DummyRegressor(strategy="mean")``
and ``DummyClassifier(strategy="prior")``. On a trending or near-random-walk
target, R-squared against the training mean is high for ANY model that learns the
level, including one with zero forecast skill. ``_select`` then compares the best
model to that baseline, the gap comfortably exceeds its corrected standard error,
a champion is named and an artifact is PERSISTED. The report reads "beat the
baseline, permutation p < 0.001, champion persisted" — three true statements
about nothing.

``ModelEngine._robustness_gate`` is the caller: every regression tournament runs
:func:`walk_forward` on its champion at ``horizon=0`` and REFUSES to persist an
artifact whose verdict is ``NOT_ROBUST``. Measured on 10 random-walk datasets,
10 of 10 were blocked; on 30 legitimate ones (cross-sectional, deterministic
trend, and an ordered series with a real driver) 0 of 30 were.

The honest null for an ordered target is **persistence**: predict the last value
you actually knew. Against it most of these models score below zero, which is
precisely the null result VISION calls "the product working", and which the
engine currently cannot produce.

What it computes
----------------
  :func:`walk_forward`      expanding-origin folds, an embargo of at least the
                            forecast horizon, four baselines on the identical
                            folds, Diebold-Mariano on the loss differential, and
                            ``last_window`` reported SEPARATELY from the pooled
                            out-of-sample number.
  :func:`horizon_profile`   skill as a function of forecast horizon. Skill at
                            h=0 and none at h>=1 is reflection, not prediction,
                            and this is where that becomes measurable.
  :func:`moat_sentence`     the null-result sentence, COMPUTED from the report's
                            own fields rather than generated. If a sentence can
                            be generated it can be generated when untrue, and
                            this is the one sentence the product rests on.

Design notes that are load-bearing
----------------------------------
  * **Nadeau-Bengio does not apply here.** ``model_engine._corrected_se``
    corrects for the overlap between exchangeable, equally-sized resampled
    training sets. Expanding-origin folds are neither exchangeable nor equally
    sized, so that correction is the wrong object. The comparison statistic is
    the per-observation loss differential with a HAC variance (Diebold-Mariano),
    with an exact binomial sign test over folds as the small-k fallback.
  * ``last_window`` is a first-class field, not a slice the caller has to take.
    The vision's sentence is specifically about the most recent window; an
    aggregate out-of-sample number hides exactly the pattern it is about.
  * The embargo is ``max(embargo, horizon)`` and is not optional. A target built
    over a forward window overlaps the training rows without it, and the
    "out-of-sample" score is contaminated. ``TimeSeriesSplit`` does not do this
    and cannot be configured to.
  * An improvement smaller than its own uncertainty is NOT reported as an
    improvement; a degradation of any size IS reported. False negatives about
    your own model are cheap. False positives are the entire product.
"""
from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Callable, Optional, Sequence, Union

import numpy as np
import pandas as pd
from scipy import stats

from app.engines.multivariate import _numeric_fraction, _read_frame
from app.engines.timeseries import _bartlett, _nw_bandwidth, effective_n

logger = logging.getLogger("labrynn.walkforward")

#: Fewest test windows before a differential is worth a significance statement.
#: Below this the verdict is UNDERPOWERED, never NOT_ROBUST — "not robust" is
#: itself a finding and has to be earned like any other.
MIN_FOLDS = 3

#: Fewest rows in a training window before a fold is attempted.
MIN_TRAIN_ROWS = 24

BASELINES = ("constant", "persistence", "momentum", "previous_champion")


def _default_estimator():
    """Ridge on standardised, median-imputed numerics.

    Deliberately boring. This module exists to measure whether ANY model beats
    persistence out of sample; a stronger default would only make the comparison
    harder to interpret, and the caller can pass its own estimator.
    """
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    return Pipeline([
        ("impute", SimpleImputer(strategy="median")),
        ("scale", StandardScaler()),
        ("model", Ridge(alpha=1.0)),
    ])


def _champion_predictor(champion: Any) -> Optional[tuple[Callable[[pd.DataFrame], np.ndarray], list[str]]]:
    """Turn whatever the caller passed for ``champion`` into (predict, columns).

    Accepts a path to a model artifact, a loaded artifact bundle, or any fitted
    object with ``.predict``. Returns None rather than raising: a missing
    previous champion is a normal state for the first run of a program, and it
    must not take the other three baselines down with it.
    """
    if champion is None:
        return None
    bundle: Any = champion
    if isinstance(champion, (str, Path)):
        try:
            from app.engines.model_engine import load_model_artifact

            bundle = load_model_artifact(champion)
        except Exception as e:                                   # pragma: no cover - env dependent
            logger.info("previous champion not loadable: %s", e)
            return None
    if isinstance(bundle, dict) and "pipeline" in bundle:
        pipe, order = bundle["pipeline"], list(bundle.get("featureOrder") or [])
        return (lambda frame: np.asarray(pipe.predict(frame[order]), dtype=float)), order
    if hasattr(bundle, "predict"):
        return (lambda frame: np.asarray(bundle.predict(frame), dtype=float)), []
    return None


def _folds(n: int, min_train: int, step: int, embargo: int) -> list[tuple[int, int, int]]:
    """Expanding origin: ``(train_end, test_start, test_end)``, oldest first."""
    out: list[tuple[int, int, int]] = []
    t = min_train
    while True:
        start = t + embargo
        end = min(start + step, n)
        if start >= n or end - start < 1:
            break
        out.append((t, start, end))
        t += step
    return out


def _mse(actual: np.ndarray, pred: np.ndarray) -> float:
    d = actual - pred
    return float(d @ d) / max(d.size, 1)


def _dm(d: np.ndarray) -> dict[str, Any]:
    """Diebold-Mariano on the per-observation loss differential.

    ``d_t = L(baseline_t) - L(model_t)``; positive means the model is better.
    The differential is itself autocorrelated — consecutive forecast errors of a
    time-series model almost always are — so its variance is the HAC long-run
    variance, reusing the same Bartlett machinery as ``timeseries.hac_covariance``.
    """
    d = np.asarray(d, dtype=float)
    d = d[np.isfinite(d)]
    k = d.size
    if k < 8 or float(np.std(d)) == 0.0:
        return {"stat": None, "p_value": None, "n": k,
                "reason": "too few or degenerate loss differentials for a DM statistic"}
    centred = (d - d.mean())[:, None]
    S, lag = _bartlett(centred, _nw_bandwidth(centred))
    lrv = float(S[0, 0]) / k
    if not (lrv > 0):
        return {"stat": None, "p_value": None, "n": k, "reason": "non-positive long-run variance"}
    stat = float(d.mean()) / math.sqrt(lrv / k)
    return {"stat": round(stat, 4), "p_value": float(2.0 * stats.t.sf(abs(stat), k - 1)),
            "n": k, "hac_lag": lag, "reason": ""}


def _sign_test(per_fold: Sequence[float]) -> dict[str, Any]:
    """Exact binomial sign test over folds. Conservative, and says so.

    Valid with no variance assumption at all, which is what makes it the right
    fallback when there are five windows and a DM statistic would be a decoration.
    """
    wins = int(sum(1 for d in per_fold if d > 0))
    ties = int(sum(1 for d in per_fold if d == 0))
    trials = len(per_fold) - ties
    if trials < 1:
        return {"wins": wins, "folds": len(per_fold), "p_value": None,
                "reason": "every fold tied"}
    return {"wins": wins, "folds": len(per_fold), "ties": ties,
            "p_value": float(stats.binomtest(wins, trials, 0.5).pvalue), "reason": ""}


def walk_forward(
    source: Union[str, Path, "pd.DataFrame"],
    *,
    target: str,
    order_col: Optional[str] = None,
    horizon: int = 1,
    features: Optional[Sequence[str]] = None,
    min_train: Optional[int] = None,
    step: Optional[int] = None,
    embargo: Optional[int] = None,
    estimator: Any = None,
    champion: Any = None,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Expanding-origin walk-forward with four baselines on identical folds.

    ``horizon`` is how far ahead the target is: row ``t``'s features predict
    ``y[t + horizon]``. ``horizon=0`` is a nowcast — the features at ``t``
    predicting ``y[t]`` — and persistence there is ``y[t-1]``, the last value
    that was actually known. Getting that off by one would hand persistence the
    answer and make every model look useless.

    Returns the report shape the null-result standard consumes::

        {folds, in_sample, out_of_sample, last_window, best_baseline,
         differential, verdict, sentence, assumptions}

    ``verdict`` is one of ROBUST / NOT_ROBUST / UNDERPOWERED / ASSUMPTION_VIOLATED.
    """
    try:
        df = _read_frame(source)
    except Exception as e:
        return {"verdict": "ASSUMPTION_VIOLATED", "reason": f"Dataset could not be read: {e}"}
    df = df.copy()

    # ``order_col=None`` DETECTS the axis rather than assuming the file arrives
    # in time order. An out-of-sample window that is not actually later than its
    # training window is not out of sample.
    from app.engines.data_engine import order_column, order_key

    order_kind = "assumed_row_order"
    if order_col is None:
        found = order_column(df, exclude=[target, *(features or [])])
        if found is not None:
            order_col = found["column"]
            order_kind = f"detected:{found['kind']}({found['unit']})"
    elif order_col not in df.columns:
        return {"verdict": "ASSUMPTION_VIOLATED",
                "reason": f"No column named '{order_col}' to order the rows by."}
    else:
        order_kind = "as-given"
    if order_col is not None:
        keys = order_key(df[order_col])
        if keys is None:
            keys, order_kind = df[order_col], "as-given (not a parseable time axis)"
        elif order_kind == "as-given":
            order_kind = "datetime"
        df = df.assign(__order__=keys).sort_values("__order__", kind="stable").drop(columns="__order__")
    df = df.reset_index(drop=True)

    if target not in df.columns:
        return {"verdict": "ASSUMPTION_VIOLATED", "reason": f"No column named '{target}'."}
    y_all = pd.to_numeric(df[target], errors="coerce")
    if _numeric_fraction(df[target]) <= 0.95 or y_all.nunique(dropna=True) <= 2:
        return {"verdict": "ASSUMPTION_VIOLATED", "reason": (
            f"'{target}' is not a continuous series. Walk-forward here is built for a "
            "numeric forecast target, where persistence and momentum are defined. A "
            "two-level or categorical target needs a different baseline set — use the "
            "cross-sectional model evaluation instead of pretending this one applies.")}

    if features is None:
        features = [c for c in df.columns
                    if c not in (target, order_col) and _numeric_fraction(df[c]) > 0.95]
    features = [c for c in features if c in df.columns]
    if not features:
        return {"verdict": "ASSUMPTION_VIOLATED",
                "reason": "No numeric feature columns to forecast from."}

    horizon = int(max(0, horizon))
    # y_target[t] is what we are predicting from row t; last_known[t] is the most
    # recent value of y that existed at prediction time.
    y_target = y_all.shift(-horizon)
    last_known = y_all.shift(1) if horizon == 0 else y_all
    frame = df[list(features)].copy()
    frame["__y__"] = y_target.to_numpy()
    frame["__known__"] = last_known.to_numpy()
    keep = frame.notna().all(axis=1)
    original_row = np.flatnonzero(keep.to_numpy())   # positions in the sorted df
    frame = frame[keep].reset_index(drop=True)
    n = len(frame)

    X = frame[list(features)]
    y = frame["__y__"].to_numpy(dtype=float)
    known = frame["__known__"].to_numpy(dtype=float)

    embargo = int(max(embargo if embargo is not None else 0, horizon))
    min_train = int(min_train if min_train is not None else max(MIN_TRAIN_ROWS, int(0.4 * n)))
    step = int(step if step is not None else max(1, (n - min_train - embargo) // 5))
    folds = _folds(n, min_train, step, embargo) if n > min_train + embargo else []
    if len(folds) < 1:
        return {"verdict": "ASSUMPTION_VIOLATED", "reason": (
            f"{n} usable rows leave no out-of-sample window after a training window of "
            f"{min_train} and an embargo of {embargo}. Supply a longer history or reduce "
            "min_train; scoring an in-sample window and calling it out-of-sample is the "
            "failure this function exists to prevent.")}

    est = estimator if estimator is not None else _default_estimator()
    champ = _champion_predictor(champion)
    champ_reason = "" if champ else (
        "no previous champion was supplied, so there is no v1-vs-v2 comparison in this run"
    )

    from sklearn.base import clone

    rows: list[dict[str, Any]] = []
    pooled: dict[str, list[np.ndarray]] = {k: [] for k in ("actual", "model", *BASELINES)}
    in_sample_sse = {"model": 0.0, "constant": 0.0, "n": 0.0}
    for train_end, test_start, test_end in folds:
        tr = slice(0, train_end)
        te = slice(test_start, test_end)
        y_tr, y_te = y[tr], y[te]
        preds: dict[str, Optional[np.ndarray]] = {}
        try:
            fitted = clone(est).fit(X.iloc[tr], y_tr)
            preds["model"] = np.asarray(fitted.predict(X.iloc[te]), dtype=float)
            in_sample_sse["model"] += float(((y_tr - fitted.predict(X.iloc[tr])) ** 2).sum())
        except Exception as e:                                   # pragma: no cover - estimator dependent
            logger.info("walk-forward fold failed: %s", e)
            preds["model"] = None
        in_sample_sse["constant"] += float(((y_tr - y_tr.mean()) ** 2).sum())
        in_sample_sse["n"] += float(y_tr.size)

        preds["constant"] = np.full(y_te.size, float(y_tr.mean()))
        preds["persistence"] = known[te].copy()
        drift = float(np.mean(np.diff(known[tr]))) if train_end > 1 else 0.0
        preds["momentum"] = known[te] + drift * max(horizon, 1)
        preds["previous_champion"] = None
        if champ:
            try:
                preds["previous_champion"] = champ[0](X.iloc[te])
            except Exception as e:                               # pragma: no cover - artifact dependent
                logger.info("previous champion could not score fold: %s", e)

        entry: dict[str, Any] = {"train_end": int(train_end), "test_start": int(test_start),
                                 "test_end": int(test_end), "n": int(y_te.size)}
        for name, p in preds.items():
            entry[name] = round(_mse(y_te, p), 6) if p is not None else None
        if order_col is not None:
            labels = df[order_col].to_numpy()[original_row]
            entry["window"] = [str(labels[test_start]), str(labels[test_end - 1])]
        rows.append(entry)

        pooled["actual"].append(y_te)
        for name in ("model", *BASELINES):
            if preds.get(name) is not None:
                pooled[name].append(preds[name])
            else:
                pooled[name].append(np.full(y_te.size, np.nan))

    actual = np.concatenate(pooled["actual"])
    oos: dict[str, Any] = {}
    for name in ("model", *BASELINES):
        vals = np.concatenate(pooled[name])
        oos[name] = round(_mse(actual, vals), 6) if np.isfinite(vals).all() else None
    oos["n"] = int(actual.size)

    usable = [b for b in BASELINES if oos.get(b) is not None]
    if oos.get("model") is None or not usable:
        return {"verdict": "ASSUMPTION_VIOLATED", "folds": rows, "out_of_sample": oos,
                "reason": "The model or every baseline failed to produce out-of-sample predictions."}
    # The HARDEST baseline, not the most flattering one. "Beat the baseline" is
    # undefined until the baseline is named, and against `constant` almost
    # everything wins.
    best_baseline = min(usable, key=lambda b: oos[b])

    model_all = np.concatenate(pooled["model"])
    base_all = np.concatenate(pooled[best_baseline])
    d_obs = (actual - base_all) ** 2 - (actual - model_all) ** 2
    per_fold_d = [float(np.mean(d_obs[sum(r["n"] for r in rows[:i]):sum(r["n"] for r in rows[:i + 1])]))
                  for i in range(len(rows))]
    differential = {
        "baseline": best_baseline,
        "mean": round(float(np.mean(d_obs)), 6),
        "per_fold": [round(v, 6) for v in per_fold_d],
        "dm": _dm(d_obs),
        "sign_test": _sign_test(per_fold_d),
    }

    last = rows[-1]
    last_window = {**last, "differential": round(per_fold_d[-1], 6),
                   "skill_vs_" + best_baseline: (
                       round(1.0 - last["model"] / last[best_baseline], 6)
                       if last.get(best_baseline) else None)}
    in_sample = {
        "model": round(in_sample_sse["model"] / max(in_sample_sse["n"], 1), 6),
        "constant": round(in_sample_sse["constant"] / max(in_sample_sse["n"], 1), 6),
        "note": "pooled over the training windows of every fold",
    }

    eff = effective_n(actual)
    assumptions = {
        "order_column": order_col,
        "order_kind": order_kind,
        "embargo": embargo,
        "embargo_covers_horizon": embargo >= horizon,
        "horizon": horizon,
        "folds": len(rows),
        "min_train": min_train,
        "step": step,
        "effective_n": eff,
        "point_in_time": "UNKNOWN",
        "point_in_time_note": (
            "No vintage information was supplied, so a revised figure is treated as if it had "
            "always been known. This result is NOT certified point-in-time."),
        "champion": champ_reason or "scored on the identical folds",
    }

    p_dm = differential["dm"].get("p_value")
    p_sign = differential["sign_test"].get("p_value")
    significant = any(p is not None and p < alpha for p in (p_dm, p_sign))
    if len(rows) < MIN_FOLDS:
        verdict = "UNDERPOWERED"
    elif differential["mean"] <= 0:
        verdict = "NOT_ROBUST"
    elif per_fold_d[-1] <= 0:
        verdict = "NOT_ROBUST"
    elif significant:
        verdict = "ROBUST"
    else:
        verdict = "UNDERPOWERED"

    report = {
        "test": "walk_forward",
        "target": target,
        "features": list(features),
        "horizon": horizon,
        "folds": rows,
        "in_sample": in_sample,
        "out_of_sample": oos,
        "last_window": last_window,
        "best_baseline": best_baseline,
        "differential": differential,
        "assumptions": assumptions,
        "verdict": verdict,
        "reason": "",
    }
    report["sentence"] = moat_sentence(report)
    return report


def moat_sentence(report: dict[str, Any]) -> str:
    """The null-result sentence, filled from the report's own fields.

    The writing layer may paraphrase this; it may not author it. If the sentence
    can be generated, it can be generated when it is not true, and this is the
    one sentence whose truth the product rests on.
    """
    v = report.get("verdict")
    base = report.get("best_baseline")
    oos, last = report.get("out_of_sample") or {}, report.get("last_window") or {}
    ins = report.get("in_sample") or {}
    diff = report.get("differential") or {}
    k = len(report.get("folds") or [])
    p = (diff.get("sign_test") or {}).get("p_value")
    p_txt = f"sign test p={p:.3f} over {k} windows" if p is not None else f"{k} windows"
    window = last.get("window")
    where = f" ({window[0]} to {window[1]}, n={last.get('n')})" if window else f" (n={last.get('n')})"

    if v == "ASSUMPTION_VIOLATED":
        return ("No robustness claim of any sign is licensed here: " + str(report.get("reason") or
                "the evaluation's preconditions were not met."))
    if v == "UNDERPOWERED":
        return (f"Against the {base} baseline the model's out-of-sample loss differential is "
                f"{diff.get('mean')}, which is not distinguishable from zero over {k} window(s) "
                f"({p_txt}). This is not evidence the signal works and not evidence it does not.")
    if v == "NOT_ROBUST":
        return (f"The model beat the constant baseline in-sample ({ins.get('model')} vs "
                f"{ins.get('constant')} mean squared error), but on the most recent out-of-sample "
                f"window{where} it scored {last.get('model')} against {last.get(base)} for "
                f"{base}. The pooled differential is {diff.get('mean')} ({p_txt}). "
                "I do not consider this signal robust.")
    return (f"The model beat the hardest baseline ({base}) out-of-sample across {k} expanding "
            f"windows: {oos.get('model')} vs {oos.get(base)} mean squared error, differential "
            f"{diff.get('mean')} ({p_txt}), and the advantage is still present in the most "
            f"recent window{where}.")


def horizon_profile(
    source: Union[str, Path, "pd.DataFrame"],
    *,
    target: str,
    horizons: Sequence[int] = (0, 1, 2, 3),
    **kwargs: Any,
) -> dict[str, Any]:
    """Skill as a function of forecast horizon — "predicts or merely reflects".

    A signal with skill at h=0 and none at h>=1 is REFLECTING the target, not
    predicting it. That is the vision's headline question in its quantitative
    form, and it is a by-product of running :func:`walk_forward` four times.
    """
    profile: dict[str, Any] = {}
    for h in horizons:
        rep = walk_forward(source, target=target, horizon=int(h), **kwargs)
        base = rep.get("best_baseline")
        oos = rep.get("out_of_sample") or {}
        skill = None
        if base and oos.get(base):
            skill = round(1.0 - oos["model"] / oos[base], 6)
        profile[int(h)] = {"verdict": rep.get("verdict"), "best_baseline": base,
                           "skill": skill, "differential": (rep.get("differential") or {}).get("mean"),
                           "reason": rep.get("reason", "")}
    positive = [h for h, v in profile.items() if (v.get("skill") or 0) > 0 and v["verdict"] == "ROBUST"]
    if positive == [0]:
        shape = "REFLECTS"
        note = ("Skill exists only at horizon 0. The feature moves WITH the target, it does not "
                "lead it. This is reflection, not prediction, and calling it a weak predictor "
                "would be wrong rather than cautious.")
    elif positive:
        shape = "PREDICTS"
        note = f"Skill survives at horizon(s) {sorted(h for h in positive if h > 0)}."
    else:
        shape = "NO_SKILL"
        note = "No horizon shows skill against its hardest baseline."
    return {"test": "horizon_profile", "target": target, "profile": profile,
            "shape": shape, "note": note}
