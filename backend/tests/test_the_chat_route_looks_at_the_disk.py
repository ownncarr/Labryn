"""The route asserted an absence it had never checked.

MEASURED, FIELD_09. Asked about four files sitting in `data/`, the chat route
replied:

    "No files are present in this workspace - none were uploaded."

Nothing lied and nothing LOOKED. `chat_ctx`, `run_ledger`, the program block,
the measured block and `pipeline_state_brief` are every one of them STORE
reads, so a file the project row does not name does not exist to this route --
and `workspace_tools.list_files` had no caller on it at all.

THE WORST VERSION OF THIS DEFECT IN THIS PARTICULAR PRODUCT. A harness whose
whole claim is that it says only what it verified, stating a negative it never
tested. An empty answer would have been better; a wrong confident one trains
the reader to distrust the true ones.

NOT A NEW FACT, A MISSING READER. The agent route has carried this same text
in its prompt every turn. The fix is the sixth block beside five appended for
exactly this reason, and the ledger entry that named it is `BUILD_DISCOVER.md`
patch C.

A SECOND PATCH RIDES WITH IT, same class: `planner.py`'s only concrete worked
example named a subject out of thin air, and on a request stating no outcome
it was the only outcome the model had. That invented subject reached the FINAL
ANSWER of 2 of 3 live runs as a pre-registered hypothesis sourced to "plan".
The example taught it.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a saggar yard and a placer box.
`saggar`, `placer_box`, `lumper`, `kench` each grepped `-riw` against
`ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/` -- 0 hits.
"""
from __future__ import annotations

import inspect

import pytest


def _chat_source() -> str:
    from app.api import projects

    return inspect.getsource(projects)


# ---------------------------------------------------------------------------
# 1. The route reads the disk
# ---------------------------------------------------------------------------
def test_the_route_reads_the_workspace_off_the_disk():
    src = _chat_source()
    assert "workspace_tree(project_id)" in src, (
        "the chat route still answers about files from store reads only, so "
        "it can assert an absence it never checked")


def test_it_is_handed_to_the_writer_not_merely_computed():
    """REACHABILITY, and the defect this project has named eight times. A
    listing computed and not appended is a listing nobody reads."""
    src = _chat_source()
    at = src.index("workspace_tree(project_id)")
    window = src[max(0, at - 600):at]
    assert "composed_blocks.append(" in window, (
        "the tree is read and never appended to the blocks the writer sees")


def test_it_rides_with_the_other_context_blocks():
    """SAME GATE AS ITS FIVE SIBLINGS. A block appended outside the
    `small_talk` guard would pay for the read on every greeting."""
    src = _chat_source()
    at = src.index("workspace_tree(project_id)")
    window = src[max(0, at - 2_000):at]
    assert "pipeline_state_brief(project_id)" in window, (
        "the disk block no longer sits with the five context blocks, so it "
        "is gated differently from them")


def test_the_import_is_present():
    src = _chat_source()
    assert "workspace_tools as _wt" in src


# ---------------------------------------------------------------------------
# 2. The empty case, which is the one the old reply got RIGHT
# ---------------------------------------------------------------------------
def test_an_empty_workspace_still_reads_as_empty(tmp_path, monkeypatch):
    """NON-VACUITY IN THE OTHER DIRECTION. The old reply was correct whenever
    the workspace really was empty, and a fix that made it say otherwise would
    trade one false statement for another."""
    from app.engines import workspace_tools as wt

    said = wt.workspace_tree("proj-saggar-empty-" + tmp_path.name[:8])
    assert "empty" in said.lower(), (
        f"an empty workspace does not read as empty: {said!r}")


# ---------------------------------------------------------------------------
# 3. The planner's invented subject
# ---------------------------------------------------------------------------
def test_the_planner_example_names_no_subject_of_its_own():
    """THE ROOT OF A FABRICATED SUBJECT REACHING A FINAL ANSWER. The example
    must stay concrete -- that is its whole instruction -- while naming the
    data's own column instead of one the prompt invented."""
    from app.engines import planner

    src = inspect.getsource(planner)
    example = src[src.index("'Explore the data' is not a step"):][:400]
    assert "the outcome column this data actually has" in example, (
        "the planner's only worked example still supplies its own subject")
    assert "Be concrete" in src[max(0, src.index(
        "'Explore the data' is not a step") - 200):], (
        "the instruction was dropped along with the invented noun")


@pytest.mark.parametrize("where", ["planner"])
def test_the_invented_noun_is_gone_from_the_example(where):
    from app.engines import planner

    src = inspect.getsource(planner)
    example = src[src.index("'Explore the data' is not a step"):][:400]
    assert "churn" not in example.lower(), (
        "the example still names the subject that reached two final answers")
