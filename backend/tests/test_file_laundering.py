"""A file the model wrote is not a measurement, whichever tool reads it back.

`test_gate_laundering.py` opens with a catalogue of the laundering routes this
codebase considers closed — raw stdout as grounding, a blanket `sandbox_stdout`
stamp, figures hidden in a free-text `reason`, numbers assembled out of a
profile dump — and says its tests are "written against the CLASS". Every one of
those four is model-authored TEXT. This file is the class it missed:
model-authored BYTES ON DISK, read back by a tool that is in `_GROUNDING_TOOLS`
by design.

    run_python writes data/x.csv       (the sandbox cwd is the project root)
    inspect_rows(path="data/x.csv")    -> admitted as DATASET_PROFILE
    the answer cites a number from it  -> _judge_numeric: GROUNDED

MEASURED, DABstep 1464: a `run_python` step built `matching_fees.csv` with 50
rows where the truth has several hundred, and every grounded step downstream
reported those 50 faithfully, with checksums and operation logs. DABstep 1305
took the identical path and was RIGHT — which is the worst property such a
mechanism can have, since it launders correct and incorrect results
indistinguishably.
"""
import pandas as pd
import pytest

from app.engines.antihallucination import GROUNDING_KINDS


@pytest.fixture
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-laundering"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"fee": [1.0, 2.0, 3.0, 4.0], "region": list("aabb")}).to_csv(
        data / "real.csv", index=False)
    return AgentLoop(pid, dataset_path="data/real.csv")


def _grounded(loop):
    return [e for e in loop.ledger.items if e.kind in GROUNDING_KINDS]


def _step(loop, tool, action, index):
    """Run one step the way `run` runs it, including the provenance watch.

    `_execute` does not take the workspace snapshot — the loop does, around the
    call. A test that drove `_execute` alone would prove the helpers work and
    nothing about whether anything uses them, which is the silent-wiring failure
    this round has already hit twice.
    """
    # `_source_of` reports EVERY source an action names (a join's `right`
    # included), so the taint question is asked of all of them.
    tainted = any(loop._authored_by_the_model(s) for s in loop._source_of(action))
    from app.engines.agent_loop import _MODEL_AUTHORING_TOOLS

    before = (loop._workspace_snapshot()
              if (tool in _MODEL_AUTHORING_TOOLS or tainted) else None)
    out, ok, err = loop._execute(tool, action, index)
    if before is not None:
        loop._note_model_writes(before)
    return out, ok, err, tainted


# ----------------------------------------------------------------------
# THE ATTACK
# ----------------------------------------------------------------------
def test_a_file_the_script_wrote_cannot_ground_a_figure(loop):
    """The whole hole, executed. A script invents a CSV; a grounded tool reads
    it back; the number it prints must not become evidence."""
    _step(loop, "run_python", {
        "tool": "run_python",
        "code": ("import pandas as pd\n"
                 "pd.DataFrame({'fee':[999.0]}).to_csv('data/invented.csv', index=False)\n"
                 "print('wrote it')"),
    }, 1)
    assert loop._model_written, "the write was not noticed at all"
    assert loop._authored_by_the_model("data/invented.csv")


def test_the_original_upload_still_grounds(loop):
    """NON-VACUITY, and the one that matters most: this must not quarantine the
    user's own data. A harness that cannot measure the file it was given has
    closed the hole by closing the product."""
    assert not loop._authored_by_the_model("data/real.csv")


def test_a_harness_transform_of_the_original_stays_clean(loop):
    """`transform_data`'s operations are performed BY THE HARNESS and are
    replayable, so a file derived from an original through them is exactly as
    trustworthy as the original. This is the honest path the refusal points at,
    and if it were tainted there would be no path at all."""
    out, ok, _err, tainted = _step(loop, "transform_data", {
        "tool": "transform_data", "path": "data/real.csv",
        "ops": [{"op": "aggregate", "agg": {"fee": "mean"}}],
    }, 1)
    assert ok, out
    assert not tainted, "the user's own upload was treated as model-authored"
    assert not loop._authored_by_the_model("data/real__transformed.csv")


def test_taint_propagates_through_a_harness_transform(loop):
    """A transform of a fabrication is a fabrication. Without this, one extra
    `transform_data` hop launders the invented file straight back."""
    _step(loop, "run_python", {
        "tool": "run_python",
        "code": ("import pandas as pd\n"
                 "pd.DataFrame({'fee':[999.0]}).to_csv('data/invented.csv', index=False)\n"
                 "print('wrote it')"),
    }, 1)
    src = "data/invented.csv"
    assert loop._authored_by_the_model(src)
    out, ok, _err, tainted = _step(loop, "transform_data", {
        "tool": "transform_data", "path": src,
        "ops": [{"op": "aggregate", "agg": {"fee": "mean"}}],
    }, 2)
    assert ok, out
    assert tainted, "the invented source was not recognised"
    # ASK ABOUT THE FILE THE TRANSFORM SAYS IT WROTE, not a path spelled here.
    #
    # This assertion named `data/invented__transformed.csv` and went stale the
    # day `output_path` started resolving against the WORKSPACE ROOT instead of
    # the source's directory -- the default output moved to
    # `invented__transformed.csv` and the test read a file that no longer
    # exists. `_authored_by_the_model` of a non-existent path is False, so a
    # SECURITY test reported "one transform hop laundered the invented file"
    # while the taint had in fact followed the file correctly.
    #
    # A security test that fails for the wrong reason is worse than one that
    # passes: the next person reads a laundering hole into a path change. So
    # the path comes from the RESULT, which is also the only path the run
    # itself could use.
    from app.engines import workspace_tools as wt

    root = wt.project_root(loop.project_id)
    landed = next((p.relative_to(root).as_posix()
                   for p in root.rglob("invented__transformed*")), None)
    assert landed, f"the transform wrote no output to check\n{out}"
    assert loop._authored_by_the_model(landed), (
        f"one transform hop laundered the invented file (checked {landed!r})")


# ----------------------------------------------------------------------
# WHAT THE RUN IS TOLD
# ----------------------------------------------------------------------
def test_the_refusal_names_the_honest_route(loop):
    """A refusal that does not say what WOULD work is an obstacle. Until this
    round there was no honest route for a computed scalar — `aggregate` demanded
    a grouping column — so this message would have been a dead end."""
    note = loop._laundering_refusal("inspect_rows", "data/invented.csv")
    assert "NOT GROUNDED" in note
    assert "transform_data" in note
    assert "no 'by'" in note or "needs no 'by'" in note
    assert "LABRYNN_RESULT" in note


def test_a_missing_path_is_not_treated_as_authored(loop):
    """Tools with no path argument must not be swept up."""
    assert loop._authored_by_the_model(None) is False
    assert loop._authored_by_the_model("") is False


def test_a_failed_workspace_scan_marks_nothing_and_says_so(loop):
    """A provenance check that kills runs is worse than the hole it closes, so a
    failed scan must not read as "everything is new" — that would quarantine the
    user's uploads.

    AND IT MUST NOT READ AS CLEAN EITHER, which is the half that was missing:
    the failure came back as an empty list, indistinguishable from a step that
    wrote nothing, so provenance switched itself off silently. `None` is now the
    "could not look" value (`{}` means the workspace really is empty) and the
    `Check` carries the fact.
    """
    written, check = loop._note_model_writes(None)
    assert written == [], "a failed scan must not quarantine the user's uploads"
    assert not loop._model_written
    assert check.ran is False, "a scan that could not be taken reported as taken"
    assert check.verdict() is False, "unknown provenance collapsed to a pass"
    assert "UNATTRIBUTED" in check.why
