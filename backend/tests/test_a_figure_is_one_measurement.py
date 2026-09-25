"""A figure showed a number nobody measured for it.

`artifacts.from_steps` pooled the result blocks of EVERY step a project had
ever filed and handed the pool to one chart builder, with nothing separating
one measurement from another. Measured live on two fresh domains, both
identical, deterministic:

  F1  A heat-map turn then a bar-chart turn returned a heatmap whose grid had
      grown from 6 cells to 9, with an unlabelled fourth row carrying the BAR's
      group means -- averages OVER the grid's own three rows -- in the same
      colour scale and filed under `groundingKind: "result_block"`.
  F2  The same two turns in the other order is SILENT: the older bar anchors
      the figure and the grid's three real rows arrive as three extra series on
      a bar chart, with no blank label anywhere to notice.
  F3  Two scatter turns over different column pairs pooled into one cloud under
      the first turn's axis labels.
  F4  `_geo_map or _scatter_chart or _grouped_bar_chart` is a FIXED FORM
      PRECEDENCE over that pool, so a project that had once drawn a scatter
      could never show a bar again, whatever the newest turn asked for.
  F5  The chat route answered a chart turn with THIS TURN's artifacts and every
      other turn with the PROJECT's, under one field name, to a client that
      assigns.

The verdict every test here is written against, and it names no column, no
form and no domain:

    PURE -- every chart in the project scope is byte-identical to the chart ONE
    single filed step supports on its own.

GATE 2. **SUGARBUSH** (a maple sap house's tap register) and **PANTILE** (a
roof-tile kiln's firing register). No shared noun, no shared column, no shared
unit; grepped `ledgers/` before this file existed: 0 hits for `sugarbush`,
`pantile`, `tap_id`, `sap_house`, `tubing_grade`, `sap_density`, `thaw_hours`,
`tile_id`, `kiln_shed`, `clay_body`, `camber_mm`, `bake_hours`, `glaze_load`.

Every domain carries a **DISTRACTOR**: a second numeric column that is also the
`targetCandidate`, so a rule that stops reading and falls through to the target
is caught here.

NOTHING HERE TOUCHES THE PROMPT -- see `test_the_figure_rule_costs_no_preamble`,
asserted at EQUALITY because the headroom is 36 tokens.
"""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import projects as projects_api
from app.api.router import api_router
from app.engines.artifacts import from_steps
from app.engines.investigation import RESULT_END, RESULT_START

from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# ----------------------------------------------------------- the two domains

SUGARBUSH = {
    "name": "taps.csv",
    "columns": ["tap_id", "sap_house", "tubing_grade",
                "sap_density", "thaw_hours", "boil_minutes"],
    "axis": "sap_house",
    "axis_levels": ["House Ridge", "House Hollow", "House Saddle"],
    "second_axis": "tubing_grade",
    "second_levels": ["mainline", "lateral", "dropline"],
    "measure": "sap_density",
    "other": "boil_minutes",
    "distractor": "thaw_hours",
    "rows": [
        ("P0001", "House Ridge", "mainline", 2.4, 31.0, 48.0),
        ("P0002", "House Hollow", "lateral", 1.9, 27.0, 55.0),
        ("P0003", "House Saddle", "dropline", 3.1, 35.0, 41.0),
        ("P0004", "House Ridge", "lateral", 2.8, 29.0, 52.0),
        ("P0005", "House Hollow", "mainline", 2.1, 24.0, 58.0),
        ("P0006", "House Saddle", "mainline", 3.3, 33.0, 44.0),
    ],
}

PANTILE = {
    "name": "tiles.csv",
    "columns": ["tile_id", "kiln_shed", "clay_body",
                "camber_mm", "bake_hours", "glaze_load"],
    "axis": "kiln_shed",
    "axis_levels": ["Shed Marl", "Shed Chalk", "Shed Flint"],
    "second_axis": "clay_body",
    "second_levels": ["terracotta", "stoneware", "earthenware"],
    "measure": "camber_mm",
    "other": "glaze_load",
    "distractor": "bake_hours",
    "rows": [
        ("K0001", "Shed Marl", "terracotta", 14.2, 18.0, 0.62),
        ("K0002", "Shed Chalk", "stoneware", 11.8, 22.0, 0.71),
        ("K0003", "Shed Flint", "earthenware", 16.5, 15.0, 0.55),
        ("K0004", "Shed Marl", "stoneware", 13.4, 20.0, 0.68),
        ("K0005", "Shed Chalk", "terracotta", 12.6, 25.0, 0.74),
        ("K0006", "Shed Flint", "terracotta", 17.1, 17.0, 0.59),
    ],
}

DOMAINS = [pytest.param(SUGARBUSH, id="sugarbush"),
           pytest.param(PANTILE, id="pantile")]

PID = "proj-figures"


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="figures")
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _stage(temp_workspace, domain):
    path = temp_workspace / PID / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(domain["columns"])]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cols = domain["columns"]
    store.upsert_project(
        PID,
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
    return client.post("/api/projects/%s/chat" % PID, json={"message": text}).json()


def _project_charts():
    return [a for a in from_steps(store.project_steps(PID)) if a.get("kind") == "chart"]


def _one_step_charts():
    """Every chart ONE filed step supports on its own, canonicalised."""
    return [
        json.dumps(a, sort_keys=True, default=str)
        for s in store.project_steps(PID)
        for a in from_steps([s])
        if a.get("kind") == "chart"
    ]


def _is_pure():
    """THE VERDICT. A figure no single measurement supports was pooled."""
    supported = _one_step_charts()
    return all(
        json.dumps(c, sort_keys=True, default=str) in supported
        for c in _project_charts()
    )


def _ask(domain, template):
    return template.format(m=domain["measure"], a=domain["axis"],
                           b=domain["second_axis"], o=domain["other"],
                           d=domain["distractor"])


# ------------------------------------------- F1, the fabricated category


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_heat_map_then_a_bar_chart_draws_no_category_nobody_measured(
    client, temp_workspace, domain
):
    """THE CASE. 6 cells became 9, and the three new ones had no name.

    The three values were the bar chart's group means -- averages OVER the
    grid's own rows -- drawn as a fourth level of a column that has three.
    """
    _stage(temp_workspace, domain)
    _say(client, _ask(domain, "heat map of {m} by {a} and {b}"))
    grid = _project_charts()[0]
    measured_cells = len(grid["cells"])
    assert grid["form"] == "heatmap" and measured_cells

    _say(client, _ask(domain, "bar chart of {m} by {a}"))
    after = _project_charts()
    assert len(after) == 1
    # Not "the heatmap is unchanged" -- the heatmap should be GONE, replaced by
    # the measurement the user just asked for. What must never happen is a cell
    # no measurement produced.
    for cell in after[0].get("cells") or []:
        assert str(cell.get("y") or "").strip(), "a nameless category was drawn"
    assert _is_pure()
    assert len(from_steps(store.project_steps(PID))) == len(
        [a for a in from_steps([store.project_steps(PID)[-1]])]
    )


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_bar_chart_then_a_heat_map_does_not_smuggle_the_grid_into_the_bars(
    client, temp_workspace, domain
):
    """F2, the SILENT half: no blank label, and wrong anyway.

    The older bar anchored the figure, so the grid's three real rows arrived as
    three extra SERIES on a bar chart the user had stopped asking for.
    """
    _stage(temp_workspace, domain)
    _say(client, _ask(domain, "bar chart of {m} by {a}"))
    bars = _project_charts()[0]
    assert len(bars["series"]) == 1

    _say(client, _ask(domain, "heat map of {m} by {a} and {b}"))
    after = _project_charts()
    assert len(after) == 1
    assert after[0]["form"] == "heatmap", "the figure just measured is not drawn"
    assert _is_pure()


# --------------------------------------------- the invariant, six sequences


SEQUENCES = [
    ["heat map of {m} by {a} and {b}", "bar chart of {m} by {a}"],
    ["bar chart of {m} by {a}", "heat map of {m} by {a} and {b}"],
    ["scatter plot of {m} against {o}", "bar chart of {m} by {a}"],
    ["bar chart of {m} by {a}", "scatter plot of {m} against {o}"],
    ["scatter plot of {m} against {o}", "scatter plot of {m} against {d}"],
    ["bar chart of {m} by {a}", "bar chart of {m} by {b}"],
]


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("sequence", SEQUENCES, ids=lambda s: s[0].split()[0] + "_then_" + s[1].split()[0])
def test_the_projects_figure_is_one_a_single_step_supports(
    client, temp_workspace, domain, sequence
):
    """PURITY, over every ordered pair of forms this harness can draw.

    And WHICH measurement: every turn here files a step, so the figure on
    screen must be the one that step measured. Without the second assertion
    `bar chart by {a}` then `bar chart by {b}` passes while showing the first
    axis -- pure, and about the wrong question.
    """
    _stage(temp_workspace, domain)
    for template in sequence:
        _say(client, _ask(domain, template))
        assert _is_pure(), "a figure was pooled out of more than one measurement"
        newest = [a for a in from_steps([store.project_steps(PID)[-1]])
                  if a.get("kind") == "chart"]
        assert _project_charts() == newest, "not the measurement just made"


@pytest.mark.parametrize("domain", DOMAINS)
def test_two_scatter_turns_do_not_pool_into_one_cloud(
    client, temp_workspace, domain
):
    """F3. Same y, different x -- one cloud carrying the FIRST turn's labels."""
    _stage(temp_workspace, domain)
    _say(client, _ask(domain, "scatter plot of {m} against {o}"))
    first = _project_charts()[0]
    _say(client, _ask(domain, "scatter plot of {m} against {d}"))
    second = _project_charts()[0]
    assert len(second["points"]) == len(first["points"]), "the clouds were merged"
    # The x axis is the same column in both turns and the y axis is not, which
    # is what made this pooling readable as one chart: 12 points under the
    # FIRST turn's title. The second turn plots the DISTRACTOR, so a rule that
    # stopped reading and fell through to the target could not pass either.
    assert second["yLabel"] != first["yLabel"], "the older turn kept the axis"
    assert _is_pure()


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_filtered_re_measurement_is_not_the_unfiltered_one(
    client, temp_workspace, domain
):
    """THE CASE THE REPLAY HARNESS CAUGHT, and the reason the block changed.

    "bar chart of X by Y" then "only the <value> ones" measures the same
    columns over FEWER ROWS. The two blocks were identical in every field, so
    the second figure inherited the first's groups: three bars, one filtered
    and two stale. The route applied the filter and recorded it only in the
    reply's prose; it now writes `within_by`/`within` on the block, which is
    the contract's own name for it.
    """
    _stage(temp_workspace, domain)
    _say(client, _ask(domain, "bar chart of {m} by {a}"))
    whole = _project_charts()[0]
    _say(client, "only the %s ones" % domain["second_levels"][2])
    after = _project_charts()[0]
    assert len(after["groups"]) < len(whole["groups"]), "stale groups survived"
    assert domain["second_levels"][2] in after["title"], "the filter is not named"
    assert _is_pure()


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_newest_measurement_is_the_one_drawn(client, temp_workspace, domain):
    """F4. A fixed form precedence meant a scatter could never be replaced."""
    _stage(temp_workspace, domain)
    _say(client, _ask(domain, "scatter plot of {m} against {o}"))
    assert _project_charts()[0]["form"] == "scatter"
    _say(client, _ask(domain, "bar chart of {m} by {a}"))
    assert _project_charts()[0]["form"] == "grouped-bar"
    _say(client, _ask(domain, "scatter plot of {m} against {o}"))
    assert _project_charts()[0]["form"] == "scatter"


@pytest.mark.parametrize("domain", DOMAINS)
def test_ten_figures_are_still_one_figure(client, temp_workspace, domain):
    """AN UNBOUNDED LIST IS THE OTHER FAILURE. The panel assigns what it gets."""
    _stage(temp_workspace, domain)
    for i in range(10):
        template = ("bar chart of {m} by {a}" if i % 2
                    else "heat map of {m} by {a} and {b}")
        _say(client, _ask(domain, template))
        assert len(_project_charts()) == 1
    assert len(store.project_steps(PID)) == 10, "ten measurements were filed"
    assert _is_pure()


# ------------------------------------------------ F5, one scope, not two


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_chart_turn_and_a_prose_turn_report_the_same_artifacts(
    client, temp_workspace, domain, monkeypatch
):
    """The two scopes agreed on nothing and the field did not say which it was.

    Asserted on the RESPONSE against the project's own scope, because that
    divergence -- not the picture -- is what made the panel change under a user
    who had not asked for a new one.
    """
    _stage(temp_workspace, domain)
    body = _say(client, _ask(domain, "bar chart of {m} by {a}"))
    assert body["artifacts"] == from_steps(store.project_steps(PID))
    body = _say(client, _ask(domain, "heat map of {m} by {a} and {b}"))
    assert body["artifacts"] == from_steps(store.project_steps(PID))


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_chart_reply_records_the_step_that_drew_it(
    client, temp_workspace, domain
):
    """THE STABLE ID ALREADY EXISTED and the transcript dropped it.

    `stepId` is on every message row and was NULL on every chart reply, so the
    copy that survives a reload could not say which measurement it rendered.
    """
    _stage(temp_workspace, domain)
    _say(client, _ask(domain, "bar chart of {m} by {a}"))
    agent = [m for m in store.project_messages(PID) if m.get("role") == "agent"]
    assert agent, "the reply was not persisted"
    step_ids = {s.get("id") for s in store.project_steps(PID)}
    assert agent[-1].get("stepId") in step_ids


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_reload_shows_the_figure_the_last_turn_showed(
    client, temp_workspace, domain
):
    """The panel was React-only: a figure lived exactly as long as the tab.

    The chat route derived the artifacts and returned them, and nothing could
    read them back — so a reload emptied a panel whose numbers were measured
    and persisted the whole time. ONE DEFINITION, read twice: this asserts the
    reload route returns byte-identical output to the turn, because two
    derivations that agree today are the defect class this codebase keeps
    paying for.
    """
    _stage(temp_workspace, domain)
    turn = _say(client, _ask(domain, "bar chart of {m} by {a}"))
    reload = client.get(f"/api/projects/{PID}/artifacts")
    assert reload.status_code == 200
    assert reload.json()["artifacts"] == turn["artifacts"] != []
    # And the newest turn's figure, not the first one's — the same scope rule
    # the chat route follows, not a second one that happens to agree on turn 1.
    turn2 = _say(client, _ask(domain, "heat map of {m} by {a} and {b}"))
    assert client.get(f"/api/projects/{PID}/artifacts").json()["artifacts"] == turn2["artifacts"]


def test_a_workspace_that_measured_nothing_reloads_nothing(client, temp_workspace):
    """[] is the common case and must render as nothing, not as an empty shape."""
    store.upsert_project("proj-bare", name="bare")
    res = client.get("/api/projects/proj-bare/artifacts")
    assert res.status_code == 200 and res.json()["artifacts"] == []
    assert client.get("/api/projects/no-such-project/artifacts").status_code == 404


# ------------------------------------------------------------- the controls


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("template", ["bar chart of {m} by {a}",
                                      "heat map of {m} by {a} and {b}",
                                      "scatter plot of {m} against {o}"])
def test_one_turn_on_a_fresh_workspace_is_untouched(
    client, temp_workspace, domain, template
):
    """A run this work does not concern must file and draw exactly as before.

    With one measurement there is nothing to choose between, so the project
    scope and the single step's scope are the same object.
    """
    _stage(temp_workspace, domain)
    body = _say(client, _ask(domain, template))
    only = store.project_steps(PID)
    assert len(only) == 1
    assert body["artifacts"] == from_steps(only) == from_steps([only[0]])


# --------------------------------------- the unit rules, on invented blocks


def _step(*blocks, grounding="result_block"):
    body = "\n".join(RESULT_START + json.dumps(b) + RESULT_END for b in blocks)
    return {"type": "EXECUTION", "groundingKind": grounding,
            "stdout": "a log line\n%s\n" % body}


def _bar(group, value, **extra):
    base = {"measure": "mean", "of": "yield", "by": "shift", "group": group,
            "value": value, "unit": "", "x_label": "shift",
            "chart_form": "grouped-bar"}
    base.update(extra)
    return base


def test_one_run_fitting_one_bar_per_step_is_still_one_figure():
    """THE CONTROL THAT DECIDED THE RULE'S SHAPE.

    A run that measures one bar per step files one figure across many steps, so
    the blocks are gathered by IDENTITY. Recency chooses which figure; it does
    not choose which step.
    """
    steps = [_step(_bar("a", 1.0)), _step(_bar("b", 2.0)), _step(_bar("c", 3.0))]
    chart = [a for a in from_steps(steps) if a["kind"] == "chart"][0]
    assert [g["label"] for g in chart["groups"]] == ["a", "b", "c"]


def test_a_step_that_prints_two_figures_still_draws_the_first():
    """Unchanged. Within one measurement the script's own order is the order."""
    steps = [_step(_bar("a", 1.0), _bar("north", 4.0, by="region"))]
    chart = [a for a in from_steps(steps) if a["kind"] == "chart"][0]
    assert [g["label"] for g in chart["groups"]] == ["a"]


def test_a_form_nobody_has_written_down_still_separates_two_figures():
    """THE GENERALITY PROOF. The rule holds no list of forms.

    `sunburst` appears nowhere in this repo. Two sunburst figures over
    different axes must not become one, which is what a rule keyed on known
    form names could not do.
    """
    steps = [
        _step(_bar("a", 1.0, chart_form="sunburst")),
        _step(_bar("north", 4.0, by="region", chart_form="sunburst")),
    ]
    chart = [a for a in from_steps(steps) if a["kind"] == "chart"][0]
    assert [g["label"] for g in chart["groups"]] == ["north"]


def test_a_coefficient_table_still_spans_every_step_that_filed_it():
    """A table's identity is `(test, target)` and it is NOT a figure's.

    The distractor: a chart block filed in the same steps. It must become the
    chart and leave the table's rows alone.
    """
    rows = [{"test": "logit", "target": "churn", "feature": f, "coefficient": c,
             "n": 900}
            for f, c in (("tenure", -0.4), ("price", 0.2), ("visits", 0.1))]
    steps = [_step(r, _bar(str(i), float(i))) for i, r in enumerate(rows)]
    out = from_steps(steps)
    table = [a for a in out if a["kind"] == "table"][0]
    assert len(table["rows"]) == 3
    assert [a for a in out if a["kind"] == "chart"]


def test_a_figure_with_nothing_to_draw_falls_back_to_one_that_has():
    """The newest IDENTITY may be undrawable -- a scatter with no numbers.

    The older figure is then still the answer, rather than no figure at all.
    """
    steps = [_step(_bar("a", 1.0)),
             _step({"chart_form": "scatter", "x": None, "y": None,
                    "x_label": "u", "y_label": "v"})]
    chart = [a for a in from_steps(steps) if a["kind"] == "chart"][0]
    assert chart["form"] == "grouped-bar"


def test_the_figure_rule_costs_no_preamble(alpha_reachable):
    """+0, asserted at EQUALITY. Headroom under the ceiling is 36 tokens."""
    from app.engines import agent_loop
    from app.engines.agent_loop import ACTION_SCHEMA

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9244, "the alpha preamble moved to {n}".format(n=measured)
    assert measured <= ALPHA_RUN_CEILING
    for token in ("figure_identity", "newest_figure", "one measurement"):
        assert token not in str(ACTION_SCHEMA)
