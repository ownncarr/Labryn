"""Training progress — real where the learner exposes it, NAMED where it does not.

The tournament used to report nothing at all: `cross_validate` is one blocking
call per candidate, `_refit_champion` is one `pipe.fit`, and the whole ladder
runs inside a single `asyncio.to_thread`, so the Activity panel got one
`step_created` frame after the training had already finished.

The temptation when fixing that is a progress bar, and two of the four
candidates in either ladder (`DummyRegressor`/`DummyClassifier` and `Ridge`) are
closed-form: they have no iterations, so a percentage over them would be a
figure nobody measured on the one screen whose entire claim is that its figures
were measured. So these tests are mostly about the NEGATIVE half of the
contract:

  * a one-shot fit says it is one-shot and reports NO count and NO denominator
    (not 0, not 0%, not "1 of 1"),
  * a candidate the resource ceilings refused before training emits nothing at
    all rather than a "starting" frame that never finishes,
  * and the three declared kinds are exactly the three the real ladder produces,
    so a kind cannot be declared for a case that never arises — nor can a real
    per-iteration reading quietly stop being taken.

That last one is the tripwire on `_ITER_TRACE_ATTRS`: `_predictors` is private
scikit-learn API, and if it is renamed the kind degrades to
`iterative_not_observable`, which fails here instead of shipping a progress bar
that never moves.
"""
import asyncio
import inspect
import json
import threading
import time

import numpy as np
import pandas as pd
import pytest
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.pipeline import Pipeline

from app.api import workflows as W
from app.engines import model_engine
from app.engines.model_engine import PROGRESS_KINDS, ModelEngine
from app.schemas.events import STREAM_EVENTS

from tests.conftest import code_text


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture()
def numeric_xy():
    """A small frame every candidate in either ladder can fit directly."""
    rng = np.random.default_rng(3)
    n = 200
    X = pd.DataFrame({"a": rng.normal(size=n), "b": rng.normal(size=n)})
    return X, X["a"] * 2.0 + rng.normal(scale=0.3, size=n)


@pytest.fixture()
def signal_csv(tmp_path):
    """A dataset with learnable structure, on disk, for a full tournament."""
    rng = np.random.default_rng(11)
    n = 300
    x1 = rng.normal(size=n)
    df = pd.DataFrame({
        "x1": x1,
        "x2": rng.normal(size=n),
        "churn": np.where(1.8 * x1 + rng.normal(scale=0.5, size=n) > 0, "yes", "no"),
    })
    path = tmp_path / "signal.csv"
    df.to_csv(path, index=False)
    return path


def _profile(path, target, rows):
    return {
        "fileName": path.name, "filePath": str(path), "rowCount": rows,
        "columnCount": 0, "targetCandidate": target,
    }


def _collect():
    """A sink plus the list it fills. `list.append` is atomic under the GIL."""
    frames: list[dict] = []
    return frames, frames.append


def _ladder_pipeline(task, predicate):
    """A Pipeline around the first ladder candidate matching `predicate`.

    Built FROM `_candidates` rather than by naming an estimator here: which
    learners the product trains is written once, in the ladder, and a second
    copy in this file is the "one fact enumerated twice" defect these tests
    would then be unable to see.
    """
    cand = next(c for c in model_engine._candidates(task) if predicate(c))
    return cand, Pipeline([("model", cand["make"]())])


class _SlowIterative(BaseEstimator, RegressorMixin):
    """Stand-in for a boosting fit: appends to `_predictors` once per iteration.

    A real HistGradientBoosting on test-sized data finishes well inside one poll
    interval, so asserting LIVE frames off it would be a coin flip — and a
    flaky guard is one people learn to ignore. This one fits at a known pace, so
    "the watcher reports position while the fit is still running" is checked
    deterministically.

    What it deliberately does NOT check is the attribute NAME; that is what
    `test_every_declared_kind_is_one_the_real_ladder_produces` holds a real
    HistGradientBoosting to.
    """

    def __init__(self, max_iter: int = 5, die_at=None):
        self.max_iter = max_iter
        #: Iteration index to raise MemoryError on, or None to fit through.
        #: The refit takes ALL the rows where cross-validation took 4/5 of
        #: them, so it is the fit a RAM ceiling extrapolated from a pilot is
        #: likeliest to kill — and a fit that dies mid-way is the only way to
        #: reach the unpaired-frame case.
        self.die_at = die_at

    def fit(self, X, y):
        self._predictors: list = []
        for i in range(self.max_iter):
            time.sleep(model_engine._PROGRESS_POLL_SEC * 2)
            if i == self.die_at:
                raise MemoryError("out of memory part-way through the fit")
            self._predictors.append(object())
        return self

    def predict(self, X):
        return np.zeros(len(X))


# ---------------------------------------------------------------------------
# 1. The event exists on the contract
# ---------------------------------------------------------------------------
def test_the_event_is_declared_and_passes_the_one_checkpoint():
    """`sse_frame` name-checks before any state write, so an undeclared name raises.

    Declared in `app/schemas/events.py`, not derived from this call — see that
    module's docstring on why the list stays a declaration.
    """
    assert "training_progress" in STREAM_EVENTS
    frame = json.loads(W.sse_frame(
        "training_progress", {"trainingProgress": {"phase": "refit"}}))
    assert frame["event"] == "training_progress"
    assert frame["data"]["trainingProgress"]["phase"] == "refit"


# ---------------------------------------------------------------------------
# 2. The kinds are the ladder's kinds — both directions
# ---------------------------------------------------------------------------
def test_every_declared_kind_is_one_the_real_ladder_produces(numeric_xy):
    """`PROGRESS_KINDS` == the kinds a real fit of a real candidate yields.

    Both directions, and neither list is derived from the other:

      * a declared kind nothing produces is a promise to the panel that no fit
        can keep (the `code_output` / `model_tournament_updated` failure in
        `schemas/events.py`, in this file's own vocabulary);
      * a produced kind that is not declared means `_progress_shape` grew a
        fourth answer nobody wrote down.

    And it is the tripwire on the private attribute: `per_iteration` exists in
    the produced set ONLY because a fitted HistGradientBoosting really did
    publish a growing `_predictors` list. Rename that upstream and this fails,
    which is the point — the alternative is a curve that silently never draws.
    """
    X, y_num = numeric_xy
    produced: dict[str, set[str]] = {}
    for task in ("regression", "binary"):
        y = y_num if task == "regression" else (y_num > 0).astype(int)
        for cand in model_engine._candidates(task):
            estimator = cand["make"]().fit(X, y)
            kind = model_engine._progress_shape(estimator, watchable=True)["kind"]
            produced.setdefault(kind, set()).add(cand["algorithm"])

    assert set(produced) == set(PROGRESS_KINDS), (
        f"declared {sorted(PROGRESS_KINDS)} but the ladder produces "
        f"{sorted(produced)}; every kind must have a case and every case a kind"
    )
    assert any(a.startswith("HistGradientBoosting") for a in produced["per_iteration"]), (
        "no ladder candidate reports per-iteration progress any more. "
        f"`_ITER_TRACE_ATTRS` = {model_engine._ITER_TRACE_ATTRS} is private "
        "scikit-learn API; if it was renamed, find the new one — do not leave a "
        "progress bar that never moves"
    )
    # The negative half: the learners that CANNOT be watched must not be
    # reported as if they could.
    assert {"RandomForestRegressor", "RandomForestClassifier",
            "LogisticRegression"} <= produced["iterative_not_observable"], (
        "a forest publishes its trees only after its Parallel call returns, and "
        "LogisticRegression publishes n_iter_ only after the fact — neither can "
        f"report a live position: {sorted(produced.items())}"
    )
    assert {"Ridge", "DummyRegressor", "DummyClassifier"} <= produced["one_shot"]


def test_the_cross_validation_phase_never_claims_a_position_it_cannot_read(numeric_xy):
    """Even a boosting learner degrades to `iterative_not_observable` under CV.

    `cross_validate` fits CLONES inside one blocking call, so the object being
    fitted is unreachable from this module. `watchable=False` is that phase, and
    it must not inherit `per_iteration` from what the learner would allow on a
    fit we owned.
    """
    X, y = numeric_xy
    _cand, pipe = _ladder_pipeline(
        "regression", lambda c: c["algorithm"].startswith("HistGradientBoosting"))
    estimator = pipe.steps[-1][1].fit(X, y)

    assert model_engine._progress_shape(estimator, watchable=True)["kind"] == "per_iteration"
    unwatched = model_engine._progress_shape(estimator, watchable=False)
    assert unwatched["kind"] == "iterative_not_observable"
    assert "clones" in unwatched["note"], "a degraded kind must say why it degraded"


# ---------------------------------------------------------------------------
# 3. An iterative learner reports real iterations
# ---------------------------------------------------------------------------
def test_an_iterative_learner_reports_its_own_measured_iteration_count(numeric_xy):
    """The closing frame's count is the estimator's own, cross-checked two ways.

    `n_iter_` is public post-fit state and `len(_predictors)` is what the
    watcher reads; asserting they agree is what makes the streamed number a
    reading rather than a claim. Early stopping can make either less than
    `max_iter`, which is exactly why the count is read and not computed.
    """
    X, y = numeric_xy
    cand, pipe = _ladder_pipeline(
        "regression", lambda c: c["algorithm"].startswith("HistGradientBoosting"))
    frames, sink = _collect()
    token = model_engine.PROGRESS_SINK.set(sink)
    try:
        shape = model_engine._fit_with_progress(
            pipe, X, y, candidate=cand["name"], phase="refit")
    finally:
        model_engine.PROGRESS_SINK.reset(token)

    estimator = pipe.steps[-1][1]
    assert shape["kind"] == "per_iteration"
    closing = [f for f in frames if f["phase"] == "refit_finished"]
    assert len(closing) == 1, f"expected exactly one closing frame, got {frames}"
    done = closing[0]["iteration"]
    assert done == len(estimator._predictors) == int(estimator.n_iter_) > 0
    assert closing[0]["iterationTotal"] == estimator.max_iter
    assert closing[0]["candidate"] == cand["name"]


def test_the_watcher_reports_position_while_the_fit_is_still_running(numeric_xy):
    """Live frames, in order, from inside one blocking `fit`.

    Without this the closing frame alone would pass every other test in this
    file while the watcher thread never fired once — a progress stream that only
    reports progress after the work is over.
    """
    X, y = numeric_xy
    pipe = Pipeline([("model", _SlowIterative(max_iter=5))])
    frames, sink = _collect()
    token = model_engine.PROGRESS_SINK.set(sink)
    try:
        model_engine._fit_with_progress(pipe, X, y, candidate="slow", phase="refit")
    finally:
        model_engine.PROGRESS_SINK.reset(token)

    mid_fit = [f for f in frames if f["phase"] == "refit"]
    live = [f["iteration"] for f in mid_fit]
    assert live, f"the watcher never reported mid-fit: {frames}"
    assert live == sorted(live), f"positions arrived out of order: {live}"
    assert max(live) <= 5, "the watcher must not report past the iteration budget"
    assert all(f["iterationTotal"] == 5 for f in frames), (
        "the denominator is the estimator's own max_iter, read off get_params()")
    # The KIND on a live frame, which nothing used to constrain: the watcher
    # carried its own `kind="per_iteration"` literal, so mutating it to a value
    # PROGRESS_KINDS does not contain kept all twelve tests green while every
    # mid-fit frame shipped a name no client vocabulary has. Compared against
    # the shape the module DERIVES for this estimator, so the two cannot drift.
    derived = model_engine._progress_shape(pipe.steps[-1][1], watchable=True)["kind"]
    assert derived in PROGRESS_KINDS
    assert [f["kind"] for f in mid_fit] == [derived] * len(mid_fit), (
        f"a live frame states a kind the module does not derive: {mid_fit}")


def test_a_fit_that_dies_part_way_still_closes_the_phase_it_opened(numeric_xy):
    """A raising fit must not leave live frames with no closing frame.

    This is the failure `_run_candidate` already guards on the candidate path
    ("a 'starting' frame with no finish renders as live work that never ends"):
    the refit had the live frames and no guard, so a MemoryError left the panel
    holding a row that could never finish. Reachable in production because the
    refit takes all the rows while every CV fit took 4/5 of them.
    """
    X, y = numeric_xy
    pipe = Pipeline([("model", _SlowIterative(max_iter=5, die_at=2))])
    frames, sink = _collect()
    token = model_engine.PROGRESS_SINK.set(sink)
    try:
        with pytest.raises(MemoryError):
            model_engine._fit_with_progress(pipe, X, y, candidate="doomed", phase="refit")
    finally:
        model_engine.PROGRESS_SINK.reset(token)

    phases = [f["phase"] for f in frames]
    assert "refit" in phases, f"nothing opened, so the pairing is untested: {frames}"
    assert phases.count("refit_finished") == 1, (
        f"the dead fit never closed the phase it opened: {frames}")
    closing = frames[-1]
    assert closing["status"] == "failed"
    assert "MemoryError" in closing["reason"], closing["reason"]
    assert "out of memory part-way" not in closing["reason"], (
        "the exception MESSAGE must not ride along: it can carry a host path")
    # The PARTIAL count, not the budget and not 0: two predictors existed when
    # it died, and that is the honest answer to how far it got.
    assert closing["iteration"] == 2 and closing["iterationTotal"] == 5


# ---------------------------------------------------------------------------
# 4. A one-shot learner does NOT get a progress bar
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("algorithm", ["DummyRegressor", "Ridge"])
def test_a_one_shot_learner_reports_one_shot_and_never_a_count(numeric_xy, algorithm):
    """No count, no denominator, no fraction — for a fit that has no iterations.

    `0` is the specific lie guarded here: it is indistinguishable from a
    measured zero, and a panel handed `iteration: 0, iterationTotal: 1` draws a
    bar that describes nothing that happened.
    """
    X, y = numeric_xy
    cand, pipe = _ladder_pipeline("regression", lambda c: c["algorithm"] == algorithm)
    frames, sink = _collect()
    token = model_engine.PROGRESS_SINK.set(sink)
    try:
        shape = model_engine._fit_with_progress(
            pipe, X, y, candidate=cand["name"], phase="refit")
    finally:
        model_engine.PROGRESS_SINK.reset(token)

    assert shape["kind"] == "one_shot"
    assert [f["phase"] for f in frames] == ["refit_finished"], (
        f"a one-shot fit has no positions to report: {frames}")
    closing = frames[0]
    assert closing["iteration"] is None, "an unmeasured position is not 0"
    assert closing["iterationTotal"] is None, "a fit with no iterations has no denominator"
    assert "one shot" in closing["note"] and "no fraction" in closing["note"], (
        f"the frame must say what kind of fit this was: {closing['note']!r}")
    for frame in frames:
        assert not [k for k in frame if any(
            word in k.lower() for word in ("percent", "pct", "fraction", "eta"))], (
            f"a frame carries a synthesised progress figure: {frame}")


# ---------------------------------------------------------------------------
# 5. A candidate refused before training is not in the stream at all
# ---------------------------------------------------------------------------
def test_nothing_is_streamed_for_a_candidate_refused_before_training(
    signal_csv, monkeypatch, no_llm,
):
    """A candidate the ceilings turned away emits no frame — not even "starting".

    `_scale` is the pre-flight extrapolation the ram/time gates read, so
    inflating it refuses every candidate BEFORE its cross-validation, which is
    the state this test needs. The refusal is asserted as well as the silence:
    without that the test would also pass on a run where nothing happened at
    all, which is the vacuous-by-construction failure this suite has shipped
    before.
    """
    monkeypatch.setattr(model_engine, "_scale", lambda *a, **k: 1e9)
    frames, sink = _collect()
    token = model_engine.PROGRESS_SINK.set(sink)
    try:
        report = ModelEngine.run_tournament(
            _profile(signal_csv, "churn", 300), {"maxRamMb": 4096, "maxTimeMin": 0.25})
    finally:
        model_engine.PROGRESS_SINK.reset(token)

    assert report["error"] is None
    assert report["candidates"], "no candidate was even considered; nothing was tested"
    for c in report["candidates"]:
        assert c["status"] in ("exceeded_ram", "timeout"), c
        assert "not run:" in (c["reason"] or ""), (
            f"{c['name']} was refused for another reason than the pre-flight gates: {c}")
        assert "trained" not in c, "a refused candidate must not be marked trained"
    assert report["selected"] is None
    assert frames == [], f"a candidate that never trained was streamed anyway: {frames}"


def test_a_candidate_that_does_train_is_streamed_with_the_ladder_position(
    signal_csv, no_llm,
):
    """The other direction: the silence above is a refusal, not a dead emitter.

    The pair is the whole guard. Alone, the test above passes just as happily
    against an emitter someone deleted.
    """
    frames, sink = _collect()
    token = model_engine.PROGRESS_SINK.set(sink)
    try:
        report = ModelEngine.run_tournament(
            _profile(signal_csv, "churn", 300), {"maxRamMb": 4096, "maxTimeMin": 5})
    finally:
        model_engine.PROGRESS_SINK.reset(token)

    trained = [c["name"] for c in report["candidates"] if c.get("trained")]
    assert trained, f"nothing trained, so this proves nothing: {report['candidates']}"
    started = [f for f in frames if f["phase"] == "candidate_started"]
    finished = [f for f in frames if f["phase"] == "candidate_finished"]
    assert [f["candidate"] for f in started] == trained
    assert [f["candidate"] for f in finished] == trained, (
        "every announced candidate must also be closed out, or the panel keeps a "
        "row in flight for ever")
    ladder_size = len(model_engine._candidates(report["task"]))
    for frame in started + finished:
        assert frame["candidateCount"] == ladder_size
        assert 1 <= frame["candidateIndex"] <= ladder_size
        assert frame["kind"] in PROGRESS_KINDS
        # The CV phase reads no position off the clones it fits, so it may
        # neither report one nor promise a curve that cannot arrive.
        assert frame["iteration"] is None
        assert frame["kind"] != "per_iteration", (
            f"a candidate frame claims live iterations: {frame}")
    # A score is reported only where one was measured; `None` stays `None`.
    by_name = {c["name"]: c for c in report["candidates"]}
    for frame in finished:
        assert frame["score"] == by_name[frame["candidate"]]["mean"]


# ---------------------------------------------------------------------------
# 6. It survives the thread boundary
# ---------------------------------------------------------------------------
async def test_the_sink_survives_asyncio_to_thread_but_not_a_bare_thread():
    """`asyncio.to_thread` copies the context; `threading.Thread` does not.

    Both halves matter. The first is why a ContextVar can reach a tournament
    running off-thread without five other files forwarding a callback. The
    second is why `_fit_with_progress` hands its watcher the sink it captured
    instead of letting the watcher read the ContextVar itself — that read would
    find the default `None` and drop every per-iteration frame in silence.
    """
    frames, sink = _collect()
    model_engine.PROGRESS_SINK.set(sink)

    def worker() -> None:
        model_engine._send(model_engine.PROGRESS_SINK.get(), phase="probe")

    await asyncio.to_thread(worker)
    assert [f["phase"] for f in frames] == ["probe"], (
        "the sink did not cross asyncio.to_thread, so the tournament runs blind")

    frames.clear()
    bare = threading.Thread(target=worker)
    bare.start()
    bare.join(timeout=5)
    assert frames == [], (
        "a bare thread inherited the context — if that ever becomes true, the "
        "capture in _fit_with_progress is merely redundant, not wrong")


async def test_a_frame_from_the_training_thread_reaches_a_subscriber():
    """The route's sink: called off-thread, delivered on the loop, one frame out."""
    project = "proj-training-progress"
    queue: asyncio.Queue = asyncio.Queue()
    W.active_event_queues[project] = [queue]
    try:
        sink = W._training_progress_sink(project, asyncio.get_running_loop())
        await asyncio.to_thread(sink, {
            "phase": "refit", "kind": "per_iteration", "iteration": 7,
            "iterationTotal": 100,
        })
        payload = json.loads(await asyncio.wait_for(queue.get(), timeout=5))
    finally:
        W.active_event_queues.pop(project, None)
        W.active_workflows.pop(project, None)

    assert payload["event"] == "training_progress"
    progress = payload["data"]["trainingProgress"]
    assert progress["iteration"] == 7 and progress["iterationTotal"] == 100
    assert progress["kind"] in PROGRESS_KINDS


def test_the_agent_path_installs_the_sink_before_it_goes_off_thread():
    """The one wire nothing else exercises: `run_agent_execution` sets the sink.

    Every other test here reaches the engine directly, so all of them pass with
    this line deleted and the product streams nothing. `code_text` because the
    comment above that line names both symbols in prose, and a guard that
    matches its own explanation is a failure this suite has shipped repeatedly.
    """
    src = code_text(inspect.getsource(W.run_agent_execution))
    assert "PROGRESS_SINK.set" in src, "the agent path never installs a progress sink"
    assert "_training_progress_sink" in src
    assert src.index("PROGRESS_SINK.set") < src.index("to_thread"), (
        "the sink must be installed before agent.run goes off-thread: "
        "asyncio.to_thread copies the context once, at the crossing")
