"""THE ACCEPTANCE TEST: three runs, one project, the model changes twice.

The user's own shape. A capable model does the setup, a small model
(`openai/gpt-oss-20b`) continues, a capable model writes up -- and the
continuity between them is carried ONLY by the run graph, the handoff and the
distilled index. No run hands the next one a transcript, because no run has one
to hand: `history` is a local of `AgentLoop.run` and dies with it, and the
switch drops what is left before any budget looks at it.

WHAT IS REAL HERE AND WHAT IS SCRIPTED, stated so the result is not oversold.
The AgentLoop is real, the store is real, the handoff is derived from the store
by the real `handoff.build`, the session and the switch are recorded by the real
`model_session`, and the prompts asserted on are the bytes
`LabrynnLLM.complete` was actually handed. What is scripted is the MODEL: a
provider call cannot be faked and is not attempted, so the actions are fixed.
That is the right trade for this test -- what is being checked is what the
harness carries across a model change, and a real model's choices would add
noise to a question that has nothing to do with them.

GATE 2: run in two domains sharing no vocabulary, an ARCHIVE BINDERY repair log
and a HIGH-ALTITUDE BALLOON sounding register. Neither is on the excluded list
and they share no noun, verb or unit.
"""
import pytest

from app import store
from app.engines import model_session as ms

BIG = "acme/big-reasoner-70b"
SMALL = "openai/gpt-oss-20b"

BINDERY = {
    "id": "bindery",
    "question": "How many quarto volumes needed the spine reback?",
    "column": "reback", "value": 7,
    # The model's OWN PROSE at step 0. Nothing in this string may survive into
    # a later run's prompt: it is one model's voice about its own work.
    "voice": ("I think the guarding is the interesting part here -- the quarto "
              "volumes with a split hinge look like they want a full reback rather "
              "than a hollow, and I would start from the endpapers next."),
    "finding": "Quarto volumes with split hinges need a full reback",
    #: A word that occurs ONLY in that prose, nowhere in the question, the
    #: finding or the data. If it reaches a later run's prompt, one model's
    #: words did.
    "marker": "guarding",
}

SOUNDING = {
    "id": "sounding",
    "question": "How many ascents reported a tropopause inversion?",
    "column": "inversion", "value": 7,
    "voice": ("I think the ascent rate is the interesting part here -- the "
              "soundings with a slow envelope look like they want a longer dwell "
              "rather than a fast release, and I would start from the radiosonde next."),
    "finding": "Slow-envelope ascents report the inversion more often",
    "marker": "radiosonde",
}


@pytest.fixture(params=[BINDERY, SOUNDING], ids=lambda d: d["id"])
def domain(request):
    return request.param


class _ScriptedModels:
    """One object standing in for `LabrynnLLM`, aware of which model it IS.

    `model_name` matters and a stand-in without it would make this test pass for
    the wrong reason: `model_session.for_llm` reads it to resolve the session
    key, so a scripted client that never carried one would report the same key
    for all three runs and the switch this test exists to check would never be
    detected.
    """

    def __init__(self):
        self.actions: list[dict] = []
        #: (run index, model, prompt text). The RUN INDEX is not decoration: run
        #: 1's second prompt legitimately contains run 1's own prose, and a
        #: leak check keyed on the model alone cannot tell that from the leak it
        #: is looking for -- runs 1 and 3 share a model.
        self.prompts: list[tuple[int, str, str]] = []
        self.model_name = ""
        self.run = 0

    def __call__(self, *a, model=None, **k):
        self.model_name = model or ""
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        # `full_text()`, not `str()`: the repr of a `PromptPlan` truncates every
        # section, so asserting on it would be asserting on a summary of the
        # prompt rather than on the bytes the model was handed.
        text = prompt.full_text() if hasattr(prompt, "full_text") else str(prompt)
        self.prompts.append((self.run, self.model_name, text))
        if not self.actions:
            return CompletionResult(ok=False, source="unavailable",
                                    reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self.actions.pop(0))


@pytest.fixture()
def three_runs(domain, temp_workspace, monkeypatch):
    """Three real runs over one real CSV, with the model changing between them."""
    import pandas as pd

    from app.api.workflows import _loop_step_record
    from app.engines import agent_loop as al
    from app.engines import llm_factory

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    # OFFLINE, ON PURPOSE. `capabilities._board_fills` reaches OpenRouter's live
    # board for a provider named `openrouter` and nothing else, so naming a
    # different provider keeps this test from making a network call for a window
    # it does not need. Everything else on the path is the real code.
    monkeypatch.setattr(llm_factory, "_resolve_provider", lambda m: "scripted")

    pid = f"proj-3models-{domain['id']}"
    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        domain["column"]: [1] * domain["value"] + [0] * 5,
        "shelf": list("abcabcabcabc"),
    }).to_csv(data / "register.csv", index=False)

    client = _ScriptedModels()
    monkeypatch.setattr(al, "LabrynnLLM", client)

    results = []
    for run_index, (model, actions) in enumerate((
        # Run 1, the capable model: look at the data, then answer.
        (BIG, [{"thought": domain["voice"], "tool": "profile_dataset",
                "path": "data/register.csv"},
               {"thought": domain["voice"], "tool": "finish",
                "answer": f"{domain['value']} of them. {domain['finding']}."}]),
        # Run 2, the small model, continuing the same investigation.
        (SMALL, [{"thought": "check the register", "tool": "inspect_rows",
                  "path": "data/register.csv", "limit": 4},
                 {"thought": "answer", "tool": "finish",
                  "answer": f"Still {domain['value']}."}]),
        # Run 3, back to a capable model, to write it up. It reads one thing
        # first because the finish gate sends back an answer with nothing
        # behind it, and a script with only the answer in it runs out.
        (BIG, [{"thought": "read it back", "tool": "inspect_rows",
                "path": "data/register.csv", "limit": 4},
               {"thought": "write it up", "tool": "finish",
                "answer": f"{domain['value']}. {domain['finding']}."}]),
    )):
        client.run = run_index
        client.actions = list(actions)
        rid = f"run-{domain['id']}-{run_index}"
        # DRIVEN THE WAY THE PRODUCT DRIVES IT. `store.append_step` is called by
        # `api.workflows.on_step` and by nothing else, so an `AgentLoop` built
        # without the callback -- every benchmark script and every direct caller
        # -- persists NO steps, every evidence ref refuses, and a switched run
        # gets an index of nothing. That is a real limitation of the switch and
        # not a quirk of this test, so the test reproduces the product's wiring
        # rather than working around it: `_loop_step_record` is imported from
        # the API so the rows are the SAME shape production writes, and a
        # divergence in that shape fails here.
        holder: dict = {}
        authored: set = set()

        def _on_step(step, _rid=rid, _holder=holder, _authored=authored):
            store.append_step(_rid, pid, step.index, _loop_step_record(
                _rid, step, pid, _holder.get("agent"), _authored))

        loop = al.AgentLoop(pid, run_id=rid, model=model,
                            dataset_path="data/register.csv", on_step=_on_step,
                            max_steps=6, save_pipeline=False,
                            switch_reason="credits" if model == SMALL else "user_choice")
        holder["agent"] = loop
        result = loop.run(domain["question"])
        # And the run state, exactly as `workflows` files it: the QUESTION under
        # `objective` and the typed contract under `objectiveContract`.
        store.save_run_state(rid, {**result.to_dict(),
                                   "objective": domain["question"],
                                   "objectiveContract": result.objective})
        store.finish_run(rid, result.run_status)
        results.append((loop, result))
    yield pid, client, results, domain
    store.delete_project(pid)


# ======================================================================
def test_the_two_switches_are_recorded_with_the_previous_and_the_new_model(three_runs):
    """A durable row per change: what it was, what it is, why, and the packet."""
    pid, _client, _results, _domain = three_runs
    rows = ms.switches(pid)
    assert len(rows) == 2, f"expected big->small and small->big, got {rows}"
    assert BIG in rows[0]["previousKey"] and SMALL in rows[0]["newKey"]
    assert rows[0]["reason"] == ms.CREDITS
    assert SMALL in rows[1]["previousKey"] and BIG in rows[1]["newKey"]
    assert rows[1]["reason"] == ms.USER_CHOICE
    # And each row carries the fit verdict computed at switch time, so a run
    # that later dies of context length can be told from one that was warned.
    assert all("verdict" in r and "shortfall" in r for r in rows)


def test_the_run_artifact_records_which_model_answered_it(three_runs):
    """Without this an eval cannot tell two runs of one project apart by model."""
    _pid, _client, results, _domain = three_runs
    keys = [(r.to_dict()["modelSession"] or {}).get("key") for _l, r in results]
    assert keys[0] and SMALL in str(keys[1]) and keys[0] == keys[2]
    # The switch travels on the artifact of the run that made it, and NOT on the
    # run that merely continued under the same model.
    assert "switch" in (results[1][1].model_session or {})
    assert "switch" not in (results[0][1].model_session or {})


def test_the_small_models_first_prompt_is_a_handoff_not_a_continuation(three_runs):
    """Turn 1 of a switched run rebuilds from the store, with no truncation needed.

    `handing_off` already means "the context this model had is not what it is
    getting". A switch is the strongest case of that and it is true on turn 1,
    when there is no history to truncate at all -- which is exactly the case the
    old trigger could not see, because it fired on the truncation point.
    """
    _pid, client, _results, _domain = three_runs
    first_small = next(p for _r, model, p in client.prompts if model == SMALL)
    assert "=== HANDOFF" in first_small
    assert "You are resuming it with no memory of it" in first_small


def test_the_small_model_never_sees_the_previous_models_prose(three_runs):
    """THE BREAK CONDITION. Not one sentence of run 1's voice reaches run 2 or 3.

    Checked on the bytes `complete` was handed, not on an intention: the claim
    "the model never owns continuity" is only worth anything if it is checked
    where the transcript would actually appear.
    """
    _pid, client, _results, domain = three_runs
    voice = domain["voice"]
    # KEYED ON THE RUN, NOT ON THE MODEL. Run 1's SECOND prompt legitimately
    # contains run 1's own prose -- that is its own history, which is the one
    # place it belongs -- and runs 1 and 3 share a model, so a filter on the
    # model name cannot tell the legitimate case from the leak.
    later = [(run, model, p) for run, model, p in client.prompts if run > 0]
    assert later, "premise: runs 2 and 3 built no prompts at all"
    for run, model, prompt in later:
        assert voice not in prompt, (
            f"run 1's own words reached run {run + 1}'s prompt on {model}")
    # And the guard would have caught it if they had: the probe is derived from
    # that same prose, so this is not a check against a string nothing produces.
    probes = ms.transcript_probes([f"[step 0] profile_dataset\n{voice} " * 3])
    assert probes
    for _run, _model, prompt in later:
        ms.assert_no_transcript(prompt, probes)


def test_what_the_small_model_does_get_is_the_typed_state(three_runs):
    """What replaces the transcript: the contract, the findings, the closed avenues.

    This is the positive half, and without it the test above is satisfied by a
    prompt that carries nothing at all -- which would be continuity destroyed
    rather than continuity owned.
    """
    _pid, client, _results, domain = three_runs
    first_small = next(p for _r, model, p in client.prompts if model == SMALL)
    assert domain["question"] in first_small          # the objective
    assert "WHAT THE ANSWER HAS TO BE" in first_small  # the typed contract slot
    assert "ALREADY RULED OUT" in first_small          # the closed avenues
    assert "STILL OPEN -- START HERE:" in first_small   # the open obligations
    assert "NOT IN THIS HANDOFF" in first_small         # the omission manifest
    assert "the previous model's reasoning" in first_small


def test_the_handoff_says_which_model_is_reading_it_and_what_it_can_hold(three_runs):
    """A reader handed an investigation is told what it is running on, first."""
    _pid, client, _results, _domain = three_runs
    first_small = next(p for _r, model, p in client.prompts if model == SMALL)
    assert "YOU ARE RUNNING ON" in first_small
    assert "THE MODEL CHANGED" in first_small
    assert SMALL in first_small


def test_the_third_run_can_still_name_where_a_figure_came_from(three_runs):
    """Provenance survives two model changes, which is the point of carrying refs.

    The alternative is a write-up run that either re-derives every figure --
    paying twice, and getting a second answer when the sample differs -- or
    states them with no citation at all.
    """
    from app.engines import handoff as ho

    pid, _client, results, _domain = three_runs
    last_run_id = results[-1][0].run_id
    h = ho.build(pid, last_run_id)
    # Either the run's own recorded observations or an earlier run's citation --
    # both are addresses into the store, and both were resolved before carrying.
    assert h.evidence_refs or h.cited
    for entry in h.evidence_refs:
        assert entry["ref"].startswith("step-")


def test_the_investigation_is_one_investigation_across_the_three_runs(three_runs):
    """Three runs, one project, one accumulating record. The premise of the rest."""
    pid, _client, results, _domain = three_runs
    assert len({loop.run_id for loop, _r in results}) == 3
    assert len(store.project_runs(pid)) >= 3
    assert all(r.stopped_reason == "finished" for _l, r in results), (
        "premise: every scripted run must reach finish, or the prompts asserted "
        "on above are not the prompts a real three-model investigation builds")


# ======================================================================
# THE SECOND ROUTE — was open when this file was written, closed since
# ======================================================================
def test_the_models_prose_stays_in_the_row_and_reaches_no_later_prompt(three_runs):
    """WAS the tripwire on the one hole the switch did not close. Now the proof.

    WHAT IT USED TO SAY, kept because a test that changes verdict has to say
    what changed. The switch owns HISTORY and closes it completely, but it did
    not own cross-run MEMORY, and that was a second route with the same cargo:
    `api.workflows._loop_step_record` files `step.thought` -- the model's own
    words about its own reasoning -- as the persisted step's `description`,
    `retriever._step_doc` put that `description` in the INDEXED body, and
    `recall` replayed the matched span into a later run's prompt under
    `matched: "..."`. Observed in this fixture on the bindery domain: run 2 AND
    run 3, both on a model that never wrote it, received
    `matched: "I think [the] guarding is [the] interesting part here..."`.
    The old test asserted the ENTRANCE -- that the prose is written down under
    a key the index reads -- and said to delete it the day the route closed.

    WHAT CHANGED, AND WHERE. BUILDER-E1 closed it in `retriever._step_doc`
    (DOC_VERSION 1 -> 2): a step's indexed body is now its STDOUT alone. Not in
    `_loop_step_record`, and the difference is the whole reason this test was
    rewritten rather than deleted --

      * the ROW is the product's own record and the UI renders it
        (`ChatPanel.AgentMessage` reads `step.description`), so deleting the
        thought from the row would be a UI change smuggled in as a fix;
      * a fix at the writer reaches only rows written after it. DOC_VERSION
        re-reads and rewrites rows that already exist, which is the only thing
        that gets the prose out of the 15 step rows already in the live index.

    So the claim is no longer "one sentence sometimes travels". It is: the row
    keeps the thought, the index does not read it, and no later prompt receives
    it. All three are asserted below, and the third is asserted on the bytes
    `complete` was handed -- the same place the history half is checked.
    """
    import sqlite3

    pid, client, results, domain = three_runs
    voice = domain["voice"]
    marker = domain["marker"]

    # 1. THE RECORD IS INTACT. This is the old assertion, unchanged. It is not
    #    here to make the suite green -- it is the reason the fix had to be
    #    downstream of the row, and if a later build empties the row instead,
    #    this fails and that decision gets made deliberately.
    rows = store.run_steps(results[0][0].run_id)
    assert rows, "premise: run 1 persisted no steps"
    assert any(str(r.get("description") or "") == voice for r in rows), (
        "the model's own thought is no longer persisted as the step description. "
        "That may be right, but it is a PRODUCT change (ChatPanel renders it) and "
        "not the memory fix -- make it on purpose, not by accident.")

    # 2. THE INDEX DOES NOT READ IT. Straight out of `mem`, because that is the
    #    table `search()` matches and snippets over.
    with store.connect() as conn:
        conn.row_factory = sqlite3.Row
        indexed = conn.execute(
            "SELECT title, body FROM mem WHERE project_id = ? AND kind = 'step'",
            (pid,),
        ).fetchall()
    assert indexed, (
        "premise: no step reached the memory index, so nothing below is tested. "
        "The index is filled by `search(sync=True)`, which runs 2 and 3 do.")
    for row in indexed:
        assert marker not in row["body"], (
            f"one model's prose is indexed again under {row['title']!r}")
        assert voice[:40] not in row["body"]
    # ...and it still holds the MEASUREMENT, or the route was not closed, it was
    # emptied. `profile_dataset` prints `rowCount` for every dataset there is.
    assert any("rowCount" in r["body"] for r in indexed), (
        "the step index carries no measured output at all -- recall was removed, "
        "not corrected")

    # 3. NO LATER PROMPT RECEIVES IT. Keyed on the run, not the model, for the
    #    reason the history half gives: run 1's own prompts legitimately carry
    #    run 1's prose, and runs 1 and 3 share a model.
    later = [(run, model, p) for run, model, p in client.prompts if run > 0]
    assert later, "premise: runs 2 and 3 built no prompts at all"
    for run, model, prompt in later:
        assert marker not in prompt, (
            f"run 1's own words reached run {run + 1}'s prompt on {model} -- "
            f"{marker!r} occurs in nothing but run 1's thought")
        assert voice[:40] not in prompt
