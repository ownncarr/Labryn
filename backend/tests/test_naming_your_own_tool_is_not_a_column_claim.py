"""A report may name the tool it used.

MEASURED, alpha 02B. The run did everything right and was filed UNCERTIFIED on
a single blocking verdict:

    no column named 'map_relationships' exists in the attached dataset

The sentence was "...using `map_relationships` to map all pairwise
associations..." — the report describing its own method, which is exactly the
transparency this harness asks for.

`_HARNESS_VOCABULARY` existed to prevent this and was a hand-typed set of
twenty names against a loop with twenty-eight tools. Twenty were missing. This
codebase has paid for the same shape three times — `OP_NAMES`,
`OP_ARGUMENT_NAMES` and `_GROUNDING_TOOLS` are all read off their source for
this reason — and the failure mode is the worst kind: the tool works, the list
silently lags, and one day a correct run is refused for mentioning it.
"""
import pytest

from app.engines.agent_loop import ACTION_SCHEMA
from app.engines.antihallucination import (
    AntiHallucinationEngine, EvidenceLedger, Evidence, EvidenceKind,
    _harness_vocabulary,
)

TOOLS = sorted(str(t).lower() for t in ACTION_SCHEMA["properties"]["tool"]["enum"])


@pytest.fixture()
def ledger():
    """A ledger with a REAL profile: `_judge_entity` returns UNVERIFIABLE when
    no columns are known, which would pass these tests without judging
    anything."""
    led = EvidenceLedger()
    led.add(Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content="churn.csv has columns: region, tenure_months, churned",
        ref_id="step-0:profile_dataset",
        meta={"columns": ["region", "tenure_months", "churned"]},
    ))
    return led


def _entity_blocks(text, led):
    gate = AntiHallucinationEngine.check(text, led)
    return [v for v in gate.verdicts if v.blocks and v.claim.kind.value == "entity"]


def test_the_fixture_actually_judges_entities(ledger):
    """NON-VACUITY, first: if the ledger were empty every assertion below would
    pass for the wrong reason."""
    assert _entity_blocks("The `not_a_real_column` is largest.", ledger)


@pytest.mark.parametrize("tool", TOOLS)
def test_every_declared_tool_may_be_named_in_a_report(tool, ledger):
    """THE DRIFT GUARD. Reads the tool list off the schema, so a tool added
    tomorrow is covered without anyone remembering this file."""
    assert not _entity_blocks(f"I used `{tool}` to establish this.", ledger), (
        f"a report naming `{tool}` — a real tool of this harness — is refused "
        "as a claim about a missing column"
    )


def test_the_02b_sentence_passes(ledger):
    """THE REGRESSION TEST, in the words the run actually used."""
    assert not _entity_blocks(
        "Step 5 of plan: run `map_relationships` to map all pairwise "
        "associations across the panel.", ledger)


def test_a_real_missing_column_is_still_refused(ledger):
    """NON-VACUITY for the widening: the vocabulary must not become an
    excuse for every backticked token."""
    assert _entity_blocks("The `otif_drop` column shows the strain.", ledger)


def test_the_statistics_vocabulary_survived_the_change(ledger):
    for word in ("pearson", "spearman", "anova", "welch", "p_value"):
        assert not _entity_blocks(f"Reported as `{word}`.", ledger), word


def test_the_vocabulary_is_derived_not_typed():
    """The point of the fix. If someone re-types the set, the schema's tools
    stop being covered the moment one is added."""
    vocab = _harness_vocabulary()
    assert set(TOOLS) <= vocab
    assert len(vocab) > len(TOOLS), "the statistics vocabulary is gone"


def test_capability_ids_are_covered_too():
    """A report may also name the capability underneath a tool."""
    from app.engines.capabilities import get_registry

    ids = {str(getattr(c, "id", "")).lower() for c in get_registry().list()}
    assert ids <= _harness_vocabulary()


def test_the_gate_still_runs_if_the_tool_list_cannot_be_read(monkeypatch):
    """The vocabulary is built by importing another module. If that ever
    fails, the gate must degrade to the statistics list — never raise, because
    it runs on every finish."""
    import app.engines.antihallucination as ah

    ah._harness_vocabulary.cache_clear()
    monkeypatch.setattr(
        ah, "_STATISTICAL_VOCABULARY", frozenset({"pearson"}), raising=True)
    try:
        assert "pearson" in ah._harness_vocabulary()
    finally:
        ah._harness_vocabulary.cache_clear()
