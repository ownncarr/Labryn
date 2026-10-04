"""GATE 2 FOR MILESTONE 2 — the four promotions, promoted AND replayed, twice.

WHY REPLAY AND NOT JUST PROMOTE
-------------------------------
`tests/test_engine_discovery.py` proves a tool now HAS a capability. That is
the table, and a table can be copied correctly and still be wrong: a mistaken
`arg_map` names the capability's argument the agent never sends, and the step
promotes, stores, and fails at the one moment nobody is watching it. So every
promotion here is carried through `from_agent_steps` out of an agent-shaped
step and then RUN, with the figure asserted.

WHY TWO DOMAINS THAT SHARE NO VOCABULARY
----------------------------------------
Passing on one set of nouns and failing on the other means a domain was
learned, not an operation. The two below share no column name, no file name,
no project name and no subject: a bakery's proofing log and a transit
platform's dwell log. Same semantics, disjoint words.

WHAT THIS DELIBERATELY DOES NOT COVER
-------------------------------------
* `page_open`. Its replay reaches the network, and a test that needs the
  internet to pass is a test that fails for reasons about the internet. Its
  BINDING is asserted here and its refusal path is exercised without a socket.
* Route parity with the live `agent_loop` branch. The capability calls the
  same engines in the same order; that the live branch has not since diverged
  is not something this file can see. Named in `ledgers/BUILD_PROMOTE.md`.
"""
import pytest

from app.engines.capabilities import UNPROMOTABLE_TOOLS, get_registry

#: Two domains, no shared vocabulary. Each tuple is
#: (project, file, sequence column, feature, target, restatement of the target).
#: The last one exists so the leakage screen has something real to quarantine:
#: a column that is the target in different units is the leak every ranking
#: engine surfaces first and the most dangerous number this system can emit.
_DOMAINS = [
    ("proofing-shed", "ovens.csv",
     "bake_seq", "proof_minutes", "loaf_weight_g", "loaf_weight_kg"),
    ("platform-dwell", "gates.csv",
     "trip_index", "dwell_seconds", "boardings", "boardings_hundreds"),
]


def _write_log(path, sequence, feature, target, restatement):
    """A small, deterministic, entirely invented log. No fixture, no download.

    Twelve levels of the driver over sixty rows, so every level repeats five
    times — which is what makes the functional-dependence check evaluable at
    all. `restatement` is the target in other units: a real leak, quarantined
    because the ROWS say it determines the target, not because of its name.
    """
    lines = [f"{sequence},{feature},{target},{restatement}"]
    for i in range(60):
        driver = 30 + i % 12
        measure = 400 + 5 * driver + (driver % 3) * 11
        lines.append(f"{i},{driver},{measure},{measure / 100:.4f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture
def workspace(temp_workspace, monkeypatch):
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    return temp_workspace


@pytest.mark.parametrize(
    "project,filename,sequence,feature,target,restatement", _DOMAINS)
def test_the_three_measuring_tools_promote_and_then_run(
    workspace, project, filename, sequence, feature, target, restatement
):
    """One investigation, three grounding steps, nothing dropped, all three run.

    BEFORE THIS PASS ALL THREE WERE DROPPED. `screen_leakage` was dropped from
    2 of 2 pipelines promoted in one measured field cycle, so every replay
    skipped the leakage screen the live run ran -- and reported `complete`.
    The assertion on `dropped` is the one that would have caught that.
    """
    from app import store
    from app.engines.pipeline_engine import PipelineEngine

    store.upsert_project(project, name=project)
    (workspace / project / "data").mkdir(parents=True, exist_ok=True)
    source = workspace / project / "data" / filename
    _write_log(source, sequence, feature, target, restatement)

    bindings = get_registry().tool_bindings()
    agent_steps = [
        {"tool": "screen_leakage", "ok": True,
         "thought": f"screen {target} before calling anything a driver of it",
         "args": {"path": str(source), "target": target}},
        {"tool": "test_hypothesis", "ok": True,
         "thought": f"does {feature} move {target}",
         "args": {"path": str(source), "feature": feature, "target": target}},
        {"tool": "test_precedence", "ok": True,
         "thought": f"does {feature} lead {target} or merely reflect it",
         "args": {"path": str(source), "feature": feature, "target": target,
                  "order_by": sequence, "max_lag": 4}},
    ]
    dropped: list[str] = []
    pipeline_id = PipelineEngine.from_agent_steps(
        project, f"{feature}-vs-{target}", agent_steps,
        dataset_path=str(source), skipped_out=dropped, run_id=f"run-{project}",
    )

    # -- PROMOTED. Three steps in, three steps out, through the registry. ---
    assert dropped == [], dropped
    steps = store.get_pipeline(pipeline_id)["steps"]
    assert [s["capability"] for s in steps] == [
        bindings["screen_leakage"][0],
        bindings["test_hypothesis"][0],
        bindings["test_precedence"][0],
    ]
    # The rename the registry declares is the rename that was stored, whatever
    # the registry says it is. A wrong `arg_map` fails here and nowhere else.
    for step, tool in zip(steps, ("screen_leakage", "test_hypothesis", "test_precedence")):
        assert bindings[tool][1]["path"] in step["args"]
        assert "path" not in step["args"] or bindings[tool][1]["path"] == "path"

    # -- AND REPLAYED. No model in the loop; every figure below is computed
    # -- by the harness over rows this test invented thirty lines ago.
    summary = PipelineEngine.run(pipeline_id, dataset_path=str(source))
    assert summary["status"] == "complete", summary["results"]
    screen, test, precedence = (r["output"] for r in summary["results"])

    # The leak is FOUND, by measurement and not by name: the restatement column
    # is the target in other units and the screen has to see that in the rows.
    # `basis` is asserted too — the row-level checks are the ones that can see
    # this, and a screen handed no rows reports the same shape having looked
    # at nothing.
    assert screen.get("basis") == "measured_from_rows", screen
    assert restatement in (screen.get("quarantined_columns") or []), screen
    assert not screen.get("checks_not_evaluated"), screen

    # The test is the test, on the new data, with a real n and a real p.
    assert test.get("status") == "ok", test
    assert test.get("feature") == feature and test.get("target") == target
    assert test.get("n") == 60 and 0.0 <= float(test["p_value"]) <= 1.0

    # And precedence answers about ORDER, on the axis it was told to use.
    # A lead-lag result carries a 25-entry rho profile, so `_summarise` stores
    # it as a preview rather than whole — which is the stored record's decision
    # and not this capability's. Read it either way.
    body = precedence.get("preview") if precedence.get("truncated") else str(precedence)
    assert f'"order_by": "{sequence}"' in body, precedence
    assert '"test": "leadlag"' in body, precedence


@pytest.mark.parametrize(
    "project,filename,sequence,feature,target,restatement", _DOMAINS)
def test_a_replayed_test_reads_the_new_data_and_not_the_old_answer(
    workspace, project, filename, sequence, feature, target, restatement
):
    """THE WHOLE POINT OF PROMOTING A MEASUREMENT, stated as a test.

    A saved pipeline is worth having only if next quarter's file gives next
    quarter's answer. Replaying against a file where the relationship has been
    REMOVED must change the verdict -- if it does not, the step is carrying
    the recording rather than re-running the measurement, which is the defect
    `reproduction_check` already refuses at save time for its own inputs.
    """
    from app import store
    from app.engines.pipeline_engine import PipelineEngine

    store.upsert_project(project, name=project)
    (workspace / project / "data").mkdir(parents=True, exist_ok=True)
    source = workspace / project / "data" / filename
    _write_log(source, sequence, feature, target, restatement)

    pipeline_id = PipelineEngine.from_agent_steps(
        project, f"{feature}-vs-{target}",
        [{"tool": "test_hypothesis", "ok": True, "thought": "measure it",
          "args": {"path": str(source), "feature": feature, "target": target}}],
        dataset_path=str(source),
    )
    strong = PipelineEngine.run(pipeline_id, dataset_path=str(source))
    strong_p = float(strong["results"][0]["output"]["p_value"])

    # Same columns, same shape, no relationship. Written over the same path so
    # the replay binds to it exactly as a fresh monthly export would.
    flat = [f"{sequence},{feature},{target},{restatement}"]
    for i in range(60):
        flat.append(f"{i},{30 + i % 12},{500 + (i * 37) % 11},{i / 100:.4f}")
    source.write_text("\n".join(flat) + "\n", encoding="utf-8")

    weak = PipelineEngine.run(pipeline_id, dataset_path=str(source))
    assert weak["status"] == "complete", weak["results"]
    weak_p = float(weak["results"][0]["output"]["p_value"])
    assert strong_p < 0.01 < weak_p, (strong_p, weak_p)


def test_page_open_is_bound_and_refuses_a_page_it_could_not_open(monkeypatch):
    """`page_open` without a socket: the binding, and the refusal it owes.

    It RAISES rather than returning ok=False, for the reason `source_fetch`
    does — inside a pipeline a soft failure runs every downstream step against
    whatever file the last run left on disk and reports success on it.
    """
    from app.engines import acquire
    from app.engines.capabilities import CapabilityError

    registry = get_registry()
    capability, arg_map = registry.tool_bindings()["open_page"]
    assert capability == "page_open" and arg_map == {"url": "url"}
    assert capability in registry.replayable_ids()

    monkeypatch.setattr(
        acquire, "open_page",
        lambda url, project_id=None, render=False: {
            "ok": False, "note": "robots.txt disallows it"})
    with pytest.raises(CapabilityError) as raised:
        registry.invoke("page_open", url="https://example.org/tables", project_id="p")
    assert "robots" in raised.value.message


def test_a_refusal_is_still_a_refusal_after_the_promotion():
    """WHAT THIS PASS STILL WILL NOT DO.

    Nine tools were argued and refused. The two that cost the most are pinned
    here by NAME, because a later pass that promotes one of them should have
    to delete an assertion and read the reason while doing it.
    """
    bound = get_registry().tool_bindings()
    assert "write_file" not in bound, (
        "write_file writes model-authored bytes that the live run itself refuses as "
        "evidence; a pipeline has no authorship record to refuse them with.")
    assert "delegate" not in bound, (
        "delegate runs a model, and every registered capability declares "
        "requires.llm = False.")
    assert set(UNPROMOTABLE_TOOLS).isdisjoint(bound), (
        "a tool cannot be both refused and promoted: "
        f"{sorted(set(UNPROMOTABLE_TOOLS) & set(bound))}")


def test_promoting_four_did_not_make_everything_schedulable():
    """The standing refusal, re-asserted from the other side.

    `test_engine_discovery` proves a FRESH registry does not auto-schedule.
    This proves the LIVE one did not quietly become a denylist while four
    capabilities were being added to it: every id in the replay allowlist is
    there because a `Replay(replayable=True)` was written for it by hand.
    """
    registry = get_registry()
    allowed = registry.replayable_ids()
    assert allowed == frozenset(
        c.id for c in registry.list() if c.replay.replayable)
    # And nothing is schedulable with no route in and no reason given.
    unreasoned = sorted(
        c.id for c in registry.list()
        if c.replay.tool and not c.replay.replayable and not c.replay.reason)
    assert not unreasoned, unreasoned


def test_a_clipped_record_still_carries_its_readings():
    """`_summarise` dropped the headline number on exactly the runs that had one.

    It clipped at a character count and returned `{"truncated", "preview"}` and
    nothing else, so `results[0]["output"]["p_value"]` raised `KeyError` the
    moment a step's output grew past 2,000 characters -- which is what a real
    `test_hypothesis` result does once it carries its per-check rows. The
    caller already says this about conclusions ("a conclusion read off the
    stored record would go missing exactly when the output is big enough to
    matter"); it was just as true of the measurement.

    UNIT-LEVEL AND DOMAIN-FREE on purpose: the column names here are invented
    for the test and the rule is about the SHAPE of a record, not about what
    was measured.
    """
    from app.engines.pipeline_engine import _summarise

    small = {"status": "ok", "p_value": 0.03}
    assert _summarise(small) is small, "a record that fits is stored whole"

    big = {
        "status": "ok",
        "p_value": 0.0312,
        "n": 60,
        "note": "x" * 4000,                       # bulk: a long free-text field
        "checks": [{"i": i, "pad": "y" * 60} for i in range(40)],  # bulk: a table
    }
    out = _summarise(big)
    assert out["truncated"] is True and out["preview"], (
        "the existing readers branch on these two and must keep working")
    assert out["p_value"] == 0.0312 and out["n"] == 60 and out["status"] == "ok", (
        f"a single reading did not survive the clip: {sorted(out)}")
    assert "checks" not in out and "note" not in out, (
        "the bulk this clip exists to remove came back")


def test_a_step_may_not_shadow_the_clips_own_words():
    from app.engines.pipeline_engine import _summarise

    out = _summarise({"truncated": "no", "preview": "mine", "n": 7, "pad": "z" * 4000})
    assert out["truncated"] is True and out["preview"] != "mine", (
        "a step's own `truncated`/`preview` overwrote the clip's, so a reader "
        "cannot tell a clipped record from a whole one")
    assert out["n"] == 7


def test_a_list_has_no_readings_to_keep():
    from app.engines.pipeline_engine import _summarise

    out = _summarise([{"pad": "q" * 200} for _ in range(40)])
    assert out["truncated"] is True and set(out) == {"truncated", "preview"}
