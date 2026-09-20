"""WAVE 4 ITEMS 4 AND 5 — the work the harness finished, delivered to a reader.

THE DEFECT ITEM 4 CLOSES, in one sentence: three Wave 3 builds — the conclusion
skeleton, the sufficiency gate and the partial report — were each built, tested,
measured and committed, and TOGETHER THEY DELIVERED NOTHING. `conclude` built a
`Conclusion` at the finish seam, took its `.statement`, and dropped the object 68
lines above the call to `partial_report.build`, which declares
`conclusions: Sequence[Conclusion] = ()` and was called without it. Every
conclusion branch in that report — the adjudicated verdicts, the engine's own
caveats, the unsettled line — has run over an empty tuple on every run this
system has ever performed.

And one level further out, the report itself: `LoopResult.partial` is assigned on
every door and `LoopResult.to_dict()` did not mention it, so the only reader who
could ever see it was whoever held the object inside the process. The API answers
by spreading `to_dict()`. The benchmark writer builds its own dict and does not
ask for it. A report composed without a model, on every run, reaching nobody.

THE DEFECT ITEM 5 CLOSES: `_route` opened with `if not self.plan_steps: return
None`, so on a run that filed no plan the router was not wrong, it was OFF — and
`routeLog: None` is then indistinguishable from "the harness looked and had
nowhere to send this run". The bootstrap is ADVISORY and stays advisory: the plan
route is right 42.9% of 212 measured turns and constraining would have overruled
the run on 57.1%, and nothing here claims to beat that arithmetic.

TWO DOMAINS, NO SHARED VOCABULARY, per the generalization gate:

  * `pyrotechnics` — shell diameter against the burst altitude of a lift charge;
  * `subtitling`   — caption line length against a viewer's read-through time.

Both invented here. The tool names are common to both because the tools are the
thing under test; no other noun is.
"""
from __future__ import annotations

import inspect

import pytest

from app.engines import agent_loop, conclude
from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import Evidence, EvidenceKind
from app.engines.planner import Plan, PlanStep

# --- the two domains -------------------------------------------------------
DOMAINS = {
    "pyrotechnics": {
        "objective": "Does shell diameter change the burst altitude of a lift charge?",
        "dataset": "data/lift_charges.csv",
        "feature": "shell_diameter_mm",
        "target": "burst_altitude_m",
    },
    "subtitling": {
        "objective": "Does caption line length change a viewer's read-through time?",
        "dataset": "data/captions.csv",
        "feature": "line_length_chars",
        "target": "read_through_ms",
    },
}
DOMAIN_IDS = sorted(DOMAINS)


def _robustness(domain: str) -> dict:
    """What `multivariate.analyse` attaches, in the shape `tests_run` carries.

    Hand-built rather than computed, so the test owns the verdict word and the
    figures and can assert on both. The SHAPE is `sensitivity.robustness()`'s —
    `conclude.from_robustness` reads `verdict` and `primary`, and a shape that
    drifted from the producer would be tested here and nowhere real.
    """
    d = DOMAINS[domain]
    return {
        "status": "ok",
        "verdict": "REVERSAL",
        "primary": {"estimate": 0.4142135, "p_value": 0.0031, "n": 311,
                    "feature": d["feature"], "target": d["target"]},
        "refits": 6,
    }


def _loop(pid: str, domain: str, **kw) -> AgentLoop:
    return AgentLoop(pid, dataset_path=DOMAINS[domain]["dataset"],
                     save_pipeline=False, **kw)


class _Scripted:
    """Answers with fixed actions, then finishes."""

    def __init__(self, actions=()):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, **k):
        from app.engines.llm import CompletionResult

        if self._actions:
            return CompletionResult(ok=True, source="model", data=self._actions.pop(0))
        return CompletionResult(ok=True, source="model",
                                data={"thought": "done", "tool": "finish",
                                      "answer": "nothing further was measured"})


@pytest.fixture()
def workspace(temp_workspace):
    """A project holding one small CSV, per domain."""
    def _make(domain: str, suffix: str = "") -> str:
        pid = f"proj-wiring-{domain}{suffix}"
        data = temp_workspace / pid / "data"
        data.mkdir(parents=True, exist_ok=True)
        name = DOMAINS[domain]["dataset"].split("/")[-1]
        rows = ["a,b"] + [f"{i},{i % 3}" for i in range(40)]
        (data / name).write_text("\n".join(rows), encoding="utf-8")
        return pid
    return _make


@pytest.fixture()
def fresh_store(monkeypatch):
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)


def _sources(report: dict) -> list[str]:
    """Every `source` in the report, whichever section it sits in."""
    return [str(i.get("source") or "")
            for key in ("established", "open")
            for i in (report.get(key) or [])]


# ===========================================================================
# 1. ITEM 4 — THE CONCLUSIONS REACH THE REPORT
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_conclusion_the_run_built_reaches_the_partial_report(
        domain, workspace, fresh_store):
    """THE ARGUMENT THAT WAS NEVER PASSED, verified by running the seam.

    Driven through `run()` and not by calling `partial_report.build` directly:
    `build` has always accepted conclusions and has always been tested doing so.
    What was never true is that the LOOP handed it any, and setting the argument
    yourself proves the reader, never the writer.
    """
    pid = workspace(domain)
    loop = _loop(pid, domain, max_steps=2)
    loop.llm = _Scripted()
    # What a `test_hypothesis` step leaves behind. Seeded rather than computed
    # so the verdict under test is this file's, not a fitted model's.
    loop.tests_run.append({"feature": DOMAINS[domain]["feature"],
                           "target": DOMAINS[domain]["target"],
                           "p_value": 0.0031, "source": "test_hypothesis",
                           "robustness": _robustness(domain)})

    result = loop.run(DOMAINS[domain]["objective"],
                      dataset_path=DOMAINS[domain]["dataset"])

    assert result.partial is not None, "the report could not be built at all"
    sources = _sources(result.partial)
    assert any(s.startswith("conclude.from_robustness") for s in sources), (
        "the run built a conclusion and the report it composed does not carry "
        f"it; sources were {sources}"
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_conclusion_objects_are_reused_and_not_rebuilt(
        domain, workspace, fresh_store, monkeypatch):
    """ONE CONSTRUCTION PER ROBUSTNESS ROW. The second copy is the one that drifts.

    The cheap way to pass the argument was to build the conclusions again at the
    call site, which would put two expressions in one function in charge of
    deciding which tests have a robustness block and which ledger judges their
    figures. This counts the constructor calls: two rows in, two calls, not four.
    """
    calls = []
    real = conclude.from_robustness

    def counting(rob, ledger, **kw):
        calls.append(rob.get("verdict"))
        return real(rob, ledger, **kw)

    monkeypatch.setattr(conclude, "from_robustness", counting)

    pid = workspace(domain, "-reuse")
    loop = _loop(pid, domain, max_steps=2)
    loop.llm = _Scripted()
    for _ in range(2):
        loop.tests_run.append({"feature": DOMAINS[domain]["feature"],
                               "target": DOMAINS[domain]["target"],
                               "p_value": 0.0031, "source": "test_hypothesis",
                               "robustness": _robustness(domain)})

    result = loop.run(DOMAINS[domain]["objective"],
                      dataset_path=DOMAINS[domain]["dataset"])

    assert result.partial is not None
    assert len(calls) == 2, (
        f"two robustness rows produced {len(calls)} constructions; the answer "
        "and the report are reading two different builds of the same verdict"
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_report_the_harness_built_reaches_the_run_record(
        domain, workspace, fresh_store):
    """`to_dict` is the API's copy; a field the loop keeps to itself is a field
    the product does not have.

    `routeLog`, `divergence` and `preRegistration` are all in that dict for this
    reason. `partial` was not, so the one artifact the harness composes WITHOUT
    a model was the one artifact no caller could read.
    """
    pid = workspace(domain, "-record")
    loop = _loop(pid, domain, max_steps=2)
    loop.llm = _Scripted()
    loop.tests_run.append({"feature": DOMAINS[domain]["feature"],
                           "target": DOMAINS[domain]["target"],
                           "p_value": 0.0031, "source": "test_hypothesis",
                           "robustness": _robustness(domain)})

    result = loop.run(DOMAINS[domain]["objective"],
                      dataset_path=DOMAINS[domain]["dataset"])

    record = result.to_dict()
    assert "partial" in record, "the run record does not carry the partial report"
    assert record["partial"] == result.partial
    assert any(s.startswith("conclude.from_robustness")
               for s in _sources(record["partial"]))


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_figure_no_observation_carries_stays_out_of_the_prose(domain):
    """THE REFUSAL SURVIVES THE WIRING, which is the thing worth checking.

    Wiring the conclusions in sounds like a relaxation. It is not: the statement
    arrives at `partial_report` already censored by `conclude._say`, which drops
    any clause whose figures this run's ledger cannot vouch for. With nothing
    admitted, the estimate is not in the sentence and the quoted verdict WORD is
    what the reader gets.
    """
    from app.engines.antihallucination import EvidenceLedger

    c = conclude.from_robustness(_robustness(domain), EvidenceLedger())
    assert "0.4142135" not in (c.statement or "")
    assert c.verdict == "REVERSAL"


def test_the_seam_still_does_not_hand_the_report_the_live_ledger():
    """BUILDER-W8's measured omission, held.

    `build(..., ledger=self.ledger)` makes the report read the run's ledger
    AFTER `result.evidence_count` has recorded how big it was, and
    `test_a_count_that_could_not_be_taken_is_not_reported_as_zero` provokes its
    invariant by breaking the LAST read of the ledger in a run. Passing the
    conclusions is not a licence to pass the ledger with them, and the next
    person to touch this seam should have to delete this test to do it.

    Source-read, because the thing under test is an ABSENCE and no execution
    shows the absence of an argument.
    """
    src = inspect.getsource(agent_loop)
    seam = src[src.index("from app.engines.partial_report import build"):]
    seam = seam[:seam.index("return result")]
    code = "\n".join(line.split("#", 1)[0] for line in seam.splitlines())

    assert "conclusions=conclusions" in code, "the conclusions are not passed"
    assert "ledger=" not in code, (
        "the live ledger is handed to the report; W8 measured that this breaks "
        "the evidence count"
    )


# ===========================================================================
# 2. ITEM 5 — THE PLANLESS ROUTER BOOTSTRAP
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_run_that_filed_no_plan_is_still_routed(
        domain, workspace, fresh_store, monkeypatch):
    """`routeLog: None` on a planless run was a switch, not a judgement."""
    monkeypatch.setattr(AgentLoop, "_plan_for", lambda self, objective: None)

    pid = workspace(domain, "-planless")
    loop = _loop(pid, domain, max_steps=2)
    loop.llm = _Scripted()
    result = loop.run(DOMAINS[domain]["objective"],
                      dataset_path=DOMAINS[domain]["dataset"])

    assert not loop.plan_steps, "this test is meaningless if a plan was filed"
    assert result.route_log, "a planless run with a reachable grounding tool was routed nowhere"
    first = result.route_log[0]
    assert first["source"] == "bootstrap"
    assert first["action"] == "profile_dataset"
    assert first["planStep"] is None
    assert first["turn"] == 0


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_bootstrap_says_nothing_once_the_run_has_grounded_evidence(domain):
    """THE STATE GOAL, AND ITS END. The bootstrap owns the precondition for an
    analysis and never the analysis: the moment the ledger holds grounding it
    has nothing left to say, because without a plan there is nothing to sequence
    against and guessing the next step would be the prose-derived router this
    codebase measured at 18 selections where there was one.
    """
    loop = _loop(f"proj-wiring-goal-{domain}", domain)
    wide = {"profile_dataset", "rank_signals", "finish"}

    assert loop._bootstrap_route(wide, set())["action"] == "profile_dataset"

    loop.ledger.add(Evidence(EvidenceKind.DATASET_PROFILE,
                             f"{DOMAINS[domain]['feature']}: 311 rows", "step-0"))
    assert loop.ledger.has_grounding
    assert loop._bootstrap_route(wide, set()) is None


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_bootstrap_makes_the_same_two_exclusions_the_plan_route_makes(domain):
    """A tool that failed belongs to `recovery`; the router's opinion is worth
    one turn. Both measured for the plan route, both inherited here rather than
    re-argued."""
    loop = _loop(f"proj-wiring-excl-{domain}", domain)
    wide = {"profile_dataset", "rank_signals", "finish"}

    assert loop._bootstrap_route(wide, {"profile_dataset"})["action"] == "rank_signals"
    loop._route_passed["profile_dataset"] = {"turns": 1}
    assert loop._bootstrap_route(wide, set())["action"] == "rank_signals"
    # Nothing local and reachable left: silence, not a guess at a tool the turn
    # did not offer.
    assert loop._bootstrap_route({"finish", "run_python"}, set()) is None


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_filed_plan_still_owns_the_route(domain):
    """ONE SOURCE. The bootstrap is reached only through the door that used to
    return None, so a run with a plan cannot be routed by anything else."""
    plan = Plan(objective=DOMAINS[domain]["objective"], approach="measure it",
                steps=[PlanStep("rank_signals", "order the signals", "")])
    loop = _loop(f"proj-wiring-plan-{domain}", domain, plan=plan)

    route = loop._route({"profile_dataset", "rank_signals", "finish"}, [])
    assert route["source"] == "plan"
    assert route["action"] == "rank_signals", (
        "the bootstrap's own first choice overrode a filed plan"
    )


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_note_after_a_failed_call_never_says_planned_step_none(
        domain, workspace, fresh_store, monkeypatch):
    """A bootstrap route has no plan step, and the STILL-OPEN line used to
    interpolate the missing number into a sentence that reads as a fact."""
    monkeypatch.setattr(AgentLoop, "_plan_for", lambda self, objective: None)

    pid = workspace(domain, "-note")
    loop = _loop(pid, domain, max_steps=3)
    loop.llm = _Scripted([
        {"thought": "reading", "tool": "read_file", "path": "no/such/file.txt"},
    ])
    result = loop.run(DOMAINS[domain]["objective"],
                      dataset_path=DOMAINS[domain]["dataset"])

    failed = [s for s in result.steps if not s.ok]
    assert failed, "the scripted call has to fail for this to mean anything"
    note = failed[0].observation
    assert "planned step None" not in note
    if "STILL OPEN" in note:
        assert "STILL OPEN: profile_dataset is available" in note


def test_the_bootstrap_costs_the_model_nothing():
    """THE PROMPT IS NOT TOUCHED. Headroom under `ALPHA_RUN_CEILING` is 36
    tokens and a structured top-level field was priced at +644 to +1,225, so the
    only affordable router is one the preamble never mentions. The route reaches
    the model in exactly one place — an observation on a turn that had already
    failed — and the reachable set the prompt and the wire schema are built from
    is computed before `_route` is called and is not read back from it.
    """
    from tests.test_prompt_compression import ALPHA_RUN_CEILING

    src = inspect.getsource(AgentLoop._bootstrap_route)
    code = "\n".join(line.split("#", 1)[0] for line in src.splitlines())
    for forbidden in ("SYSTEM_RULES", "compressed_rules", "compressed_action_schema",
                      "reachable.add", "reachable -=", "reachable |="):
        assert forbidden not in code, f"the bootstrap reaches into the prompt via {forbidden}"

    assert agent_loop.preamble_tokens(agent_loop._ALWAYS_REACHABLE) <= ALPHA_RUN_CEILING
