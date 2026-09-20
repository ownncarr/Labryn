"""A run that stopped still owes an account of itself, and no model is available to give it.

WHY THIS FILE EXISTS. The provider is on the critical path twice -- once for the
research and once for the write-up -- so its failure destroys work that was
already finished. `agent_loop._partial_answer` is this codebase's existing
answer and it is a MEASUREMENT DUMP: it quotes raw step observations, returns
None when nothing grounded, reads nothing from the run graph, and cannot be
called by anything that is not an `AgentLoop`. Items 2 and 9 ask for the other
thing: established / open / why-stopped / next-action / evidence-links, derived
from the graph, callable by anyone, with no model in the loop.

THE INVARIANTS, and they are the whole file:

  1. NO MODEL IS CALLED. Proved twice over: every provider key is cleared (so
     `_any_key()` is False and `get_llm()` hands back the MOCK, which is what a
     keyless .env actually produces) and a tripwire is installed on the factory
     and on the client, so even the mock cannot be reached.
  2. THE REPORT'S OWN PROSE SURVIVES THE GATE THAT JUDGES THE MODEL. A partial
     report is prose the harness authors, and BUILDER-W3 measured
     `moat_sentence` blocking 13 of 13 figures for exactly this reason.
  3. EVERY FIELD NAMES ITS PRODUCER. Nothing here re-classifies a stop, an
     abandonment or a verdict.
  4. THE NEXT ACTION IS DERIVED FROM STATE. `test_the_next_action_is_never_a_
     tool_name_found_in_the_run_s_own_text` is BUILDER-S2's 1-in-18 measurement
     turned into a regression.
  5. WHAT REMAINS OPEN IS NOT THE COMPLEMENT OF `settled`.

TWO DOMAINS, NO SHARED VOCABULARY (GATE 2). A ferry service and a mushroom
farm. Every structural assertion runs in both. Checked mechanically: none of
`berth`, `gangway`, `slipway`, `deckhand`, `sailing`, `tide_window`, `flush_id`,
`sawdust`, `spawn_run`, `fruiting`, `mycelium`, `colonisation` occurs anywhere
in `app/` or `tests/` outside this file, and neither set shares a word with the
water-pressure/photometry, bicycle/vineyard, cold-chain/library, orchard/kiln,
grain-elevator/dental or cormorant/obsidian pairs already used here. The two
runs stop at DIFFERENT doors carrying DIFFERENT failures, so a rule that keyed
on one door's word fails the other.
"""
from __future__ import annotations

import pytest

from app import store
from app.engines import conclude as C
from app.engines import partial_report as P
from app.engines import run_graph as rg
from app.engines.antihallucination import (
    AntiHallucinationEngine, Evidence, EvidenceKind, EvidenceLedger)


# ---------------------------------------------------------------------------
# Two domains. Same shape, no shared noun, DIFFERENT doors.
# ---------------------------------------------------------------------------
class Domain:
    def __init__(self, name, project, question, source, source_rows, derived,
                 derived_rows, unit_col, outcome_col, rows, stopped_reason,
                 abandoned_action, failed_tool, statistic, p_value):
        self.name, self.project, self.question = name, project, question
        self.source, self.source_rows = source, source_rows
        self.derived, self.derived_rows = derived, derived_rows
        self.unit_col, self.outcome_col, self.rows = unit_col, outcome_col, rows
        self.stopped_reason = stopped_reason
        self.abandoned_action, self.failed_tool = abandoned_action, failed_tool
        #: Deliberately different SHAPES across the two domains -- a negative
        #: statistic against a positive one, a four-digit sample against a
        #: three-digit one -- so a rule that keyed on a particular value fails
        #: one of them.
        self.statistic, self.p_value = statistic, p_value

    def ledger(self) -> EvidenceLedger:
        led = EvidenceLedger()
        led.add(Evidence(
            EvidenceKind.DATASET_PROFILE, f"rows: {self.rows}",
            ref_id="step-0:profile_dataset",
            meta={"rowCount": self.rows, "columns": [self.unit_col, self.outcome_col]}))
        return led


FERRY = Domain(
    "ferry", "proof-ferry",
    "which berth loses the most turnaround time to tide_window overruns",
    "data/berth_turnarounds.csv",
    "berth_id,tide_window,sailing_delay_min\nB1,ebb,17\nB2,flood,4\n",
    "derived/delay_by_berth.csv", "berth_id,sailing_delay_min\nB1,17\nB2,4\n",
    unit_col="berth_id", outcome_col="sailing_delay_min", rows=812,
    stopped_reason="model_unavailable",
    abandoned_action="screen_leakage", failed_tool="map_relationships",
    statistic=-0.2417, p_value=0.0031)

SHROOM = Domain(
    "mushroom", "proof-shroom",
    "which sawdust block gave the shortest spawn_run before fruiting",
    "data/spawn_blocks.csv",
    "flush_id,sawdust_batch,spawn_run_days\nF1,b7,21\nF2,b9,34\n",
    "derived/spawn_by_flush.csv", "flush_id,spawn_run_days\nF1,21\nF2,34\n",
    unit_col="flush_id", outcome_col="spawn_run_days", rows=1463,
    stopped_reason="provider_unreachable",
    abandoned_action="rank_signals", failed_tool="inspect_rows",
    statistic=0.5108, p_value=0.00042)

DOMAINS = [pytest.param(FERRY, id="ferry"), pytest.param(SHROOM, id="mushroom")]


# ---------------------------------------------------------------------------
# The run, recorded the way both execution paths record one.
# ---------------------------------------------------------------------------
class _Step:
    """Duck-typed, deliberately not `agent_loop.Step`: the recorder is
    duck-typed so the pipeline path can feed it, and importing the class would
    hide a coupling the design does not have."""

    def __init__(self, index, tool, args, ok=True, produced=(), error_class=None,
                 grounding_kind=None, duration_sec=0.25):
        self.index, self.tool, self.args, self.ok = index, tool, dict(args), ok
        self.produced = list(produced)
        self.error_class, self.grounding_kind = error_class, grounding_kind
        self.duration_sec = duration_sec


class _Result:
    def __init__(self, answer, steps, stopped_reason, divergence=(), gate=None):
        self.answer, self.steps = answer, steps
        self.run_status = "partial"
        self.stopped_reason, self.stopped_detail = stopped_reason, None
        self.state, self.usage, self.gate = {}, {}, gate
        self.evidence_count, self.gate_refusals = len(steps), 0
        self.divergence = list(divergence)


def _write(root, project, rel, text):
    path = root / project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _drive(root, d: Domain, *, run_id="run-1", abandon_reason=rg.UNEXPLAINED,
           extra_divergence=(), gate=None, stopped_reason=None):
    """One whole run: a grounded read, a transform that writes a file, a failed
    step, an abandoned plan step -- and a door."""
    _write(root, d.project, d.source, d.source_rows)
    rg.record_request(run_id, d.project, d.question, dataset_path=d.source)

    read = _Step(0, "profile_dataset", {"file_path": d.source},
                 grounding_kind="dataset_profile")
    rg.record_agent_step(run_id, d.project, read)

    _write(root, d.project, d.derived, d.derived_rows)
    transform = _Step(1, "transform_data",
                      {"dataset_path": d.source, "output_path": d.derived},
                      produced=[d.derived])
    rg.record_agent_step(run_id, d.project, transform)

    failed = _Step(2, d.failed_tool, {"dataset_path": d.source}, ok=False,
                   error_class="ValueError")
    rg.record_agent_step(run_id, d.project, failed)

    # SUCCEEDED AND GROUNDED NOTHING. The model wrote this script, so what it
    # printed is the model's word; the ledger admitted none of it.
    ran = _Step(3, "run_python", {"code": "print('ok')"})
    rg.record_agent_step(run_id, d.project, ran)

    divergence = [{
        "kind": "abandoned", "planStep": 3, "action": d.abandoned_action,
        "purpose": "check the comparison holds", "reason": abandon_reason,
        "detail": (f"Planned step 3 ({d.abandoned_action}) was never executed. "
                   "The conclusions therefore rest on less than the plan proposed."),
    }] + list(extra_divergence)
    result = _Result(
        # The run's own text NAMES TOOLS IT CORRECTLY DECLINED, under the exact
        # heading BUILDER-S2 measured. Nothing may pick a next action out of it.
        f"Unavailable / blocked paths: {d.abandoned_action}, run_python, web_search.",
        [read, transform, failed], stopped_reason or d.stopped_reason,
        divergence=divergence, gate=gate)
    rg.record_result(run_id, d.project, result, d.question)
    return result


@pytest.fixture
def graphed(temp_workspace):
    """`temp_workspace` moves the workspace AND the database; the store's
    process global is what this has to clear. See `conftest.temp_workspace`."""
    store._INITIALISED = False
    store.init_db()
    return temp_workspace


# ---------------------------------------------------------------------------
# 1. NO MODEL. The premise of the whole item.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_report_is_produced_with_no_provider_configured_at_all(graphed, d, monkeypatch):
    """Every provider key cleared, and a tripwire on the factory.

    The first half proves the environment really has no model: `get_llm` raises
    `NoModelAvailableError` under the same settings. The second proves the
    module does not reach for one anyway. Either alone is weak -- a tripwire
    that never fires proves nothing if a key was present, and an absent key
    proves nothing if the code has a fallback.
    """
    from app.engines import llm_factory
    from app.engines.llm.providers import SPECS

    for spec in SPECS:
        if spec.settings_key:
            monkeypatch.setattr(llm_factory.settings, spec.settings_key, "", raising=False)
    assert llm_factory._any_key() is False
    # WHAT "NO PROVIDER CONFIGURED" ACTUALLY LOOKS LIKE HERE, measured rather
    # than assumed: `get_llm()` does not raise with every key cleared, it hands
    # back `MockLabrynnChatModel` and logs "USING MOCK LLM". That is the state
    # a user is in with an empty .env, and it is the state this report has to
    # be useful in -- a report that quietly consumed canned mock text would be
    # worse than one that failed.
    assert isinstance(llm_factory.get_llm(), llm_factory.MockLabrynnChatModel)

    def _tripwire(*a, **k):  # pragma: no cover - fires only on failure
        raise AssertionError("a partial report asked for a model")

    monkeypatch.setattr(llm_factory, "get_llm", _tripwire)
    monkeypatch.setattr("app.engines.llm.client.LabrynnLLM.__init__", _tripwire)

    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger())

    assert report.established, "a run that measured something reported nothing"
    assert report.open
    assert report.stop.reason == d.stopped_reason
    assert report.narrative.strip()


# ---------------------------------------------------------------------------
# 2. THE PROSE SURVIVES THE GATE THAT JUDGES THE MODEL.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_reports_own_prose_survives_the_gate_that_judges_the_model(graphed, d):
    _drive(graphed, d)
    led = d.ledger()
    report = P.build(d.project, "run-1", ledger=led)
    result = report.survives(led)
    assert result.blocking == [], [v.to_dict() for v in result.blocking]
    assert result.safe


@pytest.mark.parametrize("d", DOMAINS)
def test_a_line_the_gate_refuses_is_withheld_from_the_prose_and_kept_in_the_payload(
        graphed, d):
    """MEASURED at `f381078` against a ledger holding only a row count: the
    harness's OWN existing partial line, "the step ceiling of 25 was reached
    before the agent wrote a conclusion", extracts one NUMERIC claim and BLOCKS.

    So a producer's quoted text can be unsayable, and the report must drop it
    without losing it and without pretending it never existed.
    """
    refused = ("the step ceiling of 25 was reached before the agent wrote a "
               "conclusion")
    led = d.ledger()
    assert AntiHallucinationEngine.check(refused, led).blocking, (
        "the fixture line no longer blocks; this test proves nothing")

    _drive(graphed, d, extra_divergence=[{
        "kind": "abandoned", "planStep": 4, "action": "rank_signals",
        "purpose": "rank", "reason": "attempted", "detail": refused}])
    report = P.build(d.project, "run-1", ledger=led)

    assert refused not in report.narrative
    assert P.WITHHELD in report.narrative
    assert any(refused == i.text for i in report.open), "the line was lost, not withheld"
    assert refused in str(report.to_dict())
    assert report.survives(led).blocking == []


def test_the_withheld_notice_is_itself_sayable_against_an_empty_ledger():
    """A line announcing a withheld line that is itself withheld would be the
    joke version of this module, and an empty ledger is the worst case."""
    assert P.admits(P.WITHHELD, EvidenceLedger())


# ---------------------------------------------------------------------------
# 3. EVERY FIELD NAMES ITS PRODUCER.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_every_item_names_the_code_that_produced_it(graphed, d):
    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger(),
                     conclusions=[_conclusion(d, settled=True, caveats=("a stated limit",))])
    for item in report.established + report.open + ((report.next_action,)
                                                    if report.next_action else ()):
        assert item.source, item.text
        assert item.source.startswith((
            "run_graph", "agent_loop", "antihallucination", "conclude")), item.source
    assert report.stop.source.startswith("agent_loop.STOP_REASONS")


@pytest.mark.parametrize("d", DOMAINS)
def test_the_stop_sentence_is_quoted_from_the_loops_own_table(graphed, d):
    """Not re-derived. `classify_stop` already ran, in the loop, with
    `CompletionResult.kind` in hand."""
    from app.engines.agent_loop import STOP_REASONS

    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger())
    assert report.stop.explanation == STOP_REASONS[d.stopped_reason]


@pytest.mark.parametrize("d", DOMAINS)
def test_the_abandonment_reason_is_the_loops_and_is_not_recomputed(graphed, d):
    """`unreachable` is the harness reporting its OWN limitation and must not be
    filtered out or reworded into an accusation."""
    _drive(graphed, d, abandon_reason="unreachable")
    report = P.build(d.project, "run-1", ledger=d.ledger())
    rows = rg.obligations(d.project, "run-1")
    assert rows and rows[0]["reason"] == "unreachable"
    assert any(i.text == rows[0]["detail"] for i in report.open)


# ---------------------------------------------------------------------------
# 4. THE NEXT ACTION IS DERIVED FROM STATE.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_next_action_is_never_a_tool_name_found_in_the_runs_own_text(graphed, d):
    """BUILDER-S2: scanning a run's answer for members of the tool enum returns
    18 names where one capability was selected, and 8 of the 18 sit under a
    heading the run wrote as "Unavailable / blocked paths" -- so a text-derived
    next action recommends the capabilities the run CORRECTLY DECLINED.

    `_drive` writes exactly that heading into the answer, naming three tools.
    """
    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger())
    assert report.next_action is not None
    # The one the FILED PLAN named, and not one of the three the answer names.
    assert d.abandoned_action in report.next_action.text
    for tool in ("run_python", "web_search"):
        assert tool not in report.next_action.text


@pytest.mark.parametrize("d", DOMAINS)
@pytest.mark.parametrize("reason", ["attempted", "unreachable"])
def test_an_abandonment_the_run_is_not_answerable_for_is_never_a_next_action(
        graphed, d, reason):
    """`unreachable` is a workspace limitation and `attempted` already has a
    cause on the record. Recommending either sends the reader at something the
    harness already knows will not work. Only `unexplained` -- offered, never
    called, nothing failed -- is the run's to answer for, and it is the loop
    that decides which, not this module."""
    _drive(graphed, d, abandon_reason=reason)
    report = P.build(d.project, "run-1", ledger=d.ledger())
    assert report.next_action is None
    assert "no next action" in report.narrative
    # The abandonment is still REPORTED. Refusing to recommend it is not the
    # same as hiding it.
    assert any(d.abandoned_action in i.text for i in report.open)


@pytest.mark.parametrize("d", DOMAINS)
def test_the_next_action_is_never_the_stop_sentence_printed_a_second_time(graphed, d):
    """MEASURED on the first draft: `STOP_REASONS` holds ONE sentence per door
    and it is both the explanation and the remedy, so quoting it as the next
    action printed it verbatim under two headings. A report that repeats itself
    under a new heading is the measurement dump item 9 was written against."""
    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger())
    assert report.next_action is None or (
        report.next_action.text != report.stop.explanation)
    assert report.narrative.count(report.stop.explanation) == 1


# ---------------------------------------------------------------------------
# 5. OPEN IS NOT THE COMPLEMENT OF SETTLED.
# ---------------------------------------------------------------------------
def _conclusion(d: Domain, *, settled: bool, caveats=(), verdict=None):
    return C.Conclusion(
        C.ConclusionKind.ROBUSTNESS,
        verdict or ("STABLE" if settled else "INCONCLUSIVE"),
        "", (), None, settled, tuple(caveats), (f"step-0:profile_dataset",))


@pytest.mark.parametrize("d", DOMAINS)
def test_a_settled_conclusion_can_still_leave_something_open(graphed, d):
    """BUILDER-W3's warning for item 7, applied here: `settled` is a property of
    the VERDICT WORD, not of evidence strength. A SUPPORTED verdict on twelve
    rows settles exactly as one on twelve thousand does.

    So a settled conclusion carrying a caveat MUST appear under both headings,
    which is impossible if `open` is computed as `not settled`.
    """
    _drive(graphed, d)
    settled = _conclusion(d, settled=True, caveats=("one axis could not be re-computed",))
    report = P.build(d.project, "run-1", ledger=d.ledger(), conclusions=[settled])

    assert any("STABLE" in i.text for i in report.established)
    assert any(i.text == "one axis could not be re-computed" for i in report.open)
    assert all("_UNSETTLED" not in i.source for i in report.open)


@pytest.mark.parametrize("d", DOMAINS)
def test_open_is_reported_when_every_conclusion_settled_and_nothing_is_unsettled(
        graphed, d):
    """The other direction. With no unsettled verdict anywhere, `open` is still
    non-empty -- because it is drawn from records of things that HAPPENED (an
    abandoned plan step, a failed step), not from the absence of a word."""
    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger(),
                     conclusions=[_conclusion(d, settled=True)])
    sources = {i.source for i in report.open}
    assert any("obligations" in s for s in sources)
    assert any("errorClass" in s for s in sources)
    assert not any("_UNSETTLED" in s for s in sources)


@pytest.mark.parametrize("d", DOMAINS)
def test_an_unsettled_verdict_is_open_and_is_labelled_as_a_word_not_as_evidence(
        graphed, d):
    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger(),
                     conclusions=[_conclusion(d, settled=False)])
    hit = [i for i in report.open if "_UNSETTLED" in i.source]
    assert len(hit) == 1
    assert "verdict WORD" in hit[0].source
    assert "INCONCLUSIVE" in hit[0].text


# ---------------------------------------------------------------------------
# 6. THE GRAPH ALONE IS ENOUGH.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_report_is_useful_from_the_run_graph_with_no_conclusions_and_no_ledger(
        graphed, d):
    """The premise of item 2: the harness already measured this. Nothing is
    handed in -- no conclusions, no ledger, no result object."""
    _drive(graphed, d)
    report = P.build(d.project, "run-1")

    assert any("dataset_profile evidence" in i.text for i in report.established)
    assert any(d.derived in i.text for i in report.established)
    assert any(d.failed_tool in i.text for i in report.open)
    assert report.stop.reason == d.stopped_reason
    assert report.links
    assert report.survives(EvidenceLedger()).blocking == []


@pytest.mark.parametrize("d", DOMAINS)
def test_the_evidence_links_are_addresses_the_graph_resolves(graphed, d):
    """A link a reader cannot follow is decoration. Every one of these is a node
    id `run_graph.why` accepts."""
    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger())
    g = store.load_run_graph(d.project)
    known = {n.id for n in g.nodes}
    assert report.links
    assert set(report.links) <= known, set(report.links) - known
    assert any(rg.why(d.project, ref) for ref in report.links)
    # AND THEY ARE NOT IN THE PROSE. A node id is an address, not a claim, but
    # the gate cannot tell: a `file:<path>@<sha256[:12]>` id took one domain's
    # narrative to a blocking NUMERIC claim on a digit run inside the hex while
    # the other domain's hex passed. Data belongs in a cell.
    for ref in report.links:
        assert ref not in report.narrative


@pytest.mark.parametrize("d", DOMAINS)
def test_a_run_nobody_closed_out_says_so_rather_than_naming_a_door(graphed, d):
    """Absent, not guessed. `classify_stop`'s own last branch refuses to infer a
    door from what it does not recognise, and inventing one here would
    manufacture a remedy for a failure nobody classified."""
    rg.record_request("run-2", d.project, d.question, dataset_path=d.source)
    report = P.build(d.project, "run-2", ledger=d.ledger())
    assert report.stop.reason == ""
    assert "cannot say" in report.stop.explanation
    assert report.next_action is None


def test_a_project_that_has_no_graph_at_all_still_returns_a_report(graphed):
    """A report must never fail the run it is reporting on."""
    report = P.build("proof-nothing", "run-0")
    assert report.stop.reason == ""
    assert report.narrative.strip()
    assert report.to_dict()["established"] == []


# ---------------------------------------------------------------------------
# 7. THE DEFECT THIS ROUND FOUND IN `run_graph` ITSELF.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_claim_the_gate_refused_reaches_the_report(graphed, d):
    """MEASURED at `f381078`: `record_result` read `gate["blocking"]`, and
    `GateResult.to_dict()` has never emitted that key -- it emits `verdicts` and
    `blocking_count`. So every output node ever written carried `blockedBy: []`
    and a withheld answer recorded no reason for being withheld.

    `run_health`'s own docstring records this defect at this exact key in a
    different module. It was reintroduced here. The gate dict below is a REAL
    `GateResult.to_dict()`, not a hand-built one, so a fixture cannot drift from
    what the producer emits.
    """
    fabricated = f"The {d.unit_col} figure is 99999."
    gate = AntiHallucinationEngine.check(fabricated, d.ledger()).to_dict()
    assert gate["blocking_count"] >= 1
    assert "blocking" not in gate, "the key came back; this test no longer measures it"

    _drive(graphed, d, gate=gate)
    report = P.build(d.project, "run-1", ledger=d.ledger())
    assert any("antihallucination" in i.source for i in report.open), [
        i.source for i in report.open]


# ---------------------------------------------------------------------------
# 8. IT DOES NOT PASS THE GATE BY BEING EMPTY.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_grounded_figure_reaches_the_prose_and_the_report_certifies(graphed, d):
    """`safe` is the absence of a blocking verdict and is trivially true of text
    with nothing checkable in it -- `GateResult`'s own docstring says to branch
    on `certifiable`. Every other test here reports a VACUOUS pass, which is
    honest (the harness's facts live in a payload, not in figures) but proves
    nothing about the filter.

    This one puts a real `conclude.Conclusion` in, built by W3's adapter from a
    ledger that carries its figures, and asserts the report comes back
    CERTIFIABLE: something was traced, not merely looked at.
    """
    led = d.ledger()
    led.add(Evidence(
        EvidenceKind.STATISTICAL_TEST,
        f"{d.unit_col} vs {d.outcome_col}: statistic {d.statistic}, p {d.p_value}, "
        f"n {d.rows}",
        ref_id="step-1:test_hypothesis",
        meta={"test": "pearson", "statistic": d.statistic, "p_value": d.p_value,
              "n": d.rows}))
    conclusion = C.from_statistical_test(
        {"status": "ok", "test": "pearson", "statistic": d.statistic,
         "p_value": d.p_value, "n": d.rows},
        led, refs=("step-1:test_hypothesis",))
    assert conclusion.statement, "the adapter said nothing; this test proves nothing"

    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=led, conclusions=[conclusion])

    assert conclusion.statement in report.narrative
    verdict = report.survives(led)
    assert verdict.blocking == [], [v.to_dict() for v in verdict.blocking]
    assert verdict.vacuous is False
    assert verdict.certifiable is True


@pytest.mark.parametrize("d", DOMAINS)
def test_a_conclusion_whose_figures_this_run_never_carried_is_withheld(graphed, d):
    """The same adapter, the same shape, against a ledger that carries none of
    its figures. W3's `_say` drops the clauses one layer down; where it does
    not -- a `statement` built against a DIFFERENT ledger than the report is
    rendered with -- this layer refuses it. Two filters, because a conclusion
    and the report that renders it can be handed different evidence.
    """
    other = d.ledger()
    other.add(Evidence(
        EvidenceKind.STATISTICAL_TEST, f"statistic {d.statistic}, p {d.p_value}, n {d.rows}",
        ref_id="step-1:test_hypothesis",
        meta={"test": "pearson", "statistic": d.statistic, "p_value": d.p_value,
              "n": d.rows}))
    conclusion = C.from_statistical_test(
        {"status": "ok", "test": "pearson", "statistic": d.statistic,
         "p_value": d.p_value, "n": d.rows}, other)
    assert conclusion.statement

    _drive(graphed, d)
    # The report is rendered against a ledger that never saw the test.
    bare = d.ledger()
    report = P.build(d.project, "run-1", ledger=bare, conclusions=[conclusion])
    assert conclusion.statement not in report.narrative
    assert P.WITHHELD in report.narrative
    assert any(i.text == conclusion.statement for i in report.established)
    assert report.survives(bare).blocking == []


@pytest.mark.parametrize("d", DOMAINS)
def test_a_step_that_succeeded_and_grounded_nothing_is_not_established_work(graphed, d):
    """`_drive` runs a `run_python` step that returns ok and admits nothing.

    Same line `agent_loop._partial_answer` draws when it refuses to quote a
    sandbox step, and its comment says why: a number the model's own script
    printed is the model's assertion, and dressing it as a partial result makes
    every dead run look like it produced something. The step is still on the
    record -- it is in `links` -- it is simply not something the run
    ESTABLISHED.
    """
    _drive(graphed, d)
    report = P.build(d.project, "run-1", ledger=d.ledger())
    assert not any("run_python" in i.text for i in report.established)
    assert "step:run-1:3" in report.links


@pytest.mark.parametrize("d", DOMAINS)
def test_all_five_evidence_types_render_through_the_same_report(graphed, d):
    """The ask names four task shapes -- data analysis, reproduction,
    robustness, artifact recovery -- and W3's bridge covers all five evidence
    types. One renderer, five kinds, no branch per kind: the report reads
    `Conclusion`, and a sixth kind added there needs nothing here.

    The ATTESTATION is the one that matters for artifact recovery and it is the
    one with an empty statement by design (the hash is kept out of the prose),
    so it exercises the "a conclusion can say nothing and still be a
    conclusion" path.
    """
    _drive(graphed, d)
    conclusions = [
        C.Conclusion(kind, verdict, "", (), None, True, (), ())
        for kind, verdict in [
            (C.ConclusionKind.STATISTICAL_TEST, "ok"),
            (C.ConclusionKind.ROBUSTNESS, "STABLE"),
            (C.ConclusionKind.REPRODUCTION, "reproduced"),
            (C.ConclusionKind.ATTESTATION, "registered"),
            (C.ConclusionKind.ADJUDICATION, "supported"),
        ]]
    report = P.build(d.project, "run-1", ledger=d.ledger(), conclusions=conclusions)
    established = " ".join(i.text for i in report.established)
    for verdict in ("ok", "STABLE", "reproduced", "registered", "supported"):
        assert verdict in established
    assert report.survives(d.ledger()).blocking == []


@pytest.mark.parametrize("d", DOMAINS)
def test_a_long_run_truncates_its_file_list_and_never_its_verdicts(graphed, d):
    """A cap applied to the joined list drops whatever is last, and the
    conclusions are last. `handoff`'s ladder rule: the cheapest fact to
    rediscover goes first, and a directory listing re-derives a file list while
    an adjudicated verdict is not re-derivable at all once the run is over."""
    _drive(graphed, d)
    for i in range(P._MAX_PER_SECTION + 6):
        path = f"derived/part_{i}.csv"
        _write(graphed, d.project, path, f"{d.unit_col}\nrow{i}\n")
        rg.record_agent_step(
            "run-1", d.project,
            _Step(10 + i, "transform_data",
                  {"dataset_path": d.source, "output_path": path}, produced=[path]))
    verdict = C.Conclusion(C.ConclusionKind.ADJUDICATION, "refuted", "", (), None,
                           True, (), ())
    report = P.build(d.project, "run-1", ledger=d.ledger(), conclusions=[verdict])
    assert any("refuted" in i.text for i in report.established)
    assert len(report.established) == P._MAX_PER_SECTION + 1


@pytest.mark.parametrize("d", DOMAINS)
def test_a_stop_reason_the_harness_has_no_sentence_for_is_reported_not_withheld(
        graphed, d):
    """MEASURED over the 63 runs in `scripts/benchmarks/qa_log.jsonl`: 13 carry
    `crashed`, `timeout` or `unsummarisable` as their stop reason, and
    `agent_loop.STOP_REASONS` has never held any of the three -- they are the
    benchmark corridor's words for the DRIVING PROCESS dying, not doors the loop
    went through.

    An empty explanation must not fall through to the withheld notice: nothing
    was refused, nothing was written. The word is still reported.
    """
    from app.engines.agent_loop import STOP_REASONS

    assert "unsummarisable" not in STOP_REASONS
    _drive(graphed, d, stopped_reason="unsummarisable")
    report = P.build(d.project, "run-1", ledger=d.ledger())
    assert report.stop.reason == "unsummarisable"
    assert "keeps no explanation" in report.stop.explanation
    assert "no entry in agent_loop.STOP_REASONS" in report.stop.source
    assert P.WITHHELD not in report.narrative
    assert "unsummarisable" in report.narrative
