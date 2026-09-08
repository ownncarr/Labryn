"""Data Foundry tests.

The foundry previously fabricated datasets: a keyword match on the objective
picked one of four hardcoded domains and seeded numpy generated the rows, which
were then returned with invented provenance (authority_score=0.99,
verified_field_pct=98.4). These tests assert it can no longer do that.
"""
import pandas as pd
import pytest

from app.engines.dataset_synthesis_engine import (
    DatasetSourcingError,
    DatasetSynthesisEngine,
)


def _write(root, project, name, frame):
    d = root / project / "data"
    d.mkdir(parents=True, exist_ok=True)
    frame.to_csv(d / name, index=False)
    return d / name


# --------------------------------------------------------------------------
# It must refuse rather than invent
# --------------------------------------------------------------------------
def test_refuses_when_no_sources(temp_workspace, no_llm):
    with pytest.raises(DatasetSourcingError) as exc:
        DatasetSynthesisEngine.synthesize_dataset("anything at all", "empty-proj")
    assert exc.value.requirements is not None, "must return the spec so the user knows what to supply"


def test_unrelated_objective_does_not_yield_a_domain_dataset(temp_workspace, no_llm):
    """'battery' once returned US grid-storage economics for a European EV query."""
    with pytest.raises(DatasetSourcingError):
        DatasetSynthesisEngine.synthesize_dataset(
            "Find European EV battery manufacturers and their funding rounds", "ev-proj"
        )


def test_requirements_declare_their_derivation(temp_workspace, no_llm):
    req = DatasetSynthesisEngine.analyze_requirements("customer churn by region")
    assert req.derivation_method.startswith("heuristic:")
    assert "no domain model" in req.target_domain.lower()


def test_temporal_window_parses_real_years(temp_workspace, no_llm):
    req = DatasetSynthesisEngine.analyze_requirements("revenue from 2019 to 2024")
    assert req.temporal_window == "2019-2024"


def test_features_are_whole_words(temp_workspace, no_llm):
    req = DatasetSynthesisEngine.analyze_requirements("battery manufacturers in Europe")
    assert "manufacturers" in req.required_features
    assert "manufac" not in req.required_features


# --------------------------------------------------------------------------
# On real sources it must do real work and report real numbers
# --------------------------------------------------------------------------
def test_builds_from_real_single_source(temp_workspace, no_llm):
    _write(temp_workspace, "p1", "sales.csv", pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}))
    res = DatasetSynthesisEngine.synthesize_dataset("sales analysis", "p1")
    assert res.lineage.total_records == 3
    assert res.lineage.sources[0].records_extracted == 3
    assert any("sales.csv" in t for t in res.lineage.transformations)


def test_joins_two_sources_on_shared_key(temp_workspace, no_llm):
    _write(temp_workspace, "p2", "a.csv", pd.DataFrame({"id": [1, 2], "x": [10, 20]}))
    _write(temp_workspace, "p2", "b.csv", pd.DataFrame({"id": [1, 2], "y": [0, 1]}))
    res = DatasetSynthesisEngine.synthesize_dataset("join test", "p2")
    assert any("join" in t.lower() for t in res.lineage.transformations)
    assert res.lineage.total_columns == 3  # id, x, y


def test_cleaning_steps_are_actually_performed(temp_workspace, no_llm):
    _write(
        temp_workspace, "p3", "messy.csv",
        pd.DataFrame({
            "Customer ID": [1, 2, 2],
            "All Null": [None, None, None],
            "Val": [5, 6, 6],
        }),
    )
    res = DatasetSynthesisEngine.synthesize_dataset("clean test", "p3")
    joined = " ".join(res.lineage.transformations)
    assert "snake_case" in joined
    assert "all-null" in joined.lower()
    assert "duplicate" in joined.lower()
    assert res.lineage.total_records == 2  # the duplicate row was dropped


def test_unreadable_source_is_recorded_not_swallowed(temp_workspace, no_llm):
    d = temp_workspace / "p4" / "data"
    d.mkdir(parents=True, exist_ok=True)
    (d / "good.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (d / "broken.parquet").write_text("this is not parquet", encoding="utf-8")

    res = DatasetSynthesisEngine.synthesize_dataset("mixed", "p4")
    errored = [s for s in res.lineage.sources if s.read_error]
    assert errored, "a failed source must appear in lineage, not vanish"
    assert errored[0].records_extracted == 0


# --------------------------------------------------------------------------
# Provenance must not assert unmeasured quality
# --------------------------------------------------------------------------
def test_no_invented_authority_scores(temp_workspace, no_llm):
    _write(temp_workspace, "p5", "x.csv", pd.DataFrame({"a": [1]}))
    res = DatasetSynthesisEngine.synthesize_dataset("x", "p5")
    for s in res.lineage.sources:
        assert s.authority_score is None, "authority must be None unless something scored it"


def test_lineage_has_no_flattering_constants(temp_workspace, no_llm):
    _write(temp_workspace, "p6", "x.csv", pd.DataFrame({"a": [1, 2]}))
    res = DatasetSynthesisEngine.synthesize_dataset("x", "p6")
    dumped = res.lineage.model_dump()
    for gone in ("verified_field_pct", "conflicting_observations_resolved", "look_ahead_leakage_detected"):
        assert gone not in dumped, f"{gone} reintroduced as an unmeasured constant"
    assert res.lineage.validations, "validations must be measured and present"


def test_validations_reflect_the_actual_frame(temp_workspace, no_llm):
    _write(temp_workspace, "p7", "d.csv", pd.DataFrame({"a": [1, 1, 1], "b": [1, 2, 3]}))
    res = DatasetSynthesisEngine.synthesize_dataset("v", "p7")
    joined = " ".join(res.lineage.validations).lower()
    assert "duplicate" in joined
    assert "zero-variance" in joined or "null density" in joined


def test_lineage_markdown_states_provenance_honestly(temp_workspace, no_llm):
    _write(temp_workspace, "p8", "d.csv", pd.DataFrame({"a": [1]}))
    res = DatasetSynthesisEngine.synthesize_dataset("v", "p8")
    md = res.lineage.markdown_documentation
    assert "does not generate observations" in md
    assert "mock" in md.lower(), "must disclose that no model reasoning occurred"
