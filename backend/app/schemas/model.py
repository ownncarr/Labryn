"""The CONTRACT a saved model carries, and the honest shape of a fact we do not have.

WHY THIS FILE EXISTS
--------------------
Measured on the live store, 84 model rows: ``featureOrder`` on 15, ``task`` on
0, ``classBalance`` on 0, ``leakageScreen`` on 0, ``trainedAt`` on 0. Sixty-nine
rows could not be loaded at all, and every single row carried ONE
``metricScore`` with nothing beside it saying what kind of score it was. A user
could not tell an overfit model from a trustworthy one, and a row that cannot be
loaded is worse than no row at all because it still looks usable.

Two things follow, and they are the whole of this module:

1. **A field that could not be computed is UNKNOWN WITH A REASON.** Never 0,
   never ``{}``, never omitted. An unread list and an empty list are different
   facts and must look different -- ``classBalance: {}`` reads as "this
   classifier has no classes", which is not a thing that can be true.
   :func:`unknown` and :func:`not_applicable` are the two shapes; they differ
   because "we did not measure it" and "it does not apply to this kind of
   model" are different answers and collapsing them loses the one a reader
   needs.

2. **Scoreability is DERIVED, once, here.** :func:`scoreability` is called on
   the write path (``model_engine.train_and_persist``) and again on the read
   path (``store``), so one predicate answers "can this score a file" rather
   than two that drift. What re-derivation actually buys, measured rather than
   asserted: none of the 69 legacy rows stores ``scoreable: True``, so it
   changes nothing about how they read today -- what it catches is the row
   whose artefact was deleted AFTER it was saved with ``scoreable: True``,
   which is every persisted champion the moment its workspace is cleaned up.
   The stored flag is a claim about a file, and a file can go away.

Nothing here computes a metric, a split or a leakage verdict. Every value is
read off what ``model_engine.run_tournament`` already measured -- the scores
come from ``cross_validate``, the out-of-sample verdict from
``walkforward.walk_forward`` and the leakage verdict from
``verification_engine.screen_leakage``. A second evaluator living here would be
a second answer to a question that already has one.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

#: "We tried to record this and could not." Carries the reason with it.
UNKNOWN = "unknown"
#: "This does not apply to this kind of model." A regressor has no class
#: balance; saying `unknown` there would send a reader looking for a bug.
NOT_APPLICABLE = "not_applicable"


def unknown(reason: str) -> dict[str, Any]:
    """A fact we could not record, with WHY. Never a default, never a zero."""
    return {"status": UNKNOWN, "reason": reason}


def not_applicable(reason: str) -> dict[str, Any]:
    """A fact that does not exist for this model, with WHY."""
    return {"status": NOT_APPLICABLE, "reason": reason}


def is_absent(value: Any) -> bool:
    """True for either absence shape. The one test of "is there a number here"."""
    return isinstance(value, dict) and value.get("status") in (UNKNOWN, NOT_APPLICABLE)


#: Every key :func:`contract` puts on a model row. Named ONCE so the read-side
#: backfill, the API allow-list drift test and this module cannot disagree about
#: what a contract consists of -- the recurring defect in this codebase is one
#: fact enumerated twice and then drifting.
CONTRACT_FIELDS = (
    "task",
    "targetColumn",
    "featureOrder",
    "numericFeatures",
    "categoricalFeatures",
    "classEncoding",
    "outputShape",
    "classBalance",
    "score",
    "holdout",
    "leakageScreen",
    "sklearnVersion",
    "seed",
    "splitter",
    "scoreable",
    "notScoreableReason",
)
# There is no `trainedAt`. `models.created_at` (store.py) is populated on all 84
# rows and is what `resources.py` already reads; a second answer to "when was
# this made", in a second format, on the same row, is the defect this module is
# supposed to be against -- and `backfill` filling it with "not recorded,
# retrain" for rows whose timestamp is one column away was that defect biting.

#: The four contract fields that CROSSED THE API BEFORE this module existed, and
#: whose readers take them as plain scalars: `/api/models` sends them
#: (``api.models._MODEL_FIELDS``), the /models page counts and stringifies them
#: (``fact()``, ``exportCsv``) and ``engines.resources`` interpolates
#: ``targetColumn`` into LLM prompt text with ``str(... or "")``.
#:
#: For these four, and only these, ABSENCE IS ``None``. An `unknown(...)` dict
#: here is not a more honest absence, it is a live regression: it is truthy, so
#: `mixed -- recorded by all 50 runs` replaces `42 -- recorded by 30 of 50`
#: (an overclaim produced by the code written to prevent overclaiming), the
#: page renders `[object Object]`, and the prompt block says
#: `(predicts {'status': 'unknown', ...})`. The unknown-with-a-reason shape is
#: for fields that arrived WITH this module and have no reader that predates it.
SCALAR_FIELDS = ("targetColumn", "sklearnVersion", "seed", "splitter")

#: The classification tasks ``model_engine._infer_task`` can return. Read rather
#: than re-listed at each site: "is this a classifier" gets asked four times below.
CLASSIFICATION_TASKS = ("binary", "multiclass")


# ---------------------------------------------------------------------------
# Scoreability -- the one rule, used by the writer AND the reader
# ---------------------------------------------------------------------------
def scoreability(row: dict[str, Any]) -> tuple[bool, str | None]:
    """Can this row be handed a new file and asked for predictions?

    Three things decide it, in this order: an artefact was written, THE FILE IS
    STILL THERE, and ``featureOrder`` was recorded. A ColumnTransformer selects
    columns BY NAME and in an order the caller has to reproduce, so without the
    ordered list there is no way to build the matrix the artifact expects --
    which is why 69 of 84 rows are dead weight rather than merely undocumented.

    The ``exists()`` call is not defensive padding. ``artifactPath`` is a string
    on a row and the file it names lives in a workspace directory that anything
    may clean up, so truthiness of the string answers "was one written", not
    "can this score a file". Testing only the string made this predicate
    strictly WEAKER than the line it replaced in ``api/pipelines.py``, and a row
    whose joblib had been deleted read ``scoreable: true`` -- the /models page
    renders that as "the fitted artifact was KEPT and still exists on disk".

    Returns ``(False, reason)`` rather than ``(False, None)`` on purpose: house
    rule, a refusal must say what to do. "Not scoreable" with no reason sends
    the reader to the database.
    """
    path = row.get("artifactPath")
    if not path:
        return False, (
            "no fitted artifact was written for this candidate: it was cross-validated "
            "and discarded, and only the selected champion is refit and saved to disk. "
            "Re-run training and select this algorithm to get a scoreable model."
        )
    if not Path(str(path)).exists():
        return False, (
            "the fitted artifact recorded for this model is no longer on disk, so there is "
            "nothing to load. Re-run training to produce a new one."
        )
    order = row.get("featureOrder")
    if is_absent(order) or not order:
        return False, (
            "the feature order was not recorded, so nothing can build the column matrix "
            "the artifact expects -- the file would load and then be handed the wrong "
            "columns. Retrain to produce a model that can be scored."
        )
    return True, None


# ---------------------------------------------------------------------------
# The pieces
# ---------------------------------------------------------------------------
def score_record(report: dict[str, Any], value: float | None) -> dict[str, Any]:
    """What was measured, on WHICH split, over how many folds, and IS IT IN-SAMPLE.

    The defect being fixed: one bare ``metricScore``. A 0.97 from five held-out
    folds and a 0.97 read off the rows the model was fitted on are the same
    number and opposite facts, and the row said nothing that separated them.

    There is deliberately NO ``inSample`` flag and no in-sample branch. It was
    here, derived from the fold count -- and no run can reach it:
    ``model_engine`` starts ``n_splits`` at 5, only ever lowers it to the rarest
    class count, and sets ``report['error']`` and returns before ``contract()``
    when that is below 2. So the flag was ``False`` and the branch dead on every
    row that can exist, and its only exercise was a hand-built dict in a test.
    What a reader actually needs is here as measurements rather than as a label:
    ``folds`` and ``splitter`` say what produced the number, and ``holdout``
    says whether anything out-of-sample was tried. If a same-rows score ever
    does become reachable, it needs a branch written against that producer.
    """
    folds = report.get("n_splits")
    splitter = report.get("splitter")
    return {
        "metric": report.get("metric_name") or unknown("no metric was recorded for this run"),
        # An unknown, not None and never 0.0: a measured zero is a real outcome
        # here (D2 is <= 0 exactly when the model is no better than the trivial
        # predictor), so a placeholder zero would be indistinguishable from the
        # worst honest result this ladder can produce.
        "value": value if value is not None else unknown(
            "no score was computed: the candidate did not complete a fit"),
        "splitter": splitter or unknown("no splitter was recorded for this run"),
        "folds": folds if isinstance(folds, int) else unknown(
            "the fold count was not recorded for this run"),
        "kind": "cross_validated",
        "label": (
            f"cross-validated: {folds} held-out folds of {splitter}. The estimator never saw "
            "the rows it was scored on, but every fold came out of the same file -- this is "
            "not a forecast and not a second dataset. See `holdout` for the out-of-sample test."
        ),
    }


def holdout_record(report: dict[str, Any]) -> dict[str, Any]:
    """The out-of-sample verdict, or the reason there isn't one.

    Read straight off ``report['walk_forward']``, which is
    ``walkforward.walk_forward``'s own answer. There is deliberately no fallback
    that promotes the cross-validated score into this field: the CV number is
    not a holdout, and silently substituting it is the exact overclaim the whole
    block exists to stop.

    A run where the walk-forward did not happen says ``ran: False`` and why --
    it does not omit the field, because an absent key reads as "nobody has
    looked" and a reader cannot tell that from "it was tried and refused".
    """
    wf = report.get("walk_forward")
    if not isinstance(wf, dict):
        return {
            "ran": False,
            **unknown(
                "the out-of-sample robustness gate did not run for this training run, so no "
                "held-out evaluation of this model exists."
            ),
        }
    if not wf.get("ran"):
        return {
            "ran": False,
            **unknown(
                "walk-forward evaluation did not run: "
                + str(wf.get("reason") or "no reason was recorded")
            ),
        }
    return {
        "ran": True,
        "method": "walk_forward: expanding-origin out-of-sample folds against persistence, "
                  "momentum and constant baselines",
        "verdict": wf.get("verdict") or unknown("walk-forward returned no verdict"),
        "bestBaseline": wf.get("best_baseline"),
        "outOfSample": wf.get("out_of_sample"),
        "orderAxis": wf.get("order_axis"),
        "sentence": wf.get("sentence"),
    }


def class_balance_record(report: dict[str, Any]) -> dict[str, Any]:
    """Rows per class, so a 0.97 accuracy on a 3% positive class is visibly bad.

    ``not_applicable`` for a regression target rather than ``{}``: an empty map
    reads as "this classifier has no classes", which cannot be true of anything.
    """
    task = report.get("task")
    if task not in CLASSIFICATION_TASKS:
        return not_applicable(
            f"class balance is defined for a classifier; this is a {task or 'unknown'} task"
        )
    counts = report.get("class_balance")
    if not counts:
        return unknown("the class counts were not recorded for this run")
    total = sum(counts.values())
    minority = min(counts, key=lambda k: counts[k])
    return {
        "counts": dict(counts),
        "rows": total,
        "minorityClass": minority,
        # The number that makes an accuracy figure readable. A ratio, not a
        # formatted percentage: a reader may want to compare it to the score.
        "minorityShare": round(counts[minority] / total, 6) if total else unknown(
            "no rows were counted, so no share can be computed"),
    }


def leakage_record(report: dict[str, Any]) -> dict[str, Any]:
    """``verification_engine.screen_leakage``'s verdict, reshaped and not re-derived.

    Everything here is a projection of the screen's own output. Nothing in this
    function decides whether a column leaks -- a second opinion on that question
    is how two answers to it start disagreeing, and that is the defect class
    this codebase keeps paying for.
    """
    screen = report.get("leakage_screen")
    if not isinstance(screen, dict):
        return unknown(
            "the leakage screen did not run for this training run, so nothing has checked "
            "whether a feature restates the target."
        )
    if screen.get("error"):
        return unknown("the leakage screen failed: " + str(screen["error"]))
    quarantined = list(screen.get("quarantined_columns") or [])
    advisories = [a.get("detail") for a in (screen.get("advisories") or []) if a.get("detail")]
    return {
        "verdict": ("QUARANTINED" if quarantined
                    else "ADVISORY_ONLY" if advisories
                    else "CLEAN"),
        "basis": screen.get("basis"),
        "quarantinedColumns": quarantined,
        "advisories": advisories,
        # An empty list here means every check ran. That is a different fact
        # from a check that was skipped, and it is why the key is always present.
        "checksNotEvaluated": list(screen.get("checks_not_evaluated") or []),
    }


# ---------------------------------------------------------------------------
# The whole block
# ---------------------------------------------------------------------------
def contract(
    report: dict[str, Any],
    artifact: dict[str, Any] | None,
    *,
    metric_score: float | None,
) -> dict[str, Any]:
    """Every :data:`CONTRACT_FIELDS` key for one model row.

    ``artifact`` is the bundle record for the CHAMPION and ``None`` for every
    other candidate -- the others were cross-validated and discarded, which is
    what they are for. The input contract is copied off the artifact rather than
    re-read from ``report`` so the row and the bundle that will actually be
    loaded cannot disagree about what the model takes.
    """
    art = artifact or {}
    task = report.get("task")
    no_artifact = unknown(
        "no artifact was written for this candidate, so nothing measured what it takes "
        "or returns; only the selected champion is refit and saved."
    )
    if not art:
        encoding = no_artifact
    elif task in CLASSIFICATION_TASKS:
        encoding = art.get("classEncoding") or unknown(
            "the class encoding was not recorded, so the integer labels the fit saw cannot "
            "be turned back into the user's own labels")
    else:
        encoding = not_applicable(f"a {task or 'unknown'} target has no class labels to encode")

    row: dict[str, Any] = {
        # From the FITTED target's measured distribution (`_infer_task` reads
        # `nunique` and the dtype), never from the column's name.
        "task": task or unknown("the task was not recorded for this run"),
        # SCALAR_FIELDS: plain value or None, never an absence dict. See the
        # comment on SCALAR_FIELDS for what a dict here does to the four
        # readers that predate this module.
        "targetColumn": report.get("target"),
        "featureOrder": art.get("featureOrder") or no_artifact,
        "numericFeatures": art.get("numericFeatures") if art else no_artifact,
        "categoricalFeatures": art.get("categoricalFeatures") if art else no_artifact,
        "classEncoding": encoding,
        "outputShape": art.get("outputShape") or no_artifact,
        "classBalance": class_balance_record(report),
        "score": score_record(report, metric_score),
        "holdout": holdout_record(report),
        "leakageScreen": leakage_record(report),
        "sklearnVersion": report.get("sklearn_version"),
        "seed": report.get("seed"),
        "splitter": report.get("splitter"),
    }
    if art.get("path"):
        # Server-side only; the API allow-list drops it. Present on the row
        # because `scoreability` needs to know an artifact exists at all.
        row["artifactPath"] = art["path"]
    row["scoreable"], row["notScoreableReason"] = scoreability(row)
    return row


def backfill(row: dict[str, Any]) -> dict[str, Any]:
    """Give a row saved before the contract existed the HONEST reading of itself.

    The 69 dead rows are already on disk and cannot be repaired -- the fit is
    gone. What they can stop doing is looking usable. Every contract key a row
    is missing is filled in as UNKNOWN WITH A REASON, and ``scoreable`` is
    re-derived rather than taken on trust, so a stored ``True`` whose artefact
    has since been deleted reads as the refusal it actually is.

    :data:`SCALAR_FIELDS` are the exception and are left ABSENT. Filling them
    here was a live regression rather than an honest absence: they already cross
    ``/api/models``, and their readers count and stringify them, so an
    unknown-dict turned three currently-true figures on the /models page
    (`seed: 42, recorded by 30 of 50 runs`) into `mixed -- recorded by all 50`,
    put `[object Object]` in the table and the CSV, and pushed
    `(predicts {'status': 'unknown', ...})` into LLM prompt text. None is what
    those readers already render as "this run did not record it".

    Values already on the row are never overwritten: this backfills absence, it
    does not second-guess a measurement.
    """
    out = dict(row)
    legacy = unknown(
        "not recorded: this model was saved before a model row carried its contract, "
        "and the fit it describes no longer exists. Retrain to get a complete row."
    )
    for field in CONTRACT_FIELDS:
        if field in ("scoreable", "notScoreableReason") or field in SCALAR_FIELDS:
            continue
        if out.get(field) is None:
            out[field] = legacy
    out["scoreable"], out["notScoreableReason"] = scoreability(out)
    return out
