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
    # Three characters or more, because the route's own entity filter ignores
    # anything shorter and this domain has to exercise a filter that RUNS.
    "second_levels": ["Pierced", "Reelable", "Stained"],
    "measure": "leaf_kg",
    "other": "reel_speed",
    "distractor": "filament_len_m",
    "rows": [
        ("R0001", "Kanva", "Reelable", 41.0, 902.0, 0.81),
        ("R0002", "Sujata", "Pierced", 38.5, 880.0, 0.77),
        ("R0003", "Victory", "Stained", 44.2, 935.0, 0.84),
        ("R0004", "Kanva", "Pierced", 39.9, 910.0, 0.79),
        ("R0005", "Sujata", "Reelable", 42.7, 894.0, 0.82),
        ("R0006", "Victory", "Reelable", 40.1, 921.0, 0.86),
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


# ------------------------------------------- V3, a constraint is not a choice


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_numeric_constraint_does_not_become_the_plotted_field(
    client, temp_workspace, domain
):
    """THE CASE. "now only where X is above n" drew a chart OF X, unfiltered.

    The bars it drew sat below the threshold the user had just typed, which is
    the proof the filter never ran.
    """
    _stage(temp_workspace, domain)
    first = "bar chart of {m} by {a}".format(m=domain["measure"], a=domain["axis"])
    _remember(client, first)
    _say(client, first)
    body = _say(client, "now only where {o} is above 0.6".format(o=domain["other"]))
    chart = _chart(body)
    assert chart["xLabel"] == domain["axis"], chart
    title = str(chart["title"]).lower()
    assert domain["measure"].replace("_", " ") in title, chart
    assert domain["other"].replace("_", " ") not in title, chart


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_constraint_the_chart_cannot_apply_is_said_out_loud(
    client, temp_workspace, domain
):
    """The silent no-op. Four constraint follow-ups redrew the previous chart
    byte for byte and the reply said Done."""
    _stage(temp_workspace, domain)
    first = "bar chart of {m} by {a}".format(m=domain["measure"], a=domain["axis"])
    _remember(client, first)
    _say(client, first)
    body = _say(client, "exclude anything under 12")
    reply = body["parts"][0]["text"]
    assert "12" in reply and "did not apply" in reply, reply
    # and the FILED step carries it too, so the evidence record is qualified
    # rather than the chat alone.
    described = [
        str(s.get("description") or "") for s in store.project_steps("proj-viz2")
    ]
    assert any("did not apply" in d and "12" in d for d in described), described


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_value_named_before_a_field_does_not_move_the_axis(
    client, temp_workspace, domain
):
    """"only the <value> <things>" put the ROW ID on the x axis, because the
    plural of an id column's name is a four-character word part."""
    _stage(temp_workspace, domain)
    first = "bar chart of {m} by {a}".format(m=domain["measure"], a=domain["axis"])
    _remember(client, first)
    _say(client, first)
    body = _say(client, "actually only the {v} {stem}s".format(
        v=domain["axis_levels"][0], stem=domain["columns"][0].split("_")[0]))
    chart = _chart(body)
    assert chart["xLabel"] == domain["axis"], chart
    assert chart["xLabel"] != domain["columns"][0]


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_filter_that_did_run_says_which_rows_it_kept(
    client, temp_workspace, domain
):
    """The include-only rule serves two readings it cannot tell apart.

    "only the lever ones" and "drop the lever ones" both keep the lever rows.
    Nothing deterministic separates them, so the polarity is not guessed — but
    the rows that were kept are stated, which is what lets a user see it.
    """
    _stage(temp_workspace, domain)
    first = "bar chart of {m} by {a}".format(m=domain["measure"], a=domain["axis"])
    _remember(client, first)
    _say(client, first)
    value = domain["second_levels"][0]
    body = _say(client, "drop the {v} ones".format(v=value))
    reply = body["parts"][0]["text"]
    assert value in reply and domain["second_axis"] in reply, reply


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_plain_follow_up_is_still_a_choice(client, temp_workspace, domain):
    """THE ASYMMETRY. A turn with no literal in it chooses, exactly as before:
    the constraint rule must not cost a single one of these."""
    _stage(temp_workspace, domain)
    first = "bar chart of {m} by {a}".format(m=domain["measure"], a=domain["axis"])
    _remember(client, first)
    _say(client, first)
    body = _say(client, "now {d}".format(d=domain["distractor"]))
    chart = _chart(body)
    assert chart["xLabel"] == domain["axis"]
    assert domain["distractor"].replace("_", " ") in str(chart["title"]).lower()
    assert not (body.get("notes") or [])


def test_the_constraint_rule_is_positional_and_holds_no_words():
    """No `only`, no `drop`, no `above`. A literal and an offset decide it."""
    from pathlib import Path

    source = Path("app/engines/visualization.py").read_text(encoding="utf-8")
    body = source[source.index("def constrained_mentions"):]
    body = body[: body.index("\ndef ")] if "\ndef " in body else body
    # THE DOCSTRING AND THE COMMENTS GO FIRST. The prose explaining a rule
    # quotes the sentences the rule handles, so a needle matched against raw
    # source is matched against the explanation instead of the code.
    code = body.split('"""')[2]
    code = "\n".join(
        line for line in code.splitlines() if not line.lstrip().startswith("#")
    )
    for word in ("only", "drop", "exclude", "above", "below", "under", "over"):
        assert word not in code.lower(), word

    names = ["reel_speed", "leaf_kg"]
    lits = visualization.literals_in("now only where reel_speed is above 0.8")
    assert lits == [("0.8", 35)], lits
    assert visualization.constrained_mentions(
        "now only where reel_speed is above 0.8", names, lits
    ) == {"reel_speed": "0.8"}
    # A field named BEFORE its own value is the axis, not the filter.
    lits = visualization.literals_in("by reel_speed for fast", ["fast"])
    assert visualization.constrained_mentions(
        "by reel_speed for fast", names, lits) == {}
    # ... and the same value in front of the field is a subset.
    lits = visualization.literals_in("only the fast reel_speed ones", ["fast"])
    assert visualization.constrained_mentions(
        "only the fast reel_speed ones", names, lits) == {"reel_speed": "fast"}
    # A literal the caller can consume is not evidence of anything undone.
    assert visualization.literals_in("from 2015 to 2019", ignore=["2015", "2019"]) == []
    # A digit inside a name is not a quantity.
    assert visualization.literals_in("bench2 and R0004") == []


# --------------------------------------------- V4, the form against the data


def _stage_many(temp_workspace, domain, rows=60):
    """The same domain, wide enough for a form to misfit its data.

    Six rows over six values is a small table, not stripes — the note fires on
    many points piling onto a few values, so the fixture has to be wide.
    """
    cols = domain["columns"]
    path = temp_workspace / "proj-viz2" / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(cols)]
    for i in range(rows):
        lines.append("{id},{a},{b},{m},{d},{o}".format(
            id="X%03d" % i,
            a=domain["axis_levels"][i % len(domain["axis_levels"])].replace(" ", ""),
            b=domain["second_levels"][i % len(domain["second_levels"])],
            m=round(10 + i * 0.7, 2),
            # THE THIN COLUMN: three values under sixty points.
            d=1 + (i % 3),
            o=round(0.1 + i * 0.03, 3),
        ))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    store.upsert_project(
        "proj-viz2",
        dataset_path=str(path),
        dataset_profile={
            "fileName": domain["name"],
            "rowCount": rows,
            "columnCount": len(cols),
            "targetCandidate": domain["distractor"],
            "columns": [
                {"name": cols[0], "type": "text"},
                {"name": cols[1], "type": "categorical"},
                {"name": cols[2], "type": "categorical"},
                {"name": cols[3], "type": "numeric"},
                {"name": cols[4], "type": "numeric"},
                {"name": cols[5], "type": "numeric"},
            ],
        },
    )
    return path


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_scatter_over_a_thin_column_says_it_is_stripes(
    client, temp_workspace, domain
):
    """THE CASE. Three vertical stripes of dots, correctly titled, filed with
    `groundingKind: result_block` — a meaningless picture as grounded evidence.

    The form is NOT refused. The count is stated, against this route's own idea
    of a bar chart's shape rather than a threshold invented for this test.
    """
    _stage_many(temp_workspace, domain)
    body = _say(client, "scatter plot of {d} against {m}".format(
        d=domain["distractor"], m=domain["measure"]))
    reply = body["parts"][0]["text"]
    assert "stripes" in reply, reply
    # the picture is still drawn and still filed
    assert _chart(body)["kind"] == "chart"
    assert any(
        s.get("groundingKind") == "result_block"
        for s in store.project_steps("proj-viz2")
    )


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_line_over_an_unordered_axis_says_the_slope_is_the_alphabet(
    client, temp_workspace, domain
):
    """A trend line over a nominal category: the slope is the label order."""
    _stage_many(temp_workspace, domain)
    body = _say(client, "line chart of {m} by {a}".format(
        m=domain["measure"], a=domain["axis"]))
    assert "no natural order" in body["parts"][0]["text"]


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_form_that_fits_the_data_says_nothing_at_all(
    client, temp_workspace, domain
):
    """THE CONTROL, and the half that keeps the note worth reading. A bar chart
    over the same axis and a scatter over two continuous columns are silent."""
    _stage_many(temp_workspace, domain)
    bar = _say(client, "bar chart of {m} by {a}".format(
        m=domain["measure"], a=domain["axis"]))
    assert "no natural order" not in bar["parts"][0]["text"]
    assert not (bar.get("notes") or [])
    scatter = _say(client, "scatter plot of {m} against {o}".format(
        m=domain["measure"], o=domain["other"]))
    assert "stripes" not in scatter["parts"][0]["text"], scatter["parts"][0]["text"]


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_truncated_grid_says_how_much_it_is_showing(
    client, temp_workspace, domain
):
    """A grid wider than the route draws was cut to its cap in silence."""
    cols = domain["columns"]
    path = temp_workspace / "proj-viz2" / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(cols)]
    for i in range(14):
        for j in range(14):
            lines.append("{id},A{i},B{j},{v},1,1".format(
                id="X%03d" % (i * 14 + j), i=i, j=j, v=10 + i + j))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    store.upsert_project(
        "proj-viz2",
        dataset_path=str(path),
        dataset_profile={
            "fileName": domain["name"],
            "rowCount": 196,
            "columnCount": len(cols),
            "targetCandidate": domain["distractor"],
            "columns": [
                {"name": cols[0], "type": "text"},
                {"name": cols[1], "type": "categorical"},
                {"name": cols[2], "type": "categorical"},
                {"name": cols[3], "type": "numeric"},
                {"name": cols[4], "type": "numeric"},
                {"name": cols[5], "type": "numeric"},
            ],
        },
    )
    body = _say(client, "heat map of {m} by {a} and {b}".format(
        m=domain["measure"], a=domain["axis"], b=domain["second_axis"]))
    reply = body["parts"][0]["text"]
    assert "196 cells" in reply and "144" in reply, reply


# ---------------------------------------------------------------- the budget


def test_the_chart_rules_cost_no_preamble(alpha_reachable):
    """+0, asserted at EQUALITY. Headroom under the ceiling is 36 tokens."""
    from app.engines import agent_loop
    from app.engines.agent_loop import ACTION_SCHEMA

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9254, "the alpha preamble moved to {n}".format(n=measured)
    assert measured <= ALPHA_RUN_CEILING
    assert "axes_in_order" not in str(ACTION_SCHEMA)
