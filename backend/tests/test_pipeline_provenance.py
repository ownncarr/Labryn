"""A saved pipeline records WHY it exists, all the way to the API.

`consent.gate` decided, on every promotion, whether the user had actually asked
for a pipeline -- and carried the granting sentence on `Decision.ask` so a note
could quote the request rather than assert one. Then the answer was used to
branch and dropped.

So the store could not tell the pipeline a user requested from one a run built
on its own initiative: the exact distinction the gate exists to draw, discarded
the instant it was drawn. 30 of the 31 pipelines in the live store were
auto-created from run objectives and exactly one was designed by a person, and
nothing in the record says which.
"""
import pytest

from app import store
from app.engines import provenance
from app.engines.pipeline_engine import PipelineEngine, PipelineStep


@pytest.fixture()
def project(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(store, "_INITIALISED", False, raising=False)
    store.init_db()
    store.upsert_project("proj-prov", name="prov")
    return "proj-prov"


def _granted(ask: str):
    return type("D", (), {"granted": True, "ask": ask, "state": "granted"})()


def _refused():
    return type("D", (), {"granted": False, "ask": "", "state": "not_asked"})()


def _step() -> PipelineStep:
    return PipelineStep(capability="dataset_profile", label="profile",
                        args={"file_path": "data/x.csv"})


# ----------------------------------------------------------------------
def test_a_requested_pipeline_records_the_request(project):
    pid = PipelineEngine.save(
        project, "monthly churn", [_step()],
        provenance=provenance.stamp(
            {}, step=7, run_id="r1", tool="promote_to_pipeline",
            decision=_granted("save this as a pipeline I can re-run monthly"),
        )["provenance"],
    )
    saved = store.get_pipeline(pid)
    assert provenance.user_asked(saved) is True
    assert saved["provenance"]["ask"] == "save this as a pipeline I can re-run monthly"
    assert saved["provenance"]["createdAtStep"] == 7


def test_a_pipeline_built_without_an_ask_says_so(project):
    pid = PipelineEngine.save(
        project, "auto", [_step()],
        provenance=provenance.stamp({}, step=3, decision=_refused())["provenance"],
    )
    assert provenance.user_asked(store.get_pipeline(pid)) is False


def test_a_pipeline_saved_with_no_gate_claims_no_consent(project):
    """`save_pipeline=True` is a caller asserting the ask from a channel the
    loop cannot see. Recording that as "the user asked" would put a fact in the
    store that nothing measured."""
    pid = PipelineEngine.save(
        project, "asserted", [_step()],
        provenance=provenance.stamp({}, step=2, tool="promote_to_pipeline")["provenance"],
    )
    saved = store.get_pipeline(pid)
    assert provenance.user_asked(saved) is None
    assert saved["provenance"]["createdAtStep"] == 2


def test_a_pipeline_written_before_this_existed_is_not_called_unrequested(project):
    """THE READING RULE. Every row in the live store predates the column.
    "We did not record it" and "they did not ask" are opposite facts, and only
    one of them is a reason to distrust the artifact."""
    pid = PipelineEngine.save(project, "legacy", [_step()])
    saved = store.get_pipeline(pid)
    assert saved["provenance"] is None
    assert provenance.user_asked(saved) is None
    assert "did not ask" not in provenance.describe(saved)
    assert provenance.describe(saved) == ""


def test_from_agent_steps_carries_provenance_to_the_row(project, tmp_path):
    """The path the loop actually takes, not `save` directly."""
    (tmp_path / project / "data").mkdir(parents=True, exist_ok=True)
    (tmp_path / project / "data" / "x.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    stamp = provenance.stamp(
        {}, step=5, run_id="r2", tool="promote_to_pipeline",
        decision=_granted("keep this as a pipeline"),
    )["provenance"]
    pid = PipelineEngine.from_agent_steps(
        project, "investigation",
        [{"tool": "profile_dataset", "args": {"path": "data/x.csv"}, "ok": True, "thought": ""}],
        dataset_path="data/x.csv", run_id="r2", provenance=stamp,
    )
    assert provenance.user_asked(store.get_pipeline(pid)) is True


def test_the_api_explains_why_a_pipeline_exists(project):
    from app.api.pipelines import _public_pipeline

    pid = PipelineEngine.save(
        project, "asked", [_step()],
        provenance=provenance.stamp(
            {}, step=9, decision=_granted("make me a pipeline"),
        )["provenance"],
    )
    body = _public_pipeline(store.get_pipeline(pid))
    assert "you asked for this at step 9" in body["whyItExists"]
    assert body["provenance"]["userAsked"] is True

    legacy = _public_pipeline(store.get_pipeline(PipelineEngine.save(project, "old", [_step()])))
    assert legacy["whyItExists"] == "", "an unrecorded pipeline must not be explained away"


def test_the_column_survives_a_database_that_predates_it(project):
    """`_add_missing_columns` is the migration. A live database has rows and no
    `provenance` column, and the write must not fail on it."""
    with store.connect() as conn:
        conn.execute("ALTER TABLE pipelines DROP COLUMN provenance")
        assert "provenance" not in {r[1] for r in conn.execute("PRAGMA table_info(pipelines)")}
    store._INITIALISED = False
    store.init_db()                                   # runs the migration
    with store.connect() as conn:
        assert "provenance" in {r[1] for r in conn.execute("PRAGMA table_info(pipelines)")}
    pid = PipelineEngine.save(
        project, "after migration", [_step()],
        provenance=provenance.stamp({}, step=1, decision=_granted("do it"))["provenance"],
    )
    assert provenance.user_asked(store.get_pipeline(pid)) is True
