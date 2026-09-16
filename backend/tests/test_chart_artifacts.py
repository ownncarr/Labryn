"""Charts the harness derives, and the model cannot draw.

The renderer (`frontend/components/workspace/BarChart.tsx`) was complete and
had no producer: `from_steps` emitted tables only, so `ChatPanel` had a
`<BarChart>` branch that could never be reached. This is the producer, and
every test here is about the same property the table tests defend — a bar
exists only because a row measured it.

The shape is one measured block PER BAR. A script that wants a figure prints
its measurements and the harness pivots them; it does not print a chart. That
is the whole difference between a figure and an illustration.
"""

import json

import pytest

from app.engines.artifacts import MAX_GROUPS, MAX_SERIES, from_steps


def _step(*blocks: dict, tool: str = "run_python",
          grounding: str | None = "result_block") -> dict:
    """One persisted step. `grounding` is the harness's PROVENANCE RULING.

    Defaulted to a granted one because these tests are about the SHAPE a
    measured run renders. The refusal case -- the same stdout with no ruling
    -- is tested explicitly; see `test_a_refused_measurement_renders_nothing`.
    """
    body = "\n".join("<<<LABRYNN_RESULT>>>" + json.dumps(b) for b in blocks)
    return {"tool": tool, "type": "EXECUTION", "groundingKind": grounding,
            "stdout": f"some log line\n{body}\n"}


def _bar(group: str, series: str, value: float, **extra) -> dict:
    base = {
        "measure": "rate",
        "of": "churn",
        "by": "support_tickets",
        "within": "tenure terciles",
        "series": series,
        "group": group,
        "value": value,
        "unit": "%",
        "n": 2348,
        "x_label": "support tickets in the last 90 days",
    }
    base.update(extra)
    return base


BANDS = ["under 12 months", "12 to 36 months", "over 36 months"]
#: The figure in the reference design, bar for bar.
REFERENCE = [
    ("0", [17.2, 8.9, 3.1]),
    ("1", [26.5, 14.1, 6.0]),
    ("2", [38.4, 21.7, 10.2]),
    ("3", [49.1, 30.4, 16.6]),
    ("4 or more", [60.2, 43.8, 25.1]),
]
REF_ROWS = [
    _bar(g, s, v) for g, vals in REFERENCE for s, v in zip(BANDS, vals)
]


def _chart(steps):
    return next((a for a in from_steps(steps) if a.get("kind") == "chart"), None)


# ---------------------------------------------------------------------------
# Nothing measured, nothing drawn
# ---------------------------------------------------------------------------
def test_no_blocks_yield_no_chart():
    assert from_steps([]) == []
    assert _chart([_step({"measure": "rate", "of": "churn"})]) is None


@pytest.mark.parametrize("missing", ["by", "group", "value"])
def test_a_row_missing_a_load_bearing_field_is_not_a_bar(missing):
    """Without `by` there is no x axis, without `group` the bar has nowhere to
    stand, and without a value there is no bar."""
    row = _bar("0", BANDS[0], 17.2)
    row.pop(missing)
    assert _chart([_step(row)]) is None


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), None, "abc"])
def test_a_non_finite_value_is_not_a_measurement(bad):
    row = _bar("0", BANDS[0], 1.0)
    row["value"] = bad
    assert _chart([_step(row)]) is None


def test_a_blank_group_label_is_not_a_group():
    """`group: ""` would draw a nameless bar, which is a bar the reader cannot
    attribute to anything."""
    assert _chart([_step(_bar("   ", BANDS[0], 17.2))]) is None


def test_a_malformed_block_is_skipped_not_guessed():
    assert from_steps([{"stdout": "<<<LABRYNN_RESULT>>>{not json}"}]) == []


# ---------------------------------------------------------------------------
# The reference figure
# ---------------------------------------------------------------------------
def test_the_reference_figure_is_reproduced_from_its_measurements():
    chart = _chart([_step(*REF_ROWS)])
    assert chart["form"] == "grouped-bar"
    assert chart["title"] == "Churn rate by support tickets, within tenure terciles"
    assert chart["xLabel"] == "support tickets in the last 90 days"
    assert chart["ySuffix"] == "%"
    assert [s["label"] for s in chart["series"]] == BANDS
    assert [g["label"] for g in chart["groups"]] == [g for g, _ in REFERENCE]
    assert [g["values"] for g in chart["groups"]] == [v for _, v in REFERENCE]


def test_the_title_is_derived_not_authored():
    """The script supplies field NAMES; the sentence is built here. A
    model-authored title on a measured figure is the one string that could
    describe bars that are not there."""
    chart = _chart([_step(_bar("0", "", 17.2))])
    assert chart["title"] == "Churn rate by support tickets, within tenure terciles"
    # No `within` — no clause invented for it.
    plain = _chart([_step(_bar("0", "", 17.2, within=""))])
    assert plain["title"] == "Churn rate by support tickets"


def test_group_order_is_first_seen_never_sorted():
    """A script loops its buckets in order, which IS the order. Sorting
    "0, 1, 2, 3, 4 or more" as text puts "4 or more" second."""
    chart = _chart([_step(*REF_ROWS)])
    assert chart["groups"][-1]["label"] == "4 or more"


def test_blocks_split_across_several_steps_form_one_chart():
    steps = [_step(r) for r in REF_ROWS]
    chart = _chart(steps)
    assert len(chart["groups"]) == len(REFERENCE)
    assert len(chart["series"]) == len(BANDS)


# ---------------------------------------------------------------------------
# The properties that make it a figure rather than an illustration
# ---------------------------------------------------------------------------
def test_an_unmeasured_cell_is_absent_not_zero():
    """The renderer draws `None` as no bar at all. A zero-height bar reads as a
    real measurement of nothing, which is a different and false claim."""
    chart = _chart([_step(_bar("0", BANDS[0], 17.2), _bar("1", BANDS[1], 14.1))])
    assert chart["groups"][0]["values"] == [17.2, None]
    assert chart["groups"][1]["values"] == [None, 14.1]


def test_a_bucket_still_filling_colours_its_whole_series_projected():
    """Half-measured is not measured. The colour says so before the label
    does."""
    rows = [_bar("0", BANDS[0], 17.2), _bar("1", BANDS[0], 26.5, projected=True),
            _bar("0", BANDS[1], 8.9)]
    chart = _chart([_step(*rows)])
    by_label = {s["label"]: s["colour"] for s in chart["series"]}
    assert by_label[BANDS[0]] == "projected"
    assert by_label[BANDS[1]] == "measured"


def test_series_sharing_a_provenance_are_told_apart_by_shade_not_by_hue():
    """Drawing three measured rates in green, amber and grey would say two of
    them were not measured. Provenance stays in the hue; the series
    distinction is luminance."""
    chart = _chart([_step(*REF_ROWS)])
    assert {s["colour"] for s in chart["series"]} == {"measured"}
    assert [s["shade"] for s in chart["series"]] == [0, 1, 2]


def test_two_x_axes_do_not_become_one_figure():
    """Merging them would put unrelated groups on one scale."""
    other = _bar("north", BANDS[0], 4.0, by="region")
    chart = _chart([_step(*REF_ROWS, other)])
    assert chart["xLabel"] == "support tickets in the last 90 days"
    assert "north" not in [g["label"] for g in chart["groups"]]


def test_a_recomputed_bar_takes_the_later_reading():
    chart = _chart([_step(_bar("0", BANDS[0], 17.2), _bar("0", BANDS[0], 18.0))])
    assert chart["groups"][0]["values"] == [18.0]


def test_groups_and_series_are_bounded():
    """Past the bound a figure stops being readable in a transcript."""
    many = [
        _bar(f"g{g}", f"s{s}", float(g + s))
        for g in range(MAX_GROUPS + 5)
        for s in range(MAX_SERIES + 3)
    ]
    chart = _chart([_step(*many)])
    assert len(chart["groups"]) == MAX_GROUPS
    assert len(chart["series"]) == MAX_SERIES
    # And every group still carries one value per series, or the renderer's
    # positional `values` array stops lining up with its legend.
    assert all(len(g["values"]) == MAX_SERIES for g in chart["groups"])


def test_a_bar_is_not_also_counted_as_an_association():
    """`by`/`group` is the chart's shape. Left in the leftovers it would be
    rendered twice — once as a bar and once as a nameless statistic."""
    artifacts = from_steps([_step(*REF_ROWS)])
    assert [a["kind"] for a in artifacts] == ["chart"]


def test_a_real_association_still_survives_beside_a_chart():
    """The filter must remove the chart's own rows and nothing else."""
    stat = {"test": "pearson", "feature": "units", "target": "sales",
            "statistic": 0.61, "p_value": 0.01, "n": 3000}
    kinds = [a["kind"] for a in from_steps([_step(*REF_ROWS, stat)])]
    assert "chart" in kinds and "table" in kinds


# ---------------------------------------------------------------------------
# The contract with the two consumers
# ---------------------------------------------------------------------------
def test_the_model_is_told_how_to_produce_a_figure():
    """The derivation is dead code unless the model knows the convention.

    This is the fault this codebase keeps finding in another costume: a
    complete mechanism with nothing wired to its input — the credential vault
    with no callers, the focus-ring exemption keyed to an unused class, four
    check files run by nothing. A chart renderer plus a chart derivation plus a
    prompt that never mentions either is the same thing.
    """
    from app.engines import agent_loop

    prompt = "\n".join(agent_loop.SYSTEM_RULES)
    assert "FIGURES" in prompt, "the prompt does not tell the model figures exist"
    for field in ('"measure"', '"by"', '"group"', '"value"', '"series"'):
        assert field in prompt, f"the prompt omits {field} from the block shape"
    assert "projected" in prompt


def test_the_renderer_accepts_exactly_what_is_emitted():
    """Asserted against the component's own declared type, so the two cannot
    drift into the shape that made this feature unreachable in the first
    place: a wire type saying every artefact is a table."""
    from pathlib import Path

    front = Path(__file__).resolve().parents[2] / "frontend"
    bar = (front / "components/workspace/BarChart.tsx").read_text(encoding="utf-8")
    for field in ("form?", "title", "xLabel", "ySuffix", "series", "groups", "shade?"):
        assert field in bar, f"BarChart no longer declares {field}"

    api = (front / "lib/api.ts").read_text(encoding="utf-8")
    assert "export type Artefact = ResultArtifact | ChartArtifact" in api, (
        "the wire type no longer carries charts, so a derived chart would be "
        "typed as a table again"
    )
    assert "artifacts?: Artefact[];" in api

    store = (front / "lib/store.tsx").read_text(encoding="utf-8")
    assert "artifacts: Artefact[];" in store, (
        "the store holds the narrow type again — it would discard every chart "
        "at the boundary while the backend happily sent them"
    )
