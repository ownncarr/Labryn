"""Slot one of four, derived from the run's own record and from nothing else.

WHAT WAS MEASURED BEFORE THIS WAS WRITTEN. `partial_report.build` over all 292
runs in the live store, read through a COPY with the state root repointed:

    reports built                                        292 / 292
    ...carrying an answer under any heading                0 / 292
    answers present on the run's output node             134 / 292
    ...written by the AGENT (run status not `partial`)     96 / 134, median 102 chars
    ...written by the HARNESS at a partial door            38 / 134, median 4,257 chars
    output nodes carrying a blocking gate verdict          34 / 144

So the composer that holds three of the four slots held none of the first, the
fact it needed was already on the node it already loads, and the two authors of
that one field differ in size by a factor of 42. A report that quoted the
second author would nest itself: those answers run to 7,104 characters against
an 808-4,314-character report.

THE THREE THINGS THIS FILE GUARDS, and each has a mutant below:

  1. SLOT ONE IS READ, NOT PASSED. `build` grows no keyword. The answer, its
     author and the gate's count are on `output:<run>`, which `build` already
     loads, and `agent_loop` calls it AFTER the writer of that node by its own
     comment. A keyword would be a second carrier for a fact in hand and would
     be fillable only by the one caller that remembered to fill it.
  2. AUTHORSHIP COMES FROM ONE RECORDED FIELD. `status == "partial"` is true
     exactly when the loop put its own write-up in the answer field. Matching
     the write-up's text would be the deny-list shape this repository has paid
     for twice.
  3. THE ANSWER IS NOT RE-JUDGED HERE. `admits` asks an EMPTY ledger on the
     mainstream path, so re-judging would withhold every answer carrying a
     figure. The real gate ruled with the real ledger; its count is reported
     and its verdict text is not recited.

GATE 2 -- two domains sharing no vocabulary: an OSIERBED cutting record and a
PACKHORSE carriage log. `grep -riw` over `ledgers/`, `backend/tests/` and
`backend/scripts/` returns 0 for `osierbed`, `packhorse`, `bed_code`,
`rod_length_mm`, `cutback_season`, `osier_variety`, `stage_id`,
`load_weight_kg`, `drover_name` and `toll_paid`. No token is shared between
the two.
"""
from __future__ import annotations

import inspect
import pathlib
import re

import pytest

from app import store
from app.engines import partial_report as PR
from app.engines import run_graph as rg
# The fixture that builds the reachable set the LOOP passes, imported the way
# every other preamble-equality test in this tree imports it.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# ---------------------------------------------------------------------------
# TWO DOMAINS. Different shapes as well as different words: one answer carries
# a figure and a file, the other carries a bare ranking and no figure at all,
# so a rule that keyed on a number fails one of them.
# ---------------------------------------------------------------------------
class Domain:
    def __init__(self, ident, project, question, source, rows, answer, claim):
        self.id, self.project, self.question = ident, project, question
        self.source, self.rows = source, rows
        self.answer, self.claim = answer, claim


OSIER = Domain(
    "osierbed", "deliv-osier",
    "which cutback_season gives the longest rod_length_mm",
    "data/osier_cuttings.csv",
    "bed_code,osier_variety,rod_length_mm,cutback_season\n"
    "OB-1,green,1840,early\nOB-2,purple,1615,late\n",
    "Early cutback gives the longest rods: 1840 mm against 1615 mm for late "
    "cutback, across 2 beds in data/osier_cuttings.csv.",
    "1840 mm")

PACK = Domain(
    "packhorse", "deliv-pack",
    "which drover_name paid the most toll_paid on the hill route",
    "data/carriage_stages.csv",
    "stage_id,drover_name,load_weight_kg,toll_paid\n"
    "S-1,upper ford,210,4\nS-2,lower ford,185,9\n",
    "The lower ford stage carried the heavier toll burden; the upper ford "
    "stage did not.",
    "lower ford")

DOMAINS = [pytest.param(OSIER, id="osierbed"), pytest.param(PACK, id="packhorse")]


class _Step:
    """Duck-typed on purpose: the recorder is duck-typed so the pipeline path
    can feed it, and importing the loop's class would hide a coupling the
    design does not have."""

    def __init__(self, index, tool, args, grounding_kind=None):
        self.index, self.tool, self.args, self.ok = index, tool, dict(args), True
        self.produced, self.error_class = [], None
        self.grounding_kind, self.duration_sec = grounding_kind, 0.2


class _Result:
    def __init__(self, answer, steps, run_status, stopped_reason, gate=None,
                 divergence=()):
        self.answer, self.steps = answer, steps
        self.run_status, self.stopped_reason = run_status, stopped_reason
        self.stopped_detail = None
        self.state, self.usage, self.gate = {}, {}, gate
        self.evidence_count, self.gate_refusals = len(steps), 0
        #: `run_graph._obligations` reads this, which is the only way an
        #: abandoned plan step reaches `partial_report._next_action`.
        self.divergence = list(divergence)


@pytest.fixture
def graphed(temp_workspace):
    """`temp_workspace` moves the workspace AND the database; the store's
    process global is what this has to clear. See `conftest.temp_workspace`."""
    store._INITIALISED = False
    store.init_db()
    return temp_workspace


def _drive(root, d: Domain, *, run_id, answer, run_status, stopped_reason,
           gate=None, divergence=()):
    """One recorded run, through the same two recorders both execution paths
    use. Nothing here reaches into the report."""
    path = root / d.project / d.source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(d.rows, encoding="utf-8")
    rg.record_request(run_id, d.project, d.question, dataset_path=d.source)
    step = _Step(0, "profile_dataset", {"file_path": d.source},
                 grounding_kind="dataset_profile")
    rg.record_agent_step(run_id, d.project, step)
    rg.record_result(run_id, d.project,
                     _Result(answer, [step], run_status, stopped_reason, gate,
                             divergence),
                     d.question)


HEADING = "THE ANSWER THIS RUN GAVE"


# ---------------------------------------------------------------------------
# 1. THE AGENT'S ANSWER IS SLOT ONE, VERBATIM AND FIRST
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_report_opens_with_the_answer_the_run_gave(graphed, d):
    """Asserted as POSITIONS, not as presence: presence is what a reorder keeps.

    The answer is also asserted VERBATIM, because a report that paraphrases the
    agent's words is a sixth composer wearing slot one's heading.
    """
    _drive(graphed, d, run_id=f"run-ans-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished")

    report = PR.build(d.project, f"run-ans-{d.id}")
    n = report.narrative

    assert report.answer == d.answer
    assert report.answer_is_the_agent_s is True
    assert d.answer in n
    at = [n.find(s) for s in (HEADING, "WHAT WAS ESTABLISHED",
                              "WHAT REMAINS OPEN", "NEXT ACTION")]
    assert all(i >= 0 for i in at), at
    assert at == sorted(at), at


@pytest.mark.parametrize("d", DOMAINS)
def test_answer_author_is_persisted_on_the_output_node(graphed, d):
    """Authorship is a durable graph fact, not a UI inference."""
    _drive(graphed, d, run_id=f"run-author-{d.id}",
           answer="A partial report from recorded evidence.",
           run_status="partial", stopped_reason="budget_partial")

    attrs = rg.output_attrs(d.project, f"run-author-{d.id}")

    assert attrs["answerProducer"] == "harness_partial"
    assert attrs["answer"] == "A partial report from recorded evidence."


@pytest.mark.parametrize("d", DOMAINS)
def test_the_answer_survives_a_report_built_with_no_ledger(graphed, d):
    """THE `admits` REFUTATION, and it is the reason slot one is not gated here.

    `build`'s own docstring blesses calling it with no ledger and the loop does.
    Every other line in this report is judged by `admits` against whatever
    ledger arrived, and an EMPTY ledger blocks any line carrying a figure -- 96
    of the live store's 134 answers. The real gate already ruled on this one
    text, with the real ledger, at the moment the answer was formed.
    """
    _drive(graphed, d, run_id=f"run-noled-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished")

    report = PR.build(d.project, f"run-noled-{d.id}")

    # The HALF of this that is load-bearing: the judge this module would have
    # asked says no, and the answer is in the report anyway.
    if any(ch.isdigit() for ch in d.answer):
        assert PR.admits(d.answer, PR.EvidenceLedger()) is False
    assert d.claim in report.narrative, "the claim was withheld from slot one"


# ---------------------------------------------------------------------------
# 2. THE HARNESS'S OWN WRITE-UP IS NAMED, NOT NESTED
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_harness_written_answer_is_attributed_and_not_quoted_again(graphed, d):
    """The 38 live runs whose answer field the loop wrote itself.

    `_finish_partial` sets `result.answer` to its own write-up and, three lines
    later, a stop reason that makes `run_status` report `partial`. So the
    report must not quote it: what that text contains IS the sections below,
    and it runs to 7,104 characters against an 808-4,314-character report.
    """
    written_by_the_harness = (
        "PARTIAL RESULT - 1 measuring step(s) and no conclusion.\n\n"
        "WHAT WAS MEASURED\n[step 0] profile_dataset\n" + d.rows)
    _drive(graphed, d, run_id=f"run-harn-{d.id}", answer=written_by_the_harness,
           run_status="partial", stopped_reason="budget_partial")

    report = PR.build(d.project, f"run-harn-{d.id}")

    assert report.answer == ""
    assert report.answer_is_the_agent_s is False
    assert "WHAT WAS MEASURED" not in report.narrative
    assert "The agent did not write one." in report.narrative
    # AND THE REASON IS GIVEN, not just the absence. A slot that says only
    # "none" is the register item 10 of the milestone refuses.
    assert "harness's own write-up" in report.narrative


@pytest.mark.parametrize("d", DOMAINS)
def test_the_author_is_read_from_the_status_and_not_from_the_text(graphed, d):
    """THE DENY-LIST REFUSAL, as a regression.

    An answer the AGENT wrote that happens to open with the harness's own
    headline is still the agent's, and is quoted. Keying on the text would
    silently delete it -- which is the shape `api/workflows.py:54` records
    costing a leak, one field at a time.
    """
    mimic = "PARTIAL RESULT - " + d.answer
    _drive(graphed, d, run_id=f"run-mimic-{d.id}", answer=mimic,
           run_status="complete", stopped_reason="finished")

    report = PR.build(d.project, f"run-mimic-{d.id}")

    assert report.answer == mimic
    assert mimic in report.narrative


# ---------------------------------------------------------------------------
# 3. NO ANSWER IS A THIRD STATE, AND IT IS NOT AN ERROR
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_run_with_no_answer_says_so_in_a_sentence_a_reader_can_use(graphed, d):
    """Three states, three sentences. `unanswerable` filed with advice to
    "check the dataset is attached and readable" was correct and sounded
    broken, so the wording here is asserted, not only the branch.
    """
    _drive(graphed, d, run_id=f"run-none-{d.id}", answer="",
           run_status="failed", stopped_reason="ungrounded")

    report = PR.build(d.project, f"run-none-{d.id}")
    n = report.narrative

    assert report.answer == ""
    assert "This run returned no answer." in n
    assert "The agent did not write one." not in n, "the wrong one of three states"
    for broken in ("error", "Error", "ERROR", "exception", "Traceback", "None"):
        assert broken not in n.split(HEADING)[1].split("WHAT WAS ESTABLISHED")[0]


def test_a_caller_that_knows_nothing_about_authorship_gets_the_honest_branch():
    """THE DEFAULT, asserted where it is actually reachable.

    MEASURED, and it killed the first spelling of this test: `build`'s
    `g is None` branch is nearly unreachable -- `store.load_run_graph` returns
    an EMPTY `Graph` for a project it has never seen, not `None`, so a build
    against an unknown run goes down the main path with `out = {}` and
    `by_the_agent` computed as True. A test that went through `build` therefore
    exercised the computation and not the default, and a mutant flipping the
    default to False survived it. `_narrative` is called directly here, with
    the parts dict the `g is None` branch really passes -- no authorship key at
    all -- because that is the only caller the default exists for.
    """
    stop = PR._stop({})
    n = PR._narrative({"established": [], "open": [], "stop": stop,
                       "next_action": None, "links": []}, PR.EvidenceLedger())

    assert "This run returned no answer." in n
    assert "The agent did not write one." not in n, (
        "an absent key was read as 'the harness wrote it'")
    # ...and through `build`, which is the reachable path, for the same words.
    assert "This run returned no answer." in PR.build("deliv-nograph",
                                                      "run-nograph").narrative


# ---------------------------------------------------------------------------
# 4. THE GATE'S VERDICT TRAVELS AS A COUNT, NEVER AS ITS PROSE
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_blocked_claim_is_counted_in_slot_one_and_explained_in_slot_three(
        graphed, d):
    """34 of the live store's 144 output nodes carry a blocking verdict.

    MEASURED WHILE WRITING THIS, and it changed the assertion: the verdict's
    REASON already reaches this report, under WHAT REMAINS OPEN, from the
    producer `_open` names (`antihallucination.ClaimVerdict via
    run_graph.record_result`). So the two slots divide the one fact rather
    than repeating it -- slot one says HOW MANY claims were held back, slot
    three says WHY each was -- and the thing to guard is that slot one does
    not recite what slot three owns. The first spelling of this test asserted
    the reason was absent from the whole report and failed on behaviour that
    is correct.
    """
    reason = "nothing recorded settles this; the ledger holds no such figure"
    gate = {"verdicts": [{"claim": d.claim, "verdict": "ungrounded",
                          "reason": reason, "blocks": True}],
            "safe": False, "claims_checked": 1, "blocking_count": 1}
    _drive(graphed, d, run_id=f"run-block-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished", gate=gate)

    report = PR.build(d.project, f"run-block-{d.id}")

    slot_one = report.narrative.split(HEADING)[1].split("WHAT WAS ESTABLISHED")[0]

    assert report.answer_blocked_claims == 1
    assert "1 claim(s) in that answer did not trace" in slot_one
    assert reason not in slot_one
    # ...and slot three, which owns it, still has it.
    assert reason in report.narrative.split("WHAT REMAINS OPEN")[1]
    # The answer still stands as written. A held-back claim is a disclosure,
    # not a deletion -- the deletion is what the predecessor's own ceiling
    # section records as the dangerous direction.
    assert d.answer in report.narrative


@pytest.mark.parametrize("d", DOMAINS)
def test_a_clean_gate_adds_no_sentence_at_all(graphed, d):
    """An empty count says nothing rather than saying zero. A deliverable that
    announces "0 claims were held back" invites the reader to wonder what the
    machinery is, which is the register item 10 refuses.
    """
    _drive(graphed, d, run_id=f"run-clean-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished",
           gate={"verdicts": [{"claim": d.claim, "verdict": "grounded",
                               "blocks": False}]})

    report = PR.build(d.project, f"run-clean-{d.id}")

    assert report.answer_blocked_claims == 0
    assert "did not trace" not in report.narrative


# ---------------------------------------------------------------------------
# 5. SLOT ONE IS READ FROM THE RECORD, NOT HANDED IN
# ---------------------------------------------------------------------------
def test_build_grows_no_answer_keyword():
    """The refutation of the handover's own spelling, as a regression.

    `ledgers/BUILD_COMPOSE.md` HANDOVER 1 specifies `build(answer=...)` plus a
    line in `agent_loop.py`. Both are unnecessary: the loop calls this AFTER
    `run_graph.record_result`, which writes the answer, the status and the
    gate's blocking verdicts onto `output:<run>` -- the node `build` already
    loads. A keyword here would be a second carrier for a fact in hand, and
    only the one caller that remembered to pass it would ever fill it.
    """
    assert "answer" not in inspect.signature(PR.build).parameters
    assert set(inspect.signature(PR.build).parameters) == {
        "project_id", "run_id", "conclusions", "ledger"}


@pytest.mark.parametrize("d", DOMAINS)
def test_the_four_slots_are_separable_by_a_renderer(graphed, d):
    """Milestone item 9 asks them SEPARATED, so a reader must be able to take
    slot one without parsing the prose for it.
    """
    _drive(graphed, d, run_id=f"run-sep-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished")

    fields = PR.build(d.project, f"run-sep-{d.id}").to_dict()

    assert fields["answer"] == d.answer
    assert fields["answerIsTheAgentS"] is True
    assert fields["answerBlockedClaims"] == 0
    assert {"established", "open", "stop", "nextAction", "narrative"} <= set(fields)


# ---------------------------------------------------------------------------
# 6. THE PREAMBLE NO LONGER SAYS SOMETHING FALSE OF 96 RUNS
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_preamble_does_not_deny_an_answer_the_agent_wrote(graphed, d):
    """It said "None of it is the agent's interpretation: the agent never wrote
    one" on EVERY door, and this module is built on every door -- so it said it
    on each of the 96 runs whose answer the agent wrote.
    """
    _drive(graphed, d, run_id=f"run-pre-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished")

    answered = PR.build(d.project, f"run-pre-{d.id}").narrative

    assert "the agent never wrote one" not in answered
    assert "The one exception is the answer under the first heading" in answered


@pytest.mark.parametrize("d", DOMAINS)
def test_the_preamble_still_says_it_when_it_is_true(graphed, d):
    _drive(graphed, d, run_id=f"run-pre2-{d.id}", answer="",
           run_status="failed", stopped_reason="ungrounded")

    unanswered = PR.build(d.project, f"run-pre2-{d.id}").narrative

    assert "the agent never wrote one" in unanswered


def test_the_addresses_heading_is_not_named_after_slot_two():
    """A reader looking for the four slots in order found the word EVIDENCE
    LAST of six headings, under a section that holds node ids rather than
    findings. The addresses are "what did you use"; the evidence slot is
    "what did you compute".
    """
    n = PR.build("deliv-head", "run-head").narrative

    assert "WHERE TO LOOK THIS UP" in n
    assert "\nEVIDENCE" not in n


# ---------------------------------------------------------------------------
# 7. THE BUDGET
# ---------------------------------------------------------------------------
def test_the_alpha_preamble_did_not_move(alpha_reachable):
    """EQUALITY at 9,254, never against the ceiling: the headroom is 36 tokens
    and a `<=` assertion would let 35 of them go unnoticed. Nothing in this
    build touches a prompt, a schema property or a declared tool -- the report
    is composed after the model has stopped being asked anything.
    """
    from app.engines import agent_loop

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9_254, f"the alpha preamble moved to {measured}"
    assert measured <= ALPHA_RUN_CEILING


# ---------------------------------------------------------------------------
# 8. THE HANDOVER: the reader exists, and it does not yet know slot one is
#    separable from the answer field the loop returns.
# ---------------------------------------------------------------------------
FRONTEND = pathlib.Path(__file__).resolve().parents[2] / "frontend"


# THE HANDOVER LANDED. This carried a `strict=True` xfail naming
# `frontend/lib/run.ts` as the missing half: the client mirrored
# `PartialReport.to_dict()` key for key and did not carry the three keys this
# build added, so its answer card fell back to the loop's `answer` field --
# which on the 38 partial-door runs holds the HARNESS's 4,257-character
# write-up, not the agent's 102-character answer.
#
# The patch is applied (`run.ts` 54/55, 120, 287), `node lib/run.check.ts` is
# green and `tsc --noEmit` is clean, so the marker is retired rather than
# flipped: an xfail kept past the day it XPASSES is a red the suite reports as
# expected.
def test_the_reader_can_tell_whose_words_the_answer_is():
    """A FIELD REFERENCE, NOT THE WORD, for the reason the predecessor's probe
    records: its loose spelling XPASSED on an English sentence in a comment.
    `answerIsTheAgentS` is a declared key of one interface and cannot appear
    in prose by accident.
    """
    if not FRONTEND.is_dir():  # pragma: no cover - checkout without a frontend
        pytest.skip("no frontend in this checkout")
    reader = FRONTEND / "lib" / "run.ts"
    assert reader.is_file(), "the reader this handover patches is gone"
    source = reader.read_text(encoding="utf-8", errors="ignore")

    assert re.search(r"answerIsTheAgentS\s*\??\s*:", source), (
        "run.ts does not declare the authorship key")
    assert re.search(r"answerIsTheAgentS\s*:\s*(?:\w+\.)*p\.answerIsTheAgentS"
                     r"|answerIsTheAgentS:\s*\w+\(p\.answerIsTheAgentS", source), (
        "run.ts declares the key and never maps it off the payload")


# ---------------------------------------------------------------------------
# 9. THE FIRST LINE A PERSON READS (milestone item 10)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_report_is_not_called_partial_on_a_run_that_answered(graphed, d):
    """It said "PARTIAL REPORT" on 219 of the live store's 292 runs -- every
    `complete` one -- because this module is built on EVERY door.
    """
    _drive(graphed, d, run_id=f"run-head-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished")

    n = PR.build(d.project, f"run-head-{d.id}").narrative

    assert n.startswith("REPORT ON THIS RUN")
    assert "PARTIAL REPORT" not in n


@pytest.mark.parametrize("d", DOMAINS)
def test_the_door_is_not_a_kind_string_in_the_first_line(graphed, d):
    """A correct refusal that reads like a breakage is the failure item 10
    names. `unanswerable` is a FINDING -- the run established what was missing
    -- and the reader's first line used to be "the run stopped at
    unanswerable." The door is said once, under WHY IT STOPPED, in the English
    sentence the harness keeps for it.
    """
    _drive(graphed, d, run_id=f"run-door-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="unanswerable")

    report = PR.build(d.project, f"run-door-{d.id}")
    first_line = report.narrative.splitlines()[0]

    assert "unanswerable" not in first_line
    # NOT LOST, said once and in words, and still a field for a renderer.
    assert report.stop.reason == "unanswerable"
    assert report.stop.explanation in report.narrative.split("WHY IT STOPPED")[1]


# ---------------------------------------------------------------------------
# 10. THE CARRIER, because a value written under one key and read under
#     another is this codebase's commonest defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_report_survives_the_carrier_the_reader_fetches(graphed, d):
    """`frontend/lib/run.ts` fetches `GET /api/workflows/{id}/state`, which
    serves `client_state(runs.state)`, which the agent route writes as
    `{**result.to_dict(), ...}`. Three hops, each a place the key could be
    dropped, and `client_state` is a DENY-list of one key -- so the thing to
    assert is that the report arrives, not that nothing filters it.

    MEASURED, and it is why this test exists: **0 of the 144 state blobs in the
    live store carry `partial` at all**, including one written today. They are
    script-driven runs, which persist `LoopResult.state` -- the engine's own
    facts, 23 keys, none of them the report -- rather than `to_dict()`. So the
    chain this test asserts is the API path's, and the corpus cannot
    demonstrate it. Nothing to fix in this module; recorded so the next seat
    does not read "0 of 144" as the report being lost.
    """
    from app.api.workflows import client_state
    from app.engines.agent_loop import LoopResult

    _drive(graphed, d, run_id=f"run-carry-{d.id}", answer=d.answer,
           run_status="complete", stopped_reason="finished")
    report = PR.build(d.project, f"run-carry-{d.id}")

    served = client_state({**LoopResult(answer=d.answer,
                                        partial=report.to_dict()).to_dict(),
                           "project_id": d.project})

    assert served["partial"]["answer"] == d.answer
    assert served["partial"]["answerIsTheAgentS"] is True
    assert "THE ANSWER THIS RUN GAVE" in served["partial"]["narrative"]


# ---------------------------------------------------------------------------
# 11. THE NEXT-ACTION SLOT IS WORDED FOR SOMEONE WHO WILL FORWARD IT
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_next_action_does_not_instruct_and_does_not_overclaim(graphed, d):
    """FIELD_09 quoted the old sentence off three live runs and scored it "the
    harness's plan bookkeeping, not an analyst's next step... item 10 one level
    out": it read "Re-run and take that step", naming an internal tool, on one
    run whose answer said the named column was absent.

    Two things are asserted and the second is the harder one: the slot does not
    ISSUE AN INSTRUCTION, and it does not claim the step would change the
    answer -- which this module cannot know and the 42.9% measurement is about.
    The capability name STAYS, because it is the recorded fact and a next action
    nobody can act on is the same failure from the other side.
    """
    run_id = f"run-next-{d.id}"
    _drive(graphed, d, run_id=run_id, answer=d.answer,
           run_status="complete", stopped_reason="finished",
           divergence=[{
               "kind": "abandoned", "planStep": 2, "action": "screen_leakage",
               "purpose": "check the comparison holds",
               "reason": rg.UNEXPLAINED,
               "detail": "Planned step 2 (screen_leakage) was never executed.",
           }])

    report = PR.build(d.project, run_id)

    # NO SKIP. The first spelling of this test skipped when the slot was empty
    # and skipped in BOTH domains, which made it a case whose name described a
    # check it never ran -- the defect one level out. The abandonment is now
    # RECORDED by the fixture, through `result.divergence`, which is the only
    # carrier `run_graph._obligations` reads.
    assert report.next_action is not None, "the fixture recorded no obligation"
    text = report.next_action.text

    assert "Re-run" not in text and "re-run" not in text
    assert "nothing here judges whether taking it would change the answer" in text
    assert "screen_leakage" in text, "the recorded capability was dropped"
