"""The derived chart, rendered for real.

The renderer was complete and unreachable: `from_steps` emitted tables only,
so `ChatPanel`'s `<BarChart>` branch could not be taken. A test asserting on
the derived dict would have passed for the whole of that period, which is why
this one goes all the way to SVG — measured blocks, through the derivation,
through React, to marks on a page.

It is the same argument as `test_frontend_gate_contract.py`'s render probe,
and it reuses that probe's harness: TypeScript transpiled in-process, the
`@/` alias hooked, `renderToStaticMarkup`.
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from app.engines.artifacts import from_steps

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
PROBE = Path(__file__).with_name("chart_render_probe.js")

BANDS = ["under 12 months", "12 to 36 months", "over 36 months"]
REFERENCE = [
    ("0", [17.2, 8.9, 3.1]),
    ("1", [26.5, 14.1, 6.0]),
    ("2", [38.4, 21.7, 10.2]),
    ("3", [49.1, 30.4, 16.6]),
    ("4 or more", [60.2, 43.8, 25.1]),
]


def _blocks():
    for group, values in REFERENCE:
        for series, value in zip(BANDS, values):
            yield {
                "measure": "rate", "of": "churn", "by": "support_tickets",
                "series_by": "tenure_band", "series": series, "group": group,
                "within_by": "signup_year", "within": "2024",
                "value": value, "unit": "%", "n": 2348,
                "x_label": "support tickets in the last 90 days",
            }


def _step(blocks):
    """A step the provenance gate admits, because this probe is about PIXELS.

    `from_steps` renders only from steps carrying a `groundingKind`, which is
    right and is tested where it belongs (`test_step_provenance_gate`,
    `test_grouped_aggregate_channel`). Without the stamp here every test in
    this file errored in its fixture rather than rendering anything, so the
    renderer went back to being untested by the file written to test it.
    """
    body = "\n".join("<<<LABRYNN_RESULT>>>" + json.dumps(b) for b in blocks)
    return {"tool": "run_python", "type": "EXECUTION", "stdout": f"log\n{body}\n",
            "groundingKind": "result_block"}


@pytest.fixture(scope="module")
def rendered():
    node = shutil.which("node")
    modules = FRONTEND / "node_modules"
    if not node or not modules.is_dir():
        pytest.skip("node/node_modules unavailable; chart render probe skipped")

    full = next(a for a in from_steps([_step(list(_blocks()))]) if a["kind"] == "chart")
    # One bar missing, to prove absence is drawn as absence.
    sparse_blocks = [b for b in _blocks() if not (b["group"] == "0" and b["series"] == BANDS[1])]
    sparse = next(a for a in from_steps([_step(sparse_blocks)]) if a["kind"] == "chart")

    payload = {"full": full, "sparse": sparse}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(payload, fh)
        data_path = fh.name
    try:
        env = {**os.environ, "NODE_PATH": str(modules)}
        proc = subprocess.run(
            [node, str(PROBE), str(FRONTEND), data_path],
            capture_output=True, text=True, env=env, timeout=180,
        )
        assert proc.returncode == 0, proc.stderr[-2000:]
        return {"markup": json.loads(proc.stdout), "data": payload}
    finally:
        os.unlink(data_path)


def test_every_measured_bar_becomes_a_mark(rendered):
    """15 measurements, 15 rects with a height. Counted rather than eyeballed,
    because a chart that silently drops a series still looks like a chart."""
    svg = rendered["markup"]["full"]
    bars = svg.count("<rect")
    assert bars >= 15, f"expected at least 15 bars in the figure, found {bars}"


def test_an_unmeasured_cell_draws_nothing(rendered):
    """`None` must not become a zero-height rect. One bar removed from the
    data must remove exactly one mark from the drawing."""
    full = rendered["markup"]["full"].count("<rect")
    sparse = rendered["markup"]["sparse"].count("<rect")
    assert sparse == full - 1, (
        f"removing one measurement changed the mark count by {full - sparse}; "
        f"an absent value is being drawn as something"
    )


def test_the_axis_and_the_caption_reach_the_page(rendered):
    svg = rendered["markup"]["full"]
    assert "support tickets in the last 90 days" in svg
    assert "Churn rate by support tickets, within 2024" in svg
    # The unit is part of the number, never dropped: "60" and "60%" are
    # different claims.
    assert "%" in svg


def test_every_series_is_in_the_legend(rendered):
    svg = rendered["markup"]["full"]
    for band in BANDS:
        assert band in svg, f"series {band!r} was measured and is not in the legend"


def test_series_of_one_provenance_are_drawn_in_one_hue(rendered):
    """The honesty rule, checked on the marks rather than on the data.

    The reference figure uses three different hues for three measured rates.
    That is the one thing this palette forbids, because `--projected` means
    "not measured" — drawing two measured series in it says, in colour, that
    they were not. So provenance stays in the hue and the series distinction
    is luminance, and the drawing must show exactly one hue here.
    """
    svg = rendered["markup"]["full"]
    assert "--measured-bar" in svg
    assert "--projected-bar" not in svg, (
        "a measured series was drawn in the projected hue"
    )
    # And the three series are still distinguishable: two of them are mixed
    # down from the base hue.
    assert svg.count("color-mix") >= 2, (
        "the series share one hue AND one luminance, so the legend is doing "
        "all the work"
    )
