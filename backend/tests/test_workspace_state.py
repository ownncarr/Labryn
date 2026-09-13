"""The state block has to say things the old prompt could not.

The prompt used to describe this workspace as `churn.csv (341,522 bytes)`.
These tests pin the facts that were missing and the two that must never be
guessed: a refuted hypothesis has to be visible, and an artifact whose
provenance was never recorded must not be reported as unrequested.
"""
import pytest

from app import store
from app.engines import provenance, workspace_state


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(store, "_INITIALISED", False, raising=False)
    store.init_db()
    pid = "proj-state"
    store.upsert_project(pid, name="state")
    (tmp_path / pid / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / pid / "data" / "churn.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    store.create_run("run-state", pid, "why churn")
    return pid


def test_a_refuted_hypothesis_is_in_the_prompt_with_its_reason(workspace):
    """The gap that cost real steps: only UNTESTED pre-registrations were ever
    rendered, so a claim this workspace had already killed was invisible and
    could be re-proposed for free."""
    store.save_hypotheses("run-state", workspace, [
        {"id": "h2", "statement": "tenure drives churn", "status": "refuted",
         "reason": "the association vanished once plan was held fixed"},
    ])
    block = workspace_state.build(workspace)
    assert "RULED OUT" in block
    assert "tenure drives churn" in block
    # The REASON is the whole value of the line. Without it the agent knows
    # only that something was tried, which invites trying it again differently.
    assert "vanished once plan was held fixed" in block


def test_a_model_says_whether_it_can_still_be_run_and_why_not(workspace):
    store.save_models("run-state", workspace, [
        {"id": "m1", "targetColumn": "churned", "featuresUsed": ["tickets"],
         "metricName": "roc_auc", "metricScore": 0.71, "scoreable": False,
         "notScoreableReason": "no featureOrder recorded"},
    ])
    block = workspace_state.build(workspace)
    assert "predicts `churned`" in block
    assert "NOT scoreable" in block
    assert "cannot be applied to new rows" in block


def test_an_unstamped_artifact_is_never_reported_as_unrequested(workspace):
    """Tri-state, enforced. 'we did not record whether you asked' and 'you did
    not ask' are opposite facts about an artifact and only one of them is a
    reason to distrust it. Every row written before `provenance` existed is the
    first case."""
    store.save_models("run-state", workspace, [
        {"id": "legacy", "targetColumn": "y", "scoreable": False},
    ])
    block = workspace_state.build(workspace)
    assert "without an explicit ask" not in block
    assert "you asked for this" not in block


def test_a_stamped_artifact_says_the_user_asked_and_when(workspace):
    row = provenance.stamp(
        {"id": "m2", "targetColumn": "y", "scoreable": False},
        step=9, run_id="run-state", tool="train_model",
        decision=type("D", (), {"granted": True, "ask": "build me a churn model",
                                "state": "granted"})(),
    )
    store.save_models("run-state", workspace, [row])
    assert "you asked for this at step 9" in workspace_state.build(workspace)


def test_provenance_is_tri_state_not_boolean():
    assert provenance.user_asked({}) is None
    assert provenance.user_asked({"provenance": {}}) is None
    assert provenance.user_asked({"provenance": {"userAsked": True}}) is True
    assert provenance.user_asked({"provenance": {"userAsked": False}}) is False


def test_a_stamp_without_a_gate_records_when_but_claims_no_consent():
    """An artifact created on a path with no consent gate has genuinely unknown
    consent. Guessing either way would put a fact in the store that nothing
    measured."""
    row = provenance.stamp({}, step=3, run_id="r", tool="transform_data")
    assert row["provenance"]["createdAtStep"] == 3
    assert "userAsked" not in row["provenance"]
    assert provenance.user_asked(row) is None


def test_an_empty_workspace_produces_no_block_rather_than_an_empty_header(workspace):
    """A header with nothing under it spends tokens to say nothing, and the
    affordances block is the one that speaks for an empty workspace.

    A SEPARATE project, not the fixture's: the fixture deliberately has a file
    in it, and `store` is process-wide, so asserting emptiness on a workspace
    that other tests have written to would pass or fail on test ORDER.
    """
    store.upsert_project("proj-empty", name="empty")
    assert workspace_state.build("proj-empty") == ""
    assert workspace_state.build("") == ""


def _real_profile(tmp_path, name: str, rows: int = 40) -> dict:
    """A profile produced by the ACTUAL profiler, not a hand-written fixture.

    THE POINT OF THIS HELPER. The first version of these tests invented the
    keys -- `path`, `targetGuess` -- and the code under test read the same
    invented keys, so both halves agreed about a shape the product never
    produces. The tests passed and the block shipped unable to name a target or
    to tell two files apart: `_profile_for` found no filename, so it attributed
    one file's schema to every dataset in the workspace.

    Building the fixture through the real capability is what makes that
    impossible: if the profiler renames a key, these fail.
    """
    import pandas as pd

    from app.engines.capabilities import CapabilityRegistry, register_builtins

    path = tmp_path / name
    pd.DataFrame({
        "month": pd.date_range("2025-01-01", periods=rows, freq="D"),
        "tickets": range(rows),
        "churned": [i % 2 for i in range(rows)],
    }).to_csv(path, index=False)
    registry = register_builtins(CapabilityRegistry())
    return registry.invoke("dataset_profile", file_path=str(path))


def test_the_block_reads_the_keys_the_real_profiler_writes(workspace, tmp_path):
    """Measured shape and target must actually reach the prompt.

    `targetCandidate` is the profiler's key; the block read `targetGuess`, so
    the target never appeared and the agent re-profiled a file it had already
    profiled to find it (observed: alpha task 05A, `profile_dataset` twice on
    one file).
    """
    profile = _real_profile(tmp_path, "churn.csv")
    store.upsert_project(workspace, name="state", dataset_profile=profile)
    block = workspace_state.build(workspace)
    assert "40 rows" in block
    assert "target candidate" in block, "the profiler's target never reached the prompt"
    assert "NOT PROFILED" not in block


def test_a_profile_for_a_different_file_is_not_attributed_to_this_one(workspace, tmp_path):
    """`datasetProfile` is one slot on the project, so it describes whichever
    file was profiled last. Attaching it to every dataset line would report one
    file's schema as another's -- the exact class of error this block removes.

    Built from a REAL profile, because the version of this test that invented
    the filename key passed against code that matched every file.
    """
    profile = _real_profile(tmp_path, "something_else.csv", rows=123)
    store.upsert_project(workspace, name="state", dataset_profile=profile)
    block = workspace_state.build(workspace)      # the fixture's file is churn.csv
    assert "123 rows" not in block, "another file's schema was attributed to this one"
    assert "NOT PROFILED" in block


def test_the_block_never_raises_when_a_store_read_fails(workspace, monkeypatch):
    """A prompt must stay assemblable when one read fails. The alternative is
    that a corrupt row anywhere in the store stops every turn of every run."""
    monkeypatch.setattr(store, "project_models", lambda *_a, **_k: 1 / 0)
    store.save_hypotheses("run-state", workspace, [
        {"id": "h", "statement": "s", "status": "untested"},
    ])
    block = workspace_state.build(workspace)
    assert "OPEN" in block          # the sections that DID read still render
