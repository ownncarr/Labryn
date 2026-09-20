"""A model switch recompiles from typed state. The previous model's prose does not travel.

    "The model never owns continuity. Labrynn owns continuity."

The four things the user named as BREAK CONDITIONS get a test each, and each one
is written so that it FAILS if the protection is removed rather than so that it
passes today:

  1. the old transcript is reused        -> `test_the_previous_models_turns_are_...`
  2. state is not durable                -> `test_a_switch_that_cannot_be_read_...`
  3. the small model receives the full prompt -> `test_a_target_too_small_...`
  4. the final answer loses provenance   -> `test_a_cited_figure_survives_...`

GATE 2 — TWO DOMAINS SHARING NO VOCABULARY. Every structural claim below runs in
both, parametrised on `domain`:

  * a MARBLE QUARRY block-splitting log -- bench, wedge, feather, saw-cut, block
  * a PERFUMERY maceration ledger -- tincture, absolute, sillage, vial, maceration

No noun, verb or unit is shared, and neither pair is on the excluded list. For
THIS capability the second domain proves something specific: a switch is
CONTENT-BLIND. It reads a model key, a token count and a set of store rows, and
it may not read what the investigation is about -- so the same operations over
two corpora with no word in common must produce the same structure, the same
refusals and the same omission manifest.
"""
import json

import pytest

from app import store
from app.engines import handoff as ho
from app.engines import model_session as ms
from app.engines.prompt_compiler import Measured, unmeasured

# ----------------------------------------------------------------------
# TWO DOMAINS, NO SHARED VOCABULARY
# ----------------------------------------------------------------------
QUARRY = {
    "id": "quarry",
    "objective": "How many blocks split off the north bench below the saw-cut depth?",
    "tool": "profile_dataset",
    "observation": (
        "north bench: 1,204 blocks logged. wedge-and-feather splits 0.050 of them; "
        "mean saw-cut depth -3 cm against the bench face. " * 12),
    "finding": "Blocks split with wedge and feather run shallower than the saw-cut",
    "body": "Bench-face depth -3 cm on 1,204 blocks.",
    "ruled_out": "The north bench splits along the grain",
    "file": "bench_log.csv",
    "contract": {
        "question": "How many blocks split off the north bench below the saw-cut depth?",
        "answerType": "number", "subjects": ["blocks"], "aggregation": "count",
        "unit": "blocks", "outputFormat": "value_with_label",
        "constraints": [{"field": "bench", "op": "eq", "value": "north", "kind": "filter"}],
        "grouping": [], "parsed": True, "notes": [],
    },
    "figure": "1,204",
}

PERFUMERY = {
    "id": "perfumery",
    "objective": "Which tinctures lost sillage after the long maceration?",
    "tool": "profile_dataset",
    "observation": (
        "vial batch: 1,204 tinctures decanted. absolute yield 0.050 per maceration; "
        "sillage drift -3 hours across the batch. " * 12),
    "finding": "Long maceration costs sillage in the citrus absolutes",
    "body": "Sillage drift -3 hours over 1,204 tinctures.",
    "ruled_out": "The vial seal is what loses the sillage",
    "file": "maceration_ledger.csv",
    "contract": {
        "question": "Which tinctures lost sillage after the long maceration?",
        "answerType": "set", "subjects": ["tinctures"], "aggregation": "none",
        "unit": "", "outputFormat": "list",
        "constraints": [{"field": "maceration", "op": "gt", "value": "30", "kind": "filter"}],
        "grouping": ["absolute"], "parsed": True, "notes": [],
    },
    "figure": "1,204",
}


@pytest.fixture(params=[QUARRY, PERFUMERY], ids=lambda d: d["id"])
def domain(request):
    return request.param


@pytest.fixture()
def investigation(domain, temp_workspace, monkeypatch):
    """One run's worth of durable state, in one domain, with nothing in memory.

    Everything a switched run must continue from is written to the STORE and
    then forgotten: the contract, the steps with their observations, a finding,
    a closed avenue, and one grounded citation. Nothing in the test holds a
    transcript, because the point is that nothing needs to.
    """
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid, rid = f"proj-{domain['id']}", f"run-{domain['id']}"
    store.upsert_project(pid, name=domain["id"], objective=domain["objective"],
                         constraints={"maxRamMb": 2048})
    store.create_run(rid, pid, domain["objective"])
    for i, tool in enumerate((domain["tool"], "test_hypothesis")):
        store.append_step(rid, pid, i, {
            "id": f"{rid}-s{i}", "timestamp": f"00:00:0{i}", "type": "EXECUTION",
            "title": tool, "description": f"ran {tool}",
            "stdout": domain["observation"],
            "agentAction": {"tool": tool, "index": i, "observation": domain["observation"]},
        })
    store.save_finding(rid, pid, {
        "id": f"find-{domain['id']}", "title": domain["finding"],
        "description": domain["body"], "metricImpact": "-3", "confidence": 0.8,
    })
    store.save_hypotheses(rid, pid, [
        {"id": "h-closed", "statement": domain["ruled_out"], "status": "refuted",
         "measured_effect": "0.050", "sample_n": 1204},
    ])
    store.save_run_state(rid, {
        "objectiveContract": domain["contract"],
        "bindings": {"cites": [{
            "slot": "count", "ref": f"step-0:{domain['tool']}",
            "value": domain["figure"], "grounded": True, "refResolved": True,
        }]},
    })
    yield pid, rid, domain
    store.delete_project(pid)


def _state(key="openrouter/openai/gpt-oss-20b@https://openrouter.ai/api/v1",
           window=131072, budget=None, profile="") -> ms.ModelSessionState:
    """A session state with every field sourced, built without a provider."""
    provider, model = "openrouter", key.split("/", 1)[1].split("@")[0]
    return ms.ModelSessionState(
        provider=provider, model=model, key=key,
        context_window=Measured(window, "test: a catalogue row"),
        safe_input_budget=(Measured(budget, "test: an observed refusal") if budget
                           else unmeasured("nothing sent to this endpoint yet")),
        max_output_tokens=Measured(16384, "test: a catalogue row"),
        tool_support=Measured(True, "test: a catalogue row"),
        json_reliability=Measured(1.0, "test: BUILD_EVAL schemaF, 0% for all 3"),
        cost_tier=unmeasured("test: unpriced"),
        prompt_profile=(Measured(profile, "test: the selected arm") if profile
                        else unmeasured("no prompt compiled yet")),
        observed_failures=Measured([], "test: nothing demoted"),
    )


# ======================================================================
# THE STATE TYPE — EVERY FIELD NAMES ITS SOURCE OR IS MARKED UNMEASURED
# ======================================================================
def test_a_field_set_without_a_source_is_refused_at_construction():
    """`ModelProfile.__post_init__`'s refusal, reused rather than re-argued.

    A session field that can be set to a bare number is a field that will be,
    and a switch decision justified by a number nobody measured is worse than
    one made with no number at all -- it looks like evidence.
    """
    with pytest.raises(ms.ContinuityError) as e:
        ms.ModelSessionState(
            provider="p", model="m", key="p/m@",
            context_window=131072,  # a bare int, not a Measured
            safe_input_budget=unmeasured("x"), max_output_tokens=unmeasured("x"),
            tool_support=unmeasured("x"), json_reliability=unmeasured("x"),
            cost_tier=unmeasured("x"), prompt_profile=unmeasured("x"),
            observed_failures=unmeasured("x"))
    assert "context_window" in str(e.value)


def test_every_field_either_names_a_source_or_says_it_is_unmeasured():
    """No third state. A field is sourced, or it says UNMEASURED out loud."""
    state = _state()
    described = state.describe()
    for name in ms._MEASURED_FIELDS:
        measured: Measured = getattr(state, name)
        assert name in described
        if measured.is_measured:
            assert measured.source, f"{name} claims measured with no source"
        else:
            assert f"{name}: UNMEASURED" in described
    assert state.unmeasured_fields() == ["safe_input_budget", "cost_tier", "prompt_profile"]


def test_max_tools_per_turn_is_refused_rather_than_merely_absent():
    """A refusal that is only an omission is a field somebody will helpfully add.

    It has a measurement and the measurement is a refusal: the router was right
    42.9% of the time and would have overruled 57.1%, and with structured output
    a wrongly narrowed set cannot be recovered inside the turn. So the reason
    travels with the absence.
    """
    assert "max_tools_per_turn" not in ms._MEASURED_FIELDS
    assert "max_tools_per_turn" in ms.REFUSED_FIELDS
    text = _state().describe()
    assert "max_tools_per_turn: REFUSED" in text
    assert "57.1%" in text


def test_json_reliability_is_carried_and_flagged_as_discriminating_nothing():
    """Measured, identical for all three models, and therefore useless to choose on."""
    assert "json_reliability" in ms.ZERO_SPREAD
    text = _state().describe()
    assert "ZERO SPREAD" in text
    # It is still PRESENT: dropping a measured number because it is flat would
    # invite the next builder to re-measure it hoping for a spread.
    assert "json_reliability: 1.0" in text


def test_a_reason_is_stated_or_it_is_unstated_and_never_guessed():
    """Four reasons a user can give, and one for the case nobody spoke."""
    assert ms._reason("credits") == ms.CREDITS
    assert ms._reason("User Choice") == ms.USER_CHOICE
    assert ms._reason("provider-issue") == ms.PROVIDER_ISSUE
    assert ms._reason("") == ms.UNSTATED
    assert ms._reason("because it felt slow") == ms.UNSTATED


# ======================================================================
# BREAK CONDITION 1 — THE OLD TRANSCRIPT IS REUSED
# ======================================================================
def test_the_previous_models_prose_reaching_the_prompt_raises(domain):
    """The loud break. A body prefix is enough; byte-identity is not required.

    A turn that survived a switch would arrive re-wrapped, truncated or demoted,
    so a guard that only catches an exact copy catches the one case nobody would
    write.
    """
    turn = f"[step 4] {domain['tool']}\n" + domain["observation"]
    probes = ms.transcript_probes([turn])
    assert probes, "a long turn produced no fingerprint to guard with"

    ms.assert_no_transcript("a prompt built from the store alone", probes)
    with pytest.raises(ms.ContinuityError) as e:
        ms.assert_no_transcript("PROMPT\n" + turn[:400], probes)
    assert "transcript" in str(e.value)


def test_a_turn_header_alone_is_not_evidence_the_transcript_survived(domain):
    """`[step 4] profile_dataset` is the HARNESS's words and recurs legitimately.

    A guard that fired on it would fire on a correct prompt, and a guard that
    cries wolf is deleted by the next person it annoys.
    """
    header_only = f"[step 4] {domain['tool']}\nshort"
    assert ms.transcript_probes([header_only]) == ()
    probes = ms.transcript_probes([f"[step 4] {domain['tool']}\n" + domain["observation"]])
    ms.assert_no_transcript(f"[step 9] {domain['tool']} is available", probes)


def test_the_switch_drops_the_turns_rather_than_compacting_them(domain, temp_workspace,
                                                               monkeypatch):
    """Every other compressor keeps a turn recoverable. A switch must not.

    `demote_finished_reads` and `distil_history` both make a turn smaller and
    leave a handle back to the bytes, which is right for one model's record of
    its own work. Across a change of model it is wrong at any size: the turn is
    another model's voice.
    """
    from app.engines import agent_loop

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = f"proj-drop-{domain['id']}"
    store.upsert_project(pid, name="drop", objective=domain["objective"])
    loop = agent_loop.AgentLoop(pid, max_steps=2)
    history = [f"[step 0] {domain['tool']}\n" + domain["observation"],
               f"[step 1] test_hypothesis\n" + domain["observation"]]
    loop._history_ref = history

    monkeypatch.setattr(ms, "open_session", lambda *a, **k: ms.SwitchEvent(
        at=0.0, project_id=pid, run_id=loop.run_id, previous_key="a/b@",
        new_key="c/d@", reason=ms.CREDITS, prompt_profile="", verdict="RUNS", shortfall=0))
    loop.switch_model("openai/gpt-oss-20b", reason="credits")

    assert loop._switch_mark == 2, "the switch did not mark where the old turns end"
    assert loop._switch_pending is True
    assert len(loop._switch_probes) == 2
    # The fingerprints are of the BODIES, so they cannot match the harness's own
    # turn headers -- which is what makes the guard usable at all.
    assert all(not p.startswith("[step") for p in loop._switch_probes)
    store.delete_project(pid)


# ======================================================================
# BREAK CONDITION 2 — STATE IS NOT DURABLE
# ======================================================================
def test_a_switch_is_read_back_off_the_disk_it_was_just_written_to(temp_workspace):
    """The record survives the write, verified by reading it again, not by hoping."""
    event = ms.SwitchEvent(at=1.0, project_id="p", run_id="r", previous_key="a/b@",
                           new_key="c/d@", reason=ms.CREDITS, prompt_profile="p1",
                           verdict="RUNS", shortfall=0)
    ms.record_switch(event)
    rows = ms.switches("p")
    assert len(rows) == 1
    assert rows[0]["previousKey"] == "a/b@" and rows[0]["newKey"] == "c/d@"
    assert rows[0]["reason"] == ms.CREDITS and rows[0]["promptProfile"] == "p1"
    # And it is on the DISK, not in a process-local dict: read the file directly.
    raw = json.loads(ms._path().read_text(encoding="utf-8"))
    assert raw["p"]["switches"][0]["newKey"] == "c/d@"


def test_a_switch_that_cannot_be_persisted_raises_rather_than_continuing(temp_workspace,
                                                                         monkeypatch):
    """The one durable write in this product that verifies itself, and why.

    An unwritable capability row costs one re-learn. An unwritable SWITCH row
    costs the investigation: the switch is the event that licenses throwing the
    previous model's context away, so a run that continues past a failed write
    has destroyed its own continuity and kept nothing in its place -- silently,
    and again on the next run.
    """
    monkeypatch.setattr(ms, "_write", lambda data: (_ for _ in ()).throw(OSError("read-only")))
    with pytest.raises(ms.ContinuityError) as e:
        ms.record_switch(ms.SwitchEvent(
            at=1.0, project_id="p", run_id="r", previous_key="a/b@", new_key="c/d@",
            reason=ms.COST, prompt_profile="", verdict="RUNS", shortfall=0))
    assert "could not be persisted" in str(e.value)


def test_a_write_that_succeeds_and_does_not_read_back_also_raises(temp_workspace,
                                                                  monkeypatch):
    """Atomicity is not durability. `os.replace` cannot promise the row is there."""
    monkeypatch.setattr(ms, "_write", lambda data: None)   # accepts, stores nothing
    with pytest.raises(ms.ContinuityError) as e:
        ms.record_switch(ms.SwitchEvent(
            at=1.0, project_id="p", run_id="r", previous_key="a/b@", new_key="c/d@",
            reason=ms.USER_CHOICE, prompt_profile="", verdict="RUNS", shortfall=0))
    assert "did not read back" in str(e.value)


def test_a_switch_is_detected_across_runs_and_not_only_when_somebody_says_so(temp_workspace):
    """A user does not tell the harness they switched. The harness wrote down what it was.

    First call opens a session and is NOT a switch -- opening is not switching
    away from something. The second, on a different key, is.
    """
    assert ms.open_session("p", "run-1", _state(key="a/big@")) is None
    assert (ms.last_session("p") or {})["key"] == "a/big@"
    event = ms.open_session("p", "run-2", _state(key="b/small@"), reason="credits")
    assert event is not None
    assert (event.previous_key, event.new_key) == ("a/big@", "b/small@")
    assert event.reason == ms.CREDITS
    # Same key again: no switch, and no row invented for a run that changed nothing.
    assert ms.open_session("p", "run-3", _state(key="b/small@")) is None
    assert len(ms.switches("p")) == 1


def test_an_undetected_switch_is_recorded_as_unstated_not_guessed(temp_workspace):
    """"Nobody said why" and "they said it was cost" are different facts."""
    ms.open_session("p", "run-1", _state(key="a/big@"))
    event = ms.open_session("p", "run-2", _state(key="b/small@"))
    assert event.reason == ms.UNSTATED


# ======================================================================
# BREAK CONDITION 3 — THE SMALL MODEL RECEIVES THE FULL PROMPT
# ======================================================================
def test_a_target_too_small_to_hold_the_preamble_says_so_with_the_shortfall():
    """Reported with a number, never raised. The user's own wording.

    An 8k window cannot run this harness at any tool set: fixed overhead is
    11,837 tokens with only the five always-reachable tools. What the switch
    owes is the SUBTRACTION, before a byte is sent -- not a provider error that
    names none of it and not a refusal on our own estimate.
    """
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    report = ms.fits(_state(window=8000), _ALWAYS_REACHABLE)
    assert report.ok is False
    assert report.shortfall == 3837
    assert "3,837" in report.report()
    assert "CANNOT RUN LABRYNN AT ALL" in report.report()
    # It did not raise, and the caller still holds a usable object.
    assert report.window_used == 8000


def test_a_small_successful_prompt_does_not_shrink_the_planning_window():
    """THE REGRESSION. A floor used as a ceiling is a permanent downgrade.

    CAUGHT BY A REAL CALL, not by reading. `planning_window` preferred
    `safe_input_budget`; a 7-token confirmation prompt to a 131,072-token model
    recorded `largest_accepted_prompt_tokens = 7`, and `fits` then reported
    CANNOT_RUN short by 11,830 tokens about a model that runs fine.

    BUILD_WINDOW PART 3 names the mistake: the shrink is a CEILING and the grow
    is a FLOOR, and they are not symmetric operations on one number. With no
    refusal on record, the learned bound is evidence that AT LEAST that much
    fits, and evidence of nothing above it.
    """
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    tiny_success = _state(window=131072, budget=7)
    assert tiny_success.safe_input_budget.value == 7      # still carried
    assert tiny_success.planning_window == 131072          # and not planned against
    assert ms.fits(tiny_success, _ALWAYS_REACHABLE).ok is True


def test_the_learned_bound_reaches_a_plan_through_detect_window_and_not_around_it():
    """One resolver, not two. `clamp_to_observed` applies both bounds correctly.

    The catalogue says what a model id usually means; an observation says what
    THIS endpoint did. Both matter, and `detect_window` already combines them --
    `max(candidate, accepted)` then `min(candidate, rejected - 1)`, in that
    order, so a refusal always wins and an acceptance never lowers anything. A
    second combination in this module could only ever disagree with the first,
    and within one real call it did.
    """
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    # The window as `detect_window` resolved it IS what gets planned against,
    # whatever else the session carries.
    refused_down = _state(window=8000, budget=7999)   # clamp already applied
    assert refused_down.planning_window == 8000
    report = ms.fits(refused_down, _ALWAYS_REACHABLE)
    assert report.ok is False and report.shortfall == 3837
    assert report.window_source == refused_down.context_window.source


def test_a_switch_records_the_verdict_so_a_later_death_can_be_told_apart(temp_workspace):
    """A run that was warned and one that was not are different runs."""
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    ms.open_session("p", "run-1", _state(key="a/big@", window=131072),
                    reachable=_ALWAYS_REACHABLE)
    event = ms.open_session("p", "run-2", _state(key="b/tiny@", window=8000),
                            reason="cost", reachable=_ALWAYS_REACHABLE)
    assert event.verdict == "CANNOT_RUN"
    assert event.shortfall == 3837
    assert "SHORT BY 3,837 TOKENS" in event.report()
    assert ms.switches("p")[0]["shortfall"] == 3837


# ======================================================================
# BREAK CONDITION 4 — THE FINAL ANSWER LOSES PROVENANCE
# ======================================================================
def test_a_cited_figure_survives_the_switch_with_the_ref_that_grounds_it(investigation):
    """The write-up model must be able to cite what the setup model established.

    Otherwise the last run either re-derives every figure -- paying twice, and
    getting a second answer when the sample differs -- or states them with no
    citation at all, which is the provenance loss the user named.
    """
    pid, rid, domain = investigation
    h = ho.build(pid, rid)
    refs = {c["ref"] for c in h.cited}
    assert f"step-0:{domain['tool']}" in refs
    assert any(c["value"] == domain["figure"] for c in h.cited)
    text = h.render()
    assert domain["figure"] in text
    assert f"step-0:{domain['tool']}" in text


def test_a_ref_with_nothing_behind_it_is_never_carried(investigation):
    """`distill`'s rule, adopted whole: resolution is the ADMISSION test.

    A handoff that hands a fresh model a citation pointing at nothing is worse
    than one that admits it lost it -- the model spends the run acting as though
    the evidence were in hand. `_reading_ledger` telling a run that 45 KB it was
    HOLDING was UNREAD is what this refusal is paying for.
    """
    pid, rid, domain = investigation
    store.save_run_state(rid, {
        "objectiveContract": domain["contract"],
        "bindings": {"cites": [
            {"slot": "count", "ref": "step-77:invented_tool", "value": "9,999",
             "grounded": True, "refResolved": True},
        ]},
    })
    h = ho.build(pid, rid)
    assert h.cited == []
    assert "9,999" not in h.render()


def test_an_ungrounded_declaration_is_not_promoted_to_a_citation(investigation):
    """A model's assertion is not provenance, and must not acquire one in transit."""
    pid, rid, domain = investigation
    store.save_run_state(rid, {
        "objectiveContract": domain["contract"],
        "bindings": {"cites": [
            {"slot": "count", "ref": f"step-0:{domain['tool']}", "value": "42",
             "grounded": False, "refResolved": True},
        ]},
    })
    assert ho.build(pid, rid).cited == []


def test_every_evidence_ref_carried_resolved_when_it_was_carried(investigation):
    """The index the new model can still read, and it was checked, not assumed."""
    from app.engines import distill

    pid, rid, domain = investigation
    h = ho.build(pid, rid)
    assert h.evidence_refs, "a run with two recorded steps indexed neither"
    for entry in h.evidence_refs:
        assert distill.resolve(rid, entry["ref"]) is not None


def test_a_file_is_carried_with_the_hash_that_says_which_bytes(investigation, tmp_path):
    """A path says which file. A hash says which bytes. They are different facts."""
    from app.engines import run_graph
    from app.engines import workspace_tools as wt

    pid, rid, domain = investigation
    target = wt.project_root(pid) / domain["file"]
    target.write_text("bench,depth\n1,-3\n", encoding="utf-8")
    node = run_graph._file_node(pid, domain["file"], basis="test")
    assert node is not None and node.id.startswith(f"file:{domain['file']}@")
    graph = run_graph.Graph(kind="run", project_id=pid)
    graph.add_node(node)
    store.save_run_graph(pid, rid, graph)

    h = ho.build(pid, rid)
    assert domain["file"] in h.artifacts
    assert len(h.artifacts[domain["file"]]) == 12


# ======================================================================
# WHAT A SWITCHED RUN CONTINUES FROM: TYPED STATE
# ======================================================================
def test_the_handoff_carries_the_typed_contract_and_not_only_the_question(investigation):
    """`objective: str` was the question; this is what the answer has to BE."""
    pid, rid, domain = investigation
    h = ho.build(pid, rid)
    assert h.contract is not None
    text = h.render()
    assert "WHAT THE ANSWER HAS TO BE" in text
    assert domain["contract"]["answerType"] in text
    for c in domain["contract"]["constraints"]:
        assert c["field"] in text


def test_no_contract_and_an_unparsed_contract_are_different_facts(investigation):
    """Three states, and collapsing any pair of them leads a reader to the wrong fix.

    No contract filed is a wiring gap. A contract filed with `parsed: false` is
    a missing provider for the extraction. Both mean code cannot check the
    answer; the remedies are not the same.
    """
    pid, rid, domain = investigation
    store.save_run_state(rid, {})
    assert "no objective contract was filed" in ho.build(pid, rid).render()

    store.save_run_state(rid, {"objectiveContract": {
        **domain["contract"], "parsed": False, "notes": ["no provider for the extraction"]}})
    text = ho.build(pid, rid).render()
    assert "NOT PARSED" in text
    assert "no provider for the extraction" in text
    assert "UNCHECKED" in text


def test_what_already_failed_is_carried_and_is_outside_the_reduction_ladder(investigation):
    """A call that already failed costs a step to rediscover, and the step is dear."""
    pid, rid, domain = investigation
    # The shape `api.workflows._loop_step_record` persists: an InvestigationStep
    # on the outside for the API validator, `Step.to_dict()` inside
    # `agentAction`. The failure lives on the INSIDE, which is why the outer row
    # cannot be what decides whether a step failed.
    store.append_step(rid, pid, 2, {
        "id": f"{rid}-s2", "timestamp": "00:00:02", "type": "OBSERVATION",
        "title": "run_python (failed)", "description": "ran run_python",
        "stdout": "ModuleNotFoundError: no module named 'statsmodels'",
        "agentAction": {
            "tool": "run_python", "index": 2, "ok": False,
            "args": {"code": "import statsmodels"},
            "errorClass": "MISSING_DEPENDENCY",
            "observation": "ModuleNotFoundError: no module named 'statsmodels'",
        },
    })
    h = ho.build(pid, rid)
    assert any("statsmodels" in r for r in h.recovery)
    assert any("MISSING_DEPENDENCY" in r for r in h.recovery)
    # The steps that SUCCEEDED are not in here: a fresh context needs the
    # failures, and the successes are the findings.
    assert not any(domain["tool"] in r for r in h.recovery)
    assert "recovery" not in {name for name, _ in ho._REDUCTIONS}
    # Present even at the smallest render the ladder can produce.
    assert "statsmodels" in h.render(budget_tokens=1)


def test_the_omission_manifest_names_the_previous_model_whatever_built_the_artifact():
    """`not_included` is the ARTIFACT's promise, not one derivation's.

    A `Handoff` constructed any other way once rendered "NOT IN THIS HANDOFF"
    with nothing under it, which reads as "nothing was omitted". The line about
    the previous model's reasoning is in the DEFAULT for exactly that reason.
    """
    text = ho.Handoff(project_id="p", run_id="r", run_status="running",
                      objective="anything at all").render()
    assert "the previous model's reasoning" in text
    assert "You are not continuing someone else's conversation" in text


def test_the_session_block_says_which_model_is_reading_and_what_it_can_hold(investigation):
    """A reader that has just been handed an investigation is told what it is running on."""
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    pid, rid, _ = investigation
    state = _state(window=8000)
    block = dict(state.to_dict())
    block["fit"] = ms.fits(state, _ALWAYS_REACHABLE).report()
    block["unmeasured"] = state.unmeasured_fields()
    block["switch"] = {"previousKey": "a/big@", "newKey": state.key, "reason": ms.CREDITS}

    text = ho.build(pid, rid, live={"session": block}).render()
    assert "YOU ARE RUNNING ON" in text
    assert "THE MODEL CHANGED" in text and "a/big@" in text
    assert "3,837" in text
    assert "UNMEASURED for this model" in text


# ======================================================================
# GATE 2, ON THE OPERATION RATHER THAN ONLY ON THE ASSERTIONS
# ======================================================================
def test_the_switch_reads_a_token_count_and_a_key_and_never_the_words():
    """CONTENT-BLIND, asserted directly rather than inferred from two passing suites.

    Two prompts of the same length in two domains with no shared word must give
    the same verdict, the same shortfall and the same planning window. A result
    that differed between them would mean a switch had learned a vocabulary,
    which is not a thing a model session has.
    """
    from app.engines.agent_loop import _ALWAYS_REACHABLE

    verdicts = []
    for corpus in (QUARRY, PERFUMERY):
        probes = ms.transcript_probes([f"[step 0] {corpus['tool']}\n" + corpus["observation"]])
        report = ms.fits(_state(window=8000), _ALWAYS_REACHABLE)
        verdicts.append((len(probes), report.contract.verdict, report.shortfall,
                         report.window_used, len(probes[0])))
    assert verdicts[0] == verdicts[1]


def test_the_handoff_has_the_same_shape_in_both_domains_and_differs_only_in_words(domain,
                                                                                 investigation):
    """Same blocks, same order, same omission manifest. Different nouns.

    Asserted as a SHAPE rather than as equality of text -- forcing the text
    equal would mean picking two domains whose words happen to render
    identically, which is a rigged gate.
    """
    pid, rid, _ = investigation
    text = ho.build(pid, rid).render()
    for header in ("=== HANDOFF", "=== OBJECTIVE & BOUNDS ===", "WHAT THE ANSWER HAS TO BE",
                   "ALREADY RULED OUT", "ESTABLISHED SO FAR", "STILL OPEN -- START HERE:",
                   "NOT IN THIS HANDOFF"):
        assert header in text, f"{header} missing in the {domain['id']} domain"
    assert domain["ruled_out"] in text
    assert domain["finding"] in text


def test_a_switched_loop_budgets_against_the_new_models_window_not_the_old_one(
        temp_workspace, monkeypatch):
    """BREAK CONDITION 3, IN THE LOOP. The window must move WITH the model.

    `detect_window` resolves the PROCESS's active model when the client carries
    no window of its own, and the process's active model is whatever was
    constructed last -- not this run's. So a switched run would keep sizing every
    sub-budget as a fraction of the model it left behind, and a 131,072-token
    budget sent at a 16,384-token endpoint dies at step 0 with a provider error
    that names none of this.

    `switch_model` sets `llm.max_input_tokens`, which is layer 1 of
    `detect_window` used exactly as that function documents it: "a caller
    holding a configured client is the authority on that client."
    """
    from app.engines import agent_loop, llm_factory
    from app.engines.llm import capabilities as caps

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    monkeypatch.setattr(llm_factory, "_resolve_provider", lambda m: "scripted")
    # A catalogue that knows one model is large and the other is small.
    windows = {"big-model": 131072, "small-model": 16384}
    monkeypatch.setattr(llm_factory, "_window_for",
                        lambda provider, model: windows.get(model, 0))
    monkeypatch.setattr(caps, "clamp_to_observed", lambda w, why: (w, why))

    pid = "proj-window-moves"
    store.upsert_project(pid, name="w", objective="anything")
    loop = agent_loop.AgentLoop(pid, model="big-model", max_steps=2)
    loop.llm.max_input_tokens = windows["big-model"]
    assert loop._window_tokens() == 131072

    loop.switch_model("small-model", reason="cost")
    assert loop._window_tokens() == 16384, (
        "the switched run is still budgeting against the model it left behind")
    store.delete_project(pid)


def test_a_switch_back_to_the_same_model_records_nothing_and_keeps_the_history(
        temp_workspace, monkeypatch):
    """The no-op case, which is where a switch mechanism does its damage.

    Re-selecting the model already in use is not a switch: recording a row for
    it would make the switch ledger useless as a rate, and dropping the turns
    would cost a run its own context for no event at all.
    """
    from app.engines import agent_loop, llm_factory

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    monkeypatch.setattr(llm_factory, "_resolve_provider", lambda m: "scripted")
    pid = "proj-no-switch"
    store.upsert_project(pid, name="n", objective="anything")

    loop = agent_loop.AgentLoop(pid, model="one-model", max_steps=2)
    loop._history_ref = ["[step 0] profile_dataset\n" + "x" * 300]
    assert loop.switch_model("one-model", reason="user_choice") is None
    assert loop._switch_mark == 0 and loop._switch_pending is False
    assert ms.switches(pid) == []
    store.delete_project(pid)
