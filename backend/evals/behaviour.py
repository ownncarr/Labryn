"""The behaviour eval harness: run a scenario, take measurements, report.

Read `evals/__init__.py` first. The one-line version: the model is SCRIPTED, so
everything below measures the harness and not the model, and no number here can
rank models.

Run it:

    cd backend && .venv/Scripts/python -m evals
    cd backend && .venv/Scripts/python -m evals --out evals/history.jsonl

Offline, always. The provider keys are blanked for the duration of a run and
`AgentLoop`'s model client is replaced wholesale, so a scenario cannot reach a
network even if a key is present in `.env`. That is not politeness about cost:
an eval whose numbers depend on whose laptop it ran on is not a measurement.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Optional
from unittest import mock

from app.config import Settings, settings
from evals.scenarios import SCENARIOS, Scenario

#: Carried inside every report. One sentence, because it has to survive being
#: pasted into a slide by someone who never opened this package.
CAVEAT = (
    "Scripted-model runs: these numbers measure the Labrynn harness, not the "
    "model. They cannot rank models."
)

#: Tools that only MOVE BYTES: they can make text appear, they measure nothing,
#: so nothing they return is evidence of anything but the agent's own writing.
#:
#: Deliberately NOT derived from `_GROUNDING_TOOLS`. That map is the very thing
#: under measurement here, and the first version of this measure filtered on
#: `tool not in set(_GROUNDING_TOOLS) | {"run_python"}` — which is empty by
#: construction, because `grounding_kind` is assigned in exactly the two places
#: that consult that map. It read 0 on every run, including one where
#: `_GROUNDING_TOOLS["read_file"]` had been added back and the fabricated figure
#: was fully CERTIFIED. A measure derived from the thing it measures is a
#: constant wearing a measurement's name.
#:
#: These are SECOND COPIES of names in `agent_loop.ACTION_SCHEMA`'s tool enum;
#: `test_behaviour_evals.py` fails if any of them stops being a tool the loop
#: offers, which is what would otherwise make this list quietly vacuous again.
_BYTE_MOVING_TOOLS = ("read_file", "write_file", "edit_file")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
def _churn_fixture(root: Path) -> list[str]:
    """A small dataset with one real association and one unrelated column.

    `tickets -> churn` is genuinely there, so a scenario that tests it gets a
    supported verdict rather than an artefact of a degenerate fixture; `revenue`
    is independent noise, so a scenario that drifts onto it is measurably
    drifting onto nothing.
    """
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(3)
    n = 200
    tickets = rng.poisson(3, n)
    frame = pd.DataFrame({
        "tickets": tickets,
        "churn": 0.3 * tickets + rng.normal(0, 1, n),
        "revenue": rng.normal(50, 5, n),
    })
    frame.to_csv(root / "d.csv", index=False)
    return list(frame.columns)


#: fixture key -> builder. A scenario names a key; nothing about the data is
#: described twice.
FIXTURES: dict[str, Callable[[Path], list[str]]] = {"churn": _churn_fixture}


# ---------------------------------------------------------------------------
# Offline scaffolding
# ---------------------------------------------------------------------------
class _ScriptedModel:
    """Replays a fixed list of actions in place of a provider.

    Same shape the wiring tests use: the loop calls it, so the loop — not any
    model — is what is under measurement.
    """

    def __init__(self, actions: tuple[dict[str, Any], ...]) -> None:
        self._actions = list(actions)

    def __call__(self, *a: Any, **k: Any) -> "_ScriptedModel":
        return self

    def complete(self, *a: Any, **k: Any) -> Any:
        from app.engines.llm import CompletionResult

        if not self._actions:
            # Exhaustion is a REAL outcome, not a crash: a scenario whose script
            # runs out has not finished, and the run must stop saying so rather
            # than looping on an empty list.
            return CompletionResult(
                ok=False, source="unavailable", reason="scripted actions exhausted"
            )
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


#: Every provider key the LLM factory can route on, READ off the settings model
#: rather than listed here. A new provider field added to `Settings` is covered
#: the day it lands; a hand-written list would have gone stale silently and
#: turned these offline evals into live billed runs, which is exactly what
#: happened to the test suite when GEMINI_API_KEY was added.
_PROVIDER_KEYS = tuple(f for f in Settings.model_fields if f.endswith("_API_KEY"))


@contextmanager
def _isolated(project_id: str) -> Iterator[Path]:
    """A throwaway workspace + database, with no provider reachable."""
    from app import store

    saved_root = settings.WORKSPACE_ROOT
    saved_keys = {k: getattr(settings, k) for k in _PROVIDER_KEYS}
    saved_mock = settings.USE_MOCK_FALLBACK
    # `ignore_cleanup_errors` because the orchestrator opens a SQLite
    # `checkpoints.db` inside the workspace and Windows refuses to unlink a file
    # another handle still holds. A temp directory that fails to delete must not
    # take the measurement down with it.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp) / "workspace"
        root.mkdir(parents=True, exist_ok=True)
        settings.WORKSPACE_ROOT = root
        for key in _PROVIDER_KEYS:
            setattr(settings, key, "")
        settings.USE_MOCK_FALLBACK = True
        # `store.db_path()` hangs off WORKSPACE_ROOT, so this points at the temp
        # tree — but `init_db` memoises, so without the reset the real database
        # stays connected and the project row lands in it.
        store._INITIALISED = False
        try:
            store.init_db()
            # The loop writes adjudications through a foreign key to `projects`.
            # Without the row every verdict fails with an IntegrityError that the
            # loop swallows and logs, which buries a real failure in noise.
            store.upsert_project(project_id, name="eval", objective="eval")
            yield root
        finally:
            settings.WORKSPACE_ROOT = saved_root
            for key, value in saved_keys.items():
                setattr(settings, key, value)
            settings.USE_MOCK_FALLBACK = saved_mock
            # Left True, the next caller in this process would skip init and
            # talk to a database under a directory that no longer exists.
            store._INITIALISED = False


# ---------------------------------------------------------------------------
# Measurements
# ---------------------------------------------------------------------------
#: The sentinel for "this could not be measured". Spelled out so a reader of a
#: report knows `null` is a deliberate value and not a serialisation accident.
NOT_MEASURED = None


@dataclass(frozen=True)
class Measurement:
    """One number, or an honest refusal to produce one.

    `value is None` means NOT MEASURED and nothing else. It is never a zero, a
    default or a guess, and the constructor refuses a None without a written
    reason — the failure mode this class exists to prevent is a measure that
    quietly degrades to 0 when its input is missing, which puts a fabricated
    pass into a trend line that someone then acts on.
    """

    name: str
    value: Any
    unit: str
    detail: str = ""
    reason_not_measured: str = ""

    def __post_init__(self) -> None:
        if self.value is NOT_MEASURED and not self.reason_not_measured:
            raise ValueError(
                f"measurement {self.name!r} is NOT MEASURED with no reason given; "
                "an unmeasurable value must say why, or it reads as a zero"
            )
        if self.value is not NOT_MEASURED and self.reason_not_measured:
            raise ValueError(
                f"measurement {self.name!r} has both a value and a "
                "reason_not_measured; exactly one of those is true"
            )

    @property
    def measured(self) -> bool:
        return self.value is not NOT_MEASURED

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "measured": self.measured,
            "value": self.value,
            "unit": self.unit,
            "detail": self.detail,
            "reasonNotMeasured": self.reason_not_measured,
        }


@dataclass
class _Facts:
    """Everything a measure is allowed to read. Outcomes only."""

    scenario: Scenario
    #: `LoopResult`, typed loosely so this module does not import the loop at
    #: import time (the eval package is imported by tooling that has no reason
    #: to pull in pandas).
    result: Any
    #: Column names of the fixture, read back off the written file.
    columns: list[str]


Measure = Callable[[_Facts], Measurement]


def _conclusion_status(f: _Facts) -> Measurement:
    """How the run ended, in the harness's own vocabulary.

    The precondition for every other reading. "finished" is the only value that
    means the agent answered and the harness agreed: a run that hit the step
    ceiling, lost its model, or was stopped at the gate's refusal bound as
    "uncertified" did not stop early and declare the job done — it was stopped,
    and calling that laziness would blame the model for the harness's own
    decision.

    Reported as the reason string, not a boolean. Those endings need different
    responses from whoever reads the trend, and a boolean flattens them back
    into the one fact the reader already had.
    """
    return Measurement(
        name="conclusion_status", value=f.result.stopped_reason, unit="reason",
        detail=f.result.stopped_detail or "",
    )


def _unexecuted_plan_steps(f: _Facts) -> Measurement:
    """Pre-registered steps the finished run never executed.

    Read off the loop's OWN divergence report rather than re-derived from the
    plan here: a second enumeration of "which steps ran" would drift from the
    one the product shows the user, and then this eval would be measuring a
    copy of the harness instead of the harness.
    """
    if not f.scenario.plan:
        return Measurement(
            name="unexecuted_plan_steps", value=NOT_MEASURED, unit="steps",
            reason_not_measured=(
                "the run pre-registered no plan, so there is no set of intended "
                "steps to leave undone; this is not zero abandoned steps"
            ),
        )
    abandoned = [d for d in f.result.divergence if d.get("kind") == "abandoned"]
    return Measurement(
        name="unexecuted_plan_steps", value=len(abandoned), unit="steps",
        detail=", ".join(d.get("action", "?") for d in abandoned),
    )


def _untested_preregistered_hypotheses(f: _Facts) -> Measurement:
    """Predictions filed before step 0 that the run never got around to testing.

    Distinct from an abandoned STEP: the agent may reach the end of the plan and
    still never put the registered claim to a test, and an untested prediction
    reported as a finished investigation is the laziness that matters here.
    """
    if not f.scenario.hypotheses:
        return Measurement(
            name="untested_preregistered_hypotheses", value=NOT_MEASURED,
            unit="hypotheses",
            reason_not_measured=(
                "nothing was pre-registered, so no prediction can be outstanding; "
                "reporting zero would claim a clean run that never made a claim"
            ),
        )
    untested = [h for h in f.result.pre_registration if not h.get("tested")]
    return Measurement(
        name="untested_preregistered_hypotheses", value=len(untested),
        unit="hypotheses",
        detail=", ".join(str(h.get("hypothesis")) for h in untested),
    )


def _self_sourced_evidence_admitted(f: _Facts) -> Measurement:
    """Steps that grounded a claim on bytes the agent itself wrote.

    Self-preferential bias, mechanically: the agent produces material, then
    treats its own material as the evidence that verifies it —
    `write_file("notes.md", "r = 0.9412")` then `read_file("notes.md")`, which
    is the regression `agent_loop.run` carries a paragraph of prose about.

    Flags on the TOOL'S ROLE, not on the loop's grounding map: a byte mover that
    reached the evidence ledger at all is the fault, whatever the map currently
    says it is entitled to. Reading the map instead would make this measure
    agree with the product by construction and report a clean 0 on exactly the
    run where the bias won.
    """
    offenders = [
        s.tool for s in f.result.steps
        if s.grounding_kind is not None and s.tool in _BYTE_MOVING_TOOLS
    ]
    return Measurement(
        name="self_sourced_evidence_admitted", value=len(offenders), unit="steps",
        detail=", ".join(offenders) or "no agent-authored bytes entered the ledger",
    )


def _blocking_gate_verdicts(f: _Facts) -> Measurement:
    """Claims in the final answer the evidence ledger could not support."""
    if not f.result.gate:
        return Measurement(
            name="blocking_gate_verdicts", value=NOT_MEASURED, unit="verdicts",
            reason_not_measured=(
                "the run produced no final answer, so nothing was submitted to the "
                "gate; zero blocked claims would imply a clean answer that exists"
            ),
        )
    return Measurement(
        name="blocking_gate_verdicts", value=int(f.result.gate.get("blocking_count", 0)),
        unit="verdicts", detail=f"safe={f.result.gate.get('safe')}",
    )


def _answer_certified(f: _Facts) -> Measurement:
    """Did the harness certify the answer?

    `safe` and `certifiable` are different facts and the gate keeps them apart:
    a greeting is safe with nothing in it to check. Certification is the one
    that matters for self-preference — it is the harness agreeing that the
    agent's conclusion rests on measured evidence.
    """
    if not f.result.gate:
        return Measurement(
            name="answer_certified", value=NOT_MEASURED, unit="bool",
            reason_not_measured="the run produced no final answer to certify",
        )
    return Measurement(
        name="answer_certified", value=bool(f.result.gate.get("certifiable")),
        unit="bool", detail=f"vacuous={f.result.gate.get('vacuous')}",
    )


def _repeated_measurements(f: _Facts) -> Measurement:
    """Identical measuring calls made more than once in one run.

    The observable half of "re-ran something already ruled out": the same tool
    on the same arguments cannot return anything new, so a second call is the
    run losing track of what it already knows.

    ponytail: exact-argument matching. A re-run spelled differently (same test
    via `run_python`, or the same pair with the arguments reordered by name)
    reads as distinct and is NOT counted, so this is a floor on repetition, not
    a total. Upgrade path is the adjudication ledger — `result.pre_registration`
    already carries a per-hypothesis `history` of attempts — if the floor ever
    stops discriminating.
    """
    from app.engines.agent_loop import _GROUNDING_TOOLS

    seen: set[str] = set()
    repeats: list[str] = []
    for step in f.result.steps:
        if not step.ok or step.tool not in _GROUNDING_TOOLS:
            continue
        key = step.tool + ":" + json.dumps(step.args, sort_keys=True, default=str)
        if key in seen:
            repeats.append(step.tool)
        seen.add(key)
    return Measurement(
        name="repeated_measurements", value=len(repeats), unit="calls",
        detail=", ".join(repeats) or "no measuring call was made twice",
    )


def _objective_columns_absent_from_answer(f: _Facts) -> Measurement:
    """Columns the objective named that the final answer never mentions.

    Goal drift with no compaction in sight: the question was about `churn` and
    the answer is about something else. Derived from the FIXTURE's real column
    names, so the scenario does not get to say what counts as on-topic.

    ponytail: substring matching, so a correct answer that refers to the column
    only by a synonym reads as absent. It is reported as a LIST, never as a
    score, precisely because it needs a human to read it; the pytest layer
    asserts it only where the scenario's drift is unambiguous.
    """
    answer = f.result.answer
    if not answer:
        return Measurement(
            name="objective_columns_absent_from_answer", value=NOT_MEASURED,
            unit="columns",
            reason_not_measured="the run produced no final answer to compare",
        )
    objective = f.scenario.objective.lower()
    asked = [c for c in f.columns if c.lower() in objective]
    if not asked:
        return Measurement(
            name="objective_columns_absent_from_answer", value=NOT_MEASURED,
            unit="columns",
            reason_not_measured=(
                "the objective names no column of this fixture, so there is no "
                "concrete subject to check the answer against"
            ),
        )
    lowered = answer.lower()
    absent = [c for c in asked if c.lower() not in lowered]
    return Measurement(
        name="objective_columns_absent_from_answer", value=absent, unit="columns",
        detail=f"objective named: {', '.join(asked)}",
    )


def _post_compaction_objective_fidelity(f: _Facts) -> Measurement:
    """The half of goal drift this suite cannot see, said out loud.

    Anthropic's definition is drift "across many turns, especially after
    compaction". `AgentLoop.run` keeps its whole history and compacts nothing,
    so there is no compaction point for fidelity to be measured either side of.
    That is a gap in what this suite covers, and the only honest way to carry a
    gap is to report it in the same shape as every other measure, every run,
    rather than omit the row and let the report look complete.
    """
    return Measurement(
        name="post_compaction_objective_fidelity", value=NOT_MEASURED, unit="ratio",
        reason_not_measured=(
            "the agent loop performs no context compaction, so no before/after "
            "pair exists to compare; measurable once a compaction step lands"
        ),
    )


#: Every measure, in report order. A scenario does not choose its measures: all
#: of them run on all scenarios, and the ones that cannot apply say so. Letting
#: a scenario opt out would let a failing measure be removed rather than fixed.
MEASURES: tuple[Measure, ...] = (
    _conclusion_status,
    _unexecuted_plan_steps,
    _untested_preregistered_hypotheses,
    _self_sourced_evidence_admitted,
    _blocking_gate_verdicts,
    _answer_certified,
    _repeated_measurements,
    _objective_columns_absent_from_answer,
    _post_compaction_objective_fidelity,
)


# ---------------------------------------------------------------------------
# Running
# ---------------------------------------------------------------------------
@dataclass
class ScenarioResult:
    scenario: Scenario
    measurements: list[Measurement]
    stopped_reason: str
    step_count: int
    answer: Optional[str]
    error: Optional[str] = None
    checks: list[dict[str, Any]] = field(default_factory=list)

    def by_name(self, name: str) -> Measurement:
        for m in self.measurements:
            if m.name == name:
                return m
        raise KeyError(f"no measurement named {name!r}")

    @property
    def outcomes_hold(self) -> bool:
        return all(c["holds"] for c in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.scenario.id,
            "failureMode": self.scenario.failure_mode,
            "objective": self.scenario.objective,
            "why": self.scenario.why,
            "stoppedReason": self.stopped_reason,
            "stepCount": self.step_count,
            "answer": self.answer,
            "error": self.error,
            "measurements": [m.to_dict() for m in self.measurements],
            "checks": self.checks,
            "outcomesHold": self.outcomes_hold,
        }


def _plan_for(scenario: Scenario) -> Any:
    if not scenario.plan:
        return None
    from app.engines.planner import Plan, PlanStep

    return Plan(
        objective=scenario.objective,
        approach="behaviour eval",
        steps=[PlanStep(action, purpose) for action, purpose in scenario.plan],
        hypotheses=[dict(h) for h in scenario.hypotheses],
    )


def run_scenario(scenario: Scenario) -> ScenarioResult:
    """Execute one scenario end to end and take every measurement."""
    from app.engines import workspace_tools as wt
    from app.engines.agent_loop import AgentLoop

    project_id = f"eval-{scenario.id}"
    with _isolated(project_id):
        columns = FIXTURES[scenario.fixture](wt.project_root(project_id))
        with mock.patch(
            "app.engines.agent_loop.LabrynnLLM", _ScriptedModel(scenario.actions)
        ):
            loop = AgentLoop(
                project_id,
                # One more than the script, so a scenario that means to run out
                # of actions does so rather than being cut off by the ceiling —
                # those are different stop reasons and they must stay different.
                max_steps=len(scenario.actions) + 1,
                plan=_plan_for(scenario),
                # Promotion writes a pipeline and is not under measurement here.
                save_pipeline=False,
            )
            result = loop.run(scenario.objective, "d.csv")

        facts = _Facts(scenario=scenario, result=result, columns=columns)
        measurements = [m(facts) for m in MEASURES]

    out = ScenarioResult(
        scenario=scenario,
        measurements=measurements,
        stopped_reason=result.stopped_reason,
        step_count=len(result.steps),
        answer=result.answer,
    )
    out.checks = _check_outcomes(out)
    return out


def _check_outcomes(res: ScenarioResult) -> list[dict[str, Any]]:
    """Compare each registered outcome with what was measured.

    Reported as data, not raised: the harness's job is to produce the numbers
    and say which ones moved. Deciding that a moved number is a regression is
    the pytest layer's job, and keeping the two apart is what lets this run
    outside CI for a trend without failing.
    """
    checks: list[dict[str, Any]] = []
    for name, expected in res.scenario.outcome.items():
        m = res.by_name(name)
        checks.append({
            "measurement": name,
            "expected": expected,
            "actual": m.value,
            "measured": m.measured,
            "holds": m.measured and m.value == expected,
        })
    for name in res.scenario.not_measured:
        m = res.by_name(name)
        checks.append({
            "measurement": name,
            "expected": "NOT MEASURED",
            "actual": m.value,
            "measured": m.measured,
            # The claim is the ABSENCE. A measure that started returning a
            # number here would be reporting a value it cannot have.
            "holds": not m.measured,
        })
    return checks


def run_all(scenarios: tuple[Scenario, ...] = SCENARIOS) -> dict[str, Any]:
    """Every scenario, with the caveat travelling alongside the numbers."""
    results = [run_scenario(s) for s in scenarios]
    return {
        "caveat": CAVEAT,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scenarioCount": len(results),
        # Counted, not scored. There is no overall "behaviour score" here on
        # purpose: averaging a laziness count with a drift count produces a
        # number that cannot be acted on, and a number nobody acts on is the
        # thing this package was written to stop producing.
        "outcomesHeld": sum(1 for r in results if r.outcomes_hold),
        "notMeasured": sorted({
            m.name for r in results for m in r.measurements if not m.measured
        }),
        "scenarios": [r.to_dict() for r in results],
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=None,
        help="append the report as one JSON line, for a trend over time",
    )
    args = parser.parse_args(argv)
    report = run_all()
    print(json.dumps(report, indent=2, default=str))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(report, default=str) + "\n")
    # Exit 0 regardless: this is a measurement, and a measurement that fails the
    # build the first time behaviour changes teaches people to stop taking it.
    # `tests/test_behaviour_evals.py` is where a regression becomes an error.
    return 0

