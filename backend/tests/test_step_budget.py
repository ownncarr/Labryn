"""A step ceiling that answers to what the run is doing with its steps.

MEASURED, DABstep dev split: four of ten tasks ended at exactly 25 steps with
no answer — 1273, 1305, 1871, 2697. A constant ceiling cannot tell apart

    a run three steps from an answer, cut off
    a run that has learned nothing since step 9 and is rewriting the same
      failing script

and both report `max_steps`. One needed more room; the other needed to stop and
say what was missing.

The asymmetry is the design and most of what is asserted here: EXTENDING is
cheap (a run given ten more steps has spent ten more steps) and CUTTING is
dangerous (a run cut short has nothing), so the two rules are deliberately not
mirror images, and a cut never takes the steps a run needs to write up what it
found.
"""
import pytest

from app.engines import step_budget as budget
from app.engines.step_budget import Progress, reconsider


class _Step:
    """A step as `result.steps` holds them — only `.ok` is read."""

    def __init__(self, ok: bool):
        self.ok = ok


def _steps(*oks: bool) -> list[_Step]:
    return [_Step(ok) for ok in oks]


def _nothing() -> Progress:
    return Progress()


def _learned(n: int) -> Progress:
    """`n` things established. Which field they land in does not matter to the
    budget — a column named and a hypothesis settled both mean the run moved."""
    return Progress(columns=n)


# ----------------------------------------------------------------------
# CUTTING — needs BOTH halves, and never takes the write-up
# ----------------------------------------------------------------------
def test_a_run_that_learns_nothing_and_keeps_failing_is_cut():
    """The 1871/2697 shape: the same script, the same error, to the ceiling."""
    out = reconsider(
        cap=25,
        step_index=10,
        steps=_steps(*([True] * 5 + [False] * 3)),
        now=_nothing(),
        window_start=_nothing(),
    )
    assert out.changed
    assert out.cap == 10 + budget._MIN_REMAINING
    assert "nothing was established" in out.reason


def test_a_run_that_fails_repeatedly_but_is_learning_is_not_cut():
    """NON-VACUITY, and the more important half: failure is how analysis works.
    A run can fail three scripts in a row and learn the shape of the data from
    each failure, and cutting that run is cutting the run that is working."""
    out = reconsider(
        cap=25,
        step_index=10,
        steps=_steps(*([True] * 5 + [False] * 3)),
        now=_learned(4),
        window_start=_nothing(),
    )
    assert not out.changed
    assert out.cap == 25


def test_a_quiet_run_that_is_not_failing_is_not_cut():
    """NON-VACUITY, the other half. A run may plan, read a document and think
    for several steps without establishing anything, and silence is not the
    same as circling."""
    out = reconsider(
        cap=25,
        step_index=10,
        steps=_steps(*([True] * 8)),
        now=_nothing(),
        window_start=_nothing(),
    )
    assert not out.changed


def test_two_failures_are_a_coincidence():
    """`CIRCLING_FAILURES` is 3 because the recovery engine already escalates
    at two. A budget that cut at two would be a second opinion about the same
    evidence, arriving first."""
    out = reconsider(
        cap=25,
        step_index=10,
        steps=_steps(True, True, True, True, True, True, False, False),
        now=_nothing(),
        window_start=_nothing(),
    )
    assert not out.changed


def test_a_cut_always_leaves_room_to_write_up():
    """A cut that ends the run where it stands converts a partial result into
    nothing — which is precisely the defect `_finish_partial` exists to stop."""
    out = reconsider(
        cap=40,
        step_index=12,
        steps=_steps(*([False] * 4)),
        now=_nothing(),
        window_start=_nothing(),
    )
    assert out.cap - 12 == budget._MIN_REMAINING


def test_a_run_already_inside_its_last_few_steps_is_not_cut_further():
    """Cutting a run that has three steps left to two is not a saving, it is
    taking a step off the write-up."""
    out = reconsider(
        cap=13,
        step_index=11,
        steps=_steps(*([False] * 4)),
        now=_nothing(),
        window_start=_nothing(),
    )
    assert not out.changed
    assert out.cap == 13


# ----------------------------------------------------------------------
# EXTENDING — on progress, near the ceiling, bounded
# ----------------------------------------------------------------------
def test_a_run_still_learning_near_its_ceiling_gets_more_room():
    """The 1273/1305 shape: the answer was three steps away."""
    out = reconsider(
        cap=25,
        step_index=24,
        steps=_steps(*([True] * 8)),
        now=_learned(6),
        window_start=_nothing(),
    )
    assert out.changed
    assert out.cap > 25
    assert "still learning" in out.reason


def test_a_run_with_room_left_is_not_extended_early():
    """NON-VACUITY. The ceiling moves when it is about to bind, not whenever
    the run is going well — an extension granted at step 3 is a number chosen
    just as blindly as the one it replaced."""
    out = reconsider(
        cap=25,
        step_index=3,
        steps=_steps(True, True, True),
        now=_learned(6),
        window_start=_nothing(),
    )
    assert not out.changed


def test_a_run_that_has_learned_nothing_is_not_extended():
    """NON-VACUITY. Running out of steps is not itself a reason to get more."""
    out = reconsider(
        cap=25,
        step_index=24,
        steps=_steps(*([True] * 8)),
        now=_nothing(),
        window_start=_nothing(),
    )
    assert not out.changed
    assert out.cap == 25


def test_the_hard_ceiling_holds():
    """A productive-looking loop must not be able to bill forever. This is a
    bound on cost, not a judgement about analysis."""
    out = reconsider(
        cap=budget.HARD_CEILING,
        step_index=budget.HARD_CEILING - 1,
        steps=_steps(*([True] * 8)),
        now=_learned(50),
        window_start=_nothing(),
    )
    assert not out.changed
    assert out.cap == budget.HARD_CEILING


def test_an_extension_never_steps_over_the_hard_ceiling():
    out = reconsider(
        cap=budget.HARD_CEILING - 2,
        step_index=budget.HARD_CEILING - 3,
        steps=_steps(*([True] * 8)),
        now=_learned(50),
        window_start=_nothing(),
    )
    assert out.cap == budget.HARD_CEILING


# ----------------------------------------------------------------------
# THE TWO DESIGN CORRECTIONS, each found by a run behaving badly
# ----------------------------------------------------------------------
def test_a_deliberately_tiny_budget_is_not_extended_at_all():
    """TWO MEASUREMENTS, and the second superseded the first.

    A flat +10 on a ceiling of 2 is a sixfold increase: a caller that asked for
    two steps got six and left by a different door. Making the extension
    proportionate took that to 4 — and a run capped at 2 still consumed twice
    the work its caller planned for, and still left by the wrong door. A
    doubling is a doubling.

    So the floor is a full `WINDOW`: below it there has not yet been a window to
    judge, and "is this run still going somewhere" is a question this engine
    cannot honestly answer. A caller who says 2 means 2 — a smoke check, a cheap
    preview, a test — not a run that bumped into a ceiling it did not choose.
    """
    out = reconsider(
        cap=2, step_index=1, steps=_steps(True), now=_learned(3),
        window_start=_nothing(),
    )
    assert not out.changed
    assert out.cap == 2, "a deliberate budget was spent past what was asked for"


def test_the_floor_is_the_progress_window_not_a_number_picked_for_it():
    """NON-VACUITY for the floor: a cap AT the window still extends. The rule is
    'there must have been a window to judge', not 'small runs are second
    class'."""
    out = reconsider(
        cap=budget.WINDOW, step_index=budget.WINDOW - 1,
        steps=_steps(*([True] * 8)), now=_learned(3), window_start=_nothing(),
    )
    assert out.changed
    assert out.cap > budget.WINDOW


def test_a_large_ceiling_still_gets_a_useful_window():
    out = reconsider(
        cap=25, step_index=24, steps=_steps(*([True] * 8)), now=_learned(3),
        window_start=_nothing(),
    )
    assert out.cap == 25 + budget.EXTEND_BY


def test_one_early_finding_does_not_justify_a_second_extension():
    """MEASURED: early in a run the window covers every step taken, so a single
    profile at step 1 went on justifying extension at steps 4, 8 and 12 — the
    run grew its ceiling forever on one finding. The question a SECOND
    extension has to answer is "you were given more room, did you use it", and
    only a baseline taken at the last change can answer it."""
    learned = _learned(3)
    out = reconsider(
        cap=12,
        step_index=11,
        steps=_steps(*([True] * 8)),
        now=learned,
        window_start=_nothing(),   # the window still remembers the finding
        since_change=learned,      # but nothing has been learned since the last extension
    )
    assert not out.changed


def test_progress_after_an_extension_earns_the_next_one():
    """NON-VACUITY for the rule above: a run that USED the room it was given
    keeps qualifying."""
    out = reconsider(
        cap=12,
        step_index=11,
        steps=_steps(*([True] * 8)),
        now=_learned(5),
        window_start=_nothing(),
        since_change=_learned(3),
    )
    assert out.changed
    assert out.cap > 12


# ----------------------------------------------------------------------
# WHAT COUNTS AS PROGRESS
# ----------------------------------------------------------------------
def test_a_settled_claim_counts_however_it_was_settled():
    """A REFUTED hypothesis is progress. Counting verdicts rather than
    successes is the whole reason this reads adjudications: a run that proves
    its idea wrong has learned as much as one that proves it right, and a
    budget rewarding only confirmation would pay for optimism."""
    refuted = Progress(hypotheses=2, adjudicated=2)
    assert refuted.gained_over(Progress(hypotheses=2)) == 2


def test_repeating_the_same_measurement_is_not_progress():
    """MEASURED: the first version counted evidence-ledger items, which grow on
    every grounded step — so a run profiling the same file over and over looked
    like it was learning and extended its ceiling forever. Every field here is
    keyed by identity, so doing the same work twice leaves the numbers where
    they were."""
    same = Progress(columns=4, relations=2)
    assert same.gained_over(same) == 0


def test_progress_never_goes_negative():
    """A structure that shrinks — a graph rebuilt, a hypothesis withdrawn — is
    not evidence that the run went backwards, and must not read as a cut."""
    assert Progress(columns=1).gained_over(Progress(columns=5)) == 0


def test_a_run_with_no_structures_at_all_reads_as_zero_not_as_an_error():
    """A budget decision must never be the thing that kills a run."""
    class _Bare:
        pass

    assert budget.snapshot(_Bare()).total == 0


def test_an_unreadable_structure_still_reads_as_zero():
    class _Hostile:
        def __len__(self):
            raise RuntimeError("no")

    class _Loop:
        registered = _Hostile()

    assert budget.snapshot(_Loop()).total == 0


def test_a_missing_ok_flag_is_read_as_a_success():
    """Absence of a failure marker is not a failure. Reading it as one would
    make the cut rule fire on any step shape this engine does not recognise."""
    out = reconsider(
        cap=25, step_index=10, steps=[{}, {}, {}, {}],
        now=_nothing(), window_start=_nothing(),
    )
    assert not out.changed


# ----------------------------------------------------------------------
# THE DEADLOCK NOTE — what a cut run is told
# ----------------------------------------------------------------------
def test_a_cut_run_is_told_what_is_missing_not_merely_that_it_stopped(
    tmp_path, monkeypatch
):
    """A cut is a deadlock, and a deadlock is where `moonshot` earns its place:
    the engine that speaks only once every conventional path is closed. Its
    REFUSAL is the useful half here — declining, it returns `instead`, the
    paths that exist and were never walked, which is exactly the answer to "why
    can you not answer this"."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop("proj-deadlock")
    decision = reconsider(
        cap=25, step_index=10, steps=_steps(*([False] * 4)),
        now=_nothing(), window_start=_nothing(),
    )
    note = loop._deadlock_note("what drives churn?", decision)

    assert "OUT OF ROAD" in note
    # NOT VACUOUS: the cut's own reason contains the word "established", so
    # asserting on that would pass on a note that said nothing beyond the cut.
    # What has to be there is the instruction that distinguishes this door from
    # a silent stop — say what is missing, by name.
    assert "what would be needed to answer the rest" in note
    assert "a named column" in note
    assert str(getattr(decision, "reason", "")) != note, "the note added nothing"


def test_a_moved_ceiling_says_why_it_is_where_it_is(tmp_path, monkeypatch):
    """A ceiling that moved and then reported a bare number is the misleading
    half of a movable budget. A run cut from 25 to 13 says "the step ceiling of
    13 was reached", which sends the reader to raise a limit that was never the
    constraint — it stopped because it was circling, and the cut IS the
    finding."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop, LoopResult, Step

    loop = AgentLoop("proj-ceiling-note")
    loop._budget_notes = ["cut because it was circling"]
    result = LoopResult(steps=[Step(
        index=1, thought="t", tool="profile_dataset", args={}, observation="x", ok=True,
        duration_sec=0.0)])
    loop._settle_at_ceiling(result, 13)

    assert result.stopped_detail
    assert "13" in result.stopped_detail
    assert "circling" in result.stopped_detail


def test_an_unmoved_ceiling_says_only_that_it_was_reached(tmp_path, monkeypatch):
    """NON-VACUITY. Most runs reach an unmoved ceiling, and a sentence
    explaining a decision that was never taken is noise in the one place a
    reader is looking for the real constraint."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop, LoopResult, Step

    loop = AgentLoop("proj-ceiling-plain")
    result = LoopResult(steps=[Step(
        index=1, thought="t", tool="profile_dataset", args={}, observation="x", ok=True,
        duration_sec=0.0)])
    loop._settle_at_ceiling(result, 25)

    assert result.stopped_detail == (
        "the step ceiling of 25 was reached before the agent wrote a conclusion")


def test_the_deadlock_note_survives_moonshot_being_unavailable(tmp_path, monkeypatch):
    """This runs at the worst moment a run has. A failure to compose advice
    must not also take the write-up."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    import app.engines.moonshot as moonshot_mod
    from app.engines.agent_loop import AgentLoop

    def _boom(*_a, **_k):
        raise RuntimeError("provider down")

    monkeypatch.setattr(moonshot_mod, "consider", _boom)

    note = AgentLoop("proj-deadlock-2")._deadlock_note("why?", reconsider(
        cap=25, step_index=10, steps=_steps(*([False] * 4)),
        now=_nothing(), window_start=_nothing(),
    ))
    assert "OUT OF ROAD" in note
    assert "what could not be" in note


def test_progress_is_actually_visible_on_a_real_run(tmp_path, monkeypatch):
    """THE SILENT-ZERO CHECK, and the only one that holds.

    `snapshot` is defensive by design — a budget decision must never be the
    thing that kills a run — which means a renamed attribute reads as zero
    rather than raising, the ceiling never moves, and nothing anywhere fails.
    Three readers were found broken that way this round, all silent.

    So this grounds one real measurement through the real loop and asserts the
    budget can SEE it. Checking that `graph.nodes` exists by reading the source
    is what missed the other three.
    """
    import pandas as pd
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-budget-sees"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": [1, 2, 3], "b": [4.0, 5.0, 6.0], "c": list("xyz")}).to_csv(
        data / "d.csv", index=False)

    loop = AgentLoop(pid, dataset_path="data/d.csv")
    assert budget.snapshot(loop).total == 0, "nothing has been measured yet"

    _obs, ok, _err = loop._execute(
        "profile_dataset", {"tool": "profile_dataset", "path": "data/d.csv"}, 1)
    assert ok

    after = budget.snapshot(loop)
    assert after.columns >= 3, (
        "the dependency graph learned the columns and the budget could not see "
        f"them: {after}")


# ----------------------------------------------------------------------
# WHAT WAS MISSING REACHES THE USER, NOT ONLY THE MODEL
# ----------------------------------------------------------------------
def _loop_with(tmp_path, monkeypatch, pid):
    import pandas as pd
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": [1, 2, 3], "b": [4.0, 5.0, 6.0]}).to_csv(data / "d.csv", index=False)
    loop = AgentLoop(pid, dataset_path="data/d.csv")
    loop._execute("profile_dataset", {"tool": "profile_dataset", "path": "data/d.csv"}, 1)
    return loop


def test_the_untried_paths_are_stated_in_the_users_write_up(tmp_path, monkeypatch):
    """`_deadlock_note` composes exactly the sentence the user needs and writes
    it into the STEP OBSERVATION — an instruction to the model, which is the
    party that has just run out of steps to act on it. If it dies at the
    ceiling the harness writes the partial itself, and the user got
    measurements and no statement of what was missing."""
    import app.engines.moonshot as moonshot_mod

    loop = _loop_with(tmp_path, monkeypatch, "proj-missing")

    class _Declined:
        engaged = False
        because = "two approaches are still open"
        instead = ["test the registered hypothesis h1", "read the fee manual"]

    monkeypatch.setattr(moonshot_mod, "consider", lambda *a, **k: _Declined())
    loop._deadlock_note("why?", reconsider(
        cap=25, step_index=10, steps=_steps(*([False] * 4)),
        now=_nothing(), window_start=_nothing(),
    ))

    from app.engines.agent_loop import Step

    answer = loop._partial_answer([Step(
        index=1, thought="t", tool="profile_dataset", args={},
        observation="rows: 3", ok=True, duration_sec=0.0)], "max_steps")

    assert "WHAT WAS NOT TRIED" in answer
    assert "test the registered hypothesis h1" in answer
    # It is NOT dressed as evidence — the one thing a speculative list in a
    # result must never be.
    assert "not findings" in answer


def test_a_run_that_never_deadlocked_says_nothing_about_untried_paths(
    tmp_path, monkeypatch
):
    """NON-VACUITY. Most partial runs simply ran out of room, and a section
    listing 'what was not tried' on every one of them is noise that makes the
    real case invisible."""
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-no-deadlock")
    answer = loop._partial_answer([Step(
        index=1, thought="t", tool="profile_dataset", args={},
        observation="rows: 3", ok=True, duration_sec=0.0)], "max_steps")

    assert "WHAT WAS NOT TRIED" not in answer


def test_partial_answer_summarises_tool_output_without_internal_fields(
    tmp_path, monkeypatch
):
    """A partial result is user progress, not a raw engine transcript."""
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-sanitised-partial")
    loop.objective = "make a chart of group means"
    answer = loop._partial_answer([Step(
        index=1,
        thought="join",
        tool="transform_data",
        args={},
        observation=(
            "STATUS: ok\n"
            "sourcePath: /tmp/source.csv\n"
            "outputPath: /tmp/out.csv\n"
            "readBackAs: data/out.csv\n"
            "rowsBefore: 10\n"
            "rowsOut: 4\n"
            "columnsAfter: 3\n"
            "result[2]{group,value}:\n"
            "  North,7\n"
            "  South,4\n"
        ),
        ok=True,
        duration_sec=0.0,
        produced=["data/out.csv"],
    )], "max_steps")

    assert answer
    assert "wrote data/out.csv" in answer
    assert "rows out: 4" in answer
    assert "North,7" in answer
    for internal in ("STATUS: ok", "sourcePath", "outputPath", "readBackAs",
                     "rowsBefore", "columnsAfter"):
        assert internal not in answer
    assert "requested durable deliverable is still missing" in answer


def test_partial_answer_labels_untested_hypotheses_as_open_work(
    tmp_path, monkeypatch
):
    """A registered hypothesis in a partial report is not a conclusion."""
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-open-hypothesis")
    loop.registered["h1"] = {
        "hypothesis": "The prior report holds up",
        "tested": False,
    }

    answer = loop._partial_answer([Step(
        index=1, thought="t", tool="profile_dataset", args={},
        observation="rows: 3", ok=True, duration_sec=0.0)], "max_steps")

    assert "Untested hypothesis remains: The prior report holds up" in answer
    assert "\n  • The prior report holds up" not in answer


def test_partial_lead_summary_resolves_joined_lookup_codes(tmp_path, monkeypatch):
    """A partial answer should not expose internal group codes when the run
    already joined the lookup table that names them."""
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-lookup-summary")
    data = tmp_path / "proj-lookup-summary" / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "shed_lookup.csv").write_text(
        "shed_code,tarring_shed\nS1,Brackmoor\nS2,Oxhey\n",
        encoding="utf-8",
    )
    loop.objective = "which tarring_shed leads and by how much?"

    joined = Step(
        index=1,
        thought="join",
        tool="transform_data",
        args={"ops": [{"op": "join", "right": "data/shed_lookup.csv", "on": ["shed_code"]}]},
        observation="rowsOut: 18",
        ok=True,
        duration_sec=0.0,
    )
    aggregate = Step(
        index=2,
        thought="aggregate",
        tool="transform_data",
        args={"ops": [{"op": "aggregate", "by": ["shed_code"], "agg": [
            {"column": "yarn_twist", "fn": "mean"}
        ]}]},
        observation=(
            "result[2]{shed_code,yarn_twist}:\n"
            "  S1,61.4\n"
            "  S2,57.5666666667\n"
        ),
        ok=True,
        duration_sec=0.0,
    )

    answer = loop._partial_answer([joined, aggregate], "budget_exhausted")

    assert "Answer: Brackmoor leads on yarn_twist" in answer
    assert "next highest is Oxhey" in answer
    assert "Answer: S1 leads" not in answer


def test_partial_step_summary_collapses_duplicate_tool_repeats(tmp_path, monkeypatch):
    """Repeated calls are useful as diagnostics but not as a wall of partial
    answer prose."""
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-duplicate-summary")
    answer = loop._partial_answer([Step(
        index=8,
        thought="repeat",
        tool="rank_signals",
        args={},
        observation=(
            "rank_signals was already called with these arguments at step 3, "
            "and every file that call read and wrote still holds exactly the "
            "bytes it read and wrote then -- checked against the run record, "
            "not assumed."
        ),
        ok=True,
        duration_sec=0.0,
    )], "max_steps")

    assert "repeated rank_signals; no new information was produced" in answer
    assert "every file that call read and wrote still holds" not in answer


def test_partial_answer_names_unscreened_derived_score_columns(
    tmp_path, monkeypatch
):
    """If leakage screening could not run, the partial result should not make
    the workspace look clean."""
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-unscreened-leakage")
    answer = loop._partial_answer([Step(
        index=0,
        thought="profile",
        tool="profile_dataset",
        args={},
        observation=(
            "columns[3]{name,type}:\n"
            "  group,text\n"
            "  outcome,numeric,1|0\n"
            "  outcome_score,numeric,10|0\n"
            "Leakage: verification_engine.screen_leakage did NOT run: "
            "no target column, so none of the 3 column(s) could be screened "
            "for leakage into one\n"
        ),
        ok=True,
        duration_sec=0.0,
    )], "max_steps")

    assert "Leakage screening did not run" in answer
    assert "outcome_score" in answer


def test_partial_answer_warns_about_separate_temporal_log_files(
    tmp_path, monkeypatch
):
    """A cross-sectional main table can still sit beside a temporal log whose
    predictor use needs precedence testing."""
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-temporal-log")
    data = tmp_path / "proj-temporal-log" / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "service_log.csv").write_text(
        "unit,service_date,downtime\nA,2026-01-05,4\n",
        encoding="utf-8",
    )

    answer = loop._partial_answer([Step(
        index=0,
        thought="profile",
        tool="profile_dataset",
        args={},
        observation=(
            "fileName: main.csv\n"
            "columns[2]{name,type}:\n"
            "  unit,text\n"
            "  score,numeric\n"
        ),
        ok=True,
        duration_sec=0.0,
    )], "max_steps")

    assert "temporal precedence was not tested" in answer
    assert "service records" in answer


def test_a_reframe_is_never_put_in_the_users_result(tmp_path, monkeypatch):
    """When moonshot ENGAGES it returns a reframe and proposals, which are
    speculation. They belong in the model's observation, where they are labelled
    'NOTHING HERE IS EVIDENCE' and can be measured — never in a result, where
    they would read as something the run found."""
    import app.engines.moonshot as moonshot_mod
    from app.engines.agent_loop import Step

    loop = _loop_with(tmp_path, monkeypatch, "proj-reframe")

    class _Engaged:
        engaged = True
        reframe = type("R", (), {"statement": "maybe the fee is per-scheme"})()
        proposals = [type("P", (), {"idea": "join on scheme and recompute"})()]

    monkeypatch.setattr(moonshot_mod, "consider", lambda *a, **k: _Engaged())
    note = loop._deadlock_note("why?", reconsider(
        cap=25, step_index=10, steps=_steps(*([False] * 4)),
        now=_nothing(), window_start=_nothing(),
    ))
    assert "per-scheme" in note, "the model is told the reframe"

    answer = loop._partial_answer([Step(
        index=1, thought="t", tool="profile_dataset", args={},
        observation="rows: 3", ok=True, duration_sec=0.0)], "max_steps")
    assert "per-scheme" not in answer, "speculation reached the user's result"
    assert "WHAT WAS NOT TRIED" not in answer


# ----------------------------------------------------------------------
# THE WIRING ITSELF — a ceiling that never moves in a real run is a no-op
# ----------------------------------------------------------------------
def test_the_ceiling_really_moves_inside_a_real_run(tmp_path, monkeypatch):
    """EVERY OTHER TEST HERE CALLS `reconsider` DIRECTLY, which proves the rules
    and proves nothing about the wiring. A `reconsider` whose result is
    discarded, or which is handed a `cap` that is not the loop's own, passes all
    of them and moves no ceiling — and the failure is silent, because a run that
    never extends looks exactly like a run that did not qualify.

    So this drives the real loop with a model that only ever profiles, and
    watches `self.max_steps` itself.
    """
    import pandas as pd
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    import app.engines.agent_loop as al
    from app.engines.agent_loop import AgentLoop
    from app.engines.llm import CompletionResult

    pid = "proj-moves"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    # SEVERAL FILES, because profiling ONE of them repeatedly is now refused by
    # `_produced_something`: an identical call returning an identical answer
    # bought nothing, and after three of them the step fails and `recovery`
    # refuses the rest as a byte-for-byte repeat. That is the correct behaviour
    # and it is tested elsewhere -- but it makes a single-file loop the wrong
    # VEHICLE for this test, which is about whether the ceiling wiring is a
    # no-op. Each file is real progress, so the run earns its extension the way
    # a real run does; the repeat at the end still proves work already done
    # earns no second one.
    for name in "abcdef":
        pd.DataFrame({name: range(30), "b": [i * 1.5 for i in range(30)],
                      "c": list("xyz") * 10}).to_csv(data / f"{name}.csv", index=False)
    pd.DataFrame({"a": range(30), "b": [i * 1.5 for i in range(30)],
                  "c": list("xyz") * 10}).to_csv(data / "d.csv", index=False)

    class _OnlyProfiles:
        """Profiles a NEW file each turn, then repeats the last one forever."""

        def __init__(self, *a, **k):
            self.seen = 0

        def __call__(self, *a, **k):
            return self

        def complete(self, prompt, *, schema=None, budget=None, **k):
            names = list("abcdef")
            path = f"data/{names[min(self.seen, len(names) - 1)]}.csv"
            self.seen += 1
            return CompletionResult(ok=True, source="model", data={
                "thought": "look", "tool": "profile_dataset", "path": path})

    monkeypatch.setattr(al, "LabrynnLLM", _OnlyProfiles())

    # AT the window floor, not below it: a cap under `WINDOW` is a deliberate
    # tiny budget and is never extended, so a fixture of 4 would prove only that
    # the floor works.
    started = budget.WINDOW
    loop = AgentLoop(pid, max_steps=started, dataset_path="data/d.csv")
    result = loop.run("what relates to what?", "data/d.csv")

    assert loop.max_steps > started, "the ceiling never moved: the wiring is a no-op"
    assert len(result.steps) > started, "the ceiling moved but the loop did not use it"
    assert loop._budget_notes, "the ceiling moved without recording why"
    # AND IT STOPS. The first profile establishes the columns; every profile
    # after it re-measures the same file and establishes nothing, so the
    # `since_change` baseline must refuse the second extension. A ceiling that
    # kept rising on one early finding is the defect that baseline exists for.
    # COUNT THE EXTENSIONS, not the notes: `_budget_notes` holds both kinds now,
    # and a run that re-profiles is expected to earn exactly one extension (the
    # first profile) and then be nudged for establishing nothing after it.
    raised = [n for n in loop._budget_notes if "The ceiling goes to" in n]
    assert len(raised) == 1, (
        f"the ceiling kept rising on work already done: {raised}")
    assert result.stopped_reason == "max_steps_partial"


# ----------------------------------------------------------------------
# GROUNDED EVIDENCE COUNTS TOO — the blind spot DABstep 1273 exposed
# ----------------------------------------------------------------------
def test_a_run_that_only_writes_scripts_is_not_invisible(tmp_path, monkeypatch):
    """MEASURED, DABstep 1273: 25 steps, all of them `run_python`, no grounding
    tool called once. Every graph/hypothesis field stayed at zero for the whole
    run, so the budget never extended it (no progress) and never cut it (fewer
    than three failures) — structurally blind to the one task shape it was
    built for.

    A cross-checked result block is real evidence: the harness re-derived it
    from the raw file in a channel that never saw the claim. Counting distinct
    grounded evidence makes such a run legible without ever counting the
    model's own output.
    """
    from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger

    class _Loop:
        ledger = EvidenceLedger()

    loop = _Loop()
    assert budget.snapshot(loop).evidence == 0

    loop.ledger.add(Evidence(EvidenceKind.RESULT_BLOCK, "mean_fee: 0.120132", "step-3"))
    assert budget.snapshot(loop).evidence == 1, (
        "a re-derived result block is evidence and must count as progress")


def test_re_measuring_the_same_thing_adds_no_evidence(tmp_path, monkeypatch):
    """The identity rule, applied to the ledger. MEASURED: five profiles of one
    file produce five grounded adds and ONE distinct content — so a run that
    re-profiles forever stays flat, which is the truth about it."""
    import pandas as pd
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-reprofile"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": range(30), "b": [i * 1.5 for i in range(30)]}).to_csv(
        data / "d.csv", index=False)

    loop = AgentLoop(pid, dataset_path="data/d.csv")
    for i in range(1, 6):
        loop._execute("profile_dataset", {"tool": "profile_dataset", "path": "data/d.csv"}, i)

    assert budget.snapshot(loop).evidence == 1, "repetition inflated the budget"


def test_the_models_own_stdout_is_never_progress():
    """The whole reason `run_python` is not a grounding tool: the model wrote
    the script, so what it printed is the model's word. A budget that counted
    stdout would pay a run to keep printing."""
    from app.engines.antihallucination import EvidenceLedger

    class _Loop:
        ledger = EvidenceLedger()

    loop = _Loop()
    loop.ledger.add_stdout("the average fee is 0.120132", "step-4")
    assert budget.snapshot(loop).evidence == 0


def test_distinct_measurements_of_different_things_each_count():
    """NON-VACUITY for the dedupe rule: it must fold repetition, not everything.
    A run reading five context files has learned five things."""
    from app.engines.antihallucination import Evidence, EvidenceKind, EvidenceLedger

    class _Loop:
        ledger = EvidenceLedger()

    loop = _Loop()
    for name in ("fees", "payments", "merchants"):
        loop.ledger.add(Evidence(EvidenceKind.DATASET_PROFILE, f"{name} cols 3", name))
    assert budget.snapshot(loop).evidence == 3


# ----------------------------------------------------------------------
# THE THIRD OUTCOME — a deadlock that is not circling
# ----------------------------------------------------------------------
def test_the_1273_shape_is_no_longer_invisible():
    """MEASURED, and this is the exact shape: 25 steps, two failures, an
    `evidence.labrynn` written as `{"items": []}` and a dependency graph with
    zero nodes. Not circling — the scripts ran — and not learning. The cut rule
    needs repeated failure and the extend rule needs progress, so neither fired,
    and the run spent its whole ceiling producing nothing."""
    out = reconsider(
        cap=25,
        step_index=9,
        steps=_steps(True, True, False, True, True, True, False, True),
        now=_nothing(),
        window_start=_nothing(),
    )
    assert out.nudge, "twenty-five steps of nothing and no rule had anything to say"
    assert not out.changed, "the ceiling must not move: the run is not circling"
    assert out.cap == 25


def test_a_nudge_never_takes_the_budget():
    """Cutting is the wrong answer here. The run is not wasting steps on a loop;
    it is working in a way the harness cannot certify, and taking its budget
    away does not teach it that."""
    out = reconsider(
        cap=40, step_index=20, steps=_steps(*([True] * 8)),
        now=_nothing(), window_start=_nothing(),
    )
    assert out.nudge
    assert out.cap == 40


def test_a_circling_run_is_cut_not_merely_nudged():
    """NON-VACUITY: the cut rule still owns its case. A run that is failing
    repeatedly AND learning nothing has been told already, and what it needs is
    less budget, not more words."""
    out = reconsider(
        cap=25, step_index=10, steps=_steps(*([False] * 4)),
        now=_nothing(), window_start=_nothing(),
    )
    assert out.changed
    assert not out.nudge


def test_a_learning_run_is_never_nudged():
    """NON-VACUITY. The nudge is last precisely so a run with anything to show
    never receives it."""
    out = reconsider(
        cap=25, step_index=10, steps=_steps(*([True] * 8)),
        now=_learned(3), window_start=_nothing(),
    )
    assert not out.nudge


def test_a_run_is_not_nudged_before_it_has_had_a_window():
    """Three steps in with nothing established is a run that has just started,
    not a deadlock."""
    out = reconsider(
        cap=25, step_index=3, steps=_steps(True, True, True),
        now=_nothing(), window_start=_nothing(),
    )
    assert not out.nudge


def test_a_nudge_is_said_once_a_window_not_every_step():
    """A note repeated every step is a note nobody reads — and the per-step
    grounding note this escalates from is already being ignored, so repeating
    it faster is demonstrably not the fix."""
    out = reconsider(
        cap=25, step_index=10, steps=_steps(*([True] * 8)),
        now=_nothing(), window_start=_nothing(), last_nudge=9,
    )
    assert not out.nudge

    later = reconsider(
        cap=25, step_index=17, steps=_steps(*([True] * 8)),
        now=_nothing(), window_start=_nothing(), last_nudge=9,
    )
    assert later.nudge, "a window later, still nothing, and still worth saying"


def test_a_nudged_run_is_not_told_it_is_out_of_budget(tmp_path, monkeypatch):
    """The header has to be the true one. "OUT OF ROAD" on a run with twenty
    steps left is a false statement in the one message meant to make it change
    course, and a run told its budget is gone will rush to a conclusion it has
    not got."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    nudge = reconsider(
        cap=25, step_index=10, steps=_steps(*([True] * 8)),
        now=_nothing(), window_start=_nothing(),
    )
    note = AgentLoop("proj-nudge")._deadlock_note("why?", nudge)
    assert "OUT OF ROAD" not in note
    assert "NOTHING TO SHOW YET" in note


def test_a_script_only_run_is_actually_told_inside_a_real_loop(tmp_path, monkeypatch):
    """THE WIRING, not the rule. A `nudge` the caller ignores changes nothing
    about DABstep 1273, and the failure is silent in exactly the way the
    ceiling-extension wiring was: the run behaves identically either way.

    So this drives the real loop with a model that only ever writes scripts —
    the 1273 behaviour — and reads the observation the run was handed.
    """
    import pandas as pd
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    import app.engines.agent_loop as al
    from app.engines.agent_loop import AgentLoop
    from app.engines.llm import CompletionResult

    pid = "proj-scripts-only"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": range(20), "b": [i * 2.0 for i in range(20)]}).to_csv(
        data / "d.csv", index=False)

    class _OnlyScripts:
        def __init__(self, *a, **k):
            self.prompts: list[str] = []

        def __call__(self, *a, **k):
            return self

        def complete(self, prompt, *, schema=None, budget=None, **k):
            # ASSERTED ON THE PROMPT, not on a field. The note's whole purpose
            # is to reach the model, and the model reads the prompt — checking
            # that it was stored somewhere would pass even if nothing was sent.
            self.prompts.append(prompt.full_text())
            return CompletionResult(ok=True, source="model", data={
                "thought": "compute it",
                "tool": "run_python",
                "code": "print('the average is 4.2')",
            })

    llm = _OnlyScripts()
    monkeypatch.setattr(al, "LabrynnLLM", llm)

    loop = AgentLoop(pid, max_steps=12, dataset_path="data/d.csv")
    result = loop.run("what is the average?", "data/d.csv")

    # It grounded nothing — that is the premise, not the finding.
    assert budget.snapshot(loop).total == 0, "the premise failed: something was grounded"
    # And it was TOLD so, in the run, while it still had steps to act on it.
    #
    # WHICH INTERVENTION SAYS IT HAS CHANGED, and the change is the point. This
    # used to assert on `reconsider`'s nudge, which needs `step_index >= 8`; the
    # grounding gate in `_next_action` now reaches the same run at step 3 and
    # does not ask — it takes `run_python` off the table and, two refusals
    # later, ends a run that was never going to produce anything. The nudge RULE
    # is unchanged and still pinned by the `reconsider` tests above; what no
    # longer happens is a run surviving to step 8 with an empty ledger for the
    # nudge to reach. Either notice satisfies what this test is actually for.
    saw = [p for p in llm.prompts
           if "NOTHING TO SHOW YET" in p or "has still observed nothing" in p]
    assert saw, "twelve steps of nothing and the model was never told"
    assert len(llm.prompts) < 12, (
        "the run burned its whole ceiling on a shape that was diagnosable at "
        f"step {al._GROUND_BY}; it spent {len(llm.prompts)} calls"
    )
    assert result.stopped_reason == "ungrounded", result.stopped_reason
    # NOT on the tool output. `step.observation` feeds the ledger, `on_step` and
    # `_partial_answer`, which quotes it to the user as something MEASURED.
    #
    # SCOPED TO STEPS THAT RAN, and the scope is the property rather than a
    # relaxation of it. Every consumer this comment names reads executed steps
    # only: the ledger is written on the dispatch path, `_partial_answer`
    # selects `s.ok`, and `on_step` streams the record the dispatch path built.
    # A turn the harness REFUSED before the tool ran has no tool output to
    # pollute — its observation IS the refusal, and since FIELD_01 F7 that
    # refusal is recorded as a step instead of leaving a hole in `index`.
    assert not [s for s in result.steps
                if s.ok
                and ("NOTHING TO SHOW YET" in (s.observation or "")
                     or "has still observed nothing" in (s.observation or ""))], (
        "harness prose is back on the tool output")
    # AND THE OTHER HALF, so the scope above cannot become a hole: a refused
    # turn is on the record, marked as not having run, and the indices are
    # contiguous — nothing consumed a step number and vanished.
    assert [s.index for s in result.steps] == list(range(len(result.steps))), (
        "a turn consumed an index and left no record")
    assert all(not s.ok and s.error_class == "RefusedBeforeExecution"
               for s in result.steps
               if "has still observed nothing" in (s.observation or "")
               or "NOTHING TO SHOW YET" in (s.observation or "")), (
        "a refused turn is filed as though its tool had run")


# ----------------------------------------------------------------------
# A RUN WITH NOTHING TO SHOW STILL OWES AN ACCOUNT OF ITSELF
# ----------------------------------------------------------------------
def test_a_run_that_grounded_nothing_says_what_was_missing(tmp_path, monkeypatch):
    """MEASURED, DABstep 1273 on this engine: 25 steps, `grounded_steps: 0`,
    tools read_file and run_python, `answer_text: ''`. The user got one sentence
    — "the step ceiling of 25 was reached before the agent wrote a conclusion" —
    which says why the run STOPPED and nothing about what it would have needed.

    THIS IS NOT THE REVERTED CHANGE. That one wrote a partial RESULT for a run
    that measured nothing, so every dead run arrived dressed as a finding.
    Nothing here touches `answer`, `run_status` or the finding count.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop, LoopResult, Step

    loop = AgentLoop("proj-empty-handed")
    loop._unwalked_paths = ["read the fee manual", "profile fees.json"]
    # Constructed the way `run` constructs it — the ceiling is the default door.
    result = LoopResult(stopped_reason="max_steps", steps=[
        Step(index=i, thought="t", tool="run_python", args={},
             observation="printed something", ok=True, duration_sec=0.0)
        for i in range(1, 4)])

    loop._settle_at_ceiling(result, 25)

    # Still a plain failure. This is the half the revert was right about.
    assert result.answer is None, "a run that measured nothing has no result"
    assert result.stopped_reason == "max_steps"
    assert result.run_status == "failed"
    # And it explains itself.
    assert "grounded" in result.stopped_detail
    assert "read the fee manual" in result.stopped_detail
    assert "profile_dataset" in result.stopped_detail, "what a measurement would take"


def test_a_run_that_measured_something_still_writes_it_up(tmp_path, monkeypatch):
    """NON-VACUITY. The explanation is for the empty-handed case only — a run
    with measurements must still produce its partial result, which is the defect
    `_finish_partial` was built for in the first place."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop, LoopResult, Step

    loop = AgentLoop("proj-measured")
    result = LoopResult(steps=[Step(
        index=1, thought="t", tool="profile_dataset", args={},
        observation="rows: 3", ok=True, duration_sec=0.0)])

    loop._settle_at_ceiling(result, 25)

    assert result.run_status == "partial"
    assert result.answer and "PARTIAL RESULT" in result.answer


# ----------------------------------------------------------------------
# THE NOTE IS RESERVED FOR, NOT APPENDED AND HOPED FOR
# ----------------------------------------------------------------------
def test_the_note_survives_a_long_observation(tmp_path, monkeypatch):
    """`history` keeps `observation[:MAX_OBSERVATION_CHARS]`, so a note appended
    to the end of a long observation is the part that gets cut — and the
    observations that trigger a deadlock are the longest kind, a script's whole
    stdout. The note would reach the model precisely when least needed.

    This file has fixed the same defect twice before, for the sandbox grounding
    note and the COLLECTION COLUMNS note.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop, MAX_OBSERVATION_CHARS

    huge = "\n".join(f"line {i} of a very chatty script" for i in range(2000))
    assert len(huge) > MAX_OBSERVATION_CHARS, "the fixture is not actually long"

    out = AgentLoop("proj-room")._with_room_for(huge, "THE NOTE THAT MUST SURVIVE")
    assert len(out) <= MAX_OBSERVATION_CHARS
    assert "THE NOTE THAT MUST SURVIVE" in out[-200:], "the note was cut again"
    assert "line 0" in out, "the observation was discarded entirely"


def test_a_short_observation_is_not_trimmed_at_all(tmp_path, monkeypatch):
    """NON-VACUITY. Most observations fit, and trimming one that fits would
    lose data to solve a problem it does not have."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    out = AgentLoop("proj-room-2")._with_room_for("rows: 3\ncols: 2", "NOTE")
    assert out == "rows: 3\ncols: 2\n\nNOTE"
    assert "trimmed" not in out


def test_the_note_is_never_itself_truncated(tmp_path, monkeypatch):
    """A half sentence of advice is worse than none.

    THE NOTE'S LENGTH IS A LITERAL, and that is the point. It used to be
    `"N" * (MAX_OBSERVATION_CHARS // 2)` against an observation of
    `"x" * MAX_OBSERVATION_CHARS`, so both sides of the test moved with the
    constant — at a cap of 1 the note is the empty string, `"" in out` is
    trivially true, and this test passes against a `_with_room_for` that
    truncates everything. `_with_room_for` reads that constant for itself; a
    test that also reads it is asserting the implementation back to itself.
    The same shape is what let `_PAGES_BEFORE_A_SCRIPT = 1` survive 13 tests.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop, MAX_OBSERVATION_CHARS

    note = "N" * 200
    out = AgentLoop("proj-room-3")._with_room_for("x" * 50_000, note)
    assert note in out
    # And the whole point of making room: the result still fits the cap. The
    # constant appears only here, inside the assertion, where the function's
    # own contract is what is being read -- never as the size of the input.
    assert len(out) <= MAX_OBSERVATION_CHARS


# ----------------------------------------------------------------------
# THE HARNESS'S OWN ADVICE IS NOT EVIDENCE
# ----------------------------------------------------------------------
def test_a_budget_note_never_enters_the_ledger(tmp_path, monkeypatch):
    """MEASURED, and found by the wiring test above: a run that only re-profiled
    one file climbed 8 -> 16 -> 26 -> ... -> 80, each extension citing "1 new
    finding", while re-profiling establishes nothing.

    The findings were the NOTE. The budget appends its text to `observation`,
    and the ledger records `content=observation` for a grounding tool, so the
    note made an otherwise-identical profile distinct:

        nudge -> evidence +1 -> "progress" -> extend -> window -> nudge -> ...

    The runaway ceiling was the cheap half. The ledger is what claims are
    checked against, and harness prose sitting in it as DATASET_PROFILE evidence
    is the same hole as citing a figure you wrote into a file yourself.
    """
    import pandas as pd
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    import app.engines.agent_loop as al
    from app.engines.agent_loop import AgentLoop
    from app.engines.llm import CompletionResult

    pid = "proj-no-contamination"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": range(30), "b": [i * 1.5 for i in range(30)],
                  "c": list("xyz") * 10}).to_csv(data / "d.csv", index=False)

    class _OnlyProfiles:
        def __init__(self, *a, **k):
            pass

        def __call__(self, *a, **k):
            return self

        def complete(self, prompt, *, schema=None, budget=None, **k):
            return CompletionResult(ok=True, source="model", data={
                "thought": "look", "tool": "profile_dataset", "path": "data/d.csv"})

    monkeypatch.setattr(al, "LabrynnLLM", _OnlyProfiles())

    loop = AgentLoop(pid, max_steps=budget.WINDOW, dataset_path="data/d.csv")
    result = loop.run("what relates to what?", "data/d.csv")

    # No harness prose anywhere in the ledger.
    for item in loop.ledger.items:
        for phrase in ("NOTHING TO SHOW YET", "OUT OF ROAD", "step ceiling",
                       "new finding(s) since"):
            assert phrase not in str(item.content), (
                f"harness advice was recorded as {item.kind}: {phrase}")

    # And the note stays off the tool output entirely — it reaches the model
    # through `history`, which is where the model actually reads.
    assert not any("NOTHING TO SHOW YET" in (s.observation or "") or
                   "OUT OF ROAD" in (s.observation or "")
                   for s in result.steps), "harness prose is on the tool output"


def test_the_ceiling_cannot_extend_on_its_own_notes(tmp_path, monkeypatch):
    """The feedback loop, asserted as a bound. A run doing the same thing over
    and over must reach a ceiling and stop, not ratchet to HARD_CEILING on the
    strength of the notes complaining that it is doing the same thing."""
    import pandas as pd
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    import app.engines.agent_loop as al
    from app.engines.agent_loop import AgentLoop
    from app.engines.llm import CompletionResult

    pid = "proj-no-ratchet"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": range(30), "b": [i * 1.5 for i in range(30)]}).to_csv(
        data / "d.csv", index=False)

    class _OnlyProfiles:
        def __init__(self, *a, **k):
            pass

        def __call__(self, *a, **k):
            return self

        def complete(self, prompt, *, schema=None, budget=None, **k):
            return CompletionResult(ok=True, source="model", data={
                "thought": "look", "tool": "profile_dataset", "path": "data/d.csv"})

    monkeypatch.setattr(al, "LabrynnLLM", _OnlyProfiles())

    loop = AgentLoop(pid, max_steps=budget.WINDOW, dataset_path="data/d.csv")
    loop.run("what relates to what?", "data/d.csv")

    assert loop.max_steps < budget.HARD_CEILING, (
        f"the ceiling ratcheted to {loop.max_steps} on repeated work")


# ----------------------------------------------------------------------
# THE AUDIT BATCH — defects found by adversarial review of this round
# ----------------------------------------------------------------------
def test_an_untestable_hypothesis_is_not_progress():
    """`record_hypothesis` keys on `feature or f"h{len(registered)+1}"`, so a
    call naming no feature mints a fresh key every time. That made progress
    FREE: two such calls with the ceiling about to bind bought an extension,
    and since the baseline resets on every change, one more bought the next.
    It could also reverse a cut."""
    class _Loop:
        registered = {
            "h1": {"hypothesis": "something", "feature": ""},
            "h2": {"hypothesis": "something else", "feature": "   "},
        }

    assert budget.snapshot(_Loop()).hypotheses == 0


def test_a_hypothesis_that_names_a_feature_still_counts():
    """NON-VACUITY. Registering a real, testable claim IS progress — the
    question got sharper."""
    class _Loop:
        registered = {"churn": {"hypothesis": "x drives churn", "feature": "x"}}

    assert budget.snapshot(_Loop()).hypotheses == 1


def test_raising_the_step_ceiling_also_funds_it(tmp_path, monkeypatch):
    """`budget_for_steps` exists to stop two ceilings on one run disagreeing —
    its own docstring says "the smaller one silently decides, and `max_steps`
    stops meaning what it says". Raising the step ceiling without raising the
    token ceiling reintroduced exactly that: the run is told "the ceiling goes
    to 46" and then stopped at `budget_exhausted` by a budget sized for 25."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop("proj-funding", max_steps=25)
    before_tokens = loop.budget.max_total_tokens
    before_calls = loop.budget.max_calls

    loop.max_steps = 45
    loop._raise_funding()

    assert loop.budget.max_total_tokens > before_tokens, "the steps were not funded"
    assert loop.budget.max_calls > before_calls


def test_an_operators_explicit_token_cap_is_never_raised(tmp_path, monkeypatch):
    """An explicit `max_tokens` is somebody capping spend deliberately. An
    engine that raises it has overruled a decision it was not asked about."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop("proj-capped", max_steps=25, max_tokens=50_000)
    loop.max_steps = 60
    loop._raise_funding()

    assert loop.budget.max_total_tokens == 50_000, "the operator's cap was overruled"


def test_funding_never_goes_down(tmp_path, monkeypatch):
    """A CUT must not take back tokens the run may need for its write-up."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    loop = AgentLoop("proj-cut-funding", max_steps=40)
    before = loop.budget.max_total_tokens
    loop.max_steps = 12
    loop._raise_funding()

    assert loop.budget.max_total_tokens == before


def test_derived_funding_tracks_the_runs_measured_step_cost(tmp_path, monkeypatch):
    from app.config import settings
    from app.engines.agent_loop import AgentLoop
    from app.engines.llm.budget import LEDGER, TokenUsage

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    loop = AgentLoop("proj-measured-funding", max_steps=12)
    original = loop.budget.max_total_tokens
    try:
        LEDGER.record(loop.scope, TokenUsage(input_tokens=180_000, calls=4))
        loop._raise_funding(steps_taken=3)
        assert loop.budget.max_total_tokens >= 180_000 + 10 * 60_000
        assert loop.budget.max_total_tokens > original
    finally:
        LEDGER.reset(loop.scope)


def test_measured_spend_never_overrides_an_explicit_token_cap(tmp_path, monkeypatch):
    from app.config import settings
    from app.engines.agent_loop import AgentLoop
    from app.engines.llm.budget import LEDGER, TokenUsage

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    loop = AgentLoop("proj-explicit-funding", max_steps=12, max_tokens=100_000)
    try:
        LEDGER.record(loop.scope, TokenUsage(input_tokens=80_000, calls=2))
        loop._raise_funding(steps_taken=2)
        assert loop.budget.max_total_tokens == 100_000
    finally:
        LEDGER.reset(loop.scope)
