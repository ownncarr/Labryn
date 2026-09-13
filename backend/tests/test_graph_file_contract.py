"""The keys the sidebar reads, pinned against the file the engine writes.

WHY THIS EXISTS. Three times while building these graphs I wrote a reader
against key names I had guessed, and all three were wrong — `map`,
`quarantined_columns`, `targetCandidate`. Every one failed SILENTLY, because a
tolerant reader turns a wrong key into an empty result rather than an error.

`frontend/components/workspace/GraphPreview.tsx` is a fourth reader of the same
files, in another language, where a Python test suite cannot see it at all. A
renamed field there is a blank panel in the sidebar with nothing in any log.

So this pins the contract from the writing side: these exact keys, with these
shapes, are what the `.labrynn` graph files carry. If one is renamed this
fails, and whoever renames it is told which UI reads it.
"""
import json
import pathlib
import tempfile

import pytest


#: Read by `GraphPreview.tsx`. The comment beside each is the thing in the UI
#: that goes blank if it disappears.
DEPENDENCY_KEYS = {
    "targets": "which target the panel is headed with",
    "drivers": "every row in the ranked list",
    "usableDrivers": "the 'no usable handle' finding",
    "counts": "the 'nothing measured yet' empty state",
}
DRIVER_ROW_KEYS = {
    "column": "the row's name",
    "relation": "the tier label and its colour",
    "strength": "the right-hand number",
    "conditionedOn": "the 'held fixed:' line",
    "whyNotCausal": "the expanded caveat — the sentence the measuring module wrote",
    "usable": "whether the 'no usable handle' banner shows",
    "n": "'measured over N rows'",
    "actionable": "'nobody has said whether this can be changed'",
}
KNOWLEDGE_KEYS = {
    "nodes": "every group in the list",
    "unanswered": "the 'unanswered' marker",
    "unusedSources": "'fetched and never used'",
}

#: The `relation` values `GraphPreview.TIERS` has a label for. A tier the UI
#: does not know falls back to the raw string with underscores — readable, but
#: without the sentence that makes it mean anything.
RENDERED_TIERS = {
    "survives_conditioning", "associates_with", "precedes",
    "vanishes_under_conditioning", "leaks_into", "suspected_leak", "unusable",
}


@pytest.fixture
def written(monkeypatch):
    """Both graph files, written by the real recorder over real results."""
    from app.config import settings

    root = pathlib.Path(tempfile.mkdtemp())
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    from app.engines.graph_recorder import GraphRecorder

    pid = "proj-contract"
    (root / pid).mkdir(parents=True, exist_ok=True)
    rec = GraphRecorder(pid, run_id="run-1")
    rec.observe_tool("profile_dataset", {"columns": [
        {"name": n} for n in ["tenure", "support_calls", "churn", "exit_survey", "row_id"]
    ]}, step=1, dataset="c.csv")
    rec.set_target("churn", basis="step-1")
    rec.observe_tool("map_relationships", {"map": [
        {"a": "tenure", "b": "churn", "strength": 0.55, "n": 900, "survives": True,
         "conditioned_on": ["support_calls"], "not_causal_reason": "observed, not assigned"},
        {"a": "support_calls", "b": "churn", "strength": 0.91, "n": 900, "survives": False,
         "conditioned_on": ["tenure"], "not_causal_reason": "stops once tenure is fixed"},
        {"a": "exit_survey", "b": "churn", "strength": 1.0, "n": 900, "survives": True,
         "conditioned_on": [], "not_causal_reason": "x"},
    ]}, step=3)
    rec.observe_tool("screen_leakage", {"flags": [
        {"column": "row_id", "check": "identifier", "severity": "quarantine"}]},
        step=4, target="churn")
    rec.knowledge.add_question("does onboarding length matter", basis="step-2")
    rec.persist(force=True)

    def body(kind):
        raw = json.loads((root / pid / f"{kind}.labrynn").read_text(encoding="utf-8"))
        assert "body" in raw, "the envelope shape changed; every reader breaks"
        return raw["body"]

    return body


# ----------------------------------------------------------------------
def test_the_dependency_file_carries_what_the_sidebar_reads(written):
    body = written("dependency_graph")
    for key, used_for in DEPENDENCY_KEYS.items():
        assert key in body, f"GraphPreview.tsx reads {key!r} for {used_for}"


def test_every_driver_row_carries_what_the_sidebar_reads(written):
    body = written("dependency_graph")
    rows = body["drivers"]["churn"]
    assert rows, "no rows to check the contract against"
    for row in rows:
        for key, used_for in DRIVER_ROW_KEYS.items():
            assert key in row, f"GraphPreview.tsx reads {key!r} for {used_for}"


def test_the_knowledge_file_carries_what_the_sidebar_reads(written):
    body = written("knowledge_graph")
    for key, used_for in KNOWLEDGE_KEYS.items():
        assert key in body, f"GraphPreview.tsx reads {key!r} for {used_for}"


def test_unanswered_is_labels_not_ids(written):
    """The UI matches it against `node.label`. Ids would match nothing and
    every question would silently render as answered."""
    body = written("knowledge_graph")
    labels = {n.get("label") for n in body["nodes"]}
    for q in body["unanswered"]:
        assert q in labels, f"{q!r} is not a node label; the UI marker would never fire"


def test_every_tier_the_engine_emits_has_a_label_in_the_ui():
    """A tier the UI does not know renders as a raw underscored string —
    readable, but stripped of the sentence that makes it mean anything."""
    from app.engines.dependency_graph import TIERS

    assert set(TIERS) <= RENDERED_TIERS, (
        f"tiers with no label in GraphPreview.tsx: {sorted(set(TIERS) - RENDERED_TIERS)}"
    )


def test_the_ui_knows_no_tier_the_engine_cannot_emit():
    """NON-VACUITY the other way: a label for a tier that no longer exists is
    dead code pretending to be coverage."""
    from app.engines.dependency_graph import TIERS

    assert RENDERED_TIERS <= set(TIERS), (
        f"GraphPreview.tsx labels tiers the engine never emits: "
        f"{sorted(RENDERED_TIERS - set(TIERS))}"
    )


def test_the_node_kinds_the_ui_groups_by_are_the_ones_emitted(written):
    """`GraphPreview.KnowledgeView` groups by a fixed order of kinds. A kind
    outside it is written to the file and never displayed."""
    rendered = {"intent", "goal", "question", "hypothesis", "test",
                "finding", "claim", "source", "artifact"}
    body = written("knowledge_graph")
    kinds = {n.get("kind") for n in body["nodes"]}
    assert kinds <= rendered, f"node kinds the sidebar would not show: {sorted(kinds - rendered)}"


def test_the_json_is_what_a_browser_can_parse(written):
    """`JSON.parse` has no opinion about NaN or Infinity, and `json.dumps`
    emits both by default. A single NaN strength makes the whole panel
    unreadable."""
    for kind in ("dependency_graph", "knowledge_graph"):
        blob = json.dumps(written(kind))
        assert "NaN" not in blob, f"{kind} carries NaN; JSON.parse will throw"
        assert "Infinity" not in blob, f"{kind} carries Infinity; JSON.parse will throw"
