"""A cleared context can be resumed from the handoff alone.

The thing being pinned is not "the renderer produces text". It is that the four
facts a fresh agent cannot rediscover — the objective, the pre-registered plan,
what has already been RULED OUT, and what is still open — survive every path
through this module: a full render, the smallest render the reduction ladder can
produce, and reassembly into a prompt context with no transcript at all.

Those four are also exactly what compaction loses, which is the failure this
module exists to prevent: re-running a closed avenue is goal drift just as
surely as forgetting the question.
"""
import pytest

from app import store
from app.engines import handoff as ho
from app.engines import memory
from app.engines.context_engine import ContextEngine

PLAN = {
    "objective": "What is associated with churn?",
    "approach": "Profile, rank, then test the leaders.",
    "steps": [
        {"action": "profile_dataset", "purpose": "Measure schema and nulls."},
        {"action": "rank_signals", "purpose": "Order features by association."},
        {"action": "test_hypothesis", "purpose": "Test the leaders."},
    ],
}

OBJECTIVE = "What is associated with churn?"


def _step(run_id, project_id, i, tool):
    store.append_step(run_id, project_id, i, {
        "id": f"{run_id}-s{i}", "timestamp": f"00:00:0{i}", "type": "EXECUTION",
        "title": tool, "description": f"ran {tool}", "stdout": "output",
        "agentAction": {"tool": tool},
    })


@pytest.fixture()
def investigation(temp_workspace, monkeypatch):
    """A workspace mid-investigation: a plan, two executed steps, a dead end."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid, rid = "proj-handoff", "run-handoff"
    store.upsert_project(
        pid, name="handoff", objective=OBJECTIVE,
        constraints={"maxRamMb": 2048, "maxTimeMin": 30, "hardware": "CPU Only"},
    )
    store.create_run(rid, pid, OBJECTIVE)
    store.save_plan(pid, PLAN, plan_id="plan-handoff", run_id=rid)
    _step(rid, pid, 0, "profile_dataset")
    _step(rid, pid, 1, "rank_signals")
    store.save_hypotheses(rid, pid, [
        {"id": "h-seasonal", "statement": "The March spike is seasonality",
         "status": "refuted", "measured_effect": "r = 0.02", "sample_n": 4100},
        {"id": "h-tickets", "statement": "Ticket volume predicts churn", "status": "untested"},
    ])
    store.save_finding(rid, pid, {
        "id": "find-1", "title": "Support tickets correlate with churn",
        "description": "Point-biserial r = 0.41 on 4,100 rows.",
        "metricImpact": "r = 0.41", "confidence": 0.8,
    })
    memory.record(pid, [
        {"kind": "constraint", "statement": "we cannot use the pre-2019 rows"},
        {"kind": "preference", "statement": "always give effect sizes, never just p values"},
        {"kind": "ruled_out", "statement": "it was not a billing bug"},
    ])
    yield pid, rid
    store.delete_project(pid)


# ----------------------------------------------------------------------
# WHAT A SUMMARY LOSES
# ----------------------------------------------------------------------
def test_the_handoff_carries_the_constraints_the_user_gave(investigation):
    """A standing instruction is the first casualty of compaction. Verbatim here."""
    pid, _ = investigation
    text = ho.build(pid).render()
    assert "we cannot use the pre-2019 rows" in text
    assert "always give effect sizes, never just p values" in text
    # The project's own bounds too, not just the ledger's facts.
    assert "2048" in text and "30" in text


def test_ruled_out_is_carried_with_its_reason_from_every_place_one_is_recorded(investigation):
    """Three subsystems can close an avenue; all three reach the handoff."""
    pid, rid = investigation
    live = {"preRegistration": [{
        "key": "plan-h1", "hypothesis": "Discount depth drives churn",
        "falsifier": "adjusted OR <= 1.0", "tested": True,
        "verdict": {"verdict": "refuted"},
    }]}
    h = ho.build(pid, rid, live=live)
    statements = [r["statement"] for r in h.ruled_out]
    assert "The March spike is seasonality" in statements   # a hypothesis row
    assert "Discount depth drives churn" in statements      # a pre-registration verdict
    assert "it was not a billing bug" in statements         # the user's own words
    why = {r["statement"]: r["why"] for r in h.ruled_out}
    assert "r = 0.02" in why["The March spike is seasonality"]
    assert "n=4100" in why["The March spike is seasonality"]


def test_an_unmeasured_effect_says_so_rather_than_printing_a_number(investigation):
    """Absence is a value: a refuted hypothesis with no effect is not effect 0."""
    pid, rid = investigation
    store.save_hypotheses(rid, pid, [
        {"id": "h-bare", "statement": "Region explains it", "status": "refuted"},
    ])
    why = {r["statement"]: r["why"] for r in ho.build(pid).ruled_out}
    assert "no effect recorded" in why["Region explains it"]
    assert "0" not in why["Region explains it"].replace("not_supported", "")


def test_a_finding_with_no_gate_row_is_not_reported_as_gated(investigation):
    """"Gate not run" and "gate failed" are different verdicts."""
    pid, _ = investigation
    text = ho.build(pid).render()
    assert "gate: not run" in text
    assert "certifiable" not in text.replace("NOT certifiable", "")


def test_a_gate_verdict_travels_with_its_finding(investigation):
    pid, _ = investigation
    store.save_gate_result(pid, "find-1", {
        "safe": False, "certifiable": False, "summary": "1 unsupported claim",
    })
    text = ho.build(pid).render()
    assert "NOT certifiable -- 1 unsupported claim" in text


def test_files_not_read_is_not_files_none(investigation, monkeypatch):
    """An unread list and an empty list must look different."""
    pid, _ = investigation
    assert ho.build(pid).files_written == []          # read, and nothing was written
    assert "none recorded" in ho.build(pid).render()

    def boom(_ids):
        raise RuntimeError("index unavailable")

    from app.engines import resources

    monkeypatch.setattr(resources, "_written", boom)
    unread = ho.build(pid)
    assert unread.files_written is None
    assert "NOT READ" in unread.render()


def test_the_handoff_says_what_it_does_not_contain(investigation):
    """A handoff that omits silently reads as complete."""
    pid, _ = investigation
    text = ho.build(pid).render()
    assert "NOT IN THIS HANDOFF" in text
    assert "transcript" in text
    # The product rule, carried into the artifact: code is never shown.
    assert "code that was generated" in text


# ----------------------------------------------------------------------
# THE OPEN QUESTION
# ----------------------------------------------------------------------
def test_the_open_question_is_the_strongest_outstanding_commitment_first(investigation):
    pid, rid = investigation
    live = {"preRegistration": [{
        "key": "plan-h2", "hypothesis": "Tenure protects against churn",
        "falsifier": "adjusted OR >= 1.0", "tested": False, "verdict": None,
    }]}
    questions = ho.build(pid, rid, live=live).open_question
    assert questions[0].startswith("test the pre-registered claim: Tenure protects")
    assert any("Ticket volume predicts churn" in q for q in questions)     # untested row
    assert any("test_hypothesis" in q for q in questions)                  # unrun plan step


def test_nothing_outstanding_says_so_rather_than_inventing_a_next_step(investigation):
    pid, _ = investigation
    empty = ho.Handoff(project_id=pid, run_id="r", run_status="complete", objective=OBJECTIVE)
    assert "nothing is outstanding" in empty.render()


def test_a_plan_step_that_never_ran_is_still_open_whichever_way_it_ended(investigation):
    """The filter is "not done", read from the ledger's own vocabulary.

    It was `status in ("pending", "skipped")` — `run_ledger`'s two unrun
    spellings, re-typed in this module. Rename one there and this matched
    nothing, the step dropped out of STILL OPEN, and no test noticed. Both of its
    spellings are exercised here: a planned step is "pending" while the run is in
    flight and "skipped" once it has ended without running it.
    """
    pid, rid = investigation
    live = ho.build(pid, rid).open_question                    # run still running
    assert any("test_hypothesis" in q for q in live)
    assert not any("profile_dataset" in q for q in live)       # it ran, at step 0

    store.finish_run(rid, status="complete")
    ended = ho.build(pid, rid).open_question
    assert any("test_hypothesis" in q for q in ended)          # now "skipped"
    assert not any("profile_dataset" in q for q in ended)


def test_every_kind_the_user_can_record_reaches_the_handoff(investigation, monkeypatch):
    """No fact the user stated may vanish between the ledger and the handoff.

    The standing kinds are what is LEFT of `memory.KINDS` after the kinds that
    render in a block of their own, so a kind added there is carried by default.
    The previous spelling filtered `memory.KINDS` down to a hardcoded three,
    which could not change the result and made the literal — not `memory.KINDS` —
    the real list: the fourth kind added below would have been live in the ledger
    and silently absent here, with the block printing the other three as if they
    were the complete set. Hence the added kind: without it this test passes
    either way, because the two spellings agree on today's six.
    """
    pid, _ = investigation
    monkeypatch.setattr(memory, "KINDS", memory.KINDS + ("requirement",))
    memory.record(pid, [{"kind": k, "statement": f"statement of a {k}"} for k in memory.KINDS])
    text = ho.build(pid).render(budget_tokens=1_000_000)
    missing = [k for k in memory.KINDS if f"statement of a {k}" not in text]
    assert missing == []


def test_a_mid_run_handoff_sees_the_pre_registration_the_store_does_not_hold_yet(investigation):
    """The loop persists steps as they happen and its registry only at the end.

    Without `live`, a handoff taken mid-run shows no pre-registered hypotheses
    at all, and the fresh agent silently drops what the run had committed to.
    """
    pid, rid = investigation
    live = {"preRegistration": [{
        "hypothesis": "Tenure protects against churn", "falsifier": "OR >= 1.0",
        "tested": False, "verdict": None,
    }]}
    assert not any("Tenure protects" in q for q in ho.build(pid, rid).open_question)
    assert any("Tenure protects" in q for q in ho.build(pid, rid, live=live).open_question)


# ----------------------------------------------------------------------
# BOUNDED — AND BOUNDED IN THE RIGHT ORDER
# ----------------------------------------------------------------------
@pytest.fixture()
def heavy(investigation):
    """A run long enough that the handoff has to give something up."""
    pid, rid = investigation
    for i in range(40):
        store.save_finding(rid, pid, {
            "id": f"find-h{i}", "title": f"finding {i} " + "t" * 60,
            "description": "Point-biserial r = 0.41 on 4,100 rows. " * 5,
            "metricImpact": "r = 0.41", "confidence": 0.8,
        })
    return pid, rid


def test_the_render_is_bounded(heavy):
    """A handoff that grows with the run defeats its own purpose."""
    pid, _ = heavy
    from app.engines.context_engine import estimate_tokens

    unbounded = ho.build(pid).render(budget_tokens=1_000_000)
    assert estimate_tokens(unbounded) > 1_200          # it really is oversized
    assert estimate_tokens(ho.build(pid).render(budget_tokens=1_200)) <= 1_200


def test_the_smallest_render_still_carries_everything_resumption_needs(investigation):
    """The reduction ladder may never reach the five load-bearing blocks.

    This is the whole guard on that promise. It replaced a set-intersection
    between `NEVER_REDUCED` and `_REDUCTIONS` — two hand-typed name lists, one of
    them referenced nowhere else in the codebase, so it could only fail when
    somebody edited one of the two literals. A rung named anything at all that
    dropped the ruled-out block passed it; this test reads the render.
    """
    pid, _ = investigation
    text = ho.build(pid).render(budget_tokens=1)
    assert OBJECTIVE in text                                   # objective
    assert "we cannot use the pre-2019 rows" in text           # constraints
    assert "test_hypothesis" in text                           # the plan
    assert "The March spike is seasonality" in text            # ruled out
    assert "STILL OPEN" in text                                # the open question
    # Nothing was written in this workspace and there is one short finding, so no
    # rung on the ladder would make this render smaller. None is taken, and the
    # handoff claims none: a reduction that saves nothing is still a claim, and a
    # handoff that says it dropped what it kept is a handoff being read wrong.
    assert "FILES WRITTEN BY THIS WORKSPACE'S RUNS: none recorded." in text
    assert "list the workspace to re-derive it" not in text
    assert "find-1" in text
    assert "the finding rows themselves" not in text


def test_findings_degrade_before_they_disappear(heavy):
    """The ladder gives up the body before the row: the id is how you get it back."""
    pid, _ = heavy
    h = ho.build(pid)
    stages = [h._render(ho._REDUCTIONS[:i]) for i in range(len(ho._REDUCTIONS) + 1)]
    # Every rung actually costs less than the one above it. A "reduction" that
    # grows the render is not a reduction, and this ladder had one.
    assert [len(s) for s in stages] == sorted((len(s) for s in stages), reverse=True)
    # ADDRESSED BY RUNG NAME, NOT BY POSITION. This read `stages[1]`,
    # `stages[2]`, `stages[3]`, which encodes WHERE the two finding rungs sit in
    # the ladder rather than the invariant it is named for -- so inserting a
    # cheaper rung above them failed a test whose claim still held. The claim is
    # "the body goes before the row and the id is how you get the row back",
    # and it is now asserted against the stage each rung actually produces.
    names = [name for name, _ in ho._REDUCTIONS]
    before_bodies = stages[names.index("finding_bodies")]
    after_bodies = stages[names.index("finding_bodies") + 1]
    after_rows = stages[names.index("findings") + 1]
    assert "Point-biserial r = 0.41" in before_bodies    # body still there
    assert "Point-biserial r = 0.41" not in after_bodies  # body gone, row kept
    assert "find-1" in after_bodies
    assert "find-1" not in after_rows                   # row gone, count kept
    assert f"{len(h.findings)} finding(s) recorded" in after_rows


def test_a_rung_that_saves_nothing_is_neither_taken_nor_claimed():
    """20 findings, no descriptions: there are no bodies to give up.

    The other half of the ladder's own guard, which only ever asked the files
    question — for both body rungs it answered "are there findings?". So over
    bodyless findings the finding_bodies rung was taken across an empty block:
    stage 2 came out LARGER than stage 1 ([998, 998, 1032, 467] measured), and a
    stage larger than the one above it can never fit a budget that one missed.
    The rung was dead, the ladder fell from every finding row straight to none of
    them, and the render said "the text of each finding -- its id ... is still
    here" about ids it had just deleted and bodies that never existed.
    """
    from app.engines.context_engine import estimate_tokens

    h = ho.Handoff(
        project_id="p", run_id="r", run_status="complete", objective=OBJECTIVE,
        files_written=[],
        findings=[{"id": f"f{i}", "title": "t" * 40, "body": ""} for i in range(20)],
    )
    stages = [h._render(ho._REDUCTIONS[:i]) for i in range(len(ho._REDUCTIONS) + 1)]
    assert [len(s) for s in stages] == sorted((len(s) for s in stages), reverse=True)

    # One token under the full render, which is where the dead rung was chosen.
    tight = h.render(budget_tokens=estimate_tokens(h.render(budget_tokens=1_000_000)) - 1)
    assert "the text of each finding" not in tight       # not taken, so not claimed
    assert "20 finding(s) recorded, not listed here" in tight   # what it did take, named


def test_an_artifact_built_by_hand_still_says_what_it_omits(investigation):
    """The promise belongs to the artifact, not to `build`.

    `not_included` used to default to [] with the omissions attached inside
    `build`, so a Handoff constructed any other way — the one two tests in this
    file construct — rendered the "NOT IN THIS HANDOFF" header with nothing under
    it. A header announcing an omission list followed by no omissions reads as
    "nothing was omitted", which is the misreading the block exists to prevent.
    """
    pid, _ = investigation
    text = ho.Handoff(project_id=pid, run_id="r", run_status="complete", objective=OBJECTIVE).render()
    assert "code that was generated" in text     # the product rule travels with it
    assert "transcript" in text
    assert not text.endswith(":")


# ----------------------------------------------------------------------
# RESUMPTION: the handoff, the objective, and nothing else
# ----------------------------------------------------------------------
def test_a_fresh_context_rebuilt_from_the_handoff_alone_can_continue(investigation):
    """No transcript, no findings list, no hypotheses list — just the handoff."""
    pid, _ = investigation
    h = ho.build(pid)
    assembled = ContextEngine.assemble_prompt_context(
        objective=OBJECTIVE,
        constraints={},
        dataset_profile=None,
        active_hypothesis=None,
        findings=[],
        hypotheses=[],
        handoff=h,
        history=None,
    )
    text = assembled.text
    assert OBJECTIVE in text
    assert "test_hypothesis" in text                        # the plan
    assert "The March spike is seasonality" in text         # ruled out
    assert "it was not a billing bug" in text
    assert "STILL OPEN" in text                             # the open question
    assert "we cannot use the pre-2019 rows" in text        # the user's constraint
    assert [s.name for s in assembled.sections][:2] == ["objective", "handoff"]


def test_the_handoff_is_the_last_thing_evicted_and_shrinks_before_it_goes(investigation):
    """Under pressure the transcript's replacement must not be the first cut."""
    pid, _ = investigation
    from app.engines.context_engine import ContextBudget

    assembled = ContextEngine.assemble_prompt_context(
        objective=OBJECTIVE,
        constraints={},
        dataset_profile={"fileName": "churn.csv", "rowCount": 4100, "columns": [
            {"name": f"c{i}", "type": "float64"} for i in range(60)
        ]},
        active_hypothesis=None,
        findings=[{"id": f"f{i}", "title": "t" * 200, "metricImpact": "r = 0.1"} for i in range(6)],
        hypotheses=[{"id": f"h{i}", "status": "refuted", "statement": "s" * 200} for i in range(6)],
        recent_observation="\n".join(f"line {i}" for i in range(400)),
        handoff=ho.build(pid),
        budget=ContextBudget(window=1_500, output_reserve=200),
    )
    names = [d.section for d in assembled.dropped if d.reason == "dropped"]
    assert "handoff" not in names
    assert "observation" in names
    # It stayed, and it still carries what cannot be rediscovered.
    assert "we cannot use the pre-2019 rows" in assembled.text
    assert "The March spike is seasonality" in assembled.text


def test_the_shrink_asks_the_handoff_to_re_render_rather_than_clipping_it(heavy):
    """Clipping text mid-block would cut a ruled-out line in half and keep the rest.

    Asserted on the OUTPUT, not on the source. This was a grep for
    `renderer(budget_tokens=t)` in `context_engine`, which pinned that the lambda
    existed: deleting the eviction loop's call to it left the test green.
    """
    pid, _ = heavy
    from app.engines.context_engine import ContextBudget

    assembled = ContextEngine.assemble_prompt_context(
        objective=OBJECTIVE, constraints={}, dataset_profile=None, active_hypothesis=None,
        findings=[], hypotheses=[],
        handoff=ho.build(pid),
        budget=ContextBudget(window=2_000, output_reserve=200),
    )
    assert any(d.section == "handoff" and d.reason == "trimmed" for d in assembled.dropped)
    block = [s.text for s in assembled.sections if s.name == "handoff"][0]
    # A re-render, not a slice: it is a whole handoff, headed and terminated.
    assert block.startswith(ho.HANDOFF_HEADER)
    assert "NOT IN THIS HANDOFF" in block
    assert "The March spike is seasonality" in block          # ruled out, intact


def test_a_handoff_too_big_for_the_window_overruns_rather_than_vanishing(investigation):
    """`render` says the consumer reports the overrun. This is that consumer.

    It did the opposite: below the render's ~350-token floor the section was
    zeroed, so the prompt went out with no handoff and no marker, and
    `over_budget` — computed after the cut — was False. What the model then read
    as the bounds on the work was `render_objective`'s invented default (RAM <=
    1024 MB, CPU Only), with the user's real standing constraint gone.
    """
    pid, _ = investigation
    from app.engines.context_engine import ContextBudget

    assembled = ContextEngine.assemble_prompt_context(
        objective=OBJECTIVE, constraints={}, dataset_profile=None, active_hypothesis=None,
        findings=[], hypotheses=[], handoff=ho.build(pid),
        budget=ContextBudget(window=500, output_reserve=200),   # available 255 < the floor
    )
    assert "we cannot use the pre-2019 rows" in assembled.text
    assert "it was not a billing bug" in assembled.text
    assert assembled.over_budget is True
    assert any(d.reason == "over_budget" for d in assembled.dropped)


def test_a_handoff_that_cannot_re_render_leaves_a_marker_where_it_was(investigation):
    """A plain string has no renderer, so it can only go whole — visibly.

    `.dropped` is structured output for the caller; the model sees the prompt. A
    handoff that disappears from the prompt entirely is indistinguishable from a
    run with nothing to hand over, which is the one reading it must never get.
    """
    from app.engines.context_engine import ContextBudget

    assembled = ContextEngine.assemble_prompt_context(
        objective=OBJECTIVE, constraints={}, dataset_profile=None, active_hypothesis=None,
        findings=[], hypotheses=[], handoff="PLAIN TEXT HANDOFF " * 200,
        budget=ContextBudget(window=500, output_reserve=200),
    )
    assert "PLAIN TEXT HANDOFF" not in assembled.text
    assert "HANDOFF: DROPPED" in assembled.text
    assert any(d.section == "handoff" and d.reason == "dropped" for d in assembled.dropped)

    # It fits when there is room, and then it is the handoff itself, untouched.
    whole = ContextEngine.assemble_prompt_context(
        objective=OBJECTIVE, constraints={}, dataset_profile=None, active_hypothesis=None,
        findings=[], hypotheses=[], handoff="PLAIN TEXT HANDOFF",
    )
    assert "PLAIN TEXT HANDOFF" in whole.text
