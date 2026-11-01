"""Reading documents that are not already datasets — PDF, images, DOCX, XLSX.

Why this exists
---------------
Labrynn could read CSV/TSV/JSON/JSONL/Parquet and nothing else. That is not how
most public data is published. Asked for India's SEBI market statistics, the
acquisition path did everything right — found the publisher, opened the page,
read the download links — and then had to report "the only download on that page
is a PDF, which I can't parse into rows yet". Regulators, ministries, central
banks and essentially every annual report publish this way. This module closes
that gap: a PDF or a scan goes in, text plus real rows come out, and the rows go
to the same profiler that reads an uploaded CSV.

The layering, and the trap it exists to avoid
---------------------------------------------
1. TEXT LAYER FIRST. A digital PDF carries its real characters. OCR-ing it is
   slower AND worse — OCR guesses at glyphs the file already states exactly.
2. OCR ONLY where there is no usable text layer. This is the part that has bitten
   this codebase before: code that assumes a text layer exists extracts a scanned
   document as BLANK and nothing notices, because "" is a perfectly ordinary
   return value. So the scanned case is DETECTED, routed, and recorded.
3. A blank page and a page we could not read are DIFFERENT FACTS and are reported
   differently. `method="blank"` means we checked and there is nothing there.
   `method="unread"` means there is something there and we did not get it.

Every page carries the method that produced it. A figure read by OCR is weaker
evidence than the same figure lifted from a text layer, and the verification
layer downstream cannot weigh them correctly if the output flattens the two into
one string. Nothing here ever invents text: when OCR is unavailable the page is
returned empty AND marked unread, never as a quietly empty page.

Which OCR engine
----------------
`rapidocr-onnxruntime` (PP-OCRv4), running locally on the CPU. It is a pip
install of pure wheels with its models inside the wheel, so it needs no
compiler, no system binary, no API key and no network — a fresh checkout can
read a scan offline. It replaced a multimodal-model route, which was 4.7x
slower per page, billed, and unavailable on any box without a key: with no key
every scanned page in the product came back `unread`, which made this module's
whole purpose unreachable on a default install.

Confidence is now MEASURED (the recogniser's per-box score, taken at its
minimum) rather than a model's self-report, and is still clamped to
OCR_CONFIDENCE_CEILING because a softmax over glyphs is not a claim that the
reading is right.

Blocking
--------
Everything here is SYNCHRONOUS and CPU heavy — page rasterisation, PDF parsing
and ONNX inference. FastAPI callers must run it off the event loop:

    doc = await asyncio.to_thread(extract, path)
"""
from __future__ import annotations

import csv
import io
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("labrynn.extract")


# ---------------------------------------------------------------------------
# Ceilings
# ---------------------------------------------------------------------------
# Every one of these prevents a specific way this call never returns. They are
# generous enough for a real regulator's report and small enough that a 900-page
# scanned archive cannot hold an API worker (or a token budget) hostage.

#: How wide a gap between two glyphs has to be before it counts as a SPACE,
#: as a fraction of the font size. pdfplumber's default is an absolute 3 points,
#: and on a two-column journal PDF at ~9pt that is wider than the real word gap,
#: so the words run together: measured on Gorman et al. 2014, pages 5-7 came out
#: with 74 alphabetic runs of 24+ characters -- whole sentences like
#: "Sizedimorphismindicesarealsoreportedforeachstructuralparameter" -- and 9.4%
#: of the text was spaces. That text is what the agent reads and what every
#: regex it writes has to match, and it is also what lands in the CSV of a
#: recovered table, which is how a column came to be called
#: "Parameterlikelihood".
#:
#: A RATIO, not a point value, because the right gap depends on the font size:
#: 2 points is correct for 9pt body text and wrong for a 6pt footnote or a 20pt
#: heading, and a document has all three. Calibrated in both directions -- glued
#: runs AND words broken apart -- across 0.10-0.20 and a fixed 1-2pt:
#:
#:   default     74 glued   25 lone letters   9.4% spaces
#:   0.20         4 glued   41 lone letters  13.5% spaces   <- the knee
#:   0.15         4 glued   51 lone letters  13.7% spaces
#:   0.10         4 glued   51 lone letters  13.7% spaces
#:
#: Below 0.20 the glue does not improve and the splitting gets worse, so 0.20 is
#: where the curve turns. The extra lone letters are not damage: they are `a`,
#: `w`, `r` and `R` -- the article, and the paper's own symbols for AICc weight
#: and r-squared -- which the tolerance correctly separates out of `w=0.37`. The
#: 4 runs that survive are not a spacing problem at all: they are ROTATED text
#: from sideways figure captions, which comes out in reverse character order
#: ("gnisusetamitse..."), and no tolerance fixes that.
TEXT_X_TOLERANCE_RATIO = 0.20

#: A PDF is parsed into this process. pdfminer's memory use grows with page
#: complexity, not just size, so the cap is well under what the machine has.
MAX_FILE_BYTES = 64 * 1024 * 1024
#: An image is decoded whole by Pillow; the practical limit is much lower.
MAX_IMAGE_BYTES = 32 * 1024 * 1024
#: Pages read at all. A document longer than this is truncated and SAYS so.
MAX_PAGES = 40
#: Pages sent to OCR. It used to be 12 because each page was a billed
#: multimodal call and this was a spend limit. Local OCR costs nothing per page,
#: so the real governor is MAX_TOTAL_SEC below — at roughly 1.5s a page that is
#: about 100 pages, and this cap now only stops a pathological document from
#: spending the whole budget on inference.
MAX_OCR_PAGES = 60
#: Wall clock for the whole document, checked before each page starts. A page
#: already in flight is allowed to finish — killing a billed call halfway wastes
#: the spend without saving the time.
MAX_TOTAL_SEC = 180.0
#: Wall clock for one page. Exceeding it does not abort (neither pdfminer nor an
#: ONNX session is interruptible from here); it is RECORDED, so a document that
#: took ten times as long as it should is visible rather than merely slow.
MAX_PAGE_SEC = 30.0
#: Longest side an OCR image is scaled to. Larger costs inference time without
#: helping — past roughly this the detector is finding the same glyphs slower.
OCR_MAX_PIXELS = 1600

#: Characters on a page below which we do not believe there is a real text layer.
#: A scanned page frequently carries a stamped page number or a header watermark
#: as real text; treating those few characters as "the page" is exactly the
#: silent-blank failure this module exists to prevent.
MIN_TEXT_CHARS = 24

#: A text layer states its characters; it does not guess them. Not 1.0, because
#: ligature and column-order errors are real, just rare.
TEXT_LAYER_CONFIDENCE = 0.99
#: OCR is never allowed to claim more than this, whatever the recogniser scores.
#: Its number is measured, but it is a per-box softmax over glyph candidates —
#: not a claim that the reading of the page is right.
OCR_CONFIDENCE_CEILING = 0.90
#: Below this, output is labelled low-confidence everywhere it appears.
LOW_CONFIDENCE = 0.60

PDF_SUFFIXES = (".pdf",)
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp")
DOCX_SUFFIXES = (".docx",)
XLSX_SUFFIXES = (".xlsx", ".xlsm")

#: A document whose text has to be RECOVERED — a layout parsed, a page
#: recognised, a zip of XML walked. Everything with a confidence worth
#: reporting is here, because everything here could have been read wrong.
EXTRACTED_SUFFIXES = PDF_SUFFIXES + IMAGE_SUFFIXES + DOCX_SUFFIXES + XLSX_SUFFIXES

#: A document whose text IS the file. The README, the codebook, the data
#: dictionary, the methodology note, the manual, the paper somebody wrote in
#: markdown. Extraction is the identity function here and that is the whole
#: point: there is nothing to get wrong, so the confidence is the text layer's.
#:
#: WHY THIS LIST LIVES HERE AND NOT WHERE IT WAS. It was
#: `affordances._TEXT_DOC_SUFFIXES`, a private list in the module that writes
#: the OFFER — so the offer named files and then named `read_file` to open
#: them, because `read_document` refused every one. An offer naming a tool
#: that cannot open the file it names is worse than no offer, and that module
#: said so in a comment while the code did the opposite. MEASURED at `547a92f`
#: over the real workspace: 386 `.md` documents in 205 of 680 projects,
#: `read_document` opened 0 of them, and `read_file` is not a grounding tool —
#: so a figure quoted from any of them could never be cited.
#:
#: WHAT IS DELIBERATELY NOT HERE, because plain text is not the criterion:
#: `.py`, `.json`, `.yaml`, `.csv`, `.log`, `.html`, `.ipynb`. Those are code,
#: config and data. A document is something somebody WROTE about the work;
#: admitting a source file would let a run certify a figure it read back out
#: of its own script, which is the `write_file` -> `read_file` hole with a new
#: key. `resources.DATA_SUFFIXES` owns the data half and `profile_dataset`
#: grounds it by MEASURING it, which is a different and stronger thing.
TEXT_SUFFIXES = (".md", ".markdown", ".txt", ".rst", ".names")

#: THE ONE ANSWER TO "WHAT CAN `read_document` OPEN". `extract()` dispatches on
#: it below, so it cannot drift from what the tool does. Every caller that asks
#: this question must DERIVE from it rather than restate it — `acquire`,
#: `affordances`, `agent_loop` and the two API routes already do.
SUPPORTED_SUFFIXES = EXTRACTED_SUFFIXES + TEXT_SUFFIXES

#: Page methods. Deliberately explicit strings, not a bool, because "how did this
#: text get here" has four answers and downstream weighs them differently.
TEXT_LAYER = "text-layer"
OCR = "ocr"
BLANK = "blank"
UNREAD = "unread"


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------
@dataclass
class Table:
    """A grid found in the document. `rows` are ready to be a dataset."""

    page: int
    method: str
    header: list[str]
    rows: list[dict[str, str]]
    confidence: float
    #: The caption rows that sat above or below the grid, if any. Kept because
    #: "Table 3: OTC foreign exchange turnover by currency" is what the columns
    #: MEAN, and a dataset of bare numbers without it is much less useful.
    title: str = ""
    #: True when the grid could not be read cleanly — a header we had to invent,
    #: rows of differing width, mostly-empty cells. An ambiguous table is still
    #: reported (the user may want to look at it) but is NOT written out as a
    #: dataset, because a confidently wrong grid is worse than no grid.
    ambiguous: bool = False
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "method": self.method,
            "header": self.header,
            "rowCount": len(self.rows),
            "rows": self.rows,
            "confidence": self.confidence,
            "ambiguous": self.ambiguous,
            "title": self.title,
            "note": self.note,
        }


@dataclass
class Page:
    """One page, and — the point of this whole module — how it was read."""

    number: int
    method: str
    text: str = ""
    confidence: float = 0.0
    note: str = ""

    @property
    def charCount(self) -> int:
        return len(self.text)

    @property
    def lowConfidence(self) -> bool:
        return bool(self.text) and self.confidence < LOW_CONFIDENCE

    def to_dict(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "method": self.method,
            "text": self.text,
            "charCount": self.charCount,
            "confidence": self.confidence,
            "lowConfidence": self.lowConfidence,
            "note": self.note,
        }


@dataclass
class Document:
    """Everything read from one file, plus an honest account of what was not."""

    path: str
    kind: str = ""
    ok: bool = False
    error: str = ""
    pages: list[Page] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    unparsedTables: list[dict[str, Any]] = field(default_factory=list)
    #: Pages the FILE has. `len(pages)` is how many were read; they differ when a
    #: ceiling truncated the work, and the difference is the thing worth saying.
    pageCount: int = 0
    truncated: bool = False
    truncatedReason: str = ""
    #: The project whose data/ directory `to_dataset` should write into, when
    #: extraction was started on a project's behalf.
    projectId: Optional[str] = None
    notes: list[str] = field(default_factory=list)
    #: page number -> character offset in the text file `to_text_file` wrote.
    #: Empty until it has been written. See `to_text_file` for why it exists.
    pageOffsets: dict[int, int] = field(default_factory=dict)

    @property
    def text(self) -> str:
        """Full text, pages separated. Unread pages contribute nothing."""
        return "\n\n".join(p.text for p in self.pages if p.text).strip()

    @property
    def method(self) -> str:
        """How the document as a whole was read: one method, or "mixed"."""
        used = {p.method for p in self.pages if p.method in (TEXT_LAYER, OCR)}
        if not used:
            if any(p.method == UNREAD for p in self.pages):
                return UNREAD
            # NO PAGES AT ALL is not blankness. BLANK is this module's word for
            # "we read it and there is nothing there"; a 0-byte, truncated,
            # encrypted, or mis-named PDF yields no pages because nothing was
            # ever read. Reporting that as `blank` is the silent-blank lie in
            # the one field that names it.
            return BLANK if self.pages else UNREAD
        return used.pop() if len(used) == 1 else "mixed"

    @property
    def confidence(self) -> float:
        """The WEAKEST page that contributed text. A document is only as good as
        its worst read page — averaging would let ten clean pages hide one that
        was guessed at."""
        scored = [p.confidence for p in self.pages if p.text]
        return round(min(scored), 3) if scored else 0.0

    @property
    def methodBreakdown(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for p in self.pages:
            out[p.method] = out.get(p.method, 0) + 1
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "kind": self.kind,
            "ok": self.ok,
            "error": self.error,
            "pageCount": self.pageCount,
            "pagesRead": len(self.pages),
            "method": self.method,
            "methodBreakdown": self.methodBreakdown,
            "confidence": self.confidence,
            "truncated": self.truncated,
            "truncatedReason": self.truncatedReason,
            "charCount": len(self.text),
            "pages": [p.to_dict() for p in self.pages],
            "tables": [t.to_dict() for t in self.tables],
            "unparsedTables": self.unparsedTables,
            "notes": self.notes,
        }


def _failed(path: Path, kind: str, error: str) -> Document:
    """The honest failure. `ok=False` and a reason a person can act on."""
    return Document(path=str(path), kind=kind, ok=False, error=error)


# ---------------------------------------------------------------------------
# OCR — local, offline, no model call
# ---------------------------------------------------------------------------
# The founder's call, made after this module first shipped: "don't make the OCR
# Gemini/LLM dependent, use python libraries." rapidocr-onnxruntime is pure
# wheels (no compiler, no system binary) and ships its PP-OCRv4 ONNX models
# INSIDE the wheel, so OCR works on a fresh box with no API key, no network and
# no first-run download.
#
# This is a strict UPGRADE to honest degradation, not a trade against it. Under
# the old route `ocr_available()` was False whenever no multimodal key was
# configured, so every scanned page in the product came back `unread` — the
# module's whole reason for existing was unreachable on a default install.
#
# What the swap does not change: `unread` is never `blank`, every page carries
# the method that produced it, confidence is per page, the low-confidence note
# and the truncation reasons all stay. `_ocr_image` keeps its exact
# `(payload, reason)` contract and the payload keys the old JSON schema used, so
# `_ocr_page` below did not have to change at all.
#
# One thing got MORE honest: confidence is now measured (the recogniser's
# per-box score, taken at its minimum) rather than a model's self-report. It is
# still clamped to OCR_CONFIDENCE_CEILING, because a recogniser's softmax over
# glyphs is not a claim that the reading is right.

#: Two text boxes belong to the same visual line when their vertical centres sit
#: within this fraction of a median box height. Too low splits a table row into
#: several lines; too high merges the rows of a tight table into one.
LINE_TOLERANCE = 0.6
#: The share of a page's lines that must agree on one cell count before the page
#: is read as a grid. Ragged counts are the signature of prose, and a grid
#: invented out of prose is exactly the confidently-wrong output this module
#: refuses to emit.
GRID_AGREEMENT = 0.5
# The blank/unread measurement.
#
# `blank` is the only claim this module makes about a page's CONTENT rather than
# about our reading of it, so it needs evidence of absence, not absence of
# evidence. It used to be whole-page pixel standard deviation under 3.0, which
# cannot do the job: sparse text is a few percent of the pixels, so it moves a
# global stddev by almost nothing. Measured, a washed-out scan carrying twenty
# legible lines came out at stddev 0.573 — under the limit — and was reported
# `blank` with confidence 0.90 and the sentence "OCR read this page and found no
# content on it". Mutating the limit 3.0 -> 60.0 left all 53 tests green: the
# number had no coverage because no number could have worked.
#
# What replaces it measures INK: the share of pixels that sit far from their own
# LOCAL background. Local matters twice — a scanner's illumination gradient is
# not ink (a global measure calls that page busy), and 4 levels of contrast IS
# ink when the paper around it is uniform (a global measure calls that page
# empty). Measured on the eleven fixtures in tests/test_extract_blank.py, blank
# pages score 0.000-0.043% and the faintest page carrying real text scores
# 1.44%: three orders of magnitude, not a cliff.

#: A mark is a pixel this many 8-bit levels off its own local background. Below
#: two levels is scanner quantisation; a washed-out scan's text sits at four.
INK_LEVELS = 2.0
#: Box-blur radius that estimates local background. Wide enough that a line of
#: text is not its own background, narrow enough to follow an uneven scan.
INK_BACKGROUND_RADIUS = 12
#: Longest side the measurement runs at. Full page resolution costs 4x for an
#: answer that does not change.
INK_MAX_PIXELS = 1000
#: Marked share below which the page has no ink on it. Set ~30x under the
#: faintest real page measured, so every error lands on "we could not tell"
#: rather than "there is nothing there".
BLANK_INK_SHARE = 0.0005
#: Robust residual scale above which the page is not smooth enough to be called
#: blank whatever its coverage. A page of pure sensor noise has almost no pixel
#: far from its LOCAL background — coverage alone calls it empty — and a page
#: that is all noise is a page we could not read, not a page with nothing on it.
BLANK_MAX_NOISE = 6.0

_ENGINE: Any = None


def _engine() -> Any:
    """The OCR engine, built once per process.

    Construction costs about a second (three ONNX sessions); a forty-page scan
    must pay that once, not forty times.
    """
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _ENGINE = RapidOCR()
    return _ENGINE


def ocr_available() -> tuple[bool, str]:
    """Can a page actually be OCR'd right now? Returns (available, reason).

    Asked BEFORE the loop so a fifty-page scan does not make fifty doomed
    attempts, and so the reason lands in the document notes once rather than on
    every page. Now an import probe: no key, no provider, no network involved.
    """
    try:
        import rapidocr_onnxruntime  # noqa: F401
    except Exception as e:
        return False, f"the OCR engine is not installed ({e})"
    return True, "rapidocr-onnxruntime (PP-OCRv4, local, CPU)"


def _cluster_lines(result: Any) -> tuple[list[list[str]], list[float]]:
    """Group recognised boxes into visual lines, each ordered left to right.

    Returns (lines of cell text, every box's confidence).

    The old route asked a model to emit the table and had to trust the answer.
    The recogniser returns each box's four corners, so the same structure is
    available as geometry — which can be checked rather than believed. A box's
    horizontal neighbours on the same line are the row; where several lines
    agree on how many neighbours there are, that agreement is the grid.
    """
    items: list[tuple[float, float, float, str, float]] = []
    for entry in result or []:
        try:
            # `str(None)` is the word "None", which would enter the page as
            # text. Not `or ""`: the string "0" is falsy and is a real cell.
            box, score = entry[0], float(entry[2])
            text = "" if entry[1] is None else str(entry[1])
            ys = [float(p[1]) for p in box]
            xs = [float(p[0]) for p in box]
        except (IndexError, TypeError, ValueError):  # pragma: no cover - defensive
            continue
        text = " ".join(text.split())
        if not text:
            continue
        items.append((sum(ys) / len(ys), min(xs), max(ys) - min(ys), text, score))
    if not items:
        return [], []

    items.sort(key=lambda i: (i[0], i[1]))
    heights = sorted(i[2] for i in items)
    tol = max(1.0, heights[len(heights) // 2] * LINE_TOLERANCE)
    groups: list[list[tuple[float, float, float, str, float]]] = [[items[0]]]
    for it in items[1:]:
        anchor = sum(g[0] for g in groups[-1]) / len(groups[-1])
        if abs(it[0] - anchor) <= tol:
            groups[-1].append(it)
        else:
            groups.append([it])
    lines = [[c[3] for c in sorted(g, key=lambda c: c[1])] for g in groups]
    return lines, [i[4] for i in items]


def _grid_from_lines(lines: list[list[str]]) -> list[list[str]]:
    """The lines as a grid, or [] when they are not one.

    A page of prose splits into lines of wildly differing cell counts; a table
    does not. Requiring most of the page's lines to agree on ONE count is the
    evidence that there are columns here at all. Below that, no table is
    reported — the text is still returned in full, so nothing is lost, and a
    grid nobody could see is not asserted.

    Caption rows, the header row and ragged rows are NOT handled here on
    purpose: `_table_from_grid` already does all three, identically for a text
    layer, a DOCX and OCR, and having one place decide "is this really a table"
    is why an OCR'd grid and a pdfplumber grid come out flagged the same way.
    """
    widths = [len(line) for line in lines]
    multi = [w for w in widths if w >= 2]
    if len(multi) < 2:
        return []
    modal = max(set(multi), key=multi.count)
    if widths.count(modal) < GRID_AGREEMENT * len(widths):
        return []
    # A one-cell line is a spanning row — the table's caption, a footnote, a
    # stamped page number. Widening it lets `_strip_captions` recognise and lift
    # it out; left one cell wide it becomes the header and every real column
    # name turns into "column_2".
    #
    # Lines of 2..modal-1 cells are NOT padded. A row genuinely missing a cell
    # has no evidence saying WHICH cell is missing, so padding it would place
    # its values under the wrong column names — and silently, because the width
    # check downstream would then see a tidy rectangle. Left ragged, that check
    # fires and the table is flagged ambiguous, which is the true answer.
    return [
        line + [""] * (modal - 1) if len(line) == 1 and modal > 1 else line
        for line in lines
    ]


def _ink_stats(image_bytes: bytes) -> Optional[tuple[float, float]]:
    """(marked share, residual scale) for one page, or None if unmeasurable.

    `marked share` is the fraction of pixels more than `INK_LEVELS` off their
    own local background — ink, a rule, a stamp, a chart line, a fold shadow.
    `residual scale` is the robust spread of that same residual: how far a
    typical pixel is from its neighbourhood, which is small for paper and large
    for noise.

    Both come out of one pass so the caller needs no second decode.
    """
    try:
        import numpy as np
        from PIL import Image, ImageFilter

        with Image.open(io.BytesIO(image_bytes)) as im:
            grey = im.convert("L")
            longest = max(grey.size)
            if longest > INK_MAX_PIXELS:
                scale = INK_MAX_PIXELS / longest
                grey = grey.resize(
                    (max(1, int(grey.width * scale)), max(1, int(grey.height * scale))),
                    Image.BILINEAR,
                )
            page = np.asarray(grey, dtype=np.float32)
            background = np.asarray(
                grey.filter(ImageFilter.BoxBlur(INK_BACKGROUND_RADIUS)), dtype=np.float32
            )
    except Exception:  # pragma: no cover - unreadable image / missing decoder
        return None
    residual = np.abs(page - background)
    # Median absolute residual -> a standard-deviation-like scale that a few
    # percent of ink cannot drag, which is exactly what the old global stddev
    # could not give us.
    spread = float(np.median(residual)) * 1.4826
    marked = residual > max(3.0 * spread, INK_LEVELS)
    return float(marked.mean()), spread


def _has_no_ink(image_bytes: bytes) -> bool:
    """True only when the page is measurably EMPTY — the blank evidence.

    Two conditions, and both are required. Almost no marked pixels says there is
    nothing on the page; a small residual spread says the page is smooth enough
    for that first number to mean anything. A page of pure noise satisfies the
    first on its own (no pixel is far from its LOCAL background when every pixel
    is random) and must not be called empty.

    Unmeasurable returns False: we do not get to claim a page is blank on the
    strength of an image we could not open.
    """
    stats = _ink_stats(image_bytes)
    if stats is None:
        return False
    share, spread = stats
    return share < BLANK_INK_SHARE and spread <= BLANK_MAX_NOISE


def _ocr_image(image_bytes: bytes, mime: str, hint: str) -> tuple[dict[str, Any], str]:
    """OCR one image. Returns (payload, reason). Empty payload means no read.

    `payload` keys are the ones `_ocr_page` reads: blank, confidence, text,
    tableHeader/tableRows (passed through as one grid in `tableRows`) and
    tableNote. On any failure the payload is empty and the reason says what
    happened — this function never returns a fabricated transcription, and never
    returns "" as if the page were blank.

    `mime` and `hint` are unused now that the engine reads bytes directly and
    there is no prompt to write; they stay in the signature because the call
    sites and their tests are about page routing, not about OCR internals.
    """
    try:
        engine = _engine()
    except Exception as e:
        return {}, f"the OCR engine could not be loaded ({e})"
    try:
        result, _elapsed = engine(image_bytes)
    except Exception as e:
        return {}, f"the OCR engine failed on this image ({e})"

    lines, scores = _cluster_lines(result)
    if not lines:
        # A box the DETECTOR drew whose text the recogniser returned empty is
        # still the engine saying "there is something here"; `_cluster_lines`
        # drops it, so ask the raw result. No boxes at all is the only reading
        # consistent with an empty page, and even then the ink has to agree.
        if not (result or []) and _has_no_ink(image_bytes):
            return {"blank": True, "confidence": OCR_CONFIDENCE_CEILING, "text": ""}, ""
        # Ink but no text: a chart, a photograph, a scan too degraded to read.
        # NOT blank — we established there is something there and did not read it.
        return {}, (
            "the OCR engine found no text on it, and the image is not empty, so "
            "its content is unknown rather than absent"
        )

    # The WEAKEST box, not the average: one misread figure is the failure that
    # matters, and an average lets thirty clean boxes hide it.
    confidence = min(scores) if scores else 0.0
    grid = _grid_from_lines(lines)
    return {
        "blank": False,
        "confidence": confidence,
        "text": "\n".join("\t".join(line) for line in lines),
        "tableRows": grid,
        "tableNote": "",
    }, ""


def _ocr_page(image_bytes: bytes, mime: str, number: int, hint: str) -> tuple[Page, Optional[Table]]:
    """Turn one rasterised page into a Page (+ Table if the model saw a grid)."""
    payload, reason = _ocr_image(image_bytes, mime, hint)
    if not payload:
        return Page(
            number=number,
            method=UNREAD,
            text="",
            confidence=0.0,
            # NOT "blank". We do not know what is on this page.
            note=f"has no text layer and could not be OCR'd: {reason}",
        ), None

    text = str(payload.get("text") or "").strip()
    # The engine's measured number, clamped. Never trusted above the ceiling,
    # and a missing/garbage value falls to the ceiling rather than to 1.0.
    try:
        raw_conf = float(payload.get("confidence", OCR_CONFIDENCE_CEILING))
    except (TypeError, ValueError):
        raw_conf = OCR_CONFIDENCE_CEILING
    confidence = round(max(0.0, min(OCR_CONFIDENCE_CEILING, raw_conf)), 3)

    if payload.get("blank") and not text:
        return Page(
            number=number,
            method=BLANK,
            text="",
            confidence=confidence,
            note="OCR read this page and found no content on it",
        ), None
    if not text:
        # It did not claim blank and produced nothing: that is a failed read, and
        # calling it blank would assert something we were not told.
        return Page(
            number=number, method=UNREAD, text="", confidence=0.0,
            note="OCR returned no text and did not report the page as blank",
        ), None

    note = ""
    if confidence < LOW_CONFIDENCE:
        note = (
            f"LOW CONFIDENCE OCR ({confidence:.2f}) — treat every figure on this "
            "page as unverified"
        )
    page = Page(number=number, method=OCR, text=text, confidence=confidence, note=note)

    table = _table_from_grid(
        header=[str(h) for h in (payload.get("tableHeader") or [])],
        body=[[str(c) for c in row] for row in (payload.get("tableRows") or []) if isinstance(row, list)],
        page=number,
        method=OCR,
        confidence=confidence,
        note=str(payload.get("tableNote") or ""),
    )
    return page, table


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
def _clean(cell: Any) -> str:
    """Cells arrive with embedded newlines from wrapped PDF text."""
    return " ".join(str(cell or "").split())


def _strip_captions(grid: list[list[str]]) -> tuple[list[list[str]], str]:
    """Drop the caption and footnote rows that bracket a published table.

    Every real statistics table found in testing looks like this:

        ['OTC foreign exchange turnover by instrument', '', '', '', '', '']
        ['Instrument', '2010', '2013', '2016', '2019', '2022']      <- the header
        ['Spot transactions', '1,489', '2,047', ...]
        ['1 Adjusted for local and cross-border ...', '', '', '', '', '']

    A table detector returns all four rows, so the caption becomes the header and
    every real column name becomes "column_2". That made every genuine BIS,
    Census and Federal Reserve table come out ambiguous and therefore unusable —
    the exact publishers this module was written for.

    A caption row is one with at most one filled cell, sitting outside the block
    of rows that have two or more. Requiring an anchor row means a table that is
    sparse THROUGHOUT is left alone and stays flagged ambiguous, which is right:
    there we have no evidence about where the grid starts.
    """
    if not grid or len(grid[0]) < 3:
        return grid, ""
    dense = [i for i, row in enumerate(grid) if sum(1 for c in row if c) >= 2]
    # TWO dense rows, not one. With a single dense row there is no grid block to
    # anchor on, and the rule would eat the body of a table whose header is full
    # and whose rows are sparse — turning a table we should have flagged as
    # ambiguous into no table at all, which is a worse answer than a flagged one.
    if len(dense) < 2:
        return grid, ""
    first, last = dense[0], dense[-1]
    caption = " ".join(c for row in grid[:first] + grid[last + 1:] for c in row if c)
    return grid[first:last + 1], caption.strip()


def _unstack(row: list[str]) -> list[list[str]]:
    """Split one cell-row that is really several rows stacked inside its cells.

    A published table with no ruling lines between its rows is returned by the
    detector as ONE row whose every cell holds the whole column, newline
    separated:

        ['Spot transactions\\nOutright forwards\\nFX swaps', '1,489\\n475\\n1,759', ...]

    Joining those (the naive `_clean`) produces a cell reading "1,489 475 1,759",
    which is a confidently wrong number — precisely the output this module must
    not emit. The BIS triennial survey's headline turnover table is exactly this
    shape.

    Only split when EVERY filled cell in the row has the same line count: then
    the alignment is evidence, not a guess. Mixed counts mean some cell merely
    wrapped, so the lines are joined as before and the row is left alone.
    """
    counts = {len(c.splitlines()) for c in row if c.strip()}
    if len(counts) != 1:
        return [row]
    n = counts.pop()
    if n < 2:
        return [row]
    return [
        [(c.splitlines()[i] if c.strip() else "") for c in row]
        for i in range(n)
    ]


#: Share of a column's filled cells that must read as numbers before the column
#: counts as a measurement column.
NUMERIC_COLUMN_SHARE = 0.5
#: Share of a grid's filled cells that must run to this many words before the
#: grid reads as prose rather than values.
PROSE_WORDS = 3
PROSE_CELL_SHARE = 0.6

#: What a published figure looks like once its presentation is stripped:
#: thousands separators, a currency mark, a trailing per-cent, and the
#: accounting parentheses that mean a negative.
_MONEY_MARKS = "$€£¥₹"


def reads_as_number(cell: Any) -> bool:
    """Does this cell state a figure? Presentation stripped, never guessed.

    `1,489` `(2.4)` `$12.34` `45 %` `1 234,00`-style spacing all read as numbers;
    `Home`, `n/a`, `-` and `2019-2024` do not. Deliberately narrow: this decides
    whether a grid is DATA, and a loose reading here is how a navigation menu
    becomes a dataset.
    """
    text = str(cell if cell is not None else "").strip()
    if not text:
        return False
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()          # accounting negative
    text = text.rstrip("%").strip().lstrip(_MONEY_MARKS).strip()
    text = text.replace(",", "").replace(" ", "").replace(" ", "")
    try:
        float(text)
    except ValueError:
        return False
    return True


def has_numeric_column(body: list[list[str]]) -> bool:
    """True when at least one column of this grid reads as measurements.

    The single predicate that separates a table of values from a page's own
    furniture and from a two-column page layout. A nav menu has no numeric
    column; a paragraph of prose has no numeric column; every statistics table
    this module was written for has at least one.
    """
    if not body:
        return False
    width = max((len(row) for row in body), default=0)
    for c in range(width):
        filled = [row[c] for row in body if c < len(row) and str(row[c]).strip()]
        if not filled:
            continue
        if sum(1 for v in filled if reads_as_number(v)) >= NUMERIC_COLUMN_SHARE * len(filled):
            return True
    return False


def reads_as_prose(grid: list[list[str]]) -> bool:
    """True when this "grid" is a page layout, not a table.

    Two columns of prose satisfy `GRID_AGREEMENT` at 100 % BY CONSTRUCTION — a
    two-column page is the most regular grid a document can produce — so the
    "all prose, no table" branch was unreachable for exactly the documents most
    likely to be prose. Measured: a 1400x900 page of two seven-line prose
    columns came out as a 7x2 dataset with `ambiguous=False` and was attached to
    the project as its data.

    What separates them: sentences. No column of figures, and most cells running
    to several words, is a paragraph that happens to sit in a column.
    """
    filled = [str(c).strip() for row in grid for c in row if str(c).strip()]
    if len(filled) < 4 or has_numeric_column(grid):
        return False
    wordy = sum(1 for c in filled if len(c.split()) >= PROSE_WORDS)
    return wordy >= PROSE_CELL_SHARE * len(filled)


def _table_from_grid(
    *,
    header: list[str],
    body: list[list[str]],
    page: int,
    method: str,
    confidence: float,
    note: str = "",
) -> Optional[Table]:
    """Build a Table, or return None when the grid is not one.

    The judgement calls all live here, and all of them err towards saying "this
    is ambiguous" rather than producing a tidy grid that is wrong. A wrong grid
    becomes a dataset, and a dataset is treated downstream as measurement.
    """
    # Newlines are load-bearing until _unstack has had a look at them, so the
    # grid is only normalised to strings here, not collapsed.
    grid = [["" if c is None else str(c) for c in row] for row in [list(header), *body]]
    grid = [row for row in grid if any(c.strip() for c in row)]
    grid, title = _strip_captions([[c.strip() for c in row] for row in grid])
    if len(grid) < 2:
        return None
    header = [_clean(h) for h in grid[0]]
    body: list[list[str]] = []
    merged: list[int] = []
    for row in grid[1:]:
        split = _unstack(row)
        if len(split) == 1 and any(len(c.splitlines()) > 1 for c in row):
            # Stacked lines that did NOT align, so they were joined into one
            # cell. That cell now reads like a single value and is not one.
            merged.append(len(body) + 1)
        body.extend([_clean(c) for c in r] for r in split)
    body = [row for row in body if any(row)]
    if len(header) < 2 or len(body) < 1:
        return None
    if reads_as_prose([header, *body]):
        # Not a table. The text is still returned in full on the page, so
        # nothing is lost — and a CSV of paragraphs would be manufactured data.
        return None

    ambiguous = bool(note)
    notes = [note] if note else []
    if title:
        notes.append(f"caption/footnote rows outside the grid: {title[:160]}")
    if merged:
        notes.append(
            f"row(s) {merged[:5]} held several stacked lines per cell that did "
            "not line up; those cells are joined text, not single values"
        )

    # An empty or duplicated header cell means the column has no name we can put
    # in a CSV. We invent one — and say that we did, because a column called
    # "column_3" in an output that claims to come from a document is a fact about
    # our parsing, not about the document.
    seen: dict[str, int] = {}
    named: list[str] = []
    invented = 0
    for i, h in enumerate(header):
        name = h or ""
        if not name:
            name = f"column_{i + 1}"
            invented += 1
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
            invented += 1
        else:
            seen[name] = 1
        named.append(name)
    if invented:
        ambiguous = ambiguous or invented > len(named) // 2
        notes.append(f"{invented} column name(s) were not readable and were generated")

    widths = {len(row) for row in body}
    if widths - {len(named)}:
        # Ragged rows: a merged cell, a wrapped line read as its own row, or a
        # column boundary in the wrong place. Pad rather than drop data, and flag
        # it — the caller decides whether it is usable.
        ambiguous = True
        notes.append(
            f"rows are not all {len(named)} cells wide "
            f"(widths seen: {sorted(widths)}); short rows were padded"
        )

    rows: list[dict[str, str]] = []
    filled = 0
    for raw in body:
        padded = (list(raw) + [""] * len(named))[: len(named)]
        filled += sum(1 for c in padded if c)
        rows.append(dict(zip(named, padded)))

    # `<= `, not `<`: a two-column table whose value column is 100% empty scores
    # EXACTLY 0.500 and was therefore not flagged — and two columns is the
    # commonest table shape there is. That hole is what let an unevaluated
    # formula sheet through as `ambiguous=False, confidence 0.99`.
    if rows and filled / (len(rows) * len(named)) <= 0.5:
        # More than half the grid empty is the signature of column boundaries
        # landing between the text rather than a genuinely sparse table.
        ambiguous = True
        notes.append("over half the cells are empty; the column boundaries look wrong")

    return Table(
        page=page,
        method=method,
        header=named,
        rows=rows,
        confidence=round(confidence * (0.7 if ambiguous else 1.0), 3),
        ambiguous=ambiguous,
        title=title,
        note="; ".join(notes),
    )


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _page_is_empty(page: Any) -> bool:
    """No characters, no images and no vector marks: the page really is blank.

    Checked deterministically so a blank page never costs an OCR call, and — more
    importantly — so "blank" is something we established rather than something we
    concluded from an empty string.
    """
    return not (page.chars or page.images or page.lines or page.rects or page.curves)


def _rasterise(page: Any) -> Optional[bytes]:
    """Render one PDF page to PNG bytes for OCR, scaled to the OCR ceiling."""
    try:
        img = page.to_image(resolution=150).original
    except Exception as e:
        logger.info("Could not rasterise page %s: %s", page.page_number, e)
        return None
    longest = max(img.size)
    if longest > OCR_MAX_PIXELS:
        scale = OCR_MAX_PIXELS / longest
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _pdf_reading_order(page: Any) -> str:
    """Read clear two-column body text column-first, without splitting a wide title.

    A page with a central stream of words may be a table or ordinary prose;
    leave it in the PDF's original order rather than guessing a layout.
    """
    width = float(page.width)
    height = float(page.height)
    midpoint = width / 2
    words = [word for word in page.extract_words(x_tolerance_ratio=TEXT_X_TOLERANCE_RATIO)
             if height * 0.12 < float(word["top"]) < height * 0.90]
    if len(words) < 30:
        return (page.extract_text(x_tolerance_ratio=TEXT_X_TOLERANCE_RATIO) or "").strip()
    left = sum(float(word["x1"]) < midpoint - width * 0.03 for word in words)
    right = sum(float(word["x0"]) > midpoint + width * 0.03 for word in words)
    gutter = sum(float(word["x0"]) < midpoint + width * 0.01
                 and float(word["x1"]) > midpoint - width * 0.01 for word in words)
    if min(left, right) < len(words) * 0.15 or gutter > len(words) * 0.04:
        return (page.extract_text(x_tolerance_ratio=TEXT_X_TOLERANCE_RATIO) or "").strip()

    heading_words = [word for word in page.extract_words(
        x_tolerance_ratio=TEXT_X_TOLERANCE_RATIO)
        if float(word["top"]) < height * 0.18
        and float(word["x0"]) < midpoint < float(word["x1"])]
    body_top = max((float(word["bottom"]) for word in heading_words), default=0.0)
    parts = []
    regions = ([(0, 0, width, body_top)] if body_top else []) + [
        (0, body_top, midpoint, height),
        (midpoint, body_top, width, height),
    ]
    for region in regions:
        if region[3] <= region[1]:
            continue
        part = (page.crop(region).extract_text(
            x_tolerance_ratio=TEXT_X_TOLERANCE_RATIO) or "").strip()
        if part:
            parts.append(part)
    return "\n\n".join(parts)


def _extract_pdf(path: Path, doc: Document, deadline: float) -> Document:
    try:
        import pdfplumber
    except ImportError:
        return _failed(path, "pdf", "pdfplumber is not installed, so PDFs cannot be read.")

    try:
        pdf = pdfplumber.open(str(path))
    except Exception as e:
        # A password-protected or corrupt PDF: a real, reportable outcome, not a
        # document with no content in it.
        return _failed(path, "pdf", f"That PDF could not be opened: {e}")

    ocr_ok, ocr_reason = (False, "not needed")
    ocr_checked = False
    ocr_used = 0

    with pdf:
        doc.pageCount = len(pdf.pages)
        if doc.pageCount > MAX_PAGES:
            doc.truncated = True
            doc.truncatedReason = (
                f"the PDF has {doc.pageCount} pages; only the first {MAX_PAGES} were read"
            )

        for page in pdf.pages[:MAX_PAGES]:
            n = page.page_number
            if time.monotonic() > deadline:
                doc.truncated = True
                doc.truncatedReason = (
                    f"stopped after page {n - 1} of {doc.pageCount}: the "
                    f"{MAX_TOTAL_SEC:.0f}s ceiling for one document was reached"
                )
                break
            started = time.monotonic()

            try:
                text = _pdf_reading_order(page)
            except Exception as e:  # pragma: no cover - malformed page
                doc.pages.append(Page(n, UNREAD, note=f"the page could not be parsed: {e}"))
                continue

            # --- 1. text layer ---------------------------------------------
            if len(text) >= MIN_TEXT_CHARS:
                doc.pages.append(Page(n, TEXT_LAYER, text, TEXT_LAYER_CONFIDENCE))
                try:
                    for grid in page.extract_tables():
                        if not grid:
                            continue
                        t = _table_from_grid(
                            header=grid[0], body=grid[1:], page=n,
                            method=TEXT_LAYER, confidence=TEXT_LAYER_CONFIDENCE,
                        )
                        if t:
                            doc.tables.append(t)
                except Exception as e:  # pragma: no cover
                    doc.notes.append(f"table detection failed on page {n}: {e}")
                if not any(table.page == n for table in doc.tables):
                    for match in re.finditer(
                        r"(?im)^\s*(table\s+(?:\d+|[IVX]+)\s*[:.\-]\s*[^\n]{0,160})",
                        text,
                    ):
                        doc.unparsedTables.append({
                            "page": n, "caption": match.group(1).strip(),
                            "reason": "caption visible, but no reliable grid was extracted",
                        })
                _record_slow(doc, n, started)
                continue

            # --- 2. genuinely empty ----------------------------------------
            if _page_is_empty(page):
                doc.pages.append(Page(
                    n, BLANK, confidence=TEXT_LAYER_CONFIDENCE,
                    note="no text, no image and no vector marks on this page",
                ))
                continue

            # --- 3. no usable text layer: this is the scanned case ----------
            if not ocr_checked:
                ocr_ok, ocr_reason = ocr_available()
                ocr_checked = True
                doc.notes.append(
                    f"OCR route: {ocr_reason}" if ocr_ok else f"OCR unavailable: {ocr_reason}"
                )
            stub = f" (its text layer holds only {len(text)} characters)" if text else ""
            if not ocr_ok:
                doc.pages.append(Page(
                    n, UNREAD, confidence=0.0,
                    note=f"no usable text layer{stub}, and OCR is unavailable: {ocr_reason}",
                ))
                continue
            if ocr_used >= MAX_OCR_PAGES:
                doc.truncated = True
                doc.truncatedReason = (
                    f"only the first {MAX_OCR_PAGES} pages needing OCR were read"
                )
                doc.pages.append(Page(
                    n, UNREAD, confidence=0.0,
                    note=f"needs OCR, but the {MAX_OCR_PAGES}-page OCR ceiling was reached",
                ))
                continue

            raster = _rasterise(page)
            if raster is None:
                doc.pages.append(Page(
                    n, UNREAD, confidence=0.0,
                    note="no usable text layer, and the page could not be rendered for OCR",
                ))
                continue
            ocr_used += 1
            p, table = _ocr_page(raster, "image/png", n, f"Page {n} of {path.name}.")
            if stub and p.text:
                p.note = (p.note + "; " if p.note else "") + (
                    f"the page's own text layer held only {len(text)} characters, "
                    "so this was read by OCR"
                )
            doc.pages.append(p)
            if table:
                doc.tables.append(table)
            _record_slow(doc, n, started)

    doc.ok = True
    return doc


def _record_slow(doc: Document, number: int, started: float) -> None:
    """Note a page that blew the per-page ceiling. Recorded, not enforced —
    neither pdfminer nor an HTTP call to a model can be interrupted from here,
    and a ceiling you cannot enforce should be reported honestly as a
    measurement rather than pretended to be a limit."""
    took = time.monotonic() - started
    if took > MAX_PAGE_SEC:
        doc.notes.append(f"page {number} took {took:.0f}s (ceiling is {MAX_PAGE_SEC:.0f}s)")


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------
def _extract_image(path: Path, doc: Document) -> Document:
    """A photograph or a scan. There is no text layer; OCR is the only route."""
    doc.pageCount = 1
    ok, reason = ocr_available()
    if not ok:
        doc.pages.append(Page(
            1, UNREAD, confidence=0.0,
            note=f"an image has no text layer, and OCR is unavailable: {reason}",
        ))
        doc.notes.append(f"OCR unavailable: {reason}")
        doc.ok = True
        return doc
    doc.notes.append(f"OCR route: {reason}")

    try:
        from PIL import Image

        img = Image.open(path)
        img.load()
    except Exception as e:
        return _failed(path, "image", f"That image could not be opened: {e}")

    longest = max(img.size)
    if longest > OCR_MAX_PIXELS:
        scale = OCR_MAX_PIXELS / longest
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
    buf = io.BytesIO()
    # Normalised to PNG: TIFF and WEBP are not universally accepted by provider
    # image endpoints, and a re-encode is cheaper than a per-provider format map.
    img.convert("RGB").save(buf, "PNG", optimize=True)

    page, table = _ocr_page(buf.getvalue(), "image/png", 1, f"The image file {path.name}.")
    doc.pages.append(page)
    if table:
        doc.tables.append(table)
    doc.ok = True
    return doc


# ---------------------------------------------------------------------------
# DOCX / XLSX — text layer by definition, no OCR route
# ---------------------------------------------------------------------------
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _extract_docx(path: Path, doc: Document) -> Document:
    """Read a .docx with the stdlib. It is a zip of XML; no dependency needed."""
    import xml.etree.ElementTree as ET
    import zipfile

    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        return _failed(path, "docx", f"That .docx could not be read: {e}")

    def cell_text(node: Any) -> str:
        return "".join(t.text or "" for t in node.iter(f"{_W}t")).strip()

    body = root.find(f"{_W}body")
    blocks: list[str] = []
    for child in list(body) if body is not None else []:
        if child.tag == f"{_W}p":
            line = cell_text(child)
            if line:
                blocks.append(line)
        elif child.tag == f"{_W}tbl":
            grid = [
                [cell_text(tc) for tc in tr.findall(f"{_W}tc")]
                for tr in child.findall(f"{_W}tr")
            ]
            grid = [r for r in grid if any(r)]
            if len(grid) >= 2:
                t = _table_from_grid(
                    header=grid[0], body=grid[1:], page=1,
                    method=TEXT_LAYER, confidence=TEXT_LAYER_CONFIDENCE,
                )
                if t:
                    doc.tables.append(t)
                blocks.extend(" | ".join(r) for r in grid)

    doc.pageCount = 1
    text = "\n".join(blocks).strip()
    # A .docx has no page boundaries until it is laid out, so it is one page here
    # and `pageCount` says 1 rather than guessing at a printed page count.
    doc.pages.append(
        Page(1, TEXT_LAYER, text, TEXT_LAYER_CONFIDENCE) if text
        else Page(1, BLANK, confidence=TEXT_LAYER_CONFIDENCE, note="the document body is empty")
    )
    doc.notes.append("a .docx carries real text; no OCR was needed or attempted")
    doc.ok = True
    return doc


def _extract_xlsx(path: Path, doc: Document) -> Document:
    """Read a workbook. Each sheet is one 'page' and one candidate table."""
    try:
        import openpyxl
    except ImportError:
        return _failed(path, "xlsx", "openpyxl is not installed, so .xlsx cannot be read.")
    try:
        # data_only: formulas are not evaluated here, so the cached value is the
        # only honest thing to read. A sheet saved without cached values yields
        # None, which shows up as an empty cell rather than as "=SUM(A1:A9)".
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        return _failed(path, "xlsx", f"That workbook could not be opened: {e}")

    try:
        doc.pageCount = len(wb.worksheets)
        for i, ws in enumerate(wb.worksheets[:MAX_PAGES], start=1):
            grid = [
                ["" if c is None else str(c) for c in row]
                for row in ws.iter_rows(max_row=5000, values_only=True)
            ]
            grid = [r for r in grid if any(r)]
            if not grid:
                doc.pages.append(Page(
                    i, BLANK, confidence=TEXT_LAYER_CONFIDENCE,
                    note=f"sheet {ws.title!r} is empty",
                ))
                continue
            doc.pages.append(Page(
                i, TEXT_LAYER,
                f"[sheet: {ws.title}]\n" + "\n".join(" | ".join(r) for r in grid[:200]),
                TEXT_LAYER_CONFIDENCE,
            ))
            if len(grid) >= 2:
                t = _table_from_grid(
                    header=grid[0], body=grid[1:], page=i,
                    method=TEXT_LAYER, confidence=TEXT_LAYER_CONFIDENCE,
                )
                if t:
                    doc.tables.append(t)
    finally:
        # read_only=True holds the zip open; not closing it leaks a file handle
        # and, on Windows, keeps the workbook locked against the caller.
        wb.close()

    if doc.pageCount > MAX_PAGES:
        doc.truncated = True
        doc.truncatedReason = f"the workbook has {doc.pageCount} sheets; the first {MAX_PAGES} were read"
    doc.notes.append("a workbook carries real values; no OCR was needed or attempted")
    doc.ok = True
    return doc


# ---------------------------------------------------------------------------
# Plain text — the identity function, held to the same contract
# ---------------------------------------------------------------------------
#: Above this share of U+FFFD the decode did not recover a document, it
#: produced mojibake. Transcribing that at text-layer confidence would be the
#: silent-blank lie in a new costume: a file full of replacement characters
#: reported as 0.99-confidence text. 2% tolerates a stray smart quote in a
#: file that is otherwise fine and refuses a mis-named binary.
MAX_REPLACEMENT_RATIO = 0.02


def _extract_text(path: Path, doc: Document) -> Document:
    """Read a document that is already text. No parser, no OCR, no guessing.

    THE CONTRACT IS NOT OPTIONAL, which is the only reason this function is
    longer than one line. `method` must not be `unread` on a successful read —
    downstream weighs `unread`, `blank`, `ocr` and `text-layer` differently and
    a successful read reporting `unread` would be read as "its content is
    unknown". `pageCount`, `pagesRead` and `confidence` all have to mean here
    what they mean for a PDF.

    ONE PAGE, and it is not a guess. A plain-text file has no page boundaries
    until something lays it out — the same thing `_extract_docx` says about a
    `.docx` and for the same reason. Inventing a page every N characters would
    put a page number on a figure that the file does not have, and per-page
    confidence is how a reader weighs a figure.

    TEXT-LAYER CONFIDENCE, at the module's own constant. A text layer states
    its characters rather than guessing them; here there is not even a layout
    between the bytes and the characters. It is NOT 1.0 for the same reason it
    is not 1.0 for a PDF: the constant is the module's word for "read, not
    recognised", and a second number would be a second definition of it.
    """
    try:
        raw = path.read_bytes()
    except OSError as e:
        return _failed(path, doc.kind, f"That file could not be read: {e}")

    # NEWLINES NORMALISED, because every other reader in this module produces
    # "\n"-joined text and a caller counting characters or slicing a preview
    # must not get a different answer for the same document written on a
    # different machine. A stray "\r" also renders as a blank line in the
    # summary block.
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    # NUL bytes are the one thing no text document has. A decode with
    # errors="replace" turns a JPEG into 30,000 characters of nonsense and
    # reports no error at all, so the check has to be on the RESULT.
    bad = text.count("�") + text.count("\x00")
    if bad and bad > MAX_REPLACEMENT_RATIO * max(len(text), 1):
        return _failed(path, doc.kind, (
            f"That file is named {path.suffix} but does not decode as text "
            f"({bad:,} of {len(text):,} characters could not be read). If it is "
            "a document in another format, give it that extension."
        ))

    doc.pageCount = 1
    body = text.strip()
    doc.pages.append(
        Page(1, TEXT_LAYER, body, TEXT_LAYER_CONFIDENCE) if body
        else Page(1, BLANK, confidence=TEXT_LAYER_CONFIDENCE,
                  note="the file has no text in it")
    )
    doc.notes.append(
        "a plain-text document IS its text; nothing was extracted, recognised "
        "or reconstructed, so nothing here can be a transcription error"
    )
    doc.ok = True
    return doc


# ---------------------------------------------------------------------------
# The entry point
# ---------------------------------------------------------------------------
def extract(path: str | Path, *, project_id: Optional[str] = None) -> Document:
    """Read one document. Synchronous and blocking — see the module docstring.

    Never raises: every failure comes back as `ok=False` with a plain `error`,
    the same contract the acquisition layer uses, because this is called on files
    a user or a publisher chose and "it threw" is not a usable answer.

    `project_id` is remembered so :func:`to_dataset` knows which workspace to
    write a recovered table into.
    """
    p = Path(path)
    kind = p.suffix.lower().lstrip(".")
    doc = Document(path=str(p), kind=kind, projectId=project_id)

    if not p.exists() or not p.is_file():
        return _failed(p, kind, "There is no file at that path.")
    suffix = p.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        return _failed(p, kind, (
            f"I can't read {suffix or 'files with no extension'} yet. I read "
            + ", ".join(SUPPORTED_SUFFIXES) + "."
        ))

    size = p.stat().st_size
    if size == 0:
        return _failed(p, kind, "That file is empty (0 bytes).")
    ceiling = MAX_IMAGE_BYTES if suffix in IMAGE_SUFFIXES else MAX_FILE_BYTES
    if size > ceiling:
        return _failed(p, kind, (
            f"That file is {size // (1024 * 1024)} MB, over the "
            f"{ceiling // (1024 * 1024)} MB limit for reading documents."
        ))

    deadline = time.monotonic() + MAX_TOTAL_SEC
    try:
        if suffix in PDF_SUFFIXES:
            return _extract_pdf(p, doc, deadline)
        if suffix in IMAGE_SUFFIXES:
            return _extract_image(p, doc)
        if suffix in DOCX_SUFFIXES:
            return _extract_docx(p, doc)
        if suffix in TEXT_SUFFIXES:
            return _extract_text(p, doc)
        return _extract_xlsx(p, doc)
    except Exception as e:  # pragma: no cover - defensive; the contract is "never raises"
        logger.warning("Extraction failed on %s: %s", p, e, exc_info=True)
        return _failed(p, kind, f"Reading that document failed: {e}")


# ---------------------------------------------------------------------------
# Table -> dataset
# ---------------------------------------------------------------------------
def _mergeable(tables: list[Table]) -> list[list[Table]]:
    """Group tables that share a header. A table split across PDF pages repeats
    its header on each one; treating those as separate datasets loses the thing
    the user actually wanted, which is all the rows."""
    groups: dict[tuple[str, ...], list[Table]] = {}
    for t in tables:
        groups.setdefault(tuple(t.header), []).append(t)
    return list(groups.values())


def to_dataset(document: Document, *, project_id: Optional[str] = None) -> Optional[str]:
    """Write the document's best table to a CSV the profiler can read.

    Returns the path, or None when there is no table worth calling a dataset.
    None is a real answer: a report that is all prose has no rows in it, and
    writing a one-column CSV of paragraph text so that something exists would be
    manufacturing a dataset.

    AMBIGUOUS TABLES ARE NOT WRITTEN. They stay on `document.tables` where a
    person can look at them, but they do not become a file that the rest of the
    harness will treat as measured data.
    """
    clean = [t for t in document.tables if not t.ambiguous and len(t.rows) >= 2]
    if not clean:
        return None

    # Most cells wins — the same least-arbitrary rule the acquisition layer uses
    # for choosing between verified downloads.
    group = max(_mergeable(clean), key=lambda g: sum(len(t.rows) for t in g) * len(g[0].header))
    header = group[0].header
    rows = [r for t in group for r in t.rows]

    pid = project_id or document.projectId
    src = Path(document.path)
    if pid:
        from app.engines import workspace_tools as wt

        out_dir = wt.project_root(pid) / "data"
    else:
        # No project: land beside the source, so a standalone call still produces
        # a file the caller can find without inventing a workspace.
        out_dir = src.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    pages = sorted({t.page for t in group})
    stem = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in src.stem)[:60] or "document"
    target = out_dir / f"{stem}-p{pages[0]}-table.csv"

    with open(target, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header)
        w.writeheader()
        w.writerows(rows)
    logger.info("Wrote %s rows from %s to %s", len(rows), src.name, target)
    return str(target)


def to_text_file(document: Document, *, project_id: Optional[str] = None) -> Optional[str]:
    """Write the document's full text to a file. Returns the path, or None.

    WHY THIS EXISTS. `SUMMARY_TEXT_CHARS` below used to end with the sentence
    "the full text is on the Document if it needs it", and nothing could get at
    it: `read_document` returns a dict, the dict has no text in it, and the
    Document is dropped on the way out. So a 14-page paper read at 0.99
    confidence off a clean text layer reached the agent as 4,800 characters of
    metadata about HOW it had been read, plus a table preview. Measured on
    Gorman et al. 2014: 65,850 characters extracted, 0 delivered, and
    `truncated` reported False the whole time, because from the extractor's side
    nothing WAS truncated. The agent recomputed every statistic in the paper
    correctly and left the "paper claimed" column of its own comparison table
    empty in all 108 rows, because it had never been shown a single claim.

    A FILE, NOT A BIGGER OBSERVATION. `read_file` already pages through a file
    of any size and already tells the agent the exact JSON to emit to continue
    from where it stopped. Returning 65k characters into a 6,000-character
    observation slot would truncate at the same place with none of that
    machinery; writing the text down means a paper is read the way every other
    long file in the workspace is read, and costs the prompt nothing.

    Lands beside the source rather than in `data/`: a paper's prose is not a
    dataset, and a text file sitting in `data/` invites the profiler and the
    dataset-selection logic to treat it as one.
    """
    text = document.text
    if not text:
        # Nothing was read, or every page was blank. An empty file would say
        # "the paper is empty" rather than "there was nothing to write".
        return None

    src = Path(document.path)
    if src.suffix.lower() in TEXT_SUFFIXES:
        # ALREADY A TEXT FILE. Writing `manual-text.txt` beside `manual.md`
        # would copy the bytes for nothing, and it would not be inert: `.txt`
        # is itself a document this reader now opens, so the copy would be
        # listed as a second document beside the original, and reading the
        # copy would write a third. The source IS the full text — which is
        # what `textPath` promises — so it is what gets named. Offset 0 for
        # the single page is exact rather than conventional: there is no page
        # marker, so page 1 begins at character 0.
        document.pageOffsets = {1: 0}
        return str(src)
    pid = project_id or document.projectId
    if pid:
        from app.engines import workspace_tools as wt

        out_dir = wt.project_root(pid)
    else:
        out_dir = src.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    stem = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in src.stem)[:60] or "document"
    target = out_dir / f"{stem}-text.txt"
    # PAGE MARKERS, because a figure's page is how a reader checks it against
    # the PDF, and because the summary states per-page confidence — a claim
    # lifted from page 9 can only be weighed against "page 9 was OCR at 0.55"
    # if the text says which page it came from.
    parts = []
    #: page number -> character offset of that page's marker in the file.
    #: WHY THIS TRAVELS BACK. The text file is read through the agent's
    #: 6,000-character observation window, so a 108,000-character paper is
    #: EIGHTEEN `read_file` steps if it is read front to back -- and a run
    #: gets around thirty steps in total. Measured: a 6-page paper cost
    #: SEVEN sequential reads out of fourteen steps before the run gave up,
    #: having spent half its budget on paging and never reaching the data it
    #: had correctly identified it needed.
    #:
    #: An offset per page turns reading into SEEKING: `read_file(path,
    #: offset=N)` lands on the page the results table is on. These are exact
    #: byte-for-byte positions computed while the file is being written, not
    #: a heuristic about where headings are -- a heading detector over
    #: extracted PDF text produced 36 candidates for a 6-page paper,
    #: including the authors' postal address.
    offsets: dict[int, int] = {}
    written = 0
    for page in document.pages:
        if not page.text:
            continue
        # An OCR page says so IN THE TEXT, at the point of use. The summary
        # states the WEAKEST page's confidence; that is the right headline
        # and the wrong thing to weigh one figure by, because a reader who
        # has paged as far as page 9 no longer has the summary in front of
        # them and cannot tell which kind of page this figure came off.
        mark = f"[page {page.number}]"
        if page.method == OCR:
            mark = (f"[page {page.number} - OCR at {page.confidence:.2f}: "
                    "figures below are TRANSCRIBED, not read from a text layer]")
        block = f"{mark}\n{page.text}"
        # The offset of the MARKER, which is where this page begins. The
        # separator below is added between blocks, so it is counted for
        # every block after the first.
        offsets[page.number] = written + (2 if parts else 0)
        written += len(block) + (2 if parts else 0)
        parts.append(block)
    with open(target, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n\n".join(parts))
    logger.info("Wrote %d chars of %s text to %s", len(text), src.name, target)
    document.pageOffsets = offsets
    return str(target)


# ---------------------------------------------------------------------------
# Context block
# ---------------------------------------------------------------------------
#: Characters of body text in the summary. A PREVIEW, and it says so: the whole
#: text is written to a file by `to_text_file` and named in the summary, because
#: a sentence pointing at an object the caller cannot reach is how this went
#: wrong before.
SUMMARY_TEXT_CHARS = 1200


def summarise_for_context(document: Document) -> str:
    """A compact block describing the document, for an agent's prompt.

    It states how each page was read. That is not padding: if the agent later
    reports "revenue was 5,412 crore", whether that number came from a text layer
    or from OCR at 0.55 confidence is the difference between a fact and a lead,
    and the agent can only carry that distinction forward if it was told.
    """
    src = Path(document.path).name
    if not document.ok:
        return f"DOCUMENT {src}\n  Could not be read: {document.error}"

    lines = [f"DOCUMENT {src} ({document.kind or 'unknown type'})"]
    breakdown = document.methodBreakdown
    read_desc = ", ".join(f"{v} {k}" for k, v in sorted(breakdown.items()))
    lines.append(
        f"  {len(document.pages)} of {document.pageCount} page(s) read — {read_desc}."
    )
    lines.append(
        f"  Overall method: {document.method}; weakest page confidence "
        f"{document.confidence:.2f}."
    )
    if document.method in (OCR, "mixed"):
        lines.append(
            "  Figures from ocr pages are TRANSCRIBED, not read from a text "
            "layer — weigh them as weaker evidence and re-check before "
            "reporting them as measured."
        )
    if document.truncated:
        lines.append(f"  TRUNCATED: {document.truncatedReason}")

    unread = [p for p in document.pages if p.method == UNREAD]
    if unread:
        lines.append(
            f"  {len(unread)} page(s) could NOT be read at all "
            f"({', '.join(str(p.number) for p in unread[:8])}). Their content is "
            "unknown — it is not absent."
        )
    weak = [p for p in document.pages if p.lowConfidence]
    if weak:
        lines.append(
            "  Low-confidence page(s): "
            + ", ".join(f"{p.number} ({p.confidence:.2f})" for p in weak[:8])
        )
    blanks = [p for p in document.pages if p.method == BLANK]
    if blanks:
        lines.append(
            f"  {len(blanks)} page(s) verified blank "
            f"({', '.join(str(p.number) for p in blanks[:8])})."
        )

    if document.tables:
        lines.append(f"  {len(document.tables)} table(s) found:")
        for t in document.tables[:6]:
            flag = " AMBIGUOUS" if t.ambiguous else ""
            lines.append(
                f"    - page {t.page} ({t.method}{flag}): {len(t.rows)} rows x "
                f"{len(t.header)} cols [{', '.join(t.header[:8])}]"
            )
            if t.title:
                lines.append(f"      captioned: {t.title[:160]}")
            if t.note:
                lines.append(f"      note: {t.note}")
        if any(t.ambiguous for t in document.tables):
            lines.append(
                "    An ambiguous table was NOT written out as a dataset; its "
                "grid could not be read cleanly."
            )
    else:
        lines.append("  No machine-readable table grids were extracted.")

    if document.unparsedTables:
        lines.append(
            f"  {len(document.unparsedTables)} table caption(s) have no reliable "
            "grid; their cells are unknown, not absent:"
        )
        for candidate in document.unparsedTables[:6]:
            lines.append(f"    - page {candidate['page']}: {candidate['caption']}")

    for n in document.notes[:5]:
        lines.append(f"  note: {n}")

    body = document.text
    if body:
        lines.append("  TEXT (first "
                     f"{min(len(body), SUMMARY_TEXT_CHARS)} of {len(body)} chars):")
        clipped = body[:SUMMARY_TEXT_CHARS]
        lines.extend("    " + ln for ln in clipped.splitlines() if ln.strip())
        if len(body) > SUMMARY_TEXT_CHARS:
            lines.append("    [...]")
    else:
        lines.append("  No text was recovered from this document.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point for a tool wrapper (the agent loop, the upload route)
# ---------------------------------------------------------------------------
def read_document(path: str | Path, *, project_id: Optional[str] = None) -> dict[str, Any]:
    """Read one document and say, in one dict, what came of it.

    Returns {ok, path, kind, method, confidence, pageCount, pagesRead,
    textPath, textChars, datasetPath, tableCount, summary, error}.

    `textPath` is the file the document's FULL text was written to, and
    `textChars` how much there is of it. Read it with `read_file`, which pages.
    Without this the caller got a description of a document it could not read —
    see `to_text_file` for what that cost. `summary` is
    :func:`summarise_for_context` — the block that carries "page 4 was OCR at
    0.55, treat every figure on it as unverified" into whatever reads this. A
    caller that drops it turns a lead back into a fact.

    `datasetPath` is the CSV of the document's best unambiguous table, or "" —
    empty is a real answer, not a failure. A report that is all prose has no
    rows in it, and writing a one-column CSV of paragraphs so that something
    exists would be manufacturing a dataset.

    BLOCKING. `await asyncio.to_thread(read_document, path, project_id=pid)`.
    """
    doc = extract(path, project_id=project_id)
    # WRITTEN, then named in the return. Extracting the text and dropping it was
    # the whole defect; see `to_text_file`.
    text_path = to_text_file(doc, project_id=project_id) if doc.ok else None
    return {
        "textPath": text_path or "",
        "textChars": len(doc.text),
        "pageOffsets": dict(doc.pageOffsets),
        # Which pages have a table on them. A paper's RESULTS are in its
        # tables, so this plus the offsets above is a direct route to the
        # figures rather than a walk through the prose.
        "tablePages": sorted({t.page for t in doc.tables}),
        "unparsedTablePages": sorted({t["page"] for t in doc.unparsedTables}),
        "unparsedTables": list(doc.unparsedTables),
        "ok": doc.ok,
        "path": doc.path,
        "kind": doc.kind,
        "method": doc.method,
        "methodBreakdown": doc.methodBreakdown,
        "confidence": doc.confidence,
        "pageCount": doc.pageCount,
        "pagesRead": len(doc.pages),
        "truncated": doc.truncated,
        "truncatedReason": doc.truncatedReason,
        "datasetPath": (to_dataset(doc, project_id=project_id) or "") if doc.ok else "",
        "tableCount": len(doc.tables),
        "summary": summarise_for_context(doc),
        "error": doc.error,
    }
