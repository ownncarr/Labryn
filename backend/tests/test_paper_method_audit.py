import hashlib
import json

import pytest

from app.engines import method_audit


def _spec(document="study.txt", expected=5, quote="We used 5 folds for evaluation.", digest="0" * 64):
    return {
        "document": document,
        "documentSha256": digest,
        "requirements": [{"field": "folds", "expected": expected, "quote": quote}],
    }


def test_source_attested_match_is_not_complete_method_verification(tmp_path):
    paper = tmp_path / "study.txt"
    paper.write_text("Methods\nWe used 5 folds for evaluation.\n", encoding="utf-8")
    spec_path = tmp_path / "method.json"
    spec_path.write_text(json.dumps(_spec(
        digest=hashlib.sha256(paper.read_bytes()).hexdigest()
    )), encoding="utf-8")

    result = method_audit.audit(method_audit.load_spec(spec_path), paper, {"folds": 5})

    assert result["checks"][0]["status"] == "match"
    assert result["consistentOnCheckedFields"] is True
    assert result["methodVerified"] is False
    assert len(result["documentSha256"]) == 64
    assert "seed" in result["unexaminedFields"]


def test_actual_fit_disagreement_and_forged_quote_are_distinct(tmp_path):
    paper = tmp_path / "study.txt"
    paper.write_text("We used 5 folds for evaluation.", encoding="utf-8")
    digest = hashlib.sha256(paper.read_bytes()).hexdigest()
    spec = _spec(digest=digest)
    mismatch = method_audit.audit(spec, paper, {"folds": 10})
    assert mismatch["checks"][0]["status"] == "mismatch"

    forged = _spec(quote="For this study we used 5 folds for evaluation.", digest=digest)
    unverified = method_audit.audit(forged, paper, {"folds": 5})
    assert unverified["checks"][0]["status"] == "source_unverified"
    assert unverified["consistentOnCheckedFields"] is False

    changed_source = method_audit.audit(_spec(), paper, {"folds": 5})
    assert changed_source["checks"][0]["status"] == "source_unverified"


def test_only_source_verified_fold_count_can_direct_execution(tmp_path):
    paper = tmp_path / "study.txt"
    paper.write_text("We used 3 folds for evaluation.", encoding="utf-8")
    digest = hashlib.sha256(paper.read_bytes()).hexdigest()
    spec = _spec(expected=3, quote="We used 3 folds for evaluation.", digest=digest)
    assert method_audit.execution_constraints(spec, paper) == {"nSplits": 3}
    forged = _spec(
        expected=3, quote="In this study we used 3 folds for evaluation.", digest=digest
    )
    with pytest.raises(ValueError, match="quotes could not be verified"):
        method_audit.execution_constraints(forged, paper)


def test_source_verified_repetitions_direct_evaluation(tmp_path):
    paper = tmp_path / "study.txt"
    paper.write_text("We repeated validation 2 times with 3 folds.", encoding="utf-8")
    digest = hashlib.sha256(paper.read_bytes()).hexdigest()
    spec = {
        "document": "study.txt", "documentSha256": digest,
        "requirements": [
            {"field": "folds", "expected": 3,
             "quote": "We repeated validation 2 times with 3 folds."},
            {"field": "repetitions", "expected": 2,
             "quote": "We repeated validation 2 times with 3 folds."},
        ],
    }
    path = tmp_path / "method.json"
    path.write_text(json.dumps(spec), encoding="utf-8")

    assert method_audit.execution_constraints(
        method_audit.load_spec(path), paper,
    ) == {"nSplits": 3, "nRepeats": 2}


def test_source_attested_folds_reach_a_real_fit(tmp_path, no_llm):
    import numpy as np
    import pandas as pd

    from app.engines import capabilities

    rng = np.random.default_rng(52)
    feature = rng.normal(size=90)
    dataset = tmp_path / "measurements.csv"
    pd.DataFrame({
        "feature": feature,
        "outcome": 3 * feature + rng.normal(scale=0.1, size=90),
    }).to_csv(dataset, index=False)
    paper = tmp_path / "study.txt"
    paper.write_text("We evaluated the predictor using 3 folds repeated 2 times.", encoding="utf-8")
    method = tmp_path / "method.json"
    method.write_text(json.dumps({
        "document": "study.txt",
        "documentSha256": hashlib.sha256(paper.read_bytes()).hexdigest(),
        "requirements": [
            {"field": "folds", "expected": 3,
             "quote": "We evaluated the predictor using 3 folds repeated 2 times."},
            {"field": "repetitions", "expected": 2,
             "quote": "We evaluated the predictor using 3 folds repeated 2 times."},
        ],
    }), encoding="utf-8")

    result = capabilities._train_model(
        str(dataset), target="outcome", paper_method_path=str(method),
        persist_model=False, family="supervised_tabular", task="regression",
        max_time_min=1,
    )
    assert result["observedMethod"]["folds"] == 3
    assert result["observedMethod"]["repetitions"] == 2
    assert all(check["status"] == "match" for check in result["paperMethodAudit"]["checks"])
    assert result["paperMethodAudit"]["methodVerified"] is False
    assert result["models"]


@pytest.mark.parametrize("spec", [
    _spec(expected=50),
    _spec(quote="We used 50 folds for evaluation."),
    {"document": "study.txt", "documentSha256": "0" * 64, "requirements": [{
        "field": "unknownParameter", "expected": 5,
        "quote": "We used 5 folds for evaluation.",
    }]},
    {"document": "study.txt", "documentSha256": "0" * 64, "requirements": []},
    {"document": "study.txt", "requirements": [_spec()["requirements"][0]]},
    {"document": "study.txt", "documentSha256": "0" * 64, "requirements": [{
        "field": "metric", "expected": "accuracy", "quote": "We measured inaccuracy in groups.",
    }]},
])
def test_unwitnessed_or_unsupported_requirements_fail_before_fit(tmp_path, spec):
    spec_path = tmp_path / "method.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(ValueError):
        method_audit.load_spec(spec_path)


def test_a_source_modified_while_reading_cannot_support_a_method_check(tmp_path, monkeypatch):
    paper = tmp_path / "study.txt"
    paper.write_text("We used 5 folds for evaluation.", encoding="utf-8")
    spec = _spec(digest=hashlib.sha256(paper.read_bytes()).hexdigest())
    actual_extract = method_audit.extract.extract

    def changing_extract(path):
        document = actual_extract(path)
        paper.write_text("We used 10 folds for evaluation.", encoding="utf-8")
        return document

    monkeypatch.setattr(method_audit.extract, "extract", changing_extract)
    result = method_audit.audit(spec, paper, {"folds": 5})
    assert result["documentReadable"] is False
    assert result["checks"][0]["status"] == "source_unverified"


def test_method_path_is_reachable_on_paper_turns_and_survives_promotion():
    from app.engines import agent_loop, pipeline_engine

    def train_branch(reachable):
        schema = agent_loop.compressed_action_schema(reachable)
        return next(
            branch for branch in schema["anyOf"]
            if branch["properties"]["tool"]["enum"] == ["train_model"]
        )

    assert "args" not in train_branch({"train_model"})["properties"]
    assert "args" in train_branch({"train_model", "reproduce"})["properties"]
    assert "paper_method_path" in "\n".join(
        str(part) for part in agent_loop.compressed_rules({"train_model", "reproduce"})
    )
    capability_id, mapped = pipeline_engine._TOOL_TO_CAPABILITY["train_model"]
    assert capability_id == "model_train"
    assert mapped["paper_method_path"] == "paper_method_path"


def test_paper_method_path_reaches_the_model_capability(temp_workspace):
    from app.engines.agent_loop import AgentLoop
    from app.engines.understanding import Intent, Understanding
    from app.engines import workspace_tools

    project_id = "paper-method-wire"
    workspace_tools.project_root(project_id).joinpath("measurements.csv").write_text(
        "signal,outcome\n1,0\n2,1\n", encoding="utf-8",
    )
    captured = {}

    class Registry:
        def invoke(self, capability, **kwargs):
            captured.update(kwargs)
            return {"models": [], "target": "outcome", "artifact": None}

    loop = AgentLoop(project_id, understanding=Understanding(
        restatement="Fit the paper model", user_goal="reproduce the fit",
        reasoning="work request", asks_to_create="model",
        intents=[Intent("analyse", "train a model")],
    ))
    loop.registry = Registry()
    _, ok, _ = loop._execute("train_model", {
        "path": "measurements.csv", "target": "outcome",
        "args": [{"column": "paper_method_path", "value": "method.json"}],
    }, 0)

    assert ok
    assert captured["paper_method_path"] == "method.json"
