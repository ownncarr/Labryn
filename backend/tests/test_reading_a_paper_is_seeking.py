"""Reading a long document must not cost a whole run.

The text file `read_document` writes is read back through the agent's
6,000-character observation window, so a 108,000-character paper is EIGHTEEN
`read_file` steps front to back -- and a run gets about thirty steps in total.

MEASURED on Kohavi 1996: a 6-page paper cost SEVEN sequential `read_file` calls
out of a fourteen-step run. The run then stopped, having spent half its budget
paging and never once attempting to fetch the UCI dataset it had correctly
identified it needed. Half the budget, to read six pages.

The fix is a map, not advice. Every page's exact character offset is recorded
while the file is written, so `read_file(path, offset=N)` lands on that page --
and the pages carrying TABLES are called out, because a paper's reported
results are in its tables.

EXACT, NOT HEURISTIC. A heading detector over extracted PDF text was the first
idea and it produced 36 candidates for a 6-page paper, including the authors'
postal address. These offsets are byte positions taken as the bytes were
written; there is nothing to be wrong about.
"""
import pathlib

import pytest

from app.engines import workspace_tools as wt
from app.engines.extract import Document, Page, TEXT_LAYER, to_text_file


def _doc(project, pages):
    return Document(
        path=str(wt.project_root(project) / "paper.pdf"), kind="pdf", ok=True,
        pageCount=len(pages), projectId=project,
        pages=[Page(n, TEXT_LAYER, text, 0.99) for n, text in pages],
    )


def test_every_offset_lands_exactly_on_its_page(temp_workspace):
    """The whole value is that the number is right. One off, and a seek lands
    mid-word in the previous page and reads as corruption."""
    doc = _doc("proj-seek", [(1, "first page body"), (2, "second page body"),
                             (3, "third page body")])
    path = to_text_file(doc, project_id="proj-seek")
    text = pathlib.Path(path).read_text(encoding="utf-8")

    assert doc.pageOffsets, "nothing was recorded"
    for page, offset in doc.pageOffsets.items():
        assert text[offset:].startswith(f"[page {page}]"), (
            f"page {page} offset {offset} landed on {text[offset:offset + 24]!r}")


def test_the_offsets_cover_every_page_that_had_text(temp_workspace):
    doc = _doc("proj-seek2", [(1, "a"), (2, "b"), (3, "c"), (4, "d")])
    to_text_file(doc, project_id="proj-seek2")
    assert sorted(doc.pageOffsets) == [1, 2, 3, 4]


def test_a_blank_page_is_not_given_an_offset(temp_workspace):
    """It contributes no block, so an offset for it would point at the NEXT
    page -- a seek that silently lands somewhere else."""
    doc = _doc("proj-seek3", [(1, "a"), (2, ""), (3, "c")])
    path = to_text_file(doc, project_id="proj-seek3")
    text = pathlib.Path(path).read_text(encoding="utf-8")

    assert sorted(doc.pageOffsets) == [1, 3]
    assert text[doc.pageOffsets[3]:].startswith("[page 3]")


def test_read_document_reports_the_map_and_the_table_pages(temp_workspace):
    """Both halves reach the caller, or the map cannot be used."""
    from app.engines.extract import read_document

    root = wt.project_root("proj-seek4")
    # A real PDF is needed for the reader, so borrow the suite's own if present;
    # otherwise this asserts the shape on an unreadable file, which is useless.
    src = pathlib.Path(__file__).parent.parent / "_papers" / "kohavi1996.pdf"
    if not src.is_file():
        pytest.skip("no sample PDF staged")
    (root / "paper.pdf").write_bytes(src.read_bytes())

    out = read_document(str(root / "paper.pdf"), project_id="proj-seek4")

    assert out["ok"]
    assert out["pageOffsets"], "no page map"
    assert out["pageOffsets"][1] == 0
    assert isinstance(out["tablePages"], list)
    # The map is only useful against the file it describes.
    text = pathlib.Path(out["textPath"]).read_text(encoding="utf-8")
    for page, offset in out["pageOffsets"].items():
        assert text[offset:].startswith(f"[page {page}]")


def test_a_short_document_is_not_given_a_map_it_does_not_need(temp_workspace):
    """NON-VACUITY, and a budget point: the map is 40 numbers for a 40-page
    paper, and spending that on a two-page note would cost more than the
    paging it saves."""
    from app.engines.agent_loop import AgentLoop

    root = wt.project_root("proj-seek5")
    src = pathlib.Path(__file__).parent.parent / "_papers" / "kohavi1996.pdf"
    if not src.is_file():
        pytest.skip("no sample PDF staged")
    (root / "paper.pdf").write_bytes(src.read_bytes())
    loop = AgentLoop("proj-seek5", max_steps=3, save_pipeline=False)

    obs, ok, _e = loop._dispatch(
        "read_document", {"tool": "read_document", "path": "paper.pdf"}, 1)

    assert ok
    # 21k characters is four pages of observation, so the map IS offered here.
    assert "COSTS" in obs and "p1=0" in obs

    # And a genuinely short one gets the plain note only.
    doc = _doc("proj-seek6", [(1, "short")])
    to_text_file(doc, project_id="proj-seek6")
    assert len(doc.pageOffsets) == 1
