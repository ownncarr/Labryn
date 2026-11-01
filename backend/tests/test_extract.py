"""Document extraction: the routing decision, not the parser.

Nothing here touches the network. The OCR route is stubbed, because what needs
testing is not whether a model can read a JPEG — it is whether a page with no
text layer is DETECTED and routed, and whether a page we failed to read is
reported as unread rather than as an empty page. Those two facts being confused
is the bug this module was written to prevent.

The fixtures are real files built in-process: a minimal PDF writer (a PDF is a
handful of objects and a content stream — cheaper than a dependency), a Pillow
image for the scanned page, and stdlib zipfile for the .docx.
"""
import csv
import io
import zipfile
from pathlib import Path

import pytest

from app.engines import extract as X


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------
def _pdf(pages, jpegs=None):
    """Build a PDF from content streams. `jpegs` is {name: (bytes, w, h)}."""
    jpegs = jpegs or {}
    objs: list[bytes] = []

    def add(body: bytes = b"") -> int:
        objs.append(body)
        return len(objs)

    cat, pages_obj = add(), add()
    page_ids = [(add(), add()) for _ in pages]
    font_id = add(b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>")
    img_ids = {}
    for name, (data, w, h) in jpegs.items():
        img_ids[name] = add(
            (
                f"<</Type/XObject/Subtype/Image/Width {w}/Height {h}"
                f"/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode"
                f"/Length {len(data)}>>\nstream\n"
            ).encode()
            + data
            + b"\nendstream"
        )

    xres = (
        "/XObject<<" + "".join(f"/{n} {i} 0 R" for n, i in img_ids.items()) + ">>"
        if img_ids else ""
    )
    objs[cat - 1] = f"<</Type/Catalog/Pages {pages_obj} 0 R>>".encode()
    kids = " ".join(f"{p} 0 R" for p, _ in page_ids)
    objs[pages_obj - 1] = f"<</Type/Pages/Kids[{kids}]/Count {len(page_ids)}>>".encode()
    for (pid, cid), content in zip(page_ids, pages):
        objs[pid - 1] = (
            f"<</Type/Page/Parent {pages_obj} 0 R/MediaBox[0 0 612 792]"
            f"/Resources<</Font<</F1 {font_id} 0 R>>{xres}>>/Contents {cid} 0 R>>"
        ).encode()
        raw = content.encode("latin-1", "replace")
        objs[cid - 1] = f"<</Length {len(raw)}>>\nstream\n".encode() + raw + b"\nendstream"

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<</Size {len(objs) + 1}/Root {cat} 0 R>>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _text(items):
    return "\n".join(
        f"BT /F1 {size} Tf {x} {y} Td ({txt}) Tj ET" for x, y, size, txt in items
    )


TABLE_ROWS = [
    ["Segment", "Turnover", "Trades"],
    ["Cash", "1420.5", "31200"],
    ["Equity Derivatives", "98110.2", "5140000"],
    ["Currency", "220.9", "77500"],
]


def _table_page(rows=TABLE_ROWS, heading="SEBI Market Statistics August 2026"):
    """A digital page: real text plus a ruled grid pdfplumber can see."""
    x0, y0, cw, rh = 60, 560, 160, 22
    n = len(rows)
    ops = [_text([(60, 720, 14, heading),
                  (60, 700, 10, "Monthly turnover by segment, in INR crore.")]), "0.6 w"]
    for c in range(len(rows[0]) + 1):
        x = x0 + c * cw
        ops.append(f"{x} {y0} m {x} {y0 + n * rh} l S")
    for r in range(n + 1):
        y = y0 + r * rh
        ops.append(f"{x0} {y} m {x0 + len(rows[0]) * cw} {y} l S")
    cells = []
    for r, row in enumerate(rows):
        y = y0 + (n - r - 1) * rh + 7
        for c, cell in enumerate(row):
            cells.append((x0 + c * cw + 4, y, 9, cell))
    ops.append(_text(cells))
    return "\n".join(ops)


def _jpeg(text_lines=("ANNUAL REPORT 2026", "Total revenue: 5,412 crore")):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (900, 400), "white")
    d = ImageDraw.Draw(img)
    for i, line in enumerate(text_lines):
        d.text((40, 60 + i * 60), line, fill="black")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue(), 900, 400


#: A three-page PDF that covers every route at once: digital text + table,
#: image-only (scanned), and genuinely empty.
def _mixed_pdf():
    data, w, h = _jpeg()
    return _pdf(
        [_table_page(), "q 450 0 0 200 60 500 cm /Im1 Do Q", ""],
        jpegs={"Im1": (data, w, h)},
    )


@pytest.fixture()
def mixed(tmp_path):
    p = tmp_path / "mixed.pdf"
    p.write_bytes(_mixed_pdf())
    return p


@pytest.fixture()
def no_ocr(monkeypatch):
    """Force the "there is no OCR engine" path, whatever this machine has."""
    monkeypatch.setattr(X, "ocr_available", lambda: (False, "no OCR engine in this test"))


def _stub_ocr(monkeypatch, payload, reason=""):
    monkeypatch.setattr(X, "ocr_available", lambda: (True, "stub"))
    monkeypatch.setattr(X, "_ocr_image", lambda *a, **k: (payload, reason))


GOOD_OCR = {
    "blank": False,
    "confidence": 0.82,
    "text": "ANNUAL REPORT 2026\nTotal revenue: 5,412 crore",
    "tableHeader": ["State", "Branches"],
    "tableRows": [["Maharashtra", "12840"], ["Karnataka", "10422"]],
}


# ---------------------------------------------------------------------------
# 1. Text layer first
# ---------------------------------------------------------------------------
def test_digital_page_uses_the_text_layer_and_never_calls_ocr(mixed, monkeypatch):
    """OCR-ing a page that states its own characters is slower AND worse."""
    def boom(*a, **k):
        raise AssertionError("OCR was called for a page that has a text layer")

    monkeypatch.setattr(X, "_ocr_image", boom)
    monkeypatch.setattr(X, "ocr_available", lambda: (False, "not needed here"))
    doc = X.extract(mixed)
    assert doc.ok
    assert doc.pages[0].method == X.TEXT_LAYER
    assert doc.pages[0].confidence == X.TEXT_LAYER_CONFIDENCE
    assert "SEBI Market Statistics" in doc.pages[0].text


def test_a_digital_table_becomes_row_dicts(mixed, no_ocr):
    doc = X.extract(mixed)
    table = doc.tables[0]
    assert table.method == X.TEXT_LAYER
    assert table.header == ["Segment", "Turnover", "Trades"]
    assert not table.ambiguous
    assert table.rows[0] == {"Segment": "Cash", "Turnover": "1420.5", "Trades": "31200"}
    assert len(table.rows) == 3


def test_unruled_table_caption_is_reported_without_inventing_cells(tmp_path, no_ocr):
    paper = tmp_path / "unruled.pdf"
    paper.write_bytes(_pdf([_text([
        (60, 720, 12, "Table 2: Comparison of holdout accuracy"),
        (60, 700, 10, "Estimator A achieved 82 percent accuracy on the held out rows."),
        (60, 680, 10, "Estimator B achieved 79 percent accuracy on the held out rows."),
        (60, 660, 10, "The methods were trained separately from the evaluation sample."),
    ])]))
    document = X.extract(paper)
    assert document.ok
    assert document.tables == []
    assert document.unparsedTables[0]["page"] == 1
    assert "Table 2" in document.unparsedTables[0]["caption"]
    assert "cells are unknown" in X.summarise_for_context(document)


# ---------------------------------------------------------------------------
# 2. THE TRAP: a scanned page must never come back as a quietly empty page
# ---------------------------------------------------------------------------
def test_image_only_page_is_detected_and_routed_to_ocr(mixed, monkeypatch):
    _stub_ocr(monkeypatch, GOOD_OCR)
    doc = X.extract(mixed)
    scanned = doc.pages[1]
    assert scanned.method == X.OCR
    assert "5,412 crore" in scanned.text


def test_image_only_page_without_ocr_is_UNREAD_not_blank(mixed, no_ocr):
    """The failure this module exists to prevent.

    With no OCR engine the scanned page yields "" — exactly what a blank page
    yields. Reporting both as "no text on this page" is the silent data loss:
    a downstream reader concludes the document said nothing, when in fact we
    never read it.
    """
    doc = X.extract(mixed)
    scanned, empty = doc.pages[1], doc.pages[2]

    assert scanned.text == "" and empty.text == ""     # identical text...
    assert scanned.method == X.UNREAD                  # ...different facts
    assert empty.method == X.BLANK
    assert "OCR is unavailable" in scanned.note
    assert scanned.confidence == 0.0

    summary = X.summarise_for_context(doc)
    assert "could NOT be read" in summary
    assert "it is not absent" in summary


def test_a_truly_empty_page_is_confirmed_blank_without_spending_an_ocr_call(mixed, monkeypatch):
    calls = []
    monkeypatch.setattr(X, "ocr_available", lambda: (True, "stub"))
    monkeypatch.setattr(X, "_ocr_image", lambda *a, **k: (calls.append(1), (GOOD_OCR, ""))[1])
    doc = X.extract(mixed)
    assert doc.pages[2].method == X.BLANK
    assert "no text, no image and no vector marks" in doc.pages[2].note
    assert len(calls) == 1, "only the scanned page should have cost an OCR call"


def test_ocr_that_returns_nothing_without_claiming_blank_is_unread(mixed, monkeypatch):
    """Silence from the engine is not evidence the page is empty."""
    _stub_ocr(monkeypatch, {"blank": False, "confidence": 0.9, "text": "   "})
    doc = X.extract(mixed)
    assert doc.pages[1].method == X.UNREAD
    assert "did not report the page as blank" in doc.pages[1].note


def test_ocr_that_reports_blank_is_believed(mixed, monkeypatch):
    _stub_ocr(monkeypatch, {"blank": True, "confidence": 0.9, "text": ""})
    doc = X.extract(mixed)
    assert doc.pages[1].method == X.BLANK
    assert "found no content" in doc.pages[1].note


def test_a_failed_ocr_call_reports_the_reason_it_failed(mixed, monkeypatch):
    monkeypatch.setattr(X, "ocr_available", lambda: (True, "stub"))
    monkeypatch.setattr(X, "_ocr_image", lambda *a, **k: ({}, "budget exhausted"))
    doc = X.extract(mixed)
    assert doc.pages[1].method == X.UNREAD
    assert "budget exhausted" in doc.pages[1].note


# ---------------------------------------------------------------------------
# 3. Per-page provenance and confidence
# ---------------------------------------------------------------------------
def test_every_page_records_which_method_produced_it(mixed, monkeypatch):
    _stub_ocr(monkeypatch, GOOD_OCR)
    doc = X.extract(mixed)
    assert [p.method for p in doc.pages] == [X.TEXT_LAYER, X.OCR, X.BLANK]
    assert doc.methodBreakdown == {X.TEXT_LAYER: 1, X.OCR: 1, X.BLANK: 1}
    assert doc.method == "mixed"


def test_ocr_confidence_is_clamped_below_the_text_layer(mixed, monkeypatch):
    """A model claiming certainty about its own OCR is not a measurement."""
    _stub_ocr(monkeypatch, {**GOOD_OCR, "confidence": 1.0})
    doc = X.extract(mixed)
    assert doc.pages[1].confidence == X.OCR_CONFIDENCE_CEILING
    assert doc.pages[1].confidence < doc.pages[0].confidence


def test_low_confidence_ocr_is_labelled_low_confidence(mixed, monkeypatch):
    _stub_ocr(monkeypatch, {**GOOD_OCR, "confidence": 0.31})
    doc = X.extract(mixed)
    page = doc.pages[1]
    assert page.lowConfidence
    assert "LOW CONFIDENCE" in page.note
    assert "0.31" in X.summarise_for_context(doc)


def test_document_confidence_is_the_weakest_page_not_the_average(mixed, monkeypatch):
    _stub_ocr(monkeypatch, {**GOOD_OCR, "confidence": 0.4})
    doc = X.extract(mixed)
    assert doc.confidence == 0.4


def test_a_garbage_confidence_value_does_not_become_certainty(mixed, monkeypatch):
    _stub_ocr(monkeypatch, {**GOOD_OCR, "confidence": "very sure"})
    doc = X.extract(mixed)
    assert doc.pages[1].confidence == X.OCR_CONFIDENCE_CEILING


# ---------------------------------------------------------------------------
# 4. Tables: ambiguity is reported, not tidied away
# ---------------------------------------------------------------------------
def test_ragged_rows_are_flagged_ambiguous_and_padded_not_dropped():
    t = X._table_from_grid(
        header=["a", "b", "c"], body=[["1", "2", "3"], ["4", "5"]],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert t.ambiguous
    assert "not all 3 cells wide" in t.note
    assert t.rows[1] == {"a": "4", "b": "5", "c": ""}


def test_an_invented_column_name_is_declared():
    t = X._table_from_grid(
        header=["Year", ""], body=[["2025", "12"]],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert t.header == ["Year", "column_2"]
    assert "were generated" in t.note


def test_duplicate_headers_are_disambiguated():
    t = X._table_from_grid(
        header=["Value", "Value"], body=[["1", "2"]],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert t.header == ["Value", "Value_2"]


def test_a_mostly_empty_grid_is_ambiguous():
    t = X._table_from_grid(
        header=["a", "b", "c", "d"],
        body=[["1", "", "", ""], ["2", "", "", ""]],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert t.ambiguous
    assert "column boundaries look wrong" in t.note


def test_a_model_supplied_table_note_makes_the_table_ambiguous(mixed, monkeypatch):
    _stub_ocr(monkeypatch, {**GOOD_OCR, "tableNote": "merged cells, columns unclear"})
    doc = X.extract(mixed)
    assert doc.tables[-1].ambiguous
    assert "merged cells" in doc.tables[-1].note


def test_a_spanning_caption_row_is_not_mistaken_for_the_header():
    """Every real statistics table found in testing has this shape. Treating the
    caption as the header renamed every real column to "column_N" and made the
    table ambiguous — i.e. unusable — for exactly the publishers this is for."""
    t = X._table_from_grid(
        header=["OTC turnover by instrument", "", "", ""],
        body=[
            ["Instrument", "2019", "2022", "Share"],
            ["Spot", "1,979", "2,107", "28.1"],
            ["Forwards", "998", "1,163", "15.5"],
            ["1 Adjusted for double-counting.", "", "", ""],
        ],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert not t.ambiguous
    assert t.header == ["Instrument", "2019", "2022", "Share"]
    assert len(t.rows) == 2
    assert "OTC turnover by instrument" in t.title
    assert "Adjusted for double-counting" in t.title


def test_a_sparse_body_is_still_flagged_not_swallowed_by_the_caption_rule():
    """The caption rule must not eat the body of a table whose header is full."""
    t = X._table_from_grid(
        header=["a", "b", "c", "d"], body=[["1", "", "", ""], ["2", "", "", ""]],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert t is not None and t.ambiguous


def test_rows_stacked_inside_one_cell_are_split_back_out():
    """A table with no ruling lines comes back as one row per COLUMN block.
    Joining those makes "1,489 475 1,759" — a number that is not a number."""
    t = X._table_from_grid(
        header=["Instrument", "2022"],
        body=[["Spot\nForwards\nSwaps", "2,107\n1,163\n3,810"]],
        page=1, method=X.OCR, confidence=0.8,
    )
    assert len(t.rows) == 3
    assert t.rows[0] == {"Instrument": "Spot", "2022": "2,107"}
    assert t.rows[2] == {"Instrument": "Swaps", "2022": "3,810"}


def test_stacked_lines_that_do_not_align_are_joined_and_declared():
    """Unequal line counts are not evidence of row boundaries, so they are not
    split — but the joined cell is flagged, because it reads like one value."""
    t = X._table_from_grid(
        header=["Label", "Value"],
        body=[["Memo:\nTurnover\nExchange-traded", "3,542\n144"]],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert len(t.rows) == 1
    assert t.rows[0]["Value"] == "3,542 144"
    assert "did not line up" in t.note


def test_a_wrapped_label_beside_single_line_numbers_is_not_split():
    t = X._table_from_grid(
        header=["Region", "2022"],
        body=[["Asia and\nthe Pacific", "1,204"], ["Europe", "2,110"]],
        page=1, method=X.TEXT_LAYER, confidence=0.99,
    )
    assert len(t.rows) == 2
    assert t.rows[0]["Region"] == "Asia and the Pacific"


def test_one_row_of_headings_is_not_a_table():
    assert X._table_from_grid(
        header=["a", "b"], body=[], page=1, method=X.TEXT_LAYER, confidence=0.99
    ) is None


# ---------------------------------------------------------------------------
# 5. to_dataset
# ---------------------------------------------------------------------------
def test_to_dataset_writes_a_csv_the_profiler_can_read(mixed, no_ocr):
    doc = X.extract(mixed)
    out = X.to_dataset(doc)
    assert out and Path(out).exists()

    with open(out, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows[0] == {"Segment": "Cash", "Turnover": "1420.5", "Trades": "31200"}

    # The whole point: this must now be an ordinary dataset to the rest of the app.
    from app.engines.data_engine import DataEngine

    profile = DataEngine.profile_file(Path(out))
    data = profile.model_dump() if hasattr(profile, "model_dump") else dict(profile)
    assert data["rowCount"] == 3


def test_to_dataset_writes_into_the_projects_data_directory(mixed, temp_workspace, no_ocr):
    doc = X.extract(mixed, project_id="proj1")
    out = Path(X.to_dataset(doc))
    assert out.parent == temp_workspace / "proj1" / "data"


def test_an_ambiguous_table_is_never_written_as_a_dataset(mixed, monkeypatch, no_ocr):
    doc = X.extract(mixed)
    for t in doc.tables:
        t.ambiguous = True
    assert X.to_dataset(doc) is None


def test_a_document_with_no_table_produces_no_dataset(tmp_path, no_ocr):
    p = tmp_path / "prose.pdf"
    p.write_bytes(_pdf([_text([(60, 700, 12, "A paragraph of prose and nothing else at all.")])]))
    doc = X.extract(p)
    assert doc.pages[0].method == X.TEXT_LAYER
    assert doc.tables == []
    assert X.to_dataset(doc) is None


def test_two_column_paper_is_read_down_each_column_before_crossing(tmp_path, no_ocr):
    paper = tmp_path / "two_columns.pdf"
    entries = [(60, 730, 14, "Research Findings Across Two Columns")]
    for index in range(12):
        height = 690 - 18 * index
        entries.append((60, height, 10, f"Left section line {index} has evidence."))
        entries.append((325, height, 10, f"Right section line {index} has methods."))
    paper.write_bytes(_pdf([_text(entries)]))

    document = X.extract(paper)
    reading = document.pages[0].text

    assert reading.startswith("Research Findings Across Two Columns")
    assert reading.index("Left section line 11") < reading.index("Right section line 0")


def test_single_column_page_keeps_its_original_order(tmp_path, no_ocr):
    paper = tmp_path / "single_column.pdf"
    entries = [(60, 710 - 18 * index, 10,
                f"One continuous paragraph line {index} extends across the page.")
               for index in range(12)]
    paper.write_bytes(_pdf([_text(entries)]))

    reading = X.extract(paper).pages[0].text

    assert reading.index("paragraph line 0") < reading.index("paragraph line 11")


def test_dataset_names_sidecar_is_a_readable_document(tmp_path, monkeypatch):
    from app.engines import workspace_tools

    monkeypatch.setattr(workspace_tools.settings, "WORKSPACE_ROOT", tmp_path)
    project_id = "sidecar-test"
    sidecar = workspace_tools.project_root(project_id) / "data" / "measurements.names"
    sidecar.parent.mkdir(parents=True)
    sidecar.write_text("Class: positive, negative\nFeatures: radius, texture\n")

    document = X.read_document(sidecar, project_id=project_id)
    inline = workspace_tools.read_file(project_id, "data/measurements.names")

    assert document["ok"] is True
    assert "Class: positive, negative" in document["summary"]
    assert inline["readable_as_text"] is True


def test_a_table_split_across_pages_is_merged_on_its_header(tmp_path, no_ocr):
    """A PDF repeats the header on every page of a long table. Two files of
    half the rows each is not what the reader wanted."""
    more = [TABLE_ROWS[0], ["Debt", "31.2", "990"], ["Commodity", "77.7", "4100"]]
    p = tmp_path / "long.pdf"
    p.write_bytes(_pdf([_table_page(), _table_page(rows=more)]))
    doc = X.extract(p)
    assert len(doc.tables) == 2
    with open(X.to_dataset(doc), encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 5


# ---------------------------------------------------------------------------
# 6. Ceilings
# ---------------------------------------------------------------------------
def test_a_long_document_is_truncated_and_says_so(tmp_path, no_ocr, monkeypatch):
    monkeypatch.setattr(X, "MAX_PAGES", 3)
    p = tmp_path / "long.pdf"
    p.write_bytes(_pdf([_text([(60, 700, 12, f"This is page number {i} of the report.")])
                        for i in range(6)]))
    doc = X.extract(p)
    assert doc.pageCount == 6 and len(doc.pages) == 3
    assert doc.truncated and "only the first 3" in doc.truncatedReason
    assert "TRUNCATED" in X.summarise_for_context(doc)


def test_the_ocr_page_ceiling_is_a_spend_limit_and_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "MAX_OCR_PAGES", 1)
    _stub_ocr(monkeypatch, GOOD_OCR)
    data, w, h = _jpeg()
    p = tmp_path / "scans.pdf"
    p.write_bytes(_pdf(["q 450 0 0 200 60 500 cm /Im1 Do Q"] * 3,
                       jpegs={"Im1": (data, w, h)}))
    doc = X.extract(p)
    assert [pg.method for pg in doc.pages] == [X.OCR, X.UNREAD, X.UNREAD]
    assert doc.truncated
    assert "OCR ceiling" in doc.pages[1].note


def test_the_total_time_ceiling_stops_the_document(mixed, monkeypatch, no_ocr):
    ticks = iter([0.0] + [X.MAX_TOTAL_SEC + 100] * 50)
    monkeypatch.setattr(X.time, "monotonic", lambda: next(ticks))
    doc = X.extract(mixed)
    assert doc.truncated and "ceiling for one document" in doc.truncatedReason


def test_an_oversized_file_is_refused_before_it_is_parsed(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "MAX_FILE_BYTES", 100)
    p = tmp_path / "big.pdf"
    p.write_bytes(_pdf([_text([(60, 700, 12, "x" * 500)])]))
    doc = X.extract(p)
    assert not doc.ok and "limit for reading documents" in doc.error


# ---------------------------------------------------------------------------
# 7. Refusals — every one an honest failure, never an exception
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("name,content,expect", [
    ("missing.pdf", None, "no file at that path"),
    ("empty.pdf", b"", "empty"),
    ("notes.rtf", b"junk", "can't read .rtf"),
    ("broken.pdf", b"not a pdf at all", "could not be opened"),
])
def test_bad_input_returns_a_reason_not_a_traceback(tmp_path, name, content, expect):
    p = tmp_path / name
    if content is not None:
        p.write_bytes(content)
    doc = X.extract(p)
    assert not doc.ok
    assert expect in doc.error
    assert expect in X.summarise_for_context(doc)


# ---------------------------------------------------------------------------
# 8. DOCX / XLSX — text by definition, so OCR must never be attempted
# ---------------------------------------------------------------------------
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx(tmp_path):
    def para(t):
        return f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"

    rows = [["Region", "Q1", "Q2"], ["North", "120", "141"], ["South", "98", "103"]]
    tbl = "<w:tbl>" + "".join(
        "<w:tr>" + "".join(f"<w:tc>{para(c)}</w:tc>" for c in r) + "</w:tr>" for r in rows
    ) + "</w:tbl>"
    xml = (
        f'<?xml version="1.0"?><w:document xmlns:w="{_W}"><w:body>'
        + para("Quarterly Results Summary") + tbl + "</w:body></w:document>"
    )
    p = tmp_path / "report.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", xml)
    return p


def test_docx_is_read_as_a_text_layer_with_its_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "ocr_available", lambda: (_ for _ in ()).throw(
        AssertionError("a .docx must never reach the OCR route")))
    doc = X.extract(_docx(tmp_path))
    assert doc.ok and doc.pages[0].method == X.TEXT_LAYER
    assert "Quarterly Results Summary" in doc.text
    assert doc.tables[0].rows[0] == {"Region": "North", "Q1": "120", "Q2": "141"}
    assert X.to_dataset(doc) is not None


def test_a_corrupt_docx_reports_that_it_could_not_be_read(tmp_path):
    p = tmp_path / "bad.docx"
    p.write_bytes(b"PK not really a zip")
    doc = X.extract(p)
    assert not doc.ok and "could not be read" in doc.error


def test_xlsx_sheets_become_pages_and_the_first_becomes_a_dataset(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Turnover"
    for row in [["Month", "Value"], ["Jan", 12.5], ["Feb", 13.1]]:
        ws.append(row)
    wb.create_sheet("Notes")
    p = tmp_path / "book.xlsx"
    wb.save(p)

    doc = X.extract(p)
    assert doc.ok and doc.pageCount == 2
    assert doc.pages[0].method == X.TEXT_LAYER
    assert doc.pages[1].method == X.BLANK        # an empty sheet is verified empty
    assert doc.tables[0].header == ["Month", "Value"]
    assert X.to_dataset(doc) is not None


# ---------------------------------------------------------------------------
# 9. Images
# ---------------------------------------------------------------------------
def _photo(tmp_path, name="photo.jpg"):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1200, 700), (245, 243, 236))
    ImageDraw.Draw(img).text((60, 60), "Gross domestic product 295.36 lakh crore", fill="black")
    p = tmp_path / name
    img.save(p, quality=70)
    return p


def test_a_photo_of_text_goes_straight_to_ocr(tmp_path, monkeypatch):
    _stub_ocr(monkeypatch, GOOD_OCR)
    doc = X.extract(_photo(tmp_path))
    assert doc.ok and doc.pageCount == 1
    assert doc.pages[0].method == X.OCR
    assert doc.tables[0].method == X.OCR


def test_an_image_with_no_ocr_engine_is_unread_and_the_reason_is_stated(tmp_path, no_ocr):
    doc = X.extract(_photo(tmp_path))
    assert doc.ok                       # the FILE was fine; we could not read it
    assert doc.pages[0].method == X.UNREAD
    assert doc.pages[0].text == ""
    assert "OCR is unavailable" in doc.pages[0].note
    assert "No text was recovered" in X.summarise_for_context(doc)


def test_an_oversized_image_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(X, "MAX_IMAGE_BYTES", 10)
    doc = X.extract(_photo(tmp_path))
    assert not doc.ok and "limit for reading documents" in doc.error


# ---------------------------------------------------------------------------
# 10. OCR is local, and its absence degrades honestly
# ---------------------------------------------------------------------------
def test_ocr_needs_no_model_provider(no_llm):
    """The founder's call: OCR is a python library, not an LLM call.

    With every provider key cleared the OCR route must still be available. The
    old multimodal route reported unavailable here, which meant a default
    install returned `unread` for every scanned page in the product.
    """
    available, reason = X.ocr_available()
    assert available
    assert "rapidocr" in reason


def test_the_text_layer_and_the_ocr_route_both_work_with_no_provider(mixed, no_llm, temp_workspace):
    """Degradation, end to end, with the real ocr_available() and no keys."""
    doc = X.extract(mixed)
    assert doc.ok
    assert doc.pages[0].method == X.TEXT_LAYER      # needs no engine at all
    assert doc.pages[1].method == X.OCR             # local engine, no provider
    assert doc.pages[2].method == X.BLANK
    assert doc.tables and not doc.tables[0].ambiguous


def test_a_missing_ocr_engine_is_unread_not_blank(mixed, monkeypatch):
    """Mutation guard. Remove the honest-degradation branch and this fails.

    An uninstalled engine must not turn a page that HAS content into a page we
    report as empty. `unread` says "there is something there and we did not get
    it"; `blank` says "we checked and there is nothing". Confusing them is the
    single worst failure this module can produce.
    """
    def gone():
        raise ImportError("No module named 'rapidocr_onnxruntime'")
    monkeypatch.setattr(X, "_engine", gone)
    monkeypatch.setattr(X, "ocr_available", lambda: (True, "pretend it is there"))

    doc = X.extract(mixed)
    scanned = doc.pages[1]
    assert scanned.method == X.UNREAD
    assert scanned.method != X.BLANK
    assert scanned.text == ""
    assert "could not be loaded" in scanned.note
    assert "could NOT be read at all" in X.summarise_for_context(doc)


def test_ink_with_no_text_is_unread_and_a_page_with_no_ink_is_blank(monkeypatch):
    """`blank` stays a MEASUREMENT, not merely an absence of output.

    A chart, a photograph or a scan too degraded to read produces no text boxes
    — exactly like an empty page. Only the empty one may be called blank.
    """
    monkeypatch.setattr(X, "_engine", lambda: (lambda img: (None, None)))

    payload, reason = X._ocr_image(_png_bytes(uniform=True), "image/png", "")
    assert payload.get("blank") is True and reason == ""

    payload, reason = X._ocr_image(_png_bytes(uniform=False), "image/png", "")
    assert payload == {}, "ink but no text must not be reported as blank"
    assert "unknown rather than absent" in reason


def _png_bytes(*, uniform: bool) -> bytes:
    import io as _io

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (200, 160), "white")
    if not uniform:
        ImageDraw.Draw(img).ellipse([20, 20, 180, 140], outline="black", width=6)
    buf = _io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_ocr_confidence_is_the_weakest_box_not_the_average(monkeypatch):
    """One misread figure is the failure that matters; an average hides it."""
    boxes = [
        [[[0, 0], [50, 0], [50, 10], [0, 10]], "Revenue", 0.99],
        [[[60, 0], [110, 0], [110, 10], [60, 10]], "5,412", 0.41],
    ]
    monkeypatch.setattr(X, "_engine", lambda: (lambda img: (boxes, None)))
    payload, reason = X._ocr_image(b"", "image/png", "")
    assert payload["confidence"] == 0.41
    assert payload["text"] == "Revenue	5,412"


def test_prose_is_never_reported_as_a_table(monkeypatch):
    """Lines that do not agree on a column count are not a grid.

    Inventing columns out of a paragraph produces a dataset the rest of the
    harness treats as measurement — the confidently-wrong output this module
    exists to refuse.
    """
    def box(x, y, text):
        return [[[x, y], [x + 80, y], [x + 80, y + 12], [x, y + 12]], text, 0.95]

    prose = [
        box(0, 0, "The Board reviewed"), box(90, 0, "the turnover figures"),
        box(0, 30, "for the year."),
        box(0, 60, "Growth"), box(90, 60, "was"), box(180, 60, "modest"),
    ]
    monkeypatch.setattr(X, "_engine", lambda: (lambda img: (prose, None)))
    payload, _ = X._ocr_image(b"", "image/png", "")
    assert payload["tableRows"] == []
    assert payload["text"], "the text itself is still returned in full"


#: Two prose columns, seven lines each, no numbers, no rules. This is the page
#: that came out as a 7x2 dataset with `ambiguous=False` and was attached to the
#: project as its data: a two-column layout satisfies GRID_AGREEMENT at 100 %
#: BY CONSTRUCTION, so the "all prose, no table" branch in `api/datasets.py` was
#: unreachable for exactly the documents most likely to be prose.
TWO_COLUMN_PROSE = [
    ["The committee reviewed the", "Implementation will proceed"],
    ["proposals submitted during", "in two phases beginning in"],
    ["the consultation period and", "the first quarter, subject to"],
    ["noted broad support for the", "parliamentary approval of the"],
    ["measure among respondents.", "enabling regulations."],
    ["Several respondents raised", "A further consultation will"],
    ["concerns about the timetable.", "open later in the year."],
]


def test_a_two_column_page_layout_is_not_a_table():
    table = X._table_from_grid(
        header=TWO_COLUMN_PROSE[0], body=TWO_COLUMN_PROSE[1:],
        page=1, method=X.OCR, confidence=0.9,
    )
    assert table is None, "two columns of sentences are a page layout, not data"


def test_the_prose_test_is_about_sentences_not_about_being_text():
    """A register of short labels is a real table even with no numbers in it.

    The predicate has to separate "a paragraph in a column" from "a table whose
    values happen to be words", or it deletes real tables to fix a false one.
    """
    table = X._table_from_grid(
        header=["Country", "Currency", "Regulator"],
        body=[["India", "INR", "SEBI"], ["Japan", "JPY", "FSA"],
              ["Brazil", "BRL", "CVM"]],
        page=1, method=X.OCR, confidence=0.9,
    )
    assert table is not None and len(table.rows) == 3


def test_a_statistics_table_with_a_wordy_first_column_survives():
    """Every published table this module was written for looks like this: one
    descriptive column and the figures beside it."""
    table = X._table_from_grid(
        header=["Instrument", "2019", "2022"],
        body=[["Spot transactions of all kinds", "1,987", "2,104"],
              ["Outright forwards and swaps", "999", "1,145"],
              ["Options and other products", "294", "313"]],
        page=1, method=X.OCR, confidence=0.9,
    )
    assert table is not None and not table.ambiguous


def test_one_stray_number_does_not_make_a_column_of_labels_numeric():
    """A column is figures when MOST of it is, not when any of it is.

    An index of section names carrying one year, or a table of labels with a
    footnote marker in it, is not a column of measurements — and this is the
    predicate that decides whether a scraped grid becomes a cited dataset.
    """
    labels = [["Prices", "Consumer"], ["Prices", "Producer"], ["Trade", "2024"]]
    assert X.has_numeric_column(labels) is False
    values = [["Prices", "104.1"], ["Prices", "98.7"], ["Trade", "2024"]]
    assert X.has_numeric_column(values) is True


def test_a_wordy_table_is_saved_by_its_column_of_figures():
    """The escape hatch in the prose test, pinned on its own.

    A footnoted statistics table is MOSTLY sentences — two descriptive columns
    to one of numbers is 2/3 of its cells — so the word count alone would delete
    it. One column that reads as figures is what says "these are values with
    labels", not "this is a paragraph in columns".
    """
    header = ["Measure of output", "Notes on the series", "Coverage of the estimate"]
    body = [
        ["Gross value added at basic prices", "subject to revision in June",
         "all sectors of the economy"],
        ["Household final consumption spend", "chained volume measure applied",
         "resident households only here"],
        ["Gross fixed capital formation net", "excludes valuables and land",
         "public and private together"],
    ]
    table = X._table_from_grid(
        header=[*header, "2024"],
        body=[[*row, figure] for row, figure in zip(body, ["1,204", "986", "412"])],
        page=1, method=X.OCR, confidence=0.9,
    )
    assert table is not None, "a wordy table with a column of figures is data"
    assert len(table.rows) == 3
    # 12 of its 16 cells run to three words or more, so the word count alone
    # deletes it. The same grid with the figures replaced by more prose IS a
    # page layout, and that is the only difference between the two.
    prose = X._table_from_grid(
        header=[*header, "Status of the series"],
        body=[[*row, status] for row, status in zip(body, [
            "under review by the committee",
            "published in the annual volume",
            "discontinued after this edition",
        ])],
        page=1, method=X.OCR, confidence=0.9,
    )
    assert prose is None


def test_a_table_of_names_is_kept_even_though_some_cells_are_wordy():
    """Prose is most of the grid running to sentences, not some of it.

    A register with a long official name in one column is a real table and has
    no numbers in it at all — the only thing standing between it and deletion is
    that the wordy SHARE is well under the line.
    """
    table = X._table_from_grid(
        header=["Country", "Regulator"],
        body=[["India", "Securities and Exchange Board"],
              ["Japan", "Financial Services Agency"],
              ["Brazil", "Comissao de Valores Mobiliarios"]],
        page=1, method=X.OCR, confidence=0.9,
    )
    assert table is not None and len(table.rows) == 3


@pytest.mark.parametrize("cell,expected", [
    ("1,489", True), ("(2.4)", True), ("$12.34", True), ("45 %", True),
    ("1 234", True), ("2019", True), ("0", True), ("-5", True),
    ("Home", False), ("n/a", False), ("-", False), ("", False),
    ("2019-2024", False), ("Q1", False),
])
def test_what_reads_as_a_figure(cell, expected):
    """The one predicate two defects turned on, pinned on its own: it decides
    whether a scraped nav menu is data and whether a prose column is."""
    assert X.reads_as_number(cell) is expected


def test_an_aligned_grid_is_recovered_from_box_geometry(monkeypatch):
    """The structure the model used to emit comes back from the coordinates."""
    def row(y, cells):
        return [
            [[[i * 100, y], [i * 100 + 80, y], [i * 100 + 80, y + 12], [i * 100, y + 12]],
             c, 0.97]
            for i, c in enumerate(cells)
        ]

    boxes = [
        # A spanning caption row, which must not become the header.
        *row(0, ["Table 3: Cash Segment Turnover"]),
        *row(30, ["Year", "Turnover", "Trades"]),
        *row(60, ["2020-21", "1,64,77,038", "2,89,114"]),
        *row(90, ["2021-22", "1,79,32,760", "3,12,908"]),
    ]
    monkeypatch.setattr(X, "_engine", lambda: (lambda img: (boxes, None)))
    page, table = X._ocr_page(b"", "image/png", 1, "")
    assert page.method == X.OCR
    assert table is not None
    assert table.header == ["Year", "Turnover", "Trades"]
    assert [list(r.values()) for r in table.rows] == [
        ["2020-21", "1,64,77,038", "2,89,114"],
        ["2021-22", "1,79,32,760", "3,12,908"],
    ]
    assert not table.ambiguous
    assert "Cash Segment Turnover" in table.title


# ---------------------------------------------------------------------------
# 11. The context block
# ---------------------------------------------------------------------------
def test_the_summary_warns_that_ocr_figures_are_transcribed(mixed, monkeypatch):
    _stub_ocr(monkeypatch, GOOD_OCR)
    summary = X.summarise_for_context(mixed and X.extract(mixed))
    assert "TRANSCRIBED" in summary
    assert "weaker evidence" in summary


def test_the_summary_states_the_method_breakdown_and_the_tables(mixed, monkeypatch):
    _stub_ocr(monkeypatch, GOOD_OCR)
    summary = X.summarise_for_context(X.extract(mixed))
    assert "1 text-layer" in summary and "1 ocr" in summary and "1 blank" in summary
    assert "Segment, Turnover, Trades" in summary
    assert "SEBI Market Statistics" in summary


def test_the_summary_is_bounded(tmp_path, no_ocr):
    p = tmp_path / "wordy.pdf"
    p.write_bytes(_pdf([
        _text([(60, 740 - i * 12, 10, "The quick brown fox jumps over the lazy dog again.")
               for i in range(50)])
    ] * 3))
    summary = X.summarise_for_context(X.extract(p))
    assert len(summary) < X.SUMMARY_TEXT_CHARS + 2000
    assert "[...]" in summary
