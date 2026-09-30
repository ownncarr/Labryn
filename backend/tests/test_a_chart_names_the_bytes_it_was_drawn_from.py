"""A recorded chart could not say which version of the file it came from.

Measured against the live store by BUILD_PERSIST2: **148 of 291 runs were
`chat-chart-*` and every one of them held ZERO graph nodes.** The chat route
opened a `runs` row with `store.create_run` and nothing else, so `attest` had
nothing to compare a file against and a chart drawn from a since-edited CSV was
indistinguishable from one drawn this minute.

`run_graph.record_request` opens the same `runs` row -- it calls
`store.create_run` as its first statement -- and additionally files the request
node, the dataset node carrying the file's sha256, and the edge between them.
So this is a REPLACEMENT, not an insertion: two writers for one row is the
defect class this codebase pays for most often.

THE TRAP THIS FILE EXISTS FOR. `row["datasetPath"]` is ABSOLUTE and every
dataset node the agent-loop path has ever written carries a workspace-RELATIVE
label. `attest`, `versions_of` and `unchanged_since` all key on the label, so
an absolute one hashes the right bytes under a name nothing can find, and the
chat route's node and the loop's node for the same file would never meet. The
symptom would be silent: nodes present, provenance still broken.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2) -- SUGARBUSH and PANTILE, imported
rather than re-invented, because a third pair would only be a third chance to
accidentally encode a domain.
"""
from __future__ import annotations

import pytest

from app import store
from app.engines import artifacts
from app.engines import run_graph

# The staging harness and the two domains, one definition.
from tests.test_a_figure_is_one_measurement import (  # noqa: F401
    DOMAINS,
    PID,
    _say,
    _stage,
    client,
)


def _nodes(kind: str) -> list[dict]:
    """Read through the STORE, not `run_graph._fragment` -- that builds an empty
    writer handle, and a test that read it would have measured nothing and said
    so. `store.run_graph_nodes` is what `attest` and `versions_of` read."""
    return store.run_graph_nodes(PID, kind)


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_chart_turn_records_the_dataset_it_measured(
    client, temp_workspace, domain
):
    staged = _stage(temp_workspace, domain)
    _say(client, "bar chart of %s by %s" % (domain["measure"], domain["axis"]))

    runs = [r for r in store.project_runs(PID) if r["id"].startswith("chat-chart-")]
    assert runs, "the chart turn opened no run at all"

    assert _nodes("dataset"), (
        "the chart turn filed no dataset node, so nothing can say which bytes "
        "this figure was drawn from"
    )
    assert _nodes("request"), "no request node: the run has no durable record"


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_label_is_relative_and_there_is_exactly_one(
    client, temp_workspace, domain
):
    """The trap. An absolute label hashes the right bytes under a name that
    `attest`, `versions_of` and `unchanged_since` cannot key on, and a second
    node for a file that already has one is worse than no node."""
    staged = _stage(temp_workspace, domain)
    _say(client, "bar chart of %s by %s" % (domain["measure"], domain["axis"]))

    labels = {str((n.get("attrs") or {}).get("path") or n.get("label") or "")
              for n in _nodes("dataset")}
    labels = {l for l in labels if l}
    assert len(labels) == 1, f"one file, {len(labels)} labels: {sorted(labels)}"
    label = labels.pop()
    assert str(staged) != label, "the label is the absolute path"
    assert "\\" not in label, f"a backslash in {label!r} — the loop writes forward slashes"
    assert label == "data/" + domain["name"], (
        f"label {label!r} is not workspace-relative; every reader keys on this "
        "string and an absolute one is invisible to all of them"
    )


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_chart_can_tell_that_the_file_changed_underneath_it(
    client, temp_workspace, domain
):
    """THIS IS THE WHOLE CAPABILITY. Before this wiring the verdict could only
    ever be "unknown", because there was no node to compare against."""
    staged = _stage(temp_workspace, domain)
    _say(client, "bar chart of %s by %s" % (domain["measure"], domain["axis"]))
    rel = "data/" + domain["name"]

    before = run_graph.attest(PID, rel)
    assert before.get("verdict") == "registered", before

    staged.write_text(staged.read_text(encoding="utf-8") + "X0099,x,y,1,1,1\n",
                      encoding="utf-8")
    after = run_graph.attest(PID, rel)
    assert after.get("verdict") == "modified", (
        f"the file was rewritten and attest still says {after.get('verdict')!r} "
        "— a chart that cannot notice its source moved is not provenance"
    )


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_run_lifecycle_did_not_move(client, temp_workspace, domain):
    """`record_request` opens the run; `_direct_chart_step` still finishes it
    further down, exactly as before. Nothing about the row's life changes."""
    _stage(temp_workspace, domain)
    _say(client, "bar chart of %s by %s" % (domain["measure"], domain["axis"]))
    runs = [r for r in store.project_runs(PID) if r["id"].startswith("chat-chart-")]
    assert len(runs) == 1 and runs[0].get("status") == "complete"


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_chart_artifact_names_the_reply_step_it_belongs_to(
    client, temp_workspace, domain
):
    """Reload should not move a chart to whichever answer is newest.

    The chat route already stores the agent reply with `step_id`; the artifact
    must carry the same id so the client can rebuild the per-message figure map
    from persisted state instead of guessing from recency.
    """
    _stage(temp_workspace, domain)
    _say(client, "bar chart of %s by %s" % (domain["measure"], domain["axis"]))

    agent = [m for m in store.project_messages(PID) if m["role"] == "agent"][-1]
    chart = next(
        a for a in artifacts.from_steps(store.project_steps(PID))
        if a.get("kind") == "chart"
    )

    assert chart.get("sourceStepId") == agent.get("stepId")


def test_recording_cannot_fail_a_turn(client, temp_workspace, monkeypatch):
    """A record of the turn must never be able to break the turn. `@_safe`
    already promises this; the route must not have re-introduced a raise."""
    _stage(temp_workspace, SUGARBUSH := DOMAINS[0].values[0])

    def boom(*a, **k):
        raise RuntimeError("the graph is on fire")

    # Patched INSIDE `record_request`, not over it: replacing the decorated
    # function removes the `@_safe` this test exists to check, and would have
    # measured the monkeypatch instead of the code.
    monkeypatch.setattr(run_graph, "_file_node", boom)
    monkeypatch.setattr(run_graph, "_fragment", boom)
    body = _say(client, "bar chart of %s by %s"
                % (SUGARBUSH["measure"], SUGARBUSH["axis"]))
    assert body.get("artifacts") or body.get("reply"), (
        "the turn died because its provenance record did"
    )
