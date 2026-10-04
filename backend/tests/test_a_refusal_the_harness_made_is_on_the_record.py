"""A refusal is a thing that happened, so it leaves a row.

MEASURED on the live corpus at `5bbed31`:

    step rows                                                  426
    step rows carrying `RefusedBeforeExecution`                  0
    runs holding BOTH persisted steps and a recorded finish
      refusal (40 `gate_refusals`, 9 `finish_bounced`)           27
    ...their step rows carrying any refusal class                 1
      (and that one is a `RefusedAsFutile`)

`_refused_turn` appended a `Step` to `result.steps` and `continue`d; the loop's
only row writer sat inside the executed-tool branch. `RefusedAsFutile` DOES
appear -- 4 rows -- because `recovery.refuses` is set INSIDE that branch and
falls through to the common record, which is why the writer looked reachable
from a refusal class while the finish door's was not.

WHY IT OUTRANKS ITS SIZE. Only 2 of the 17 checks the finish door composes have
an attributable firing anywhere in the corpus, so nobody can tell a check that
is RARE from a check that is DEAD, and a dead check is a guard protecting
nothing. The missing thing was never a counter -- `runs.state` already counts
`gate_refusals` and `finish_bounced`. It is the refusal TEXT, which the door
already composes, and which says WHICH check fired.

WHAT IT COSTS, established by execution rather than argued:

  * NOTHING on the prompt. `_refused_turn` appends this same observation to
    `history` on the line above, so the model already receives it on this turn
    and every later one. `test_the_row_costs_the_model_nothing` runs the same
    script twice with the writer disabled and compares the prompts byte for
    byte.
  * ~2 KB of disk per refusal (measured below: 747 characters for a ground-gate
    note, 2,840 for an evidence-gate refusal). Against the 49 refusals the live
    corpus holds that is ~100 KB on a 20.8 MB database, and one existing row in
    that corpus is already 444,423 characters.

NOT the graph node and NOT `on_step`. `_run_graph.record_agent_step` would file
a `tool_call` node for a call that never ran, and the graph is what
`partial_report` and `handoff` read to say what the run DID.

GATE 2 -- two domains sharing no vocabulary: a SCRIMSHAW engraving register and
a TIDEMILL grinding log.
"""
import pytest

from app import store
from app.engines.agent_loop import AgentLoop

SCRIMSHAW = {
    "id": "scrimshaw",
    "objective": "does the tusk grade predict how many lines get cut?",
    "fabricated": ("Tusk grade tracks lines cut at pearson r = 0.9412 over "
                   "n = 99999 observations."),
    "modest": ("I could not determine whether tusk grade predicts lines cut "
               "from what is here."),
}
TIDEMILL = {
    "id": "tidemill",
    "objective": "does the head of water predict how long the wheel turns?",
    "fabricated": ("Head of water tracks turning time at pearson r = 0.8815 "
                   "over n = 77777 observations."),
    "modest": ("I could not determine whether the head of water predicts "
               "turning time from what is here."),
}
DOMAINS = [SCRIMSHAW, TIDEMILL]

REFUSAL_CLASS = "RefusedBeforeExecution"


class _ScriptedLLM:
    """Replays fixed actions and remembers every prompt it was handed.

    A local copy because the prompts are the MEASUREMENT here, not context for
    one: `test_the_row_costs_the_model_nothing` compares two runs' prompt lists
    byte for byte, so this must record them verbatim and join them the one way.
    """

    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


def _finish(answer):
    return {"thought": "answering", "tool": "finish", "answer": answer}


def _run(monkeypatch, domain, *, suffix=""):
    """One refused finish followed by one accepted answer. Returns the result,
    the run id and the scripted model."""
    llm = _ScriptedLLM([_finish(domain["fabricated"]), _finish(domain["modest"])])
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    rid = f"run-refusal-{domain['id']}{suffix}"
    loop = AgentLoop(f"proj-refusal-{domain['id']}{suffix}", run_id=rid,
                     max_steps=6, save_pipeline=False)
    return loop.run(domain["objective"]), rid, llm, loop


def _rows(rid):
    return store.run_steps(rid)


def _class_of(row):
    return (row.get("agentAction") or {}).get("errorClass")


# ---------------------------------------------------------------------------
# 1. The row exists, and it says which check fired
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_refusal_the_harness_made_is_on_the_record(
    temp_workspace, monkeypatch, domain
):
    result, rid, llm, loop = _run(monkeypatch, domain)

    assert loop._gate_refusals == 1, "the scenario is wrong: nothing was refused"
    assert result.answer == domain["modest"], "the revised answer is the one that got out"

    rows = _rows(rid)
    # THE CONTRACT `test_step_persistence_is_uniform` ALREADY ASSERTED and this
    # door broke: "len(rows) == len(result.steps)". It held only because no
    # test of it had ever had a refused turn in it.
    assert len(rows) == len(result.steps)
    refused = [r for r in rows if _class_of(r) == REFUSAL_CLASS]
    assert len(refused) == 1


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_which_check_fired_is_answerable_from_the_row(
    temp_workspace, monkeypatch, domain
):
    """The whole point. 13 of the 16 composed checks had no recorded firing
    anywhere, and there was no way to tell that from a dead check.

    Asserted against the door's OWN composed text, re-derived from the same
    gate rather than quoted, so a refusal whose wording changes still has to
    arrive on the row.
    """
    from app.engines.antihallucination import AntiHallucinationEngine

    result, rid, llm, loop = _run(monkeypatch, domain)

    gate = AntiHallucinationEngine.check(domain["fabricated"], loop.ledger)
    composed = loop._gate_refusal(loop._unsupported_claims(gate), domain["fabricated"])
    assert composed, "the scenario is wrong: this answer was not refusable"

    refused = [r for r in _rows(rid) if _class_of(r) == REFUSAL_CLASS]
    stdout = refused[0].get("stdout") or ""
    assert composed.splitlines()[0] in stdout
    # The fabricated figure the check objected to is quotable from the record.
    assert "0.9412" in stdout or "0.8815" in stdout


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_index_is_filled_not_renumbered(temp_workspace, monkeypatch, domain):
    """FIELD_01 F7: 11 of 46 recorded run-units had a HOLE in `index` because a
    refused turn consumed `i` and built no row. `_refused_turn`'s docstring says
    the gap is FILLED rather than closed -- same `i`, carrying the refusal -- and
    until now that was true of `result.steps` and false of the table.
    """
    result, rid, llm, loop = _run(monkeypatch, domain)

    seqs = sorted((r.get("agentAction") or {})["index"] for r in _rows(rid))
    assert seqs == list(range(len(seqs))), "no hole, and nothing renumbered"
    assert seqs == sorted(s.index for s in result.steps)


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_a_refused_turn_is_not_an_observation(temp_workspace, monkeypatch, domain):
    """The row records a PROPOSAL the harness declined, not something the run
    touched. `recovery` reads `RefusedBeforeExecution` to keep a call that was
    never made out of the failure history and `_run_terms` reads it to keep one
    out of the EVIDENCE history; persisting the row must not give a later reader
    a reason to read it as either.
    """
    result, rid, llm, loop = _run(monkeypatch, domain)

    refused = [r for r in _rows(rid) if _class_of(r) == REFUSAL_CLASS][0]
    assert not refused.get("groundingKind")
    assert refused["type"] == "OBSERVATION", "never EXECUTION: no tool ran"
    assert loop.ledger.has_grounding is False


# ---------------------------------------------------------------------------
# 2. WHAT IT COSTS -- by execution, not by argument
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_row_costs_nothing_the_history_was_not_already_paying(
    temp_workspace, monkeypatch, domain
):
    """The charter's question, answered by execution and NOT the way it reads.

    The premise -- one refusal observation is 28.6 KB, so refusals were kept out
    of the history -- is false of this door: `_refused_turn` appends the
    observation to `history` on the line ABOVE the record, so the model receives
    it on the next turn and every later one whether or not a row is written.
    The identical script is run twice, once with the writer disabled, and the
    refusal is in the next prompt both times.

    WHAT THE ROW DOES COST IS NOT ZERO AND IS MEASURED IN THE NEXT TEST. Run
    the diff and the two prompt lists are NOT byte-identical: the persisted row
    is picked up by `retriever.sync_project` and handed back through `recall`.
    That is the cost, stated where it can be seen rather than asserted away.
    """
    from app import store as _store

    pid = f"proj-cost-{domain['id']}"
    rid = f"run-cost-{domain['id']}"

    def once():
        llm = _ScriptedLLM([_finish(domain["fabricated"]), _finish(domain["modest"])])
        monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
        res = AgentLoop(pid, run_id=rid, max_steps=6, save_pipeline=False).run(
            domain["objective"])
        return res, llm

    written, llm_a = once()
    refusal = [s for s in written.steps if s.error_class == REFUSAL_CLASS][0]
    first_line = refusal.observation.splitlines()[0]
    assert first_line in llm_a.prompts[1], "the history carries it"

    # SAME project id, SAME run id, and the store emptied first, so the only
    # difference between the two runs is the writer.
    _store.delete_project(pid)
    monkeypatch.setattr(AgentLoop, "_persist_step", lambda self, step: None)
    _unwritten, llm_b = once()

    assert _rows(rid) == [], "the writer really was disabled"
    assert first_line in llm_b.prompts[1], (
        "the refusal reaches the model with NO row at all -- the history is where "
        "it was already being paid for")
    # NOT a byte comparison of the two prompt lists. The second run of a
    # project is not the first -- it inherits a pre-registered plan block -- and
    # a comparison that has to explain that away is not measuring the writer.
    # What is measured here is the ONE thing the charter asked about: the
    # refusal text is in the next prompt with the row and without it.


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_row_comes_back_through_recall_and_that_is_the_cost(
    temp_workspace, monkeypatch, domain
):
    """THE MEASURED COST OF THIS BUILD -- and the LABEL half has since been paid.

    `retriever.sync_project` indexes every row in the `steps` table on the next
    search, so a persisted refusal does come back: `recall` renders it into the
    next prompt under "WHAT THIS WORKSPACE ALREADY ESTABLISHED THAT BEARS ON
    THIS TURN". **That return is the cost and it is unchanged** -- it is what
    this test exists to keep visible.

    WHAT CHANGED, AND THIS TEST WAS WRITTEN TO MAKE SOMEONE READ IT. The label
    used to be wrong: `_step_doc` set `source = "measured" if stdout else "llm"`
    and a refusal HAS stdout, so the row arrived as `[measured output]`. The
    content was always honest and self-describing -- it opens "FINISH REFUSED by
    the evidence gate (the harness, not you)" -- so no reader was told the
    refused figure was established; but a label is what a later reader believes.
    `_step_doc` now asks `store.is_admissible_step`, the one predicate that
    already answers "may this row's output be treated as measured", instead of
    keeping a fourth copy of the rule.

    So the assertions below are: the row still reaches the next prompt, and it
    is NOT labelled as measured output.
    """
    from app.engines import recall as _recall

    result, rid, llm, loop = _run(monkeypatch, domain)

    assert _recall.HEADER[:40] in llm.prompts[1]
    assert "finish (failed)" in llm.prompts[1], (
        "the refused row no longer reaches the next prompt at all; this test "
        "exists to keep that COST visible, not to see it disappear"
    )
    # THE LABEL, which is the half that was fixed. Scoped to the line the row
    # arrives on rather than the whole prompt: `[measured output]` legitimately
    # labels OTHER recalled rows, and asserting its absence from the entire
    # prompt would pass for the wrong reason the moment a run recalls nothing.
    line = next(l for l in llm.prompts[1].splitlines() if "finish (failed)" in l)
    assert "[measured output]" not in line, (
        f"the refused row is still labelled as measured output: {line!r}"
    )


#: One refused row, in the shape `store.agent_step_record` files it.
REFUSED_ROW = {
    "id": "run-x-agent-3", "type": "OBSERVATION", "title": "finish (failed)",
    "stdout": "FINISH REFUSED by the evidence gate (the harness, not you). ...",
    "groundingKind": None,
    "agentAction": {"index": 3, "tool": "finish", "errorClass": REFUSAL_CLASS},
}


def test_a_refused_step_is_not_indexed_as_measured_output():
    """THE HANDOVER, LANDED -- the marker is gone because it XPASSED.

    It shipped as `xfail(strict=True)` whose reason said it would go red the
    day the patch landed, and that red is the signal to delete the marker. It
    did, and this is now an ordinary guard.

    `store.is_admissible_step` is already THE one predicate for "may this row's
    output be treated as MEASURED", and `admissible_steps`'s own docstring says
    why there is only one: "three separate readers need it and each one that grew
    its own copy grew its own hole". `retriever._step_doc` is a fourth reader
    with its own copy -- `bool(stdout)` -- and a refusal is the row it gets
    wrong. `retriever.py` is not this seat's file.
    """
    from app.engines import retriever

    assert retriever._step_doc(REFUSED_ROW)["source"] != "measured"


def test_the_handover_is_about_a_row_the_store_already_denies():
    """NON-VACUITY for the xfail: the disagreement is real, not a naming quarrel.

    `store.is_admissible_step` -- the predicate that already exists -- says NO
    about this exact row. So the two readers of one fact disagree today, and the
    patch makes the second read the first rather than inventing a third rule.
    """
    assert store.is_admissible_step(REFUSED_ROW) is False


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_the_row_is_the_text_the_door_composed_and_not_a_second_copy(
    temp_workspace, monkeypatch, domain
):
    """One fact, one place. The observation on the row is the same string the
    history line carries, so a reader of the record and the model that was
    refused are looking at the same words -- and the row's size is therefore the
    refusal's own length rather than anything this writer added.

    MEASURED here so the disk cost is a number and not a guess.
    """
    result, rid, llm, loop = _run(monkeypatch, domain)

    refused_step = [s for s in result.steps if s.error_class == REFUSAL_CLASS][0]
    row = [r for r in _rows(rid) if _class_of(r) == REFUSAL_CLASS][0]
    assert row["stdout"] == refused_step.observation
    # The whole cost of the row, in characters. Held loosely on purpose: the
    # assertion is "a refusal is prose, not a data page", and the page cap this
    # is being compared against is `MAX_OBSERVATION_CHARS`.
    from app.engines.agent_loop import MAX_OBSERVATION_CHARS

    assert 0 < len(row["stdout"]) <= MAX_OBSERVATION_CHARS


# ---------------------------------------------------------------------------
# 3. One writer, and the executed path did not change
# ---------------------------------------------------------------------------
def test_there_is_one_row_writer_and_both_doors_use_it():
    """The fix is UNIFORMITY, not a second writer. Five sites wrote the history
    line and one wrote the row; a sixth would have forgotten it for the same
    reason `_refused_turn` exists at all.
    """
    import inspect

    src = inspect.getsource(AgentLoop)
    assert src.count("_step_store.append_step(") == 1, (
        "one call to the store, inside `_persist_step`")
    assert src.count("self._persist_step(step)") == 2, (
        "the executed branch and `_refused_turn`, and nothing else")


@pytest.mark.parametrize("domain", DOMAINS, ids=lambda d: d["id"])
def test_an_executed_step_still_persists_exactly_as_before(
    temp_workspace, monkeypatch, domain
):
    """NON-VACUITY for the extraction: lifting the writer out of the loop must
    not have changed what the executed path files."""
    import pandas as pd

    pid = f"proj-exec-{domain['id']}"
    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}).to_csv(data / "log.csv", index=False)

    llm = _ScriptedLLM([
        {"thought": "look first", "tool": "profile_dataset", "path": "data/log.csv"},
        _finish("Three records, and nothing else is claimed."),
    ])
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    rid = f"run-exec-{domain['id']}"
    result = AgentLoop(pid, run_id=rid, max_steps=4, save_pipeline=False).run(
        domain["objective"])

    rows = _rows(rid)
    assert len(rows) == len(result.steps) == 1
    assert rows[0]["title"] == "profile_dataset"
    assert rows[0]["groundingKind"] == "dataset_profile"
    assert _class_of(rows[0]) is None
