"""The tool computed the deliverable, wrote it to disk, and reported no file.

MEASURED ON A LIVE ACCEPTANCE RUN (FIELD_09), and it cost the user the actual
deliverable. A `transform_data` step computed the exact table the ask demanded
-- three group means, correct to the digit against independently declared
truth -- wrote them to a CSV that was still on disk after a restart, and filed
`filesWritten: None`. No file node, no `produced_by` edge, nothing any reader
could find.

TWO FACTS, ONE REPORTED. The branch already set `out["readBackAs"]`, which
tells the MODEL where the file went so its next step can open it. Nothing told
the RUN RECORD that a file existed at all. `run_graph.record_agent_step` files
the artifact node from `Step.produced`, and `handoff._files_written` reads it;
both went looking and found nothing. `run_python` and `fetch_source` both
report. This was the one tool that writes a file and said nothing.

REPORTED, NOT GUESSED, which is why the path is taken from the tool's own
output. `output_path` is OPTIONAL on this action -- `data_engine` chooses the
destination when it is absent -- so a reader deriving the path from the step's
arguments would miss exactly the files nobody named.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a lazybed and an osier holt.
`lazybed`, `osier_rod`, `coomb`, `spile_hole` each grepped `-riw` against
`ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/` -- 0 hits.
"""
from __future__ import annotations

import ast
import inspect

import pytest

from app.engines import agent_loop as _al

LAZYBED = {"out": "data/agg_coomb_by_lazybed.csv", "measure": "coomb"}
OSIER = {"out": "data/agg_spile_hole_by_osier_rod.csv", "measure": "spile_hole"}
DOMAINS = [pytest.param(LAZYBED, id="lazybed"), pytest.param(OSIER, id="osier_rod")]


def _branch_source() -> str:
    """The `transform_data` execution branch, as text."""
    src = inspect.getsource(_al)
    start = src.index('if tool == "transform_data":', src.index("readBackAs") - 20_000)
    return src[start:start + 6_000]


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
def test_the_branch_reports_what_it_wrote():
    body = _branch_source()
    assert "_step_produced.append" in body, (
        "the one tool in this loop that writes a file still does not report "
        "it, so the file it wrote has no node and no reader can find it")


def test_the_reported_path_is_the_one_the_tool_returned():
    """NOT DERIVED FROM THE ARGUMENTS. `output_path` is optional, so the
    arguments do not know where an unnamed file went."""
    body = _branch_source()
    appended = body[body.index("_step_produced.append"):][:200]
    assert "readBackAs" in appended, (
        f"the reported path is not the tool's own output: {appended!r}")
    assert 'action.get("output_path")' not in appended, (
        "the path is being re-derived from the step's arguments, which are "
        "empty for exactly the files nobody named")


def test_nothing_is_reported_when_no_file_was_written():
    """An empty list and a missing entry mean different things downstream:
    `handoff` records that `files_written is None` means nobody could read it,
    while `[]` means nothing was written. Reporting a blank path would make a
    transform that wrote nothing look like one that wrote a file called ''."""
    body = _branch_source()
    guard = body[:body.index("_step_produced.append")]
    assert 'if out.get("readBackAs")' in guard, (
        "the path is appended unconditionally, so a transform that wrote no "
        "file files an empty artifact")


# ---------------------------------------------------------------------------
# 2. THE GENERAL PROPERTY, which is what stops the next tool repeating it.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_step_carries_the_path_into_the_record(d):
    """END TO END on the data structure the graph actually reads: whatever the
    branch appends must survive onto `Step.produced`, which is what
    `record_agent_step` files the node from."""
    step = _al.Step(index=1, thought="", tool="transform_data",
                    args={"path": "raw.csv", "ops": []},
                    observation="", ok=True, duration_sec=0.1)
    step.produced = [d["out"]]

    assert step.to_dict()["produced"] == [d["out"]], (
        "the path does not survive onto the record the graph reads")


def test_there_is_exactly_one_carrier_for_a_written_file():
    """ONE CARRIER, which is the property that actually holds and the one
    worth pinning. Every tool that writes a file feeds `_step_produced`, and
    `step.produced` is built from it in one place -- so the graph, `handoff`
    and the artifact panel all read the same list and cannot disagree.

    A WEAKER TEST THAN THE ONE FIRST WRITTEN HERE, and the reason is recorded
    because it is a measurement fault, not a design choice. The first version
    scanned each `if tool == "..."` branch and demanded a report inside it. It
    failed on `run_python` -- which DOES report, from a shared post-execution
    block, by `extend` rather than `append`. Proximity in the source cannot
    decide which branch a reporting site serves; that is a dataflow question.
    A scan that answers it textually invents a defect, which is exactly what
    this one did on its first run.
    """
    src = inspect.getsource(_al)
    tree = ast.parse(src)
    run_fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef) and "_step_produced" in
                  (ast.get_source_segment(src, n) or ""))
    body = ast.get_source_segment(src, run_fn) or ""

    assert body.count("step.produced = list(self._step_produced)") == 1, (
        "`Step.produced` is built in more than one place, so two readers can "
        "disagree about what a run wrote")
    assert "readBackAs" in body and "_step_produced" in body


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1."""
    body = _branch_source().lower()
    for word in ("lazybed", "osier", "coomb", "spile"):
        assert word not in body, f"the branch names {word!r}"
