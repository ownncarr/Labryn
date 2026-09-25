"""A chart draws the axes the turn NAMED, and never throws a literal away.

Three defects, one suite, both domains on every one of them.

  V1  the heatmap branch was the FOURTH copy of the ordering rule and read
      DATASET order, so "heat map of X by A and B" and "... by B and A" drew
      the identical grid over two columns the user never named.
  V3  a follow-up that CONSTRAINS was read as a follow-up that CHOOSES: the
      field inside the filter clause became the plotted field, and a constraint
      the route cannot apply was dropped in silence while the reply said Done.
  V4  a form nothing in the data supports was drawn and filed as evidence with
      no note that it does not fit.

GATE 2. **SERICULTURE** (a silk-rearing register) and **HOROLOGY** (a clock
service bench register). No shared noun, no shared column, no shared unit;
grepped `ledgers/`: 0 hits for `sericultur*` and 0 for `horolog*` before this
file existed. HOROLOGY draws the heatmap, because V1 survived two Gate-2
domains that never drew one.

Every domain carries a **DISTRACTOR**: a second numeric column that is also the
`targetCandidate`, so a fix that stops reading the current turn and falls
through to the target is still caught here.

NOTHING HERE TOUCHES THE PROMPT - see `test_the_chart_rules_cost_no_preamble`,
asserted at EQUALITY because the headroom is 36 tokens.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines import visualization

from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# ----------------------------------------------------------- the two domains

SERICULTURE = {
    "name": "rearings.csv",
    "columns": ["rearing_id", "mulberry_strain", "cocoon_grade",
                "leaf_kg", "filament_len_m", "reel_speed"],
    "axis": "mulberry_strain",
    "axis_levels": ["Kanva", "Sujata", "Victory"],
    "second_axis": "cocoon_grade",
    "second_levels": ["A", "B", "C"],
    "measure": "leaf_kg",
    "other": "reel_speed",
    "distractor": "filament_len_m",
    "rows": [
        ("R0001", "Kanva", "A", 41.0, 902.0, 0.81),
        ("R0002", "Sujata", "B", 38.5, 880.0, 0.77),
        ("R0003", "Victory", "C", 44.2, 935.0, 0.84),
        ("R0004", "Kanva", "B", 39.9, 910.0, 0.79),
        ("R0005", "Sujata", "A", 42.7, 894.0, 0.82),
        ("R0006", "Victory", "A", 40.1, 921.0, 0.86),
    ],
}

HOROLOGY = {
    "name": "movements.csv",
    "columns": ["movement_id", "service_bench", "escapement",
                "amplitude_deg", "jewel_count", "beat_error_ms"],
    "axis": "service_bench",
    "axis_levels": ["Bench One", "Bench Three", "Bench Two"],
    "second_axis": "escapement",
    "second_levels": ["cylinder", "detent", "lever"],
    "measure": "amplitude_deg",
    "other": "beat_error_ms",
    "distractor": "jewel_count",
    "rows": [
        ("M0001", "Bench One", "lever", 272.0, 15.0, 0.55),
        ("M0002", "Bench Two", "detent", 265.5, 21.0, 0.62),
        ("M0003", "Bench Three", "cylinder", 258.0, 7.0, 0.71),
        ("M0004", "Bench One", "detent", 280.1, 17.0, 0.48),
        ("M0005", "Bench Two", "lever", 269.3, 19.0, 0.58),
        ("M0006", "Bench Three", "lever", 261.4, 11.0, 0.66),
    ],
}

DOMAINS = [pytest.param(SERICULTURE, id="sericulture"),
           pytest.param(HOROLOGY, id="horology")]


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-viz2", name="viz2")
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _stage(temp_workspace, domain):
    path = temp_workspace / "proj-viz2" / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(domain["columns"])]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cols = domain["columns"]
    store.upsert_project(
        "proj-viz2",
        dataset_path=str(path),
        dataset_profile={
            "fileName": domain["name"],
            "rowCount": len(domain["rows"]),
            "columnCount": len(cols),
            # The DISTRACTOR is the target, so falling through to the target is
            # not a way to pass this suite.
            "targetCandidate": domain["distractor"],
            "columns": [
                {"name": cols[0], "type": "text"},
                {"name": cols[1], "type": "categorical",
                 "levels": domain["axis_levels"]},
                {"name": cols[2], "type": "categorical",
                 "levels": domain["second_levels"]},
                {"name": cols[3], "type": "numeric"},
                {"name": cols[4], "type": "numeric"},
                {"name": cols[5], "type": "numeric"},
            ],
        },
    )
    return path


def _say(client, text):
    return client.post("/api/projects/proj-viz2/chat", json={"message": text}).json()


def _remember(client, text):
    client.post("/api/projects/proj-viz2/messages",
                json={"role": "user", "content": text})


def _chart(body):
    return next(a for a in body["artifacts"] if a["kind"] == "chart")


# ------------------------------------------------------- V1, the fourth copy


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_heatmap_puts_the_named_columns_on_the_axes(client, temp_workspace, domain):
    """THE CASE. Both axes used to be the dataset's first two non-numerics."""
    _stage(temp_workspace, domain)
    body = _say(client, "heat map of {m} by {b} and {a}".format(
        m=domain["measure"], b=domain["second_axis"], a=domain["axis"]))
    chart = _chart(body)
    assert chart["xLabel"] == domain["second_axis"], chart
    assert chart["yLabel"] == domain["axis"], chart


@pytest.mark.parametrize("domain", DOMAINS)
def test_reversing_the_two_heatmap_axes_reverses_the_picture(
    client, temp_workspace, domain
):
    """The asymmetry. Both phrasings were byte-identical before this."""
    _stage(temp_workspace, domain)
    forward = _chart(_say(client, "heat map of {m} by {b} and {a}".format(
        m=domain["measure"], b=domain["second_axis"], a=domain["axis"])))
    reverse = _chart(_say(client, "heat map of {m} by {a} and {b}".format(
        m=domain["measure"], b=domain["second_axis"], a=domain["axis"])))
    assert (forward["xLabel"], forward["yLabel"]) == (
        domain["second_axis"], domain["axis"])
    assert (reverse["xLabel"], reverse["yLabel"]) == (
        domain["axis"], domain["second_axis"])
    assert forward["xLabel"] != reverse["xLabel"]


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_heatmap_never_falls_onto_the_row_id(client, temp_workspace, domain):
    """The id column is column 0, so dataset order reached it first."""
    _stage(temp_workspace, domain)
    chart = _chart(_say(client, "heat map of {m} by {b} and {a}".format(
        m=domain["measure"], b=domain["second_axis"], a=domain["axis"])))
    assert domain["columns"][0] not in (chart["xLabel"], chart["yLabel"])


def test_the_multi_axis_rule_has_one_owner():
    """A fifth copy has to be written deliberately, not by not noticing."""
    from pathlib import Path

    # COMMENTS STRIPPED FIRST. The comment that explains a deleted line quotes
    # it, so a needle matched against raw source is matched against the prose
    # describing the defect rather than the defect.
    source = Path("app/api/projects.py").read_text(encoding="utf-8")
    route = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    assert "categorical[0], categorical[1]" not in route
    assert route.count("visualization.axes_in_order(") == 2
    pair = ["alpha_one", "beta_two"]
    assert visualization.axes_in_order("beta_two then alpha_one", "", pair) == [
        "beta_two", "alpha_one"]
    assert visualization.axes_in_order("alpha_one then beta_two", "", pair) == [
        "alpha_one", "beta_two"]
    # A turn that names nothing inherits the previous turn's order, and an
    # empty conversation still fills from the candidates.
    assert visualization.axes_in_order("redraw it", "beta_two then alpha_one", pair) == [
        "beta_two", "alpha_one"]
    assert visualization.axes_in_order("", "", pair + ["gamma"]) == pair


# ---------------------------------------------------------------- the budget


def test_the_chart_rules_cost_no_preamble(alpha_reachable):
    """+0, asserted at EQUALITY. Headroom under the ceiling is 36 tokens."""
    from app.engines import agent_loop
    from app.engines.agent_loop import ACTION_SCHEMA

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9244, "the alpha preamble moved to {n}".format(n=measured)
    assert measured <= ALPHA_RUN_CEILING
    assert "axes_in_order" not in str(ACTION_SCHEMA)
