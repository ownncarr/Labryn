"""A refused measurement must not become a `"measured": true` table.

THE LIVE PATH this defends, end to end:

`agent_loop._ground_sandbox_result` returns no grounding kind when the harness
cannot independently re-derive a script's figure -- and the
`<<<LABRYNN_RESULT>>>` block STAYS in the step's stdout, which is what
`workflows._loop_step_record` persists. `run_state.refused_grounding` records
why that is invisible: "the refusal goes to `history` and deliberately never to
`step.observation`, so a later reader looking only at the step sees a
successful grounding-tool call."

`projects._ledger_from_steps` and `projects._has_measured_evidence` both denied
such a step. `artifacts.from_steps` did not -- and it is the one whose output
reaches the user, as `chat`'s `artifacts` field, with `"measured": True` stamped
on every table it builds.

Every test here INVOKES the code. None of them read its source: a test that
greps for a guard passes on a guard that is written and never called, which is
the exact failure this file exists to catch.
"""

import json

from app import store
from app.engines.artifacts import from_steps

#: A real coefficient block, of the shape a sandbox script prints.
BLOCK = {
    "test": "logit", "feature": "tickets", "target": "churned",
    "coefficient": 0.412, "std_err": 0.061, "z_stat": 6.75,
    "p_value": 0.0004, "n": 7043,
}
STDOUT = "some log line\n<<<LABRYNN_RESULT>>>" + json.dumps(BLOCK) + "\n"


def _step(**overrides):
    step = {"id": "s1", "tool": "run_python", "type": "EXECUTION", "stdout": STDOUT}
    step.update(overrides)
    return step


# ---------------------------------------------------------------------------
# The bug
# ---------------------------------------------------------------------------
def test_a_refused_measurement_renders_nothing():
    """`_ground_sandbox_result` refused; the block is still in stdout.

    This is the whole defect. If this returns a table, a figure the harness
    declined to corroborate is on the user's screen labelled measured.
    """
    assert from_steps([_step(groundingKind=None)]) == []


def test_a_refused_measurement_is_not_admissible():
    assert store.is_admissible_step(_step(groundingKind=None)) is False
    assert list(store.admissible_steps([_step(groundingKind=None)])) == []


def test_the_same_block_with_provenance_still_renders():
    """Do not over-deny: a fix that empties every table is worse than the bug."""
    artefacts = from_steps([_step(groundingKind="result_block")])
    assert len(artefacts) == 1
    table = artefacts[0]
    assert table["kind"] == "table"
    assert table["measured"] is True
    assert [r["term"] for r in table["rows"]] == ["tickets"]
    assert table["rows"][0]["coefficient"] == 0.412


def test_only_the_grounded_step_contributes_rows():
    """One run, two steps, one ruling. The refused one must not ride along."""
    other = dict(BLOCK, feature="tenure_months", coefficient=-0.038)
    refused = _step(id="s2", groundingKind=None,
                    stdout="<<<LABRYNN_RESULT>>>" + json.dumps(other))
    rows = from_steps([_step(groundingKind="result_block"), refused])[0]["rows"]
    assert [r["term"] for r in rows] == ["tickets"]


# ---------------------------------------------------------------------------
# Legacy history: the key does not exist at all
# ---------------------------------------------------------------------------
def test_a_legacy_step_with_no_grounding_key_is_denied(caplog):
    """Denied AND logged -- the behaviour `projects._ledger_from_steps` already
    chose and priced. A project with older history quietly stops grounding
    answers it used to ground; silent would make that unexplainable."""
    legacy = _step()
    assert "groundingKind" not in legacy
    with caplog.at_level("DEBUG", logger="labrynn.store"):
        assert from_steps([legacy]) == []
    assert any("persisted before provenance was recorded" in r.getMessage()
               for r in caplog.records), "a legacy step was denied silently"


def test_the_two_denials_are_told_apart_in_the_log(caplog):
    """A missing field is legacy history; a present-and-empty one is the guard
    working on a refused measurement. An operator needs to tell them apart."""
    with caplog.at_level("DEBUG", logger="labrynn.store"):
        store.is_admissible_step(_step())
        store.is_admissible_step(_step(id="s2", groundingKind=None))
    messages = [r.getMessage() for r in caplog.records]
    assert any("persisted before provenance was recorded" in m for m in messages)
    assert any("refused or never granted" in m for m in messages)


# ---------------------------------------------------------------------------
# The reproducibility script reads the same rule
# ---------------------------------------------------------------------------
def test_the_repro_script_labels_each_snippet_with_its_provenance(tmp_path, monkeypatch):
    """LABELLED, not dropped -- and the asymmetry with `from_steps` is the point.

    An ungrounded result block becomes a NUMBER stamped measured on the user's
    screen, so there the only honest output is nothing. Here the artefact IS the
    code the run ran: dropping it removes the reproduction rather than a false
    figure, and in practice would empty the file, because the only step carrying
    a `codeSnippet` on the orchestrator path is the code-GENERATION step, which
    carries no provenance by construction. So the same predicate decides, and
    what it decides is the heading.
    """
    from app.config import settings
    from app.engines.artifact_engine import ArtifactEngine

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    engine = ArtifactEngine("p1")
    path = engine.generate_reproducibility_script(
        [
            _step(groundingKind="result_block", codeSnippet="print('grounded')",
                  title="Grounded"),
            _step(id="s2", groundingKind=None, codeSnippet="print('refused')",
                  title="Refused"),
            _step(id="s3", codeSnippet="print('legacy')", title="Legacy"),
        ],
        "data/x.csv",
    )
    script = open(path, encoding="utf-8").read()
    # Every snippet survives -- a reproduction script that drops the code is
    # not a reproduction script.
    for snippet in ("print('grounded')", "print('refused')", "print('legacy')"):
        assert snippet in script
    # But "validated" is no longer claimed over code nobody corroborated.
    assert "# --- Step 1: Grounded [result_block] ---" in script
    assert script.count("[NOT GROUNDED - the harness recorded no provenance") == 2


def test_non_dict_steps_are_skipped_not_raised():
    assert list(store.admissible_steps(["not a step", None, 7])) == []
    assert from_steps(["not a step", None]) == []
    assert from_steps(None) == []
