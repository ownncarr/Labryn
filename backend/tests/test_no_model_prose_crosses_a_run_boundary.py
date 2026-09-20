"""What a later run receives from an earlier one: measurements, not voice.

THE DEFECT, MEASURED BEFORE THE FIX. `api.workflows._loop_step_record` files
`step.thought` -- one model's sentence about its own reasoning -- as the
persisted step's `description`; `retriever._step_doc` put that description in
the INDEXED body; `search()` handed it back as the matched snippet; and
`recall` rendered it into the next run's prompt under `matched: "..."`, beneath
a label reading `[measured output]`. Observed on the three-model acceptance
fixture: runs 2 and 3, on models that never wrote it, both received run 1's
`"I think [the] guarding is [the] interesting part here..."`.

WHY THAT IS WORSE THAN ONE STRAY SENTENCE. The switch's whole claim is that the
new model continues from TYPED STATE -- a contract, findings with verdicts,
closed avenues, evidence refs. A recalled thought is untyped, ungrounded and
unattributable prose arriving in the one block that says this workspace
ESTABLISHED it. The reader cannot tell it from a measurement, because the label
says measurement.

WHAT IS NOT THE TARGET. Recall is useful and stays. A step's tool, type,
status, error class, produced files and STDOUT are facts the harness observed;
the thought is the only thing here the harness merely transcribed. So the rule
these tests pin is narrow: the index reads what was OBSERVED, never what was
NARRATED -- and the row keeps the narration, because the row is the product's
own record of what happened and the UI renders it.

GATE 2 -- two domains sharing no vocabulary: a TOWER-BELL ringing register and
a GLASSHOUSE dripline log. No shared noun, verb or unit, and neither is any
domain this project has already used.
"""
import pytest

from app import store
from app.engines import recall as R
from app.engines import retriever as RT
from app.engines.retriever import ResearchMemoryRetriever

#: Per domain: the run's objective, the model's own prose, a word occurring
#: ONLY in that prose, and the measured output of the same step. The MARKER is
#: what makes every assertion below non-vacuous -- if it appears anywhere a
#: later run can read, one model's words did.
PEAL = {
    "id": "peal",
    "objective": "How many tower bells were rung muffled?",
    "voice": ("I think the handstroke is the interesting part here -- the bells "
              "rung muffled look like they want a slower draft, and I would start "
              "from the treble next."),
    "marker": "handstroke",
    "stdout": "muffled,numeric\nrowCount: 12\nmuffledCount: 7",
    "measured": "muffledCount",
}
GLASSHOUSE = {
    "id": "glasshouse",
    "objective": "How many dripline emitters clogged this season?",
    "voice": ("I think the substrate is the interesting part here -- the emitters "
              "that clogged look like they want a longer flush, and I would start "
              "from the rockwool next."),
    "marker": "rockwool",
    "stdout": "clogged,numeric\nrowCount: 12\ncloggedCount: 7",
    "measured": "cloggedCount",
}


@pytest.fixture()
def mem(temp_workspace, monkeypatch):
    """A real index over a real database, per test. No model anywhere."""
    monkeypatch.setattr(store, "_INITIALISED", False)
    return ResearchMemoryRetriever()


@pytest.fixture(params=[PEAL, GLASSHOUSE], ids=lambda d: d["id"])
def earlier_run(request, mem):
    """One finished run of one project, filed exactly as the agent path files it."""
    domain = request.param
    pid = f"proj-{domain['id']}"
    store.upsert_project(pid, name="P")
    store.create_run("run-1", pid, domain["objective"])
    store.append_step("run-1", pid, 0, {
        "id": "run-1-agent-0",
        "type": "EXECUTION",
        "title": "profile_dataset",
        # THE MODEL'S OWN WORDS, in the field the agent path puts them in.
        "description": domain["voice"],
        # And what the harness actually observed on the same step.
        "stdout": domain["stdout"],
        "groundingKind": "dataset_profile",
    })
    mem.sync_project(pid)
    return pid, domain


# ======================================================================
# 1. The route: what a LATER run receives
# ======================================================================
def test_a_later_run_recalls_the_measurement_and_not_the_sentence(earlier_run, mem):
    """The whole point, asserted on the rendered block a prompt would carry.

    Both halves matter. Without the positive one, deleting recall entirely
    would pass -- and continuity destroyed is not continuity owned.
    """
    pid, domain = earlier_run
    got = R.recall(pid, objective=domain["objective"], k=5)

    assert got.status == R.STATUS_OK and got.items, (
        f"premise: nothing was recalled at all ({got.status}: {got.note}), so "
        "the negative assertion below would hold for the wrong reason")
    block = got.render()
    assert domain["marker"] not in block, (
        f"one model's prose reached a later run's prompt: {block}")
    assert domain["voice"][:40] not in block
    # ...and the step is still there, still carrying what was MEASURED.
    assert domain["measured"] in block, (
        "the step was recalled with none of its measured output -- the route "
        "was emptied rather than corrected")


def test_the_index_holds_the_observation_and_never_the_narration(earlier_run):
    """One layer down, where the fix is, so a failure names the right file.

    `mem.body` is what `search()` matches and snippets over. The assertion is
    on the STORED row rather than on `_step_doc`'s return value, because a
    builder fixed in isolation still leaves every row an older builder wrote --
    which is what `DOC_VERSION` exists for and what this catches.
    """
    pid, domain = earlier_run
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT body, source, doc_version FROM mem "
            "WHERE project_id = ? AND kind = 'step'", (pid,)).fetchall()
    assert rows, "premise: the step never reached the index"
    for row in rows:
        assert domain["marker"] not in row["body"]
        assert domain["measured"] in row["body"]
        assert row["doc_version"] == RT.DOC_VERSION


def test_the_row_still_holds_the_thought(earlier_run):
    """The record is not the leak, and deleting it would be a UI change.

    `ChatPanel.AgentMessage` renders `step.description`. The fix is that the
    INDEX stops reading it, not that the product stops recording it; if a later
    build decides otherwise, this fails and that decision gets made on purpose.
    """
    pid, domain = earlier_run
    rows = store.run_steps("run-1")
    assert [r["description"] for r in rows] == [domain["voice"]]


def test_a_thought_only_step_is_recalled_by_its_tool_and_nothing_else(mem):
    """The residue: a step with no output at all now indexes to an empty body.

    Domain-free on purpose -- this is about the SHAPE of a step, not about what
    any workspace is investigating. A planning step still exists, is still
    findable by the tool it named, and no longer carries a sentence anyone can
    quote back.
    """
    store.upsert_project("proj-plan", name="P")
    store.create_run("run-1", "proj-plan", "o")
    store.append_step("run-1", "proj-plan", 0, {
        "id": "s-plan", "type": "plan", "title": "inspect_rows",
        "description": "I suspect the outliers are what matter here",
    })
    mem.sync_project("proj-plan")

    with store.connect() as conn:
        row = conn.execute(
            "SELECT title, body FROM mem WHERE project_id='proj-plan'").fetchone()
    assert row["body"] == ""
    assert row["title"] == "inspect_rows"


# ======================================================================
# 2. The shape of an indexed step, at the builder
# ======================================================================
@pytest.mark.parametrize("domain", [PEAL, GLASSHOUSE], ids=lambda d: d["id"])
def test_the_step_document_is_built_from_observed_facts_only(domain):
    """`_step_doc` itself: every field, so a new one cannot quietly reopen this."""
    doc = RT._step_doc({
        "id": "s-0", "type": "EXECUTION", "title": "profile_dataset",
        "description": domain["voice"], "stdout": domain["stdout"],
        "codeSnippet": "import pandas as pd",
    })
    for field, value in doc.items():
        if isinstance(value, str):
            assert domain["marker"] not in value, f"prose reached doc[{field!r}]"
    assert domain["measured"] in doc["body"]
    # The older door this one is modelled on, still shut.
    assert "pandas" not in doc["body"]
