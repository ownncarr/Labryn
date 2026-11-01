import pytest
from types import SimpleNamespace

from app.engines import reproduce, workspace_tools as wt
from app.engines.agent_loop import AgentLoop, Step


@pytest.fixture()
def reproduction(temp_workspace, monkeypatch):
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", lambda **kwargs: None)
    project_id = "paper-result-lineage"
    root = wt.project_root(project_id)
    (root / "paper.pdf").write_bytes(b"%PDF-1.4 stub")
    (root / "data").mkdir()
    values = root / "data" / "results.csv"
    values.write_text("id,value\nscore,3.0\n")
    loop = AgentLoop(project_id, max_steps=5, save_pipeline=False)
    loop._steps_so_far = []
    return loop, values


def _producer(index):
    return Step(
        index=index, thought="compute", tool="run_python", args={},
        observation="wrote results", ok=True, duration_sec=0.0,
        produced=["data/results.csv"],
    )


def _claim(registered_at):
    return reproduce.Claim(
        id="score", quantity="model score", claimed=3.0,
        method=("Fit the declared model to the original dataset and evaluate it.",),
        registered_at_step=registered_at,
    )


def test_a_stale_values_file_cannot_reproduce_a_paper(reproduction):
    loop, _values = reproduction
    reproduce.save(loop.project_id, reproduce.Protocol(claims=[_claim(1)]))

    observation, ok, error = loop._dispatch(
        "reproduce", {"values_path": "data/results.csv"}, step_index=3)
    assert ok is False and error == "InvalidArguments"
    assert "produced by this run" in observation


def test_literal_results_cannot_create_a_reproduction_verdict(reproduction):
    loop, _values = reproduction
    observation, ok, error = loop._dispatch(
        "reproduce",
        {
            "claims": [{
                "id": "score", "quantity": "model score", "claimed": 3.0,
                "method": ["Fit the declared model to the original dataset and evaluate it."],
            }],
            "results": [{"id": "score", "value": 3.0}],
        },
        step_index=1,
    )
    assert ok is False and error == "InvalidArguments"
    assert "values_path" in observation
    assert reproduce.load(loop.project_id).claims == []


def test_a_claim_registered_after_computation_cannot_match_post_hoc(reproduction, monkeypatch):
    loop, _values = reproduction
    reproduce.save(loop.project_id, reproduce.Protocol(claims=[_claim(3)]))
    loop._steps_so_far = [_producer(2)]
    monkeypatch.setattr(loop, "_may_record", lambda path: True)

    observation, ok, error = loop._dispatch(
        "reproduce", {"values_path": "data/results.csv"}, step_index=4)
    assert ok is False and error == "InvalidArguments"
    assert "not registered before step 2" in observation


def test_a_reproduced_result_must_pass_the_data_lineage_gate(reproduction, monkeypatch):
    loop, _values = reproduction
    reproduce.save(loop.project_id, reproduce.Protocol(claims=[_claim(1)]))
    loop._steps_so_far = [_producer(2)]
    monkeypatch.setattr(loop, "_may_record", lambda path: False)

    observation, ok, error = loop._dispatch(
        "reproduce", {"values_path": "data/results.csv"}, step_index=3)
    assert ok is False and error == "InvalidArguments"
    assert "did not reproduce from the original inputs" in observation


def test_a_pre_registered_and_grounded_result_is_adjudicated(reproduction, monkeypatch):
    loop, _values = reproduction
    reproduce.save(loop.project_id, reproduce.Protocol(claims=[_claim(1)]))
    loop._steps_so_far = [_producer(2)]
    monkeypatch.setattr(loop, "_may_record", lambda path: True)

    _observation, ok, error = loop._dispatch(
        "reproduce", {"values_path": "data/results.csv"}, step_index=3)
    assert ok is True and error is None
    assert reproduce.load(loop.project_id).attempts["score"].verdict is reproduce.Verdict.FIGURE_MATCH


def test_numeric_match_report_does_not_claim_the_method_was_verified():
    claim = _claim(1)
    protocol = reproduce.Protocol(claims=[claim])
    protocol.adjudicate_all({"score": 3.0})
    rendered = reproduce.report(protocol)
    assert "numeric check does not independently verify" in rendered
    assert "the paper's method produced" not in rendered


def test_paper_claim_quotes_are_attested_and_survive_round_trip(reproduction):
    loop, _values = reproduction
    paper = wt.project_root(loop.project_id) / "paper.txt"
    paper.write_text(
        "We fit a linear model using the original observations. "
        "The reported slope was 3.0 units.\n", encoding="utf-8",
    )
    raw = {
        "id": "slope", "quantity": "reported slope", "claimed": 3.0,
        "method": ["Fit a linear model using the original observations."],
        "sourceDocument": "paper.txt",
        "methodQuote": "We fit a linear model using the original observations.",
        "figureQuote": "The reported slope was 3.0 units.",
    }
    observation, ok, error = loop._dispatch(
        "reproduce", {"claims": [raw]}, step_index=1,
    )
    assert ok is True, (observation, error)
    claim = reproduce.load(loop.project_id).by_id("slope")
    assert claim.source_sha256
    assert reproduce.attest_claim_sources(loop.project_id, [claim]) == {"slope": "attested"}
    assert reproduce.Claim.from_dict(claim.to_dict()) == claim

    paper.write_text(paper.read_text().replace("3.0", "4.0"), encoding="utf-8")
    assert reproduce.attest_claim_sources(loop.project_id, [claim])["slope"].startswith("invalid:")


def test_forged_paper_claim_is_not_registered(reproduction):
    loop, _values = reproduction
    paper = wt.project_root(loop.project_id) / "paper.txt"
    paper.write_text(
        "We fit a linear model. The reported slope was 30 units.\n",
        encoding="utf-8",
    )
    raw = {
        "id": "slope", "quantity": "reported slope", "claimed": 3.0,
        "method": ["Fit a linear model."],
        "sourceDocument": "paper.txt",
        "methodQuote": "We fit a linear model.",
        "figureQuote": "The reported slope was 30 units.",
    }
    observation, ok, error = loop._dispatch(
        "reproduce", {"claims": [raw]}, step_index=1,
    )
    assert ok is False and error == "InvalidArguments"
    assert "claimed figure is absent" in observation
    assert reproduce.load(loop.project_id).claims == []


def test_a_quote_without_a_paper_does_not_pretend_to_be_source_bound(reproduction):
    loop, _values = reproduction
    observation, ok, error = loop._dispatch(
        "reproduce", {"claims": [{
            "id": "score", "quantity": "reported score", "claimed": 3.0,
            "method": ["Fit the declared model to the original dataset."],
            "figureQuote": "The reported score was 3.0.",
            "methodQuote": "Fit the declared model to the original dataset.",
        }]}, step_index=1,
    )
    assert ok is False and error == "InvalidArguments"
    assert "sourceDocument" in observation
    assert reproduce.load(loop.project_id).claims == []


def test_pipeline_replay_refuses_a_changed_paper(reproduction):
    from app.engines.capabilities import ExecutionFailed, _reproduction_check

    loop, values = reproduction
    paper = wt.project_root(loop.project_id) / "paper.txt"
    paper.write_text(
        "We fit a linear model. The reported slope was 3.0 units.\n",
        encoding="utf-8",
    )
    raw = {
        "id": "score", "quantity": "reported slope", "claimed": 3.0,
        "method": ["Fit a linear model."],
        "sourceDocument": "paper.txt",
        "methodQuote": "We fit a linear model.",
        "figureQuote": "The reported slope was 3.0 units.",
    }
    observation, ok, error = loop._dispatch(
        "reproduce", {"claims": [raw]}, step_index=1,
    )
    assert ok is True, (observation, error)
    claim = reproduce.load(loop.project_id).by_id("score")
    fresh = _reproduction_check([claim.to_dict()], "data/results.csv", loop.project_id)
    assert fresh["sourceAttestation"] == {"score": "attested"}

    paper.write_text("We fit a linear model. The reported slope was 4.0 units.\n")
    with pytest.raises(ExecutionFailed, match="paper source"):
        _reproduction_check([claim.to_dict()], "data/results.csv", loop.project_id)


def test_one_moving_result_cannot_launder_an_invariant_result(reproduction, monkeypatch):
    loop, values = reproduction
    values.write_text("id,value\nmoving,3.0\nstable,5.0\n")
    claims = [
        reproduce.Claim(
            id=claim_id, quantity=claim_id, claimed=figure,
            method=("Fit the declared model to the original dataset and evaluate it.",),
            registered_at_step=1,
        )
        for claim_id, figure in (("moving", 3.0), ("stable", 5.0))
    ]
    reproduce.save(loop.project_id, reproduce.Protocol(claims=claims))
    loop._steps_so_far = [_producer(2)]
    monkeypatch.setattr(loop, "_may_record", lambda path: True)
    monkeypatch.setattr(loop, "_authored_by_the_model", lambda path: True)
    monkeypatch.setattr(loop, "_verify_replay", lambda path: SimpleNamespace(
        value_dependencies={"moving": True, "stable": False},
    ))

    _observation, ok, error = loop._dispatch(
        "reproduce", {"values_path": "data/results.csv"}, step_index=3)

    assert ok is True and error is None
    attempts = reproduce.load(loop.project_id).attempts
    assert attempts["moving"].verdict is reproduce.Verdict.FIGURE_MATCH
    assert attempts["stable"].verdict is reproduce.Verdict.DERIVATION_UNVERIFIED


def test_result_dependency_uses_claim_ids_not_row_positions(tmp_path):
    from app.engines.replay import Replayer

    original = tmp_path / "original.csv"
    altered = tmp_path / "altered.csv"
    original.write_text("id,value\na,4\nb,7\n", encoding="utf-8")
    altered.write_text("id,value\nb,7\na,9\n", encoding="utf-8")

    assert Replayer.value_dependencies(original, altered) == {
        "a": True, "b": False,
    }


def test_a_missing_counterfactual_result_is_unverified(tmp_path):
    from app.engines.replay import Replayer

    original = tmp_path / "original.csv"
    altered = tmp_path / "altered.csv"
    original.write_text("id,value\na,4\nb,7\n", encoding="utf-8")
    altered.write_text("id,value\na,9\n", encoding="utf-8")

    assert Replayer.value_dependencies(original, altered) == {
        "a": True, "b": None,
    }
