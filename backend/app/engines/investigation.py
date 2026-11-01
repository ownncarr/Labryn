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

#: The bar at which a finding is solid enough to build the NEXT question on.
#: Derived from the measured p by `synthesize_finding_from_observation`
#: (confidence = 1 - p), so 0.95 is p < 0.05 restated. Named because
#: `generate_data_driven_actions` and `discover` must apply the SAME bar; two
#: copies of it drift and then the two disagree about what was supported.
SUPPORTED_CONFIDENCE = 0.95

#: Above this share of nulls a column biases any estimate that uses it.
HIGH_NULL_RATE = 0.2

#: How many ranked signals the PRE-REGISTRATION takes. Named because `discover`
#: has to rank DEEPER than this to find anything unclaimed: it calls
#: `rank_candidate_signals` with the same file, the same target and the same
#: deterministic sample, so at the same depth every feature it can see is
#: already on the queue and the unclaimed rule returns nothing on every real run.
PREREGISTERED_SIGNALS = 8

#: The one question kind the generated sandbox script measures: a plain
#: marginal association between a feature and the target.
SANDBOX_KIND = "association"

#: Every OTHER question kind that may be asked, and the engine entry point that
#: answers it, as "<module>.<callable>" under `app.engines`.
#:
#: ONE table, read by three places that would otherwise each keep a list:
#: `discover` reads it to decide what may be proposed AT ALL,
#: `answer_with_engine` reads it to dispatch, and
#: `create_sandbox_code_for_hypothesis` reads it to decide what the generated
#: script must refuse. A kind that is not here has no answerer, and proposing
#: one puts a question on the queue that the system is guaranteed to refuse —
#: which costs a loop iteration, a sandbox run, and leaves a 0.0-confidence
#: "Inconclusive" row in the user's findings panel for a test nobody ran. That
#: is exactly what shipped before: three of three proposals on the real queue
#: were kinds nothing could answer.
#:
#: Measured in-process rather than inside generated code because the sandbox
#: child deliberately cannot import `app` (`sandbox.py` drops PYTHONPATH so
#: generated code cannot reach the store), so the only way to run these there
#: would be a second copy of the estimator inside a template string.
ENGINE_FOR_KIND: dict[str, str] = {
    "control": "multivariate.adjusted_association",
    "precedence": "leadlag.analyse",
}


def high_null_columns(
    columns: list[dict[str, Any]],
    row_count: int,
) -> list[str]:
    """Names of columns whose missingness makes them unsafe to estimate with.

    ONE definition. This test was written out twice — once in
    `generate_unresolved_questions` to raise a missingness question and once in
    `generate_data_driven_actions` to raise the CLEAN_DATA action — and
    `discover` needs a third read of it to keep a 40%-null column out of a
    control set. Three copies of a threshold is three chances to disagree about
    which columns are trustworthy.
    """
    if not row_count:
        return []
    return [
        str(c.get("name"))
        for c in (columns or [])
        if int(c.get("nullCount", 0) or 0) / row_count > HIGH_NULL_RATE
    ]


def _hypothesis_id(target: Optional[str], feature: str) -> str:
    """Stable id for a (target, feature) hypothesis across graph iterations."""
    digest = hashlib.sha1(f"{target}::{feature}".encode("utf-8")).hexdigest()[:8]
    return f"hypo-{digest}"


def _rejection_confidence(p_value: Any) -> float:
    """Confidence that a rejection is correct, from the p-value that caused it.

    Returns 0.0 when no p-value is available rather than guessing: an absent
    measurement is not weak evidence, it is no evidence.
    """
    if not isinstance(p_value, (int, float)):
        return 0.0
    return round(float(min(0.99, max(0.0, 1.0 - float(p_value)))), 3)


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
        max_signals: int = PREREGISTERED_SIGNALS,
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
                    # NAME THE LEVEL, not just the spread.
                    #
                    # `grouped` holds the per-level means and the next line
                    # used to keep only max - min, so this tool could report
                    # "supplier is the strongest predictor, group-mean spread
                    # 885.6 across 23 suppliers" and was structurally unable
                    # to say WHICH supplier. MEASURED, alpha 08B: asked
                    # "expedite spend has blown the budget, where is it
                    # going?", the run answered "concentrated by supplier"
                    # and never named SUP-007 — the expected answer, and one
                    # `idxmax()` away from the figure it had already computed.
                    #
                    # A ranking that identifies no one answers "which column
                    # matters" when the user asked "which one is it".
                    top, bottom = grouped.idxmax(), grouped.idxmin()
                    signals.append({
                        "feature": col,
                        "kind": "categorical",
                        "effect_size": abs(spread / denom),
                        "effect_label": (
                            f"group-mean spread = {spread:.4g} "
                            f"(highest {col}={top!s} at {grouped.max():.6g}, "
                            f"lowest {col}={bottom!s} at {grouped.min():.6g})"
                        ),
                        # Carried as fields too: the label is prose, and a
                        # caller that wants the identity should not have to
                        # parse it back out.
                        "highest_level": str(top),
                        "highest_mean": float(grouped.max()),
                        "lowest_level": str(bottom),
                        "lowest_mean": float(grouped.min()),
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
        from app.engines.table_io import read_csv

        suffix = path.suffix.lower()
        if suffix == ".csv":
            return read_csv(path, nrows=_SCAN_ROWS)
        if suffix == ".tsv":
            return read_csv(path, nrows=_SCAN_ROWS)
        if suffix == ".parquet":
            return pd.read_parquet(path)
        if suffix == ".jsonl":
            return pd.read_json(path, lines=True, nrows=_SCAN_ROWS)
        if suffix == ".json":
            return pd.read_json(path)
        return read_csv(path, nrows=_SCAN_ROWS)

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
        # NOT A TARGET THE DATA NAMED. `DataEngine._detect_target_candidate`
        # falls back to the LAST COLUMN when no column carries an outcome
        # keyword, and that pick is a convention, not a measurement -- measured
        # over ten ordinary files it named one on ten and refused on none.
        # Hypotheses pre-registered against it arrive with effect sizes and no
        # disclosure that the outcome was the harness's own guess: four of
        # them, on one file, about a process setting the question never
        # mentioned. That is a research programme the user did not commission.
        #
        # DEGRADES TO THE HONEST MESSAGE, NOT TO AN ERROR: `None` is already
        # handled one layer down -- `rank_candidate_signals(path, None)`
        # returns [] and this engine reports "no target column could be
        # identified" (measured), which is item 10's refusing without sounding
        # broken. See ledgers/FIELD_12.md.
        if dataset_profile.get("targetCandidateRule") == "positional_guess":
            target = None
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
    # ENGINE MEASUREMENT — for the questions the sandbox script cannot ask
    # ------------------------------------------------------------------
    @classmethod
    def answer_with_engine(
        cls,
        hypothesis: dict[str, Any],
        dataset_path: Optional[str],
        target_col: str,
    ) -> Optional[dict[str, Any]]:
        """Measure a discovered question with the engine named for its kind.

        Returns a result block in the SAME shape the sandbox script prints — so
        `parse_result_block`, `synthesize_finding_from_observation` and the
        error budget need no second code path — or None when this hypothesis is
        a plain association, which the sandbox answers.

        This is the half that was missing. `discover` proposed control and
        precedence questions, `create_sandbox_code_for_hypothesis` refused every
        one of them, and the run paid an iteration and an "Inconclusive" finding
        per question for zero measurements. The estimators already existed
        (`multivariate`, `leadlag`); nothing called them.

        A status other than "ok" is an honest NO ESTIMATE: `detail` carries the
        engine's own reason (too few rows, collinear control, autocorrelated
        residuals), never a substituted number.
        """
        kind = str(hypothesis.get("proposal_kind") or SANDBOX_KIND)
        entry = ENGINE_FOR_KIND.get(kind)
        if kind == SANDBOX_KIND or not entry:
            return None

        feature = str(hypothesis.get("target_feature") or "")
        block: dict[str, Any] = {
            "feature": feature,
            "target": target_col,
            "kind": kind,
            # Named in the block so the finding's own description can say which
            # channel produced the figures instead of claiming "the sandbox".
            "engine": entry,
        }
        if not feature or not target_col or not dataset_path:
            return {**block, "status": "columns_missing",
                    "detail": "feature or target not present in the dataset"}

        try:
            if kind == "control":
                from app.engines.multivariate import adjusted_association

                controls = [str(c) for c in (hypothesis.get("controls") or []) if c]
                fit = adjusted_association(dataset_path, feature, target_col, controls)
                if not (fit.available and fit.focal):
                    return {**block, "status": "no_estimate", "controls": controls,
                            "detail": fit.reason or "the model could not be estimated"}
                est = fit.focal
                held = ", ".join(controls) or "nothing"
                return {
                    **block,
                    "status": "ok",
                    "test": f"{fit.model}_adjusted",
                    "p_value": float(est.p_value),
                    "n": int(fit.n),
                    "controls": controls,
                    "effect_label": (
                        f"{fit.effect_measure} = {est.estimate:.4g} "
                        f"[{est.ci_low:.4g}, {est.ci_high:.4g}]"
                    ),
                    "impact": (
                        f"{est.direction} {fit.effect_measure.replace('_', ' ')} "
                        f"{est.estimate:.4g} holding {held} fixed"
                    ),
                }

            if kind == "precedence":
                from app.engines.leadlag import analyse as leadlag_analyse

                res = leadlag_analyse(
                    dataset_path, feature, target_col,
                    order_by=hypothesis.get("order_by"),
                )
                pr = res.get("precedence") or {}
                fwd = pr.get("forward") or {}
                # The nested F in the FORWARD direction is the test of the
                # question asked ("does the feature help predict the target
                # beyond the target's own past"), so it is the headline p.
                # `direction` is the answer `leadlag` exists to give, and it is
                # carried as the effect rather than re-derived from the p.
                if not pr.get("available") or fwd.get("p_value") is None:
                    return {**block, "status": "no_estimate",
                            "detail": str(res.get("summary") or pr.get("reason")
                                          or res.get("reason")
                                          or "the precedence test could not be run")}
                return {
                    **block,
                    "status": "ok",
                    "test": "leadlag",
                    "p_value": float(fwd["p_value"]),
                    "n": int(fwd.get("rows") or pr.get("n") or 0),
                    "direction": res.get("direction"),
                    "effect_label": f"direction {res.get('direction')}, F = {fwd.get('F')}",
                    "impact": str(res.get("summary") or res.get("direction") or "")[:240],
                }
        except Exception as e:  # an engine failure is an absence, not a crash
            logger.warning("Engine %s failed on %s: %s", entry, feature, e)
            return {**block, "status": "engine_error",
                    "detail": f"{entry} raised {type(e).__name__}: {e}"}

        # ENGINE_FOR_KIND named an entry this method has no branch for. Say so
        # rather than falling through to a marginal test of a different question.
        return {**block, "status": "no_estimate",
                "detail": f"No dispatch for question kind {kind!r}; route it to {entry}."}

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

        # A discovered question that is NOT a marginal association cannot be
        # answered by the script below, and answering it anyway is worse than
        # refusing: an unadjusted Pearson returned as the answer to "does this
        # hold once C is held fixed" is the TEST_MISMATCH `adjudicate` exists to
        # catch, dressed as a result. The adjusted and stratified estimators
        # already exist in `multivariate`, and precedence in `leadlag`; writing
        # a second copy of them into a template string is how the two drift.
        #
        # So the script REFUSES, and the refusal names the engine that answers
        # it. `synthesize_finding_from_observation` turns a non-"ok" status into
        # an honest inconclusive finding, so nothing is asserted.
        #
        # A BACKSTOP, not the route: `answer_with_engine` measures every kind in
        # ENGINE_FOR_KIND in-process before the sandbox is ever reached, so on
        # the graph path this branch fires only for a kind nothing answers. It
        # stays because refusing is still better than running the wrong test if
        # some other caller hands this generator a discovered question.
        kind = hypothesis.get("proposal_kind")
        if kind and kind != SANDBOX_KIND:
            tool = (
                hypothesis.get("suggested_tool")
                or ENGINE_FOR_KIND.get(str(kind))
                or "a dedicated engine"
            )
            return f'''import json
RESULT = {{
    "feature": {feature!r},
    "target": {target_col!r},
    "status": "needs_engine",
    "detail": (
        "This question is a {kind!s} question. The sandbox script generator only "
        "runs marginal association tests, so it did not measure anything. Route it "
        "to {tool!s}, which computes this estimate directly. No statistic is "
        "reported because none was computed."
    ),
}}
print("--- refused ---")
print(RESULT["detail"])
print("{RESULT_START}" + json.dumps(RESULT) + "{RESULT_END}")
'''

        return f'''import json
import numpy as np
import pandas as pd
from scipy import stats

TARGET = {target_col!r}
FEATURE = {feature!r}
RESULT = {{"feature": FEATURE, "target": TARGET}}

df = pd.read_csv(DATASET_PATH, sep=None, engine="python")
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
        elif not np.isfinite(stats.pearsonr(pair["x"], pair["y"])[0]):
            # A column with no variance across the rows where the target is
            # observed yields r = NaN. Reporting status "ok" with r = NaN was
            # wrong three ways at once: NaN is not valid JSON, so any response
            # carrying it 500s; "direction" was manufactured from NaN > 0 ==
            # False and asserted "negative" about a statistic that does not
            # exist; and the diagnostics then returned ZERO violations, turning
            # an honest UNCHECKED into a silent clean bill of health.
            RESULT["test"] = "pearson"
            RESULT["n"] = int(len(pair))
            RESULT["status"] = "degenerate"
            RESULT["reason"] = (
                "The correlation is undefined: one of the two columns has no "
                "variance across the rows where both are observed."
            )
        else:
            r, p = stats.pearsonr(pair["x"], pair["y"])
            RESULT["status"] = "ok"
            RESULT["test"] = "pearson"
            RESULT["n"] = int(len(pair))
            RESULT["r"] = float(r)
            RESULT["p_value"] = float(p)
            RESULT["direction"] = "positive" if r > 0 else "negative"

            # Assumption diagnostics. These four keys are not extras: they are
            # exactly what FactCheckerEngine._diagnostics_from_result reads. The
            # sandbox holds the rows and this process does not, so a key missing
            # here is not a missing nicety -- it makes the checker report
            # linearity and outlier sensitivity as UNCHECKED for every finding
            # Labrynn has ever produced, which is what it did.
            rho, rho_p = stats.spearmanr(pair["x"], pair["y"])
            RESULT["spearman_rho"] = float(rho)
            RESULT["spearman_p"] = float(rho_p)

            # Exact leave-one-out r for every row, vectorised (O(n), no refits).
            # Mirrors verification_engine._loo_pearson so the two agree.
            _xv = pair["x"].to_numpy(dtype=float)
            _yv = pair["y"].to_numpy(dtype=float)
            if _xv.size >= 4:
                _m = _xv.size - 1
                _ax, _ay = _xv.sum() - _xv, _yv.sum() - _yv
                _axx = (_xv * _xv).sum() - _xv * _xv
                _ayy = (_yv * _yv).sum() - _yv * _yv
                _axy = (_xv * _yv).sum() - _xv * _yv
                _num = _m * _axy - _ax * _ay
                _den = np.sqrt(
                    np.clip(_m * _axx - _ax * _ax, 0, None)
                    * np.clip(_m * _ayy - _ay * _ay, 0, None)
                )
                with np.errstate(divide="ignore", invalid="ignore"):
                    _loo = np.where(_den > 0, _num / _den, np.nan)
                if np.isfinite(_loo).any():
                    RESULT["max_loo_influence"] = float(np.nanmax(np.abs(_loo - r)))
            print("--- assumptions ---")
            print(f"spearman_rho={{rho:.4f}} max_loo_influence={{RESULT.get('max_loo_influence')}}")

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

            # Welch's F and eta-squared, for the same reason as above: the
            # checker reads welch_p to see whether unequal group variances were
            # ever looked at, and screen_leakage reads eta_squared to quarantine
            # a perfect proxy for the target. Neither was emitted, so the
            # variance check reported UNCHECKED on every ANOVA and the
            # categorical half of the leakage quarantine never fired at all.
            _arrs = [np.asarray(g, dtype=float) for g in groups]
            _arrs = [a[np.isfinite(a)] for a in _arrs]
            _usable = [a for a in _arrs if a.size >= 2 and np.var(a, ddof=1) > 0]
            if len(_usable) >= 2:
                _n = np.array([a.size for a in _usable], dtype=float)
                _mu = np.array([a.mean() for a in _usable], dtype=float)
                _v = np.array([a.var(ddof=1) for a in _usable], dtype=float)
                _w = _n / _v
                _W = _w.sum()
                _mbar = (_w * _mu).sum() / _W
                _k = len(_usable)
                _A = (_w * (_mu - _mbar) ** 2).sum() / (_k - 1)
                _lam = ((1 - _w / _W) ** 2 / (_n - 1)).sum()
                if _lam > 0:
                    _wf = _A / (1 + (2 * (_k - 2) / (_k * _k - 1)) * _lam)
                    _df2 = (_k * _k - 1) / (3 * _lam)
                    RESULT["welch_f"] = float(_wf)
                    RESULT["welch_p"] = float(stats.f.sf(_wf, _k - 1, _df2))
                    RESULT["welch_df2"] = float(_df2)

            _all = np.concatenate([np.asarray(g, dtype=float) for g in groups])
            _ss_total = float(((_all - _all.mean()) ** 2).sum())
            if _ss_total > 0:
                _ss_between = float(sum(
                    np.asarray(g, dtype=float).size
                    * (np.asarray(g, dtype=float).mean() - _all.mean()) ** 2
                    for g in groups
                ))
                RESULT["eta_squared"] = _ss_between / _ss_total

            RESULT["chart"] = [
                {{"label": str(idx), "value": float(row["mean"])}}
                for idx, row in summary.tail(6).iterrows()
            ]
            print(f"F={{f_stat:.4f}} p={{p:.3e}} groups={{len(groups)}}")
            print(f"welch_p={{RESULT.get('welch_p')}} eta_squared={{RESULT.get('eta_squared')}}")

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

        if result.get("effect_label"):
            # Measured by one of the ENGINE_FOR_KIND engines, which reports on
            # its own scale — an odds ratio, a coefficient, a lead-lag
            # direction. Re-labelling that as an r or an F here would be this
            # module inventing a statistic the measurement never produced.
            effect = str(result["effect_label"])
            impact = str(result.get("impact") or effect)
            title = (
                f"{'Supported' if significant else 'Not supported'}: "
                f"{str(hypothesis.get('statement'))[:70]}"
            )
        elif test == "pearson":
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
            + f" All figures are read from the {result.get('engine') or 'sandbox'} "
              "result block."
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
            # 'refuted'      -> the raw test itself did not reach alpha
            # 'not_supported'-> raw-significant, but withdrawn by the run's
            #                   multiplicity correction (Benjamini-Hochberg)
            status = h.get("status")
            if status not in ("refuted", "not_supported"):
                continue
            ev = h.get("evidence", {}) or {}
            p = ev.get("p_value")
            adjusted = ev.get("adjusted_p")
            n_tests = ev.get("n_tests_in_run")

            if status == "not_supported":
                # Must NOT say "p exceeds alpha": this hypothesis's raw p was
                # BELOW alpha. Saying otherwise would misreport the evidence in
                # the one place the product exists to be trustworthy.
                reason = (
                    f"Reached raw significance (p = {p:.3e}) but did not survive "
                    f"multiplicity correction across {n_tests} test(s) in this run"
                    + (f" (adjusted p = {adjusted:.3e})." if isinstance(adjusted, (int, float)) else ".")
                    if isinstance(p, (int, float)) else
                    "Withdrawn by multiplicity correction across this run's tests."
                )
            elif isinstance(p, (int, float)):
                reason = f"Tested and not supported: p = {p:.3e} exceeds alpha = 0.05."
            else:
                reason = "Tested and not supported by the executed statistical test."

            rejected.append(
                RejectedExplanation(
                    id=f"rej-{uuid.uuid4().hex[:6]}",
                    hypothesis_statement=str(h.get("statement", "")),
                    rejection_reason=reason,
                    falsification_test=str(ev.get("test", "statistical test")),
                    counter_evidence=str(ev.get("summary", "see sandbox result block")),
                    falsified_in_step_id=h.get("tested_in_step_id") or step_id,
                    # Confidence must derive from the p-value that ACTUALLY drove
                    # the rejection. For 'not_supported' that is the adjusted p:
                    # using the raw p would report 0.999 confidence in rejecting a
                    # hypothesis whose raw evidence was strong (p=0.001) and which
                    # only fell to multiplicity correction — an inverted meaning.
                    confidence_in_rejection=_rejection_confidence(
                        adjusted if status == "not_supported" else p
                    ),
                )
            )
        return rejected

    @classmethod
    def generate_unresolved_questions(
        cls,
        objective: str,
        dataset_profile: dict[str, Any],
        hypotheses: Optional[list[dict[str, Any]]] = None,
    ) -> list[UnresolvedQuestion]:
        """Derive open questions from real gaps in this dataset.

        `hypotheses` is optional and defaults to "not supplied", which is not
        the same as "none were attempted" — a caller that does not pass them
        gets the dataset-derived questions only, never a claim that nothing
        failed to measure.
        """
        questions: list[UnresolvedQuestion] = []

        # A HYPOTHESIS THAT PRODUCED NO MEASUREMENT IS AN OPEN QUESTION, and
        # this is the one place its reason is read. `_observe_evaluate_node`
        # writes `no_evidence_reason` when the result block was unusable
        # (columns missing, the engine refused, the script produced nothing);
        # before this, `grep no_evidence_reason` found exactly one hit in the
        # whole backend — the write — so an absence was recorded with its
        # explanation and shown to nobody.
        for h in (hypotheses or []):
            why = str(h.get("no_evidence_reason") or "").strip()
            if not why or h.get("evidence"):
                continue
            questions.append(
                UnresolvedQuestion(
                    id=f"unres-{uuid.uuid4().hex[:6]}",
                    question=f"Unmeasured: {str(h.get('statement') or h.get('id'))[:160]}",
                    why_uncertain=(
                        f"This hypothesis was attempted and produced no measurement: {why}. "
                        "It is neither supported nor refuted; nothing was estimated."
                    ),
                    potential_confounders=[],
                    recommended_probe=(
                        f"Re-run it against {h['suggested_tool']}, which computes this estimate directly."
                        if h.get("suggested_tool") else
                        "Supply the columns this test needs, or route the question to an engine that can estimate it."
                    ),
                    severity="MODERATE",
                )
            )

        columns = dataset_profile.get("columns", []) or []
        target = dataset_profile.get("targetCandidate")
        row_count = int(dataset_profile.get("rowCount", 0) or 0)

        # Columns with substantial missingness are a real, measurable limitation.
        dirty = set(high_null_columns(columns, row_count))
        for col in columns:
            null_count = int(col.get("nullCount", 0) or 0)
            if str(col.get("name")) in dirty:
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

        supported = [
            f for f in findings
            if float(f.get("confidence", 0) or 0) >= SUPPORTED_CONFIDENCE
        ]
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

        high_null = high_null_columns(columns, row_count)
        if high_null:
            names = ", ".join(high_null[:3])
            actions.append(
                DynamicActionOption(
                    id="act-clean-data",
                    title=f"Handle missingness in {len(high_null)} column(s)",
                    rationale=(
                        f"{names} exceed {HIGH_NULL_RATE:.0%} nulls, which biases any "
                        "estimate that uses them."
                    ),
                    actionType="CLEAN_DATA",
                    targetColumn=high_null[0],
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
