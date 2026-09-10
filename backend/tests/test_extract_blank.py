"""The blank/unread boundary, measured on pages built here.

Why this file exists
--------------------
`BLANK_STDDEV = 3.0` had NO coverage: mutating it to 60.0 left all 53 tests in
`test_extract.py` green, so no number in that constant could have been wrong in
a way the suite noticed. It was wrong. A washed-out scan carrying twenty legible
lines measured stddev 0.573 and came back `method="blank", confidence 0.90,
"OCR read this page and found no content on it"` — the one output
`extract.py`'s own docstring says the module exists to prevent.

So this file pins the MEASUREMENT, not the constant: eleven pages built from
primitives, each asserted on the side of the line it belongs on, plus the
routing assertion that a page with ink never reaches `method="blank"` however
the OCR call came out.

Every fixture is drawn with PIL at test time — no binary assets, and a reader
can see exactly what "a faint stamp" means here.
"""
from __future__ import annotations

import io
import random

import pytest

from app.engines.extract import (
    BLANK,
    OCR,
    UNREAD,
    _has_no_ink,
    _ink_stats,
    _ocr_page,
)

pytest.importorskip("PIL")

W, H = 1240, 1754


def _font(size: int):
    from PIL import ImageFont

    for name in ("arial.ttf", "DejaVuSans.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _png(im) -> bytes:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    return buf.getvalue()


#: Twenty lines of a real statistical table. The point of the fixture is that a
#: human can read them; the question is only whether the page is called empty.
LINES = [
    "Consumer Price Index, All Urban Consumers",
    "Table 3. Annual average indexes, 2019-2024",
    "Series identifier CUUR0000SA0",
    "Year   Index   Percent change",
    "2019   255.657   1.8",
    "2020   258.811   1.2",
    "2021   270.970   4.7",
    "2022   292.655   8.0",
    "2023   304.702   4.1",
    "2024   313.689   3.0",
    "Not seasonally adjusted. Base period 1982-84=100.",
    "Source: Bureau of Labor Statistics, division of prices.",
    "Notes to the table follow on the next page.",
    "1 Indexes are subject to revision for five years.",
    "2 Percent changes are computed from unrounded data.",
    "3 See appendix B for a description of the sample.",
    "Contact: cpi_info@bls.gov, telephone 202-691-7000.",
    "Released January 2025. Next release February 2025.",
    "Page 3 of 12",
    "For the full series see the online database.",
]


def _typed(ink: int, paper: int, jpeg: int = 0) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("L", (W, H), paper)
    draw = ImageDraw.Draw(im)
    font = _font(34)
    for i, line in enumerate(LINES):
        draw.text((90, 120 + i * 62), line, font=font, fill=ink)
    if jpeg:
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=jpeg)
        return buf.getvalue()
    return _png(im)


def _flat(level: int) -> bytes:
    from PIL import Image

    return _png(Image.new("L", (W, H), level))


def _grain(level: int, amount: int, seed: int, step: int = 1) -> bytes:
    from PIL import Image

    rnd = random.Random(seed)
    im = Image.new("L", (W, H), level)
    px = im.load()
    for y in range(0, H, step):
        for x in range(0, W, step):
            px[x, y] = max(0, min(255, level + rnd.randint(-amount, amount)))
    return _png(im)


def _gradient() -> bytes:
    """An empty page under an uneven scanner lamp: 150 in one corner, 255 in the
    other. A GLOBAL measure calls this page busy (stddev 21.4); it has no ink."""
    from PIL import Image

    im = Image.new("L", (W, H))
    px = im.load()
    for y in range(H):
        row = 150 + 52.5 * (y / H)
        for x in range(W):
            px[x, y] = int(row + 52.5 * (x / W))
    return _png(im)


def _handwriting() -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("L", (W, H), 250)
    draw = ImageDraw.Draw(im)
    for x0, y0, x1, y1 in [
        (200, 400, 460, 520), (480, 420, 700, 380), (720, 400, 900, 560),
        (250, 900, 500, 940), (520, 880, 760, 980), (200, 1300, 420, 1250),
    ]:
        draw.line((x0, y0, x1, y1), fill=90, width=5)
    return _png(im)


def _stamp() -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("L", (W, H), 252)
    draw = ImageDraw.Draw(im)
    draw.ellipse((420, 700, 820, 1000), outline=200, width=8)
    draw.ellipse((450, 730, 790, 970), outline=205, width=4)
    return _png(im)


def _chart() -> bytes:
    from PIL import Image, ImageDraw

    rnd = random.Random(3)
    im = Image.new("L", (W, H), 255)
    draw = ImageDraw.Draw(im)
    draw.rectangle((150, 400, 1100, 1300), outline=0, width=3)
    y, prev = 1200, (150, 1200)
    for x in range(150, 1100, 20):
        y = max(450, min(1280, y + rnd.randint(-40, 30)))
        draw.line((prev[0], prev[1], x, y), fill=0, width=4)
        prev = (x, y)
    return _png(im)


def _noise() -> bytes:
    from PIL import Image

    rnd = random.Random(11)
    im = Image.new("L", (W, H), 0)
    px = im.load()
    for y in range(H):
        for x in range(W):
            px[x, y] = rnd.randint(0, 255)
    return _png(im)


def _tick() -> bytes:
    """Near-empty, but a pen tick is on it. Content present, not absent."""
    from PIL import Image, ImageDraw

    im = Image.new("L", (W, H), 253)
    ImageDraw.Draw(im).rectangle((600, 800, 612, 812), fill=40)
    return _png(im)


def _streaks() -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("L", (W, H), 253)
    draw = ImageDraw.Draw(im)
    draw.line((300, 0, 300, H), fill=180, width=2)
    draw.line((980, 0, 980, H), fill=200, width=1)
    return _png(im)


# (name, factory, is_blank). `is_blank` is the answer a person looking at the
# page would give, which is the only standard that matters here.
PAGES = [
    ("flat white", lambda: _flat(255), True),
    ("flat off-white", lambda: _flat(240), True),
    ("paper grain", lambda: _grain(252, 3, 7, step=3), True),
    ("heavy grain", lambda: _grain(240, 12, 9), True),
    ("illumination gradient", _gradient, True),
    ("washed-out scan, 20 lines (246 on 250)", lambda: _typed(246, 250), False),
    ("washed-out scan, 20 lines (240 on 250)", lambda: _typed(240, 250), False),
    ("washed-out scan, JPEG (244 on 250)", lambda: _typed(244, 250, jpeg=60), False),
    ("normal text", lambda: _typed(20, 255), False),
    ("dark scan, light text", lambda: _typed(210, 70), False),
    ("sparse handwriting", _handwriting, False),
    ("faint stamp", _stamp, False),
    ("line chart, no text", _chart, False),
    ("pure noise", _noise, False),
    ("one pen tick", _tick, False),
    ("scanner streaks", _streaks, False),
]


@pytest.mark.parametrize("name,factory,is_blank", PAGES, ids=[p[0] for p in PAGES])
def test_blank_only_when_the_page_is_actually_empty(name, factory, is_blank):
    assert _has_no_ink(factory()) is is_blank, (
        f"{name}: ink measurement disagrees with what is on the page "
        f"(stats={_ink_stats(factory())})"
    )


def test_faint_text_is_three_orders_of_magnitude_off_a_blank_page():
    """The separation the constants are set from, asserted rather than assumed.

    If a future change narrows this, `BLANK_INK_SHARE` stops being a safe
    threshold and this fails before a readable page is called empty.
    """
    from app.engines.extract import BLANK_INK_SHARE

    blank_share, _ = _ink_stats(_grain(252, 3, 7, step=3))
    faint_share, _ = _ink_stats(_typed(246, 250))
    assert blank_share < BLANK_INK_SHARE < faint_share
    assert faint_share > 100 * max(blank_share, 1e-6)


def test_pure_noise_is_refused_on_spread_not_coverage():
    """The second condition, pinned separately.

    Noise has almost no pixel far from its LOCAL background, so its marked share
    alone would clear the blank threshold. Only the spread test keeps a page of
    static from being reported as a page with nothing on it.
    """
    from app.engines.extract import BLANK_INK_SHARE, BLANK_MAX_NOISE

    share, spread = _ink_stats(_noise())
    assert share < BLANK_INK_SHARE, "coverage alone would call pure noise blank"
    assert spread > BLANK_MAX_NOISE
    assert _has_no_ink(_noise()) is False


def test_unmeasurable_image_is_never_blank():
    assert _ink_stats(b"not an image") is None
    assert _has_no_ink(b"not an image") is False


class _Engine:
    def __init__(self, result):
        self.result = result

    def __call__(self, _image_bytes):
        return self.result, 0.0


@pytest.mark.parametrize(
    "name,factory,expected",
    [
        ("flat white", lambda: _flat(255), BLANK),
        ("paper grain", lambda: _grain(252, 3, 7, step=3), BLANK),
        ("washed-out scan, 20 lines", lambda: _typed(246, 250), UNREAD),
        ("sparse handwriting", _handwriting, UNREAD),
        ("faint stamp", _stamp, UNREAD),
        ("line chart", _chart, UNREAD),
        ("pure noise", _noise, UNREAD),
    ],
)
def test_a_page_the_engine_could_not_read_routes_by_ink(monkeypatch, name, factory, expected):
    """The product path: OCR returns nothing, so the ink decides blank vs unread.

    Stubbed to an empty OCR result on purpose — the engine's own reading of a
    faint page is nondeterministic, and the routing rule must hold on the run
    where it reads nothing.
    """
    from app.engines import extract

    monkeypatch.setattr(extract, "_engine", lambda: _Engine([]))
    page, table = _ocr_page(factory(), "image/png", 1, "")
    assert page.method == expected, name
    assert table is None
    if expected is UNREAD:
        assert "blank" not in page.note.lower()


@pytest.mark.parametrize(
    "result",
    [
        [[[[0, 0], [10, 0], [10, 10], [0, 10]], "", 0.9]],
        [[[[0, 0], [10, 0], [10, 10], [0, 10]], "   ", 0.9]],
        [[[[0, 0], [10, 0], [10, 10], [0, 10]], None, 0.9]],
    ],
    ids=["empty text", "whitespace text", "None text"],
)
def test_boxes_with_no_readable_text_are_unread_not_blank(monkeypatch, result):
    """The detector drew a box: something is there, whatever the recogniser said.

    `_cluster_lines` drops these, so without the raw-result check a flat white
    page the detector marked would still come back `blank` — and on a real page
    that is a false claim of absence.
    """
    from app.engines import extract

    monkeypatch.setattr(extract, "_engine", lambda: _Engine(result))
    page, _ = _ocr_page(_flat(255), "image/png", 1, "")
    assert page.method == UNREAD


def test_a_page_the_engine_did_read_is_never_blank(monkeypatch):
    from app.engines import extract

    monkeypatch.setattr(
        extract,
        "_engine",
        lambda: _Engine([[[[0, 0], [10, 0], [10, 10], [0, 10]], "2024 313.689", 0.88]]),
    )
    page, _ = _ocr_page(_flat(255), "image/png", 1, "")
    assert page.method == OCR
    assert page.text == "2024 313.689"
